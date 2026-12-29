"""The games folder cannot be opened, most likely because its drive is not connected: the window says so, that games are not
recorded meanwhile, and what can be done; Settings opens and another folder can be chosen; and everything is as it was when the drive
is back. (The window said "Recorder on", Settings did not open, and the next game was not recorded without a word.)
What the recorder does then, and when it says what, is in test_logic.py and test_edge.py; the server's answers in test_api.py."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASE, NO_DRIVE, PROJ, SHOTS
from playwright.sync_api import sync_playwright
from web import settle, until, watch

res, errs = [], []


def ok(c, m):
    res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)


cf, good = PROJ / "config.json", (PROJ / "config.json").read_text(encoding="utf-8")
games, other, letter = str(PROJ / "games"), PROJ / "other games", NO_DRIVE[:2]


def use(folder):
    cf.write_text(json.dumps({**json.loads(cf.read_text(encoding="utf-8")), "library_dir": str(folder)}), encoding="utf-8")


AHRI, GONE = "2026-12-06_21-30-00_Ahri", {"path": NO_DRIVE, "problem": "drive"}
SEE = """() => { const seen = s => $(s).checkVisibility({visibilityProperty: true}), text = s => seen(s) ? $(s).innerText.trim().split(/\\n+/) : null;
  return {title: $('#title').textContent, meta: $('#meta').textContent, box: text('#away'), line: $('#recText').textContent, dot: getComputedStyle($('#recStatus .dot')).backgroundColor,
    rows: document.querySelectorAll('#glist .item.game').length, open: S.cur && S.cur.id, storage: $('#storageText').innerText.split('\\n')[0], events: document.querySelectorAll('#mlist2 .mrow').length,
    play: !$('#btnPlay').disabled, header: seen('#gameActions'), novideo: seen('#novideo')}; }"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = watch(b.new_page(viewport={"width": 1280, "height": 760})); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/"); until(pg, "typeof S !== 'undefined' && S.cur && !document.documentElement.classList.contains('opening')"); settle(pg)

    def recorder(folder):
        """What Voidrec's recorder sends the page (this viewer runs without one)."""
        pg.evaluate("f => { gotStatus({...lastStatus, recorder: true, state: 'waiting', folder: f}); }", folder); settle(pg)

    # ---------------------------------------------------------------- unplugged while the window is open
    recorder(None); pg.click(f"#glist .item[data-id='{AHRI}'] .champ"); until(pg, f"S.cur && S.cur.id === '{AHRI}'"); settle(pg)
    before = pg.evaluate(SEE)
    use(NO_DRIVE); recorder(GONE); until(pg, "!$('#away').hidden"); settle(pg); now = pg.evaluate(SEE)
    ok(now["title"] == "Your games cannot be shown" and now["meta"] == f"The games folder {NO_DRIVE} cannot be opened. Is its drive connected?", f"the drive is unplugged: the window says so at once: {now['meta']}")
    ok(now["box"] == ["New games are not recorded until the drive is back.", "Connect it, and your games show up here again.", "Choose another folder..."], f"... what that means, and what can be done: {now['box']}")
    ok(now["line"] == "Not recording · games drive missing" and now["dot"] == "rgb(224, 166, 60)" and before["line"] == "Recorder on · waiting for a game", f"... and at the bottom left, in orange: {now['line']} (before: {before['line']})")
    ok(not (now["rows"] or now["open"] or now["storage"] or now["events"] or now["play"] or now["header"]) and before["rows"] == 3 and before["events"] > 5, f"nothing is shown that cannot be played: {now}")
    pg.mouse.move(0, 0); pg.screenshot(path=str(SHOTS / "away_window.png"))
    pg.click("#tabs button[data-tab=clips]"); settle(pg)
    ok(pg.inner_text("#clist").strip() == f"The clips folder {NO_DRIVE}\\clips cannot be opened. Is its drive connected?", f"the Clips tab does not say that there are none: {pg.inner_text('#clist').strip()}")
    pg.click("#tabs button[data-tab=games]")

    # ---------------------------------------------------------------- and back: the same game again
    use(games); recorder(None); until(pg, "S.cur"); settle(pg); now = pg.evaluate(SEE)
    ok(now == before, f"the drive is back: everything is as it was, with the game that was open: { {k: v for k, v in now.items() if v != before[k]} or 'no difference'}")

    # ---------------------------------------------------------------- Settings while it is missing
    use(NO_DRIVE); recorder(GONE); until(pg, "!$('#away').hidden")
    pg.click("#btnElsewhere"); pg.wait_for_selector("#dlgSettings[open]"); settle(pg)
    note = lambda: pg.evaluate("[$('#stLibNote').hidden ? null : $('#stLibNote').textContent, $('#stLibNote').classList.contains('bad'), $('#stLibDrive').hidden ? null : $('#stLibDrive .v').textContent, $('#stSave').disabled]")
    n = note()
    ok(n == ["This folder cannot be opened, so games are not recorded. Connect its drive, or choose another folder.", True, "not connected", True], f"the button opens Settings, which marks the folder: {n}")
    ok(pg.input_value("#stLib") == NO_DRIVE and pg.is_hidden("#stUsage") and pg.evaluate("document.activeElement.id") == "stLibPick", "... it does not claim to know how much the games use, and the keyboard is on Browse")
    pg.locator("#dlgSettings").screenshot(path=str(SHOTS / "away_settings.png"))
    pg.click("#stQuality input >> nth=2"); pg.click("#stSave"); until(pg, "$('#stMsg').textContent !== ''"); settle(pg)
    ok(pg.inner_text("#stMsg") == "Saved." and pg.input_value("#stLib") == NO_DRIVE and note()[1], f"another setting can be saved meanwhile: {pg.inner_text('#stMsg')}")
    pg.fill("#stLib", letter + "\\else"); until(pg, "!$('#stLibNote').textContent.includes('not recorded')"); n = note()
    ok(n[:3] == ["This folder cannot be opened. Connect its drive, or choose another folder.", True, "not connected"], f"typing another folder on a drive that is not there: {n[0]}")
    pg.fill("#stLib", str(other)); until(pg, "$('#stLibNote').textContent.startsWith('New games')"); n = note()
    ok(n[0] == f"New games go here. The ones on {letter} stay there; choose that folder again to see them." and not n[1] and n[2].endswith(" free") and not n[3], f"another folder: what happens to the games: {n}")
    pg.locator("#dlgSettings").screenshot(path=str(SHOTS / "away_settings_other.png"))
    pg.click("#stSave"); until(pg, "$('#stMsg').textContent === 'Saved.'"); until(pg, "listed"); settle(pg); now = pg.evaluate(SEE)
    ok(json.loads(cf.read_text(encoding="utf-8"))["library_dir"] == str(other) and now["title"] == "No games yet" and not now["box"] and note()[0] is None and pg.is_visible("#stUsage"), f"saved: Voidrec goes on with that folder: {now['title']}")

    # ---------------------------------------------------------------- the first folder is chosen again
    pg.fill("#stLib", games); settle(pg); pg.click("#stSave"); until(pg, "S.cur"); settle(pg); pg.click("#stClose"); now = pg.evaluate(SEE)
    ok(now["rows"] == 3 and now["title"].startswith("Kai'Sa") and not now["box"], f"the first folder again: its games are back, the newest one is open: {now['title']}, {now['rows']} games")

    # ---------------------------------------------------------------- the folder opens, but Windows does not let Voidrec write to it
    recorder({"path": games, "problem": "folder"}); now = pg.evaluate(SEE)
    ok(now["line"] == "Not recording · games folder blocked" and now["rows"] == 3 and not now["box"] and "Choose another folder in Settings" in pg.inner_text("#recWarn"), f"only writing fails: the games can be watched, and it says that none are recorded: {now['line']} / {pg.inner_text('#recWarn')}")
    recorder(None); ok(pg.is_hidden("#recWarn") and pg.evaluate(SEE)["line"] == "Recorder on · waiting for a game", "... until it works again")

    # ---------------------------------------------------------------- the window is opened while the drive is not there
    use(NO_DRIVE); pg2 = watch(b.new_page(viewport={"width": 1280, "height": 760})); pg2.on("pageerror", lambda e: errs.append(str(e)))
    pg2.goto(BASE + "/"); until(pg2, "typeof S !== 'undefined' && $('#away') && !$('#away').hidden && !document.documentElement.classList.contains('opening')"); settle(pg2)
    now = pg2.evaluate(SEE); ok(now["title"] == "Your games cannot be shown" and len(now["box"]) == 3 and not now["rows"], f"opened without the drive: the same: {now['title']}")
    use(games); pg2.evaluate("look()"); until(pg2, "S.cur"); settle(pg2); now = pg2.evaluate(SEE)      # (it looks by itself every 10 s)
    ok(now["rows"] == 3 and now["title"].startswith("Kai'Sa") and not now["box"] and now["storage"].startswith("3 games"), f"... and when it is connected, the newest game: {now['title']}")
    b.close()
cf.write_text(good, encoding="utf-8")
ok(not errs, f"no script errors: {errs}")
print(f"{res.count(True)} passed, {res.count(False)} failed")
sys.exit(1 if False in res else 0)
