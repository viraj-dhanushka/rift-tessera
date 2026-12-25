"""F7 Series champion budget: which champion each of our players uses in which remaining game.

Under Fearless a champion can be used once per series, so a comfort pick spent in Game 2 is not there
in Game 5. The planner assigns one champion to each player and game so that the total is highest:

    planning weight of the pick (comfort, playable, emergency)
    x share of simulated runs in which the opponent has not yet picked or banned it
    + optional: extra for taking a comfort pick from the opponent, more the earlier it happens

No champion is used twice, and each player keeps a reserve of open comfort picks for the last game.
This is an assignment problem, solved exactly (Hungarian method), so there is no randomness beyond
the seeded forecast. The weights are planning weights. They are not win chances.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Sequence

from rifttessera.forecast.simulate import ForecastResult, run_forecast
from rifttessera.series.locks import compute_locks, describe_lock
from rifttessera.series.models import FORMAT_GAMES, Phase, PoolEntry, Series, Tier
from rifttessera.series.rules import RuleSet

from .deny import TIER_WEIGHT, target_game

Picks = Mapping[str, Mapping[int, str]]  # player -> game -> champion

FILL = 100.0  # makes the reserve come before strength in the assignment


class BudgetError(ValueError):
    pass


@dataclass(frozen=True)
class Objective:
    reserve: int = 2        # comfort picks each player should still have open for the last game, including the one used in it
    deny: float = 0.0       # weight for taking an opponent's comfort pick; 0 ignores it

    def text(self) -> str:
        w = TIER_WEIGHT
        parts = [f"Highest total over the remaining games of: planning weight (comfort {w[Tier.COMFORT]:g}, playable "
                 f"{w[Tier.PLAYABLE]:g}, emergency {w[Tier.EMERGENCY]:g}) times the share of simulations in which the opponent "
                 "has not yet picked or banned the champion"]
        if self.deny:
            parts.append(f"plus {self.deny:g} for a pick that is a comfort pick of the opponent, more the earlier it is used")
        return ", ".join(parts) + "."

    def constraints(self) -> list[str]:
        out = ["Each champion is used at most once.", "One champion per player and game."]
        if self.reserve:
            out.append(f"Each player keeps {self.reserve} open comfort pick{'' if self.reserve == 1 else 's'} for the last game, "
                       "including the one used in it. This comes before strength. The opponent can still take some of them.")
        return out


@dataclass(frozen=True)
class Budget:
    """A plan for one team in one branch. Frozen: editing makes a new one, so branches share nothing."""
    team: str
    name: str
    note: str = ""
    objective: Objective = Objective()
    picks: Picks = field(default_factory=dict)
    notes: tuple[str, ...] = ()  # what the suggestion could not satisfy; cleared when a pick is changed by hand

    def with_pick(self, player: str, game: int, champion: str | None) -> "Budget":
        games = {n: c for n, c in self.picks.get(player, {}).items() if n != game}
        if champion:
            games[game] = champion
        return replace(self, picks={**self.picks, player: games}, notes=())


# ---------- the situation a plan starts from ----------

@dataclass(frozen=True)
class Situation:
    """What is fixed when planning: the games left and the champions already gone."""
    series: Series
    ruleset: RuleSet
    us: str
    them: str
    start: int
    last: int
    made: Mapping[str, str]  # our players who have already picked in the open game -> champion
    now_gone: Mapping[str, str]  # champion -> why it cannot be picked in the open game
    locked: frozenset[str]   # gone for us from the start game on
    locked_later: frozenset[str]  # gone for us from the game after it (adds the open game's picks)

    @property
    def games(self) -> range:
        return range(self.start, self.last + 1)

    def slot_free(self, player: str, game: int) -> bool:
        return not (game == self.start and player in self.made)

    def blocked(self, champion: str, game: int) -> str | None:
        """Why we cannot use this champion in that game, as far as is known now."""
        if champion in self.locked:
            locks = compute_locks(self.series.games, self.ruleset, self.series.team_names, self.start)
            return describe_lock(locks, self.us, champion) or f"{champion} is locked"
        if game == self.start:
            return self.now_gone.get(champion)
        if champion in self.locked_later:
            return self.now_gone.get(champion) or f"{champion} is used in Game {self.start}"
        return None


def situation(series: Series, ruleset: RuleSet, us: str) -> Situation:
    mode = ruleset.require("fearless_mode")
    if mode == "standard":
        raise BudgetError("A champion budget needs a Fearless rule set. Under standard rules champions can be used again.")
    start, game = target_game(series)
    last = FORMAT_GAMES[series.format]
    if start > last:
        raise BudgetError("The series has no games left to plan.")
    wins = {t: sum(g.winner == t for g in series.games if g.locked) for t in series.team_names}
    if max(wins.values()) > last // 2:
        raise BudgetError("The series is decided, so there are no games left to plan.")
    locks = compute_locks(series.games, ruleset, series.team_names, start)
    made, gone, later = {}, {}, set(locks.locked_for(us))
    if game is not None:
        roster = series.team(us)
        for a in game.actions:
            team = game.team_on(a.side)
            gone[a.champion] = f"{a.champion} was {'banned' if a.phase is Phase.BAN else 'picked'} by {team} in Game {start}"
            if a.phase is Phase.PICK and (team == us or mode == "hard_fearless"):
                later.add(a.champion)
            elif a.phase is Phase.BAN and ruleset.require("bans_carry_over"):
                later.add(a.champion)
            if a.phase is Phase.PICK and team == us:
                player = a.player or (roster.player_for(a.role).name if a.role and roster.player_for(a.role) else None)
                if player:
                    made[player] = a.champion
    return Situation(series, ruleset, us, series.opponent_of(us), start, last, made, gone,
                     locks.locked_for(us), frozenset(later))


def _forecast(sit: Situation, pools: Mapping[str, Sequence[PoolEntry]], seed: int, runs: int, threshold: int,
              picks: Picks | None = None, track: bool = False) -> ForecastResult:
    s = sit.series
    game = next((g for g in s.games if g.number == sit.start), None)
    hard = sit.ruleset.fearless_mode == "hard_fearless"
    extra: dict[str, set[str]] = {t: set() for t in s.team_names}
    already: dict[str, set[str]] = {t: set() for t in s.team_names}
    if game is not None:
        for t in s.team_names:
            own = {a.champion for a in game.picks(t)}
            for other in s.team_names if hard else (t,):
                extra[other] |= own
            for a in game.picks(t):
                p = a.player or (s.team(t).player_for(a.role).name if a.role and s.team(t).player_for(a.role) else None)
                if p:
                    already[t].add(p)
    return run_forecast((s.team(sit.us), s.team(sit.them)), pools, sit.ruleset, s.format, seed=seed, n_sims=runs,
                        threshold=threshold, played=[g for g in s.games if g.locked and g.number < sit.start],
                        start_game=sit.start, extra_locks=extra, already_picked=already,
                        plan={sit.us: picks} if picks else None, gone_now=sit.now_gone,
                        bans_made={t: len(game.bans(t)) for t in s.team_names} if game is not None else None,
                        track_open=sit.us if track else None)


def _best_tier(entries: Sequence[PoolEntry]) -> dict[str, Tier]:
    out: dict[str, Tier] = {}
    for e in entries:
        if e.champion not in out or TIER_WEIGHT[e.tier] > TIER_WEIGHT[out[e.champion]]:
            out[e.champion] = e.tier
    return out


# ---------- the planner ----------

def suggest_picks(sit: Situation, pools: Mapping[str, Sequence[PoolEntry]], objective: Objective,
                  seed: int = 1, runs: int = 1000) -> tuple[dict[str, dict[int, str]], list[str]]:
    """The best assignment under the objective, and notes on what it could not satisfy."""
    fc = _forecast(sit, pools, seed, runs, threshold=2, track=True)
    theirs = _best_tier(pools.get(sit.them, ()))
    can_deny = objective.deny and sit.ruleset.fearless_mode == "hard_fearless" and sit.last > sit.start
    entries: dict[str, dict[str, PoolEntry]] = {}
    for p in sit.series.team(sit.us).players:
        entries[p.name] = {e.champion: e for e in pools.get(sit.us, ()) if e.player == p.name}

    champs = sorted({c for es in entries.values() for c in es if c not in sit.locked})
    column = {c: i for i, c in enumerate(champs)}
    slots: list[tuple[str, int | None]] = []  # (player, game), or (player, None) for a reserve kept unused
    values: list[dict[int, float]] = []
    for player, es in entries.items():
        for g in sit.games:
            if not es or not sit.slot_free(player, g):
                continue
            row = {}
            for c, e in es.items():
                if c not in column or sit.blocked(c, g):
                    continue
                share = fc.open_share.get((c, g), 0.0)
                if share <= 0:
                    continue
                v = TIER_WEIGHT[e.tier] * share
                if can_deny and theirs.get(c) is Tier.COMFORT:
                    v += objective.deny * share * (sit.last - g) / (sit.last - sit.start)
                if objective.reserve and g == sit.last and e.tier is Tier.COMFORT:
                    v += FILL
                row[column[c]] = v + 1e-6 * min(e.games or 0, 999)  # ties go to the champion played more
            slots.append((player, g))
            values.append(row)
        for _ in range(max(0, objective.reserve - 1) if sit.last > sit.start and es else 0):
            slots.append((player, None))
            values.append({column[c]: FILL + 0.01 * fc.open_share.get((c, sit.last), 0.0) for c, e in es.items()
                           if c in column and e.tier is Tier.COMFORT and not sit.blocked(c, sit.last)})
    chosen = _assign(values, len(champs))

    picks: dict[str, dict[int, str]] = {p: {} for p in entries}
    kept = {p: 0 for p in entries}
    for (player, g), col in zip(slots, chosen):
        if col is None:
            continue
        c = champs[col]
        if g is not None:
            picks[player][g] = c
        if g is None or (g == sit.last and entries[player][c].tier is Tier.COMFORT):
            kept[player] += 1
    notes = []
    for player, es in entries.items():
        if not es:
            notes.append(f"{player} has no pool, so nothing is planned for them.")
            continue
        if objective.reserve and kept[player] < objective.reserve and sit.slot_free(player, sit.last):
            notes.append(f"{player}: the reserve of {objective.reserve} cannot be met; the plan keeps {kept[player]}.")
        empty = [g for g in sit.games if sit.slot_free(player, g) and g not in picks[player]]
        if empty:
            notes.append(f"{player}: no champion left in their pool for Game {', '.join(map(str, empty))}.")
    return picks, notes


def _assign(values: Sequence[Mapping[int, float]], n_cols: int) -> list[int | None]:
    """Maximum total value, each row taking at most one column and each column used at most once.
    `values[row][column]` is missing where the pair is not allowed. Hungarian method, O(rows^2 x columns)."""
    n = len(values)
    if not n:
        return []
    m = n_cols + n  # one extra column per row stands for "left empty", worth nothing
    no = 1e9
    cost = [[-v.get(j, -no) if j < n_cols else (0.0 if j == n_cols + i else no) for j in range(m)] for i, v in enumerate(values)]
    u, v, match, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        match[0], j0 = i, 0
        low, seen = [float("inf")] * (m + 1), [False] * (m + 1)
        while True:
            seen[j0] = True
            i0, delta, j1 = match[j0], float("inf"), 0
            for j in range(1, m + 1):
                if seen[j]:
                    continue
                cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < low[j]:
                    low[j], way[j] = cur, j0
                if low[j] < delta:
                    delta, j1 = low[j], j
            for j in range(m + 1):
                if seen[j]:
                    u[match[j]] += delta
                    v[j] -= delta
                else:
                    low[j] -= delta
            j0 = j1
            if match[j0] == 0:
                break
        while j0:
            match[j0] = match[way[j0]]
            j0 = way[j0]
    out: list[int | None] = [None] * n
    for j in range(1, n_cols + 1):
        if match[j]:
            out[match[j] - 1] = j - 1
    return out


# ---------- checking and showing a plan ----------

def check_pick(sit: Situation, budget: Budget, player: str, game: int, champion: str) -> None:
    """Raise BudgetError if this pick cannot be added to the plan."""
    if player not in {p.name for p in sit.series.team(sit.us).players}:
        raise BudgetError(f"{player!r} does not play for {sit.us}")
    if game not in sit.games:
        raise BudgetError(f"Game {game} is not open for planning (Games {sit.start} to {sit.last} are)")
    if not sit.slot_free(player, game):
        raise BudgetError(f"{player} has already picked {sit.made[player]} in Game {game}")
    why = sit.blocked(champion, game)
    if why:
        raise BudgetError(why)
    for p, games in budget.picks.items():
        for g, c in games.items():
            if c == champion and g in sit.games and (p, g) != (player, game):
                raise BudgetError(f"{champion} is already planned for {p} in Game {g}")


def budget_view(sit: Situation, budget: Budget, pools: Mapping[str, Sequence[PoolEntry]],
                seed: int = 1, runs: int = 1000, threshold: int = 2) -> dict[str, Any]:
    """Everything the page shows for one plan."""
    live: dict[str, dict[int, str]] = {}
    conflicts = []
    for player, games in budget.picks.items():
        for g, c in sorted(games.items()):
            if g not in sit.games or not sit.slot_free(player, g):
                continue
            why = sit.blocked(c, g)
            if why:
                conflicts.append(f"Game {g}, {player}: {why}.")
            else:
                live.setdefault(player, {})[g] = c
    fc = _forecast(sit, pools, seed, runs, threshold, live)
    theirs = {}
    for e in pools.get(sit.them, ()):
        if e.tier is Tier.COMFORT:
            theirs.setdefault(e.champion, []).append(e.player)
    past = {(a.player, g.number): a.champion for g in sit.series.games if g.number < sit.start for a in g.picks(sit.us)}

    players, denies, planned, strength, slots = [], [], 0, 0.0, 0
    for f in fc.for_team(sit.us):
        mine = {e.champion: e for e in pools.get(sit.us, ()) if e.player == f.player}
        by_game = {o.game: o for o in f.games}
        cells = []
        for g in range(1, sit.last + 1):
            cell: dict[str, Any] = {"game": g, "state": "open", "champion": None, "tier": None, "open_share": None,
                                    "denies": [], "comfort": None}
            if g < sit.start:
                cell.update(state="played", champion=past.get((f.player, g)))
            else:
                o = by_game.get(g)
                if o:
                    cell["comfort"] = {"median": o.comfort_median, "p10": o.comfort_p10, "p90": o.comfort_p90, "short_share": o.short_share}
                if not sit.slot_free(f.player, g):
                    cell.update(state="picked", champion=sit.made[f.player])
                else:
                    slots += 1
                    c = budget.picks.get(f.player, {}).get(g)
                    if c:
                        ok = live.get(f.player, {}).get(g) == c
                        tier = mine[c].tier if c in mine else None
                        cell.update(state="planned" if ok else "conflict", champion=c, tier=tier.value if tier else "outside pool")
                        if ok:
                            planned += 1
                            share = fc.plan_followed.get((sit.us, f.player, g), 0.0)
                            strength += TIER_WEIGHT.get(tier, 0.0) * share
                            cell["open_share"] = share
                            if c in theirs and g < sit.last and sit.ruleset.fearless_mode == "hard_fearless":
                                cell["denies"] = theirs[c]
                                denies.append({"champion": c, "game": g, "from": theirs[c]})
            cell["tier"] = cell["tier"] or (mine[cell["champion"]].tier.value if cell["champion"] in mine else None)
            cells.append(cell)
        options = [{"champion": e.champion, "tier": e.tier.value, "games": e.games, "win_rate": e.win_rate,
                    "blocked": {g: w for g in sit.games if (w := sit.blocked(e.champion, g))}}
                   for e in sorted(mine.values(), key=lambda entry: (-TIER_WEIGHT[entry.tier], -(entry.games or 0), entry.champion))
                   if e.champion not in sit.locked]
        players.append({"player": f.player, "role": f.role, "has_pool": f.has_pool, "cells": cells, "options": options,
                        "first_short_game": f.first_short_game})

    def short(team: str) -> list[dict[str, Any]]:
        """Players whose median comfort count falls below the threshold, earliest first."""
        return sorted(({"game": p.first_short_game, "player": p.player} for p in fc.for_team(team)
                       if p.first_short_game is not None), key=lambda x: (x["game"], x["player"]))

    def risks(team: str) -> list[dict[str, Any]]:
        """The same players with the numbers for the first game they are short in."""
        by_player = {p.player: p for p in fc.for_team(team)}
        out = []
        for x in short(team):
            p = by_player[x["player"]]
            o = next(o for o in p.games if o.game == x["game"])
            out.append({**x, "role": p.role, "median": o.comfort_median, "p10": o.comfort_p10, "p90": o.comfort_p90,
                        "short_share": o.short_share})
        return out

    return {
        "team": sit.us, "them": sit.them, "name": budget.name, "note": budget.note,
        "start": sit.start, "last": sit.last,
        "objective": {"reserve": budget.objective.reserve, "deny": budget.objective.deny,
                      "text": budget.objective.text(), "constraints": budget.objective.constraints()},
        "risks": {"us": risks(sit.us), "them": risks(sit.them)},
        "players": players, "conflicts": conflicts, "notes": list(budget.notes),
        "summary": {"slots": slots, "planned": planned, "strength": round(strength, 2),
                    "strength_max": round(slots * TIER_WEIGHT[Tier.COMFORT], 2),
                    "short_us": short(sit.us), "short_them": short(sit.them),
                    "denies": sorted(denies, key=lambda d: (d["game"], d["champion"]))},
        "label": fc.label, "seed": fc.seed, "runs": fc.n_sims, "threshold": threshold, "no_pool": list(fc.no_pool),
    }
