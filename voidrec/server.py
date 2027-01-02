"""The viewer's web server: browse recorded games, watch them with a filterable event timeline, make clips, settings.

Runs inside the Voidrec app (voidrec/app.py), next to the recorder; `py viewer.py` runs it on its own.
"""
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

from flask import Flask, Response, abort, jsonify, make_response, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.serving import ThreadedWSGIServer

from voidrec import clips as clipmod
from voidrec import licenses as licensetext
from voidrec import filedrag, icon, icons, install, move, quality, status, update, version, winsys
from voidrec.capture import last_encoder
from voidrec.config import BUNDLE, DATA, ConfigError, load_config, resolve, update_config
from voidrec.ffmpegutil import find_ffmpeg, probe
from voidrec.storage import (GAMES_DB, MOVING, delete_game, find_game, folder_problem, iter_games, library_path, plan_prune,
                            prune, same_folder, save_game, summarize, upgrade_games, usage)
from voidrec.util import log, short_error

WEB = BUNDLE / "web"
app = Flask(__name__, static_folder=str(WEB), static_url_path="/static")


def cfg():
    return load_config()


def err(msg, code=400, **more):
    log(f"Viewer: {request.method} {request.path} was refused ({code}): {msg}")
    return jsonify({"error": msg, **more}), code


# ---------------------------------------------------------------- safety
# This server can delete files and change settings, and any web page you visit could try to talk to
# 127.0.0.1. So: only answer requests addressed to localhost, and require a custom header (which
# other sites cannot send without a CORS preflight that this server never allows) on everything that is not a GET.
# A GET must therefore never change anything, nor look at a place on the PC or the network that the request names (a page could
# have Windows sign in to a server of its own by naming a folder there: "/api/folders" was a GET until Jan 2027). What is
# left is refused to other sites as well, as far as the browser says that it is for one (every current one does).

@app.before_request
def guard():
    c = cfg()["viewer"]
    hosts = {"127.0.0.1", "localhost", "[::1]", str(c["host"])}
    if request.host.rsplit(":", 1)[0] not in hosts and request.host not in hosts:
        abort(403)
    if request.path.startswith("/api/") and request.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
        abort(403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("X-Voidrec") != "1":
            abort(403)
        origin = request.headers.get("Origin")
        if origin and origin.split("://", 1)[-1] not in {request.host}:
            abort(403)


def _folder_not_opening():
    """The folder this request needs, if it cannot be opened, most likely because its drive is not connected: ("games" or
    "clips" - they can be on different drives -, the folder, what is wrong with it: storage.folder_problem)."""
    c = cfg()
    needs = [("clips", c["clips_dir"])] if request.path.startswith("/api/clips") else []
    for what, folder in [*needs, ("games", c["library_dir"])]:
        problem = folder_problem(folder, write=False)
        if problem:
            return what, folder, problem
    return None


_no_folder_logged = 0.0


@app.errorhandler(Exception)
def failed(e):
    global _no_folder_logged
    if isinstance(e, HTTPException):
        return e
    shut = _folder_not_opening() if isinstance(e, OSError) else None
    if shut:
        what, folder, problem = shut
        if time.time() - _no_folder_logged > 600:       # (the page asks again every 10 s)
            _no_folder_logged = time.time()
            log(f"Viewer: the {what} folder cannot be opened: {folder} ({short_error(e)}).")
        if what == "games" and status.snapshot()["recorder"]:
            status.set_folder(folder, problem)          # (the recorder itself only looks now and then: watcher.check_folder)
        why = ". Is its drive connected?" if problem == "drive" else f" ({e.strerror or short_error(e)})."
        return jsonify({"error": f"The {what} folder {folder} cannot be opened{why}", "folder": {"what": what, "problem": problem}}), 503
    if isinstance(e, ConfigError):        # (nothing can be saved over a config.json that somebody is editing)
        return err(str(e), 409)
    log(f"Viewer: {request.method} {request.path} failed:\n" + traceback.format_exc().rstrip())
    return jsonify({"error": "something went wrong - see the log"}), 500


_page_errors = 0


@app.post("/api/log")
def api_log():
    """The page reports what went wrong in it (a script error, a video that does not play)."""
    global _page_errors
    _page_errors += 1
    if _page_errors <= 50:
        log("Viewer page: " + str((request.get_json(silent=True) or {}).get("message"))[:600])
    return jsonify({"ok": True})


@app.after_request
def no_cache(resp):
    if request.path == "/" or request.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


# ---------------------------------------------------------------- pages / config

@app.get("/")
def index():
    return send_from_directory(WEB, "index.html")


@app.get("/licenses")
def licenses():
    return jsonify(licensetext.parts())


@app.get("/favicon.ico")
def favicon():
    resp = Response(icon.favicon(), mimetype="image/x-icon")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


def _status_now() -> dict:
    return status.snapshot() | {"app": "voidrec", "pid": os.getpid(), "version": version.version()}


@app.get("/api/status")
def api_status():
    """What the recorder is doing (state None = this viewer runs without the recorder, e.g. `py viewer.py`)."""
    return jsonify(_status_now())


STATUS_QUIET = 20.0     # seconds: a stream says it is still there at least this often (a closed page is noticed so)


@app.get("/api/status/events")
def api_status_events():
    """The same as /api/status, sent again the moment it changes, for as long as the page keeps this open (an
    "event stream": a game that was just saved shows up at once; the page reconnects by itself after a restart)."""
    def stream():
        yield "retry: 1000\n\n"        # (after a restart, look again within a second)
        seen = None
        while True:
            if status.wait_change(seen, STATUS_QUIET) == seen:
                yield ": still here\n\n"
                continue
            now = _status_now()
            seen = now["seq"]
            yield f"data: {json.dumps(now)}\n\n"
    return Response(stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/api/config")
def api_config():
    c = cfg()
    return jsonify({"seekLead": c["seek_lead_seconds"], "clipBefore": c["clip_before_seconds"],
                    "clipAfter": c["clip_after_seconds"], "ffmpeg": bool(find_ffmpeg())})


# ---------------------------------------------------------------- games

@app.get("/api/games")
def api_games():
    return jsonify([summarize(g) for _, g in iter_games(library_path(cfg()))])


@app.get("/api/storage")
def api_storage():
    return jsonify(usage(cfg()))


MOVING_NOW = "Your videos are being moved to the new folder - try again when that is done."


def _game_or_404(gid):
    game = find_game(library_path(cfg()), gid)
    if not game:
        abort(404)
    return game


# what the page has to know about a video before the browser has loaded it, to draw everything in its final place at once
VIDEO_FACTS = ("fps", "duration", "width", "height")


def _look_at_video(game):
    """For a game recorded before all of VIDEO_FACTS were written down: take them from the video itself, once."""
    gid = game["id"]
    try:
        info = probe(game["_video"], timeout=3)    # (not longer: the page shows the game only when this has answered)
        found = {k: round(info[k], 3) for k in VIDEO_FACTS if info.get(k)}
        if found:
            game = _game_or_404(gid)               # (read again: its Win / Lose may have arrived meanwhile)
            game["video"] = {**game["video"], **found}
            save_game(game)
    except (OSError, subprocess.SubprocessError) as e:
        log(f"Could not note down the length and picture size of the video of {gid} ({short_error(e)}).")
    return game


@app.get("/api/games/<gid>")
def api_game(gid):
    game = _game_or_404(gid)
    v = game.get("video")
    if v and not all(v.get(k) for k in VIDEO_FACTS) and not MOVING.is_set():     # (Windows cannot move a file that is open)
        game = _look_at_video(game)
    game["status"] = summarize(game)["status"]
    return jsonify({k: v for k, v in game.items() if not k.startswith("_")})


@app.delete("/api/games/<gid>")
def api_delete_game(gid):
    if summarize(_game_or_404(gid))["status"] == "recording":
        return err("this game is still being recorded", 409)
    if MOVING.is_set():
        return err(MOVING_NOW, 409)
    lib = library_path(cfg())
    to_bin = winsys.has_bin(lib)
    try:
        freed = delete_game(lib, gid, to_bin=to_bin)
    except winsys.Declined as e:
        log(f"Viewer: {e}.")
        return jsonify({"deleted": None})
    except OSError as e:
        return err(str(e), 409)
    log(f"Deleted game {gid} (by hand, {'to the Recycle Bin' if to_bin else 'for good: there is no Recycle Bin on that drive'}).")
    return jsonify({"deleted": gid, "freedBytes": freed, "bin": to_bin})


@app.get("/api/games/<gid>/video")
def api_video(gid):
    video = _game_or_404(gid)["_video"]
    if not video:
        abort(404)
    return send_file(video, conditional=True)  # conditional => HTTP Range, so seeking works


@app.post("/api/games/<gid>/reveal")
def api_reveal_game(gid):
    target = _game_or_404(gid)["_video"] or library_path(cfg())
    try:
        clipmod.reveal(target)
    except Exception as e:
        return err(f"could not open the folder: {e}", 500)
    return jsonify({"ok": True, "path": str(target)})


@app.get("/api/icon/champion/<path:name>")
def api_champion_icon(name):
    path = icons.champion_icon(name, cfg()["ddragon_url"])
    if not path:
        abort(404)
    resp = send_file(path, mimetype="image/png")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.get("/api/icon/game/<name>")
def api_game_picture(name):
    path = icons.game_picture(name, cfg()["cdragon_url"])
    if not path:
        abort(404)
    resp = send_file(path, mimetype="image/png")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


# ---------------------------------------------------------------- clean-up

@app.get("/api/cleanup/plan")
def api_cleanup_plan():
    plan = plan_prune(cfg())
    return jsonify({"games": plan, "bytes": sum(p["size"] for p in plan)})


@app.post("/api/cleanup")
def api_cleanup():
    if MOVING.is_set():
        return err(MOVING_NOW, 409)
    done = prune(cfg())
    log(f"Clean-up from Settings: deleted {', '.join(d['id'] for d in done) or 'nothing'}.")
    return jsonify({"deleted": len(done), "freedBytes": sum(d["size"] for d in done)})


# ---------------------------------------------------------------- clips

@app.get("/api/clips")
def api_clips():
    return jsonify(clipmod.list_clips(cfg()))


@app.post("/api/clips")
def api_make_clip():
    b = request.get_json(silent=True) or {}
    try:
        jid = clipmod.start_clip(cfg(), b.get("gameId"), b.get("start"), b.get("end"), b.get("name", ""),
                                 b.get("quality", "balanced"))
    except clipmod.BadName as e:
        return err(str(e), field="name")
    except clipmod.ClipError as e:
        return err(str(e))
    return jsonify({"jobId": jid})


@app.get("/api/jobs/<jid>")
def api_job(jid):
    j = clipmod.job_status(jid)
    if not j:
        abort(404)
    return jsonify({k: j[k] for k in ("state", "progress", "error", "clip")})


NO_CLIP = "This clip is not in the clips folder any more."


def _clip_or_404(cid):
    files = clipmod.clip_files(cfg(), cid)
    if not files:
        abort(make_response(*err(NO_CLIP, 404)))
    return files


@app.get("/api/clips/<cid>")
def api_clip(cid):
    """What a clip's window shows. The page asks for it before it plays the clip, so not while the videos are being moved:
    Windows cannot move a file that is open."""
    if MOVING.is_set():
        return err(MOVING_NOW, 409)
    clip = clipmod.clip_info(cfg(), cid)
    return jsonify(clip) if clip else err(NO_CLIP, 404)


@app.get("/api/clips/<cid>/video")
def api_clip_video(cid):
    mp4, _, _ = _clip_or_404(cid)
    return send_file(mp4, conditional=True, download_name=mp4.name)


@app.get("/api/clips/<cid>/thumb")
def api_clip_thumb(cid):
    _, _, jpg = _clip_or_404(cid)
    if not jpg.is_file():
        abort(404)
    return send_file(jpg, conditional=True)


@app.delete("/api/clips/<cid>")
def api_clip_delete(cid):
    _clip_or_404(cid)
    if MOVING.is_set():
        return err(MOVING_NOW, 409)
    c = cfg()
    to_bin = winsys.has_bin(c["clips_dir"])
    try:
        clipmod.delete_clip(c, cid, to_bin)
    except winsys.Declined as e:
        log(f"Viewer: {e}.")
        return jsonify({"deleted": None})
    except OSError as e:
        return err(str(e), 409)
    return jsonify({"deleted": cid, "bin": to_bin})


@app.post("/api/clips/<cid>/rename")
def api_clip_rename(cid):
    _clip_or_404(cid)
    if MOVING.is_set():
        return err(MOVING_NOW, 409)
    b = request.get_json(silent=True) or {}
    try:
        meta = clipmod.rename_clip(cfg(), cid, str(b.get("name") or ""))
    except clipmod.ClipError as e:
        return err(str(e), 409)
    return jsonify(meta)


@app.post("/api/clips/<cid>/reveal")
def api_clip_reveal(cid):
    mp4, _, _ = _clip_or_404(cid)
    try:
        clipmod.reveal(mp4)
    except Exception as e:
        return err(f"could not open the folder: {e}", 500)
    return jsonify({"ok": True, "path": str(mp4)})


@app.post("/api/clips/<cid>/copy")
def api_clip_copy(cid):
    mp4, _, _ = _clip_or_404(cid)
    try:
        clipmod.copy_file_to_clipboard(mp4)
    except clipmod.ClipError as e:
        return err(str(e), 500)
    return jsonify({"ok": True})


@app.post("/api/clips/<cid>/drag")
def api_clip_drag(cid):
    """The clip is being dragged in the window: carry that on as a drag of the file itself (see filedrag.py)."""
    mp4, _, _ = _clip_or_404(cid)
    filedrag.start(mp4)
    return jsonify({"ok": True})


# ---------------------------------------------------------------- settings

_picking = threading.Lock()


@app.post("/api/pick-folder")
def api_pick_folder():
    """Open Windows' folder window on this PC and answer with what was chosen ({"path": null} if nothing was)."""
    b = request.get_json(silent=True) or {}
    if not _picking.acquire(blocking=False):
        return err("a folder window is already open", 409)
    try:
        title = "Choose the clips folder" if b.get("what") == "clips" else "Choose the games folder"
        return jsonify({"path": winsys.pick_folder(str(b.get("start") or ""), title)})
    except OSError as e:
        return err(str(e), 500)
    finally:
        _picking.release()


def _check_writable_dir(path_str, what):
    p = Path(path_str).expanduser()
    if not p.is_absolute():         # (it would be a folder inside Voidrec's own data folder, where nobody looks for videos)
        raise ValueError(f"{what}: type the whole path, with the drive")
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe_file = p / ".voidrec-write-test"
        probe_file.write_text("x")
        probe_file.unlink()
    except OSError as e:
        raise ValueError(f"{what}: cannot write to {p} ({e.strerror or e})")


def _usage(c) -> dict:
    try:
        return usage(c)
    except OSError:
        return usage(c, away=True)


@app.get("/api/settings")
def api_settings_get():
    c = cfg()
    return jsonify({
        "library_dir": c["library_dir"], "problem": folder_problem(c["library_dir"]),
        "clips_dir": "" if c["clips_follow"] else c["clips_dir"],     # "" = the "clips" folder inside the games folder
        "max_games": c["max_games"], "max_total_gb": c["max_total_gb"],
        "last_max_games": c["last_max_games"], "last_max_total_gb": c["last_max_total_gb"],
        "clip_before_seconds": c["clip_before_seconds"], "clip_after_seconds": c["clip_after_seconds"],
        "seek_lead_seconds": c["seek_lead_seconds"],
        "start_with_windows": bool(c["start_with_windows"]),
        "recording": quality.for_settings(c, last_encoder(DATA / "cache")),
        "usage": _usage(c), "ffmpeg": bool(find_ffmpeg()), "move": move.status_now(), "version": version.info(), "canCheck": update.can_check() and bool(update.quit_hook),
        "drives": {"games": move.disk(c["library_dir"]), "clips": move.disk(c["clips_dir"])},
    })


def _typed_folder(v):
    """A folder as typed or pasted in Settings. Explorer's "Copy as path" puts it in quotes (which no folder name can have):
    taken as it was, that was a folder that "cannot be written"."""
    return None if v is None else str(v).strip().strip('"').strip()


def _without_moving(c, lib) -> dict:
    """The settings as they are once `lib` is the games folder and nothing was moved there: nothing can be when the one used until
    now has a problem (storage.folder_problem). The games in that one stay there, and are shown again when it is chosen again."""
    return c | {"library_dir": str(lib), "clips_dir": str(Path(lib) / "clips") if c["clips_follow"] else c["clips_dir"]}


@app.post("/api/folders")
def api_folders():
    """For Settings > Storage while you type or browse: the free space where the folders would be, and what saving them
    would move there. "problem": why the games folder cannot be used; "stay": where games are that cannot be moved.
    (It changes nothing, but it is a POST: it looks at whatever folder it is given, see guard.)"""
    b, c = request.get_json(silent=True) or {}, cfg()
    lib_v, clips_v = _typed_folder(b.get("library_dir")), _typed_folder(b.get("clips_dir"))
    lib, clips = move.targets(c, lib_v or None, clips_v)
    out = {"drives": {"games": move.disk(lib), "clips": move.disk(clips)}, "move": move.status_now(), "plan": None, "stay": None}
    problem = folder_problem(c["library_dir"])
    if same_folder(lib, c["library_dir"]):
        out["problem"] = problem
    else:
        out["problem"] = None if os.path.isdir(lib.anchor) else "drive"      # (no more than that: it is made when it is saved)
        if problem:
            if any(GAMES_DB.glob("*.json")):
                out["stay"] = f"on {os.path.splitdrive(c['library_dir'])[0]}" if problem == "drive" else f"in {c['library_dir']}"
            c = _without_moving(c, lib)
    if not (same_folder(lib, c["library_dir"]) and same_folder(clips, c["clips_dir"])):
        try:
            out["plan"] = move.plan(c, lib_v or None, clips_v)
        except OSError as e:
            out["plan"] = {"error": str(e)}
    return jsonify(out)


@app.get("/api/move")
def api_move():
    return jsonify(move.status_now())


@app.post("/api/settings")
def api_settings_set():
    b = request.get_json(silent=True) or {}
    upd, c = {}, cfg()
    try:
        for key, what in (("library_dir", "Games folder"), ("clips_dir", "Clips folder")):
            if key in b:
                v = _typed_folder(b[key])
                if not v and key == "library_dir":
                    raise ValueError(f"{what} cannot be empty")
                if v and not same_folder(resolve(v), c[key]):       # (the other settings can be saved while its drive is not connected)
                    _check_writable_dir(v, what)
                upd[key] = v
        for key in ("max_games", "last_max_games"):
            if key in b:
                n = int(b[key])
                if not 0 <= n <= 100000:
                    raise ValueError("Max games must be between 0 and 100000")
                upd[key] = n
        for key in ("max_total_gb", "last_max_total_gb"):
            if key in b:
                g = float(b[key])
                if not 0 <= g <= 1e6:
                    raise ValueError("Max size must be 0 or more")
                upd[key] = g
        for key, what in (("clip_before_seconds", "Clip padding"), ("clip_after_seconds", "Clip padding"),
                          ("seek_lead_seconds", "Jump-back time")):
            if key in b:
                v = float(b[key])
                if not 0 <= v <= 120:
                    raise ValueError(f"{what} must be between 0 and 120 seconds")
                upd[key] = v
        for key, choices in (("video_fps", quality.SMOOTHNESS), ("video_quality", [n for n, _ in quality.LEVELS])):
            if key in b:
                if b[key] not in choices:
                    raise ValueError(f"{key} must be one of {', '.join(map(str, choices))}")
                upd[key] = int(b[key])
        if "start_with_windows" in b:
            if not isinstance(b["start_with_windows"], bool):
                raise ValueError("start_with_windows must be true or false")
            upd["start_with_windows"] = b["start_with_windows"]
    except (ValueError, TypeError) as e:
        return err(str(e))
    before = c["start_with_windows"]
    lib = resolve(upd.get("library_dir") or c["library_dir"])
    if not same_folder(lib, c["library_dir"]) and not MOVING.is_set() and folder_problem(c["library_dir"]):
        log(f"The games folder is now {lib}. The one before cannot be used, so what is in it stays there: {c['library_dir']}")
        c = update_config({"library_dir": upd.pop("library_dir")})        # (see _without_moving)
    folders = {k: upd.pop(k) for k in ("library_dir", "clips_dir") if k in upd}
    if folders:
        lib, clips = move.targets(c, folders.get("library_dir"), folders.get("clips_dir"))
        if same_folder(lib, c["library_dir"]) and same_folder(clips, c["clips_dir"]):
            upd.update(folders)                                # (the same folders, maybe written another way)
        elif MOVING.is_set():
            return err(MOVING_NOW, 409)
        else:
            p = move.plan(c, folders.get("library_dir"), folders.get("clips_dir"))
            if not p["games"] and not p["clips"]:
                upd.update(folders)                            # nothing to move: just use the new folders
            else:
                try:
                    move.start(c, folders.get("library_dir"), folders.get("clips_dir"))   # switches them when done
                except move.MoveError as e:
                    return err(str(e), 409)
    log(f"Settings saved: {upd}" + (f" (the folders change once the videos are moved: {folders})" if MOVING.is_set() else ""))
    c = update_config(upd)
    if status.snapshot()["recorder"]:
        status.set_folder(c["library_dir"], folder_problem(c["library_dir"]))      # (the window says so at once)
    if upd.get("start_with_windows", before) != before:
        winsys.sync_autostart(upd["start_with_windows"])
    return api_settings_get()


# ---------------------------------------------------------------- installing

@app.get("/api/install")
def api_install_get():
    """Can this copy be installed, and should the welcome card be shown (a copy that was not installed or declined)."""
    return jsonify(install.state() | {"busy": status.snapshot()["state"] in ("loading", "recording", "saving")})


@app.post("/api/install")
def api_install_set():
    b = request.get_json(silent=True) or {}
    opts = {k: b.get(k) for k in ("startup", "startMenu", "desktop", "deleteOriginal")}
    if not all(isinstance(v, bool) for v in opts.values()):
        return err("the install options must be true or false")
    if status.snapshot()["state"] in ("loading", "recording", "saving") or clipmod.busy() or move.busy() or update.busy():
        return err("Voidrec is busy with a game, a clip or a move of your videos. Install when it is done.", 409)
    try:
        install.perform(opts["startup"], opts["startMenu"], opts["desktop"], opts["deleteOriginal"])
    except install.InstallError as e:
        return err(str(e), 500)
    return jsonify({"ok": True})


@app.post("/api/install/decline")
def api_install_decline():
    install.decline()
    return jsonify({"ok": True})


# ---------------------------------------------------------------- updating

@app.post("/api/update")
def api_update():
    reason = update.start()
    if reason:
        return err(reason, 409)
    return jsonify({"ok": True})


@app.post("/api/update/check")
def api_update_check():
    reason = update.check_now()
    if reason:
        return err(reason, 409)
    return jsonify({"ok": True, "update": status.snapshot().get("update")})


@app.post("/api/update/apply")
def api_update_apply():
    """The launcher has downloaded a newer version itself (after crashes) and asks the app to make way."""
    if not update.quit_hook or not update.PENDING.is_file():
        return err("there is nothing to apply", 409)
    if update.game_on() or (update.idle_hook and not update.idle_hook()):
        return err("busy", 409)
    threading.Timer(0.5, update.quit_hook).start()
    return jsonify({"ok": True})


@app.post("/api/update/page")
def api_update_page():
    update.open_releases()
    return jsonify({"ok": True})


@app.post("/api/quit")
def api_quit():
    """Close Voidrec (the uninstaller asks for it, as does nothing else)."""
    if not install.quit_hook:
        return err("this viewer runs without the app", 409)
    log("Quit (asked by the uninstaller).")
    threading.Timer(0.5, install.quit_hook).start()
    return jsonify({"ok": True})


# ---------------------------------------------------------------- running the server

class _Server(ThreadedWSGIServer):
    """Werkzeug's threaded server, but it refuses a port another program already uses. (By default Python lets a second
    server share the port on Windows, and requests would then go to either one at random.)"""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(c=None):
    """The viewer's server on the configured host/port (raises OSError if the port is taken). Call serve_forever()."""
    c = (c or cfg())["viewer"]
    logging.getLogger("werkzeug").setLevel(logging.WARNING)   # no line per request (video seeking makes many)
    return _Server(c["host"], int(c["port"]), app)


def url(c=None) -> str:
    v = (c or cfg())["viewer"]
    return f"http://{v['host']}:{int(v['port'])}"


def main():
    move.recover()
    try:
        n = upgrade_games(cfg())
        if n:
            print(f"Updated the event data of {n} older game(s).")
    except Exception as e:
        print(f"(could not update older games: {e})")
    c = cfg()
    try:
        srv = make_server(c)
    except OSError as e:
        print(f"Cannot use port {c['viewer']['port']} ({e.strerror or e}). Is Voidrec already running? Open {url(c)}")
        sys.exit(1)
    print(f"Viewer running at {url(c)}  (Ctrl+C to quit)")
    if c["viewer"].get("open_browser", True):
        threading.Timer(1.0, lambda: webbrowser.open(url(c))).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
