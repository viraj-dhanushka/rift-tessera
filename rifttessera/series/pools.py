"""Player pools and what remains of them under the series locks."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from rifttessera.data.champions import ChampionList

from .models import PoolEntry, Tier


@dataclass(frozen=True)
class Problem:
    player: str
    champion: str
    kind: str  # unmatched_champion | win_rate_without_games
    text: str


def validate_entry(entry: PoolEntry, champions: ChampionList) -> list[Problem]:
    problems = []
    if entry.champion not in champions:
        problems.append(Problem(entry.player, entry.champion, "unmatched_champion",
                                f"{entry.champion!r} is not in the champion list (version {champions.version})"))
    if entry.win_rate is not None and not entry.games:
        problems.append(Problem(entry.player, entry.champion, "win_rate_without_games",
                                "a win rate needs the number of games behind it"))
    return problems


def remaining_pool(entries: Iterable[PoolEntry], player: str, locked: frozenset[str]) -> dict[Tier, list[PoolEntry]]:
    """A player's pool minus the champions locked for their team, grouped by tier."""
    out: dict[Tier, list[PoolEntry]] = {t: [] for t in Tier}
    for e in entries:
        if e.player == player and e.champion not in locked:
            out[e.tier].append(e)
    for t in out:
        out[t].sort(key=lambda entry: entry.champion)
    return out


def pool_by_player(entries: Iterable[PoolEntry]) -> dict[str, list[PoolEntry]]:
    out: dict[str, list[PoolEntry]] = {}
    for e in entries:
        out.setdefault(e.player, []).append(e)
    return out
