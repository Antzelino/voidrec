import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASE, SHOTS, ffmpeg
FFMPEG = ffmpeg()
import requests, time
from playwright.sync_api import sync_playwright
from web import settle, until, watch
B=BASE; H={"X-Voidrec":"1","Origin":B}
res=[]
def ok(c,m): res.append(c); print(("PASS " if c else "FAIL ")+m)
g=requests.get(B+"/api/games").json()[0]["id"]
j=requests.post(B+"/api/clips",headers=H,json={"gameId":g,"start":4,"end":8,"name":"Row delete","quality":"balanced"}).json()["jobId"]
while requests.get(f"{B}/api/jobs/{j}").json()["state"] not in("done","error"): time.sleep(.1)
with sync_playwright() as p:
    b=p.chromium.launch(); pg=watch(b.new_page(viewport={"width":1500,"height":1000})); pg.goto(B)
    # ---------- Space in the clip window plays / pauses, one press once, whatever was clicked last (it used to press Rename)
    until(pg, "clipsCache.length === 1"); settle(pg)
    pg.evaluate("window.did = []; for (const t of ['play', 'pause']) dcVideo.addEventListener(t, () => did.push(t)); dcVideo.loop = true")
    focus = lambda: pg.evaluate("document.activeElement.id"); shown = lambda: pg.is_visible("#dlgClip") and not pg.is_visible("#dcName")
    ringed = lambda: pg.evaluate("[...document.querySelectorAll('#dlgClip *')].filter(e => getComputedStyle(e).outlineStyle !== 'none').map(e => e.id)")
    def press(key=" ", waits=False):
        pg.evaluate("did.length = 0"); pg.keyboard.press(key)
        if waits: until(pg, "did.length", timeout=5000)
        settle(pg); return pg.evaluate("did")
    def toggles(what):
        s = [press(waits=True), press(waits=True)]; ok(sorted(s) == [["pause"], ["play"]] and shown(), f"Space plays / pauses the clip {what}: {s}")
    pg.evaluate("openClip(clipsCache[0])"); pg.wait_for_selector("#dlgClip[open]"); settle(pg)
    ok(pg.inner_text("#dcTitle") == "Row delete" and pg.is_hidden("#p-clips") and focus() == "dlgClip", "a clip can be opened from anywhere, before the Clips tab ever was")
    pg.keyboard.press("Escape"); until(pg, "!dlgClip.open")
    pg.click("#tabs [data-tab=clips]"); pg.wait_for_selector("#clist .clipitem")
    pg.click("#clist .clipitem >> nth=0", position={"x": 150, "y": 20}); pg.wait_for_selector("#dlgClip[open]"); settle(pg)
    ok(focus() == "dlgClip" and ringed() == [], f"a clip that was clicked opens with no button in focus: {focus()}")
    toggles("that was just opened")
    pg.evaluate("did.length = 0"); [pg.keyboard.down(" ") for _ in range(4)]; pg.keyboard.up(" "); until(pg, "did.length", timeout=5000); settle(pg)
    ok(pg.evaluate("did.length") == 1, f"holding Space down counts as one press: {pg.evaluate('did')}")
    pg.screenshot(path=str(SHOTS / "clips2_space.png"))
    v = pg.locator("#dcVideo").bounding_box(); at = lambda x, y: (pg.mouse.click(v["x"] + x, v["y"] + y), settle(pg))
    at(v["width"] / 2, 60); ok(focus() == "dcVideo", "(a click on the picture gives the video the focus)"); toggles("after a click on the picture")
    pg.evaluate("dcVideo.pause(); dcVideo.currentTime = 0"); settle(pg); at(v["width"] * .75, v["height"] - 22)
    ok(pg.evaluate("dcVideo.currentTime") > 2, "(a click on the browser's own time bar jumps)"); toggles("after a click on the time bar")
    at(v["width"] - 73, v["height"] - 49); until(pg, "document.fullscreenElement"); settle(pg); toggles("in full screen")
    ok(pg.evaluate("document.fullscreenElement?.id") == "dcVideo", "... which it does not leave"); pg.evaluate("document.exitFullscreen()"); until(pg, "!document.fullscreenElement"); settle(pg)
    pg.click("#dcCopy"); settle(pg); toggles("after a click on a button")
    # renaming: Space is a character, and afterwards plays again
    pg.click("#dcRename"); settle(pg); pg.evaluate("did.length = 0"); pg.keyboard.type("My own name"); settle(pg)
    ok(pg.input_value("#dcName") == "My own name" and pg.evaluate("did") == [], f"while renaming, Space types a space: {pg.input_value('#dcName')!r}")
    pg.keyboard.press("Escape"); settle(pg); toggles("after Esc in Rename")
    pg.click("#dcRename"); pg.keyboard.type("My own name"); pg.keyboard.press("Enter"); until(pg, "dcTitle.textContent === 'My own name' && dcVideo.readyState >= 1"); settle(pg)
    toggles("after a new name")
    # moving around with Tab: a button in focus has the ring, and is what Space and Enter press
    pg.keyboard.press("Tab"); ok(focus() == "dcRename" and ringed() == ["dcRename"], f"Tab goes to the first button, with a ring: {focus()} {ringed()}")
    s = press(); ok(pg.is_visible("#dcName") and s == [], "Space presses the button in focus")
    pg.keyboard.press("Escape"); settle(pg); ok(shown() and ringed() == ["dcRename"], f"Esc goes back to that button: {ringed()}")
    s = press("Enter"); ok(pg.is_visible("#dcName") and s == [], "Enter presses it too"); pg.keyboard.press("Escape"); settle(pg)
    pg.keyboard.press("Tab"); pg.keyboard.press("Tab"); ok(focus() == "dcVideo", "(Tab, Tab: the video)"); toggles("when Tab went to the video")
    # the question on top of it: Space is Cancel there, and does nothing to the clip behind
    pg.click("#dcDelete"); pg.wait_for_selector("#dlgAsk[open]"); pg.click("#askText"); s = press(); ok(s == [] and pg.is_visible("#dlgAsk"), f"Space does nothing to the clip behind a question: {s}")
    pg.keyboard.press("Escape"); until(pg, "!dlgAsk.open"); pg.click("#dcDelete"); pg.wait_for_selector("#dlgAsk[open]"); settle(pg); s = press()
    ok(s == [] and not pg.is_visible("#dlgAsk") and shown() and len(requests.get(B+"/api/clips").json()) == 1, "Space on the Delete question is Cancel")
    toggles("after the question")
    pg.click("#dcClose"); until(pg, "!dlgClip.open")

    row=pg.locator("#clist .clipitem >> nth=0"); row.hover()
    ok(pg.is_visible("#clist .clipitem .acts [data-act=del]"), "clip rows show Delete on hover")
    row.click(position={"x":150,"y":20}); pg.wait_for_selector("#dlgClip[open]")
    ok(pg.query_selector("#dcDownload") is None and pg.query_selector("#dcDrag") is None and "Download" not in pg.inner_text("#dlgClip"), "no Download / Drag file in the clip window")
    pg.click("#dcClose"); row.hover()
    pg.click("#clist .clipitem .acts [data-act=del]"); pg.click("#askOk"); until(pg, "!document.querySelector('#clist .clipitem')"); settle(pg)
    ok(pg.locator("#clist .clipitem").count()==0 and requests.get(B+"/api/clips").json()==[], "Delete on the row removes the clip and its file")
    b.close()
print(sum(res),"passed",res.count(False),"failed")

sys.exit(1 if False in res else 0)
