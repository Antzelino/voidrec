import shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROJ, fresh_project
import http.server, json, threading, time
fresh_project()
import voidrec.watcher as W, voidrec.proc as proc
from voidrec.config import load_config
from voidrec.liveclient import LiveClient

MODE = {"mode": "ARAM", "replay": False}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/replay/playback" and not MODE["replay"]:
            self.send_response(404); self.end_headers(); return
        body = {"gameMode": MODE["mode"], "gameTime": 5.0} if "gamestats" in self.path else {}
        d = json.dumps(body).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(d)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 29994), H); threading.Thread(target=srv.serve_forever, daemon=True).start()

made = []; starts = []
class FakeCapture:
    """Stands in for the recorder: 'records' a file, remembers whether it was kept or discarded."""
    def __init__(self, cfg, workdir, **kw):
        self.dir = Path(workdir); self.file = None; self.problem = None; self.audio_problem = None; self.discarded = False
    @property
    def rec_start(self): return self._t0
    def start(self): starts.append(1); self._t0 = time.monotonic()
    def trouble(self, s): return None
    def describe(self): return "(a stand-in recorder)"
    def watch(self): pass
    def abort(self): pass
    def stop(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.file = self.dir / "video.mp4"; self.file.write_bytes(b"x" * 1000); made.append(self); return self.file
    def discard(self):
        self.discarded = True; shutil.rmtree(self.dir, ignore_errors=True)
W.Capture = FakeCapture
cfg = load_config(); cfg["live_client_url"] = "http://127.0.0.1:29994"
lc = LiveClient(cfg["live_client_url"]); w = W.Watcher()
def ok(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

MODE["replay"] = True
caps = []
_orig = W.Capture
W.Capture = lambda *a, **k: caps.append(_orig(*a, **k)) or caps[-1]
ok(w._record_one(cfg, lc, {"gameMode": "ARAM", "gameTime": 5}, False) is None and caps[-1].discarded, "a replay is not kept (the recording is thrown away)")
MODE["replay"] = False
# the usual way to know: League started the game with a replay file (the answer above needs a League setting that is off)
real_check, proc.watching_replay = proc.watching_replay, lambda: True
n = len(starts)
ok(w._record_one(cfg, lc, None, True) is None and len(starts) == n, "a replay file on the game's command line: nothing is filmed")
proc.watching_replay = real_check
# every game mode is recorded - even if an old config.json still lists record_modes (no longer a setting)
class FakeSession:
    def __init__(self, *a, **k): self.stats = None
    def run(self, stats): self.stats = stats
real_session, W.Session = W.Session, FakeSession
r = w._record_one(dict(cfg, record_modes=["ARAM"]), lc, {"gameMode": "CLASSIC", "gameTime": 5}, False)
W.Session = real_session
ok(isinstance(r, FakeSession) and r.stats["gameMode"] == "CLASSIC" and len(starts) == 2, "any game mode is recorded (an old record_modes list is ignored)")
proc.available = lambda: True; proc.game_running = lambda: False
cfg3 = dict(cfg, loading_timeout_seconds=30)
dead = LiveClient("http://127.0.0.1:29993")
t = time.time(); r = w._record_one(cfg3, dead, None, True)
ok(r is None and caps[-1].discarded and time.time() - t < 25, f"process vanished before the game started -> discarded after {time.time()-t:.1f}s")
ok(len(starts) == 3, "each of the three cases started a recording")
# quitting Voidrec in the middle of a game: the recorder stops quickly and saves the game as far as it got
import threading
stop = threading.Event()
w2 = W.Watcher(stop=stop)
sessions = []
class Watched(W.Session):      # (to quit only once the game is really being logged)
    def __init__(self, *a, **k):
        super().__init__(*a, **k); sessions.append(self)
W.Session = Watched
res = {}
th = threading.Thread(target=lambda: res.setdefault("s", w2._record_one(cfg, lc, {"gameMode": "ARAM", "gameTime": 5}, False)))
th.start()
t = time.time()
while not (sessions and len(sessions[0].samples) >= 2) and time.time() - t < 60:
    time.sleep(0.05)
t = time.time(); stop.set(); th.join(15)
s = res.get("s")
saved = json.loads((PROJ / "library/games" / f"{s.id}.json").read_text(encoding="utf-8")) if s and s.id else {}
ok(not th.is_alive() and time.time() - t < 12 and saved.get("status") == "complete" and saved.get("video"),
   f"quit during a game: stopped in {time.time() - t:.1f} s, game saved with its video")
# the games folder cannot be used when a game starts (its drive is not connected, say): said at once, and the rest of the game is
# recorded as soon as it can be used. (It was not recorded at all, and nobody was told.) Here the "drive" is a file in the way.
from voidrec import config, status
told = []
status.subscribe(lambda kind, data: told.append(f"{data['title']} | {data['text']}") if kind == "notify" else None)
class OnDisk(FakeCapture):
    def start(self): self.dir.mkdir(parents=True); super().start()      # like the real one: it needs its folder
drive, other = PROJ / "drive", PROJ / "other"
W.Capture, W.Session, W.FOLDER_WAIT = OnDisk, FakeSession, 0.05
def game_without_folder(change, lc=lc):
    """A game starts while the folder cannot be used; once that has been said, change() happens. What became of the game,
    what was said, and where recordings were started."""
    told.clear(); drive.write_text("not connected"); n = config.update_config({"library_dir": str(drive / "games")}) and len(starts); got = {}
    th = threading.Thread(target=lambda: got.setdefault("session", W.Watcher()._record_one(load_config(), lc, {"gameMode": "ARAM", "gameTime": 300}, False)))
    th.start(); t = time.time()
    while not told and time.time() - t < 20: time.sleep(0.01)
    said_first, early = [*told], len(starts) - n
    change(); th.join(20)
    drive.unlink() if drive.is_file() else shutil.rmtree(drive, ignore_errors=True)
    return {"recorded": bool(got.get("session")), "ended": not th.is_alive(), "first": said_first, "then": told[len(said_first):], "early": early, "started": len(starts) - n}
def connect(): drive.unlink(); drive.mkdir()
r = game_without_folder(connect)
ok(r["first"] and r["first"][0].startswith("Voidrec: this game is not recorded") and not r["early"], f"a game starts and the games folder cannot be used: said at once: {r['first']}")
ok(r["recorded"] and r["started"] == 1 and r["then"] == ["Voidrec: the games folder can be used again | The rest of this game is recorded."], f"... the folder is back during the game: the rest is recorded: {r['then']}")
r = game_without_folder(lambda: config.update_config({"library_dir": str(other)}))
ok(r["recorded"] and r["started"] == 1 and list(other.glob(".recording/*")) and not r["then"], f"... or another folder is chosen in Settings during the game: recorded there ({r})")
r = game_without_folder(lambda: None, lc=type("Over", (), {"reachable": lambda self: False})())
ok(r["ended"] and not r["recorded"] and not r["started"] and len(r["first"]) == 1 and not r["then"], f"... or the game is over first: no recording, and Voidrec goes on ({r})")
config.update_config({"library_dir": str(PROJ / "games")})
# the drive is unplugged during the game: said at once, and what happened in the game is saved (it was lost, without a word)
class Unplugged(OnDisk):
    def trouble(self, s): return "the games folder cannot be opened any more"
    def stop(self):
        self.problem = self.trouble(0); shutil.rmtree(drive); drive.write_text("not connected"); return None
W.Capture, W.Session, sessions[:] = Unplugged, Watched, []
drive.mkdir(); cfg = dict(cfg, library_dir=str(drive / "games")); told.clear(); stop = threading.Event(); res = {}
th = threading.Thread(target=lambda: res.setdefault("s", W.Watcher(stop=stop)._record_one(cfg, lc, {"gameMode": "ARAM", "gameTime": 5}, False)))
th.start(); t = time.time()
while not (told and sessions and len(sessions[0].samples) >= 2) and time.time() - t < 30: time.sleep(0.02)
first = [*told]; stop.set(); th.join(15); drive.unlink(missing_ok=True)
saved = json.loads((PROJ / "library/games" / f"{sessions[0].id}.json").read_text(encoding="utf-8")) if sessions and sessions[0].id else {}
ok(first and first[0].startswith("Voidrec: recording without video") and saved.get("status") == "complete" and saved.get("video") is None,
   f"the drive is unplugged during a game: said at once, and the game is saved without its video: {first} {saved.get('status')}")
print("EDGE TESTS OK")
