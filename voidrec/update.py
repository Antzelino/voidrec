"""Updates of the packaged voidrec.exe, from the Releases page of Voidrec on GitHub.

The app looks shortly after it starts and then once a day, says so when there is a newer release, and on a click:
    1. downloads it as <name>.new.exe beside the running exe, checks its size and SHA-256,
    2. runs it once with --selfcheck (it shows that it starts and that its parts are inside), and exits with EXIT_UPDATE;
    3. the launcher (still holding its lock) renames the running exe to <name>.exe.old, the new one to its place and starts it.
The old exe and a note (swapped.json) stay until the new one has run for PROBATION seconds. If it keeps stopping before
that, the old one is put back. Whatever fails, a Voidrec that works is left, and the log says what happened.
Only voidrec.exe updates itself: a checkout run from source never looks. Games and settings are never touched.

Standard library only (the launcher uses it). Tests: VOIDREC_TEST_UPDATE_URL names a stand-in for the Releases page on
127.0.0.1 (under the test runner nothing is looked up without it), VOIDREC_TEST_EXE the file that stands in for
voidrec.exe when run from source, VOIDREC_TEST_SELFCHECK a script run instead of its --selfcheck, VOIDREC_TEST_GAME_FILE a
file whose being there means "a game is on", VOIDREC_TEST_UPDATE_DELAY / _UPDATE_EVERY / _PROBATION / _SELFCHECK_PATIENCE (seconds), and
VOIDREC_TEST_CRASH_SIZE: a Voidrec whose program file has this many bytes stops at once."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from . import status
from .config import BUNDLE, CONFIG_PATH, DATA, FROZEN
from .util import log, short_error, test_desktop, write_json_atomic
from .version import version

PAGE = "https://github.com/Antzelino/voidrec/releases"
EXIT_UPDATE = 77                  # the app's way to tell the launcher: put the downloaded copy in place
STATE = DATA / "cache" / "update"
PENDING = STATE / "pending.json"  # app -> launcher: which downloaded file is to replace which
MARKER = STATE / "swapped.json"   # a new copy is on probation; the old one is kept
FAILED = STATE / "failed.json"    # why the last update did not work, for the app that runs afterwards
NOTIFIED = STATE / "notified"     # the version the notification was last shown for
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

FIRST_CHECK = 20.0                # seconds after the start
CHECK_EVERY = float(os.environ.get("VOIDREC_TEST_UPDATE_EVERY") or 24 * 3600)
RETRY_AFTER = 3600.0              # after a look that failed (no internet yet)
PROBATION = float(os.environ.get("VOIDREC_TEST_PROBATION") or 300.0)
ROLLBACK_CRASHES = 3
RENAME_PATIENCE = 60.0            # (an antivirus program may hold a new file for a while)
SELFCHECK_PATIENCE = 180.0
MAX_SIZE = 400_000_000

# set by the app
quit_hook = None                  # makes the app exit with EXIT_UPDATE
idle_hook = None                  # False while restarting would lose something

_working = threading.Lock()       # one update at a time


class UpdateError(Exception):
    """Something the user can be told in plain words."""


class Postponed(UpdateError):
    """Not a failure: now is not the moment (a game, a clip). The update stays on offer."""


# ------------------------------------------------------------------ where things are

def _test_url():
    url = os.environ.get("VOIDREC_TEST_UPDATE_URL")
    if url and urllib.parse.urlsplit(url).hostname == "127.0.0.1":
        return url.rstrip("/")
    return None


def base_url() -> str:
    return _test_url() or PAGE


def enabled() -> bool:
    """Does this copy update itself?"""
    if _test_url():
        return FROZEN or bool(os.environ.get("VOIDREC_TEST_EXE"))
    return FROZEN and not os.environ.get("VOIDREC_TEST_DESKTOP_LOG")     # (the tests never go to the internet)


def target() -> Path:
    """The program file an update replaces: the running voidrec.exe, wherever it is and whatever it is called."""
    if FROZEN:
        return Path(sys.executable).resolve()
    return Path(os.environ.get("VOIDREC_TEST_EXE") or sys.executable).resolve()


def new_path(exe: Path) -> Path:
    return exe.with_name(exe.stem + ".new.exe")


def old_path(exe: Path) -> Path:
    return exe.with_name(exe.name + ".old")


def bad_path(exe: Path) -> Path:
    return exe.with_name(exe.stem + ".bad.exe")


def _same(a, b) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _read(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, data)


def _drop(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as e:
        log(f"Update: could not remove {path.name} yet ({e}).")


def number(v) -> int | None:
    """N of the version "0.N" ("+" = built from changed files, ignored)."""
    m = re.fullmatch(r"0\.(\d+)\+?", str(v or ""))
    return int(m[1]) if m else None


def game_on() -> bool:
    fake = os.environ.get("VOIDREC_TEST_GAME_FILE")
    if fake and os.path.exists(fake):
        return True
    if status.snapshot()["state"] in ("loading", "recording", "saving"):
        return True
    try:
        from . import proc
        return proc.available() and proc.game_running()
    except Exception as e:
        log(f"Update: could not tell whether a game is running ({short_error(e)}).")
        return False


def _busy_reason() -> str | None:
    """Why not to restart Voidrec now, or None."""
    if game_on():
        return "A game is on. Update when it is over."
    if idle_hook and not idle_hook():
        return "Voidrec is busy (a clip being made, or your videos being moved). Update when it is done."
    return None


def busy() -> bool:
    """An update is being downloaded or tried out."""
    return _working.locked()


# ------------------------------------------------------------------ looking

def _open(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": "Voidrec", "Cache-Control": "no-cache"})
    if not url.startswith("https:"):
        return urllib.request.urlopen(req, timeout=timeout)
    import ssl
    context = ssl.create_default_context()      # Windows' own certificates...
    try:
        import certifi                          # ...and, where there is it, a list of them: a new PC may lack one in Windows' store
        context.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return urllib.request.urlopen(req, timeout=timeout, context=context)


def fetch_latest(timeout: float = 20.0) -> dict | None:
    """What the newest release says about itself: {"version", "size", "sha256"}; None = there is no release yet.
    Raises UpdateError when it cannot be told."""
    url = base_url() + "/latest/download/latest.json"
    try:
        with _open(url, timeout) as r:
            data = json.loads(r.read(100_000).decode("utf-8-sig"))
        info = {"version": str(data["version"]), "size": int(data["size"]), "sha256": str(data["sha256"]).lower()}
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise UpdateError(f"GitHub answered with error {e.code}.")
    except (ValueError, KeyError, TypeError):
        raise UpdateError("The release's description (latest.json) cannot be read.")
    except Exception as e:
        log(f"Update: {url} could not be read ({short_error(e)}).")
        raise UpdateError("GitHub could not be reached.")
    if number(info["version"]) is None or not 0 < info["size"] <= MAX_SIZE or not re.fullmatch(r"[0-9a-f]{64}", info["sha256"]):
        raise UpdateError("The release's description (latest.json) is not right.")
    return info


def newer(info: dict | None) -> bool:
    mine = number(version())
    return bool(info) and mine is not None and number(info["version"]) > mine


_said = None      # what the log was last told about looking (it is not told the same every day)


def _say_once(text: str) -> None:
    global _said
    if text != _said:
        _said = text
        log(text)


_looking = threading.Lock()      # one look at a time (the daily one and "Check for updates")
_problem = ""                    # why the last look failed


def can_check() -> bool:
    return enabled() and number(version()) is not None


def check_now() -> str | None:
    """The click on "Check for updates": look right away. Returns why it could not, or None (the status says what was found)."""
    if not can_check():
        return "This copy of Voidrec does not update itself."
    if game_on():
        return "A game is on. Check again when it is over."
    return None if check(notify=False) else _problem      # (no notification: the user is looking)


def check(notify: bool = True) -> bool:
    """Look once, and show what was found. False = could not look (try again sooner)."""
    with _looking:
        return _check(notify)


def _check(notify: bool) -> bool:
    global _problem
    if number(version()) is None:
        _say_once(f"Update: this Voidrec does not know its own version ({version()}), so it does not look for newer ones.")
        return True
    try:
        info = fetch_latest()
    except UpdateError as e:
        _problem = str(e)
        _say_once(f"Update: could not look for a newer version: {e}")
        return False
    if busy():
        return True
    if info is None:
        _say_once("Update: there is no release yet.")
        status.set_update(None)
        return True
    if not newer(info):
        _say_once(f"Update: up to date (v{version()}, newest release v{info['version']}).")
        status.set_update({"state": "current"})
        return True
    v = info["version"]
    _say_once(f"Update: v{v} is available (this is v{version()}).")
    shown = status.snapshot().get("update") or {}
    if not (shown.get("state") == "failed" and shown.get("version") == v):
        status.set_update({"state": "available", "version": v})
    try:
        told = NOTIFIED.read_text(encoding="utf-8").strip()
    except OSError:
        told = ""
    if told != v:
        if notify:
            status.notify("Voidrec: a new version is available", f"v{v}. Click to open Voidrec, then press Update.")
        try:
            NOTIFIED.parent.mkdir(parents=True, exist_ok=True)
            NOTIFIED.write_text(v, encoding="utf-8")
        except OSError as e:
            log(f"Update: could not remember that the notification was shown ({e}).")
    return True


def watch(stop: threading.Event) -> None:
    """The app's thread that looks: shortly after the start, then daily - never while a game is on."""
    if not enabled():
        return
    due = time.time() + float(os.environ.get("VOIDREC_TEST_UPDATE_DELAY") or FIRST_CHECK)
    waiting_said = False
    while not stop.wait(min(max(due - time.time(), 0.2), 60.0)):
        if time.time() < due:
            continue
        if game_on():
            if not waiting_said:
                log("Update: a game is on - looking for a newer version after it.")
                waiting_said = True
            due = time.time() + 60.0
            continue
        waiting_said = False
        try:
            ok = check()
        except Exception as e:
            log(f"Update: looking for a newer version failed ({short_error(e)}).")
            ok = False
        due = time.time() + (CHECK_EVERY if ok else min(RETRY_AFTER, CHECK_EVERY))


def open_releases() -> None:
    """The Releases page in the user's own browser: the way to get a new version by hand."""
    url = PAGE + "/latest"
    if test_desktop("open-releases", url):
        return
    try:
        webbrowser.open(url)
    except Exception as e:
        log(f"Update: could not open {url} ({short_error(e)}).")


# ------------------------------------------------------------------ downloading and trying out

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _matches(path: Path, info: dict) -> bool:
    try:
        return path.stat().st_size == info["size"] and _sha256(path) == info["sha256"]
    except OSError:
        return False


def download(info: dict, dest: Path, progress=None) -> None:
    """The release's voidrec.exe into dest, complete and as latest.json describes it, or not at all."""
    if _matches(dest, info):
        log(f"Update: {dest.name} is already downloaded.")
        return
    url = f"{base_url()}/download/v{info['version'].rstrip('+')}/voidrec.exe"
    log(f"Update: downloading {url} ({info['size'] / 1e6:.0f} MB) to {dest}.")
    try:
        out = open(dest, "wb")     # (first: a folder that cannot be written is found before anything is downloaded)
    except OSError as e:
        log(f"Update: cannot write {dest} ({e}).")
        raise UpdateError(f"Voidrec cannot write in its own folder ({dest.parent}).")
    good = False
    try:
        with out, _open(url, 60.0) as r:
            got, looked = 0, time.monotonic()
            while True:
                block = r.read(1 << 16)
                if not block:
                    break
                got += len(block)
                if got > info["size"]:
                    break
                try:
                    out.write(block)
                except OSError as e:
                    raise UpdateError(f"Could not save the download ({e.strerror or e}).")
                if time.monotonic() - looked >= 1.0:
                    looked = time.monotonic()
                    if game_on():
                        raise Postponed("A game started, so the update was stopped. Try again after it.")
                if progress:
                    progress(got / info["size"])
        if got != info["size"]:
            raise UpdateError(f"The download is incomplete or wrong ({got} of {info['size']} bytes).")
        if _sha256(dest) != info["sha256"]:
            raise UpdateError("The downloaded file is damaged (its checksum does not match).")
        good = True
    except UpdateError:
        raise
    except Exception as e:
        log(f"Update: the download failed ({short_error(e)}).")
        raise UpdateError("The download failed.")
    finally:
        if not good:
            _drop(dest)


def _end_tree(p: subprocess.Popen) -> None:
    """End a self-check that hangs, with everything it started (killing a one-file exe alone leaves its program running)."""
    if sys.platform.startswith("win"):
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, creationflags=NOWIN, timeout=30)
    else:
        p.kill()
    p.wait(30)


def try_out(exe: Path) -> None:
    """Run the downloaded exe with --selfcheck: in a data folder of its own (with a copy of the settings), so it changes
    nothing. Raises UpdateError if it does not say that it is fine."""
    script = os.environ.get("VOIDREC_TEST_SELFCHECK")
    cmd = [sys.executable, script, str(exe)] if script and not FROZEN else [str(exe), "--selfcheck"]
    home = Path(tempfile.mkdtemp(prefix="voidrec-selfcheck-"))
    try:
        if CONFIG_PATH.is_file():
            shutil.copy2(CONFIG_PATH, home / "config.json")
        env = {**os.environ, "VOIDREC_DATA": str(home), "PYINSTALLER_RESET_ENVIRONMENT": "1", "PYTHONUTF8": "1"}
        out_file = home / "selfcheck.txt"
        with open(out_file, "wb") as out:
            p = subprocess.Popen(cmd, env=env, cwd=str(exe.parent), stdin=subprocess.DEVNULL, stdout=out,
                                 stderr=subprocess.STDOUT, creationflags=NOWIN)
            try:
                code = p.wait(float(os.environ.get("VOIDREC_TEST_SELFCHECK_PATIENCE") or SELFCHECK_PATIENCE))
            except subprocess.TimeoutExpired:
                log("Update: the new version's self-check does not finish - ending it.")
                _end_tree(p)
                code = None
        said = out_file.read_text(encoding="utf-8", errors="replace").strip()
        if code != 0 or "voidrec-selfcheck ok" not in said:
            log(f"Update: the new version failed its self-check (exit code {code}):\n{said[-2000:]}")
            raise UpdateError("The new version does not run on this PC, so it was not installed.")
        log(f"Update: the new version passed its self-check ({said.splitlines()[-1]}).")
    except OSError as e:
        log(f"Update: the new version could not be started ({e}).")
        raise UpdateError("The new version could not be started (an antivirus program may have blocked it).")
    finally:
        shutil.rmtree(home, ignore_errors=True)


def prepare(info: dict, progress=None, trying=None) -> None:
    """Download and try out the release, and leave the note for the launcher. Raises UpdateError."""
    exe = target()
    if not exe.is_file():
        raise UpdateError("Voidrec's program file is not where it was. Quit Voidrec and start it again.")
    new = new_path(exe)
    download(info, new, progress)
    if game_on():
        raise Postponed("A game started, so nothing was changed. Try again after it.")
    if trying:
        trying()
    try:
        try_out(new)
    except UpdateError:
        _drop(new)
        raise
    try:
        _write(PENDING, {"target": str(exe), "new": str(new), "version": info["version"], "size": info["size"], "sha256": info["sha256"]})
    except OSError as e:
        log(f"Update: could not write {PENDING} ({e}).")
        raise UpdateError("Voidrec could not write in its data folder.")


def _fail(v, message: str) -> None:
    log(f"Update to v{v} did not happen: {message}")
    status.set_update({"state": "failed", "version": v, "error": message})
    status.notify("Voidrec: the update did not work", f"{message} Voidrec goes on as before.", "warning")


def start() -> str | None:
    """The click on "Update": returns why not, or None and the update goes on in the background."""
    if not enabled() or not quit_hook:
        return "This copy of Voidrec does not update itself."
    now = status.snapshot().get("update") or {}
    if now.get("state") not in ("available", "failed"):
        return "There is no newer version to install." if not busy() else "The update is already on its way."
    reason = _busy_reason()
    if reason:
        return reason
    if not _working.acquire(blocking=False):
        return "The update is already on its way."
    status.set_update({"state": "downloading", "version": now["version"], "percent": 0})
    threading.Thread(target=_work, args=(now["version"],), daemon=True, name="update").start()
    return None


def _work(v: str) -> None:
    shown = [0]

    def progress(frac):
        percent = int(frac * 20) * 5
        if percent != shown[0]:
            shown[0] = percent
            status.set_update({"state": "downloading", "version": v, "percent": percent})
    try:
        info = fetch_latest()           # (there may be an even newer one by now)
        if not newer(info):
            raise UpdateError("That release is not there any more.")
        v = info["version"]
        prepare(info, progress, lambda: status.set_update({"state": "checking", "version": v}))
        reason = _busy_reason()
        if reason:
            _drop(PENDING)
            raise Postponed(reason)
        status.set_update({"state": "restarting", "version": v})
        log(f"Update: restarting to put v{v} in place.")
        quit_hook()
    except Postponed as e:
        log(f"Update to v{v} put off: {e}")
        status.set_update({"state": "available", "version": v})
    except UpdateError as e:
        _fail(v, str(e))
    except Exception as e:
        _fail(v, f"Something went wrong ({short_error(e)}).")
    finally:
        _working.release()


# ------------------------------------------------------------------ at the app's start

def app_started() -> None:
    """Say what became of the last update, and remove what it left behind."""
    if not (FROZEN or os.environ.get("VOIDREC_TEST_EXE")):
        return
    exe = target()
    left = [bad_path(exe)]
    # (a fresh download stays: after repeated crashes the launcher may be fetching one while the app starts again)
    try:
        if time.time() - new_path(exe).stat().st_mtime > 3600:
            left.append(new_path(exe))
    except OSError:
        pass
    marker = probation()
    if not marker:
        left.append(old_path(exe))
    elif not marker.get("told"):
        # (an update started from the tray would otherwise end without a word)
        status.notify("Voidrec was updated", f"This is now v{marker.get('version')}.")
        try:
            _write(MARKER, {**marker, "told": True})
        except OSError as e:
            log(f"Update: could not write {MARKER} ({e}).")
    for f in left:
        if f.exists():
            _drop(f)
    failed = _read(FAILED)
    if failed:
        _drop(FAILED)
        _fail(failed.get("version"), str(failed.get("why")))


def stop_for_test() -> None:
    """VOIDREC_TEST_CRASH_SIZE: how the tests get a new version that keeps stopping."""
    size = os.environ.get("VOIDREC_TEST_CRASH_SIZE")
    if size and target().stat().st_size == int(size):
        log("TEST: this copy stops at once (VOIDREC_TEST_CRASH_SIZE).")
        sys.stdout.flush() if sys.stdout else None
        os._exit(3)


# ------------------------------------------------------------------ the launcher's part: swapping the files

def _rename(a: Path, b: Path, patience: float = RENAME_PATIENCE) -> None:
    """os.rename (never onto an existing file), trying again while something else holds the file."""
    until = time.monotonic() + patience
    while True:
        try:
            os.rename(a, b)
            return
        except OSError:
            if time.monotonic() >= until:
                raise
            time.sleep(0.5)


def _preload():
    """voidrec.exe reads a module out of its own file the first time it is imported - impossible once that file has been
    renamed. So everything a swap needs is imported before the first rename."""
    from . import winsys
    from .launcher import spawn_detached
    if sys.platform.startswith("win"):
        import ctypes  # noqa: F401
    import encodings.utf_8_sig  # noqa: F401

    def start_copy(exe: Path):
        flags = ["--supervise", "--handover"]
        spawn_detached([str(exe), *flags] if FROZEN else winsys.launch_command(*flags))
    return start_copy


def _note_failure(v, why: str) -> None:
    try:
        _write(FAILED, {"version": v, "why": why})
    except OSError as e:
        log(f"Update: could not write {FAILED} ({e}).")


def apply(say) -> bool:
    """Put the downloaded copy in place of this one and start it. True: it is starting, the launcher leaves.
    False: everything is as it was, the launcher goes on with this version."""
    note = _read(PENDING)
    _drop(PENDING)
    if not note:
        say("Update: asked to update, but there is no note of what to update to.")
        return False
    v = note.get("version")
    try:
        start_copy = _preload()
        exe, new = Path(note["target"]), Path(note["new"])
        if not _same(exe, target()) or not _matches(new, note):
            raise UpdateError("The downloaded file is not there any more, or was changed.")
        old = old_path(exe)
        old.unlink(missing_ok=True)
        _write(MARKER, {"target": str(exe), "version": v, "from": version(), "crashes": 0})
    except Exception as e:
        say(f"Update: not started ({e}).")
        _note_failure(v, "Voidrec could not start the update.")
        return False
    say(f"Update: putting v{v} in place of {exe}.")
    moved_old = moved_new = False
    try:
        _rename(exe, old)
        moved_old = True
        _rename(new, exe)
        moved_new = True
        start_copy(exe)
        say("Update: the new version is starting.")
        return True
    except Exception as e:
        say(f"Update: failed ({e}) - putting things back.")
        try:
            if moved_new:
                _rename(exe, new)
            if moved_old:
                _rename(old, exe)
            say("Update: the old version is back in place.")
        except OSError as e2:
            say(f"Update: could NOT put {old.name} back ({e2}). Rename it to {exe.name} by hand.")
        _drop(MARKER)
        _note_failure(v, "Voidrec's program file could not be replaced (an antivirus program may be holding it).")
        return False


def probation() -> dict | None:
    """The note of a new version that has not yet shown that it keeps running (this program's)."""
    marker = _read(MARKER)
    try:
        return marker if marker and _same(marker["target"], target()) else None
    except (KeyError, OSError, TypeError):
        return None


def passed(say) -> None:
    """The new version has run long enough: the old one goes."""
    marker = probation()
    if not marker:
        return
    say(f"Update: v{marker.get('version')} keeps running - removing the previous one.")
    _drop(MARKER)
    _drop(old_path(target()))


def count_crash() -> int:
    marker = probation()
    if not marker:
        return 0
    marker["crashes"] = int(marker.get("crashes") or 0) + 1
    try:
        _write(MARKER, marker)
    except OSError as e:
        log(f"Update: could not write {MARKER} ({e}).")
    return marker["crashes"]


def swap_back(say) -> bool:
    """The new version does not keep running: put the old one back and start it. True: the launcher leaves."""
    marker = probation()
    if not marker:
        return False
    try:
        start_copy = _preload()
        exe = target()
        old, bad = old_path(exe), bad_path(exe)
        if not old.is_file():
            say(f"Update: the previous version ({old.name}) is not there, so it cannot be put back.")
            _drop(MARKER)
            return False
        bad.unlink(missing_ok=True)
    except Exception as e:
        say(f"Update: could not put the previous version back ({e}).")
        return False
    v = marker.get("version")
    say(f"Update: v{v} keeps stopping - putting v{marker.get('from')} back.")
    moved_bad = moved_old = False
    try:
        _rename(exe, bad)
        moved_bad = True
        _rename(old, exe)
        moved_old = True
        _drop(MARKER)
        _note_failure(v, f"v{v} kept stopping, so the previous version is back.")
        start_copy(exe)
        return True
    except Exception as e:
        say(f"Update: could not put the previous version back ({e}).")
        if moved_bad and not moved_old:
            try:
                _rename(bad, exe)
            except OSError as e2:
                say(f"Update: could NOT put {bad.name} back ({e2}). Rename {old.name} to {exe.name} by hand.")
        return False


# ------------------------------------------------------------------ the new version's part

def selfcheck() -> int:
    """`voidrec.exe --selfcheck`: does this program start, and is everything inside that it needs? Changes nothing on the
    PC (the caller gives it a data folder of its own)."""
    try:
        from . import app, capture, clips, icons, install, move, server, session, watcher, winsys  # noqa: F401
        if sys.platform.startswith("win"):
            from . import filedrag, procaudio, tray  # noqa: F401
        from .config import load_config
        from .ffmpegutil import find_ffmpeg
        load_config()
        for name in ("index.html", "app.js", "style.css"):
            if not (BUNDLE / "web" / name).is_file():
                raise RuntimeError(f"web/{name} is missing")
        if FROZEN and not (BUNDLE / "ffmpeg.exe").is_file():
            raise RuntimeError("ffmpeg.exe is missing")
        r = subprocess.run([find_ffmpeg(), "-version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, creationflags=NOWIN, timeout=60)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg does not run (exit code {r.returncode})")
        print(f"voidrec-selfcheck ok {version()}", flush=True)
        return 0
    except BaseException:
        import traceback
        print(traceback.format_exc(), flush=True)
        return 1
