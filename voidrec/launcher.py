"""Starting Voidrec, and keeping it running. Standard library only: this runs before the packages are installed.

How Voidrec is started (all three run app.pyw, which calls main() below):
    Start Voidrec.bat        py app.pyw              a console: checks/installs the Python packages (you see the
                                                     progress), starts Voidrec in the background, then closes itself
    (double-click app.pyw)  pythonw app.pyw         starts Voidrec in the background and opens the viewer
    signing in to Windows   pythonw app.pyw --autostart
The packaged build (build.py) is the same thing in one file: voidrec.exe, voidrec.exe --autostart; there it carries its
own Python and packages (nothing is installed) and does not restart itself when files change.
If Voidrec is already running, starting it again just opens the viewer (only one copy ever runs: a lock file).

The background part is a small supervisor that runs the actual app (voidrec/app.py) as a child process and
- installs/updates the Python packages before starting it whenever requirements.txt changed (no setup step, ever);
- starts it again when it asks for a restart (its code changed; it only asks while nothing is being recorded);
- starts it again if it crashes, waiting longer after each crash (or until its code changes, i.e. a fix arrives);
- puts a downloaded update in place when the app asks for it, and the old version back if the new one keeps stopping
  (voidrec.exe only, see voidrec/update.py);
- keeps one log for everything: logs/voidrec.log (the previous one is kept as voidrec.old.log).
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import update, util
from .config import DATA, FROZEN, ROOT
from .util import scrub

CACHE = DATA / "cache"
LOCK = CACHE / "voidrec.lock"              # held by the supervisor: "Voidrec is running"
CHILD_LOCK = CACHE / "voidrec-app.lock"    # held by the app process (a new one waits until an old one has exited)
STAMP = CACHE / "packages.ok"             # which requirements.txt the installed packages were last checked against
WELCOMED = CACHE / "welcomed"
LOG_DIR = DATA / "logs"
LOG_FILE = LOG_DIR / "voidrec.log"
LOG_MAX = 5_000_000
ENTRY = ROOT / "app.pyw"
REQUIREMENTS = ROOT / "requirements.txt"

EXIT_QUIT, EXIT_RESTART, EXIT_RELAUNCH = 0, 75, 76
EXIT_UPDATE = update.EXIT_UPDATE
CRASH_WAITS = (2, 5, 15, 30, 60, 120)     # seconds before starting again after the 1st, 2nd, ... crash in a row
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
BREAKAWAY = 0x01000000                    # CREATE_BREAKAWAY_FROM_JOB


# ------------------------------------------------------------------ one copy at a time

class FileLock:
    """An exclusive lock on a file, released automatically when the process ends (even if it crashes)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.f = None

    def acquire(self, wait: float = 0.0) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + wait
        while True:
            f = open(self.path, "a+b")
            try:
                if sys.platform.startswith("win"):
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.f = f
                return True
            except OSError:
                f.close()
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.25)

    def release(self) -> None:
        if self.f:
            self.f.close()   # closing the file releases the lock
            self.f = None


def is_running() -> bool:
    lock = FileLock(LOCK)
    if lock.acquire():
        lock.release()
        return False
    return True


# ------------------------------------------------------------------ the viewer

def viewer_url() -> str:
    from .config import load_config
    v = load_config()["viewer"]
    return f"http://{v['host']}:{int(v['port'])}"


def ask_viewer(path: str, post: bool = False, timeout: float = 5.0) -> dict:
    """Ask the Voidrec that is running (another process) something, or to do something (post). Not with urllib: if this PC is
    set up with a proxy, that asks the proxy, which is for the internet and cannot reach this PC."""
    c = http.client.HTTPConnection(viewer_url().removeprefix("http://"), timeout=timeout)
    try:
        if post:
            c.request("POST", path, b"{}", {"X-Voidrec": "1", "Content-Type": "application/json"})
        else:
            c.request("GET", path)
        r = c.getresponse()
        answer = r.read().decode()
    finally:
        c.close()
    if r.status != 200:
        raise OSError(f"{r.status} {answer[:200]}")
    return json.loads(answer)


def viewer_up(timeout: float) -> bool:
    """Wait until Voidrec's viewer answers (its /api/status says it is Voidrec, not some other program on the port)."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            if ask_viewer("/api/status", timeout=2).get("app") == "voidrec":
                return True
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.3)


def open_running_viewer() -> bool:
    from . import winsys
    if viewer_up(30):
        winsys.open_viewer(viewer_url())
        return True
    return False


# ------------------------------------------------------------------ Python packages

def _version_tuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v.split("+")[0])[:4])


def _requirements():
    """[(name, minimum version or None)] from requirements.txt (the simple 'name>=1.2' lines it uses)."""
    out = []
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        m = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*(?:(>=|==|~=)\s*([0-9][0-9A-Za-z.\-]*))?", line)
        if m:
            out.append((m[1], m[3]))
    return out


def missing_packages() -> list:
    """Requirements that are not installed (or too old) for the Python running now."""
    from importlib import metadata
    missing = []
    for name, minimum in _requirements():
        try:
            have = metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
            continue
        if minimum and _version_tuple(have) < _version_tuple(minimum):
            missing.append(f"{name} (have {have}, need {minimum})")
    return missing


def _stamp() -> str:
    h = hashlib.sha256(REQUIREMENTS.read_bytes())
    h.update(sys.version.encode())
    h.update(str(Path(sys.executable).parent).lower().encode())
    return h.hexdigest()


def ensure_packages(out=None) -> bool:
    """Install what requirements.txt asks for, if anything is missing. Instant when nothing changed since the last
    check. out: None = show pip's progress in this console, else a file for pip's output."""
    if FROZEN:
        return True      # voidrec.exe carries its packages
    from .winsys import console_python
    stamp = _stamp()
    try:
        if STAMP.read_text() == stamp:
            return True
    except OSError:
        pass
    missing = missing_packages()
    if missing:
        msg = "Installing the Python packages Voidrec needs: " + ", ".join(missing)
        print((time.strftime("%Y-%m-%d %H:%M:%S ") if out else "") + msg, file=out or sys.stdout, flush=True)
        test_pip = os.environ.get("VOIDREC_TEST_PIP")   # tests: a stand-in that records the call
        cmd = ([sys.executable, test_pip] if test_pip else [console_python(), "-m", "pip"]) + \
              ["install", "--disable-pip-version-check", "-r", str(REQUIREMENTS)]
        try:
            r = subprocess.run(cmd, cwd=str(ROOT), stdout=out, stderr=subprocess.STDOUT if out else None,
                               creationflags=NOWIN if out else 0)
        except OSError as e:
            print(f"Could not run pip: {e}", file=out or sys.stdout, flush=True)
            return False
        if r.returncode != 0:
            return False
    CACHE.mkdir(parents=True, exist_ok=True)
    STAMP.write_text(stamp)
    return True


# ------------------------------------------------------------------ starting processes

def spawn_detached(args) -> subprocess.Popen:
    """Start a process that lives on after this one (and after its console window is closed)."""
    # (a packaged voidrec.exe that starts itself would otherwise share this copy's unpacked files, which go away with it)
    kw = dict(cwd=str(ROOT), close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    if not sys.platform.startswith("win"):
        return subprocess.Popen(args, start_new_session=True, **kw)
    try:
        return subprocess.Popen(args, creationflags=DETACHED | BREAKAWAY, **kw)
    except OSError:   # inside a job that does not allow leaving it
        return subprocess.Popen(args, creationflags=DETACHED, **kw)


def _code_dates() -> dict:
    out = {}
    for f in [*(ROOT / "voidrec").glob("*.py"), ENTRY, REQUIREMENTS]:
        try:
            out[f.name] = f.stat().st_mtime_ns
        except OSError:
            pass
    return out


class Supervisor:
    def __init__(self, open_viewer: bool, welcome: bool):
        self.flags = (["--open"] if open_viewer else []) + (["--welcome"] if welcome else [])
        self.log = None
        self.offering = False                  # the box that offers a newer version after crashes is (or was) up
        self.update_ready = threading.Event()  # ... and it was said yes to, and that version is downloaded
        self._asked = 0.0                      # when the running app was last asked to make way for it

    def say(self, msg: str) -> None:
        try:
            self.log.write(time.strftime("%Y-%m-%d %H:%M:%S ") + scrub(msg) + "\n")
            self.log.flush()
        except (OSError, ValueError):          # (another thread says something while the log is being reopened)
            pass

    def _open_log(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        if self.log:
            self.log.close()
        try:
            if LOG_FILE.stat().st_size > LOG_MAX:
                os.replace(LOG_FILE, LOG_DIR / "voidrec.old.log")
        except OSError:
            pass
        self.log = open(LOG_FILE, "a", encoding="utf-8", errors="replace")

    def _alert(self, text: str) -> None:
        from .winsys import message_box
        threading.Thread(target=message_box, args=(text, "Voidrec", 0x30), daemon=True).start()

    def _keeps_stopping(self) -> None:
        """The box after repeated crashes. A newer version may be the cure, and the app that would offer it does not run:
        so it is offered here."""
        from .winsys import message_box
        text = ("Voidrec keeps stopping because of an error, so games may not be recorded. It keeps trying.\n\n"
                f"Details: {LOG_FILE}")
        if not update.enabled():
            return self._alert(text)
        self.offering = True

        def ask():
            try:
                info = update.fetch_latest()
            except update.UpdateError as e:
                self.say(f"Update: could not look for a newer version: {e}")
                info = None
            if not update.newer(info):
                message_box(text, "Voidrec", 0x30)
                return
            if message_box(f"Voidrec keeps stopping because of an error, so games may not be recorded.\n\nA newer version "
                           f"(v{info['version']}) is available, which may fix it. Update now?", "Voidrec", 0x4 | 0x30) != 6:
                self.say("Update: a newer version was offered and declined.")
                return
            try:
                update.prepare(info)
            except Exception as e:
                self.say(f"Update: {e}")
                message_box(f"The update did not work: {e}\n\nYou can download the new version from {update.PAGE}",
                            "Voidrec", 0x30)
                return
            self.update_ready.set()
        threading.Thread(target=ask, daemon=True).start()

    def _ask_app_to_update(self) -> None:
        """An update was downloaded here while the app is running: it has to close first, which it does when asked."""
        try:
            ask_viewer("/api/update/apply", post=True)
        except Exception as e:
            self.say(f"Update: the app could not be asked to close yet ({e}).")

    def _wait(self, child, started: float) -> int:
        """Wait for the app to end; meanwhile see whether a new version has proven itself."""
        while True:
            left = None
            on_probation = update.probation() is not None
            if on_probation:
                left = max(0.1, started + update.PROBATION - time.monotonic())
            elif self.offering:
                left = 2.0
            try:
                return child.wait(timeout=left)
            except subprocess.TimeoutExpired:
                if on_probation and time.monotonic() >= started + update.PROBATION:
                    update.passed(self.say)
                if self.update_ready.is_set() and time.monotonic() - self._asked >= 30:
                    self._asked = time.monotonic()      # (not more often: it says no while a game is on)
                    self._ask_app_to_update()

    def run(self) -> int:
        from .winsys import launch_command
        self._open_log()
        util.log_to = self.say          # (what update.py has to say: this process's own output goes nowhere)
        self.say(f"=== Voidrec launcher (process {os.getpid()}, {sys.executable}) ===")
        crashes = 0
        while True:
            if not ensure_packages(self.log):
                self.say("Installing the Python packages failed (see above). Starting anyway.")
                self._alert("Voidrec could not install the Python packages it needs (no internet?), so it may not work.\n\n"
                            f"Details: {LOG_FILE}")
            self._open_log()   # (rotates it if it got big)
            env = {**os.environ, "VOIDREC_SUPERVISED": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                   "PYTHONUNBUFFERED": "1"}
            started = time.monotonic()
            child = subprocess.Popen(launch_command("--run-app", *self.flags), cwd=str(ROOT), env=env,
                                     stdin=subprocess.PIPE, stdout=self.log, stderr=subprocess.STDOUT,
                                     creationflags=NOWIN)
            self.flags = []          # open the viewer / say hello only the first time
            code = self._wait(child, started)
            if code == EXIT_UPDATE:
                crashes = 0
                self.update_ready.clear()
                if update.apply(self.say):
                    return 0
                continue
            if code == EXIT_QUIT:
                self.say("Voidrec quit.")
                return 0
            if code == EXIT_RESTART:
                crashes = 0
                continue
            if code == EXIT_RELAUNCH:
                self.say("The launcher's own code changed - starting a new launcher.")
                spawn_detached(launch_command("--supervise", "--handover"))
                return 0
            crashes = crashes + 1 if time.monotonic() - started < 300 else 1
            wait = CRASH_WAITS[min(crashes, len(CRASH_WAITS)) - 1]
            self.say(f"Voidrec stopped unexpectedly (exit code {code} = 0x{code & 0xFFFFFFFF:08X}, after "
                     f"{time.monotonic() - started:.0f} s); starting it again in {wait} s "
                     "(or as soon as its code changes).")
            if update.probation():
                # a version that was just installed: rather than trying for ever, go back to the one that worked
                if update.count_crash() >= update.ROLLBACK_CRASHES:
                    if update.swap_back(self.say):
                        return 0
                    self._keeps_stopping()
            elif crashes == 3:
                self._keeps_stopping()
            dates, until = _code_dates(), time.monotonic() + wait
            while time.monotonic() < until and _code_dates() == dates:
                if self.update_ready.is_set() and not update.game_on():
                    self.update_ready.clear()
                    if update.apply(self.say):
                        return 0
                time.sleep(1.0)


def forget_old_unpacks() -> None:
    """voidrec.exe unpacks itself into a _MEI... folder in Temp and removes it when it ends. If it was killed (power cut,
    Windows shutting down, Task Manager), that folder stays (about 35 MB). Remove such leftovers of Voidrec - never one
    that is in use: Windows will not rename a folder with a running program inside."""
    if not FROZEN:
        return
    import shutil
    import tempfile
    from .config import BUNDLE
    for d in Path(tempfile.gettempdir()).glob("_MEI*"):
        try:
            if d == BUNDLE or not any((d / m).is_file() for m in ("voidrec.marker", "lolrec.marker")):
                continue
            gone = d.with_name(d.name + "_gone")
            os.rename(d, gone)
            shutil.rmtree(gone, ignore_errors=True)
        except OSError:
            pass


def supervise(open_viewer: bool, welcome: bool = False, handover: bool = False) -> int:
    lock = FileLock(LOCK)
    if not lock.acquire(wait=15 if handover else 0):   # handover: the old launcher is just exiting
        # already running: just open the viewer
        if open_viewer:
            open_running_viewer()
        return 0
    if handover:
        # The old copy has let go of the lock but its own exe is still removing its unpack folder: tidying up now would
        # rename that folder under it and Windows would show "Failed to remove temporary directory" (seen after Install).
        t = threading.Timer(90.0, forget_old_unpacks)
        t.daemon = True
        t.start()
    else:
        forget_old_unpacks()
    supervisor = Supervisor(open_viewer, welcome)
    try:
        return supervisor.run()
    except Exception:
        if update.probation() and update.swap_back(supervisor.say):     # (a new version whose launcher itself fails)
            return 1
        raise


# ------------------------------------------------------------------ Start Voidrec.bat

def console_start() -> int:
    from .winsys import launch_command
    print("Voidrec - records your League of Legends games\n")
    if is_running():
        print("Voidrec is already running - opening your games...")
        if not open_running_viewer():
            print(f"\nVoidrec is running, but its viewer does not answer. See {LOG_FILE}")
            return 1
        return 0
    print("Checking the Python packages Voidrec needs...")
    if not ensure_packages(None):
        print("\nInstalling the packages failed (see the messages above). Check your internet connection and try again.")
        return 1
    welcome = not WELCOMED.exists()
    p = spawn_detached(launch_command("--supervise", "--open", *(["--welcome"] if welcome else [])))
    print("Starting Voidrec in the background...")
    deadline = time.monotonic() + 60
    while not viewer_up(1):
        if p.poll() is not None and not is_running() or time.monotonic() > deadline:
            print(f"\nVoidrec did not start. See {LOG_FILE}")
            return 1
    if welcome:
        CACHE.mkdir(parents=True, exist_ok=True)
        WELCOMED.write_text("")
    print("\nVoidrec is running. It records every League game by itself and starts with Windows.")
    print("Its icon is in the taskbar corner (bottom right): click it to see your games, right-click for options.")
    time.sleep(2)
    return 0


def main(argv) -> int:
    try:
        if "--run-app" in argv:                     # the supervisor's child: the app itself
            from .app import main as run_app
            return run_app(argv)
        if "--selfcheck" in argv:                   # an update trying out a downloaded voidrec.exe
            return update.selfcheck()
        if "--uninstall" in argv:                   # Windows' Apps & features
            from .install import uninstall
            return uninstall()
        from . import oldname
        problem = oldname.adopt_data()
        if problem:
            if sys.stdout is not None:
                print(problem)
            else:
                from .winsys import message_box
                message_box(problem, "Voidrec", 0x30)
            return 1
        if "--supervise" in argv:
            return supervise(open_viewer="--open" in argv, welcome="--welcome" in argv, handover="--handover" in argv)
        if "--autostart" in argv:
            return supervise(open_viewer=False)
        if sys.stdout is not None and sys.stdout.isatty():
            return console_start()
        # A double-click on voidrec.exe or app.pyw (no console). The first time: say hello.
        welcome = not WELCOMED.exists()
        if welcome:
            CACHE.mkdir(parents=True, exist_ok=True)
            WELCOMED.write_text("")
        return supervise(open_viewer=True, welcome=welcome)
    except SystemExit:
        raise
    except BaseException:
        import traceback
        text = traceback.format_exc()
        if sys.stdout is not None:
            print(text)
        else:
            try:
                LOG_DIR.mkdir(parents=True, exist_ok=True)
                with open(LOG_FILE, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "Voidrec could not start:\n" + scrub(text))
                from .winsys import message_box
                message_box(f"Voidrec could not start:\n\n{text[-800:]}", "Voidrec", 0x10)
            except Exception:
                pass
        return 1
