"""F6 Fearless deny recommendations.

Under hard Fearless a pick removes a champion from the opponent for the rest of the series,
while a ban lasts one game. This ranks:

- **Deny picks**: champions we can pick now that the opponent is likely to use and would miss.
  The score multiplies two things: the estimated chance that they pick it when it is open
  (scouting/openpicks.py, as for bans), and how much losing it raises the chance that one of their
  players is short of comfort picks (below the forecast threshold) in the remaining games. The second
  is measured with the F5 forecast run with and without that champion locked (same seed for both).
  Champions one of our own players can play come first: nobody can act on the others.
- **Bans**: champions the opponent is most likely to pick if they are left open, from its recent
  games and, where those are few, what all teams did lately (scouting/openpicks.py). Each shows the
  champion they fell back to when it was gone.

Every recommendation carries the numbers it rests on, with sample sizes and the forecast seed,
and says "low sample" when its scouting evidence is thin. Nothing unavailable is recommended.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from rifttessera.data.champions import ChampionList
from rifttessera.forecast.simulate import PlayerForecast, run_forecast
from rifttessera.model.live import auto_role
from rifttessera.scouting.common import Rate
from rifttessera.scouting.openpicks import OpenPicks
from rifttessera.scouting.shift import ShiftMap
from rifttessera.scouting.tendencies import DraftDNA
from rifttessera.series.locks import compute_locks
from rifttessera.series.models import FORMAT_GAMES, ROLES, Game, Phase, PoolEntry, Series, Tier
from rifttessera.series.rules import RuleSet

TIER_WEIGHT = {Tier.COMFORT: 1.0, Tier.PLAYABLE: 0.4, Tier.EMERGENCY: 0.1}
AT_LEAST = 12   # champions tried besides the opponent's comfort picks: the likeliest, ones we can play first
FULL_RUNS = 8   # with more champions than this, a quick pass chooses which get the full number of runs
BASE_HARM = 0.1  # what taking a likely pick is worth even when the forecast shows nobody running short


@dataclass(frozen=True)
class Recommendation:
    kind: str  # "pick" or "ban"
    champion: str
    score: float
    headline: str
    evidence: tuple[str, ...]
    low_sample: bool
    numbers: Mapping[str, object] = field(default_factory=dict)
    taker: str | None = None  # for a pick: our player who can play it
    usable: bool = True       # False for a pick that none of our players can play


@dataclass(frozen=True)
class Effect:
    """What one of our picks does to the opponent's later games."""
    short_gain: float    # rise in the share of runs short of comfort picks, summed over its owners and the later games
    comfort_drop: float  # comfort picks they lose on average, summed the same way
    worst: tuple[str, int, float, float] | None  # (player, game, share before, share after) where it hurts most

    def score(self, demand: float) -> float:
        """`demand`: how likely the opponent is to pick the champion if we leave it."""
        return round(demand * (max(self.short_gain, 0.0) + BASE_HARM), 4)

    @property
    def clear(self) -> bool:
        return self.worst is not None and self.worst[3] - self.worst[2] >= 0.05


@dataclass(frozen=True)
class DenyResult:
    game: int
    us: str
    them: str
    ruleset: str
    fearless_mode: str
    picks: tuple[Recommendation, ...]
    bans: tuple[Recommendation, ...]
    notes: tuple[str, ...]
    seed: int
    runs: int
    label: str = "estimate"


def _rate_text(r: Rate, min_sample: int) -> str:
    return f"{r}" + (" (low sample)" if r.low_sample(min_sample) else "")


def _owners(pools: Sequence[PoolEntry], champion: str) -> list[PoolEntry]:
    order = {Tier.COMFORT: 0, Tier.PLAYABLE: 1, Tier.EMERGENCY: 2}
    return sorted((e for e in pools if e.champion == champion), key=lambda e: (order[e.tier], e.player))


def target_game(series: Series) -> tuple[int, Game | None]:
    """The game the advice is for: the open game if there is one, else the next game."""
    if series.games and not series.games[-1].locked:
        return series.games[-1].number, series.games[-1]
    return len(series.games) + 1, None


def deny_recommendations(series: Series, ruleset: RuleSet, us: str, pools: Mapping[str, Sequence[PoolEntry]],
                         champions: ChampionList, dna: DraftDNA | None = None, shift: ShiftMap | None = None,
                         seed: int = 1, runs: int = 400, top: int = 5, threshold: int = 2,
                         win_points_pick: Mapping[str, float] | None = None,
                         open_rates: OpenPicks | None = None,
                         keep: frozenset[tuple[str, str]] = frozenset()) -> DenyResult:
    """`win_points_pick`: F4 change in our win estimate if we pick that champion now (only when it is our turn to pick).

    `keep` holds (kind, champion) pairs to report even when they rank below the top, such as pinned ones."""
    them = series.opponent_of(us)
    mode = ruleset.require("fearless_mode")
    n, game = target_game(series)
    max_games = FORMAT_GAMES[series.format]
    notes: list[str] = []
    if n > max_games:
        return DenyResult(n, us, them, ruleset.name, mode, (), (), ("The series has no games left.",), seed, runs)

    wins = Counter(g.winner for g in series.games if g.locked and g.winner)
    if (won := next((t for t, w in wins.items() if w > max_games // 2), None)) is not None:
        return DenyResult(n, us, them, ruleset.name, mode, (), (), (f"{won} has won the series, so there is nothing left to pick or ban.",), seed, runs)

    locked_games = tuple(g for g in series.games if g.locked and g.number < n)
    locks = compute_locks(series.games, ruleset, series.team_names, n)
    used = game.champions if game is not None else frozenset()
    their_pool = list(pools.get(them, ()))
    our_pool = list(pools.get(us, ()))
    min_sample = dna.min_sample if dna else 5
    if not their_pool:
        notes.append(f"No pool for {them}, so there is nothing to deny. Add one on the Pools page.")
    if open_rates and not open_rates.all_games:
        open_rates = None  # no matches at all to estimate from
    if dna is None:
        notes.append(f"No scouting data for {them}: recommendations rest on their pool only.")

    pick_rate: dict[str, Rate] = {s.champion: s.overall for s in (dna.picks if dna else ())}

    # ---------- deny picks ----------
    picks: list[Recommendation] = []
    if mode != "hard_fearless":
        notes.append(f"Under {mode.replace('_', ' ')} rules a pick does not take a champion away from the opponent, so there are no deny picks.")
    elif n >= max_games:
        notes.append(f"Game {n} is the last possible game, so a pick denies nothing later.")
    elif game is not None and len(game.picks(us)) >= len(ROLES):
        notes.append(f"Your picks for Game {n} are done, so there is nothing more to take away in this game.")
    elif their_pool:
        open_for_us = [c for c in sorted({e.champion for e in their_pool})
                       if c in champions and c not in used and c not in locks.locked_for(us)
                       and c not in locks.locked_for(them)]

        def demand(c: str) -> float:
            """Estimated chance they pick it when open. Without scouting data, their player's tier stands in."""
            return open_rates.estimate(c) if open_rates else TIER_WEIGHT[_owners(their_pool, c)[0].tier]

        picked = {t: {a.player for a in game.picks(t) if a.player} if game else set() for t in series.team_names}
        takers = {c: next((e for e in _owners(our_pool, c) if e.tier is not Tier.EMERGENCY and e.player not in picked[us]), None)
                  for c in open_for_us}
        ranked = sorted(open_for_us, key=lambda c: (bool(our_pool) and takers[c] is None, -demand(c), c))
        cands = [c for i, c in enumerate(ranked) if i < AT_LEAST or ("pick", c) in keep
                 or _owners(their_pool, c)[0].tier is Tier.COMFORT]
        teams = (series.team(us), series.team(them))
        # Simulate from the open game itself: its picks so far are locked, and the players who
        # made them do not pick again in it. Compare the starts of the later games.
        made = {a.champion for a in game.picks()} if game is not None else set()
        our_open = [r for r in ROLES if not game or r not in {a.role for a in game.picks(us)}]
        if not our_pool:
            notes.append(f"No pool for {us}, so it is not known which of these picks your players can play. Add one on the Pools page.")
        have = {e.player for e in our_pool}
        unknown = [p.name for p in series.team(us).players if our_pool and p.name not in have | picked[us]]
        if unknown:
            notes.append(f"No pool for {', '.join(unknown)}, so it is not known which of these picks they can play.")

        def simulate(n_sims: int, c: str | None = None) -> dict[str, PlayerForecast]:
            """Their players' later games, as things stand or once we take `c` in this game."""
            busy = {t: set(ps) for t, ps in picked.items()}
            if c:
                role = auto_role(champions.roles.get(c, ()), our_open)
                entry = takers[c]
                who = entry.player if entry else series.team(us).player_name(role)
                if who is not None:
                    busy[us].add(who)
            result = run_forecast(teams, pools, ruleset, series.format, seed=seed, n_sims=n_sims, threshold=threshold,
                                  played=locked_games, start_game=n, already_picked=busy,
                                  extra_locks={t: made | {c} if c else made for t in series.team_names})
            return {p.player: p for p in result.for_team(them)}

        def effects(champs: Sequence[str], n_sims: int) -> dict[str, Effect]:
            before, out = simulate(n_sims), {}
            for c in champs:
                after = simulate(n_sims, c)
                rows = [(o.player, gb.game, gb, gw) for o in _owners(their_pool, c) if o.player in before
                        for gb, gw in zip(before[o.player].games, after[o.player].games) if gb.game > n]
                out[c] = Effect(sum(gw.short_share - gb.short_share for _, _, gb, gw in rows),
                                sum(gb.comfort_mean - gw.comfort_mean for _, _, gb, gw in rows),
                                max(((p, g, gb.short_share, gw.short_share) for p, g, gb, gw in rows),
                                    key=lambda w: w[3] - w[2], default=None))
            return out

        def order(c: str, e: Effect) -> tuple[bool, float, str]:
            """Picks our players can make come first, then the highest score."""
            return bool(our_pool) and takers[c] is None, -e.score(demand(c)), c

        if len(cands) > FULL_RUNS:
            rough = effects(cands, max(1, runs // 4))
            cands.sort(key=lambda c: order(c, rough[c]))
            cands = [c for i, c in enumerate(cands) if i < FULL_RUNS or ("pick", c) in keep]
        effect = effects(cands, runs)
        cands.sort(key=lambda c: order(c, effect[c]))
        for c in (c for i, c in enumerate(cands) if i < top or ("pick", c) in keep):
            e, taker, owners, r = effect[c], takers[c], _owners(their_pool, c), pick_rate.get(c)
            main = owners[0]
            evidence = [f"In {main.player}'s pool ({main.tier.value})"
                        + (f"; also {', '.join(f'{o.player} ({o.tier.value})' for o in owners[1:])}" if len(owners) > 1 else ""),
                        f"{them} picked it in {_rate_text(r, min_sample)}" if r else f"No scouting record of {them} picking it (low sample)"]
            if open_rates:
                own = open_rates.own.get(c, Rate(0, 0))
                evidence.append(f"Estimate: {demand(c):.0%} chance per game that {them} picks it when it is open"
                                + (f" (recent games with it open: {_rate_text(own, min_sample)})" if own.total else ", going by what all teams pick"))
            usable = taker is not None or not our_pool
            later = "; taking it barely changes how often they run short later"
            if open_rates:
                later = f". {them} picks it in about {demand(c):.0%} of games when it is open, but losing it barely changes how often they run short later"
            if e.worst and e.worst[3] > e.worst[2]:
                player, g, share, now = e.worst
                if e.clear:
                    later = (f". {player} {'is then' if usable else 'would be'} more likely to run short in Game {g}: "
                             f"{now:.0%} of simulations, up from {share:.0%}")
                evidence.append(f"Forecast: {player} starts Game {g} with fewer than {threshold} comfort picks in "
                                f"{now:.0%} of simulated series, up from {share:.0%} ({runs} runs, seed {seed})")
            evidence.append(f"Comfort picks removed from {them} over Games {n + 1}-{max_games}: {max(e.comfort_drop, 0.0):.1f} on average")
            if taker:
                evidence.append(f"Cost to you: it uses up one of {taker.player}'s champions too, for the rest of the series")
            if win_points_pick and c in win_points_pick:
                pts = win_points_pick[c]
                evidence.append(f"Win estimate for this game if you pick it now: {'+' if pts >= 0 else '−'}{abs(pts):.1f} points")
            what = f"{main.player}'s {main.tier.value} pick" + (f" ({r.count}/{r.total} games)" if r else "")
            if usable:
                headline = f"Pick {c} yourself: it is {what}" + (f", and {taker.player} can play it ({taker.tier.value})" if taker else "")
            else:
                headline = f"{c} is {what}, but " + ("it is not in the pools we have for your players still to pick" if unknown
                                                      else "none of your players still to pick can play it")
            picks.append(Recommendation("pick", c, e.score(demand(c)), headline + later, tuple(evidence), r is None or r.low_sample(min_sample),
                                        {"short_gain": round(e.short_gain, 3), "comfort_drop": round(e.comfort_drop, 3),
                                         "estimate": round(demand(c), 4) if open_rates else None,
                                         "owner": main.player, "tier": main.tier.value,
                                         "pick_rate": None if r is None else {"count": r.count, "total": r.total},
                                         "worst": e.worst}, taker.player if taker else None, usable))

    # ---------- bans for this game ----------
    bans: list[Recommendation] = []
    col = next((c for c in shift.columns if c.number == n), None) if shift else None
    col_rate = dict(col.picks) if col else {}
    fallbacks = {f.primary: f for f in shift.fallbacks} if shift else {}
    scored = sorted(((round(open_rates.estimate(c), 4), c) for c in set(open_rates.own) | set(open_rates.everyone)
                     if c in champions and c not in used and c not in locks.locked_for(them)
                     and any(rates[c].count for rates in (open_rates.own, open_rates.everyone) if c in rates)),
                    key=lambda x: (-x[0], x[1])) if open_rates else []
    left = ruleset.steps_for(game.first)[len(game.actions):] if game is not None and ruleset.steps else None
    no_turns = game is not None and left is not None and (Phase.BAN, game.side_of(us)) not in left
    all_picked = game is not None and len(game.picks(them)) >= len(ROLES)
    over = no_turns or all_picked
    if over:
        scored = []
        notes.append(f"{them} have made all their picks for Game {n}, so there is nothing left to ban." if all_picked
                     else f"Your bans for Game {n} are done.")
    elif open_rates and not open_rates.team_games:
        notes.append(f"No games of {them} in the chosen matches, so the bans rest on what all teams pick.")
    pick_names = {p.champion for p in picks}
    for score, c in scored[:top] + [x for x in scored[top:] if ("ban", x[1]) in keep]:
        own = open_rates.own.get(c, Rate(0, 0)) if open_rates else Rate(0, 0)
        everyone = open_rates.everyone.get(c, Rate(0, 0, "chances")) if open_rates else Rate(0, 0, "chances")
        owners = _owners(their_pool, c)
        evidence = [f"{them}'s recent games with it open: picked in {_rate_text(own, min_sample)}" if own.total
                    else f"It was never open in {them}'s recent games" if open_rates and open_rates.team_games
                    else f"No games of {them} in the chosen matches",
                    f"All teams' recent chances to pick it: taken in {_rate_text(everyone, min_sample)} (one chance per team per game)",
                    f"Estimate: {score:.0%} chance {them} picks it if nobody bans it"]
        if c in col_rate and col and not col.low_sample:
            evidence.append(f"In Game {n} of past series: {col_rate[c]}")
        evidence.append(f"In {owners[0].player}'s pool ({owners[0].tier.value})" if owners
                        else f"Not in the pools we have for {them}'s players")
        fb = fallbacks.get(c)
        if fb and fb.replacements:
            alt, k = fb.replacements[0]
            evidence.append(f"When it was gone, {them} played {alt} at {fb.role} ({k} of {fb.unavailable} games)")
        if c in pick_names:
            evidence.append("A ban lasts one game; picking it instead denies it for the rest of the series (see deny picks)")
        # Lead with their own habit when there is enough of it, else with what all teams do.
        theirs = own.count > 0 and not own.low_sample(min_sample)
        r = own if theirs else everyone
        headline = f"Ban {c}: when it is open, " + (f"{them} picked it in {own} recently" if theirs
                                                     else f"teams picked it in {everyone} recently")
        if not own.count and not own.low_sample(min_sample):
            headline += f", though {them} did not ({own})"
        bans.append(Recommendation("ban", c, score, headline, tuple(evidence), r.low_sample(min_sample),
                                   {"rate": {"count": r.count, "total": r.total}, "own_habit": theirs, "estimate": score}))
    if not bans and dna is not None and not over:
        notes.append("No ban candidates: no champion with recent picks is still available.")

    return DenyResult(n, us, them, ruleset.name, mode, tuple(picks), tuple(bans), tuple(notes), seed, runs)
