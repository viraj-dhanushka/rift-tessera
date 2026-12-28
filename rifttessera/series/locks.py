"""Fearless lock computation: pure functions of the locked games and the rule set."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Sequence

from .models import Game, Phase
from .rules import RuleSet


@dataclass(frozen=True)
class LockSource:
    game: int
    by_team: str
    phase: Phase


@dataclass(frozen=True)
class LockSet:
    """Champions unavailable to each team at the start of a given game."""
    before_game: int
    locked: dict[str, frozenset[str]]
    sources: dict[tuple[str, str], LockSource]  # (team, champion) -> first lock

    def locked_for(self, team: str) -> frozenset[str]:
        return self.locked.get(team, frozenset())

    def reason(self, team: str, champion: str) -> LockSource | None:
        return self.sources.get((team, champion))


def compute_locks(games: Sequence[Game], ruleset: RuleSet, teams: Iterable[str], before_game: int) -> LockSet:
    """Lock set at the start of `before_game`, from locked games numbered below it."""
    teams = tuple(teams)
    mode = ruleset.require("fearless_mode")
    carry = ruleset.require("bans_carry_over")
    locked: dict[str, set[str]] = {t: set() for t in teams}
    sources: dict[tuple[str, str], LockSource] = {}

    def add(team: str, champion: str, source: LockSource) -> None:
        if champion not in locked[team]:
            locked[team].add(champion)
            sources[(team, champion)] = source

    for g in sorted(games, key=lambda game: game.number):
        if g.number >= before_game or not g.locked:
            continue
        for a in g.actions:
            actor = g.team_on(a.side)
            src = LockSource(g.number, actor, a.phase)
            if a.phase is Phase.PICK:
                if mode == "hard_fearless":
                    for t in teams:
                        add(t, a.champion, src)
                elif mode == "soft_fearless":
                    add(actor, a.champion, src)
            elif carry:
                for t in teams:
                    add(t, a.champion, src)

    return LockSet(before_game, {t: frozenset(c) for t, c in locked.items()}, sources)


class Status(str, Enum):
    AVAILABLE = "available"
    LOCKED_US = "locked_for_us"
    LOCKED_THEM = "locked_for_them"
    LOCKED_BOTH = "locked_for_both"
    BANNED = "banned_this_game"
    PICKED = "picked_this_game"


def champion_status(locks: LockSet, game: Game | None, us: str, them: str, champion: str) -> Status:
    if game is not None:
        for a in game.actions:
            if a.champion == champion:
                return Status.PICKED if a.phase is Phase.PICK else Status.BANNED
    ours = champion in locks.locked_for(us)
    theirs = champion in locks.locked_for(them)
    if ours and theirs:
        return Status.LOCKED_BOTH
    if ours:
        return Status.LOCKED_US
    if theirs:
        return Status.LOCKED_THEM
    return Status.AVAILABLE


def describe_lock(locks: LockSet, team: str, champion: str) -> str | None:
    src = locks.reason(team, champion)
    if src is None:
        return None
    verb = "picked" if src.phase is Phase.PICK else "banned"
    return f"{team} can't pick {champion}: {src.by_team} {verb} it in Game {src.game}"
