"""Installing Voidrec and removing it again (voidrec/install.py): the welcome card, Settings > Startup, what "Install" does
(the copy is real, into a folder of the test's own; shortcuts, the Apps & features entry, starting the installed copy and
deleting the original only go to the desktop log), and `--uninstall`. The real shortcuts/registry/relaunch need the real PC
(checked by hand, see CLAUDE.md)."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apphelp
from apphelp import ENV, PROJ, app_up, cleanup, desktop, log_text, ok, setup, start, status, wait
from common import BASE, DESKTOP_LOG, SHOTS, SLOT, WORK
from playwright.sync_api import sync_playwright
from web import until, watch
import requests

H = {"X-Voidrec": "1"}
INSTALL = WORK / f"install{SLOT}"
FAKE_EXE = WORK / f"fake-voidrec{SLOT}.exe"
setup()
FAKE_EXE.write_bytes(b"MZ-not-really-an-exe" * 100)
import shutil
shutil.rmtree(INSTALL, ignore_errors=True)
ENV.update({"VOIDREC_TEST_INSTALLABLE": "1", "VOIDREC_INSTALL_DIR": str(INSTALL), "VOIDREC_TEST_EXE": str(FAKE_EXE)})

start("--supervise")
try:
    app_up()
    s = requests.get(BASE + "/api/install").json()
    ok(s["installable"] and s["offer"] and not s["installed"] and s["dir"] == str(INSTALL), f"a copy that is not installed offers it: {s}")
    ok(requests.post(BASE + "/api/install", headers=H, json={"startup": "yes"}).status_code == 400, "wrong options are refused")
    ok(requests.post(BASE + "/api/install", json={}).status_code == 403, "installing needs the page's own header")

    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = watch(b.new_page(viewport={"width": 1500, "height": 1000}))
        pg.goto(BASE)
        ok(until(pg, "document.querySelector('#dlgInstall').open"), "the welcome card opens by itself the first time")
        pg.locator("#dlgInstall").screenshot(path=str(SHOTS / "install_card.png"))
        ok(pg.is_checked("#instStartup") and pg.is_checked("#instMenu") and not pg.is_checked("#instDesktop") and pg.is_checked("#instDelete"),
           "start with Windows and the Start menu are ticked, the desktop shortcut is not, the downloaded copy goes")
        pg.keyboard.press("Escape")
        ok(pg.evaluate("document.querySelector('#dlgInstall').open"), "Escape is not an answer")
        pg.keyboard.press(" "); pg.keyboard.press("Enter")
        ok(pg.is_checked("#instStartup") and pg.evaluate("document.activeElement.id === 'dlgInstall' && document.querySelector('#dlgInstall').open"), "... nor are Space and Enter, and they untick nothing")

        # "keep running from here": remembered, never shown again by itself - but Settings still offers it
        pg.click("#instKeep")
        until(pg, "!document.querySelector('#dlgInstall').open")
        wait(lambda: (PROJ / "cache" / "install.declined").exists(), 10, "the answer to be remembered")
        ok(not requests.get(BASE + "/api/install").json()["offer"], "after \"keep running from here\" there is no offer")
        pg.reload()
        pg.wait_for_function("document.querySelector('#glist') !== null")
        pg.evaluate("loadInstall()")
        ok(pg.evaluate("document.querySelector('#dlgInstall').open") is False, "the card does not come back")
        pg.click("#btnSettings")
        until(pg, "document.querySelector('#dlgSettings').open && !document.querySelector('#stInstallRow').hidden")
        ok(pg.is_visible("#stInstall"), "Settings > Startup offers \"Install Voidrec...\"")
        pg.locator("#dlgSettings").screenshot(path=str(SHOTS / "install_settings.png"))
        pg.click("#stInstall")
        ok(until(pg, "document.querySelector('#dlgInstall').open && !document.querySelector('#dlgSettings').open"),
           "it opens the same card (and closes Settings)")

        # install, without the desktop shortcut
        pg.click("#instGo")
        ok(until(pg, "document.querySelector('#instMsg').textContent.startsWith('Installed')"), "the card says it is installed")
        pg.locator("#dlgInstall").screenshot(path=str(SHOTS / "install_done.png"))
        b.close()

    exe = INSTALL / "voidrec.exe"
    ok(exe.is_file() and exe.read_bytes() == FAKE_EXE.read_bytes() and not (INSTALL / "voidrec.exe.new").exists(),
       "voidrec.exe was copied to the install folder")
    d = desktop()
    ok(f"shortcut\tstartmenu -> {exe}" in d and "shortcut\tdesktop" not in d, "the Start menu shortcut was made, the desktop one was not")
    ok(any(l.startswith("uninstall-entry\tadd") and str(exe) in l and l.endswith("--uninstall") for l in d.splitlines()), "it is in Apps & features, and removing it runs voidrec.exe --uninstall")
    wait(lambda: "install-handover" in desktop(), 10, "the hand-over to the installed copy")
    ok(f"install-handover\t{exe} (delete the original: True)" in desktop(), "the installed copy is started and the downloaded one goes")
    cfg = json.loads((PROJ / "config.json").read_text())
    ok(cfg.get("start_with_windows") is True and not (PROJ / "cache" / "install.declined").exists(), "start with Windows is on (as ticked)")
    ok("Installing Voidrec into" in log_text(), "the log says it")

    # ---- uninstall (Apps & features runs the installed copy with --uninstall): the app is told to quit, everything goes
    pid = status()["pid"]
    r = subprocess.run([sys.executable, "app.pyw", "--uninstall"], cwd=PROJ, env=ENV, capture_output=True, timeout=240)
    ok(r.returncode == 0, f"--uninstall finishes (exit code {r.returncode})")
    d = desktop()
    ok("Remove Voidrec from this PC?" in d and "Also delete Voidrec's settings" in d, "it asks twice: remove it, and delete the settings?")
    ok(f"shortcut-remove\tstartmenu -> {exe}" in d and f"shortcut-remove\tdesktop -> {exe}" in d, "both shortcuts are removed if they are there")
    ok("uninstall-entry\tremove" in d and d.rstrip().split("\n")[-1].startswith("messagebox\tUninstall Voidrec: Voidrec was removed"),
       "the Apps & features entry is removed and it says it is done")
    ok("autostart\toff" in d.split("uninstall-entry\tremove")[1], "it leaves the Windows start-up list")
    ok("notifications\tforget" in d, "its notifications go, and what Windows knew about them")
    ok("remove-data\t" in d and (PROJ / "config.json").exists(), "(settings are only logged as deleted under the tests)")
    ok(not INSTALL.exists(), "the install folder is gone")
    wait(lambda: status() is None, 60, "the running Voidrec to have been closed")
    ok("Quit (asked by the uninstaller)" in log_text(), "the running Voidrec was asked to quit first")
    r = subprocess.run([sys.executable, "app.pyw", "--uninstall"], cwd=PROJ, env=ENV, capture_output=True, timeout=60)
    ok("is not installed on this PC" in desktop(), "uninstalling what is not installed just says so")
    print("INSTALL TESTS OK")
finally:
    cleanup()
    shutil.rmtree(INSTALL, ignore_errors=True)
    FAKE_EXE.unlink(missing_ok=True)
