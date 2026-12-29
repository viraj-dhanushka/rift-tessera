"""F9 Self-Scout: how predictable is each role's pick?

Before each pick we make the guess a rival could have made: the two champions this team picked most in
that role lately, leaving out any it can no longer pick. The score is how often the real pick was one
of them. Every guess uses only what was known then: earlier days, and earlier games of the same series.
A score measured on the games it was built from would flatter teams with few games, so we never do that.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property
from typing import Iterable, Sequence

from rifttessera.series.locks import compute_locks
from rifttessera.series.models import ROLES, MatchRecord
from rifttessera.series.rules import builtin_ruleset

from .common import DEFAULT_MIN_SAMPLE, Filter, Rate, TeamGame, team_games
from .macro import CLEAR, chance_of_gap

GUESSES = 2   # champions a rival prepares for, per role
LATELY = 20   # the team's latest picks in the role that the guess is based on
RULE = (f"Each time, we guess the {GUESSES} champions the team picked most in that role over its last {LATELY} picks, "
        "leaving out any already used in the series, banned or picked. The score is how often the real pick was one of them. "
        "Each guess uses only earlier games")


@dataclass(frozen=True)
class RoleScore:
    role: str
    team: Rate       # guesses that were right, out of picks we could guess
    others: Rate     # the same for all other teams together
    compared: bool   # both have enough picks to compare
    clear: bool      # a gap this big to the other teams would rarely happen by chance
    expect: tuple[tuple[str, Rate], ...]  # what a rival would expect at the start of the next series


@dataclass(frozen=True)
class Predictability:
    team: str
    min_sample: int
    roles: tuple[RoleScore, ...]

    @cached_property
    def overall(self) -> Rate:
        return _sum(r.team for r in self.roles)

    @cached_property
    def others(self) -> Rate:
        return _sum(r.others for r in self.roles)

    @property
    def summary(self) -> str:
        left_out = [r.role for r in self.roles if not r.compared]
        if len(left_out) == len(self.roles):
            return f"Too few games to tell how predictable {self.team} are."
        rest = f" Too few games to compare: {', '.join(left_out)}." if left_out else ""
        found = [r for r in self.roles if r.clear]
        if not found:
            return f"No role of {self.team} is clearly easier or harder to guess than other teams' players in that role.{rest}"
        return " ".join(f"{self.team}'s {r.role} picks are {'easier' if (r.team.value or 0) > (r.others.value or 0) else 'harder'} "
                        f"to guess than other teams': {r.team}, against {r.others}." for r in found) + rest


def _sum(rates: Iterable[Rate]) -> Rate:
    rates = list(rates)
    return Rate(sum(r.count for r in rates), sum(r.total for r in rates), "picks")


def _ranked(recent: Sequence[str]) -> list[str]:
    """Most picked first; a tie goes to the champion picked most recently."""
    counts = Counter(recent)
    last = {c: i for i, c in enumerate(recent)}
    return sorted(counts, key=lambda c: (-counts[c], -last[c]))


def role_hits(games: Sequence[TeamGame], min_sample: int) -> tuple[dict[str, Rate], dict[str, list[str]]]:
    """Per role: right guesses out of picks with at least `min_sample` earlier ones, and every pick in order.
    `games` is one team's games in date order."""
    past: dict[str, list[str]] = defaultdict(list)
    waiting: list[tuple[str, str, str, str]] = []  # (date, series, role, champion): not known to other series of that day
    right, asked = Counter(), Counter()
    for tg in games:
        day, sid = tg.match.date, tg.match.id
        for _, _, role, champion in [w for w in waiting if w[0] < day]:
            past[role].append(champion)
        waiting = [w for w in waiting if w[0] >= day]
        locked = compute_locks(tg.match.games, builtin_ruleset(tg.match.ruleset_name), tg.match.team_names,
                               tg.game.number).locked_for(tg.team)
        gone = set(locked)
        ours = tg.game.picks(tg.team)
        for a in tg.game.actions:
            role = a.role
            if role and a in ours:
                known = past[role] + [w[3] for w in waiting if w[1] == sid and w[2] == role]
                if len(known) >= min_sample:
                    open_now = [c for c in _ranked(known[-LATELY:]) if c not in gone]
                    asked[role] += 1
                    right[role] += a.champion in open_now[:GUESSES]
            gone.add(a.champion)
        for a in ours:
            if a.role:
                waiting.append((day, sid, a.role, a.champion))
    for _, _, role, champion in waiting:
        past[role].append(champion)
    return {r: Rate(right[r], asked[r], "picks") for r in ROLES}, past


def everyone_hits(matches: Iterable[MatchRecord], flt: Filter | None = None,
                  min_sample: int = DEFAULT_MIN_SAMPLE) -> dict[str, Rate]:
    """The same score for all teams together, to compare one team with."""
    by_team: dict[str, list[MatchRecord]] = defaultdict(list)
    for m in matches:
        for t in m.team_names:
            by_team[t].append(m)
    each = [role_hits(team_games(ms, t, flt), min_sample)[0] for t, ms in by_team.items()]
    return {r: _sum(x[r] for x in each) for r in ROLES}


def predictability(matches: Iterable[MatchRecord], team: str, flt: Filter | None = None,
                   min_sample: int = DEFAULT_MIN_SAMPLE, everyone: dict[str, Rate] | None = None) -> Predictability:
    """`everyone`: pass `everyone_hits` for the same games if it is already worked out."""
    matches = list(matches)
    hits, picks = role_hits(team_games(matches, team, flt), min_sample)
    everyone = everyone if everyone is not None else everyone_hits(matches, flt, min_sample)
    out = []
    for role in ROLES:
        recent = picks.get(role, [])[-LATELY:]
        counts = Counter(recent)
        ours, everybody = hits[role], everyone[role]
        others = Rate(everybody.count - ours.count, everybody.total - ours.total, "picks")
        # Five roles are compared, so the chance of a false alarm is shared between them.
        compared = not (ours.low_sample(min_sample) or others.low_sample(min_sample))
        clear = compared and chance_of_gap(ours, others) < CLEAR / len(ROLES)
        out.append(RoleScore(role, ours, others, compared, clear,
                             tuple((c, Rate(counts[c], len(recent), "picks")) for c in _ranked(recent)[:GUESSES])))
    return Predictability(team, min_sample, tuple(out))
