"""Analyzers turn a recorded game into timeline markers.

Each analyzer is a function  fn(game: dict, cfg: dict) -> list[marker]  registered with @analyzer.
A marker is a dict:
    {"id": str, "t": game_seconds, "type": str, "label": str, "data": {...},
     "tEnd": optional game_seconds and "tier": optional int (a multikill: when it ended, and how many kills it is;
     drawn as a bar with that number in it)}

The viewer builds its filter chips from whatever marker `type`s exist, so adding a new analyzer
(objectives, first blood, big damage, ...) only needs a function here - no viewer changes.
Already-recorded games are re-analyzed on start when ANALYSIS_VERSION (below) goes up.
"""
from __future__ import annotations

from .names import describe, picture, prose
from .util import norm

ANALYZERS = []

# Bump when analyzers change what they produce; games recorded with an older version are re-analyzed
# automatically (see storage.upgrade_games).
ANALYSIS_VERSION = 8

TIER_NAMES = {2: "Double Kill", 3: "Triple Kill", 4: "Quadra Kill", 5: "Penta Kill"}


def analyzer(fn):
    ANALYZERS.append(fn)
    return fn


def run_all(game: dict, cfg: dict) -> list:
    markers = []
    for fn in ANALYZERS:
        try:
            markers.extend(fn(game, cfg) or [])
        except Exception as e:  # one broken analyzer must never lose a recorded game
            print(f"analyzer {fn.__name__} failed: {e}")
    # In the order they begin. What happens during a multikill comes after it, also at the very moment of its first kill (which
    # can be your own death, when the multikill is somebody else's)
    markers.sort(key=lambda m: (m["t"], "tEnd" not in m, m["type"]))
    return markers


# ---------------------------------------------------------------- helpers

def _players(game):
    return game.get("players") or []


def _alias_index(game) -> dict:
    idx = {}
    for i, p in enumerate(_players(game)):
        for a in p.get("aliases", []):
            idx.setdefault(a, i)
    return idx


def _who(game, i, raw):
    """(name, kind) of a killer/victim: a player's champion, or a readable name for a monster/turret/minion."""
    if i is not None:
        return _players(game)[i]["champion"], "champion"
    return describe(raw)


def _colour(game, victim):
    """'blue' or 'red' for a turret or minion that killed this player, from the viewer's side as the game colours it:
    blue = your team's, red = the enemy's. They only kill champions of the other team, so their team is the opposite
    of the victim's. Without a known player (a replay), blue = the blue side (ORDER), as when spectating."""
    players = _players(game)
    vt = players[victim].get("team") if victim is not None else None
    if not vt:
        return None
    me = (game.get("me") or {}).get("index")
    mine = players[me].get("team") if me is not None and me < len(players) else None
    return "red" if vt == (mine or "ORDER") else "blue"


def champion_kills(game) -> list:
    """All ChampionKill events with killer/victim/assisters resolved to player indexes."""
    idx = _alias_index(game)
    out = []
    for e in game.get("events", []):
        if e.get("EventName") != "ChampionKill":
            continue
        out.append({
            "id": e.get("EventID"),
            "t": float(e.get("EventTime", 0)),
            "killer": idx.get(norm(e.get("KillerName"))),
            "killerRaw": e.get("KillerName", ""),
            "victim": idx.get(norm(e.get("VictimName"))),
            "victimRaw": e.get("VictimName", ""),
            "assisters": [idx[norm(n)] for n in e.get("Assisters", []) if norm(n) in idx],
        })
    out.sort(key=lambda k: k["t"])
    return out


def multikills(game, found) -> list:
    """The multikills among these champion_kills, as the game itself counts them (it knows its own time limits, e.g. the
    longer one for a penta): it sends a "Multikill" event with KillStreak 2, then 3, ... as a chain grows.
    [(how many kills it is, the kills that made it)]"""
    idx = _alias_index(game)
    kills_of = {}
    for k in found:
        if k["killer"] is not None:
            kills_of.setdefault(k["killer"], []).append(k)

    chains = {}     # killer -> [(time of the chain's latest Multikill event, its streak)]
    events = [e for e in game.get("events", []) if e.get("EventName") == "Multikill"]
    for e in sorted(events, key=lambda e: float(e.get("EventTime", 0))):
        i, n, t = idx.get(norm(e.get("KillerName"))), int(e.get("KillStreak") or 0), float(e.get("EventTime", 0))
        if i is None or n < 2:
            continue
        mine = chains.setdefault(i, [])
        # the same chain goes on (a sixth kill may be reported as 5 again: it counts, or the chain's first would be left out)
        if mine and (n > mine[-1][1] or (min(n, mine[-1][1]) >= 5 and t - mine[-1][0] <= 30)):
            mine[-1] = (t, max(n, mine[-1][1] + 1))
        else:
            mine.append((t, n))
    made = [(n, [k for k in kills_of.get(i, []) if k["t"] <= t + 0.5][-n:]) for i, ends in chains.items() for t, n in ends]
    return [(n, chain) for n, chain in made if chain]


# ---------------------------------------------------------------- analyzers

@analyzer
def kills(game, cfg):
    """One marker per champion kill: my kill / my death / my assist / somebody else's kill. But a multikill is one marker,
    from its first kill to its last, instead of one for each of them - except where one is my death or my assist: that has
    its own all the same."""
    me = (game.get("me") or {}).get("index")
    found = champion_kills(game)
    out, together = [], set()
    for n, chain in multikills(game, found):
        i = chain[0]["killer"]
        who = _players(game)[i]["champion"]
        together.update(id(k) for k in chain)
        out.append({
            "id": f"multi-{i}-{chain[0]['id']}",
            "t": chain[0]["t"], "tEnd": chain[-1]["t"], "tier": n,
            "type": "kill" if i == me else "kill_other",
            "label": f"{who}: {TIER_NAMES[min(n, 5)]}{'+' if n > 5 else ''}",
            "data": {
                "kills": n, "killer": who, "killerKind": "champion",
                "victims": [_who(game, k["victim"], k["victimRaw"])[0] for k in chain],
                "killTimes": [round(k["t"], 1) for k in chain],
            },
        })
    for k in found:
        killer, kk = _who(game, k["killer"], k["killerRaw"])
        victim, vk = _who(game, k["victim"], k["victimRaw"])
        assist_names = [_players(game)[a]["champion"] for a in k["assisters"]]
        killer_p, victim_p = prose(killer, kk), prose(victim, vk)
        if me is not None and k["killer"] == me:
            typ, label = "kill", f"You killed {victim_p}"
        elif me is not None and k["victim"] == me:
            typ, label = "death", f"{killer_p[:1].upper() + killer_p[1:]} killed you"
        elif me is not None and me in k["assisters"]:
            typ, label = "assist", f"Assist: {killer_p} killed {victim_p}"
        else:
            typ, label = "kill_other", f"{killer_p[:1].upper() + killer_p[1:]} killed {victim_p}"
        if id(k) in together and typ in ("kill", "kill_other"):
            continue
        data = {"killer": killer, "killerKind": kk, "victim": victim, "victimKind": vk, "assisters": assist_names}
        pic = picture(k["killerRaw"], kk, _colour(game, k["victim"])) if kk != "champion" else None
        if pic:
            data["killerPicture"] = pic
        out.append({"id": f"kill-{k['id']}", "t": k["t"], "type": typ, "label": label, "data": data})
    return out
