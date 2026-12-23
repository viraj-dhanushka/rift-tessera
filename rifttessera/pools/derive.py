"""Player pools derived from match history (used for GRID data, where nobody typed a pool in).

The rule is deliberately simple so a coach can check it by hand: look at the player's most
recent games and count how often each champion was picked.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Sequence

from rifttessera.series.models import PoolEntry, Tier


@dataclass(frozen=True)
class PoolRule:
    window: int = 60       # the player's most recent games that count
    comfort_min: int = 4   # picked at least this often: comfort
    playable_min: int = 2  # picked at least this often: playable; fewer is emergency

    def tier(self, games: int) -> Tier:
        if games >= self.comfort_min:
            return Tier.COMFORT
        return Tier.PLAYABLE if games >= self.playable_min else Tier.EMERGENCY

    def __str__(self) -> str:
        return (f"last {self.window} games: comfort is {self.comfort_min} or more picks, "
                f"playable {self.playable_min} to {self.comfort_min - 1}, emergency 1")


DEFAULT_RULE = PoolRule()


def derive_tiers(champions: Sequence[str], rule: PoolRule = DEFAULT_RULE) -> dict[str, Tier]:
    """Champion -> tier from a player's picks, oldest first."""
    return {c: rule.tier(n) for c, n in Counter(champions[-rule.window:]).items()}


def derive_entries(player: str, picks: Sequence[tuple[str, bool]], rule: PoolRule = DEFAULT_RULE) -> tuple[PoolEntry, ...]:
    """Pool entries with games and win rate from (champion, won) picks, oldest first."""
    recent = picks[-rule.window:]
    games, wins = Counter(c for c, _ in recent), Counter(c for c, won in recent if won)
    return tuple(PoolEntry(player, c, rule.tier(n), games=n, win_rate=round(wins[c] / n, 3),
                           note=f"{n} of the last {len(recent)} games", source="derived")
                 for c, n in sorted(games.items(), key=lambda x: (-x[1], x[0])))
