"""Small windows (a quarter of the screen, Windows scaling or page zoom, somebody just making the window small): the parts share the
room, and what has none steps aside as a whole - first the left column (a button in the header shows it), in a very small window
Events too. Nothing is ever cut off at the window's edge, no part lies over another, and nothing flickers while the edge is pulled.
(Events were cut off at the right edge, with their Clip buttons, and below that the header's buttons too, until Dec 2026.)

What a part needs is measured by the page itself (sideLo, vidLo, evLo, mainLo in app.js), so nothing here depends on the PC's fonts.
Parts, so that run_all can run them side by side:
    py test_small.py fit         # many window sizes: everything inside, nothing covered; the clip panel; the games folder missing
    py test_small.py switch      # pulling the window's edge over every point where something steps aside; what is remembered"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SHOTS, BASE
from playwright.sync_api import sync_playwright
from web import settle, until, watch

res, errs = [], []
PARTS = sys.argv[1:] or ["fit", "switch"]


def ok(c, m):
    res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)


# How the window looks. at: what is where ("beside", "below" or "none": Events; "alone": the left column stepped aside);
# covered: parts that lie over each other; sideways / beyond: what is not within the 16px margins at the sides / at the top or bottom;
# dead: buttons whose middle is under something else; panel: the whole clip panel is in the window; stray: something of a part that
# stepped aside still shows, or the button that shows the left column when that is there; cut: History rows need more than they have
LOOK = """(() => { const q=s=>document.querySelector(s), r=s=>q(s).getBoundingClientRect(), seen=e=>!!e && e.checkVisibility({visibilityProperty: true}), m=r('#main'), W=document.documentElement.getBoundingClientRect().width;
    const names=['#gameHead','#stage','#transport','#evcol','#filters','#tlwrap','#clipPanel'].filter(s => seen(q(s))), covered=[], side=seen(q('#side')), ev=seen(q('#evcol'));
    names.forEach((s,i) => names.slice(i+1).forEach(t => { const a=r(s), b=r(t), y=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
      if (y>0.5 && Math.min(a.right,b.right)-Math.max(a.left,b.left)>0.5) covered.push(`${s} and ${t}: ${Math.round(y)}px`); }));
    if (side && r('#side').right > m.left+0.5) covered.push('the left column and the main area');
    const inside=['#btnSide','#btnFolder','#btnDelete','#btnPlay','#btnAction','.speedval','#btnFull','#btnKeys','#tgOthers','#zout','#zfit','#cpClose','#cpName','#cpQuality','#cpCreate','#meta'].filter(s => seen(q(s)) && r(s).width);
    return {at: (side ? '' : 'alone ') + (!ev ? 'none' : q('#main').classList.contains('below') ? 'below' : 'beside'), covered, scrolled: q('#main').scrollTop,
      sideways: [...names, ...inside].filter(s => r(s).left<(side ? r('#side').right : 0)+15.5 || r(s).right>W-15.5),
      beyond: names.filter(s => r(s).top<15.5 || r(s).bottom>innerHeight-15.5),
      dead: ['#btnSide','#btnPlay','#btnMute','#btnAction','.speedval','#btnFull','#btnKeys','#tgOthers','#zfit','#cpClose','#cpCreate'].filter(s => q(s)).filter(s => { const b=r(s), hit=document.elementFromPoint(b.left+b.width/2, b.top+b.height/2);
        return b.width && !q(s).contains(hit); }),
      panel: seen(q('#clipPanel')) && r('#clipPanel').top>=0 && r('#clipPanel').bottom<=innerHeight,
      stray: [['#evcol',ev],['#side',side]].filter(([s,on]) => !on && [...q(s).querySelectorAll('*')].some(seen)).map(([s]) => s).concat(seen(q('#btnSide'))===side ? ['#btnSide'] : []),
      cut: side && r('#side').width < sideLo-0.5, bars: document.documentElement.scrollWidth>innerWidth || q('#main').scrollWidth>q('#main').clientWidth+0.5,
      row: playRow(),
      rows: ev ? Math.floor(q('#mlist2').clientHeight/30) : 0, video: Math.round(r('#stage').height),
      places: ['#gameHead','#stage','#transport','#filters','#tlwrap'].map(s => [r(s).left, r(s).top, r(s).width, r(s).height].map(Math.round).join())}; })()"""
# the Play row: what is squeezed, cut off or gave way too early. The speed's slider folds up first (its value is a button then), "Only the action"
# gives up its words, then the volume gets shorter, Play gives up its word (and the gaps go from 8 to 6px), and last the speed's value is
# not there - or, at another speed than 1x, in place of the volume. Each only when it must, and everything else is there at every width
ROW = """window.playRow = () => { const t = document.querySelector('#transport'), w = e => e.getBoundingClientRect().width, words = id => !!document.querySelector(id + ' .t').getClientRects().length, bad = [];
    const all = [...t.children].filter(e => e.id !== 'fsTime' && e.getClientRects().length).sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);         // (that one is only there in full screen)
    const v = document.querySelector('#vol'), vol = w(v), spare = w(t.querySelector('.grow')), act = words('#btnAction'), play = words('#btnPlay'), value = words('.speedval'), slides = !!document.querySelector('#speed input').getClientRects().length;
    all.forEach((e, i) => { const r = e.getBoundingClientRect(), n = all[i + 1]?.getBoundingClientRect(), gap = play ? 8 : all[i + 1]?.matches('.grow') ? 0 : 6; if (n && Math.abs(n.left - r.right - gap) > 0.5) bad.push(`${e.id}: ${Math.round(n.left - r.right)}px to the next`); if (e.matches('.btn') && (e.scrollWidth > e.clientWidth + 1 || r.width < 23.9)) bad.push(`${e.id} is squeezed`); });
    if (vol ? vol < (play ? 49.9 : 46.9) : speed.now === 1 || play) bad.push('the volume is too short'); if (act && vol < 119.9) bad.push('the volume before the words'); if (!play && act) bad.push('Play before the words'); if (slides && !act) bad.push('the words before the slider');
    if (!value && (play || speed.now !== 1)) bad.push('the speed is not there'); if (value && Math.abs(w(document.querySelector('.speedval')) - 47) > 0.1) bad.push('its value is squeezed'); if (slides && w(document.querySelector('#speed input')) < 119.9) bad.push('its slider is squeezed');
    if (act && !slides && spare > 165 + 8) bad.push(`no slider, with ${Math.round(spare)}px to spare`); if (!act && spare > 130) bad.push(`no words, with ${Math.round(spare)}px to spare`); if (!play && value && vol > 50 + 43 + 6 * 2 + 8 + 0.5) bad.push('Play without its word, with room for it'); if (!(value && vol) && w(t) > 197 + 6 + 47 + 0.5) bad.push('something is gone, with room for it');
    return bad; }"""
wrong = lambda c: c["row"] or c["covered"] or c["sideways"] or [f"{s} shows" for s in c["stray"]] or (c["cut"] and "History rows are cut") or (c["bars"] and "wider than the window")
# the size, then (two pictures later) what `js` finds; `act` is done in between
SIZED = "async ([act, js]) => { const frame = () => new Promise(r => requestAnimationFrame(r)); await frame(); await frame(); if (act) { eval(act); await frame(); await frame(); } return eval(js); }"


def sized(pg, w, h, act="", js=LOOK):
    pg.set_viewport_size({"width": w, "height": h})
    return pg.evaluate(SIZED, [act, js])


def wide(route):      # a History row as wide as real ones get: the fake library's are narrower than anybody's
    r = route.fetch(); g = r.json()
    g[0].update(bestLabel="Penta Kill", bestTier=5, pentas=2, champion="Aurelion Sol", kda="28/14/31", mode="ARAM Mayhem"); route.fulfill(response=r, json=g)


def opened(b, wide_row=False, width=1400, height=900):
    pg = watch(b.new_page(viewport={"width": width, "height": height})); pg.on("pageerror", lambda e: errs.append(str(e)))
    if wide_row: pg.route("**/api/games", wide)
    pg.add_init_script(ROW)
    pg.goto(BASE + "/"); pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length>5 && document.getElementById('video').readyState>=1"); settle(pg)
    pg.evaluate("addEventListener('error', e => { (window.__said = window.__said || []).push(e.message); })")      # (also what is no exception: a size observer that never comes to rest)
    return pg


def drag_side(pg, to):
    x = pg.evaluate("document.getElementById('side').getBoundingClientRect().right"); pg.mouse.move(x, 300); pg.mouse.down(); pg.mouse.move(to, 300, steps=3); pg.mouse.up(); settle(pg)


def fit(b):
    # ---------- above all once the clip panel is open: it used to push the Show filters over the Play row and the bottom of the video
    pg = opened(b)

    def press_clip(n=1):    # like a person: the mouse goes to the row, its Clip button shows up and is pressed (if it can be reached: nothing is scrolled for it)
        at = lambda sel: pg.evaluate("([s,n]) => { const r=document.querySelectorAll('#mlist2 .mrow')[n].querySelector(s).getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; }", [sel, n])
        pg.mouse.move(*at(".mt")); x, y = at(".cut"); pg.mouse.move(x, y)
        if not pg.evaluate("([x,y]) => { const e=document.elementFromPoint(x,y); return !!e && !!e.closest('.cut'); }", [x, y]): return False
        pg.mouse.down(); pg.mouse.up(); pg.wait_for_selector("#clipPanel:not([hidden])"); settle(pg); return True
    for column, sizes in ((320, ((980, 760), (900, 700), (980, 860), (1280, 720), (1280, 480), (700, 700), (800, 560))), (400, ((1100, 760), (980, 760), (900, 700), (860, 560), (944, 481)))):
        pg.set_viewport_size({"width": 1400, "height": 900}); settle(pg); drag_side(pg, column)
        for W, H in sizes:
            pg.set_viewport_size({"width": W, "height": H}); settle(pg); a = pg.evaluate(LOOK); name = f"{W}x{H}, left column {column}px"
            ok(not wrong(a) and not a["beyond"] and not a["dead"] and not a["at"].endswith("none"), f"{name}: Events {a['at']}, nothing covered, all inside the margins ({wrong(a)}, {a['beyond']}, not clickable {a['dead']})")
            if not press_clip(): ok(False, f"{name}: an event's Clip button can be reached with the mouse"); continue
            c = pg.evaluate(LOOK); pg.screenshot(path=str(SHOTS / f"small_clip_{W}x{H}_{column}.png"))
            fits = (W, H) != (944, 481)      # (a quarter of a full HD screen and a wide left column: too low for all of it, so there only the header may go out of view)
            ok(c["panel"] and not wrong(c) and not c["dead"] and (not fits or not c["beyond"]) and ("none" in c["at"] or c["at"] == a["at"]),
               f"{name}, clip panel open: nothing covered, the whole panel in view, Events stay {a['at']} (now {c['at']}; {wrong(c)}, {c['beyond']}, not clickable {c['dead']}; video {a['video']} -> {c['video']}px, events {a['rows']} -> {c['rows']})")
            if a["at"] == "below": ok(c["places"] == a["places"], f"{name}: the panel takes its room from Events, nothing above it moves")
            pg.click("#cpClose"); settle(pg); d = pg.evaluate(LOOK)
            ok(d["places"] == a["places"] and d["rows"] == a["rows"] and not d["scrolled"], f"{name}: closing the panel puts everything back")
    pg.close()

    # ---------- ... and whatever the size of the window, with the panel closed and open, and with a History row as wide as real ones
    grid = [(W, H) for W in (312, 340, 470, 490, 600, 640, 700, 800, 850, 1000) for H in (400, 440, 500, 580, 640, 740, 940)]
    for rows, grid in (("the fake library's rows", [(W, H) for W in (312, 470, 550, 580, 680, 760, 780, 900) for H in (400, 560, 640, 800)]), ("one wide row", grid)):
        pg = opened(b, rows == "one wide row"); pg.evaluate("v => setSpeed(v)", 0.25 if rows == "one wide row" else 1); bad, gone, seen = [], [], set(); need, alone = pg.evaluate("[sideLo + 32 + vidLo + 14 + evLo, 32 + vidLo + 14 + evLo]")
        for W, H in grid:
            for state, js in (("closed", "closeClip()"), ("open", "clipFromMarker(S.shown[1])")):
                c = sized(pg, W, H, js); w = wrong(c)
                if state == "closed":
                    seen.add(c["at"]); w = w or c["beyond"] or c["dead"]
                    if ("alone" in c["at"] and W >= need + 4) or ("none" in c["at"] and (W >= alone + 4 or H > 590)): gone.append(f"{W}x{H}: {c['at']}")
                elif not c["panel"]: w = w or "the panel is cut off"
                if w: bad.append(f"{W}x{H} {state}: {w}")
        ok(not bad, f"{rows} (left column at least {pg.evaluate('sideLo')}px): in {len(grid)} windows from 312x400 to 1000x940, panel closed and open, nothing is cut off or covered ({len(bad)} wrong: {bad[:4]})")
        ok(not gone and seen == {"beside", "below", "alone beside", "alone below", "alone none"}, f"... and nothing is gone that has room: the left column from {need}px on, Events from {alone}px on or in a tall window ({gone[:3]}); all five arrangements were there: {sorted(seen)}")
        ok(not pg.evaluate("window.__said"), f"... and no size observer goes round in circles: {pg.evaluate('window.__said')}")
        if rows == "one wide row":
            for W, H, want in ((850, 480, "beside"), (800, 480, "alone beside"), (800, 640, "below"), (755, 385, "alone beside"), (600, 640, "alone beside"), (460, 480, "alone none"), (400, 720, "alone below")):
                a = sized(pg, W, H, "closeClip()"); pg.screenshot(path=str(SHOTS / f"small_{W}x{H}.png")); ok(a["at"] == want, f"{W}x{H}: Events {a['at']}, video {a['video']}px high (should be: {want})")
        pg.close()

    # ---------- the smaller things in a narrow window
    pg = opened(b, True); bad = []
    for W, H in ((640, 700), (340, 480), (312, 440)):
        a = sized(pg, W, H, js="(() => { const w=s=>document.querySelector(s).getBoundingClientRect().width; return [w('#title'), w('#zout'), w('#zin'), document.querySelector('#tlwrap').offsetHeight]; })()")
        pg.hover("#clock"); tips = pg.evaluate("['#title','#clock'].map(s => { const e=document.querySelector(s); return e.scrollWidth>e.clientWidth && e.title===e.textContent; })"); ok(tips == [True, True], f"{W}x{H}: the name and the clock are cut off, and whole in their tooltips ({tips})")
        ok(a[0] >= 50 and a[1:3] == [24, 24], f"{W}x{H}: the start of the game's name can be read ({a[0]:.0f}px), the zoom buttons are not squeezed ({a[1]:.0f}, {a[2]:.0f}px)")
        bad.append(a[3]); m = pg.locator("#lanes .mk.sp").first.bounding_box(); pg.mouse.move(m["x"] + m["width"] / 2, m["y"] + 5); settle(pg)
        t = pg.evaluate("(() => { const a=document.querySelector('#tip').getBoundingClientRect(), b=document.querySelector('#tlwrap').getBoundingClientRect(); return [a.width, a.left-b.left, b.right-a.right]; })()")
        ok(t[0] > 50 and t[1] >= 0 and t[2] >= 0, f"{W}x{H}: the note on a multikill is inside the timeline's box ({t[0]:.0f}px wide, {t[1]:.0f} and {t[2]:.0f}px from its edges)"); pg.mouse.move(1, 1)
    ok(len(set(bad)) == 1, f"the timeline's box is always equally high, however long the time in its corner gets: {bad}")
    pg.evaluate("toast('A message that is long enough to need more than one line in a window as narrow as this one', true); clearTimeout(toastTimer)"); settle(pg)
    t = pg.evaluate("(() => { const r=document.querySelector('#toast').getBoundingClientRect(); return [r.left, innerWidth-r.right]; })()"); ok(min(t) >= 15.5, f"a message keeps its distance from both edges: {t}")
    x = pg.evaluate("(() => { const r=document.querySelector('#toast .x').getBoundingClientRect(), t=document.querySelector('#toast').getBoundingClientRect(); return [t.right-r.right, r.width, r.height]; })()"); pg.click("#toast .x"); ok(6 < x[0] < 12 and x[1:] == [22, 22] and not pg.is_visible("#toast"), f"... and its x is whole, at its right end, and takes it away: {x}")
    pg.close()

    # ---------- the games folder cannot be opened: what the window says about it, and above all the button, is inside its box
    # (the page looks for the games again every 10 s: it must not find them meanwhile)
    pg = opened(b)
    pg.route("**/api/games", lambda r: r.fulfill(status=503, json={"error": "It cannot be opened.", "folder": {"what": "games", "problem": "drive"}}))
    for problem, folder in (("drive", "C:\\\\Users\\\\Somebody Else\\\\Videos\\\\voidrec"), ("folder", "D:\\\\Recordings\\\\LeagueOfLegends\\\\Voidrec\\\\WithoutASingleSpace")):
        pg.evaluate("([p, f]) => showAway({message: `The games folder ${f} cannot be opened. Is its drive connected?`, folder: {what: 'games', problem: p}})", [problem, folder.replace("\\\\", "\\")]); bad = []
        # (a name of four lines leaves the box no room in the lowest of the narrow windows)
        sizes = [*[(w, h) for w, h in grid[::2] if h > 400 or problem == "drive"], (660, 420), (980, 760), (1280, 720), (1280, 480), (944, 481), (1440, 2560)]
        for W, H in sizes:
            c = sized(pg, W, H, js="""(() => { const r=s=>document.querySelector(s).getBoundingClientRect(), a=r('#away'), t=r('#away > div'), k=r('#btnElsewhere');
                return {over: t.top<a.top || t.bottom>a.bottom || t.left<a.left || t.right>a.right, hit: !!document.elementFromPoint(k.left+k.width/2, k.top+k.height/2)?.closest('#btnElsewhere'), look: """ + LOOK + "}; })()")
            if c["over"] or not c["hit"] or wrong(c["look"]): bad.append(f"{W}x{H}: {c['over']}, {c['hit']}, {wrong(c['look'])}")
        ok(not bad, f"the games folder cannot be opened ({problem}): the explanation fits and its button can be clicked in all of {len(sizes)} windows: {bad[:4]}")
    pg.close()


def switch(b):
    # ---------- the Play row, a pixel at a time: what gives way does so once, in its order, and never too early; whatever the speed, and as narrow
    pg = opened(b); pg.add_style_tag(content="#main #vidcol { flex: none; width: var(--row-is, 710px) }")
    for v in (1, 0.25):
        low, looks = pg.evaluate("""v => { setSpeed(v); measureEv(); const t = document.querySelector('#transport'), looks = []; for (let w = 720; w >= 197; w--) { t.parentNode.parentNode.style.setProperty('--row-is', w + 'px'); fitPlayer(); looks.push([w, t.className.replace('paced', '').trim(), playRow()]); }
            t.parentNode.parentNode.style.removeProperty('--row-is'); fitPlayer(); return [vidLo, looks]; }""", v)
        turns = [f"{x[1].split(' ')[-1] or 'all'} at {x[0]}" for i, x in enumerate(looks) if not i or x[1] != looks[i - 1][1]]; bad = [(x[0], x[2]) for x in looks if x[2]]
        ok(low == 197 and [t.split(" ")[0] for t in turns] == ["all", "snug", "tight", "tighter", "tightest"] and not bad, f"the Play row from 720 to {low}px, at {v}x: {turns}; {len(bad)} wrong pictures {bad[:2]}")
    pg.close()

    # ---------- the window's edge is pulled over every point where something steps aside, two pixels at a time, there and back: it
    # switches once each way, and every picture on the way is right. And a hand that trembles right there switches nothing back.
    # (low: too low for Events under the timeline)
    for rows, side in ((True, None), (True, 500), (False, None)):
        pg = opened(b, rows)
        if side: pg.evaluate("w => { prefs.sideW = w; dispatchEvent(new Event('resize')); }", side)
        lo, both, main = pg.evaluate("[sideLo, sideLo + 32 + vidLo + 14 + evLo, sideLo + 32 + (typeof mainLo === 'undefined' ? 240 : mainLo)]"); alone = both - lo
        name = f"{'a wide' if rows else 'the usual'} History row{f', left column {side}px' if side else ''}"
        pulls = [("the left column, a low window", "w", both, 480, 2)]
        if not side: pulls += [("the left column, a tall window", "w", main, 720, 2)]
        if rows and not side: pulls += [("Events, a low window", "w", alone, 480, 2), ("Events, a very narrow window", "h", 571, 400, 2), ("a window made lower", "h", 571, both - 60, 2)]
        for what, axis, at, other, step in pulls:
            size = (lambda v: (v, other)) if axis == "w" else (lambda v: (other, v))
            seqs, bad, turn, down = [], [], None, range(at + 8 * step, at - 9 * step, -step); sized(pg, *size(down[0]))
            for way in (down, down[::-1]):
                seq = []
                for v in way:
                    c = sized(pg, *size(v)); seq.append(c["at"])
                    if len(set(seq)) == 2 and turn is None: turn = v
                    if wrong(c): bad.append(f"{size(v)}: {wrong(c)}")
                seqs.append([s for i, s in enumerate(seq) if not i or s != seq[i - 1]])
            ok(all(len(s) == 2 for s in seqs) and seqs[0] == seqs[1][::-1] and not bad, f"{name}, {what} ({turn}px {'wide' if axis == 'w' else 'high'}): {' -> '.join(seqs[0])}, and back {' -> '.join(seqs[1])}; {len(bad)} wrong pictures {bad[:2]}")
            v = (turn or at) + step; first = sized(pg, *size(v))["at"]
            while v > at - 9 * step and (now := sized(pg, *size(v))["at"]) == first: v -= 1
            flips = [sized(pg, *size(v + d))["at"] for d in (1, 0, 1, -1, 1, 0)]; ok(set(flips) == {now} and now != first, f"... a trembling hand at {v}: it stays {now} ({flips})")
        pg.close()
    # ... also where the Show filters go from one line to two: that takes 30px of the height, and switched Events on and off
    pg = opened(b, True); lines = "document.getElementById('filters').offsetHeight"
    W = next((w for w in range(560, 400, -2) if sized(pg, w, 700, js=lines) > sized(pg, w + 2, 700, js=lines)), 0); ok(W, f"the filters wrap once more at {W}px")
    bad = []
    for H in range(527, 611, 8):
        sized(pg, W + 40, 700); sized(pg, W + 2, H); seen = [sized(pg, W + d, H)["at"] for d in (-2, 2, -2, 2, -2, 2)]
        if len(set(seen)) > 1: bad.append(f"{H}px high: {seen}")
    ok(not bad, f"... there and back over that width: nothing is switched on and off: {bad[:2]}")
    # ... and while the clip panel is open, under the timeline
    pg.set_viewport_size({"width": 760, "height": 1000}); pg.evaluate("clipFromMarker(S.shown[1])"); settle(pg); seen = [sized(pg, 760, h)["at"] for h in range(960, 700, -10)]
    runs = [s for i, s in enumerate(seen) if not i or s != seen[i - 1]]; at = 960 - 10 * seen.index("none") if "none" in seen else 0
    flips = [sized(pg, 760, at + d)["at"] for d in (0, 1, -1, 2, 0, 1)]; ok(runs == ["below", "none"] and set(flips) == {"none"}, f"the clip panel is open, the window made lower: Events {' -> '.join(runs)} at {at}px, and a trembling hand does not bring them back ({flips})")
    pg.close()

    # ---------- what the user chose survives a small window
    pg = opened(b, True, height=860); W = lambda s: round(pg.evaluate("s => document.querySelector(s).getBoundingClientRect().width", s)); lo, both = pg.evaluate("[sideLo, sideLo + 32 + vidLo + 14 + evLo]")
    drag_side(pg, 430); e = pg.locator("#evSplit").bounding_box(); pg.mouse.move(e["x"] + 7, 300); pg.mouse.down(); pg.mouse.move(e["x"] - 53, 300, steps=3); pg.mouse.up(); settle(pg)
    pg.evaluate("(() => { const l=document.getElementById('glist'), r=l.firstElementChild; for (let i=0; i<30; i++) l.appendChild(r.cloneNode(true)); l.scrollTop = 300; })()"); pg.evaluate("refreshLists = async () => {}")      # (a long History, scrolled down)
    chosen = [W("#side"), W("#evcol")]; asked = pg.evaluate("[evStart, sideLo]"); ok(chosen[0] == 430 and chosen[1] > asked[0] + 50, f"both columns dragged to a width of the user's own: {chosen}")
    pg.set_viewport_size({"width": both + 8, "height": 480}); settle(pg); small = [W("#side"), W("#evcol")]
    x = pg.evaluate("document.getElementById('side').getBoundingClientRect().right"); pg.mouse.click(x, 300); pg.mouse.move(x, 300); pg.mouse.down(); pg.mouse.move(x + 90, 300, steps=3); pg.mouse.up()       # (there is no room to drag it further)
    e = pg.locator("#evSplit").bounding_box(); y = e["y"] + e["height"] / 2; pg.mouse.click(e["x"] + 7, y); pg.mouse.move(e["x"] + 7, y); pg.mouse.down(); pg.mouse.move(e["x"] - 60, y, steps=3); pg.mouse.up()
    pg.focus("#evSplit"); pg.keyboard.press("ArrowLeft"); pg.focus("#sideSplit"); pg.keyboard.press("ArrowRight"); settle(pg)
    ok([W("#side"), W("#evcol")] == small and small[0] <= lo + 8 and not wrong(pg.evaluate(LOOK)), f"a small window: both are as narrow as they can be ({small}), and pulling at their handles changes nothing")
    for w, h, want in ((both - 40, 480, "alone beside"), (460, 480, "alone none")):
        a = sized(pg, w, h); ok(a["at"] == want and not wrong(a), f"{w}x{h}: {a['at']}, nothing cut off ({wrong(a)})")
        ok(pg.evaluate("gone => { for (let x=2; x<innerWidth; x+=9) for (let y=2; y<innerHeight; y+=9) { const e=document.elementFromPoint(x,y); if (e && e.closest(gone)) return false; } return true; }", "#side, #sideSplit" + (", #evcol, #evSplit" if "none" in want else "")), "... and what stepped aside catches no click")
    pg.set_viewport_size({"width": 1400, "height": 860}); settle(pg)
    ok([W("#side"), W("#evcol")] == chosen, f"large again: both are as wide as they were chosen, {[W('#side'), W('#evcol')]}")
    ok(pg.evaluate("document.getElementById('glist').scrollTop") == 300, "... and History is still scrolled to where it was")
    sized(pg, both - 40, 480); a = sized(pg, both + 60, 480); ok(a["at"] == "beside", f"... and it is back as soon as it fits at its narrowest, not only when there is room for all of it ({a['at']} at {both + 60}px)")

    # ---------- the left column is a click away: the header's first button shows it over the main area
    pg.close(); pg = opened(b, True); other = "2026-12-05_20-10-00_Zed"; pg.evaluate("video.pause()")
    side = lambda: pg.evaluate("""(() => { const s=document.querySelector('#side'), r=s.getBoundingClientRect(), at=(x,y)=>document.elementFromPoint(x,y), row=document.querySelector('#glist .item .kda').getBoundingClientRect();
        return {shown: s.checkVisibility({visibilityProperty: true}), whole: r.left===0 && r.top===0 && Math.round(r.bottom)===innerHeight && r.width>=sideLo && row.right<r.right && s.contains(at(row.left+3,row.top+5)), beside: at(innerWidth-20,innerHeight/2)?.id, focus: document.activeElement.id || document.activeElement.dataset.tab || ''}; })()""")
    for w, h in ((480, 420), (both - 40, 480)):
        a = sized(pg, w, h); pg.click("#btnSide"); settle(pg); c = side(); pg.screenshot(path=str(SHOTS / f"small_side_{w}x{h}.png"))
        ok("alone" in a["at"] and c["shown"] and c["whole"] and c["beside"] == "shade", f"{w}x{h}: the button shows the left column, whole rows and all, and what is beside it is dark: {c}")
        pg.mouse.click(w - 20, h / 2); settle(pg); ok(not side()["shown"] and pg.evaluate("video.paused") and not wrong(pg.evaluate(LOOK)), "... a click beside it closes it, and does nothing else")
    pg.click("#btnSide"); pg.click(f"#glist .item[data-id='{other}'] .champ"); until(pg, f"S.cur && S.cur.id === '{other}'"); settle(pg); ok(not side()["shown"] and pg.inner_text("#title").startswith("Zed"), "a game chosen there opens, and the column is gone again")
    pg.click("#btnSide"); pg.click("#btnSettings"); pg.wait_for_selector("#dlgSettings[open]"); settle(pg); pg.keyboard.press("Escape"); until(pg, "!document.querySelector('dialog[open]')"); still = side()["shown"]; pg.keyboard.press("Escape"); settle(pg)
    ok(still and not side()["shown"], "Settings open from there; Esc closes them, and once more the column")
    pg.click("#btnSide"); pg.click("#tabs [data-tab=clips]"); settle(pg); ok(pg.is_visible("#clist") and side()["shown"], "the Clips tab, too")
    pg.click("#tabs [data-tab=games]"); until(pg, "document.activeElement === document.body"); pg.keyboard.press("Escape")       # (a clicked button lets go of the focus a moment later)
    pg.keyboard.press("Tab"); pg.focus("#btnSide"); pg.keyboard.press("Enter"); settle(pg); c = side(); pg.keyboard.press("Escape"); settle(pg); ok(c["shown"] and c["focus"] == "games" and side()["focus"] == "btnSide", f"with the keyboard: Enter goes into it ({c['focus']}), Esc back to the button ({side()['focus']})")
    pg.click("#btnSide"); settle(pg); a = sized(pg, 1200, 700); b2 = sized(pg, 480, 420); ok(a["at"] == "beside" and not wrong(a) and b2["at"] == "alone beside" and not wrong(b2), f"the window made wide while it is open: everything is as always ({wrong(a)}), and it is not open when the window is narrow again ({wrong(b2)})")

    # ---------- the keys work without the list of events, and it is right again when it is back
    pg.close(); pg = opened(b, True); a = sized(pg, 440, 480); pg.evaluate("video.pause()"); pos = lambda: pg.evaluate("[video.currentTime, S.activeIdx, $('#clipPanel').hidden]")
    ok(a["at"] == "alone none", "440x480: Events have stepped aside")
    pg.evaluate("video.muted = true"); t0 = pos()[0]; pg.keyboard.press("n"); settle(pg); pg.keyboard.press("n"); settle(pg); t1 = pos()[0]; pg.keyboard.press("p"); settle(pg); pg.evaluate("video.pause()"); t2 = pos()[0]
    ok(t1 > t0 + 0.5 and t2 < t1, f"N and P go to the next and the previous event ({t0:.1f} -> {t1:.1f} -> {t2:.1f} s)")
    pg.evaluate("video.currentTime = 9.5 + S.cur.video.offset"); settle(pg); until(pg, "S.activeIdx > 3"); k = pos()[1]
    pg.keyboard.press("c"); settle(pg); c = pg.evaluate(LOOK); ok(k > 3 and not pos()[2] and c["panel"] and not wrong(c), f"C clips the event the video has reached (number {k}), and the whole panel is there ({wrong(c)})")
    pg.click("#cpClose"); pg.keyboard.press("i"); settle(pg); ok(not pos()[2], "I starts a clip here"); pg.evaluate("video.currentTime += 2"); settle(pg); pg.keyboard.press("o"); settle(pg)
    ok(1.9 < pg.evaluate("S.clip.b - S.clip.a") < 2.1, f"... and O ends it: {pg.evaluate('S.clip.b - S.clip.a'):.2f} s"); pg.click("#cpClose")
    r = sized(pg, both + 200, 440, js="(() => { const l=document.getElementById('mlist2').getBoundingClientRect(), n=document.querySelector('#mlist2 .now')?.getBoundingClientRect(); return n && [n.top>=l.top-1, n.bottom<=l.bottom+1]; })()")
    ok(r == [True, True], f"a wider window: the list is back, at once with the current event in view ({r})")
    pg.close()


with sync_playwright() as p:
    # (pictures as fast as the PC makes them, not 60 a second: thousands are looked at, and nothing here depends on time)
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--disable-frame-rate-limit", "--disable-gpu-vsync"])
    if "fit" in PARTS: fit(b)
    if "switch" in PARTS: switch(b)
    b.close()
ok(not errs, f"no script errors: {errs}")
print(sum(res), "passed", res.count(False), "failed")
sys.exit(1 if False in res else 0)
