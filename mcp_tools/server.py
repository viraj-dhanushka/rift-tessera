"""F13: read-only tools that let a coding agent (Junie, an agent in JetBrains Air, Claude Code) read the board.

They ask the running app, so the agent sees the same series as the coach. They only read: every request
is a GET, and nothing here can place a pick or change a pool. Start the app first, then:

    RIFT_URL=http://127.0.0.1:8000 python -m mcp_tools.server     (stdio)

With GRID data loaded, the answers contain GRID data. Its license requires the agent's provider to be
opted out of training and retention where the provider offers that.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date
from typing import Any
from urllib.parse import urlsplit

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

DEFAULT_URL = "http://127.0.0.1:8000"
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs every request otherwise
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

server = MCPServer("rift-tessera", instructions=(
    "Read-only view of a League of Legends draft board. Every rate has a count and a total: quote both. "
    "Forecasts, win chances and recommendations are estimates, never predictions of exact picks. "
    "A rate marked low is based on too few games to rely on. data_source says whether the matches are generated or real."))


def app_url() -> str:
    url = os.environ.get("RIFT_URL", DEFAULT_URL).rstrip("/")
    if urlsplit(url).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ToolError("RIFT_URL must be an app running on this computer")
    return url


def client() -> httpx.Client:
    return httpx.Client(base_url=app_url(), timeout=60, trust_env=False)  # never through a proxy


def get(path: str, **params: Any) -> dict[str, Any]:
    try:
        with client() as c:
            r = c.get(path, params={k: v for k, v in params.items() if v is not None})
    except httpx.TimeoutException:
        raise ToolError("Rift Tessera is still working on this. Try again in a moment, or ask for fewer runs.") from None
    except httpx.TransportError:
        raise ToolError(f"Rift Tessera is not answering at {app_url()}. Start the app, or set RIFT_URL to its address.") from None
    if r.is_error:
        try:
            detail = r.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = f"HTTP {r.status_code}"
        raise ToolError(detail if isinstance(detail, str) else "; ".join(f"{e['loc'][-1]}: {e['msg']}" for e in detail))
    try:
        body = r.json()
    except ValueError:
        body = None
    if r.status_code != 200 or not isinstance(body, dict) or "data_source" not in body:
        raise ToolError(f"What answers at {app_url()} does not look like Rift Tessera. Check RIFT_URL.")
    return body


def _path(series_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", series_id):
        raise ToolError("A series id has only letters, digits, - and _")
    return f"/api/series/{series_id}"


def _series(series_id: str) -> dict[str, Any]:
    return get(_path(series_id))


@server.tool(annotations=READ_ONLY)
def series_state(series_id: str = "demo") -> dict[str, Any]:
    """The draft board: score, games, whose turn it is, the open game's bans and picks, how many champions are locked, and the win estimate."""
    v = _series(series_id)
    win = {k: v["win"].get(k) for k in ("available", "label", "p_blue", "blue_team", "red_team", "version", "reason") if k in v["win"]}
    return {"series": v["series"], "ruleset": v["ruleset"]["name"], "games": v["games"], "open_game": v["game"],
            "turn": v["current_step"], "locked_champions": v["locked_count"], "conflicts": v["conflicts"],
            "win_estimate": win, "data_source": v["data_source"]}


@server.tool(annotations=READ_ONLY)
def remaining_pool(series_id: str = "demo", team: str | None = None) -> dict[str, Any]:
    """The champions each player can still pick, by tier, and how many of their pool are gone. One team, or both if none is named."""
    v = _series(series_id)
    if team is not None and team not in v["series"]["teams"]:
        raise ToolError(f"{team!r} is not in this series. Teams: {', '.join(v['series']['teams'])}")
    teams = []
    for t in v["pools"]:
        if team in (None, t["team"]):
            teams.append({"team": t["team"], "sources": t["sources"], "players": [
                {"player": p["player"], "role": p["role"], "has_pool": p["has_pool"],
                 "open": {tier: [e["champion"] for e in es if e["state"] == "available"] for tier, es in p["tiers"].items()},
                 "gone": sum(e["state"] != "available" for es in p["tiers"].values() for e in es)} for p in t["players"]]})
    return {"series": series_id, "game": v["viewing"], "teams": teams, "data_source": v["data_source"]}


@server.tool(annotations=READ_ONLY)
def opponent_tendencies(team: str, since: date | None = None, until: date | None = None, min_sample: int = 5) -> dict[str, Any]:
    """What a team repeats: its strongest pick and ban habits, how it changes in later Fearless games, and how predictable
    each role is. Works for any team, your own included. Dates are YYYY-MM-DD."""
    v = get("/api/scout", team=team, since=since and since.isoformat(), until=until and until.isoformat(), min_sample=min_sample)
    d, s = v["dna"], v["shift"]
    return {"team": team, "games": d["games"], "series": d["series"], "filter": v["filter"], "habits": d["top"],
            "fearless": {"series": s["series"], "summary": s["summary"], "saved_for_later": s["saved_for_later"],
                         "saved_rule": s["saved_rule"]["text"], "style": s["styles"]["summary"]},
            "predictability": v["predict"], "sources": d["sources"], "data_source": v["data_source"]}


@server.tool(annotations=READ_ONLY)
def forecast(series_id: str = "demo", runs: int = 1000, seed: int = 1, threshold: int = 2) -> dict[str, Any]:
    """Estimate of when each player runs short of comfort picks in the games still to come, from simulated series."""
    return get("/api/forecast", series=series_id, runs=runs, seed=seed, threshold=threshold)


@server.tool(annotations=READ_ONLY)
def recommendations(series_id: str = "demo") -> dict[str, Any]:
    """Suggested picks and bans for the open game, with who can play each pick and the evidence behind it."""
    return get(f"{_path(series_id)}/deny")


if __name__ == "__main__":
    server.run()
