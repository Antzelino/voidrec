"""The recorder's main loop: notice a League game, start filming it right away, log it, clean up."""
from __future__ import annotations

import math
import os
import shutil
import threading
import time
import traceback
from pathlib import Path

from . import clientresult, livejoin, proc, status
from .capture import Capture
from .config import DATA, load_config
from .liveclient import LiveClient
from .session import Session
from .storage import folder_problem, game_sizes, prune, same_folder, upgrade_games
from .util import Changes, log, short_error

# How often to look for League's game process (each look costs ~5 ms of CPU). Quick while the League client is open
# (a game can start any moment), slow otherwise: the game cannot start without the client, so nothing is missed.
SCAN_CLIENT_OPEN = 0.5
SCAN_IDLE = 2.0
CLIENT_CHECK = 5.0
# "still here" lines in the log, so that a quiet stretch shows what Voidrec was seeing (seconds)
ALIVE_CLIENT_OPEN = 300.0
ALIVE_IDLE = 1800.0
STILL_WAITING = 30.0          # during a wait that should be short (loading screen, the last game closing)
PAUSED = 15.0                 # a short wait that took this much longer: the PC slept, or Voidrec was held up


def processes() -> str:
    return ", ".join(proc.league_processes()) or "none"


# Room left on the games folder's drive (the same marks as in Settings: orange, red): getting full; and almost full, when the
# next game may not fit: under 3 GB, or less than it may need going by the last ones (storage.game_sizes).
SPACE_LOW = 20e9
SPACE_FULL = 3e9

# The games folder cannot be used, most likely because its drive is not connected (seconds):
FOLDER_GRACE = 10.0           # it is notified when it has been so for this long: some drives come a little after the PC has started
FOLDER_AGAIN = 3600.0         # and again when League is opened another time, but not more often than this
FOLDER_TEST = 60.0            # Windows does not let us write to it: try again this often (it may tell the user about every try)
FOLDER_WAIT = 1.0             # a game is on and not being recorded: look this often whether it can be now


def free_space(folder) -> float | None:
    for d in (Path(folder), *Path(folder).parents):
        try:
            return shutil.disk_usage(d).free
        except OSError:
            continue
    return None


class Stopped(Exception):
    """Voidrec is quitting (or restarting): leave the loop, saving whatever is being recorded."""


def keep_unfinished(library: Path) -> None:
    """Recordings that were never saved (Voidrec was killed, a power cut): move them to <library>/unfinished."""
    for d in (library / ".recording").glob("*"):
        try:
            (d / livejoin.NAME).unlink(missing_ok=True)      # (half joined: no use without the end of it)
            if any(f.is_file() and f.stat().st_size > 0 for f in d.iterdir()):
                dest = library / "unfinished" / d.name
                dest.parent.mkdir(exist_ok=True)
                d.rename(dest)
                log(f"A recording that was never saved is in {dest}.")
            else:
                shutil.rmtree(d, ignore_errors=True)
        except OSError as e:
            log(f"WARNING: could not move an unsaved recording in {d} ({e}).")


class Watcher:
    def __init__(self, record_video: bool = True, once: bool = False, stop: threading.Event = None):
        self.record_video = record_video
        self.once = once
        self.stop = stop or threading.Event()
        self.changes = Changes()
        self.space_said = None       # the last warning about room on the drive ("low" / "full"), so it is not repeated
        self.trouble = None          # the games folder cannot be used: {"path", "problem", "since", "told": when it was notified}
        self.folder_tested = False   # a file has been put into it to see whether that works
        self.write_failed = None     # ... and when that last failed (None: it did not)
        self.client_since = None     # when League's client was opened (None: it is not open)
        self.tidied = False          # tidy_up() has been done since the games folder could be opened

    def _sleep(self, seconds: float) -> None:
        before = time.time()
        if self.stop.wait(seconds):
            raise Stopped
        took = time.time() - before
        if took > seconds + PAUSED:
            log(f"Voidrec was paused for {took:.0f} s (the PC was asleep, or too busy to run it).")

    # ------------------------------------------------------------ waiting

    def _wait_for_game(self, cfg, lc):
        """Block until a game exists. Returns (stats, via_process): either the API answered (stats),
        or only the game *process* is up (loading screen; stats is None)."""
        use_proc = proc.available()   # recording always starts on the loading screen (needs psutil)
        last_scan = last_client = last_api = -1e9
        last_alive = time.monotonic()
        client = False
        api = "not asked yet"
        while True:
            now = time.monotonic()
            if now - last_client >= CLIENT_CHECK:
                last_client = now
                if use_proc:
                    client = proc.client_running()
                    self.changes("client", client, f"League client is {'open' if client else 'not open'}.")
                if self.check_folder(client) and not self.tidied:
                    self.tidy_up(self._fresh(cfg))
            if now - last_alive >= (ALIVE_CLIENT_OPEN if client else ALIVE_IDLE):
                last_alive = now
                log(f"Still waiting for a game. League programs: {processes()}. Game API: {api}."
                    + (f" The games folder still cannot be used: {self.trouble['path']}." if self.trouble else ""))
            # first the quick look at the processes (a few ms), then the API (a refused connection takes ~0.6 s)
            if use_proc and now - last_scan >= (SCAN_CLIENT_OPEN if client else SCAN_IDLE):
                last_scan = now
                if proc.game_running():
                    log(f"League's game is running: {', '.join(proc.game_processes())}")
                    return None, True
            # The game's API is served by the game process: ask it often only while League is open.
            if not use_proc or client or now - last_api >= 5.0:
                last_api = now
                try:
                    stats = lc.game_stats(timeout=0.6)
                    if isinstance(stats, dict) and "gameTime" in stats:
                        log(f"The game API answers (game time {float(stats['gameTime']):.0f} s) although no game "
                            f"process was seen. League programs: {processes()}.")
                        return stats, False
                    api = f"unexpected answer {str(stats)[:200]}"
                    self.changes("api", api, f"Game API: {api}")
                except Exception as e:
                    api = short_error(e)
                    # (nothing listening is the normal state between games)
                    if api != "no connection":
                        self.changes("api", api, f"Game API: {api}")
            self._sleep(0.25)

    def _wait_for_api(self, cfg, lc):
        """Loading screen: wait for the game's API. Returns stats, or None if the game never starts."""
        start = last_alive = time.monotonic()
        deadline = start + float(cfg["loading_timeout_seconds"])
        gone = 0
        last_check = 0.0
        api = "not asked yet"
        while time.monotonic() < deadline:
            try:
                stats = lc.game_stats(timeout=0.6)
                if isinstance(stats, dict) and "gameTime" in stats:
                    log(f"The game API answers after {time.monotonic() - start:.0f} s of loading screen.")
                    return stats
                api = f"unexpected answer {str(stats)[:200]}"
            except Exception as e:
                api = short_error(e)
            if time.monotonic() - last_check >= 1.0:
                last_check = time.monotonic()
                gone = 0 if proc.game_running() else gone + 1
                if gone >= 4:
                    log(f"The game process is gone (loading screen left). League programs: {processes()}.")
                    return None
            if time.monotonic() - last_alive >= STILL_WAITING:
                last_alive = time.monotonic()
                log(f"Still on the loading screen after {last_alive - start:.0f} s. Game API: {api}. "
                    f"League programs: {processes()}.")
            self._sleep(0.25)
        log(f"The game API never answered in {time.monotonic() - start:.0f} s. Last: {api}.")
        return None

    def _wait_until_gone(self, lc, quiet=5.0):
        """Block until the game's API is down and its process has exited (so one game = one recording)."""
        gone_since = None
        start = last_alive = time.monotonic()
        log(f"Making sure the last game has closed. League programs: {processes()}.")
        while True:
            answers = lc.reachable()
            running = proc.game_running()
            now = time.monotonic()
            if answers or running:
                gone_since = None
            elif gone_since is None:
                gone_since = now
            elif now - gone_since >= quiet:
                log(f"The last game has closed (checked for {now - start:.0f} s).")
                return
            if (answers or running) and now - last_alive >= STILL_WAITING:
                last_alive = now
                log(f"Still waiting for the last game to close after {now - start:.0f} s - no new game can be recorded "
                    f"until then. Game API answers: {answers}. Game process running: {running}. "
                    f"League programs: {processes()}.")
            self._sleep(1.0)

    def check_space(self, cfg) -> None:
        """Warn (a tray notification) while waiting for a game - at the start and after each saved game - when the games
        folder's drive is getting full, so that a game is not lost to a full disk. Once per level, again if it gets worse.
        How much still fits is worked out from what the last games really took; without any, nothing is said about it."""
        free = free_space(cfg["library_dir"])
        per_hour, next_game = game_sizes()
        next_game = max(SPACE_FULL, next_game)
        level = None if free is None else "full" if free < next_game else "low" if free < SPACE_LOW else None
        if level == self.space_said:
            return
        if free is not None and (level is not None or self.space_said is not None):
            log(f"Room on the games folder's drive: {free / 1e9:.1f} GB free ({level or 'enough again'}). " +
                f"The next game may need {next_game / 1e9:.1f} GB; " +
                (f"the last ones took {per_hour / 1e9:.1f} GB an hour." if per_hour else "there are none yet to go by."))
        said, self.space_said = self.space_said, level
        if level is None or (said == "full" and level == "low"):
            return
        drive = os.path.splitdrive(str(cfg["library_dir"]))[0] or "the drive"
        if level == "full":
            status.notify("Voidrec: the drive is almost full",
                          f"Only {free / 1e9:.1f} GB left on {drive} - the next game may not fit (recording one can take "
                          f"{math.ceil(next_game / 1e9)} GB). Delete old games, or set a clean-up limit in Settings.", "warning")
        else:
            hours = free / per_hour if per_hour else 0
            fits = f"{hours:.0f} hours" if hours >= 1.5 else f"{max(1, round(hours * 6)) * 10} minutes"
            status.notify("Voidrec: the drive is getting full",
                          f"{free / 1e9:.0f} GB left on {drive}" + (f" (about {fits} of games)" if per_hour else "") +
                          ". Delete old games, or set a clean-up limit in Settings.", "warning")

    # ------------------------------------------------------------ the games folder

    def check_folder(self, client: bool = False, playing: bool = False) -> bool:
        """Can games be recorded into the games folder? If not, the window and the tray icon say so, and a notification does
        once League is open: before a game, while there is still time to connect the drive. Another one says when it is back.
        Returns whether it can. playing: a game is on that is not being recorded because of this."""
        now = time.monotonic()
        opened = client and self.client_since is None
        self.client_since = (now if opened else self.client_since) if client else None
        if not client and not playing and self.tidied and status.snapshot()["folder"] is None:
            return True                                 # (nothing is going on: a sleeping disk or a network drive is left alone)
        try:
            folder = load_config()["library_dir"]       # (another one may have been chosen in Settings meanwhile)
        except SystemExit as e:                         # (config.json is being edited by hand)
            self.changes("config", str(e), f"The games folder was not looked at: {e}")
            return self.trouble is None
        was = self.trouble
        same = was is not None and same_folder(was["path"], folder)
        problem = folder_problem(folder, write=False)
        if problem is None and (was or opened or not self.folder_tested):       # it opens: can files be put into it, too?
            if same and self.write_failed is not None and not opened and now - self.write_failed < FOLDER_TEST:
                problem = "folder"
            else:
                problem, self.folder_tested = folder_problem(folder), True
                self.write_failed = now if problem else None
        status.set_folder(folder, problem)
        if problem is None:
            if was:
                self.trouble = None
                log(f"Games can be recorded again, into {folder}.")
                if same and was["told"] is not None:
                    status.notify("Voidrec: the games drive is back" if was["problem"] == "drive" else "Voidrec: the games folder can be used again",
                                  "The rest of this game is recorded." if playing else "Your games are recorded again.")
            return True
        if not same or was["problem"] != problem:
            was = self.trouble = {"path": folder, "problem": problem, "since": now, "told": None}
            self.tidied = False         # (what was being recorded when the drive was unplugged is looked for when it is back)
            log("WARNING: games cannot be recorded: " + ("the drive of the games folder is not there" if problem == "drive" else
                                                         "Windows does not let Voidrec write to the games folder") + f" ({folder}).")
        if client and not playing and now - was["since"] >= FOLDER_GRACE and (
                was["told"] is None or (was["told"] < self.client_since and now - was["told"] >= FOLDER_AGAIN)):
            was["told"] = now
            if problem == "drive":
                status.notify("Voidrec: the games drive is missing", f"{folder} cannot be opened, so games are not recorded. "
                              "Connect the drive, or click to choose another folder.", "warning")
            else:
                status.notify("Voidrec: games are not recorded", f"Windows does not let Voidrec write to {folder}. "
                              "Click to choose another folder.", "warning")
        return False

    @staticmethod
    def _fresh(cfg):
        """The settings as they are now. (While somebody edits config.json by hand: those from before. It must not cost a game.)"""
        try:
            return load_config()
        except SystemExit as e:
            log(f"Going on with the settings from before: {e}")
            return cfg

    def tidy_up(self, cfg) -> None:
        """What is done with the games folder once it can be opened: at the start, or when its drive is connected later."""
        self.tidied = True
        try:
            n = upgrade_games(cfg)
            if n:
                log(f"Updated the event data of {n} older game(s).")
        except Exception:
            log("Could not update older games:\n" + traceback.format_exc().rstrip())
        keep_unfinished(Path(cfg["library_dir"]))
        self.check_space(cfg)

    # ------------------------------------------------------------ recording

    def _start_capture(self, cfg, lc):
        """Start filming the game. While the games folder cannot be used, a notification says that this game is not recorded, and
        Voidrec looks for the folder for as long as the game is on, to record the rest of it. Returns the recording (None: the
        game ended first) and the settings it is made with (another folder may have been chosen meanwhile)."""
        said, gone, failed = False, 0, 0
        while True:
            if self.check_folder(self.client_since is not None, playing=True):
                if said:
                    cfg = self._fresh(cfg)
                cap = Capture(cfg, Path(cfg["library_dir"]) / ".recording" / time.strftime("%Y%m%d-%H%M%S"),
                              encoder_file=DATA / "cache" / "encoder.txt")
                try:
                    cap.start()
                    return cap, cfg
                except OSError as e:
                    failed += 1
                    if failed == 3:
                        raise                     # (nothing is wrong with the folder: this is something else)
                    log(f"The recording cannot be started ({short_error(e)}).")
                    self.folder_tested = False    # (look again whether files can be put into the folder)
            elif not said:
                said = True
                self._tell_not_recorded()
            self._sleep(FOLDER_WAIT)
            gone = 0 if lc.reachable() or proc.game_running() else gone + 1
            if gone == 3:
                log("The game is over; it was not recorded.")
                return None, cfg

    def _tell_not_recorded(self) -> None:
        folder, again = self.trouble["path"], self.trouble["told"] is not None
        self.trouble["told"] = time.monotonic()
        if self.trouble["problem"] == "drive":
            text = ("The games drive is still missing. Connect it now, and the rest of the game is recorded." if again else
                    f"{folder} cannot be opened. Connect the drive now, and the rest of the game is recorded.")
        else:
            text = f"Voidrec cannot write to {folder}. Click to choose another folder, and the rest of the game is recorded."
        status.notify("Voidrec: this game is not recorded", text, "warning")

    def _discard(self, cap, why: str) -> None:
        log(f"Not keeping this recording: {why}")
        if cap is not None:
            cap.discard()

    def _record_one(self, cfg, lc, stats, via_process: bool):
        replay = proc.watching_replay()     # a replay you are watching is not a game of yours: do not even film it
        if replay:
            log(f"This is a replay - not recording it. ({', '.join(proc.game_processes())})")
            return None
        if replay is None:
            log("(Could not check whether this is a replay: the game's command line cannot be read.)")
        cap = None
        if self.record_video:
            cap, cfg = self._start_capture(cfg, lc)
            if cap is None:
                return None
            log("Recording started" + (" (loading screen)." if via_process else "."))
            status.clear_warning()
        status.set_state("loading" if stats is None else "recording")
        try:
            if stats is None:
                log("Waiting for the game to start...")
                stats = self._wait_for_api(cfg, lc)
                if stats is None:
                    self._discard(cap, "the game never started")
                    return None
            if lc.is_replay():
                self._discard(cap, "this is a replay")
                return None
            session = Session(cfg, lc, cap, stop=self.stop)
            session.run(stats)
            return session
        except (Stopped, KeyboardInterrupt):
            log("Voidrec is stopping while a game is open.")
            if stats is None:   # still on the loading screen: nothing worth keeping
                self._discard(cap, "Voidrec was closed before the game started")
            raise
        except BaseException:   # a bug: never leave ffmpeg filming in the background (but delete nothing)
            log("Recording this game failed:\n" + traceback.format_exc().rstrip())
            if cap is not None:
                cap.abort()
            raise

    # ------------------------------------------------------------ main loop

    def run(self) -> None:
        cfg = load_config()
        log(f"Recorder running. Library: {cfg['library_dir']}")
        if self.check_folder():
            self.tidy_up(cfg)
        clientresult.catch_up(self.stop)
        if proc.psutil is None:
            log("Note: 'psutil' is not installed, so recording starts about 1 second into the game.")
        log("Waiting for a League game to start...")
        try:
            while True:
                cfg = load_config()  # picks up settings changed in the viewer
                lc = LiveClient(cfg["live_client_url"])
                status.set_state("waiting")
                stats, via_process = self._wait_for_game(cfg, lc)
                cfg = self._fresh(cfg)   # again: what was saved while waiting counts for this game too
                session = self._record_one(cfg, lc, stats, via_process)
                if session is not None and session.id is not None:
                    cfg = self._fresh(cfg)                # (the folder may have changed meanwhile)
                    try:
                        for r in prune(cfg, protect={session.id}):
                            log(f"Clean-up: deleted old game {r['id']} ({r['size'] / 1e6:.0f} MB).")
                    except OSError as e:                  # (its drive was unplugged during the game)
                        log(f"No clean-up: the games folder cannot be opened ({short_error(e)}).")
                        self.tidied = False               # (so that check_folder looks at it now)
                    self.check_space(cfg)                 # (after the clean-up: what is left for the next game)
                    if self.once or self.stop.is_set():
                        return
                status.set_state("waiting")
                self._wait_until_gone(lc)
                log("Waiting for the next game...")
        except (Stopped, KeyboardInterrupt):
            log("Recorder stopped.")
        finally:
            status.set_state(None)
