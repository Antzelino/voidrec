"""The playback speed: its slider (0.25x to 2x, 1x in the middle and drawn to it), the value, the wheel and the keys < and >; that the video really plays that
fast, with its sound; and that everything else in the viewer is as exact as at 1x.

Parts, so that run_all can run them side by side:
    py test_speed.py slider     # the slider and all the ways to set the speed, where the speed is kept, the narrow row
    py test_speed.py plays      # what the playing video does at 2x and 0.25x: "Only the action", a clip's preview, the sound..."""
import re
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SHOTS, WORK, BASE, ffmpeg
from playwright.sync_api import sync_playwright
from web import settle, until, watch

res, errs = [], []
WHICH = sys.argv[1:] or ["slider", "plays"]
def ok(c, m): res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)

GOLD = "rgb(200, 170, 110)"
# what the row shows and what the video does; fixed: where everything in the row is
LOOK = """(() => { const v = $('#speed .speedval'), s = $('#speed input'), c = getComputedStyle(v), r = e => { const b = e.getBoundingClientRect(); return [b.left, b.width].map(x => Math.round(x * 10) / 10).join('+'); };
  return {says: v.textContent, rate: video.playbackRate, next: video.defaultPlaybackRate, now: speed.now, gold: c.color === '%s', framed: [c.borderTopColor, c.backgroundColor].some(x => x !== 'rgba(0, 0, 0, 0)'),
    aria: s.getAttribute('aria-valuetext'), at: +s.value, focus: document.activeElement.id || document.activeElement.className || document.activeElement.type || document.activeElement.tagName,
    fixed: [...$('#transport').children, v, s].filter(e => e.getClientRects().length).map(e => (e.id || e.className || e.type) + ' ' + r(e)).join(', ')}; })()""" % GOLD


def opened(b, width=1500, height=1000):
    pg = watch(b.new_page(viewport={"width": width, "height": height})); pg.on("pageerror", lambda e: errs.append(str(e)))
    load(pg); return pg
def load(pg): pg.goto(BASE + "/"); pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length > 5 && document.getElementById('video').readyState >= 1"); settle(pg)
def look(pg): return pg.evaluate(LOOK)
def is_(c, v): return c["says"] == f"{v:g}x" and c["rate"] == c["next"] == c["now"] == v and c["aria"] == c["says"] and c["gold"] == (v != 1)
def put(pg, v): pg.evaluate("v => setSpeed(v)", v)


def slider(b):
    pg = opened(b); V = pg.evaluate; box = pg.locator("#speed input").bounding_box(); y = box["y"] + box["height"] / 2
    X = lambda place: box["x"] + 1 + 4 + 4 + (box["width"] - 2 - 8 - 8) * place        # (place: 0 to 1. A 1px frame, 4px, and half of the 8px knob)
    at = lambda v: X(pg.evaluate("v => speedPlace(v)", v))
    away = lambda: pg.mouse.move(700, 300)
    c = look(pg); first = c["fixed"]
    ok(is_(c, 1) and not c["framed"], f"a window that was just opened plays at 1x, and nothing about it is gold ({c['says']}, {c['rate']})")
    order = pg.evaluate("[...$('#transport').children].filter(e => e.getClientRects().length).map(e => e.id || e.className)")
    ok(order == ["btnPlay", "btnMute", "vol", "btnAction", "grow", "speed", "btnFull", "btnKeys"], f"it is at the right end, before the full-screen button: {order}")
    ok(box["width"] == 80 and pg.inner_text("#speed") == "1x", f"a short slider ({box['width']}px, the volume has 120), and beside it only {pg.inner_text('#speed')!r}")
    pg.screenshot(path=str(SHOTS / "speed_1x.png"), clip=pg.locator("#transport").bounding_box())

    # ---------- the scale: 1x in the middle
    said = {}
    for place, v in ((0, .25), (.5, 1), (1, 2)): pg.mouse.click(X(place), y); said[v] = look(pg)
    ok(all(is_(c, v) for v, c in said.items()), f"0.25x and 2x are its ends, and 1x is exactly in the middle: {[c['says'] for c in said.values()]}")
    ok(all(c["fixed"] == first for c in said.values()), "whatever the speed, nothing in the row moves or changes its width")
    # the small mark is where the knob is at 1x (looked for in the picture itself, above the 4px track)
    put(pg, .5); away(); settle(pg); cut = {"x": box["x"], "y": box["y"], "width": box["width"], "height": box["height"]}
    import base64
    COLUMNS = """async b64 => { const i = new Image(); i.src = 'data:image/png;base64,' + b64; await i.decode(); const c = document.createElement('canvas'); c.width = i.width; c.height = i.height; const x = c.getContext('2d'); x.drawImage(i, 0, 0);
      const d = x.getImageData(0, Math.round(i.height / 2) - 5, i.width, 1).data, lit = f => { const n = []; for (let k = 6; k < i.width - 6; k++) if (f(d[k * 4])) n.push(k); return n.length ? [n[0], n.at(-1) + 1] : null; }; return {mark: lit(v => v > 80 && v < 180), knob: lit(v => v > 225)}; }"""
    seen = lambda: pg.evaluate(COLUMNS, base64.b64encode(pg.screenshot(clip=cut)).decode())
    slow = seen(); put(pg, 1); settle(pg); one = seen(); mid = lambda r: sum(r) / 2 if r else -99
    ok(abs(mid(slow["mark"]) - mid(one["knob"])) <= 0.5 and abs(mid(one["knob"]) - box["width"] / 2) <= 0.5 and mid(slow["knob"]) < mid(slow["mark"]) - 15, f"the knob is in the middle at 1x, and a small mark stays there ({slow['mark']}, {one['knob']}, {box['width']}px)")

    # ---------- dragged slowly, a pixel at a time, from one end to the other and back: every step comes, in order, and 1x holds on to the knob
    def drag(px):
        got = []; pg.mouse.move(px[0], y); pg.mouse.down()
        for x in px: pg.mouse.move(x, y); got.append(pg.evaluate("[speed.now, video.playbackRate, $('#speed .speedval').textContent, +$('#speed input').value, speedPlace(speed.now)]"))
        pg.mouse.up(); return got
    px = [round(X(0)) - 3 + i for i in range(round(X(1) - X(0)) + 7)]
    there, back = drag(px), drag(px[::-1]); v = [g[0] for g in there]; wide = lambda s, list_: sum(x == s for x in list_)
    ok(all(g[0] == g[1] and g[2] == f"{g[0]:g}x" and abs(g[3] - g[4]) < 1e-9 for g in there + back), "dragged: at every pixel the video, the value and the knob say the same")
    ok(v == sorted(v) and v[0] == .25 and v[-1] == 2 and [g[0] for g in back] == v[::-1], "... in order from 0.25x to 2x, and the same on the way back")
    ok(all(abs(x * 20 - round(x * 20)) < 1e-9 for x in v) and all(round(.25 + i * .05, 2) in v for i in range(36)), f"... in steps of 0.05, all of them ({sorted(set(v))})")
    near = {s: wide(s, v) for s in (.95, 1, 1.05)}
    ok(12 <= near[1] <= 17 and near[1] >= 4 * max(near[.95], near[1.05]), f"1x takes far more pixels for itself than the steps beside it: {near}")
    ok({.95, 1.05} <= set(v), "... and 0.95x and 1.05x can be had right beside it")
    c = look(pg); ok(c["focus"] == "BODY", f"let go, the keys belong to the player again ({c['focus']})")

    # ---------- back to 1x: a double click, a click on the value
    pg.mouse.dblclick(X(.1), y); ok(is_(look(pg), 1), f"a double click on the slider: 1x ({look(pg)['says']})")
    pg.mouse.click(at(.5), y); c = look(pg); away(); settle(pg); pg.screenshot(path=str(SHOTS / "speed_half.png"), clip=pg.locator("#transport").bounding_box())
    ok(is_(c, .5) and not c["framed"], f"another speed than 1x is gold, and still plain text ({c['says']})")
    pg.hover("#speed .speedval"); tip = pg.get_attribute("#speed .speedval", "title"); pg.click("#speed .speedval"); c = look(pg); ok(is_(c, 1) and tip == "Back to 1x", f"a click on the value: 1x (it says {tip!r}, then {c['says']})")
    ok("(< and >)" in pg.get_attribute("#speed input", "title"), "the tooltip names the keys")

    # ---------- the wheel: one step a notch, and at 1x it stops for a moment
    put(pg, .85); pg.mouse.move(X(.5), y); zoom = pg.evaluate("[S.v0, S.v1]"); seen = []
    pg.evaluate("window.__v = []; video.addEventListener('ratechange', () => __v.push(video.playbackRate))")
    for _ in range(8): pg.mouse.wheel(0, -100)
    settle(pg); c = look(pg); went = list(dict.fromkeys(V("__v"))); ok(is_(c, 1) and went == [.9, .95, 1], f"one turn of the wheel from 0.85x: it stops at 1x ({went})")
    until(pg, "performance.now() > speed.rested"); pg.mouse.wheel(0, -100); settle(pg); a = look(pg); pg.mouse.wheel(0, -100); settle(pg); a2 = look(pg)
    ok(is_(a, 1.05) and is_(a2, 1.1), f"... and turned on, it goes on: {a['says']}, {a2['says']}")
    for _ in range(3): pg.mouse.wheel(0, 100)
    settle(pg); ok(is_(look(pg), 1), f"from above it stops there, too ({look(pg)['says']})"); until(pg, "performance.now() > speed.rested")
    for _ in range(20): pg.mouse.wheel(0, 100)
    settle(pg); low = look(pg); pg.evaluate("setSpeed(1.5)")
    for _ in range(14): pg.mouse.wheel(0, -100)
    settle(pg); ok(is_(low, .25) and is_(look(pg), 2) and pg.evaluate("[S.v0, S.v1, scrollY]") == [*zoom, 0], f"it ends at {low['says']} and {look(pg)['says']}, and neither zooms nor scrolls anything")
    pg.hover("#speed .speedval"); pg.mouse.wheel(0, 100); settle(pg); ok(is_(look(pg), 1.95), "the wheel works over the value as well")

    # ---------- the keys < and >, on any keyboard; the comma and the full stop still step single pictures
    put(pg, 1); away(); got = []
    for key in ["Shift+Period"] * 5 + ["Shift+Comma"] * 9: pg.keyboard.press(key); got.append(pg.evaluate("speed.now"))
    ok(got == [1.25, 1.5, 1.75, 2, 2, 1.75, 1.5, 1.25, 1, .75, .5, .25, .25, .25], f"> and < go through the usual speeds: {got}")
    put(pg, .6); pg.keyboard.press("Shift+Period"); up = pg.evaluate("speed.now"); put(pg, .6); pg.keyboard.press("Shift+Comma"); ok([up, pg.evaluate("speed.now")] == [.75, .5], "... from 0.6x to 0.75x or 0.5x")
    put(pg, 1); iso = pg.context.new_cdp_session(pg)          # (a German, French... keyboard: one key of its own, left of the Y or the W)
    def own_key(text, shift, repeat=False): iso.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": text, "text": text, "code": "IntlBackslash", "windowsVirtualKeyCode": 226, "modifiers": 8 if shift else 0, "autoRepeat": repeat}); iso.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": text, "code": "IntlBackslash", "windowsVirtualKeyCode": 226, "modifiers": 8 if shift else 0})
    own_key("<", False); a = pg.evaluate("speed.now"); own_key(">", True); own_key(">", True); ok([a, pg.evaluate("speed.now")] == [.75, 1.25], "... also where < and > are a key of their own")
    put(pg, .5); [own_key(">", True, i > 0) for i in range(9)]; ok(pg.evaluate("speed.now") == 1, "held down, it stops at 1x")
    put(pg, .5); pg.evaluate("video.currentTime = 5.01"); settle(pg); t = pg.evaluate("video.currentTime"); pg.keyboard.press("."); settle(pg); t2 = pg.evaluate("video.currentTime"); pg.keyboard.press(","); settle(pg)
    ok(abs(t2 - t - 1 / 30) < .02 and abs(pg.evaluate("video.currentTime") - t) < .02 and is_(look(pg), .5) and pg.evaluate("video.paused"), f". and , still step one picture, and leave the speed alone ({t:.3f} -> {t2:.3f})")
    pg.keyboard.press("?"); pg.wait_for_selector("#dlgKeys[open]"); ok(pg.evaluate("[...document.querySelectorAll('#dlgKeys dt')].some(d => d.textContent === '< >' && d.nextElementSibling.textContent === 'Slower / faster')"), "both are in the shortcuts list")
    pg.keyboard.press("Shift+Period"); ok(is_(look(pg), .5), "... and do nothing while that is open"); pg.click("#keysClose")
    # with Tab
    pg.focus("#btnAction"); pg.keyboard.press("Tab"); a = look(pg)["focus"]; pg.keyboard.press("Tab"); f = look(pg)["focus"]; got = []
    for key in ("ArrowRight", "ArrowUp", "ArrowLeft", "ArrowDown", "End", "PageDown", "Home", "PageUp", ">"): pg.keyboard.press(key); got.append(pg.evaluate("speed.now"))
    t = pg.evaluate("video.currentTime"); pg.keyboard.press("m"); m = pg.evaluate("video.muted"); pg.keyboard.press("m")
    ok("speedval" in a and f == "range" and got == [.55, .6, .55, .5, 2, 1.75, .25, .5, .75] and look(pg)["focus"] == "range" and m and t == pg.evaluate("video.currentTime"), f"Tab goes to the value, then to the slider; there the arrows are a step, Page up / down as > and <, Home and End its ends: {got}")
    pg.keyboard.press("Shift+Tab"); pg.keyboard.press("Enter"); ok(is_(look(pg), 1), "... and Enter on the value: 1x"); pg.evaluate("document.activeElement.blur()")

    # ---------- one speed for the viewer: another game keeps it, a window opened anew is at 1x; nothing is saved
    pg.mouse.click(at(.5), y); pg.click("#glist .item:not(.sel) .champ"); until(pg, "S.cur.id !== S.games[0].id && video.readyState >= 1"); settle(pg)
    ok(is_(look(pg), .5), f"another game: still {look(pg)['says']}, and so is its video ({look(pg)['rate']})")
    pg.evaluate("unloadVideo(); S.cur.video = null; syncControls()"); off = pg.evaluate("[$('#speed .speedval').disabled, $('#speed input').disabled]"); pg.keyboard.press("Shift+Period"); ok(off == [True, True] and pg.evaluate("speed.now") == .5, "no video: greyed out, and the keys do nothing")
    kept = pg.evaluate("localStorage.getItem('voidrec.prefs')"); load(pg); ok(is_(look(pg), 1) and "speed" not in kept.lower(), "the window opened anew: 1x")

    # ---------- full screen: it is there, and the keys show the bar
    pg.keyboard.press("f"); until(pg, "inFull()"); settle(pg); pg.set_viewport_size({"width": 1920, "height": 1080}); settle(pg)
    r = pg.locator("#speed input").bounding_box(); ok(r and r["y"] > 1000, f"in full screen the slider is in the bar ({r})")
    pg.evaluate("video.loop = true; video.play(); clearTimeout(barTimer); vidcol.classList.add('quiet')"); pg.keyboard.press("Shift+Period"); ok(until(pg, "getComputedStyle(fsbar).visibility === 'visible' && getComputedStyle(fsbar).opacity === '1'", timeout=3000) and is_(look(pg), 1.25), "a key that changes the speed shows the bar with it")
    pg.screenshot(path=str(SHOTS / "speed_full.png")); put(pg, 2); settle(pg); pg.evaluate("clearTimeout(barTimer); vidcol.classList.add('quiet')"); pg.keyboard.press("Shift+Period"); ok(until(pg, "!vidcol.classList.contains('quiet')", timeout=3000), "... also when it is already as fast as it goes")
    pg.keyboard.press("f"); until(pg, "!inFull()"); pg.close()

    # ---------- no room for the slider: a click on the value shows it above
    pg = opened(b, 900, 900); r = lambda s: pg.locator(s).bounding_box(); shows = lambda: pg.locator("#speed input").is_visible(); c = look(pg)
    ok(not shows() and not c["framed"] and is_(c, 1), f"a narrow row: only the value is there ({c['says']})"); pg.hover("#speed .speedval"); tip = pg.get_attribute("#speed .speedval", "title"); ok(tip == "Playback speed (< and >)", f"... that says what it is: {tip!r}")
    before = pg.evaluate("JSON.stringify([...document.querySelectorAll('#main *')].filter(e => !e.closest('#speed') && e.getClientRects().length).map(e => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; }))")
    pg.click("#speed .speedval"); settle(pg); v, s, st = r("#speed .speedval"), r("#speed .speedbar"), r("#stage"); after = pg.evaluate("JSON.stringify([...document.querySelectorAll('#main *')].filter(e => !e.closest('#speed') && e.getClientRects().length).map(e => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; }))")
    ok(shows() and s["y"] + s["height"] < v["y"] and abs(s["x"] + s["width"] / 2 - v["x"] - v["width"] / 2) < 1 and s["x"] > st["x"] and before == after, "a click on it: the slider is above it, and nothing else moves")
    i = r("#speed input"); pg.mouse.move(i["x"] + 9 + 62 / 2, i["y"] + 10); pg.mouse.down(); pg.mouse.move(i["x"] + 9 + 62 * pg.evaluate("speedPlace(.5)"), i["y"] + 10, steps=5); pg.mouse.up(); c = look(pg); away(); settle(pg); pg.screenshot(path=str(SHOTS / "speed_narrow.png"))
    ok(is_(c, .5) and shows(), f"dragged there: {c['says']}, and it stays open")
    p = pg.evaluate("video.paused"); pg.mouse.click(st["x"] + 60, st["y"] + 60); ok(not shows() and p != pg.evaluate("video.paused"), "a click elsewhere closes it (and does what it does: here it plays)"); pg.evaluate("video.pause()")
    pg.click("#speed .speedval"); a = shows(); pg.click("#speed .speedval"); ok(a and not shows() and is_(look(pg), .5), "a second click on the value closes it, too"); pg.click("#speed .speedval"); pg.keyboard.press("Escape"); ok(not shows(), "... and Esc")
    pg.focus("#btnAction"); pg.keyboard.press("Tab"); pg.keyboard.press("Enter"); a = look(pg)["focus"]; pg.keyboard.press("ArrowRight"); n = pg.evaluate("speed.now"); pg.keyboard.press("Escape"); e = look(pg)["focus"]; pg.keyboard.press("Enter"); pg.keyboard.press("Tab")
    ok([a, n] == ["range", .55] and "speedval" in e and not shows() and look(pg)["focus"] == "btnFull", f"with the keyboard: Enter opens it, the arrows move it, Esc goes back to the value, Tab goes on and closes it ({a}, {n}, {e}, {look(pg)['focus']})")
    pg.evaluate("document.activeElement.blur()"); pg.close()

    # ---------- the narrowest row: there is no room for the value either, unless it is not 1x: then it is where the volume was
    pg = opened(b, 480, 500); pg.set_viewport_size({"width": pg.evaluate("32 + vidLo + 14 + evLo"), "height": 500}); settle(pg)
    there = lambda: pg.evaluate("[$('#transport').classList.contains('tightest'), !!$('#speed .speedval').getClientRects().length, !!$('#vol').getClientRects().length]"); PLACES = "['#btnPlay','#btnMute','#btnAction','#btnFull','#btnKeys','#stage','#evcol'].map(s => { const b = $(s).getBoundingClientRect(); return [b.x, b.width].join('+'); }).join()"
    a, p1, vol = there(), pg.evaluate(PLACES), pg.locator("#vol").bounding_box(); pg.keyboard.press("Shift+Comma"); settle(pg); c, p2, val = there(), pg.evaluate(PLACES), pg.locator("#speed .speedval").bounding_box()
    ok(a == [True, False, True] and c == [True, True, False] and is_(look(pg), .75), f"the narrowest row: the keys still change it, and then the value is there instead of the volume ({a}, {c})")
    ok(p1 == p2 and abs(vol["x"] - val["x"]) < .1 and abs(vol["width"] - val["width"]) < .1, f"... exactly in its place: nothing else moves ({vol['x']:.1f}+{vol['width']:.1f}, {val['x']:.1f}+{val['width']:.1f})"); pg.screenshot(path=str(SHOTS / "speed_narrowest.png"))
    pg.click("#speed .speedval"); i = pg.locator("#speed input").bounding_box(); ok(i["x"] > 16 and i["x"] + i["width"] < pg.evaluate("$('#vidcol').getBoundingClientRect().right"), f"its slider is all in the video's column ({i})")
    pg.mouse.move(i["x"] + 9 + 62 / 4, i["y"] + 10); pg.mouse.down(); pg.mouse.move(i["x"] + 9 + 62 / 2, i["y"] + 10, steps=4); one = pg.evaluate("speed.now"); pg.mouse.move(i["x"] + 9 + 62, i["y"] + 10, steps=4); pg.mouse.up(); ok([one, pg.evaluate("speed.now")] == [1, 2], "dragged over 1x it stays under the mouse")
    pg.mouse.dblclick(i["x"] + 14, i["y"] + 10); pg.mouse.click(40, 200); settle(pg); ok(pg.evaluate("speed.now") == 1 and there() == a, "at 1x again, and elsewhere: the volume is back")
    ok(not errs, f"no script errors: {errs}"); pg.close()


SMALL = """([marks]) => { Object.assign(ACTION, {before: 0.6, after: 0.4, gap: 0.3, full: 0}); video.muted = true;
  S.cur.markers = marks.map(([type, t]) => ({type, t, label: `${type} at ${t}`, data: {}})); applyFilters(); }"""
# every picture of the playing video that was really shown (its game second), and the longest the page itself was kept from looking (a busy PC)
FILM = """(() => { window.__at = []; window.__held = 0; let last = 0; (function look(t) { if (!video.paused && last) __held = Math.max(__held, (t - last) / 1000); last = t; requestAnimationFrame(look); })(0); (function next() { video.requestVideoFrameCallback((_, picture) => { if (!video.paused) __at.push(v2g(picture.mediaTime)); next(); }); })(); })()"""


def plays(b):
    pg = opened(b); V = pg.evaluate; pg.evaluate(SMALL, [[("kill", 2.0), ("death", 5.0), ("assist", 7.0), ("kill", 8.0)]]); pg.evaluate(FILM); settle(pg)
    # ---------- the video really plays that fast, and all of it is shown at its own time
    for v in (.25, 2):
        put(pg, v); V("video.currentTime = 1; video.play()"); until(pg, "!video.seeking && video.currentTime > 1.05")
        pace, g, txt = V("(async () => { const a = video.currentTime, t = performance.now(); await new Promise(r => setTimeout(r, 700)); const pace = (video.currentTime - a) / (performance.now() - t) * 1000; tick(); return [pace, currentG(), $('#clock').textContent]; })()")
        shown = re.match(r"Game (\d+):([\d.]+) . Video (\d+):([\d.]+)", txt); ok((pace < .5 if v < 1 else pace > 1.2) and abs(int(shown[1]) * 60 + float(shown[2]) - g) < .1, f"at {v:g}x the video plays {pace:.2f} seconds a second, and the clock shows its own time ({txt})")
    V("video.pause()")

    # ---------- "Only the action": over the end of a part at the first look after it, as at 1x
    late = lambda seen, end: max(g for g in seen if g < end + 1.5) - end
    def film(): return V("[__at.splice(0), __held]")
    def clean(): V("__at.length = __held = 0")
    length = V("$('#btnAction').textContent")
    for v, start, last, ends, starts in ((2, 1.5, "video.paused && !video.seeking", [2.4, 5.4, 8.4], [4.4, 7.4]), (.25, 2.2, "__at.some(g => g > 4.5)", [2.4], [4.4])):
        put(pg, v); V("t => { video.currentTime = t + offset(); action.on = true; syncAction(); }", start); settle(pg); V("action.free = false"); clean(); V("video.play()"); until(pg, last); V("video.pause()"); seen, held = film()
        over = [late(seen, e) for e in ends]; first = [min(g for g in seen if g > s - .2) - s for s in starts]; room = held * v + 1 / 30
        ok(all(x < room for x in over) and all(-.05 < x < room + .05 for x in first) and not any(2.4 + room < g < 4.3 or 5.4 + room < g < 7.3 or g > 8.4 + room for g in seen), f"at {v:g}x it goes from part to part, {[f'{x * 1000:.0f} ms' for x in over]} after their ends, to {[f'{x * 1000:.0f} ms' for x in first]} from the starts (the page looked every {held * 1000:.0f} ms at worst)")
    ok(V("$('#btnAction').textContent") == length, f"the time on its button is that at 1x ({length!r})"); V("action.on = false; syncAction()")

    # ---------- a clip: its preview ends where it ends, and the clip that is made is the same
    for v, end in ((2, 4.8), (.25, 4.3)):
        put(pg, v); V("e => setClip(4.0, e)", end); clean(); pg.click("#cpPreview"); until(pg, "video.paused && !video.seeking && __at.length > 3"); seen, held = film()
        ok(3.95 < seen[0] < 4.2 and -.1 < max(seen) - end < held * v + 1 / 30, f"at {v:g}x a clip's preview goes from {seen[0]:.2f} to {max(seen):.2f} (it is from 4.00 to {end:.2f})")
    asked = []; pg.route("**/api/clips", lambda r: (asked.append(r.request.post_data_json), r.fulfill(json={"error": "not now"}, status=400)) if r.request.method == "POST" else r.continue_())
    for v in (1, 2): put(pg, v); pg.click("#cpCreate"); until(pg, "!$('#cpCreate').disabled")
    ok(len(asked) == 2 and asked[0] == asked[1], f"the clip that is made is the same at any speed: {asked[:1]}"); pg.click("#cpClose")

    # ---------- the timeline: zoomed in it follows, the highlighted event is the one there, a drag and a click go where they go
    put(pg, 2); pg.evaluate("S.v0 = 1; S.v1 = 2.2; renderTimeline(); video.currentTime = 1.2 + offset(); window.__out = 0; (function look() { const g = currentG(), h = $('#playhead').getBoundingClientRect(), t = $('#lanes').getBoundingClientRect(); if (!video.paused && !video.seeking && (h.left < t.left - 2 || h.right > t.right + 2)) __out++; if (!window.__stop) requestAnimationFrame(look); })(); video.play()")
    until(pg, "v2g(video.currentTime) > 5.4"); n, act = V("[__out, S.shown[S.activeIdx]?.t]"); pg.evaluate("video.pause(); __stop = true"); ok(n == 0 and V("S.v0 > 3") and act == 5, f"zoomed in at 2x the timeline goes along and the playhead is always in view ({n} pictures without); the highlighted event is the one at {act}"); V("fitView(); renderTimeline()"); settle(pg)
    box = pg.locator("#lanes").bounding_box(); at = lambda g: box["x"] + V("g => pct(g) / 100", g) * box["width"]
    pg.mouse.move(at(3), box["y"] + 55); pg.mouse.down(); pg.mouse.move(at(9.5), box["y"] + 55, steps=9); pg.mouse.up(); settle(pg); ok(abs(V("v2g(video.currentTime)") - 9.5) < .06 and is_(look(pg), 2), f"dragged on the timeline: there ({V('v2g(video.currentTime)'):.2f}), and still at 2x")
    pg.evaluate("S.cfg.seekLead = 1"); pg.evaluate("__at.length = 0"); pg.click("#mlist2 .mrow:has-text('death at 5') .lb"); until(pg, "__at.length > 1"); g = V("__at[0]"); pg.evaluate("video.pause()"); ok(3.9 < g < 4.3 and is_(look(pg), 2), f"an event clicked: from 1 s before it, at 2x ({g:.2f})")

    # ---------- the sound: there at every speed, without holes, and as high as at 1x. (The test library's videos are silent: a tone of 440 Hz instead)
    tone = WORK / f"tone-{pg.evaluate('location.port')}.mp4"; subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30", "-f", "lavfi", "-i", "sine=f=440:r=48000", "-t", "14", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-pix_fmt", "yuv420p", str(tone)], check=True)
    pg.route("**/tone.mp4", lambda r: r.fulfill(body=tone.read_bytes(), content_type="video/mp4"))
    pg.evaluate("""async () => { video.src = URL.createObjectURL(await (await fetch('/tone.mp4')).blob()); video.muted = false; video.volume = 1; video.loop = true; window.ac = new AudioContext(); window.an = ac.createAnalyser(); an.fftSize = 16384; an.smoothingTimeConstant = 0; ac.createMediaElementSource(video).connect(an); await ac.resume(); await video.play(); }""")
    HEAR = """async v => { setSpeed(v); await new Promise(r => setTimeout(r, 700)); const t = new Float32Array(an.fftSize), f = new Float32Array(an.frequencyBinCount); an.getFloatTimeDomainData(t); an.getFloatFrequencyData(f); let m = 0; f.forEach((x, i) => { if (x > f[m]) m = i; });
      const loud = [...Array(16).keys()].map(k => Math.sqrt(t.slice(k * 1024, k * 1024 + 1024).reduce((s, x) => s + x * x, 0) / 1024)); return [Math.min(...loud), Math.max(...loud), m * ac.sampleRate / an.fftSize, video.playbackRate]; }"""
    until(pg, "video.currentTime > .5"); heard = {v: pg.evaluate(HEAR, v) for v in (1, .25, .5, 2)}; tone.unlink(missing_ok=True); full = heard[1][1]
    ok(all(lo > full * .7 and hi < full * 1.4 and abs(hz - 440) < 6 and r == v for v, (lo, hi, hz, r) in heard.items()), f"the sound is there at every speed, without a hole, as loud and as high: { {v: [round(x, 3) for x in h[:3]] for v, h in heard.items()} }")
    pg.close()


with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge", args=["--autoplay-policy=no-user-gesture-required"])      # what Voidrec's own window is made of
    if "slider" in WHICH: slider(b)
    if "plays" in WHICH: plays(b)
    b.close()
ok(not errs, f"no script errors: {errs}")
print(sum(res), "passed", res.count(False), "failed")
sys.exit(1 if False in res else 0)
