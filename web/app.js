"use strict";
/* ============================================================ helpers */
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const enc = encodeURIComponent;
const label = s => `<span class="t">${s}</span>`;   // every button's text (see .btn in style.css)
// a small square button with only an icon (the rows' Delete / Copy file): what it does is its tooltip
// (ic may be two icons, "copy check": the second shows while the button has the class "alt")
const iconBtn = (act, ic, title, cls = "") => `<button class="btn sm icbtn icon-only${cls}" data-act="${act}" title="${title}" aria-label="${title}">${ic.split(" ").map(i => `<svg class="bi bi-lg" aria-hidden="true"><use href="#i-${i}"/></svg>`).join("")}</button>`;
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function api(path, opts = {}) {
  const o = {...opts, headers: {"X-Voidrec": "1", ...(opts.headers || {})}};
  if (o.body && typeof o.body !== "string") { o.body = JSON.stringify(o.body); o.headers["Content-Type"] = "application/json"; }
  const r = await fetch(path, o);
  let data = null; try { data = await r.json(); } catch {}
  // (folder: this failed because the games or the clips folder cannot be opened, see showAway; field: what was typed there is refused)
  if (!r.ok) throw Object.assign(new Error((data && data.error) || `${path} -> ${r.status}`), {status: r.status, folder: (data && data.folder) || null, field: data && data.field});
  return data;
}

// what goes wrong in this page is written to Voidrec's log (the same message once)
const reported = new Set();
function report(message) {
  if (reported.has(message) || reported.size >= 20) return;
  reported.add(message);
  api("/api/log", {method: "POST", body: {message}}).catch(() => {});
}
window.addEventListener("error", e => e.message && report(`script error: ${e.message} (${String(e.filename).split("/").pop()}:${e.lineno})`));
window.addEventListener("unhandledrejection", e => report(`unhandled error: ${e.reason && (e.reason.stack || e.reason)}`));

let toastTimer = null;
function toast(msg, bad = false, actions = []) {
  const t = $("#toast"); t.className = bad ? "bad" : ""; t.textContent = "";
  const m = document.createElement("span"); m.className = "grow"; m.textContent = msg; t.append(m);
  for (const a of actions) {
    const b = document.createElement("button"); b.className = "btn sm"; b.innerHTML = label(esc(a.label));
    b.onclick = () => { a.fn(); }; t.append(b);
  }
  // one that stays longer, as there is more to read or something to click, has an x to be rid of it sooner (it can lie over Create clip)
  const stays = bad || actions.length > 0;
  if (stays) {
    const x = document.createElement("button"); x.className = "x"; x.title = "Close"; x.setAttribute("aria-label", "Close");
    x.innerHTML = '<svg aria-hidden="true"><use href="#i-x"/></svg>'; x.onclick = () => { t.hidePopover(); showBar(); }; t.append(x);
  }
  // (shown again = put on top again, also over a dialog that was opened since)
  if (t.matches(":popover-open")) t.hidePopover();
  if (t.parentElement !== toastHost()) toastHost().append(t);
  t.showPopover(); clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.hidePopover(), stays ? 7000 : 3500);
}

function fmtClock(sec, dec = 0) {
  const neg = sec < 0; sec = Math.abs(sec);
  const scale = 10 ** dec, units = Math.round(sec * scale);
  const whole = Math.floor(units / scale), frac = units % scale;
  const h = Math.floor(whole / 3600), m = Math.floor(whole % 3600 / 60), s = whole % 60;
  let out = h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  if (dec) out += "." + String(frac).padStart(dec, "0");
  return (neg ? "-" : "") + out;
}
function parseClock(s) {
  s = (s || "").trim(); if (!s) return NaN;
  if (/^\d+(\.\d+)?$/.test(s)) return parseFloat(s);
  const m = s.match(/^(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)$/);
  return m ? (+(m[1] || 0)) * 3600 + (+m[2]) * 60 + parseFloat(m[3]) : NaN;
}
function fmtBytes(n) {
  if (n == null) return "?";
  if (n >= 1e12) return (n / 1e12).toFixed(1) + " TB";
  if (n >= 1e9) return (n / 1e9).toFixed(1) + " GB";
  if (n >= 1e6) return Math.round(n / 1e6) + " MB";
  return (n ? Math.max(1, Math.round(n / 1e3)) : 0) + " KB";
}

/* ============================================================ preferences (this browser only) */
const PREF_KEY = "voidrec.prefs";
const prefs = Object.assign({showOthers: false, off: [], quality: "balanced", custom: 15,
  sideW: 320, volume: 1, muted: false}, (() => {
  try { return JSON.parse(localStorage.getItem(PREF_KEY)) || {}; } catch { return {}; } })());
function savePrefs() { try { localStorage.setItem(PREF_KEY, JSON.stringify(prefs)); } catch {} }
if (Array.isArray(prefs.hidden))        // (until Dec 2026 multikills had a button of their own: kills are only off if both were)
  prefs.off = prefs.hidden.filter(t => t !== "multikill" && (t !== "kill" || prefs.hidden.includes("multikill")));
delete prefs.hidden;

/* ============================================================ icons
   Champions get their square art (served by our own server, which caches Riot's Data Dragon files). If an
   image is unavailable the tile shows the champion's first letters instead. Turrets, minions and monsters get the game's
   own picture the same way (which one: names.picture; from Community Dragon), else (unknown, offline) a small glyph. */
const GLYPHS = {
  turret:    '<path d="M7 20V10L5 7h14l-2 3v10M9 20v-4h6v4M10 7V4h4v3"/>',
  monster:   '<path d="M5 6c0 5 3 7 7 7s7-2 7-7M8 13l-2 6M16 13l2 6M9.5 9.5h.01M14.5 9.5h.01"/>',
  minion:    '<path d="M12 3l7 4v5c0 4-3 7-7 9-4-2-7-5-7-9V7z"/>',
  inhibitor: '<path d="M12 3l8 9-8 9-8-9z"/>',
  other:     '<circle cx="12" cy="12" r="6"/>',
};
const noArt = new Set();    // champions whose icon could not be loaded (do not ask again until the page is reloaded)
const initials = n => String(n || "?").replace(/[^A-Za-z0-9]/g, "").slice(0, 2) || "?";
function icon(name, kind, size = 22, picture) {
  const t = esc(name || "");
  if (picture && kind && kind !== "champion")
    return `<img class="ic s${size}" alt="" title="${t}" draggable="false" data-k="${esc(kind)}" src="/api/icon/game/${enc(picture)}">`;
  if (!kind || kind === "champion") {
    if (!name) return `<span class="ic fb s${size}">?</span>`;
    if (noArt.has(name)) return `<span class="ic fb s${size}" title="${t}">${esc(initials(name))}</span>`;
    return `<img class="ic s${size}" alt="" title="${t}" draggable="false" data-n="${t}" src="/api/icon/champion/${enc(name)}">`;
  }
  return `<span class="ic gl s${size}" title="${t}"><svg viewBox="0 0 24 24">${GLYPHS[kind] || GLYPHS.other}</svg></span>`;
}
// a broken image (offline, unknown champion) turns into an initials tile (a turret, minion or monster into its glyph)
document.addEventListener("error", e => {
  const el = e.target;
  if (!(el instanceof HTMLImageElement) || !el.classList.contains("ic")) return;
  if (el.dataset.k) {     // the game's picture of a turret/minion/monster: its glyph instead
    el.outerHTML = `<span class="${el.className} gl" title="${esc(el.title)}"><svg viewBox="0 0 24 24">${GLYPHS[el.dataset.k] || GLYPHS.other}</svg></span>`;
    return;
  }
  noArt.add(el.dataset.n);
  const sp = document.createElement("span");
  sp.className = el.className + " fb"; sp.title = el.title; sp.textContent = initials(el.dataset.n);
  el.replaceWith(sp);
}, true);
const iconList = (names, size, kind = "champion") => (names || []).map(n => icon(n, kind, size)).join("");
// always: the one who did it, an arrow, then who/what it was done to (one or several)
function markerIcons(m, size = 22) {
  const d = m.data || {};
  if (!d.killer && !d.victim && !(d.victims && d.victims.length)) return "";
  const victims = d.victims ? d.victims.map(n => icon(n, "champion", size)) : [icon(d.victim, d.victimKind, size, d.victimPicture)];
  return `<span class="icons">${icon(d.killer, d.killerKind || "champion", size, d.killerPicture)}<span class="arrow">&rsaquo;</span>${victims.join("")}</span>`;
}

/* ============================================================ state */
// Marker types the viewer knows how to draw, and on which row of the timeline (lane). A multikill is a kill, too: one marker for
// all of its kills, with their number in it (tier). Unknown types still work (grey, "mine" group, lane 1).
const TYPE_META = {
  kill:       {label: "Kills",         color: "#5cb676", lane: 0, group: "mine"},
  death:      {label: "Deaths",        color: "#d4605a", lane: 1, group: "mine"},
  assist:     {label: "Assists",       color: "#5aa5d2", lane: 1, group: "mine"},
  kill_other: {label: "Others' kills", color: "#8a8a92", lane: 2, group: "others"},      // (the colour of their button, #tgOthers)
};
const meta = t => TYPE_META[t] || {label: t, color: "#94a3b8", lane: 1, group: "mine"};
const LANE_H = 19;

const S = {
  cfg: {seekLead: 3, clipBefore: 8, clipAfter: 4, ffmpeg: true},
  games: [], cur: null, shown: [], hits: [], hot: null,
  v0: 0, v1: 1,          // visible window of the timeline, in game seconds
  len: null,             // how long the current game's video is, in seconds (null: there is none, or nobody knows yet)
  clip: null,            // {a, b} in game seconds
  drag: null, ovdrag: null, lastJob: null,
  bin: {games: true, clips: true},       // does what is deleted there go to the Recycle Bin? (not every drive has one)
};
const video = $("#video"), clipVideo = $("#dcVideo");      // (the clip window's: its volume is always the game video's)
let scrubTarget = null, previewEnd = null, lastClock = "";

/* ------------------------------------------------ time mapping
   Everything is stored in *game time* (what the in-game clock shows). The video file has its own clock:
   video time = game time + offset. (offset > 0 when recording began on the loading screen.) */
const offset = () => (S.cur && S.cur.video && S.cur.video.offset) || 0;
const fps = () => (S.cur && S.cur.video && S.cur.video.fps) || 60;
const v2g = v => v - offset();
function vidDur() { return (S.cur && S.cur.video && isFinite(video.duration) && video.duration > 0) ? video.duration : null; }
function domain() {
  const off = offset(), d0 = Math.max(0, -off);
  const d1 = S.len ? S.len - off : ((S.cur && S.cur.duration) || 1);
  return [d0, Math.max(d1, d0 + 1)];
}
// the time of the video frame nearest to game time g (what you will actually land on)
function snapG(g) { const f = fps(), off = offset(); return Math.round((g + off) * f) / f - off; }
function firstFrameG() { const f = fps(), off = offset(); return Math.ceil((Math.max(0, -off) + off) * f - 1e-6) / f - off; }
function startV() { const f = fps(); return (Math.ceil(offset() * f - 1e-6) + 0.5) / f; }
function frameCenter(v) { const f = fps(); return (Math.floor(Math.max(0, v) * f + 1e-6) + 0.5) / f; }

function clampView() {
  const [d0, d1] = domain(), minW = Math.min(0.4, d1 - d0);
  let w = clamp(S.v1 - S.v0, minW, d1 - d0);
  if (S.v0 < d0) S.v0 = d0;
  if (S.v0 + w > d1) S.v0 = d1 - w;
  S.v1 = S.v0 + w;
}
function fitView() { [S.v0, S.v1] = domain(); }
function zoomed() { const [d0, d1] = domain(); return S.v1 - S.v0 < (d1 - d0) - 0.01; }

/* ============================================================ games list / storage */
let glistHtml = null;
async function loadGames() {
  const before = S.games || [];
  try { S.games = await api("/api/games"); }
  catch (e) { if (e.folder) showAway(e); throw e; }
  // games whose Win / Lose arrived just now, after they were listed as "?": it fades in
  const came = S.games.filter(g => g.result && before.some(o => o.id === g.id && !o.result && o.status !== "recording")).map(g => g.id);
  const rows = S.games.map(g => {
    const cls = g.result === "Win" ? "win" : g.result === "Lose" ? "lose" : "";
    const status = g.status === "recording" ? "Recording..." : g.status === "interrupted" ? "Interrupted" : (g.result || "?");
    const badge = g.bestTier >= 2 ? `<span class="badge">${esc(g.bestLabel)}${g.pentas > 1 ? " x" + g.pentas : ""}</span>` : "";
    const second = [(g.startedAt || "").slice(11, 16), g.duration ? fmtClock(g.duration) : "", g.mode, g.hasVideo ? fmtBytes(g.sizeBytes) : "no video"]
      .filter(Boolean).map(esc).join(" &middot; ");
    return `<div class="item game" data-id="${esc(g.id)}">
      ${icon(g.champion || "", "champion", 44)}
      <div class="body">
        <div class="r1"><span class="champ">${esc(g.champion || "Unknown")}</span><span class="res ${cls}">${esc(status)}</span>${badge}<span class="kda">${esc(g.kda || "")}</span></div>
        <div class="r2"><span class="sub">${second}</span><span class="acts">${iconBtn("del", "bin", "Delete", " danger")}</span></div>
      </div></div>`;
  });
  const html = inDays(S.games, rows) || '<div class="item sub">No games recorded yet.</div>';
  // the rows are made anew only when something in them changed: made anew every 10 s, they took away a click that was
  // being made on one of them (the row pressed was gone by the time the button came up)
  if (html !== glistHtml || !$("#glist").childElementCount) {
    glistHtml = html; $("#glist").innerHTML = html; countClips();
    if (typeof refitSide === "function") refitSide();
    showFound();
  }
  const id = S.cur && S.cur.id;
  document.querySelectorAll("#glist .item").forEach(e => e.classList.toggle("sel", e.dataset.id === id));
  // the header says what the row says (a game's result can arrive later, see voidrec/clientresult.py)
  if (id && S.games.some(g => g.id === id)) renderHeader(came.includes(id));
  document.querySelectorAll("#glist .item").forEach(e => { if (came.includes(e.dataset.id)) fadeIn(e.querySelector(".res")); });
}

// the same half second as the copy button's tick takes to fade (style.css)
function fadeIn(el) {
  el.classList.add("came");
  setTimeout(() => el.classList.remove("came"), 500);
}

/* ------------------------------------------------ History by day
   A day is the date a game started on, midnight to midnight on this PC's clock (startedAt is local time). "Today" becomes
   "Yesterday" by itself: the list is looked at every 10 s, and at once when the window is on screen again. */
const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const dayOf = x => (x.startedAt || x.createdAt || "").slice(0, 10);
function dayName(day) {
  const now = new Date(), back = n => { const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - n); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(x => String(x).padStart(2, "0")).join("-"); };
  return !day ? "No date" : day === back(0) ? "Today" : day === back(1) ? "Yesterday" : WEEKDAYS[new Date(day + "T12:00").getDay()];
}
// "2 won · 4 lost": what is zero is left out, and a game without a result is neither
function wonLost(games) {
  return [["Win", "won"], ["Lose", "lost"]].map(([r, word]) => [games.filter(g => g.result === r).length, r.toLowerCase(), word])
    .filter(([n]) => n).map(([n, cls, word]) => `<span class="res ${cls}">${n} ${word}</span>`).join(" · ");
}
const inDays = (games, rows) => [...Map.groupBy(games.keys(), i => dayOf(games[i]))].map(([day, at]) =>
  `<section class="day"><div class="dayhead"><b>${dayName(day)}</b><span class="sub">${esc(day)}</span><span class="wl">${wonLost(at.map(i => games[i]))}</span></div>${at.map(i => rows[i]).join("")}</section>`).join("");
document.addEventListener("visibilitychange", () => { if (!document.hidden) look(); });

/* ------------------------------------------------ the search box over History and Clips
   A filter, not a search engine: the list keeps its order, and shows what fits every word that is typed. A word fits when
   something starts with it: the champion (each word of the name, all of it written together, its initials), a word of a clip's
   name, the result, the mode, the best multikill, the day. Capitals, accents and punctuation do not matter. */
const bare = s => String(s || "").normalize("NFD").replace(/\p{M}/gu, "");
// the words of a text: "Kai'Sa's 12.29" -> kaisas, 12-29 (a date stays one word)
const wordsOf = s => (bare(s).toLowerCase().replace(/['’‘`´]/g, "").match(/\d+(?:[-./]\d*)+|[\p{L}\p{N}]+/gu) || []).map(w => /^\d/.test(w) ? w.replace(/[./]/g, "-") : w);
// ... taken apart wherever they can be: "Cho'Gath" -> cho, gath; "LeBlanc" -> le, blanc
const partsOf = s => bare(s).replace(/(\p{Ll})(\p{Lu})/gu, "$1 $2").toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
// a champion's: all of the name together, its parts, its initials (j4 is how players write Jarvan IV)
function namesOf(champion) {
  const p = partsOf(champion);
  return p.length > 1 ? [p.join(""), ...p, p.map(w => w === "iv" ? "4" : w[0]).join("")] : p;
}
// everything a game or a clip can be found by (name: a clip's)
function searchable(x) {
  const day = dayOf(x), [, m, d] = day.split("-"), kill = x.bestTier >= 2 ? wordsOf(x.bestLabel) : [];
  return {champion: namesOf(x.champion), name: x.name == null ? null : [...wordsOf(x.name), ...partsOf(x.name)], more: [
    ...({Win: ["wins", "won"], Lose: ["loses", "lost", "losses"]}[x.result] || []), ...wordsOf(x.mode),
    ...[...kill, kill.join("")].map(w => w + "s"),        // (pentas, kills, pentakills: each also without its s)
    ...(day ? [dayName(day), WEEKDAYS[new Date(day + "T12:00").getDay()], MONTHS[m - 1], day, `${m}-${d}`, `${+m}-${+d}`, d, `${+d}`].map(w => String(w).toLowerCase()) : [])]};
}
// Is it this name but for one slip: a letter too many, one missing, a wrong one, or two swapped? Never the first letter (unless
// swapped), nor a name of three; and up to five letters must be all of the name, more may be its start. Any looser, and a name
// written right, of a champion you have no games of, brings up another one: Kassadin for "kaisa", Lee Sin for "sion"
function slipped(w, name) {
  let i = 0; while (w[i] && w[i] === name[i]) i++;
  const a = w.slice(i), b = name.slice(i), same = (x, y) => w.length > 5 ? y.startsWith(x) : x === y;
  return name.length > 3 && ((a[0] === b[1] && a[1] === b[0] && same(a.slice(2), b.slice(2)))
    || (i > 0 && (same(a.slice(1), b) || same(a, b.slice(1)) || same(a.slice(1), b.slice(1)))));
}
// What fits: some of the list (searchable() of each), or null when there is no word in the text.
// Where a word can mean several things, a game is taken by the likeliest: a champion of just that name ("vi": not Viktor too),
// one whose name starts with it ("ma": not every game because of Mayhem), just that word ("may" is a month, "12" a day), the
// start of one. (Not a clip: its name can have any word in it, so whatever fits is shown.) Only a word of four letters or more
// that fits nothing at all may have a slip in it.
function search(text, list) {
  const words = wordsOf(text); if (!words.length) return null;
  const starts = (keys, w) => keys.some(k => k.startsWith(w));
  const rank = (x, w) => x.name ? +[x.name, x.champion, x.more].some(keys => starts(keys, w))
    : x.champion[0] === w ? 1 : starts(x.champion, w) ? 2 : x.more.includes(w) ? 3 : starts(x.more, w) ? 4 : 0;
  const ranks = words.map(w => {
    const r = new Map(list.map(x => [x, rank(x, w)]));
    if (w.length > 3 && ![...r.values()].some(Boolean)) for (const x of list) r.set(x, x.champion.some(n => slipped(w, n)) ? 5 : 0);
    return r;
  });
  let hits = list.filter(x => ranks.every(r => r.get(x)));
  for (const r of ranks) { const best = Math.min(...hits.map(x => r.get(x))); hits = hits.filter(x => r.get(x) === best); }
  return hits;
}

const findBox = $("#findText"), kept = new WeakMap();     // (kept: searchable() of each, until the list is loaded again)
function found(all) {
  const by = new Map(all.map(x => { if (!kept.has(x)) kept.set(x, searchable(x)); return [kept.get(x), x]; }));
  const hits = search(findBox.value, [...by.keys()]);
  return hits ? hits.map(h => by.get(h)) : all;
}
// The rows that do not fit are hidden, not taken away: the column is as wide as its widest row needs (updateSideMin), also of those
function showFound() {
  const clips = $("#tabs .on").dataset.tab === "clips", all = clips ? clipsCache : S.games, el = $(clips ? "#clist" : "#glist");
  const hits = found(all), on = hits !== all, shown = new Set(hits), byId = new Map(all.map(x => [x.id, x])), text = findBox.value;
  const itemOf = row => clips ? all[+row.dataset.i] : byId.get(row.dataset.id);
  el.querySelectorAll(".item.none").forEach(e => e.remove());
  for (const row of el.querySelectorAll(".item[data-id], .item[data-i]")) row.hidden = !shown.has(itemOf(row));
  for (const day of el.querySelectorAll(".day")) {
    const games = [...day.querySelectorAll(".item:not([hidden])")].map(itemOf);
    day.hidden = !games.length; day.querySelector(".wl").innerHTML = wonLost(games);
  }
  if (on && all.length && !hits.length) el.insertAdjacentHTML("beforeend", `<div class="item sub none">No ${clips ? "clips" : "games"} found for "${esc(text.trim())}". Try ${clips ? "a word of the name, a champion" : 'a champion, "win", "penta"'} or "yesterday".</div>`);
  const said = $("#findSaid"), sum = clips ? "" : wonLost(hits);
  said.hidden = !on || !all.length;
  said.innerHTML = said.hidden ? "" : `${hits.length} of ${all.length} ${clips ? "clip" : "game"}${all.length === 1 ? "" : "s"}${sum ? " · " + sum : ""}`;
  findBox.placeholder = clips ? "Search: name, champion, today" : "Search: champion, win, penta, today";
  findBox.disabled = !all.length && !text; $("#findX").hidden = !text;       // (nothing to search: greyed out)
  updateFades(el);
}
// typed: the best place to look is the top; the box is empty again: the list is back, with the game that is open in view
function typed() {
  showFound();
  for (const l of [$("#glist"), $("#clist")]) l.scrollTop = 0;
  if (!findBox.value) $("#glist .item.sel")?.scrollIntoView({block: "nearest"});
}
function clearFind() { findBox.value = ""; typed(); }
findBox.addEventListener("input", typed);
findBox.addEventListener("keydown", e => {
  if (e.isComposing) return;                                // (Enter and Esc belong to the pop-up in which e.g. Korean is typed)
  if (e.key === "Enter") findBox.blur();                    // done typing: the keys belong to the player again
  else if (e.key === "Escape") { if (findBox.value) clearFind(); else { findBox.blur(); if (sideShown()) showSide(false); } }
});
$("#findX").onmousedown = e => e.preventDefault();          // (the focus stays where it is: in the box, or with the player's keys)
$("#findX").onclick = e => { if (document.activeElement === e.currentTarget) findBox.focus(); clearFind(); };
document.addEventListener("keydown", e => {
  if (k0(e) !== "f" || !(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || findBox.disabled || document.querySelector("dialog[open]") || document.fullscreenElement) return;
  if (noSide() && !sideShown()) showSide(true);
  findBox.focus(); findBox.select();
});

function setMeter(el, frac) {
  if (frac == null) { el.hidden = true; return; }
  el.hidden = false; el.firstElementChild.style.width = clamp(frac * 100, 0, 100) + "%";
  el.classList.toggle("over", frac > 1); el.classList.toggle("near", frac <= 1 && frac >= 0.9);
}

async function loadStorage() {
  const u = await api("/api/storage"), n = u.games, parts = [], fracs = [];
  S.bin = u.bin;
  if (u.maxGames) { parts.push(`${n} of ${u.maxGames} games`); fracs.push(n / u.maxGames); }
  else parts.push(`${n} game${n === 1 ? "" : "s"}`);
  if (u.maxGb) { parts.push(`${fmtBytes(u.usedBytes)} of ${u.maxGb} GB`); fracs.push(u.usedBytes / (u.maxGb * 1e9)); }
  else parts.push(fmtBytes(u.usedBytes));
  $("#storageText").innerHTML = esc(parts.join(" · ")) + (u.freeBytes != null ? `<br>${esc(fmtBytes(u.freeBytes))} free on disk` : "");
  const frac = fracs.length ? Math.max(...fracs) : null;
  setMeter($("#storageMeter"), frac);
  $("#storage").title = frac != null && frac > 1 ? "Over your limit - the oldest games are deleted after the next recorded game (or use Settings > Clean up now)." : "";
}

async function refreshLists() { await loadGames(); await loadStorage(); }

/* ------------------------------------------------ the games folder cannot be opened
   Most likely its drive is not connected. The window then says so, and what can be done, instead of showing games that cannot be
   played. It looks again every 10 s, and at once when the recorder says that the folder is back, and goes on with the game that
   was open. */
let openBefore = null;
function showAway(e) {
  const first = $("#away").hidden;
  if (!first && $("#meta").textContent === e.message) return;       // (it says so already)
  if (S.cur) { openBefore = S.cur.id; unloadVideo(); }
  clearGame(); listed = false;
  S.games = []; glistHtml = null; $("#glist").innerHTML = ""; showFound();
  $("#storageText").textContent = ""; $("#storage").title = ""; setMeter($("#storageMeter"), null);
  $("#title").textContent = "Your games cannot be shown"; $("#meta").textContent = e.message;
  const drive = e.folder.problem === "drive";
  $("#awayWhat").textContent = drive ? "New games are not recorded until the drive is back." : "New games are not recorded until it can be opened.";
  $("#awayHow").textContent = drive ? "Connect it, and your games show up here again." : "Let Voidrec use this folder in Windows, or choose another one.";
  $("#away").hidden = false; video.style.display = "none";
  if (first) loadClips();       // (they are usually in the same place; not every time, or a click on one could be lost)
}
$("#btnElsewhere").onclick = async () => { await openSettings(); $("#stLibPick").focus(); };

/* ============================================================ recorder status (when Voidrec runs with its recorder)
   Voidrec sends it the moment it changes (an event stream that the browser keeps open, and opens again by itself after
   Voidrec restarts); loadStatus() looks once (when the window comes to the front). One at a time, in the order they came. */
let recWas = null, openTries = 0, libSeen = 0, shownN = null, showTries = 0, showing = false, folderWas = null, statusQueue = Promise.resolve();
const gotStatus = s => (statusQueue = statusQueue.then(() => useStatus(s)).catch(() => {}));
async function loadStatus() { let s; try { s = await api("/api/status"); } catch { return; } return gotStatus(s); }
function followStatus() {
  const es = new EventSource("/api/status/events");
  es.onmessage = e => { let s; try { s = JSON.parse(e.data); } catch { return; } gotStatus(s); };
  // (the browser opens it again by itself when the connection is lost, but not after an error answer: then this does)
  es.onerror = () => { if (es.readyState === EventSource.CLOSED) setTimeout(followStatus, 3000); };
}
/* ---- a newer version (voidrec.exe updates itself, see voidrec/update.py) */
let pageVersion = null, sawRestart = false, lastStatus = {};
const versionNumber = v => parseInt(String(v).split(".")[1], 10) || 0;
// Voidrec is another version than this page came from (it was updated): load the page that belongs to it
function followVersion(s) {
  if (!s.version) return false;
  if (pageVersion === null) {
    pageVersion = s.version;
    const from = sessionStorage.getItem("updatedFrom");
    sessionStorage.removeItem("updatedFrom");
    if (from && versionNumber(s.version) > versionNumber(from)) toast(`Voidrec was updated to v${s.version}`);
  }
  if (s.version === pageVersion) return false;
  if (sawRestart) sessionStorage.setItem("updatedFrom", pageVersion);
  location.reload();
  return true;
}
const updateText = (u) => {
  const state = u && u.state;
  return state === "available" ? `Voidrec v${u.version} is available`
    : state === "downloading" ? `Downloading the update · ${u.percent || 0}%`
    : state === "checking" ? "Trying out the new version..."
    : state === "restarting" ? "Restarting to finish the update..."
    : state === "failed" ? `The update did not work. ${u.error || ""}` : "";
};
// The button that installs the newer version (in the sidebar, and in Settings' corner)
function updateButton(b, s) {
  const playing = ["loading", "recording", "saving"].includes(s.state);
  b.firstElementChild.textContent = s.update.state === "failed" ? "Try again" : "Update";
  b.classList.add("primary");
  b.disabled = playing;
  b.title = playing ? "You can update when the game is over" : "Download it and restart Voidrec (your games and settings stay)";
}
function showUpdate(s) {
  const u = s.update, state = u && u.state, text = updateText(u);
  if (state === "restarting") sawRestart = true;
  const row = $("#updateRow"), go = $("#btnUpdate");
  row.hidden = !text; row.classList.toggle("failed", state === "failed");
  $("#updText").textContent = text;
  go.hidden = !(state === "available" || state === "failed");
  if (!go.hidden) updateButton(go, s);
  $("#btnReleases").hidden = state !== "failed";
  showVersion();
}
// Settings' corner: which Voidrec this is (for bug reports), and whether there is a newer one
let checking = false, checkSaid = "";      // "Check for updates" is looking / what it has to say beyond the status
$("#stCheck").onclick = async () => {
  const state = lastStatus.update && lastStatus.update.state;
  if (state === "available" || state === "failed") return installUpdate($("#stCheck"));
  checking = true; checkSaid = ""; showVersion();
  try {
    const r = await api("/api/update/check", {method: "POST"});
    if (!r.update) checkSaid = "up to date";                  // (there is no release at all)
    await loadStatus();
  } catch (e) { checkSaid = e.message; }
  checking = false; showVersion();
};
function showVersion() {
  const el = $("#stVersion"), v = el.dataset.version;
  if (v === undefined) return;
  const u = lastStatus.update, state = u && u.state;
  const found = state === "available" || state === "failed";      // a newer version: nothing left to check, so the button installs it
  const busy = ["downloading", "checking", "restarting"].includes(state);
  const more = busy ? updateText(u) : found ? `v${u.version} is available` : checking ? "Checking..."
    : checkSaid || (state === "current" ? "up to date" : "");
  const b = $("#stCheck");
  b.hidden = busy || !b.dataset.can;
  if (found) updateButton(b, lastStatus);
  else {
    b.firstElementChild.textContent = "Check for updates";
    b.classList.remove("primary"); b.disabled = checking; b.title = "";
  }
  el.textContent = (v ? `v${v}` : "version unknown") + (more ? ` · ${more}` : "");
}
async function installUpdate(b) {
  b.disabled = true;
  try { await api("/api/update", {method: "POST"}); }
  catch (e) { toast(e.message, true); b.disabled = false; }
}
$("#btnUpdate").onclick = () => installUpdate($("#btnUpdate"));
$("#btnReleases").onclick = () => api("/api/update/page", {method: "POST"}).catch(e => toast(e.message, true));

async function useStatus(s) {
  if (followVersion(s)) return;
  lastStatus = s; showUpdate(s);
  // A game was just saved, or its "Game saved" notification was clicked: that game comes to the front, as if it had been
  // clicked in History. Each request is acted on once; one from before this window was opened only while it is fresh.
  // (shownN: null = not looked yet, "" = looked and there was none, so whatever comes later is new however late we see it.)
  const ask = s.show ? `${s.show.n}:${s.show.id}` : "";
  if (!s.show) { if (shownN === null) shownN = ""; }
  else if (ask !== shownN && !showing) {
    const fresh = shownN !== null || s.show.age < 30;
    showing = true;
    try {
      let done = !fresh;
      if (fresh) {
        try { await refreshLists(); } catch {}
        if (S.games.some(g => g.id === s.show.id)) done = await goToGame(s.show.id);
      }
      if (done || ++showTries >= 3) { shownN = ask; showTries = 0; }   // (Voidrec may be restarting: else again at the next look)
    } finally { showing = false; }
  }
  // a game's record changed in the background (its Win / Lose arrived): the list and the header show it at once
  if ((s.library || 0) !== libSeen) {
    try { await refreshLists(); libSeen = s.library || 0; } catch {}
  }
  // the games folder went away or came back: the lists show it at once (and so does Settings, if it is open)
  const folder = s.folder ? s.folder.problem + s.folder.path : "";
  if (folderWas !== null && folder !== folderWas) { look(); if ($("#dlgSettings").open) folderChanged(); }
  folderWas = folder;
  const box = $("#recStatus"), warn = $("#recWarn"), st = s.state, cannot = st === "waiting" && s.folder;     // (cannot record: the games folder)
  // (the window says why when the folder cannot be opened; when only writing to it fails, everything else looks as always)
  const more = s.warning || (cannot && cannot.problem !== "drive" ? `Windows does not let Voidrec write to ${cannot.path}. Choose another folder in Settings.` : "");
  box.hidden = !s.recorder;
  warn.hidden = !(s.recorder && more); warn.textContent = more;
  if (s.recorder) {
    const what = st === "recording" ? `Recording ${s.champion || "a game"}${s.mode ? " · " + s.mode : ""}`
      : st === "loading" ? "Recording · loading screen" : st === "saving" ? "Saving the game..."
      : cannot ? `Not recording · games ${cannot.problem === "drive" ? "drive missing" : "folder blocked"}`
      : st === "waiting" ? "Recorder on · waiting for a game" : "The recorder is not running - see the log (tray menu)";
    $("#recText").textContent = what; box.title = what;
    box.classList.toggle("rec", st === "recording" || st === "loading"); box.classList.toggle("off", !st || !!cannot);
  }
  // a game just finished: show it in the list right away (and open it if nothing else is open)
  if (recWas && recWas !== "waiting" && st === "waiting") {
    try { await refreshLists(); } catch { return; }   // (Voidrec may be restarting: try again at the next look)
    if (!S.cur && S.games.length) {
      await openGame(S.games[0].id);
      if (!S.cur && ++openTries < 3) return;          // (the same for the game itself, but not for ever)
    }
  }
  openTries = 0;
  if (st) recWas = st;     // (no state = Voidrec has just restarted and its recorder has not reported yet: what it was doing before still counts)
}

// A game comes to the front, as if it had been clicked in History (it was just saved; its notification was clicked; "Show in game"
// of a clip). True when it is open
async function goToGame(id) {
  askedClipId = null; if (dlgClip.open) dlgClip.close();
  showTab("games"); if (sideShown()) showSide(false);
  if (!found(S.games).some(g => g.id === id)) clearFind();        // (a search must not hide it)
  if (S.cur?.id !== id) await openGame(id);
  if (S.cur?.id !== id) return false;
  [...document.querySelectorAll("#glist .item")].find(e => e.dataset.id === id)?.scrollIntoView({block: "nearest"});
  return true;
}

function unloadVideo() { stopAhead(); video.pause(); video.removeAttribute("src"); video.load(); }

// Ask before deleting, in the app's own style. Resolves true only for the Delete button (Esc, Cancel, outside = no).
function ask(title, text) {
  const dlg = $("#dlgAsk");
  if (dlg.open) return Promise.resolve(false);
  $("#askTitle").textContent = title; $("#askText").textContent = text;
  dlg.returnValue = ""; dlg.showModal();
  return new Promise(done => dlg.addEventListener("close", () => done(dlg.returnValue === "ok"), {once: true}));
}

// What happens to a deleted video. There is no Recycle Bin on network drives and USB sticks: that has to be said before
const binned = what => S.bin[what] ? "moved to the Recycle Bin" : "deleted for good: there is no Recycle Bin on its drive";

async function deleteGame(id) {
  const g = S.games.find(x => x.id === id); if (!g) return;
  const what = g.hasVideo ? `(${fmtBytes(g.sizeBytes)}) and its video will be ${binned("games")}` : "will be deleted";
  if (!await ask("Delete game?", `This ${g.champion || ""} game ${what}. Clips you made from it are kept.`)) return;
  const wasCurrent = S.cur && S.cur.id === id;
  if (wasCurrent) { unloadVideo(); await sleep(300); }  // Windows will not delete a file that is still open
  const r = await api(`/api/games/${enc(id)}`, {method: "DELETE"}).catch(e => { toast(e.message, true); return {}; });
  if (!r.deleted) { if (wasCurrent) await openGame(id); return; }      // (it did not work, or Windows asked once more and the answer was No)
  toast(g.hasVideo && r.bin ? "Game moved to the Recycle Bin" : "Game deleted");
  await refreshLists();
  if (wasCurrent) { S.games.length ? await openGame((found(S.games)[0] || S.games[0]).id) : clearGame(); }
}

function clearGame() {
  S.cur = null; S.shown = []; S.clip = null;
  $("#title").textContent = "No games yet"; $("#meta").textContent = "Play a game while Voidrec is running; it shows up here when it ends."; $("#meta").title = $("#title").title = "";
  $("#gameActions").hidden = true; $("#clipPanel").hidden = true; $("#titleIcon").innerHTML = "";
  $("#lanes").innerHTML = ""; $("#ruler").innerHTML = ""; $("#mlist2").innerHTML = ""; $("#chips").innerHTML = ""; $("#mcount").textContent = "";
  $("#ovlayer").innerHTML = ""; $("#clock").textContent = ""; renderClips();
  $("#novideo").hidden = $("#away").hidden = true; video.style.display = "";
  if (inFull()) toggleFullscreen();       // (nothing left to show there; the window says why)
  syncControls();
}

// without a game there is nothing to filter or zoom, and without a video nothing to play: those controls are greyed out
function syncControls() {
  const game = !!S.cur, playable = game && !!video.getAttribute("src") && !video.error;
  $("#main").classList.toggle("nogame", !game);
  for (const id of ["#btnPlay", "#btnMute", "#vol"]) $(id).disabled = !playable;
  for (const id of ["#zin", "#zout", "#zfit"]) $(id).disabled = !game;
  $("#btnFull").disabled = !playable && !inFull();
  for (const e of $("#speed").querySelectorAll("button, input")) e.disabled = !playable;
  syncAction();
}

/* ============================================================ opening a game */
function renderHeader(resultCame = false) {
  const g = S.games.find(x => x.id === S.cur.id) || {};
  const name = g.champion || "Game", title = $("#title");
  if (title.textContent !== name + (g.result ? " - " + g.result : "")) {   // (left alone otherwise: it may be fading in)
    title.textContent = name;
    if (g.result) {
      const res = document.createElement("span"); res.textContent = " - " + g.result; title.append(res);
      if (resultCame) fadeIn(res);
    }
  }
  const about = [g.mode, (S.cur.startedAt || "").replace("T", " ").slice(0, 16), g.duration ? fmtClock(g.duration) : "", g.kda, g.hasVideo ? fmtBytes(g.sizeBytes) : "no video"].filter(Boolean).join(" · ");
  $("#meta").textContent = $("#meta").title = about; title.title = title.textContent;   // (the tooltips: a narrow window cuts both off)
  $("#gameActions").hidden = false;
  $("#titleIcon").innerHTML = g.champion ? icon(g.champion, "champion", 44) : "";
}

// Everything is drawn in its final place at once: how long the video is, its shape and where it starts are in the game's
// record. The browser only knows them when it has loaded the video, a moment later, and what was drawn moved a little then.
async function openGame(id) {
  previewEnd = null; scrubTarget = null; S.clip = null;
  let g;
  try { g = await api(`/api/games/${enc(id)}`); }
  catch (e) { if (e.folder) showAway(e); else toast(e.message, true); return; }
  const another = S.cur && S.cur.id !== id;
  S.cur = g; S.len = (g.video && g.video.duration) || null; $("#away").hidden = true;
  document.querySelectorAll("#glist .item").forEach(e => e.classList.toggle("sel", e.dataset.id === id));
  renderHeader();
  if (another && inFull()) { showBar(); toast(`Now open: ${$("#title").textContent}`); }      // (a game that was just saved, or whose notification was clicked)
  const nv = $("#novideo");
  if (g.video && moveBusy) {
    unloadVideo(); video.style.display = "none"; nv.hidden = false;
    nv.textContent = "Your videos are being moved to the new folder. This one plays again when that is done.";
  } else if (g.video) {
    nv.hidden = true; video.style.display = "";
    video.src = `/api/games/${enc(id)}/video`;
    if (offset() > 0) video.currentTime = startV();   // past the loading screen (the browser goes there as soon as it can)
    action.free = false; action.opened = offset() > 0 ? startV() : null;
  } else {
    unloadVideo(); video.style.display = "none"; nv.hidden = false;
    nv.textContent = g.status === "recording" ? "This game is still being recorded." : "No video for this game (events only).";
  }
  fitView(); syncControls(); renderAll();
  if (g.video) setShape(g.video.width, g.video.height);
  // (the list of events was still scrolled to where the last game's was, and slid from there to its place)
  manualUntil = 0; updateActive(currentG()); centerActive(false);
}

// The browser has loaded the video and says how long it is. That counts only when the record did not know, or meant another
// file (cut with another program, say): otherwise it is the same but for a few milliseconds, and nothing is drawn again.
function onVideoMeta() {
  const vd = vidDur();
  if (vd == null || (S.len && Math.abs(vd - S.len) < 0.1)) return;
  const whole = !zoomed();
  S.len = vd;
  if (whole) fitView();
  renderTimeline();
}
video.addEventListener("loadedmetadata", onVideoMeta);
video.addEventListener("durationchange", onVideoMeta);
video.addEventListener("error", () => {
  if (!video.getAttribute("src")) return;
  const err = video.error || {};
  report(`video did not play: ${video.getAttribute("src")} (error ${err.code}: ${err.message})`);
  const nv = $("#novideo"); nv.hidden = false; video.style.display = "none";
  nv.textContent = "This video file could not be played. It may be damaged (for example if Voidrec or Windows stopped while it was being recorded).";
  syncControls();
  look();      // (or its drive has just been unplugged: then that is what the window says)
});

/* ============================================================ filters */
function isVisible(m) {
  const mt = meta(m.type);
  if (mt.group === "others" && !prefs.showOthers) return false;
  if (mt.group !== "others" && prefs.off.includes(m.type)) return false;
  return true;
}
function renderFilters() {
  // kills, deaths, assists: the same order as K / D / A, and the same numbers (a multikill counts as all of its kills)
  const counts = {}, order = Object.keys(TYPE_META);
  for (const m of S.cur.markers) counts[m.type] = (counts[m.type] || 0) + (meta(m.type).group !== "others" && m.tier || 1);
  const rank = t => { const i = order.indexOf(t); return i < 0 ? 99 : i; };
  const mine = Object.keys(counts).filter(t => meta(t).group !== "others").sort((a, b) => rank(a) - rank(b));
  const chip = t => `<button class="tog${prefs.off.includes(t) ? "" : " on"}" data-t="${esc(t)}" style="--c:${meta(t).color}">${label(`${esc(meta(t).label)} <small>${counts[t]}</small>`)}</button>`;
  $("#chips").innerHTML = mine.map(chip).join("") || '<span class="sub">No events in this game</span>';
  const others = Object.keys(counts).filter(t => meta(t).group === "others").reduce((n, t) => n + counts[t], 0);
  const tg = $("#tgOthers");
  tg.innerHTML = label(`Others' events <small>${others}</small>`); tg.classList.toggle("on", prefs.showOthers); tg.disabled = !others;
}
function applyFilters() { S.shown = S.cur.markers.filter(isVisible); renderFilters(); renderTimeline(); renderList(); }
function renderAll() { if (!S.cur) return; applyFilters(); renderClipPanel(); }

function renderList() {
  $("#mcount").textContent = `${S.shown.length} shown`;
  // (no multikill number here: the text already says "Penta Kill"; the timeline markers have it)
  $("#mlist2").innerHTML = S.shown.map((m, i) => `<div class="mrow" data-i="${i}" title="${esc(m.label)}">
    <span class="sw" style="background:${meta(m.type).color}"></span><span class="mt">${fmtClock(m.t)}</span>
    ${markerIcons(m, 22) || '<span class="icons"></span>'}
    <span class="lb">${esc(m.label)}</span>
    ${S.cur.video ? '<button class="btn sm cut" data-cut title="Make a clip around this"><span class="t">Clip</span></button>' : ""}</div>`).join("");
  S.activeIdx = -2; S.needsCenter = true; wake();
}

/* ------------------------------------------------ "now playing" event, like live captions
   The event the video has reached is highlighted. The list follows it (centered) unless you are using the list:
   the pointer is over it, or you scrolled it by hand (then a "Follow video" button appears).
   Before the first event nothing is highlighted, but the list still follows the video: to its top (the first row);
   after the last event, the last row is the current one, which puts the list at its end. */
const evList = $("#mlist2");
let listHover = false, manualUntil = 0;
const canFollow = () => !listHover && performance.now() > manualUntil;
function activeIndex(g) {
  if (g == null || !S.shown.length) return -1;
  const p = S.pin;                 // you just clicked an event: it counts as "current" while the lead-in plays
  if (p) {
    const i = S.shown.indexOf(p);
    if (i >= 0 && g < p.t && g >= p.t - S.cfg.seekLead - 1) return i;
    S.pin = null;
  }
  let k = -1; for (let i = 0; i < S.shown.length; i++) if (S.shown[i].t <= g + 0.02) k = i;
  return k;
}
// the row the list follows: the current event, or the first row before the first event (-2 = not worked out yet)
const followRow = () => evList.children[S.activeIdx === -1 ? 0 : S.activeIdx];
function centerActive(smooth = true) {
  const row = followRow(); if (!row) return;
  const top = row.offsetTop - (evList.clientHeight - row.offsetHeight) / 2;
  evList.scrollTo({top: Math.max(0, Math.round(top)), behavior: smooth ? "smooth" : "auto"});
  S.needsCenter = false;
}
function updateActive(g) {
  const i = activeIndex(g);
  if (i !== S.activeIdx) {
    const old = evList.children[S.activeIdx], nw = evList.children[i];
    if (old) old.classList.remove("now");
    if (nw) nw.classList.add("now");
    S.activeIdx = i; S.needsCenter = true;
  }
  if (S.needsCenter && canFollow()) centerActive();
  updateFollowBtn();
}
// when the current event is out of view and you are not being followed, a button at the edge of the list (the side the
// video's position is on) brings you back
function updateFollowBtn() {
  const btn = $("#btnFollow"), row = followRow();
  if (!row || canFollow()) { btn.hidden = true; return; }
  const top = row.offsetTop - evList.scrollTop, bottom = top + row.offsetHeight;
  const above = bottom <= 4, below = top >= evList.clientHeight - 4;
  btn.hidden = !(above || below);
  // only touch the button when its side changes: this runs every frame, and a label rebuilt while it was being pressed
  // made the browser drop the click (it only worked when pressed beside the words)
  const side = above ? "top" : "bottom";
  if (!btn.hidden && btn.dataset.side !== side) {
    btn.dataset.side = side; btn.className = "btn " + side; btn.innerHTML = label((above ? "\u2191 " : "\u2193 ") + "Follow video");
  }
}
// a short fade at a list's top / bottom edge while there are more rows that way (History, Clips, Events, Licenses)
const licList = $("#licList");
function updateFades(list) {
  const w = list.parentElement, t = list.scrollTop;
  w.classList.toggle("up", t > 1);
  w.classList.toggle("down", t + list.clientHeight < list.scrollHeight - 1);
  w.style.setProperty("--gut", (list.offsetWidth - list.clientWidth) + "px");
  const last = list.lastElementChild;
  w.classList.toggle("full", !!last && last.offsetTop + last.offsetHeight >= list.clientHeight);
}
// looked at again whenever a list is scrolled, resized (or shown) or filled anew
for (const list of [evList, $("#glist"), $("#clist"), licList]) {
  const update = () => updateFades(list);
  list.addEventListener("scroll", update, {passive: true});
  new ResizeObserver(update).observe(list);
  new MutationObserver(update).observe(list, {childList: true});
}
evList.addEventListener("scroll", () => updateFollowBtn(), {passive: true});
// "over the list" includes the Follow video button floating on it: counted on the list alone, pointing at the button was
// leaving the list, so (more than 6 s after a scroll, video playing) the button hid, the pointer was over the list again,
// the button came back, and so on - a fast flicker
$("#evwrap").addEventListener("mouseenter", () => { listHover = true; wake(); });
$("#evwrap").addEventListener("mouseleave", () => { listHover = false; wake(); });
const userScrolled = () => { manualUntil = performance.now() + 6000; };
evList.addEventListener("wheel", userScrolled, {passive: true});
evList.addEventListener("touchmove", userScrolled, {passive: true});
evList.addEventListener("pointerdown", e => { if (e.target === evList) userScrolled(); });   // the scrollbar itself
$("#btnFollow").onclick = () => { manualUntil = 0; listHover = false; S.needsCenter = true; centerActive(); $("#btnFollow").hidden = true; };

/* ============================================================ timeline rendering */
const viewW = () => $("#lanes").clientWidth || 800;
const pct = g => ((g - S.v0) / (S.v1 - S.v0)) * 100;

function renderTimeline() {
  if (!S.cur) return;
  clampView(); syncAction(); renderRuler(); renderLanes(); renderClips(); renderBand(); renderOverview(); placePlayhead(currentG());
}

function renderRuler() {
  const el = $("#ruler"), W = viewW(), span = S.v1 - S.v0, pps = W / span;
  const steps = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
  const step = steps.find(s => s * pps >= 90) || 3600;
  const dec = step >= 1 ? 0 : Math.ceil(-Math.log10(step) - 1e-9);
  let html = "";
  const sub = step / 5;
  if (sub * pps >= 7) {
    for (let i = Math.ceil(S.v0 / sub); i <= Math.floor(S.v1 / sub); i++) {
      if (i % 5 === 0) continue;
      html += `<i class="tk" style="left:${pct(i * sub)}%"></i>`;
    }
  }
  for (let i = Math.ceil(S.v0 / step - 1e-9); i <= Math.floor(S.v1 / step + 1e-9); i++) {
    const t = i * step;
    const text = fmtClock(t, dec), end = pct(t) / 100 * W + 3 + text.length * 6.1 > W;   // (6.1px: a digit of the ruler's font)
    html += `<i class="tk maj" style="left:${pct(t)}%"></i><span class="tl${end ? " end" : ""}" style="left:${pct(t)}%">${text}</span>`;
  }
  el.innerHTML = html;
}

function renderLanes() {
  const el = $("#lanes"), W = viewW(), span = S.v1 - S.v0, next = [];       // (next: where the mark after this one begins, for each row)
  S.hits = []; S.hot = null;
  for (const m of S.shown.toReversed()) {
    const t1 = m.tEnd ?? m.t, {lane} = meta(m.type);
    if (t1 < S.v0 - 2 || m.t > S.v1 + 2) continue;
    const x0 = (m.t - S.v0) / span * W, x1 = (t1 - S.v0) / span * W;
    let left = x0 - 2.5, w = 5;
    // a multikill is at least as wide as its number needs. Where that would reach the next mark, it grows to the left instead
    if (m.tier) { w = Math.max(x1 - x0, 14); left = clamp((next[lane] ?? Infinity) - 1 - w, x1 - w, x0); }
    next[lane] = left;
    S.hits.push({m, x0: left, x1: left + w, lane});
  }
  el.innerHTML = S.hits.reverse().map(({m, x0, x1, lane}, k) => { const mt = meta(m.type);
    return `<div class="mk${m.tier ? " sp" : ""}${mt.group === "others" ? " oth" : ""}${outside(m)}" data-k="${k}" style="left:${x0}px;width:${x1 - x0}px;top:${lane * LANE_H + 4}px;background:${mt.color}">${m.tier || ""}</div>`; }).join("");
}

function renderBand() {
  const band = $("#clipband");
  if (!S.clip) { band.hidden = true; return; }
  const {a, b} = S.clip;
  band.hidden = false;
  const l = clamp(pct(a), 0, 100), r = clamp(pct(b), 0, 100);
  band.style.left = l + "%"; band.style.width = Math.max(0, r - l) + "%";
  band.querySelector(".a").style.display = (a >= S.v0 && a <= S.v1) ? "" : "none";
  band.querySelector(".b").style.display = (b >= S.v0 && b <= S.v1) ? "" : "none";
  band.style.display = (b < S.v0 || a > S.v1) ? "none" : "";
}

// A strip that shows the whole game (this one, and the one in full screen), or a clip: where a moment is on it, in %, and its events
const ovPct = (g, [d0, d1] = domain()) => clamp((g - d0) / (d1 - d0) * 100, 0, 100);
const ovEvents = (marks = S.shown, span = domain()) => marks.map(m => { const l = ovPct(m.t, span);
  return `<i class="${outside(m)}" style="left:${l}%;width:${ovPct(m.tEnd ?? m.t, span) - l}%;background:${meta(m.type).color}"></i>`; }).join("");
function renderOverview() {
  const p = ovPct;
  $("#ovlayer").innerHTML = ovEvents();
  const w = $("#ovwin"); w.style.left = p(S.v0) + "%"; w.style.width = Math.max(0.5, p(S.v1) - p(S.v0)) + "%";
  const c = $("#ovclip");
  if (S.clip) { c.hidden = false; c.style.left = p(S.clip.a) + "%"; c.style.width = Math.max(0.3, p(S.clip.b) - p(S.clip.a)) + "%"; } else c.hidden = true;
  drawStrip();
}

function currentG() {
  // (a press on a marker is not a scrub until the pointer moves: the video stays where it is, and so do playhead and list)
  if (S.drag && S.drag.kind === "scrub" && S.drag.moved && S.drag.g != null) return S.drag.g;
  return S.cur && S.cur.video ? v2g(video.currentTime || 0) : null;
}
function placePlayhead(g) {
  placeStrip(g);
  const ph = $("#playhead"), op = $("#ovplay");
  if (g == null || !S.cur) { ph.style.display = "none"; op.style.display = "none"; return; }
  // game second 0's frame centre can sit a hair before second 0 (e.g. 2.392 vs offset 2.394): keep it on the timeline
  const [d0, d1] = domain(); g = clamp(g, d0, d1);
  const inView = g >= S.v0 && g <= S.v1;
  ph.style.display = inView ? "" : "none"; if (inView) ph.style.left = pct(g) + "%";
  op.style.display = ""; op.style.left = clamp((g - d0) / (d1 - d0) * 100, 0, 100) + "%";
}

function ensureVisible(g) {
  if (g >= S.v0 && g <= S.v1) return;
  const w = S.v1 - S.v0; S.v0 = g - w / 2; S.v1 = S.v0 + w; clampView(); renderTimeline();
}

/* ------------------------------------------------ the clips that were made from this game
   A small gold mark for each on the ruler, from where to where it was cut (a clip's record has its times in the video). None is
   narrower than CLIP_W, and each begins at least CLIP_W and a gap after the one before it: those that are closer move apart, by
   the same to both sides, until zooming in gives them the room. Where two lie over each other, the one that begins later is on top. */
const CLIP_W = 12, CLIP_STEP = CLIP_W + 2;
// those that are (still) in the video, in game seconds, in the order they begin
function clipsHere() {
  if (!S.cur || !S.cur.video) return [];
  const [d0, d1] = domain();
  return clipsCache.filter(c => c.gameId === S.cur.id).map(c => ({c, a: Math.max(d0, v2g(c.videoStart)), b: Math.min(d1, v2g(c.videoEnd))}))
    .filter(k => k.b > k.a).sort((x, y) => x.a - y.a || y.b - x.b);
}
// where their marks are on a strip w pixels wide that shows the game from..to: [{c, l, r}, ...]
function placeClips(clips, w, from, to) {
  const x = g => (g - from) / (to - from) * w, [lo, hi] = domain().map(x), n = clips.length, step = Math.min(CLIP_STEP, (hi - lo) / n), groups = [];
  const marks = clips.map(({c, a, b}) => { const wide = Math.max(CLIP_W, x(b) - x(a)), l = (x(a) + x(b) - wide) / 2; return {c, l, r: l + wide}; });
  marks.forEach((k, i) => {                          // (a group: marks that move apart around the middle of where they should be)
    let g = {sum: k.l - i * step, n: 1};
    while (groups.length && groups.at(-1).sum / groups.at(-1).n > g.sum / g.n) { const last = groups.pop(); g = {sum: g.sum + last.sum, n: g.n + last.n}; }
    groups.push(g);
  });
  groups.flatMap(g => Array(g.n).fill(g.sum / g.n)).forEach((at, i) => {
    const k = marks[i]; k.l = Math.max(lo + i * step, Math.min(at + i * step, hi - CLIP_W - (n - 1 - i) * step)); k.r = Math.min(hi, Math.max(k.r, k.l + CLIP_W));
  });
  return marks;
}
// the marks, on any strip that shows the game from..to over its whole width (left alone when they are the same: the mouse may be at one)
function drawClips(el, from, to) {
  const w = el.clientWidth;
  el.marks = placeClips(clipsHere(), w, from, to).filter(k => k.r > 0 && k.l < w);
  const html = el.marks.map(k => `<i style="left:${k.l}px;width:${k.r - k.l}px"></i>`).join("");
  if (html !== el.drawn) el.innerHTML = el.drawn = html;
}
const renderClips = () => drawClips($("#tlclips"), S.v0, S.v1);          // (in full screen: drawStrip)
// the mark at (or right beside) this place of such a strip: {c, el}, or null
function clipAt(el, cx) {
  const x = cx - el.getBoundingClientRect().left; let near = 4, hit = null;
  (el.marks || []).forEach((k, i) => { const d = Math.max(k.l - x, x - k.r, 0); if (d <= near) { near = d; hit = {c: k.c, el: el.children[i]}; } });
  return hit;
}
// what the box beside the mouse says about a clip (left alone while it is about the same one: the picture would be put in anew at every move)
function clipTip(tip, c) {
  if (tip.clip === c && tip.querySelector(".cliptip")) return;
  tip.clip = c;
  tip.innerHTML = `<div class="cliptip">${c.hasThumb ? `<img alt="" src="/api/clips/${enc(c.id)}/thumb">` : ""}<div><div class="name">${esc(c.name)}</div>`
    + `<span class="s">Clip &middot; ${fmtClock(Math.floor(c.duration))} &middot; ${fmtBytes(c.bytes)}</span><span class="s">click: play it</span></div></div>`;
}
// ... and how many a game has, in its row in History. Written into the rows and not made with them: a new clip must not make the whole list anew
function countClips() {
  const by = Map.groupBy(clipsCache, c => c.gameId);
  for (const row of document.querySelectorAll("#glist .item.game")) {
    const n = (by.get(row.dataset.id) || []).length, was = row.querySelector(".nclips");
    if (n === (was ? +was.textContent : 0)) continue;
    if (was) was.remove();
    if (n) row.querySelector(".res").insertAdjacentHTML("afterend", `<span class="nclips" title="${n} clip${n === 1 ? "" : "s"}"><svg aria-hidden="true"><use href="#i-clip"/></svg>${n}</span>`);
  }
}

const clipsChanged = () => { countClips(); renderClips(); drawStrip(); };

/* ============================================================ timeline interaction */
const tl = $("#tl");
const xToG = cx => { const r = $("#lanes").getBoundingClientRect(); return S.v0 + clamp((cx - r.left) / r.width, 0, 1) * (S.v1 - S.v0); };

function hitAt(cx, cy) {
  const r = $("#lanes").getBoundingClientRect();
  // the ruler is for scrubbing, not for marker tooltips - but for the clips' marks at its bottom edge (a little above and below them counts, too)
  const clip = cy > r.top - 13 && cy < r.top + 2 && !clipHandleAt(cx) && clipAt($("#tlclips"), cx);
  if (clip || cy < r.top - 1) return clip || null;
  const x = cx - r.left, lane = Math.floor((cy - r.top - 4) / LANE_H);
  let best = null, bs = 1e9;
  for (const h of S.hits) {
    const dx = x < h.x0 ? h.x0 - x : x > h.x1 ? x - h.x1 : 0;
    if (dx > 6) continue;
    const sc = dx + (h.lane === lane ? 0 : 8);
    if (sc < bs || (sc === bs && (h.m.tier || !best.m.tier))) { bs = sc; best = h; }       // (where two lie over each other: the upper one)
  }
  return best;
}
function setHot(h) {
  const el = $("#lanes");
  if (S.hot != null) { const o = el.querySelector(`[data-k="${S.hot}"]`); if (o) o.classList.remove("hot"); }
  S.hot = h ? S.hits.indexOf(h) : null;              // (-1: a clip's mark)
  for (const e of $("#tlclips").children) e.classList.toggle("hot", !!h && e === h.el);
  if (S.hot != null && S.hot >= 0) { const n = el.querySelector(`[data-k="${S.hot}"]`); if (n) n.classList.add("hot"); }
}

// what is said about where the mouse is: the event there (m; and what a click on it does), else the time
function tipHtml(m, gs, dragged = S.drag, click = `click: jump ${S.cfg.seekLead} s before`) {
  if (!m) return `<b>${fmtClock(gs, 3)}</b>` + (dragged ? "" : '<span class="s">click to jump here</span>');
  const d = m.data || {};
  const second = d.victims ? `${d.kills} kills: ${d.victims.join(", ")}` : click;
  return `${markerIcons(m, 20)}<b>${esc(m.label)}</b> <span class="mono">${fmtClock(m.t, 1)}</span><span class="s">${esc(second)}</span>`;
}
function updateHover(e) {
  const gs = snapG(xToG(e.clientX)), line = $("#hoverline"), tip = $("#tip");
  const hit = S.drag ? null : hitAt(e.clientX, e.clientY);
  setHot(hit);
  line.hidden = false; line.style.left = pct(gs) + "%";
  if (hit && hit.c) clipTip(tip, hit.c); else tip.innerHTML = tipHtml(hit && hit.m, gs);
  tip.hidden = false;
  const W = $("#tlin").clientWidth, x = pct(gs) / 100 * W, w = tip.offsetWidth;
  tip.style.left = (x + 14 + w > W ? Math.max(0, x - 14 - w) : x + 14) + "px";
  tl.style.cursor = clipHandleAt(e.clientX) ? "ew-resize" : "pointer";
}
function hideHover() { $("#hoverline").hidden = true; $("#tip").hidden = true; setHot(null); }

function clipHandleAt(cx) {
  if (!S.clip) return null;
  const r = $("#lanes").getBoundingClientRect(), span = S.v1 - S.v0;
  const xa = r.left + (S.clip.a - S.v0) / span * r.width, xb = r.left + (S.clip.b - S.v0) / span * r.width;
  const da = Math.abs(cx - xa), db = Math.abs(cx - xb);
  if (Math.min(da, db) > 7) return null;
  return da <= db ? "a" : "b";
}

function scrubTo(g) {
  if (!S.cur || !S.cur.video) return;
  S.drag.g = g; scrubTarget = frameCenter(g + offset()); placePlayhead(g); wake();
}

tl.addEventListener("pointerdown", e => {
  if (e.button !== 0 || !S.cur) return;
  tl.setPointerCapture(e.pointerId);
  const g = xToG(e.clientX), which = clipHandleAt(e.clientX);
  if (which) { S.drag = {kind: "clip", which}; return; }
  const hit = hitAt(e.clientX, e.clientY);
  S.drag = {kind: "scrub", x0: e.clientX, hit, moved: !hit, g};
  previewEnd = null;
  if (!hit) scrubTo(g);   // seek immediately on press, then keep following while dragging
  updateHover(e);
});
tl.addEventListener("pointermove", e => {
  if (!S.cur) return;
  const d = S.drag;
  if (d) {
    const g = xToG(e.clientX);
    if (d.kind === "clip") setClipEdge(d.which, snapG(g));
    else if (d.moved || Math.abs(e.clientX - d.x0) >= 4) { d.moved = true; scrubTo(g); }
  }
  updateHover(e);
});
function endDrag() {
  const d = S.drag; S.drag = null; if (!d || d.kind !== "scrub" || !S.cur) return;
  if (d.hit && !d.moved) { if (d.hit.c) { hideHover(); hideStripTip(); openClip(d.hit.c); } else seekToMarker(d.hit.m); }
  else if (d.g != null && S.cur.video) { scrubTarget = null; video.currentTime = frameCenter(d.g + offset()); }
}
tl.addEventListener("pointerup", endDrag);
tl.addEventListener("pointercancel", endDrag);
tl.addEventListener("pointerleave", () => { if (!S.drag) hideHover(); });
tl.addEventListener("wheel", e => {
  if (!S.cur || e.ctrlKey) return;                                    // Ctrl + wheel zooms the window, as everywhere
  e.preventDefault();
  const [d0, d1] = domain(), w = S.v1 - S.v0, unit = e.deltaMode === 1 ? 33 : 1;
  if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
    const d = (e.deltaX || e.deltaY) * unit / viewW() * w; S.v0 += d; S.v1 += d;
  } else zoomAt(xToG(e.clientX), Math.exp(e.deltaY * unit * 0.0015));
  clampView(); renderTimeline();
}, {passive: false});

function zoomAt(gc, factor) {
  const [d0, d1] = domain(), w = S.v1 - S.v0, nw = clamp(w * factor, Math.min(0.4, d1 - d0), d1 - d0), f = (gc - S.v0) / w;
  S.v0 = gc - f * nw; S.v1 = S.v0 + nw; clampView(); renderTimeline();
}
function zoomButton(factor) { const g = currentG(); zoomAt(g != null && g >= S.v0 && g <= S.v1 ? g : (S.v0 + S.v1) / 2, factor); }
$("#zin").onclick = () => zoomButton(0.5);
$("#zout").onclick = () => zoomButton(2);
$("#zfit").onclick = () => { fitView(); renderTimeline(); };

// overview strip: drag the window to pan, click elsewhere to centre it there
const ov = $("#overview");
const ovToG = (cx, el = ov, [d0, d1] = domain()) => { const r = el.getBoundingClientRect(); return d0 + clamp((cx - r.left) / r.width, 0, 1) * (d1 - d0); };
function moveView(v0) { const w = S.v1 - S.v0; S.v0 = v0; S.v1 = v0 + w; clampView(); renderTimeline(); }
ov.addEventListener("pointerdown", e => {
  if (!S.cur) return; ov.setPointerCapture(e.pointerId);
  const g = ovToG(e.clientX), w = S.v1 - S.v0;
  if (g >= S.v0 && g <= S.v1) S.ovdrag = {off: g - S.v0}; else { S.ovdrag = {off: w / 2}; moveView(g - w / 2); }
});
ov.addEventListener("pointermove", e => { if (S.ovdrag) moveView(ovToG(e.clientX) - S.ovdrag.off); });
ov.addEventListener("pointerup", () => S.ovdrag = null);
ov.addEventListener("pointercancel", () => S.ovdrag = null);
window.addEventListener("resize", () => { if (S.cur) renderTimeline(); });

/* ============================================================ playback + our own controls
   The <video> has no native controls. Click it to play/pause; the right-click menu is disabled so the browser's
   "Show all controls" cannot bring them back. Volume only affects this viewer - exported clips are cut from the file. */
function togglePlay() { if (video.paused) { toAction(); video.play().catch(() => {}); } else video.pause(); }
function setMuted(m) {
  // unmuting after the slider was dragged to 0: bring back the last volume you had (not 0)
  if (!m && video.volume === 0) { video.volume = clamp(Number(prefs.lastVolume) || 1, 0.01, 1); prefs.volume = video.volume; }
  video.muted = m; prefs.muted = m; savePrefs(); syncVolumeUI();
}
const toggleMute = () => setMuted(!(video.muted || video.volume === 0));
// (there is one volume for all of Voidrec: the clip window has a slider and a Mute button, too, and they do the same)
const onVol = (type, fn, opts) => document.querySelectorAll(".vol").forEach(v => v.addEventListener(type, fn, opts));
function syncVolumeUI() {
  const lv = video.muted ? 0 : video.volume;
  document.querySelectorAll(".vol").forEach(v => { v.value = lv; v.style.setProperty("--v", lv); });
  clipVideo.volume = video.volume; clipVideo.muted = video.muted;
  // Mute shows the current state (unlike Play): speaker with waves = sound on, speaker with X = silent (muted or volume 0)
  const silent = video.muted || video.volume === 0;
  for (const mb of [$("#btnMute"), $("#dcMute")]) { mb.classList.toggle("alt", silent); mb.title = silent ? "Unmute (M)" : "Mute (M)"; mb.setAttribute("aria-label", silent ? "Unmute" : "Mute"); }
  $("#btnPlay").classList.toggle("alt", !video.paused);                      // alt = "Pause" + two bars
}
video.addEventListener("click", togglePlay);
video.addEventListener("play", syncVolumeUI); video.addEventListener("pause", syncVolumeUI);
video.addEventListener("volumechange", syncVolumeUI);
$("#btnPlay").onclick = e => { togglePlay(); e.currentTarget.blur(); };
$("#btnMute").onclick = e => { toggleMute(); e.currentTarget.blur(); };
onVol("input", e => {
  const v = +e.target.value; video.volume = v; video.muted = v === 0 ? true : false;
  prefs.volume = v; prefs.muted = video.muted; savePrefs();
});
// remember the volume you settled on (where you let go, or where a drag to 0 started), for Unmute
onVol("pointerdown", () => { if (!video.muted && video.volume > 0) { prefs.lastVolume = video.volume; savePrefs(); } });
onVol("change", e => { if (+e.target.value > 0) { prefs.lastVolume = +e.target.value; savePrefs(); } letGo(e.target); });
// let go of focus when the mouse button comes up, even if the value didn't change (a click on the knob alone):
// the gold focus outline is only for while you drag (keyboard Tab focus still keeps it)
onVol("pointerup", e => letGo(e.target));
onVol("lostpointercapture", e => letGo(e.target));
// saved prefs can be anything (old versions, hand edits): fall back to sane values instead of breaking the player
const volPref = (x, dflt) => { const n = Number(x); return x !== null && x !== "" && Number.isFinite(n) ? clamp(n, 0, 1) : dflt; };
prefs.volume = volPref(prefs.volume, 1); prefs.lastVolume = volPref(prefs.lastVolume, undefined); prefs.muted = prefs.muted === true; savePrefs();
video.volume = prefs.volume; video.muted = prefs.muted; syncVolumeUI();

// mouse wheel over the slider: 5% per notch; never scrolls the page or zooms the timeline
function setVolume(v) {
  v = Math.round(clamp(v, 0, 1) * 100) / 100;
  video.volume = v; video.muted = v === 0;
  prefs.volume = v; prefs.muted = video.muted; savePrefs(); syncVolumeUI();
}
let lastWheel = 0;
onVol("wheel", e => {
  if (e.ctrlKey) return;
  e.preventDefault(); e.stopPropagation();
  const cur = video.muted ? 0 : video.volume;
  // notches less than 0.6 s apart are one scroll; remember where it started, so Unmute after wheeling to 0 goes back there
  if (performance.now() - lastWheel > 600 && cur > 0) prefs.lastVolume = cur;
  lastWheel = performance.now();
  setVolume(cur + (e.deltaY < 0 ? 0.05 : e.deltaY > 0 ? -0.05 : 0));
}, {passive: false});

/* ============================================================ playback speed
   One speed for every player: speedControl(box, video) puts the value and its slider into a player row. It is not saved: a window that
   is opened starts at 1x. 1x is exactly the middle of the slider (the owner's choice), and each half of it is even: 0.25x to 1x, and 1x to 2x.
   1x draws the thumb to it from both sides, and yet every step beside it can be had: what it takes for itself comes off the two halves. */
const SPEED = {min: 0.25, max: 2, pull: 0.11,                          // (pull: how far from the middle it is still 1x; the slider is 1 long)
  step: 0.05, keys: [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2], rest: 400};  // rest: ms the mouse wheel stays at 1x
const speed = {now: 1, players: [], rested: 0};
const toStep = v => Math.round(Math.round(v / SPEED.step) * SPEED.step * 100) / 100;
// where the thumb is (0 to 1) -> the speed there, and back
function speedAt(x) {
  const far = clamp((Math.abs(x - 0.5) - SPEED.pull) / (0.5 - SPEED.pull), 0, 1);
  return toStep(1 + far * ((x < 0.5 ? SPEED.min : SPEED.max) - 1));
}
function speedPlace(v) {
  if (v === 1) return 0.5;
  const far = SPEED.pull + (v - 1) / ((v < 1 ? SPEED.min : SPEED.max) - 1) * (0.5 - SPEED.pull);
  return v < 1 ? 0.5 - far : 0.5 + far;
}
function setSpeed(v) {
  speed.now = v = clamp(Math.round(v * 100) / 100, SPEED.min, SPEED.max);
  for (const p of speed.players) {
    if (p.video.defaultPlaybackRate !== v) p.video.defaultPlaybackRate = v;       // (what the next video starts with)
    if (p.video.playbackRate !== v) p.video.playbackRate = v;
    p.bar.value = speedPlace(v); p.bar.style.setProperty("--v", speedPlace(v)); p.bar.setAttribute("aria-valuetext", v + "x");
    p.val.firstChild.textContent = v + "x"; p.val.setAttribute("aria-label", `Speed ${v}x`); p.row.classList.toggle("paced", v !== 1);      // (gold: see style.css)
  }
}
// < and >: from one of the usual speeds to the next. (Held down, they stop at 1x)
function speedKey(dir, held) {
  if ($(dlgClip.open ? "#dcPlay" : "#btnPlay").disabled || (held && speed.now === 1)) return;
  setSpeed((dir > 0 ? SPEED.keys.find(v => v > speed.now) : SPEED.keys.findLast(v => v < speed.now)) ?? speed.now); showBar();
}
function speedControl(box, el) {
  box.innerHTML = `<button class="btn sm speedval"><span class="t"></span></button><span class="speedbar"><input type="range" min="0" max="1" step="any" aria-label="Playback speed" title="Playback speed - drag, click or use the mouse wheel; double-click for 1x (< and >)"></span>`;
  const row = box.parentNode, val = box.querySelector("button"), bar = box.querySelector("input"), folded = () => getComputedStyle(bar.parentNode).position === "absolute";     // (style.css, .snug)
  speed.players.push({row, val, bar, video: el});
  el.addEventListener("ratechange", () => { if (el.playbackRate !== speed.now) setSpeed(el.playbackRate); });
  bar.addEventListener("input", () => setSpeed(speedAt(+bar.value)));
  bar.addEventListener("dblclick", () => setSpeed(1));
  for (const type of ["change", "pointerup", "lostpointercapture"]) bar.addEventListener(type, () => letGo(bar));    // (as the volume's)
  bar.addEventListener("keydown", e => {
    const dir = /^(Arrow(Right|Up)|PageUp)$/.test(e.key) ? 1 : /^(Arrow(Left|Down)|PageDown)$/.test(e.key) ? -1 : 0, far = {Home: SPEED.min, End: SPEED.max}[e.key];
    if (!dir && !far) return;
    e.preventDefault();
    if (e.key.startsWith("Page")) speedKey(dir); else setSpeed(far || toStep(speed.now + dir * SPEED.step));
  });
  // one notch is one step; at 1x it stops for a moment
  box.addEventListener("wheel", e => {
    if (e.ctrlKey || bar.disabled) return;
    e.preventDefault(); e.stopPropagation();
    if (!e.deltaY || performance.now() < speed.rested) return;
    setSpeed(toStep(speed.now - Math.sign(e.deltaY) * SPEED.step));
    if (speed.now === 1) speed.rested = performance.now() + SPEED.rest;
  }, {passive: false});
  // .sets: it is being used (the narrowest row, where it is not there at 1x, keeps it as long)
  const using = () => row.classList.toggle("sets", box.matches(".open, :hover"));
  const open = on => { box.classList.toggle("open", on); using(); };
  // the value: back to 1x; where there is no room for the slider it shows that
  val.onclick = e => {
    if (!folded()) return setSpeed(1);
    open(!box.classList.contains("open")); if (!e.detail) bar.focus();
  };
  for (const type of ["pointerenter", "pointerleave"]) box.addEventListener(type, using);
  val.addEventListener("pointerenter", () => { val.title = folded() || speed.now === 1 ? "Playback speed (< and >)" : "Back to 1x"; });
  // it closes with a click anywhere else, Esc, or Tab out of it, and when the window's size changes. (Not when what was clicked gives
  // the focus back to the popup it is in: letGo)
  document.addEventListener("pointerdown", e => { if (!box.contains(e.target)) open(false); }, true);
  box.addEventListener("focusout", e => { if (e.relatedTarget && !box.contains(e.relatedTarget) && !e.relatedTarget.matches("dialog")) open(false); });
  addEventListener("resize", () => open(false));
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || !box.classList.contains("open")) return;
    e.preventDefault(); e.stopPropagation(); if (document.activeElement === bar) val.focus(); open(false);
  }, true);
  setSpeed(speed.now);
}
speedControl($("#speed"), video);

function seekToG(g, ensureG) {
  if (!S.cur || !S.cur.video) return;
  previewEnd = null;                                   // (going somewhere else ends the preview of a clip)
  const [d0] = domain(); g = Math.max(d0, g);
  ensureVisible(Math.min(g, ensureG ?? g));
  video.currentTime = frameCenter(g + offset());
  video.play().catch(() => {});
}
function seekToMarker(m) { S.pin = m; seekToG(m.t - S.cfg.seekLead, m.t); }

function stops() {
  const [d0] = domain(), off = offset(), st = [d0 + off];
  for (const m of S.shown) st.push(Math.max(d0, m.t - S.cfg.seekLead) + off);
  const vd = vidDur(); if (vd) st.push(vd);
  st.sort((a, b) => a - b);
  return st.filter((v, i) => i === 0 || v - st[i - 1] > 0.05);
}
function jump(dir) {
  if (!S.cur || !S.cur.video) return;
  const now = video.currentTime, st = stops(), vd = vidDur();
  let target = null;
  if (dir > 0) target = st.find(v => v > now + 0.5) ?? null;
  else { for (const v of st) if (v < now - 1.5) target = v; if (target == null) target = st[0]; }
  if (target == null) return;
  previewEnd = null;
  const atEnd = vd != null && target >= vd - 0.05;
  ensureVisible(v2g(target));
  video.currentTime = atEnd ? vd : frameCenter(target);
  if (!atEnd) video.play().catch(() => {});
}
function stepFrame(dir, v = video, f = fps()) {
  if (v === video && (!S.cur || !S.cur.video)) return;
  v.pause(); const k = Math.floor(v.currentTime * f + 1e-6);
  v.currentTime = Math.max(0, (k + dir + 0.5) / f);
}

/* ============================================================ "Only the action"
   A switch: the video plays one of your kills or deaths after the other and jumps over what lies between. Which parts are played
   follows from the marks on the timeline (so from the Show filters, too): each part belongs to a mark that can be seen.
   What the user does wins: moved by hand to a place outside the parts, the video plays on from there, and the jumping goes on
   at the end of the next part it reaches. So a jump is only ever made from a place that was reached by playing, and never twice. */
const ACTION = {types: ["kill", "death"],     // what counts
  before: 8, after: 5,                        // seconds that are played before and after each
  gap: 5,                                     // less than this between two is played as well: not worth a jump
  full: 2};                                   // a recording has a complete picture every 2 seconds (capture.py: -g)
// The parts to play, in game seconds and in order: [{a, b}, ...], from these markers, within the video (from, to).
// A multikill counts from its first kill to its last.
function actionParts(markers, [from, to]) {
  const parts = [], end = m => m.tEnd ?? m.t;
  for (const m of markers.filter(m => ACTION.types.includes(m.type) && end(m) > from && m.t < to).sort((x, y) => x.t - y.t)) {
    const a = Math.max(from, m.t - ACTION.before), b = Math.min(to, end(m) + ACTION.after), last = parts.at(-1);
    if (last && a - last.b < ACTION.gap) last.b = Math.max(last.b, b); else parts.push({a, b});
  }
  return parts;
}
// Each part starts at the complete picture nearest to its start (so up to a second earlier or later): to show any other picture the
// browser first has to work through all since the last complete one, and the video stood still for up to half a second at a jump
function startFull(parts, from, off = offset()) {
  if (ACTION.full) for (const p of parts) if (p.a > from) p.a = Math.max(from, Math.round((p.a + off) / ACTION.full) * ACTION.full - off);
  return parts;
}
// on: the switch (not saved; it stays on for the next game). parts: those of the game that is open (none: nothing to skip to).
// free: the video was moved, and has not come to a part since. opened: where openGame put it (that is not "moved by hand")
const action = {on: false, parts: [], free: false, opened: null};
const skipping = () => action.on && action.parts.length > 0;
const outside = m => action.parts.some(p => m.t <= p.b && (m.tEnd ?? m.t) >= p.a) ? "" : " out";        // (a mark's class, see style.css)
// the parts in gold, on any strip that shows the game from..to over its whole width
function drawParts(el, from, to) {
  const x = g => clamp((g - from) / (to - from) * 100, 0, 100);
  el.innerHTML = action.parts.filter(p => p.b > from && p.a < to).map(p => `<i style="left:${x(p.a)}%;width:${x(p.b) - x(p.a)}%"></i>`).join("");
}
// the parts, the button and the gold, whenever the game, the filters or the visible window of the timeline changed
function syncAction() {
  const b = $("#btnAction"), playable = !$("#btnPlay").disabled, kinds = list => ACTION.types.filter(t => list.some(m => m.type === t)).map(t => meta(t).label);
  action.parts = playable ? startFull(actionParts(S.shown, domain()), domain()[0]) : [];
  const some = action.parts.length > 0;
  const text = "Only the action" + (some ? ` · ${fmtClock(action.parts.reduce((sum, p) => sum + p.b - p.a, 0))}` : "");
  b.title = text + (some ? ` - plays your ${kinds(S.shown).join(" and ").toLowerCase()}, and skips the rest (A)` : !S.cur ? " (A)" : !playable ? " - there is no video to play"
    : actionParts(S.cur.markers, domain()).length ? ` - ${kinds(S.cur.markers).join(" and ")} are switched off under Show` : " - you have no kills or deaths in this video");
  b.disabled = !some; b.setAttribute("aria-pressed", skipping());
  $("#main").classList.toggle("action", skipping());
  drawParts($("#tlparts"), S.v0, S.v1); drawParts($("#ovparts"), ...domain()); peek();
  const t = b.querySelector(".t");
  if (t.textContent !== text) { t.textContent = text; fitPlayer(); }
}
// the mouse is on the button, or the keyboard's focus: the gold shows what it would play
const peek = () => { const b = $("#btnAction"); $("#main").classList.toggle("peek", !b.disabled && b.matches(":hover, :focus-visible")); };
for (const type of ["pointerenter", "pointerleave", "focus", "blur"]) $("#btnAction").addEventListener(type, peek);
const partAt = g => action.parts.find(p => g > p.a - 0.1 && g < p.b);     // (0.1: the picture a jump lands on can begin just before the part)
const nextPart = g => action.parts.find(p => p.a > g);
function goToPart(p) { video.currentTime = frameCenter(p.a + offset()); }
// The next part is read from the disk ahead of time, by a second player that nobody sees: it waits at the start of that part, and what it
// has read is in memory when the video jumps there. (A hard disk that is busy made a jump take up to a second)
const ahead = document.createElement("video"); ahead.muted = true; ahead.preload = "auto";
function readAhead(g) {
  const src = skipping() && g != null && video.readyState >= 1 && video.getAttribute("src");
  if (!src) return stopAhead();
  if (video.seeking || S.drag) return;                 // (the disk is busy with what the user wants to see now)
  const at = frameCenter((nextPart(g) || action.parts[0]).a + offset());        // (after the last part, Play starts at the first)
  if (ahead.getAttribute("src") !== src) ahead.src = src; else if (ahead.__at === at) return;
  ahead.__at = at; ahead.currentTime = at;
}
function stopAhead() { if (ahead.hasAttribute("src")) { ahead.removeAttribute("src"); ahead.load(); } }       // (and lets go of the file)
// Play was pressed, or it was switched on while the video plays: outside the parts it goes to the next one (after the last one: to the first)
function toAction() {
  const g = currentG();
  // (a game that is still loading: the video says that it was moved only when it has loaded)
  const free = action.free || (video.readyState < 1 && Math.abs(video.currentTime - (action.opened ?? 0)) > 0.001);
  if (!skipping() || g == null || previewEnd != null || (!video.ended && (free || partAt(g)))) return;
  goToPart(!video.ended && nextPart(g) || action.parts[0]);
}
// while the video plays (tick): over the end of a part, on to the next one; after the last one it stops
function followAction() {
  if (!skipping() || video.paused || video.readyState < 1 || video.seeking || scrubTarget != null || (S.drag && S.drag.kind === "scrub") || previewEnd != null) return;
  const g = v2g(video.currentTime);
  if (partAt(g)) { action.free = false; return; }
  if (action.free) return;
  const next = nextPart(g);
  if (next) goToPart(next); else video.pause();
}
// (every jump counts as "moved", also its own: that one ends in a part. Should it ever not, the video plays on instead of jumping again)
video.addEventListener("seeking", () => {
  if (action.opened == null || Math.abs(video.currentTime - action.opened) > 0.001) action.free = true;
  action.opened = null;
});
video.addEventListener("play", toAction);                // (a keyboard's own Play key does not come through togglePlay)
video.addEventListener("timeupdate", followAction);      // (a few times a second, also while the window is covered or minimised: tick rests then)
// It is a way of watching, like the speed, and no Play button: a paused video stays paused, where it is. Play then goes to the next part
function toggleAction() {
  const b = $("#btnAction");
  if (b.disabled) { if (S.cur) toast(b.title); return; }
  action.on = !action.on; syncAction();
  if (!action.on) return;
  previewEnd = null; action.free = false;
  if (!video.paused) toAction();
}
$("#btnAction").onclick = toggleAction;

// The Play row is too narrow for everything in it: the speed folds up to its value, "Only the action" gives up its words, then the volume gets
// shorter (style.css), Play gives up its word, and last the speed is not there. (The spacer has a width only when nothing else wants
// more.) The clip window's row does the same
const GIVES = ["snug", "tight", "tighter", "tightest"];
const rowLo = bar => { bar.style.width = "min-content"; const w = bar.getBoundingClientRect().width; bar.style.width = ""; return w; };
function fitPlayer(bar = $("#transport")) {
  bar.classList.remove(...GIVES);
  for (const how of GIVES) {
    if (how === "snug" || how === "tight" ? bar.querySelector(".grow").getBoundingClientRect().width >= 1 : rowLo(bar) <= bar.getBoundingClientRect().width + 0.05) return;
    bar.classList.add(how);
  }
}
for (const bar of [$("#transport"), $("#dcRow")]) new ResizeObserver(() => fitPlayer(bar)).observe(bar);

/* The playhead, the highlighted event and the clock follow the video: at every frame while something moves (the video
   plays or jumps, the timeline is dragged), else a few times a second. (At every frame all the time, Voidrec's window cost
   about 1.5% of a processor core just being on screen - next to a game, on a second monitor.) */
let tickFrame = 0, tickTimer = 0;
function nextTick(moving) {
  if (moving) { clearTimeout(tickTimer); tickTimer = 0; if (!tickFrame) tickFrame = requestAnimationFrame(tick); }
  else if (!tickFrame && !tickTimer) tickTimer = setTimeout(tick, 250);
}
const wake = () => nextTick(true);
for (const type of ["play", "seeking", "seeked", "pause", "loadedmetadata"]) video.addEventListener(type, wake);
function tick() {
  tickFrame = tickTimer = 0;
  if (S.cur && S.cur.video) {
    if (scrubTarget != null && !video.seeking) { video.currentTime = scrubTarget; scrubTarget = null; }
    let g = currentG();
    if (!S.drag && scrubTarget == null && !video.seeking && !video.paused && g < domain()[0] - 0.05) {  // playing into the loading screen
      video.currentTime = domain()[0] > 0 ? frameCenter(domain()[0] + offset()) : startV(); g = domain()[0];
    }
    placePlayhead(g); updateActive(g);
    if (previewEnd != null && video.currentTime >= previewEnd) { video.pause(); previewEnd = null; }
    followAction(); readAhead(g);
    if (!video.paused && !S.drag && zoomed()) {
      const w = S.v1 - S.v0;
      if (g > S.v1 - 0.05 * w || g < S.v0) { S.v0 = g - 0.1 * w; S.v1 = S.v0 + w; clampView(); renderTimeline(); }
    }
    const txt = `Game ${fmtClock(g > -0.05 ? Math.max(0, g) : g, 2)} · Video ${fmtClock(video.currentTime || 0, 2)} · ${fps().toFixed(fps() % 1 ? 2 : 0)} FPS`;
    if (txt !== lastClock) { lastClock = txt; $("#clock").textContent = txt; }
  } else if (S.cur && lastClock !== "x") { lastClock = "x"; $("#clock").textContent = "No video - events are shown on game time"; }
  nextTick(S.cur && S.cur.video && (!video.paused || video.seeking || S.drag || scrubTarget != null));
}

$("#clock").addEventListener("mouseenter", e => { e.target.title = e.target.textContent; });     // (a narrow window cuts it off)

/* ============================================================ full screen
   The video's column (#vidcol) goes full screen, and with it the row of player controls, which style.css then puts into a bar over the
   bottom of the picture (#fsbar): the same buttons, so what is added to the row is there as well. Above them a strip shows the
   whole game: its events, the parts of "Only the action", the clip's range and the playhead.
   The bar and the mouse pointer go BAR_STAYS after the last thing the user did, while the video plays; hidden, nothing in it is drawn.
   The page behind keeps the size it had until it shows again (holdPage), so that nothing in it has moved then.
   The player of the clip window does all of this in the same way (CLIP), also when a clip was opened in the full screen of a game: its
   own then lies over that one. */
const vidcol = $("#vidcol"), fsbar = $("#fsbar"), strip = $("#strip"), stripIn = $("#stripIn"), BAR_STAYS = 2500;
// box: what goes full screen, with the picture (stage) and the bar in it; draw: what the bar shows, when it can be seen
const GAME = {box: vidcol, stage: $("#stage"), video, bar: fsbar, button: $("#btnFull"), draw: () => drawStrip()};
const CLIP = {box: $("#dcPlayer"), stage: $("#dcStage"), video: clipVideo, bar: $("#dcBar"), button: $("#dcFull"), draw: () => placeClip()};
const inFull = (p = GAME) => p.box.matches(":fullscreen");          // (the game's also while the clip's lies over it)
const fullNow = () => [GAME, CLIP].find(p => p.box === document.fullscreenElement);        // the one that fills the screen
let fsTop = null;                // ... and what did until now
let fsHeld = null;               // the size of the window that the page is held at: from just before the full screen until just after it
function holdPage() {
  fsHeld = {w: innerWidth, h: innerHeight, over: false, parts: [rootEl, $("#side"), $("#main"), $("#evcol")]};
  if (dlgClip.open) fsHeld.parts.push(dlgClip);
  const sizes = fsHeld.parts.map(e => e.getBoundingClientRect());
  fsHeld.parts.forEach((e, i) => { e.style.width = sizes[i].width + "px"; e.style.height = sizes[i].height + "px"; if (e !== rootEl) e.style.flex = "none";
    if (e === dlgClip) e.style.margin = `${sizes[i].top}px 0 0 ${sizes[i].left}px`; });
}
function letPageGo() {
  if (!fsHeld) return;
  for (const e of fsHeld.parts) e.style.width = e.style.height = e.style.flex = e.style.margin = "";
  fsHeld = null; refit();
}
// (the window has its old size back a moment before or after the end of the full screen; an intermediate size does not count)
const pageBack = () => { if (fsHeld && fsHeld.over && innerWidth === fsHeld.w && innerHeight === fsHeld.h) letPageGo(); };
addEventListener("resize", pageBack, true);

function toggleFullscreen(p = GAME) {
  if (inFull(p)) return void document.exitFullscreen().catch(() => {});
  if (p.button.disabled || (fsHeld && !fsHeld.over && !fullNow())) return;        // (there is nothing to play; or it is on its way)
  if (!fullNow()) { letPageGo(); holdPage(); }                    // (else the page is held already: a clip in the full screen of its game)
  p.draw();                                                       // (drawn before it is seen)
  p.box.requestFullscreen().catch(() => fullNow() || letPageGo());
}
for (const p of [GAME, CLIP]) p.button.onclick = e => { toggleFullscreen(p); letGo(e.currentTarget); };
// What is outside of it cannot be clicked in full screen, and nothing outside an open popup: the messages come into the one that is in front
const toastHost = () => inFull(CLIP) ? CLIP.box : dlgClip.open ? dlgClip : inFull() ? vidcol : document.body;
function hostToast() {
  const t = $("#toast"), said = t.matches(":popover-open") && !(fsNote && fsNote.isConnected);         // (fsNote: how to go on from the full screen)
  toastHost().append(t); if (said) t.showPopover();              // (shown again = on top again)
}
document.addEventListener("fullscreenchange", () => {
  const was = fsTop; fsTop = document.fullscreenElement;
  if (!fsHeld) return;
  for (const p of [GAME, CLIP]) {
    const name = inFull(p) ? "Leave full screen" : "Full screen";
    p.button.title = `${name} (F)`; p.button.setAttribute("aria-label", name); p.box.classList.remove("quiet");
  }
  hostToast();
  if (S.drag) endDrag();
  S.ovdrag = null; clipDrag = null; syncControls(); syncClip(); clearTimeout(barTimer);
  hideStripTip(); hideStripTip(clipStrip);
  if (fullNow()) return showBar();
  // Esc with a popup open (the shortcuts, a clip): Edge leaves the full screen and keeps the key, so what Esc closes in the window is
  // closed here: the popup on top. (Not the clip's window when it was its own full screen that ended)
  const popup = [...document.querySelectorAll("dialog[open]")].at(-1);
  if (popup && was && !(popup === dlgClip && was === CLIP.box)) popup.close();
  fsHeld.over = true; pageBack(); setTimeout(() => { if (fsHeld && fsHeld.over) letPageGo(); }, 500);
});

// A double click on the video, too. Its two clicks have already played and paused, or the other way round; where the video was
// paused it is put back to that picture (which is not "moved by hand" to "Only the action": Play goes on as it would have)
let fsPressed = null;
for (const p of [GAME, CLIP]) {
  p.stage.addEventListener("mousedown", e => { if (e.detail === 1) fsPressed = {paused: p.video.paused, at: p.video.currentTime, free: action.free}; });
  p.stage.addEventListener("dblclick", e => {
    if (e.target.closest("button") || p.button.disabled) return;
    if (fsPressed && fsPressed.paused && e.target === p.video) {
      p.video.pause(); p.video.currentTime = fsPressed.at;
      if (p === GAME) { action.opened = fsPressed.at; action.free = fsPressed.free; }
    }
    toggleFullscreen(p);
  });
}

let barTimer = 0, mouseAt = "";
const barSeen = () => !!fsHeld && !vidcol.classList.contains("quiet");
// what keeps it there: paused, the mouse on it (or on a message), something in it being dragged, moving around in it with Tab. (The
// end of each of these shows it anew, so nobody has to look again)
const barStays = ({video, bar}) => video.paused || bar.matches(":hover, :active") || $("#toast").matches(":hover") || (html.classList.contains("kbd") && bar.matches(":focus-within"));
function showBar() {
  const p = fullNow(); if (!p) return;
  if (p.box.classList.contains("quiet")) { p.box.classList.remove("quiet"); p.draw(); }
  clearTimeout(barTimer);
  barTimer = setTimeout(() => { if (inFull(p) && !barStays(p)) p.box.classList.add("quiet"); }, BAR_STAYS);
}
for (const p of [GAME, CLIP]) {
  // (the browser also says the mouse moved when what is under it changed)
  p.box.addEventListener("pointermove", e => { const at = `${e.screenX},${e.screenY}`; if (at !== mouseAt) { mouseAt = at; showBar(); } });
  for (const type of ["pointerleave", "pointerup", "focusout"]) p.bar.addEventListener(type, showBar);
  for (const type of ["play", "pause", "volumechange", "ratechange"]) p.video.addEventListener(type, showBar);
}
document.addEventListener("keydown", e => { if (/^(ArrowLeft|ArrowRight|Tab|[anp,.])$/i.test(keyOf(e))) showBar(); });      // (the keys that jump: where am I now?)

let stripHtml = "";
function drawStrip() {
  if (!barSeen()) return;
  drawParts($("#stripGold"), ...domain());
  const c = $("#stripClip"); c.hidden = !S.clip;
  if (S.clip) { c.style.left = ovPct(S.clip.a) + "%"; c.style.width = ovPct(S.clip.b) - ovPct(S.clip.a) + "%"; }
  const events = ovEvents();                         // (left alone when they are the same: the mouse may be at one)
  if (events !== stripHtml) { $("#stripEvents").innerHTML = stripHtml = events; hideStripTip(); }
  drawClips($("#stripClips"), ...domain());
  placeStrip(currentG());
}
new ResizeObserver(drawStrip).observe(stripIn);      // (the clips' marks go by its width, which it has only in full screen)
function placeStrip(g) {
  if (!barSeen()) return;
  const [, end] = domain(), total = fmtClock(Math.floor(end)), ph = $("#stripPlay"), time = $("#fsTime");
  ph.hidden = g == null; if (g != null) ph.style.left = ovPct(g) + "%";
  const text = !S.cur ? "" : g == null ? total : `${fmtClock(Math.floor(clamp(g, 0, end)))} / ${total}`;
  if (text !== time.textContent) { time.textContent = text; time.style.minWidth = `${2 * total.length + 3}ch`; }     // (as wide at 9:59 as at 10:00)
}
// Pointing at a strip: this one, or the clip window's (clipStrip). in: the strip itself; marks: its events; span: what it shows, from..to;
// snap: the picture that is nearest; dragged: it is being dragged; html: what is said about an event or a time; clips: the marks of clips above it
const gameStrip = {in: stripIn, clips: $("#stripClips"), marks: () => S.shown, span: domain, snap: snapG, dragged: () => S.drag, html: tipHtml};
// what is at this place of the strip: above it a clip's mark, else the nearest event, and of those that lie over each other the upper one (as in hitAt)
function stripHit({clientX: cx, clientY: cy}, s = gameStrip) {
  const clip = s.clips && cy < s.in.getBoundingClientRect().top + 2 && clipAt(s.clips, cx); if (clip) return clip;
  let best = null, bs = 5;
  [...$(".strip-events", s.in).children].forEach((e, i) => {
    const r = e.getBoundingClientRect(), dx = Math.max(r.left - cx, cx - r.right, 0);
    if (dx < bs || (dx === bs && best)) { bs = dx; best = {m: s.marks()[i], el: e}; }
  });
  return best;
}
function stripHover(e, s = gameStrip) {
  const w = s.in.clientWidth, hit = s.dragged() ? null : stripHit(e, s), g = s.snap(ovToG(e.clientX, s.in, s.span())), tip = $(".strip-tip", s.in), line = $(".strip-line", s.in), x = ovPct(g, s.span()) / 100 * w;
  for (const o of s.in.querySelectorAll(".hot")) if (o !== hit?.el) o.classList.remove("hot");
  if (hit) hit.el.classList.add("hot");
  line.hidden = false; line.style.left = x + "px";
  if (hit && hit.c) clipTip(tip, hit.c); else tip.innerHTML = s.html(hit && hit.m, g);
  tip.hidden = false;
  tip.style.left = clamp(x - tip.offsetWidth / 2, 0, Math.max(0, w - tip.offsetWidth)) + "px";
}
function hideStripTip(s = gameStrip) { $(".strip-tip", s.in).hidden = $(".strip-line", s.in).hidden = true; for (const o of s.in.querySelectorAll(".hot")) o.classList.remove("hot"); }
// click, drag, click an event: as on the timeline
strip.addEventListener("pointerdown", e => {
  if (e.button !== 0 || !S.cur) return;
  strip.setPointerCapture(e.pointerId);
  const hit = stripHit(e), g = ovToG(e.clientX, stripIn);
  S.drag = {kind: "scrub", x0: e.clientX, hit, moved: !hit, g}; previewEnd = null;
  if (!hit) scrubTo(g);
  stripHover(e);
});
strip.addEventListener("pointermove", e => {
  if (!S.cur) return;
  const d = S.drag;
  if (d && (d.moved || Math.abs(e.clientX - d.x0) >= 4)) { d.moved = true; scrubTo(ovToG(e.clientX, stripIn)); }
  stripHover(e);
});
strip.addEventListener("pointerup", endDrag);
strip.addEventListener("pointercancel", endDrag);
strip.addEventListener("pointerleave", () => { if (!S.drag) hideStripTip(); });

// C, I and O work here, too, but the panel that makes the clip is behind: say what they did, and how to go on
let fsNote = null;
function clipNote() {
  if (!inFull()) return;
  showBar();
  toast(`Clip from ${fmtClock(S.clip.a, 1)} to ${fmtClock(S.clip.b, 1)} (${(S.clip.b - S.clip.a).toFixed(1)} s). The keys I and O set its start and end.`, false, [{label: "Finish the clip", fn: () => toggleFullscreen()}]);
  fsNote = $("#toast").firstElementChild;
}

/* ============================================================ behave like an app, not a web page
   Switched off: the browser's right-click menu, its shortcuts (print, save, find, view source, back/forward...),
   dragging things around and dropping files in. Kept: selecting text, copy/paste, zoom, F5. (Edge's pop-up over selected
   text is a setting of the window's own profile: see voidrec/winsys.py. Ctrl+N/T/W cannot be blocked by a page.) */
document.addEventListener("contextmenu", e => e.preventDefault());
// clips are meant to be dragged out (onto Discord, a folder); nothing else is
document.addEventListener("dragstart", e => { const el = e.target.closest ? e.target : e.target.parentElement; if (!el.closest(".clipitem[draggable=true]")) e.preventDefault(); });
for (const type of ["dragover", "drop"]) document.addEventListener(type, e => e.preventDefault());   // a dropped file would replace the app
// the wheel button (the browser's drifting "autoscroll") and the mouse "back" / "forward" side buttons
for (const type of ["mousedown", "mouseup"]) document.addEventListener(type, e => { if (e.button === 1 || e.button === 3 || e.button === 4) e.preventDefault(); });
const CTRL_KEEP = new Set(["c", "x", "v", "a", "z", "y", "+", "-", "=", "0", "insert", "backspace", "delete", "arrowleft", "arrowright", "arrowup", "arrowdown", "home", "end"]);
// The key that was pressed, for every shortcut: go by this, never by e.key. It is what the key types; but with the keyboard set to another
// alphabet (Greek, Russian...) that is α or ф, also together with Ctrl, and then it is the letter in that place: the one printed on the
// same key. (Not always the place: on a French keyboard A is where Q is here)
const PLACES = {Comma: ",<", Period: ".>", Slash: "/?"};
function keyOf(e) {
  const k = e.key || "", letter = /^Key([A-Z])$/.exec(e.code);
  if (k.length !== 1 || k <= "~") return k;
  return letter ? letter[1].toLowerCase() : PLACES[e.code]?.[+e.shiftKey] ?? k;
}
function browserShortcut(e) {
  const k = k0(e);
  if (e.getModifierState("AltGraph")) return false;                   // AltGr types characters (it reads as Ctrl+Alt)
  if (e.ctrlKey || e.metaKey) return e.shiftKey ? !["z", "+", "arrowleft", "arrowright", "home", "end"].includes(k) : !CTRL_KEEP.has(k);
  if (e.altKey) return ["arrowleft", "arrowright", "home", "d", "e", "f"].includes(k);   // back / forward / home / menus
  return ["f1", "f3", "f7", "f11", "f12", "browserback", "browserforward"].includes(k);
}
document.addEventListener("keydown", e => { if (browserShortcut(e)) e.preventDefault(); }, true);

// The gold focus ring shows only while you move around with Tab, as in Windows itself (its focus frames stay hidden until
// you use the keyboard to get around). Chromium would also show it on any key pressed after a click: M for mute rang the
// button you had clicked last. And a clicked button or tick box lets go of the focus, so Space and Enter belong to the
// player again (Space plays; it does not click that button once more); inside a popup the focus goes to the popup itself.
const html = document.documentElement, CONTROLS = "button, input[type=checkbox], input[type=radio]";
document.addEventListener("keydown", e => { if (e.key === "Tab") html.classList.add("kbd"); }, true);
document.addEventListener("pointerdown", () => html.classList.remove("kbd"), true);
function letGo(el) { const d = el.closest("dialog[open]"); if (d) d.focus(); else el.blur(); }
// A popup that opens has the focus itself, too. The browser gives it to the first button in it: Space closed Settings, and renamed a
// clip instead of playing it. (Not "are you sure?": there it is on Cancel, so that no key pressed too soon can delete.)
function openPopup(d) { d.showModal(); d.focus(); }
document.addEventListener("click", e => {
  if (!e.detail) return;                              // (0 = Enter or Space clicked it: that is keyboard use, keep the focus)
  const path = e.composedPath();                      // (not e.target.closest: a handler may have redrawn the button's label already)
  // (a label's control only when that is a button/tick box: a typing field inside a label, e.g. "Name [....]", keeps the focus)
  const lc = path.find(n => n.tagName === "LABEL")?.control;
  const typing = path.some(n => n.matches?.("input, select, textarea") && !n.matches(CONTROLS));
  const el = path.find(n => n.matches?.(CONTROLS)) || (!typing && lc?.matches(CONTROLS) ? lc : null);
  if (!el) return;
  setTimeout(() => { if (document.activeElement === el) letGo(el); });   // (after its own handler, which may move the focus on purpose)
});
for (const d of document.querySelectorAll("dialog")) {
  d.tabIndex = -1;                                    // (a popup can hold the focus; style.css draws no ring around it)
  // a closed popup gives the focus back to what had it, e.g. the Settings button you clicked: not after a click, see above
  d.addEventListener("close", () => { const a = document.activeElement; if (!html.classList.contains("kbd") && a && a.matches(CONTROLS)) letGo(a); });
}

const k0 = e => keyOf(e).toLowerCase();
document.addEventListener("keydown", e => {
  const isText = ["SELECT", "TEXTAREA"].includes(e.target.tagName) || (e.target.tagName === "INPUT" && e.target.type !== "range");
  if (isText || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = keyOf(e), clip = dlgClip.open && !document.querySelector("dialog[open]:not(#dlgClip)");      // (clip: the clip window is in front)
  if (k === "?" && !e.repeat && $("#dlgKeys").open) { e.preventDefault(); return $("#dlgKeys").close(); }
  if (k === "?" && !e.repeat && (clip || !document.querySelector("dialog[open]"))) { e.preventDefault(); return showKeys(); }
  if (e.target.type === "range" && !/^[m<>]$/i.test(k)) return;          // on the sliders only M, < and > are ours (arrows/Home/End move them)
  if (!clip && document.querySelector("dialog[open]")) return;
  if (e.repeat && /^[ afm]$/i.test(k)) return e.preventDefault();       // (what switches on and off: once, however long the key is held)
  if (clip) return clipKey(e);
  if (k === "Escape" && inFull()) return toggleFullscreen();       // (Edge does this by itself, and keeps the key)
  if (k === "Escape" && sideShown()) return showSide(false);
  if (e.target.tagName === "BUTTON" && (k === " " || k === "Enter")) return;   // let a focused button act
  if (k === " ") { e.preventDefault(); togglePlay(); }
  else if (k === "a" || k === "A") toggleAction();
  else if (k === "f" || k === "F") toggleFullscreen();
  else if (k === "c" || k === "C") { const m = S.shown[S.activeIdx]; if (m && S.cur && S.cur.video) clipFromMarker(m); else toast("No event reached yet - press I / O to set the clip range yourself."); }
  else if (k === "m" || k === "M") toggleMute();
  else if (k === "ArrowRight") { e.preventDefault(); video.currentTime += 5; }
  else if (k === "ArrowLeft") { e.preventDefault(); video.currentTime -= 5; }
  else if (k === "n" || k === "N") jump(1);
  else if (k === "p" || k === "P") jump(-1);
  else if (k === ",") stepFrame(-1);
  else if (k === ".") stepFrame(1);
  else if (k === "<" || k === ">") speedKey(k === ">" ? 1 : -1, e.repeat);
  else if (k === "i" || k === "I") markClip("a");
  else if (k === "o" || k === "O") markClip("b");
});

// the shortcuts list (a button by the player controls, or the ? key)
function showKeys() { $("#dlgKeys").classList.toggle("clip", dlgClip.open); openPopup($("#dlgKeys")); }        // (what they do in the clip window, there)
$("#btnKeys").onclick = e => { e.currentTarget.blur(); showKeys(); };
$("#keysClose").onclick = () => $("#dlgKeys").close();

/* ============================================================ clips: range + export */
function minGap() { return Math.max(0.1, 2 / fps()); }
function setClip(a, b) {
  const [d0, d1] = domain();
  a = Math.max(snapG(clamp(a, d0, d1)), firstFrameG()); b = snapG(clamp(b, d0, d1));
  if (b - a < minGap()) { b = Math.min(d1, a + minGap()); if (b - a < minGap()) a = Math.max(d0, b - minGap()); }
  S.clip = {a, b}; S.lastJob = null; renderBand(); renderOverview(); renderClipPanel();
}
function setClipEdge(which, g) {
  if (!S.clip) return;
  const [d0, d1] = domain(), gap = minGap();
  if (which === "a") S.clip.a = clamp(Math.max(g, firstFrameG()), d0, S.clip.b - gap); else S.clip.b = clamp(g, S.clip.a + gap, d1);
  renderBand(); renderOverview(); renderClipPanel(true);
}
function markClip(which) {
  if (!S.cur || !S.cur.video) return;
  const g = snapG(v2g(video.currentTime)), [d0, d1] = domain();
  if (!S.clip) { which === "a" ? setClip(g, Math.min(d1, g + 10)) : setClip(Math.max(d0, g - 10), g); }
  else if (which === "a") { S.clip.a = Math.min(g, S.clip.b - minGap()); setClip(S.clip.a, S.clip.b); }
  else { S.clip.b = Math.max(g, S.clip.a + minGap()); setClip(S.clip.a, S.clip.b); }
  clipNote();
}
function clipFromMarker(m) {
  ensureVisible(m.t);
  setClip(m.t - S.cfg.clipBefore, (m.tEnd ?? m.t) + S.cfg.clipAfter);
  clipNote();
}

function renderClipPanel(keepInputs = false) {
  const p = $("#clipPanel"); p.hidden = !S.clip || !S.cur || !S.cur.video;
  if (p.hidden) return;
  if (!keepInputs || document.activeElement !== $("#cpA")) $("#cpA").value = fmtClock(S.clip.a, 3);
  if (!keepInputs || document.activeElement !== $("#cpB")) $("#cpB").value = fmtClock(S.clip.b, 3);
  $("#cpLen").textContent = `${(S.clip.b - S.clip.a).toFixed(2)} s`;
  const busy = S.lastJob && (S.lastJob.state === "queued" || S.lastJob.state === "running");
  $("#cpCreate").disabled = !S.cfg.ffmpeg || !!busy;
  if (!S.cfg.ffmpeg) { $("#cpStatus").hidden = false; $("#cpMsg").textContent = "ffmpeg is missing - restart Voidrec (it installs it)."; }
}
for (const [id, which] of [["#cpA", "a"], ["#cpB", "b"]]) {
  $(id).addEventListener("change", e => {
    const v = parseClock(e.target.value);
    if (isNaN(v) || !S.clip) { renderClipPanel(); return; }
    const g = snapG(v);
    if (which === "a") setClip(g, Math.max(S.clip.b, g + minGap())); else setClip(Math.min(S.clip.a, g - minGap()), g);
  });
}
$("#cpQuality").addEventListener("change", e => {
  $("#cpCustomWrap").hidden = e.target.value !== "custom"; prefs.quality = e.target.value; savePrefs();
});
$("#cpCustom").addEventListener("change", e => { prefs.custom = parseFloat(e.target.value) || 15; savePrefs(); });
function closeClip() { S.clip = null; S.lastJob = null; $("#cpStatus").hidden = true; renderBand(); renderOverview(); renderClipPanel(); }
$("#cpClose").onclick = closeClip;
$("#cpPreview").onclick = () => {
  if (!S.clip) return;
  seekToG(S.clip.a, S.clip.a); previewEnd = S.clip.b + offset();
};
$("#cpCreate").onclick = createClip;
// Enter in the Name field is a click on Create clip, whenever that can be clicked: one press, also a long one, makes one clip,
// and the keys then belong to the player again, as after a click. (In the other fields Enter only takes what was typed: "change")
$("#cpName").addEventListener("keydown", e => {
  const create = $("#cpCreate");
  if (e.key !== "Enter" || e.repeat || e.isComposing || create.disabled) return;   // (composing: it ends a Korean, Japanese... word)
  create.click();
  if (create.disabled) e.target.blur();   // the clip is being made
});

async function createClip() {
  if (!S.clip || !S.cur || !S.cur.video) return;
  const mine = S.clip, f = fps(), off = offset(), toV = g => Math.round((g + off) * f) / f;
  const typed = $("#cpName").value;
  const sel = $("#cpQuality").value;
  const quality = sel === "custom" ? "size:" + (parseFloat($("#cpCustom").value) || 10) : sel;
  S.lastJob = {state: "queued"}; renderClipPanel(true); hideNameTip();
  // (not at once: for a name that is refused, the panel would jump. Only a drive that has to wake up takes longer than this)
  const starting = () => { $("#cpStatus").hidden = false; $("#cpFill").style.width = "0%"; $("#cpMsg").textContent = "Starting..."; }, slow = setTimeout(starting, 300);
  try {
    const {jobId} = await api("/api/clips", {method: "POST", body: {gameId: S.cur.id, start: toV(mine.a), end: toV(mine.b), name: $("#cpName").value, quality}});
    clearTimeout(slow); starting();
    for (;;) {
      await sleep(400);
      const j = await api(`/api/jobs/${jobId}`); S.lastJob = j;
      $("#cpFill").style.width = Math.round((j.progress || 0) * 100) + "%";
      $("#cpMsg").textContent = j.state === "queued" ? "Waiting for another clip to finish..." : `Encoding ${Math.round((j.progress || 0) * 100)}%`;
      if (j.state === "done") {
        const c = j.clip;
        if ($("#cpName").value === typed) $("#cpName").value = "";   // (else it is the next clip's name, typed meanwhile)
        if (S.clip === mine) closeClip();     // done: the panel goes away; make another clip any time
        else { S.lastJob = null; $("#cpMsg").textContent = "Clip saved"; }      // (the panel is the next clip's already: it must not jump)
        loadClips();
        toast(`Clip saved: "${c.name}" (${fmtBytes(c.bytes).replace(" ", "\u00a0")})` + (c.overTarget ? " - could not get under the size target; try a shorter clip or a bigger size" : ""), false, [
          {label: "Show in folder", fn: () => api(`/api/clips/${enc(c.id)}/reveal`, {method: "POST"}).catch(e => toast(e.message, true))},
          {label: "Copy file", fn: () => copyClip(c.id)},
        ]);
        break;
      }
      if (j.state === "error") { $("#cpMsg").textContent = "Failed: " + j.error; toast(j.error, true); S.lastJob = null; break; }
    }
  } catch (e) {
    clearTimeout(slow); S.lastJob = null; $("#cpStatus").hidden = e.field === "name";
    if (e.field === "name") nameRefused($("#cpName"), e.message);
    else { $("#cpMsg").textContent = "Failed: " + e.message; toast(e.message, true); }
  }
  renderClipPanel(true);
}
async function copyClip(id, btn) {
  if (!id) return;
  try { await api(`/api/clips/${enc(id)}/copy`, {method: "POST"}); }
  catch (e) { return clipFailed(e, id); }
  if (!btn) return toast("Copied - paste it into Discord with Ctrl+V");   // from the "Clip saved" message
  btn.classList.remove("back"); btn.classList.add("alt");   // the button itself says it worked, where you are looking
  clearTimeout(btn.copiedTimer);
  btn.copiedTimer = setTimeout(() => {
    btn.classList.replace("alt", "back");   // "back": fading into what it was (style.css; the time there is the same)
    btn.copiedTimer = setTimeout(() => btn.classList.remove("back"), 500);
  }, 1600);
}

/* ============================================================ typing a clip's name
   It is the name of the clip's file, so it can be whatever Windows allows in one. What Windows does not allow is not taken, as
   when a file is renamed in Explorer, and a small message at the field says so: it lies over the page (nothing moves for it) and
   goes away by itself, or with the next key that is taken. */
const NOT_IN_NAMES = /[\\/:*?"<>|\x00-\x1f]/g;       // (NOT_ALLOWED in clips.py, which has the last word)
const nameTip = $("#nameTip"), nameTipMoves = new ResizeObserver(() => placeNameTip());
let nameTipAt = null, nameTipTimer = null;
function placeNameTip() {        // under the field, or above it where the window ends
  if (!nameTipAt) return;
  const f = nameTipAt.getBoundingClientRect(), t = nameTip.getBoundingClientRect();
  if (!f.width) return hideNameTip();                 // (the panel or the dialog was closed)
  nameTip.style.left = clamp(f.left, 8, Math.max(8, rootEl.clientWidth - t.width - 8)) + "px";
  nameTip.style.top = (f.bottom + 4 + t.height <= rootEl.clientHeight - 4 ? f.bottom + 4 : f.top - 4 - t.height) + "px";
}
function hideNameTip() {
  clearTimeout(nameTipTimer); nameTipMoves.disconnect(); nameTipAt = null;
  if (nameTip.matches(":popover-open")) nameTip.hidePopover();
}
function showNameTip(box, message, stay = false) {
  hideNameTip();
  (box.closest("dialog") || document.body).append(nameTip);        // (what is outside an open dialog is not read out loud)
  nameTip.innerHTML = message; nameTip.showPopover();
  nameTipAt = box; placeNameTip(); nameTipMoves.observe(box);
  if (!stay) nameTipTimer = setTimeout(hideNameTip, 5000);
}
// Voidrec does not take the whole name: back to the field, with the reason at it until something is typed
function nameRefused(box, why) {
  if (!box.offsetWidth) return toast(why, true);      // (the panel or the dialog was closed meanwhile)
  box.focus(); showNameTip(box, esc(why), true);
}
function sayNotTaken(box, chars, pasted) {
  const all = [...new Set(chars)], seen = all.filter(c => c >= " ").map(c => `<b>${esc(c)}</b>`).join(" ");
  const what = [seen, all.some(c => c < " ") && "invisible characters"].filter(Boolean).join(" or ");
  showNameTip(box, `Windows doesn't allow ${what} in a file name` + (pasted ? `, so ${all.length > 1 ? "they were" : "it was"} left out.` : "."));
}
for (const box of [$("#cpName"), $("#dcName")]) {
  // typed or pasted: stopped before it is in the field, so the cursor, what is selected and Ctrl+Z stay as they are
  box.addEventListener("beforeinput", e => {
    if (e.data == null || !e.cancelable) return;
    const text = e.data.replace(/[\t\r\n]+/g, " "), bad = text.match(NOT_IN_NAMES);      // (the browser does that with new lines itself)
    if (text === e.data && !bad) return;
    e.preventDefault();
    const rest = text.replace(NOT_IN_NAMES, "");
    if (rest) document.execCommand("insertText", false, rest);
    if (bad) sayNotTaken(box, bad, text.length > 1);
  });
  // an input method (Korean, Japanese...) cannot be stopped while it puts its text together: looked at when that is done
  const check = () => {
    const bad = box.value.match(NOT_IN_NAMES);
    if (!bad) return hideNameTip();
    for (let i; (i = box.value.search(NOT_IN_NAMES)) >= 0;) box.setRangeText("", i, i + 1, "preserve");
    sayNotTaken(box, bad, true);
  };
  box.addEventListener("input", e => { if (!e.isComposing) check(); });
  box.addEventListener("compositionend", check);
  box.addEventListener("blur", hideNameTip);
}
window.addEventListener("resize", placeNameTip);

/* ============================================================ sidebar: tabs, clips */
function showTab(name) {
  document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === name));
  for (const t of ["games", "clips"]) $("#p-" + t).hidden = t !== name;
  showFound(); if (name === "clips") loadClips();
}
$("#tabs").onclick = e => { const b = e.target.closest("button[data-tab]"); if (b) showTab(b.dataset.tab); };
// In a window with no room for this column (fitSide), the header's first button shows it over the main area, until a game is
// chosen, or a click beside it or Esc
const sideShown = () => document.body.classList.contains("showside");
function showSide(on) {
  document.body.classList.toggle("showside", on);
  if (html.classList.contains("kbd")) $(on ? "#tabs .on" : "#btnSide").focus();       // (for whoever moves around with Tab)
}
$("#btnSide").onclick = () => showSide(true);
$("#shade").onclick = () => showSide(false);

$("#glist").onclick = async e => {
  const it = e.target.closest(".item[data-id]"); if (!it) return;
  const act = e.target.closest("[data-act]");
  if (act) { e.stopPropagation(); return deleteGame(it.dataset.id); }
  if (sideShown()) showSide(false);
  openGame(it.dataset.id);
};
$("#btnDelete").onclick = () => S.cur && deleteGame(S.cur.id);
$("#btnFolder").onclick = () => S.cur && api(`/api/games/${enc(S.cur.id)}/reveal`, {method: "POST"}).catch(e => toast(e.message, true));

$("#chips").onclick = e => {
  const b = e.target.closest("[data-t]"); if (!b) return;
  const t = b.dataset.t, i = prefs.off.indexOf(t); i >= 0 ? prefs.off.splice(i, 1) : prefs.off.push(t);
  savePrefs(); applyFilters();
};
$("#tgOthers").onclick = () => { prefs.showOthers = !prefs.showOthers; savePrefs(); applyFilters(); };
$("#mlist2").onclick = e => {
  const r = e.target.closest(".mrow"); if (!r) return;
  const m = S.shown[+r.dataset.i];
  if (e.target.closest("[data-cut]")) clipFromMarker(m); else seekToMarker(m);
};

// ---- clips tab
let clipsCache = [];
async function loadClips() {
  try { clipsCache = await api("/api/clips"); }
  catch (e) {
    if (e.folder) { clipsCache = []; $("#clist").innerHTML = `<div class="item sub">${esc(e.message)}</div>`; clipsChanged(); refitSide(); showFound(); syncClip(); }
    return;
  }
  $("#clist").innerHTML = clipsCache.map((c, i) => `<div class="item clipitem" data-i="${i}" draggable="true">
    ${c.hasThumb ? `<img alt="" draggable="false" src="/api/clips/${enc(c.id)}/thumb">` : '<div class="noimg"></div>'}
    <div><div class="champ" title="${esc(c.name)}">${esc(c.name)}</div>
    <div class="sub">${fmtClock(Math.floor(c.duration))} &middot; ${fmtBytes(c.bytes)}${c.champion ? " &middot; " + esc(c.champion) : ""}</div>
    <div class="sub">${esc((c.createdAt || "").replace("T", " ").slice(0, 16))}</div></div>
    <span class="acts">${iconBtn("copy", "copy check", "Copy file")}${iconBtn("del", "bin", "Delete", " danger")}</span></div>`).join("")
    || '<div class="item sub">No clips yet. Pick an event and press "Clip", or press I / O while watching.</div>';
  clipsChanged(); refitSide(); showFound(); followClip();
}
// Something could not be done with a clip. If it is gone (deleted or moved in Explorer), or its folder is, the list and the window say so, too
function clipFailed(e, id) {
  const gone = e.status === 404, name = clipsCache.find(c => c.id === id)?.name;
  if ((gone || e.folder) && dlgClip.open && dc.id === id) dlgClip.close();
  toast(gone && name ? `"${name}" is not in the clips folder any more.` : e.message, true);
  if (gone || e.folder) loadClips();
}
async function deleteClip(id) {
  const clip = clipsCache.find(c => c.id === id);
  if (!await ask("Delete clip?", `${clip ? `"${clip.name}"` : "This clip"} will be ${binned("clips")}.`)) return;
  const goOn = dlgClip.open && dc.id === id ? await letClipGo() : null;
  let r; try { r = await api(`/api/clips/${enc(id)}`, {method: "DELETE"}); }
  catch (e) { goOn?.(); return clipFailed(e, id); }
  if (!r.deleted) return goOn?.();        // (Windows asked once more, and the answer was No)
  if (dlgClip.open) dlgClip.close();
  toast(r.bin ? "Clip moved to the Recycle Bin" : "Clip deleted"); loadClips();
}
$("#clist").onclick = e => {
  const it = e.target.closest(".item[data-i]"); if (!it) return;
  const act = e.target.closest("[data-act]");
  if (act) { const id = clipsCache[+it.dataset.i].id; return act.dataset.act === "del" ? deleteClip(id) : copyClip(id, act); }
  openClip(clipsCache[+it.dataset.i]);
};
// drag a clip into a chat, a folder, anywhere that takes a file. A page can only drag a download (which only folders
// take), so it stops its own drag and Voidrec carries on with the file itself, while the button is still held.
$("#clist").addEventListener("dragstart", e => {
  const it = e.target.closest(".item[data-i]"), c = it && clipsCache[+it.dataset.i];
  e.preventDefault();
  if (c) api(`/api/clips/${enc(c.id)}/drag`, {method: "POST"}).catch(err => clipFailed(err, c.id));
});

/* ============================================================ the clip window
   A clip, as big as the window allows (style.css), with a player like the game's: its events on a strip, the same buttons, the same keys.
   What it needs to know is asked for first (/api/clips/<id>): everything is in its final place when the window opens, and nothing moves
   when the browser has loaded the video. The next and the previous one are those of the Clips list as it is shown, a search included. */
const dlgClip = $("#dlgClip"), clipStripEl = $("#dcStrip");
let dc = null;                       // the clip in the window: its record, len (seconds), marks (its events, in the clip's own seconds)
let askedClipId = null;              // the one that was asked for last: it may still be on its way
let clipDrag = null, clipTo = null;  // where the strip is being dragged to / where the video has yet to go (seconds)
let clipRest = 0;                    // where it is while the file is let go of (letClipGo)
let clipFrame = 0, clipNew = false;

// show a clip (a record from clipsCache) in its window, and play it; from anywhere, whichever tab is open
async function openClip(c) {
  askedClipId = c.id;
  let r; try { r = await api(`/api/clips/${enc(c.id)}`); }
  catch (e) { if (askedClipId === c.id) { askedClipId = dlgClip.open ? dc.id : null; clipFailed(e, c.id); } return; }
  if (askedClipId !== c.id) return;                       // (another one was clicked meanwhile, or the window was closed)
  const off = r.game ? r.game.offset - r.videoStart : 0;
  dc = {...r, len: r.duration || 1, fps: r.fps || 60, marks: (r.game ? r.game.markers : []).filter(isVisible).map(m => ({...m, t: Math.max(0, m.t + off), tEnd: (m.tEnd ?? m.t) + off}))};
  const q = String(r.quality || ""), named = q.startsWith("size:") ? `Fit under ${q.slice(5)} MB` : {best: "Best", balanced: "Balanced"}[q] || q;
  endRename(); clipName(r.name);
  const about = $("#dcMeta"); about.textContent = about.title = [r.champion, (r.createdAt || "").replace("T", " ").slice(0, 16), fmtClock(Math.floor(r.duration)), fmtBytes(r.bytes), named].filter(Boolean).join(" · ");
  setClipShape(r.width || 16, r.height || 9); clipDrag = clipTo = null; hideStripTip(clipStrip); drawClipMarks();
  $("#dcNoVideo").hidden = true; clipVideo.style.display = ""; clipVideo.removeAttribute("poster");
  clipVideo.src = `/api/clips/${enc(r.id)}/video`;
  if (!dlgClip.open) {
    video.pause(); previewEnd = null;                     // the game video does not play on behind the clip
    fsPressed = null; clipNew = true; openPopup(dlgClip); hostToast();
  } else if (inFull(CLIP)) toast(`Now open: ${r.name}`);
  clipVideo.play().catch(() => {}); syncClip(); placeClip();
}
const clipName = name => { dc.name = name; $("#dcTitle").textContent = $("#dcTitle").title = name; };
function drawClipMarks() {
  const el = $(".strip-events", clipStripEl); el.innerHTML = ovEvents(dc.marks, clipStrip.span());
  for (const e of el.children) e.style.left = `min(${e.style.left}, 100% - 4px)`;       // (one at the very end stays within the strip)
}
function setClipShape(width, height) { if (width > 0 && height > 0) dlgClip.style.setProperty("--shape", width / height); }
// the clip before (-1) or after (1) this one in the list. (One that the search does not find was opened from elsewhere: then in the whole list)
function clipBeside(dir) {
  const at = list => list.findIndex(c => c.id === askedClipId), hits = found(clipsCache), list = at(hits) < 0 ? clipsCache : hits;
  return at(list) < 0 ? null : list[at(list) + dir] || null;
}
function otherClip(dir) { const c = clipBeside(dir); if (c) openClip(c); }
// what can be done with it: greyed out is what there is nothing for
function syncClip() {
  if (!dlgClip.open || !dc) return;
  for (const e of dlgClip.querySelectorAll("#dcPlay, #dcMute, #dcVol, #dcSpeed :is(button, input)")) e.disabled = !!clipVideo.error;
  $("#dcFull").disabled = !!clipVideo.error && !inFull(CLIP);
  $("#dcPrev").disabled = !clipBeside(-1); $("#dcNext").disabled = !clipBeside(1);
  $("#dcGame").disabled = !dc.game;
  $("#dcGame").title = dc.game ? "Watch it in its game, from where the clip starts" : $("#away").hidden ? "The game it was made from is not there any more" : "Your games cannot be opened right now";
  if (document.activeElement?.disabled) dlgClip.focus();   // (a greyed-out button would keep the keys to itself)
}
// The list was read again: the clip may have a new name (given to its file in Explorer), or be gone
function followClip() {
  if (!dlgClip.open || !dc) return;
  const now = clipsCache.find(c => c.id === dc.id);
  if (!now) { const {name} = dc; dlgClip.close(); return toast(`"${name}" is not in the clips folder any more.`, true); }
  if ($("#dcForm").hidden) clipName(now.name);
  syncClip();
}
addEventListener("focus", () => { if (dlgClip.open) loadClips(); });          // (back from Explorer, say)

// ---- the player: the playhead and the time follow the video at every frame while something moves
const clipNow = () => clipDrag ?? clipTo ?? (clipVideo.getAttribute("src") ? clipVideo.currentTime : clipRest);
function placeClip() {
  if (!dc || CLIP.box.classList.contains("quiet")) return;       // (hidden, nothing in the bar is touched)
  const tenths = s => fmtClock(Math.floor(s * 10 + 1e-6) / 10, 1), t = clamp(clipNow(), 0, dc.len), total = tenths(dc.len), text = `${tenths(t)} / ${total}`, time = $("#dcTime");
  $(".strip-play", clipStripEl).style.left = ovPct(t, clipStrip.span()) + "%";
  if (text !== time.textContent) { time.textContent = text; time.style.minWidth = `${2 * total.length + 3}ch`; }
}
const wakeClip = () => { clipFrame = clipFrame || requestAnimationFrame(clipTick); };
function clipTick() {
  clipFrame = 0; if (!dlgClip.open) return;
  if (clipTo != null && !clipVideo.seeking) { clipVideo.currentTime = clipTo; clipTo = null; }
  placeClip();
  if (!clipVideo.paused || clipVideo.seeking || clipTo != null) wakeClip();
}
const playClip = () => { clipVideo.paused ? clipVideo.play().catch(() => {}) : clipVideo.pause(); };       // (at its end: from the start again)
for (const type of ["play", "pause", "seeking", "seeked", "loadedmetadata"]) clipVideo.addEventListener(type, wakeClip);
for (const type of ["play", "pause"]) clipVideo.addEventListener(type, () => $("#dcPlay").classList.toggle("alt", !clipVideo.paused));      // (alt = "Pause")
clipVideo.addEventListener("click", () => { if (!clipVideo.error) playClip(); });
clipVideo.addEventListener("loadedmetadata", () => {             // (what the record says is right, unless the file was changed with another program)
  if (Math.abs(clipVideo.duration - dc.len) > 0.1) { dc.len = clipVideo.duration; drawClipMarks(); }
  setClipShape(clipVideo.videoWidth, clipVideo.videoHeight);
});
clipVideo.addEventListener("error", async () => {
  if (!clipVideo.getAttribute("src")) return;
  const {id} = dc, err = clipVideo.error || {};
  try { await api(`/api/clips/${enc(id)}`); } catch (e) { if (dlgClip.open && dc.id === id) clipFailed(e, id); return; }        // (it is gone, or its drive is)
  if (!dlgClip.open || dc.id !== id || !clipVideo.error) return;
  report(`clip did not play: ${id} (error ${err.code}: ${err.message})`);
  $("#dcNoVideo").textContent = "This clip could not be played. Its file may be damaged."; $("#dcNoVideo").hidden = false; clipVideo.style.display = "none";
  syncClip();
});
$("#dcPlay").onclick = playClip; $("#dcMute").onclick = toggleMute; speedControl($("#dcSpeed"), clipVideo);
$("#dcPrev").onclick = () => otherClip(-1); $("#dcNext").onclick = () => otherClip(1);

// ---- its strip: a click goes to that moment, also on an event (a clip is too short to start before it), and dragging moves through it
const clipStrip = {in: $(".strip-in", clipStripEl), marks: () => dc.marks, span: () => [0, dc.len], snap: t => clamp(Math.round(t * dc.fps) / dc.fps, 0, dc.len), dragged: () => clipDrag != null,
  html: (m, t) => tipHtml(m, t, clipDrag != null, "click to jump here")};
function dragClip(e) {
  clipDrag = ovToG(e.clientX, clipStrip.in, clipStrip.span());
  clipTo = clipDrag < dc.len ? (Math.floor(clipDrag * dc.fps) + 0.5) / dc.fps : clipVideo.duration || dc.len;       // (the middle of a picture; its right end is the end)
  wakeClip();
}
clipStripEl.addEventListener("pointerdown", e => { if (e.button !== 0 || clipVideo.error) return; clipStripEl.setPointerCapture(e.pointerId); dragClip(e); stripHover(e, clipStrip); });
clipStripEl.addEventListener("pointermove", e => { if (clipDrag != null) dragClip(e); stripHover(e, clipStrip); });
for (const type of ["pointerup", "pointercancel"]) clipStripEl.addEventListener(type, () => { clipDrag = null; });
clipStripEl.addEventListener("pointerleave", () => { if (clipDrag == null) hideStripTip(clipStrip); });

// ---- the keys, as for a game
function clipKey(e) {
  const k = k0(e);
  if (k === "escape" && inFull(CLIP)) { e.preventDefault(); return toggleFullscreen(CLIP); }       // (Edge does this by itself, and keeps the key. Else it closes the window)
  if (e.target.tagName === "BUTTON" && (k === " " || k === "enter")) return;                       // let a focused button act
  if (e.repeat && /^[np]$/.test(k)) return;
  if (k === "n") otherClip(1);
  else if (k === "p") otherClip(-1);
  else if (clipVideo.error) return;
  else if (k === " ") { e.preventDefault(); playClip(); }
  else if (k === "f") toggleFullscreen(CLIP);
  else if (k === "m") toggleMute();
  else if (k === "arrowright") { e.preventDefault(); clipVideo.currentTime += 5; }
  else if (k === "arrowleft") { e.preventDefault(); clipVideo.currentTime -= 5; }
  else if (k === ",") stepFrame(-1, clipVideo, dc.fps);
  else if (k === ".") stepFrame(1, clipVideo, dc.fps);
  else if (k === "<" || k === ">") speedKey(k === ">" ? 1 : -1, e.repeat);
}

// ---- renaming: the title turns into a text field
function endRename() {
  const typing = $("#dcForm").contains(document.activeElement);
  $("#dcForm").hidden = true; $("#dcTitle").hidden = false; $("#dcRename").hidden = false; hideNameTip();
  if (typing) (html.classList.contains("kbd") ? $("#dcRename") : dlgClip).focus();   // (it would be lost with the field)
}
$("#dcRename").onclick = () => {
  $("#dcTitle").hidden = true; $("#dcRename").hidden = true; $("#dcForm").hidden = false;
  const box = $("#dcName"); box.value = $("#dcTitle").textContent; box.focus(); box.select();
};
$("#dcCancel").onclick = endRename;
$("#dcName").onkeydown = e => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); endRename(); } };   // (not: close the window)
// Windows cannot rename or delete a file that is being played: let go of it (what is seen stays: the picture, the playhead). What this
// gives back goes on where it was
async function letClipGo() {
  const v = clipVideo, was = dc, at = clipNow(), playing = !v.paused;
  if (v.readyState > 1) { const c = document.createElement("canvas"), k = Math.min(1, v.clientWidth * devicePixelRatio / v.videoWidth); c.width = v.videoWidth * k; c.height = v.videoHeight * k; c.getContext("2d").drawImage(v, 0, 0, c.width, c.height); v.poster = c.toDataURL("image/jpeg", 0.92); }
  clipRest = at; v.pause(); v.removeAttribute("src"); v.load();
  await sleep(250);
  return () => {
    if (!dlgClip.open || dc !== was || v.getAttribute("src")) return;
    v.src = `/api/clips/${enc(was.id)}/video`; v.currentTime = at; if (playing) v.play().catch(() => {});
    v.addEventListener("canplay", () => v.removeAttribute("poster"), {once: true});
  };
}
$("#dcForm").onsubmit = async e => {
  e.preventDefault();
  const was = dc, name = $("#dcName").value.trim(), here = () => dlgClip.open && dc === was;
  if (!name || name === dc.name) return endRename();
  hideNameTip();
  const goOn = await letClipGo();
  try {
    const c = await api(`/api/clips/${enc(was.id)}/rename`, {method: "POST", body: {name}});
    if (here()) { clipName(c.name); endRename(); }
    await loadClips();
  } catch (err) { here() && err.status !== 404 && !err.folder ? nameRefused($("#dcName"), err.message) : clipFailed(err, was.id); }
  goOn();
};

// ---- what else can be done with it
$("#dcFolder").onclick = () => { const {id} = dc; api(`/api/clips/${enc(id)}/reveal`, {method: "POST"}).catch(e => clipFailed(e, id)); };
$("#dcCopy").onclick = () => copyClip(dc.id, $("#dcCopy"));
$("#dcDelete").onclick = () => deleteClip(dc.id);
// "Show in game": its game, from where the clip starts, like a click on an event
$("#dcGame").onclick = async () => {
  const was = dc;
  try { await loadGames(); } catch { return; }                    // (it may have been cleaned up while the window was open)
  if (!dlgClip.open || dc !== was) return;
  if (!S.games.some(g => g.id === was.gameId)) { dc.game = null; syncClip(); return toast("The game it was made from is not there any more.", true); }
  if (await goToGame(was.gameId)) seekToG(v2g(was.videoStart));
};
$("#dcClose").onclick = () => dlgClip.close();
dlgClip.addEventListener("close", () => {
  askedClipId = null; clipVideo.pause(); clipVideo.removeAttribute("src"); clipVideo.removeAttribute("poster"); clipVideo.load();
  if (inFull(CLIP)) toggleFullscreen(CLIP);
  if (dlgClip.contains($("#toast"))) hostToast();
});
// The second click of a double click on a row, or on a clip's mark, lands in the window that the first one has opened: it does nothing there
for (const type of ["mousedown", "mouseup", "click", "dblclick"]) dlgClip.addEventListener(type, e => {
  if (e.detail < 2 && type === "mousedown") clipNew = false;
  if (clipNew && e.detail > 1) { e.preventDefault(); e.stopPropagation(); }
}, true);


/* ============================================================ settings */
const LIMIT_DEFAULT = {games: 50, gb: 100};
let stSnap = null, stUsage = null, stBoth = false, stDrives = null, stDrive0 = "";
const stMode = () => (document.querySelector('#stLimit input[name=limit]:checked') || {}).value || "none";

const stRadio = name => { const e = document.querySelector(`#dlgSettings input[name=${name}]:checked`); return e ? Number(e.value) : null; };
const msField = sel => Math.round(Number($(sel).value) || 0) / 1000;   // the fields show milliseconds, config stores seconds
const toMs = s => Math.round((Number(s) || 0) * 1000);
function stRead() {
  const mode = stMode();
  return {
    lib: $("#stLib").value.trim(), clips: $("#stClips").value.trim(),
    limit: mode === "games" ? {mode, n: Number($("#stMaxGames").value) || 0} : mode === "gb" ? {mode, gb: Number($("#stMaxGb").value) || 0} : {mode},
    nums: [$("#stMaxGames").value, $("#stMaxGb").value],      // both rules' numbers (each is remembered, also while off)
    before: msField("#stBefore"), after: msField("#stAfter"), lead: msField("#stLead"),   // seconds (the fields show ms)
    autostart: $("#stAutostart").checked,
    fps: stRadio("fps"), quality: stRadio("quality"),
  };
}
/* smoothness and picture quality: the choices, their names and sizes come from voidrec/quality.py. A number written in
   config.json by hand that is none of them gets a choice of its own, so that Settings shows what is really used. */
let stRec = null;
function recFill(r) {
  stRec = r;
  const fill = (box, name, list, now, only) => {      // only: nothing but `now` can be had
    box.querySelectorAll("label").forEach(e => e.remove());
    for (const c of list) {
      const l = document.createElement("label"); l.className = "chk";
      l.innerHTML = `<input type="radio" name="${name}" value="${c.value}"> <span></span>`;
      l.lastElementChild.textContent = c.name; l.firstElementChild.checked = c.value === now; l.firstElementChild.disabled = !!only && c.value !== now;
      box.append(l);
    }
  };
  fill($("#stFps"), "fps", r.smoothness, r.fps, r.byProcessor); fill($("#stQuality"), "quality", r.levels, r.quality);
}
// one short line: about how much an hour takes with what is chosen, and what else decides (the rest is in docs/guide.md)
function recSync(f) {
  const g = stRec.gb[f.fps][f.quality], limit = stRec.ownLimit;
  let text = `About ${g["1080p"]} GB per hour at 1080p, ${g["1440p"]} GB at 1440p. Applies from the next game.`;
  if (stRec.byProcessor) text += " No graphics card encoder: 30 fps at most.";
  if (limit) text += ["h264_amf", "h264_qsv"].includes(stRec.encoder) ? ` Bitrate set to ${limit} Mbps in config.json: picture quality has no effect.`
    : ` Bitrate limited to ${limit} Mbps in config.json.`;
  $("#stRecNote").textContent = text;
}
function stFill(s) {
  $("#stLib").value = s.library_dir; $("#stClips").value = s.clips_dir;
  stBoth = s.max_games > 0 && s.max_total_gb > 0;
  const mode = s.max_games > 0 ? "games" : s.max_total_gb > 0 ? "gb" : "none";
  document.querySelector(`#stLimit input[value=${mode}]`).checked = true;
  // each rule keeps its own number, also while another one is chosen (last_*: what was typed for it last)
  $("#stMaxGames").value = s.max_games || s.last_max_games || LIMIT_DEFAULT.games;
  $("#stMaxGb").value = s.max_total_gb || s.last_max_total_gb || LIMIT_DEFAULT.gb;
  $("#stAutostart").checked = s.start_with_windows;
  $("#stBefore").value = toMs(s.clip_before_seconds); $("#stAfter").value = toMs(s.clip_after_seconds); $("#stLead").value = toMs(s.seek_lead_seconds);
  recFill(s.recording);
  stUsage = s.usage; stDrive0 = ((s.drives && s.drives.games && s.drives.games.drive) || "").toLowerCase();
  $("#stUsage").hidden = s.usage.away;        // (how much the games use is not known while their folder cannot be opened)
  showDrives(s.drives); libNote(s.problem, null, true); stPlan = null;
  const v = s.version || {};       // which Voidrec this is (for bug reports), quietly in the corner
  checkSaid = "";
  $("#stCheck").dataset.can = s.canCheck ? "1" : "";
  $("#stVersion").dataset.version = v.version || ""; showVersion();
  $("#stVersion").title = v.version ? [v.commit && `commit ${v.commit}`, v.built && `built ${v.built}`, v.changed && "with changes not committed yet"].filter(Boolean).join(", ") : "";
  $("#stFfmpeg").textContent = s.ffmpeg ? "" : "ffmpeg was not found - clips cannot be made. Restart Voidrec (Quit in its tray menu, then start it again): it installs it.";
  if (moveRunning(s.move)) {    // a move is on its way: the fields show where to, and wait for it
    const m = s.move, follows = m.clipsDir.toLowerCase() === (m.library.replace(/[\\/]+$/, "") + "\\clips").toLowerCase();
    $("#stLib").value = m.library; $("#stClips").value = follows ? "" : m.clipsDir;
  }
  stSnap = stRead(); stSync(); showMove(moveRunning(s.move) ? s.move : null);
  if (moveRunning(s.move)) folderChanged();     // (the free space where they go)
}
// enable only the field that belongs to the chosen limit, redraw the "currently used" line, grey out Save when nothing changed
function stSync() {
  const f = stRead(), m = f.limit.mode;
  $("#stClips").placeholder = f.lib ? `${f.lib.replace(/[\\/]+$/, "")}\\clips` : "";    // where clips go while the field is empty
  $("#stMaxGames").disabled = m !== "games"; $("#stMaxGb").disabled = m !== "gb";
  const u = stUsage, used = fmtBytes(u.usedBytes), n = u.games, games = `${n} game${n === 1 ? "" : "s"}`;
  let frac = null, text;
  if (m === "games" && f.limit.n > 0) { frac = n / f.limit.n; text = `Using ${n} of ${f.limit.n} games (${used}).`; }
  else if (m === "gb" && f.limit.gb > 0) { frac = u.usedBytes / (f.limit.gb * 1e9); text = `Using ${used} of ${f.limit.gb} GB (${games}).`; }
  else text = `Using ${games}, ${used}. Nothing is deleted automatically.`;
  if (frac != null && frac > 1) text += " Over the limit: the oldest games are deleted after your next recording.";
  if (stBoth && JSON.stringify(f.limit) === JSON.stringify(stSnap && stSnap.limit)) text += " (config.json sets both limits and whichever is reached first applies; choosing one here replaces that.)";
  $("#stUsageText").textContent = text; setMeter($("#stUsageMeter"), frac);
  limitWarn(f); recSync(f);
  const dirty = !stSnap || JSON.stringify(f) !== JSON.stringify(stSnap);
  $("#stSave").disabled = !dirty;
  if (dirty) $("#stMsg").textContent = "";
}
$("#dlgSettings").addEventListener("input", e => {
  const f = e.target;   // five digits are plenty (and all the box shows): a sixth is not taken
  if (f.type === "number" && Number(f.value) > Number(f.max)) f.value = f.value.slice(0, 5);
  stSync();
});
$("#dlgSettings").addEventListener("change", stSync);

/* ------------------------------------------------ the folders: free space by each one, and moving what is in them
   Changing a folder moves Voidrec's games / clips there when you save (voidrec/move.py). While you type, the note under the
   fields says what would move and whether it fits; while it moves, how far it is (here and under the list on the left). */
// what the game being recorded may need: at least 3 GB, more if the last games were that big (storage.py, game_sizes)
const gameRoom = () => Math.max(3e9, (stUsage && stUsage.nextGameBytes) || 0);
// the same marks as the notification (watcher.py, check_space); games = this is the games' drive, not only the clips'
const full = (d, games) => d.free < (games ? gameRoom() : 3e9), near = (d, games) => d.free < 20e9 || full(d, games);
function driveNote(el, d, show = true, games = false) {
  if (!show || !d) { el.hidden = true; return; }
  const bar = el.querySelector(".meter"), gone = d.free == null;
  el.hidden = false; bar.hidden = gone;
  if (gone) { el.className = "drive full"; el.querySelector(".v").textContent = "not connected"; el.title = `${d.drive} is not there`; return; }
  el.className = "drive" + (full(d, games) ? " full" : near(d, games) ? " near" : "");
  el.querySelector(".v").textContent = `${fmtBytes(d.free)} free`;
  bar.firstElementChild.style.width = clamp((d.total ? 1 - d.free / d.total : 0) * 100, 0, 100) + "%";
  bar.classList.toggle("over", full(d, games)); bar.classList.toggle("near", near(d, games) && !full(d, games));
  const hour = games && stUsage && stUsage.bytesPerHour;
  el.title = `${fmtBytes(d.free)} free of ${fmtBytes(d.total)}${d.drive ? " on " + d.drive : ""}` +
    (full(d, games) ? `. The drive is almost full${games ? `: the next game may not fit (recording one can take ${Math.ceil(gameRoom() / 1e9)} GB)` : ""}.`
      : near(d, games) ? `. The drive is getting full${hour ? `: an hour of your games takes about ${fmtBytes(hour)}` : ""}.` : "");
}
function showDrives(dr) {
  if (!dr) return;
  stDrives = dr; if (stUsage) limitWarn(stRead());
  driveNote($("#stLibDrive"), dr.games, true, true);
  // the clips' drive only when it is another one than the games'
  driveNote($("#stClipsDrive"), dr.clips, !!dr.clips && (dr.clips.drive || "").toLowerCase() !== (dr.games && dr.games.drive || "").toLowerCase());
}
// under the games folder: that it cannot be used (problem), or what happens to the games in one that cannot (stay: where those are)
function libNote(problem, stay, inUse) {
  const el = $("#stLibNote"), so = inUse ? ", so games are not recorded" : "";
  el.hidden = !problem && !stay; el.classList.toggle("bad", !!problem);
  el.textContent = problem === "drive" ? `This folder cannot be opened${so}. Connect its drive, or choose another folder.`
    : problem ? `Windows does not let Voidrec write to this folder${so}. Choose another one.`
    : stay ? `New games go here. The ones ${stay} stay there; choose that folder again to see them.` : "";
}
// a size limit bigger than the drive can hold: the drive would fill up before any old game is deleted. Only a warning
// (other files on the drive come and go); the room is what the games use now plus what is free (if the games folder
// moves to another drive: what is free there), less what the game being recorded may need - clean-up runs after a game.
function limitWarn(f) {
  const el = $("#stLimitWarn"), d = stDrives && stDrives.games;
  if (f.limit.mode !== "gb" || !(f.limit.gb > 0) || !d || d.free == null) { el.hidden = true; return; }
  const here = (d.drive || "").toLowerCase() === stDrive0;
  const room = Math.max(0, d.free + (here ? stUsage.usedBytes : 0) - gameRoom());
  if (f.limit.gb * 1e9 <= room) { el.hidden = true; return; }
  const gb = Math.floor(room / 1e9), where = d.drive || "this drive";
  el.textContent = `${where} only has room for about ${gb} GB of games (${here ? "what they use now plus the free space" : "its free space"}, ` +
    `minus ${Math.ceil(gameRoom() / 1e9)} GB for the game being recorded). It would fill up before old games are deleted: choose ${Math.max(1, gb)} GB or less.`;
  el.hidden = false;
}
const moveRunning = m => !!m && (m.state === "waiting" || m.state === "moving");
const nWhat = (g, c) => [g ? `${g} game${g === 1 ? "" : "s"}` : "", c ? `${c} clip${c === 1 ? "" : "s"}` : ""].filter(Boolean).join(" and ");
let stPlan = null, folderAsk = 0, folderTimer = 0;
function folderChanged() {      // (a moment after the last key, so that typing a path does not ask at every letter)
  clearTimeout(folderTimer);
  folderTimer = setTimeout(async () => {
    const f = stRead(), mine = ++folderAsk;
    let r; try { r = await api("/api/folders", {method: "POST", body: {library_dir: f.lib, clips_dir: f.clips}}); } catch { return; }
    if (mine !== folderAsk || !$("#dlgSettings").open) return;
    showDrives(r.drives); stPlan = r.plan;
    libNote(r.problem, r.stay, stSnap && f.lib === stSnap.lib);
    if (!moveRunning(r.move)) showMove(null);
  }, 250);
}
for (const id of ["#stLib", "#stClips"]) $(id).addEventListener("input", folderChanged);
// what saving would move (or how far the move is)
function showMove(m) {
  const box = $("#stMove"), text = $("#stMoveText"), bar = $("#stMoveMeter");
  const running = moveRunning(m), busyNow = running;
  for (const id of ["#stLib", "#stClips", "#stLibPick", "#stClipsPick"]) $(id).disabled = busyNow;
  box.classList.remove("bad"); bar.hidden = true;
  if (running) {
    const what = nWhat(m.games, m.clips);
    if (m.state === "waiting") text.textContent = `Waiting for the game to end (or the clip to be made), then Voidrec moves your ${what} to the new folder.`;
    else {
      text.textContent = `Moving ${what} to the new folder... ${fmtBytes(m.done)} of ${fmtBytes(m.bytes)}`;
      bar.hidden = false; bar.firstElementChild.style.width = clamp(m.bytes ? m.done / m.bytes * 100 : 0, 0, 100) + "%";
    }
    box.hidden = false; return;
  }
  if (m && m.state === "error") { text.textContent = "Could not move the videos: " + m.error; box.classList.add("bad"); box.hidden = false; return; }
  const p = stPlan;
  if (!p || p.error || !(p.games || p.clips)) { box.hidden = true; return; }
  box.hidden = false;
  if (p.short) {
    box.classList.add("bad");
    text.textContent = `Not enough room there for your ${nWhat(p.games, p.clips)}: they need ${fmtBytes(p.short.need)} (with room for the next game), and ${fmtBytes(p.short.free)} is free.`;
    return;
  }
  text.textContent = `Saving moves your ${nWhat(p.games, p.clips)} (${fmtBytes(p.bytes)}) to the new folder.` +
    (p.copyBytes ? " It is another drive, so this can take a few minutes; it waits while a game is being recorded." : "");
}
// the move runs on in the background: follow it until it is done (also with Settings closed)
let movePoll = 0, moveBusy = false;
function followMove() {
  if (movePoll) return;
  const step = async () => {
    let m; try { m = await api("/api/move"); } catch { movePoll = setTimeout(step, 2000); return; }
    const line = $("#moveStatus");
    if (moveRunning(m)) {
      if (m.state === "moving" && !moveBusy) {        // let go of the videos: Windows cannot move a file that is open
        moveBusy = true;
        if (dlgClip.open) dlgClip.close();
        if (S.cur) openGame(S.cur.id);
      }
      line.hidden = false;
      line.textContent = m.state === "waiting" ? "Moving the videos after this game..." : `Moving the videos... ${Math.round(m.bytes ? m.done / m.bytes * 100 : 0)}%`;
      if ($("#dlgSettings").open) showMove(m);
      movePoll = setTimeout(step, 500); return;
    }
    movePoll = 0; line.hidden = true; moveBusy = false;
    if (m.state === "done") toast(`Moved ${nWhat(m.games, m.clips)} to the new folder.` + (m.leftover ? ` ${m.leftover} could not be deleted from the old folder (in use): you can delete them there yourself.` : ""), !!m.leftover);
    else if (m.state === "error") toast("Could not move the videos: " + m.error, true);
    await afterMove(m);
  };
  movePoll = setTimeout(step, 300);
}
async function afterMove(m) {
  const id = S.cur && S.cur.id;
  if ($("#dlgSettings").open) { try { stFill(await api("/api/settings")); } catch {} if (m.state === "error") showMove(m); }
  try { S.cfg = Object.assign(S.cfg, await api("/api/config")); await refreshLists(); } catch {}
  loadClips();
  if (S.games.some(g => g.id === id)) await openGame(id); else if (S.games.length) await openGame(S.games[0].id); else clearGame();
}

// "Browse...": Windows' own folder window (opened by Voidrec on this PC - a web page cannot get a folder's path itself)
async function pickFolder(what) {
  const field = $(what === "clips" ? "#stClips" : "#stLib"), buttons = [$("#stLibPick"), $("#stClipsPick")];
  buttons.forEach(b => b.disabled = true);
  try {
    const {path} = await api("/api/pick-folder", {method: "POST", body: {what, start: field.value.trim() || field.placeholder}});
    if (path) { field.value = path; stSync(); folderChanged(); }
  } catch (e) { $("#stMsg").textContent = e.message; }
  buttons.forEach(b => b.disabled = false);
}
$("#stLibPick").onclick = () => pickFolder("games");
$("#stClipsPick").onclick = () => pickFolder("clips");

async function openSettings() {
  let s; try { s = await api("/api/settings"); } catch (e) { return toast(e.message, true); }
  stFill(s);
  await loadInstall();
  $("#stInstallRow").hidden = !(inst && inst.installable);
  $("#stInstalled").hidden = !(inst && inst.installed);
  if (inst && inst.installed) $("#stInstalled").textContent = `Voidrec is installed in ${inst.dir}. To remove it, use Windows' Settings > Apps.`;
  $("#stMsg").textContent = ""; $("#stPlan").hidden = true;
  openPopup($("#dlgSettings")); showCleanupPlan();
  if (moveRunning(s.move)) followMove();
}
async function showCleanupPlan() {
  try {
    const p = await api("/api/cleanup/plan"), box = $("#stPlan");
    if (!p.games.length) { box.hidden = true; return; }
    box.hidden = false;
    box.innerHTML = `With the saved limit, <b>${p.games.length}</b> old game${p.games.length === 1 ? "" : "s"} (${fmtBytes(p.bytes)}) would be deleted. This happens automatically after your next recorded game. <button class="btn sm" id="stCleanNow">${label("Clean up now")}</button>`;
    $("#stCleanNow").onclick = async () => {
      if (!await ask("Delete old games?", `${p.games.length} old game(s), ${fmtBytes(p.bytes)}, will be deleted for good (not to the Recycle Bin: this is to free space). Your clips are not touched.`)) return;
      if (S.cur && p.games.some(g => g.id === S.cur.id)) { unloadVideo(); await sleep(300); }
      const r = await api("/api/cleanup", {method: "POST"});
      toast(`Deleted ${r.deleted} game(s), freed ${fmtBytes(r.freedBytes)}`);
      await refreshLists(); box.hidden = true;
      try { stUsage = (await api("/api/storage")); stSync(); } catch {}
      if (S.cur && !S.games.some(g => g.id === S.cur.id)) S.games.length ? openGame(S.games[0].id) : clearGame();
    };
  } catch {}
}
// how wide a license's text looks: where nearly all of its lines end, and the longest, in characters (style.css puts it in the middle).
// A line of more than 80, which the window has no room for, does not count: it goes on in the next line
function textWidth(text) {
  const ends = text.split("\n").map(l => l.trimEnd().length).filter(n => n && n <= 80).sort((a, b) => a - b);
  return `--most:${ends[Math.floor(ends.length * .95)] || 80};--longest:${ends.at(-1) || 80}`;
}
$("#stLicenses").onclick = async () => {
  let parts; try { parts = await api("/licenses"); } catch (e) { return toast(e.message, true); }
  licList.innerHTML = parts.map(p => `<details><summary><svg class="bi"><use href="#i-chevron"/></svg><span>${esc(p.name)}</span>`
    + `<span class="sub">${p.version && "v" + esc(p.version)}</span><span class="grow"></span><span class="sub">${esc(p.license)}</span></summary><pre style="${textWidth(p.text)}">${esc(p.text)}</pre></details>`).join("");
  licList.style.height = "";
  $("#dlgLicenses").showModal();
  licList.style.height = Math.ceil(licList.lastElementChild.getBoundingClientRect().bottom - licList.getBoundingClientRect().top) + "px";   // (as tall as all the rows, and it stays so when one is unfolded)
  licList.scrollTop = 0; licList.focus();                     // (the keys scroll the text)
};
// a row unfolds its license, which then has the list to itself (style.css); the row stays at the top while its text is scrolled, so
// it can be folded again from anywhere in it, and then the rows are where they were. (Done here and not by the browser: its
// "toggle" event comes later, and until then the list would be seen scrolled to the wrong place.)
let licRowsAt = 0;
licList.addEventListener("click", e => {
  const row = e.target.closest("summary")?.parentElement; if (!row) return;
  e.preventDefault();
  if (!row.open) licRowsAt = licList.scrollTop;
  row.open = !row.open;
  licList.scrollTop = row.open ? 0 : licRowsAt;
  updateFades(licList);
  if (e.detail) licList.focus();                              // (clicked, not Enter: Space scrolls on instead of folding it again)
});
$("#licClose").onclick = () => $("#dlgLicenses").close();
$("#btnSettings").onclick = openSettings;
$("#stClose").onclick = () => $("#dlgSettings").close();

// clicking the dark area outside a dialog closes it (but not when a text selection merely ends out there)
function closeOnBackdrop(dlg) {
  let downOutside = false;
  const outside = e => { const r = dlg.getBoundingClientRect(); return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom; };
  dlg.addEventListener("mousedown", e => { downOutside = e.target === dlg && outside(e) && e.detail < 2; });      // (not the second half of the double click that opened it)
  dlg.addEventListener("mouseup", e => { if (downOutside && e.target === dlg && outside(e)) dlg.close(); downOutside = false; });
}
closeOnBackdrop($("#dlgSettings")); closeOnBackdrop(dlgClip); closeOnBackdrop($("#dlgAsk")); closeOnBackdrop($("#dlgKeys")); closeOnBackdrop($("#dlgLicenses"));

$("#stSave").onclick = async () => {
  const f = stRead(), body = {
    ...($("#stLib").disabled ? {} : {library_dir: f.lib, clips_dir: f.clips}),     // (not while they are being moved)
    clip_before_seconds: f.before, clip_after_seconds: f.after, seek_lead_seconds: f.lead,
    start_with_windows: f.autostart,
    // (only when chosen here: a number of your own in config.json stays when something else is saved)
    ...(f.fps !== stSnap.fps ? {video_fps: f.fps} : {}), ...(f.quality !== stSnap.quality ? {video_quality: f.quality} : {}),
  };
  if (JSON.stringify(f.limit) !== JSON.stringify(stSnap.limit) || !stBoth) {
    if (f.limit.mode !== "none" && !(f.limit.n > 0 || f.limit.gb > 0)) { $("#stMsg").textContent = "Enter a number above 0 for the limit."; return; }
    body.max_games = f.limit.mode === "games" ? Math.round(f.limit.n) : 0;
    body.max_total_gb = f.limit.mode === "gb" ? f.limit.gb : 0;
  }
  const n = Math.round(Number($("#stMaxGames").value)), gb = Number($("#stMaxGb").value);   // both numbers, whichever rule is on
  if (n > 0 && n <= 100000) body.last_max_games = n;
  if (gb > 0 && gb <= 1e6) body.last_max_total_gb = gb;
  $("#stSave").disabled = true;
  const moves = !$("#stLib").disabled && (f.lib !== stSnap.lib || f.clips !== stSnap.clips) && !(stPlan && stPlan.short);
  if (moves) { unloadVideo(); await sleep(300); }     // Windows will not move a file that is still open
  try {
    const s = await api("/api/settings", {method: "POST", body});
    stPlan = null;
    stFill(s);                                     // shows what is really stored; Save stays grey until you change something
    $("#stMsg").textContent = moveRunning(s.move) ? "Saved. The folders change when the videos are there." : "Saved.";
    if (moveRunning(s.move)) followMove();
    S.cfg = Object.assign(S.cfg, await api("/api/config"));
    if (!listed) { await looking; await look(); }  // (the folder used until now could not be opened)
    else {
      await refreshLists(); loadClips();
      if (!S.games.some(g => S.cur && g.id === S.cur.id)) S.games.length ? await openGame(S.games[0].id) : clearGame();
      else if (moves && !moveRunning(s.move)) await openGame(S.cur.id);        // (its video was let go above)
    }
    showCleanupPlan();
  } catch (e) {
    $("#stMsg").textContent = e.message; stSync(); $("#stMsg").textContent = e.message;
    if (moves && S.cur) await openGame(S.cur.id);
  }
};

/* ============================================================ installing (the welcome card, and Settings > Startup)
   voidrec.exe is its own installer (voidrec/install.py): "Install" copies it to a standard place and makes the shortcuts that
   were ticked; "Keep running from here" is remembered, and the card is not shown again (Settings still offers it). */
let inst = null;
async function loadInstall() { try { inst = await api("/api/install"); } catch { inst = null; } return inst; }
function openInstall() {
  if (!inst || !inst.installable) return;
  const name = (inst.from || "").split(/[\\/]/).filter(Boolean).pop() || inst.from;
  $("#instDeleteText").textContent = `Delete this copy (in "${name}") afterwards`;
  $("#instWhere").textContent = `Installed in ${inst.dir}`;
  $("#instMsg").hidden = true; $("#instGo").disabled = $("#instKeep").disabled = false;
  if ($("#dlgSettings").open) $("#dlgSettings").close();
  openPopup($("#dlgInstall"));
}
$("#instKeep").onclick = async () => { $("#dlgInstall").close(); try { await api("/api/install/decline", {method: "POST"}); } catch {} };
$("#instGo").onclick = async () => {
  const msg = $("#instMsg"); msg.hidden = true; $("#instGo").disabled = $("#instKeep").disabled = true;
  try {
    await api("/api/install", {method: "POST", body: {startup: $("#instStartup").checked, startMenu: $("#instMenu").checked,
      desktop: $("#instDesktop").checked, deleteOriginal: $("#instDelete").checked}});
    msg.classList.remove("bad"); msg.textContent = "Installed. Voidrec is reopening from its new place..."; msg.hidden = false;
  } catch (e) { msg.classList.add("bad"); msg.textContent = e.message; msg.hidden = false; $("#instGo").disabled = $("#instKeep").disabled = false; }
};
$("#dlgInstall").addEventListener("cancel", e => e.preventDefault());    // (Esc must not count as an answer: use the buttons)
$("#stInstall").onclick = async () => { await loadInstall(); openInstall(); };
// the first time this copy is opened: ask, unless a game is being recorded (then the next time the window opens)
loadInstall().then(i => { if (i && i.offer && !i.busy) openInstall(); });
/* ============================================================ start */
// The window has just been opened: list the games and open the newest. If they cannot be read (the drive they are on is not
// there), it says so, and this is done again until they can.
let listed = false;
async function firstLook() {
  try { await loadGames(); }
  catch (e) { if (!e.folder) { $("#title").textContent = "Your games cannot be shown"; $("#meta").textContent = e.message; } return; }
  listed = true;
  const rest = [loadStorage().catch(() => {}), loadClips()];       // (they decide the size of the left column, too)
  if (!S.cur) S.games.length ? await openGame((S.games.find(g => g.id === openBefore) || S.games[0]).id) : clearGame();
  openBefore = null;
  await Promise.all(rest);
}
// What there is now: every 10 s, and when something happened to the games folder. One at a time.
let looking = null;
function look() {
  return looking = looking || (listed ? refreshLists().catch(() => {}) : firstLook()).finally(() => { looking = null; });
}
(async () => {
  try { S.cfg = Object.assign(S.cfg, await api("/api/config")); } catch {}
  $("#cpQuality").value = prefs.quality; $("#cpCustomWrap").hidden = prefs.quality !== "custom"; $("#cpCustom").value = prefs.custom;
  syncControls();
  await look();
  await loadStatus();                                 // (the recorder's line at the bottom left)
  rootEl.classList.remove("opening");                 // everything is in its place: show it (see style.css)
  wake();
  setInterval(() => { if (!document.hidden) look(); }, 10000);
  followStatus();
  addEventListener("focus", () => loadStatus());      // (brought to the front by a notification click: act at once)
  api("/api/move").then(m => moveRunning(m) && followMove()).catch(() => {});   // (a move started before the page was opened)
})();


/* ============================================================ resizable panes
   Left column: drag the thin bar between it and the main area. Events column: drag the handle between the video and
   Events. The video always takes whatever width is left (and the top part whatever height is left), so the window never
   needs a scrollbar. Both widths are remembered in this browser (Voidrec's window keeps its profile in the data folder).
   In a small window both columns give way, but never so far that something in them is cut off. What does not fit then steps
   aside as a whole: first the left column (fitSide; a button in the header shows it), in a very small window Events too
   (pickLayout). With more room they are back, as wide as they were. */
const rootEl = document.documentElement;
// what is left of the window's width beside the main area's margins and something of this width (not from innerWidth: that is
// rounded, and a zoomed page is not a whole number of pixels wide)
const widthLeft = used => { const c = getComputedStyle($("#main")); return rootEl.getBoundingClientRect().width - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight) - used; };
const besideLo = () => vidLo + splitW() + evLo;       // the video beside Events, both at their narrowest
// at most 560px and half the window, and it leaves the main area room for the video beside Events
const sideMax = () => Math.min(560, Math.round(innerWidth * 0.5), Math.floor(widthLeft(besideLo())));
let sideLo = 240;   // the narrowest the column may be: the width at which its widest row still fits completely
// Measure both lists as if they had unlimited width; whatever the widest row needs (plus the column's own borders and
// scrollbar space) is the minimum, so nothing is ever cut off and no horizontal scrollbar is needed.
function updateSideMin() {
  const side = $("#side"), shown = side.querySelector(".panel:not([hidden])");
  const chrome = side.getBoundingClientRect().width - shown.getBoundingClientRect().width;   // border etc.
  const gl = shown.querySelector(".list"), gutter = gl.offsetWidth - gl.clientWidth;   // space the scrollbar takes
  let need = gutter;
  for (const p of side.querySelectorAll(".panel")) {
    const was = p.hidden; p.hidden = false; p.classList.add("measure");
    need = Math.max(need, p.getBoundingClientRect().width + gutter);
    p.classList.remove("measure"); p.hidden = was;
  }
  const foot = side.querySelector("#btnSettings").getBoundingClientRect().width + 24 + 70;   // Settings button + padding + some text
  sideLo = Math.max(200, Math.ceil(need + chrome), Math.ceil(foot));
  return sideLo;
}
function setSideW(w) {
  w = clamp(Math.round(w), sideLo, Math.max(sideLo, sideMax()));
  rootEl.style.setProperty("--side-w", w + "px");
  return w;
}
// Is there room for the column? Beside it, at its narrowest, the main area must fit, and Events in it: beside the video, or, in a
// window that is tall enough, under the timeline. (tall: with the filters on two lines, as narrow as the main area is then.
// Where they wrap must not decide it, or that width would switch it on and off)
let tall = true;
const noSide = () => document.body.classList.contains("noside");
function fitSide() {
  tall = stageH(44, 54) - belowH(1) >= VID_MIN_H + (tall ? 0 : SPARE);
  const w = widthLeft(sideLo) - (noSide() ? SPARE : 0);
  document.body.classList.toggle("noside", w < mainLo || (w < besideLo() && !tall));
  if (!noSide()) document.body.classList.remove("showside");
  setSideW(prefs.sideW);
}
function refitSide() { updateSideMin(); fitSide(); pickLayout(); renderTimelineSoon(); }
// Events column: measured on a stand-in row (square, time, killer icon, arrow, victim icon, text, Clip button), so it
// holds at every zoom and font. The Clip button floats over the end of the text. Minimum: the start of the text still
// shows, and the button fits beside the icons. Starting width (until the user drags it): a typical row's text and the
// button side by side.
const VID_MIN_W = 320;            // the video never gets narrower than this
let evLo = 240, evStart = 360, vidLo = 200;   // (vidLo: the narrowest the video's column can be: its Play row)
let mainLo = 240;                 // the narrowest the main area can be: the header's buttons and the start of the title
function measureEv() {
  const list = $("#mlist2"), probe = document.createElement("div"), bar = $("#transport");
  probe.className = "mrow"; probe.style.cssText = "position:fixed;left:0;top:0;visibility:hidden;width:max-content";
  const ic = '<span class="ic s22 fb">AB</span>';
  probe.innerHTML = `<span class="sw"></span><span class="mt">88:88</span><span class="icons">${ic}<span class="arrow">&rsaquo;</span>${ic}</span>`
    + '<span class="lb" style="flex:none">You killed Miss Fortune</span><button class="btn sm cut"><span class="t">Clip</span></button>';
  list.appendChild(probe);
  const gutter = list.offsetWidth - list.clientWidth + $("#evcol").offsetWidth - $("#evcol").clientWidth;   // the scrollbar's room and the frame
  const lb = probe.querySelector(".lb"), cut = probe.querySelector(".cut"), room = cut.offsetWidth + 10;   // (10: the row's gap)
  evStart = Math.ceil(probe.getBoundingClientRect().width + room + gutter);
  lb.textContent = "You killed";                             // "the start of the text": about "You kill..."
  lb.style.minWidth = room + "px";                           // and room for the button without covering the icons
  evLo = Math.ceil(probe.getBoundingClientRect().width + gutter);
  probe.remove();
  rootEl.style.setProperty("--ev-min", evLo + "px");
  bar.classList.add(...GIVES); vidLo = Math.ceil(rowLo(bar)); rootEl.style.setProperty("--vid-lo", vidLo + "px"); fitPlayer();
  const acts = $("#gameActions"), was = acts.hidden;          // (hidden while no game is open; 12: the header's gap)
  acts.hidden = false; mainLo = Math.max(vidLo, 56 + 12 + Math.ceil(acts.getBoundingClientRect().width)); acts.hidden = was;
}
// (the handle's width from its style: under the timeline it is hidden and would count as 0)
const splitW = () => parseFloat(getComputedStyle($("#evSplit")).width) || 0;
const sideW = () => $("#side").getBoundingClientRect().width, evW = () => $("#evcol").getBoundingClientRect().width;
const mainW = () => widthLeft(noSide() ? 0 : sideW());
function setEvW(w) {
  w = clamp(Math.round(w), evLo, Math.max(evLo, Math.floor(mainW() - splitW() - VID_MIN_W)));
  rootEl.style.setProperty("--ev-w", w + "px");
  return w;
}
const evPref = () => prefs.evW > 0 ? prefs.evW : evStart;
function dragBar(el, axis, start, move, done) {
  el.addEventListener("pointerdown", e => {
    if (e.button !== 0) return;
    e.preventDefault(); el.setPointerCapture(e.pointerId);
    const s = start(); el.classList.add("drag"); document.body.classList.add("dragging", axis === "x" ? "dx" : "dy");
    const mv = ev => move(s, axis === "x" ? ev.clientX - e.clientX : ev.clientY - e.clientY);
    const up = () => { el.removeEventListener("pointermove", mv); el.removeEventListener("pointerup", up); el.removeEventListener("pointercancel", up);
      el.classList.remove("drag"); document.body.classList.remove("dragging", "dx", "dy"); done(s); };
    el.addEventListener("pointermove", mv); el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
  });
}
// A new width is remembered only if there is one: a handle that was just clicked, or cannot move any further in a small window,
// leaves the width that was chosen in a bigger one
function keepW(name, was, now) { if (Math.round(was) !== Math.round(now)) { prefs[name] = Math.round(now); savePrefs(); } }
dragBar($("#sideSplit"), "x", () => { updateSideMin(); return {w: sideW()}; }, (s, d) => setSideW(s.w + d), s => { keepW("sideW", s.w, sideW()); renderTimelineSoon(); });
dragBar($("#evSplit"), "x", () => ({w: evW()}), (s, d) => setEvW(s.w - d), s => keepW("evW", s.w, evW()));
$("#sideSplit").addEventListener("dblclick", () => { prefs.sideW = 320; savePrefs(); setSideW(320); renderTimelineSoon(); });   // back to the starting width
$("#evSplit").addEventListener("dblclick", () => { delete prefs.evW; savePrefs(); setEvW(evStart); });
$("#sideSplit").addEventListener("keydown", e => {
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return; e.preventDefault();
  const was = sideW(); keepW("sideW", was, setSideW(was + (e.key === "ArrowRight" ? 24 : -24))); renderTimelineSoon();
});
$("#evSplit").addEventListener("keydown", e => {
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return; e.preventDefault();
  const was = evW(); keepW("evW", was, setEvW(was + (e.key === "ArrowLeft" ? 24 : -24)));
});
let tlSoon = 0; function renderTimelineSoon() { cancelAnimationFrame(tlSoon); tlSoon = requestAnimationFrame(() => S.cur && renderTimeline()); }
// the timeline is as wide as the main area, so redraw when that changes; keep the highlighted event centered when the list is resized
new ResizeObserver(() => renderTimelineSoon()).observe($("#tlwrap"));
new ResizeObserver(() => { if (canFollow()) centerActive(false); updateFollowBtn(); }).observe(evList);
// (also a zoom change; pickLayout by itself, because the main area can keep its size while the left column takes all that is new)
// (not in full screen: the page behind it keeps its size)
window.addEventListener("resize", () => { if (fsHeld) return; measureEv(); fitSide(); pickLayout(); });
/* Where the Events list goes: beside the video (a tall column, the usual case on a wide screen) or under the timeline
   (a tall window, e.g. a portrait screen, where a column beside the video would squeeze the picture into a strip with black
   bars above and below). Whichever way the video comes out bigger wins; beside it wins ties and anything up to 10% (it shows
   many more events). Only what fits counts: beside the video, the Play row and Events at their narrowest; under the timeline,
   one row of them and a video of VID_MIN_H (fitSide). A very small window has room for neither: they step aside (.noev), and the
   video has theirs. Worked out from the window, the left column and the video's shape only - not from the Events width the
   user dragged, nor from the clip panel opening - so the list never jumps while the user is doing something.
   It also shares out the height under the timeline (style.css does the rest). Events have at least six rows as long as that
   leaves the video VID_MIN_H; in a smaller window the rows give way, down to one. The clip panel takes its room from Events
   too, and with no room for even one row under such a video they step aside while it is open. */
const BELOW_ROWS = 6;            // the fewest event rows under the timeline...
const VID_MIN_H = 150;           // ...as long as the video is still this tall
// A switch must win by a few pixels, so a window resting right at the switch point (or a zoom's rounding) cannot flicker; while the
// clip panel is open by one line of it, or the width at which it wraps would do that.
const SPARE = 4, SPARE_LINE = 40;
let place = "beside";            // where Events are: "beside" the video, "below" the timeline, or "none"
const mainGap = () => parseFloat(getComputedStyle($("#main")).rowGap) || 8;
// the video's height beside Events, with the header and the filters this high; and what so many rows of Events take from it under
// the timeline (2: their frame)
const stageH = (head, filters) => { const m = $("#main"), c = getComputedStyle(m);
  return m.clientHeight - parseFloat(c.paddingTop) - parseFloat(c.paddingBottom) - head - filters - $("#tlwrap").offsetHeight - $("#transport").offsetHeight - 4 * mainGap(); };
const belowH = rows => mainGap() + $("#evcol .sectionhead").offsetHeight + 2 + rows * cssPx(rootEl, "--row-h");
function pickLayout() {
  const m = $("#main"), w = mainW(), h = stageH($("#gameHead").offsetHeight, $("#filters").offsetHeight);
  // How wide the picture comes out either way. (With the header and the filters on one line, 44 and 24px: where they wrap there is
  // less height, and a window made narrower switched there, back and there again. splitW, not the handle's width as it is now: 0
  // under the timeline flipped the choice on every step of a window resize near the switch point)
  const h1 = stageH(44, 24), beside = Math.min(w - splitW() - evStart, h1 * shape), below = Math.min(w, (h1 - belowH(BELOW_ROWS)) * shape);
  // (the left column gives way for Events beside the video: sideMax. No need to win when they cannot stay under the timeline)
  const fits = widthLeft(noSide() ? 0 : sideLo) >= besideLo() + (place === "beside" || (place === "below" && !tall) ? 0 : SPARE);
  const now = fits && !(tall && below > beside * 1.1 + (place === "below" ? -SPARE : SPARE)) ? "beside" : tall ? "below" : "none";
  if (now !== place) { place = now; m.classList.toggle("below", now === "below"); renderTimelineSoon(); }
  rootEl.style.setProperty("--vid-max", Math.max(h - belowH(BELOW_ROWS), VID_MIN_H) + "px");
  const clip = $("#clipPanel").offsetHeight;    // (0 while it is closed)
  const least = VID_MIN_H + (m.classList.contains("noev") ? SPARE_LINE : 0);
  m.classList.toggle("noev", now === "none" || (now === "below" && clip > 0 && h - belowH(1) - clip - mainGap() < least));
  // a window too small even for that cuts off the bottom, or the top while the clip panel is open: that is the last part
  m.scrollTop = clip ? m.scrollHeight : 0;
}
const cssPx = (el, prop) => parseFloat(getComputedStyle(el).getPropertyValue(prop)) || 0;
// The shape of the video's picture: from the game's record when the game is opened, and from the video itself once it has
// loaded (not known: it stays as it was)
let shape = 16 / 9;
function setShape(width, height) {
  if (width > 0 && height > 0) { shape = width / height; rootEl.style.setProperty("--ar", shape); }
  pickLayout();
}
video.addEventListener("loadedmetadata", () => setShape(video.videoWidth, video.videoHeight));
// the main area got wider or narrower (window, left column): the Events column keeps its width while the video keeps its
// minimum, and the list may move beside or under the video (also when the parts above/below the video change height, e.g.
// once the timeline is drawn, and when the clip panel opens or grows: is there still room for Events?)
const layoutObs = new ResizeObserver(() => { pickLayout(); setEvW(evPref()); });
for (const s of ["#main", "#gameHead", "#filters", "#tlwrap", "#clipPanel"]) layoutObs.observe($(s));
delete prefs.evH;   // (the old events height, from when the list was under the timeline)
const refit = () => { measureEv(); refitSide(); setEvW(evPref()); };
refit();
if (document.fonts && document.fonts.ready) document.fonts.ready.then(refit);
