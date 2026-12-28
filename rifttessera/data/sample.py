"""Generated sample league: fictional teams, pools and Fearless series.

Every record is labelled source="generated". The generator is deterministic for a seed.
Teams have built-in habits (ban targets, priority picks, champions saved for late games)
so the scouting views have patterns to find. These habits are returned as `truth`, which
tests use to check that scouting recovers them. Nothing here is real match data.

Game results: the blue-side win chance is the strength share (with a small blue-side edge),
plus COMFORT_EDGE for each comfort pick blue has more than red, clamped to [0.1, 0.9]. So the
draft matters a little, and the win model (F4) has a known effect to recover.

Early games (F8) are drawn afterwards from their own random stream, so they change no draft or result. Each
team has a usual jungle start, and one bot champion it plays towards the dragon with.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from rifttessera.series.locks import compute_locks
from rifttessera.series.models import (ROLES, DraftAction, EarlyGame, EarlyGames, Game, MatchRecord, Phase, Player,
                                       PoolEntry, Side, Team, Tier)
from rifttessera.series.rules import RuleSet, builtin_ruleset

from .champions import ChampionList, load_champions

SOURCE = "generated"
TEAM_NAMES = ("Northwind Lynx", "Ember Tide", "Granite Owls", "Solstice Vanguard", "Harbor Wolves", "Crimson Kites")
TIER_WEIGHT = {Tier.COMFORT: 6.0, Tier.PLAYABLE: 2.5, Tier.EMERGENCY: 0.7}
PATCHES = ("sample-1", "sample-2", "sample-3")
BLUE_EDGE = 0.03
STRENGTH_RANGE = (0.25, 0.75)
COMFORT_EDGE = 0.08  # added to the blue win chance per comfort pick of difference (blue minus red)


@dataclass(frozen=True)
class TeamTruth:
    """The habits the generator gave a team (for tests and for explaining the demo)."""
    ban_targets: tuple[str, ...]
    reserves: tuple[str, ...]  # champions mostly kept for Games 3 to 5
    role_order: tuple[str, ...]  # roles the team likes to secure first
    strength: float


@dataclass(frozen=True)
class EarlyTruth:
    """A team's early-game habits, given by the generator (F8)."""
    start: str          # its usual jungle start: "top" or "bottom"
    dragon_champion: str  # with this champion it goes for the dragon, so the jungler starts top and clears down


USUAL_START = 0.7    # how often a team uses its usual jungle start
DRAGON_WEIGHT = 5.0  # how much more it wants the dragon with its dragon champion


@dataclass(frozen=True)
class SampleData:
    seed: int
    source: str
    teams: tuple[Team, ...]
    pools: dict[str, tuple[PoolEntry, ...]]  # team name -> pool entries
    matches: tuple[MatchRecord, ...]
    truth: dict[str, TeamTruth] = field(repr=False)
    early: EarlyGames = field(repr=False)
    early_truth: dict[str, EarlyTruth] = field(repr=False)

    def team(self, name: str) -> Team:
        return next(t for t in self.teams if t.name == name)


def generate(seed: int = 7, series_per_pair: int = 6, champions: ChampionList | None = None) -> SampleData:
    rnd = random.Random(seed)
    champs = champions or load_champions()
    meta = tuple(rnd.sample(sorted(champs.names), 16))

    teams, pools, truth = [], {}, {}
    for name in TEAM_NAMES:
        team, entries, t = _make_team(rnd, champs, name, meta)
        teams.append(team)
        pools[name] = tuple(entries)
        truth[name] = t

    rs = builtin_ruleset("hard_fearless")
    matches = []
    day = date(2026, 9, 1)
    n = 0
    for rep in range(series_per_pair):
        for i in range(len(teams)):
            for j in range(i + 1, len(teams)):
                a, b = (teams[i], teams[j]) if rnd.random() < 0.5 else (teams[j], teams[i])
                n += 1
                fmt = "bo5" if rnd.random() < 0.7 else "bo3"
                games = _play_series(rnd, rs, champs, fmt, a, b, pools, truth, meta)
                matches.append(MatchRecord(
                    id=f"gen-{seed}-{n:03d}", source=SOURCE, date=(day + timedelta(days=n)).isoformat(),
                    patch=PATCHES[min(len(PATCHES) - 1, n * len(PATCHES) // (series_per_pair * 15 + 1))],
                    format=fmt, ruleset_name=rs.name, team_a=a, team_b=b, games=tuple(games)))
    early, early_truth = _early_games(seed, teams, pools, matches)
    return SampleData(seed, SOURCE, tuple(teams), pools, tuple(matches), truth, early, early_truth)


def _early_games(seed: int, teams: list[Team], pools: dict[str, tuple[PoolEntry, ...]],
                 matches: list[MatchRecord]) -> tuple[EarlyGames, dict[str, EarlyTruth]]:
    rnd = random.Random(f"early games {seed}")
    habits = {}
    for t in teams:
        bot = t.player_name("bot")
        favourite = next(e.champion for e in pools[t.name] if e.player == bot and e.tier is Tier.COMFORT)
        habits[t.name] = EarlyTruth(rnd.choice(["top", "bottom"]), favourite)
    out: EarlyGames = {}
    for m in matches:
        for g in m.games:
            sides = (g.blue, g.red)
            to_dragon = {t: habits[t].dragon_champion in {a.champion for a in g.picks(t)} for t in sides}
            want = [DRAGON_WEIGHT if to_dragon[t] else 1.0 for t in sides]
            # The team that goes for the dragon leaves the void grubs, and the Herald is open.
            taken = []
            for what, at, spread, weights in (("dragon", 300, 240, want), ("dragon", 300, 200, want),
                                              ("void grubs", 480, 150, want[::-1]), ("Rift Herald", 900, 180, (1, 1))):
                if what == "dragon" and taken:
                    at += taken[0][0]  # the next dragon appears five minutes after the last one was killed
                taken.append((at + int(rnd.random() * spread), what, rnd.choices(sides, weights)[0]))
            taken.sort()
            dragon = next(team for _, what, team in taken if what == "dragon")
            blood = rnd.choices(sides, [1.3 if t == g.winner else 1.0 for t in sides])[0]
            ahead = 1 if g.winner == g.blue else -1
            lead_10 = round(rnd.gauss(250 * ahead, 800))
            lead_15 = round(1.4 * lead_10 + rnd.gauss(350 * ahead, 900))
            for t, sign in ((g.blue, 1), (g.red, -1)):
                usual = habits[t].start
                start = usual if rnd.random() < USUAL_START else "bottom" if usual == "top" else "top"
                if to_dragon[t] and rnd.random() < 0.8:
                    start = "top"
                at, what = next(((at, what) for at, what, team in taken if team == t), (None, "none"))
                out[(m.id, g.number, t)] = EarlyGame(blood == t, what, at, dragon == t, sign * lead_10, sign * lead_15, start)
    return out, habits


def _make_team(rnd: random.Random, champs: ChampionList, name: str, meta: tuple[str, ...]):
    tag = "".join(w[0] for w in name.split()).upper()
    players = tuple(Player(f"{tag} {r.capitalize()}", r) for r in ROLES)
    entries: list[PoolEntry] = []
    comfort_by_role: dict[str, list[str]] = {}
    for p in players:
        options = champs.for_role(p.role)
        n_comfort = rnd.choice([2, 3, 3, 4])
        chosen = rnd.sample(options, min(n_comfort + 7, len(options)))
        tiers = [Tier.COMFORT] * n_comfort + [Tier.PLAYABLE] * 4 + [Tier.EMERGENCY] * 3
        for c, t in zip(chosen, tiers):
            entries.append(PoolEntry(p.name, c, t, source=SOURCE))
        comfort_by_role[p.role] = chosen[:n_comfort]
    # Two players keep one comfort champion mostly for late games.
    reserve_roles = rnd.sample(list(ROLES), 2)
    reserves = tuple(comfort_by_role[r][0] for r in reserve_roles)
    ban_targets = tuple(rnd.sample(list(meta), 4))
    first = rnd.choice(["jungle", "mid", "bot"])
    rest = [r for r in ROLES if r != first]
    rnd.shuffle(rest)
    return Team(name, players), entries, TeamTruth(ban_targets, reserves, (first, *rest), round(rnd.uniform(*STRENGTH_RANGE), 2))


def _play_series(rnd, rs: RuleSet, champs, fmt, a: Team, b: Team, pools, truth, meta) -> list[Game]:
    need = {"bo3": 2, "bo5": 3}[fmt]
    wins = {a.name: 0, b.name: 0}
    games: list[Game] = []
    blue = a.name if rnd.random() < 0.5 else b.name
    while max(wins.values()) < need:
        number = len(games) + 1
        red = b.name if blue == a.name else a.name
        locks = compute_locks(games, rs, (a.name, b.name), number)
        teams = {a.name: a, b.name: b}
        actions = _draft(rnd, rs, champs, number, teams[blue], teams[red], locks, pools, truth, meta)
        p_blue = win_chance(actions, teams[blue], teams[red], pools, truth)
        winner = blue if rnd.random() < p_blue else red
        wins[winner] += 1
        games.append(Game(number, blue, red, tuple(actions), locked=True, winner=winner))
        loser = red if winner == blue else blue
        blue = loser if rnd.random() < 0.8 else winner  # the loser usually takes blue side
    return games


def win_chance(actions, blue: Team, red: Team, pools, truth) -> float:
    """The generator's blue-side win chance for a finished draft (see the module docstring)."""
    def comfort(team: Team, side: Side) -> int:
        tiers = {(e.player, e.champion): e.tier for e in pools[team.name]}
        return sum(1 for a in actions if a.phase is Phase.PICK and a.side is side
                   and tiers.get((a.player, a.champion)) is Tier.COMFORT)
    sb, sr = truth[blue.name].strength + BLUE_EDGE, truth[red.name].strength
    p = sb / (sb + sr) + COMFORT_EDGE * (comfort(blue, Side.BLUE) - comfort(red, Side.RED))
    return min(0.9, max(0.1, p))


def _draft(rnd, rs: RuleSet, champs: ChampionList, number: int, blue: Team, red: Team, locks, pools, truth, meta):
    by_side = {Side.BLUE: blue, Side.RED: red}
    used: set[str] = set()
    filled: dict[str, set[str]] = {blue.name: set(), red.name: set()}
    actions = []
    for phase, side in rs.steps:
        team = by_side[side]
        opp = by_side[side.other]
        if phase is Phase.BAN:
            champ = _choose_ban(rnd, team, opp, number, locks, used, pools, truth)
            actions.append(DraftAction(Phase.BAN, side, champ))
        else:
            role = _choose_role(rnd, truth[team.name].role_order, filled[team.name])
            player = team.player_name(role)
            champ = _choose_pick(rnd, champs, team, player, role, number, locks, used, pools, truth, meta)
            filled[team.name].add(role)
            actions.append(DraftAction(Phase.PICK, side, champ, role, player))
        used.add(champ)
    return actions


def _choose_role(rnd, order, filled):
    remaining = [r for r in order if r not in filled]
    return remaining[0] if rnd.random() < 0.7 else rnd.choice(remaining)


def _choose_ban(rnd, team: Team, opp: Team, number, locks, used, pools, truth) -> str:
    gone = used | (locks.locked_for(team.name) & locks.locked_for(opp.name))
    weights: dict[str, float] = {}
    for c in truth[team.name].ban_targets:
        weights[c] = weights.get(c, 0) + 8.0
    for e in pools[opp.name]:
        if e.tier is Tier.COMFORT and e.champion not in locks.locked_for(opp.name):
            boost = 3.0 if number >= 3 else 1.0  # target what the opponent has left late in a series
            weights[e.champion] = weights.get(e.champion, 0) + 1.5 * boost
    cands = [(c, w) for c, w in sorted(weights.items()) if c not in gone]
    if not cands:
        cands = [(c, 1.0) for c in sorted({e.champion for e in pools[opp.name]} - gone)]
    return _weighted(rnd, cands)


def _choose_pick(rnd, champs, team, player, role, number, locks, used, pools, truth, meta) -> str:
    gone = used | locks.locked_for(team.name)
    reserves = set(truth[team.name].reserves)
    cands = []
    for e in pools[team.name]:
        if e.player != player or e.champion in gone:
            continue
        w = TIER_WEIGHT[e.tier]
        if e.champion in reserves:
            w *= 0.08 if number <= 2 else 4.0
        if e.champion in meta:
            w *= 1.5
        cands.append((e.champion, w))
    if not cands:  # pool exhausted: any available champion for the role
        cands = [(c, 1.0) for c in champs.for_role(role) if c not in gone]
    return _weighted(rnd, cands)


def _weighted(rnd: random.Random, cands: list[tuple[str, float]]) -> str:
    total = sum(w for _, w in cands)
    x = rnd.random() * total
    for c, w in cands:
        x -= w
        if x <= 0:
            return c
    return cands[-1][0]
