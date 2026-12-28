"""GRID ingest: read the hackathon's League of Legends event files into a local DuckDB store.

    python -m rifttessera.data.grid            # build data/grid/rift.duckdb
    STL_DATA_DIR=/path/to/data python -m rifttessera.data.grid

The GRID data is licensed for the hackathon only and must never be committed. It is read from
a clone kept beside this repository, and the store is written under data/grid/ (gitignored).

Four things are worked out here because the files do not state them:

- Roles. Rosters are not listed in role order. Each game's roles come from what the players did:
  the jungler killed the most jungle monsters, and the support the fewest minions of the other four.
  The bot laner is whoever stayed closest to the support in minutes 1.5 to 10, which still holds when
  a team swaps lanes. Of the last two, mid stood nearer the middle. A player's usual role settles the
  odd game where this disagrees.
- Rule set. No file says "Fearless". A best-of-3 or best-of-5 in which no champion was picked twice
  is recorded as hard Fearless ("observed"); one with a repeat is recorded as standard, so the
  Fearless views leave it out.
- Jungle start. Jungle camps are not recorded. Where the jungler stands in the first 35 seconds after the
  camps appear shows which half of the map they start in, or that they start in the opponent's jungle.
- Skipped data. Series GRID marks invalid, and games without a winner or all ten picks, are left out
  and counted. A draft with a missed ban is kept.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import astuple
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from rifttessera.series.models import (ROLES, DraftAction, EarlyGame, EarlyGames, Game, MatchRecord, Phase, Player,
                                       Side, Team)

from .champions import load_champions

SOURCE = "GRID"
REPO = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = REPO.parent / "stl-hackathon-2026-grid-starter"
STORE = REPO / "data" / "grid" / "rift.duckdb"
STORE_VERSION = 2
EARLY = (90.0, 600.0)  # seconds of game time used to see which lane a player is in

GOLD_MARKS = (600, 900)  # game-clock seconds at which team gold is compared
GOLD_GAP = 15            # a reading further than this from the mark is not used
MAP_SIZE = (14850, 14900)
# Camps on blue side's half; red side's are the same spots turned around the middle of the map.
# Blue side's blue-buff camps are in the top half of the map and its red-buff camps in the bottom half.
BLUE_CAMPS = {"top": ((3821, 7901), (2110, 8451), (3783, 6495)), "bottom": ((7772, 4011), (6824, 5458), (8370, 2698))}
CAMPS = {"blue": BLUE_CAMPS, "red": {half: tuple((MAP_SIZE[0] - x, MAP_SIZE[1] - y) for x, y in BLUE_CAMPS[other])
                                    for half, other in (("top", "bottom"), ("bottom", "top"))}}
AT_CAMP = 900            # standing this close to a camp counts as being at it
CAMPS_BEFORE_CRAB = 117  # the first camps appear this many seconds before the first river scuttler
START_WINDOW = (3, 35)   # seconds after the camps appear
LATEST_CAMPS = 100       # a later first scuttler means the feed missed the real one


def data_dir() -> Path:
    return Path(os.environ.get("STL_DATA_DIR", DEFAULT_DATA_DIR))


# ---------- reading one file ----------

def _seconds(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def read_envelopes(path: Path) -> Iterator[dict[str, Any]]:
    import zstandard
    with zstandard.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def summarise_sessions(envelopes: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One summary per feed session: its final full state, and each player's early positions."""
    sessions: list[dict[str, Any]] = []
    for env in envelopes:
        now = _seconds(env["occurredAt"])
        for e in env["events"]:
            if not sessions or e["type"] == "grid-started-feed":
                sessions.append({"final": None, "started": {}, "pos": defaultdict(list), "early": {}, "current": None})
            cur = sessions[-1]
            if e["type"] == "series-started-game":
                cur["current"] = e["target"]["id"]
                cur["started"][cur["current"]] = now
                cur["early"][cur["current"]] = {"blood": None, "taken": [], "gold": {}, "crab": None, "stood": defaultdict(list)}
            state = e.get("seriesState") or {}
            note_early(cur, e, state)
            if e.get("includesFullState") and "games" in state:
                cur["final"] = state
            for g in state.get("games") or ():
                t0 = cur["started"].get(g["id"])
                if t0 is None or not EARLY[0] < now - t0 < EARLY[1]:
                    continue
                for team in g.get("teams") or ():
                    for p in team.get("players") or ():
                        if p.get("position"):
                            cur["pos"][(g["id"], p["id"])].append((p["position"]["x"], p["position"]["y"]))
    return sessions


def _objective(target: str) -> str | None:
    if target.endswith("Drake"):  # every elemental drake; the elder dragon has its own name and comes much later
        return "dragon"
    return "void grubs" if target.startswith("voidGrub") else "Rift Herald" if target == "riftHerald" else None


def note_early(session: dict[str, Any], e: dict[str, Any], state: dict[str, Any]) -> None:
    """Keep what one event says about the early game, by the game clock (which stops while a game is paused)."""
    games = state.get("games") or ()
    current = [x for x in games if len(games) == 1 or x["id"] == session["current"]]
    if not current or current[0]["id"] not in session["early"]:
        return
    g: dict[str, Any] = current[0]
    seen: dict[str, Any] = session["early"][g["id"]]
    at = (g.get("clock") or {}).get("currentSeconds")
    if at is None:
        return
    kind, target = e["type"], e.get("target") or {}
    actor = e.get("actor") or {}
    team = (actor.get("state") or {}).get("teamId") or (actor.get("id") if actor.get("type") == "team" else None)
    if kind.endswith("-killed-player"):
        victim = (target.get("state") or {}).get("teamId")
        if seen["blood"] is None and team and victim and team != victim:  # not an execution
            seen["blood"] = team
    elif "-killed-" in kind and kind.endswith("NPC"):
        what = _objective(target["id"])
        if what and team:
            seen["taken"].append((at, what, team))
    elif kind.endswith("-respawned-BTierNPC") and seen["crab"] is None:
        seen["crab"] = at
    teams = g.get("teams") or ()
    earned = {t["id"]: t["totalMoneyEarned"] for t in teams if t.get("totalMoneyEarned") is not None}
    if len(earned) == 2:
        for mark in GOLD_MARKS:
            gap = abs(at - mark)
            if gap <= GOLD_GAP and (mark not in seen["gold"] or gap < seen["gold"][mark][0]):
                seen["gold"][mark] = (gap, earned)
    if at <= LATEST_CAMPS + START_WINDOW[1]:
        for t in teams:
            for p in t.get("players") or ():
                if p.get("position"):
                    seen["stood"][p["id"]].append((at, p["position"]["x"], p["position"]["y"]))


def jungle_start(stood: Iterable[tuple[float, float, float]], crab: float | None, side: str) -> str | None:
    """"top", "bottom" or "enemy" if at least three quarters of the readings at a camp agree, else None."""
    if crab is None or crab - CAMPS_BEFORE_CRAB > LATEST_CAMPS:
        return None
    camps_at, votes = crab - CAMPS_BEFORE_CRAB, Counter()
    spots = [(owner, half, spot) for owner, halves in CAMPS.items() for half, places in halves.items() for spot in places]
    for at, x, y in stood:
        if START_WINDOW[0] <= at - camps_at <= START_WINDOW[1]:
            owner, half, spot = min(spots, key=lambda s: math.dist((x, y), s[2]))
            if math.dist((x, y), spot) < AT_CAMP:
                votes[half if owner == side else "enemy"] += 1
    if not votes:
        return None
    start, n = votes.most_common(1)[0]
    return start if n >= 0.75 * votes.total() else None


def early_facts(seen: dict[str, Any] | None, teams: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Team id -> early-game facts. The jungle start is kept per player, because roles are settled later."""
    if seen is None:
        return {}
    out = {}
    dragon = next((team for _, what, team in seen["taken"] if what == "dragon"), None)
    for t in teams:
        tid = t["id"]
        other = next(o["id"] for o in teams if o["id"] != tid)
        mine = next(((what, at) for at, what, team in seen["taken"] if team == tid), ("none", None))
        gold = {m: earned[tid] - earned[other] for m, (_, earned) in seen["gold"].items() if tid in earned and other in earned}
        out[tid] = {"first_blood": None if seen["blood"] is None else seen["blood"] == tid,
                    "objective": mine[0], "objective_at": mine[1],
                    "first_dragon": None if dragon is None else dragon == tid,
                    "gold_10": gold.get(600), "gold_15": gold.get(900),
                    "starts": {p["id"]: jungle_start(seen["stood"].get(p["id"], ()), seen["crab"], t["side"]) for p in t["players"]}}
    return out


def roles_from_play(players: list[dict[str, Any]]) -> dict[str, str] | None:
    """Player id -> role for one team in one game, or None if the evidence is incomplete.

    Each player needs `id`, `minions`, `monsters`, `diag` (median y minus x: high is top lane, low is
    bot lane, near 0 is mid) and `near` (player id -> median distance to that teammate)."""
    if len(players) != 5 or any(p["diag"] is None for p in players):
        return None
    left = list(players)
    jungle = max(left, key=lambda p: (p["monsters"], p["id"]))
    left.remove(jungle)
    support = min(left, key=lambda p: (p["minions"], p["id"]))
    left.remove(support)
    bot = min(left, key=lambda p: (support["near"][p["id"]], p["id"]))
    left.remove(bot)
    mid, top = sorted(left, key=lambda p: (abs(p["diag"]), p["id"]))
    return {top["id"]: "top", jungle["id"]: "jungle", mid["id"]: "mid", bot["id"]: "bot", support["id"]: "support"}


def extract(path: Path) -> dict[str, Any]:
    """Everything the store needs from one series file."""
    sessions = summarise_sessions(read_envelopes(path))
    valid = [s for s in sessions if s["final"] and s["final"].get("valid")]
    if not valid:
        return {"skipped": "marked invalid by GRID"}
    s = valid[0]
    final = s["final"]
    games = []
    for g in sorted(final["games"], key=lambda game: game["sequenceNumber"]):
        teams = []
        for t in g["teams"]:
            players = []
            for p in t["players"]:
                if p.get("participationStatus") != "active" or not p.get("character"):
                    continue
                pos = s["pos"].get((g["id"], p["id"]))
                others = {q["id"]: s["pos"].get((g["id"], q["id"])) for q in t["players"] if q["id"] != p["id"]}
                kills = {u["unitName"]: u["count"] for u in p.get("unitKills") or ()}
                players.append({"id": p["id"], "name": p["name"], "champion": p["character"]["name"],
                                "minions": kills.get("minion", 0), "monsters": kills.get("neutralMinion", 0),
                                "diag": statistics.median(y - x for x, y in pos) if pos else None,
                                "near": {mate: statistics.median(math.dist(u, v) for u, v in zip(pos, theirs))
                                         for mate, theirs in others.items() if pos and theirs}})
            teams.append({"id": t["id"], "side": t["side"], "won": bool(t.get("won")), "players": players})
        version = g.get("titleVersion") or {}
        games.append({"id": g["id"], "number": g["sequenceNumber"], "patch": version.get("name") or "",
                      "started": g.get("startedAt") or "", "teams": teams,
                      "early": early_facts(s["early"].get(g["id"]), teams) if len(teams) == 2 else {},
                      "draft": [{"type": a["type"], "team": a["drafter"]["id"], "champion": a["draftable"]["name"]}
                                for a in sorted(g["draftActions"], key=lambda a: a["sequenceNumber"])]})
    return {"id": final["id"], "format": final["format"], "started": final.get("startedAt") or "", "games": games}


# ---------- building match records ----------

def assign_roles(raw: list[dict[str, Any]]) -> tuple[dict[tuple[str, str], dict[str, str]], dict[str, int]]:
    """(game id, team id) -> {player id: role}, using each player's usual role to settle lane swaps."""
    evidence, votes = {}, defaultdict(Counter)
    for s in raw:
        for g in s["games"]:
            for t in g["teams"]:
                roles = roles_from_play(t["players"])
                evidence[(g["id"], t["id"])] = roles
                for pid, role in (roles or {}).items():
                    votes[pid][role] += 1
    usual = {pid: c.most_common(1)[0][0] for pid, c in votes.items()}
    out, stats = {}, Counter()
    for s in raw:
        for g in s["games"]:
            for t in g["teams"]:
                key, ids = (g["id"], t["id"]), [p["id"] for p in t["players"]]
                from_usual = {i: usual[i] for i in ids if i in usual}
                stats["lineups"] += 1
                if sorted(from_usual.values()) == sorted(ROLES):
                    out[key] = from_usual
                    stats["usual_role"] += 1
                    stats["confirmed_by_play"] += from_usual == evidence[key]
                elif evidence[key]:
                    out[key] = evidence[key]
                    stats["play_only"] += 1
                else:
                    stats["no_roles"] += 1
    return out, dict(stats)


def observed_ruleset(fmt: str, games: Iterable[Game]) -> str:
    """Hard Fearless if no champion was picked in two games of the series, else standard."""
    if fmt == "bo1":
        return "standard"
    picks = [a.champion for g in games for a in g.picks()]
    return "hard_fearless" if len(picks) == len(set(picks)) else "standard"


def _unique_names(pairs: Iterable[tuple[str, str]]) -> dict[str, str]:
    """id -> display name; names shared by several ids get the id appended so they never merge."""
    names = {i: n.strip() for i, n in pairs}
    seen = Counter(names.values())
    return {i: n if seen[n] == 1 else f"{n} ({i})" for i, n in names.items()}


def build_matches(raw: list[dict[str, Any]], index: dict[str, dict[str, str]], team_names: dict[str, str],
                  player_names: dict[str, str]) -> tuple[list[MatchRecord], dict[str, Any]]:
    champs = load_champions()
    roles, role_stats = assign_roles(raw)
    skipped, unknown, matches = Counter(), Counter(), []
    for s in raw:
        games, lineups = [], defaultdict(lambda: defaultdict(Counter))
        for g in s["games"]:
            by_side = {t["side"]: t for t in g["teams"]}
            winner = next((t["id"] for t in g["teams"] if t["won"]), None)
            picks = Counter(a["team"] for a in g["draft"] if a["type"] == "pick")
            if winner is None or sorted(picks.values()) != [5, 5] or set(by_side) != {"blue", "red"}:
                skipped["no winner" if winner is None else "incomplete draft"] += 1
                continue
            if any((g["id"], t["id"]) not in roles for t in g["teams"]):
                skipped["roles not clear"] += 1
                continue
            who = {(t["id"], p["champion"]): (roles[(g["id"], t["id"])][p["id"]], player_names[p["id"]])
                   for t in g["teams"] for p in t["players"]}
            for (tid, _), (role, player) in who.items():
                lineups[tid][role][player] += 1
            side_of = {t["id"]: Side(side) for side, t in by_side.items()}
            actions = []
            for a in g["draft"]:
                name = champs.match(a["champion"])
                if name is None:
                    unknown[a["champion"]] += 1
                    name = a["champion"]
                role, player = who.get((a["team"], a["champion"]), (None, None)) if a["type"] == "pick" else (None, None)
                actions.append(DraftAction(Phase(a["type"]), side_of[a["team"]], name, role, player))
            games.append(Game(g["number"], team_names[by_side["blue"]["id"]], team_names[by_side["red"]["id"]],
                              tuple(actions), locked=True, winner=team_names[winner],
                              first=actions[0].side))
        if not games:
            skipped["series without a usable game"] += 1
            continue
        ids = sorted(lineups, key=lambda i: team_names[i])
        a, b = (Team(team_names[i], tuple(Player(lineups[i][r].most_common(1)[0][0], r) for r in ROLES if lineups[i][r]))
                for i in ids)
        fmt = "bo" + s["format"].rsplit("-", 1)[-1]
        first = next(g for g in s["games"] if g["number"] == games[0].number)
        date = (index[s["id"]]["scheduled_start"] or first["started"])[:10]
        matches.append(MatchRecord(s["id"], SOURCE, date, first["patch"], fmt, observed_ruleset(fmt, games), a, b, tuple(games)))
    matches.sort(key=lambda m: (m.date, m.id))
    return matches, {"skipped": dict(skipped), "unknown_champions": dict(unknown), "roles": role_stats}


def build_early(raw: list[dict[str, Any]], matches: list[MatchRecord], team_names: dict[str, str]) -> EarlyGames:
    """How the early game went for each team, for the games that made it into `matches`."""
    roles, _ = assign_roles(raw)
    kept = {(m.id, g.number) for m in matches for g in m.games}
    out: EarlyGames = {}
    for s in raw:
        for g in s["games"]:
            if (s["id"], g["number"]) not in kept:
                continue
            for tid, facts in g["early"].items():
                jungler = next((p for p, role in roles[(g["id"], tid)].items() if role == "jungle"), None)
                rest = {k: v for k, v in facts.items() if k != "starts"}
                out[(s["id"], g["number"], team_names[tid])] = EarlyGame(**rest, jungle_start=facts["starts"].get(jungler))
    return out


# ---------- store ----------

SCHEMA = """
CREATE TABLE series (id TEXT PRIMARY KEY, date TEXT, patch TEXT, format TEXT, ruleset TEXT, event TEXT, stage TEXT,
                     team_a TEXT, team_b TEXT);
CREATE TABLE lineups (series_id TEXT, team TEXT, role TEXT, player TEXT);
CREATE TABLE games (series_id TEXT, number INTEGER, blue TEXT, red TEXT, winner TEXT);
CREATE TABLE draft_actions (series_id TEXT, game INTEGER, step INTEGER, phase TEXT, side TEXT, team TEXT,
                            champion TEXT, role TEXT, player TEXT);
CREATE TABLE early_games (series_id TEXT, game INTEGER, team TEXT, first_blood BOOLEAN, objective TEXT, objective_at INTEGER,
                          first_dragon BOOLEAN, gold_10 INTEGER, gold_15 INTEGER, jungle_start TEXT);
CREATE TABLE build_info (key TEXT PRIMARY KEY, value TEXT);
"""


def write_store(path: Path, matches: list[MatchRecord], early: EarlyGames, index: dict[str, dict[str, str]],
                info: dict[str, Any]) -> None:
    import duckdb
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".building.duckdb")
    tmp.unlink(missing_ok=True)
    rows: dict[str, list[tuple]] = {"series": [], "lineups": [], "games": [], "draft_actions": [],
                                    "early_games": [(*key, *astuple(e)) for key, e in early.items()], "build_info": []}
    for m in matches:
        ix = index.get(m.id, {})
        rows["series"].append((m.id, m.date, m.patch, m.format, m.ruleset_name, ix.get("event", ""), ix.get("stage", ""), *m.team_names))
        for t in (m.team_a, m.team_b):
            rows["lineups"] += [(m.id, t.name, p.role, p.name) for p in t.players]
        for g in m.games:
            rows["games"].append((m.id, g.number, g.blue, g.red, g.winner))
            rows["draft_actions"] += [(m.id, g.number, i, a.phase.value, a.side.value, g.team_on(a.side), a.champion, a.role, a.player)
                                      for i, a in enumerate(g.actions, start=1)]
    rows["build_info"] = [(k, json.dumps(v)) for k, v in {"version": STORE_VERSION, **info}.items()]
    with duckdb.connect(str(tmp)) as con:
        con.execute(SCHEMA)
        for table, rs in rows.items():
            if rs:
                # One JSON parameter per column keeps this quick without pandas or a temporary file.
                cols = list(zip(*rs))
                con.execute(f"INSERT INTO {table} SELECT " + ", ".join("unnest(?)" for _ in cols), [list(c) for c in cols])
    tmp.replace(path)


def load_store(path: Path = STORE) -> tuple[tuple[MatchRecord, ...], dict[str, str], dict[str, Any], EarlyGames]:
    """(matches, series id -> "event, stage", build info, early games)."""
    import duckdb
    with duckdb.connect(str(path), read_only=True) as con:
        info = {k: json.loads(v) for k, v in con.execute("SELECT key, value FROM build_info").fetchall()}
        if info.get("version") != STORE_VERSION:
            raise ValueError(f"{path.name} was built by a different version; run python -m rifttessera.data.grid")
        lineups, actions, games = defaultdict(list), defaultdict(list), defaultdict(list)
        for sid, team, role, player in con.execute("SELECT * FROM lineups").fetchall():
            lineups[(sid, team)].append(Player(player, role))
        for sid, game, phase, side, champ, role, player in con.execute(
                "SELECT series_id, game, phase, side, champion, role, player FROM draft_actions ORDER BY series_id, game, step").fetchall():
            actions[(sid, game)].append(DraftAction(Phase(phase), Side(side), champ, role, player))
        for sid, n, blue, red, winner in con.execute("SELECT * FROM games ORDER BY series_id, number").fetchall():
            acts = tuple(actions[(sid, n)])
            games[sid].append(Game(n, blue, red, acts, locked=True, winner=winner, first=acts[0].side))
        matches, events = [], {}
        for sid, date, patch, fmt, ruleset, event, stage, a, b in con.execute("SELECT * FROM series ORDER BY date, id").fetchall():
            ta, tb = (Team(t, tuple(sorted(lineups[(sid, t)], key=lambda p: ROLES.index(p.role)))) for t in (a, b))
            matches.append(MatchRecord(sid, SOURCE, date, patch, fmt, ruleset, ta, tb, tuple(games[sid])))
            events[sid] = f"{event}, {stage}" if stage else event
        early = {(sid, n, team): EarlyGame(*rest) for sid, n, team, *rest in con.execute("SELECT * FROM early_games").fetchall()}
    return tuple(matches), events, info, early


def _table(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f) if r.get("title", "lol") == "lol"]


def build(src: Path, out: Path = STORE, workers: int | None = None) -> dict[str, Any]:
    index = {r["series_id"]: r for r in _table(src / "lol" / "series.csv")}
    paths = [src / r["file"] for r in index.values()]
    missing = [p.name for p in paths if not p.exists()]
    if missing:
        raise FileNotFoundError(f"{len(missing)} of {len(paths)} series files are missing from {src} (first: {missing[0]})")
    with ProcessPoolExecutor(workers or max(1, min(6, (os.cpu_count() or 2) - 2))) as ex:
        results = list(ex.map(extract, paths, chunksize=8))
    raw = [r for r in results if "skipped" not in r]
    teams = _unique_names((r["team_id"], r["name"]) for r in _table(src / "meta" / "teams.csv"))
    players = _unique_names((r["player_id"], r["name"]) for r in _table(src / "meta" / "players.csv"))
    matches, notes = build_matches(raw, index, teams, players)
    early = build_early(raw, matches, teams)
    info = {"files": len(paths), "invalid_series": len(results) - len(raw), "series": len(matches),
            "games": sum(len(m.games) for m in matches), "first_date": matches[0].date, "last_date": matches[-1].date,
            "rulesets": dict(Counter(f"{m.format} {m.ruleset_name}" for m in matches)),
            "jungle_starts_clear": sum(e.jungle_start is not None for e in early.values()), "early_games": len(early), **notes}
    write_store(out, matches, early, index, info)
    return info


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Build the local GRID store (never commit it).")
    ap.add_argument("--data", type=Path, default=data_dir(), help="clone of the GRID starter repository")
    ap.add_argument("--out", type=Path, default=STORE)
    args = ap.parse_args(argv)
    print(json.dumps(build(args.data, args.out), indent=2))


if __name__ == "__main__":
    main()
