"""F2 Fearless Shift Map: how a team's draft changes from Game 1 to Game 5 of a Fearless series."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable

from rifttessera.series.locks import compute_locks
from rifttessera.series.models import ROLES, MatchRecord
from rifttessera.series.rules import RuleSetError, builtin_ruleset

from .common import DEFAULT_MIN_SAMPLE, Filter, Rate, TeamGame, team_games


@dataclass(frozen=True)
class GameColumn:
    number: int
    games: int
    low_sample: bool
    picks: tuple[tuple[str, Rate], ...]
    bans: tuple[tuple[str, Rate], ...]


@dataclass(frozen=True)
class SavedPick:
    champion: str
    role: str | None
    early: Rate  # Games 1 and 2
    late: Rate   # Games 3 to 5


@dataclass(frozen=True)
class Fallback:
    role: str
    primary: str
    primary_rate: Rate  # how often the team plays its primary in this role when it is available
    unavailable: int    # games where the primary was locked or banned before the team's pick
    replacements: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class SavedRule:
    early_max: float
    late_min: float

    def __str__(self) -> str:
        return (f"picked in at most {self.early_max:.0%} of Games 1-2 and at least "
                f"{self.late_min:.0%} of Games 3-5")


@dataclass(frozen=True)
class ShiftMap:
    team: str
    series: int
    excluded_series: int  # not played under a Fearless rule set
    min_sample: int
    columns: tuple[GameColumn, ...]
    saved_rule: SavedRule
    saved_for_later: tuple[SavedPick, ...]
    fallbacks: tuple[Fallback, ...]
    summary: tuple[str, ...]


def _is_fearless(name: str) -> bool:
    try:
        return builtin_ruleset(name).is_fearless
    except RuleSetError:
        return False


def shift_map(matches: Iterable[MatchRecord], team: str, flt: Filter | None = None,
              min_sample: int = DEFAULT_MIN_SAMPLE, rule: SavedRule = SavedRule(0.10, 0.25),
              top_n: int = 8) -> ShiftMap:
    matches = list(matches)
    fearless = [m for m in matches if _is_fearless(m.ruleset_name)]
    excluded = len({m.id for m in matches if team in m.team_names and m not in fearless})
    tgs = team_games(fearless, team, flt)

    columns = []
    for n in range(1, 6):
        col = [tg for tg in tgs if tg.game.number == n]
        picks, bans = Counter(), Counter()
        for tg in col:
            picks.update({a.champion for a in tg.game.picks(team)})
            bans.update({a.champion for a in tg.game.bans(team)})
        columns.append(GameColumn(
            n, len(col), len(col) < min_sample,
            tuple((c, Rate(k, len(col))) for c, k in sorted(picks.items(), key=lambda x: (-x[1], x[0]))[:top_n]),
            tuple((c, Rate(k, len(col))) for c, k in sorted(bans.items(), key=lambda x: (-x[1], x[0]))[:top_n]),
        ))

    saved = _saved(tgs, team, rule, min_sample)
    fallbacks = _fallbacks(fearless, tgs, team)
    summary = _summary(saved, fallbacks, rule)
    return ShiftMap(team, len({tg.match.id for tg in tgs}), excluded, min_sample, tuple(columns),
                    rule, saved, fallbacks, summary)


def _saved(tgs: list[TeamGame], team: str, rule: SavedRule, min_sample: int) -> tuple[SavedPick, ...]:
    early = [tg for tg in tgs if tg.game.number <= 2]
    late = [tg for tg in tgs if tg.game.number >= 3]
    if len(late) < min_sample or not early:
        return ()
    e_count, l_count = Counter(), Counter()
    roles: dict[str, Counter] = defaultdict(Counter)
    for tg in tgs:
        for a in tg.game.picks(team):
            (e_count if tg.game.number <= 2 else l_count)[a.champion] += 1
            if a.role:
                roles[a.champion][a.role] += 1
    out = []
    for c, k in l_count.items():
        e = Rate(e_count[c], len(early))
        l = Rate(k, len(late))
        if e.value <= rule.early_max and l.value >= rule.late_min:
            role = roles[c].most_common(1)[0][0] if roles[c] else None
            out.append(SavedPick(c, role, e, l))
    return tuple(sorted(out, key=lambda s: (-s.late.count, s.champion)))


def _fallbacks(fearless: list[MatchRecord], tgs: list[TeamGame], team: str) -> tuple[Fallback, ...]:
    by_role: dict[str, Counter] = defaultdict(Counter)
    for tg in tgs:
        for a in tg.game.picks(team):
            if a.role:
                by_role[a.role][a.champion] += 1
    out = []
    for role in ROLES:
        if not by_role[role]:
            continue
        primary = by_role[role].most_common(1)[0][0]
        played = available = unavailable = 0
        repl = Counter()
        for tg in tgs:
            rs = builtin_ruleset(tg.match.ruleset_name)
            locks = compute_locks(tg.match.games, rs, tg.match.team_names, tg.game.number)
            pick = next((a for a in tg.game.picks(team) if a.role == role), None)
            if pick is None:
                continue
            before = tg.game.actions[:tg.game.actions.index(pick)]
            gone = primary in locks.locked_for(team) or any(a.champion == primary for a in before)
            if gone:
                unavailable += 1
                repl[pick.champion] += 1
            else:
                available += 1
                played += pick.champion == primary
        out.append(Fallback(role, primary, Rate(played, available), unavailable,
                            tuple(sorted(repl.items(), key=lambda x: (-x[1], x[0])))))
    return tuple(out)


def _summary(saved, fallbacks, rule) -> tuple[str, ...]:
    lines = []
    for s in saved[:3]:
        role = f" ({s.role})" if s.role else ""
        lines.append(f"Saves {s.champion}{role} for late games: {s.early} in Games 1-2, {s.late} in Games 3-5")
    for f in fallbacks:
        if f.unavailable >= 2 and f.replacements:
            top, k = f.replacements[0]
            lines.append(f"When {f.primary} ({f.role}) is gone, they turn to {top}: {k} of {f.unavailable} games")
    return tuple(lines)
