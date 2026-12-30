"""The portable voidrec.exe (build.py): builds it, then runs it by itself in an empty folder - nothing but the exe - as a
friend's PC would: it starts, serves the viewer (web files inside it), records a game with its own ffmpeg, makes a clip,
starts only once, recovers from a crash, keeps its settings/cache/log in "%LOCALAPPDATA%/voidrec" (here a made-up
LOCALAPPDATA inside the folder, so the real one is never touched), adds no Start-menu entry, and writes nothing else. Then it updates itself for real, from a stand-in for the Releases page:
a new version that does not run is refused, one that does replaces the exe and starts, one that keeps stopping is put back.
Test mode as always: desktop actions only go to the desktop log, no real League process, a generated picture."""
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time

import psutil
import requests

from common import BASE, DESKTOP_LOG, PORT, PROJ, ROOT, SLOT, WORK, fresh_project, test_config

MOCK_PORT = 29996
RUN = WORK / f"pkg{SLOT}"            # where the exe runs: its own folder
T0 = time.time()
DATA_RUN = RUN / "appdata" / "voidrec"   # what it will think %LOCALAPPDATA%/voidrec is
LOG = DATA_RUN / "logs" / "voidrec.log"
SLIM = ROOT / "build" / "ffmpeg" / "ffmpeg.exe"   # our own slim ffmpeg (tools/ffmpeg-build), when it has been built
EXE_MB_LIMIT = 40 if SLIM.is_file() else 90       # a safety net against bundling something huge by accident


def ok(c, m):
    print(("PASS " if c else "FAIL ") + m, flush=True)
    if not c:
        try:
            print("---- end of logs/voidrec.log ----\n" + LOG.read_text(encoding="utf-8", errors="replace")[-3000:])
        except OSError:
            pass
        raise AssertionError(m)


def wait(cond, timeout, what):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.1)
    ok(False, f"timed out ({timeout} s) waiting for: {what}")


def status():
    try:
        return requests.get(BASE + "/api/status", timeout=(0.25, 2)).json()     # (see apphelp.status)
    except Exception:
        return None


def log_text():
    try:
        return LOG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# ---------------------------------------------------------------- a mock League game that starts when the exe is up
# (game time 0 is the moment the exe first asks about the game, not a moment the exe has to catch: how long it takes to
# notice the game depends on how busy the PC is)
GAME = {"armed": False, "t0": None}
P = lambda n, c, t: {"riotIdGameName": n, "summonerName": n + "#EUW", "riotId": n + "#EUW", "championName": c, "team": t,
                     "isBot": False, "level": 18, "position": "NONE", "scores": {"kills": 1, "deaths": 0, "assists": 0},
                     "items": [], "summonerSpells": {}}
PLAYERS = [P("Tester", "Kai'Sa", "ORDER"), P("En1", "Ahri", "CHAOS")]
EVENTS = [{"EventID": 0, "EventName": "GameStart", "EventTime": 0.1},
          {"EventID": 1, "EventName": "ChampionKill", "EventTime": 1.0, "KillerName": "Tester#EUW", "VictimName": "En1",
           "Assisters": []},
          {"EventID": 2, "EventName": "GameEnd", "EventTime": 5.0, "Result": "Win"}]


RELEASE = {}      # the stand-in Releases page: what it has now ({} = no release)


def release(data):
    RELEASE.update(data=data, json=json.dumps({"version": "0.999999", "size": len(data),
                                               "sha256": hashlib.sha256(data).hexdigest()}).encode())


class Mock(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/releases/"):
            body = None
            if RELEASE and self.path == "/releases/latest/download/latest.json":
                body = RELEASE["json"]
            elif RELEASE and self.path == "/releases/download/v0.999999/voidrec.exe":
                body = RELEASE["data"]
            self.send_response(200 if body else 404); self.send_header("Content-Length", str(len(body or b""))); self.end_headers()
            self.wfile.write(body or b"")
            return
        if not GAME["armed"]:
            self.send_response(404); self.end_headers(); return
        if GAME["t0"] is None:
            GAME["t0"] = time.time()
        gt = time.time() - GAME["t0"]
        if self.path.endswith("/gamestats"):
            body = {"gameMode": "ARAM", "gameTime": gt, "mapName": "Map12"}
        elif self.path.endswith("/eventdata"):
            body = {"Events": [e for e in EVENTS if e["EventTime"] <= gt]}
        elif self.path.endswith("/allgamedata"):
            body = {"activePlayer": {"summonerName": "Tester#EUW", "riotId": "Tester#EUW", "riotIdGameName": "Tester"},
                    "allPlayers": PLAYERS}
        else:
            self.send_response(404); self.end_headers(); return
        d = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(d)


def exe_processes():
    """Every running voidrec.exe that is the one in RUN (also under the names an update gives it)."""
    out = []
    ours = os.path.normcase(str(RUN)) + os.sep + "voidrec."
    # (psutil remembers every process it has listed, by its number: when Windows has given that number to another program since,
    # it still says the old one's name, and refuses to end the new one. A launcher was missed that way, and ran on after the test.)
    psutil.process_iter.cache_clear()
    for p in psutil.process_iter(["exe"]):
        try:
            if p.info["exe"] and os.path.normcase(p.info["exe"]).startswith(ours):
                out.append(p)
        except psutil.Error:
            pass
    return out


def stop_all():
    """End them all, and look again until there is none: one that was just being started is not there at the first look."""
    def gone():
        left = exe_processes()
        for p in left:
            try:
                p.kill()
            except psutil.Error:
                pass
        return not left
    wait(gone, 30, "every voidrec.exe of this test to end")


server = http.server.ThreadingHTTPServer(("127.0.0.1", MOCK_PORT), Mock)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    # ---- build
    fresh_project()
    # (at this suite's own priority: it is the longest one, and run_all lets it go first)
    r = subprocess.run([sys.executable, "build.py", *(["--ffmpeg", str(SLIM)] if SLIM.is_file() else [])], cwd=PROJ, capture_output=True, text=True, encoding="utf-8", errors="replace")
    built = PROJ / "dist" / "voidrec.exe"
    ok(r.returncode == 0 and built.is_file(), "build.py builds dist/voidrec.exe" + ("" if r.returncode == 0 else "\n" + r.stdout[-1500:] + r.stderr[-1500:]))
    mb = built.stat().st_size / 1e6
    ok(mb < EXE_MB_LIMIT, f"the exe is one file of {mb:.1f} MB (limit {EXE_MB_LIMIT})")

    # ---- an empty folder with only the exe and a test config
    shutil.rmtree(RUN, ignore_errors=True)
    RUN.mkdir(parents=True)
    shutil.copy2(built, RUN / "voidrec.exe")
    cfg = test_config(RUN, PORT) | {"live_client_url": f"http://127.0.0.1:{MOCK_PORT}", "poll_interval": 0.5,
                                                  "start_with_windows": True}
    DATA_RUN.mkdir(parents=True)
    (DATA_RUN / "config.json").write_text(json.dumps(cfg))
    DESKTOP_LOG.unlink(missing_ok=True)
    # the exe unpacks itself into Temp: give it a Temp of its own, with two old unpack folders (one is Voidrec's, one is not)
    tmp = RUN / "tmp"
    for name, mark in (("_MEIstale1", True), ("_MEIother2", False)):
        (tmp / name).mkdir(parents=True)
        (tmp / name / "big.bin").write_bytes(b"x" * 100_000)
        if mark:
            (tmp / name / "voidrec.marker").write_text("voidrec")
    env = {**os.environ, "VOIDREC_TEST_DESKTOP_LOG": str(DESKTOP_LOG), "VOIDREC_TEST_NO_PROC": "1",
           "VOIDREC_TEST_CAPTURE": "fake", "TEMP": str(tmp), "TMP": str(tmp), "LOCALAPPDATA": str(RUN / "appdata")}
    env.pop("VOIDREC_DATA", None)    # (the other suites' way to move the data folder: here the default path is what is tested)

    def start():
        # (a pipe, not DEVNULL: Windows calls the null device a console, and voidrec.exe would take its console path.
        # Double-clicked, it has no console.)
        return subprocess.Popen([str(RUN / "voidrec.exe")], cwd=RUN, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)

    start()
    s = wait(lambda: (st := status()) and st.get("recorder") and st["state"] == "waiting" and st, 40, "the exe to be up")
    ok(True, f"voidrec.exe starts by itself and its viewer answers (app process {s['pid']})")
    html = requests.get(BASE + "/").text
    ok("Voidrec" in html and requests.get(BASE + "/static/app.js").status_code == 200
       and requests.get(BASE + "/static/style.css").status_code == 200, "the web viewer files are inside the exe")
    parts = requests.get(BASE + "/licenses").json(); lic = "\n".join(p["text"] for p in parts)
    ok("x264" in lic and "GNU GENERAL PUBLIC LICENSE" in lic, "the licenses are inside the exe")
    from voidrec.licenses import PACKAGES
    ok(all(w in lic for w in ("PYTHON SOFTWARE FOUNDATION LICENSE", "OpenSSL", "Zstandard")) and {"Voidrec", "Python", *PACKAGES} <= {p["name"] for p in parts if p["version"] and p["license"]},
       "...with those of Python and of every package in it, each with its version (Voidrec's own too)")
    ok(requests.get(BASE + "/api/config").json().get("ffmpeg") is True, "it has its own ffmpeg")
    import re
    from voidrec.version import from_git
    want = from_git()["version"]
    ok(status().get("version") == want and re.search(rf"Voidrec started: v{re.escape(want)} \(voidrec\.exe built [\d-]+ [\d:]+, commit \w+", log_text()),
       f"it carries its own version ({want}, git is not asked), and its log names it")
    # (the app answers a moment before it has opened the viewer, a thread of its own does that)
    wait(lambda: DESKTOP_LOG.is_file() and "open-viewer" in DESKTOP_LOG.read_text(encoding="utf-8"), 20, "the viewer to be opened")
    desk = DESKTOP_LOG.read_text(encoding="utf-8")
    exe = str(RUN / "voidrec.exe")
    ok(f"{exe} --autostart" in desk, "the start-up entry points at the exe")
    ok("shortcut" not in desk and "voidrec.lnk" not in desk, "it adds no Start-menu entry (only the installer does)")
    inst = requests.get(BASE + "/api/install").json()
    ok(inst["installable"] and inst["offer"] and not inst["installed"] and inst["dir"].lower().endswith(r"programs\voidrec"),
       f"a packaged exe that is not installed offers to be (and would go to Programs\\Voidrec): {inst}")
    ok((DATA_RUN / "cache" / "welcomed").is_file() and (DATA_RUN / "logs" / "voidrec.log").is_file(),
       "its cache and log are in the data folder (%LOCALAPPDATA%/voidrec)")
    ok("open-viewer" in desk, "the first start opens the viewer")
    ok(status().get("update") is None and "Update:" not in log_text(), "under the tests it looks nowhere for updates unless told where")
    ok("pip" not in log_text().lower() and not (DATA_RUN / "cache" / "packages.ok").exists(), "nothing is installed (no pip)")

    ok(not (tmp / "_MEIstale1").exists() and not (tmp / "_MEIstale1_gone").exists(), "it removes leftovers of an earlier voidrec.exe from Temp")
    ok((tmp / "_MEIother2").exists(), "... but not folders of other programs")
    ok(len([d for d in tmp.glob("_MEI*") if (d / "voidrec.marker").is_file()]) == 1, "its own unpacked files are there while it runs (one folder)")

    # ---- one copy only
    n_open = DESKTOP_LOG.read_text(encoding="utf-8").count("open-viewer")
    subprocess.run([exe], cwd=RUN, env=env, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    ok(wait(lambda: DESKTOP_LOG.read_text(encoding="utf-8").count("open-viewer") > n_open, 30, "second start to open the viewer"),
       "starting it again only opens the viewer")
    ok(status()["pid"] == s["pid"], "... and no second app was started")

    # ---- a crash of the app: the launcher starts it again
    psutil.Process(s["pid"]).kill()
    s2 = wait(lambda: (st := status()) and st.get("recorder") and st["state"] == "waiting" and st["pid"] != s["pid"] and st, 40,
              "the app to come back")
    ok(True, f"after a crash it is started again (process {s2['pid']})")

    # ---- a game: recorded with the exe's own ffmpeg
    GAME["armed"] = True
    game = wait(lambda: next(iter((DATA_RUN / "library" / "games").glob("*.json")), None), 60, "a recorded game")
    gj = wait(lambda: (g := json.loads(game.read_text(encoding="utf-8"))) and g.get("status") == "complete" and g, 60, "the game to be saved")
    ok(gj["result"] == "Win" and gj["video"]["file"] == game.stem + ".mp4" and (RUN / "games" / gj["video"]["file"]).is_file() and gj["video"]["duration"] > 2, f"a game was recorded: {gj['video']}")
    ok(any(m["type"] == "kill" for m in gj["markers"]), "its events became timeline markers")
    ok(requests.get(BASE + "/api/games").json()[0]["id"] == game.stem, "the viewer lists it")

    # ---- a clip
    h = {"X-Voidrec": "1", "Origin": BASE}
    jid = requests.post(BASE + "/api/clips", headers=h, json={"gameId": game.stem, "start": 0.5, "end": 2.0, "name": "pkg clip",
                                                              "quality": "balanced"}).json()["jobId"]
    job = wait(lambda: (j := requests.get(BASE + f"/api/jobs/{jid}").json()) and j["state"] in ("done", "error") and j, 60, "the clip")
    ok(job["state"] == "done" and (RUN / "games" / "clips" / "pkg clip.mp4").is_file(), f"a clip is made: {job}")

    # ---- it stayed in its folder and left nothing running
    ok("Traceback" not in log_text(), "no errors in the log")
    left = {p.name for p in RUN.iterdir()}
    ok(left <= {"voidrec.exe", "games", "appdata", "tmp"}, f"next to the exe it only wrote the games: {sorted(left)}")
    ok({p.name for p in DATA_RUN.iterdir()} <= {"config.json", "cache", "logs", "library"}, "its data folder holds only config.json, cache, logs and the library data")
    ok(sorted(p.suffix for p in (RUN / "games").rglob("*") if p.is_file()) == [".mp4", ".mp4"], "the games and clips folders hold only videos")
    # ---- updating: real exes, a stand-in for the Releases page. (This copy counts as the installed one.)
    stop_all()
    wait(lambda: status() is None, 30, "Voidrec to be gone")
    GAME["armed"] = False
    exe_file, new_file, old_file = RUN / "voidrec.exe", RUN / "voidrec.new.exe", RUN / "voidrec.exe.old"
    first = built.read_bytes()
    updated = first + b" - updated"                 # (a voidrec.exe that runs, and can be told from the first one)
    stops = first + b" - this one keeps stopping"
    env.update({"VOIDREC_TEST_UPDATE_URL": f"http://127.0.0.1:{MOCK_PORT}/releases", "VOIDREC_TEST_UPDATE_DELAY": "0.5",
                "VOIDREC_TEST_UPDATE_EVERY": "0.5", "VOIDREC_TEST_PROBATION": "4", "VOIDREC_TEST_CRASH_SIZE": str(len(stops)),
                "VOIDREC_INSTALL_DIR": str(RUN)})
    kept = {f: f.read_bytes() for f in [DATA_RUN / "config.json", game, *(RUN / "games").rglob("*.mp4")]}
    # (where.exe: a program that runs, and is no Voidrec)
    release(open(os.path.join(os.environ["SystemRoot"], "System32", "where.exe"), "rb").read())
    DESKTOP_LOG.unlink(missing_ok=True)
    start()

    def up(not_pid=None):
        return wait(lambda: (st := status()) and st.get("recorder") and st["state"] == "waiting" and st["pid"] != not_pid and st,
                    90, "the app to be up")

    def state():
        return (up().get("update") or {})

    s = up()
    ok("uninstall-entry\trefresh" in DESKTOP_LOG.read_text(encoding="utf-8"), "the installed copy refreshes its Apps & features entry")
    wait(lambda: state().get("state") == "available", 30, "the release to be seen")
    ok(requests.post(BASE + "/api/update", headers=h).status_code == 200, "the update starts")
    wait(lambda: state().get("state") == "failed", 90, "the broken version to be refused")
    ok(exe_file.read_bytes() == first and not new_file.exists() and status()["pid"] == s["pid"],
       f"a new exe that does not run is refused, and Voidrec goes on: {state()}")

    release(updated)
    ok(requests.post(BASE + "/api/update", headers=h).status_code == 200, "the update starts")
    wait(lambda: exe_file.is_file() and exe_file.stat().st_size == len(updated), 120, "the new exe to be in place")
    s2 = up(not_pid=s["pid"])
    ok(exe_file.read_bytes() == updated and f"passed its self-check (voidrec-selfcheck ok {want})" in log_text(),
       "exe to exe: downloaded, self-checked, put in place and started")
    wait(lambda: "keeps running - removing the previous one" in log_text(), 60, "the new version to have proven itself")
    ok(not old_file.exists() and not new_file.exists(), "then the old exe goes")
    ok(all(f.read_bytes() == b for f, b in kept.items()), "settings, games and clips are as they were")

    release(stops)
    wait(lambda: state().get("state") in ("available", "failed"), 30, "the next release to be seen")
    ok(requests.post(BASE + "/api/update", headers=h).status_code == 200, "the update starts")
    wait(lambda: "keeps stopping - putting v" in log_text(), 120, "the new version to be given up on")
    wait(lambda: state().get("state") == "failed" and "kept stopping" in state()["error"], 90, "the previous version to say so")
    ok(exe_file.read_bytes() == updated, "a new version that keeps stopping is put back to the one before")
    wait(lambda: not (RUN / "voidrec.bad.exe").exists() and not old_file.exists(), 30, "the leftovers to go")
    ok("Traceback" not in log_text(), "no errors in the log")
    wait(lambda: len([d for d in tmp.glob("_MEI*") if (d / "voidrec.marker").is_file()]) == 1, 60, "one unpacked copy in Temp")
    ok(not list(tmp.glob("voidrec-selfcheck-*")), "nothing is left in Temp but the running copy's files")
    print(f"PACKAGE TEST OK (took {time.time() - T0:.0f}s)")
finally:
    stop_all()
    server.shutdown()
