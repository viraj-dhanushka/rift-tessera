"""F11 Prep sheet: one page per opponent to share with players.

It only gathers what the other features already worked out (F1, F2, F5, F6, F7) and picks what fits
on a page. Every figure keeps its count and total, or the runs and seed of the forecast behind it,
and the sheet says what it was built from.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from rifttessera.scouting.shift import ShiftMap
from rifttessera.scouting.tendencies import DraftDNA
from rifttessera.scouting.view import filter_options, rate
from rifttessera.series.locks import compute_locks
from rifttessera.series.models import FORMAT_GAMES, MatchRecord, PoolEntry, Series, Tier
from rifttessera.series.rules import RuleSet

TIER_ORDER = {Tier.COMFORT: 0, Tier.PLAYABLE: 1, Tier.EMERGENCY: 2}
PICKS_PER_GAME = 3   # of the opponent's picks by game number
TOP_MOVES = 3        # of each kind, when nothing is pinned
BACKUPS = 3          # champions listed per player besides the planned ones


def prep_sheet(series: Series, ruleset: RuleSet, us: str, pools: Mapping[str, Sequence[PoolEntry]], *,
               dna: DraftDNA | None, shift: ShiftMap | None, scouted: Sequence[MatchRecord],
               deny: Mapping[str, Any], budget: Mapping[str, Any] | None, budget_reason: str, has_plan: bool,
               pins: Sequence[str], wins: Mapping[str, int], built_on: str, since: str | None,
               win_model: str | None, data_source: Mapping[str, Any], label: str = "") -> dict[str, Any]:
    them = series.opponent_of(us)
    last = FORMAT_GAMES[series.format]
    open_game = series.games[-1] if series.games and not series.games[-1].locked else None
    start = open_game.number if open_game else len(series.games) + 1
    span = filter_options(scouted, them)
    nothing = (f"No games of {them} in the data." if dna is None else
               f"No games of {them} in the data since {since}." if not dna.games else "")
    return {
        "us": us, "them": them, "format": series.format, "score": {us: wins.get(us, 0), them: wins.get(them, 0)},
        "next_game": None if start > last else {
            "number": start, "last": last,
            "our_side": None if open_game is None else "blue" if open_game.blue == us else "red",
            "we_draft_first": None if open_game is None else open_game.team_on(open_game.first) == us},
        "tendencies": {
            "items": [{"text": t.text, "rate": rate(t.rate, dna.min_sample)} for t in dna.top] if dna else [],
            "games": dna.games if dna else 0, "series": dna.series if dna else 0, "note": nothing},
        "shifts": _shifts(shift, start, last, nothing),
        "watch": _watch(series, ruleset, us, them, start, pools, budget, budget_reason),
        "moves": _moves(deny, pins, budget),
        "plan": _plan(us, pools, budget, budget_reason, has_plan),
        "built": {
            "on": built_on, "ruleset": ruleset.name, "win_model": win_model, "data_source": dict(data_source),
            "since": since, "patches": [span["patches"][0], span["patches"][-1]] if span["patches"] else None,
            "dates": [span["first_date"], span["last_date"]] if span["first_date"] else None,
            "min_sample": dna.min_sample if dna else None, "label": label,
            "forecast": {"seed": budget["seed"], "runs": budget["runs"], "threshold": budget["threshold"]} if budget else None,
            "deny": {"seed": deny["seed"], "runs": deny["runs"]},
            "pools": sorted({e.source for t in (us, them) for e in pools.get(t, ())}),
        },
    }


def _shifts(shift: ShiftMap | None, start: int, last: int, nothing: str) -> dict[str, Any]:
    if shift is None:
        return {"summary": [], "columns": [], "series": 0, "note": nothing}
    m = shift.min_sample
    return {
        "summary": list(shift.summary), "series": shift.series,
        "columns": [{"number": c.number, "games": c.games, "low_sample": c.low_sample,
                     "picks": [{"champion": n, "rate": rate(r, m)} for n, r in c.picks[:PICKS_PER_GAME]]}
                    for c in shift.columns if start <= c.number <= last and c.games],
        "note": nothing or ("" if shift.series else "No Fearless series in these games."),
    }


def _entries(pools: Mapping[str, Sequence[PoolEntry]], team: str, player: str, gone: frozenset[str] | set[str]) -> list[PoolEntry]:
    return sorted((e for e in pools.get(team, ()) if e.player == player and e.champion not in gone),
                  key=lambda e: (TIER_ORDER[e.tier], -(e.games or 0), e.champion))


def _watch(series: Series, ruleset: RuleSet, us: str, them: str, start: int, pools, budget, reason: str) -> dict[str, Any]:
    """Who runs short of comfort picks first: their players are targets, ours are risks."""
    if budget is None:
        return {"targets": [], "risks": [], "note": reason}
    locks = compute_locks(series.games, ruleset, series.team_names, start)
    open_picks = {t: set() for t in series.team_names}
    for g in series.games:
        if g.number == start:
            for t in series.team_names:
                for other in series.team_names if ruleset.fearless_mode == "hard_fearless" else (t,):
                    open_picks[other] |= {a.champion for a in g.picks(t)}

    def rows(key: str, team: str) -> list[dict[str, Any]]:
        gone = locks.locked_for(team) | open_picks[team]
        return [{**r, "comfort": [{"champion": e.champion, "games": e.games}
                                  for e in _entries(pools, team, r["player"], gone) if e.tier is Tier.COMFORT]}
                for r in budget["risks"][key]]
    return {"targets": rows("them", them), "risks": rows("us", us), "note": ""}


def _moves(deny: Mapping[str, Any], pins: Sequence[str], budget: Mapping[str, Any] | None) -> dict[str, Any]:
    """The pinned recommendations, or the top ones if nothing is pinned."""
    recs = {f"{r['kind']}:{r['champion']}": r for r in (*deny["picks"], *deny["bans"])}
    wanted = list(dict.fromkeys(pins))
    planned = {p["player"]: c["champion"] for p in (budget["players"] if budget else ()) for c in p["cells"]
            if c["game"] == deny["game"] and c["state"] == "planned"}
    ours = {c: p for p, c in planned.items()}
    notes = list(deny["notes"])
    if wanted:
        chosen = [r for k, r in recs.items() if k in wanted]
    else:
        # Players can only act on picks one of them can play. The Draft Room lists the others too.
        picks = [r for r in deny["picks"] if r["usable"]][:TOP_MOVES]
        if deny["picks"] and not picks:
            notes.append("The champions most worth taking away are not in the pools of your players still to pick, so only bans are listed.")
        # Do not tell players to ban a champion the same page tells them to pick.
        skip = {r["champion"] for r in picks} | set(ours)
        chosen = [*picks, *[r for r in deny["bans"] if r["champion"] not in skip][:TOP_MOVES]]
    return {
        "game": deny["game"], "pinned": bool(wanted), "notes": notes,
        "items": [{"kind": r["kind"], "champion": r["champion"], "headline": r["headline"], "low_sample": r["low_sample"]}
                  for r in chosen],
        # A pin can outlive its advice, for example when the champion has been used since.
        "dropped": [k.replace(":", " ", 1) for k in wanted if k not in recs],
        "clashes": [f"{r['champion']} is pinned as a ban, but the plan has {ours[r['champion']]} playing it in Game {deny['game']}."
                    for r in chosen if r["kind"] == "ban" and r["champion"] in ours]
                   + [f"Picking {r['champion']} changes the plan, which has {r['taker']} on {planned[r['taker']]} in Game {deny['game']}."
                      for r in chosen if r["kind"] == "pick" and r["champion"] not in ours and planned.get(r["taker"], r["champion"]) != r["champion"]],
    }


def _plan(us: str, pools, budget, reason: str, has_plan: bool) -> dict[str, Any]:
    """Each player's planned pool: a champion per remaining game, and what is behind it."""
    if budget is None:
        return {"has_plan": has_plan, "name": "", "note": "", "players": [], "games": [], "warnings": [reason]}
    planned = {c["champion"] for p in budget["players"] for c in p["cells"] if c["state"] in ("planned", "picked")}
    players = []
    for p in budget["players"]:
        free = [o for o in p["options"] if o["champion"] not in planned
                and not all(str(g) in map(str, o["blocked"]) for g in range(budget["start"], budget["last"] + 1))]
        players.append({
            "player": p["player"], "role": p["role"], "has_pool": p["has_pool"],
            "cells": [{k: c[k] for k in ("game", "state", "champion", "tier", "open_share", "comfort")}
                      for c in p["cells"] if c["game"] >= budget["start"]],
            "backups": [{k: o[k] for k in ("champion", "tier", "games")} for o in free[:BACKUPS]],
            "more": max(0, len(free) - BACKUPS)})
    return {"has_plan": has_plan, "name": budget["name"] if has_plan else "", "note": budget["note"], "players": players,
            "games": list(range(budget["start"], budget["last"] + 1)),
            "warnings": [f"Plan no longer works. {c}" for c in budget["conflicts"]] + list(budget["notes"])}
