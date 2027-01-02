"""The game library: listing, summaries, deleting, automatic clean-up.

The folders you pick in Settings hold only videos: <games folder>/<id>.mp4 and <clips folder>/<name>.mp4. What Voidrec
knows about each one (events, players, thumbnail) is in its own data folder: <data>/library/games/<id>.json and
<data>/library/clips/<id>.json + .jpg. A record names its video file (and its size, so that a video you renamed is
found again). A record whose video is not in the current folder is not shown - and not deleted either: the drive may
just be unplugged, or you may switch the folder back."""
from __future__ import annotations

import errno
import os
import shutil
import threading
import time
from pathlib import Path

from .config import DATA
from .names import game_mode_name
from .util import log, read_json, write_json_atomic
from .winsys import Declined, has_bin, recycle

GAMES_DB = DATA / "library" / "games"
CLIPS_DB = DATA / "library" / "clips"
_cache: dict = {}
_adopting = threading.Lock()
MOVING = threading.Event()     # the videos are being moved to new folders (voidrec/move.py): nothing may be deleted or renamed
STALE_RECORDING_SECONDS = 300  # a game's record is re-saved every 30 s while recording
SIZED_GAMES = 5                # game_sizes: go by this many games (few, so that new recording settings soon count alone)
SIZED_SECONDS = 300            # ... and not by shorter videos (a try in Practice Tool, a remake): mostly loading screen


# Windows did not let us write to a folder: it is not tried again for a minute, whoever asks (the recorder every few seconds, Settings
# at every letter typed there). Its "Controlled folder access" tells the user about every try.
REFUSED_FOR = 60.0
_refused: dict = {}       # folder -> (when that was, what OSError is made of)


def _write_to(folder: Path, action) -> None:
    """Put something into the folder, or make it. Raises OSError if Windows does not let us, for a minute without trying."""
    key = os.path.normcase(os.path.abspath(folder))
    when, error = _refused.pop(key, (0.0, None))
    if error and time.monotonic() - when < REFUSED_FOR:
        _refused[key] = when, error
        raise OSError(*error)
    try:
        action()
    except OSError as e:
        # (not: the drive is full, or not there, or there is a file where a folder should be)
        if e.errno != errno.ENOSPC and next((d.is_dir() for d in (folder, *folder.parents) if d.exists()), False):
            _refused[key] = time.monotonic(), (e.errno, e.strerror, e.filename, getattr(e, "winerror", None))
        raise


def open_folder(folder) -> Path:
    """The folder, made if it is not there. Raises OSError if it cannot be opened (most likely its drive is not connected)."""
    p = Path(folder)
    if not p.is_dir():
        _write_to(p, lambda: p.mkdir(parents=True, exist_ok=True))
    os.scandir(p).close()          # (one that Windows does not let us look into is not an empty one)
    return p


def library_path(cfg) -> Path:
    return open_folder(cfg["library_dir"])


def folder_problem(folder, write=True):
    """Why Voidrec cannot use this folder: "drive" (the drive it is on is not there: not connected, or a network drive that
    does not answer), "folder" (the drive is there, but Windows does not let Voidrec into the folder); None = it can.
    write=False: only whether it can be opened, not whether files can be put into it."""
    try:
        p = open_folder(folder)
        if write:      # (Windows deletes this file itself the moment it is closed: nothing can stay behind in the user's folder)
            f = p / f".voidrec-{os.getpid()}-{threading.get_ident()}"
            _write_to(p, lambda: os.close(os.open(f, os.O_CREAT | os.O_WRONLY | os.O_TEMPORARY)))
        return None
    except OSError as e:
        if e.errno == errno.ENOSPC:
            return None                # (a full drive is another matter: watcher.check_space)
        return "folder" if os.path.isdir(Path(folder).anchor) else "drive"


def plain_name(s) -> bool:
    """A file name with no folder in it (ids come from web requests)."""
    return bool(s) and s not in (".", "..") and s == Path(s).name


def utf16_len(s) -> int:
    """The length of a name or path in Windows' own count: an emoji is two."""
    return len(str(s).encode("utf-16-le", "surrogatepass")) // 2


def name_room(folder) -> int:
    """How long the name of a file in this folder can be, with its extension: the whole path at most 259 characters. A PC can be
    set up for longer ones, but Explorer and many programs that are given a clip still cannot open them. (A folder that leaves
    no room for a name at all is in use on such a PC: then the limit is a file name's own.)"""
    room = 259 - utf16_len(folder) - 1
    return min(room, 255) if room >= 40 else 255


def same_folder(a, b) -> bool:
    return bool(a) and bool(b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def named_videos(records: Path) -> dict:
    """{file name in small letters: the id of its record} of all videos in GAMES_DB or CLIPS_DB that were not deleted."""
    out = {}
    for p in records.glob("*.json"):
        try:
            r = read_json(p)
            if not r.get("deleted"):
                out[((r.get("video") or r).get("file") or "").lower()] = p.stem
        except (OSError, ValueError, AttributeError):
            continue                  # (being written right now, or damaged)
    return out


class VideoFolder:
    """Finds records' videos in one folder, also after a file was renamed there: a file of the same size that no other record
    has. (Two clips made of the same seconds are the same size to the byte. Until Jan 2027 both were then taken for one file, and
    the other one had no record any more.)"""

    def __init__(self, folder: Path, records: Path):
        """records: the folder with the records of all videos of this kind (GAMES_DB or CLIPS_DB)."""
        self.folder, self.records = Path(folder), Path(records)
        self._sizes = self._taken = None

    def find(self, name: str, size=None, exact=False):
        """exact: only the file of that name with that size, and no search under other names (for a video that was
        deleted in Voidrec: it is back when the Recycle Bin restores it, to its own name)."""
        if name:
            f = self.folder / name
            if f.is_file() and not (exact and size and f.stat().st_size != size) and not (exact and not self._take(name)):
                return f
        if not size or exact:
            return None
        if self._sizes is None:
            self._sizes = {}
            try:
                for e in os.scandir(self.folder):
                    if e.name.lower().endswith(".mp4") and e.is_file():
                        self._sizes.setdefault(e.stat().st_size, []).append(e.name)
            except OSError:
                pass
        hit = next((n for n in self._sizes.get(size, ()) if self._take(n)), None)
        return self.folder / hit if hit else None

    def _take(self, name: str) -> bool:
        """Is this file nobody's yet? Then it is now the one's who asked."""
        if self._taken is None:       # (only read when it matters, which is rare: a video that was renamed or deleted)
            self._taken = set(named_videos(self.records))
        if name.lower() in self._taken:
            return False
        self._taken.add(name.lower())
        return True


# ------------------------------------------------------------------ game records

def game_record_path(gid: str) -> Path:
    return GAMES_DB / f"{gid}.json"


def save_game(game: dict) -> None:
    GAMES_DB.mkdir(parents=True, exist_ok=True)
    path = game_record_path(game["id"])
    write_json_atomic(path, {k: v for k, v in game.items() if not k.startswith("_")})
    _cache.pop(str(path), None)      # (saved twice within a few ms, both have the same time: the second would not be noticed)


def _load_game(path: Path) -> dict:
    mtime = path.stat().st_mtime
    hit = _cache.get(str(path))
    if not hit or hit[0] != mtime:
        hit = (mtime, read_json(path))
        _cache[str(path)] = hit
    return {**hit[1], "id": path.stem, "_mtime": mtime}


def _locate(game: dict, videos: VideoFolder) -> bool:
    """Does this game belong to the folder? Sets game["_video"] (the video's path, or None)."""
    v = game.get("video")
    if not v:
        game["_video"] = None
        return same_folder(game.get("folder"), videos.folder)
    f = videos.find(v.get("file"), v.get("size"), exact=game.get("deleted"))
    if f is None:
        return False
    game["_video"] = f
    restored = game.pop("deleted", False)       # back from the Recycle Bin
    if f != videos.folder / v["file"] or restored:      # renamed: remember the new name
        if f != videos.folder / v["file"]:
            game["video"] = {**v, "file": f.name}
        try:
            save_game(game)
        except OSError:
            pass
    return True


def iter_games(lib: Path):
    """Yield (id, game_dict) of the games in this folder, newest first. Ids start with the timestamp."""
    lib = Path(lib)
    adopt_old_games(lib)
    videos = VideoFolder(lib, GAMES_DB)
    for p in sorted(GAMES_DB.glob("*.json"), reverse=True):
        try:
            game = _load_game(p)
            if _locate(game, videos):
                yield p.stem, game
        except Exception:
            continue  # being written right now, or damaged - skip it


def find_game(lib: Path, gid: str):
    """The game `gid` of this folder (with "_video": its video file, or None), or None."""
    if not plain_name(gid):
        return None
    try:
        game = _load_game(game_record_path(gid))
    except Exception:
        return None
    return game if _locate(game, VideoFolder(lib, GAMES_DB)) else None


def adopt_old_games(lib: Path) -> None:
    """Games saved by earlier versions are a folder each, with game.json and video.mp4 in it. Move the data to Voidrec's
    data folder and the video to <games folder>/<id>.mp4. Safe to interrupt, and retried while a video is in use."""
    try:
        old = [d for d in lib.iterdir() if d.is_dir() and (d / "game.json").is_file()]
    except OSError:
        return
    if not old:
        return
    with _adopting:
        for d in old:
            try:
                _adopt_game(lib, d)
            except Exception as e:
                log(f"(could not move the data of {d.name} yet: {e})")


def _adopt_game(lib: Path, d: Path) -> None:
    gj = d / "game.json"
    if not gj.is_file():
        return
    gid, record, mtime = d.name, game_record_path(d.name), gj.stat().st_mtime
    game = read_json(record if record.is_file() else gj)
    if "events" not in game and "players" not in game:
        return          # some other program's game.json
    game.update(id=gid, folder=str(lib))
    v = game.get("video")
    src = dest = None
    if v:
        src, dest = d / Path(v.get("file") or "video.mp4").name, lib / f"{gid}.mp4"
        if not src.is_file() and dest.is_file():
            v = {**v, "file": dest.name}                 # moved before, then interrupted
        else:
            v = {**v, "file": f"{gid}/{src.name}"}      # where it is now
        f = lib / v["file"]
        v["size"] = f.stat().st_size if f.is_file() else v.get("size")
        game["video"] = v

    def save():
        save_game(game)
        os.utime(record, (mtime, mtime))   # (how old an unfinished recording is must not change)

    save()
    if v and src.is_file():
        if dest.exists():
            return
        os.rename(src, dest)               # fails while the video is open: tried again next time
        game["video"] = {**v, "file": dest.name}
        save()
    gj.unlink()
    try:
        d.rmdir()                          # only if nothing else is in it (e.g. a raw recording)
    except OSError:
        pass


def video_size(game: dict) -> int:
    try:
        return game["_video"].stat().st_size if game.get("_video") else 0
    except OSError:
        return 0


def folder_size(d: Path) -> int:
    total = 0
    try:
        for e in os.scandir(d):
            if e.is_file(follow_symlinks=False):
                total += e.stat().st_size
    except OSError:
        pass
    return total


def live_status(game: dict) -> str:
    st = game.get("status")
    if st == "recording" and time.time() - game.get("_mtime", time.time()) > STALE_RECORDING_SECONDS:
        return "interrupted"
    return st or "complete"


def summarize(game: dict) -> dict:
    players = game.get("players") or []
    me_i = (game.get("me") or {}).get("index")
    me = players[me_i] if me_i is not None and me_i < len(players) else None
    sc = (me or {}).get("scores") or {}
    kda = f"{sc.get('kills', 0)}/{sc.get('deaths', 0)}/{sc.get('assists', 0)}" if sc else None
    multis = [m for m in game.get("markers", []) if m["type"] == "kill" and m.get("tier")]
    best = max(multis, key=lambda m: m["tier"], default=None)
    return {
        "id": game["id"],
        "status": live_status(game),
        "startedAt": game.get("startedAt"),
        "mode": game_mode_name(game.get("gameMode")),   # readable name ("KIWI" -> "ARAM Mayhem")
        "modeCode": game.get("gameMode"),
        "duration": game.get("duration"),
        "result": game.get("result"),
        "champion": me["champion"] if me else None,
        "kda": kda,
        "hasVideo": bool(game.get("video")),
        "sizeBytes": video_size(game),
        "pentas": sum(1 for m in multis if m["tier"] >= 5),
        "bestTier": best["tier"] if best else 0,
        "bestLabel": best["label"].split(": ")[-1] if best else None,   # "Kai'Sa: Penta Kill" -> "Penta Kill"
    }


# ------------------------------------------------------------------ changing the library

def delete_game(lib: Path, gid: str, to_bin: bool = False) -> int:
    """Delete a game; returns the size of its video. Retries because Windows locks files that are playing.

    to_bin (deleting by hand): the video goes to the Recycle Bin and the game's data stays, marked as deleted, so that
    restoring the file brings the game back. Otherwise (automatic clean-up, which is there to free space; a drive without a
    Recycle Bin) both are gone. Raises Declined if Windows asked once more, and the answer was No."""
    game = find_game(lib, gid)
    if not game:
        raise FileNotFoundError(gid)
    size, video = video_size(game), game["_video"]
    record = game_record_path(gid)
    # still in an old game folder (not moved out yet): the folder goes as a whole
    old_folder = bool(video) and video.parent.name == gid and not same_folder(video.parent, lib)
    last = None
    for _ in range(6):
        try:
            if to_bin and video:
                recycle(video.parent if old_folder else video)
                mtime = record.stat().st_mtime
                game["video"] = {**game["video"], "size": size}
                game["deleted"] = True
                save_game(game)
                os.utime(record, (mtime, mtime))   # (how old an unfinished recording is must not change)
            else:
                if video:
                    video.unlink(missing_ok=True)
                record.unlink(missing_ok=True)
                if old_folder:
                    shutil.rmtree(video.parent, ignore_errors=True)
            _cache.pop(str(record), None)
            return size
        except Declined:                  # (not asked again)
            raise
        except OSError as e:
            last = e
            time.sleep(0.4)
    raise OSError(f"could not delete {gid} (is the video still open somewhere?): {last}")


def game_sizes() -> tuple:
    """What games really take on this PC: (bytes an hour, bytes the next one may need), or (None, 0) without any to go by.
    It depends on the size the game is played at, the recording settings and the graphics card, so it is taken from the last
    SIZED_GAMES with a video - also deleted ones, whose records keep the size. The next one may need twice what the biggest
    of them takes: until a game is saved it is on the drive twice, as the recording and as the video joined from it."""
    seen = []
    for p in sorted(GAMES_DB.glob("*.json"), reverse=True):     # (ids start with the time: newest first)
        try:
            v = _load_game(p).get("video") or {}
        except Exception:
            continue  # being written right now, or damaged - skip it
        if v.get("size") and (v.get("duration") or 0) >= SIZED_SECONDS:
            seen.append((v["size"], v["duration"]))
            if len(seen) == SIZED_GAMES:
                break
    if not seen:
        return None, 0
    return sum(size for size, _ in seen) / sum(seconds for _, seconds in seen) * 3600, 2 * max(size for size, _ in seen)


def usage(cfg, away=False) -> dict:
    """away: the games folder cannot be opened, so what is in it is not known (Settings opens all the same)."""
    lib = Path(cfg["library_dir"]) if away else library_path(cfg)
    games = [] if away else list(iter_games(lib))
    used = sum(video_size(g) for _, g in games)
    try:
        du = shutil.disk_usage(lib)
        free, total = du.free, du.total
    except OSError:
        free = total = None
    clips = Path(cfg["clips_dir"])
    clips_bytes = folder_size(clips) if clips.is_dir() else 0
    per_hour, next_game = game_sizes()
    return {"library": str(lib), "games": len(games), "usedBytes": used, "clipsDir": str(clips),
            "bin": {"games": has_bin(lib), "clips": has_bin(clips)},
            "clipsBytes": clips_bytes, "freeBytes": free, "totalBytes": total,
            "maxGames": cfg.get("max_games", 0), "maxGb": cfg.get("max_total_gb", 0),
            "bytesPerHour": per_hour, "nextGameBytes": next_game, "away": away}


def plan_prune(cfg, protect=()) -> list:
    """Which games the limits in the config would delete, oldest first. Never touches the newest game,
    a game that is still being recorded, or anything in `protect`. If both limits are set (config.json only;
    the viewer sets one), whichever is exceeded first triggers deletion."""
    lib = library_path(cfg)
    max_games = int(cfg.get("max_games") or 0)
    max_bytes = float(cfg.get("max_total_gb") or 0) * 1e9
    if not max_games and not max_bytes:
        return []
    games = list(iter_games(lib))  # newest first
    if not games:
        return []
    rows = [{"id": gid, "size": video_size(g), "live": live_status(g) == "recording",
             "champion": summarize(g)["champion"]} for gid, g in games]
    newest = rows[0]["id"]
    total = sum(r["size"] for r in rows)
    count = len(rows)
    victims = []
    for r in reversed(rows):  # oldest first
        over_count = max_games and count > max_games
        over_size = max_bytes and total > max_bytes
        if not (over_count or over_size):
            break
        if r["live"] or r["id"] == newest or r["id"] in protect:
            continue
        victims.append(r)
        count -= 1
        total -= r["size"]
    return victims


def prune(cfg, protect=()) -> list:
    done = []
    lib = library_path(cfg)
    todo = plan_prune(cfg, protect)
    if todo and MOVING.is_set():      # (the move has every video on its list: without one of them it would fail, and undo everything)
        log(f"No clean-up while the videos are being moved to another folder: {len(todo)} old game(s) stay until after the next game.")
        return done
    for v in todo:
        try:
            delete_game(lib, v["id"])
            done.append(v)
        except OSError:
            continue
    return done


def upgrade_games(cfg) -> int:
    """Re-run the analyzers on games analysed by an older version (e.g. to get readable monster names)."""
    from .analyzers import ANALYSIS_VERSION, run_all
    lib = library_path(cfg)
    n = 0
    for _, game in list(iter_games(lib)):
        if game.get("status") != "complete" or game.get("analysisVersion", 1) >= ANALYSIS_VERSION:
            continue
        try:
            game["markers"] = run_all(game, cfg)
            game["analysisVersion"] = ANALYSIS_VERSION
            save_game(game)
            n += 1
        except Exception:
            continue
    return n
