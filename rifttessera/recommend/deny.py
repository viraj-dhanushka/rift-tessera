"""F6 Fearless deny recommendations.

Under hard Fearless a pick removes a champion from the opponent for the rest of the series,
while a ban lasts one game. This ranks:

- **Deny picks**: champions we can pick now that the opponent relies on later. Each one is
  scored by how much it raises the chance that an opponent player is short of comfort picks
  (below the forecast threshold) in the remaining games, measured with the F5 forecast run with
  and without that champion locked (same seed for both). Removing one of four comfort picks
  matters less than removing one of two, and this score reflects that.
- **Bans**: champions the opponent picks in this game number (F2 Shift Map) or overall (F1),
  with the champion they fell back to when it was gone.

Every recommendation carries the numbers it rests on, with sample sizes and the forecast seed,
and says "low sample" when its scouting evidence is thin. Nothing unavailable is recommended.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from rifttessera.data.champions import ChampionList
from rifttessera.forecast.simulate import run_forecast
from rifttessera.model.live import auto_role
from rifttessera.series.models import ROLES
from rifttessera.scouting.common import Rate
from rifttessera.scouting.shift import ShiftMap
from rifttessera.scouting.tendencies import DraftDNA
from rifttessera.series.locks import compute_locks
from rifttessera.series.models import FORMAT_GAMES, Game, Phase, PoolEntry, Series, Tier
from rifttessera.series.rules import RuleSet

TIER_WEIGHT = {Tier.COMFORT: 1.0, Tier.PLAYABLE: 0.4, Tier.EMERGENCY: 0.1}


@dataclass(frozen=True)
class Recommendation:
    kind: str  # "pick" or "ban"
    champion: str
    score: float
    headline: str
    evidence: tuple[str, ...]
    low_sample: bool
    numbers: Mapping[str, object] = field(default_factory=dict)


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
                         seed: int = 1, runs: int = 400, shortlist: int = 8, top: int = 5, threshold: int = 2,
                         win_points_pick: Mapping[str, float] | None = None,
                         win_points_ban: Mapping[str, float] | None = None,
                         keep: frozenset[tuple[str, str]] = frozenset()) -> DenyResult:
    """`win_points_*`: F4 change in our win estimate if we place that champion now (only when it is our turn).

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
    elif their_pool:
        open_for_us = [c for c in sorted({e.champion for e in their_pool})
                       if c in champions and c not in used and c not in locks.locked_for(us)
                       and c not in locks.locked_for(them)]

        def prelim(c: str) -> float:
            best = _owners(their_pool, c)[0]
            r = pick_rate.get(c)
            return TIER_WEIGHT[best.tier] * (0.5 + (r.value or 0.0 if r else 0.0))

        ranked = sorted(open_for_us, key=lambda c: (-prelim(c), c))
        cands = ranked[:shortlist] + [c for c in ranked[shortlist:] if ("pick", c) in keep]
        teams = (series.team(us), series.team(them))
        # Simulate from the open game itself: its picks so far are locked, and the players who
        # made them do not pick again in it. Compare the starts of the later games.
        made = {a.champion for a in game.picks()} if game is not None else set()
        base_extra = {t: set(made) for t in series.team_names}
        picked = {t: {a.player for a in game.picks(t) if a.player} for t in series.team_names} if game else {}
        our_open = [r for r in ROLES if not game or r not in {a.role for a in game.picks(us)}]
        base = run_forecast(teams, pools, ruleset, series.format, seed=seed, n_sims=runs, threshold=threshold,
                            played=locked_games, start_game=n, extra_locks=base_extra, already_picked=picked)
        base_by_player = {p.player: p for p in base.for_team(them)}
        for c in cands:
            extra = {t: set(v) | {c} for t, v in base_extra.items()}
            role = auto_role(champions.roles.get(c, ()), our_open)
            ours = series.team(us).player_for(role) if role else None
            picked_c = {t: set(v) for t, v in picked.items()}
            if ours:
                picked_c.setdefault(us, set()).add(ours.name)
            with_c = run_forecast(teams, pools, ruleset, series.format, seed=seed, n_sims=runs, threshold=threshold,
                                  played=locked_games, start_game=n, extra_locks=extra, already_picked=picked_c)
            owners = _owners(their_pool, c)
            short_gain = 0.0   # summed over owners and later games: rise in share of runs short of comfort
            comfort_drop = 0.0
            worst = None       # (player, game, base share, new share)
            for o in owners:
                b = base_by_player.get(o.player)
                w = next((p for p in with_c.for_team(them) if p.player == o.player), None)
                if not b or not w:
                    continue
                for gb, gw in zip(b.games, w.games):
                    if gb.game <= n:
                        continue
                    gain = gw.short_share - gb.short_share
                    short_gain += gain
                    comfort_drop += gb.comfort_mean - gw.comfort_mean
                    if worst is None or gain > worst[3] - worst[2]:
                        worst = (o.player, gb.game, gb.short_share, gw.short_share)
            main = owners[0]
            r = pick_rate.get(c)
            low = r is None or r.low_sample(min_sample)
            evidence = [f"In {main.player}'s pool ({main.tier.value})"
                        + (f"; also {', '.join(f'{o.player} ({o.tier.value})' for o in owners[1:])}" if len(owners) > 1 else "")]
            evidence.append(f"{them} picked it in {_rate_text(r, min_sample)}" if r else f"No scouting record of {them} picking it (low sample)")
            if worst and worst[3] > worst[2]:
                pl, g, b_share, w_share = worst
                evidence.append(f"Forecast: {pl} starts Game {g} with fewer than {threshold} comfort picks in "
                                f"{w_share:.0%} of simulated series, up from {b_share:.0%} ({runs} runs, seed {seed})")
            evidence.append(f"Comfort picks removed from {them} over Games {n + 1}-{max_games}: {comfort_drop:.1f} on average")
            mine = _owners(our_pool, c)
            if mine:
                evidence.append(f"Cost to you: it is also in {mine[0].player}'s pool ({mine[0].tier.value}), and picking it locks it for you too")
            if win_points_pick and c in win_points_pick:
                pts = win_points_pick[c]
                evidence.append(f"Win estimate for this game if you pick it now: {'+' if pts >= 0 else '−'}{abs(pts):.1f} points")
            if worst and worst[3] - worst[2] >= 0.05:
                pl, g, b_share, w_share = worst
                tail = f". {pl} is then more likely to run short in Game {g}: {w_share:.0%} of simulations, up from {b_share:.0%}"
            else:
                tail = f"; the forecast shows {them} still has comfort options later"
            headline = (f"Pick {c} yourself: it is {main.player}'s {main.tier.value} pick"
                        + (f" ({r.count}/{r.total} games)" if r else "") + tail)
            score = round(short_gain + 0.01 * comfort_drop, 4)
            picks.append(Recommendation("pick", c, score, headline, tuple(evidence), low,
                                        {"short_gain": round(short_gain, 3), "comfort_drop": round(comfort_drop, 3),
                                         "owner": main.player, "tier": main.tier.value,
                                         "pick_rate": None if r is None else {"count": r.count, "total": r.total},
                                         "worst": worst, "cost_to_us": mine[0].player if mine else None}))
        picks.sort(key=lambda x: (-x.score, x.champion))
        picks = picks[:top] + [p for p in picks[top:] if ("pick", p.champion) in keep]

    # ---------- bans for this game ----------
    bans: list[Recommendation] = []
    col = next((c for c in shift.columns if c.number == n), None) if shift else None
    col_rate = {name: r for name, r in col.picks} if col else {}
    fallbacks = {f.primary: f for f in shift.fallbacks} if shift else {}
    can_ban = [c for c in sorted({e.champion for e in their_pool} | set(col_rate) | set(pick_rate))
               if c in champions and c not in used and c not in locks.locked_for(them)]
    scored = []
    for c in can_ban:
        r_game = col_rate.get(c)
        r_all = pick_rate.get(c)
        use_game = r_game is not None and not r_game.low_sample(min_sample)
        r = r_game if use_game else r_all
        if r is None or not r.count:
            continue
        owners = _owners(their_pool, c)
        tier_w = TIER_WEIGHT[owners[0].tier] if owners else 0.2
        scored.append((round((r.value or 0) * (0.5 + tier_w), 4), c, r, use_game, r_game, owners))
    scored.sort(key=lambda x: (-x[0], x[1]))
    pick_names = {p.champion for p in picks}
    for score, c, r, use_game, r_game, owners in scored[:top] + [x for x in scored[top:] if ("ban", x[1]) in keep]:
        where = f"in Game {n}" if use_game else "across all games"
        evidence = [f"{them} picked it {where}: {_rate_text(r, min_sample)}"]
        if r_game is not None and not use_game:
            evidence.append(f"Game {n} alone: {_rate_text(r_game, min_sample)}, too few games to rank on")
        if owners:
            evidence.append(f"In {owners[0].player}'s pool ({owners[0].tier.value})")
        fb = fallbacks.get(c)
        if fb and fb.replacements:
            alt, k = fb.replacements[0]
            evidence.append(f"When it was gone, {them} played {alt} at {fb.role} ({k} of {fb.unavailable} games)")
        if c in pick_names:
            evidence.append("A ban lasts one game; picking it instead denies it for the rest of the series (see deny picks)")
        if win_points_ban and c in win_points_ban and abs(win_points_ban[c]) >= 0.05:
            pts = win_points_ban[c]
            evidence.append(f"Win estimate if you ban it now: {'+' if pts >= 0 else '−'}{abs(pts):.1f} points")
        headline = f"Ban {c}: {them} picked it in {r.count}/{r.total} games {where}"
        bans.append(Recommendation("ban", c, score, headline, tuple(evidence), r.low_sample(min_sample),
                                   {"rate": {"count": r.count, "total": r.total}, "game_specific": use_game}))
    if not bans and dna is not None:
        notes.append(f"No ban candidates: none of {them}'s picked champions is still available.")

    return DenyResult(n, us, them, ruleset.name, mode, tuple(picks), tuple(bans), tuple(notes), seed, runs)
