"""F4 win-probability model: an explainable logistic regression over draft states.

Each training row is one draft state: a game after k of its steps (k = 0 to the full draft),
labelled with whether blue won. Features use only what is known at that step: the two teams
(their form from *other* series), and the picks and bans placed so far. So the model can be
asked about any partial draft, and no feature can see the future (rule 6 in .junie/guidelines.md).

On real matches (`HistoryRule`) the model rates team strength better (recent form, a rating that
accounts for opponents, and the score of the series so far) and leaves the draft features out,
because they did not improve predictions there; every card carries that comparison.

The model is fitted with Newton's method (ridge-penalised), with no randomness: the same
matches give the same coefficients and the same version string.
"""
from __future__ import annotations

import hashlib
import math
import random
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from itertools import groupby
from typing import Iterable, Mapping, Sequence

from rifttessera.pools.derive import DEFAULT_RULE, PoolRule, derive_tiers
from rifttessera.series.models import DraftAction, MatchRecord, Phase, Player, PoolEntry, Side, Team, Tier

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
DRAFT_KEYS = KEYS[1:]  # these change as champions are placed; the rest are known before the draft
STRENGTH = (
    Feature("rating", "Team rating", "Average rating of the five players, blue minus red. Beating a stronger team raises it more. Known before the draft."),
    Feature("score", "Series score", "Games won so far in this series, blue minus red. Known before the draft."),
)
STRENGTH_KEYS = ("form", "rating", "score")
BY_KEY = {f.key: f for f in (*FEATURES, *STRENGTH)}
RATING_STEP = 0.24  # how far one result moves a player's rating (log-odds)


# ---------- feature extraction ----------

@dataclass(frozen=True)
class Context:
    """What the features need besides the draft: pools, team form and champion priority."""
    tiers: Mapping[tuple[str, str], Tier]  # (player, champion) -> tier
    comfort_by_team: Mapping[str, frozenset[str]]
    players_with_pool: frozenset[str]
    form: Mapping[str, float]  # team -> shrunk win rate
    priority: Mapping[str, float]  # champion -> presence rate in training games
    ratings: Mapping[str, float] = field(default_factory=dict)  # player -> rating; 0 is average or unknown


def pool_index(pools: Mapping[str, Sequence[PoolEntry]]) -> tuple[dict, dict, frozenset[str]]:
    tiers, comfort = {}, {}
    for team, entries in pools.items():
        comfort[team] = frozenset(e.champion for e in entries if e.tier is Tier.COMFORT)
        for e in entries:
            tiers[(e.player, e.champion)] = e.tier
    return tiers, comfort, frozenset(p for p, _ in tiers)


def side_values(actions: Sequence[DraftAction], blue: Team, red: Team, ctx: Context,
                form: Mapping[str, float] | None = None, score: tuple[int, int] = (0, 0)) -> dict[str, tuple[float, float]]:
    """Each feature's (blue, red) value for a draft state. Features are their difference."""
    form = ctx.form if form is None else form
    teams = {Side.BLUE: blue, Side.RED: red}
    out = {k: [0.0, 0.0] for k in BY_KEY}
    for i, side in enumerate((Side.BLUE, Side.RED)):
        t = teams[side]
        out["form"][i] = form.get(t.name, 0.5)
        out["rating"][i] = team_rating(ctx.ratings, [p.name for p in t.players])
        out["score"][i] = score[i]
        opp_comfort = ctx.comfort_by_team.get(teams[side.other].name, frozenset())
        for a in actions:
            if a.side is not side:
                continue
            if a.phase is Phase.BAN:
                out["denied"][i] += a.champion in opp_comfort
                continue
            player = a.player or t.player_name(a.role)
            tier = ctx.tiers.get((player, a.champion)) if player else None
            if tier is Tier.COMFORT:
                out["comfort"][i] += 1
            elif tier is Tier.PLAYABLE:
                out["playable"][i] += 1
            elif tier is None and player in ctx.players_with_pool:
                out["off_pool"][i] += 1  # only counted when we know this player's pool
            out["priority"][i] += ctx.priority.get(a.champion, 0.0)
    return {k: (v[0], v[1]) for k, v in out.items()}


def team_rating(ratings: Mapping[str, float], players: Sequence[str]) -> float:
    return sum(ratings.get(p, 0.0) for p in players) / len(players) if players else 0.0


def feature_vector(values: Mapping[str, tuple[float, float]], keys: Sequence[str] = KEYS) -> list[float]:
    return [values[k][0] - values[k][1] for k in keys]


# ---------- logistic regression ----------

def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting (the systems here are at most 9x9)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda row: abs(m[row][c]))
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
    keys: tuple[str, ...] = KEYS

    @property
    def uses_draft(self) -> bool:
        return any(k in DRAFT_KEYS for k in self.keys)

    def predict_vector(self, x: Sequence[float]) -> float:
        return _sigmoid(self.weights[0] + sum(w * v for w, v in zip(self.weights[1:], x)))

    def context_for(self, pools: Mapping[str, Sequence[PoolEntry]]) -> Context:
        """The model's form and priority, with the pools the app currently holds."""
        return Context(*pool_index(pools), self.ctx.form, self.ctx.priority, self.ctx.ratings)

    def estimate(self, actions: Sequence[DraftAction], blue: Team, red: Team,
                 ctx: Context | None = None, score: tuple[int, int] = (0, 0)) -> Estimate:
        ctx = ctx or self.ctx
        values = side_values(actions, blue, red, ctx, score=score)
        x = feature_vector(values, self.keys)
        p = self.predict_vector(x)
        factors = []
        for i, f in enumerate(BY_KEY[k] for k in self.keys):
            without = list(x)
            without[i] = 0.0
            pts = 100 * (p - self.predict_vector(without))
            b, r = values[f.key]
            factors.append(Factor(f.key, f.label, round(b, 3), round(r, 3), round(self.weights[i + 1], 4), round(pts, 2)))
        factors.sort(key=lambda factor: (-abs(factor.points), factor.key))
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


@dataclass(frozen=True)
class HistoryRule:
    """How features look back when training on real matches: only at games before the series."""
    form_games: int = 40      # a team's most recent games that count towards its form
    priority_games: int = 150  # the most recent games in the data used for champion priority
    min_team_games: int = 5   # a series is used only once both teams have this many earlier games
    min_player_games: int = 10  # a player's pool counts as known from this many earlier games
    pool: PoolRule = DEFAULT_RULE
    use_draft: bool = False   # let picks and bans move the estimate (see docs/GRID_DATA.md)


class _History:
    """What was known before each series, built by walking the matches in date order."""

    def __init__(self, rule: HistoryRule) -> None:
        self.rule = rule
        self.picks: dict[str, list[str]] = defaultdict(list)
        self.results: dict[str, deque] = defaultdict(lambda: deque(maxlen=rule.form_games))
        self.recent: deque = deque(maxlen=rule.priority_games)
        self.ratings: dict[str, float] = {}

    def ready(self, m: MatchRecord) -> bool:
        return all(len(self.results[t]) >= self.rule.min_team_games for t in m.team_names)

    def form(self) -> dict[str, float]:
        return {t: (sum(r) + 0.5 * FORM_PRIOR_GAMES) / (len(r) + FORM_PRIOR_GAMES) for t, r in self.results.items() if r}

    def priority(self) -> dict[str, float]:
        seen = Counter(c for champs in self.recent for c in champs)
        return {c: k / len(self.recent) for c, k in seen.items()}

    def context(self, m: MatchRecord) -> Context:
        tiers, comfort, known = {}, defaultdict(set), set()
        for g in m.games:
            for a in g.picks():
                if not a.player or a.player in known or len(self.picks[a.player]) < self.rule.min_player_games:
                    continue
                known.add(a.player)
                for c, t in derive_tiers(self.picks[a.player], self.rule.pool).items():
                    tiers[(a.player, c)] = t
                    if t is Tier.COMFORT:
                        comfort[g.team_on(a.side)].add(c)
        return Context(tiers, {t: frozenset(c) for t, c in comfort.items()}, frozenset(known), self.form(), self.priority(),
                       dict(self.ratings))

    def add_day(self, matches: Sequence[MatchRecord]) -> None:
        """Results join the history a whole day at a time: the order within a day is not known,
        so every series of the day starts from the ratings of the evening before."""
        start = dict(self.ratings)
        for m in matches:
            self._add(m, dict(start))

    def _add(self, m: MatchRecord, rated: dict[str, float]) -> None:
        for g in m.games:
            self.recent.append(g.champions)
            for a in g.picks():
                if a.player:  # a pick whose player is not known belongs to nobody's pool
                    self.picks[a.player].append(a.champion)
            if g.winner:
                for t in (g.blue, g.red):
                    self.results[t].append(g.winner == t)
                blue, red = ([a.player for a in g.picks(t) if a.player] for t in (g.blue, g.red))
                expected = _sigmoid(team_rating(rated, blue) - team_rating(rated, red))
                step = RATING_STEP * ((g.winner == g.blue) - expected)
                for players, change in ((blue, step), (red, -step)):
                    for p in players:
                        rated[p] = rated.get(p, 0.0) + change
                        self.ratings[p] = self.ratings.get(p, 0.0) + change


def _rows(matches: Sequence[MatchRecord], ctx: Context, leave_series_out: bool, keys: Sequence[str] = KEYS):
    """(features, label, step, total_steps, series id) for every state of every decided game."""
    out = []
    for m in matches:
        form = _form(matches, exclude=m.id) if leave_series_out else ctx.form
        teams = {m.team_a.name: m.team_a, m.team_b.name: m.team_b}
        won = Counter()
        for g in m.games:
            if not g.winner:
                continue
            if ctx.ratings:  # rate the five who play this game, not the series' usual lineup
                teams = {t: Team(t, tuple(Player(a.player, a.role) for a in g.picks(t) if a.player and a.role)) for t in teams}
            score = (won[g.blue], won[g.red])
            won[g.winner] += 1
            y = int(g.winner == g.blue)
            for k in range(len(g.actions) + 1):
                x = feature_vector(side_values(g.actions[:k], teams[g.blue], teams[g.red], ctx, form, score), keys)
                out.append((x, y, k, len(g.actions), m.id))
    return out


def _fit(rows, ridge: float) -> list[float]:
    # Each game contributes many near-identical states; weight them so every game counts once,
    # which keeps the ridge penalty meaningful for rare features.
    return fit_logistic([r[0] for r in rows], [r[1] for r in rows], ridge=ridge,
                        sample_weights=[1.0 / (r[3] + 1) for r in rows])


def _brier(pairs) -> float | None:
    return round(sum((p - y) ** 2 for p, y in pairs) / len(pairs), 4) if pairs else None


def _draft_test(rows, hold, ridge: float, runs: int = 2000) -> dict:
    """Held-out score with and without the draft features, full drafts. `gain` is how much lower the
    Brier score is with them; its 95% interval comes from resampling whole series (fixed seed)."""
    n = len(STRENGTH_KEYS)

    def predictions(cut):
        w = _fit([(r[0][:cut], *r[1:]) for r in rows], ridge)
        return [_sigmoid(w[0] + sum(a * b for a, b in zip(w[1:], r[0]))) for r in full]

    full = [r for r in hold if r[2] == r[3]]
    without, with_draft = predictions(n), predictions(None)
    by_series: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    for r, p, q in zip(full, without, with_draft):
        by_series[r[4]][0] += (p - r[1]) ** 2 - (q - r[1]) ** 2
        by_series[r[4]][1] += 1
    parts, rng = list(by_series.values()), random.Random(1)
    means = sorted(sum(d for d, _ in s) / sum(k for _, k in s)
                   for s in (rng.choices(parts, k=len(parts)) for _ in range(runs)))
    return {"brier_without": _brier([(p, r[1]) for p, r in zip(without, full)]),
            "brier_with": _brier([(q, r[1]) for q, r in zip(with_draft, full)]),
            "gain": round(sum(d for d, _ in parts) / len(full), 4),
            "gain_low": round(means[int(0.025 * runs)], 4), "gain_high": round(means[int(0.975 * runs)], 4)}


def train(matches: Sequence[MatchRecord], pools: Mapping[str, Sequence[PoolEntry]],
          holdout_share: float = 0.2, ridge: float = 1.0, bins: int = 5,
          history: HistoryRule | None = None) -> WinModel:
    """Train on the earlier series and report accuracy and calibration on the latest ones.

    With `history`, every feature of a series (pools, form, priority) comes only from matches on
    earlier days. Use it for real matches, whose pools are derived from the same games: without it a
    pick would help to put itself in the pool."""
    ordered = sorted(matches, key=lambda match: (match.date, match.id))
    if len(ordered) < 5:
        raise ValueError("not enough series to train and hold out")
    cut = max(1, round(len(ordered) * (1 - holdout_share)))
    train_ms, hold_ms = ordered[:cut], ordered[cut:]

    keys, draft_test = KEYS, None
    if history is None:
        ctx = Context(*pool_index(pools), _form(train_ms), _priority(train_ms))
        rows = _rows(train_ms, ctx, leave_series_out=True)
        hold = _rows(hold_ms, ctx, leave_series_out=False)
    else:
        past, by_part = _History(history), ([], [])
        used: tuple[list, list] = ([], [])
        first_held_out = ordered[min(cut, len(ordered) - 1)].date
        for date, day in groupby(ordered, key=lambda match: match.date):
            today, held = list(day), date >= first_held_out
            for m in today:
                if past.ready(m):
                    by_part[held].extend(_rows([m], past.context(m), leave_series_out=False, keys=(*STRENGTH_KEYS, *DRAFT_KEYS)))
                    used[held].append(m)
            past.add_day(today)
        (rows, hold), (train_ms, hold_ms) = by_part, used
        if not rows or not hold:
            raise ValueError("not enough earlier games to train and hold out")
        ctx = Context(*pool_index(pools), past.form(), past.priority(), dict(past.ratings))
        draft_test = {**_draft_test(rows, hold, ridge), "used": history.use_draft}
        if history.use_draft:
            keys = (*STRENGTH_KEYS, *DRAFT_KEYS)
        else:
            keys = STRENGTH_KEYS
            rows, hold = ([(r[0][:len(keys)], *r[1:]) for r in rs] for rs in (rows, hold))
    weights = _fit(rows, ridge)

    model = WinModel("", weights, ctx, {}, keys)
    final = [(model.predict_vector(x), y) for x, y, k, n, _ in hold if k == n]
    start = [(model.predict_vector(x), y) for x, y, k, n, _ in hold if k == 0]
    blue_rate = sum(r[1] for r in rows if r[2] == 0) / max(1, sum(1 for r in rows if r[2] == 0))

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
    digest = hashlib.sha1(repr((keys, ridge, *([history] if history else []), [m.id for m in train_ms], [round(w, 6) for w in weights])).encode()).hexdigest()[:8]
    version = f"win-v{1 if history is None else 2}-{digest}"
    patches = sorted({m.patch for m in train_ms})
    described = {} if history is None else {
        "form": f"Win rate in the last {history.form_games} games before the series (shrunk towards 50%), blue minus red.",
        "priority": f"Sum of the picked champions' pick-or-ban rate in the {history.priority_games} games before the series, blue minus red.",
    }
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
                    "accuracy_full_draft": accuracy(final), "brier_full_draft": _brier(final),
                    "brier_before_draft": _brier(start),
                    "brier_baseline": _brier([(blue_rate, y) for _, y in final]),
                    "baseline_text": f"always predict the training blue-side win rate ({blue_rate:.0%})"},
        "calibration": [{"lo": c.lo, "hi": c.hi, "games": c.games, "mean_predicted": c.mean_predicted,
                         "observed": c.observed} for c in calibration],
        "intercept": round(weights[0], 4),
        "features": [{"key": f.key, "label": f.label, "description": described.get(f.key, f.description), "weight": round(w, 4)}
                     for f, w in zip((BY_KEY[k] for k in keys), weights[1:])],
        **({"draft_test": draft_test} if draft_test else {}),
        "ridge": ridge,
    }
    return WinModel(version, weights, ctx, card, keys)
