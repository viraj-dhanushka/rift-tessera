"""Test of the F6 suggestions on past matches: do they point at champions that mattered?

Before each past game we ask for the same bans and deny picks the app would have shown, using only
matches from earlier days and the earlier games of that series. Then we look at what happened.

- A suggested **ban** "mattered" if we banned it in that game or the opponent picked it in that game.
  Teams ban popular champions whoever they face, so this favours them. We therefore also show, among
  the suggestions nobody banned, how many the opponent picked, and split Game 1 from the later games.
- A suggested **deny pick** "mattered" if the opponent went on to pick it in that game or later in the
  series. Picks we made ourselves are left out, because then the opponent could not. Only picks one
  of our players can play are tested, and only when at least one later game was played and the series is recorded to its end.

Each is compared with simple rules that choose the same number of champions for the same game.
This measures whether the advice names the right champions. It does not measure whether following
it wins games: nobody can replay a match with a different draft.

    python -m rifttessera.recommend.backtest --data grid
"""
from __future__ import annotations

import argparse
import os
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from functools import partial
from typing import Iterable, Mapping, Sequence

from rifttessera.data.champions import ChampionList, load_champions, with_observed_roles
from rifttessera.data.dataset import current_teams, derived_pools, load_dataset
from rifttessera.scouting.common import Rate
from rifttessera.scouting.openpicks import open_picks
from rifttessera.scouting.shift import shift_map
from rifttessera.scouting.tendencies import DraftDNA, draft_dna
from rifttessera.series.locks import compute_locks
from rifttessera.series.models import FORMAT_GAMES, Game, MatchRecord, PoolEntry, Series, Team, Tier
from rifttessera.series.rules import builtin_ruleset

from .deny import deny_recommendations

MIN_TEAM_GAMES = 5    # both teams need this many earlier games, as for the win model
POPULAR_GAMES = 150   # "popular lately" looks at this many of the latest games of all teams
OURS = "Rift Tessera"
POPULAR = "Most popular lately, all teams"
MOST_PLAYED = "Opponent's most played"
OPEN_ALL = "Most picked when open, all teams"
LIKELY = "Likely picks only, no forecast"
POOL = "Any champion in the opponent's pool"

Tally = tuple[float, float]  # (champions that mattered, champions counted)


@dataclass(frozen=True)
class Result:
    """What one team's advice for one game was worth: measure -> method -> tally."""
    series: str
    game: int
    team: str
    tallies: Mapping[str, Mapping[str, Tally]]


@dataclass(frozen=True)
class Known:
    """What was known on the morning of a match day."""
    matches: tuple[MatchRecord, ...]
    teams: Mapping[str, Team]
    pools: Mapping[str, tuple[PoolEntry, ...]]
    champions: ChampionList
    popular: tuple[str, ...]  # most picked or banned first


def known_before(matches: Iterable[MatchRecord], date: str) -> Known:
    """Matches of the same day are left out: their order within the day is not recorded."""
    past = tuple(sorted((m for m in matches if m.date < date), key=lambda m: (m.date, m.id)))
    teams = current_teams(past)
    recent = [g for m in past for g in m.games][-POPULAR_GAMES:]
    seen = Counter(c for g in recent for c in g.champions)
    return Known(past, {t.name: t for t in teams}, derived_pools(past, teams),
                 with_observed_roles(load_champions(), past),
                 tuple(sorted(seen, key=lambda c: (-seen[c], c))))


def _tally(champions: Iterable[str], hits: frozenset[str], leave_out: frozenset[str] = frozenset()) -> Tally:
    counted = [c for c in champions if c not in leave_out]
    return sum(c in hits for c in counted), len(counted)


def _average(champions: Sequence[str], k: int, hits: frozenset[str], leave_out: frozenset[str] = frozenset()) -> Tally:
    """What k champions drawn at random from these would score on average."""
    got, counted = _tally(champions, hits, leave_out)
    share = k / len(champions) if champions else 0.0
    return got * share, counted * share


def _champs(game: Game, team: str, kind: str) -> frozenset[str]:
    return frozenset(a.champion for a in (game.picks(team) if kind == "pick" else game.bans(team)))


def score_game(match: MatchRecord, number: int, us: str, known: Known, runs: int, top: int = 5) -> Result:
    """Advice for `us` before game `number`, scored against what was then played."""
    them = next(t for t in match.team_names if t != us)
    games = sorted(match.games, key=lambda g: g.number)
    game = next(g for g in games if g.number == number)
    before = tuple(replace(g, locked=True) for g in games if g.number < number)
    later = [g for g in games if g.number > number]
    series = Series(match.id, match.format, match.ruleset_name, known.teams[match.team_a.name],
                    known.teams[match.team_b.name], before)
    ruleset = builtin_ruleset(match.ruleset_name)
    dna: DraftDNA = draft_dna(known.matches, them)
    shift = shift_map(known.matches, them, top_n=len(known.champions.names))
    rates = open_picks(known.matches, them)
    advice = deny_recommendations(series, ruleset, us, known.pools, known.champions, dna, shift, runs=runs, top=top,
                                  open_rates=rates)

    locks = compute_locks(before, ruleset, match.team_names, number)
    gone = locks.locked_for(them)
    played = [s.champion for s in dna.picks]  # most picked first
    pool = sorted({e.champion for e in known.pools[them]} - gone)
    tallies: dict[str, dict[str, Tally]] = {}

    bans = [r.champion for r in advice.bans]
    if bans:
        we_banned, they_picked = _champs(game, us, "ban"), _champs(game, them, "pick")
        k = len(bans)
        lists = {OURS: bans, POPULAR: [c for c in known.popular if c not in gone][:k],
                 MOST_PLAYED: [c for c in played if c not in gone][:k],
                 OPEN_ALL: sorted((c for c in rates.everyone if c not in gone and c in known.champions),
                                  key=lambda c: (-rates.everyone_estimate(c), c))[:k]}
        banned = we_banned | _champs(game, them, "ban")
        part = "Game 1" if number == 1 else "Games 2+"
        for name, hits, leave_out in (("bans: mattered", we_banned | they_picked, frozenset()),
                                      ("bans: we banned it", we_banned, frozenset()),
                                      ("bans: nobody banned it, they picked it", they_picked, banned)):
            tally = {**{m: _tally(cs, hits, leave_out) for m, cs in lists.items()}, POOL: _average(pool, k, hits, leave_out)}
            tallies[f"{name}, all games"] = tallies[f"{name}, {part}"] = tally

    usable = [r.champion for r in advice.picks if r.usable]
    if usable and later and _finished(match):
        ours = _champs(game, us, "pick")
        wanted = frozenset(c for g in [game, *later] for c in _champs(g, them, "pick"))
        playable = {e.champion for e in known.pools[us] if e.tier is not Tier.EMERGENCY}
        options = [c for c in pool if c in playable and c not in locks.locked_for(us)]
        k = len(usable)
        lists = {OURS: usable, POPULAR: [c for c in known.popular if c in options][:k],
                 MOST_PLAYED: [c for c in played if c in options][:k],
                 LIKELY: sorted(options, key=lambda c: (-rates.estimate(c), c))[:k]}
        for name, hits, leave_out in (("picks: mattered", wanted, ours), ("picks: we picked it", ours, frozenset())):
            tallies[name] = {**{m: _tally(cs, hits, leave_out) for m, cs in lists.items()},
                             POOL: _average(options, k, hits, leave_out)}
    return Result(match.id, number, us, tallies)


def _whole(match: MatchRecord) -> bool:
    """Every game up to the last is recorded, so what was locked is known."""
    numbers = sorted(g.number for g in match.games)
    return numbers == list(range(1, len(numbers) + 1)) and len(numbers) <= FORMAT_GAMES[match.format]


def _finished(match: MatchRecord) -> bool:
    """A team reached the wins it needed. Otherwise later games may be missing from the record."""
    wins = Counter(g.winner for g in match.games if g.winner)
    return max(wins.values(), default=0) > FORMAT_GAMES[match.format] // 2


def _test_day(matches: tuple[MatchRecord, ...], runs: int, date: str) -> list[Result]:
    known = known_before(matches, date)
    earlier = Counter(t for m in known.matches for g in m.games for t in (g.blue, g.red))
    return [score_game(m, g.number, us, known, runs)
            for m in sorted(matches, key=lambda x: x.id)
            if m.date == date and _whole(m) and all(earlier[t] >= MIN_TEAM_GAMES for t in m.team_names)
            for g in m.games for us in m.team_names]


def backtest(matches: Sequence[MatchRecord], runs: int = 400, workers: int = 1) -> list[Result]:
    dates = sorted({m.date for m in matches})
    job = partial(_test_day, tuple(matches), runs)
    days: list[list[Result]] = []
    if workers <= 1:
        days = [job(d) for d in dates]
    else:
        with ProcessPoolExecutor(workers) as pool:
            days = list(pool.map(job, dates))
    return [r for day in days for r in day]


@dataclass(frozen=True)
class Line:
    measure: str
    method: str
    mattered: float
    counted: float
    gap: float | None = None  # our rate minus this method's
    low: float | None = None  # 95% interval of that gap
    high: float | None = None

    @property
    def rate(self) -> float:
        return self.mattered / self.counted if self.counted else 0.0


def summarise(results: Sequence[Result], seed: int = 1, resamples: int = 2000) -> list[Line]:
    """Pooled rates, and the gap to each simple rule with an interval from resampling whole series."""
    out = []
    for measure in sorted({m for r in results for m in r.tallies}):
        by_series: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
        for r in results:
            for method, (got, counted) in r.tallies.get(measure, {}).items():
                cell = by_series[r.series][method]
                cell[0] += got
                cell[1] += counted
        ids = sorted(by_series)
        rng = random.Random(seed)
        draws = [Counter(rng.choices(ids, k=len(ids))) for _ in range(resamples)]

        def rate(rule: str, weights: Mapping[str, int]) -> float:
            hits = sum(w * by_series[s][rule][0] for s, w in weights.items())
            total = sum(w * by_series[s][rule][1] for s, w in weights.items())
            return hits / total if total else 0.0

        once = {s: 1 for s in ids}
        our_draws = [rate(OURS, d) for d in draws]
        for method in (OURS, POPULAR, MOST_PLAYED, OPEN_ALL, LIKELY, POOL):
            if not any(method in cells for cells in by_series.values()):
                continue
            got = sum(by_series[s][method][0] for s in ids)
            counted = sum(by_series[s][method][1] for s in ids)
            if method == OURS:
                out.append(Line(measure, method, got, counted))
                continue
            gaps = sorted(o - rate(method, d) for o, d in zip(our_draws, draws))
            out.append(Line(measure, method, got, counted, rate(OURS, once) - rate(method, once),
                            gaps[int(0.025 * resamples)], gaps[int(0.975 * resamples)]))
    return out


def report(results: Sequence[Result], source: str, runs: int) -> str:
    lines = [f"Suggestion test on {source} matches: {len({r.series for r in results})} series, "
             f"{len({(r.series, r.game) for r in results})} games, both teams' advice, {runs} runs each."]
    measure = None
    for x in summarise(results):
        if x.measure != measure:
            measure = x.measure
            games = sum(measure in r.tallies for r in results)
            lines += ["", f"{measure} ({games} sets of advice)"]
        rate = Rate(round(x.mattered), round(x.counted), "suggestions")
        gap = "" if x.gap is None else f"   ours is {100 * x.gap:+.1f} points ({100 * x.low:+.1f} to {100 * x.high:+.1f})"
        lines.append(f"  {x.method:<37}{x.rate:6.1%}  {rate}{gap}")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--data", choices=("auto", "grid", "sample"), default="auto")
    p.add_argument("--runs", type=int, default=400, help="simulated series per suggestion (the app uses 400)")
    p.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = p.parse_args()
    data = load_dataset(args.data)
    print(report(backtest(data.matches, args.runs, args.workers), data.source, args.runs))


if __name__ == "__main__":
    main()
