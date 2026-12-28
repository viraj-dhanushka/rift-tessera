"""F8 Macro Context Cards: how a team's early game goes when it plays a champion.

Each figure is shown for the games with the champion and for the team's other games, with the number of
games behind it. A card shows what happened in those games; it does not show that the champion caused it.
"""
from __future__ import annotations

import math
import statistics
from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterable

from rifttessera.series.models import EarlyGame, EarlyGames, MatchRecord

from .common import DEFAULT_MIN_SAMPLE, Filter, Rate, TeamGame, team_games

CLEAR = 0.05  # chance of naming a difference that is not real, shared over all the rates compared on one card
NOT_AVAILABLE = (
    ("Full jungle route", "the match data does not record which jungle camps are taken, so only the start is shown"),
)


@dataclass(frozen=True)
class Row:
    key: str
    group: str
    label: str
    said: str  # how the summary line puts it: "<team> <said> in 8/11 games with Vi"
    value: Any  # EarlyGame -> bool | None for a rate, int | None for a median


def _is(name: str, wanted: str):
    def value(e: EarlyGame) -> bool | None:
        got = getattr(e, name)
        return None if got is None else got == wanted
    return value


def _ahead(name: str):
    def value(e: EarlyGame) -> bool | None:
        lead = getattr(e, name)
        return None if lead is None else lead > 0
    return value


def _raw(name: str):
    return lambda e: getattr(e, name)


START, OBJECTIVE, FIGHT, GOLD = "Jungle start", "Their first objective", "First to get", "Gold"
RATES = (
    Row("start_top", START, "Top half", "started the jungle in the top half", _is("jungle_start", "top")),
    Row("start_bottom", START, "Bottom half", "started the jungle in the bottom half", _is("jungle_start", "bottom")),
    Row("start_enemy", START, "Opponent's jungle", "started in the opponent's jungle", _is("jungle_start", "enemy")),
    Row("obj_dragon", OBJECTIVE, "Dragon", "took a dragon as their first objective", _is("objective", "dragon")),
    Row("obj_grubs", OBJECTIVE, "Void grubs", "took void grubs as their first objective", _is("objective", "void grubs")),
    Row("obj_herald", OBJECTIVE, "Rift Herald", "took the Rift Herald as their first objective", _is("objective", "Rift Herald")),
    Row("first_blood", FIGHT, "First blood", "got first blood", _raw("first_blood")),
    Row("first_dragon", FIGHT, "First dragon of the game", "took the first dragon of the game", _raw("first_dragon")),
    Row("ahead_10", GOLD, "Ahead at 10 minutes", "were ahead in gold at 10 minutes", _ahead("gold_10")),
    Row("ahead_15", GOLD, "Ahead at 15 minutes", "were ahead in gold at 15 minutes", _ahead("gold_15")),
)
MEDIANS = (
    Row("objective_at", OBJECTIVE, "Usual time", "", _raw("objective_at")),
    Row("gold_10", GOLD, "Usual lead at 10 minutes", "", _raw("gold_10")),
    Row("gold_15", GOLD, "Usual lead at 15 minutes", "", _raw("gold_15")),
)
ORDER = ("start_top", "start_bottom", "start_enemy", "obj_dragon", "obj_grubs", "obj_herald", "objective_at",
         "first_blood", "first_dragon", "ahead_10", "gold_10", "ahead_15", "gold_15")


def chance_of_gap(a: Rate, b: Rate) -> float:
    """Fisher's exact test, two-sided: how likely a gap at least this unusual is if both rates are really the same."""
    n, hits = a.total + b.total, a.count + b.count
    def p(x: int) -> float:
        return math.comb(a.total, x) * math.comb(b.total, hits - x) / math.comb(n, hits)
    seen = p(a.count)
    return min(1.0, sum(q for x in range(max(0, hits - b.total), min(a.total, hits) + 1) if (q := p(x)) <= seen * (1 + 1e-9)))


def _rate(row: Row, games: list[EarlyGame]) -> Rate:
    known = [v for e in games if (v := row.value(e)) is not None]
    return Rate(sum(known), len(known))


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def _median(row: Row, games: list[EarlyGame], min_sample: int) -> dict[str, Any] | None:
    known = [v for e in games if (v := row.value(e)) is not None]
    if not known:
        return None
    mid = round(statistics.median(known))
    text = _clock(mid) if row.key == "objective_at" else f"{mid:+,}" if mid else "0"
    return {"text": text, "value": mid, "total": len(known), "low": len(known) < min_sample}


def _rate_view(r: Rate, min_sample: int) -> dict[str, Any] | None:
    if not r.total:
        return None
    return {"count": r.count, "total": r.total, "unit": r.unit, "value": r.value, "low": r.low_sample(min_sample), "text": str(r)}


def macro_view(matches: Iterable[MatchRecord], early: EarlyGames, team: str, champion: str | None = None,
               flt: Filter | None = None, min_sample: int = DEFAULT_MIN_SAMPLE) -> dict[str, Any]:
    """One card. Without a champion: the team's early game in all the games that match the filter."""
    played = team_games(matches, team, flt)
    picks = {id(tg): next((a for a in tg.game.picks(team) if a.champion == champion), None) for tg in played}
    chosen = [tg for tg in played if champion is None or picks[id(tg)]]
    others = [tg for tg in played if champion is not None and not picks[id(tg)]]

    def facts(games: list[TeamGame]) -> list[EarlyGame]:
        return [e for tg in games if (e := early.get((tg.match.id, tg.game.number, team)))]

    here, rest = facts(chosen), facts(others)
    rows: dict[str, dict[str, Any]] = {}
    gaps = []
    for row in RATES:
        a, b = _rate(row, here), _rate(row, rest)
        rows[row.key] = {"key": row.key, "group": row.group, "label": row.label, "kind": "rate",
                         "here": _rate_view(a, min_sample), "rest": _rate_view(b, min_sample)}
        if not a.low_sample(min_sample) and not b.low_sample(min_sample):
            gaps.append((chance_of_gap(a, b), row, a, b))
    for row in MEDIANS:
        rows[row.key] = {"key": row.key, "group": row.group, "label": row.label, "kind": "median",
                         "here": _median(row, here, min_sample), "rest": _median(row, rest, min_sample)}
    best: dict[str, tuple] = {}  # the clearest difference of each group: "top half" and "bottom half" say the same thing
    for gap in sorted((g for g in gaps if g[0] < CLEAR / len(gaps)), key=lambda g: (g[0], ORDER.index(g[1].key))):
        best.setdefault(gap[1].group, gap)

    groups: list[dict[str, Any]] = []
    missing = [{"label": label, "reason": reason} for label, reason in NOT_AVAILABLE]
    for key in ORDER:
        r = rows[key]
        if r["here"] is None and r["rest"] is None:
            missing.append({"label": f"{r['group']}: {r['label'].lower()}", "reason": "not recorded for these games"})
            continue
        if not groups or groups[-1]["title"] != r["group"]:
            groups.append({"title": r["group"], "rows": []})
        groups[-1]["rows"].append(r)

    low = len(here) < min_sample
    if champion is None:
        summary = []
    elif not here:
        summary = [f"{team} did not play {champion} in these games."]
    elif low:
        summary = [f"Only {len(here)} game{'' if len(here) == 1 else 's'} with {champion}: too few to say how they usually play it."]
    elif not gaps:
        n = len(rest)
        summary = [f"{team} played {champion} in all of these games, so there is nothing to compare with." if not n else
                   f"Only {n} other game{'' if n == 1 else 's'}: too few to compare with."]
    elif best:
        summary = [f"{team} {row.said} in {a} with {champion}, and in {b} without." for _, row, a, b in list(best.values())[:2]]
        summary.append("Worth watching in their recordings, but it could still be chance.")
    else:
        summary = [f"No clear difference from their games without {champion}."]
    roles = Counter(a.role for a in picks.values() if a and a.role)
    return {
        "team": team, "champion": champion, "min_sample": min_sample, "games": len(chosen), "other_games": len(others),
        "wins": _rate_view(Rate(sum(tg.game.winner == team for tg in chosen), len(chosen)), min_sample),
        "roles": [{"role": r, "count": c} for r, c in sorted(roles.items(), key=lambda x: (-x[1], x[0]))],
        "summary": summary, "low": low, "groups": groups, "not_available": missing,
        "from_games": [_game(tg, early.get((tg.match.id, tg.game.number, team))) for tg in reversed(chosen)],
        "picks": _most_picked(played, team),
    }


def _game(tg: TeamGame, e: EarlyGame | None) -> dict[str, Any]:
    objective = e.objective if e else None
    if e and e.objective_at is not None:
        objective = f"{objective} {_clock(e.objective_at)}"
    return {"series": tg.match.id, "source": tg.match.source, "date": tg.match.date, "patch": tg.match.patch,
            "game": tg.game.number, "opponent": tg.opponent, "side": tg.side.value, "won": tg.game.winner == tg.team,
            "objective": objective,
            "gold_15": f"{e.gold_15:+,}" if e and e.gold_15 is not None else None}


def _most_picked(played: list[TeamGame], team: str, limit: int = 12) -> list[dict[str, Any]]:
    counts = Counter(a.champion for tg in played for a in tg.game.picks(team))
    return [{"champion": c, "games": n} for c, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:limit]]
