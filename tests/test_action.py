""""Only the action": which parts of a game are played (the numbers), the gold on the timeline, and above all what a playing video
does: over the end of a part to the next one, never twice, and never against what the user just did by hand.

The test video is 21 s long, so here a part is only a second or so (ACTION's numbers are made smaller), around events of our own.
Parts, so that run_all can run them side by side:
    py test_action.py looks      # the numbers, the button, the gold, the filters, another game
    py test_action.py plays      # what a playing video does"""
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SHOTS, BASE
from playwright.sync_api import sync_playwright
from web import settle, until, watch

res, errs = [], []
WHICH = sys.argv[1:] or ["looks", "plays"]
def ok(c, m): res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)

GOLD, WHITE = "rgb(200, 170, 110)", "rgb(255, 255, 255)"
MARKS = [("kill", 2.0), ("assist", 3.5), ("death", 5.0), ("kill", 8.0, 8.6, 2), ("assist", 10.5), ("kill_other", 11.0), ("death", 13.0)]
PARTS = [[1.4, 2.4], [4.4, 5.4], [7.4, 9.0], [12.4, 13.4]]          # with 0.6 s before and 0.4 s after; at least 2 s between them
LATE = 0.7       # so far over the end of a part still counts as "at its end": on a busy PC the page looks less often than at every picture
SMALL = """([marks]) => { Object.assign(ACTION, {before: 0.6, after: 0.4, gap: 0.3, full: 0}); video.muted = true;
  S.cur.markers = marks.map(([type, t, tEnd, tier]) => ({type, t, ...(tier ? {tEnd, tier} : {}), label: `${type} at ${t}`, data: {}})); applyFilters(); }"""
# every picture of the playing video that was really shown (its game second), and how often it jumped
FILM = """(() => { window.__at = []; window.__jumps = 0; video.addEventListener('seeking', () => window.__jumps++);
  (function next() { video.requestVideoFrameCallback((_, picture) => { if (!video.paused) __at.push(v2g(picture.mediaTime)); next(); }); })(); })()"""
LOOK = """(() => { const c = s => getComputedStyle($(s)), seen = [...document.querySelectorAll('#tlparts i')].filter(e => getComputedStyle(e).visibility === 'visible').length;
  return {on: $('#btnAction').getAttribute('aria-pressed') === 'true', off: $('#btnAction').disabled, frame: c('#btnAction').borderTopColor, text: $('#btnAction').textContent, tip: $('#btnAction').title,
    gold: seen, strip: [...document.querySelectorAll('#ovparts i')].filter(e => getComputedStyle(e).visibility === 'visible').length, head: c('#playhead').backgroundColor, head2: c('#ovplay').backgroundColor,
    dim: S.hits.filter((h, k) => +getComputedStyle($(`#lanes [data-k='${k}']`)).opacity < .5).map(h => h.m.t), dim2: S.shown.filter((m, i) => +getComputedStyle($('#ovlayer').children[i]).opacity < .5).map(m => m.t)}; })()"""

def opened(b):
    pg = watch(b.new_page(viewport={"width": 1500, "height": 1000})); pg.on("pageerror", lambda e: errs.append(str(e)))
    load(pg); return pg
def load(pg): pg.goto(BASE + "/"); pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length > 5 && document.getElementById('video').readyState >= 1"); settle(pg)
def look(pg): return pg.evaluate(LOOK)
def at(pg): return pg.evaluate("v2g(video.currentTime)")
def away(pg): pg.mouse.move(700, 300)
def film(pg): return pg.evaluate("[__at.splice(0), __jumps]")
def clean(pg): pg.evaluate("__at.length = 0; __jumps = 0")
def is_(c, want): return all(c[k] == v for k, v in want.items())
CALM = {"gold": 0, "strip": 0, "dim": [], "dim2": [], "head": WHITE, "head2": WHITE, "on": False}
SHOWN = {**CALM, "gold": 4, "strip": 4, "dim": [3.5, 10.5, 11.0], "dim2": [3.5, 10.5, 11.0]}


def looks(b):
    pg = opened(b)
    # ---------- the numbers: what is played, from the markers and the length of the video
    parts = lambda marks, span=(0, 1000): pg.evaluate("([ms, span]) => actionParts(ms.map(([type, t, tEnd]) => ({type, t, tEnd})), span).map(p => [p.a, p.b])", [marks, list(span)])
    K = lambda *t: [["kill", x] for x in t]
    ok(parts(K(100)) == [[92, 105]] and parts([["death", 100]]) == [[92, 105]], f"a kill or a death: 8 s before it to 5 s after it {parts(K(100))}")
    ok(parts([["kill", 100, 112]]) == [[92, 117]] and parts([["kill", 100, 112], ["death", 104]]) == [[92, 117]], "a multikill: from its first kill to its last, whatever happens during it")
    ok(parts([["assist", 100], ["kill_other", 200], ["kill_other", 300, 310]]) == [], "assists and others' events do not count")
    ok(parts(K(100, 117.9)) == [[92, 122.9]] and parts(K(100, 118)) == [[92, 105], [110, 123]], "two parts with less than 5 s between them are one; 5 s are skipped")
    ok(parts(K(3, 90, 95, 200), (0, 98)) == [[0, 8], [82, 98]] and parts(K(20), (30, 98)) == [] and parts([["kill", 25, 33]], (30, 98)) == [[30, 38]],
       "never outside the video, and nothing for what is not in it")
    ok(parts(K(300, 100, 200)) == parts(K(100, 200, 300)), "in order, whatever the order of the markers")
    ok(pg.evaluate("ACTION") == {"types": ["kill", "death"], "before": 8, "after": 5, "gap": 5, "full": 2}, "8 s before, 5 s after, joined under 5 s, a complete picture every 2 s")
    full = lambda a, off, start=0: pg.evaluate("([a, off, from]) => startFull([{a, b: a + 13}], from, off).map(p => [p.a, p.b])[0]", [a, off, start])
    ok(full(92, 0) == [92, 105] and full(92.9, 0) == [92, 105.9] and full(93.1, 0) == [94, 106.1] and abs(full(92, 31.3)[0] - 92.7) < 1e-6,
       "a part starts at the complete picture of the video that is nearest, and ends where it did")
    ok(full(0, 31.3) == [0, 13] and abs(full(0.5, 31.3)[0] - 0.7) < 1e-6 and full(0.2, 32) == [0, 13.2], "... never before the game's start")
    c = look(pg); ok(c["text"] == "Only the action · 0:17" and not c["on"] and not c["off"], f"the button says how long that is: {c['text']!r} (this game is one part, 0 to 16.5 s)")
    ok("(A)" in c["tip"] and "kills and deaths" in c["tip"], f"... and its tooltip what it does, and its key: {c['tip']!r}")

    # ---------- pointed at, or reached with Tab: the timeline shows what would be played
    pg.evaluate(SMALL, [MARKS]); pg.evaluate(FILM); pg.click("#tgOthers"); away(pg); settle(pg); c = look(pg)
    ok(pg.evaluate("action.parts.map(p => [p.a, p.b].map(x => Math.round(x * 100) / 100))") == PARTS and c["text"] == "Only the action · 0:05", f"four parts, {c['text']!r}")
    ok(is_(c, CALM), f"off and not pointed at: nothing on the timeline is different ({c})")
    pg.hover("#btnAction"); c = look(pg); ok(is_(c, SHOWN), f"the mouse on it: its parts are gold on both strips, the marks outside them dim, the playhead stays white ({c})")
    pg.screenshot(path=str(SHOTS / "action_hover.png"))
    away(pg); ok(is_(look(pg), CALM), "... and gone when the mouse leaves")
    pg.focus("#vol"); pg.keyboard.press("Tab"); ok(pg.evaluate("document.activeElement.id") == "btnAction" and is_(look(pg), SHOWN), "the same when Tab gets to it")
    pg.evaluate("document.activeElement.blur()"); ok(pg.evaluate("video.paused") and is_(look(pg), CALM), "... and nothing plays yet")

    pg.click("#btnAction"); away(pg)
    box = pg.locator("#lanes").bounding_box(); X = lambda g: box["x"] + pg.evaluate("g => pct(g) / 100", g) * box["width"]

    # ---------- the filters: the parts belong to marks one can see
    pg.click("#chips .tog[data-t=death]"); c = look(pg); ok(c["gold"] == 2 and c["text"].endswith("0:03") and "your kills," in c["tip"] and c["on"], f"Deaths off: only the kills' parts are left ({c['gold']}, {c['text']!r}, {c['tip']!r})")
    pg.click("#chips .tog[data-t=kill]"); c = look(pg)
    ok(c["off"] and not c["on"] and c["gold"] == 0 and c["dim"] == [] and c["head"] == WHITE and c["text"] == "Only the action" and "switched off" in c["tip"], f"Kills off as well: greyed out, no gold, and the tooltip says why ({c['tip']!r})")
    pg.hover("#btnAction", force=True); ok(look(pg)["gold"] == 0 and look(pg)["dim"] == [], "... and nothing happens when it is pointed at"); away(pg)
    pg.keyboard.press("a"); ok("switched off" in pg.inner_text("#toast"), f"... and the A key says it, too: {pg.inner_text('#toast')!r}")
    pg.evaluate("video.currentTime = 2.2 + offset(); video.play()"); until(pg, "v2g(video.currentTime) > 2.9 && !video.seeking"); ok(at(pg) < 4, f"... and the video plays everything ({at(pg):.2f})"); pg.evaluate("video.pause()")
    pg.click("#chips .tog[data-t=kill]"); pg.click("#chips .tog[data-t=death]"); c = look(pg); ok(c["on"] and c["gold"] == 4 and c["head"] == GOLD, "both on again: it is still switched on")

    # ---------- the gold follows zooming, panning and the window's size
    where = """(() => { const L = $('#lanes').getBoundingClientRect(), O = $('#ovlayer').getBoundingClientRect(), [d0, d1] = domain(), near = (e, box, a, b, from, to) => { const r = e.getBoundingClientRect(), x = g => box.left + clamp((g - from) / (to - from), 0, 1) * box.width; return Math.max(Math.abs(r.left - x(a)), Math.abs(r.right - x(b))); };
      const vis = action.parts.filter(p => p.b > S.v0 && p.a < S.v1), i = [...$('#tlparts').children], j = [...$('#ovparts').children];
      return [i.length === vis.length && j.length === action.parts.length, Math.max(0, ...i.map((e, k) => near(e, L, vis[k].a, vis[k].b, S.v0, S.v1)), ...j.map((e, k) => near(e, O, action.parts[k].a, action.parts[k].b, d0, d1))), i.length, $('#tlparts').getBoundingClientRect().top - L.top, $('#tlparts').getBoundingClientRect().height - L.height]; })()"""
    looks = []
    pg.mouse.move(X(5), box["y"] + 30); [pg.mouse.wheel(0, -300) for _ in range(3)]; settle(pg); looks.append(pg.evaluate(where))
    pg.keyboard.down("Shift"); pg.mouse.wheel(0, 200); pg.keyboard.up("Shift"); settle(pg); looks.append(pg.evaluate(where))
    pg.set_viewport_size({"width": 1100, "height": 900}); settle(pg); looks.append(pg.evaluate(where)); pg.click("#zfit"); settle(pg); looks.append(pg.evaluate(where))
    pg.set_viewport_size({"width": 1500, "height": 1000}); settle(pg)
    ok(all(x[0] and x[1] < 1.1 and x[3] == x[4] == 0 for x in looks) and looks[0][2] < 4 and looks[3][2] == 4, f"zoomed, moved, another window size, Fit: the gold is where the parts are (all there, pixels off, how many in view): {looks}")
    # zoomed in: the timeline follows the jumps
    pg.evaluate("S.v0 = 1; S.v1 = 4; renderTimeline(); video.currentTime = 1.9 + offset(); video.play()"); until(pg, "v2g(video.currentTime) > 4.5 && !video.seeking && video.currentTime > 0"); settle(pg, 2)
    ok(pg.evaluate("[S.v0 < 4.6 && S.v1 > 5, $('#playhead').style.display]") == [True, ""], "zoomed in, the timeline goes along with a jump"); pg.evaluate("video.pause()"); pg.click("#zfit"); away(pg)

    # ---------- another game: still on, but nothing plays by itself; Play then goes to its first part. In a window opened anew it is off
    pg.route(re.compile(r"/api/games/[^/]*_Zed$"), lambda r: (lambda a: r.fulfill(response=a, json={**a.json(), "markers": [{"type": "death", "t": 6.0, "label": "x", "data": {}}]}))(r.fetch()))
    pg.evaluate("window.__at.length = 0"); pg.click("#glist .item[data-id$=_Zed] .champ"); until(pg, "S.cur.id.endsWith('_Zed') && video.readyState >= 2 && !video.seeking"); settle(pg); c = look(pg)
    ok(c["on"] and c["gold"] == 1 and c["head"] == GOLD and pg.evaluate("video.paused && !__at.length") and abs(at(pg)) < 0.1, f"another game: still on, with its own part ({c['text']!r}), and it waits at its start ({at(pg):.2f})")
    clean(pg); pg.click("#btnPlay"); until(pg, "__at.length > 1"); seen, jumps = film(pg); ok(5.35 < seen[0] < 6.4 and jumps == 1, f"... and Play goes to its first part ({seen[0]:.2f})")
    pg.evaluate("video.pause()"); pg.evaluate("S.cur.markers = [{type: 'assist', t: 3, label: 'x', data: {}}]; applyFilters()"); c = look(pg); ok(c["off"] and "no kills or deaths in this video" in c["tip"], f"a game without kills and deaths: greyed out ({c['tip']!r})")
    pg.evaluate("unloadVideo(); S.cur.video = null; syncControls()"); c = look(pg); ok(c["off"] and "no video" in c["tip"], f"without a video, too ({c['tip']!r})")
    load(pg); c = look(pg); ok(not c["on"] and not c["off"] and c["gold"] == 0, "the window opened anew: it is off")

    # ---------- the shortcuts list names its key
    pg.keyboard.press("?"); pg.wait_for_selector("#dlgKeys[open]"); ok(pg.evaluate("[...document.querySelectorAll('#dlgKeys dt')].some(d => d.textContent === 'A' && d.nextElementSibling.textContent.includes('Only the action'))"), "the A key is in the shortcuts list")
    pg.close()


def plays(b):
    pg = opened(b); pg.evaluate(SMALL, [MARKS]); pg.evaluate(FILM); pg.click("#tgOthers"); away(pg); settle(pg)
    # ---------- switched on, from the quiet start of the game: part after part, to the end of the last one
    inside = lambda seen: [x for x in seen if not any(a - 0.05 <= x <= z + LATE for a, z in PARTS)]
    stopped = lambda: until(pg, "video.paused && !video.seeking")
    still = lambda: (settle(pg, 3), pg.evaluate("[video.paused && !video.seeking, video.currentTime, __jumps, __at.length]"))[1]
    clean(pg); was = still(); pg.click("#btnAction"); away(pg); now = still(); c = look(pg)
    ok(is_(c, {**SHOWN, "on": True, "head": GOLD, "head2": GOLD, "frame": GOLD}), f"a click switches it on: gold frame, parts and playhead ({c})")
    ok(was[0] and now == was, f"... and a paused video stays paused, where it is ({was}, {now})")
    pg.click("#btnAction"); away(pg); ok(still() == was and is_(look(pg), CALM), "switched off again: as if nothing had happened")
    pg.click("#btnAction"); away(pg); pg.keyboard.press(" "); until(pg, "__at.length > 3")          # (Space right after the click is Play, not the button again)
    pg.screenshot(path=str(SHOTS / "action_on.png"))
    stopped(); seen, jumps = film(pg); end = at(pg)
    ok(len(seen) > 40 and not inside(seen), f"Space then plays, and only the parts: {len(seen)} pictures from {min(seen):.2f} to {max(seen):.2f}, outside: {[round(x, 2) for x in inside(seen)][:5]}")
    ok(all(any(a <= x <= a + 0.5 for x in seen) and any(z - 0.5 <= x for x in seen if a <= x <= z + LATE) for a, z in PARTS), "... each from its start to its end")
    ok(jumps == 4, f"... with one jump to each of the four parts ({jumps})")
    ok(13.4 <= end < 13.4 + LATE, f"... and stops at the end of the last one ({end:.2f}, not {pg.evaluate('domain()[1]'):.2f})")
    clean(pg); pg.keyboard.press(" "); until(pg, "__at.length > 2"); pg.keyboard.press(" "); seen, jumps = film(pg)
    ok(1.35 < seen[0] < 2.4 and jumps == 1 and not inside(seen), f"Space there starts at the first part again ({seen[0]:.2f})")

    # ---------- a jump goes to a complete picture, and that place was read ahead of time by the hidden player
    pg.evaluate("ACTION.full = 2; applyFilters(); video.currentTime = action.parts[0].a + 0.3 + offset(); video.play()")
    near = pg.evaluate("action.parts.map(p => Math.abs((p.a + offset()) / 2 - Math.round((p.a + offset()) / 2)))")
    ok(len(near) > 1 and max(near) < 1e-6, f"every part starts at a complete picture ({near})")
    ready = until(pg, "partAt(currentG()) === action.parts[0] && !ahead.seeking && ahead.readyState >= 2 && Math.abs(ahead.currentTime - action.parts[1].a - offset()) < 0.05")
    ok(ready and pg.evaluate("ahead.paused && ahead.muted && !ahead.isConnected"), "while a part plays, the hidden player waits at the start of the next one, silent")
    until(pg, "partAt(currentG()) === action.parts[1] && !video.seeking"); ok(until(pg, "!ahead.seeking && Math.abs(ahead.currentTime - (action.parts[2] || action.parts[0]).a - offset()) < 0.05"), "... and after the jump at the one after that")
    pg.evaluate("video.pause()"); pg.keyboard.press("a"); gone = until(pg, "!ahead.hasAttribute('src')"); pg.keyboard.press("a"); back = until(pg, "ahead.hasAttribute('src') && ahead.readyState >= 1")
    ok(gone and back and pg.evaluate("(() => { const s = video.src; unloadVideo(); const r = !ahead.hasAttribute('src'); video.src = s; return r; })()"), "switched off, or the video let go of (to delete or move it): it lets go of the file as well")
    until(pg, "video.readyState >= 1"); pg.evaluate("ACTION.full = 0; applyFilters()"); settle(pg)

    # ---------- what the user does by hand wins
    box = pg.locator("#lanes").bounding_box(); X = lambda g: box["x"] + pg.evaluate("g => pct(g) / 100", g) * box["width"]
    def plays_on(what, start, go, first_end, playing=True):
        """`go` puts the video outside the parts: does it play on from there, uncut, to the end of the next part, and then jump?"""
        pg.evaluate("p => { video.currentTime = 1.6 + offset(); return p ? video.play() : video.pause(); }", playing)
        until(pg, "!video.seeking && (video.paused || action.free === false)"); clean(pg); go(); until(pg, "!video.seeking && !video.paused")
        until(pg, "e => __at.some(x => x > e + 1.7) || video.paused", first_end); pg.evaluate("video.pause()"); settle(pg); seen, jumps = film(pg)
        seen = seen[next((i for i, x in enumerate(seen) if abs(x - start) < 0.6), 0):]          # (not what it played before it was moved)
        mine = [x for x in seen if x <= first_end + LATE]; holes = [round(y - x, 2) for x, y in zip(mine, mine[1:]) if y - x > 1]
        ok(abs(mine[0] - start) < 0.6 and not holes and not any(first_end + LATE < x < first_end + 1.6 for x in seen), f"{what}: it plays on from there ({mine[0]:.2f}), uncut to the end of the next part ({mine[-1]:.2f}), and then goes on jumping ({[round(x, 2) for x in seen if x > first_end + LATE][:2]}; {holes})")
    pg.evaluate("video.playbackRate = 2")
    plays_on("a click on a quiet spot of the timeline", 6.4, lambda: pg.mouse.click(X(6.4), box["y"] + 55), 9.0)
    def drag(): pg.mouse.move(X(3.0), box["y"] + 55); pg.mouse.down(); pg.mouse.move(X(9.6), box["y"] + 55, steps=8); pg.mouse.up()
    plays_on("dragged to one", 9.6, drag, 13.4)
    pg.evaluate("S.cfg.seekLead = 0.4")
    plays_on("an assist clicked in the list", 10.1, lambda: pg.click("#mlist2 .mrow:has-text('assist at 10.5') .lb"), 13.4)
    plays_on("N", 3.1, lambda: pg.keyboard.press("n"), 5.4)
    plays_on("the arrow key", 6.6, lambda: pg.keyboard.press("ArrowRight"), 9.0)
    def steps(): pg.mouse.click(X(6.0), box["y"] + 55); settle(pg); [pg.keyboard.press(".") for _ in range(3)]; settle(pg); pg.keyboard.press(" ")
    plays_on("paused, moved to a quiet spot, a few single frames, then Space", 6.1, steps, 9.0, playing=False)
    away(pg)

    # paused in a quiet part that was chosen: switched off and on there, it waits there, and Play goes to the next part
    pg.mouse.click(X(6.0), box["y"] + 55); settle(pg); pg.evaluate("video.pause()"); was = at(pg); clean(pg)
    pg.keyboard.press("a"); off = look(pg)["on"]; pg.keyboard.press("a"); now = still(); there = at(pg); pg.keyboard.press(" "); until(pg, "!video.paused && !video.seeking && __at.length > 1"); seen, jumps = film(pg); pg.evaluate("video.pause()"); away(pg)
    ok(not off and 5.9 < was < 7 and now[0] and there == was and 7.3 < seen[0] < 9 and jumps == 1, f"the A key switches it off and on; switched on while paused at a quiet spot ({was:.2f}) it stays there ({there:.2f}), and Play goes to the next part ({seen[0]:.2f})")
    # ... paused inside a part: Play goes on from right there
    pg.keyboard.press("a"); pg.evaluate("video.currentTime = 8.2 + offset()"); settle(pg); clean(pg); pg.keyboard.press("a"); pg.click("#btnPlay"); until(pg, "__at.length > 1"); seen, jumps = film(pg); pg.evaluate("video.pause()"); away(pg)
    ok(8.1 < seen[0] < 8.9 and jumps == 0, f"switched on while paused inside a part: Play goes on from right there ({seen[0]:.2f}, {jumps} jumps)")
    # ... while it plays: to the next part at once, and it plays on; switched off, it plays on as well
    pg.keyboard.press("a"); pg.evaluate("video.currentTime = 9.6 + offset(); video.play()"); until(pg, "!video.seeking && !video.paused"); clean(pg); pg.keyboard.press("a"); until(pg, "__jumps === 1 && !video.seeking && currentG() > 12.3"); on = pg.evaluate("[video.paused, currentG()]")
    pg.keyboard.press("a"); off = pg.evaluate("[video.paused, action.on]"); pg.evaluate("video.pause()"); pg.keyboard.press("a")
    ok(not on[0] and 12.3 < on[1] < 13.4 + LATE and off == [False, False], f"switched on while it plays at a quiet spot: to the next part at once ({on[1]:.2f}), and it plays on, also when switched off")
    # switched on after the last part: from the first one
    pg.keyboard.press("a"); pg.evaluate("video.currentTime = 15 + offset()"); settle(pg); clean(pg); pg.keyboard.press("a"); pg.keyboard.press(" "); until(pg, "!video.paused && !video.seeking && __at.length > 1"); seen, _ = film(pg); pg.evaluate("video.pause()")
    ok(1.35 < seen[0] < 2.4, f"switched on after the last part: Play starts at the first one ({seen[0]:.2f})")
    # played to the very end of the video by hand: Play starts at the first part, not in the loading screen
    pg.evaluate("video.currentTime = video.duration - 0.3; video.play()"); until(pg, "video.ended"); clean(pg); pg.keyboard.press(" "); until(pg, "__at.length > 1"); seen, jumps = film(pg); pg.evaluate("video.pause()")
    ok(1.35 < seen[0] < 2.4 and not inside(seen), f"the video was played to its very end: Play starts at the first part ({seen[0]:.2f})")

    # ---------- the preview of a clip is never cut up, and is over when the user goes elsewhere
    pg.evaluate("setClip(4.6, 7.0)"); settle(pg); clean(pg); pg.click("#cpPreview"); until(pg, "video.paused && !video.seeking && __at.length > 5"); seen, jumps = film(pg)
    ok(jumps == 1 and 6.9 < max(seen) < 7.0 + LATE and max(y - x for x, y in zip(seen, seen[1:])) < 1, f"the preview of a clip from 4.6 to 7.0, over the end of a part: whole ({seen[0]:.2f} to {max(seen):.2f}, {jumps} jump)")
    pg.click("#cpPreview"); until(pg, "!video.paused && !video.seeking"); pg.click("#mlist2 .mrow:has-text('assist at 10.5') .lb"); until(pg, "v2g(video.currentTime) > 10.6 && !video.seeking || video.paused && !video.seeking && v2g(video.currentTime) > 9")
    ok(not pg.evaluate("video.paused") and pg.evaluate("previewEnd") is None, f"an event after the clip clicked during its preview: it plays, and does not stop there at once ({at(pg):.2f})")
    pg.evaluate("video.pause()"); pg.click("#cpClose"); away(pg)

    # another game, whose video has not loaded yet (a sleeping disk): an event clicked meanwhile is where it starts, not the next part
    held = []; pg.route("**/api/games/*/video", lambda r: held.append(r)); pg.route(re.compile(r"/api/games/[^/]*_Ahri$"), lambda r: (lambda a: r.fulfill(response=a, json={**a.json(), "markers": [{"type": t, "t": g, "label": t, "data": {}} for t, g in (("assist", 4.0), ("death", 12.0))]}))(r.fetch()))
    pg.click("#glist .item[data-id$=_Ahri] .champ"); until(pg, "S.cur.id.endsWith('_Ahri')"); pg.click("#mlist2 .mrow:has-text('assist') .lb"); clean(pg); early = pg.evaluate("video.readyState")
    pg.unroute("**/api/games/*/video"); [r.continue_() for r in held]; until(pg, "__at.length > 5"); pg.evaluate("video.pause()"); seen, jumps = film(pg)
    ok(early == 0 and 3.5 < seen[0] < 5 and jumps == 1, f"an event clicked before the video has loaded: it starts there ({seen[0]:.2f}), not at the next part"); pg.evaluate(SMALL, [MARKS]); away(pg)

    # ---------- a jump that takes long (a 5 GB file on a hard disk; here: a slow connection): one jump, however long it takes, and on it goes
    net = pg.context.new_cdp_session(pg); net.send("Network.enable")
    net.send("Network.emulateNetworkConditions", {"offline": False, "latency": 400, "downloadThroughput": 120000, "uploadThroughput": -1})
    pg.evaluate("""() => { let from = 0; window.__long = window.__jumps = 0; video.addEventListener('seeking', () => from = performance.now()); video.addEventListener('seeked', () => __long = Math.max(__long, performance.now() - from));
      video.src = video.src + '?slow'; video.currentTime = 1.5 + offset(); video.play(); }""")
    until(pg, "__jumps === 1 && action.free === false && !video.seeking && video.readyState >= 3"); pg.evaluate("Object.assign(window, {__jumps: 0, __long: 0})"); until(pg, "v2g(video.currentTime) > 7.6 && !video.seeking"); n, took = pg.evaluate("[__jumps, __long]"); pg.evaluate("video.pause()")
    ok(n == 2 and took > 300, f"the jumps take up to {took:.0f} ms: each is still made once ({n} for two parts)")
    net.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})

    pg.close()


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    if "looks" in WHICH: looks(b)
    if "plays" in WHICH: plays(b)
    b.close()
ok(not errs, f"no script errors: {errs}")
print(sum(res), "passed", res.count(False), "failed")
sys.exit(1 if False in res else 0)
