"""F1 Opponent Draft DNA: which pick and ban habits repeat for a team."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import Iterable

from rifttessera.series.models import ROLES, MatchRecord, Phase, Side

from .common import DEFAULT_MIN_SAMPLE, Filter, Rate, TeamGame, placed_actions, sources, team_games


@dataclass(frozen=True)
class ChampionStats:
    champion: str
    overall: Rate
    blue: Rate
    red: Rate
    rotation1: Rate  # share of all games where it happened in the first rotation
    roles: tuple[tuple[str, int], ...] = ()  # for picks: role -> count, most common first


@dataclass(frozen=True)
class FlexPick:
    champion: str
    roles: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class BlindCounter:
    role: str
    blind: Rate  # team picked this role before the opponent did


@dataclass(frozen=True)
class BanPair:
    champions: tuple[str, str]
    side: Side
    rate: Rate


@dataclass(frozen=True)
class Tendency:
    kind: str
    text: str
    rate: Rate

    def __str__(self) -> str:
        return f"{self.text}: {self.rate}"


@dataclass(frozen=True)
class DraftDNA:
    team: str
    games: int
    series: int
    min_sample: int
    sources: tuple[str, ...]
    bans_by: tuple[ChampionStats, ...]
    bans_against: tuple[ChampionStats, ...]
    first_rotation_picks: tuple[ChampionStats, ...]
    picks: tuple[ChampionStats, ...]
    flex: tuple[FlexPick, ...]
    blind_counter: tuple[BlindCounter, ...]
    ban_pairs: tuple[BanPair, ...]
    top: tuple[Tendency, ...]


def draft_dna(matches: Iterable[MatchRecord], team: str, flt: Filter | None = None,
              min_sample: int = DEFAULT_MIN_SAMPLE, top_k: int = 5) -> DraftDNA:
    tgs = team_games(matches, team, flt)
    blue_n = sum(1 for tg in tgs if tg.side is Side.BLUE)
    red_n = len(tgs) - blue_n

    def stats(select) -> tuple[ChampionStats, ...]:
        """`select(tg)` yields (champion, rotation, role) for each matching action in a game."""
        total, blue, red, rot1 = Counter(), Counter(), Counter(), Counter()
        roles: dict[str, Counter] = defaultdict(Counter)
        for tg in tgs:
            seen = set()
            for champ, rotation, role in select(tg):
                if champ in seen:
                    continue
                seen.add(champ)
                total[champ] += 1
                (blue if tg.side is Side.BLUE else red)[champ] += 1
                if rotation == 1:
                    rot1[champ] += 1
                if role:
                    roles[champ][role] += 1
        rows = [ChampionStats(c, Rate(total[c], len(tgs)), Rate(blue[c], blue_n), Rate(red[c], red_n),
                              Rate(rot1[c], len(tgs)), tuple(roles[c].most_common()))
                for c in total]
        return tuple(sorted(rows, key=lambda r: (-r.overall.count, r.champion)))

    def actions(tg: TeamGame, phase: Phase, by_team: bool, rotation: int | None = None):
        for p in placed_actions(tg.game):
            a = p.action
            actor_is_team = tg.game.team_on(a.side) == tg.team
            if a.phase is phase and actor_is_team == by_team and (rotation is None or p.rotation == rotation):
                yield a.champion, p.rotation, a.role

    bans_by = stats(lambda tg: actions(tg, Phase.BAN, True))
    bans_against = stats(lambda tg: actions(tg, Phase.BAN, False))
    picks = stats(lambda tg: actions(tg, Phase.PICK, True))
    first_picks = stats(lambda tg: actions(tg, Phase.PICK, True, rotation=1))

    flex = tuple(FlexPick(s.champion, s.roles) for s in picks if len(s.roles) >= 2)
    blind = _blind_counter(tgs)
    pairs = _ban_pairs(tgs, blue_n, red_n)
    top = _top(bans_by, bans_against, first_picks, blind, pairs, min_sample, top_k)

    return DraftDNA(team, len(tgs), len({tg.match.id for tg in tgs}), min_sample, tuple(sources(tgs)),
                    bans_by, bans_against, first_picks, picks, flex, blind, pairs, top)


def _blind_counter(tgs: list[TeamGame]) -> tuple[BlindCounter, ...]:
    out = []
    for role in ROLES:
        blind = both = 0
        for tg in tgs:
            ours = theirs = None
            for p in placed_actions(tg.game):
                a = p.action
                if a.phase is Phase.PICK and a.role == role:
                    if tg.game.team_on(a.side) == tg.team:
                        ours = p.order
                    else:
                        theirs = p.order
            if ours is not None and theirs is not None:
                both += 1
                blind += ours < theirs
        out.append(BlindCounter(role, Rate(blind, both)))
    return tuple(out)


def _ban_pairs(tgs: list[TeamGame], blue_n: int, red_n: int) -> tuple[BanPair, ...]:
    counts: dict[Side, Counter] = {Side.BLUE: Counter(), Side.RED: Counter()}
    for tg in tgs:
        bans = sorted({a.champion for a in tg.game.bans(tg.team)})
        for pair in combinations(bans, 2):
            counts[tg.side][pair] += 1
    out = []
    for side, n in ((Side.BLUE, blue_n), (Side.RED, red_n)):
        for pair, c in counts[side].items():
            if c >= 2:
                out.append(BanPair(pair, side, Rate(c, n)))
    return tuple(sorted(out, key=lambda p: (-p.rate.count, p.side.value, p.champions)))


def _top(bans_by, bans_against, first_picks, blind, pairs, min_sample, k) -> tuple[Tendency, ...]:
    cands: list[Tendency] = []
    for s in bans_by:
        for side, r in ((Side.BLUE, s.blue), (Side.RED, s.red)):
            cands.append(Tendency("ban", f"Bans {s.champion} on {side.value} side", r))
    for s in first_picks:
        role = f" ({s.roles[0][0]})" if s.roles else ""
        for side, r in ((Side.BLUE, s.blue), (Side.RED, s.red)):
            cands.append(Tendency("first_pick", f"Picks {s.champion}{role} early in the draft on {side.value} side", r))
    for s in bans_against:
        cands.append(Tendency("banned_against", f"Opponents ban {s.champion} against them", s.overall))
    for p in pairs:
        cands.append(Tendency("ban_pair", f"Bans {p.champions[0]} and {p.champions[1]} together on {p.side.value} side", p.rate))
    for b in blind:
        if b.blind.value is not None and b.blind.value >= 0.75:
            cands.append(Tendency("blind", f"Chooses their {b.role} player's champion before seeing the opponent's", b.blind))
        elif b.blind.value is not None and b.blind.value <= 0.25:
            cands.append(Tendency("counter", f"Waits to see the opponent's {b.role} champion before choosing their own",
                                  Rate(b.blind.total - b.blind.count, b.blind.total)))
    ranked = sorted((c for c in cands if not c.rate.low_sample(min_sample) and c.rate.count > 0),
                    key=lambda c: (-(c.rate.value or 0), -c.rate.count, c.text))
    return tuple(ranked[:k])
