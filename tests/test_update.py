"""Updating voidrec.exe (voidrec/update.py), with a stand-in for the Releases page on 127.0.0.1 and a plain file standing in
for the exe: the app runs from source, but everything else is the real thing - looking, saying so (page,
tray menu), the download and its checks, the launcher swapping the files and starting again, and putting the old one back.
The same with real exes is in test_package.py.

    check   what is found and shown, every way a download or a new version can be refused, and an update that works
    swap    a new version that keeps stopping is taken back; the offer in the crash box; a file that cannot be replaced"""
import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apphelp
from apphelp import ENV, PROJ, app_up, cleanup, desktop, launcher_pids, log_text, ok, setup, start, status, wait
from common import BASE, SHOTS, SLOT, WORK
import requests
import shutil

PART = sys.argv[1] if len(sys.argv) > 1 else "check"
H = {"X-Voidrec": "1"}
DIR = WORK / f"update{SLOT}"
EXE = DIR / "voidrec.exe"
NEW, OLD = DIR / "voidrec.new.exe", DIR / "voidrec.exe.old"
GAME = DIR / "a-game-is-on"
DATA_UPDATE = PROJ / "cache" / "update"
OLD_BYTES = b"MZ the version that is installed " * 3000
NEW_BYTES = b"MZ the version that is released " * 5000
SELFCHECK = DIR / "selfcheck.py"


# ---------------------------------------------------------------- the Releases page
RELEASE = {"version": None}


def release(version=None, data=NEW_BYTES, **wrong):
    """What the stand-in serves from now on (no version: there is no release)."""
    RELEASE.clear()
    RELEASE.update({"version": version, "data": data, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)} | wrong)


class Releases(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        r = dict(RELEASE)
        if r.get("version") and self.path == "/latest/download/latest.json":
            body = r.get("json") or json.dumps({k: r[k] for k in ("version", "size", "sha256")}).encode()
        elif r.get("version") and self.path == f"/download/v{r['version']}/voidrec.exe":
            body = r.get("served", r["data"])
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Releases)
threading.Thread(target=server.serve_forever, daemon=True).start()

setup()
shutil.rmtree(DIR, ignore_errors=True)
DIR.mkdir(parents=True)
EXE.write_bytes(OLD_BYTES)
SELFCHECK.write_text("""import sys, time
data = open(sys.argv[1], "rb").read()
if b"HANG" in data:
    time.sleep(120)
if b"BROKEN" in data:
    sys.exit("this version cannot start")
print("voidrec-selfcheck ok (a stand-in)")
""")
UPDATE_ENV = {"VOIDREC_TEST_UPDATE_URL": f"http://127.0.0.1:{server.server_address[1]}", "VOIDREC_TEST_EXE": str(EXE),
              "VOIDREC_TEST_SELFCHECK": str(SELFCHECK), "VOIDREC_TEST_UPDATE_DELAY": "0.3", "VOIDREC_TEST_UPDATE_EVERY": "0.5",
              "VOIDREC_TEST_GAME_FILE": str(GAME), "VOIDREC_TEST_SELFCHECK_PATIENCE": "4", "VOIDREC_TEST_PROBATION": "3"}
ENV.update(UPDATE_ENV)


def update_state():
    return ((status() or {}).get("update") or {}).get("state")


def click_update():
    return requests.post(BASE + "/api/update", headers=H, timeout=10)


def failed_with(words, what):
    r = click_update()
    ok(r.status_code == 200, f"{what}: the update is tried ({r.status_code} {r.text.strip()})")
    u = wait(lambda: (st := status()) and (st.get("update") or {}).get("state") == "failed" and st["update"], 40, f"{what}: it to fail")
    ok(words in u["error"], f"{what}: it says so ({u['error']!r})")
    ok(EXE.read_bytes() == OLD_BYTES and not NEW.exists() and not OLD.exists() and not (DATA_UPDATE / "pending.json").exists(),
       f"{what}: nothing was changed and nothing is left behind")


def run_python(code, **env):
    """Code run in the app copy, as the app would run it."""
    r = subprocess.run([sys.executable, "-c", code], cwd=PROJ, env={**ENV, **env, "VOIDREC_DATA": str(PROJ)}, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60)
    ok(r.returncode == 0, "the code ran" + ("" if r.returncode == 0 else "\n" + r.stdout[-2000:] + r.stderr[-2000:]))
    return r.stdout


def check_part():
    from playwright.sync_api import sync_playwright
    from web import until, watch

    # ---- who updates at all
    out = run_python("from voidrec import update\n"
                     "print(update.enabled(), update.number('0.52+'), update.number('0.9') < update.number('0.10'), update.number('1.0'))",
                     VOIDREC_TEST_UPDATE_URL="", VOIDREC_TEST_EXE="")
    ok(out.split() == ["False", "52", "True", "None"], f"a checkout run from source never looks; versions compare as numbers ({out.strip()})")
    out = run_python("from voidrec import update\nprint(update.enabled(), update.base_url())", VOIDREC_TEST_UPDATE_URL="http://example.com/x")
    ok(out.split() == ["False", "https://github.com/Antzelino/voidrec/releases"], "the test stand-in can only be on this PC")

    release()           # none yet
    start("--supervise")
    app_up()
    wait(lambda: "there is no release yet" in log_text(), 20, "the first look")
    ok(status()["update"] is None and click_update().status_code == 409, "no release yet (404): nothing is shown, nothing to install")
    release("0.1")
    wait(lambda: update_state() == "current", 20, "an older release to be seen")
    ok(click_update().status_code == 409, "an older release: up to date")
    release("0.999999", json=b"<html>not json</html>")
    wait(lambda: "cannot be read" in log_text(), 20, "the unreadable description to be logged")
    ok(update_state() == "current", "a description that cannot be read is logged, nothing else")

    release("0.999999")
    wait(lambda: update_state() == "available", 20, "the newer release to be seen")
    ok(requests.post(BASE + "/api/update", timeout=10).status_code == 403, "updating needs the page's own header")
    time.sleep(1.5)     # (a few more looks)
    ok("new version" not in desktop() and log_text().count("v0.999999 is available") == 1,
       "no Windows notification for a new version (the owner's choice), and the log is told once")

    GAME.write_text("")
    r = click_update()
    ok(r.status_code == 409 and "game is on" in r.json()["error"], f"refused while a game is on ({r.json()})")
    GAME.unlink()

    out = run_python("from voidrec import app, status\n"
                     "for s in ('available', 'failed', 'downloading', 'current'):\n"
                     "    status.set_update({'state': s, 'version': '0.9'})\n"
                     "    print(s, [m.text for m in app.App()._menu() if m and ('pdat' in m.text or 'Download' in m.text)])")
    ok("available ['Update to v0.9']" in out and "failed ['Update to v0.9', 'Download the new version myself']" in out
       and "downloading ['Updating to v0.9...']" in out and "current []" in out, f"the tray menu says it too:\n{out.strip()}")

    out = run_python("""
from voidrec import status, update
kinds = []
status.subscribe(lambda kind, data: kinds.append(kind))
update.fetch_latest = lambda *a: {"version": "0.999999"}
update.newer = lambda info: True
update.target = lambda: update.Path(update.__file__)
update.download = lambda *a: None          # downloaded, and by then a game is on
update._working.acquire()
update._work("0.999999")
print(status.snapshot()["update"]["state"], "notify" in kinds)
""", VOIDREC_TEST_GAME_FILE=__file__)
    ok(out.split()[-2:] == ["available", "False"], f"a game starting mid-update puts it off, it is not a failure ({out.strip()})")

    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = watch(b.new_page(viewport={"width": 1280, "height": 800}))
        pg.goto(BASE)
        ok(until(pg, "!document.querySelector('#updateRow').hidden"), "the page shows a line about it")
        ok(pg.inner_text("#updText") == "Voidrec v0.999999 is available" and pg.is_enabled("#btnUpdate") and not pg.is_visible("#btnReleases"),
           f"with an Update button ({pg.inner_text('#updateRow')!r})")
        pg.screenshot(path=str(SHOTS / "update_available.png"))
        pg.click("#btnSettings")
        ok(until(pg, "document.querySelector('#stVersion').textContent.includes('0.999999 is available')"), "Settings' corner says it too")
        pg.locator("#dlgSettings").screenshot(path=str(SHOTS / "update_settings.png"))
        ok(pg.is_visible("#stCheck") and pg.is_visible("#stRiot") and "isn't endorsed by Riot Games" in pg.inner_text("#stRiot"),
           "Settings has Check for updates and Riot's line")

        ok(pg.inner_text("#stCheck") == "Update", "with a newer version known, Settings' button installs it")

        def checked(says, what):
            ok(until(pg, "document.querySelector('#stCheck').innerText === 'Check for updates'"), f"{what}: the button checks")
            pg.click("#stCheck")
            ok(until(pg, f"!document.querySelector('#stCheck').disabled && document.querySelector('#stVersion').textContent.includes({says!r})"),
               f"{what}: {pg.inner_text('#stVersion')!r}")
        release()
        checked("up to date", "Check for updates, with no release")
        release("0.1")
        checked("up to date", "... with an older one")
        release("0.999999", json=b"<html>not json</html>")
        checked("cannot be read", "... with a description that cannot be read")
        release("0.999999")
        r = requests.post(BASE + "/api/update/check", headers=H, timeout=10).json()     # (not the button: the app may have looked by now)
        ok(r["update"] == {"state": "available", "version": "0.999999"}, f"... with a newer one ({r})")
        ok(until(pg, "document.querySelector('#stCheck').innerText === 'Update'"), "... the button turns into Update")
        pg.click("#stClose")
        pg.evaluate("gotStatus({...lastStatus, state: 'recording'})")
        ok(until(pg, "document.querySelector('#btnUpdate').disabled"), "greyed out while a game is recorded")
        pg.evaluate("gotStatus({...lastStatus, state: 'waiting'})")
        until(pg, "!document.querySelector('#btnUpdate').disabled")

        # ---- every way it can be refused: the old version stays as it is
        release("0.999999", sha256="0" * 64)
        failed_with("damaged", "a wrong checksum")
        release("0.999999", served=NEW_BYTES[:1000])
        failed_with("incomplete", "a download cut short")
        release("0.999999", data=NEW_BYTES + b"BROKEN")
        failed_with("does not run on this PC", "a new version that fails its self-check")
        release("0.999999", data=NEW_BYTES + b"HANG")
        failed_with("does not run on this PC", "a self-check that hangs")
        ok("does not finish - ending it" in log_text(), "... is ended")
        ok(until(pg, "document.querySelector('#updateRow').classList.contains('failed')"), "the page says the update did not work")
        ok(pg.is_visible("#btnReleases") and pg.inner_text("#btnUpdate") == "Try again", "with Try again and the download page")
        pg.screenshot(path=str(SHOTS / "update_failed.png"))
        pg.click("#btnReleases")
        wait(lambda: "open-releases\thttps://github.com/Antzelino/voidrec/releases/latest" in desktop(), 10, "the Releases page")
        ok(True, "which opens in the browser")
        ok("the update did not work" in desktop(), "a failed update is notified too")

        # ---- and one that works
        release("0.999999")
        first_app, first_launcher = status()["pid"], launcher_pids()[0]
        pg.click("#btnUpdate")
        wait(lambda: EXE.read_bytes() == NEW_BYTES, 40, "the new file to be in place")
        ok(OLD.read_bytes() == OLD_BYTES or "keeps running" in log_text(), "the old one is kept beside it, for now")
        app_up(not_pid=first_app)
        ok(len(launcher_pids()) == 2 and not apphelp.alive(first_launcher), "a new launcher took over from the old one")
        wait(lambda: not OLD.exists() and not (DATA_UPDATE / "swapped.json").exists(), 30, "the old version to be removed")
        ok("keeps running - removing the previous one" in log_text() and not NEW.exists(), "after running a while, the old version goes")
        ok("Traceback" not in log_text(), "no errors in the log")
        ok(desktop().count("This is now v0.999999") == 1, "and a notification says it was updated, once")

        # ---- the page follows: another version running means another page
        until(pg, "pageVersion !== null")
        pg.evaluate("window.before = 1; gotStatus({...lastStatus, version: '0.999999'})")
        pg.wait_for_function("window.before === undefined && document.querySelector('#glist').childElementCount > 0")
        ok(True, "when the version changes, the page loads itself again")
        b.close()


def swap_part():
    # ---- a new version that passes its self-check and then keeps stopping
    crashing = NEW_BYTES + b"and it stops at once"
    ENV["VOIDREC_TEST_CRASH_SIZE"] = str(len(crashing))
    release("0.999999", data=crashing)
    start("--supervise")
    app_up()
    wait(lambda: update_state() == "available", 20, "the release to be seen")
    ok(click_update().status_code == 200, "the update starts")
    wait(lambda: "putting v" in log_text() and "back." in log_text(), 90, "the old version to be put back")
    wait(lambda: len(launcher_pids()) == 3, 30, "the old version's launcher")
    app_up()
    ok(EXE.read_bytes() == OLD_BYTES, "after three crashes the old version is back")
    ok(log_text().count("TEST: this copy stops at once") == 3, "it had three tries")
    u = wait(lambda: (st := status()) and (st.get("update") or {}).get("state") == "failed" and st["update"], 20, "it to be told")
    ok("kept stopping" in u["error"], f"and it says why ({u['error']!r})")
    wait(lambda: not (DIR / "voidrec.bad.exe").exists() and not OLD.exists(), 30, "the leftovers to go")
    ok(not (DATA_UPDATE / "swapped.json").exists(), "nothing is left over")
    cleanup()
    wait(lambda: status() is None, 30, "Voidrec to be gone")

    # ---- it keeps stopping with no update in sight: the launcher offers a newer release itself
    (PROJ / "logs" / "voidrec.log").unlink()
    apphelp.DESKTOP_LOG.unlink()
    shutil.rmtree(DATA_UPDATE, ignore_errors=True)
    ENV["VOIDREC_TEST_CRASH_SIZE"] = str(len(OLD_BYTES))
    release("0.999999")
    start("--supervise")
    wait(lambda: "Update now?" in desktop(), 60, "the crash box to offer the newer version")
    ok("A newer version (v0.999999) is available" in desktop(), "the crash box offers it (the test says yes)")
    def in_place():
        try:
            return EXE.read_bytes() == NEW_BYTES
        except OSError:         # caught in the middle of the swap (or being scanned): look again
            return False
    wait(in_place, 60, "the new version to be put in place")
    app_up()
    ok(True, "and the new version runs")
    ok("Update: downloading " in log_text() and "passed its self-check" in log_text(), "what the launcher did for it is in the log (its own output goes nowhere)")
    cleanup()
    wait(lambda: status() is None, 30, "Voidrec to be gone")

    # ---- a file that cannot be replaced: everything stays as it was
    out = run_python("""
import json, os
from pathlib import Path
from voidrec import update
said = []
exe = update.target()
new = update.new_path(exe)
real = os.rename
for stuck in (1, 2):                  # the 1st rename (the running one aside) or the 2nd (the new one into its place) fails
    new.write_bytes(b"new one")
    update._write(update.PENDING, {"target": str(exe), "new": str(new), "version": "0.9", "size": 7,
                                   "sha256": update._sha256(new)})
    calls = [0]
    def rename(a, b):
        calls[0] += 1
        if calls[0] == stuck:
            raise PermissionError("held by something")
        real(a, b)
    os.rename = rename
    update.RENAME_PATIENCE = 0
    update._rename.__defaults__ = (0,)
    before = exe.read_bytes()
    print(stuck, update.apply(said.append), exe.read_bytes() == before, update.old_path(exe).exists(), update.MARKER.exists(),
          json.loads(update.FAILED.read_text())["version"])
    os.rename = real
print(chr(10).join(said))
""")
    ok("1 False True False False 0.9" in out and "2 False True False False 0.9" in out and "old version is back" in out,
       f"a failed swap leaves the old version in place:\n{out.strip()}")
    print("UPDATE TESTS OK")


try:
    check_part() if PART == "check" else swap_part()
finally:
    cleanup()
    server.shutdown()
