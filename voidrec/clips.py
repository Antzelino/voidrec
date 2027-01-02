"""Clip export: cut a range out of a recorded game with ffmpeg (frame-accurate re-encode)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from .ffmpegutil import find_ffmpeg, probe, run_ffmpeg
from .storage import (CLIPS_DB, MOVING, VideoFolder, find_game, library_path, name_room, named_videos, open_folder, plain_name,
                      utf16_len)
from .util import Changes, log, read_json, short_error, test_desktop, write_json_atomic
from .winsys import Declined, recycle

JOBS: dict = {}
_LOCK = threading.Lock()
_ONE_AT_A_TIME = threading.Semaphore(1)
MAX_CLIP_SECONDS = 900
AUDIO_KBPS = 128
# "Balanced" and "Best" are quality settings (CRF; lower = better), each with a ceiling relative to the recording's own
# data rate in that stretch: a clip cannot look better than the recording, so more bits only make a bigger file. Best may
# use a quarter more (a second encoding needs some room to keep what the first one kept).
QUALITIES = {"balanced": (23, 1.0), "best": (18, 1.25)}


class ClipError(Exception):
    pass


class BadName(ClipError):
    """The clip cannot have the name that was typed: the message says why (the page shows it at the field)."""


def clips_dir(cfg) -> Path:
    return open_folder(cfg["clips_dir"])


# A clip's name is its file's name, so it can be whatever Windows allows in one: any language, emoji, ' & % # [ ] and so on.
# These it does not (the page does not take them in the first place: NOT_IN_NAMES in app.js)
NOT_ALLOWED = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# ... nor the names it keeps for devices, whatever follows after a full stop: "con.mp4" is the console, not a file
DEVICE = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[1-9\u00b9\u00b2\u00b3]) *(\.|$)", re.IGNORECASE)


def check_name(name, folder) -> str:
    """The name as it was typed, only without spaces around it ("" = none was typed). Raises BadName if a clip in this
    folder cannot be called that; nothing is ever left out or replaced. (A full stop at the end is fine: the file's name
    goes on with ".mp4".)"""
    s = str(name or "").strip()
    bad = list(dict.fromkeys(NOT_ALLOWED.findall(s)))
    if bad:
        seen = " ".join(c for c in bad if c >= " ")
        what = seen + (" or " if seen else "") + "invisible characters" if min(bad) < " " else seen
        raise BadName(f"Windows doesn't allow {what} in a file name.")
    if DEVICE.match(s):
        raise BadName(f'Windows doesn\'t allow a file called "{s}".')
    if s and not s.strip(". "):
        raise BadName("A name needs more than full stops.")
    try:
        s.encode("utf-8")
    except UnicodeEncodeError:            # (half an emoji)
        raise BadName("One of the characters in that name is broken. Type the name again.")
    over = utf16_len(s) + len(".mp4") - name_room(folder)
    if over > 0:
        raise BadName(f"That name is {over} character{'' if over == 1 else 's'} too long for a file in your clips folder.")
    return s


# A clip is <clips folder>/<name>.mp4. Its record (<data>/library/clips/<id>.json) and thumbnail (.jpg) are in Voidrec's
# data folder; the id stays the same when the clip is renamed.

def _record(cid: str) -> Path:
    return CLIPS_DB / f"{cid}.json"


def _thumb(cid: str) -> Path:
    return CLIPS_DB / f"{cid}.jpg"


def _save(meta: dict) -> None:
    CLIPS_DB.mkdir(parents=True, exist_ok=True)
    write_json_atomic(_record(meta["id"]), meta)


def _locate(cid: str, videos: VideoFolder):
    """(record, video file) of a clip that is in the folder, else None. The name shown is the file's name."""
    try:
        meta = read_json(_record(cid))
        mp4 = videos.find(meta.get("file"), meta.get("bytes"), exact=meta.get("deleted"))
    except Exception:
        return None
    if mp4 is None:
        return None
    meta["id"] = cid
    restored = meta.pop("deleted", False)
    if mp4.name != meta.get("file") or restored:      # renamed outside Voidrec / back from the Recycle Bin
        meta.update(file=mp4.name, name=mp4.stem)
        try:
            _save(meta)
        except OSError:
            pass
    return meta, mp4


# what the page has to know about a clip's video before the browser has loaded it: its window has the right shape at once
FACTS = ("fps", "width", "height")


def _facts(mp4: Path) -> dict:
    try:
        info = probe(mp4, timeout=3)              # (not longer: the clip's window opens only when this has answered)
        return {k: round(info[k], 3) for k in FACTS if info.get(k)}
    except (OSError, subprocess.SubprocessError) as e:
        log(f"Could not look at the picture size of the clip {mp4.name} ({short_error(e)}).")
        return {}


def clip_info(cfg, cid: str):
    """Everything the clip's window shows, or None if there is no such clip in the clips folder: its record, and "game": the
    events of its game that are in it ({"offset", "markers"}, as in the game's own record), None when that game is not there
    any more (or its folder cannot be opened: the clip can still be watched)."""
    if not plain_name(cid):
        return None
    adopt_old_clips(cfg)
    hit = _locate(cid, VideoFolder(clips_dir(cfg), CLIPS_DB))
    if not hit:
        return None
    meta, mp4 = hit
    if not all(meta.get(k) for k in FACTS):       # (made before these were written down: once)
        found = _facts(mp4)
        if found:
            meta.update(found)
            try:
                _save(meta)
            except OSError as e:
                log(f"Could not note down the picture size of the clip {mp4.name} ({short_error(e)}).")
    try:
        game = find_game(library_path(cfg), meta.get("gameId") or "")
    except OSError:
        game = None
    if game and game["_video"]:
        off, a, b = game["video"].get("offset") or 0, meta.get("videoStart") or 0, meta.get("videoEnd") or 0
        inside = [m for m in game.get("markers") or [] if m.get("tEnd", m["t"]) + off >= a and m["t"] + off <= b]
        game = {"offset": off, "markers": inside}
    else:
        game = None
    return {**meta, "bytes": mp4.stat().st_size, "game": game}


def clip_files(cfg, cid: str):
    """(mp4, record, thumbnail) paths of clip `cid`, or None if there is no such clip in the clips folder."""
    if not plain_name(cid):
        return None
    adopt_old_clips(cfg)
    hit = _locate(cid, VideoFolder(clips_dir(cfg), CLIPS_DB))
    return (hit[1], _record(cid), _thumb(cid)) if hit else None


_stuck = Changes()


def adopt_old_clips(cfg) -> None:
    """Clips made by earlier versions have their .json and .jpg next to them: move those to Voidrec's data folder. This is tried
    at every look at the clips: a file that cannot be removed yet (something has it open, it is protected) must not make the clip
    another one each time."""
    d, known = clips_dir(cfg), None
    for js in d.glob("*.json"):
        mp4, jpg = js.with_suffix(".mp4"), js.with_suffix(".jpg")
        try:
            if not mp4.is_file():
                continue
            meta = read_json(js)
            if "videoStart" not in meta:
                continue          # some other program's file
            if known is None:
                known = named_videos(CLIPS_DB)
            cid = known.get(mp4.name.lower())
            if cid is None:
                cid = known[mp4.name.lower()] = js.stem if not _record(js.stem).exists() else uuid.uuid4().hex[:12]
                meta.update(id=cid, name=js.stem, file=mp4.name, bytes=mp4.stat().st_size)
                _save(meta)
            if jpg.is_file():
                if _thumb(cid).is_file():
                    jpg.unlink()
                else:
                    shutil.move(str(jpg), str(_thumb(cid)))
            js.unlink()
        except Exception as e:
            _stuck(js.stem, short_error(e), f"(could not move the data of clip {js.stem} yet: {e})")


# ------------------------------------------------------------------ encoding

def _video_filters(src_h, src_fps, kbps):
    """For a bitrate target, shrink resolution/fps so the picture does not fall apart."""
    vf = []
    if kbps is None:
        return vf, None
    if kbps >= 5000:
        max_h = 1080
    elif kbps >= 2000:
        max_h = 720
    elif kbps >= 900:
        max_h = 540
    else:
        max_h = 360
    if src_h and src_h > max_h:
        vf.append(f"scale=-2:{max_h}")
    fps = None
    if kbps < 3000 and src_fps and src_fps > 30.5:
        vf.append("fps=30")
    return vf, fps


def _source_kbps(src, out, ss, dur):
    """The recording's own picture data rate (kbit/s) in the stretch the clip is cut from, or None. Found by copying the
    stretch as it is (instant; Matroska keeps the lead-in from the key frame before it, so size and length belong
    together)."""
    tmp = Path(str(out) + ".src")
    try:
        run_ffmpeg(["-y", "-ss", f"{ss:.4f}", "-i", str(src), "-t", f"{dur:.4f}", "-map", "0:v:0", "-c", "copy",
                    "-f", "matroska", str(tmp)])
        seconds = probe(tmp).get("duration")
        return tmp.stat().st_size * 8 / 1000 / seconds if seconds else None
    except (OSError, RuntimeError):
        return None
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _encode(src, out, ss, dur, quality, info, progress):
    common_in = ["-ss", f"{ss:.4f}", "-i", str(src), "-t", f"{dur:.4f}",
                 "-map", "0:v:0", "-map", "0:a:0?"]
    tail = ["-y", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-movflags", "+faststart",
            "-f", "mp4", str(out)]
    source = _source_kbps(src, out, ss, dur)

    def ceiling(factor):
        return int(max(source, 500) * factor) if source else None

    def by_quality(name):
        crf, factor = QUALITIES[name]
        top = ceiling(factor)
        cap = ["-maxrate", f"{top}k", "-bufsize", f"{top}k"] if top else []
        run_ffmpeg([*common_in, "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), *cap, *tail],
                   total_seconds=dur, on_progress=progress)

    if not quality.startswith("size:"):
        if quality not in QUALITIES:
            raise ClipError(f"unknown quality {quality!r}")
        by_quality(quality)
        return None

    try:
        mb = float(quality.split(":", 1)[1])
    except ValueError:
        raise ClipError("bad size target")
    if mb < 0.5:
        raise ClipError("size target is too small")
    target = mb * 1024 * 1024
    factor = 0.93  # container overhead + rate-control slack
    # "Fit under" is a limit, not a goal: if there is room for the Best clip, that is the clip. Squeeze only if not.
    room = target * 8 / 1000 / max(dur, 0.1) * factor - AUDIO_KBPS
    if source and room >= ceiling(QUALITIES["best"][1]):
        by_quality("best")
        if out.stat().st_size <= target:
            return False
    log_base = Path(str(out) + ".pass")
    for attempt in range(2):
        total_kbps = target * 8 / 1000 / max(dur, 0.1) * factor
        v_kbps = int(total_kbps - AUDIO_KBPS)
        if v_kbps < 100:
            raise ClipError(f"{mb:g} MB is too small for a {dur:.0f} s clip - pick a bigger size or a shorter clip")
        if source:
            v_kbps = min(v_kbps, ceiling(QUALITIES["best"][1]))
        vf, _ = _video_filters(info.get("height"), info.get("fps"), v_kbps)
        vf_args = ["-vf", ",".join(vf)] if vf else []
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{v_kbps}k", "-maxrate", f"{int(v_kbps * 1.4)}k",
               "-bufsize", f"{v_kbps * 2}k", *vf_args, "-passlogfile", str(log_base)]
        try:
            run_ffmpeg([*common_in, *enc, "-pass", "1", "-an", "-f", "null", "-"], total_seconds=dur,
                       on_progress=lambda p: progress(0.4 * p))
            run_ffmpeg([*common_in, *enc, "-pass", "2", *tail], total_seconds=dur,
                       on_progress=lambda p: progress(0.4 + 0.6 * p))
        finally:
            for p in out.parent.iterdir():       # (not glob: it takes [ ] in a name for a pattern)
                if p.name.startswith(log_base.name):
                    try:
                        p.unlink()
                    except OSError:
                        pass
        size = out.stat().st_size
        if size <= target or attempt == 1:
            return size > target  # True = still over the target
        factor *= (target / size) * 0.96  # one retry, aimed a bit lower
    return False


def _thumbnail(clip: Path, jpg: Path, dur: float) -> None:
    try:
        run_ffmpeg(["-ss", f"{dur / 2:.2f}", "-i", str(clip), "-frames:v", "1", "-vf", "scale=320:-2", "-y", str(jpg)])
    except Exception:
        pass


def _run_job(job, cfg, src, game, start, end, name, quality, fps):
    try:
        with _ONE_AT_A_TIME:
            job["state"] = "running"
            log(f"Making a clip of {game.get('id')}: {start:.1f}-{end:.1f} s, quality {quality}.")
            dur = end - start
            half_frame = 0.5 / fps if fps else 0.0
            ss = max(0.0, start - half_frame)
            info = probe(src)
            d = clips_dir(cfg)
            me = game.get("me", {}).get("index")
            players = game.get("players") or []
            champ = players[me]["champion"] if me is not None and me < len(players) else ""
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            base = name or f"{NOT_ALLOWED.sub('', champ)} {stamp}".strip()
            stem, n = base, 2
            while (d / f"{stem}.mp4").exists():
                while utf16_len(f"{base} ({n}).mp4") > name_room(d):       # (a very long name gives up its end for the number)
                    base = base[:-1]
                stem = f"{base} ({n})"
                n += 1
            mp4, cid = d / f"{stem}.mp4", uuid.uuid4().hex[:12]
            part = d / f"{cid}.part"      # (not the name: ffmpeg's helper files make it up to 23 characters longer)
            try:
                over = _encode(src, part, ss, dur, quality, info, lambda p: job.__setitem__("progress", round(p, 3)))
                os.replace(part, mp4)
            finally:
                if part.exists():
                    try:
                        part.unlink()
                    except OSError:
                        pass
            CLIPS_DB.mkdir(parents=True, exist_ok=True)
            _thumbnail(mp4, _thumb(cid), dur)
            meta = {"id": cid, "name": stem, "file": mp4.name, "gameId": game.get("id"), "champion": champ,
                    "createdAt": datetime.now().isoformat(timespec="seconds"),
                    "videoStart": round(start, 3), "videoEnd": round(end, 3), "duration": round(dur, 3),
                    "quality": quality, "bytes": mp4.stat().st_size, "overTarget": bool(over), **_facts(mp4)}
            _save(meta)
            job["clip"] = meta
            job["progress"] = 1.0
            job["state"] = "done"
            log(f"Clip made: {mp4.name} ({meta['bytes'] / 1e6:.1f} MB).")
    except Exception as e:
        job["state"] = "error"
        job["error"] = str(e)
        log("Making the clip failed:\n" + traceback.format_exc().rstrip())


def start_clip(cfg, game_id, start, end, name, quality) -> str:
    """Validate the request and start encoding in a background thread. Returns a job id."""
    if MOVING.is_set():
        raise ClipError("Your videos are being moved to the new folder - make the clip when that is done.")
    if not find_ffmpeg():
        raise ClipError("ffmpeg was not found - restart Voidrec (Quit in its tray menu, then start it again): it installs a copy automatically.")
    name = check_name(name, cfg["clips_dir"])
    lib = library_path(cfg)
    game = find_game(lib, game_id)
    if not game:
        raise ClipError("game not found")
    video, src = game.get("video"), game["_video"]
    if not video:
        raise ClipError("this game has no video")
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        raise ClipError("bad start/end")
    if not (0 <= start < end):
        raise ClipError("the clip must have a positive length")
    if end - start > MAX_CLIP_SECONDS:
        raise ClipError(f"clips are limited to {MAX_CLIP_SECONDS // 60} minutes")
    vdur = video.get("duration")
    if vdur and end > vdur + 1.0:
        raise ClipError("the clip ends after the end of the video")
    quality = str(quality or "balanced")
    if quality not in ("best", "balanced") and not re.fullmatch(r"size:\d+(\.\d+)?", quality):
        raise ClipError("bad quality setting")
    job = {"id": uuid.uuid4().hex[:12], "state": "queued", "progress": 0.0, "error": None, "clip": None,
           "created": time.time()}
    with _LOCK:
        for k in [k for k, j in JOBS.items() if time.time() - j["created"] > 3600]:
            JOBS.pop(k, None)
        JOBS[job["id"]] = job
    threading.Thread(target=_run_job, daemon=True,
                     args=(job, cfg, src, game, start, end, name, quality, video.get("fps"))).start()
    return job["id"]


def job_status(job_id):
    return JOBS.get(job_id)


def busy() -> bool:
    """A clip is being made right now (the app does not restart itself then)."""
    return any(j["state"] in ("queued", "running") for j in list(JOBS.values()))


# ------------------------------------------------------------------ the clip library

def list_clips(cfg) -> list:
    adopt_old_clips(cfg)
    videos = VideoFolder(clips_dir(cfg), CLIPS_DB)
    out = []
    for js in CLIPS_DB.glob("*.json"):
        hit = _locate(js.stem, videos)
        if not hit:
            continue
        meta, mp4 = hit
        meta["bytes"] = mp4.stat().st_size
        meta["hasThumb"] = _thumb(js.stem).is_file()
        out.append(meta)
    out.sort(key=lambda m: m.get("createdAt", ""), reverse=True)
    return out


def rename_clip(cfg, cid: str, name: str) -> dict:
    """Give a clip (and its file) a new name. Returns the updated record."""
    files = clip_files(cfg, cid)
    if not files:
        raise ClipError("clip not found")
    mp4 = files[0]
    stem = check_name(name, mp4.parent)
    if not stem:
        raise BadName("Type a name.")
    new = mp4.with_name(f"{stem}.mp4")
    if new.name != mp4.name:
        if new.exists() and not os.path.samefile(new, mp4):     # (changing only upper/lower case is fine)
            raise BadName(f'There is already a file called "{new.name}".')
        for attempt in range(6):
            try:
                os.rename(mp4, new)
                break
            except OSError as e:
                if attempt == 5:
                    raise ClipError(f"Could not rename it (is the video still open somewhere?): {e.strerror or e}")
                time.sleep(0.4)
    meta = read_json(_record(cid))
    meta.update(id=cid, name=stem, file=new.name)
    _save(meta)
    return meta


def delete_clip(cfg, cid: str, to_bin: bool = True) -> bool:
    """The video goes to the Recycle Bin, and its record stays: restoring the file brings the clip back. to_bin=False (a drive without
    one): both are gone. Raises OSError if that does not work (e.g. it is open somewhere), Declined if Windows asked once more and the
    answer was No."""
    files = clip_files(cfg, cid)
    if not files:
        return False
    mp4, record, thumb = files
    meta = read_json(record)
    meta.update(id=cid, file=mp4.name, bytes=mp4.stat().st_size, deleted=True)
    for attempt in range(5):
        try:
            recycle(mp4) if to_bin else mp4.unlink(missing_ok=True)
            break
        except Declined:                  # (not asked again)
            raise
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.3)
    if to_bin:
        _save(meta)
    else:
        record.unlink(missing_ok=True)
        thumb.unlink(missing_ok=True)
    return True


# ------------------------------------------------------------------ OS helpers

def reveal_command(path) -> str:
    """Explorer's command line that opens the folder with this file selected. The path goes in quotes, always: Explorer
    takes a comma as the end of it ("X:\\Videos, games\\a.mp4" opened This PC instead). (Not SHOpenFolderAndSelectItems:
    with another file manager set up for folders, e.g. File Pilot, it opens that one, cannot select the file and gives up
    after 20 s.)"""
    return f'explorer /select,"{Path(path)}"'


def reveal(path: Path) -> None:
    """Show a file in Explorer (Finder / file manager elsewhere)."""
    path = Path(path)
    if test_desktop("reveal", path):
        return
    if sys.platform.startswith("win"):
        subprocess.Popen(reveal_command(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])


def copy_file_to_clipboard(path: Path) -> None:
    """Put the *file* on the Windows clipboard so it can be pasted straight into Discord/WhatsApp Web."""
    if test_desktop("copy", Path(path)):
        return
    if not sys.platform.startswith("win"):
        raise ClipError("copying a file to the clipboard only works on Windows")
    _set_clipboard_file(str(Path(path).resolve()))


def _set_clipboard_file(path: str) -> None:
    """What Explorer's Copy does (CF_HDROP), done here: starting PowerShell for it took a noticeable moment on every click."""
    import ctypes
    import struct
    from ctypes import wintypes as W
    u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    def fn(dll, name, res, *args):
        f = getattr(dll, name); f.restype, f.argtypes = res, args; return f
    create = fn(u, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
    destroy = fn(u, "DestroyWindow", W.BOOL, W.HWND)
    open_, close = fn(u, "OpenClipboard", W.BOOL, W.HWND), fn(u, "CloseClipboard", W.BOOL)
    empty, put = fn(u, "EmptyClipboard", W.BOOL), fn(u, "SetClipboardData", W.HANDLE, W.UINT, W.HANDLE)
    alloc, free = fn(k, "GlobalAlloc", W.HGLOBAL, W.UINT, ctypes.c_size_t), fn(k, "GlobalFree", W.HGLOBAL, W.HGLOBAL)
    lock, unlock = fn(k, "GlobalLock", W.LPVOID, W.HGLOBAL), fn(k, "GlobalUnlock", W.BOOL, W.HGLOBAL)

    def failed(what):
        e = ctypes.get_last_error()
        log(f"copy file: {what} failed (Windows error {e})")
        return ClipError(f"could not copy: {what} failed (Windows error {e})")

    data = struct.pack("<IiiII", 20, 0, 0, 0, 1) + (path + "\0\0").encode("utf-16-le")   # DROPFILES, then the list of names
    owner = create(0, "STATIC", None, 0, 0, 0, 0, 0, W.HWND(-3), None, None, None)   # message-only: a clipboard needs an owner
    if not owner:
        raise failed("CreateWindowEx")
    try:
        deadline = time.monotonic() + 1
        while not open_(owner):   # another program can have the clipboard open for a moment
            if time.monotonic() > deadline:
                raise failed("OpenClipboard")
            time.sleep(0.02)
        try:
            if not empty():
                raise failed("EmptyClipboard")
            h = alloc(2, len(data))   # GMEM_MOVEABLE
            p = lock(h) if h else None
            if not p:
                if h:
                    free(h)
                raise failed("GlobalAlloc")
            ctypes.memmove(p, data, len(data))
            unlock(h)
            if not put(15, h):   # CF_HDROP; from here the memory is Windows'
                free(h)
                raise failed("SetClipboardData")
        finally:
            close()
    finally:
        destroy(owner)
