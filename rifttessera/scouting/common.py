"""Shared scouting pieces: evidence-carrying rates, game filtering, draft rotations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Iterator

from rifttessera.series.models import DraftAction, Game, MatchRecord, Phase, Side

DEFAULT_MIN_SAMPLE = 5


@dataclass(frozen=True)
class Rate:
    """A count out of a total, always shown together ("7/10 games")."""
    count: int
    total: int
    unit: str = "games"

    @property
    def value(self) -> float | None:
        return self.count / self.total if self.total else None

    def low_sample(self, min_sample: int) -> bool:
        return self.total < min_sample

    def __str__(self) -> str:
        return f"{self.count}/{self.total} {self.unit}"


@dataclass(frozen=True)
class Filter:
    patches: tuple[str, ...] | None = None
    since: str | None = None  # ISO date, inclusive
    until: str | None = None

    def keep(self, m: MatchRecord) -> bool:
        if self.patches is not None and m.patch not in self.patches:
            return False
        if self.since and m.date < self.since:
            return False
        if self.until and m.date > self.until:
            return False
        return True


@dataclass(frozen=True)
class TeamGame:
    match: MatchRecord
    game: Game
    team: str
    opponent: str
    side: Side


def team_games(matches: Iterable[MatchRecord], team: str, flt: Filter | None = None) -> list[TeamGame]:
    flt = flt or Filter()
    out = []
    for m in sorted(matches, key=lambda match: (match.date, match.id)):
        if team not in m.team_names or not flt.keep(m):
            continue
        opp = m.team_b.name if m.team_a.name == team else m.team_a.name
        for g in m.games:
            out.append(TeamGame(m, g, team, opp, g.side_of(team)))
    return out


@dataclass(frozen=True)
class Placed:
    """A draft action with its position: overall order (1-based) and rotation (1 or 2)."""
    action: DraftAction
    order: int
    rotation: int


def placed_actions(game: Game) -> Iterator[Placed]:
    """Ban rotation 1 is every ban before the first pick; pick rotation 1 is every pick before
    the second ban rotation. Derived from the recorded order, so it works for any draft format."""
    seen_pick = False
    in_second_bans = False
    for i, a in enumerate(game.actions, start=1):
        if a.phase is Phase.PICK:
            seen_pick = True
            rotation = 2 if in_second_bans else 1
        else:
            if seen_pick:
                in_second_bans = True
            rotation = 2 if in_second_bans else 1
        yield Placed(a, i, rotation)


def sources(games: Iterable[TeamGame]) -> list[str]:
    seen = []
    for tg in games:
        key = f"{tg.match.source}:{tg.match.id}"
        if key not in seen:
            seen.append(key)
    return seen
