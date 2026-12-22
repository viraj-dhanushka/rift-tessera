"""Rift Tessera web app: a thin JSON API over the rifttessera library, plus the Draft Room
and Scouting pages.

Run: uvicorn app.main:app --reload   (then open http://127.0.0.1:8000)

State is held in memory for one process. The demo series is built from generated sample
data (labelled "generated") so the app works with no GRID data and no keys (N1, N8).
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from rifttessera.data.sample import SampleData, generate
from rifttessera.data import sample as sample_module
from rifttessera.forecast.simulate import run_forecast
from rifttessera.model.live import live_estimate
from rifttessera.model.win import WinModel, train as train_win_model
from rifttessera.recommend.deny import deny_recommendations
from rifttessera.scouting.common import DEFAULT_MIN_SAMPLE
from rifttessera.scouting.shift import shift_map
from rifttessera.scouting.tendencies import draft_dna
from rifttessera.scouting.view import dna_view, filter_options, forecast_view, make_filter, shift_view
from rifttessera.series.auditlog import AuditLog
from rifttessera.series.models import ROLES, MatchRecord, Player, PoolEntry, Team
from rifttessera.series.rules import FEARLESS_MODES, RuleSetError, builtin_ruleset
from rifttessera.series.service import SeriesError, SeriesNotFound, SeriesService
from rifttessera.series.view import draft_view, ruleset_view

STATIC = Path(__file__).with_name("static")
ACTOR = "coach"
DEMO_ID = "demo"
DEMO_US, DEMO_THEM = "Granite Owls", "Ember Tide"


class AppState:
    def __init__(self, seed: int = 7) -> None:
        self.lock = threading.RLock()
        self.sample: SampleData = generate(seed)
        self.service = SeriesService(log=AuditLog())
        self.pools: dict[str, tuple[PoolEntry, ...]] = dict(self.sample.pools)
        self.us: dict[str, str] = {}
        self.labels: dict[str, str] = {}
        self.forecasts: dict[tuple, dict[str, Any]] = {}
        self.denies: dict[tuple, dict[str, Any]] = {}
        self.win: WinModel | None = None
        self.win_error = ""
        try:
            self.win = train_win_model(self.sample.matches, self.sample.pools)
        except ValueError as e:  # the bar is hidden and says why (F4)
            self.win_error = str(e)
        self._build_demo()

    def _build_demo(self) -> None:
        """A live Bo5 with Games 1 and 2 replayed from a generated sample series, Game 3 open."""
        match = _find_match(self.sample.matches, DEMO_US, DEMO_THEM)
        a, b = self.sample.team(DEMO_US), self.sample.team(DEMO_THEM)
        svc = self.service
        svc.create_series(DEMO_ID, "bo5", "hard_fearless", a, b, actor="sample-loader")
        self.us[DEMO_ID] = DEMO_US
        self.labels[DEMO_ID] = f"Sample: Games 1-2 replayed from generated series {match.id}"
        for g in match.games[:2]:
            svc.start_game(DEMO_ID, g.blue, actor="sample-loader")
            for act in g.actions:
                svc.place(DEMO_ID, act.champion, actor="sample-loader", role=act.role, player=act.player)
            svc.lock_game(DEMO_ID, g.number, actor="sample-loader", winner=g.winner)
        last = svc.get(DEMO_ID).games[-1]
        svc.start_game(DEMO_ID, svc.get(DEMO_ID).opponent_of(last.winner), actor="sample-loader")

    def team_for(self, name: str) -> Team:
        name = name.strip()
        for t in self.sample.teams:
            if t.name == name:
                return t
        if not name:
            raise SeriesError("a team needs a name")
        return Team(name, tuple(Player(f"{name} {r.capitalize()}", r) for r in ROLES))


def _find_match(matches: tuple[MatchRecord, ...], x: str, y: str) -> MatchRecord:
    candidates = [m for m in matches if set(m.team_names) == {x, y} and m.format == "bo5" and len(m.games) >= 3]
    # Prefer a series that is 1-1 after two games, so Games 3 to 5 are all still possible.
    for m in candidates:
        if m.games[0].winner != m.games[1].winner:
            return m
    if candidates:
        return candidates[0]
    raise RuntimeError(f"no generated Bo5 between {x} and {y}")


state = AppState()
app = FastAPI(title="Rift Tessera", version="0.1.0")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _run(fn, *args, **kwargs):
    with state.lock:
        try:
            return fn(*args, **kwargs)
        except SeriesNotFound as e:
            raise HTTPException(status_code=404, detail=str(e)) from None
        except (SeriesError, RuleSetError) as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
        except KeyError as e:
            raise HTTPException(status_code=404, detail=f"not found: {e.args[0]}") from None


def _view(series_id: str, game: int | None, us: str | None = None) -> dict[str, Any]:
    with state.lock:
        s = _run(state.service.get, series_id)
        perspective = us or state.us.get(series_id) or s.team_a.name
        if perspective not in s.team_names:
            raise HTTPException(status_code=404, detail=f"{perspective!r} is not in this series")
        state.us[series_id] = perspective
        view = _run(draft_view, state.service, series_id, game, perspective, state.pools)
        view["series"]["label"] = state.labels.get(series_id, "")
        s = state.service.get(series_id)
        game = s.game(view["viewing"]) if s.games else None
        step = state.service.next_step(series_id, game.number) if game is not None and not game.locked else None
        cs = view["current_step"]
        view["win"] = live_estimate(state.win, s, game, step, state.pools, state.service.champions,
                                    [t["champion"] for t in view["grid"] if t["can_place"]],
                                    cs["open_roles"] if cs else (), state.win_error)
        view["data_source"] = {"label": "generated", "seed": state.sample.seed,
                               "text": "Generated sample data. Not real match data."}
        return view


# ----- pages -----

@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/scout", include_in_schema=False)
def scout_page() -> FileResponse:
    return FileResponse(STATIC / "scout.html")


# ----- reference data -----

@app.get("/api/meta")
def meta() -> dict[str, Any]:
    with state.lock:
        return {
            "teams": [{"name": t.name, "has_pool": t.name in state.pools} for t in state.sample.teams],
            "rulesets": [ruleset_view(builtin_ruleset(m)) for m in FEARLESS_MODES],
            "formats": ["bo1", "bo3", "bo5"],
            "roles": list(ROLES),
            "data_source": {"label": "generated", "seed": state.sample.seed},
        }


@app.get("/api/series")
def list_series() -> list[dict[str, Any]]:
    with state.lock:
        out = []
        for s in state.service.all():
            sid = s.id
            out.append({"id": sid, "format": s.format, "mode": s.mode, "teams": list(s.team_names),
                        "ruleset": s.ruleset_name, "games": len(s.games), "label": state.labels.get(sid, "")})
        return out


class CreateSeries(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    format: str
    ruleset: str
    team_a: str = Field(min_length=1, max_length=40)
    team_b: str = Field(min_length=1, max_length=40)
    us: str | None = None
    blue: str | None = None


@app.post("/api/series")
def create_series(body: CreateSeries) -> dict[str, Any]:
    with state.lock:
        a, b = _run(state.team_for, body.team_a), _run(state.team_for, body.team_b)
        _run(state.service.create_series, body.id, body.format, body.ruleset, a, b, ACTOR)
        state.us[body.id] = body.us if body.us in (a.name, b.name) else a.name
        state.labels[body.id] = "New series"
        _run(state.service.start_game, body.id, body.blue if body.blue in (a.name, b.name) else a.name, ACTOR)
        return _view(body.id, None)


@app.get("/api/series/{series_id}")
def get_view(series_id: str, game: int | None = Query(default=None, ge=1, le=5),
             us: str | None = None) -> dict[str, Any]:
    return _view(series_id, game, us)


class Place(BaseModel):
    champion: str = Field(min_length=1, max_length=40)
    role: str | None = None
    game: int | None = None


@app.post("/api/series/{series_id}/place")
def place(series_id: str, body: Place) -> dict[str, Any]:
    _run(state.service.place, series_id, body.champion, ACTOR, role=body.role, game_no=body.game)
    return _view(series_id, body.game)


class GameRef(BaseModel):
    game: int | None = None


@app.post("/api/series/{series_id}/undo")
def undo(series_id: str, body: GameRef) -> dict[str, Any]:
    _run(state.service.undo, series_id, ACTOR, game_no=body.game)
    return _view(series_id, body.game)


@app.post("/api/series/{series_id}/redo")
def redo(series_id: str, body: GameRef) -> dict[str, Any]:
    _run(state.service.redo, series_id, ACTOR, game_no=body.game)
    return _view(series_id, body.game)


class Lock(BaseModel):
    game: int
    winner: str | None = None


@app.post("/api/series/{series_id}/lock")
def lock(series_id: str, body: Lock) -> dict[str, Any]:
    _run(state.service.lock_game, series_id, body.game, ACTOR, winner=body.winner or None)
    return _view(series_id, body.game)


class Reopen(BaseModel):
    game: int
    reason: str = Field(max_length=300)


@app.post("/api/series/{series_id}/reopen")
def reopen(series_id: str, body: Reopen) -> dict[str, Any]:
    _run(state.service.reopen_game, series_id, body.game, body.reason, ACTOR)
    return _view(series_id, body.game)


class StartGame(BaseModel):
    blue: str


@app.post("/api/series/{series_id}/start")
def start(series_id: str, body: StartGame) -> dict[str, Any]:
    g = _run(state.service.start_game, series_id, body.blue, ACTOR)
    return _view(series_id, g.number)


class Branch(BaseModel):
    upto_game: int = Field(ge=0, le=5)


@app.post("/api/series/{series_id}/branch")
def branch(series_id: str, body: Branch) -> dict[str, Any]:
    with state.lock:
        n = 1
        while f"{series_id}-plan{n}" in state.service:
            n += 1
        new_id = f"{series_id}-plan{n}"
        _run(state.service.branch, series_id, new_id, body.upto_game, ACTOR)
        state.us[new_id] = state.us.get(series_id) or _run(state.service.get, series_id).team_a.name
        state.labels[new_id] = f"Plan branch of {series_id} after Game {body.upto_game}"
        return _view(new_id, None)


@app.delete("/api/series/{series_id}")
def delete(series_id: str) -> dict[str, str]:
    _run(state.service.delete, series_id, ACTOR)
    return {"deleted": series_id}


@app.get("/api/series/{series_id}/log")
def log(series_id: str) -> list[dict[str, Any]]:
    with state.lock:
        _run(state.service.get, series_id)
        return [e.__dict__ for e in state.service.log.entries(series_id)]


@app.get("/api/series/{series_id}/log.jsonl", response_class=PlainTextResponse)
def log_export(series_id: str) -> PlainTextResponse:
    with state.lock:
        _run(state.service.get, series_id)
        text = state.service.log.export_jsonl(series_id)
    return PlainTextResponse(text, media_type="application/x-ndjson",
                             headers={"Content-Disposition": f'attachment; filename="{series_id}-log.jsonl"'})


# ----- scouting (F1, F2) and forecast (F5) -----

def _sample_team(name: str) -> Team:
    for t in state.sample.teams:
        if t.name == name:
            return t
    raise HTTPException(status_code=404, detail=f"no scouting data for team {name!r}")


@app.get("/api/scout")
def scout(team: str, patch: list[str] | None = Query(default=None), since: str | None = None,
          until: str | None = None, min_sample: int = Query(default=DEFAULT_MIN_SAMPLE, ge=1, le=50)) -> dict[str, Any]:
    """Draft DNA and Fearless Shift Map for one team, from the filtered games only."""
    _sample_team(team)
    flt = make_filter(patch, since, until)
    matches = state.sample.matches
    dna = draft_dna(matches, team, flt, min_sample)
    sm = shift_map(matches, team, flt, min_sample)
    return {
        "team": team,
        "data_source": {"label": "generated", "seed": state.sample.seed,
                        "text": "Generated sample data. Not real match data."},
        "filter": {"patches": list(flt.patches) if flt.patches else None, "since": flt.since,
                   "until": flt.until, "min_sample": min_sample},
        "options": filter_options(matches, team),
        "dna": dna_view(dna),
        "shift": shift_view(sm),
    }


@app.get("/api/forecast")
def forecast(us: str | None = None, them: str | None = None, series: str | None = None,
             format: str = "bo5", ruleset: str = "hard_fearless",
             seed: int = Query(default=1, ge=0, le=2**31 - 1), runs: int = Query(default=2000, ge=100, le=5000),
             threshold: int = Query(default=2, ge=1, le=5)) -> dict[str, Any]:
    """Pool exhaustion forecast for both teams. With `series`, starts from that series' locked games."""
    played: tuple = ()
    with state.lock:
        if series:
            s = _run(state.service.get, series)
            rs = state.service.ruleset(series)
            fmt = s.format
            mine = state.us.get(series, s.team_a.name)
            teams = (s.team(mine), s.team(s.opponent_of(mine)))
            for g in s.games:  # only the unbroken run of locked games counts as played
                if not g.locked:
                    break
                played += (g,)
            context = {"series": series, "played": len(played)}
        else:
            if not us or not them or us == them:
                raise HTTPException(status_code=422, detail="choose two different teams, or a series")
            teams = (_sample_team(us), _sample_team(them))
            rs = _run(builtin_ruleset, ruleset)
            fmt = format
            context = {"series": None, "played": 0}
        if fmt not in ("bo1", "bo3", "bo5"):
            raise HTTPException(status_code=422, detail=f"unknown format {fmt!r}")
        pools = dict(state.pools)
    key = (tuple(t.name for t in teams), rs.name, fmt, seed, runs, threshold,
           tuple((g.number, g.actions) for g in played))
    if key not in state.forecasts:
        fc = run_forecast(teams, pools, rs, fmt, seed=seed, n_sims=runs, threshold=threshold, played=played)
        if len(state.forecasts) > 64:
            state.forecasts.clear()
        state.forecasts[key] = forecast_view(fc, [t.name for t in teams])
    return {**state.forecasts[key], **context, "data_source": {"label": "generated", "seed": state.sample.seed}}


# ----- deny recommendations (F6) -----

@app.get("/api/series/{series_id}/deny")
def deny(series_id: str, us: str | None = None, seed: int = Query(default=1, ge=0, le=2**31 - 1),
         runs: int = Query(default=400, ge=100, le=2000)) -> dict[str, Any]:
    """Fearless deny picks and bans for the open (or next) game, from our side of the series."""
    view = _view(series_id, None, us)
    with state.lock:
        s = state.service.get(series_id)
        perspective = state.us[series_id]
        them = s.opponent_of(perspective)
        key = (series_id, perspective, seed, runs, s.games, tuple(sorted(state.pools.items())))
        if key not in state.denies:
            known = {t.name for m in state.sample.matches for t in (m.team_a, m.team_b)}
            dna = draft_dna(state.sample.matches, them) if them in known else None
            sm = shift_map(state.sample.matches, them) if them in known else None
            cs = view["current_step"]
            ours_now = bool(cs) and cs["team"] == perspective
            w = view["win"]
            points = ({c: v["points_for_acting"] for c, v in w["candidates"].items()}
                      if ours_now and w.get("available") else {})
            r = _run(deny_recommendations, s, state.service.ruleset(series_id), perspective, state.pools,
                     state.service.champions, dna, sm, seed=seed, runs=runs,
                     win_points_pick=points if cs and cs["phase"] == "pick" else None,
                     win_points_ban=points if cs and cs["phase"] == "ban" else None)
            if len(state.denies) > 64:
                state.denies.clear()
            state.denies[key] = {
                "label": r.label, "game": r.game, "us": r.us, "them": r.them, "ruleset": r.ruleset,
                "fearless_mode": r.fearless_mode, "seed": r.seed, "runs": r.runs, "notes": list(r.notes),
                "our_turn": {"phase": cs["phase"]} if ours_now else None,
                "scouting_games": dna.games if dna else 0,
                "picks": [_rec(x) for x in r.picks], "bans": [_rec(x) for x in r.bans],
            }
        return {**state.denies[key], "data_source": {"label": "generated", "seed": state.sample.seed}}


def _rec(x) -> dict[str, Any]:
    return {"kind": x.kind, "champion": x.champion, "score": x.score, "headline": x.headline,
            "evidence": list(x.evidence), "low_sample": x.low_sample}


# ----- win model (F4) -----

@app.get("/api/model/win")
def win_model_card() -> dict[str, Any]:
    if state.win is None:
        raise HTTPException(status_code=404, detail=f"no trained win model: {state.win_error or 'not trained'}")
    return {**state.win.card, "generator": {
        "text": ("Trained and tested on generated sample data. The generator gives blue a win chance from team "
                 f"strength (drawn from {sample_module.STRENGTH_RANGE[0]}-{sample_module.STRENGTH_RANGE[1]}), "
                 f"+{sample_module.BLUE_EDGE:.0%} for blue side, and +{sample_module.COMFORT_EDGE:.0%} per comfort pick "
                 "of difference. So this card shows whether training recovers known effects, not how well it "
                 "predicts real games."),
        "comfort_edge_points": round(100 * sample_module.COMFORT_EDGE, 1),
        "blue_edge_points": round(100 * sample_module.BLUE_EDGE, 1),
    }}
