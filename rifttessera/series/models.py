"""Immutable domain models for a draft series."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum

ROLES: tuple[str, ...] = ("top", "jungle", "mid", "bot", "support")


class Phase(str, Enum):
    BAN = "ban"
    PICK = "pick"


class Side(str, Enum):
    BLUE = "blue"
    RED = "red"

    @property
    def other(self) -> "Side":
        return Side.RED if self is Side.BLUE else Side.BLUE


class Tier(str, Enum):
    COMFORT = "comfort"
    PLAYABLE = "playable"
    EMERGENCY = "emergency"


FORMAT_GAMES = {"bo1": 1, "bo3": 3, "bo5": 5}


@dataclass(frozen=True)
class Player:
    name: str
    role: str


@dataclass(frozen=True)
class Team:
    name: str
    players: tuple[Player, ...] = ()

    def player_for(self, role: str) -> Player | None:
        return next((p for p in self.players if p.role == role), None)

    def player_name(self, role: str | None) -> str | None:
        """The name of the player in this role, or None if the role or its player is not known."""
        player = self.player_for(role) if role else None
        return player.name if player else None


@dataclass(frozen=True)
class DraftAction:
    phase: Phase
    side: Side
    champion: str
    role: str | None = None
    player: str | None = None


@dataclass(frozen=True)
class Game:
    number: int
    blue: str
    red: str
    actions: tuple[DraftAction, ...] = ()
    locked: bool = False
    winner: str | None = None
    first: Side = Side.BLUE  # the side that starts the draft (since 2026, not always blue)

    def team_on(self, side: Side) -> str:
        return self.blue if side is Side.BLUE else self.red

    def side_of(self, team: str) -> Side:
        if team == self.blue:
            return Side.BLUE
        if team == self.red:
            return Side.RED
        raise ValueError(f"{team!r} does not play in game {self.number}")

    def picks(self, team: str | None = None) -> tuple[DraftAction, ...]:
        return tuple(
            a for a in self.actions
            if a.phase is Phase.PICK and (team is None or self.team_on(a.side) == team)
        )

    def bans(self, team: str | None = None) -> tuple[DraftAction, ...]:
        return tuple(
            a for a in self.actions
            if a.phase is Phase.BAN and (team is None or self.team_on(a.side) == team)
        )

    @property
    def champions(self) -> frozenset[str]:
        return frozenset(a.champion for a in self.actions)


@dataclass(frozen=True)
class Series:
    id: str
    format: str
    ruleset_name: str
    team_a: Team
    team_b: Team
    games: tuple[Game, ...] = ()
    mode: str = "live"  # live | plan

    @property
    def max_games(self) -> int:
        return FORMAT_GAMES[self.format]

    @property
    def team_names(self) -> tuple[str, str]:
        return self.team_a.name, self.team_b.name

    def team(self, name: str) -> Team:
        for t in (self.team_a, self.team_b):
            if t.name == name:
                return t
        raise KeyError(name)

    def opponent_of(self, name: str) -> str:
        a, b = self.team_names
        if name == a:
            return b
        if name == b:
            return a
        raise KeyError(name)

    def game(self, number: int) -> Game:
        for g in self.games:
            if g.number == number:
                return g
        raise KeyError(f"game {number}")

    def with_game(self, game: Game) -> "Series":
        games = tuple(game if g.number == game.number else g for g in self.games)
        if all(g.number != game.number for g in self.games):
            games = self.games + (game,)
        return replace(self, games=games)


@dataclass(frozen=True)
class PoolEntry:
    player: str
    champion: str
    tier: Tier
    games: int | None = None
    win_rate: float | None = None
    note: str = ""
    source: str = "manual"  # manual | import | derived | generated


@dataclass(frozen=True)
class MatchRecord:
    """A played (or generated) series used for scouting."""
    id: str
    source: str  # "generated" or a data source name
    date: str  # ISO date
    patch: str
    format: str
    ruleset_name: str
    team_a: Team
    team_b: Team
    games: tuple[Game, ...] = field(default_factory=tuple)

    @property
    def team_names(self) -> tuple[str, str]:
        return self.team_a.name, self.team_b.name


@dataclass(frozen=True)
class EarlyGame:
    """How one team's early game went (F8). None means the data does not say. Times are game-clock seconds.

    Kept apart from Game so that nothing a draft or the win model reads can see what happened after the draft."""
    first_blood: bool | None = None      # this team got the first kill
    objective: str | None = None         # this team's first of OBJECTIVES, or "none" if it took none
    objective_at: int | None = None
    first_dragon: bool | None = None     # this team killed the game's first dragon
    gold_10: int | None = None           # gold earned minus the opponent's, at 10 minutes
    gold_15: int | None = None
    jungle_start: str | None = None      # one of JUNGLE_STARTS


OBJECTIVES = ("dragon", "void grubs", "Rift Herald")
JUNGLE_STARTS = ("top", "bottom", "enemy")  # which half of the map the jungler starts in, or the opponent's jungle
EarlyGames = dict[tuple[str, int, str], EarlyGame]  # (match id, game number, team name)
