"""Draft Room view model: everything the Draft Room screen shows, as plain JSON-ready data.

Front ends render this; they hold no draft logic of their own.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from .locks import LockSet, describe_lock
from .models import ROLES, Game, Phase, PoolEntry, Series, Side, Tier
from .rules import FIELDS, NOT_SET, RuleSet
from .service import SeriesService


def ruleset_view(rs: RuleSet) -> dict[str, Any]:
    steps = rs.phase_order if rs.phase_order != NOT_SET else ()
    return {
        "name": rs.name,
        "description": rs.description or NOT_SET,
        "fearless_mode": rs.fearless_mode,
        "bans_carry_over": rs.bans_carry_over,
        "source": rs.source,
        "effective_date": rs.effective_date,
        "steps": len(steps) if steps else NOT_SET,
        "missing_fields": rs.missing_fields(),
        "fields": list(FIELDS),
    }


def step_labels(rs: RuleSet, first: Side = Side.BLUE) -> list[dict[str, Any]]:
    """Each rule-set step with its phase block ("Ban phase 1", "Pick phase 2") and a per-side counter."""
    out = []
    block = {Phase.BAN: 0, Phase.PICK: 0}
    count = {(Phase.BAN, Side.BLUE): 0, (Phase.BAN, Side.RED): 0, (Phase.PICK, Side.BLUE): 0, (Phase.PICK, Side.RED): 0}
    prev = None
    for i, (phase, side) in enumerate(rs.steps_for(first)):
        if phase is not prev:
            block[phase] += 1
            prev = phase
        count[(phase, side)] += 1
        out.append({
            "index": i,
            "phase": phase.value,
            "side": side.value,
            "block": f"{phase.value.capitalize()} phase {block[phase]}",
            "slot": count[(phase, side)],
        })
    return out


def _game_summary(g: Game, total_steps: int) -> dict[str, Any]:
    if g.locked:
        state = "locked"
    elif len(g.actions) == total_steps:
        state = "complete"
    else:
        state = "in_progress"
    return {"number": g.number, "blue": g.blue, "red": g.red, "locked": g.locked,
            "winner": g.winner, "first": g.first.value, "state": state, "steps_done": len(g.actions)}


def _actions(g: Game) -> list[dict[str, Any]]:
    return [{"index": i, "phase": a.phase.value, "side": a.side.value, "team": g.team_on(a.side),
             "champion": a.champion, "role": a.role, "player": a.player}
            for i, a in enumerate(g.actions)]


def _grid(service: SeriesService, s: Series, g: Game | None, locks: LockSet, us: str,
          step: tuple[Phase, Side] | None) -> list[dict[str, Any]]:
    them = s.opponent_of(us)
    acting = g.team_on(step[1]) if (g is not None and step is not None and not g.locked) else None
    in_game = {a.champion: a for a in g.actions} if g is not None else {}
    out = []
    for name in sorted(service.champions.names):
        locked_us = name in locks.locked_for(us)
        locked_them = name in locks.locked_for(them)
        a = in_game.get(name)
        if a is not None:
            status = "picked_this_game" if a.phase is Phase.PICK else "banned_this_game"
        elif locked_us and locked_them:
            status = "locked_for_both"
        elif locked_us:
            status = "locked_for_us"
        elif locked_them:
            status = "locked_for_them"
        else:
            status = "available"
        notes = [t for t in (describe_lock(locks, us, name), describe_lock(locks, them, name)) if t]
        if a is not None and g is not None:
            verb = "picked" if a.phase is Phase.PICK else "banned"
            notes.insert(0, f"{name} was {verb} by {g.team_on(a.side)} in this game (Game {g.number})")
        can_place, blocked = False, None
        if acting is not None and step is not None:
            if a is not None:
                blocked = notes[0]
            elif step[0] is Phase.PICK:
                blocked = describe_lock(locks, acting, name)
            elif name in locks.locked_for(acting) and name in locks.locked_for(s.opponent_of(acting)):
                blocked = f"{name} is already unavailable to both teams; banning it has no effect"
            can_place = blocked is None
        since = [locks.sources[t, name].game for t in (us, them) if (t, name) in locks.sources]
        out.append({"champion": name, "roles": list(service.champions.roles[name]), "status": status,
                    "since_game": min(since, default=None),
                    "side": a.side.value if a is not None else None,
                    "notes": notes, "can_place": can_place, "blocked": blocked})
    return out


def _pools(s: Series, g: Game | None, locks: LockSet, pools: Mapping[str, Sequence[PoolEntry]]) -> list[dict[str, Any]]:
    in_game: dict[str, tuple[Phase, str]] = {}
    if g is not None:
        for a in g.actions:
            in_game[a.champion] = (a.phase, g.team_on(a.side))
    out = []
    for team in s.team_names:
        entries = list(pools.get(team, ()))
        players = []
        for p in s.team(team).players:
            mine = [e for e in entries if e.player == p.name]
            tiers: dict[str, list[dict[str, Any]]] = {t.value: [] for t in Tier}
            for e in sorted(mine, key=lambda e: e.champion):
                why = describe_lock(locks, team, e.champion)
                hit = in_game.get(e.champion)
                if why:
                    state = "locked"
                elif hit and hit[0] is Phase.BAN:
                    state, why = "banned", f"banned by {hit[1]} this game"
                elif hit and hit[1] == team:
                    state, why = "picked", "picked by this team this game"
                elif hit:
                    state, why = "taken", f"picked by {hit[1]} this game"
                else:
                    state = "available"
                tiers[e.tier.value].append({"champion": e.champion, "state": state, "why": why, "source": e.source})
            left = {t: sum(1 for c in cs if c["state"] == "available") for t, cs in tiers.items()}
            players.append({"player": p.name, "role": p.role, "has_pool": bool(mine), "tiers": tiers, "left": left})
        sources = sorted({e.source for e in entries})
        out.append({"team": team, "has_pool": bool(entries), "sources": sources, "players": players})
    return out


def draft_view(service: SeriesService, series_id: str, game_no: int | None, us: str,
               pools: Mapping[str, Sequence[PoolEntry]]) -> dict[str, Any]:
    s = service.get(series_id)
    rs = service.ruleset(series_id)
    if us not in s.team_names:
        raise KeyError(us)
    total = len(rs.steps)
    if s.games:
        number = game_no if game_no is not None else s.games[-1].number
        g = s.game(number)
    else:
        number = 1
        g = None
    locks = service.locks(series_id, number)
    step = service.next_step(series_id, number) if g is not None else None
    labels = step_labels(rs, g.first if g is not None else Side.BLUE)
    current = None
    if g is not None and step is not None and not g.locked:
        lab = labels[len(g.actions)]
        team = g.team_on(step[1])
        filled = {a.role for a in g.picks(team) if a.role}
        current = {**lab, "team": team, "open_roles": [r for r in ROLES if r not in filled]}

    wins = service.wins(series_id)
    need = s.max_games // 2 + 1
    decided = next((t for t, w in wins.items() if w >= need), None)
    last = s.games[-1] if s.games else None
    can_start = (last is None or last.locked) and len(s.games) < s.max_games and decided is None
    suggested_blue = s.team_a.name
    if last is not None and last.winner:
        suggested_blue = s.opponent_of(last.winner)  # a common convention: the loser chooses side
    return {
        "series": {
            "id": s.id, "format": s.format, "max_games": s.max_games, "mode": s.mode,
            "teams": list(s.team_names), "us": us, "them": s.opponent_of(us),
            "players": {t: [{"name": p.name, "role": p.role} for p in s.team(t).players] for t in s.team_names},
            "wins": wins, "decided": decided,
        },
        "ruleset": ruleset_view(rs),
        "steps": labels,
        "games": [_game_summary(x, total) for x in s.games],
        "game": None if g is None else {**_game_summary(g, total), "actions": _actions(g),
                                           "can_redo": service.can_redo(series_id, g.number)},
        "viewing": number,
        "current_step": current,
        "can_start_game": can_start,
        "next_game": len(s.games) + 1 if can_start else None,
        "suggested_blue": suggested_blue,
        "grid": _grid(service, s, g, locks, us, step),
        "locked_count": {t: len(locks.locked_for(t)) for t in s.team_names},
        "pools": _pools(s, g, locks, pools),
        "conflicts": [{"game": c.game, "team": c.team, "champion": c.champion, "text": c.text}
                      for c in service.conflicts(series_id)],
        "champions": {"version": service.champions.version, "patch": service.champions.patch,
                      "count": len(service.champions.names)},
    }
