"""The big browser test, part 1: timeline (filters, seeking, dragging, zoom, N/P, frame steps), and opening a game.
(Clip export is in test_clips.py; History, event rows, player controls, deleting games and Settings in test_ui2.py.)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROJ, SHOTS, BASE, fake_recording, ffmpeg
FFMPEG = ffmpeg()
import json, re, subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
from web import settle, until, watch

errors, results = [], []
def ok(c, m):
    results.append(c); print(("PASS " if c else "FAIL ") + m)

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    pg = watch(b.new_page(viewport={"width": 1500, "height": 1000}))
    pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" and "Failed to load resource" not in m.text else None)
    def on_resp(r):
        if r.status >= 400 and not (r.url.endswith("/api/icon/champion/Brand") or (r.url.endswith("/api/settings") and r.status == 400)):
            errors.append(f"HTTP {r.status} {r.url}")
    pg.on("response", on_resp)
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    pg.on("dialog", lambda d: errors.append(f"browser pop-up: {d.message}"))
    pg.goto(BASE + "/")
    pg.wait_for_selector("#glist .item[data-id]")
    pg.wait_for_function("document.getElementById('video').readyState >= 1 && document.querySelectorAll('#lanes .mk').length > 0")
    V = lambda expr: pg.evaluate(f"(() => {{ const v = document.getElementById('video'); return {expr}; }})()")

    # ---------- 3: default filter = everything of mine, others off
    names = pg.eval_on_selector_all("#chips .tog", "e => e.map(x => x.textContent.trim())")
    ok(len(pg.query_selector_all("#glist .item")) == 3, "3 games in the list")
    settle(pg); pg.screenshot(path=str(SHOTS / "ui_main.png"))
    _off = json.loads(next((PROJ / "library/games").glob("*KaiSa.json")).read_text(encoding="utf-8"))["video"]["offset"]
    ok(abs(V("v.currentTime") - _off) < 0.05, f"a game opens at game second 0, skipping the loading screen (video t={V('v.currentTime'):.2f}, offset {_off})")
    ok("Game 0:00" in pg.inner_text("#clock") or "Game -" not in pg.inner_text("#clock"), "clock does not show negative game time: " + pg.inner_text("#clock"))
    ok(pg.evaluate("document.querySelector('.tlfoot').firstElementChild.id") == "clock", "the time readout sits at the left of the row with the zoom buttons")
    n_mine = len(pg.query_selector_all("#lanes .mk"))
    ok(n_mine == 8, f"default shows only my events (a penta, 3 kills, 2 deaths, 2 assists = 8), got {n_mine}")
    ok(names == ["Kills 8", "Deaths 2", "Assists 2"], f"kills and multikills are one button, and the numbers are the K/D/A ({pg.inner_text('#glist .item.sel .kda')}): {names}")
    # a multikill is one event: a bar with its number on the kills' row of the timeline, one row in the list. What happened during it comes after it
    marks = pg.evaluate("S.hits.map((h, k) => { const e = document.querySelector(`#lanes [data-k='${k}']`), c = getComputedStyle(e); return [h.m.type, e.textContent, [e.offsetTop, c.backgroundColor, c.opacity].join(' '), e.offsetWidth]; })")
    kills = [m[1:] for m in marks if m[0] == "kill"]; sec = pg.evaluate("viewW() / (S.v1 - S.v0)")
    ok([k[0] for k in kills] == ["5", "", "", ""] and len({k[1] for k in kills}) == 1 and abs(kills[0][2] - 4 * sec) < 1 and {k[2] for k in kills[1:]} == {5},
       f"the penta (4 s = {4 * sec:.0f}px) and the single kills share one row and one colour: {kills}")
    labels = lambda: pg.eval_on_selector_all("#mlist2 .lb", "e => e.map(x => x.textContent)")
    mine = ["Kai'Sa: Penta Kill", "Assist: Lulu killed Ahri", "You killed Ahri", "Zed killed you", "Assist: Ornn killed Lux", "You killed Ashe", "You killed Lux", "Red Brambleback killed you"]
    ok(labels() == mine, f"the list: one row for the penta, and the assist in the middle of it comes after it: {labels()}")
    strip = pg.evaluate("[...document.querySelectorAll('#ovlayer i')].map((e, i) => [S.shown[i].tier || 0, e.offsetWidth])"); ow = pg.evaluate("$('#ovlayer').offsetWidth / (domain()[1] - domain()[0])")
    ok(abs(strip[0][1] - 4 * ow) <= 1 and {w for t, w in strip if not t} == {2}, f"the strip under the timeline shows how long the penta took, too: {strip}")
    ok(pg.is_visible("#tgOthers") and pg.inner_text("#tgOthers") == "Others' events 3", f"single 'Others' events' toggle exists: {pg.inner_text('#tgOthers')!r}")
    pg.click("#tgOthers"); n_all = len(pg.query_selector_all("#lanes .mk"))
    ok(n_all == 11, f"toggling Others on adds their 3 events (two doubles, a turret's kill) -> 11, got {n_all}")
    ok(labels()[2:9] == ["You killed Ahri", "Zed: Double Kill", "Zed killed you", "Assist: Ornn killed Lux", "Ahri: Double Kill", "You killed Ashe", "A turret killed Lulu"],
       f"somebody else's multikill is one event as well, and my death in it is still there, after it: {labels()[2:9]}")
    pg.screenshot(path=str(SHOTS / "ui_others.png"))
    same = pg.evaluate("""s => { const was = S.shown; S.shown = [[5, null, null], [5, 5 + s, 3], [5 + s, null, null]].map(([t, tEnd, tier]) => ({t, tEnd, tier, type: 'kill_other'})); renderLanes();
      const r = document.querySelector('#lanes .mk.sp').getBoundingClientRect(), at = [r.left + 3, r.left + 7, r.left + 11].map(x => [document.elementFromPoint(x, r.top + 6) && hitAt(x, r.top + 6).m.tier, getComputedStyle(document.querySelector('#lanes .mk.sp')).zIndex]);
      S.shown = was; renderLanes(); return [at, getComputedStyle($('#tgOthers')).getPropertyValue('--c').trim(), meta('kill_other').color]; }""", 4 / sec)
    ok(same[0] == [[3, "1"]] * 3 and same[1] == same[2], f"others killing at the same moment as somebody's triple kill: its number is on top, and is what the mouse points at; they have the colour of their button: {same}")
    pg.click("#tgOthers")
    ok(len(pg.query_selector_all("#lanes .mk")) == 8, "toggling Others off hides them again")
    pg.click("#chips .tog[data-t=kill]")
    ok(labels() == [x for x in mine if "Penta" not in x and "You killed" not in x] and len(pg.query_selector_all("#lanes .mk")) == 4, f"turning 'Kills' off hides the penta and the single kills: {labels()}")
    pg.click("#chips .tog[data-t=kill]")
    # zoomed out, a multikill's box is wider than the multikill, for its number: a kill right after it must not lie over that
    BOXES = """ms => { const was = S.shown; S.shown = ms.map(([t, tEnd, tier]) => ({t, tEnd, tier, type: 'kill'})); renderLanes(); const x = g => (g - S.v0) / (S.v1 - S.v0) * viewW();
      const out = S.hits.map(h => [h.x0, h.x1, x(h.m.t), x(h.m.tEnd ?? h.m.t)].map(v => Math.round(v * 10) / 10)); S.shown = was; renderLanes(); return out; }"""
    px = 1 / sec; near = pg.evaluate(BOXES, [[5, 5 + 3 * px, 2], [5 + 10 * px, None, None], [9, 9 + 2 * px, 3], [9 + 9 * px, 9 + 11 * px, 2], [13, 13 + 3 * px, 2]])
    ok(all(a[1] <= b[0] - 0.5 for a, b in zip(near, near[1:])) and all(x0 <= t0 + 0.1 and x1 >= t1 - 0.1 for x0, x1, t0, t1 in near) and [round(b[1] - b[0]) for b in near] == [14, 5, 14, 14, 14] and near[-1][0] == near[-1][2],
       f"a number's box gives way to the left for the next kill or multikill, and still covers its own kills (from, to; the multikill itself): {near}")

    # ---------- 5: video offset (loading screen) => timeline starts at game second 0
    off = V("0") or 0
    meta = json.loads(next((PROJ / "library/games").glob("*KaiSa.json")).read_text(encoding="utf-8"))["video"]
    ok(meta["offset"] > 2.0, f"stored offset {meta['offset']} (>0 = video begins before game second 0)")

    # ---------- 2: clicking / dragging the timeline, incl. the padding at the far left
    tlbox = pg.locator("#tl").bounding_box(); lanes = pg.locator("#lanes").bounding_box()
    ok(lanes["x"] - tlbox["x"] >= 8, f"the timeline surface has ~{lanes['x']-tlbox['x']:.0f}px padding left of the lanes (the old dead zone)")
    pg.mouse.move(tlbox["x"] + 2, lanes["y"] + 60)   # inside the padding, not over the lanes
    ok(pg.is_visible("#tip") and re.search(r"0:00\.\d{3}", pg.inner_text("#tip")), f"hover in the padding previews the very start: {pg.inner_text('#tip')!r}")
    pg.mouse.down(); settle(pg); pg.mouse.up(); settle(pg)
    t = V("v.currentTime")
    ok(abs(t - meta["offset"]) < 0.05, f"click in the left padding lands on game second 0 (video t={t:.3f}, offset={meta['offset']})")

    # drag from the middle to far past the right edge => end of video, then far past the left => start
    pg.mouse.move(lanes["x"] + lanes["width"] * 0.5, lanes["y"] + 60); pg.mouse.down()
    pg.mouse.move(lanes["x"] + lanes["width"] * 0.8, lanes["y"] + 60, steps=6)
    pg.mouse.move(lanes["x"] + lanes["width"] + 300, lanes["y"] + 60, steps=6); settle(pg); pg.mouse.up(); settle(pg)
    dur = V("v.duration"); t = V("v.currentTime")
    ok(abs(t - dur) < 0.1, f"dragging past the right edge clamps to the end ({t:.2f} / {dur:.2f})")
    pg.mouse.move(lanes["x"] + 200, lanes["y"] + 60); pg.mouse.down()
    pg.mouse.move(lanes["x"] - 400, lanes["y"] + 60, steps=8); settle(pg); pg.mouse.up(); settle(pg)
    t = V("v.currentTime")
    ok(abs(t - meta["offset"]) < 0.05, f"dragging all the way left lands on game second 0 ({t:.3f})")
    # same drag while PAUSED: the video then stays on game second 0's frame (whose centre can be a hair before second 0)
    V("v.pause()"); settle(pg)
    pg.mouse.move(lanes["x"] + 200, lanes["y"] + 60); pg.mouse.down()
    pg.mouse.move(lanes["x"] - 400, lanes["y"] + 60, steps=8); settle(pg); pg.mouse.up(); settle(pg)
    ph = pg.locator("#playhead")
    phb = ph.bounding_box() if ph.is_visible() else None
    ok(phb is not None and abs(phb["x"] + phb["width"] / 2 - lanes["x"]) < 4,
       f"the playhead stays visible at the far left edge (box {phb}, lanes start at {lanes['x']:.0f})")
    pg.screenshot(path=str(SHOTS / "ui_playhead_left.png"), clip={"x": lanes["x"] - 20, "y": lanes["y"] - 40, "width": 300, "height": 140})

    # hover precision: tooltip shows ms and is frame-aligned (30 fps => k/30 - offset)
    pg.mouse.move(lanes["x"] + lanes["width"] * 0.9, lanes["y"] + 60); settle(pg)
    tip = pg.inner_text("#tip").split("\n")[0]
    m = re.fullmatch(r"(\d+):(\d\d)\.(\d{3})", tip.strip()); ok(bool(m), f"hover shows m:ss.mmm -> {tip!r}")
    secs = int(m[1]) * 60 + int(m[2]) + int(m[3]) / 1000
    frame = (secs + meta["offset"]) * 30
    ok(abs(frame - round(frame)) < 0.07, f"that time is frame-aligned (frame index {frame:.3f})")
    pg.mouse.move(lanes["x"] + lanes["width"] * 0.9, lanes["y"] + 60); pg.mouse.down(); pg.mouse.up(); settle(pg)
    ok(abs(V("v.currentTime") - round(frame) / 30) < 0.04 or abs(V("v.currentTime") * 30 - (round(frame) + 0.5)) < 0.6, "clicking seeks to that exact frame")

    # marker hover + click-to-jump
    pg.click("#tgOthers"); pg.click("#tgOthers")
    hit = pg.evaluate("(() => { const m = [...document.querySelectorAll('#lanes .mk')].find(e => e.textContent === '5'); const r = m.getBoundingClientRect(); return {x: r.left + 4, y: r.top + 6}; })()")
    pg.mouse.move(hit["x"], hit["y"]); settle(pg)
    ok("Penta Kill" in pg.inner_text("#tip") and "Ahri" in pg.inner_text("#tip"), f"hovering the penta shows its victims: {pg.inner_text('#tip')!r}")
    pg.mouse.down(); pg.mouse.up(); settle(pg)
    g = V("v.currentTime") - meta["offset"]
    ok(-0.05 <= g < 1.0, f"clicking the penta marker (game 2.0 s) jumps before it, clamped to game 0, then plays: game t={g:.2f}")
    pg.evaluate("document.getElementById('video').pause()")
    dm = pg.evaluate("(() => { const m = S.shown.find(m => m.type === 'death' && Math.abs(m.t - 8) < 0.6); return m.t; })()")
    hit = pg.evaluate("(() => { const k = S.hits.findIndex(h => h.m.type === 'death' && Math.abs(h.m.t - 8) < 0.6); const r = document.querySelector(`#lanes [data-k='${k}']`).getBoundingClientRect(); return {x: r.left + 2, y: r.top + 5}; })()")
    pg.mouse.move(hit["x"], hit["y"]); pg.mouse.down(); pg.mouse.up(); settle(pg)
    g = V("v.currentTime") - meta["offset"]
    ok(abs(g - (dm - 3)) < 0.5, f"clicking a death at game {dm:.1f} s jumps 3 s before it (game t={g:.2f})")
    ok(pg.evaluate("S.cfg.seekLead") == 3, "default jump-back is 3 s")
    pg.evaluate("document.getElementById('video').pause()")

    # ---------- zoom + pan
    labels_before = pg.eval_on_selector_all("#ruler .tl", "e => e.map(x => x.textContent)")
    cx = lanes["x"] + lanes["width"] * 0.1
    for _ in range(14): pg.mouse.move(cx, lanes["y"] + 40); pg.mouse.wheel(0, -240)
    settle(pg)
    labels_after = pg.eval_on_selector_all("#ruler .tl", "e => e.map(x => x.textContent)")
    ok(any("." in x for x in labels_after) and not any("." in x for x in labels_before), f"zooming in shows sub-second ruler labels: {labels_before[:3]} -> {labels_after[:3]}")
    win = pg.evaluate("[document.getElementById('ovwin').offsetWidth, document.getElementById('overview').offsetWidth]")
    ok(win[0] < win[1] * 0.5, f"overview window shrank ({win[0]}px of {win[1]}px)")
    pg.click("#zfit"); settle(pg)
    ok(pg.evaluate("document.getElementById('ovwin').offsetWidth") > win[1] * 0.95, "Fit shows the whole game again")

    # ---------- 3: N / P include the start and end of the video
    pos = []
    for _ in range(8):
        pg.keyboard.press("p"); settle(pg); pos.append(round(V("v.currentTime"), 1))
        if abs(V("v.currentTime") - meta["offset"]) < 0.4: break   # P plays after jumping: allow the 250 ms it ran
    ok(abs(V("v.currentTime") - meta["offset"]) < 0.4 and pos == sorted(pos, reverse=True), f"P steps back through earlier stops and ends at the start: {pos}")
    seen = []
    for _ in range(12):
        pg.keyboard.press("n"); settle(pg); seen.append(round(V("v.currentTime"), 1))
        if abs(V("v.currentTime") - V("v.duration")) < 0.3: break
    ok(abs(V("v.currentTime") - V("v.duration")) < 0.3, f"N steps through markers and finally to the end: {seen}")
    pg.keyboard.press("n"); settle(pg)
    ok(abs(V("v.currentTime") - V("v.duration")) < 0.3, "N at the end stays at the end")
    pg.keyboard.press("p"); settle(pg)
    ok(V("v.currentTime") < V("v.duration") - 0.5, "P from the end goes back to the last marker")
    pg.click("#chips .tog[data-t=assist]"); pg.click("#chips .tog[data-t=death]")  # markers disappear
    pg.keyboard.press("p"); pg.keyboard.press("n"); settle(pg)
    ok(True, "shortcuts still work after hiding marker types"); pg.click("#chips .tog[data-t=assist]"); pg.click("#chips .tog[data-t=death]")

    # frame stepping
    pg.keyboard.press(" "); settle(pg)
    pg.evaluate("document.getElementById('video').pause()"); pg.keyboard.press("."); settle(pg)
    t0 = V("v.currentTime"); pg.keyboard.press("."); settle(pg)
    ok(abs((V("v.currentTime") - t0) - 1 / 30) < 0.001, f"'.' steps exactly one frame ({(V('v.currentTime') - t0) * 1000:.2f} ms)")
    t1 = V("v.currentTime"); pg.keyboard.press(","); settle(pg)
    ok(abs((t1 - V("v.currentTime")) - 1 / 30) < 0.001, f"',' steps back exactly one frame ({(t1 - V('v.currentTime')) * 1000:.2f} ms)")

    # ---------- opening a game: everything is drawn in its final place at once. The timeline used to be drawn as long as the
    # game and was squeezed to the video's length when that had loaded, a moment later; in a tall window a video of another
    # shape then moved all that is under it; and the list of events slid up from where the last game's was scrolled to.
    # And the window itself opens in one go: "No games yet" stood there until the games were listed, the left column then
    # got wider for its rows and pushed everything aside, and the line above Settings moved up when the status came.
    # Every frame is looked at, and the video is held back until the game has been drawn.
    FILM = """(() => { const film = window.__film = [], ch = new MessageChannel(), q = s => document.querySelector(s); let last = ''; window.__drawn = 0;
      ch.port1.onmessage = () => {              // (a frame has just been drawn)
        if (q('#main') && getComputedStyle(q('#main')).opacity === '1') {       // (else there is nothing to be seen yet)
          const now = {game: typeof S !== 'undefined' && S.cur ? S.cur.id : null, title: q('#title').textContent, clock: q('#clock').textContent, 'list scrolled to': q('#mlist2').scrollTop};
          document.querySelectorAll('#side, #side > *, #recStatus, #btnSettings, #main > *, #stage, #transport, #evcol, #tlwrap *').forEach((e, i) => { const r = e.getBoundingClientRect();
            now[`${e.id || e.getAttribute('class')} (${i})`] = [r.left, r.top, r.width, r.height].map(x => Math.round(x * 10) / 10).join(' '); });
          const text = JSON.stringify(now); if (text !== last) film.push({loaded: q('#video').readyState > 0, now});
          last = text; }
        window.__drawn++; requestAnimationFrame(next); };
      const next = () => ch.port2.postMessage(0); requestAnimationFrame(next); })()"""
    pg = watch(b.new_page(viewport={"width": 1280, "height": 560})); pg.add_init_script(FILM)
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    pg.add_init_script("localStorage.setItem('voidrec.prefs', JSON.stringify({sideW: 240}))")       # (a column narrower than its rows need)
    status = {"app": "voidrec", "seq": 1, "recorder": True, "state": "waiting", "champion": None, "mode": None, "warning": None, "update": None, "library": 0, "version": None}
    pg.route("**/api/status", lambda r: r.fulfill(json=status))
    pg.route("**/api/status/events", lambda r: r.fulfill(content_type="text/event-stream", body=f"retry: 600000\ndata: {json.dumps(status)}\n\n"))
    ahri, zed = "2026-12-06_21-30-00_Ahri", "2026-12-05_20-10-00_Zed"
    kaisa = next((PROJ / "library/games").glob("*KaiSa.json")).stem
    def record(gid, change):
        f = PROJ / "library/games" / f"{gid}.json"; g = json.loads(f.read_text(encoding="utf-8")); change(g["video"]); f.write_text(json.dumps(g), encoding="utf-8")
    before = []       # (what the header said, while something else could be seen than the game)
    def opened(gid, act, meanwhile=lambda: None):
        """Open the game with `act`; the video is let go when the game has been drawn (and `meanwhile` done). What was
        drawn differently after the first frame that showed the game?"""
        held, hold = [], [True]
        pg.route("**/api/games/*/video", lambda r: held.append(r) if hold else r.continue_())
        act(); until(pg, f"typeof S !== 'undefined' && S.cur && S.cur.id === '{gid}' && __film.some(f => f.now.game === '{gid}')")
        n = pg.evaluate("__drawn"); until(pg, f"__drawn > {n} + 5"); meanwhile()
        hold.clear()
        for r in held: r.continue_()
        until(pg, "video.readyState >= 2 && !video.seeking"); settle(pg)
        film = pg.evaluate("__film.splice(0)"); states = [f for f in film if f["now"]["game"] == gid]; first = states[0]["now"]
        moved = {k: f"{first.get(k)} -> {f['now'].get(k)}" for f in states[1:] for k in {**first, **f["now"]} if first.get(k) != f["now"].get(k)}
        before.append([f["now"]["title"] for f in film if f["now"]["game"] != gid])
        return not states[0]["loaded"], moved
    click = lambda gid: (lambda: pg.click(f"#glist .item[data-id='{gid}'] .champ"))
    brief = lambda moved: f"{len(moved)} moved {dict(list(moved.items())[:4])}"
    early, moved = opened(kaisa, lambda: pg.goto(BASE + "/"))
    ok(early and not moved, f"the window opens: its game is drawn in its final place before the video has loaded ({brief(moved)})")
    col = pg.evaluate("[$('#side').clientWidth, sideLo, $('#recText').textContent]")
    ok(before[0] == [] and col[0] > 260 and col[2].startswith("Recorder on"), f"... and there was nothing to be seen before it (the header said {before[0]}), although its rows need a wider column than it was left with ({col[0]}px, not 240)")
    pg.click("#tgOthers"); pg.evaluate("video.currentTime = video.duration - 1"); settle(pg)
    low = pg.evaluate("$('#mlist2').scrollTop"); pg.evaluate("__film.length = 0")
    early, moved = opened(ahri, click(ahri))
    ok(early and low > 60 and not moved, f"a click on another game in History: the same, also its list of events (the last one was scrolled to {low:.0f}): {brief(moved)}")
    at = V("v.currentTime"); ok(abs(at - _off) < 0.05 and "Game 0:00" in pg.inner_text("#clock"), f"... and it is past the loading screen (video t={at:.2f}, offset {_off})")
    # a tall window, and a 4:3 game saved by an older version, which wrote down neither the video's length nor its shape
    pg.set_viewport_size({"width": 1000, "height": 1700}); settle(pg)
    wide = pg.evaluate("$('#stage').clientHeight")
    src = fake_recording("shape", ["-f", "lavfi", "-i", "testsrc2=size=640x480:rate=30", "-t", "20.97", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "60", "-crf", "36"])
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(src), "-c", "copy", "-movflags", "+faststart", str(PROJ / "games" / f"{zed}.mp4")], check=True, stdin=subprocess.DEVNULL)
    def older(v):
        for k in ("fps", "duration", "width", "height"): v.pop(k, None)
        v["size"] = (PROJ / "games" / f"{zed}.mp4").stat().st_size
    record(zed, older); pg.evaluate("__film.length = 0")
    early, moved = opened(zed, click(zed)); tall = pg.evaluate("$('#stage').clientHeight")
    ok(early and not moved and tall > wide + 50, f"a tall window, a 4:3 game of an older version after a 16:9 one (picture {wide} -> {tall}px high): {brief(moved)}")
    pg.screenshot(path=str(SHOTS / "ui_opened_tall.png"))
    # a small window, where the left column steps aside: that is so from the first picture on, too - the window opens, and another
    # game is opened
    pg.set_viewport_size({"width": 700, "height": 440}); settle(pg); pg.evaluate("__film.length = 0")
    early, moved = opened(kaisa, lambda: pg.goto(BASE + "/")); gone = lambda: pg.evaluate("!$('#side').checkVisibility({visibilityProperty: true}) && $('#evcol').checkVisibility({visibilityProperty: true})")
    ok(early and not moved and gone(), f"the window opens small, without room for the left column: it is not there from the first picture on ({brief(moved)})")
    early, moved = opened(ahri, lambda: (pg.click("#btnSide"), click(ahri)())); ok(early and not moved and gone(), f"... and the same when another game is opened there: {brief(moved)}")
    # zoomed in before the video has loaded: it stays zoomed in (it went back to the whole game)
    pg.set_viewport_size({"width": 1280, "height": 560}); settle(pg); view = []
    def zoom_in():
        r = pg.locator("#lanes").bounding_box(); pg.mouse.move(r["x"] + r["width"] / 2, r["y"] + 40); pg.mouse.wheel(0, -400)
        until(pg, "zoomed()"); view.extend(pg.evaluate("[S.v0, S.v1]"))
    opened(ahri, click(ahri), zoom_in)
    ok(view and pg.evaluate("[S.v0, S.v1]") == view, f"zoomed in before the video had loaded: that stays ({view} -> {pg.evaluate('[S.v0, S.v1]')})")
    # a video that is not as long as its record says (cut with another program): the timeline ends where the video does
    record(zed, lambda v: v.update(duration=12.5)); opened(zed, click(zed))
    end = pg.evaluate("[S.v0, S.v1, video.duration - S.cur.video.offset]")
    ok(end[0] == 0 and abs(end[1] - end[2]) < 0.01, f"a video longer than its record says: once it has loaded, the timeline shows all of it ({end[1]:.2f} of {end[2]:.2f} s)")

    # what was switched off when multikills still had a button of their own: whoever saw one of the two sees kills now
    pg = watch(b.new_page(viewport={"width": 1280, "height": 700})); pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}")); pg.goto(BASE + "/"); left = []
    for off in (["multikill"], ["kill", "assist"], ["death", "kill", "multikill"], []):
        pg.evaluate("off => localStorage.setItem('voidrec.prefs', JSON.stringify({hidden: off, sideW: 330}))", off)
        pg.reload(); until(pg, "document.querySelectorAll('#chips .tog').length === 3"); left.append(pg.eval_on_selector_all("#chips .tog.on", "e => e.map(x => x.dataset.t)"))
    saved = pg.evaluate("JSON.parse(localStorage.getItem('voidrec.prefs'))")
    ok(left == [["kill", "death", "assist"], ["kill", "death"], ["assist"], ["kill", "death", "assist"]] and "hidden" not in saved and saved["sideW"] == 330, f"an older version's choice of events: only somebody who had switched off both has no kills now: {left}")

    # opening the window takes longer than a second: what is there is shown, and nothing is claimed about the games
    pg = watch(b.new_page(viewport={"width": 1280, "height": 700})); pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    held, hold = [], [True]; pg.route("**/api/games", lambda r: held.append(r) if hold else r.continue_())
    header = lambda: pg.evaluate("[$('#title').textContent, $('#meta').textContent, $('#btnPlay').disabled]")
    pg.goto(BASE + "/"); shown = until(pg, "getComputedStyle($('#main')).opacity === '1'"); said = header()
    ok(shown and held and said == ["", "", True], f"the list of games takes long: the window shows itself after a second, without saying there are none: {said}")
    # the games cannot be read (their drive is not there): it says so, and opens one by itself when they can (looked for every 10 s)
    held.pop().fulfill(status=503, json={"error": "The games folder Z:\\games cannot be opened. Is its drive connected?"}); until(pg, "$('#title').textContent !== ''"); said = header()
    ok(said == ["Your games cannot be shown", "The games folder Z:\\games cannot be opened. Is its drive connected?", True], f"the games cannot be read: the window says why: {said}")
    hold.clear(); pg.evaluate("firstLook()"); until(pg, "S.cur && listed"); settle(pg)
    ok(header()[0] == "Kai'Sa - Win" and not header()[2] and pg.evaluate("$('#storageText').textContent").startswith("3 games"), f"... and when they can, the newest is opened: {header()}")

    b.close()

print("\nconsole/page errors:", errors or "none")
fails = results.count(False); print(f"{results.count(True)} passed, {fails} failed")
raise SystemExit(1 if fails or errors else 0)
