"""The Voidrec app: the recorder, the viewer's web server and the tray icon, together in one background process.

Started (and restarted when needed) by voidrec/launcher.py - you start Voidrec with "Start Voidrec.bat", voidrec.exe,
or automatically when you sign in to Windows. This process:
- records games (voidrec/watcher.py) and serves the viewer (voidrec/server.py) at the same time;
- shows the tray icon (voidrec/tray.py): what the recorder is doing, Open / Quit; and notifications (notifications.py);
- notices when its own code or requirements.txt changes (an update unzipped over it, or an edit) and restarts to use
  it - only while nothing is being recorded or exported, never in the middle of a game;
- on Quit, finishes and saves a game that is being recorded, then exits.
Exit codes tell the launcher what to do next (EXIT_*).
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
import traceback

import psutil

from . import clientresult, clips, diag, install, move, proc, status, update, winsys
from .config import ROOT, load_config, update_config
from .launcher import CACHE, CHILD_LOCK, EXIT_QUIT, EXIT_RELAUNCH, EXIT_RESTART, LOG_FILE, FileLock
from .util import log, test_desktop
from .version import version

# Changes here are picked up by restarting the app; changes to these need the launcher itself restarted as well.
LAUNCHER_FILES = {"launcher.py", "update.py", "app.pyw"}
CODE_CHECK = 1.0      # seconds between looks at the files (a few dozen file dates: next to nothing)
CODE_SETTLE = 2.0     # wait until the files have stopped changing (an update or an edit touches several)
RUNNING = CACHE / "running"     # there while the app runs: found at the start = the last run did not end properly
# Windows leaves two handles behind every time a capture of a program's sound is started, until the program that asked
# ends, and a game's capture is started anew every 20 s (procaudio.RENEW_AFTER). So once that has piled up (after ~10 hours
# of games), Voidrec restarts itself while nothing is going on.
HANDLE_LIMIT = 4000     # more than it had when it started
HANDLE_CHECK = 60.0     # seconds between counting them


def _handles() -> int:
    try:
        return psutil.Process().num_handles()
    except Exception:
        return 0


def _code_files() -> dict:
    out = {}
    for f in [*(ROOT / "voidrec").glob("*.py"), ROOT / "app.pyw", ROOT / "requirements.txt"]:
        try:
            out[f.name] = f.stat().st_mtime_ns
        except OSError:
            pass
    return out


def _describe(s: dict) -> str:
    st = s.get("state")
    if st == "recording":
        return f"Recording {s.get('champion') or 'a game'}" + (f" ({s['mode']})" if s.get("mode") else "")
    if st == "waiting" and s.get("folder"):
        return "Not recording: " + ("the games drive is missing" if s["folder"]["problem"] == "drive" else "cannot write to the games folder")
    return {"waiting": "Waiting for a game", "loading": "Recording (loading screen)", "saving": "Saving the game...",
            None: "The recorder is not running"}.get(st, str(st))


class App:
    def __init__(self, open_viewer=False, welcome=False):
        self.open_when_up = open_viewer     # show the window as soon as the viewer runs
        self.welcome = welcome
        self.stop = threading.Event()        # tells the recorder to stop (saving a game in progress)
        self.finished = threading.Event()
        self.exit_code = None
        self.tray = None
        self.notifications = None
        self.server = None
        self.recorder = None
        self.parent_gone = False
        self._last_open = 0.0

    # ---------------------------------------------------------------- parts

    def _serve(self) -> None:
        from . import server
        warned = False
        while not self.stop.is_set():
            try:
                self.server = server.make_server()
            except OSError as e:
                if not warned:
                    port = load_config()["viewer"]["port"]
                    log(f"The viewer cannot use port {port} ({e.strerror or e}); trying again every few seconds.")
                    status.notify("Voidrec: the viewer cannot start",
                                  f"Another program uses port {port} (an old viewer window?). Close it; Voidrec keeps trying.",
                                  "warning")
                    warned = True
                if self.stop.wait(5):
                    return
                continue
            log(f"Viewer running at {server.url()}")
            if self.open_when_up:
                self.open_viewer()
            self.server.serve_forever(poll_interval=0.5)
            return

    def _record(self) -> None:
        from .watcher import Watcher
        delay = 5.0
        while not self.stop.is_set():
            try:
                Watcher(stop=self.stop).run()
                return
            except Exception:
                log("The recorder ran into an error and starts again shortly:\n" + traceback.format_exc())
                status.set_state(None)
                if self.stop.wait(delay):
                    return
                delay = min(delay * 2, 120.0)

    def idle(self) -> bool:
        """Nothing would be lost by restarting now: no game being recorded, no clip being made, no game running."""
        return (status.snapshot()["state"] in ("waiting", None) and not clips.busy() and not move.busy()
                and not clientresult.busy() and not (proc.available() and proc.game_running()))

    def _watch_code(self) -> None:
        seen, changed, last = _code_files(), set(), 0.0
        at_start, counted, piled = _handles(), time.monotonic(), 0
        while not self.finished.wait(CODE_CHECK):
            if time.monotonic() - counted >= HANDLE_CHECK:
                counted = time.monotonic()
                piled = _handles() - at_start
            now = _code_files()
            if now != seen:
                changed |= {n for n in set(now) | set(seen) if now.get(n) != seen.get(n)}
                seen, last = now, time.monotonic()
                continue
            if self.exit_code is not None:
                return
            if changed and time.monotonic() - last >= CODE_SETTLE and self.idle() and not update.busy():
                log(f"Voidrec's files changed ({', '.join(sorted(changed))}) - restarting to use them.")
                self.quit(EXIT_RELAUNCH if changed & LAUNCHER_FILES else EXIT_RESTART)
                return
            if self.parent_gone and self.idle():
                log("The launcher has gone away - closing.")
                self.quit(EXIT_QUIT)
                return
            if piled > HANDLE_LIMIT and self.idle() and not update.busy():
                log(f"Restarting while nothing is going on, to give back what Windows' sound capture left behind ({piled} handles).")
                self.quit(EXIT_RESTART)
                return

    def _watch_parent(self) -> None:
        """The launcher holds the other end of our stdin; if it ends (it was killed), we close too - once idle."""
        try:
            while os.read(0, 1024):
                pass
        except OSError:
            pass
        self.parent_gone = True

    # ---------------------------------------------------------------- actions

    def open_viewer(self) -> None:
        self.open_when_up = True
        if self.server is None:         # Voidrec is still starting, maybe because of this very click on a notification
            log("The viewer is not running yet; its window opens as soon as it is.")
            return
        self.open_when_up = False
        if time.monotonic() - self._last_open < 1.5:      # a double-click is two clicks: open once
            return
        self._last_open = time.monotonic()
        from .server import url
        threading.Thread(target=winsys.open_viewer, args=(url(),), daemon=True).start()

    def _notice_clicked(self, game: str) -> None:
        """A notification was clicked, just now or later in Windows' panel: open Voidrec, on the game it was about if any."""
        log("Notification clicked.")
        if game:
            status.request_show(game)
        self.open_viewer()

    def quit(self, code=EXIT_QUIT) -> None:
        if self.exit_code is not None:
            return
        self.exit_code = code
        threading.Thread(target=self._shutdown, daemon=True).start()

    def _shutdown(self) -> None:
        self.stop.set()
        if self.exit_code == EXIT_QUIT:       # (a restart leaves the window: it reconnects by itself)
            winsys.close_viewer()
        if self.recorder:
            self.recorder.join(timeout=150)   # a game being saved: moving the video can take a moment
        if self.server:
            self.server.shutdown()
        if self.tray:
            self.tray.close()
        self.finished.set()

    def _update(self) -> None:
        reason = update.start()
        if reason:
            status.notify("Voidrec: not updated yet", reason, "warning")

    def _ask_quit(self) -> None:
        if status.snapshot()["state"] in ("loading", "recording", "saving"):
            if winsys.message_box("Voidrec is recording a game right now.\n\nQuit anyway? The game is saved up to this "
                                  "moment.", "Quit Voidrec", 0x4 | 0x30) != 6:
                return
        elif move.busy():
            if winsys.message_box("Voidrec is moving your videos to the new folder right now.\n\nQuit anyway? Then "
                                  "everything stays in the old folder; you can choose the new one again later.",
                                  "Quit Voidrec", 0x4 | 0x30) != 6:
                return
        log("Quit (from the tray menu).")
        self.quit(EXIT_QUIT)

    def _toggle_autostart(self) -> None:
        on = not load_config()["start_with_windows"]
        update_config({"start_with_windows": on})
        winsys.sync_autostart(on)

    def _end_session(self) -> None:
        """Windows is signing out or shutting down: save a game in progress as well as the few seconds allow."""
        log("Windows is shutting down.")
        self.stop.set()
        if self.recorder:
            self.recorder.join(timeout=4)
        RUNNING.unlink(missing_ok=True)

    def save_report(self) -> None:
        """The zip with logs and PC details that somebody with a problem sends."""
        def work():
            try:
                path = diag.save_report()
                log(f"Saved a support report: {path}")
                status.notify("Voidrec: logs saved", f"Send this file to whoever is helping you: {path.name}")
                clips.reveal(path)
            except Exception:
                log("Could not save the support report:\n" + traceback.format_exc())
                winsys.message_box(f"Could not make the file. You can send the log instead:\n{LOG_FILE}", "Voidrec", 0x30)
        threading.Thread(target=work, daemon=True, name="report").start()

    # ---------------------------------------------------------------- tray

    def _menu(self):
        from .tray import SEPARATOR, MenuItem
        new = status.snapshot().get("update") or {}
        updating = []
        if new.get("state") in ("available", "failed"):
            updating = [MenuItem(f"Update to v{new['version']}", self._update)]
            if new["state"] == "failed":
                updating.append(MenuItem("Download the new version myself", update.open_releases))
        elif new.get("state") in ("downloading", "checking", "restarting"):
            updating = [MenuItem(f"Updating to v{new['version']}...", enabled=False)]
        return [MenuItem("Open Voidrec", self.open_viewer, default=True),
                MenuItem(_describe(status.snapshot()), enabled=False),
                *updating,
                SEPARATOR,
                MenuItem("Start with Windows", self._toggle_autostart, checked=bool(load_config()["start_with_windows"])),
                MenuItem("Open log", lambda: winsys.open_file(LOG_FILE)),
                MenuItem("Save logs for support", self.save_report),
                SEPARATOR,
                MenuItem(f"v{version()}" if version() != "unknown" else "version unknown", enabled=False),     # which Voidrec this is (for bug reports)
                MenuItem("Quit Voidrec", self._ask_quit)]

    def _on_status(self, kind, data) -> None:
        if kind == "notify":
            if not test_desktop("notify", f"{data['title']} | {data['text']}") and self.notifications:
                self.notifications.show(data["title"], data["text"], data["level"] == "warning", data["game"] or "")
        elif kind == "state" and self.tray:
            s = status.snapshot()
            tip = "Voidrec - " + _describe(s) + ("\nProblem - open Voidrec for details" if s.get("warning") else "")
            self.tray.update(tooltip=tip, recording=s["state"] in ("loading", "recording"))

    def _use_tray(self) -> bool:
        return sys.platform.startswith("win") and not os.environ.get("VOIDREC_TEST_DESKTOP_LOG")

    # ---------------------------------------------------------------- run

    def run(self) -> int:
        from .version import describe
        log(f"Voidrec started: {describe()} (process {os.getpid()}, Python {sys.version.split()[0]}).")
        cfg = load_config()
        try:
            if RUNNING.exists():
                log(f"WARNING: the last run did not close properly (it started {RUNNING.read_text()}): Voidrec was killed "
                    "or crashed, or the PC lost power.")
            RUNNING.parent.mkdir(parents=True, exist_ok=True)
            RUNNING.write_text(time.strftime("%Y-%m-%d %H:%M:%S"))
        except OSError:
            pass
        threading.Thread(target=diag.log_system, daemon=True, name="system-info").start()
        move.recover()          # a move of the videos that was cut short last time
        install.quit_hook = self.quit      # (installing hands over to the installed copy; the uninstaller asks us to quit)
        update.quit_hook = lambda: self.quit(update.EXIT_UPDATE)
        update.idle_hook = self.idle
        if install.is_installed_copy():
            install.refresh_uninstall_entry()      # (an update changes the version and size Windows shows)
        winsys.sync_autostart(cfg["start_with_windows"])
        if sys.platform.startswith("win"):
            from . import pins
            threading.Thread(target=pins.tend, daemon=True, name="taskbar-shortcuts").start()
        status.set_recorder(True)
        if self._use_tray():
            from . import notifications, tray
            tray.dpi_aware()
            self.tray = tray.Tray("Voidrec - starting", self._menu, self.open_viewer, self._end_session)
            self.notifications = notifications.Notifications(self._notice_clicked, self.tray.notify)
        status.subscribe(self._on_status)
        update.app_started()      # (after the subscription: a failed update is notified)
        threading.Thread(target=self._serve, daemon=True, name="viewer").start()
        self.recorder = threading.Thread(target=self._record, daemon=True, name="recorder")
        self.recorder.start()
        threading.Thread(target=update.watch, args=(self.stop,), daemon=True, name="update-check").start()
        # (in the packaged voidrec.exe there are no code files, so this only notices that the launcher has gone away)
        threading.Thread(target=self._watch_code, daemon=True, name="code-watch").start()
        if os.environ.get("VOIDREC_SUPERVISED"):
            threading.Thread(target=self._watch_parent, daemon=True, name="parent-watch").start()
        if self.welcome:
            status.notify("Voidrec is running", "It records your League games by itself. Click its icon in the taskbar "
                          "corner to see them; right-click it for options.")
        if self.tray:
            try:
                self.tray.run()          # until Quit
            except Exception:
                log("The tray icon could not be shown:\n" + traceback.format_exc())
                self.tray = None
        self.finished.wait()
        RUNNING.unlink(missing_ok=True)
        log("Voidrec closed." if self.exit_code == EXIT_QUIT else "Voidrec is restarting.")
        return self.exit_code or 0


def main(argv=None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    diag.catch_crashes()
    # warnings and errors of the libraries used (the web server) go into the same log, with the time
    logging.basicConfig(stream=sys.stdout, level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s: %(message)s")
    lock = FileLock(CHILD_LOCK)
    if not lock.acquire():
        log("Waiting for the previous Voidrec to finish...")
        while not lock.acquire():
            time.sleep(1.0)
    update.stop_for_test()
    code = 1
    try:
        code = App(open_viewer="--open" in argv, welcome="--welcome" in argv).run()
    except BaseException:
        log("Voidrec failed:\n" + traceback.format_exc())
    finally:
        sys.stdout.flush() if sys.stdout else None
        sys.stderr.flush() if sys.stderr else None
        os._exit(code)   # do not wait for helper threads (a browser's open video connection, ...)


if __name__ == "__main__":
    main()
