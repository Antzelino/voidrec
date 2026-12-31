"""The clip window: as big as the window allows in the clip's own shape, in its final place at once; Voidrec's own player in it (the strip with the
game's events, the buttons, the keys, full screen); the next and the previous clip; "Show in game"; and what happens when a clip, its game or its
folder is not there any more. (Renaming: test_names.py too. The clips' marks on the timeline, which open it: test_marks.py.)
Real clicks and keys, in Edge, which Voidrec's own window is made of.

    py test_clipwindow.py window      # its size and shape, what is where, other clips, Show in game
    py test_clipwindow.py player      # the strip, the buttons, the keys, the speed
    py test_clipwindow.py full        # full screen, also over a game's
    py test_clipwindow.py trouble     # what is gone, damaged, moved or refused"""
import json
import subprocess
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASE, DESKTOP_LOG, NO_DRIVE, PROJ, SHOTS, ffmpeg
from playwright.sync_api import sync_playwright
from web import settle, until, watch

res, errs = [], []
PARTS = sys.argv[1:] or ["window", "player", "full", "trouble"]


def ok(c, m):
    res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)


# ---------------------------------------------------------------- clips of the fixture's games (game second 0 is 4.435 s into the video)
records, clipdb, clipdir = PROJ / "library" / "games", PROJ / "library" / "clips", PROJ / "games" / "clips"
KAI = next(records.glob("*_KaiSa.json")).stem; ZED, AHRI = "2026-12-05_20-10-00_Zed", "2026-12-06_21-30-00_Ahri"
clipdb.mkdir(parents=True, exist_ok=True); clipdir.mkdir(exist_ok=True)
LONG = "Penta Kill on the bridge, with a name that is so long that it does not fit into the title of its window or into a row of the list"
file = lambda cid: clipdb / f"{cid}.json"


def clip(cid, name, game, start, seconds, size, champion, day):
    """(as an older version made it: without its picture size and fps in its record)"""
    f = clipdir / f"{name}.mp4"
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(seconds), "-c:v", "libx264",
                    "-preset", "ultrafast", "-crf", "40", "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(f)], check=True, stdin=subprocess.DEVNULL)
    file(cid).write_text(json.dumps({"id": cid, "name": name, "file": f.name, "gameId": game, "champion": champion, "createdAt": f"2026-12-{day}T10:00:00", "videoStart": start, "videoEnd": start + seconds,
                                     "duration": float(seconds), "quality": "balanced", "bytes": f.stat().st_size}), encoding="utf-8")


clip("wide", LONG, KAI, 5.435, 7, "640x360", "Kai'Sa", 20)                 # game second 1 to 8: the penta (2 to 6), an assist, a kill, my death
clip("tall", "Portrait", "2020-01-01_00-00-00_Lux", 5, 4, "360x640", "Lux", 19)            # (its game is gone)
clip("old", "Old screen", ZED, 9.435, 4, "480x360", "Zed", 18)
clip("last", "Zed again", ZED, 12.435, 5, "640x360", "Zed", 17)

# the window and what is in it: does any of it stick out or lie under something else? how big is the picture, and could it be bigger?
LOOK = """() => { const r = s => $(s).getBoundingClientRect(), d = r('#dlgClip'), st = r('#dcStage'), W = document.documentElement.clientWidth, H = document.documentElement.clientHeight, room = Math.min(24, Math.max(8, 0.03 * Math.min(innerWidth, innerHeight)));
  const seen = [...dlgClip.querySelectorAll('button, input, .strip-in, #dcTime')].filter(e => e.getClientRects().length), wrong = [], shape = clipVideo.videoWidth / clipVideo.videoHeight, rest = d.height - st.height;
  for (const e of seen) { const b = e.getBoundingClientRect(), at = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); if (b.left < d.left || b.right > d.right || b.top < d.top || b.bottom > d.bottom || !e.contains(at) && !e.disabled) wrong.push(e.id || e.className); }
  if (dlgClip.scrollHeight > dlgClip.clientHeight || dlgClip.scrollWidth > dlgClip.clientWidth) wrong.push('scrollbar');
  if (d.left < room - 1 || d.top < room - 1 || W - d.right < room - 1 || H - d.bottom < room - 1) wrong.push('margin');
  return {wrong, n: seen.length, pic: Math.min(st.width, st.height * shape), best: Math.min(W - 2 * room - 2, (H - 2 * room - rest) * shape), size: [d.width, d.height].map(Math.round), title: $('#dcTitle').textContent, meta: $('#dcMeta').textContent,
    time: $('#dcTime').textContent, at: clipVideo.currentTime, paused: clipVideo.paused, play: $('#dcPlay').classList.contains('alt') ? 'Pause' : 'Play', open: dlgClip.open, prev: !$('#dcPrev').disabled, next: !$('#dcNext').disabled, full: document.fullscreenElement?.id || '',
    marks: [...document.querySelectorAll('#dcStrip .strip-events i')].map(i => i.style.cssText), focus: document.activeElement.id || document.activeElement.tagName, toast: $('#toast').matches(':popover-open') ? $('#toast').innerText : ''}; }"""
# every picture that is drawn from now on, in which the clip window is open
FILM = """(() => { const film = window.__film = [], ch = new MessageChannel(); let last = ''; const r = s => { const b = $(s).getBoundingClientRect(); return [b.left, b.top, b.width, b.height].map(x => Math.round(x * 10) / 10).join(' '); };
  ch.port1.onmessage = () => { if (dlgClip.open) { const now = [r('#dlgClip'), r('#dcStage'), r('#dcRow'), $('#dcTitle').textContent, $('#dcTime').textContent.split(' / ')[1], document.querySelectorAll('#dcStrip .strip-events i').length].join(' | '); if (now !== last) film.push(now); last = now; } requestAnimationFrame(next); };
  const next = () => ch.port2.postMessage(0); requestAnimationFrame(next); })()"""


def opened(b, width=1400, height=900):
    pg = watch(b.new_page(viewport={"width": width, "height": height})); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    pg.goto(BASE + "/"); pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length > 5 && video.readyState >= 1 && clipsCache.length > 0"); settle(pg)
    pg.click("#tabs [data-tab=clips]"); settle(pg); return pg


def tools(pg):
    look = lambda: pg.evaluate(LOOK)

    def show(name, wait=True):
        pg.click(f"#clist .clipitem:has-text('{name}')", position={"x": 150, "y": 12}); pg.wait_for_selector("#dlgClip[open]")
        if wait: until(pg, "clipVideo.readyState > 1"); settle(pg)
        return look()

    def close():
        pg.click("#dcClose"); until(pg, "!dlgClip.open"); settle(pg)

    def press(key):
        pg.keyboard.press(key); settle(pg); return look()
    return pg.evaluate, look, show, close, press


def window(b):
    pg = opened(b); V, look, show, close, press = tools(pg)
    # ---------- opening one: all of it is in its place in the first picture, and it plays
    ok(V("clipsCache.every(c => !c.width)"), "(the clips were made by an older version: nobody has written down their shape)")
    for name in ("Penta Kill on", "Portrait", "Old screen"):
        V(FILM); c = show(name); film = V("__film.splice(0)"); ok(len(film) == 1 and not c["wrong"] and c["pic"] >= c["best"] - 1, f"{name}: in its place from the first picture on ({len(film)} different), as big as it can be ({c['pic']:.0f} of {c['best']:.0f}px wide) {c['wrong']}")
        ok(not c["paused"] and c["play"] == "Pause" and c["focus"] == "dlgClip" and V("video.paused"), f"... it plays at once, no button has the focus ({c['focus']}), and the game's video does not play"); pg.screenshot(path=str(SHOTS / f"clipwindow_{name.split()[0].lower()}.png")); close()
    ok(json.loads(file("tall").read_text(encoding="utf-8")).get("height") == 640, "... and its shape is written down then, once")
    c = show("Penta Kill on"); w, h = c["size"]; ok(h == 852 and w == round((900 - 48 - 185) * 16 / 9) + 2, f"a 16:9 clip in a window of 1400x900: {w}x{h}")
    ok(c["meta"] == f"Kai'Sa · 2026-12-20 10:00 · 0:07 · {V('fmtBytes(dc.bytes)')} · Balanced" and c["time"].endswith(" / 0:07.0"), f"under it is what it is: {c['meta']!r}, {c['time']!r}")
    pg.set_viewport_size({"width": 700, "height": 760}); settle(pg); a = V("['#dcTitle', '#clist .champ'].map(s => [$(s).title, $(s).scrollWidth > $(s).clientWidth]).concat([[$('#dcMeta').title === $('#dcMeta').textContent]])")
    ok(c["title"] == LONG and a == [[LONG, True], [LONG, True], [True]], f"a name that is cut off is there as a tooltip, in the list as well: {a}")

    # ---------- every size of the window, every shape
    for name in ("Penta Kill on", "Portrait", "Old screen"):
        pg.set_viewport_size({"width": 1400, "height": 900}); (close(), show(name)); bad = []
        for size in ((2560, 1440), (1440, 2560), (1100, 700), (700, 760), (480, 420), (312, 400), (330, 900), (1400, 330)):
            pg.set_viewport_size({"width": size[0], "height": size[1]}); settle(pg); c = look()
            if c["wrong"] or c["pic"] < c["best"] - 1 or c["n"] < 14: bad.append((size, c["wrong"], round(c["pic"]), round(c["best"]), c["n"]))
            if size in ((312, 400), (700, 760)) and name != "Old screen": pg.screenshot(path=str(SHOTS / f"clipwindow_{name.split()[0].lower()}_{size[0]}.png"))
        ok(not bad, f"{name}: from 312x400 to 2560x1440 nothing is cut off, covered or scrolls, and the picture is as big as it can be: {bad}")
    pg.set_viewport_size({"width": 1400, "height": 900}); settle(pg); ok(V("$('#dcRow').className") == "" and pg.is_visible("#dcSpeed input"), "with room, the row has all its words again, and the slider for the speed")
    pg.set_viewport_size({"width": 312, "height": 400}); settle(pg); pg.click("#dcRename"); settle(pg); c = look(); r = V("$('#dcName').getBoundingClientRect().width"); ok(not c["wrong"] and r > 60 and not V("$('#dcNext').offsetWidth"), f"... renaming in the smallest: the field has the room of the two arrows ({r:.0f}px) {c['wrong']}"); pg.keyboard.press("Escape"); close()
    pg.set_viewport_size({"width": 1400, "height": 900}); settle(pg)

    # ---------- renaming: the window stays as it is, the video goes on where it was
    show("Portrait"); pg.keyboard.press(" "); until(pg, "clipVideo.paused"); V("clipVideo.currentTime = 2"); settle(pg); was = look(); V(FILM); pg.click("#dcRename"); pg.keyboard.type("Upright"); pg.keyboard.press("Enter"); until(pg, "$('#dcForm').hidden && clipVideo.readyState > 1"); settle(pg); c = look()
    film = V("__film.splice(0)"); places = {f.split(" | ")[1] for f in film}; ok(c["title"] == "Upright" and len(places) == 1 and abs(c["at"] - 2) < .05 and c["paused"] and c["time"] == was["time"], f"renamed: the picture keeps its place ({len(places)}) and the video its moment ({c['at']:.2f} s)")
    pg.click("#dcRename"); pg.keyboard.type("Portrait"); pg.keyboard.press("Enter"); until(pg, "$('#dcTitle').textContent === 'Portrait'"); settle(pg); close()

    # ---------- the next and the previous one: the list as it is shown
    c = show("Penta Kill on"); ends = [(c["prev"], c["next"])]; names = []
    pg.click("#dcNext"); until(pg, "dc.id === 'tall' && clipVideo.readyState > 1"); settle(pg); c = look(); ok(c["title"] == "Portrait" and not c["paused"] and c["focus"] == "dlgClip" and c["prev"], f"a click on the arrow: the next clip plays ({c['title']})")
    for key in "nnnpp": names.append(press(key)["title"])
    c = look(); ok(names == ["Old screen", "Zed again", "Zed again", "Old screen", "Portrait"], f"N and P: {names}")
    press("p"); c = look(); ends.append((c["prev"], c["next"])); [press("n") for _ in range(3)]; c = look(); ends.append((c["prev"], c["next"])); ok(ends == [(False, True), (False, True), (True, False)], f"at the ends there is nothing further: greyed out ({ends})")
    ok(V("[$('#dcPrev').title, $('#dcNext').title]") == ["Previous clip (P)", "Next clip (N)"], "the tooltips name the keys")
    pg.keyboard.press("p"); pg.keyboard.press("p"); pg.keyboard.press("p"); until(pg, "dc.id === 'wide'"); settle(pg); ok(look()["title"] == LONG, "three quick presses: three further")
    pg.keyboard.down("n"); [pg.keyboard.down("n") for _ in range(5)]; pg.keyboard.up("n"); settle(pg); ok(look()["title"] == "Portrait", f"held down it counts once ({look()['title']})"); close()
    pg.click("#findText"); pg.keyboard.type("zed"); pg.keyboard.press("Enter"); c = show("Old screen"); d = press("n"); ok((c["prev"], c["next"], d["title"], d["prev"], d["next"]) == (False, True, "Zed again", True, False), f"with a search only what it finds: {d['title']}")
    close(); V("openClip(clipsCache[0])"); settle(pg); c = look(); ok(c["title"] == LONG and not c["prev"] and press("n")["title"] == "Portrait", "one that the search hides, opened from elsewhere (its mark on the timeline): the whole list")
    close()

    # ---------- Show in game (the search still hides History's games of Kai'Sa and the Clips tab is showing)
    V("clipVideo.muted = video.muted = true; video.currentTime = 1"); c = show("Old screen"); ok(V("!$('#dcGame').disabled && S.cur.id !== '%s'" % ZED), "(its game is not the one that is open)"); pg.click("#dcGame"); until(pg, "S.cur.id === '%s' && !dlgClip.open && video.currentTime > 9" % ZED); settle(pg)
    now = "[$('#tabs .on').dataset.tab, $('#glist .item.sel')?.dataset.id, $('#findText').value, currentG(), video.paused, dlgClip.open, $('#tlclips').marks.map(k => k.c.id)]"
    g = V(now); ok(g[:3] == ["games", ZED, "zed"] and 4.95 < g[3] < 7 and not g[4] and not g[5] and "old" in g[6], f"Show in game: its game, selected in History, plays from where the clip starts, and the clip's mark is there: {g}")
    V("video.pause()"); V("openClip(clipsCache[0])"); settle(pg); pg.click("#dcGame"); until(pg, "S.cur.id === '%s' && video.currentTime > 5" % KAI); settle(pg); g = V(now); ok(g[:3] == ["games", KAI, ""] and 0.95 < g[3] < 3 and not g[4], f"... a search that would hide the game is cleared: {g}")
    V("video.pause(); Object.assign(ACTION, {before: .2, after: .2, gap: .1}); applyFilters()"); pg.click("#btnAction"); V("video.pause()"); pg.click("#tabs [data-tab=clips]"); settle(pg); V("video.currentTime = 1"); show("Penta Kill on"); pg.click("#dcGame"); until(pg, "!dlgClip.open && !video.paused && currentG() > 1"); settle(pg); g = V("[currentG(), video.paused, action.on, !!partAt(1)]")
    ok(.95 < g[0] < 1.8 and not g[1] and g[2] and not g[3], f'with "Only the action" on it plays from there, too, between two of its parts: {g}'); V("video.pause(); toggleAction(); video.pause()")
    pg.click("#tabs [data-tab=clips]"); show("Portrait"); c = V("[$('#dcGame').disabled, $('#dcGame').title, document.querySelectorAll('#dcStrip .strip-events i').length]"); ok(c == [True, "The game it was made from is not there any more", 0], f"a clip whose game is gone: greyed out, the tooltip says why, and the strip is plain ({c})"); close()

    # ---------- a double click on a row: its second half lands in the window that the first has opened, and does nothing there
    for y in (12, 40):
        r = pg.locator("#clist .clipitem").nth(3).bounding_box(); pg.mouse.dblclick(r["x"] + r["width"] - 30, r["y"] + y, delay=60); pg.wait_for_selector("#dlgClip[open]"); settle(pg); c = look(); ok(c["title"] == "Zed again" and not c["paused"] and not c["full"] and V("$('#dcForm').hidden"), f"a double click on a row opens and plays the clip ({c['title']}, paused {c['paused']})")
        v = V("(() => { const r = clipVideo.getBoundingClientRect(); return [r.left + 300, r.top + 200]; })()"); pg.mouse.click(*v); settle(pg); ok(look()["paused"], "... and the next click counts"); close()
    pg.close()


def player(b):
    pg = opened(b); V, look, show, close, press = tools(pg); c = show("Penta Kill on"); V("clipVideo.pause()"); settle(pg)
    # ---------- the strip: the game's events in their places and colours (what the Show filters show)
    s = V("(() => { const r = $('#dcStrip .strip-in').getBoundingClientRect(); return [r.left, r.top + r.height / 2, r.width]; })()"); x = lambda t: s[0] + s[2] * t / 7; y = s[1]
    m = V("dc.marks.map(m => [m.type, m.t, m.tEnd])"); ok([[a, round(t, 2), round(e, 2)] for a, t, e in m] == [["kill", 1, 5], ["assist", 3.5, 3.5], ["kill", 6, 6], ["death", 7, 7]], f"its events, in the clip's own seconds: {m}")
    r = V("[...document.querySelectorAll('#dcStrip .strip-events i')].map(e => { const b = e.getBoundingClientRect(); return [b.left, b.width, getComputedStyle(e).backgroundColor]; })"); ok(abs(r[0][0] - x(1)) < 1 and abs(r[0][1] - s[2] * 4 / 7) < 1 and r[0][2] == "rgb(92, 182, 118)" and r[3][2] == "rgb(212, 96, 90)" and abs(r[3][0] + r[3][1] - x(7)) < 1, f"... drawn there, in their colours: {r}")
    tip = "$('#dcStrip .strip-tip').hidden ? '' : $('#dcStrip .strip-tip').innerText"
    pg.mouse.move(x(2.4), y); t = V(tip); ok("Penta Kill" in t and "Ahri" in t and "0:01.0" in t, f"pointing at one says what it is, and when: {t!r}"); pg.screenshot(path=str(SHOTS / "clipwindow_tip.png"))
    pg.mouse.move(x(5.5), y); t = V(tip); ok(t.startswith("0:05.5") and "click to jump here" in t, f"... elsewhere the time: {t!r}")
    pg.mouse.move(x(2.4), y); pg.mouse.down(); pg.mouse.up(); settle(pg); c = look(); ok(abs(c["at"] - 2.4) < .05 and c["paused"] and c["time"].startswith("0:02.4"), f"a click goes there, also on an event, and does not play or pause ({c['at']:.2f} s, {c['time']})")
    pg.mouse.down(); pg.mouse.move(x(4), y, steps=4); settle(pg); a = look(); pg.mouse.move(x(5), y - 300, steps=4); pg.mouse.up(); settle(pg); c = look(); head = V("(() => { const p = $('#dcStrip .strip-play').getBoundingClientRect(); return p.left + p.width / 2; })()")
    ok(abs(a["at"] - 4) < .05 and abs(c["at"] - 5) < .05 and abs(head - x(5)) < 5, f"dragging moves through the clip, also away from the strip ({a['at']:.2f}, {c['at']:.2f} s), and the playhead is there ({head:.0f})")
    pg.mouse.move(s[0] + s[2] + 200, y); pg.mouse.move(x(3), y); pg.mouse.down(); pg.mouse.move(s[0] + s[2] + 60, y, steps=3); pg.mouse.up(); settle(pg); c = look(); ok(V("clipVideo.ended") and c["time"] == "0:07.0 / 0:07.0", f"dragged past its end: the end ({c['time']})")
    pg.mouse.move(700, 300); ok(V(tip) == "", "away from the strip nothing is said")
    c = press(" "); ok(not c["paused"] and c["at"] < 1, f"Play at the end starts from the beginning ({c['at']:.2f} s)"); V("clipVideo.currentTime = 6.6"); until(pg, "clipVideo.ended"); settle(pg); c = look(); ok(c["paused"] and c["play"] == "Play" and c["time"] == "0:07.0 / 0:07.0", f"at its end it stops ({c['time']})")

    # ---------- the buttons, and one volume for all of Voidrec
    V("clipVideo.currentTime = 1"); settle(pg); pg.click("#dcPlay"); settle(pg); a = look(); pg.click("#dcPlay"); settle(pg); c = look(); ok(a["play"] == "Pause" and not a["paused"] and c["paused"] and c["play"] == "Play", "the Play button plays and pauses, and says what it does")
    vol = "[video, clipVideo].map(v => [Math.round(v.volume * 100), v.muted]).concat([[$('#vol').value, $('#dcVol').value], [$('#btnMute').title, $('#dcMute').title], prefs.volume])"
    V("setVolume(1)"); r = V("(() => { const r = $('#dcVol').getBoundingClientRect(); return [r.left, r.top + r.height / 2, r.width]; })()"); pg.mouse.click(r[0] + r[2] / 2, r[1]); settle(pg); a = V(vol); ok(a[0] == a[1] and 40 < a[0][0] < 60 and a[2][0] == a[2][1] and abs(a[4] - a[0][0] / 100) < .01, f"the volume set there is the game's, too, and is remembered: {a}")
    pg.mouse.wheel(0, -100); settle(pg); c = V(vol); ok(c[0] == c[1] and c[0][0] == a[0][0] + 5, f"the mouse wheel over it: 5% more ({c[0]})"); pg.click("#dcMute"); a = V(vol); c = press("m"); ok(a[0][1] is a[1][1] is True and a[3] == ["Unmute (M)"] * 2 and V(vol)[0][1] is False, f"Mute and M, too: {a}")
    ok(look()["focus"] == "dlgClip", f"after a click the keys belong to the player ({look()['focus']})")

    # ---------- the keys, whatever was clicked last
    V("clipVideo.pause(); clipVideo.currentTime = 1.0166"); settle(pg)
    got = [round(press(k)["at"], 2) for k in ("ArrowRight", "ArrowLeft", ".", ".", ",")]; ok(got == [6.02, 1.02, 1.05, 1.08, 1.05], f"left and right are 5 s, comma and full stop one picture: {got}")
    V("window.did = []; for (const [n, v] of [['clip', clipVideo], ['game', video]]) for (const t of ['play', 'pause']) v.addEventListener(t, () => did.push(n + ' ' + t))")
    def space(): V("did.length = 0"); pg.keyboard.press(" "); until(pg, "did.length", timeout=5000); settle(pg); return V("did")
    for what, do in (("that was just opened", lambda: 0), ("after a click on the picture", lambda: pg.mouse.click(700, 300)), ("after a click on the strip", lambda: pg.mouse.click(x(1), y)), ("after a click on Copy file", lambda: pg.click("#dcCopy")), ("after a click on the volume", lambda: pg.mouse.click(r[0] + 40, r[1])), ("after a click on its empty space", lambda: pg.click("#dcMeta"))):
        do(); settle(pg); a = [space(), space()]; ok(sorted(a) == [["clip pause"], ["clip play"]], f"Space plays / pauses the clip {what}: {a}")
    V("clipVideo.loop = true"); V("did.length = 0"); [pg.keyboard.down(" ") for _ in range(5)]; pg.keyboard.up(" "); until(pg, "did.length"); settle(pg); ok(len(V("did")) == 1, f"held down it counts once: {V('did')}"); V("clipVideo.pause()")
    for k in ("a", "c", "i", "o"): press(k)
    ok(V("!action.on && !S.clip") and look()["open"], "the keys that belong to a game do nothing here")
    pg.keyboard.press("?"); pg.wait_for_selector("#dlgKeys[open]"); t = pg.inner_text("#dlgKeys"); pg.screenshot(path=str(SHOTS / "clipwindow_keys.png")); ok("Next / previous clip" in t and "event" not in t and "Only the action" not in t and "Wheel" not in t, "? shows what the keys do here"); pg.keyboard.press("Escape"); settle(pg); ok(look()["open"] and not V("$('#dlgKeys').open"), "... and Esc closes only that")
    # ---------- Tab: everything can be reached, with a ring, and a button is pressed with Space and Enter
    pg.keyboard.press("p"); V("dlgClip.focus()"); ids = []
    for _ in range(13): pg.keyboard.press("Tab"); ids.append(V("[document.activeElement.id || (document.activeElement.matches('.speedval') ? 'speedval' : ''), getComputedStyle(document.activeElement).outlineStyle].join(' ')"))
    ok(ids == [f"{i} solid" for i in ("dcRename", "dcNext", "dcClose", "dcPlay", "dcMute", "dcVol", "speedval", "", "dcFull", "dcFolder", "dcCopy", "dcGame", "dcDelete")], f"Tab goes from one to the next, each with a ring: {ids}")
    pg.focus("#dcNext"); pg.keyboard.press("Enter"); until(pg, "dc.id === 'tall'"); settle(pg); a = look(); pg.keyboard.press(" "); until(pg, "dc.id === 'old'"); settle(pg); pg.keyboard.press("Enter"); until(pg, "dc.id === 'last'"); settle(pg); c = look(); ok(a["focus"] == "dcNext" and c["focus"] == "dlgClip" and c["title"] == "Zed again" and press("p")["title"] == "Old screen", f"Enter and Space press the button in focus; when it is greyed out at the end, the keys go on working ({c['focus']})"); close()

    # ---------- the speed: one for the clip and the game, also after another clip, a new name and "Show in game"; its end, and Play from the start
    show("Penta Kill on"); V("clipVideo.loop = false; clipVideo.pause(); clipVideo.currentTime = 1"); settle(pg); rate = "[clipVideo.playbackRate, video.playbackRate, $('#dcSpeed .t').textContent, $('#speed .t').textContent]"; got = []
    for k in "<<<<>": pg.keyboard.press(k); got.append(V("speed.now"))
    pg.keyboard.press("<"); ok(got == [.75, .5, .25, .25, .5] and V(rate) == [.25, .25, "0.25\u00d7", "0.25\u00d7"], f"< and > change the speed, as for a game: {got} {V(rate)}")
    for v in (.25, 2):
        V("setSpeed(%s); clipVideo.currentTime = 6.9; clipVideo.play()" % v); until(pg, "clipVideo.ended"); settle(pg); a = look(); pg.keyboard.press(" "); until(pg, "!clipVideo.paused && clipVideo.currentTime > 0.05"); t0 = V("[performance.now(), clipVideo.currentTime]"); until(pg, "clipVideo.currentTime > %s" % (.2 + v / 2)); t1 = V("[performance.now(), clipVideo.currentTime]")
        r = (t1[1] - t0[1]) / (t1[0] - t0[0]) * 1000; ok(a["paused"] and a["time"] == "0:07.0 / 0:07.0" and a["play"] == "Play" and t0[1] < 2 and abs(r / v - 1) < .35, f"at {v}x it stops at its end, and Play starts it again from the beginning at that speed ({r:.2f}x)")
    pg.keyboard.press("n"); until(pg, "dc.id === 'tall' && clipVideo.currentTime > 0"); a = V(rate); pg.click("#dcRename"); pg.keyboard.type("Fast"); pg.keyboard.press("Enter"); until(pg, "$('#dcTitle').textContent === 'Fast' && clipVideo.readyState > 1"); c = V(rate); pg.click("#dcRename"); pg.keyboard.type("Portrait"); pg.keyboard.press("Enter"); until(pg, "$('#dcTitle').textContent === 'Portrait' && clipVideo.readyState > 1"); settle(pg)
    ok(a[:2] == c[:2] == [2, 2], f"the next clip and a new name leave it as it is ({a}, {c})"); pg.keyboard.press("p"); until(pg, "dc.id === 'wide'"); settle(pg); [pg.keyboard.down("<") for _ in range(9)]; pg.keyboard.up("<"); ok(V("speed.now") == 1, "< held down stops at 1x")
    pg.click("#dcSpeed .speedbar", position={"x": 12, "y": 9}); a = V(rate); c = look(); ok(a[0] == a[1] == .25 and c["focus"] == "dlgClip", f"a click on its slider sets it, and the keys belong to the player ({a}, {c['focus']})"); pg.click("#dcGame"); until(pg, "!dlgClip.open && !video.paused"); a = V(rate); V("video.pause()"); ok(a[:2] == [.25, .25], f"Show in game: the game plays at that speed, too ({a})"); pg.click("#tabs [data-tab=clips]"); settle(pg)
    pg.set_viewport_size({"width": 480, "height": 420}); pg.click("#btnSide"); settle(pg); show("Penta Kill on"); pg.click("#dcSpeed button"); settle(pg); c = look(); a = V("(() => { const b = $('#dcSpeed .speedbar').getBoundingClientRect(), d = dlgClip.getBoundingClientRect(), i = $('#dcSpeed input'); return [b.left >= d.left && b.right <= d.right && b.top >= d.top, document.elementFromPoint(b.left + 20, b.top + b.height / 2) === i, document.elementFromPoint(b.right - 20, b.top + b.height / 2) === i]; })()"); pg.screenshot(path=str(SHOTS / "clipwindow_speed.png"))
    ok(a == [True] * 3 and not c["wrong"], f"in a narrow window a click on the value shows the slider above the row, all of it and in front of the picture ({a} {c['wrong']})")
    bad = []; V("setSpeed(.5)")
    for w in range(312, 620, 14):
        pg.set_viewport_size({"width": w, "height": 420}); settle(pg); c = look(); pg.click("#dcSpeed button"); d = V("[$('#dcSpeed').classList.contains('open'), dlgClip.getBoundingClientRect().right - $('#dcSpeed .speedbar').getBoundingClientRect().right, dlgClip.scrollWidth - dlgClip.clientWidth]"); pg.click("#dcMeta")
        if c["wrong"] or (d[0] and d[1] < 2) or d[2] or (d[0] and V("$('#dcSpeed').classList.contains('open')")): bad.append((w, c["wrong"], d))
        V("setSpeed(.5)")
    ok(not bad, f"... from 312 to 620px, and a click beside it closes it: {bad}"); pg.set_viewport_size({"width": 480, "height": 420}); settle(pg); pg.click("#dcSpeed button"); settle(pg); pg.keyboard.press("Escape"); settle(pg); a = V("[$('#dcSpeed').classList.contains('open'), dlgClip.open]"); pg.keyboard.press("Escape"); settle(pg); ok(a == [False, True] and not look()["open"], "Esc closes the slider first, then the clip window")
    V("setSpeed(1)"); pg.set_viewport_size({"width": 1400, "height": 900}); settle(pg)
    pg.close()


def full(b):
    pg = opened(b); V, look, show, close, press = tools(pg)
    # ---------- full screen: the same bar as a game's; a click on the button, F and a double click; Esc ends only that
    seen, gone = "getComputedStyle($('#dcBar')).visibility === 'visible' && getComputedStyle($('#dcBar')).opacity === '1'", "getComputedStyle($('#dcBar')).visibility === 'hidden'"
    places = "['#side', '#stage', '#transport', '#tlwrap', '#evcol', '#dlgClip', '#dcStage'].map(s => JSON.stringify($(s).getBoundingClientRect()))"
    show("Penta Kill on"); V("clipVideo.loop = true"); settle(pg); was = V(places); big = lambda: (pg.set_viewport_size({"width": 1920, "height": 1080}), until(pg, "innerWidth === 1920"), settle(pg)); back = lambda: (pg.set_viewport_size({"width": 1400, "height": 900}), until(pg, "!fsHeld"), settle(pg))
    pg.click("#dcFull"); until(pg, "inFull(CLIP)"); big(); c = look(); f = V("(() => { const r = s => $(s).getBoundingClientRect(), v = r('#dcVideo'), t = r('#dcRow'), s = r('#dcStrip .strip-in'); return [[v.left, v.top, v.width, v.height], innerHeight - t.bottom, s.left, innerWidth - s.right, t.top - s.bottom > 0, $('#dcFull').title]; })()")
    ok(c["full"] == "dcPlayer" and f == [[0, 0, 1920, 1080], 14, 20, 20, True, "Leave full screen (F)"], f"full screen: the picture fills it, the strip and the controls are at its bottom: {f}"); pg.screenshot(path=str(SHOTS / "clipwindow_full.png"))
    pg.mouse.move(900, 400); t0 = V("performance.now()"); hid = until(pg, gone, timeout=9000); t1 = V("performance.now()"); ok(hid and t1 - t0 > 2300 and V("getComputedStyle(clipVideo).cursor") == "none", f"the bar and the pointer go after a moment ({(t1 - t0) / 1000:.1f} s)")
    n = V("new Promise(done => { let n = 0; const o = new MutationObserver(l => n += l.length); o.observe($('#dcBar'), {subtree: true, childList: true, attributes: true, characterData: true}); setTimeout(() => { o.disconnect(); done(n); }, 400); })"); ok(n == 0, f"... and nothing in it is touched then ({n})")
    pg.mouse.move(910, 410); ok(until(pg, seen, timeout=3000), "a move of the mouse brings them back"); V("CLIP.box.classList.add('quiet')"); pg.keyboard.press("<"); ok(until(pg, seen, timeout=3000) and V("speed.now") == .75, "< changes the speed there, and the bar shows it"); pg.keyboard.press(">"); V("CLIP.box.classList.add('quiet')"); pg.keyboard.press("n"); until(pg, "dc.id === 'tall' && clipVideo.readyState > 1"); settle(pg); c = look(); ok(c["full"] == "dcPlayer" and c["toast"] == "Now open: Portrait" and V(seen), f"N: the next clip, still in full screen, and it says which ({c['toast']!r})")
    press("p"); until(pg, "dc.id === 'wide'"); settle(pg); V("(() => { const at = window.__at = new Set(), f = () => { const r = dlgClip.getBoundingClientRect(); at.add([r.left, r.top, r.width, r.height].map(x => Math.round(x * 10) / 10).join(' ')); requestAnimationFrame(f); }; f(); })()"); pg.mouse.dblclick(900, 400, delay=60); until(pg, "!inFull(CLIP)"); back(); c = look(); ok(V("__at.size") == 1, f"leaving it, the clip window is in its place in every picture ({V('[...__at]')})"); ok(c["open"] and not c["full"] and not c["paused"] and V(places) == was, "a double click leads out, the clip plays on, and the clip window and the page behind it are as they were")
    V("clipVideo.pause(); clipVideo.currentTime = 3"); settle(pg); pg.mouse.dblclick(700, 300, delay=60); until(pg, "inFull(CLIP)"); settle(pg); c = look(); ok(c["paused"] and abs(c["at"] - 3) < .01, f"a double click while it is paused: full screen, still paused, at the same picture ({c['at']:.2f} s)")
    pg.keyboard.press("Escape"); until(pg, "!inFull(CLIP) && !fsHeld"); settle(pg); ok(look()["open"], "Esc ends the full screen, not the clip window"); pg.keyboard.press("f"); until(pg, "inFull(CLIP)"); settle(pg); pg.keyboard.press("?"); settle(pg); V("document.exitFullscreen()"); until(pg, "!inFull(CLIP) && !fsHeld"); settle(pg)
    ok(look()["open"] and not V("$('#dlgKeys').open"), "... also when Edge itself ends it, with the shortcuts open"); pg.keyboard.press("Escape"); until(pg, "!dlgClip.open"); settle(pg); ok(V("document.activeElement === document.body"), "the next Esc closes the clip window")

    # ---------- one after the other: the game's full screen after it, and the clip's over the game's
    pg.click("#tabs [data-tab=games]"); pg.keyboard.press("f"); until(pg, "inFull()"); big(); game = "[inFull(), getComputedStyle(fsbar).visibility, $('#btnFull').title, video.paused, $('#toast').parentElement.id, currentG()]"; before = V(game); V("openClip(clipsCache[0])"); pg.wait_for_selector("#dlgClip[open]"); settle(pg); a = look()
    pg.keyboard.press("f"); until(pg, "document.fullscreenElement === CLIP.box"); settle(pg); pg.keyboard.press("f"); until(pg, "document.fullscreenElement === vidcol"); settle(pg); c = look(); pg.click("#dcClose"); settle(pg)
    ok(not a["wrong"] and c["open"] and c["full"] == "vidcol" and V(game) == before, f"over the game's full screen, in and out of its own, and closed: the game is there as it was ({V(game)}, before {before}; {a['wrong']}, {c['full']})")
    V("openClip(clipsCache[0])"); pg.wait_for_selector("#dlgClip[open]"); settle(pg); pg.keyboard.press("f"); until(pg, "document.fullscreenElement === CLIP.box"); settle(pg); V("(() => { document.exitFullscreen(); document.exitFullscreen(); })()"); until(pg, "!document.fullscreenElement"); back(); ok(look()["open"], "Esc there (Edge ends both at once): the clip window is still open")
    close(); pg.keyboard.press("f"); until(pg, "inFull()"); settle(pg); ok(V(game)[:2] == [True, "visible"], "... and the game's full screen works as before"); pg.keyboard.press("f"); until(pg, "!inFull() && !fsHeld"); settle(pg)
    # ---------- Space held down on the game's video: once, too
    V("video.pause(); window.did = []; for (const t of ['play', 'pause']) video.addEventListener(t, () => did.push('game ' + t))"); settle(pg); [pg.keyboard.down(" ") for _ in range(6)]; pg.keyboard.up(" "); until(pg, "did.length"); settle(pg); ok(V("did") == ["game play"], f"Space held down on the game's video counts once: {V('did')}"); V("video.pause()"); pg.close()


def trouble(b):
    H = {"X-Voidrec": "1"}; pg = opened(b); V, look, show, close, press = tools(pg)
    said = lambda: pg.inner_text("#toast span") if pg.is_visible("#toast") else ""
    names = lambda: V("clipsCache.map(c => c.id)")
    aside = clipdir.parent / "aside.mp4"; gone = clipdir / "Portrait.mp4"
    # ---------- deleted in Explorer: before it is opened, by the next key, while it is open
    gone.rename(aside); pg.click("#clist .clipitem:has-text('Portrait')"); until(pg, "clipsCache.length === 3"); settle(pg); ok(said() == '"Portrait" is not in the clips folder any more.' and not look()["open"], f"a clip that is gone: {said()!r}, and the list knows it, too"); pg.screenshot(path=str(SHOTS / "clipwindow_gone.png"))
    aside.rename(gone); V("loadClips()"); until(pg, "clipsCache.length === 4"); show("Penta Kill on"); gone.rename(aside); c = press("n"); until(pg, "clipsCache.length === 3"); settle(pg); a = look(); ok(a["title"] == LONG and a["open"] and said().startswith('"Portrait" is not') and press("n")["title"] == "Old screen", f"the next one is gone: it says so, this one stays, and N goes on to the one after it ({look()['title']})")
    aside.rename(gone); close(); V("loadClips()"); until(pg, "clipsCache.length === 4"); show("Portrait"); V("clipVideo.pause()"); V("window.dispatchEvent(new Event('focus'))"); settle(pg); ok(look()["open"], "(back from another program: the list is read again, and nothing changes)")
    gone.rename(clipdir / "New name.mp4"); V("window.dispatchEvent(new Event('focus'))"); until(pg, "$('#dcTitle').textContent === 'New name'"); ok(look()["title"] == "New name" and look()["open"], "renamed in Explorer while it is open: the title follows"); (clipdir / "New name.mp4").rename(gone); V("loadClips()"); until(pg, "$('#dcTitle').textContent === 'Portrait'")
    gone.rename(aside); pg.click("#dcCopy"); until(pg, "!dlgClip.open"); settle(pg); ok(said() == '"Portrait" is not in the clips folder any more.', f"gone while it is open: any button says so, and the window closes ({said()!r})")
    aside.rename(gone); V("loadClips()"); until(pg, "clipsCache.length === 4"); show("Portrait"); gone.rename(aside); V("window.dispatchEvent(new Event('focus'))"); until(pg, "!dlgClip.open"); settle(pg); ok("is not in the clips folder" in said(), "... and so does coming back from Explorer"); aside.rename(gone); V("loadClips()"); until(pg, "clipsCache.length === 4"); settle(pg)

    # ---------- a file that cannot be played
    bad = clipdir / "Zed again.mp4"; good = bad.read_bytes(); bad.write_bytes(b"not a video" * 5000); V("$('#toast').hidePopover()"); show("Zed again", wait=False); until(pg, "!$('#dcNoVideo').hidden"); settle(pg); a = V("[$('#dcNoVideo').textContent, ...['#dcPlay', '#dcMute', '#dcVol', '#dcFull', '#dcNext', '#dcGame', '#dcFolder', '#dcDelete'].map(s => $(s).disabled)]"); pg.screenshot(path=str(SHOTS / "clipwindow_damaged.png"))
    ok(a == ["This clip could not be played. Its file may be damaged.", True, True, True, True, True, False, False, False] and press(" ")["open"], f"a damaged file: it says so, and what there is nothing for is greyed out ({a})"); press("p"); until(pg, "clipVideo.readyState > 1"); settle(pg); c = look(); ok(c["title"] == "Old screen" and V("!$('#dcPlay').disabled && $('#dcNoVideo').hidden") and not c["paused"], "... P goes on, and that one plays"); close(); bad.write_bytes(good)

    # ---------- what the server refuses: the folders are being moved; a delete that fails
    moving = {"error": "Your videos are being moved to the new folder - try again when that is done."}
    pg.route("**/api/clips/wide", lambda r: r.fulfill(status=409, json=moving) if r.request.method == "GET" else r.continue_()); pg.click("#clist .clipitem:has-text('Penta Kill on')"); until(pg, "$('#toast').matches(':popover-open')"); settle(pg); ok(said() == moving["error"] and not look()["open"] and len(names()) == 4, f"while the folders are being moved no clip is opened (its file could not be moved then): {said()!r}"); pg.unroute("**/api/clips/wide")
    pg.route("**/api/clips/old", lambda r: r.fulfill(status=409, json={"error": "It is open in another program."}) if r.request.method == "DELETE" else r.continue_()); show("Old screen"); V("clipVideo.pause(); clipVideo.currentTime = 2"); settle(pg); pg.click("#dcDelete"); pg.click("#askOk"); until(pg, "$('#toast').matches(':popover-open')"); until(pg, "clipVideo.readyState > 1"); settle(pg); c = look()
    ok(c["open"] and abs(c["at"] - 2) < .05 and said() == "It is open in another program.", f"a delete that did not work: it says why, and the clip is still there, where it was ({c['at']:.2f} s)"); pg.unroute("**/api/clips/old")
    # ---------- a message with buttons while the window is open can be clicked, and is still there afterwards
    V("window.hit = 0; toast('Clip saved', false, [{label: 'Copy file', fn: () => hit++}])"); settle(pg); pg.click("#toast button"); a = [V("hit"), look()["open"]]; close(); pg.click("#toast button"); ok(a == [1, True] and V("hit") == 2, f"a message can be clicked in front of the window, and after it is closed ({a})")
    show("Penta Kill on"); V("toast('No', true); clearTimeout(toastTimer)"); settle(pg); pg.click("#toast .x"); settle(pg); a = V("clipVideo.paused"); pg.keyboard.press(" "); ok(until(pg, f"clipVideo.paused === {str(not a).lower()}") and look()["open"] and not pg.is_visible("#toast"), "its x takes it away, the window stays open, and Space plays or pauses the clip as before"); close()

    # ---------- a game that was just saved opens by itself: the clip window gives way, also from its full screen, or while a name is typed
    for how in ("f", "rename"):
        other = V("S.games.find(g => g.id !== S.cur.id).id"); show("Penta Kill on"); (pg.click("#dcRename"), pg.keyboard.type("half a na")) if how == "rename" else (pg.keyboard.press("f"), until(pg, "inFull(CLIP)")); settle(pg)
        V("([id, n]) => gotStatus({...lastStatus, show: {n, id, age: 0}})", [other, time.time()]); until(pg, "i => S.cur.id === i && !dlgClip.open && !document.fullscreenElement && !fsHeld && video.readyState >= 1", other); settle(pg); ok(V("[S.cur.id, $('#tabs .on').dataset.tab, dlgClip.open]") == [other, "games", False], f"a game was just saved ({how}): it is shown, and the clip window has gone"); pg.click("#tabs [data-tab=clips]"); settle(pg)
    ok(clipdir.joinpath(LONG + ".mp4").is_file(), "... and nothing was renamed")

    # ---------- the game is cleaned up while the clip is open; the games' drive is not there; the clips' folder is not there
    r = records / f"{ZED}.json"; hidden = r.with_suffix(".aside"); show("Old screen"); r.rename(hidden); pg.click("#dcGame"); until(pg, "$('#dcGame').disabled"); settle(pg); ok(look()["open"] and said() == "The game it was made from is not there any more.", f"its game was deleted meanwhile: {said()!r}"); hidden.rename(r); close()
    cf = PROJ / "config.json"; conf = cf.read_text(encoding="utf-8"); cf.write_text(json.dumps({**json.loads(conf), "library_dir": NO_DRIVE, "clips_dir": str(clipdir)}), encoding="utf-8"); V("look()"); until(pg, "!$('#away').hidden"); settle(pg); c = show("Penta Kill on"); a = V("[$('#dcGame').disabled, $('#dcGame').title]")
    ok(c["open"] and not c["paused"] and a == [True, "Your games cannot be opened right now"], f"the games' drive is not there: a clip on another one still plays, and Show in game says why not ({a})"); close()
    cf.write_text(json.dumps({**json.loads(conf), "clips_dir": NO_DRIVE}), encoding="utf-8"); V("$('#toast').hidePopover()"); pg.click("#clist .clipitem:has-text('Old screen')"); until(pg, "$('#toast').matches(':popover-open')"); settle(pg); ok(not look()["open"] and said().endswith("cannot be opened. Is its drive connected?") and "cannot be opened" in pg.inner_text("#clist"), f"the clips folder is not there: {said()!r}")
    cf.write_text(conf, encoding="utf-8"); V("look()"); V("loadClips()"); until(pg, "clipsCache.length === 4 && S.cur"); settle(pg)
    # ---------- deleted: the window closes, and it is in the Recycle Bin
    show("Zed again"); pg.click("#dcDelete"); pg.click("#askOk"); until(pg, "!dlgClip.open && clipsCache.length === 3"); settle(pg); ok(said() == "Clip moved to the Recycle Bin" and (DESKTOP_LOG.with_suffix(".bin") / "Zed again.mp4").is_file(), "Delete clip: the window closes, and the clip is in the Recycle Bin"); pg.close()


with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge", args=["--autoplay-policy=no-user-gesture-required"])
    if "window" in PARTS: window(b)
    if "player" in PARTS: player(b)
    if "full" in PARTS: full(b)
    if "trouble" in PARTS: trouble(b)
    b.close()
ok(not errs, f"no script errors: {errs}")
print(sum(res), "passed", res.count(False), "failed")
sys.exit(1 if False in res else 0)
