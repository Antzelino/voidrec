"""Two things that need no game and no browser:
- multikills are the ones the game itself reports (its "Multikill" events), not worked out from kill times;
- config.json holds only what differs from the defaults, so better defaults reach people who did not choose otherwise."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import types
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DESKTOP_LOG, NO_DRIVE, PROJ, UNWRITABLE, fresh_project

fresh_project()
from voidrec import analyzers, config           # noqa: E402
from voidrec.util import read_json, write_json_atomic      # noqa: E402

res = []


def ok(c, m):
    res.append(bool(c))
    print(("PASS " if c else "FAIL ") + m, flush=True)


# ---------------------------------------------------------------- multikills
players = [{"champion": c, "aliases": [c.lower()]} for c in ("Ashe", "Zed", "Lux", "Brand", "Ahri", "Garen")]
events = []


def add(name, t, **kw):
    events.append({"EventID": len(events), "EventName": name, "EventTime": t, **kw})


def kill(t, killer, victim, streak=0, assisters=()):
    add("ChampionKill", t, KillerName=killer, VictimName=victim, Assisters=list(assisters))
    if streak:
        add("Multikill", t, KillerName=killer, KillStreak=streak)


# a penta whose last kill comes 25 s after the fourth: the game counts it, a fixed 10 s rule would not
for n, (t, victim) in enumerate([(10, "Zed"), (18, "Lux"), (26, "Brand"), (34, "Ahri"), (59, "Garen")], start=1):
    kill(t, "Ashe", victim, n if n > 1 else 0)
kill(100, "Ashe", "Zed"); kill(104, "Ashe", "Lux", 2)              # two double kills of their own
kill(200, "Ashe", "Zed"); kill(203, "Ashe", "Lux", 2)
kill(300, "Zed", "Ashe"); kill(305, "Zed", "Lux")                  # quick, but the game reports no multikill
marks = analyzers.run_all({"players": players, "me": {"index": 0}, "events": events}, {})
got = [(m["type"], m.get("tier"), m["t"], m.get("tEnd")) for m in marks]
ok(got == [("kill", 5, 10, 59), ("kill", 2, 100, 104), ("kill", 2, 200, 203), ("death", None, 300, None), ("kill_other", None, 305, None)],
   f"one marker per multikill, as the game counts it, and none for each of its kills: {got}")
ok(marks[0]["label"] == "Ashe: Penta Kill" and marks[0]["data"]["victims"] == ["Zed", "Lux", "Brand", "Ahri", "Garen"],
   f"with its victims: {marks[0]['data']['victims']}")

# a sixth and a seventh kill that the game reports as 5 again: one multikill of seven, and none of them is left over
events.clear()
for n, victim in enumerate(["Zed", "Lux", "Brand", "Ahri", "Garen", "Zed", "Lux"], start=1):
    kill(10 * n, "Ashe", victim, min(n, 5) if n > 1 else 0)
got = [(m["label"], m.get("tier"), m["t"], m.get("tEnd"), len(m["data"].get("victims", []))) for m in analyzers.run_all({"players": players, "me": {"index": 0}, "events": events}, {})]
ok(got == [("Ashe: Penta Kill+", 7, 10, 70, 7)], f"kills after a penta belong to it: {got}")

# events are in the order they begin: what happens during a multikill comes after it, also when its last kill is later still
events.clear()
kill(10, "Ashe", "Zed"); kill(12, "Brand", "Ashe"); kill(13, "Lux", "Ahri", assisters=["Ashe"]); kill(15, "Ashe", "Garen", 2)
kill(40, "Ashe", "Lux")
# somebody else's multikill has my death or my assist in it: these are my events, so they are there all the same (and after it)
kill(60, "Zed", "Ashe"); kill(61, "Zed", "Lux", 2); kill(62, "Zed", "Brand", 3)
kill(80, "Garen", "Brand"); kill(81, "Garen", "Zed", 2, assisters=["Ashe"])
# dead at the very moment of my own multikill's first kill, and the game reports that first
kill(90, "Zed", "Ashe"); kill(90, "Ashe", "Zed"); kill(92, "Ashe", "Lux", 2)
got = [(m["t"], m["type"], m["label"]) for m in analyzers.run_all({"players": players, "me": {"index": 0}, "events": events}, {})]
ok(got == [(10, "kill", "Ashe: Double Kill"), (12, "death", "Brand killed you"), (13, "assist", "Assist: Lux killed Ahri"), (40, "kill", "You killed Lux"),
           (60, "kill_other", "Zed: Triple Kill"), (60, "death", "Zed killed you"), (80, "kill_other", "Garen: Double Kill"), (81, "assist", "Assist: Garen killed Zed"),
           (90, "kill", "Ashe: Double Kill"), (90, "death", "Zed killed you")], f"what happens during a multikill comes after it; my own death and assist are never swallowed by somebody else's: {got}")

# ---------------------------------------------------------------- config.json
path = config.CONFIG_PATH
read = lambda: json.loads(path.read_text(encoding="utf-8"))
path.unlink()
cfg = config.load_config()
ok(read() == {"library_dir": config.DEFAULTS["library_dir"], "config_version": config.CONFIG_VERSION},
   f"a new config.json says only where the games go: {read()}")
ok(cfg["video_fps"] == 50 and cfg["video_quality"] == 36 and cfg["video_bitrate_mbps"] == 0 and cfg["clips_follow"], "everything else comes from the defaults")

# an earlier version's file, with everything spelled out and one own choice
lib = str(PROJ / "games")
old = {**config.DEFAULTS, "video_fps": 30, "video_quality": 30, "video_bitrate_mbps": 10, "config_version": 5, "library_dir": lib, "clips_dir": lib + "\\clips", "multikill_window": 10.0,
       "clip_before_seconds": 6, "viewer": {"host": "127.0.0.1", "port": 9000, "open_browser": True}}
path.write_text(json.dumps(old), encoding="utf-8")
cfg = config.load_config()
ok(read() == {"config_version": config.CONFIG_VERSION, "library_dir": lib, "clip_before_seconds": 6, "viewer": {"port": 9000}},
   f"an older file is cut down to your own choices: {read()}")
ok(cfg["clip_before_seconds"] == 6 and cfg["viewer"] == {"host": "127.0.0.1", "port": 9000, "open_browser": True}, "and means the same as before")

# pictures a second: what was only the default of its time follows today's; a choice stays, whichever number it is
for was, now in (({"config_version": 4, "video_fps": 60}, None), ({"config_version": 4, "video_fps": 30}, 30), ({"video_fps": 60}, None),
                 ({"config_version": 5, "video_fps": 30}, None), ({"config_version": 5, "video_fps": 60}, 60),
                 ({"config_version": 6, "video_fps": 60}, 60), ({"config_version": 7, "video_fps": 30}, 30),
                 ({"config_version": 7}, None)):
    path.write_text(json.dumps({"library_dir": lib, **was}), encoding="utf-8")
    config.load_config(); config.update_config({"seek_lead_seconds": 2})
    ok(read().get("video_fps") == now and config.load_config()["video_fps"] == (now or 50), f"{was} -> {read()}")
config.update_config({"video_fps": 30, "video_quality": 25})
ok(read()["video_fps"] == 30 and read()["video_quality"] == 25, "30 fps chosen today is kept, although it was the default once")
path.write_text(json.dumps({"library_dir": lib, "config_version": 7, "video_fps": 50, "video_quality": 25, "video_bitrate_mbps": 20}), encoding="utf-8")
config.update_config({"max_games": 9})
cfg = config.load_config()
ok((cfg["video_fps"], cfg["video_quality"], cfg["video_bitrate_mbps"]) == (50, 25, 20) and read()["video_bitrate_mbps"] == 20,
   f"the owner's own numbers mean the same after saving something else: {read()}")
path.write_text(json.dumps({"config_version": config.CONFIG_VERSION, "library_dir": lib, "viewer": {"port": 9000}}), encoding="utf-8")

config.update_config({"clip_before_seconds": 4.0, "seek_lead_seconds": 3, "max_games": 5, "clips_dir": lib + "/clips/"})
ok(read() == {"config_version": config.CONFIG_VERSION, "library_dir": lib, "max_games": 5, "viewer": {"port": 9000}},
   f"saving a default value removes the setting instead of fixing it: {read()}")
config.update_config({"max_games": 0, "library_dir": str(PROJ / "elsewhere")})
ok("max_games" not in read() and config.load_config()["clips_dir"] == str(PROJ / "elsewhere" / "clips"), "the clips folder follows the games folder")
config.update_config({"clips_dir": str(PROJ / "my clips")})
config.update_config({"library_dir": lib})
ok(config.load_config()["clips_dir"] == str(PROJ / "my clips"), "a clips folder of your own stays put")

# Windows refuses to replace a file while something has it open (Voidrec itself reading it, an antivirus looking at it):
# saving waits for that moment to pass
for what, target, save in (("settings", path, lambda: config.update_config({"max_games": 7})),
                           ("a game's record", PROJ / "record.json", lambda: write_json_atomic(PROJ / "record.json", {"n": 7}))):
    target.write_text(target.read_text(encoding="utf-8") if target.exists() else "{}", encoding="utf-8")
    held = open(target, encoding="utf-8")
    threading.Timer(0.3, held.close).start()
    try:
        save()
        saved = "7" in target.read_text(encoding="utf-8")
    except OSError as e:
        saved = repr(e)
    ok(saved is True, f"{what}: saved although the file was open elsewhere at that moment ({saved})")
config.update_config({"max_games": 0})

# two requests of the viewer at once: one reads a record (or the settings) while another rewrites it. Windows says "access
# denied" to either at the wrong instant, and a clip or a game then silently went missing from the list
record = PROJ / "busy.json"
write_json_atomic(record, {"n": 1})
for what, write, read_back in (("records", lambda: write_json_atomic(record, {"n": 1}), lambda: read_json(record)),
                               ("the settings", lambda: config.update_config({"max_games": 1}), config._read_raw)):
    trouble, until = [], time.monotonic() + 0.8

    def keep_doing(action):
        while time.monotonic() < until and not trouble:
            try:
                action()
            except Exception as e:
                trouble.append(f"{type(e).__name__}: {e}"[:120])

    threads = [threading.Thread(target=keep_doing, args=(action,)) for action in (write, write, read_back, read_back)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ok(not trouble, f"{what} can be read and rewritten by several at once: {trouble[:1]}")
ok(not list(PROJ.glob("busy.json*.tmp")) and not list(path.parent.glob("config.json*.tmp")), "no temporary files are left behind")
config.update_config({"max_games": 0})

# ---------------------------------------------------------------- is it a replay?
from voidrec import proc                        # noqa: E402
import subprocess                              # noqa: E402

# the real question to Windows, about a real program started with a replay file on its command line
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", r"C:\Replays\Some Folder\EUW1-123.rofl"])
try:
    line = proc._command_line(child.pid)
finally:
    child.kill()
ok("EUW1-123.rofl" in line and "Some Folder" in line, f"a program's command line can be read: ...{line[-45:]!r}")
ok(".cmdline(" not in (config.ROOT / "voidrec" / "proc.py").read_text(encoding="utf-8").replace("psutil's cmdline()", ""),
   "psutil's cmdline() is not used (it asks to read the program's memory)")


class FakeProcess:
    def __init__(self, pid, name):
        self.pid, self.info = pid, {"name": name}


def replay(*processes):
    """processes: (name, command line or None if Windows will not say)"""
    def command_line(pid):
        if processes[pid][1] is None:
            raise OSError("access denied")
        return processes[pid][1]
    proc._command_line, proc._OFF = command_line, False
    proc.psutil = type("FakePsutil", (), {"process_iter": staticmethod(
        lambda attrs=None: iter([FakeProcess(i, name) for i, (name, _) in enumerate(processes)]))})
    return proc.watching_replay()


GAME = "League of Legends.exe"
ok(replay((GAME, r'"C:\Riot Games\Game\League of Legends.exe" "C:\Users\x\Documents\Replays\EUW1-123.ROFL" "-SkipBuild"')) is True,
   "a game started with a replay file is a replay")
ok(replay((GAME, '"League of Legends.exe" "1.2.3.4 5000 key 123" "-Product=LoL"')) is False, "a normal game is not")
ok(replay(("ReplayBook.exe", "ReplayBook.exe a.rofl"), (GAME, "League of Legends.exe")) is False,
   "another program holding a replay file does not count")
ok(replay((GAME, None)) is None, "a command line that cannot be read is 'cannot tell', not a replay")

# ---------------------------------------------------------------- a drive getting full: told once per level, before a game
from voidrec import status as status_mod, watcher     # noqa: E402
said = []
status_mod.subscribe(lambda kind, data: said.append(data["title"]) if kind == "notify" else None)
w, room = watcher.Watcher(), {"free": 500e9}
watcher.free_space = lambda folder: room["free"]
cfg = {"library_dir": "X:\\voidrec\\games"}
w.check_space(cfg)
ok(said == [], "plenty of room: nothing is said")
room["free"] = 12e9; w.check_space(cfg); w.check_space(cfg)
ok(said == ["Voidrec: the drive is getting full"], f"under 20 GB: one warning, not one after every game: {said}")
room["free"] = 2e9; w.check_space(cfg)
ok(said[-1] == "Voidrec: the drive is almost full" and len(said) == 2, "under 3 GB: warned again, more urgently")
room["free"] = 10e9; w.check_space(cfg)
ok(len(said) == 2, "a little room freed (still low): no new warning")
room["free"] = 300e9; w.check_space(cfg); room["free"] = 15e9; w.check_space(cfg)
ok(len(said) == 3, "room again, then low again: warned again")

# ... and it goes by what the last games on this PC really took. (With a fixed 2 GB an hour, somebody whose games take 9 was
# promised room for 10 hours where there was room for 2, and heard that the next game may not fit only when it was too late.)
from voidrec import storage      # noqa: E402
texts = []
status_mod.subscribe(lambda kind, data: texts.append(data["text"]) if kind == "notify" else None)


def warning(gb):
    """what a Voidrec that has just been started says about this much room"""
    texts.clear(); room["free"] = gb * 1e9
    watcher.Watcher().check_space(cfg)
    return texts[-1] if texts else ""


def played(day, gb, minutes, **more):
    video = {"file": "x.mp4", "size": int(gb * 1e9), "duration": minutes * 60} if gb else None
    storage.save_game({"id": f"2026-12-{day:02}_20-00-00_Ahri", "video": video, **more})


FULL = "the next game may not fit"
ok(warning(15).startswith("15 GB left on X:. ") and "of games" not in texts[-1], f"no games yet: no guess how many would fit: {texts}")
for day in range(1, 8):
    played(day, 0.7, 20)                  # 2.1 GB an hour
ok("(about 7 hours of games)" in warning(15), f"small recordings: {texts}")
ok("(about 2 hours of games)" in warning(3.2) and FULL + " (recording one can take 3 GB)" in warning(2.9), f"small games fit until 3 GB are left: {texts}")
for day, (gb, minutes) in enumerate([(4.77, 29.4), (3.33, 22.2), (2.99, 19.9), (2.34, 15.8), (3.97, 24.6)], 10):
    played(day, gb, minutes)              # 1440p, 50 fps, better quality: 9.3 GB an hour
ok("(about 2 hours of games)" in warning(19), f"only the last five games count, not the small ones before them: {texts}")
ok("(about 80 minutes of games)" in warning(12), f"little room is given in minutes: {texts}")
ok(FULL not in warning(9.7) and "getting full" in said[-1], f"twice the biggest of them still fits: {texts}")
ok(FULL + " (recording one can take 10 GB)" in warning(9.4) and "almost full" in said[-1],
   f"a game is on the drive twice while it is recorded: warned in time, and why: {texts}")
played(20, None, 0); played(21, 0.05, 1.5)
ok("(about 2 hours of games)" in warning(19), f"a game without a video and a minute of Practice Tool say nothing about sizes: {texts}")
played(22, 11, 40, deleted=True)
ok(FULL in warning(21) and warning(23) == "", "a game deleted by hand still counts; and huge games are warned about above 20 GB too")
for f in storage.GAMES_DB.glob("*.json"):
    f.unlink()

# ---------------------------------------------------------------- the games drive is not connected: the window and the tray know it at
# once, a notification says it when League is open (before a game, while it can still be connected), and another when it is back.
# (Voidrec said it was waiting for a game, and then did not record it, without a word.)
from voidrec import app as app_mod      # noqa: E402
good = PROJ / "games"; good.mkdir(exist_ok=True); there = sorted(os.listdir(good))
ok([storage.folder_problem(f) for f in (good, NO_DRIVE, UNWRITABLE)] == [None, "drive", "folder"] and sorted(os.listdir(good)) == there,
   "a folder that works, one whose drive is not there, one Windows does not let us into; looking leaves nothing behind")
HERE = "X:\\voidrec\\games"
at, looks, real = {"now": 5000.0, "folder": HERE, "problem": None}, [], (watcher.time, watcher.load_config, watcher.folder_problem)
watcher.time = types.SimpleNamespace(monotonic=lambda: at["now"], time=time.time, strftime=time.strftime)
watcher.load_config = lambda: {"library_dir": at["folder"]}
watcher.folder_problem = lambda folder, write=True: looks.append(write) or (at["problem"] if folder == HERE else None)
status_mod.set_state("waiting")
w = watcher.Watcher()


def look(seconds, league, **changed):
    """The recorder looks at the folder `seconds` later: what the notifications say, and the tray icon."""
    at.update(changed, now=at["now"] + seconds); said.clear(); texts.clear()
    w.check_folder(league)
    return [*said], app_mod._describe(status_mod.snapshot())


MISSING, BACK, NOT = "Voidrec: the games drive is missing", "Voidrec: the games drive is back", "Not recording: the games drive is missing"
ok(look(0, False) == ([], "Waiting for a game"), "the folder is there: nothing is said")
w.tidied = True; looks.clear(); look(5, False); look(5, False)
ok(not looks, "nothing going on: the folder is left alone (a sleeping disk or network drive is not woken)")
w.tidied = False
ok(look(5, False, problem="drive") == ([], NOT) and status_mod.snapshot()["folder"] == {"path": HERE, "problem": "drive"},
   "its drive is not there, League is closed: the window and the tray know, no notification")
ok(look(5, True) == ([], NOT), "the PC has just started and League was opened at once: the drive gets a moment to turn up")
ok(look(5, True) == ([MISSING], NOT) and HERE in texts[0] and "click to choose another folder" in texts[0], f"still not there: said, and what to do: {texts}")
ok([look(5, True)[0], look(7200, True)[0], look(5, False)[0], look(60, True)[0]] == [[], [], [], [MISSING]], "said once, not over and over; again when League is opened another time")
ok([look(5, False)[0], look(60, True)[0]] == [[], []], "... but not after every short closing of it")
ok(look(5, True, problem=None) == ([BACK], "Waiting for a game") and texts == ["Your games are recorded again."] and status_mod.snapshot()["folder"] is None, f"the drive is back: said, too: {texts}")
ok([look(5, True, problem="drive")[0], look(5, True, problem=None)[0]] == [[], []], "gone for five seconds: not worth a word")
look(5, True, problem="drive"); ok([look(10, True)[0], look(5, True, folder="C:\\other")] == [[MISSING], ([], "Waiting for a game")], "another folder was chosen in Settings: no 'the drive is back'")
at["folder"], at["problem"] = HERE, None
# it opens, but no file can be put into it: said as well, and not tried all the time, whoever asks (the recorder every 5 s, Settings when it is
# opened and at every letter typed there): Windows' protection of folders tells the user about every try
from voidrec import server as server_mod      # noqa: E402
viewer = server_mod.app.test_client()
ask = lambda method, url, **k: getattr(viewer, method)(url, base_url="http://127.0.0.1", headers={"X-Voidrec": "1"}, **k)
tries, blocked, real_open = [], [True], os.open


def guarded_open(name, *a, **k):
    if ".voidrec-" in str(name):
        tries.append(at["now"])
        if blocked[0]:
            raise PermissionError(13, "Permission denied", str(name))
    return real_open(name, *a, **k)


watcher.folder_problem, at["folder"], os.open, storage.time = real[2], str(good), guarded_open, watcher.time
config.update_config({"library_dir": str(good)})
look(5, False); look(5, True); tries.clear()
first, seen = [], set()
for _ in range(24):
    first += look(5, True)[0]
    seen |= {ask("get", "/api/settings").get_json()["problem"], ask("post", "/api/folders", json={"library_dir": str(good), "clips_dir": "x"}).get_json()["problem"]}
ok(first == ["Voidrec: games are not recorded"] and seen == {"folder"} and look(5, True)[1] == "Not recording: cannot write to the games folder"
   and 1 <= len(tries) <= 2, f"no file can be written: said once, and tried {len(tries)} times in two minutes, with Settings open: {first} {seen}")
blocked[0] = False
ok(look(60, True) == (["Voidrec: the games folder can be used again"], "Waiting for a game") and ask("get", "/api/settings").get_json()["problem"] is None, f"... a minute after it works again that is noticed: {said}")
os.open, storage.time = real_open, time
watcher.time, watcher.load_config, watcher.folder_problem = real
status_mod.set_folder("", None); status_mod.set_state(None)

# ---------------------------------------------------------------- a typing mistake in config.json while somebody edits it by hand: the settings stay what they
# were until it is corrected. (The recorder stopped for good after the next game, until Voidrec was restarted, and nobody was told.)
config.update_config({"max_games": 4})
right, wrong = path.read_text(encoding="utf-8"), '{"library_dir": "C:\\games", "max_games": 3'
was, out = config.load_config(), io.StringIO()
with contextlib.redirect_stdout(out):
    path.write_text(wrong, encoding="utf-8")
    during = [config.load_config() for _ in range(3)]
    answer = ask("post", "/api/settings", json={"seek_lead_seconds": 1})
    untouched = path.read_text(encoding="utf-8") == wrong
    path.write_text(right, encoding="utf-8")
    after = config.load_config()
ok(during == [was] * 3 and after == was and out.getvalue().count("WARNING: There is a mistake in config.json") == 1 and "config.json can be read again" in out.getvalue(),
   f"a mistake in config.json: the settings stay, and the log says it once: {out.getvalue().splitlines()[0][24:160]}")
ok(answer.status_code == 409 and "mistake in config.json" in answer.get_json()["error"] and untouched, f"... Settings says why it cannot save, and does not write over it: {answer.get_json()}")
rounds = []


class Rounds(watcher.Watcher):
    """The recorder's loop without the games: after the first one there is a mistake in config.json, after the second it is corrected."""
    def _wait_for_game(self, cfg, lc):
        rounds.append(cfg["max_games"])
        if len(rounds) == 4:
            raise watcher.Stopped
        return {}, True

    def _record_one(self, *_):
        return None

    def _wait_until_gone(self, lc):
        path.write_text(wrong if len(rounds) == 1 else right.replace('"max_games": 4', '"max_games": 5'), encoding="utf-8")


real_catch_up, watcher.clientresult.catch_up = watcher.clientresult.catch_up, lambda *_: None
try:
    Rounds().run()
except BaseException as e:      # (SystemExit, until Jan 2027)
    rounds.append(repr(e))
watcher.clientresult.catch_up = real_catch_up
ok(rounds == [4, 4, 5, 5], f"... and the recorder goes on to the next game, with the settings from before, then with the new ones: {rounds}")
path.write_text(wrong, encoding="utf-8"); config._good = None
try:
    config.load_config(); started = None
except config.ConfigError as e:
    started = str(e)
path.write_text(right, encoding="utf-8")
ok(started and "line 1 column" in started, f"a Voidrec that starts like that has no settings to go on with, and says where the mistake is: {started}")
config.update_config({"max_games": 0})

# ---------------------------------------------------------------- a PC that is set up with a proxy: League and Voidrec itself are on this PC, so they are asked
# directly. (The proxy is for the internet and cannot reach them: no game was ever recorded on such a PC.)
import http.server      # noqa: E402
from voidrec import launcher      # noqa: E402
from voidrec.liveclient import LiveClient      # noqa: E402


class Here(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.reply(200, {"gameTime": 5.0, "app": "voidrec"})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.reply(200 if self.path == "/api/quit" else 409, {"asked": self.path, "header": self.headers.get("X-Voidrec")})

    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)


here = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Here)
threading.Thread(target=here.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{here.server_address[1]}"
proxies = {"HTTP_PROXY": "http://127.0.0.1:29993", "HTTPS_PROXY": "http://127.0.0.1:29993"}        # (nothing listens there)
real_url, launcher.viewer_url = launcher.viewer_url, lambda: url
os.environ.update(proxies)
try:
    answer = repr(LiveClient(url).game_stats())
except Exception as e:
    answer = repr(e)[:120]
ok(answer == repr({"gameTime": 5.0, "app": "voidrec"}), f"with a proxy: the game is asked directly: {answer}")
ok(launcher.viewer_up(1) and launcher.ask_viewer("/api/quit", post=True) == {"asked": "/api/quit", "header": "1"}, "... and so is a Voidrec that is already running (opened once more, updated, removed)")
try:
    launcher.ask_viewer("/api/update/apply", post=True); refused_by = None
except OSError as e:
    refused_by = str(e)
ok(refused_by and refused_by.startswith("409") and "/api/update/apply" in refused_by, f"... what it refuses is an error that says why: {refused_by}")
for name in proxies:
    del os.environ[name]
launcher.viewer_url = real_url
here.shutdown()

# ---------------------------------------------------------------- an error that stops nothing is in the log all the same, once. (It was nowhere: "the menu entry
# does nothing" could not be looked into)
from voidrec import tray as tray_mod, util as util_mod      # noqa: E402
icon_ = tray_mod.Tray("test", lambda: [], lambda: [] + 1)
heard = []
broken = [lambda kind, data: 1 / 0, lambda kind, data: heard.append(kind)]
status_mod._listeners += broken
out = io.StringIO()
with contextlib.redirect_stdout(out):
    for _ in range(3):
        status_mod.notify("t", "x")
        icon_._wndproc(None, tray_mod.WM_TRAY, 0, tray_mod.WM_LBUTTONUP)
        icon_._queue.append(lambda: {}["nothing"]); icon_._drain()
for fn in broken:
    status_mod._listeners.remove(fn)
text = out.getvalue()
ok(len(heard) == 3 and [text.count(e) for e in ("ZeroDivisionError", "TypeError", "KeyError")] == [1, 1, 1] and "Showing a notification failed" in text and "message 0x8001 failed" in text,
   f"errors in a notification, a click on the tray icon and its updates are logged once each, and nothing else stops: {[ln[24:110] for ln in text.splitlines() if 'failed:' in ln]}")
# the launcher writes into the log itself: what update.py says there reaches it, too (its own output goes nowhere)
lines, out = [], io.StringIO()
util_mod.log_to = lines.append
with contextlib.redirect_stdout(out):
    util_mod.log("the download failed (no connection)")
util_mod.log_to = None
ok(lines == ["the download failed (no connection)"] and not out.getvalue(), f"the launcher's entries go where it writes them: {lines}")

# ---------------------------------------------------------------- the tray menu names the version
items = [m for m in app_mod.App()._menu() if m]
line = [m for m in items if re.fullmatch(r"v0\.\d+\+?", m.text)]
ok(len(line) == 1 and not line[0].enabled and items[-1].text == "Quit Voidrec", f"a greyed-out version line above Quit: {[m.text for m in items]}")

# ---------------------------------------------------------------- the picture is recorded at the game's own size
from voidrec import capture      # noqa: E402
d = config.DEFAULTS
ok(capture.video_size(2560, 1440, d) == (2560, 1440) and capture.video_size(1600, 900, d) == (1600, 900)
   and capture.video_size(3840, 2160, d) == (3840, 2160), "by default the recording is as big as the game window, never scaled")
ok(capture.video_size(5120, 1440, d) == (4096, 1152), "a super-wide screen is narrowed to what H.264 encoders take (same shape)")
ok(capture.video_size(2560, 1440, dict(d, video_height=1080)) == (1920, 1080)
   and capture.video_size(1280, 720, dict(d, video_height=1080)) == (1280, 720), "a height set in config.json still limits, never enlarges")


# ---------------------------------------------------------------- when a recording is known to have failed
try:
    capture.Capture(d, Path(NO_DRIVE) / "x").start(); why = "it started"
except OSError as e:
    why = e
ok(isinstance(why, OSError), f"no recording without its folder: start() says so, the recorder then waits for it: {why}")
cap = capture.Capture(d, PROJ / "cap"); cap.dir.mkdir(); cap._began = time.monotonic()
ok(cap.trouble(300) is None, "started in the middle of a game: the first picture gets a moment (it said at once that the window could not be recorded)")
cap._began -= 60; late = cap.trouble(300)
cap._first_frame.set(); fine = cap.trouble(300); cap.dir.rmdir(); blink = cap.trouble(300); cap._gone_since -= 5; unplugged = cap.trouble(300)
ok("could not be recorded" in str(late) and fine is None and "is its drive connected?" in str(unplugged), f"no picture after a minute; the drive unplugged during the game: {late} / {unplugged}")
cap.dir.mkdir(); back = cap.trouble(300); cap.dir.rmdir()
ok(blink is None and back is None and cap.trouble(300) is None, "a network drive that is away for a moment is no reason to say that there is no video")


def ceiling(size):
    a = capture._encoder_args("h264_nvenc", d, size)[0]
    return float(a[a.index("-maxrate") + 1].rstrip("M"))


d = dict(config.DEFAULTS, video_fps=30, video_quality=30)
ok(ceiling((1920, 1080)) == 10 and ceiling((1600, 900)) == 10 and abs(ceiling((2560, 1440)) - 17.8) < 0.01,
   f"the busy-moment ceiling grows with a bigger picture, never shrinks: {ceiling((2560, 1440))}")

# ---------------------------------------------------------------- smoothness and picture quality, for every encoder
from voidrec import quality      # noqa: E402
FULL_HD = (1920, 1080)


def asked(enc, size=FULL_HD, **choice):
    """What ffmpeg is told: {option: value}, Mbps as numbers."""
    capture.FAKE = False       # (the real command, only looked at: nothing is started)
    cmd = capture._video_command("ffmpeg", (1, *size), enc, dict(config.DEFAULTS, **choice), Path("x.mkv"), size)
    capture.FAKE = True
    out = {k: v for k, v in zip(cmd, cmd[1:]) if k.startswith("-")}
    grab = cmd[cmd.index("-i") + 1]
    out["capture"] = int(re.search(r"(?:max_framerate|rate)=(\d+)", grab)[1])
    return {k: float(v[:-1]) if k in ("-b:v", "-maxrate", "-bufsize") and v.endswith("M") else v for k, v in out.items()}


for enc in capture.ENCODERS:
    a, b = asked(enc), asked(enc, video_fps=30)
    want = 30 if enc == "libx264" else 50
    ok((a["capture"], a["-r"], a["-g"]) == (want, str(want), str(want * 2)) and (b["capture"], b["-r"]) == (30, "30"),
       f"{enc}: {want} fps by default, 30 when chosen")
    small, sharp = asked(enc, video_quality=quality.SMALLER), asked(enc, video_quality=quality.SHARP)
    ok(small["-maxrate"] < a["-maxrate"] < sharp["-maxrate"] and (a["-maxrate"] > b["-maxrate"] or want == 30),
       f"{enc}: the limit follows both choices: {small['-maxrate']} < {a['-maxrate']} < {sharp['-maxrate']}; at 30 fps {b['-maxrate']}")
    if enc in quality.BITRATE_ENCODERS:
        ok(small["-b:v"] < a["-b:v"] < sharp["-b:v"] and asked(enc, video_fps=30, video_quality=30)["-b:v"] == 6 and 1.35 < a["-b:v"] / b["-b:v"] < 1.45,
           f"{enc}: so does the bitrate it aims for (at 30 fps and quality 30 as before): {small['-b:v']} < {a['-b:v']} < {sharp['-b:v']}")
        own = asked(enc, video_bitrate_mbps=20)
        ok(own["-b:v"] == 12 and own["-maxrate"] == 20, f"{enc}: a limit in config.json wins: {own['-b:v']}, at most {own['-maxrate']}")
    else:
        key = "-crf" if enc == "libx264" else "-cq"
        ok(int(small[key]) > int(a[key]) > int(sharp[key]), f"{enc}: the quality reaches it: {small[key]}, {a[key]}, {sharp[key]}")
owner = asked("h264_nvenc", (2560, 1440), video_fps=50, video_quality=25, video_bitrate_mbps=20)
ok((owner["-cq"], owner["-maxrate"], owner["-bufsize"], owner["-g"], owner["-r"]) == ("25", 35.6, 71.2, "100", "50"),
   f"the owner's own numbers give the same numbers as before there were choices")
ok(asked("libx264")["-sc_threshold"] == "0", "the processor, too, writes a complete picture every 2 s and nowhere else")
ok(asked("libx264", video_fps=24)["-r"] == "24", "fewer than 30 stays fewer, also on the processor")

# what Settings is told: the pictures a second that are really recorded, and sizes only where they hold
cache = PROJ / "enc-cache"; cache.mkdir(exist_ok=True)
ok(capture.last_encoder(cache) is None, "no game recorded yet: no encoder is known")
(cache / "encoder.txt").write_text("h264_amf", encoding="utf-8")
ok(capture.last_encoder(cache) == "h264_amf", "an older version's note counts until the next game")
capture._note_encoder(cache / "encoder.txt", "libx264")
ok(capture.last_encoder(cache) == "libx264" and capture._encoder_order(cache / "encoder.txt")[0] == "h264_amf",
   "a game recorded by the processor is known to Settings, but the graphics card is still tried first")
D = config.DEFAULTS
s = quality.for_settings(D, "libx264")
ok(s["fps"] == 30 and s["byProcessor"], "recorded by the processor: Settings says 30 fps, although 50 is the default")
gb = lambda enc=None, **c: quality.gb_per_hour(dict(D, **c), c.get("video_fps", 50), c.get("video_quality", 36), enc)
ok(gb(video_fps=30, video_quality=30) == {"1080p": 2.3, "1440p": 3.9}, f"what was measured is shown as measured: {gb(video_fps=30, video_quality=30)}")
for q, measured in ((16, 26.5), (20, 16.4), (26, 8.6), (30, 5.5), (36, 2.8), (41, 1.6), (48, 0.8), (51, 0.6)):     # (one whole game)
    ok(abs(gb(video_quality=q)["1440p"] - measured) <= max(0.1, measured * 0.1), f"quality {q}: about {gb(video_quality=q)['1440p']} GB, measured {measured}")
ok(gb() == {"1080p": 1.7, "1440p": 2.9} and abs(gb(video_quality=25, video_bitrate_mbps=20)["1440p"] - 9.5) < 0.4,
   f"the defaults, and the owner's settings (measured: 9.5 at 1440p): {gb()}, {gb(video_quality=25, video_bitrate_mbps=20)}")
ok(gb("h264_amf")["1080p"] == round((asked("h264_amf")["-b:v"] + 0.16) * 0.45, 1) and gb("h264_amf") != gb(),
   f"AMD's size comes from the bitrate it is asked for, not from NVIDIA's files: {gb('h264_amf')}")
s = quality.for_settings(dict(D, video_fps=60, video_quality=27), "h264_nvenc")
ok([c["name"] for c in s["smoothness"]] == ["30 fps", "50 fps", "60 fps"] and [c["name"] for c in s["levels"]] == ["Smaller files", "Normal", "Custom", "Sharp"],
   "a number of one's own is placed among the names")

# ---------------------------------------------------------------- "Game saved - click to watch it"
heard = []
status_mod.subscribe(lambda kind, data: heard.append(data) if kind == "notify" else None)
status_mod.notify("Game saved: Ahri", "Win - click to watch it.", game="2026-12-13_01-00-00_Ahri")
ok(heard and heard[-1]["game"] == "2026-12-13_01-00-00_Ahri", "a 'Game saved' notification says which game it is about")
ok("show" not in status_mod.snapshot(), "nothing is asked of the viewer before a notification is clicked")
status_mod.request_show("2026-12-13_01-00-00_Ahri")
first = status_mod.snapshot()["show"]
status_mod.request_show("2026-12-13_01-00-00_Ahri")
again = status_mod.snapshot()["show"]
ok(first["id"] == "2026-12-13_01-00-00_Ahri" and first["age"] < 5 and again["n"] == first["n"] + 1,
   f"clicking it asks the viewer to show that game, each click anew: {first} {again}")

# ---------------------------------------------------------------- ... a click on it reaches Voidrec (for real, with the mouse: tests/check_notification.py)
from voidrec import app as app_module, notifications, server, winsys       # noqa: E402

GAME = "2026-12-13_01-00-00_Ahri"
WINDOWS = """if True:        # what Windows does after a click: another program calls Voidrec's class
    import ctypes, sys, time
    from ctypes import POINTER, byref, c_ulong, c_void_p, c_wchar_p
    from voidrec.notifications import IID_INotificationActivationCallback
    from voidrec.procaudio import GUID, _call, _guid
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx(None, 0)
    ole32.CoCreateInstance.argtypes = [POINTER(GUID), c_void_p, c_ulong, POINTER(GUID), POINTER(c_void_p)]
    voidrec, end = c_void_p(), time.monotonic() + 20
    while ole32.CoCreateInstance(byref(_guid(sys.argv[1])), None, 4, byref(IID_INotificationActivationCallback), byref(voidrec)) < 0:
        assert time.monotonic() < end, "nobody answers"
        time.sleep(0.05)
    for about in sys.argv[2:]:
        assert _call(voidrec, 3, (c_wchar_p, "Voidrec"), (c_wchar_p, about), (c_void_p, None), (c_ulong, 0)) == 0"""
notifications.CLASS_ID = "{" + str(uuid.uuid4()) + "}"         # (never the owner's Voidrec)
clicks, older = [], []
notices = notifications.Notifications(clicks.append, lambda *notice: older.append(notice))
r = subprocess.run([sys.executable, "-c", WINDOWS, notifications.CLASS_ID, GAME, ""], cwd=PROJ, capture_output=True, text=True, timeout=60)
ok(clicks == [GAME, ""], f"Windows' call after a click arrives, with the game the notification was about: {clicks} {r.stderr[-300:]}")
ok("notifications\tregister" in DESKTOP_LOG.read_text(encoding="utf-8"), "(what Windows has to know beforehand is only logged under the tests)")
with notifications._Borrowed() as w:
    said = notifications._xml('Kai\'Sa & "Ahri" <3', "one\ntwo \x07 \U0001F600 -", True, GAME)
    ok(notifications._document(w, said) and "\x07" not in said, "whatever is in the text, Windows can read the notification")
    ok("<text>\u26a0" in said and "\u26a0" not in notifications._xml("A", "b", False, "") and "<image" not in said,
       "a problem has a warning sign in its title, not a picture (Windows may then draw nothing at all)")


def refuses(*notice):
    raise OSError("not today")


notifications._show = refuses
notices.show("The title", "The text", True, GAME)
end = time.monotonic() + 20
while not older and time.monotonic() < end:
    time.sleep(0.01)
ok(older == [("The title", "The text", True)], f"a notification Windows does not take is shown as the older kind: {older}")


def click_opens(running):
    """What a click on a notification opens: while Voidrec is running, or when Windows starts it for the click."""
    class Page:
        def serve_forever(self, poll_interval):
            pass
    asked, a = [], app_module.App()
    real = winsys.open_viewer, server.make_server
    winsys.open_viewer, server.make_server = asked.append, Page
    try:
        if running:
            a.server = Page()
        a._notice_clicked(GAME)
        early = list(asked)
        if not running:
            a._serve()
        end = time.monotonic() + 20
        while not asked and time.monotonic() < end:     # (it is done in a thread)
            time.sleep(0.01)
    finally:
        winsys.open_viewer, server.make_server = real
    return early, asked, status_mod.snapshot()["show"]["id"]


ok(click_opens(True)[1:] == ([server.url()], GAME), "a click on a notification opens Voidrec on its game")
ok(click_opens(False) == ([], [server.url()], GAME), "if Windows starts Voidrec for it, the window opens once there is a page to show")

# ---------------------------------------------------------------- Windows' sound capture leaks handles: a restart gives them back


def restart_for(piled_up, idle_after):
    """What the app's watcher does when `piled_up` handles have come since it started, and it is busy for a while (or for good)."""
    counts = iter([500])
    real = app_module._handles, app_module.CODE_CHECK, app_module.HANDLE_CHECK
    app_module._handles = lambda: next(counts, 500 + piled_up)
    app_module.CODE_CHECK, app_module.HANDLE_CHECK = 0.005, 0.0
    a, looks, asked = app_module.App(), [], []

    def idle():
        looks.append(1)
        if len(looks) >= 60:
            a.finished.set()              # (enough looking)
        return idle_after is not None and len(looks) > idle_after

    def quit_(code=0):
        asked.append((code, len(looks)))
        a.finished.set()

    a.idle, a.quit = idle, quit_
    giving_up = threading.Timer(0.6, a.finished.set)
    giving_up.start()
    try:
        a._watch_code()
    finally:
        giving_up.cancel()
        app_module._handles, app_module.CODE_CHECK, app_module.HANDLE_CHECK = real
    return asked


ok(restart_for(app_module.HANDLE_LIMIT + 1, idle_after=5) == [(app_module.EXIT_RESTART, 6)],
   "enough handles left behind by the sound capture: Voidrec restarts itself, and only once it is idle")
ok(restart_for(app_module.HANDLE_LIMIT + 1, idle_after=None) == [], "... never while a game is on")
ok(restart_for(app_module.HANDLE_LIMIT - 1, idle_after=0) == [], "... and not for fewer")

# ---------------------------------------------------------------- icons: one slow download holds up no other icon
# (It held all of them: a picture already on disk waited until another one had come from Riot, or given up after 8 s.)
from voidrec import icons, names as names_mod      # noqa: E402

slow_started, release = threading.Event(), threading.Event()
PNG = b"\x89PNG\r\n\x1a\n" + bytes(40)


class Answer:
    def __init__(self, data):
        self.data = data
        self.content = data if isinstance(data, bytes) else b""

    def json(self):
        return self.data


def fake_get(url, **kw):
    if url.endswith("/api/versions.json"):
        return Answer(["1.0"])
    if url.endswith("/data/en_US/champion.json"):
        return Answer({"data": {c: {"id": c, "name": c} for c in ("Ahri", "Zed", "Lux", "Ornn")}})
    if url.endswith("/Lux.png") or url.endswith(names_mod.GAME_PICTURES["turret-red"]):
        slow_started.set()           # Riot answers slowly for this one...
        if not release.wait(60):
            raise TimeoutError("never released")
    return Answer(PNG)


real_get, icons._get = icons._get, fake_get
BASE_URL = "http://riot.invalid"
ok(icons.champion_icon("Ahri", BASE_URL) is not None and icons.game_picture("turret-blue", BASE_URL) is not None,
   "icons: Ahri's and the blue turret's are downloaded and kept")
slow = [threading.Thread(target=icons.champion_icon, args=("Lux", BASE_URL)),
        threading.Thread(target=icons.game_picture, args=("turret-red", BASE_URL))]
for t in slow:
    t.start()
ok(slow_started.wait(20), "icons: a slow download is under way (Lux)")
got = {}
others = threading.Thread(target=lambda: got.update(ahri=icons.champion_icon("Ahri", BASE_URL), zed=icons.champion_icon("Zed", BASE_URL),
                                                    blue=icons.game_picture("turret-blue", BASE_URL),
                                                    minion=icons.game_picture("minion-melee-blue", BASE_URL)))
others.start()
others.join(20)
ok(not others.is_alive() and all(got.get(k) for k in ("ahri", "zed", "blue", "minion")) and not release.is_set(),
   f"icons: while it is still coming, a kept icon is served and other ones are downloaded ({sorted(k for k, v in got.items() if v)})")
release.set()
for t in [*slow, others]:
    t.join(20)
ok((icons.CACHE / "champion" / "Lux.png").is_file() and (icons.CACHE / "game" / "turret-red.png").is_file(),
   "icons: and the slow ones arrive too")

# Riot's server does not answer: one picture waits for that, not every one (the ten champions of a game waited one after another, 8 s
# each, and the page's other requests behind them)
import requests      # noqa: E402
asked, answers = [], [False]


def server(url, timeout=None):
    asked.append(url)
    if not answers[0]:
        time.sleep(0.1)
        raise requests.ConnectTimeout("no answer")
    answer = fake_get(url)
    answer.raise_for_status = lambda: None
    return answer


icons._get, icons.requests = real_get, types.SimpleNamespace(get=server, RequestException=requests.RequestException)
(icons.CACHE / "champions.json").unlink()
TEN = ["Garen", "Yasuo", "Sona", "Teemo", "Ziggs", "Brand", "Vayne", "Jinx", "Ashe", "Ornn"]
out, got = io.StringIO(), []
with contextlib.redirect_stdout(out):
    threads = [threading.Thread(target=lambda c=c: got.append(icons.champion_icon(c, BASE_URL))) for c in TEN]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    got.append(icons.champion_icon("Ahri", BASE_URL))
ok(got == [None] * 11 and len(asked) == 1 and out.getvalue().count("riot.invalid does not answer") == 1, f"icons: the server does not answer: asked {len(asked)} time for eleven champions, and the log says so")
answers[0] = True; icons._silent[BASE_URL.split("/")[2]] -= icons.SILENT_SECONDS
later = [icons.champion_icon(c, BASE_URL) for c in ("Ornn", "Ahri")]
ok(all(later) and len(asked) > 1, f"icons: a minute later it is asked again, and the pictures come: {[p and p.name for p in later]}")
# a name that is not in Riot's list: the list is fetched again in case it is a new champion, but not for every such name
asked.clear()
fresh = [icons.champion_icon(n, BASE_URL) for n in ("Nobody", "Somebody")], len(asked)
index = read_json(icons.CACHE / "champions.json"); index["fetched"] -= icons.FAIL_RETRY_SECONDS + 1; write_json_atomic(icons.CACHE / "champions.json", index)
older = [icons.champion_icon(n, BASE_URL) for n in ("Anybody", "Everybody", "Whoever")], [u.rsplit("/", 1)[1] for u in asked]
ok(fresh == ([None, None], 0) and older == ([None] * 3, ["versions.json", "champion.json"]), f"icons: five unknown names, and the list is fetched once: {older[1]}")

# ---------------------------------------------------------------- "Show in folder" with a comma in the path
# (Explorer takes a comma as the end of the path: "X:\Videos, games\a.mp4" opened This PC, nothing selected. In quotes,
# measured on this PC, the folder opens with the file selected - also with spaces, commas, ; = ' % ( ) in the names,
# and [ ] { } & # ~ ` @ "%TEMP%", other languages, emoji, a full stop at the end, and a path of 259 characters.)
from voidrec import clips as clips_mod      # noqa: E402
ok(clips_mod.reveal_command(r"X:\Videos, games\clips\Penta, finally.mp4") == r'explorer /select,"X:\Videos, games\clips\Penta, finally.mp4"',
   "Show in folder: Explorer gets the whole path in quotes, commas and all")

# ---------------------------------------------------------------- a clip's name: everything Windows allows in a file's name, and
# nothing else (the letters-and-digits rule it had until Dec 2026 made "KaiSa ChoGath 2v5" of "Kai'Sa & Cho'Gath (2v5)")
NASTY = "100% [real] & Kai'Sa's (2v5) #1, very; long! = {ok} ~ `x` @ \u00e9 \ud55c\uad6d \U0001f600"
NAMES = PROJ / "names, 100% [x] & y"
NAMES.mkdir()


def refused(name, folder=NAMES):
    try:
        clips_mod.check_name(name, folder)
    except clips_mod.BadName as e:
        return str(e)


for name in (NASTY, "-y", "%03d", "%TEMP%", "Wait for it...", ".hidden", "a  b", "Con air", "com0", "Console", "\uff1f\uff1a", "\u200bx\x7f"):
    f = NAMES / f"{clips_mod.check_name(name, NAMES)}.mp4"
    f.write_bytes(b"x")
    ok(f.stem == name and f.name in os.listdir(NAMES), f"clip name: {ascii(name)} is kept as it is, and Windows makes that file")
ok(clips_mod.check_name("  Penta \n", NAMES) == "Penta" and clips_mod.check_name(None, NAMES) == clips_mod.check_name("  ", NAMES) == "", "clip name: spaces around it are dropped")
wrong = {c: refused(f"a{c}b") for c in '\\/:*?"<>|'}
ok(all(m == f"Windows doesn't allow {c} in a file name." for c, m in wrong.items()), f"clip name: each character Windows refuses is refused, and named: {wrong}")
ok(refused("a/b?c/d") == "Windows doesn't allow / ? in a file name." and refused("a\tb") == "Windows doesn't allow invisible characters in a file name."
   and refused("a:\0") == "Windows doesn't allow : or invisible characters in a file name.", "clip name: several at once, and invisible ones")
devices = ["con", "CON", "Nul", "prn", "aux", "com1", "LPT9", "com\u00b9", "conin$", "con.nice", "nul .x"]
ok(all("doesn't allow a file called" in (refused(n) or "") for n in devices), f"clip name: not the names Windows keeps for devices: {[n for n in devices if not refused(n)]}")
ok(refused("...") and refused("a\ud83d"), f"clip name: nor only full stops, nor half an emoji: {refused('...')} / {refused(chr(97) + chr(0xd83d))}")
room = 259 - len(str(NAMES)) - 1 - len(".mp4")
ok(not refused("x" * room) and not refused("\U0001f600" * (room // 2)) and "is 1 character too long" in refused("x" * (room + 1)) and "is 2 characters too long" in refused("x" * room + "\U0001f600"),
   f"clip name: as long as the whole path can be, an emoji counts for two: {refused('x' * (room + 1))}")
ok(not refused("x" * 200, "X:\\" + "d" * 280) and refused("x" * 252, "X:\\" + "d" * 280) and refused("x" * 252, "X:\\"), "clip name: never longer than a file's name can be")
longest = NAMES / ("x" * room + ".mp4")
longest.write_bytes(b"x")
# Copy file with such names, for real, on a clipboard of its own (the owner's is left alone)
files = [str(f.resolve()) for f in NAMES.iterdir()]
r = subprocess.run([sys.executable, str(Path(__file__).with_name("own_clipboard.py")), *files], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL)
got = json.loads(r.stdout) if r.returncode == 0 else r.stderr[-500:]
ok(got == [[f] for f in files] and str(longest) in files, f"Copy file: another program gets exactly that file, whatever its name ({len(files)} names)" + ("" if got == [[f] for f in files] else f": {got}"))

# ---------------------------------------------------------------- clips of the very same seconds are the same size, to the byte: each keeps its own file, also
# when they are renamed in Explorer. (Both rows then showed one of the two files, and the other one was in no list any more.)
SAME = PROJ / "same size"
SAME.mkdir()
config.update_config({"clips_dir": str(SAME)})
storage.CLIPS_DB.mkdir(parents=True, exist_ok=True)


def clip_record(cid, file, **more):
    write_json_atomic(storage.CLIPS_DB / f"{cid}.json", {"id": cid, "name": Path(file).stem, "file": file, "bytes": 5000, "createdAt": f"2026-12-01T10:00:0{len(cid)}", **more})


def made(cid, file, **more):
    (SAME / file).write_bytes(b"x" * 5000)
    clip_record(cid, file, **more)


def listed():
    return {c["id"]: c["file"] for c in clips_mod.list_clips(config.load_config())}


made("a", "Penta.mp4"); made("bb", "Penta (2).mp4")
(SAME / "Penta.mp4").rename(SAME / "Zed.mp4")
ok(listed() == {"a": "Zed.mp4", "bb": "Penta (2).mp4"} == listed(), f"two clips of the same size, one renamed in Explorer: each has its own file: {listed()}")
(SAME / "Zed.mp4").rename(SAME / "1.mp4"); (SAME / "Penta (2).mp4").rename(SAME / "2.mp4")
both = listed()
ok(sorted(both.values()) == ["1.mp4", "2.mp4"] and listed() == both, f"... both renamed: still one each: {both}")
# a deleted clip comes back when its file is restored, but not because a new clip has the name it had
clip_record("old", "Ace.mp4", deleted=True); made("new1", "Ace.mp4")
ok({k: v for k, v in listed().items() if v == "Ace.mp4"} == {"new1": "Ace.mp4"}, f"a clip is deleted and made again under the same name: it is there once: {listed()}")
clip_record("new1", "Ace.mp4", deleted=True)
ok(len([v for v in listed().values() if v == "Ace.mp4"]) == 1 and len(listed()) == 3, f"... deleted again and restored: once, too: {listed()}")

# a clip of an early version has its data beside it, which cannot be removed for the moment: it is one clip all the same (it was one more
# each time the list was looked at)
(SAME / "early.mp4").write_bytes(b"y" * 4000); (SAME / "early.jpg").write_bytes(b"a picture")
js = SAME / "early.json"; js.write_text(json.dumps({"id": "early", "name": "early", "videoStart": 1, "videoEnd": 2, "duration": 1}), encoding="utf-8")
out = io.StringIO()
with contextlib.redirect_stdout(out), open(js, "rb"):
    seen = [len(listed()) for _ in range(4)]
ok(seen == [4] * 4 and out.getvalue().count("could not move the data of clip early") == 1 and js.exists(), f"a file of an early clip cannot be removed: {seen} clips at each look, and the log says it once")
ok(len(listed()) == 4 and sorted(f.name for f in SAME.iterdir() if f.stem == "early") == ["early.mp4"] and (storage.CLIPS_DB / "early.jpg").read_bytes() == b"a picture", "... it is removed as soon as it can be, and the clip's picture was kept")
config.update_config({"clips_dir": ""})
for f in storage.CLIPS_DB.iterdir():
    f.unlink()

# ---------------------------------------------------------------- Voidrec is removed, with its settings: never a video, wherever the games are. (A games folder
# without a drive is one inside the data folder, and that was deleted as a whole, although the question says that the videos stay.)
from voidrec import install as install_mod      # noqa: E402
OWN = ["config.json", "config.json.12-3.tmp", "cache/window/Default/Preferences", "cache/champion/Ahri.png", "logs/voidrec.log", "reports/x.zip",
       "library/games/g.json", "library/clips/c.json", "library/clips/c.jpg"]


def left_of(*games):
    data = PROJ / "data to delete"
    for f in (*OWN, *games):
        (data / f).parent.mkdir(parents=True, exist_ok=True)
        (data / f).write_bytes(b"x")
    install_mod.remove_data(data)
    left = sorted(p.relative_to(data).as_posix() for p in data.rglob("*") if p.is_file())
    for p in sorted(data.rglob("*"), reverse=True) if data.exists() else ():
        p.rmdir() if p.is_dir() else p.unlink()
    there = data.exists()
    if there:
        data.rmdir()
    return left, there


ok(left_of() == ([], False), "the data folder goes, with everything Voidrec made in it")
for games in (["my games/a.mp4", "my games/clips/Penta.mp4", "my games/notes.txt", "my games/unfinished/x/video.mkv"], ["a.mp4", "clips/Penta.mp4"],
              ["library/a.mp4", "library/clips/Penta.mp4"], ["cache/a.mp4", "logs/unfinished/x/audio.mka"]):
    ok(left_of(*games) == (sorted(games), True), f"... but not the games in it: {games}")

# ---------------------------------------------------------------- the viewer hears of the recorder's changes at once
# (it asked every 3 s: a game that was just saved took up to 3 s to show up)
seq = status_mod.snapshot()["seq"]
ok(status_mod.wait_change(seq, 0.05) == seq, "status: with nothing new, a page waiting for news waits")
woke = {}
waiter = threading.Thread(target=lambda: woke.update(seq=status_mod.wait_change(seq, 30), at=time.monotonic()))
waiter.start()
changed_at = time.monotonic()
status_mod.set_state("loading")
waiter.join(30)
ok(woke.get("seq") == status_mod.snapshot()["seq"] != seq and woke["at"] - changed_at < 10,
   f"status: a change wakes it at once ({(woke.get('at', 0) - changed_at) * 1000:.0f} ms)")
status_mod.set_state(None)

# ---------------------------------------------------------------- Win / Lose from the League client (no "GameEnd" seen)
import base64, http.server, os                      # noqa: E402,E401
from datetime import datetime, timezone             # noqa: E402
from voidrec import clientresult, storage            # noqa: E402

started = time.time()


def played(ago, length, win):
    return {"gameCreationDate": datetime.fromtimestamp(started - ago, timezone.utc).isoformat().replace("+00:00", "Z"),
            "gameDuration": length, "participants": [{"stats": {"win": win}}]}


history = [played(1500, 1131, True), played(7, 700, True)]       # an earlier game as long, and a recent one of another length
ok(clientresult.pick(history, started, 1131) is None, "result: another game's result is never taken")
ok(clientresult.pick([*history, played(7, 1131, False)], started, 1130.6) == "Lose", "result: this game's is")
asked = []
server = {"ready_after": 2, "account": "Tester", "games": [played(7, 1131, False), *history]}


class Client(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if "current-summoner/matches" in self.path:
            asked.append(self.headers.get("Authorization"))
            body = {"games": {"games": server["games"] if len(asked) > server["ready_after"] else history}}
        else:
            body = {"gameName": server["account"]}
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(body).encode())


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 29993), Client)
threading.Thread(target=srv.serve_forever, daemon=True).start()
lock = PROJ / "lockfile"
lock.write_text("LeagueClient:1:29993:secret-word:http")
os.environ["VOIDREC_TEST_LOCKFILE"] = str(lock)
record = lambda gid: read_json(storage.game_record_path(gid))


def game(gid, length=1131, riot="Tester#EUW", **kw):
    storage.save_game({"id": gid, "result": None, "status": "complete", "duration": length, "me": {"index": 0},
                       "startedAt": datetime.fromtimestamp(started).isoformat(), "players": [{"riotId": riot}], **kw})


told = []
game("g1")
changes = status_mod.snapshot()["library"]
clientresult.fill_in("g1", started, 1131.0, done=told.append, tries=200, every=0.05).join(30)
got = record("g1")
ok(got["result"] == "Lose" and got["resultAsked"] and got["status"] == "complete" and len(asked) == 3,
   f"result: asked until the client has the game, then written into the record ({got['result']}, asked {len(asked)} times)")
ok(status_mod.snapshot()["library"] == changes + 1, "result: the viewer's page is told that a game changed")
ok(told == ["Lose"] and not clientresult.busy(), f"result: and only then the notification is sent, with it: {told}")
ok(asked[0] == "Basic " + base64.b64encode(b"riot:secret-word").decode(), "result: with the lockfile's password")

stop = threading.Event()
game("g2")                          # in the history
game("g3", length=500)              # not in it
game("g4", riot="Smurf#EUW")        # another account's
asked.clear(); server["ready_after"] = 0
clientresult.catch_up(stop, every=0.05).join(30)
ok((record("g2")["result"], record("g2")["resultAsked"]) == ("Lose", True), "at start: an older game gets its result")
ok(record("g3")["result"] is None and record("g3")["resultAsked"], "at start: one the history lacks is noted as asked")
ok(record("g4").get("resultAsked") is None, "at start: another account's game is left for when that account is signed in")
server["account"] = "Smurf"
clientresult.catch_up(stop, every=0.05).join(30)
ok(record("g4")["result"] == "Lose", "at start: and gets it then")
asked.clear()
ok(clientresult.catch_up(stop) is None and not asked, "at start: a game already asked about is never asked about again")
srv.shutdown()

# the client is not there: the notification is sent all the same, and the game is looked up at a later start
lock.unlink()
told.clear(); game("g5")
clientresult.fill_in("g5", started, 1131.0, done=told.append, tries=200, every=0.01).join(30)
ok(told == [None] and record("g5").get("resultAsked") is None, "result: no client = notification without it, and not noted as asked")
waiting = clientresult.catch_up(stop, every=0.01)
stop.set(); waiting.join(30)
ok(not waiting.is_alive() and record("g5").get("resultAsked") is None, "at start: waits for the client until Voidrec closes")
logged = "".join(p.read_text(encoding="utf-8") for p in (PROJ / "logs").glob("*.log"))
ok("secret-word" not in logged, "result: the password is never logged")

# ---------------------------------------------------------------- a game of an older version: what its video is like
# The page draws everything in its final place before the video has loaded, so it has to be told the video's length and shape.
# Older versions did not write all of it down: it is looked up when such a game is opened, once.
from voidrec import server as viewer             # noqa: E402

page, looked, real = viewer.app.test_client(), [], viewer.probe
(PROJ / "games").mkdir(exist_ok=True)
(PROJ / "games" / "old.mp4").write_bytes(b"a video")
game("old", video={"file": "old.mp4", "offset": 2.0, "fps": 50.0, "duration": 99.5, "size": 7}, players=[{"champion": "Ahri"}])


def look(path, timeout=None):
    looked.append(timeout)
    if len(looked) == 1:
        raise subprocess.TimeoutExpired("ffmpeg", timeout)         # (a drive that has to wake up first)
    storage.save_game({**record("old"), "result": "Win"})          # (its result arrives at this very moment)
    return {"duration": 99.504, "fps": 50.0, "width": 2560, "height": 1440}


viewer.probe = look
try:
    storage.MOVING.set()
    moving = page.get("/api/games/old")
    storage.MOVING.clear()
    ok(moving.status_code == 200 and not looked, "an older game while the videos are being moved: its video is left alone (Windows cannot move an open file)")
    with contextlib.redirect_stdout(io.StringIO()) as logged:
        slow = page.get("/api/games/old")
    ok(slow.status_code == 200 and slow.json["video"]["duration"] == 99.5 and 0 < looked[0] <= 5 and "picture size of the video of old (TimeoutExpired" in logged.getvalue(),
       f"an older game whose video cannot be looked at: opens all the same, soon, and the log says so ({slow.status_code}, given {looked[0]} s)")
    got = page.get("/api/games/old").json
    kept = record("old")
    ok([got["video"].get(k) for k in ("width", "height", "duration", "offset")] == [2560, 1440, 99.504, 2.0] and kept["video"] == got["video"],
       f"an older game: the size of the picture is looked up when it is opened, and written down: {kept['video']}")
    ok(kept["result"] == got["result"] == "Win", "... and a result that arrived meanwhile is not lost")
    page.get("/api/games/old")
    ok(len(looked) == 2, f"... and never looked up again ({len(looked) - 1} time)")
finally:
    viewer.probe = real

# ---------------------------------------------------------------- an install from before the rename (lolrec)
from voidrec import oldname                      # noqa: E402
from voidrec.launcher import FileLock            # noqa: E402

base = PROJ / "rename"
old, new = base / "lolrec", base / "voidrec"
(old / "logs").mkdir(parents=True)
(old / "config.json").write_text('{"library_dir": "X:/games"}')
(old / "logs" / "lolrec.log").write_text("before")
real, env_data = oldname.DATA, os.environ.pop("VOIDREC_DATA", None)
oldname.DATA = new
try:
    running = FileLock(old / "cache" / "lolrec.lock")
    running.acquire()
    ok("still running" in oldname.adopt_data() and old.is_dir() and not new.exists(),
       "while the old lolrec runs, nothing moves and Voidrec says to quit it")
    running.release()
    ok(oldname.adopt_data() == "" and not old.exists() and (new / "config.json").read_text() == '{"library_dir": "X:/games"}',
       "lolrec's data folder gets the new name, settings and all")
    ok((new / "logs" / "voidrec.log").read_text() == "before", "... and so does the log")
    old.mkdir()
    (old / "config.json").write_text("{}")
    ok(oldname.adopt_data() == "" and old.is_dir() and "X:/games" in (new / "config.json").read_text(),
       "a data folder Voidrec already has is never replaced")
finally:
    oldname.DATA = real
    if env_data is not None:
        os.environ["VOIDREC_DATA"] = env_data

print(f"{res.count(True)} passed, {res.count(False)} failed")
raise SystemExit(1 if False in res else 0)
