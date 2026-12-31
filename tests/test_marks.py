"""The clips that were made from a game: gold marks on its timeline (where they are, what the mouse gets from them, that the ruler is
still there for scrubbing, clips of the same moment), the same on the strip in full screen, and their number in History. All of it is right at once, whatever happens to a
clip, and nothing is asked or drawn anew for it."""
import json
import os
import shutil
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASE, DESKTOP_LOG, NO_DRIVE, PROJ, SHOTS
from playwright.sync_api import sync_playwright
from web import settle, until, watch

res, errs = [], []


def ok(c, m):
    res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)


# ---------------------------------------------------------------- the fixture's three games (21 s of video; game second 0 is at 4.435 s), and clips of them
games, records, clipdb, clipdir = PROJ / "games", PROJ / "library" / "games", PROJ / "library" / "clips", PROJ / "games" / "clips"
KAI = next(records.glob("*_KaiSa.json")).stem; ZED, AHRI = "2026-12-05_20-10-00_Zed", "2026-12-06_21-30-00_Ahri"
clipdb.mkdir(parents=True, exist_ok=True); clipdir.mkdir(exist_ok=True)
THUMB = (SHOTS.parent.parent.parent / "docs/screenshots/clip.jpg").read_bytes()


def clip(cid, name, game, start, end, **more):
    os.link(games / f"{KAI}.mp4", clipdir / f"{name}.mp4"); (clipdb / f"{cid}.jpg").write_bytes(THUMB)
    c = {"id": cid, "name": name, "file": f"{name}.mp4", "gameId": game, "champion": "Kai'Sa", "createdAt": "2026-12-20T10:00:00", "videoStart": start, "videoEnd": end, "duration": 3.0, "quality": "balanced", "bytes": 1, **more}
    (clipdb / f"{cid}.json").write_text(json.dumps({k: v for k, v in c.items() if v is not ...}), encoding="utf-8")


clip("one", "Tom & Jerry's 3", KAI, 9.435, 12.435)              # game second 5 to 8
clip("two", "The end", KAI, 17.0, 19.0)
own = (games / f"{KAI}.mp4").read_bytes() + bytes(100)           # (a size of its own: that is how one renamed in Explorer is recognised)
clip("zed", "Only here", ZED, 6.435, 8.435, bytes=len(own)); (clipdir / "Only here.mp4").unlink(); (clipdir / "Only here.mp4").write_bytes(own)
# ... and what must do no harm: the game is gone, there never was one, the video was cut shorter since, a record without its times
clip("gone", "Gone", "2020-01-01_00-00-00_Lux", 5, 8); clip("none", "None", None, 5, 8); clip("cut", "Cut", AHRI, 300.0, 310.0); clip("odd", "Odd", AHRI, ..., ...)

# what is on the timeline: each mark's clip, and its place in pixels from the lanes' left edge; where the ruler's bottom edge is; what the mouse says
LOOK = """() => { const L = $('#lanes').getBoundingClientRect(), R = $('#ruler').getBoundingClientRect(), el = $('#tlclips'), box = [...el.children].map(e => e.getBoundingClientRect()), tip = $('#tip');
  return {names: el.marks.map(k => k.c.name), x: box.map(r => [r.left - L.left, r.right - L.left]), y: box.map(r => [r.top - R.bottom, r.height]), wide: L.width,
    true_: el.marks.map(k => [k.c.videoStart, k.c.videoEnd].map(v => pct(v2g(v)) / 100 * L.width)), tip: tip.hidden ? null : tip.innerText, hot: [...el.children].findIndex(e => e.matches('.hot')), gold: [...el.children].map(e => getComputedStyle(e).backgroundColor === 'rgb(200, 170, 110)'),
    open: $('#dlgClip').open ? $('#dcTitle').textContent : null, at: video.currentTime, counts: Object.fromEntries([...document.querySelectorAll('#glist .item.game')].map(r => [r.dataset.id, r.querySelector('.nclips')?.textContent || ''])) }; }"""
near = lambda a, b, by=1.0: abs(a - b) <= by

with sync_playwright() as p:      # (Edge: what Voidrec's window is made of)
    b = p.chromium.launch(channel="msedge", args=["--autoplay-policy=no-user-gesture-required"]); pg = watch(b.new_page(viewport={"width": 1500, "height": 900}))
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    asked = []; pg.on("request", lambda r: asked.append(r.method) if r.url.endswith("/api/clips") else None)
    # (what there is at the moment the window's contents appear)
    pg.add_init_script("""new MutationObserver((_, o) => { const h = document.documentElement; if (h && document.body && !h.classList.contains('opening')) { o.disconnect(); window.first_ = [document.querySelectorAll('#tlclips i').length, document.querySelectorAll('.nclips').length]; } }).observe(document, {subtree: true, childList: true, attributes: true, attributeFilter: ['class']})""")

    def ready():
        pg.goto(BASE + "/"); until(pg, "typeof S !== 'undefined' && S.cur && !document.documentElement.classList.contains('opening') && video.readyState >= 1"); settle(pg)

    def openg(gid):
        pg.click(f"#glist .item[data-id='{gid}'] .champ"); until(pg, "g => S.cur.id === g && video.readyState >= 1", gid); settle(pg)
    look = lambda: pg.evaluate(LOOK)
    lanes = lambda: pg.locator("#lanes").bounding_box()
    away = lambda: pg.mouse.move(700, 300)
    def point(x, dy=-4):                 # (dy: from the lanes' top edge; the marks end 1 px above it)
        r = lanes(); pg.mouse.move(r["x"] + x, r["y"] + dy); return look()
    middle = lambda c, i: sum(c["x"][i]) / 2
    # every clip that the mouse would find along the marks, from left to right (hitAt is what pointing and pressing go by)
    sweep = lambda: pg.evaluate("""() => { const L = $('#lanes').getBoundingClientRect(), seen = []; for (let x = 0; x <= L.width; x++) { const n = hitAt(L.left + x, L.top - 4)?.c?.name; if (n && n !== seen.at(-1)) seen.push(n); } return seen; }""")
    ready()

    # ---------- History and the timeline, right when the window appears
    if pg.evaluate("S.cur.id") != KAI: openg(KAI)
    c = look()
    ok(c["counts"] == {KAI: "2", ZED: "1", AHRI: "2"} and pg.evaluate("window.first_")[1] == 3, f"History says how many clips each game has, from the first moment on: {c['counts']} {pg.evaluate('window.first_')}")
    ok(pg.evaluate("[...document.querySelectorAll('.nclips')].map(e => [e.title, e.previousElementSibling.className.split(' ')[0]])") == [["2 clips", "res"], ["2 clips", "res"], ["1 clip", "res"]], "... right after Win / Lose, and its tooltip says it in words")
    ok(c["names"] == ["Tom & Jerry's 3", "The end"] and all(near(a, b) for x, t in zip(c["x"], c["true_"]) for a, b in zip(x, t)) and near(c["x"][0][0], pg.evaluate("pct(5) / 100") * c["wide"]),
       f"a mark for each clip, from its start to its end (game time: the video's less what came before the game): {c['x']}")
    ok(all(near(y, -6, 0.1) and near(h, 5, 0.1) for y, h in c["y"]), f"... 5 px high, on the line at the bottom of the ruler: {c['y']}")

    # ---------- the mouse
    c = point(middle(c, 0)); lines = c["tip"].split("\n"); until(pg, "$('#tip img').naturalWidth > 0")
    ok(lines[0] == "Tom & Jerry's 3" and lines[1].startswith("Clip · 0:03 · ") and lines[2] == "click: open it" and c["hot"] == 0 and pg.evaluate("$('#tip img').naturalWidth > 0"), f"pointed at: its picture, its name, how long and big it is, and what a click does: {lines}")
    pg.screenshot(path=str(SHOTS / "marks_tip.png"))
    pg.evaluate("window.img = $('#tip img')"); point(middle(c, 0) + 5); ok(pg.evaluate("window.img === $('#tip img')"), "... and moving along it does not put the picture in anew")
    c = point(middle(c, 0), -18); ok("click to jump here" in c["tip"] and c["hot"] == -1, f"the ruler above it is the ruler: {c['tip']!r}")
    c = point(middle(c, 0), 12); ok("Clip ·" not in c["tip"] and c["hot"] == -1, "... and the events under it are events")
    was = look()["at"]; point(middle(c, 0)); pg.mouse.down(); mid = look(); pg.mouse.move(lanes()["x"] + middle(c, 0) + 2, lanes()["y"] - 4); pg.mouse.up(); pg.wait_for_selector("#dlgClip[open]"); settle(pg); c = look()
    ok(c["open"] == "Tom & Jerry's 3" and c["at"] == was == mid["at"] and c["tip"] is None, f"a click (with a hand that is not quite still) opens that clip, and the game's video stays where it is ({c['open']!r}, {was:.2f} -> {c['at']:.2f})")
    pg.keyboard.press("Escape"); until(pg, "!$('#dlgClip').open"); settle(pg)
    r = lanes(); pg.mouse.dblclick(r["x"] + middle(c, 0), r["y"] - 4, delay=40); settle(pg); ok(look()["open"] == "Tom & Jerry's 3", "a double click opens it, too, and its second half does not close it again"); pg.mouse.click(5, 895); until(pg, "!$('#dlgClip').open"); settle(pg)
    ok(look()["open"] is None, "... a click beside it does")
    x0 = middle(look(), 0); point(x0); pg.mouse.down(); pg.mouse.move(lanes()["x"] + x0 + 60, lanes()["y"] - 4, steps=6); g = pg.evaluate("x => x / $('#lanes').clientWidth * (S.v1 - S.v0) + S.v0", x0 + 60); t = look()["tip"]; pg.mouse.up(); settle(pg); c = look()
    ok(c["open"] is None and near(pg.evaluate("v2g(video.currentTime)"), g, 0.05) and "Clip" not in t, f"pressed on it and dragged: the video goes along, as anywhere on the ruler ({g:.2f}, {pg.evaluate('v2g(video.currentTime)'):.2f})")
    pg.mouse.click(lanes()["x"] + middle(c, 1), lanes()["y"] - 18); settle(pg); ok(look()["open"] is None and near(pg.evaluate("v2g(video.currentTime)"), 13.565, 0.1), "a click on the ruler above a mark jumps there"); away()

    # ---------- a clip that is being made: its handles come first, and the marks step back
    pg.evaluate("setClip(5, 8)"); settle(pg); c = look(); d = point(c["x"][0][0]); cursor = pg.evaluate("$('#tl').style.cursor"); pg.screenshot(path=str(SHOTS / "marks_making.png"))
    ok(c["gold"] == [False, False] and cursor == "ew-resize" and d["hot"] == -1, f"while a clip is made of the same moment, the marks are dim, and at their edges the mouse has the handles ({cursor})")
    pg.mouse.down(); pg.mouse.move(lanes()["x"] + c["x"][0][0] - 50, lanes()["y"] - 4, steps=3); pg.mouse.up(); a = pg.evaluate("S.clip.a"); d = point(middle(c, 0)); ok(a < 4.6 and d["open"] is None and d["hot"] == 0, f"... a handle can be dragged off a mark ({a:.2f}), and the mark can still be pointed at between them")
    pg.click("#cpClose"); away(); ok(look()["gold"] == [True, True], "... and the marks are gold again when that is over")
    pg.click("#btnAction"); pg.evaluate("video.pause()"); away(); c = look(); ok(c["gold"] == [True, True] and pg.evaluate("action.on"), '"Only the action" leaves them as they are'); pg.screenshot(path=str(SHOTS / "marks_action.png")); pg.click("#btnAction"); pg.evaluate("video.pause()")
    pg.click("#chips .tog[data-t=kill]"); ok(len(look()["x"]) == 2, "... and so do the Show filters"); pg.click("#chips .tog[data-t=kill]")

    # ---------- zoomed and moved: they are where the clips are; what is out of view is not there for the mouse either
    pg.evaluate("S.v0 = 6; S.v1 = 9; renderTimeline()"); settle(pg); c = look(); ok(c["names"] == ["Tom & Jerry's 3"] and near(c["x"][0][1], c["wide"] * 2 / 3) and c["x"][0][0] < 0, f"zoomed in: the part of it that is in view ({c['x']} of {c['wide']})")
    ok(sweep() == ["Tom & Jerry's 3"] and point(c["wide"] * 0.9)["hot"] == -1, "... which is all the mouse gets"); pg.keyboard.down("Shift"); pg.mouse.wheel(0, 2000); pg.keyboard.up("Shift"); settle(pg); c = look()
    ok(c["names"] == ["The end"] and near(c["x"][0][0], c["true_"][0][0]), f"moved to the end: the other one ({c['names']})"); pg.click("#zfit"); away()

    # ---------- another game; a clip whose place is not in the video any more does nothing, but is still one of the game's
    openg(ZED); c = look(); ok(c["names"] == ["Only here"] and near(c["x"][0][0], c["true_"][0][0]), f"another game has its own: {c['names']}")
    openg(AHRI); ok(look()["names"] == [] and sweep() == [], "clips from beyond the end of the video (cut shorter since), or without their times: no marks, and nothing breaks"); openg(KAI)

    # ---------- a clip is made, renamed, deleted, restored: at once, and the rows of History stay the ones they were
    pg.evaluate("window.row = $('#glist .item.game')"); same = lambda: pg.evaluate("window.row === $('#glist .item.game')"); asked.clear()
    pg.evaluate("clipFromMarker(S.shown.at(-1)); setClip(5, 8)"); pg.click("#cpName"); pg.keyboard.type("Same moment"); pg.keyboard.press("Enter"); until(pg, "clipsCache.length === 8 && $('#tlclips').children.length === 3", timeout=90000); settle(pg); c = look()
    ok(c["counts"][KAI] == "3" and same() and asked == ["POST", "GET"], f"a clip was made: its mark and the new number are there, and it took no more questions than before ({c['counts'][KAI]}, {asked})")
    ok(c["names"][:2] in (["Tom & Jerry's 3", "Same moment"], ["Same moment", "Tom & Jerry's 3"]) and near(c["x"][1][0] - c["x"][0][0], 14) and near((c["x"][0][0] + c["x"][1][0]) / 2, c["true_"][0][0]), f"... of the same moment as another one: they begin 14 px apart, as far to the left as to the right of where they should ({c['x']}, {c['true_'][0]})")
    ok(sorted(sweep()[:2]) == ["Same moment", "Tom & Jerry's 3"], "... and the mouse finds both")
    i = c["names"].index("Same moment"); pg.mouse.click(lanes()["x"] + (c["x"][0][0] + 6 if i == 0 else middle(c, 1)), lanes()["y"] - 4); pg.wait_for_selector("#dlgClip[open]"); ok(look()["open"] == "Same moment", "... and each opens")
    asked.clear(); pg.click("#dcRename"); pg.keyboard.type("Another name"); pg.keyboard.press("Enter"); until(pg, "$('#dcTitle').textContent === 'Another name' && $('#tlclips').marks.some(k => k.c.name === 'Another name')"); settle(pg); pg.click("#dcClose")
    ok("Another name" in sweep() and asked == ["GET"], f"renamed in its window: the timeline knows the new name ({asked})")
    pg.evaluate("look()"); settle(pg); ok(asked == ["GET"] and same(), "the look every 10 s asks for no clips, and makes no row anew")
    pg.click("#tabs [data-tab=clips]"); settle(pg); pg.hover("#clist .clipitem:has-text('Another name')"); pg.click("#clist .clipitem:has-text('Another name') [data-act=del]"); pg.click("#askOk"); until(pg, "$('#tlclips').children.length === 2"); settle(pg); c = look()
    ok(c["counts"][KAI] == "2" and "Another name" not in c["names"] and same(), f"deleted in the list: gone from both ({c['names']}, {c['counts'][KAI]})")
    f = f_end = clipdir / "The end.mp4"; f.rename(clipdir.parent / "aside.mp4"); f2 = clipdir / "Only here.mp4"; f2.rename(clipdir / "Renamed outside.mp4")           # (in Explorer)
    pg.click("#tabs [data-tab=games]"); pg.click("#tabs [data-tab=clips]"); until(pg, "$('#tlclips').children.length === 1"); c = look(); ok(c["counts"][KAI] == "1" and c["counts"][ZED] == "1", f"a clip taken away in Explorer: gone when the list of clips learns of it ({c['counts']})")
    (clipdir.parent / "aside.mp4").rename(f); pg.click("#tabs [data-tab=clips]"); until(pg, "$('#tlclips').children.length === 2"); ok(look()["counts"][KAI] == "2" and same(), "... and back when it is")
    pg.click("#tabs [data-tab=games]"); openg(ZED); ok(look()["names"] == ["Renamed outside"], "one renamed in Explorer has its new name"); openg(KAI)

    # ---------- full screen: the same marks above its strip, and the same with the mouse
    FULL = """() => { const s = stripIn.getBoundingClientRect(), el = $('#stripClips'), box = [...el.children].map(e => e.getBoundingClientRect()), tip = $('#stripTip'), [d0, d1] = domain();
      return {names: el.marks.map(k => k.c.name), x: box.map(r => [r.left - s.left, r.right - s.left]), true_: el.marks.map(k => [k.c.videoStart, k.c.videoEnd].map(v => (v2g(v) - d0) / (d1 - d0) * s.width)), y: box.map(r => s.top - r.bottom), head: s.top - $('#stripPlay').getBoundingClientRect().top,
        tip: tip.hidden ? null : tip.innerText, clear: tip.hidden || tip.getBoundingClientRect().bottom <= Math.min(...box.map(r => r.top)), hot: [...el.children].findIndex(e => e.matches('.hot')), gold: [...el.children].map(e => getComputedStyle(e).backgroundColor === 'rgb(200, 170, 110)'), left: s.left, top: s.top,
        open: $('#dlgClip').open ? $('#dcTitle').textContent : null, state: [inFull(), !!fsHeld, getComputedStyle(fsbar).visibility, video.paused, video.currentTime, $('#toast').parentElement.id, $('#btnFull').title, document.activeElement.id]}; }"""
    full = lambda: pg.evaluate(FULL); was = pg.evaluate("['#side', '#stage', '#tlwrap', '#evcol'].map(s => JSON.stringify($(s).getBoundingClientRect()))"); pg.evaluate("video.currentTime = 10; video.pause()"); settle(pg); away(); pg.evaluate("S.v0 = 6; S.v1 = 9; renderTimeline()")
    def into(): pg.keyboard.press("f"); until(pg, "inFull()"); pg.set_viewport_size({"width": 1920, "height": 1080}); until(pg, "innerWidth === 1920"); settle(pg)
    def out(): until(pg, "!inFull()"); pg.set_viewport_size({"width": 1500, "height": 900}); until(pg, "!fsHeld"); settle(pg)
    def on(f, i, dy=-9): pg.mouse.move(f["left"] + sum(f["x"][i]) / 2, f["top"] + dy); return full()
    def click(f, i): on(f, i); pg.mouse.down(); pg.mouse.up(); settle(pg); return full()
    into(); f = full(); ok(f["names"] == ["Tom & Jerry's 3", "The end"] and all(near(a, b) for x, t in zip(f["x"], f["true_"]) for a, b in zip(x, t)) and min(f["y"]) >= f["head"] + 2, f"full screen: both marks of the whole game (the timeline is zoomed in) above the strip, clear of the playhead ({f['x']}, {f['y']}, {f['head']})")
    h = on(f, 0); ok(h["tip"].startswith("Tom & Jerry's 3\nClip · 0:03") and h["hot"] == 0 and h["clear"] and "Clip ·" not in on(f, 0, 6)["tip"], f"pointed at: the same box, above the mark; on the strip under it are the events ({h['tip']!r})"); on(f, 0); pg.screenshot(path=str(SHOTS / "marks_full.png"))
    before = full()["state"]; c = click(f, 0); ok(c["open"] == "Tom & Jerry's 3" and c["state"][:6] == before[:6] and c["tip"] is None, f"a click opens the clip over the full screen ({c['open']!r}, {c['state']})"); pg.screenshot(path=str(SHOTS / "marks_full_clip.png"))
    pg.click("#dcClose"); settle(pg); a = full(); click(f, 0); pg.mouse.click(300, 200); settle(pg); a2 = full(); ok(a["open"] is a2["open"] is None and a["state"] == a2["state"] == before, f"closed with its button, or with a click beside it: all is as it was, still full screen ({a['state']})")
    click(f, 1); pg.evaluate("clipVideo.requestFullscreen()"); until(pg, "document.fullscreenElement === clipVideo"); settle(pg); pg.evaluate("document.exitFullscreen()"); until(pg, "document.fullscreenElement === vidcol"); settle(pg); a = full()
    ok(a["open"] == "The end" and a["state"][:7] == before[:7], f"the clip's own full screen, over that one, and back: the clip is still open, and the game behind it full screen ({a['state']})"); pg.click("#dcClose"); settle(pg)
    on(f, 0); pg.mouse.down(); pg.mouse.move(f["left"] + 960, f["top"] - 9, steps=5); g = pg.evaluate("currentG()"); pg.mouse.up(); settle(pg); a = full(); ok(a["open"] is None and near(g, pg.evaluate("domain()[1] * 960 / stripIn.clientWidth"), 0.05) and near(a["state"][4], g + 4.435, 0.05), f"pressed on it and dragged: the video goes along ({g:.2f})")
    pg.evaluate("setClip(10, 12)"); a = full()["gold"]; pg.evaluate("closeClip()"); ok(a == [False, False] and full()["gold"] == [True, True], "dim while a clip is being made there")
    click(f, 1); pg.click("#dcDelete"); pg.click("#askOk"); until(pg, "$('#stripClips').children.length === 1 && !$('#dlgClip').open"); settle(pg); a = full(); ok(a["names"] == ["Tom & Jerry's 3"] and a["state"][0] and look()["counts"][KAI] == "1", f"a clip deleted there: its mark is gone at once ({a['names']})")
    click(f, 0); pg.click("#dcDelete"); settle(pg); pg.evaluate("document.exitFullscreen()"); out(); a = pg.evaluate("[dlgAsk.open, dlgClip.open]"); pg.evaluate("dlgClip.close()"); into(); click(f, 0); pg.evaluate("document.exitFullscreen()"); out()
    ok(a == [False, True] and pg.evaluate("!dlgAsk.open && !dlgClip.open"), "Esc (Edge itself leaves the full screen, and keeps the key): what is on top is closed as well, the question or the clip")
    now = pg.evaluate("['#side', '#stage', '#tlwrap', '#evcol'].map(s => JSON.stringify($(s).getBoundingClientRect()))"); ok(now == was, "... and the window is as it was"); pg.evaluate("fitView(); renderTimeline()")
    binned = next(DESKTOP_LOG.with_suffix(".bin").glob("The end*.mp4")); binned.rename(f_end); pg.click("#tabs [data-tab=clips]"); until(pg, "$('#tlclips').children.length === 2"); ok(look()["counts"][KAI] == "2", "restored from the Recycle Bin: back on the timeline and in the number"); pg.click("#tabs [data-tab=games]")

    # ---------- the clips folder's drive is missing
    cf = PROJ / "config.json"; good = cf.read_text(encoding="utf-8"); cf.write_text(json.dumps({**json.loads(good), "clips_dir": NO_DRIVE}), encoding="utf-8"); pg.click("#tabs [data-tab=clips]"); until(pg, "!clipsCache.length"); settle(pg); c = look()
    ok(c["names"] == [] and not any(c["counts"].values()) and len(c["counts"]) == 3, "the clips folder cannot be opened: no marks and no numbers, and the games are still there")
    cf.write_text(good, encoding="utf-8"); pg.click("#tabs [data-tab=clips]"); until(pg, "clipsCache.length > 5"); settle(pg); pg.click("#tabs [data-tab=games]"); c = look(); ok(len(c["names"]) == 2 and c["counts"][KAI] == "2", "... and it is all back with it")
    cf.write_text(json.dumps({**json.loads(good), "library_dir": NO_DRIVE}), encoding="utf-8"); pg.evaluate("look()"); until(pg, "!$('#away').hidden"); settle(pg); ok(look()["names"] == [], "the games' drive is missing: nothing is left on the timeline")
    cf.write_text(good, encoding="utf-8"); pg.evaluate("look()"); until(pg, "S.cur && video.readyState >= 1 && $('#tlclips').children.length > 0"); settle(pg)

    # ---------- many clips, close together: each can be reached at every size of the window, and zooming in puts each in its place
    pg.evaluate("""() => { const o = clipsCache.find(c => c.id === 'one'), mk = (name, a, b) => ({...o, id: name, name, videoStart: a + offset(), videoEnd: b + offset()});
      window.real = clipsCache; clipsCache = [mk('A', 5, 8), mk('B', 5, 8), mk('C', 5.05, 7), mk('D', 6, 12), mk('first', 0, 0.2), mk('last', 16.3, 16.5), mk('last2', 16.4, 16.53)]; for (const c of clipsCache) c.gameId = S.cur.id; countClips(); renderClips(); }""")
    for w, h in ((1500, 900), (700, 800), (320, 480)):
        pg.set_viewport_size({"width": w, "height": h}); settle(pg); c = look(); got = set(sweep()); gaps = [round(y[0] - x[0], 1) for x, y in zip(c["x"], c["x"][1:])]
        ok(got == {"A", "B", "C", "D", "first", "last", "last2"} and min(gaps) >= 13 and c["x"][0][0] > -0.6 and c["x"][-1][1] < c["wide"] + 0.6, f"{w}x{h}: all seven can be pointed at, and none is cut off at the ends ({sorted(got)}, {gaps}, {c['x'][0][0]:.1f} to {c['x'][-1][1]:.1f} of {c['wide']:.0f})")
        pg.screenshot(path=str(SHOTS / f"marks_many_{w}.png"))
    pg.set_viewport_size({"width": 1500, "height": 900}); pg.evaluate("S.v0 = 4.9; S.v1 = 6.3; renderTimeline()"); settle(pg); c = look(); at = {n: (x[0], t[0]) for n, x, t in zip(c["names"], c["x"], c["true_"])}
    ok(near(*at["C"]) and near(*at["D"]) and near(at["B"][0] - at["A"][0], 14), f"zoomed in: those that begin at another moment are in their place, the two of the very same one stay side by side ({at})")
    # the drawing fills any strip that shows a stretch of the game
    s = pg.evaluate("""() => { const el = document.createElement('div'); el.className = 'clipmarks'; el.style.cssText = 'left: 100px; right: auto; width: 300px; top: 0'; document.body.append(el); drawClips(el, ...domain());
      const [d0, d1] = domain(), k = el.marks.find(k => k.c.name === 'D'), r = el.children[el.marks.indexOf(k)].getBoundingClientRect(), hit = clipAt(el, r.right - 2), out = [el.children.length, r.right - 100, (12 - d0) / (d1 - d0) * 300, hit.c.name]; el.remove(); return out; }""")
    ok(s[0] == 7 and near(s[1], s[2]) and s[3] == "D", f"the same marks on another strip: {s}"); pg.evaluate("clipsCache = window.real; fitView(); renderTimeline(); countClips()")

    # ---------- the left column: it needs more only where the widest row has clips, and then only what the number takes
    wide = lambda n: pg.evaluate("""n => { const row = $(`#glist .item[data-id='${S.cur.id}']`); row.querySelector('.champ').textContent = 'Nunu & Willump'; clipsCache = clipsCache.filter(c => c.gameId !== S.cur.id).concat(Array.from({length: n}, (_, i) => ({...clipsCache[0], id: 'w' + i, gameId: S.cur.id})));
      countClips(); refitSide(); setSideW(sideLo); const r = row.querySelector('.r1'); return [sideLo, r.scrollWidth - r.clientWidth, row.querySelector('.nclips')?.getBoundingClientRect().width || 0]; }""", n)
    none, two, dozen = wide(0), wide(2), wide(12)
    ok(none[2] == 0 and 0 < two[0] - none[0] <= two[2] + 9 and two[2] < 26 and dozen[0] > two[0] and none[1] == two[1] == dozen[1] == 0, f"the widest row with clips: the column's smallest width grows by the number and the gap before it, and nothing is cut ({none}, {two}, {dozen})")
    b.close()
ok(not errs, f"no script errors: {errs}")
print(f"{res.count(True)} passed, {res.count(False)} failed")
sys.exit(1 if False in res else 0)
