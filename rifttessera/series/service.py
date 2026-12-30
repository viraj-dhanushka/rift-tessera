"""SeriesService: the only place series state changes. Every change is validated and logged."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from rifttessera.data.champions import ChampionList, load_champions

from .auditlog import AuditLog
from .locks import LockSet, Status, champion_status, compute_locks, describe_lock
from .models import FORMAT_GAMES, ROLES, DraftAction, Game, Phase, Series, Side, Team
from .rules import RuleSet, builtin_ruleset


class SeriesError(ValueError):
    pass


class SeriesNotFound(SeriesError):
    pass


@dataclass(frozen=True)
class Conflict:
    game: int
    team: str
    champion: str
    text: str


class SeriesService:
    def __init__(self, champions: ChampionList | None = None, log: AuditLog | None = None) -> None:
        self.champions = champions or load_champions()
        self.log = log or AuditLog()
        self._series: dict[str, Series] = {}
        self._rulesets: dict[str, RuleSet] = {}
        self._redo: dict[tuple[str, int], list[DraftAction]] = {}

    # ----- reading -----

    def get(self, series_id: str) -> Series:
        try:
            return self._series[series_id]
        except KeyError:
            raise SeriesNotFound(f"no series {series_id!r}") from None

    def all(self) -> tuple[Series, ...]:
        return tuple(self._series.values())

    def __contains__(self, series_id: object) -> bool:
        return series_id in self._series

    def ruleset(self, series_id: str) -> RuleSet:
        return self._rulesets[series_id]

    def locks(self, series_id: str, game_no: int) -> LockSet:
        s = self.get(series_id)
        return compute_locks(s.games, self._rulesets[series_id], s.team_names, game_no)

    def next_step(self, series_id: str, game_no: int | None = None) -> tuple[Phase, Side] | None:
        s = self.get(series_id)
        g = self._game(s, game_no)
        steps = self._rulesets[series_id].steps_for(g.first)
        return steps[len(g.actions)] if len(g.actions) < len(steps) else None

    def grid(self, series_id: str, game_no: int, us: str) -> dict[str, Status]:
        s = self.get(series_id)
        locks = self.locks(series_id, game_no)
        game = next((g for g in s.games if g.number == game_no), None)
        them = s.opponent_of(us)
        return {c: champion_status(locks, game, us, them, c) for c in sorted(self.champions.names)}

    def wins(self, series_id: str) -> dict[str, int]:
        s = self.get(series_id)
        out = {t: 0 for t in s.team_names}
        for g in s.games:
            if g.winner:
                out[g.winner] += 1
        return out

    # ----- changing -----

    def create_series(self, series_id: str, fmt: str, ruleset: RuleSet | str, team_a: Team, team_b: Team,
                      actor: str, mode: str = "live") -> Series:
        if series_id in self._series:
            raise SeriesError(f"series {series_id!r} already exists")
        if fmt not in FORMAT_GAMES:
            raise SeriesError(f"unknown format {fmt!r}; expected one of {', '.join(FORMAT_GAMES)}")
        if team_a.name == team_b.name:
            raise SeriesError("the two teams need different names")
        rs = builtin_ruleset(ruleset) if isinstance(ruleset, str) else ruleset
        rs.require("fearless_mode")
        rs.require("phase_order")
        s = Series(series_id, fmt, rs.name, team_a, team_b, (), mode)
        self._series[series_id] = s
        self._rulesets[series_id] = rs
        self.log.append(series_id, "create_series", f"{fmt} {team_a.name} vs {team_b.name}, rule set {rs.name}, {mode}", actor)
        return s

    def start_game(self, series_id: str, blue_team: str, actor: str, first: Side = Side.BLUE) -> Game:
        s = self.get(series_id)
        if blue_team not in s.team_names:
            raise SeriesError(f"{blue_team!r} is not in this series")
        if len(s.games) >= s.max_games:
            raise SeriesError(f"a {s.format} has at most {s.max_games} games")
        if s.games and not s.games[-1].locked:
            raise SeriesError(f"lock Game {s.games[-1].number} before starting the next game")
        needed = s.max_games // 2 + 1
        if any(w >= needed for w in self.wins(series_id).values()):
            raise SeriesError("the series is already decided")
        g = Game(len(s.games) + 1, blue_team, s.opponent_of(blue_team), first=first)
        self._series[series_id] = s.with_game(g)
        self.log.append(series_id, "start_game", f"Game {g.number}: {g.blue} blue, {g.red} red, {first.value} drafts first", actor)
        return g

    def place(self, series_id: str, champion: str, actor: str, role: str | None = None,
              player: str | None = None, game_no: int | None = None) -> DraftAction:
        s = self.get(series_id)
        g = self._game(s, game_no)
        if g.locked:
            raise SeriesError(f"Game {g.number} is locked; reopen it to change it")
        step = self.next_step(series_id, g.number)
        if step is None:
            raise SeriesError(f"Game {g.number} draft is complete")
        phase, side = step
        name = self.champions.match(champion)
        if name is None:
            raise SeriesError(f"{champion!r} is not in the champion list")
        if name in g.champions:
            raise SeriesError(f"{name} is already picked or banned in Game {g.number}")
        team = g.team_on(side)
        locks = self.locks(series_id, g.number)
        if phase is Phase.PICK:
            why = describe_lock(locks, team, name)
            if why:
                raise SeriesError(why)
            if role is not None:
                if role not in ROLES:
                    raise SeriesError(f"unknown role {role!r}")
                if any(a.role == role for a in g.picks(team)):
                    raise SeriesError(f"{team} already has a {role} pick in Game {g.number}")
        elif name in locks.locked_for(team) and name in locks.locked_for(s.opponent_of(team)):
            raise SeriesError(f"{name} is already unavailable to both teams; banning it has no effect")
        if phase is Phase.PICK and role is not None and player is None:
            p = s.team(team).player_for(role)
            player = p.name if p else None
        action = DraftAction(phase, side, name, role if phase is Phase.PICK else None,
                             player if phase is Phase.PICK else None)
        self._series[series_id] = s.with_game(replace(g, actions=g.actions + (action,)))
        self._redo[(series_id, g.number)] = []
        self.log.append(series_id, phase.value, f"Game {g.number}: {team} {phase.value}s {name}"
                        + (f" ({role})" if action.role else ""), actor)
        return action

    def undo(self, series_id: str, actor: str, game_no: int | None = None) -> DraftAction:
        s = self.get(series_id)
        g = self._game(s, game_no)
        if g.locked:
            raise SeriesError(f"Game {g.number} is locked")
        if not g.actions:
            raise SeriesError("nothing to undo")
        last = g.actions[-1]
        self._series[series_id] = s.with_game(replace(g, actions=g.actions[:-1]))
        self._redo.setdefault((series_id, g.number), []).append(last)
        self.log.append(series_id, "undo", f"Game {g.number}: removed {last.phase.value} {last.champion}", actor)
        return last

    def can_redo(self, series_id: str, game_no: int) -> bool:
        return bool(self._redo.get((series_id, game_no)))

    def redo(self, series_id: str, actor: str, game_no: int | None = None) -> DraftAction:
        s = self.get(series_id)
        g = self._game(s, game_no)
        stack = self._redo.get((series_id, g.number)) or []
        if not stack:
            raise SeriesError("nothing to redo")
        action = stack[-1]
        team = g.team_on(action.side)
        locks = self.locks(series_id, g.number)
        if action.phase is Phase.PICK:
            why = describe_lock(locks, team, action.champion)
            if why:
                raise SeriesError(why)
        elif action.champion in locks.locked_for(team) and action.champion in locks.locked_for(
            s.opponent_of(team)
        ):
            raise SeriesError(f"{action.champion} is already unavailable to both teams; banning it has no effect")
        stack.pop()
        self._series[series_id] = s.with_game(replace(g, actions=g.actions + (action,)))
        self.log.append(series_id, "redo", f"Game {g.number}: restored {action.phase.value} {action.champion}", actor)
        return action

    def lock_game(self, series_id: str, game_no: int, actor: str, winner: str | None = None) -> list[Conflict]:
        """Lock a complete game. Returns picks in later games that the new locks make invalid."""
        s = self.get(series_id)
        g = s.game(game_no)
        if g.locked:
            raise SeriesError(f"Game {game_no} is already locked")
        if len(g.actions) != len(self._rulesets[series_id].steps):
            raise SeriesError(f"Game {game_no} draft is not complete ({len(g.actions)} of {len(self._rulesets[series_id].steps)} steps)")
        if winner is not None and winner not in s.team_names:
            raise SeriesError(f"{winner!r} is not in this series")
        self._series[series_id] = s.with_game(replace(g, locked=True, winner=winner))
        self.log.append(series_id, "lock_game", f"Game {game_no} locked" + (f", winner {winner}" if winner else ""), actor)
        return self.conflicts(series_id)

    def reopen_game(self, series_id: str, game_no: int, reason: str, actor: str) -> None:
        if not reason or not reason.strip():
            raise SeriesError("reopening a locked game needs a reason")
        s = self.get(series_id)
        g = s.game(game_no)
        if not g.locked:
            raise SeriesError(f"Game {game_no} is not locked")
        self._series[series_id] = s.with_game(replace(g, locked=False))
        self.log.append(series_id, "reopen_game", f"Game {game_no} reopened", actor, reason=reason.strip())

    def conflicts(self, series_id: str) -> list[Conflict]:
        """Picks in any game that the locks from earlier locked games forbid."""
        s = self.get(series_id)
        out = []
        for g in s.games:
            locks = self.locks(series_id, g.number)
            for a in g.picks():
                team = g.team_on(a.side)
                why = describe_lock(locks, team, a.champion)
                if why:
                    out.append(Conflict(g.number, team, a.champion, why))
        return out

    def branch(self, series_id: str, new_id: str, upto_game: int, actor: str) -> Series:
        """Copy the series up to and including `upto_game` as a plan-mode branch."""
        s = self.get(series_id)
        if new_id in self._series:
            raise SeriesError(f"series {new_id!r} already exists")
        b = replace(s, id=new_id, games=tuple(g for g in s.games if g.number <= upto_game), mode="plan")
        self._series[new_id] = b
        self._rulesets[new_id] = self._rulesets[series_id]
        self.log.append(new_id, "branch", f"branched from {series_id} after Game {upto_game}", actor)
        return b

    def delete(self, series_id: str, actor: str) -> None:
        s = self.get(series_id)
        if s.mode != "plan":
            raise SeriesError("only plan-mode branches can be deleted")
        del self._series[series_id]
        for key in [k for k in self._redo if k[0] == series_id]:  # the next plan can get the same ID
            del self._redo[key]
        self.log.append(series_id, "delete_branch", "branch deleted", actor)

    # ----- helpers -----

    @staticmethod
    def _game(s: Series, game_no: int | None) -> Game:
        if not s.games:
            raise SeriesError("no game started")
        if game_no is None:
            return s.games[-1]
        return s.game(game_no)


def play_draft(service: SeriesService, series_id: str, champions: Iterable[str], actor: str,
               roles: Iterable[str | None] | None = None) -> None:
    """Place a sequence of champions in rule-set order (a convenience for tests and demos)."""
    roles = list(roles) if roles is not None else None
    for i, c in enumerate(champions):
        service.place(series_id, c, actor, role=roles[i] if roles else None)
