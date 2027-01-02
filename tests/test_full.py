"""Full screen: the button, F and a double click; the bar over the bottom of the picture (the events on a strip, the page's own player row); when it
goes away and comes back; what happens there while something else happens; and that the window is as it was afterwards.
(Edge without a window keeps its size in full screen: the screen's size is given to it by hand. Checked by hand on 2026-12-31 with Voidrec's real
window, 1284x821 <-> 2560x1440: on the way back the size came in the same frame as the end of the full screen, or one frame later, and nothing
in the page moved; Esc never reaches the page there.)

Parts, so that run_all can run them side by side:
    py test_full.py bar        # the button, the bar and its strip, when the bar shows
    py test_full.py page       # clips, messages, a double click, other games, and the page behind it"""
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SHOTS, BASE
from playwright.sync_api import sync_playwright
from web import settle, until, watch

res, errs = [], []
PARTS = sys.argv[1:] or ["bar", "page"]


def ok(c, m):
    res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)


# where everything in the window is, and how far its lists are scrolled
PLACES = """(() => ({...Object.fromEntries(['#side','#gameHead','#stage','#transport','#btnKeys','#filters','#tlwrap','#evcol','#ovwin'].map(s => { const r = document.querySelector(s).getBoundingClientRect(); return [s, [r.left, r.top, r.width, r.height].map(x => Math.round(x * 10) / 10).join(' ')]; })),
  events: $('#mlist2').scrollTop, history: $('#glist').scrollTop, view: [S.v0, S.v1].map(x => x.toFixed(3)).join('-')}))()"""
# every frame that is drawn from now on
FILM = """(() => { const film = window.__film = [], ch = new MessageChannel(); let last = '';
  ch.port1.onmessage = () => { const now = {full: !!document.fullscreenElement, marks: $('#stripEvents').childElementCount, time: $('#fsTime').textContent, places: """ + PLACES + """}, t = JSON.stringify(now); if (t !== last) film.push(now); last = t; requestAnimationFrame(next); };
  const next = () => ch.port2.postMessage(0); requestAnimationFrame(next); })()"""
SEEN = "getComputedStyle(fsbar).visibility === 'visible' && getComputedStyle(fsbar).opacity === '1'"
GONE = "getComputedStyle(fsbar).visibility === 'hidden'"


def opened(b, width=1400, height=900, setup=None):
    pg = watch(b.new_page(viewport={"width": width, "height": height})); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    if setup: setup(pg)
    pg.goto(BASE + "/"); pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length > 5 && video.readyState >= 1"); settle(pg)
    pg.evaluate("video.muted = true"); return pg


def tools(pg):
    into = lambda how=lambda: pg.keyboard.press("f"): (how(), until(pg, "inFull()"), settle(pg))
    out = lambda how=lambda: pg.keyboard.press("f"): (how(), until(pg, "!inFull() && !fsHeld"), settle(pg))
    return pg.evaluate, into, out


def bar(b):
    pg = opened(b); V, into, out = tools(pg)
    icon = lambda: V("[[...$('#btnFull').querySelectorAll('svg')].filter(s => getComputedStyle(s).display !== 'none').map(s => s.querySelector('use').getAttribute('href')).join(), $('#btnFull').title]")

    # ---------- the button, and what is there in full screen
    r = V("(() => { const a = $('#btnFull').getBoundingClientRect(), b = $('#btnKeys').getBoundingClientRect(); return [a.width, a.height, b.left - a.right, a.top - b.top]; })()")
    ok(r == [24, 24, 8, 0] and icon() == ["#i-full", "Full screen (F)"], f"a full-screen button as big as its neighbours, just left of the keyboard button: {r} {icon()}")
    ok(not V("$('#strip').offsetHeight || $('#fsTime').offsetWidth"), "nothing of the bar is in the window")
    pg.click("#tgOthers"); pg.evaluate("video.currentTime = 10.5 + offset()"); settle(pg)
    into(lambda: pg.click("#btnFull"))
    ok(V("inFull()") and icon() == ["#i-unfull", "Leave full screen (F)"], f"a click on it: full screen, and the same button leads out again: {icon()}")
    pg.set_viewport_size({"width": 1920, "height": 1080}); settle(pg)
    at = V("""(() => { const r = s => document.querySelector(s).getBoundingClientRect(), v = r('#video'), t = r('#transport'), s = r('#stripIn'), b = r('#btnPlay'), k = r('#btnKeys'), z = r('#fsTime');
        return {video: [v.left, v.top, v.width, v.height], row: innerHeight - t.bottom, strip: [s.left, innerWidth - s.right, s.height], above: t.top - s.bottom, ends: [b.left, innerWidth - k.right], time: z.left > r('#vol').right && z.right < r('#btnFull').left,
          rows: document.querySelectorAll('#transport').length, text: $('#fsTime').textContent}; })()""")
    ok(at["video"] == [0, 0, 1920, 1080] and at["row"] == 14 and at["strip"] == [20, 20, 16] and 0 < at["above"] < 14 and at["ends"] == [20, 20], f"the picture fills the screen, and at its bottom are the strip, across it, and the player's controls: {at}")
    ok(at["time"] and at["text"] == "0:10 / 0:16" and at["rows"] == 1, f"... with the time after the volume; the controls are the page's only ones: {at['text']}")
    looks = V("""(() => { const at = s => [...document.querySelectorAll(s + ' i')].map(i => i.style.cssText); return [at('#stripEvents'), at('#ovlayer'), S.shown.length]; })()""")
    ok(looks[0] == looks[1] and len(looks[0]) == looks[2] == 11, f"the strip has the events that the Show filters show ({looks[2]}), in the places and colours of the strip under the timeline")
    # (every mark is looked at, its own colour too: a clip is put on the strip for it)
    see = V("""(() => { clipsCache.push({id: 'x', name: 'x', gameId: S.cur.id, videoStart: offset() + 9, videoEnd: offset() + 10}); clipsChanged();
        const look = s => [...document.querySelectorAll(s)].map(e => { const c = getComputedStyle(e); return [c.opacity, c.backgroundColor]; }), out = {ground: getComputedStyle(stripIn).backgroundColor,
          boxes: look('#strip, #stripIn, #stripEvents, #stripClips').map(x => x[0]), events: look('#stripEvents i'), clips: look('#stripClips i'), playhead: look('#stripPlay')}; clipsCache.pop(); clipsChanged(); return out; })()""")
    solid = lambda marks: all(o == "1" and re.fullmatch(r"rgb\(\d+, \d+, \d+\)", c) for o, c in marks)
    ok(see["ground"] == "rgba(18, 18, 20, 0.56)" and see["boxes"] == ["1"] * 4 and (len(see["events"]), len(see["clips"]), len(see["playhead"])) == (11, 1, 1) and solid(see["events"] + see["clips"] + see["playhead"]),
       f"the strip's ground lets the game through; every event, the clip marks and the playhead are solid: {see}")
    ph = V("(() => { const p = $('#stripPlay').getBoundingClientRect(), s = stripIn.getBoundingClientRect(), [a, b] = domain(); return (p.left + p.width / 2 - s.left) / s.width - (currentG() - a) / (b - a); })()")
    ok(abs(ph) < 0.002, f"the playhead is where the video is ({ph:.4f} off)"); pg.mouse.move(960, 500); settle(pg); pg.screenshot(path=str(SHOTS / "full.png"))

    # ---------- the strip: click, drag, point at an event, click it - as on the timeline
    box = V("(() => { const r = stripIn.getBoundingClientRect(); return [r.left, r.top + r.height / 2, r.width]; })()"); y = box[1]
    x_of = lambda g: box[0] + V(f"ovPct({g})") / 100 * box[2]; game = lambda: V("currentG()")
    pg.evaluate("video.pause()"); pg.mouse.move(x_of(9.5), y); settle(pg)
    tip = V("(() => { const t = $('#stripTip'), r = t.getBoundingClientRect(), s = stripIn.getBoundingClientRect(); return [t.innerText, r.bottom <= s.top, Math.abs((r.left + r.right) / 2 - %f) < 1.5]; })()" % x_of(9.5))
    ok(tip[0].startswith("0:09.") and "click to jump here" in tip[0] and tip[1:] == [True, True], f"pointing at the strip says the time there, above it: {tip}")
    pg.mouse.down(); pg.mouse.up(); settle(pg); ok(abs(game() - 9.5) < 0.05 and V("video.paused"), f"a click jumps there and does not play or pause ({game():.2f} s)")
    pg.mouse.down(); pg.mouse.move(x_of(5.5), y, steps=4); settle(pg); mid = game(); pg.mouse.move(x_of(3.4), y - 300, steps=4); pg.mouse.up(); settle(pg)
    ok(abs(mid - 5.5) < 0.05 and abs(game() - 3.4) < 0.05, f"dragging moves through the game, also when the mouse leaves the strip ({mid:.2f}, {game():.2f} s)")
    pg.mouse.move(1, y); pg.mouse.down(); pg.mouse.up(); settle(pg); ok(game() < 0.05, f"a click at the very edge of the screen: the start ({game():.2f} s)")
    d = V("S.shown.findIndex(m => m.type === 'death')"); at = V(f"S.shown[{d}].t"); pg.mouse.move(x_of(at) + 2, y); settle(pg)
    tip = V("[$('#stripTip').innerText, $('#stripTip').querySelectorAll('.ic').length, stripIn.querySelectorAll('.hot').length]")
    ok("Zed killed you" in tip[0] and "jump 3 s before" in tip[0] and tip[1:] == [2, 1], f"pointing at an event says what it is: {tip}")
    p = V("S.shown.findIndex(m => m.tier === 5)"); pg.mouse.move(x_of(V(f"S.shown[{p}].t")) + 30, y); settle(pg); tip = V("$('#stripTip').innerText"); ok("Penta Kill" in tip and "Ahri" in tip, f"... also a multikill: {tip!r}")
    pg.screenshot(path=str(SHOTS / "full_event.png"))
    pg.mouse.move(x_of(at) + 2, y); pg.mouse.down(); pg.mouse.up(); until(pg, "!video.paused"); g = game()
    ok(at - 3.1 < g < at - 2, f"a click on an event plays from 3 s before it ({at:.1f} -> {g:.2f} s)")
    pg.mouse.move(960, 400); settle(pg); ok(V("$('#stripTip').hidden && !stripIn.querySelector('.hot')"), "away from the strip nothing is said any more")

    # ---------- "Only the action": its parts are gold there as well, while its button is pointed at or it is on; so is the playhead then
    pg.evaluate("video.pause(); Object.assign(ACTION, {before: .6, after: .4, gap: .3, full: 0}); applyFilters(); video.currentTime = 0.2 + offset()"); settle(pg)
    GOLD = """(() => { const s = stripIn.getBoundingClientRect(), i = [...$('#stripGold').children].filter(e => getComputedStyle(e).visibility === 'visible').map(e => e.getBoundingClientRect()), [a, b] = domain(), g = x => a + (x - s.left) / s.width * (b - a);
        return {parts: i.length === action.parts.length && i.length > 1, off: Math.max(0, ...i.map((r, k) => Math.max(Math.abs(g(r.left) - action.parts[k].a), Math.abs(g(r.right) - action.parts[k].b)))), seen: i.length, head: getComputedStyle($('#stripPlay')).backgroundColor,
          dim: S.shown.filter((m, k) => +getComputedStyle($('#stripEvents').children[k]).opacity < .5).map(m => m.type), row: $('#btnAction').textContent}; })()"""
    c = V(GOLD); pg.hover("#btnAction"); h = V(GOLD); pg.screenshot(path=str(SHOTS / "full_action.png")); pg.mouse.move(960, 400)
    ok(c["seen"] == 0 and c["dim"] == [] and h["parts"] and h["off"] < .02 and "assist" in h["dim"] and "kill" not in h["dim"] and h["head"] == "rgb(255, 255, 255)", f"pointing at Only the action: what it plays is gold on the strip, the marks outside are dim ({h})")
    pg.keyboard.press("a"); settle(pg); waits = V("video.paused"); pg.keyboard.press(" "); until(pg, "!video.paused && !video.seeking"); g = game(); c = V(GOLD); pg.evaluate("video.pause()"); ok(waits and c["parts"] and c["head"] == "rgb(200, 170, 110)" and abs(g - V("action.parts[0].a")) < 1, f"A switches it on, Space plays from its first part ({g:.2f} s), and the playhead is gold ({c['head']})")
    pg.evaluate("video.currentTime = 10.2 + offset()"); settle(pg); pg.evaluate("action.free = false"); a = [game(), V("action.free")]; pg.set_viewport_size({"width": 1400, "height": 900}); settle(pg); pg.mouse.dblclick(700, 300, delay=60); until(pg, "!fsHeld && !video.seeking"); settle(pg); pg.mouse.dblclick(700, 300, delay=60); until(pg, "inFull() && !video.seeking"); settle(pg); z = [game(), V("action.free")]
    ok(V("!partAt(currentG())") and abs(a[0] - z[0]) < .01 and z[1] is False and V("video.paused"), f"... and a double click while it is paused between two parts leaves it there, and Play still goes to the next part ({a}, {z})")
    pg.keyboard.press("a"); c = V(GOLD); ok(c["seen"] == 0 and c["head"] == "rgb(255, 255, 255)", "... and off: no gold"); pg.set_viewport_size({"width": 1920, "height": 1080}); settle(pg)

    # ---------- the bar goes away while the video plays, and comes back
    loop = "video.loop = true; video.play(); 0"          # (the test's video is shorter than all of this)
    pg.evaluate(loop); pg.mouse.move(960, 410); t0 = V("performance.now()"); gone = until(pg, GONE, timeout=9000); t1 = V("performance.now()")
    ok(gone and 2300 < t1 - t0 and V("getComputedStyle(video).cursor") == "none", f"playing, without a move of the mouse: bar and pointer go ({(t1 - t0) / 1000:.1f} s)")
    pg.screenshot(path=str(SHOTS / "full_hidden.png"))
    n = V("""new Promise(done => { let n = 0; const o = new MutationObserver(l => n += l.length); o.observe(fsbar, {subtree: true, childList: true, attributes: true, characterData: true}); const from = video.currentTime;
        const step = () => Math.abs(video.currentTime - from) > .4 ? (o.disconnect(), done(n)) : requestAnimationFrame(step); step(); })""")
    ok(n == 0, f"hidden, nothing in it is touched while the video plays on ({n} changes)")
    text = V("$('#fsTime').textContent"); pg.mouse.move(970, 420); until(pg, SEEN); fresh = V("[$('#fsTime').textContent, currentG()]")
    ok(int(fresh[0].split(" ")[0].split(":")[1]) == int(fresh[1]) and V("getComputedStyle(video).cursor") == "pointer", f"a move of the mouse brings both back, with the time of now (it said {text}, now {fresh})")
    for key in ("ArrowRight", "n", "p", "ArrowLeft", "a", "a"):
        until(pg, GONE, timeout=9000); pg.keyboard.press(key); back = until(pg, SEEN, timeout=2000); ok(back, f"{key} shows it, too: one sees where one is")
        pg.evaluate(loop); pg.evaluate("clearTimeout(barTimer); vidcol.classList.add('quiet')")        # (not waiting for it each time)
    pg.keyboard.press("x"); settle(pg); ok(V(GONE), "a key that does nothing does not")
    pg.mouse.move(960, V("$('#transport').getBoundingClientRect().top + 12")); until(pg, SEEN); pg.wait_for_timeout(2900); ok(V(SEEN), "the mouse on the bar: it stays")
    pg.mouse.move(960, 400); ok(until(pg, GONE, timeout=9000), "... and goes when the mouse has left it")
    pg.keyboard.press(" "); until(pg, "video.paused"); pg.wait_for_timeout(2900); ok(V(SEEN), "paused: it comes, and stays")
    pg.evaluate("video.loop = false; video.currentTime = video.duration - .3; video.play(); clearTimeout(barTimer); vidcol.classList.add('quiet')"); until(pg, "video.ended"); ok(until(pg, SEEN, timeout=3000), "the end of the video: it comes, too")
    pg.keyboard.press("p"); until(pg, "!video.ended"); pg.evaluate("video.pause()"); settle(pg)

    # ---------- the player's own controls work there; Tab stays in the bar
    pg.click("#btnPlay"); a = V("!video.paused"); pg.click("#btnPlay"); pg.click("#btnMute"); m = V("[video.muted, $('#btnMute').title]"); pg.click("#btnMute")
    ok(a and V("video.paused") and m[1] == ("Unmute (M)" if m[0] else "Mute (M)"), f"Play and Mute do what they do under the video ({m})")
    ids = []         # (one Tab more would leave the page for the browser's own buttons, and Edge gives no full screen to a page without the focus)
    for _ in range(5): pg.keyboard.press("Tab"); ids.append(V("document.activeElement.id || document.activeElement.getAttribute('aria-label')"))
    ok(ids == ["vol", "btnAction", "Speed 1x", "Playback speed", "btnFull"], f"Tab goes from one to the next: {ids}"); pg.close()


def page(b):
    pg = opened(b); V, into, out = tools(pg); pg.click("#tgOthers"); settle(pg); was = V(PLACES)
    into(); pg.set_viewport_size({"width": 1920, "height": 1080}); settle(pg)
    # ---------- C, I and O: the range on the strip, what to do next, and a way to the panel
    pg.evaluate("video.currentTime = 7.5 + offset()"); settle(pg); pg.keyboard.press("i"); settle(pg)
    c = V("[S.clip.a, $('#toast').innerText, stripIn.querySelectorAll('#stripClip:not([hidden])').length]"); ok(abs(c[0] - 7.5) < 0.05 and c[1].startswith("Clip from 0:07.5 to 0:16.") and "I and O" in c[1] and c[2] == 1, f"I starts a clip: it says so ({c})")
    pg.evaluate("video.currentTime = 9.5 + offset()"); settle(pg); pg.keyboard.press("o"); settle(pg)
    c = V("(() => { const p = $('#stripClip').getBoundingClientRect(), s = stripIn.getBoundingClientRect(), [a, b] = domain(), g = x => a + (x - s.left) / s.width * (b - a); return [g(p.left), g(p.right), S.clip.b - S.clip.a, $('#toast').innerText]; })()")
    ok(abs(c[0] - 7.5) < 0.1 and abs(c[1] - 9.5) < 0.1 and "(2.0 s)" in c[3], f"O ends it, and the strip shows it from start to end: {c}")
    pg.screenshot(path=str(SHOTS / "full_clip.png")); pg.set_viewport_size({"width": 1400, "height": 900}); settle(pg)
    out(lambda: pg.click("#toast button")); ok(V("!$('#clipPanel').hidden && !$('#toast').matches(':popover-open') && $('#cpLen').textContent") == "2.00 s", "Finish the clip: back in the window, where the panel has it ready")
    pg.click("#cpClose"); settle(pg); now = V(PLACES); ok(now == {**was, "events": now["events"]}, f"... and without the panel all is where it was: { {k: (was[k], now[k]) for k in was if was[k] != now[k]} }")

    # ---------- messages and the shortcuts list are in front, and can be clicked
    into(); pg.evaluate("window.__hit = 0; toast('A message', false, [{label: 'Do it', fn: () => __hit++}])"); settle(pg); pg.click("#toast button"); ok(V("__hit") == 1, "a message with a button: it is in front of the picture and can be clicked")
    ok(V("$('#toast').getBoundingClientRect().bottom < strip.getBoundingClientRect().top"), "... above the bar")
    pg.keyboard.press("?"); pg.wait_for_selector("#dlgKeys[open]"); settle(pg); pg.click("#keysClose"); settle(pg); ok(V("inFull() && !$('#dlgKeys').open"), "the shortcuts list opens there and closes again")
    pg.keyboard.press("?"); settle(pg); pg.evaluate("document.exitFullscreen()"); until(pg, "!inFull() && !fsHeld"); settle(pg); ok(V("!$('#dlgKeys').open && $('#toast').parentElement === document.body"), "Esc with the list open (Edge itself leaves the full screen): the list is gone as well")

    # ---------- a double click on the video: in and out; its two clicks play and pause at once, and leave both as it was
    pg.evaluate("video.currentTime = 6; video.pause()"); settle(pg); spot = lambda: pg.mouse.dblclick(*V("(() => { const r = video.getBoundingClientRect(); return [r.left + 200, r.top + 150]; })()"), delay=60)
    into(spot); a = V("[video.paused, video.currentTime]"); out(spot); a += V("[video.paused, video.currentTime]"); ok(a[0] and a[2] and abs(a[1] - 6) < .01 and abs(a[3] - 6) < .01, f"paused: it still is, at the same picture ({a})")
    pg.evaluate("video.play()"); into(spot); a = V("!video.paused"); out(spot); ok(a and V("!video.paused"), "playing: it still plays"); pg.evaluate("video.pause()"); settle(pg)
    v = pg.evaluate("(() => { const r = video.getBoundingClientRect(); return [r.left + 200, r.top + 150]; })()"); pg.mouse.move(*v); pg.mouse.down(); pg.mouse.up(); ok(V("!video.paused"), "a single click plays at once"); pg.evaluate("video.pause()"); settle(pg)

    # ---------- the first picture of the full screen is whole, and in the window nothing is seen to move afterwards: whatever the screen's size, the
    # list of events scrolled by hand, zoomed in, both columns dragged; beside the video and under the timeline
    for name, w, h in (("Events beside the video", 1300, 620), ("Events under the timeline", 700, 760), ("a small window", 480, 480)):
        pg.set_viewport_size({"width": w, "height": h}); pg.evaluate("prefs.sideW = 420; prefs.evW = 330; refit(); S.v0 = 4; S.v1 = 12; renderTimeline()"); settle(pg)
        pg.hover("#mlist2"); pg.mouse.wheel(0, 70); settle(pg); pg.evaluate("manualUntil = performance.now() + 1e6"); was = V(PLACES); pg.evaluate(FILM)
        pg.keyboard.press("f"); until(pg, "inFull()"); pg.set_viewport_size({"width": 1920, "height": 1080}); until(pg, "innerWidth === 1920"); settle(pg)
        pg.keyboard.press("f"); until(pg, "!inFull()"); pg.set_viewport_size({"width": w, "height": h}); until(pg, "!fsHeld"); settle(pg)
        film = V("__film.splice(0)"); full = [f for f in film if f["full"]]; n = film.index(full[0]); after = [f["places"] for f in film[film.index(full[-1]) + 1:]]
        moved = {k: (was[k], f[k]) for f in after for k in was if f[k] != was[k]}; ok(was["events"] > 0 and full[0]["marks"] == 11 and "/" in full[0]["time"], f"{name}: the first picture of the full screen has its events and time ({full[0]['marks']}, {full[0]['time']!r})")
        ok(after and not moved and all(f["places"] == was for f in film[:n]) and V(PLACES) == was, f"... and before and after it everything is in its place, in every one of {n + len(after)} pictures: {moved}")
    pg.evaluate("prefs.sideW = 320; delete prefs.evW; fitView(); renderTimeline(); manualUntil = 0"); pg.set_viewport_size({"width": 1400, "height": 900}); settle(pg)

    # ---------- meanwhile another game opens (it was just saved, or its notification was clicked)
    into(); other = V("S.games.find(g => g.id !== S.cur.id).id"); pg.evaluate("i => openGame(i)", other); until(pg, "i => S.cur.id === i && video.readyState >= 1", other); settle(pg)
    a = V("[inFull(), $('#toast').innerText, $('#title').textContent, $('#stripEvents').childElementCount === S.shown.length, $('#fsTime').textContent]"); ok(a[0] and a[1] == f"Now open: {a[2]}" and a[3] and a[4].startswith("0:00"), f"another game opens meanwhile: it says which, with its own events ({a})")
    # ---------- the video cannot be played: it says so, and the button still leads out
    pg.route("**/api/games/*/video", lambda r: r.fulfill(status=200, content_type="video/mp4", body=b"not a video")); pg.evaluate("i => openGame(i)", other); until(pg, "video.error"); settle(pg)
    a = V("(() => { const n = $('#novideo'), r = n.getBoundingClientRect(); return [n.hidden, Math.round(r.width), Math.round(r.height), innerWidth, innerHeight, $('#btnFull').disabled, $('#btnPlay').disabled]; })()"); pg.screenshot(path=str(SHOTS / "full_novideo.png"))
    ok(a[0] is False and a[1:3] == a[3:5] and a[5:] == [False, True], f"a video that cannot be played: the screen says so, and only leaving is left to do ({a})")
    out(lambda: pg.click("#btnFull")); ok(V("$('#btnFull').disabled"), "... and in the window the button is greyed out: there is nothing to show"); pg.keyboard.press("f"); settle(pg); ok(not V("document.fullscreenElement || fsHeld"), "... F does nothing then")
    pg.unroute("**/api/games/*/video"); pg.evaluate("i => openGame(i)", other); until(pg, "video.readyState >= 1 && !$('#btnFull').disabled"); settle(pg)
    into(); pg.evaluate("clearGame()"); ok(until(pg, "!inFull() && !fsHeld"), "no game is left (the games folder is gone, say): back to the window, which says why"); pg.close()

    # ---------- a screen turned upright: the bar is at its bottom, below the picture
    pg = opened(b, 1440, 2560); pg.keyboard.press("f"); until(pg, "inFull()"); settle(pg)
    a = pg.evaluate("[(innerHeight + innerWidth / shape) / 2, strip.getBoundingClientRect().top, $('#transport').getBoundingClientRect().bottom, innerHeight]"); pg.screenshot(path=str(SHOTS / "full_portrait.png")); ok(a[1] > a[0] + 100 and a[2] == a[3] - 14, f"a portrait screen: the bar is at the bottom of the screen, under the picture (picture to {a[0]:.0f}, bar from {a[1]:.0f}px)"); pg.close()

    # ---------- a small window, where Play and "Only the action" are only their icons: the button is there, and in full screen the words are back.
    # (test_small.py looks at the row at every width)
    pg = opened(b, 480, 480); words = lambda: pg.evaluate("['#btnPlay', '#btnAction'].map(s => !!$(s + ' .t').getClientRects().length)"); was = words(); pg.screenshot(path=str(SHOTS / "full_small.png")); pg.click("#btnFull"); until(pg, "inFull()")
    pg.set_viewport_size({"width": 1920, "height": 1080}); settle(pg); now = words(); pg.click("#btnFull"); until(pg, "!inFull()"); pg.set_viewport_size({"width": 480, "height": 480}); until(pg, "!fsHeld"); settle(pg)
    ok(was == words() == [False, False] and now == [True, True], f"a small window: the words of Play and Only the action are back in full screen ({was}, {now}, {words()})"); pg.close()


with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge", args=["--autoplay-policy=no-user-gesture-required"])      # what Voidrec's own window is made of
    if "bar" in PARTS: bar(b)
    if "page" in PARTS: page(b)
    b.close()
ok(not errs, f"no script errors: {errs}")
print(sum(res), "passed", res.count(False), "failed")
sys.exit(1 if False in res else 0)
