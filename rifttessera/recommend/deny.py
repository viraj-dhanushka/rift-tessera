"""F6 Fearless deny recommendations.

Under hard Fearless a pick removes a champion from the opponent for the rest of the series,
while a ban lasts one game. This ranks:

- **Deny picks**: champions we can pick now that the opponent relies on later. Every comfort pick
  they have left is tried. Each one is scored by how much it raises the chance that an opponent
  player is short of comfort picks (below the forecast threshold) in the remaining games, measured
  with the F5 forecast run with and without that champion locked (same seed for both). Removing one
  of four comfort picks matters less than removing one of two, and this score reflects that.
  Champions one of our own players can play come first: nobody can act on the others.
- **Bans**: champions the opponent picks in this game number (F2 Shift Map) or, when it has too few
  games, overall (F1), with more weight on the ones their player knows best. Each shows the champion
  they fell back to when it was gone.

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
from rifttessera.scouting.shift import ShiftMap
from rifttessera.scouting.tendencies import DraftDNA
from rifttessera.series.locks import compute_locks
from rifttessera.series.models import FORMAT_GAMES, ROLES, Game, PoolEntry, Series, Tier
from rifttessera.series.rules import RuleSet

TIER_WEIGHT = {Tier.COMFORT: 1.0, Tier.PLAYABLE: 0.4, Tier.EMERGENCY: 0.1}
AT_LEAST = 8    # champions tried even when the opponent has fewer comfort picks left
FULL_RUNS = 12  # with more champions than this, a quick pass chooses which get the full number of runs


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

    @property
    def score(self) -> float:
        return round(self.short_gain + 0.01 * self.comfort_drop, 4)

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

        def prelim(c: str) -> float:
            best = _owners(their_pool, c)[0]
            r = pick_rate.get(c)
            return TIER_WEIGHT[best.tier] * (0.5 + (r.value or 0.0 if r else 0.0))

        ranked = sorted(open_for_us, key=lambda c: (-prelim(c), c))
        cands = [c for i, c in enumerate(ranked) if i < AT_LEAST or ("pick", c) in keep
                 or _owners(their_pool, c)[0].tier is Tier.COMFORT]
        teams = (series.team(us), series.team(them))
        # Simulate from the open game itself: its picks so far are locked, and the players who
        # made them do not pick again in it. Compare the starts of the later games.
        made = {a.champion for a in game.picks()} if game is not None else set()
        picked = {t: {a.player for a in game.picks(t) if a.player} if game else set() for t in series.team_names}
        our_open = [r for r in ROLES if not game or r not in {a.role for a in game.picks(us)}]
        takers = {c: next((e for e in _owners(our_pool, c) if e.tier is not Tier.EMERGENCY and e.player not in picked[us]), None)
                  for c in cands}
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
            """Picks our players can make and that clearly hurt come first, then the biggest effect."""
            return not (takers[c] and e.clear), -e.score, c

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
            worst, hurt = e.worst, ""
            if worst and worst[3] > worst[2]:
                player, g, share, now = worst
                hurt = f"in Game {g}: {now:.0%} of simulations, up from {share:.0%}"
                evidence.append(f"Forecast: {player} starts Game {g} with fewer than {threshold} comfort picks in "
                                f"{now:.0%} of simulated series, up from {share:.0%} ({runs} runs, seed {seed})")
            evidence.append(f"Comfort picks removed from {them} over Games {n + 1}-{max_games}: {e.comfort_drop:.1f} on average")
            if taker:
                evidence.append(f"Cost to you: it uses up one of {taker.player}'s champions too, for the rest of the series")
            if win_points_pick and c in win_points_pick:
                pts = win_points_pick[c]
                evidence.append(f"Win estimate for this game if you pick it now: {'+' if pts >= 0 else '−'}{abs(pts):.1f} points")
            usable = taker is not None or not our_pool
            what = f"{main.player}'s {main.tier.value} pick" + (f" ({r.count}/{r.total} games)" if r else "")
            if usable:
                headline = f"Pick {c} yourself: it is {what}" + (f", and {taker.player} can play it ({taker.tier.value})" if taker else "")
            else:
                headline = f"{c} is {what}, but " + ("it is not in the pools we have for your players still to pick" if unknown
                                                      else "none of your players still to pick can play it")
            headline += (f". {worst[0]} {'is then' if usable else 'would be'} more likely to run short {hurt}" if worst and e.clear
                         else f"; the forecast shows {them} still has comfort options later")
            picks.append(Recommendation("pick", c, e.score, headline, tuple(evidence), r is None or r.low_sample(min_sample),
                                        {"short_gain": round(e.short_gain, 3), "comfort_drop": round(e.comfort_drop, 3),
                                         "owner": main.player, "tier": main.tier.value,
                                         "pick_rate": None if r is None else {"count": r.count, "total": r.total},
                                         "worst": worst}, taker.player if taker else None, usable))

    # ---------- bans for this game ----------
    bans: list[Recommendation] = []
    col = next((c for c in shift.columns if c.number == n), None) if shift else None
    col_rate = dict(col.picks) if col else {}
    fallbacks = {f.primary: f for f in shift.fallbacks} if shift else {}
    can_ban = [c for c in sorted({e.champion for e in their_pool} | set(col_rate) | set(pick_rate))
               if c in champions and c not in used and c not in locks.locked_for(them)]
    scored = []
    # This game number's own counts. If nothing they picked in it is left, rank on all games instead.
    for own_counts in (True, False):
        for c in can_ban:
            r_game = col_rate.get(c, Rate(0, col.games)) if col and col.games else None
            use_game = own_counts and r_game is not None and not r_game.low_sample(min_sample)
            r = r_game if use_game else pick_rate.get(c)
            if r is None or not r.count:
                continue
            owners = _owners(their_pool, c)
            tier_w = TIER_WEIGHT[owners[0].tier] if owners else 0.2
            scored.append((round((r.value or 0) * (0.5 + tier_w), 4), c, r, use_game, r_game, owners))
        if scored:
            break
    scored.sort(key=lambda x: (-x[0], x[1]))
    pick_names = {p.champion for p in picks}
    for score, c, r, use_game, r_game, owners in scored[:top] + [x for x in scored[top:] if ("ban", x[1]) in keep]:
        where = f"in Game {n}" if use_game else "across all games"
        evidence = [f"{them} picked it {where}: {_rate_text(r, min_sample)}"]
        if r_game is not None and not use_game:
            evidence.append(f"Game {n} alone: {_rate_text(r_game, min_sample)}" + (", too few games to rank on" if r_game.low_sample(min_sample) else ""))
        if owners:
            evidence.append(f"In {owners[0].player}'s pool ({owners[0].tier.value})")
        fb = fallbacks.get(c)
        if fb and fb.replacements:
            alt, k = fb.replacements[0]
            evidence.append(f"When it was gone, {them} played {alt} at {fb.role} ({k} of {fb.unavailable} games)")
        if c in pick_names:
            evidence.append("A ban lasts one game; picking it instead denies it for the rest of the series (see deny picks)")
        headline = f"Ban {c}: {them} picked it in {r.count}/{r.total} games {where}"
        bans.append(Recommendation("ban", c, score, headline, tuple(evidence), r.low_sample(min_sample),
                                   {"rate": {"count": r.count, "total": r.total}, "game_specific": use_game}))
    if not bans and dna is not None:
        notes.append(f"No ban candidates: none of {them}'s picked champions is still available.")

    return DenyResult(n, us, them, ruleset.name, mode, tuple(picks), tuple(bans), tuple(notes), seed, runs)
