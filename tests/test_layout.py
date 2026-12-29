import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SHOTS, BASE, ffmpeg
FFMPEG = ffmpeg()
from playwright.sync_api import sync_playwright
from web import settle, until, watch
res=[]
MARGINS="""(() => { const r=s=>document.querySelector(s).getBoundingClientRect(), t=r('#tlwrap'), e=r('#evcol');
  return {top: Math.round(r('#gameHead').top), left: Math.round(t.left-r('#side').right), right: Math.round(innerWidth-Math.max(t.right,e.right)),
          bottom: Math.round(innerHeight-Math.max(t.bottom,e.bottom))}; })()"""
def ok(c,m): res.append(c); print(("PASS " if c else "FAIL ")+m)
with sync_playwright() as p:
    b=p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    for W,H in ((1500,1000),(1366,768),(1280,720)):
        pg=watch(b.new_page(viewport={"width":W,"height":H})); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
        pg.goto(BASE + "/"); pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length>5 && document.getElementById('video').readyState>=1"); settle(pg)
        m=pg.evaluate("""(() => { const r=s=>document.querySelector(s).getBoundingClientRect(), mn=document.getElementById('main');
          return {scroll: mn.scrollHeight - mn.clientHeight, evBottom: r('#evwrap').bottom, evH: r('#evwrap').height, stageH: r('#stage').height, stageBottom: r('#stage').bottom, trTop: r('#transport').top, trBottom: r('#transport').bottom, fTop: r('#filters').top, win: innerHeight, vw: r('#video').width, vh: r('#video').height}; })()""")
        ok(m["scroll"]<=0 and m["evBottom"]<=m["win"]+0.5, f"{W}x{H}: nothing goes past the window (main overflow {m['scroll']}, events bottom {m['evBottom']:.0f}/{m['win']})")
        ok(m["evH"]>=100 and m["stageH"]>=150, f"{W}x{H}: video {m['stageH']:.0f}px high, events {m['evH']:.0f}px high")
        ok(abs(m["trTop"]-m["stageBottom"])<12 and m["trBottom"]<=m["fTop"], f"{W}x{H}: Play/Mute/volume sit directly under the video")
        # the Events box beside the video: edges lined up with the video's top, the Play row's bottom and the timeline's right
        # edge, and many events visible at once (that was the point of moving it there)
        e=pg.evaluate("""(() => { const r=s=>document.querySelector(s).getBoundingClientRect(), c=getComputedStyle(document.getElementById('evcol'));
          return {top: r('#evcol').top-r('#stage').top, bottom: r('#evcol').bottom-r('#transport').bottom, right: r('#evcol').right-r('#tlwrap').right,
                  framed: c.borderTopWidth==='1px' && c.backgroundColor!=='rgba(0, 0, 0, 0)', rows: Math.floor(document.getElementById('mlist2').clientHeight/30)}; })()""")
        ok(max(abs(e["top"]),abs(e["bottom"]),abs(e["right"]))<0.5 and e["framed"], f"{W}x{H}: Events is a framed box lined up with the video and the timeline ({e})")
        ok(e["rows"]>=(14 if H>=1000 else 7), f"{W}x{H}: {e['rows']} events visible at once")
        g=pg.evaluate(MARGINS); ok(set(g.values())=={16}, f"{W}x{H}: the same 16px margin around the main area on all four sides (left = from the left column): {g}")
        pg.close()
    pg=watch(b.new_page(viewport={"width":1500,"height":1000})); pg.goto(BASE + "/"); pg.wait_for_function("document.getElementById('video').readyState>=1"); settle(pg)
    corner = pg.evaluate("""(() => { const w=document.getElementById('tlwrap').getBoundingClientRect(), q=s=>document.querySelector(s).getBoundingClientRect(), f=q('#zfit'), o=q('#overview'), r=q('#ruler');
      return {rulerTop: r.top-w.top-1, rulerLeft: r.left-w.left-1, overviewLeft: o.left-w.left-1, overviewRight: w.right-1-o.right, fitRight: w.right-1-f.right, fitBottom: w.bottom-1-f.bottom}; })()""")
    ok(set(corner.values())=={10}, f"the timeline box keeps 10px on every side (top, left, right, bottom): {corner}")
    pg.screenshot(path=str(SHOTS / "layout_timeline_box.png"), clip=pg.locator("#tlwrap").bounding_box())
    w1=pg.evaluate("document.getElementById('btnMute').getBoundingClientRect().width"); x1=pg.evaluate("document.getElementById('vol').getBoundingClientRect().left")
    pg.click("#btnMute"); settle(pg)
    w2=pg.evaluate("document.getElementById('btnMute').getBoundingClientRect().width"); x2=pg.evaluate("document.getElementById('vol').getBoundingClientRect().left")
    h1=pg.evaluate("document.getElementById('btnMute').getBoundingClientRect().height"); hp=pg.evaluate("document.getElementById('btnPlay').getBoundingClientRect().height")
    ok(w1==w2 and x1==x2 and pg.get_attribute("#btnMute","aria-label")=="Unmute" and pg.inner_text("#btnMute").strip()=="" and abs(w1-h1)<0.5 and abs(h1-hp)<0.5,
       f"Mute is a square icon button as tall as Play ({w1:.1f}x{h1:.1f}, Play {hp:.1f}), no text, same size muted or not"); ok(True, f"Mute/Unmute keep the same size ({w1}/{w2}) and nothing shifts ({x1}/{x2})")
    pg.click("#btnMute")
    # icons: one visible icon per button, the right one for the state; Play/Pause never changes size either
    ICON = """(id => [...document.querySelectorAll('#'+id+' svg.bi')].filter(s => getComputedStyle(s).display !== 'none' && getComputedStyle(s).visibility !== 'hidden')
                 .map(s => s.querySelector('use').getAttribute('href') + ':' + Math.round(s.getBoundingClientRect().width)))"""
    ok(pg.evaluate(f"{ICON}('btnMute')") == ["#i-sound:14"] and pg.evaluate(f"{ICON}('btnSettings')") == ["#i-gear:14"],
       f"with sound on, Mute shows the speaker with waves (icon = current state), Settings the gear: {pg.evaluate(f'{ICON}(\"btnMute\")')} {pg.evaluate(f'{ICON}(\"btnSettings\")')}")
    looks = pg.evaluate("""[...document.querySelectorAll('.icbtn svg.bi')].map(s => { const c = getComputedStyle(s);
               return c.backgroundColor + '|' + c.borderTopWidth; })""")
    ok(set(looks) == {"rgba(0, 0, 0, 0)|0px"}, f"button icons have no background or border of their own (they sit on the button's colour): {set(looks)}")
    pg.evaluate("video.pause()"); settle(pg)
    pw1 = pg.evaluate("document.getElementById('btnPlay').getBoundingClientRect().width"); i1 = pg.evaluate(f"{ICON}('btnPlay')"); t1 = pg.inner_text("#btnPlay")
    pg.click("#btnMute"); settle(pg); im = pg.evaluate(f"{ICON}('btnMute')")
    pg.screenshot(path=str(SHOTS / "layout_icons_paused_muted.png"), clip=pg.locator("#transport").bounding_box())
    pg.click("#btnMute")
    pg.evaluate("video.muted = true; video.play()"); settle(pg)
    pw2 = pg.evaluate("document.getElementById('btnPlay').getBoundingClientRect().width"); i2 = pg.evaluate(f"{ICON}('btnPlay')"); t2 = pg.inner_text("#btnPlay")
    pg.screenshot(path=str(SHOTS / "layout_icons_playing.png"), clip=pg.locator("#transport").bounding_box())
    pg.evaluate("video.pause(); video.muted = false"); settle(pg)
    ok(i1 == ["#i-play:12"] and t1 == "Play" and i2 == ["#i-pause:12"] and t2 == "Pause" and im == ["#i-muted:14"] and pw1 == pw2,
       f"icons follow the state (paused {i1} {t1!r}, playing {i2} {t2!r}, muted {im}) and Play/Pause keeps its width ({pw1}/{pw2})")
    pg.screenshot(path=str(SHOTS / "layout_icons_settings.png"), clip=pg.locator("#sidefoot").bounding_box())
    # Play and Settings: icon + word sit dead centre in the button, level with each other, same colour
    off = pg.evaluate("""['#btnPlay', '#btnSettings'].map(sel => { const b = document.querySelector(sel), r = e => e.getBoundingClientRect(),
        seen = [...b.querySelectorAll('svg.bi, .t')].filter(e => getComputedStyle(e).visibility !== 'hidden'), [i, t] = seen.map(r), o = r(b);
        return [Math.abs((i.left - o.left) - (o.right - t.right)), Math.abs((i.top + i.bottom) / 2 - (o.top + o.bottom) / 2),
                Math.abs((t.top + t.bottom) / 2 - (o.top + o.bottom) / 2), getComputedStyle(seen[1]).color === getComputedStyle(b).color]; })""")
    ok(all(x < 0.5 and iy < 0.5 and ty < 1.1 and same for x, iy, ty, same in off), f"Play and Settings: icon and word are centred and the word is not greyed: {off}")
    ok(pg.evaluate("[video.volume, video.muted, document.getElementById('vol').value]")==[1,False,"1"], "default: viewer volume is exactly 100% and unmuted")
    box=pg.locator("#vol").bounding_box(); y=box["y"]+box["height"]/2
    pg.mouse.move(box["x"]+box["width"]/2,y); pg.mouse.down(); pg.mouse.move(box["x"]-60,y,steps=5); pg.mouse.up()
    ok(pg.evaluate("video.volume")==0 and pg.evaluate("video.muted") and pg.evaluate("getComputedStyle(vol).getPropertyValue('--v').trim()")=="0", "dragging fully left gives exactly 0 (muted)")
    pg.screenshot(path=str(SHOTS / "ui_vol0.png"), clip={"x":box["x"]-150,"y":box["y"]-20,"width":400,"height":50})
    # Unmute after dragging to 0 brings back the volume you had before (button and M key)
    pg.mouse.move(box["x"]+5,y); pg.mouse.down(); pg.mouse.move(box["x"]+box["width"]*0.4,y,steps=5); pg.mouse.up()
    before = pg.evaluate("video.volume")
    pg.mouse.move(box["x"]+box["width"]/2,y); pg.mouse.down(); pg.mouse.move(box["x"]-60,y,steps=5); pg.mouse.up()
    ok(pg.evaluate("video.volume")==0 and pg.get_attribute("#btnMute","aria-label")=="Unmute" and pg.evaluate(f"{ICON}('btnMute')")==["#i-muted:14"], f"slider at 0 (was {before:.2f}) shows Unmute")
    pg.click("#btnMute")
    v = pg.evaluate("[video.volume, video.muted, +document.getElementById('vol').value]")
    ok(0.2 < before < 0.6 and abs(v[0]-before) < 0.01 and v[1] is False and abs(v[2]-before) < 0.01 and pg.get_attribute("#btnMute","aria-label")=="Mute" and pg.evaluate(f"{ICON}('btnMute')")==["#i-sound:14"],
       f"Unmute after dragging to 0 restores the previous volume {before:.2f}: {v}")
    pg.mouse.move(box["x"]+box["width"]/2,y); pg.mouse.down(); pg.mouse.move(box["x"]-60,y,steps=5); pg.mouse.up()
    pg.mouse.click(5, 5); pg.keyboard.press("m")
    ok(abs(pg.evaluate("video.volume")-before) < 0.01 and not pg.evaluate("video.muted"), "the M key does the same")
    pg.mouse.move(box["x"]+5,y); pg.mouse.down(); pg.mouse.move(box["x"]+box["width"]+60,y,steps=5); pg.mouse.up()
    ok(pg.evaluate("video.volume")==1 and not pg.evaluate("video.muted"), "dragging fully right gives exactly 100% and unmutes")
    pg.screenshot(path=str(SHOTS / "ui_vol1.png"), clip={"x":box["x"]-150,"y":box["y"]-20,"width":400,"height":50})
    pg.screenshot(path=str(SHOTS / "ui_layout.png"))
    sb = pg.evaluate("['#mlist2', '#glist'].map(s => { const c = getComputedStyle(document.querySelector(s)); return [c.scrollbarWidth, c.scrollbarColor]; })")
    ok(all(w == "thin" and "rgba(0, 0, 0, 0)" in col for w, col in sb), f"Events and History use the thin dark scrollbar, no bright track: {sb}")

    # ---------- tidiness: things that line up, and nothing to press or filter when there is nothing
    pg=watch(b.new_page(viewport={"width":1500,"height":900})); pg.goto(BASE + "/")
    pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length>5 && document.getElementById('video').readyState>=1"); settle(pg)
    pg.add_style_tag(content=".item .acts{display:flex!important}")
    t=pg.evaluate("""(() => { const r=s=>document.querySelector(s).getBoundingClientRect();
        const last=[...document.querySelectorAll('#ruler .tl')].pop().getBoundingClientRect();
        return {foot: r('#tlwrap').bottom - r('#btnSettings').bottom, acts: r('#glist .item .kda').right - r('#glist .item .acts').right, ruler: r('#ruler').right - last.right}; })()""")
    ok(abs(t["foot"])<0.5, f"the Settings button's bottom lines up with the timeline box ({t['foot']:.1f}px off)")
    ok(abs(t["acts"])<0.5, f"a History row's buttons end where its numbers end ({t['acts']:.1f}px off)")
    ok(t["ruler"]>=-0.5, f"the last time on the ruler is not cut off ({t['ruler']:.1f}px to spare)")
    pg.click("#mlist2 .mrow >> nth=1"); pg.hover("#mlist2 .mrow >> nth=1"); pg.click("#mlist2 .mrow >> nth=1 >> [data-cut]"); pg.wait_for_selector("#clipPanel:not([hidden])"); settle(pg)
    cp=pg.evaluate("""(() => { const p=document.getElementById('clipPanel').getBoundingClientRect(), r=s=>document.querySelector(s).getBoundingClientRect();
        return [r('#clipPanel b').left-p.left-1, p.right-1-r('#cpClose').right, r('#cpClose').top-p.top-1, p.bottom-1-r('#cpCreate').bottom]; })()""")
    ok(all(abs(v-10)<0.6 for v in cp), f"the clip panel keeps 10px on every side, like the timeline box: {cp}")
    heads=[]
    for opening in ("document.getElementById('btnSettings').click()", "showKeys()", "(() => { ask('Delete?', 'x'); })()"):
        pg.evaluate(opening); pg.wait_for_selector("dialog[open]"); settle(pg)
        heads.append(pg.evaluate("document.querySelector('dialog[open] .dlg-head').getBoundingClientRect().height"))
        if "btnSettings" in opening:
            s=pg.evaluate("""(() => { const d=document.getElementById('dlgSettings'), x=e=>e.getBoundingClientRect();
                return {rows: [...d.querySelectorAll('#stLimit label.chk')].map(e=>x(e).height), tick: x(d.querySelector('#stAutostart')).left - x(d.querySelector('h3')).left,
                        inks: [...new Set([...d.querySelectorAll('label:not(.st-cap label)')].map(e=>getComputedStyle(e).color))]}; })()""")
            ok(pg.evaluate("(() => { const g=document.querySelector('#dlgSettings .st-grid'); return g.scrollHeight <= g.clientHeight; })()"), "Settings fit a 900px high window without scrolling")
            ok(len(set(s["rows"]))==1 and abs(s["tick"])<0.5 and len(s["inks"])==1, f"Settings: choices are evenly spaced, the tick box is flush with the headings, all options the same colour: {s}")
        if "showKeys" in opening:
            k=pg.evaluate("document.querySelector('#dlgKeys h3').getBoundingClientRect().left - document.getElementById('keysTitle').getBoundingClientRect().left")
            ok(abs(k)<0.5, f"the shortcuts list starts where its title does ({k:.1f}px off)")
            ok(pg.evaluate("!document.querySelector('.dlg-head svg')"), "no pop-up has an icon beside its title")
        pg.evaluate("document.querySelector('dialog[open]').close()")
    ok(len(set(heads))==1, f"every pop-up window has the same height of title bar: {heads}")
    off=lambda ids: pg.evaluate("ids => ids.map(i => document.getElementById(i).disabled)", ids)
    pg.evaluate("S.cur.video = null; unloadVideo(); syncControls()")      # as for a game without a video
    ok(off(["btnPlay","btnMute","vol"])==[True]*3 and off(["zin","zout","zfit"])==[False]*3, "no video: the player's controls are greyed out, the timeline still zooms")
    pg.close()
    pg=watch(b.new_page(viewport={"width":1500,"height":900}))
    pg.route("**/api/games", lambda r: r.fulfill(json=[])); pg.route("**/api/clips", lambda r: r.fulfill(json=[]))
    pg.goto(BASE + "/"); until(pg, "!!document.querySelector('#glist .item.sub')"); settle(pg)
    first=pg.evaluate("""(() => { const see=s=>getComputedStyle(document.querySelector(s)).visibility;
        return {title: document.querySelector('#title').textContent, filters: see('#filters'), playhead: see('#playhead'), row: getComputedStyle(document.querySelector('#glist .item')).cursor,
                off: ['btnPlay','btnMute','vol','zin','zout','zfit'].every(i => document.getElementById(i).disabled)}; })()""")
    ok(first=={"title":"No games yet","filters":"hidden","playhead":"hidden","row":"default","off":True}, f"before the first game: it says so, no empty filter buttons or playhead, controls greyed out, the empty note is not clickable: {first}")
    pg.screenshot(path=str(SHOTS / "layout_first_run.png"))
    pg.close()

    # ---------- small windows: the parts share the room and never lie over each other. Above all once the clip panel is open: it
    # used to push the Show filters over the Play row and the bottom of the video (Dec 2026)
    pg=watch(b.new_page(viewport={"width":1400,"height":900})); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e))); pg.goto(BASE + "/")
    pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length>5 && document.getElementById('video').readyState>=1"); settle(pg)
    # covered: parts that lie over each other; outside: not within the 16px margins; dead: buttons whose middle is under something
    # else; panel: the whole clip panel is in the window; stray: something of an Events list that stepped aside still shows
    LOOK="""(() => { const q=s=>document.querySelector(s), r=s=>q(s).getBoundingClientRect(), seen=e=>e.checkVisibility({visibilityProperty: true}), m=r('#main');
        const names=['#gameHead','#stage','#transport','#evcol','#filters','#tlwrap','#clipPanel'].filter(s => seen(q(s))), covered=[];
        names.forEach((s,i) => names.slice(i+1).forEach(t => { const a=r(s), b=r(t), y=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
          if (y>0.5 && Math.min(a.right,b.right)-Math.max(a.left,b.left)>0.5) covered.push(`${s} and ${t}: ${Math.round(y)}px`); }));
        return {below: q('#main').classList.contains('below'), covered, scrolled: q('#main').scrollTop,
          outside: names.filter(s => r(s).left<m.left+15.5 || r(s).right>m.right-15.5 || r(s).top<15.5 || r(s).bottom>innerHeight-15.5),
          dead: ['#btnPlay','#btnMute','#btnKeys','#tgOthers','#zfit','#cpClose','#cpCreate'].filter(s => { const b=r(s), hit=document.elementFromPoint(b.left+b.width/2, b.top+b.height/2);
            return b.width && !q(s).contains(hit); }),
          panel: seen(q('#clipPanel')) && r('#clipPanel').top>=0 && r('#clipPanel').bottom<=innerHeight,
          stray: !seen(q('#evcol')) && [...q('#evcol').querySelectorAll('*')].some(seen),
          rows: seen(q('#evcol')) ? Math.floor(q('#mlist2').clientHeight/30) : 0, video: Math.round(r('#stage').height),
          places: ['#gameHead','#stage','#transport','#filters','#tlwrap'].map(s => [r(s).left, r(s).top, r(s).width, r(s).height].map(Math.round).join())}; })()"""
    def press_clip(n=1):    # like a person: the mouse goes to the row, its Clip button shows up and is pressed (if it can be reached: nothing is scrolled for it)
        at=lambda sel: pg.evaluate("([s,n]) => { const r=document.querySelectorAll('#mlist2 .mrow')[n].querySelector(s).getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; }", [sel,n])
        pg.mouse.move(*at(".mt")); x,y=at(".cut"); pg.mouse.move(x,y)
        if not pg.evaluate("([x,y]) => { const e=document.elementFromPoint(x,y); return !!e && !!e.closest('.cut'); }", [x,y]): return False
        pg.mouse.down(); pg.mouse.up(); pg.wait_for_selector("#clipPanel:not([hidden])"); settle(pg); return True
    for column, sizes in ((320, ((980,760),(900,700),(980,860),(1280,720),(1280,480),(700,700),(800,560))), (400, ((1100,760),(980,760),(900,700),(860,560),(944,481)))):
        pg.set_viewport_size({"width":1400,"height":900}); settle(pg)      # (the left column, dragged to that width)
        x=pg.evaluate("document.getElementById('side').getBoundingClientRect().right"); pg.mouse.move(x,300); pg.mouse.down(); pg.mouse.move(column,300,steps=3); pg.mouse.up(); settle(pg)
        for W,H in sizes:
            pg.set_viewport_size({"width":W,"height":H}); settle(pg); a=pg.evaluate(LOOK); name=f"{W}x{H}, left column {column}px"
            ok(not a["covered"] and not a["outside"] and not a["dead"], f"{name}: nothing covered, all inside the margins (covered {a['covered']}, outside {a['outside']}, not clickable {a['dead']})")
            if not press_clip(): ok(False, f"{name}: an event's Clip button can be reached with the mouse"); continue
            c=pg.evaluate(LOOK); pg.screenshot(path=str(SHOTS / f"layout_small_{W}x{H}_{column}.png"))
            fits=(W,H)!=(944,481)      # (a quarter of a full HD screen and a wide left column: too low for all of it, so there only the header may go out of view)
            ok(c["panel"] and not c["covered"] and not c["dead"] and not c["stray"] and (not fits or not c["outside"]) and c["below"]==a["below"],
               f"{name}, clip panel open: nothing covered, the whole panel in view, Events stay {'under the timeline' if a['below'] else 'beside the video'} (covered {c['covered']}, outside {c['outside']}, not clickable {c['dead']}; video {a['video']} -> {c['video']}px, events {a['rows']} -> {c['rows']})")
            if a["below"]: ok(c["places"]==a["places"], f"{name}: the panel takes its room from Events, nothing above it moves")
            pg.click("#cpClose"); settle(pg); d=pg.evaluate(LOOK)
            ok(d["places"]==a["places"] and d["rows"]==a["rows"] and not d["scrolled"], f"{name}: closing the panel puts everything back")
    # ... and whatever the size of the window, with the panel closed and open
    bad=[]; grid=[(W,H) for W in (660,800,1000) for H in (420,500,580,660,740,820,940)]
    for W,H in grid:
        pg.set_viewport_size({"width":W,"height":H})
        for state, js in (("closed","closeClip()"),("open","clipFromMarker(S.shown[1])")):
            c=pg.evaluate("async js => { eval(js); for (let i=0; i<3; i++) await new Promise(r => requestAnimationFrame(r)); return " + LOOK + "; }", js)
            if c["covered"] or c["stray"] or (state=="open" and not c["panel"]): bad.append(f"{W}x{H} {state}: {c['covered'] or 'the panel is cut off'}")
    ok(not bad, f"{len(grid)} more windows, 660x420 to 1000x940, panel closed and open: nothing covers anything, the panel is never cut off ({len(bad)} wrong: {bad[:4]})")
    # the games folder cannot be opened: what the window says about it, and above all the button, is inside its box
    # (the page looks for the games again every 10 s: it must not find them meanwhile)
    pg.route("**/api/games", lambda r: r.fulfill(status=503, json={"error": "It cannot be opened.", "folder": {"what": "games", "problem": "drive"}}))
    for problem in ("drive", "folder"):
        pg.evaluate("p => showAway({message: 'The games folder C:\\\\Users\\\\Somebody Else\\\\Videos\\\\voidrec cannot be opened. Is its drive connected?', folder: {what: 'games', problem: p}})", problem); bad=[]
        for W,H in (sizes:=[*grid,(980,760),(1280,720),(1280,480),(944,481),(1440,2560)]):
            pg.set_viewport_size({"width":W,"height":H})
            c=pg.evaluate("""async () => { for (let i=0; i<3; i++) await new Promise(r => requestAnimationFrame(r)); const r=s=>document.querySelector(s).getBoundingClientRect(), a=r('#away'), t=r('#away > div'), k=r('#btnElsewhere');
                return {over: t.top<a.top || t.bottom>a.bottom || t.left<a.left || t.right>a.right, hit: !!document.elementFromPoint(k.left+k.width/2, k.top+k.height/2)?.closest('#btnElsewhere')}; }""")
            if c["over"] or not c["hit"]: bad.append(f"{W}x{H}: {c}")
        ok(not bad, f"the games folder cannot be opened ({problem}): the explanation fits and its button can be clicked in all of {len(sizes)} windows: {bad[:4]}")
    ok(not errs, f"no script errors: {errs}")
    b.close()
print(sum(res),"passed",res.count(False),"failed")

sys.exit(1 if False in res else 0)
