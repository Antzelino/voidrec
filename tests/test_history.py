"""History by day (a day is a calendar date, "Today" becomes "Yesterday" at midnight in a window that stays open), and the search box over
History and Clips: what it finds, the way back, and that nothing else is disturbed by it (the player's keys, the open game, the
width of the left column, a game that was just saved)."""
import json
import os
import sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASE, NO_DRIVE, PROJ, SHOTS
from playwright.sync_api import sync_playwright
from web import settle, until, watch

res, errs = [], []


def ok(c, m):
    res.append(bool(c)); print(("PASS " if c else "FAIL ") + m)


# ---------------------------------------------------------------- a library of a few days, made from the fixture's game
games, records = PROJ / "games", PROJ / "library" / "games"
source = json.loads(next(records.glob("*_KaiSa.json")).read_text(encoding="utf-8")); video = games / source["video"]["file"]
MULTI = {2: "Double Kill", 3: "Triple Kill", 4: "Quadra Kill", 5: "Penta Kill"}


def game(started, champion, result, tier=0, mode="KIWI"):
    g = json.loads(json.dumps(source)); t = datetime.fromisoformat(started); gid = f"{t:%Y-%m-%d_%H-%M-%S}_{''.join(filter(str.isalpha, champion))}"
    g.update(id=gid, startedAt=started, result=result, resultAsked=True, gameMode=mode); g["video"]["file"] = f"{gid}.mp4"; g["players"][g["me"]["index"]]["champion"] = champion
    g["markers"] = [m for m in g["markers"] if not (m["type"] == "kill" and m.get("tier"))] + ([{"id": "m", "t": 4, "tEnd": 6, "tier": tier, "type": "kill", "label": f"{champion}: {MULTI[tier]}", "data": {}}] if tier else [])
    os.link(video, games / f"{gid}.mp4"); (records / f"{gid}.json").write_text(json.dumps(g), encoding="utf-8")
    return gid


def clip(cid, name, champion, created):
    where = PROJ / "library" / "clips"; where.mkdir(parents=True, exist_ok=True); (games / "clips").mkdir(exist_ok=True); os.link(video, games / "clips" / f"{name}.mp4")
    (where / f"{cid}.json").write_text(json.dumps({"id": cid, "name": name, "file": f"{name}.mp4", "gameId": None, "champion": champion, "createdAt": created, "duration": 5.0, "quality": "balanced", "bytes": 1}), encoding="utf-8")


keep = PROJ / "source.mp4"; os.link(video, keep)
for f in (*records.glob("*.json"), *games.glob("*.mp4")): f.unlink()
video = keep
LATE = game("2026-12-29T23:10:00", "Shaco", "Win", 5)
EARLY = game("2026-12-29T00:20:00", "Zoe", "Lose", 2)               # (after midnight: this day's, not the evening before's)
CHO = game("2026-12-28T23:55:00", "Cho'Gath", "Win")
SHACO2 = game("2026-12-28T12:00:00", "Shaco", "Lose", 2)
OPEN = game("2026-12-27T21:00:00", "Kai'Sa", None, 3)
SHACO3 = game("2026-12-25T20:00:00", "Shaco", "Win", 3, "ARAM")
game("2026-12-25T19:00:00", "Twisted Fate", "Lose", 0, "ARAM"); game("2026-12-25T18:00:00", "Miss Fortune", "Lose")
game("2026-11-30T20:00:00", "Nunu & Willump", "Win", 3); game("2026-11-30T19:00:00", "Tristana", "Lose", 4); game("2025-12-29T19:00:00", "Malphite", "Win")
clip("c1", "Insane steal", "Shaco", "2026-12-29T23:40:00"); clip("c2", "Kai'Sa's 1v5 (penta)", "Kai'Sa", "2026-12-28T10:00:00"); clip("c3", "Look at Brand", "Shaco", "2026-12-12T10:00:00")

LOOK = """() => { const seen = e => e.checkVisibility(), t = s => seen($(s)) ? $(s).innerText : null;
  return {days: [...document.querySelectorAll('#glist .dayhead')].filter(seen).map(d => [...d.children].map(e => e.textContent).filter(Boolean).join(' | ')), rows: [...document.querySelectorAll('#glist .item.game')].filter(seen).map(r => r.dataset.id),
    clips: [...document.querySelectorAll('#clist .clipitem .champ')].filter(seen).map(e => e.textContent), said: t('#findSaid'), none: [...document.querySelectorAll('.item.none')].filter(seen).map(e => e.textContent).join(), box: findBox.value, off: findBox.disabled,
    x: seen($('#findX')), typing: document.activeElement === findBox, wide: [sideLo, $('#side').offsetWidth], open: S.cur && S.cur.id}; }"""

# what a search must find: typed -> the champions of these games (None: no search, "": nothing). All on a Wednesday in June, unless it says more
PLAYED = [*({"champion": c, "startedAt": "2026-06-03T20:00:00", "mode": "ARAM Mayhem"} for c in ("Cho'Gath", "Kai'Sa", "Nunu & Willump", "Miss Fortune", "Twisted Fate", "Master Yi", "Malphite", "Malzahar", "Maokai", "Morgana",
          "Mordekaiser", "Tristana", "Tryndamere", "Janna", "Jarvan IV", "Vi", "Viktor", "Lux", "Lee Sin", "LeBlanc", "Dr. Mundo", "K'Sante", "Samira", "Ashe", "Aurelion Sol", "Wukong", "Heimerdinger")),
          {"champion": "Shaco", "startedAt": "2026-12-29T20:00:00", "mode": "ARAM Mayhem", "result": "Win", "bestTier": 5, "bestLabel": "Penta Kill"}, {"champion": "Shaco", "startedAt": "2026-12-28T20:00:00", "mode": "ARAM", "result": "Lose", "bestTier": 3, "bestLabel": "Triple Kill"},
          {"champion": "Zoe", "startedAt": "2026-05-12T20:00:00", "mode": "ARAM", "result": "Lose", "bestTier": 1, "bestLabel": "Nothing"}, {"champion": "Zed", "startedAt": "2026-01-05T20:00:00", "mode": "Arena", "result": "Win", "bestTier": 2, "bestLabel": "Double Kill"}]
FINDS = {
    # a champion: each word of the name, written together, the initials; capitals, accents and punctuation do not matter
    "chogath": "Cho'Gath", "cho gath": "Cho'Gath", "CHO'GATH": "Cho'Gath", "gath": "Cho'Gath", "kaisa": "Kai'Sa", "kai'sa": "Kai'Sa", "kai’sa": "Kai'Sa", "kai sa": "Kai'Sa", "nunu": "Nunu & Willump", "willump": "Nunu & Willump",
    "nunu & willump": "Nunu & Willump", "mf": "Miss Fortune", "tf": "Twisted Fate", "j4": "Jarvan IV", "yi": "Master Yi", "lb": "LeBlanc", "mundo": "Dr. Mundo", "dr.mundo": "Dr. Mundo", "ksante": "K'Sante", "k'sante": "K'Sante", "heimer": "Heimerdinger", "Tristána": "Tristana",
    # only what starts with it: no surprises from the middle of a word
    "sin": "Lee Sin", "ana": "", "ed": "", "rtune": "", "aco": "",
    # where a word can mean two things, the likeliest: a champion before a day, a mode or a multikill; "vi" is Vi; a whole word before the start of one
    "ma": "Malphite, Malzahar, Maokai, Master Yi", "mal": "Malphite, Malzahar", "mo": "Mordekaiser, Morgana", "mon": "Shaco, Zed", "lo": "Shaco, Zoe", "l": "Lux, Lee Sin, LeBlanc", "vi": "Vi", "vik": "Viktor", "tri": "Tristana", "trip": "Shaco", "ja": "Janna, Jarvan IV", "janu": "Zed",
    "sa": "K'Sante, Kai'Sa, Samira", "w": "Wukong, Nunu & Willump", "win": "Shaco, Zed", "as": "Ashe, Aurelion Sol", "may": "Zoe",
    # result, mode, multikill, day
    "won": "Shaco, Zed", "wins": "Shaco, Zed", "lose": "Shaco, Zoe", "lost": "Shaco, Zoe", "loss": "Shaco, Zoe", "penta": "Shaco", "penta kill": "Shaco", "pentakill": "Shaco", "double": "Zed", "quadra": "", "arena": "Zed", "zoe ar": "Zoe", "zoe aram": "Zoe", "zed aram": "", "zoe mayhem": "", "mal mayhem": "Malphite, Malzahar",
    "today": "Shaco", "yesterday": "Shaco", "monday": "Shaco, Zed", "december": "Shaco", "2026-12-29": "Shaco", "12-29": "Shaco", "12/29": "Shaco", "29": "Shaco", "12": "Zoe", "12-": "Shaco", "1-5": "Zed", "01-05": "Zed", "2025": "",
    # every word must fit, in any order, also while the last one is still being typed
    "shaco win": "Shaco", "win shaco": "Shaco", "shaco w": "Shaco", "shaco lo": "Shaco", "shaco penta lose": "", "zed double jan": "Zed", "  ": None, "&": None,
    # one slip in a champion's name, from four letters on, and only when nothing fits
    "shcao": "Shaco", "tristanna": "Tristana", "malpihte": "Malphite", "hsaco": "Shaco", "morgna": "Morgana", "heimr": "", "hiemer": "Heimerdinger", "shcao win": "Shaco", "vikt": "Viktor", "asche": "Ashe", "shc": "", "pneta": "", "sahcoo": ""}
# Every champion there is (Dec 2026)
CHAMPIONS = """Aatrox,Ahri,Akali,Akshan,Alistar,Ambessa,Amumu,Anivia,Annie,Aphelios,Ashe,Aurelion Sol,Aurora,Azir,Bard,Bel'Veth,Blitzcrank,Brand,Braum,Briar,Caitlyn,Camille,Cassiopeia,Cho'Gath,Corki,Darius,Diana,Dr. Mundo,Draven,Ekko,Elise,Evelynn,Ezreal,Fiddlesticks,Fiora,Fizz,Galio,Gangplank,Garen,Gnar,Gragas,Graves,Gwen,Hecarim,Heimerdinger,Hwei,Illaoi,Irelia,Ivern,Janna,Jarvan IV,Jax,Jayce,Jhin,Jinx,K'Sante,Kai'Sa,Kalista,Karma,Karthus,Kassadin,Katarina,Kayle,Kayn,Kennen,Kha'Zix,Kindred,Kled,Kog'Maw,LeBlanc,Lee Sin,Leona,Lillia,Lissandra,Locke,Lucian,Lulu,Lux,Malphite,Malzahar,Maokai,Master Yi,Mel,Milio,Miss Fortune,Mordekaiser,Morgana,Naafiri,Nami,Nasus,Nautilus,Neeko,Nidalee,Nilah,Nocturne,Nunu & Willump,Olaf,Orianna,Ornn,Pantheon,Poppy,Pyke,Qiyana,Quinn,Rakan,Rammus,Rek'Sai,Rell,Renata Glasc,Renekton,Rengar,Riven,Rumble,Ryze,Samira,Sejuani,Senna,Seraphine,Sett,Shaco,Shen,Shyvana,Singed,Sion,Sivir,Skarner,Smolder,Sona,Soraka,Swain,Sylas,Syndra,Tahm Kench,Taliyah,Talon,Taric,Teemo,Thresh,Tristana,Trundle,Tryndamere,Twisted Fate,Twitch,Udyr,Urgot,Varus,Vayne,Veigar,Vel'Koz,Vex,Vi,Viego,Viktor,Vladimir,Volibear,Warwick,Wukong,Xayah,Xerath,Xin Zhao,Yasuo,Yone,Yorick,Yunara,Yuumi,Zaahen,Zac,Zed,Zeri,Ziggs,Zilean,Zoe,Zyra""".split(",")

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"]); pg = watch(b.new_page(viewport={"width": 1400, "height": 620}))
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("dialog", lambda d: errs.append(f"browser pop-up: {d.message}"))
    pg.clock.set_fixed_time(datetime(2026, 12, 29, 23, 59, 40))
    look = lambda: pg.evaluate(LOOK)

    def ready():
        pg.goto(BASE + "/"); until(pg, "typeof S !== 'undefined' && S.cur && !document.documentElement.classList.contains('opening')"); settle(pg); pg.evaluate("video.pause()"); settle(pg)

    def typed(text):
        pg.fill("#findText", text); return look()
    ready()

    # ---------------------------------------------------------------- by day
    a = look()
    ok(a["days"][:4] == ["Today | 2026-12-29 | 1 won · 1 lost", "Yesterday | 2026-12-28 | 1 won · 1 lost", "Sunday | 2026-12-27", "Friday | 2026-12-25 | 1 won · 2 lost"] and a["days"][-1] == "Monday | 2025-12-29 | 1 won",
       f"a heading for each day, from midnight to midnight, with its date and what was won and lost (a game without a result is neither): {a['days']}")
    ok(a["rows"][:4] == [LATE, EARLY, CHO, SHACO2] and len(a["rows"]) == 11, "the games are in the same order as before, newest first")
    row = pg.inner_text(f"#glist .item[data-id='{LATE}'] .r2 .sub")
    ok(row.startswith("23:10 · 0:1") and row.split(" · ")[2] == "ARAM Mayhem" and "2026" not in row, f"a row has the time, length, mode and size, and no date: {row}")
    pg.screenshot(path=str(SHOTS / "history_days.png"))
    pg.evaluate("$('#glist').scrollTop = 200"); settle(pg)
    TOP = """(() => { const l = $('#glist').getBoundingClientRect(), h = [...document.querySelectorAll('#glist .dayhead')].map(e => e.getBoundingClientRect()).filter(r => Math.abs(r.top - l.top) < 1), at = document.elementFromPoint(l.left + 20, l.top + 10), f = getComputedStyle($('#p-games'), '::before');
      return {day: at.closest('.dayhead')?.textContent.slice(0, 9), high: h.at(-1)?.height, fade: parseFloat(f.top), shown: f.opacity}; })()"""
    until(pg, "getComputedStyle($('#p-games'), '::before').opacity === '1'"); t = pg.evaluate(TOP)
    ok(t["day"] == "Yesterday" and t["high"] == t["fade"] and t["shown"] == "1", f"scrolled, the day stays at the top, with the fade right under it: {t}"); pg.screenshot(path=str(SHOTS / "history_days_scrolled.png"), clip=pg.locator("#side").bounding_box())
    pg.evaluate("$('#glist').scrollTop = 1e6; document.querySelectorAll('#glist .item')[3].scrollIntoView({block: 'nearest'})"); settle(pg)
    ok(pg.evaluate("(() => { const r = document.querySelectorAll('#glist .item')[3].getBoundingClientRect(); return document.elementFromPoint(r.left + 80, r.top + 3)?.closest('.item')?.dataset.id; })()") == SHACO2, "a row scrolled into view is not under the day's heading")
    # midnight, in a window that stays open; the rows are made anew only then. (Once before: some champions have no picture here)
    pg.evaluate("look()"); settle(pg); pg.evaluate("$('#glist').scrollTop = 0; window.first = $('#glist .item'); look()"); settle(pg); same = pg.evaluate("window.first === $('#glist .item')")
    pg.clock.set_fixed_time(datetime(2026, 12, 30, 0, 0, 8)); pg.evaluate("look()"); settle(pg); d = look()["days"]
    ok(same and d[:3] == ["Yesterday | 2026-12-29 | 1 won · 1 lost", "Monday | 2026-12-28 | 1 won · 1 lost", "Sunday | 2026-12-27"], f"after midnight, Today is Yesterday: {d[:3]}")
    pg.clock.set_fixed_time(datetime(2026, 12, 29, 12)); pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); until(pg, "$('#glist .dayhead b').textContent === 'Today'")
    ok(look()["days"][0].startswith("Today"), "... and a window that was not on screen looks at once when it is again")

    # ---------------------------------------------------------------- what is found (search() itself)
    got = pg.evaluate("""([played, finds]) => { const all = played.map(searchable), by = new Map(all.map((x, i) => [x, played[i].champion]));
      return finds.map(t => { const r = search(t, all); return r && [...new Set(r.map(x => by.get(x)))].sort().join(', '); }); }""", [PLAYED, list(FINDS)])
    want = [None if w is None else ", ".join(sorted(w.split(", "))) for w in FINDS.values()]; wrong = {t: f"{g} (not {w})" for t, g, w in zip(FINDS, got, want) if g != w}
    ok(not wrong, f"{len(FINDS)} searches find what a player would expect: {wrong}")
    other = pg.evaluate("""names => { const all = names.map(n => searchable({champion: n})), out = [];
      names.forEach((n, i) => { for (const t of [n, n.toLowerCase().replace(/[^a-z]/g, '')]) {
        if (!search(t, all).includes(all[i]) || (t === 'vi' && search(t, all).length > 1)) out.push(`${t} does not find ${n}`);
        const wrong = search(t, all.filter(x => x !== all[i])).map(x => names[all.indexOf(x)]); if (wrong.length && t.toLowerCase() !== 'vi') out.push(`${t} finds ${wrong}`); } });
      for (const w of [...WEEKDAYS, ...MONTHS, 'win', 'won', 'lose', 'lost', 'loss', 'aram', 'mayhem', 'penta', 'quadra', 'triple', 'double', 'today', 'yesterday']) if (search(w, all).length) out.push(w + ' finds a champion');
      return out; }""", CHAMPIONS)
    ok(not other, f"each of the {len(CHAMPIONS)} champions is found by its name, and one you have no games of never brings up another; no other word is taken for a champion: {other}")

    # ---------------------------------------------------------------- typing in the box
    pg.click(f"#glist .item[data-id='{OPEN}'] .champ"); until(pg, f"S.cur.id === '{OPEN}'"); settle(pg); pg.evaluate("video.pause(); window.first = $('#glist .item')"); before = look()
    state = lambda: pg.evaluate("[video.paused, video.muted, video.currentTime, S.clip, !!document.fullscreenElement, !!$('dialog[open]')]"); was = state()
    pg.keyboard.press("Control+f"); ok(look()["typing"], "Ctrl+F goes to the search box")
    pg.keyboard.type("shaco"); a = look(); pg.keyboard.type(" win"); b2 = look()
    ok(a["rows"] == [LATE, SHACO2, SHACO3] and a["said"] == "3 of 11 games · 2 won · 1 lost" and a["days"] == ["Today | 2026-12-29 | 1 won", "Yesterday | 2026-12-28 | 1 lost", "Friday | 2026-12-25 | 1 won"], f"shaco: those games, still by day, with each day's own numbers: {a['said']} / {a['days']}")
    ok(b2["rows"] == [LATE, SHACO3] and b2["said"] == "2 of 11 games · 2 won", f"shaco win: only what was won: {b2['said']}")
    pg.screenshot(path=str(SHOTS / "history_search.png"))
    pg.keyboard.press("Control+a"); pg.keyboard.type("fc mnp?, .io"); settle(pg); ok(state() == was, f"typing never works the player: {was} -> {state()}"); n = look()
    ok(n["rows"] == [] and n["days"] == [] and n["said"] == "0 of 11 games" and n["none"].startswith('No games found for "fc mnp?, .io". Try a champion'), f"nothing found: it says so: {n['none']}"); pg.screenshot(path=str(SHOTS / "history_search_none.png"), clip=pg.locator("#side").bounding_box())
    ok(n["open"] == OPEN and pg.evaluate("window.first === $('#glist .item')"), "the open game stays open though its row is not in the list, and no row was made anew by typing")
    pg.keyboard.press("Escape"); c = look(); ok(c["rows"] == before["rows"] and c["days"] == before["days"] and c["box"] == "" and c["said"] is None and c["typing"] and not c["none"], "Esc empties the box: the whole list is back")
    pg.keyboard.press("Escape"); ok(not look()["typing"], "... and once more leaves it")
    widths = {tuple(typed(t)["wide"]) for t in ("s", "sh", "zoe", "nothing at all", "win", "")}; ok(widths == {tuple(before["wide"])}, f"the left column keeps its width whatever is typed: {widths}")
    typed("zoe"); pg.click("#findText"); pg.keyboard.press("End"); pg.click("#findX"); c = look(); ok(c["rows"] == before["rows"] and c["typing"] and not c["x"], "the x empties the box too, and typing can go on")
    typed("zoe"); pg.keyboard.press("Enter"); c = look(); ok(not c["typing"] and c["rows"] == [EARLY], "Enter leaves the box, what is typed stays"); pg.click("#findX"); pg.keyboard.press("Space"); settle(pg)
    ok(pg.evaluate("!video.paused") and look()["box"] == "", "... and then a click on the x does not take the keys back: Space plays"); pg.keyboard.press("Space"); settle(pg)

    # ---------------------------------------------------------------- a game chosen from what was found; the 10 s look; results that arrive later
    typed("zoe"); r = pg.locator(f"#glist .item[data-id='{EARLY}'] .champ").bounding_box(); pg.mouse.move(r["x"] + 4, r["y"] + 4); pg.mouse.down(); pg.evaluate("look()"); pg.mouse.up(); until(pg, f"S.cur.id === '{EARLY}'"); settle(pg)
    a = look(); ok(a["open"] == EARLY and a["rows"] == [EARLY] and pg.locator("#glist .sel").get_attribute("data-id") == EARLY and not a["typing"], "a click on a game that was found opens it, also while the list is looked at again, and the search stays")
    pg.evaluate("video.pause()"); typed("won"); f = records / f"{OPEN}.json"; g = json.loads(f.read_text(encoding="utf-8")); f.write_text(json.dumps({**g, "result": "Win"}), encoding="utf-8")
    pg.evaluate("look()"); until(pg, f"$(\"#glist .item[data-id='{OPEN}']\").checkVisibility()"); a = look()
    ok(OPEN in a["rows"] and "Sunday | 2026-12-27 | 1 won" in a["days"] and EARLY not in a["rows"], f"a result that arrives later: the game now fits \"won\", and its day counts it: {a['said']}"); settle(pg)

    # ---------------------------------------------------------------- the Clips tab: the same box
    typed("shaco"); pg.click("#tabs [data-tab=clips]"); settle(pg); a = look()
    ok(a["box"] == "shaco" and a["clips"] == ["Insane steal", "Look at Brand"] and a["said"] == "2 of 3 clips", f"what is typed stays, and filters the clips by their champion: {a['clips']}, {a['said']}"); pg.screenshot(path=str(SHOTS / "history_search_clips.png"), clip=pg.locator("#side").bounding_box())
    got = {t: typed(t)["clips"] for t in ("steal", "eal", "kaisa", "kai'sa's", "1v5", "penta", "brand", "today", "monday", "12-12", "shcao")}; I, K, B = "Insane steal", "Kai'Sa's 1v5 (penta)", "Look at Brand"
    ok(got == {"steal": [I], "eal": [], "kaisa": [K], "kai'sa's": [K], "1v5": [K], "penta": [K], "brand": [B], "today": [I], "monday": [K], "12-12": [B], "shcao": [I, B]}, f"... by any word of the name, and by the day: {got}")
    n = typed("nothing"); ok(n["none"].startswith('No clips found for "nothing". Try a word of the name') and n["said"] == "0 of 3 clips", f"nothing found: {n['none']}")
    typed("brand"); pg.click("#clist .clipitem:visible"); pg.wait_for_selector("#dlgClip[open]"); ok(pg.inner_text("#dcTitle") == B, "a click on a clip that was found opens that clip"); pg.keyboard.press("Control+f"); ok(not look()["typing"], "... and Ctrl+F does nothing behind it"); pg.click("#dcClose")
    pg.hover("#clist .clipitem:visible"); pg.click("#clist .clipitem:visible [data-act=del]"); ok(B in pg.inner_text("#askText"), "... its buttons belong to that clip, too"); pg.click("#askOk"); until(pg, "clipsCache.length === 2"); settle(pg)
    ok(look()["said"] == "0 of 2 clips" and look()["none"], "... and when it is deleted, nothing is left of what was looked for"); pg.click("#tabs [data-tab=games]"); ok(look()["box"] == "brand" and look()["said"] == "0 of 11 games", "back in History the same words search the games")

    # ---------------------------------------------------------------- deleting while searching
    typed("shaco"); pg.click(f"#glist .item[data-id='{SHACO2}'] .champ"); until(pg, f"S.cur.id === '{SHACO2}'"); settle(pg)
    pg.hover(f"#glist .item[data-id='{SHACO2}']"); pg.click(f"#glist .item[data-id='{SHACO2}'] [data-act=del]"); pg.click("#askOk"); until(pg, f"S.cur && S.cur.id === '{LATE}'"); settle(pg); a = look()
    ok(a["rows"] == [LATE, SHACO3] and a["said"] == "2 of 10 games · 2 won" and a["box"] == "shaco", f"the open game deleted: the search stays, and the first game it shows is opened: {a['said']}")

    # ---------------------------------------------------------------- a game that was just saved must be seen
    n = 0

    def saved(gid):
        global n
        n += 1; pg.evaluate("([id, n]) => { gotStatus({...lastStatus, recorder: true, state: 'waiting', show: {id, n, age: 0}}); }", [gid, n]); until(pg, f"S.cur && S.cur.id === '{gid}'"); settle(pg); return look()
    pg.evaluate("video.pause()"); new = game("2026-12-29T23:50:00", "Lux", "Win"); a = saved(new)
    ok(a["box"] == "" and a["rows"][0] == new and pg.locator("#glist .sel").get_attribute("data-id") == new, "a game was just saved, and the search would hide it: the search is cleared, so that you see your game")
    typed("lux"); new2 = game("2026-12-29T23:58:00", "Lux", "Lose"); a = saved(new2); ok(a["box"] == "lux" and a["rows"] == [new2, new], "... one that the search shows leaves it as it is"); pg.click("#findX")

    # ---------------------------------------------------------------- the games drive is not there; no games at all
    cf = PROJ / "config.json"; good = cf.read_text(encoding="utf-8"); typed("lux")
    cf.write_text(json.dumps({**json.loads(good), "library_dir": NO_DRIVE}), encoding="utf-8"); pg.evaluate("look()"); until(pg, "!$('#away').hidden"); settle(pg); a = look(); pg.click("#findX"); c = look(); pg.mouse.click(700, 5); pg.keyboard.press("Control+f")
    ok(a["said"] is None and not a["none"] and c["off"] and not look()["typing"], "the drive is missing: nothing is counted, and the empty box is greyed out"); pg.screenshot(path=str(SHOTS / "history_search_off.png"), clip=pg.locator("#side").bounding_box())
    cf.write_text(good, encoding="utf-8"); pg.evaluate("look()"); until(pg, "S.cur"); settle(pg); ok(not look()["off"] and len(look()["rows"]) == 12, "... and it works again when the drive is back")

    # ---------------------------------------------------------------- a small window: the left column is a click away, and Ctrl+F is one too
    pg.set_viewport_size({"width": 480, "height": 420}); settle(pg); shown = lambda: pg.evaluate("$('#side').checkVisibility({visibilityProperty: true})"); gone = not shown(); pg.keyboard.press("Control+f"); settle(pg); on = shown() and look()["typing"]; pg.keyboard.type("lux"); settle(pg)
    pg.screenshot(path=str(SHOTS / "history_search_small.png")); found = look()["rows"]; pg.keyboard.press("Escape"); mid = shown(); pg.keyboard.press("Escape"); settle(pg)
    ok(gone and on and found == [new2, new] and mid and not shown(), f"480x420: Ctrl+F shows the left column and goes to the box; Esc empties it, and once more closes the column ({gone} {on} {found} {mid})")
    pg.close()
    pg = watch(b.new_page(viewport={"width": 1400, "height": 620})); pg.on("pageerror", lambda e: errs.append(str(e))); pg.route("**/api/games", lambda r: r.fulfill(json=[])); pg.route("**/api/clips", lambda r: r.fulfill(json=[]))
    pg.goto(BASE + "/"); until(pg, "!!document.querySelector('#glist .item.sub')"); settle(pg); a = look(); pg.click("#tabs [data-tab=clips]"); settle(pg)
    ok(a["off"] and look()["off"] and not a["days"] and pg.inner_text("#clist").startswith("No clips yet"), "no games and no clips: the box is greyed out on both tabs")
    b.close()
ok(not errs, f"no script errors: {errs}")
print(f"{res.count(True)} passed, {res.count(False)} failed")
sys.exit(1 if False in res else 0)
