"""How often a champion is picked when it is open: not locked by Fearless and not banned.

This is what a ban needs to know. Counting picks over all games instead makes a champion that is
usually banned or already used look unpopular. A team's own recent record is short, so the estimate
leans on what all teams did lately, and moves towards the team's own habit as its games add up.

The settings were chosen on GRID matches before February 2026 (see docs/METHODOLOGY.md).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from rifttessera.series.locks import compute_locks
from rifttessera.series.models import Game, MatchRecord
from rifttessera.series.rules import builtin_ruleset

from .common import Filter, Rate

TEAM_GAMES = 15        # the team's latest games
ALL_GAMES = 75         # the latest games of all teams; each gives two chances to pick, one per team
TEAM_PRIOR = 20        # all teams' habit counts as much as this many of the team's own games
CHAMPION_PRIOR = 20    # a champion rarely open is pulled towards the usual rate by this many chances
USUAL_RATE = 0.06      # roughly 10 picks from about 170 champions


@dataclass(frozen=True)
class OpenPicks:
    team: str
    team_games: int
    all_games: int
    own: Mapping[str, Rate]   # the team's picks out of its games with the champion open
    everyone: Mapping[str, Rate]  # all teams' picks out of their chances

    def everyone_estimate(self, champion: str) -> float:
        r = self.everyone.get(champion, Rate(0, 0, "chances"))
        return (r.count + USUAL_RATE * CHAMPION_PRIOR) / (r.total + CHAMPION_PRIOR)

    def estimate(self, champion: str) -> float:
        """Estimated chance that the team picks this champion if it is left open."""
        r = self.own.get(champion, Rate(0, 0))
        return (r.count + TEAM_PRIOR * self.everyone_estimate(champion)) / (r.total + TEAM_PRIOR)


def _count(games: Sequence[tuple[MatchRecord, Game]], team: str | None, unit: str) -> dict[str, Rate]:
    picked: Counter[str] = Counter()
    shut: Counter[str] = Counter()
    chances = 0
    for m, g in games:
        locks = compute_locks(m.games, builtin_ruleset(m.ruleset_name), m.team_names, g.number)
        banned = {a.champion for a in g.bans()}
        for t in (g.blue, g.red):
            if team is None or t == team:
                chances += 1
                picked.update({a.champion for a in g.picks(t)})
                shut.update(banned | locks.locked_for(t))
    return {c: Rate(picked[c], chances - shut[c], unit) for c in sorted(set(picked) | set(shut)) if chances > shut[c]}


def open_picks(matches: Iterable[MatchRecord], team: str, flt: Filter | None = None) -> OpenPicks:
    flt = flt or Filter()
    games = [(m, g) for m in sorted(matches, key=lambda x: (x.date, x.id)) if flt.keep(m)
             for g in sorted(m.games, key=lambda x: x.number)]
    own = [(m, g) for m, g in games if team in (g.blue, g.red)][-TEAM_GAMES:]
    recent = games[-ALL_GAMES:]
    return OpenPicks(team, len(own), len(recent), _count(own, team, "games"), _count(recent, None, "chances"))
