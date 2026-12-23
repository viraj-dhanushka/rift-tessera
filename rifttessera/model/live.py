"""Live win estimate for the Draft Room (F4): the current estimate, why, and, when the model uses
the draft, what each move would do."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from rifttessera.data.champions import ChampionList
from rifttessera.series.models import DraftAction, Game, Phase, PoolEntry, Series, Side

from .win import Estimate, WinModel


def auto_role(champion_roles: Sequence[str], open_roles: Sequence[str]) -> str | None:
    """The champion's main role that is still open, else the first open role (as the Draft Room does)."""
    return next((r for r in champion_roles if r in open_roles), open_roles[0] if open_roles else None)


def _estimate_dict(e: Estimate) -> dict[str, Any]:
    return {"p_blue": e.p_blue, "version": e.version, "label": e.label, "base": e.base,
            "factors": [{"key": f.key, "label": f.label, "blue": f.blue, "red": f.red, "weight": f.weight,
                         "points": f.points, "favours": f.favours} for f in e.factors]}


def live_estimate(model: WinModel | None, series: Series, game: Game | None, step: tuple[Phase, Side] | None,
                  pools: Mapping[str, Sequence[PoolEntry]], champions: ChampionList,
                  placeable: Sequence[str], open_roles: Sequence[str], unavailable_reason: str = "") -> dict[str, Any]:
    """Estimate for the game's current state, plus the estimate after each placeable champion."""
    if model is None:
        return {"available": False, "reason": unavailable_reason or "no trained win model"}
    if game is None:
        return {"available": False, "reason": "no game started"}
    blue, red = series.team(game.blue), series.team(game.red)
    ctx = model.context_for(pools)
    before = [g.winner for g in series.games if g.number < game.number]
    score = (before.count(game.blue), before.count(game.red))
    now = model.estimate(game.actions, blue, red, ctx, score)
    out = {"available": True, **_estimate_dict(now), "blue_team": game.blue, "red_team": game.red,
           "winner": game.winner, "steps_done": len(game.actions), "uses_draft": model.uses_draft, "candidates": {}}
    if step is None or not model.uses_draft:  # no per-champion change to show if the draft is not in the model
        return out
    phase, side = step
    acting = blue if side is Side.BLUE else red
    sign = 1 if side is Side.BLUE else -1
    for name in placeable:
        role = auto_role(champions.roles.get(name, ()), open_roles) if phase is Phase.PICK else None
        player = acting.player_for(role).name if role and acting.player_for(role) else None
        action = DraftAction(phase, side, name, role, player)
        after = model.estimate(game.actions + (action,), blue, red, ctx, score)
        out["candidates"][name] = {"p_blue": after.p_blue, "role": role,
                                   "points_for_acting": round(sign * 100 * (after.p_blue - now.p_blue), 2)}
    return out
