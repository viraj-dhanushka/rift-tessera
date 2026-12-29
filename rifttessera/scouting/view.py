"""Scouting dashboard view model: F1 Draft DNA, F2 Shift Map and F5 forecast as JSON-ready data.

Every rate carries its count, total and a low-sample flag, so a screen can never show a bare
percentage. Front ends render this; they compute nothing.
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

from rifttessera.forecast.simulate import ForecastResult, risk_list
from rifttessera.series.models import MatchRecord

from .common import Filter, Rate
from .predict import RULE, Predictability
from .shift import ShiftMap
from .styles import StyleShift
from .tendencies import ChampionStats, DraftDNA


def rate(r: Rate, min_sample: int) -> dict[str, Any]:
    return {"count": r.count, "total": r.total, "unit": r.unit, "value": r.value,
            "low": r.low_sample(min_sample), "text": str(r)}


def _champ(s: ChampionStats, m: int) -> dict[str, Any]:
    return {"champion": s.champion, "overall": rate(s.overall, m), "blue": rate(s.blue, m),
            "red": rate(s.red, m), "rotation1": rate(s.rotation1, m),
            "roles": [{"role": r, "count": c} for r, c in s.roles]}


def dna_view(d: DraftDNA, limit: int = 10) -> dict[str, Any]:
    m = d.min_sample
    return {
        "team": d.team, "games": d.games, "series": d.series, "min_sample": m,
        "sources": list(d.sources),
        "top": [{"kind": t.kind, "text": t.text, "rate": rate(t.rate, m)} for t in d.top],
        "bans_by": [_champ(s, m) for s in d.bans_by[:limit]],
        "bans_against": [_champ(s, m) for s in d.bans_against[:limit]],
        "first_rotation_picks": [_champ(s, m) for s in d.first_rotation_picks[:limit]],
        "flex": [{"champion": f.champion, "roles": [{"role": r, "count": c} for r, c in f.roles]} for f in d.flex],
        "blind_counter": [{"role": b.role, "blind": rate(b.blind, m),
                           "counter": rate(Rate(b.blind.total - b.blind.count, b.blind.total), m)}
                          for b in d.blind_counter],
        "ban_pairs": [{"champions": list(p.champions), "side": p.side.value, "rate": rate(p.rate, m)}
                      for p in d.ban_pairs[:limit]],
    }


def predict_view(p: Predictability) -> dict[str, Any]:
    m = p.min_sample
    return {"team": p.team, "rule": RULE, "summary": p.summary, "overall": rate(p.overall, len(p.roles) * m), "others": rate(p.others, len(p.roles) * m),
            "roles": [{"role": r.role, "rate": rate(r.team, m), "others": rate(r.others, m), "clear": r.clear,
                       "expect": [{"champion": c, "rate": rate(x, m)} for c, x in r.expect]} for r in p.roles]}


def style_view(s: StyleShift, min_sample: int) -> dict[str, Any]:
    def r(x: Rate) -> dict[str, Any]:
        return rate(x, 5 * min_sample)  # five picks a game, and the minimum is in games
    return {"version": s.version, "source": s.source, "summary": s.summary, "unlisted": list(s.unlisted),
            "rows": [{"style": x.style, "name": x.name, "meaning": x.meaning, "games": [r(g) for g in x.games],
                      "early": r(x.early), "late": r(x.late), "all_early": r(x.all_early), "all_late": r(x.all_late),
                      "clear": x.clear} for x in s.rows]}


def shift_view(s: ShiftMap, styles: StyleShift) -> dict[str, Any]:
    m = s.min_sample
    saved = {p.champion for p in s.saved_for_later}
    return {
        "team": s.team, "series": s.series, "excluded_series": s.excluded_series, "min_sample": m,
        "columns": [{"number": c.number, "games": c.games, "low_sample": c.low_sample,
                     "picks": [{"champion": n, "rate": rate(r, m), "saved": n in saved} for n, r in c.picks],
                     "bans": [{"champion": n, "rate": rate(r, m)} for n, r in c.bans]}
                    for c in s.columns],
        "saved_rule": {"early_max": s.saved_rule.early_max, "late_min": s.saved_rule.late_min,
                       "text": str(s.saved_rule)},
        "saved_for_later": [{"champion": p.champion, "role": p.role, "early": rate(p.early, m),
                             "late": rate(p.late, m)} for p in s.saved_for_later],
        "fallbacks": [{"role": f.role, "primary": f.primary, "primary_rate": rate(f.primary_rate, m),
                       "unavailable": f.unavailable,
                       "replacements": [{"champion": c, "count": k} for c, k in f.replacements]}
                      for f in s.fallbacks],
        "summary": list(s.summary),
        "styles": style_view(styles, m),
    }


def forecast_view(fc: ForecastResult, teams: Sequence[str]) -> dict[str, Any]:
    return {
        "label": fc.label, "seed": fc.seed, "runs": fc.n_sims, "threshold": fc.threshold,
        "ruleset": fc.ruleset, "format": fc.format, "start_game": fc.start_game,
        "model": {"comfort_weight": fc.model.comfort_weight, "playable_weight": fc.model.playable_weight,
                  "emergency_weight": fc.model.emergency_weight, "bans_per_team": fc.model.bans_per_team},
        "no_pool": list(fc.no_pool),
        "teams": [{
            "team": t,
            "players": [{"player": p.player, "role": p.role, "pool_size": p.pool_size, "has_pool": p.has_pool,
                         "first_short_game": p.first_short_game,
                         "games": [{"game": o.game, "comfort_median": o.comfort_median, "comfort_p10": o.comfort_p10,
                                    "comfort_p90": o.comfort_p90, "total_median": o.total_median, "comfort_mean": o.comfort_mean, "short_share": o.short_share,
                                    "out_of_pool": o.out_of_pool} for o in p.games]}
                        for p in fc.for_team(t)],
            "risks": [r.text for r in risk_list(fc, t)],
        } for t in teams],
    }


def patch_key(patch: str) -> tuple:
    """Sort 15.9 before 15.10; names without numbers sort by their text."""
    return tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in patch.split("."))


def filter_options(matches: Iterable[MatchRecord], team: str | None = None) -> dict[str, Any]:
    ms = [m for m in matches if team is None or team in m.team_names]
    dates = sorted(m.date for m in ms)
    return {"patches": sorted({m.patch for m in ms}, key=patch_key),
            "first_date": dates[0] if dates else None, "last_date": dates[-1] if dates else None}


def make_filter(patches: Sequence[str] | None, since: str | None, until: str | None) -> Filter:
    return Filter(tuple(patches) if patches else None, since or None, until or None)
