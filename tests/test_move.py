"""Changing the games or clips folder moves Voidrec's videos there (voidrec/move.py), and nothing gets lost:
only Voidrec's own videos move; on the same drive they are renamed, to another drive copied and then deleted; there must be
room; a failure or a crash leaves every video in one of the two folders (and undoes a half-done move); it waits while a game
is recorded, and also takes the game recorded meanwhile. "Another drive" and "free space" are stood in for here."""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROJ, fresh_project

fresh_project()
from voidrec import config, move, status                 # noqa: E402
from voidrec.storage import CLIPS_DB, GAMES_DB, MOVING, iter_games, save_game     # noqa: E402

res = []


def ok(c, m):
    res.append(bool(c))
    print(("PASS " if c else "FAIL ") + m, flush=True)


def video(folder: Path, name: str, size=150_000) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    f.write_bytes(os.urandom(size))
    return f


def game(lib: Path, gid: str, with_video=True) -> None:
    v = video(lib, f"{gid}.mp4") if with_video else None
    save_game({"id": gid, "status": "complete", "folder": str(lib), "players": [], "markers": [],
               "video": {"file": v.name, "size": v.stat().st_size, "offset": 1.0} if v else None})


def clip(folder: Path, cid: str, name: str, size=40_000) -> None:
    v = video(folder, f"{name}.mp4", size)
    CLIPS_DB.mkdir(parents=True, exist_ok=True)
    (CLIPS_DB / f"{cid}.json").write_text(json.dumps({"id": cid, "name": name, "file": v.name, "bytes": v.stat().st_size,
                                                       "createdAt": f"2026-12-0{len(cid)}T10:00:00"}), encoding="utf-8")


def finish(limit=30):
    t = time.time()
    while MOVING.is_set() and time.time() - t < limit:
        time.sleep(0.05)
    assert not MOVING.is_set(), f"this move does not end: {move.status_now()}"
    return move.status_now()


def games_in(lib) -> list:
    return sorted(gid for gid, _ in iter_games(Path(lib)))


cfg = config.load_config
A = Path(cfg()["library_dir"])          # PROJ/games
game(A, "2026-12-01_10-00-00_Ahri")
game(A, "2026-12-02_10-00-00_Zed")
game(A, "2026-12-03_10-00-00_Lux", with_video=False)      # events only
clip(A / "clips", "c1", "Ahri penta")
(A / "notes.txt").write_text("mine")
video(A, "holiday.mp4", 151_234)                          # somebody else's video in the same folder
ALL = ["2026-12-01_10-00-00_Ahri", "2026-12-02_10-00-00_Zed", "2026-12-03_10-00-00_Lux"]
ok(games_in(A) == ALL, "three games to start with")

# ---------------------------------------------------------------- same drive: renamed
B = PROJ / "moved games"
p = move.plan(cfg(), str(B), "")
ok(p["games"] == 2 and p["clips"] == 1 and p["copyBytes"] == 0 and not p["short"], f"the plan: 2 videos and 1 clip, nothing to copy: {p}")
move.start(cfg(), str(B), "")
st = finish()
c = cfg()
ok(st["state"] == "done" and c["library_dir"] == str(B) and c["clips_dir"] == str(B / "clips"), f"moved, and the folders switched: {st}")
ok(games_in(B) == ALL and games_in(A) == [], "all three games are in the new folder (the one without video too)")
ok(sorted(f.name for f in B.iterdir() if f.is_file()) == ["2026-12-01_10-00-00_Ahri.mp4", "2026-12-02_10-00-00_Zed.mp4"]
   and (B / "clips" / "Ahri penta.mp4").is_file(), "the videos and the clip are there")
ok(sorted(f.name for f in A.iterdir()) == ["holiday.mp4", "notes.txt"], f"only Voidrec's own files moved; the empty clips folder is gone: {[f.name for f in A.iterdir()]}")
ok(not move.JOURNAL.exists(), "nothing is left of the plan")

# ---------------------------------------------------------------- another drive: copied, then the originals deleted
real_device, real_disk = move._device, move.disk
move._device = lambda p: 2 if "other drive" in str(p) else 1
C = PROJ / "other drive" / "games"
sizes = {f.name: f.stat().st_size for f in B.glob("*.mp4")}
p = move.plan(cfg(), str(C), "")
ok(p["copyBytes"] == p["bytes"] > 0, f"to another drive everything is copied: {p['copyBytes']} bytes")
move.start(cfg(), str(C), "")
st = finish()
ok(st["state"] == "done" and cfg()["library_dir"] == str(C) and games_in(C) == ALL, f"copied to the other drive: {st}")
ok({f.name: f.stat().st_size for f in C.glob("*.mp4")} == sizes and not list(B.glob("*.mp4")) and not list(C.rglob("*" + move.PART)),
   "same files and sizes there, the originals gone, no half copies")

# ---------------------------------------------------------------- not enough room
move.disk = lambda folder: {"free": 1_000_000, "total": 10**12, "drive": "Q:"}
before = json.loads(config.CONFIG_PATH.read_text(encoding="utf-8"))
try:
    move.start(cfg(), str(B), "")
    ok(False, "a move that does not fit is refused")
except move.MoveError as e:
    ok("Not enough room" in str(e) and "Q:" in str(e), f"a move that does not fit is refused before it starts: {e}")
ok(json.loads(config.CONFIG_PATH.read_text(encoding="utf-8")) == before and games_in(C) == ALL, "...and nothing changed")
move.disk = real_disk

# ---------------------------------------------------------------- it fails halfway: undone, everything still in the old folder
real_copy, copied = move._copy, []


def failing_copy(src, dst):
    if copied:
        raise OSError(28, "There is not enough space on the disk")
    real_copy(src, dst)
    copied.append(dst)


move._copy = failing_copy
move.start(cfg(), str(B), "")
st = finish()
ok(st["state"] == "error" and "Nothing was moved" in st["error"] and "space" in st["error"], f"a failure is reported: {st.get('error')}")
ok(cfg()["library_dir"] == str(C) and games_in(C) == ALL and len(list(C.glob("*.mp4"))) == 2, "every video is still in the old folder, which stays the folder")
ok(copied and not copied[0].exists() and not list(B.rglob("*.mp4")), "the copy that was made is removed again")
move._copy = real_copy

# ---------------------------------------------------------------- names already taken in the new folder
D = PROJ / "other drive" / "taken"
video(D, "2026-12-01_10-00-00_Ahri.mp4", 999)                                   # another file of that name
D.mkdir(exist_ok=True)
(D / "2026-12-02_10-00-00_Zed.mp4").write_bytes((C / "2026-12-02_10-00-00_Zed.mp4").read_bytes())   # the same video, there already
move.start(cfg(), str(D), "")
st = finish()
ok(st["state"] == "done" and games_in(D) == ALL, f"moved next to files that were there: {st}")
ok((D / "2026-12-01_10-00-00_Ahri.mp4").stat().st_size == 999 and (D / "2026-12-01_10-00-00_Ahri (2).mp4").is_file(),
   "a different file of the same name is kept; the video gets a name of its own")
rec = json.loads((GAMES_DB / "2026-12-01_10-00-00_Ahri.json").read_text(encoding="utf-8"))
ok(rec["video"]["file"] == "2026-12-01_10-00-00_Ahri (2).mp4" and rec["folder"] == str(D), "its record knows the new name")
ok(not list(C.glob("*.mp4")), "the video that was there already was not copied twice, and its original is gone")

# ---------------------------------------------------------------- the clips folder alone
E = PROJ / "own clips"
move.start(cfg(), None, str(E))
st = finish()
ok(st["state"] == "done" and cfg()["clips_dir"] == str(E) and (E / "Ahri penta.mp4").is_file() and games_in(D) == ALL,
   f"changing only the clips folder moves only the clips: {st}")

# ---------------------------------------------------------------- never during a game
move._device = real_device
status.set_state("recording")
move.start(cfg(), str(B), None)                          # (the clips folder of your own is not changed)
time.sleep(1.0)       # (nothing to wait for: it must NOT happen)
st = move.status_now()
ok(st["state"] == "waiting" and cfg()["library_dir"] == str(D) and len(list(D.glob("*.mp4"))) == 3, f"while a game is recorded it waits: {st['state']}")
game(D, "2026-12-04_10-00-00_Garen")                     # the game being recorded is saved in the old folder
status.set_state("waiting")
st = finish()
ok(st["state"] == "done" and games_in(B) == sorted(ALL + ["2026-12-04_10-00-00_Garen"]), "after the game it moves, the new game too")
ok(cfg()["clips_dir"] == str(E) and (E / "Ahri penta.mp4").is_file(), "a clips folder of your own stays where it is")

# ---------------------------------------------------------------- the server refuses what would get in the way, while it moves
from voidrec.server import app        # noqa: E402
web = app.test_client()
H = {"X-Voidrec": "1", "Host": "127.0.0.1"}
status.set_state("recording")
move.start(cfg(), str(D), "")
r1 = web.delete("/api/games/2026-12-04_10-00-00_Garen", headers=H)
r2 = web.post("/api/settings", headers=H, json={"library_dir": str(PROJ / "third")})
r3 = web.post("/api/clips", headers=H, json={"gameId": "2026-12-04_10-00-00_Garen", "start": 0, "end": 1})
r4 = web.get("/api/settings", headers=H).get_json()
r10 = web.get("/api/clips/c1", headers=H)
ok(r1.status_code == 409 and r2.status_code == 409 and r3.status_code == 400 and "being moved" in r3.get_json()["error"],
   f"no deleting, no other folder and no new clip while the videos are moved: {r1.status_code} {r2.status_code} {r3.get_json()}")
ok(r4["move"]["state"] == "waiting" and r4["library_dir"] == str(B), "Settings show the move waiting; the folder is the old one until it is done")
r5 = web.post("/api/settings", headers=H, json={"seek_lead_seconds": 2})
ok(r5.status_code == 200 and cfg()["seek_lead_seconds"] == 2, "other settings can still be saved meanwhile")
status.set_state("waiting")
finish()
r11, r12 = web.get("/api/clips/c1", headers=H), web.get("/api/clips/nothing", headers=H)
ok(r10.status_code == 409 and "being moved" in r10.get_json()["error"] and r11.status_code == 200 and r11.get_json()["name"] == "Ahri penta" and r12.status_code == 404 and "not in the clips folder" in r12.get_json()["error"],
   f"no clip is opened while the videos are moved (Windows cannot move a file that is open): {r10.status_code} {r11.status_code} {r12.status_code}")
r6 = web.post("/api/folders", json={"library_dir": str(PROJ / "nothing here"), "clips_dir": ""}, headers=H).get_json()
ok(r6["plan"]["games"] == 3 and r6["drives"]["games"]["free"] > 0, f"the page can ask what a folder would get, and its free space: {r6['plan']['games']}")
r7 = web.post("/api/settings", headers=H, json={"library_dir": str(PROJ / "empty"), "clips_dir": str(E)})
ok(r7.status_code == 200 and r7.get_json()["move"]["state"] in ("waiting", "moving", "done"), "a Save that moves answers at once, saying so")
finish()
r8 = web.post("/api/settings", headers=H, json={"library_dir": str(D), "clips_dir": str(E)})
finish()
ok(cfg()["library_dir"] == str(D) and games_in(D) == sorted(ALL + ["2026-12-04_10-00-00_Garen"]), "and back")
EMPTY = PROJ / "nothing at all"
for f in GAMES_DB.glob("*.json"):
    f.rename(f.with_suffix(".bak"))
r9 = web.post("/api/settings", headers=H, json={"library_dir": str(EMPTY), "clips_dir": str(E)})
ok(r9.status_code == 200 and cfg()["library_dir"] == str(EMPTY) and not MOVING.is_set(), "with nothing to move the folder just changes")
for f in GAMES_DB.glob("*.bak"):
    f.rename(f.with_suffix(".json"))
config.update_config({"library_dir": str(D)})

# ---------------------------------------------------------------- Voidrec closed in the middle: the next start tidies up
src = D / "2026-12-04_10-00-00_Garen.mp4"
half = PROJ / "half" / src.name
half.parent.mkdir()
half.write_bytes(src.read_bytes())
(half.parent / (src.name + move.PART)).write_bytes(b"x")
renamed_src, renamed_dst = D / "2026-12-02_10-00-00_Zed.mp4", PROJ / "half" / "2026-12-02_10-00-00_Zed.mp4"
renamed_src.rename(renamed_dst)
move.JOURNAL.parent.mkdir(parents=True, exist_ok=True)
move.JOURNAL.write_text(json.dumps({"phase": "copy", "updates": {}, "items": [
    {"src": str(src), "dst": str(half), "how": "copy"}, {"src": str(renamed_src), "dst": str(renamed_dst), "how": "rename"}]}))
move.recover()
ok(src.is_file() and not half.exists() and not list(half.parent.glob("*" + move.PART)) and renamed_src.is_file() and not renamed_dst.exists()
   and not move.JOURNAL.exists(), "a move cut short before the switch is undone: copies removed, renamed videos back")
half.write_bytes(src.read_bytes())
move.JOURNAL.write_text(json.dumps({"phase": "delete", "updates": {}, "items": [{"kind": "game", "id": src.stem, "src": str(src), "dst": str(half), "how": "copy"}]}))
move.recover()
ok(not src.exists() and half.is_file(), "after the switch, the originals left over are deleted (their copies are complete)")

# ---------------------------------------------------------------- clips with difficult and with long names
F = PROJ / "clips, 100% [x] & y"
LONG = "x" * (259 - len(str(F)) - 1 - len(".mp4"))        # (as long as the whole path can be)
NASTY = "100% [real] & Kai'Sa's (2v5) #1, very; long! = {ok} ~ `x` @ é 한국 😀"
config.update_config({"clips_dir": str(F)})
clip(F, "nasty", NASTY, 40_001)          # (sizes of their own: a clip that is not under its name is looked for by its size)
clip(F, "long", LONG, 40_002)
G = PROJ / "other drive" / "ggggggg"
assert len(str(G)) == len(str(F))         # (so that the long name just fits there too)
halves = []
real_part = move._part
move._part = lambda dst: halves.append(real_part(dst)) or halves[-1]
move._device = lambda p: 2 if "other drive" in str(p) else 1
move.start(cfg(), None, str(G))
st = finish()
ok(st["state"] == "done" and sorted(f.stem for f in G.glob("*.mp4")) == sorted([NASTY, LONG]) and not list(G.glob("*" + move.PART)),
   f"copied to another drive under the same names: {st['state']} {st.get('error')}")
ok(len(halves) == 2 and max(len(str(h)) for h in halves) <= 259 and all(h.name.endswith(move.PART) for h in halves),
   f"... and no half copy had a path too long for Windows: {sorted(len(str(h)) for h in halves)}")
deep = G / ("d" * 20)
move.start(cfg(), None, str(deep))
st = finish()
ok(st["state"] == "error" and "21 characters too long for that folder" in st["error"] and "Nothing was moved" in st["error"]
   and cfg()["clips_dir"] == str(G) and len(list(G.glob("*.mp4"))) == 2, f"a folder where a name does not fit any more: it says so, and nothing moves: {str(st.get('error'))[-120:]}")
move._device, move._part = real_device, real_part

# ---------------------------------------------------------------- a game whose folder was changed while it was recorded
from voidrec import session                # noqa: E402
s = session.Session.__new__(session.Session)
s.library, s.id, s.game = D, "2026-12-05_10-00-00_Ashe", {"folder": str(D)}
config.update_config({"library_dir": str(B)})
raw = video(PROJ / "rec", "video.mp4")
dest = s._store_video(raw)
ok(dest == B / "2026-12-05_10-00-00_Ashe.mp4" and dest.is_file() and s.game["folder"] == str(B),
   "a game is saved in the folder that is chosen when it ends")

# ---------------------------------------------------------------- a game is played while the videos are on their way to another drive, and the limit for
# the clean-up is reached: it waits. (It deleted a video that the move had on its list: the move failed, and hours of copying were undone.)
from voidrec.storage import prune          # noqa: E402


def library(name, *gids):
    """A games folder of its own with these games, in use."""
    for f in [*GAMES_DB.glob("*.json"), *CLIPS_DB.glob("*.json")]:
        f.unlink()
    lib = PROJ / name
    config.update_config({"library_dir": str(lib), "clips_dir": "", "max_games": 0})
    for gid in gids:
        game(lib, gid, with_video="Lux" not in gid)
    return lib


DEC = [f"2026-12-{day}_10-00-00_Ahri" for day in range(10, 14)]
L, M, NEW = library("limited", *DEC), PROJ / "other drive" / "limited", "2026-12-20_10-00-00_Yasuo"
config.update_config({"max_games": len(DEC)})
move._device = lambda p: 2 if "other drive" in str(p) else 1
copied = []


def copy_then_play(src, dst):
    real_copy(src, dst)
    copied.append(src)
    if len(copied) == 1:
        status.set_state("recording")       # the game starts


move._copy = copy_then_play
move.start(cfg(), str(M), None)
t = time.time()
while move.status_now()["state"] != "waiting" or not copied:
    assert time.time() - t < 20, move.status_now()
    time.sleep(0.02)
game(L, NEW)
status.set_state("saving")
gone = prune(cfg(), protect={NEW})          # (what the recorder does when the game is saved)
status.set_state("waiting")
st = finish()
found = gone, st["state"], games_in(M), [f.name for f in L.glob("*.mp4")]
ok(found == ([], "done", DEC + [NEW], []), f"the limit is reached by a game played during a move: nothing is deleted, and the move gets done: {found} {st.get('error')}")
ok([g["id"] for g in prune(cfg(), protect={NEW})] == DEC[:1] and games_in(M) == DEC[1:] + [NEW], "... the next clean-up makes up for it")
move._copy = real_copy

# ---------------------------------------------------------------- the power goes exactly while Voidrec switches to the new folder: the next start finishes it.
# (config.json still named the old folder, and its videos were deleted: every game was gone from the list, although all were in the new one)
import threading          # noqa: E402


class PowerCut(BaseException):
    pass


def power_cut(*_):
    raise PowerCut


threading.excepthook = lambda a: None
for step in ("update_config", "_after"):       # before the settings are changed, and before the games' data is
    P, Q = library(f"cut {step}", *DEC[:2], ALL[2]), PROJ / "other drive" / f"cut {step}"
    clip(P / "clips", "cut", "Penta")
    video(Q, f"{DEC[0]}.mp4", 999)             # (taken: this one gets another name there)
    real = getattr(move, step)
    setattr(move, step, power_cut)
    move.start(cfg(), str(Q), "")
    finish()
    setattr(move, step, real)
    left = move.JOURNAL.exists() and len(list(P.glob("*.mp4"))) == 2
    move.recover()
    names = {gid: (g["_video"] or Path("none")).name for gid, g in iter_games(Q)}
    ok(left and cfg()["library_dir"] == str(Q) and names == {DEC[0]: f"{DEC[0]} (2).mp4", DEC[1]: f"{DEC[1]}.mp4", ALL[2]: "none"}
       and (Q / "clips" / "Penta.mp4").is_file() and not list(P.rglob("*.mp4")) and not move.JOURNAL.exists(),
       f"cut short before {step}: everything is in the new folder, which is the one in use, and nothing is left in the old one: {names}")
move._device = real_device

print(f"{res.count(True)} passed, {res.count(False)} failed")
sys.exit(0 if all(res) else 1)
