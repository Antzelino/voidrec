"""The shortcuts with the keyboard set to another alphabet. With Greek on, the key with M on it types a \u03bc, and Ctrl with the C on it is Ctrl+\u03c8:
until Dec 2026 none of the letters did anything then, and the browser shortcuts that are switched off took copy, paste and undo with them.
Every key is pressed as Windows' own Greek keyboard sends it (which character each key types was read from Windows, and checked with real
key messages to a real Edge window, 2026-12-31), and must do exactly what it does in English."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASE
import requests
from playwright.sync_api import sync_playwright
from web import settle, until, watch

H = {"X-Voidrec": "1", "Origin": BASE}
GREEK = dict(zip("abcdefghijklmnopqrstuvwxyz", "\u03b1\u03b2\u03c8\u03b4\u03b5\u03c6\u03b3\u03b7\u03b9\u03be\u03ba\u03bb\u03bc\u03bd\u03bf\u03c0;\u03c1\u03c3\u03c4\u03b8\u03c9\u03c2\u03c7\u03c5\u03b6"))
SIGNS = {",": ("Comma", 188, 0), ".": ("Period", 190, 0), "<": ("Comma", 188, 8), ">": ("Period", 190, 8), "?": ("Slash", 191, 8)}      # (the same on both)
res, errors = [], []


def ok(c, m):
    res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)


def make(name):
    job = requests.post(BASE + "/api/clips", headers=H, json={"gameId": GAME, "start": 4, "end": 6, "name": name, "quality": "balanced"}).json()["jobId"]
    while requests.get(f"{BASE}/api/jobs/{job}").json()["state"] not in ("done", "error"): time.sleep(.05)


GAME = requests.get(BASE + "/api/games").json()[0]["id"]
make("First"); make("Second")
with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    # (a browser without a window has a clipboard of its own: this PC's is left alone)
    cx = b.new_context(viewport={"width": 1400, "height": 900}, permissions=["clipboard-read", "clipboard-write"]); pg = watch(cx.new_page())
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(BASE + "/"); pg.wait_for_function("document.querySelectorAll('#mlist2 .mrow').length > 5 && video.readyState >= 1 && clipsCache.length > 1"); settle(pg)
    V, wire = pg.evaluate, cx.new_cdp_session(pg)

    def press(key, greek, ctrl=False, shift=False):
        """One key as the keyboard sends it: `key` is what is printed on it."""
        if key in SIGNS: typed, (code, number, mods) = key, SIGNS[key]
        else: typed, code, number, mods = GREEK[key] if greek else key, f"Key{key.upper()}", ord(key.upper()), 8 * shift + 2 * ctrl
        if shift and key not in SIGNS: typed = typed.upper()
        what = {"key": typed, "code": code, "windowsVirtualKeyCode": number, "modifiers": mods}
        wire.send("Input.dispatchKeyEvent", {"type": "rawKeyDown" if ctrl else "keyDown", **({} if ctrl else {"text": typed}), **what}); wire.send("Input.dispatchKeyEvent", {"type": "keyUp", **what}); settle(pg, 2)

    STATE = """(() => { const v = dlgClip.open ? clipVideo : video, r = x => Math.round(x * 1000) / 1000; return {at: r(v.currentTime), muted: v.muted, speed: v.playbackRate, action: action.on, clip: S.clip && [r(S.clip.a), r(S.clip.b)],
      full: inFull() || inFull(CLIP), list: $('#dlgKeys').open, open: dlgClip.open && $('#dcTitle').textContent, focus: document.activeElement.id}; })()"""
    # ... from the same moment each time, paused; and back to it (nothing that plays by itself: where it is would depend on the PC)
    RESET = """async at => { const v = dlgClip.open ? clipVideo : video; if ($('#dlgKeys').open) $('#dlgKeys').close(); if (document.fullscreenElement) await document.exitFullscreen(); if (action.on) toggleAction();
      if (v.muted) toggleMute(); setSpeed(1); if (S.clip) closeClip(); v.pause(); v.play = () => Promise.resolve(); if (Math.abs(v.currentTime - at) > .0005) { const there = new Promise(r => v.addEventListener('seeked', r, {once: true})); v.currentTime = at; await there; } }"""

    def compare(where, keys, at, **how):
        same, does = [], {}
        for k in keys:
            got = []
            for greek in (False, True):
                V(RESET, at); until(pg, "!inFull() && !inFull(CLIP) && !fsHeld"); settle(pg, 2); a = V(STATE); press(k, greek, **how); z = V(STATE); got.append({n: z[n] for n in z if z[n] != a[n]})
            does[k] = got[0]; same.append(got[0] == got[1] or print("    ", k, got))
        ok(all(does.values()) and all(same), f"{where}: each does something, and the same with the Greek keyboard: {' '.join(does)}")
        V(RESET, at); until(pg, "!inFull() && !inFull(CLIP) && !fsHeld"); settle(pg)
        return does

    at = V("(() => { const m = S.shown[2]; return frameCenter(m.t + offset() + .1); })()")
    did = compare("the player's keys", "acfimnop,.<>?", at)
    ok(set(did["c"]) >= {"clip"} and did["f"].get("full") and did["m"] == {"muted": True} and did["?"].get("list"), f"... and each what it is there for: {did}")
    compare("with Shift or Caps Lock", "am", at, shift=True)

    # ---------- with Ctrl: what works in every program works here, what belongs to a browser does not
    V(RESET, at); V("document.activeElement.blur()"); press("f", True, ctrl=True); ok(V("document.activeElement === findBox"), "Ctrl+F goes to the search box")
    press("m", True); press("n", True); ok(pg.input_value("#findText") == "\u03bc\u03bd" and not V("video.muted"), f"typed into a field a letter is only a letter: {pg.input_value('#findText')!r}")
    V("clearFind(); findBox.blur()"); pg.hover("#mlist2 .mrow >> nth=0"); pg.click("#mlist2 .mrow >> nth=0 >> [data-cut]"); pg.click("#cpName"); pg.keyboard.type("Zed"); name = lambda: pg.input_value("#cpName")
    press("a", True, ctrl=True); press("c", True, ctrl=True); ok(V("navigator.clipboard.readText()") == "Zed", "Ctrl+A and Ctrl+C copy a name")
    press("x", True, ctrl=True); cut = name(); press("v", True, ctrl=True); press("v", True, ctrl=True); ok((cut, name()) == ("", "ZedZed"), f"Ctrl+X cuts it, Ctrl+V pastes it: {cut!r}, {name()!r}")
    press("z", True, ctrl=True); ok(name() == "Zed", f"Ctrl+Z takes the last one back: {name()!r}"); pg.fill("#cpName", ""); pg.click("#cpClose")
    V("window.stopped = {}; addEventListener('keydown', e => { stopped[e.code] = e.defaultPrevented; })"); [press(k, True, ctrl=True) for k in "psugc"]
    ok(V("stopped") == {"KeyP": True, "KeyS": True, "KeyU": True, "KeyG": True, "KeyC": False}, f"print, save, the page's source and Edge's own search stay switched off: {V('stopped')}")

    # ---------- in the clip window
    V("openClip(clipsCache[0])"); pg.wait_for_selector("#dlgClip[open]"); until(pg, "clipVideo.readyState > 1"); settle(pg)
    compare("in the clip window", "fm,.<>?", V("frameCenter(1)"))
    one = pg.inner_text("#dcTitle"); press("n", True); until(pg, f"$('#dcTitle').textContent !== '{one}' && clipVideo.readyState > 1"); two = pg.inner_text("#dcTitle"); press("p", True); until(pg, f"$('#dcTitle').textContent === '{one}'")
    ok({one, two} == {"First", "Second"} and pg.inner_text("#dcTitle") == one, f"N and P go to the next clip and back: {one}, {two}, {pg.inner_text('#dcTitle')}")

    # ---------- other keyboards: the letter that is typed counts wherever there is one, the key's place only in another alphabet
    K = lambda key, code, shift=False: V("([key, code, shiftKey]) => keyOf({key, code, shiftKey})", [key, code, shift])
    ok([K("\u0444", "KeyA"), K("\u0424", "KeyA", True), K("\u0431", "Comma"), K("\u042e", "Period", True), K("?", "Digit7", True)] == ["a", "a", ",", ">", "?"], "Russian: the keys with A, comma, full stop on them; ? where it is typed")
    ok([K("a", "KeyQ"), K("A", "KeyQ", True), K("m", "Semicolon"), K("\u00e9", "Digit2")] == ["a", "A", "m", "\u00e9"], "French: A is where A is printed there, and an accented letter is no shortcut")
    ok([K("Escape", "Escape"), K(" ", "Space"), K("Dead", "KeyN"), K("Process", "KeyA")] == ["Escape", " ", "Dead", "Process"], "keys with a name keep it")
    b.close()
ok(not errors, f"no errors on the page {errors}")
print(f"{sum(res)}/{len(res)} passed"); sys.exit(0 if all(res) else 1)
