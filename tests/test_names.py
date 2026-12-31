"""A clip's name is the name of its file: everything Windows allows in one is kept exactly as it was typed, in any language.
What Windows does not allow is not taken, and a message at the field says so (as Explorer does when a file is renamed), the
same in both places where a name is typed: "Name" in the New clip panel and Rename in the clip window. The server refuses such
a name with a reason; it never changes one. (The rules themselves, long names and Copy file: test_logic.py.)

    py test_names.py panel     # the New clip panel, and what a clip with such a name can do; the server's refusals
    py test_names.py rename    # Rename in the clip window (without either: both)"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASE, DESKTOP_LOG, PROJ, SHOTS
import requests
from playwright.sync_api import sync_playwright
from web import settle, until, watch

H = {"X-Voidrec": "1", "Origin": BASE}
NASTY = "100% [real] & Kai'Sa's (2v5) #1, very; long! = {ok} ~ `x` @ é 한국 😀"
FOLDER = PROJ / "games/clips"
PARTS = sys.argv[1:] or ["panel", "rename"]
res, errors = [], []


def ok(c, m):
    res.append(bool(c))
    print(("PASS " if c else "FAIL ") + m)


def files():
    return sorted(f.name for f in FOLDER.iterdir()) if FOLDER.is_dir() else []


def make(name, end=5):
    """A clip made through the API: (how the request was answered, the clip or None)."""
    r = requests.post(BASE + "/api/clips", headers=H, json={"gameId": GAME, "start": 4, "end": end, "name": name, "quality": "balanced"})
    while r.ok and (j := requests.get(f"{BASE}/api/jobs/{r.json()['jobId']}").json())["state"] not in ("done", "error"):
        time.sleep(.05)
    return r, j["clip"] if r.ok else None


GAME = requests.get(BASE + "/api/games").json()[0]["id"]
with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    # (a browser without a window has a clipboard of its own: this PC's is left alone)
    cx = b.new_context(viewport={"width": 1500, "height": 1000}, permissions=["clipboard-read", "clipboard-write"])
    pg = watch(cx.new_page())
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    pg.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" and "Failed to load resource" not in m.text else None)
    pg.goto(BASE + "/")
    pg.wait_for_selector("#glist .item[data-id]"); pg.wait_for_selector("#mlist2 .mrow"); settle(pg)
    keys, ime = pg.keyboard, cx.new_cdp_session(pg)
    tip = lambda: pg.inner_text("#nameTip") if pg.is_visible("#nameTip") else None
    LIST = "Windows doesn't allow {} in a file name"

    def paste(text):
        pg.evaluate("t => navigator.clipboard.writeText(t)", text); keys.press("Control+v")

    def field(box, where):
        """Everything a person can do in one of the two fields. It has the focus, and some text."""
        now = lambda: (pg.input_value(box), *pg.eval_on_selector(box, "b => [b.selectionStart, b.selectionEnd]"))
        places = lambda: pg.evaluate("['#clipPanel', '#cpName', '#cpCreate', '#dlgClip', '#dcName', '#dcVideo', '#video', '#tlwrap'].map(s => JSON.stringify(document.querySelector(s).getBoundingClientRect())).join()")
        keys.press("Control+a"); before, was = now(), places()
        keys.press("?")
        ok(now() == before and before[2] > 0 and tip() == LIST.format("?") + ".", f"{where}: ? is not taken, what was selected stays, and it says why: {tip()!r}")
        r = pg.evaluate("s => { const t = document.querySelector('#nameTip').getBoundingClientRect(), f = document.querySelector(s).getBoundingClientRect(); return [t.left - f.left, Math.min(Math.abs(t.top - f.bottom), Math.abs(f.top - t.bottom)), t.right <= innerWidth && t.bottom <= innerHeight && t.top >= 0]; }", box)
        ok(abs(r[0]) < 1 and r[1] < 6 and r[2] and places() == was, f"{where}: ... right at the field, and nothing moves for it ({r})")
        pg.screenshot(path=str(SHOTS / f"names_{box[1:3]}.png"))
        keys.type("Kai'Sa & Cho'Gath"); ok(now()[0] == "Kai'Sa & Cho'Gath" and tip() is None, f"{where}: the next good key goes on as if nothing had happened, and the message is gone")
        refused = {c: (keys.press(c) or tip()) for c in '\\/:*?"<>|'}
        ok(now()[0] == "Kai'Sa & Cho'Gath" and all(t == LIST.format(c) + "." for c, t in refused.items()), f"{where}: none of the nine is taken, each is named ({''.join(refused)})")
        for _ in range(6): keys.press("ArrowLeft")
        keys.press(":"); ok(now() == ("Kai'Sa & Cho'Gath", 11, 11), f"{where}: in the middle of the text the cursor stays where it is: {now()}")
        paste('a/b "c"?\td\ne'); ok(now() == ("Kai'Sa & Chab c d eo'Gath", 19, 19) and tip() == LIST.format('/ " ?') + ", so they were left out.",
                                    f"{where}: of a pasted text the rest is taken, and it says what was left out: {now()} {tip()!r}")
        keys.press("Control+z"); ok(now()[0] == "Kai'Sa & Cho'Gath", f"{where}: Ctrl+Z takes back what was pasted: {now()[0]!r}")
        paste("???"); ok(now()[0] == "Kai'Sa & Cho'Gath" and tip(), f"{where}: nothing but such characters pasted: nothing changes")
        # an input method puts its text together in the field before it is final (Korean here); it is never interrupted
        keys.press("Control+a"); keys.press("Delete")
        for t in ("ㅎ", "하", "한"): ime.send("Input.imeSetComposition", {"text": t, "selectionStart": 1, "selectionEnd": 1})
        ime.send("Input.insertText", {"text": "한"}); ok(now() == ("한", 1, 1) and tip() is None, f"{where}: Korean can be typed: {now()}")
        ime.send("Input.imeSetComposition", {"text": "a?b", "selectionStart": 3, "selectionEnd": 3}); half = now()[0]
        ime.send("Input.insertText", {"text": "a?b"}); ok(half == "한a?b" and now() == ("한ab", 3, 3) and "allow ? in" in (tip() or ""), f"{where}: ... and a ? from an input method goes when it is done: {half!r} -> {now()}")
        if box == "#cpName": ok(until(pg, "!document.querySelector('#nameTip').matches(':popover-open')"), f"{where}: the message goes away by itself")
        keys.press("Control+a"); paste(NASTY); ok(now()[0] == NASTY and tip() is None, f"{where}: everything else is taken as it is: {now()[0]}")

    # (every height something has from now on, in __sizes)
    HEIGHTS = "s => { const sizes = window.__sizes = new Set(), f = () => { sizes.add(document.querySelector(s).offsetHeight); requestAnimationFrame(f); }; f(); }"

    if "panel" in PARTS:
        # ---------- the New clip panel
        pg.hover("#mlist2 .mrow >> nth=0"); pg.click("#mlist2 .mrow >> nth=0 >> [data-cut]"); pg.wait_for_selector("#clipPanel:not([hidden])"); settle(pg)
        pg.evaluate("setClip(4, 5)"); pg.click("#cpName"); keys.type("Penta"); field("#cpName", "New clip")
        pg.click("#cpCreate"); until(pg, "document.querySelector('#toast').matches(':popover-open')")
        ok(files() == [NASTY + ".mp4"], f"the file has exactly the name that was typed: {files()}")
        ok(pg.inner_text("#toast span").startswith(f'Clip saved: "{NASTY}" ('), f"the message names it: {pg.inner_text('#toast span')}")
        pg.click("#tabs [data-tab=clips]"); pg.wait_for_selector("#clist .clipitem"); settle(pg)
        ok(pg.inner_text("#clist .champ") == NASTY, "the list shows it as it is")
        clip = requests.get(BASE + "/api/clips").json()[0]
        v = requests.get(f"{BASE}/api/clips/{clip['id']}/video", headers={"Range": "bytes=0-9"})
        ok(clip["name"] == NASTY and clip["hasThumb"] and v.status_code == 206, f"it has its picture, and plays ({v.status_code})")
        seen = len(DESKTOP_LOG.read_text(encoding="utf-8").splitlines()) if DESKTOP_LOG.is_file() else 0
        for what in ("reveal", "copy", "drag"): requests.post(f"{BASE}/api/clips/{clip['id']}/{what}", headers=H)
        did = DESKTOP_LOG.read_text(encoding="utf-8").splitlines()[seen:]
        ok([d.split("\t")[0] for d in did] == ["reveal", "copy", "drag-file"] and all(d.split("\t")[1] == str(FOLDER / f"{NASTY}.mp4") for d in did), "Show in folder, Copy file and dragging it get that file")
        # a name Windows keeps for itself is only known when the clip is made: the reason is at the field too, and the panel does not jump
        pg.evaluate("document.querySelector('#toast').hidePopover()")      # (it lies over Create clip for 12 s)
        pg.click("#tabs [data-tab=games]"); pg.hover("#mlist2 .mrow >> nth=0"); pg.click("#mlist2 .mrow >> nth=0 >> [data-cut]"); pg.wait_for_selector("#clipPanel:not([hidden])"); settle(pg)
        pg.click("#cpName"); keys.type("con"); pg.evaluate(HEIGHTS, "#clipPanel"); pg.click("#cpCreate"); until(pg, "document.querySelector('#nameTip').matches(':popover-open')"); settle(pg)
        ok(tip() == 'Windows doesn\'t allow a file called "con".' and pg.evaluate("document.activeElement.id") == "cpName" and len(pg.evaluate("[...__sizes]")) == 1 and pg.is_enabled("#cpCreate"),
           f"a name Windows keeps for itself: refused at the field, which can be typed in at once ({tip()!r}, panel {pg.evaluate('[...__sizes]')}px)")
        pg.screenshot(path=str(SHOTS / "names_refused.png"))
        keys.type("x"); ok(tip() is None and pg.input_value("#cpName") == "conx", "... and typing on takes the message away")
        keys.press("?"); pg.click("#cpClose"); ok(tip() is None, "closing the panel does too")

        # ---------- through the API: refused with a reason, never changed
        for name, why in (("a?b", LIST.format("?") + "."), ("nul", 'Windows doesn\'t allow a file called "nul".'), ("...", "A name needs more than full stops.")):
            r, _ = make(name); q = requests.post(f"{BASE}/api/clips/{clip['id']}/rename", headers=H, json={"name": name})
            ok(r.status_code == 400 and r.json() == {"error": why, "field": "name"} and q.status_code == 409 and q.json()["error"] == why, f"the server refuses {name!r}, for a new clip and a rename: {r.json()}")
        ok(files() == [NASTY + ".mp4"], "... and nothing was made or renamed")
        ok(make(f" {NASTY} ")[1]["file"] == f"{NASTY} (2).mp4", "a second clip of that name gets a number (and spaces around a name are dropped)")
        auto = make("", 5.5)[1]["name"]; ok(auto.startswith("Kai'Sa 20"), f"without a name it is the champion, spelled as in the game, and the time: {auto}")
        room = 259 - len(str(FOLDER)) - 1 - len(".mp4"); long = "x" * room
        first, second = make(long)[1]["name"], make(long)[1]["name"]
        ok(first == long and second == long[:-4] + " (2)", f"the longest name that fits ({room} characters) works, with a number after it too")
        r, _ = make(long + "x"); ok(r.status_code == 400 and "is 1 character too long" in r.json()["error"], f"one more is refused: {r.json()['error']}")
        ok(all(f.endswith(".mp4") for f in files()) and len(files()) == 5, f"only the videos are in the folder: {[f[-20:] for f in files()]}")

    if "rename" in PARTS:
        # ---------- the clip window: Rename
        make(NASTY); mine = make("plain", 5.5)[1]["name"]
        (FOLDER / f"{mine}.mp4").rename(FOLDER / "it's  100% [mine] & more.mp4")            # (in Explorer; two spaces. It is found by its size, so it has a length of its own)
        pg.click("#tabs [data-tab=clips]"); row = "#clist .clipitem:has-text('100% [mine]')"; pg.wait_for_selector(row); settle(pg)
        ok(pg.inner_text(row + " .champ") == "it's  100% [mine] & more", f"a clip renamed in Explorer is found again under such a name: {pg.inner_text(row + ' .champ')!r}")
        pg.click(row); pg.wait_for_selector("#dlgClip[open]"); settle(pg)
        pg.click("#dcRename"); field("#dcName", "Rename")
        pg.evaluate(HEIGHTS, "#dlgClip"); keys.press("Enter"); until(pg, "document.querySelector('#nameTip').matches(':popover-open')"); settle(pg)
        ok("There is already a file called" in tip() and pg.evaluate("document.activeElement.id") == "dcName" and len(pg.evaluate("[...__sizes]")) == 1,
           f"a name that is taken: refused at the field, and the window keeps its size ({pg.evaluate('[...__sizes]')}px)")
        pg.screenshot(path=str(SHOTS / "names_taken.png"))
        keys.press("End"); keys.type(" again..."); ok(tip() is None, "... typing on takes the message away"); keys.press("Enter")
        until(pg, "document.querySelector('#dcForm').hidden"); settle(pg)
        ok(pg.inner_text("#dcTitle") == NASTY + " again..." and f"{NASTY} again....mp4" in files() and pg.evaluate("[...__sizes].length === 1 && !document.querySelector('#dcVideo').style.height"),
           f"the clip and its file have the new name, full stops at the end and all: {pg.inner_text('#dcTitle')}")
        pg.click("#dcRename"); keys.press("?"); keys.press("Escape"); ok(tip() is None and pg.is_visible("#dlgClip") and pg.is_hidden("#dcForm"), "Esc takes the field and the message away")
    b.close()

print("\nconsole/page errors:", errors or "none")
print(f"{res.count(True)} passed, {res.count(False)} failed")
raise SystemExit(1 if False in res or errors else 0)
