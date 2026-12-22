"""F4 win-probability model: an explainable logistic regression over draft states.

Each training row is one draft state: a game after k of its steps (k = 0 to the full draft),
labelled with whether blue won. Features use only what is known at that step: the two teams
(their form from *other* series), and the picks and bans placed so far. So the model can be
asked about any partial draft, and no feature can see the future (rule 6 in .junie/guidelines.md).

The model is fitted with Newton's method (ridge-penalised), with no randomness: the same
matches give the same coefficients and the same version string.
"""
from __future__ import annotations

import hashlib
import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from rifttessera.series.models import DraftAction, MatchRecord, Phase, PoolEntry, Side, Team, Tier

FORM_PRIOR_GAMES = 6  # shrink team win rates towards 50% as if they had this many extra games


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    description: str


FEATURES: tuple[Feature, ...] = (
    Feature("form", "Team form", "Win rate in other series (shrunk towards 50%), blue minus red. Known before the draft."),
    Feature("comfort", "Comfort picks", "Picks from the player's comfort tier so far, blue minus red."),
    Feature("playable", "Playable picks", "Picks from the player's playable tier so far, blue minus red."),
    Feature("off_pool", "Off-pool picks", "Picks outside the player's pool so far, blue minus red."),
    Feature("denied", "Comfort denied by bans", "Bans that hit the other team's comfort champions so far, blue minus red."),
    Feature("priority", "Champion priority", "Sum of the picked champions' pick-or-ban rate in training games, blue minus red."),
)
KEYS = tuple(f.key for f in FEATURES)


# ---------- feature extraction ----------

@dataclass(frozen=True)
class Context:
    """What the features need besides the draft: pools, team form and champion priority."""
    tiers: Mapping[tuple[str, str], Tier]  # (player, champion) -> tier
    comfort_by_team: Mapping[str, frozenset[str]]
    players_with_pool: frozenset[str]
    form: Mapping[str, float]  # team -> shrunk win rate
    priority: Mapping[str, float]  # champion -> presence rate in training games


def pool_index(pools: Mapping[str, Sequence[PoolEntry]]) -> tuple[dict, dict, frozenset[str]]:
    tiers, comfort = {}, {}
    for team, entries in pools.items():
        comfort[team] = frozenset(e.champion for e in entries if e.tier is Tier.COMFORT)
        for e in entries:
            tiers[(e.player, e.champion)] = e.tier
    return tiers, comfort, frozenset(p for p, _ in tiers)


def side_values(actions: Sequence[DraftAction], blue: Team, red: Team, ctx: Context,
                form: Mapping[str, float] | None = None) -> dict[str, tuple[float, float]]:
    """Each feature's (blue, red) value for a draft state. Features are their difference."""
    form = ctx.form if form is None else form
    teams = {Side.BLUE: blue, Side.RED: red}
    out = {k: [0.0, 0.0] for k in KEYS}
    for i, side in enumerate((Side.BLUE, Side.RED)):
        t = teams[side]
        out["form"][i] = form.get(t.name, 0.5)
        opp_comfort = ctx.comfort_by_team.get(teams[side.other].name, frozenset())
        for a in actions:
            if a.side is not side:
                continue
            if a.phase is Phase.BAN:
                out["denied"][i] += a.champion in opp_comfort
                continue
            player = a.player or (t.player_for(a.role).name if a.role and t.player_for(a.role) else None)
            tier = ctx.tiers.get((player, a.champion)) if player else None
            if tier is Tier.COMFORT:
                out["comfort"][i] += 1
            elif tier is Tier.PLAYABLE:
                out["playable"][i] += 1
            elif tier is None and player in ctx.players_with_pool:
                out["off_pool"][i] += 1  # only counted when we know this player's pool
            out["priority"][i] += ctx.priority.get(a.champion, 0.0)
    return {k: (v[0], v[1]) for k, v in out.items()}


def feature_vector(values: Mapping[str, tuple[float, float]]) -> list[float]:
    return [values[k][0] - values[k][1] for k in KEYS]


# ---------- logistic regression ----------

def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting (the systems here are 7x7)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        if abs(m[c][c]) < 1e-12:
            raise ValueError("singular system while fitting the win model")
        for r in range(c + 1, n):
            f = m[r][c] / m[c][c]
            for k in range(c, n + 1):
                m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


def fit_logistic(xs: Sequence[Sequence[float]], ys: Sequence[int], ridge: float = 1.0,
                 iterations: int = 25, sample_weights: Sequence[float] | None = None) -> list[float]:
    """Weights [intercept, *features]; the intercept is not penalised."""
    n = len(xs[0]) + 1
    w = [0.0] * n
    sws = sample_weights or [1.0] * len(xs)
    for _ in range(iterations):
        grad = [0.0] * n
        hess = [[0.0] * n for _ in range(n)]
        for x, y, sw in zip(xs, ys, sws):
            row = (1.0, *x)
            p = _sigmoid(sum(wi * xi for wi, xi in zip(w, row)))
            g = sw * (p - y)
            s = sw * p * (1 - p)
            for i in range(n):
                grad[i] += g * row[i]
                for j in range(i, n):
                    hess[i][j] += s * row[i] * row[j]
        for i in range(n):
            for j in range(i):
                hess[i][j] = hess[j][i]
        for i in range(1, n):
            grad[i] += ridge * w[i]
            hess[i][i] += ridge
        step = _solve(hess, grad)
        w = [wi - si for wi, si in zip(w, step)]
        if max(abs(s) for s in step) < 1e-9:
            break
    return w


# ---------- model ----------

@dataclass(frozen=True)
class Factor:
    key: str
    label: str
    blue: float
    red: float
    weight: float
    points: float  # change in blue win % if this factor were neutral (0) instead

    @property
    def favours(self) -> str | None:
        if abs(self.points) < 0.05:
            return None
        return "blue" if self.points > 0 else "red"


@dataclass(frozen=True)
class Estimate:
    p_blue: float
    version: str
    label: str
    factors: tuple[Factor, ...]
    base: float  # blue win chance with every factor neutral (the side effect alone)


@dataclass(frozen=True)
class CalibrationBin:
    lo: float
    hi: float
    games: int
    mean_predicted: float | None
    observed: float | None


@dataclass
class WinModel:
    version: str
    weights: list[float]
    ctx: Context
    card: dict = field(repr=False)

    def predict_vector(self, x: Sequence[float]) -> float:
        return _sigmoid(self.weights[0] + sum(w * v for w, v in zip(self.weights[1:], x)))

    def context_for(self, pools: Mapping[str, Sequence[PoolEntry]]) -> Context:
        """The model's form and priority, with the pools the app currently holds."""
        return Context(*pool_index(pools), self.ctx.form, self.ctx.priority)

    def estimate(self, actions: Sequence[DraftAction], blue: Team, red: Team,
                 ctx: Context | None = None) -> Estimate:
        ctx = ctx or self.ctx
        values = side_values(actions, blue, red, ctx)
        x = feature_vector(values)
        p = self.predict_vector(x)
        factors = []
        for i, f in enumerate(FEATURES):
            without = list(x)
            without[i] = 0.0
            pts = 100 * (p - self.predict_vector(without))
            b, r = values[f.key]
            factors.append(Factor(f.key, f.label, round(b, 3), round(r, 3), round(self.weights[i + 1], 4), round(pts, 2)))
        factors.sort(key=lambda f: (-abs(f.points), f.key))
        return Estimate(round(p, 4), self.version, "estimate", tuple(factors), round(_sigmoid(self.weights[0]), 4))


def _form(matches: Iterable[MatchRecord], exclude: str | None = None) -> dict[str, float]:
    wins, games = Counter(), Counter()
    for m in matches:
        if m.id == exclude:
            continue
        for g in m.games:
            if not g.winner:
                continue
            for t in (g.blue, g.red):
                games[t] += 1
                wins[t] += g.winner == t
    return {t: (wins[t] + 0.5 * FORM_PRIOR_GAMES) / (games[t] + FORM_PRIOR_GAMES) for t in games}


def _priority(matches: Iterable[MatchRecord]) -> dict[str, float]:
    seen, n = Counter(), 0
    for m in matches:
        for g in m.games:
            n += 1
            seen.update(g.champions)
    return {c: k / n for c, k in seen.items()} if n else {}


def _rows(matches: Sequence[MatchRecord], ctx: Context, leave_series_out: bool):
    """(features, label, step, total_steps) for every state of every decided game."""
    out = []
    for m in matches:
        form = _form(matches, exclude=m.id) if leave_series_out else ctx.form
        teams = {m.team_a.name: m.team_a, m.team_b.name: m.team_b}
        for g in m.games:
            if not g.winner:
                continue
            y = int(g.winner == g.blue)
            for k in range(len(g.actions) + 1):
                x = feature_vector(side_values(g.actions[:k], teams[g.blue], teams[g.red], ctx, form))
                out.append((x, y, k, len(g.actions)))
    return out


def train(matches: Sequence[MatchRecord], pools: Mapping[str, Sequence[PoolEntry]],
          holdout_share: float = 0.2, ridge: float = 1.0, bins: int = 5) -> WinModel:
    """Train on the earlier series and report accuracy and calibration on the latest ones."""
    ordered = sorted(matches, key=lambda m: (m.date, m.id))
    if len(ordered) < 5:
        raise ValueError("not enough series to train and hold out")
    cut = max(1, round(len(ordered) * (1 - holdout_share)))
    train_ms, hold_ms = ordered[:cut], ordered[cut:]

    ctx = Context(*pool_index(pools), _form(train_ms), _priority(train_ms))
    rows = _rows(train_ms, ctx, leave_series_out=True)
    # Each game contributes many near-identical states; weight them so every game counts once,
    # which keeps the ridge penalty meaningful for rare features.
    weights = fit_logistic([r[0] for r in rows], [r[1] for r in rows], ridge=ridge,
                           sample_weights=[1.0 / (r[3] + 1) for r in rows])

    hold = _rows(hold_ms, ctx, leave_series_out=False)
    model = WinModel("", weights, ctx, {})
    final = [(model.predict_vector(x), y) for x, y, k, n in hold if k == n]
    start = [(model.predict_vector(x), y) for x, y, k, n in hold if k == 0]
    blue_rate = sum(r[1] for r in rows if r[2] == 0) / max(1, sum(1 for r in rows if r[2] == 0))

    def brier(pairs):
        return round(sum((p - y) ** 2 for p, y in pairs) / len(pairs), 4) if pairs else None

    def accuracy(pairs):
        return round(sum((p >= 0.5) == bool(y) for p, y in pairs) / len(pairs), 4) if pairs else None

    calibration = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        inside = [(p, y) for p, y in final if lo <= p < hi or (b == bins - 1 and p == 1.0)]
        calibration.append(CalibrationBin(lo, hi, len(inside),
                                          round(sum(p for p, _ in inside) / len(inside), 4) if inside else None,
                                          round(sum(y for _, y in inside) / len(inside), 4) if inside else None))

    sources = sorted({m.source for m in matches})
    digest = hashlib.sha1(repr((KEYS, ridge, [m.id for m in train_ms], [round(w, 6) for w in weights])).encode()).hexdigest()[:8]
    version = f"win-v1-{digest}"
    patches = sorted({m.patch for m in train_ms})
    card = {
        "version": version,
        "label": "estimate",
        "method": ("Logistic regression (ridge, Newton's method) on every draft state of every training game; "
                   "each game's states are weighted to count as one game"),
        "sources": sources,
        "training": {"series": len(train_ms), "games": sum(len(m.games) for m in train_ms), "states": len(rows),
                     "patches": patches, "first_date": train_ms[0].date, "last_date": train_ms[-1].date},
        "holdout": {"series": len(hold_ms), "games": len(final),
                    "first_date": hold_ms[0].date if hold_ms else None, "last_date": hold_ms[-1].date if hold_ms else None,
                    "accuracy_full_draft": accuracy(final), "brier_full_draft": brier(final),
                    "brier_before_draft": brier(start),
                    "brier_baseline": brier([(blue_rate, y) for _, y in final]),
                    "baseline_text": f"always predict the training blue-side win rate ({blue_rate:.0%})"},
        "calibration": [{"lo": c.lo, "hi": c.hi, "games": c.games, "mean_predicted": c.mean_predicted,
                         "observed": c.observed} for c in calibration],
        "intercept": round(weights[0], 4),
        "features": [{"key": f.key, "label": f.label, "description": f.description, "weight": round(w, 4)}
                     for f, w in zip(FEATURES, weights[1:])],
        "ridge": ridge,
    }
    return WinModel(version, weights, ctx, card)
