"""F5 Pool Exhaustion Forecast: seeded simulation of how each player's pool shrinks over a series.

The forecast assumes the series goes the full distance, so it answers "if there is a Game N,
what is left at its start?". It is an estimate, not a prediction of actual picks.
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from rifttessera.series.models import FORMAT_GAMES, Game, PoolEntry, Team, Tier
from rifttessera.series.rules import RuleSet

NOTHING: frozenset[str] = frozenset()


@dataclass(frozen=True)
class PickModel:
    """How simulated teams pick and ban. Shown next to every forecast."""
    comfort_weight: float = 6.0
    playable_weight: float = 2.5
    emergency_weight: float = 0.7
    bans_per_team: int = 5  # bans aimed at the opponent's remaining pool each game

    def weight(self, tier: Tier) -> float:
        return {Tier.COMFORT: self.comfort_weight, Tier.PLAYABLE: self.playable_weight,
                Tier.EMERGENCY: self.emergency_weight}[tier]


@dataclass(frozen=True)
class GameOutlook:
    game: int
    comfort_median: float
    comfort_p10: float
    comfort_p90: float
    total_median: float          # all tiers
    comfort_mean: float          # finer-grained than the median; used to compare scenarios (F6)
    short_share: float           # share of runs with fewer comfort picks than the threshold
    out_of_pool: float           # share of runs where the player had nothing left from their pool to pick


@dataclass(frozen=True)
class PlayerForecast:
    team: str
    player: str
    role: str
    pool_size: int
    games: tuple[GameOutlook, ...]
    first_short_game: int | None  # first game whose median comfort count is below the threshold

    @property
    def has_pool(self) -> bool:
        return self.pool_size > 0


@dataclass(frozen=True)
class RiskItem:
    team: str
    player: str
    role: str
    game: int
    comfort_median: float
    text: str


@dataclass(frozen=True)
class ForecastResult:
    label: str
    seed: int
    n_sims: int
    threshold: int
    ruleset: str
    format: str
    start_game: int
    model: PickModel
    players: tuple[PlayerForecast, ...]
    no_pool: tuple[str, ...] = field(default=())
    plan_followed: Mapping[tuple[str, str, int], float] = field(default_factory=dict)  # (team, player, game) -> share of runs
    open_share: Mapping[tuple[str, int], float] = field(default_factory=dict)  # (champion, game) -> share of runs

    def for_team(self, team: str) -> tuple[PlayerForecast, ...]:
        return tuple(p for p in self.players if p.team == team)


def run_forecast(teams: tuple[Team, Team], pools: Mapping[str, Sequence[PoolEntry]], ruleset: RuleSet,
                 fmt: str, seed: int, n_sims: int = 2000, threshold: int = 2,
                 model: PickModel = PickModel(), played: Sequence[Game] = (),
                 start_game: int | None = None,
                 extra_locks: Mapping[str, Iterable[str]] | None = None,
                 already_picked: Mapping[str, Iterable[str]] | None = None,
                 plan: Mapping[str, Mapping[str, Mapping[int, str]]] | None = None,
                 gone_now: Iterable[str] = (), bans_made: Mapping[str, int] | None = None,
                 track_open: str | None = None) -> ForecastResult:
    """`played` games lock their picks by the rule set. `extra_locks` adds champions locked per team
    (for example picks in a game still being drafted, or a hypothetical pick). `start_game` defaults
    to the game after the played ones. `already_picked` names, per team, the players who have
    already picked in `start_game` (a game in progress); they do not pick again in that game.

    `plan` is team -> player -> game -> champion (F7): the player takes the planned champion if it is
    still open, and otherwise picks as usual, leaving the team's other planned champions alone if
    possible. `gone_now` lists champions already banned or picked in `start_game`, and `bans_made` how
    many bans each team has used in it. `track_open` names a team: `open_share` then says how often
    each champion in its pools had not yet been picked or banned by the opponent."""
    plan = plan or {}
    gone_now = frozenset(gone_now)
    done = {t: set(ps) for t, ps in (already_picked or {}).items()}
    mode = ruleset.require("fearless_mode")
    max_games = FORMAT_GAMES[fmt]
    names = tuple(t.name for t in teams)
    start = start_game if start_game is not None else len(played) + 1
    rnd = random.Random(seed)

    # Pools per (team, player), as (champion, tier) lists in a fixed order.
    player_pool: dict[tuple[str, str], list[tuple[str, Tier]]] = {}
    no_pool = []
    for t in teams:
        for p in t.players:
            entries = sorted({(e.champion, e.tier) for e in pools.get(t.name, ()) if e.player == p.name})
            player_pool[(t.name, p.name)] = entries
            if not entries:
                no_pool.append(f"{t.name}: {p.name}")

    base_locked = _locks_from(played, mode, names)
    for team, champs in (extra_locks or {}).items():
        if team in base_locked:
            base_locked[team].update(champs)
    # samples[(team, player)][game] -> list of (comfort, total, out_of_pool)
    samples: dict[tuple[str, str], dict[int, list[tuple[int, int, bool]]]] = {
        k: {g: [] for g in range(start, max_games + 1)} for k in player_pool}

    # The same for every run, so worked out once: this loop runs millions of times.
    weights = {k: [(c, model.weight(tier)) for c, tier in entries] for k, entries in player_pool.items()}
    comfort_of = {k: [c for c, tier in entries if tier is Tier.COMFORT] for k, entries in player_pool.items()}
    ban_weights = {t.name: _by_champion(x for p in t.players for x in weights[(t.name, p.name)]) for t in teams}
    slots = [(t, p) for p in range(5) for t in teams]

    planned = {(t, g): {c for games in ps.values() for n, c in games.items() if n == g}
               for t, ps in plan.items() for g in range(start, max_games + 1)}
    followed: dict[tuple[str, str, int], int] = {
        (t, p, g): 0 for t, ps in plan.items() for p, games in ps.items() for g in games if g >= start}
    tracked = sorted({e.champion for e in pools.get(track_open, ())}) if track_open else []
    open_count: dict[tuple[str, int], int] = {(c, g): 0 for c in tracked for g in range(start, max_games + 1)}

    for _ in range(n_sims):
        locked = {n: set(base_locked[n]) for n in names}
        taken_by_them = set(base_locked[track_open]) if track_open else set()
        for g in range(start, max_games + 1):
            used: set[str] = set(gone_now) if g == start else set()
            banned_by_them = set(used)
            # Bans: each team bans from what the opponent has left.
            for i, t in enumerate(teams):
                opp = teams[1 - i].name
                # A team does not ban its own planned picks.
                gone = locked[opp] | used | planned.get((t.name, g), NOTHING)
                n_bans = model.bans_per_team - ((bans_made or {}).get(t.name, 0) if g == start else 0)
                banned = _sample_without_replacement(rnd, [x for x in ban_weights[opp] if x[0] not in gone], n_bans)
                used.update(banned)
                if t.name != track_open:
                    banned_by_them.update(banned)
            for c in tracked:
                open_count[(c, g)] += c not in taken_by_them and c not in banned_by_them
            picks: list[tuple[str, str]] = []
            out_flags: dict[tuple[str, str], bool] = {}
            order = slots[:]
            rnd.shuffle(order)
            for t, idx in order:
                if idx >= len(t.players):
                    continue
                p = t.players[idx]
                key = (t.name, p.name)
                if g == start and p.name in done.get(t.name, ()):
                    continue
                want = plan.get(t.name, {}).get(p.name, {}).get(g)
                if want and want not in used and want not in locked[t.name]:
                    followed[(*key, g)] += 1
                    out_flags[key] = False
                    used.add(want)
                    picks.append((t.name, want))
                    continue
                if not player_pool[key]:
                    continue
                gone = locked[t.name]
                cands = [x for x in weights[key] if x[0] not in used and x[0] not in gone]
                if t.name in plan:
                    saved = {c for n in range(g, max_games + 1) for c in planned[(t.name, n)]}
                    cands = [x for x in cands if x[0] not in saved] or cands
                out_flags[key] = not cands
                if cands:
                    c = cands[_weighted(rnd, cands)][0]
                    used.add(c)
                    picks.append((t.name, c))
            for key, entries in player_pool.items():
                if not entries:
                    continue
                gone = locked[key[0]]
                comfort = len([c for c in comfort_of[key] if c not in gone])
                total = len([c for c, _ in entries if c not in gone])
                samples[key][g].append((comfort, total, out_flags.get(key, False)))
            for team, c in picks:
                if team != track_open and mode == "hard_fearless":
                    taken_by_them.add(c)
                if mode == "hard_fearless":
                    for n in names:
                        locked[n].add(c)
                elif mode == "soft_fearless":
                    locked[team].add(c)

    players = []
    for t in teams:
        for p in t.players:
            key = (t.name, p.name)
            outlooks = []
            first_short = None
            if player_pool[key]:
                for g in range(start, max_games + 1):
                    rows = samples[key][g]
                    comforts = sorted(r[0] for r in rows)
                    med = statistics.median(comforts)
                    outlooks.append(GameOutlook(
                        g, med, _quantile(comforts, 0.1), _quantile(comforts, 0.9),
                        statistics.median(r[1] for r in rows), round(sum(comforts) / len(comforts), 3),
                        round(sum(1 for c in comforts if c < threshold) / len(comforts), 3),
                        round(sum(r[2] for r in rows) / len(rows), 3)))
                    if first_short is None and med < threshold:
                        first_short = g
            players.append(PlayerForecast(t.name, p.name, p.role, len(player_pool[key]), tuple(outlooks), first_short))

    return ForecastResult("estimate", seed, n_sims, threshold, ruleset.name, fmt, start, model,
                          tuple(players), tuple(no_pool),
                          {k: round(n / n_sims, 3) for k, n in followed.items()},
                          {k: round(n / n_sims, 3) for k, n in open_count.items()})


def risk_list(result: ForecastResult, team: str) -> list[RiskItem]:
    """Players whose comfort pool runs thin, earliest first."""
    items = []
    for p in result.for_team(team):
        if p.first_short_game is None:
            continue
        o = next(o for o in p.games if o.game == p.first_short_game)
        items.append(RiskItem(team, p.player, p.role, o.game, o.comfort_median,
                              f"{p.player} ({p.role}) has {o.comfort_median:g} comfort pick{'' if o.comfort_median == 1 else 's'} left at the start of "
                              f"Game {o.game} (median of {result.n_sims:,} simulated series)"))
    return sorted(items, key=lambda r: (r.game, r.comfort_median, r.player))


def _locks_from(played: Sequence[Game], mode: str, names: tuple[str, ...]) -> dict[str, set[str]]:
    locked = {n: set() for n in names}
    for g in played:
        for a in g.picks():
            team = g.team_on(a.side)
            if mode == "hard_fearless":
                for n in names:
                    locked[n].add(a.champion)
            elif mode == "soft_fearless":
                locked[team].add(a.champion)
    return locked


def _weighted(rnd: random.Random, cands: list[tuple[str, float]]) -> int:
    """The position of a champion drawn at random, in proportion to its weight."""
    x = rnd.random() * sum([w for _, w in cands])
    for i, (_, w) in enumerate(cands):
        x -= w
        if x <= 0:
            return i
    return len(cands) - 1


def _by_champion(entries: Iterable[tuple[str, float]]) -> list[tuple[str, float]]:
    """Weights added up per champion, because two players can share one. Sorted by name."""
    total: dict[str, float] = {}
    for c, w in entries:
        total[c] = total.get(c, 0) + w
    return sorted(total.items())


def _sample_without_replacement(rnd: random.Random, items: list[tuple[str, float]], k: int) -> list[str]:
    return [items.pop(_weighted(rnd, items))[0] for _ in range(max(0, min(k, len(items))))]


def _quantile(sorted_vals: list[int], q: float) -> float:
    if not sorted_vals:
        return 0.0
    i = min(len(sorted_vals) - 1, max(0, round(q * (len(sorted_vals) - 1))))
    return float(sorted_vals[i])
