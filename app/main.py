"""Rift Tessera web app: a thin JSON API over the rifttessera library, plus the Draft Room,
Series Budget, Scouting, Pools and Prep Sheet pages.

Run: uvicorn app.main:app --reload   (then open http://127.0.0.1:8000)

State is held in memory for one process. The app uses GRID matches if the local store has been
built (python -m rifttessera.data.grid). Otherwise it uses generated sample data, labelled
"generated", so it works with no GRID data and no keys (N1, N8). RIFT_DATA=sample forces that.
RIFT_PUBLIC=1 is for a public link: sample data only, and each visitor gets their own copy (app/visitors.py).
"""
from __future__ import annotations

import asyncio
import os
import threading
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.visitors import VisitorMiddleware, VisitorStates
from rifttessera.data.dataset import Dataset, derived_pools, load_dataset, sample_dataset
from rifttessera.data import sample as sample_module
from rifttessera.forecast.simulate import run_forecast
from rifttessera.model.live import live_estimate
from rifttessera.model.win import WinModel, train as train_win_model
from rifttessera.pools import importer, tables
from rifttessera.pools.derive import DEFAULT_RULE, PoolRule
from rifttessera.prepsheet.sheet import prep_sheet
from rifttessera.recommend.budget import Budget, BudgetError, Objective, budget_view, check_pick, situation, suggest_picks
from rifttessera.recommend.deny import deny_recommendations
from rifttessera.scouting.common import DEFAULT_MIN_SAMPLE, Filter, Rate
from rifttessera.scouting.macro import macro_view
from rifttessera.scouting.openpicks import open_picks
from rifttessera.scouting.predict import everyone_hits, predictability
from rifttessera.scouting.shift import shift_map
from rifttessera.scouting.styles import style_shift
from rifttessera.scouting.tendencies import draft_dna
from rifttessera.scouting.view import dna_view, filter_options, forecast_view, make_filter, predict_view, shift_view
from rifttessera.series.auditlog import AuditLog
from rifttessera.series.models import ROLES, MatchRecord, Player, PoolEntry, Side, Team, Tier
from rifttessera.series.rules import FEARLESS_MODES, RuleSetError, builtin_ruleset
from rifttessera.series.service import SeriesError, SeriesNotFound, SeriesService
from rifttessera.series.view import draft_view, ruleset_view

STATIC = Path(__file__).with_name("static")
ACTOR = "coach"
DEMO_ID = "demo"
DEMO_US, DEMO_THEM = "Granite Owls", "Ember Tide"  # the sample data's demo teams


class AppState:
    def __init__(self, data: Dataset | None = None, seed: int = 7, shared: AppState | None = None) -> None:
        """`shared`: take the trained model and ready-made results from this state instead of working them out again."""
        self.lock = threading.RLock()
        self.data = data or sample_dataset(seed)
        self.service = SeriesService(champions=self.data.champions, log=AuditLog())
        self.pools: dict[str, tuple[PoolEntry, ...]] = dict(self.data.pools)
        self.pool_undo: dict[str, list[tuple[PoolEntry, ...]]] = {}  # team -> earlier pools, latest last (F10)
        self.us: dict[str, str] = {}
        self.labels: dict[str, str] = {}
        self.forecasts: dict[tuple, dict[str, Any]] = {}
        self.denies: dict[tuple, dict[str, Any]] = {}
        self.guesses: dict[tuple, dict[str, Rate]] = {}  # filter -> how predictable all teams are (F9)
        self.budgets: dict[str, Budget] = {}  # plan branch -> its champion budget (F7)
        self.roots: dict[str, str] = {}       # plan branch -> the live series it came from
        self.budget_views: dict[tuple, dict[str, Any]] = {}
        self.win: WinModel | None = None
        self.win_error = ""
        if shared is not None:
            self.win, self.win_error = shared.win, shared.win_error
            self.forecasts, self.denies = dict(shared.forecasts), dict(shared.denies)
            self._build_demo()
            return
        try:
            self.win = train_win_model(self.data.matches, self.data.pools, history=self.data.history)
        except ValueError as e:  # the bar is hidden and says why (F4)
            self.win_error = str(e)
        self._build_demo()

    def _build_demo(self) -> None:
        """A live Bo5 with Games 1 and 2 replayed from a series in the data, Game 3 open."""
        data = self.data
        us, them = data.demo_teams
        match = next((m for m in data.matches if m.id == data.demo_match), None) or _find_match(data.matches, us, them)
        a, b = (match.team_a, match.team_b) if match.team_a.name == us else (match.team_b, match.team_a)
        svc = self.service
        svc.create_series(DEMO_ID, "bo5", "hard_fearless", a, b, actor="sample-loader")
        self.us[DEMO_ID] = us
        if data.seed is not None:
            self.labels[DEMO_ID] = f"Sample: Games 1-2 replayed from generated series {match.id}"
        else:
            self.labels[DEMO_ID] = (f"Demo: Games 1-2 replayed from {data.events.get(match.id, 'series ' + match.id)}, {match.date}. "
                                    "Pools, scouting and the win estimate use the whole data set, including the rest of this series")
        for g in match.games[:2]:
            svc.start_game(DEMO_ID, g.blue, actor="sample-loader", first=g.first)
            for act in g.actions:
                svc.place(DEMO_ID, act.champion, actor="sample-loader", role=act.role, player=act.player)
            svc.lock_game(DEMO_ID, g.number, actor="sample-loader", winner=g.winner)
        if data.demo_match and len(match.games) > 2:  # open Game 3 with its real sides and draft order
            blue, first = match.games[2].blue, match.games[2].first
        else:
            blue, first = svc.get(DEMO_ID).opponent_of(svc.get(DEMO_ID).games[-1].winner), Side.BLUE
        svc.start_game(DEMO_ID, blue, actor="sample-loader", first=first)

    def team_for(self, name: str) -> Team:
        name = name.strip()
        for t in self.data.teams:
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
    raise RuntimeError(f"no Bo5 between {x} and {y}")


PUBLIC = os.environ.get("RIFT_PUBLIC", "") == "1"
MAX_PUBLIC_SERIES = 40  # per visitor, plans included, so one visitor cannot fill the memory
MAX_PUBLIC_NOTES = 20_000  # characters of notes in one team's pool, for the same reason: undo keeps 20 pools per team


def public_states(limit: int = 200) -> VisitorStates:
    base = AppState(replace(load_dataset("sample"), own_copy=True))  # never GRID data on a public link: its license forbids it
    return VisitorStates(base, lambda: AppState(base.data, shared=base), limit)


# In public mode this is a stand-in that passes everything on to the current visitor's own AppState.
state: AppState = cast(Any, public_states()) if PUBLIC else AppState(load_dataset())
app = FastAPI(title="Rift Tessera", version="0.1.0")


@app.middleware("http")
async def revalidate(request, call_next):
    """Browsers must check for a newer page or script, so an update never runs against an old copy."""
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.exception_handler(RequestValidationError)
async def invalid(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """What is wrong with a request, without sending the input back: echoing a large body took seconds for everybody."""
    return JSONResponse({"detail": [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()[:20]]}, 422)


app.mount("/static", StaticFiles(directory=STATIC), name="static")

SLOW_AT_ONCE = asyncio.Semaphore(1)


async def _slow_slot():
    """Simulations are pure Python, so more at once only makes each of them slower. The rest wait here, not in a worker thread."""
    async with SLOW_AT_ONCE:
        yield


SLOW = [Depends(_slow_slot, scope="function")]


def _run(fn, *args, **kwargs):
    with state.lock:
        try:
            return fn(*args, **kwargs)
        except SeriesNotFound as e:
            raise HTTPException(status_code=404, detail=str(e)) from None
        except (SeriesError, RuleSetError, BudgetError) as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
        except KeyError as e:
            raise HTTPException(status_code=404, detail=f"not found: {e.args[0]}") from None


def _room_for_series() -> None:
    if PUBLIC and len(state.service.all()) >= MAX_PUBLIC_SERIES:
        raise HTTPException(status_code=409, detail=f"This demo keeps up to {MAX_PUBLIC_SERIES} series and plans. Delete a plan first.")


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
        view["data_source"] = state.data.info()
        return view


# ----- pages -----

@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/budget", include_in_schema=False)
def budget_page() -> FileResponse:
    return FileResponse(STATIC / "budget.html")


@app.get("/pools", include_in_schema=False)
def pools_page() -> FileResponse:
    return FileResponse(STATIC / "pools.html")


@app.get("/prep", include_in_schema=False)
def prep_page() -> FileResponse:
    return FileResponse(STATIC / "prep.html")


@app.get("/scout", include_in_schema=False)
def scout_page() -> FileResponse:
    return FileResponse(STATIC / "scout.html")


# ----- reference data -----

@app.get("/api/meta")
def meta() -> dict[str, Any]:
    with state.lock:
        return {
            "teams": [{"name": t.name, "has_pool": t.name in state.pools} for t in state.data.teams],
            "rulesets": [ruleset_view(builtin_ruleset(m)) for m in FEARLESS_MODES],
            "formats": ["bo1", "bo3", "bo5"],
            "roles": list(ROLES),
            "demo_teams": {"us": state.data.demo_teams[0], "them": state.data.demo_teams[1]},
            "data_source": state.data.info(),
        }


@app.get("/api/series")
def list_series() -> list[dict[str, Any]]:
    with state.lock:
        out = []
        for s in state.service.all():
            sid = s.id
            out.append({"id": sid, "format": s.format, "mode": s.mode, "teams": list(s.team_names),
                        "ruleset": s.ruleset_name, "games": len(s.games), "label": state.labels.get(sid, ""),
                        "root": state.roots.get(sid, sid),
                        "name": state.budgets[sid].name if sid in state.budgets else ""})
        return out


class CreateSeries(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    format: str = Field(max_length=40)
    ruleset: str = Field(max_length=40)
    team_a: str = Field(min_length=1, max_length=40)
    team_b: str = Field(min_length=1, max_length=40)
    us: str | None = None
    blue: str | None = None
    first: Side = Side.BLUE


@app.post("/api/series")
def create_series(body: CreateSeries) -> dict[str, Any]:
    with state.lock:
        _room_for_series()
        a, b = _run(state.team_for, body.team_a), _run(state.team_for, body.team_b)
        _run(state.service.create_series, body.id, body.format, body.ruleset, a, b, ACTOR)
        state.us[body.id] = body.us if body.us in (a.name, b.name) else a.name
        state.labels[body.id] = "New series"
        _run(state.service.start_game, body.id, body.blue if body.blue in (a.name, b.name) else a.name, ACTOR,
             first=body.first)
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
    first: Side = Side.BLUE  # which side starts the draft


@app.post("/api/series/{series_id}/start")
def start(series_id: str, body: StartGame) -> dict[str, Any]:
    g = _run(state.service.start_game, series_id, body.blue, ACTOR, first=body.first)
    return _view(series_id, g.number)


class Suggest(BaseModel):
    reserve: int = Field(default=2, ge=0, le=4)
    deny: float = Field(default=0.0, ge=0, le=1)


class Branch(BaseModel):
    upto_game: int = Field(ge=0, le=5)
    name: str = Field(default="", max_length=60)
    note: str = Field(default="", max_length=500)
    suggest: Suggest | None = None  # also fill the budget (F7)


@app.post("/api/series/{series_id}/branch", dependencies=SLOW)
def branch(series_id: str, body: Branch) -> dict[str, Any]:
    with state.lock:
        _room_for_series()
        n = 1
        while f"{series_id}-plan{n}" in state.service:
            n += 1
        new_id = f"{series_id}-plan{n}"
        _run(state.service.branch, series_id, new_id, body.upto_game, ACTOR)
        state.us[new_id] = state.us.get(series_id) or _run(state.service.get, series_id).team_a.name
        state.labels[new_id] = f"Plan branch of {series_id} after Game {body.upto_game}"
        state.roots[new_id] = state.roots.get(series_id, series_id)
        parent = state.budgets.get(series_id)
        name = body.name.strip() or f"Plan {n}"
        state.budgets[new_id] = (replace(parent, name=name, note=body.note.strip()) if parent
                                 else Budget(state.us[new_id], name, body.note.strip()))
        if body.suggest:
            try:
                _suggest(new_id, body.suggest)
            except HTTPException:  # nothing to plan: leave no half-made branch behind
                delete(new_id)
                raise
        return _view(new_id, None)


@app.delete("/api/series/{series_id}")
def delete(series_id: str) -> dict[str, str]:
    with state.lock:
        _run(state.service.delete, series_id, ACTOR)
        for d in (state.budgets, state.roots, state.labels, state.us):
            d.pop(series_id, None)
    return {"deleted": series_id}


# ----- series champion budget (F7) -----

def _plan(series_id: str) -> Budget:
    """The branch's budget. The live record has none, so it can never be changed by planning."""
    s = _run(state.service.get, series_id)
    if s.mode != "plan" or series_id not in state.budgets:
        raise HTTPException(status_code=409, detail="Plans live in branches. Create a plan from this series first.")
    return state.budgets[series_id]


def _situation(series_id: str, team: str):
    return _run(situation, _run(state.service.get, series_id), state.service.ruleset(series_id), team)


def _suggest(series_id: str, body: Suggest) -> None:
    b = _plan(series_id)
    objective = Objective(body.reserve, body.deny)
    picks, notes = _run(suggest_picks, _situation(series_id, b.team), state.pools, objective)
    state.budgets[series_id] = replace(b, objective=objective, picks=picks, notes=tuple(notes))
    state.service.log.append(series_id, "budget", f"Planned {sum(map(len, picks.values()))} picks "
                             f"(reserve {body.reserve}, deny weight {body.deny:g})", ACTOR)


def _budget_view(series_id: str, b: Budget) -> dict[str, Any]:
    """This budget checked against this series as it stands now."""
    s = _run(state.service.get, series_id)
    sit = _situation(series_id, b.team)
    key = (series_id, s, b.team, repr(b), tuple(sorted(state.pools.items())))
    if key not in state.budget_views:
        if len(state.budget_views) > 64:
            state.budget_views.clear()
        state.budget_views[key] = _run(budget_view, sit, b, state.pools)
    return state.budget_views[key]


@app.get("/api/series/{series_id}/budget", dependencies=SLOW)
def budget(series_id: str) -> dict[str, Any]:
    """A plan branch's champion budget. For a live series: the same forecast with no plan, to compare with."""
    with state.lock:
        s = _run(state.service.get, series_id)
        b = state.budgets.get(series_id) or Budget(state.us.get(series_id) or s.team_a.name, "No plan")
        return {**_budget_view(series_id, b), "id": series_id, "mode": s.mode, "root": state.roots.get(series_id, series_id),
                "format": s.format, "ruleset": s.ruleset_name, "wins": state.service.wins(series_id),
                "data_source": state.data.info()}


@app.post("/api/series/{series_id}/budget/suggest", dependencies=SLOW)
def budget_suggest(series_id: str, body: Suggest) -> dict[str, Any]:
    with state.lock:
        _suggest(series_id, body)
        return budget(series_id)


class PlanPick(BaseModel):
    player: str
    game: int = Field(ge=1, le=5)
    champion: str | None = None  # null clears the slot


@app.post("/api/series/{series_id}/budget/pick", dependencies=SLOW)
def budget_pick(series_id: str, body: PlanPick) -> dict[str, Any]:
    with state.lock:
        b = _plan(series_id)
        if body.player not in {p.name for p in _run(state.service.get, series_id).team(b.team).players}:
            raise HTTPException(status_code=409, detail=f"That player does not play for {b.team}.")
        champion = None
        if body.champion:
            champion = state.service.champions.match(body.champion)
            if champion is None:
                raise HTTPException(status_code=409, detail=f"{body.champion!r} is not in the champion list")
            _run(check_pick, _situation(series_id, b.team), b, body.player, body.game, champion)
        state.budgets[series_id] = b.with_pick(body.player, body.game, champion)
        state.service.log.append(series_id, "budget", f"Game {body.game}, {body.player}: " +
                                 (f"planned {champion}" if champion else "cleared"), ACTOR)
        return budget(series_id)


class PlanText(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    note: str = Field(default="", max_length=500)


@app.put("/api/series/{series_id}/budget", dependencies=SLOW)
def budget_text(series_id: str, body: PlanText) -> dict[str, Any]:
    with state.lock:
        b = _plan(series_id)
        state.budgets[series_id] = replace(b, name=body.name.strip() or b.name, note=body.note.strip())
        return budget(series_id)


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

def _known_team(name: str) -> Team:
    for t in state.data.teams:
        if t.name == name:
            return t
    raise HTTPException(status_code=404, detail=f"no scouting data for team {name!r}")


def _source_names(sources: tuple[str, ...]) -> list[str]:
    """Series IDs with the event, date and teams where the data has them."""
    by_key = {f"{m.source}:{m.id}": m for m in state.data.matches if m.id in state.data.events}
    return [f"{s} · {m.date} · {state.data.events[m.id]} · {' vs '.join(m.team_names)}" if (m := by_key.get(s)) else s
            for s in sources]


def _day(d: date | None) -> str | None:
    return d.isoformat() if d else None


@app.get("/api/scout")
def scout(team: str, patch: list[str] | None = Query(default=None), since: date | None = None,
          until: date | None = None, min_sample: int = Query(default=DEFAULT_MIN_SAMPLE, ge=1, le=50)) -> dict[str, Any]:
    """Draft DNA, Fearless Shift Map and predictability for one team, from the filtered games only."""
    _known_team(team)
    flt = make_filter(patch, _day(since), _day(until))
    matches = state.data.matches
    dna = draft_dna(matches, team, flt, min_sample)
    sm = shift_map(matches, team, flt, min_sample)
    key = (flt, min_sample)
    with state.lock:
        if key not in state.guesses:
            if len(state.guesses) > 16:
                state.guesses.clear()
            state.guesses[key] = everyone_hits(matches, flt, min_sample)
        everyone = state.guesses[key]
    return {
        "team": team,
        "data_source": state.data.info(),
        "filter": {"patches": list(flt.patches) if flt.patches else None, "since": flt.since,
                   "until": flt.until, "min_sample": min_sample},
        "options": filter_options(matches, team),
        "dna": {**dna_view(dna), "sources": _source_names(dna.sources)},
        "shift": shift_view(sm, style_shift(matches, team, flt, min_sample)),
        "predict": predict_view(predictability(matches, team, flt, min_sample, everyone)),
        "macro": macro_view(matches, state.data.early, team, None, flt, min_sample),
    }


@app.get("/api/macro")
def macro(team: str, champion: str, patch: list[str] | None = Query(default=None), since: date | None = None,
          until: date | None = None, min_sample: int = Query(default=DEFAULT_MIN_SAMPLE, ge=1, le=50)) -> dict[str, Any]:
    """Macro context card (F8): how this team's early game goes with this champion, and without it."""
    _known_team(team)
    name = state.service.champions.match(champion)
    if name is None:
        raise HTTPException(status_code=404, detail=f"{champion!r} is not in the champion list")
    card = macro_view(state.data.matches, state.data.early, team, name, make_filter(patch, _day(since), _day(until)), min_sample)
    for g in card["from_games"]:
        g["event"] = state.data.events.get(g["series"], "")
    return {**card, "data_source": state.data.info()}


@app.get("/api/forecast", dependencies=SLOW)
def forecast(us: str | None = None, them: str | None = None, series: str | None = None,
             fmt: str = Query(default="bo5", alias="format"), ruleset: str = "hard_fearless",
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
            teams = (_known_team(us), _known_team(them))
            rs = _run(builtin_ruleset, ruleset)
            context = {"series": None, "played": 0}
        if fmt not in ("bo1", "bo3", "bo5"):
            raise HTTPException(status_code=422, detail=f"unknown format {fmt!r}")
        pools = dict(state.pools)
    key = (teams, tuple(pools.get(t.name, ()) for t in teams), rs.name, fmt, seed, runs, threshold,
           tuple((g.number, g.actions) for g in played))
    if key not in state.forecasts:
        fc = run_forecast(teams, pools, rs, fmt, seed=seed, n_sims=runs, threshold=threshold, played=played)
        if len(state.forecasts) > 64:
            state.forecasts.clear()
        state.forecasts[key] = forecast_view(fc, [t.name for t in teams])
    return {**state.forecasts[key], **context, "data_source": state.data.info()}


# ----- deny recommendations (F6) -----

@app.get("/api/series/{series_id}/deny", dependencies=SLOW)
def deny(series_id: str, us: str | None = None, seed: int = Query(default=1, ge=0, le=2**31 - 1),
         runs: int = Query(default=400, ge=100, le=2000)) -> dict[str, Any]:
    """Fearless deny picks and bans for the open (or next) game, from our side of the series."""
    return _deny(series_id, us, seed, runs)


def _known(name: str) -> bool:
    return any(name in m.team_names for m in state.data.matches)


def _deny(series_id: str, us: str | None, seed: int = 1, runs: int = 400, flt: Filter = Filter(),
          keep: frozenset[tuple[str, str]] = frozenset()) -> dict[str, Any]:
    view = _view(series_id, None, us)
    with state.lock:
        s = state.service.get(series_id)
        perspective = state.us[series_id]
        them = s.opponent_of(perspective)
        key = (series_id, perspective, seed, runs, flt, keep, s.games, tuple(sorted(state.pools.items())))
        if key not in state.denies:
            known = _known(them)
            dna = draft_dna(state.data.matches, them, flt) if known else None
            # Every champion they picked in each game number, not only the top ones the Scouting page shows.
            sm = shift_map(state.data.matches, them, flt, top_n=len(state.service.champions.names)) if known else None
            cs = view["current_step"]
            ours_now = bool(cs) and cs["team"] == perspective
            w = view["win"]
            points = ({c: v["points_for_acting"] for c, v in w["candidates"].items()}
                      if ours_now and w.get("available") else {})
            r = _run(deny_recommendations, s, state.service.ruleset(series_id), perspective, state.pools,
                     state.service.champions, dna, sm, seed=seed, runs=runs, keep=keep,
                     win_points_pick=points,
                     open_rates=open_picks(state.data.matches, them, flt) if known else None)
            if len(state.denies) > 64:
                state.denies.clear()
            state.denies[key] = {
                "label": r.label, "game": r.game, "us": r.us, "them": r.them, "ruleset": r.ruleset,
                "fearless_mode": r.fearless_mode, "seed": r.seed, "runs": r.runs, "notes": list(r.notes),
                "our_turn": {"phase": cs["phase"]} if ours_now else None,
                "scouting_games": dna.games if dna else 0,
                "picks": [_rec(x) for x in r.picks], "bans": [_rec(x) for x in r.bans],
            }
        return {**state.denies[key], "data_source": state.data.info()}


def _rec(x) -> dict[str, Any]:
    return {"kind": x.kind, "champion": x.champion, "score": x.score, "headline": x.headline,
            "evidence": list(x.evidence), "low_sample": x.low_sample, "taker": x.taker, "usable": x.usable}


# ----- pool import and editor (F10) -----

def _pool_teams() -> dict[str, Team]:
    """Every team that can have a pool: those in the data, then any typed in for a series."""
    teams = {t.name: t for t in state.data.teams}
    for s in state.service.all():
        for t in (s.team_a, s.team_b):
            teams.setdefault(t.name, t)
    return teams


def _pool_team(name: str) -> Team:
    team = _pool_teams().get(name)
    if team is None:
        raise HTTPException(status_code=404, detail=f"no team called {name!r}")
    return team


def _set_pool(team: Team, entries: tuple[PoolEntry, ...]) -> None:
    if PUBLIC and sum(len(e.note) for e in entries) > MAX_PUBLIC_NOTES:
        raise HTTPException(status_code=409, detail=f"This demo keeps up to {MAX_PUBLIC_NOTES:,} characters of notes per team. Shorten the notes first.")
    before = state.pools.get(team.name, ())
    if importer.ordered(entries, team) == importer.ordered(before, team):
        return
    state.pool_undo[team.name] = [*state.pool_undo.get(team.name, []), before][-20:]
    _store_pool(team.name, entries)


def _store_pool(name: str, entries: tuple[PoolEntry, ...]) -> None:
    if entries:
        state.pools[name] = entries
    else:
        state.pools.pop(name, None)  # "no pool", which the other pages already say


def _entry_view(e: PoolEntry) -> dict[str, Any]:
    # A win rate never travels without its games.
    return {"champion": e.champion, "tier": e.tier.value, "games": e.games,
            "win_rate": e.win_rate if e.games else None, "note": e.note, "source": e.source}


def _pool_view(team: Team) -> dict[str, Any]:
    entries = importer.ordered(state.pools.get(team.name, ()), team)
    return {
        "team": team.name,
        "players": [{"player": p.name, "role": p.role, "entries": [_entry_view(e) for e in entries if e.player == p.name]}
                    for p in team.players],
        "sources": sorted({e.source for e in entries}), "entries": len(entries),
        "can_undo": bool(state.pool_undo.get(team.name)),
        "can_reset": entries != importer.ordered(state.data.pools.get(team.name, ()), team),
        "in_data": team.name in {t.name for t in state.data.teams},
    }


@app.get("/api/pools")
def pools_view(team: str | None = None) -> dict[str, Any]:
    with state.lock:
        teams = _pool_teams()
        name = team or state.us.get(DEMO_ID) or state.data.demo_teams[0]
        return {**_pool_view(_pool_team(name)), "teams": [{"name": n, "has_pool": n in state.pools} for n in teams],
                "champions": sorted(state.service.champions.names), "limits": tables.LIMITS,
                "derive": {"window": DEFAULT_RULE.window, "comfort_min": DEFAULT_RULE.comfort_min,
                           "playable_min": DEFAULT_RULE.playable_min},
                "data_source": state.data.info()}


class PoolEdit(BaseModel):
    team: str
    player: str
    champion: str = Field(max_length=60)
    tier: Tier | None = None  # None leaves the tier or note as it is
    note: str | None = Field(default=None, max_length=tables.MAX_CELL)
    new: bool = False  # adding: refuse if the player already has the champion


@app.post("/api/pools/entry")
def pool_entry(body: PoolEdit) -> dict[str, Any]:
    with state.lock:
        team = _pool_team(body.team)
        if body.player not in {p.name for p in team.players}:
            raise HTTPException(status_code=404, detail=f"{body.player!r} is not on {team.name}'s roster")
        champion = state.service.champions.match(body.champion)
        if champion is None:
            near = importer.suggest(body.champion, state.service.champions)
            raise HTTPException(status_code=409, detail=f"{body.champion!r} is not in the champion list." +
                                (f" Did you mean {' or '.join(near)}?" if near else ""))
        current = state.pools.get(team.name, ())
        was = next((e for e in current if (e.player, e.champion) == (body.player, champion)), None)
        if was and body.new:
            raise HTTPException(status_code=409, detail=f"{body.player} already has {champion} ({was.tier.value}).")
        if was is None and not body.new:
            raise HTTPException(status_code=404, detail=f"{body.player} has no {champion} in their pool")
        tier = body.tier or (was.tier if was else None)
        if tier is None:
            raise HTTPException(status_code=422, detail="Choose a tier.")
        note = body.note.strip() if body.note is not None else was.note if was else ""
        if was and (was.tier, was.note) == (tier, note):
            return _pool_view(team)
        e = (replace(was, tier=tier, note=note, source="manual") if was
             else PoolEntry(body.player, champion, tier, note=note))
        rest = [x for x in current if x is not was]
        _set_pool(team, importer.ordered([*rest, e], team))
        return _pool_view(team)


class PoolRemove(BaseModel):
    team: str
    player: str
    champion: str


@app.post("/api/pools/remove")
def pool_remove(body: PoolRemove) -> dict[str, Any]:
    with state.lock:
        team = _pool_team(body.team)
        current = state.pools.get(team.name, ())
        rest = tuple(e for e in current if (e.player, e.champion) != (body.player, body.champion))
        if len(rest) == len(current):
            raise HTTPException(status_code=404, detail=f"{body.player} has no {body.champion} in their pool")
        _set_pool(team, rest)
        return _pool_view(team)


class PoolTeam(BaseModel):
    team: str


@app.post("/api/pools/undo")
def pool_undo(body: PoolTeam) -> dict[str, Any]:
    with state.lock:
        team = _pool_team(body.team)
        earlier = state.pool_undo.get(team.name)
        if not earlier:
            raise HTTPException(status_code=409, detail=f"There is no pool change to undo for {team.name}.")
        _store_pool(team.name, earlier.pop())
        return _pool_view(team)


@app.post("/api/pools/reset")
def pool_reset(body: PoolTeam) -> dict[str, Any]:
    """Back to the pool that came with the data (none, for a team typed in by hand). This can be undone."""
    with state.lock:
        team = _pool_team(body.team)
        _set_pool(team, state.data.pools.get(team.name, ()))
        return _pool_view(team)


class PoolDerive(PoolTeam):
    window: int = Field(default=DEFAULT_RULE.window, ge=5, le=200)


@app.post("/api/pools/derive")
def pool_derive(body: PoolDerive) -> dict[str, Any]:
    """Replace the pools of players who have games in the match data with what they played."""
    with state.lock:
        team = _pool_team(body.team)
        rule = PoolRule(window=body.window)
        new = derived_pools(state.data.matches, (team,), rule)[team.name]
        if not new:
            raise HTTPException(status_code=409, detail=f"No games of {team.name}'s players in the match data.")
        before = state.pools.get(team.name, ())
        _set_pool(team, importer.merge_entries(before, new, "replace", team))
        found = {e.player for e in new}
        return {**_pool_view(team), "rule": str(rule), "changes": importer.changes(before, state.pools.get(team.name, ())),
                "no_games": [p.name for p in team.players if p.name not in found]}


@app.get("/api/pools/export.csv")
def pool_export(team: str) -> Response:
    with state.lock:
        t = _pool_team(team)
        text = importer.export_csv(state.pools.get(t.name, ()), t)
    return Response("\ufeff" + text, media_type="text/csv; charset=utf-8", headers={  # the mark tells Excel it is UTF-8
        "Content-Disposition": f"attachment; filename=\"pool.csv\"; filename*=UTF-8''{quote(f'{t.name} pool.csv', safe='')}"})


@app.post("/api/pools/read")
async def pool_read(request: Request, filename: str = Query(max_length=255), sheet: str | None = None) -> dict[str, Any]:
    """Read an uploaded CSV or .xlsx (the request body) into rows, with a guess at the layout. Nothing is stored."""
    data = bytearray()
    try:
        async for chunk in request.stream():  # stop reading as soon as the limit is passed
            data += chunk
            tables.check_size(len(data))
        async with SLOW_AT_ONCE:  # only while parsing, so a slow upload does not hold the slot
            t = await run_in_threadpool(tables.read_table, filename, bytes(data), sheet)
    except tables.TableError as e:
        raise HTTPException(status_code=413 if isinstance(e, tables.TooLarge) else 422, detail=str(e)) from None
    header = importer.guess_header(t.rows, state.service.champions)
    return {"rows": t.rows, "sheets": t.sheets, "sheet": t.sheet, "notes": t.notes, "header": header,
            "mapping": importer.guess_mapping(t.rows[header - 1]) if header else {},
            "mappings": [importer.guess_mapping(r) for r in t.rows[:20]]}  # for each row the user may pick as the header


Cell = Annotated[str, Field(max_length=tables.MAX_CELL + 1)]  # an exported cell can have an apostrophe added


class PoolImport(BaseModel):
    team: str
    rows: list[Annotated[list[Cell], Field(max_length=tables.MAX_COLS)]] = Field(max_length=tables.MAX_ROWS)
    header: int = Field(default=0, ge=0, le=tables.MAX_ROWS)
    mapping: dict[importer.FieldName, Annotated[int, Field(ge=0, lt=tables.MAX_COLS)]]
    fixes: dict[Literal["champion", "player", "tier"], Annotated[dict[str, str], Field(max_length=tables.MAX_ROWS)]] = {}
    mode: importer.Mode = "merge"
    apply: bool = False


@app.post("/api/pools/import", dependencies=SLOW)
def pool_import(body: PoolImport) -> dict[str, Any]:
    """Check an import, and apply it if asked. It is refused while any value is still unresolved."""
    with state.lock:
        team = _pool_team(body.team)
        try:
            p = importer.preview_import(body.rows, body.header, body.mapping, team, state.service.champions, body.fixes)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        before = state.pools.get(team.name, ())
        after = importer.merge_entries(before, p.entries, body.mode, team)
        out = {
            "issues": [{"field": i.field, "value": i.value, "rows": i.rows, "options": i.options, "text": i.text, "fix": i.fix}
                       for i in p.issues],
            "open_issues": p.open_issues, "ready": len(p.entries), "changes": importer.changes(before, after),
            "rows": [{"row": r.row, "player": r.player, "champion": r.champion, "status": r.status, "messages": r.messages,
                      "entry": {"player": r.entry.player, **_entry_view(r.entry)} if r.entry else None} for r in p.rows],
            "applied": False}
        if body.apply:
            if p.open_issues:
                raise HTTPException(status_code=409, detail=f"{p.open_issues} value(s) still need an answer.")
            if not p.entries:
                raise HTTPException(status_code=409, detail="There is nothing to import.")
            _set_pool(team, after)
            out.update(applied=True, pool=_pool_view(team))
        return out


# ----- prep sheet (F11) -----

@app.get("/api/series/{series_id}/prep", dependencies=SLOW)
def prep(series_id: str, plan: str | None = None, pin: list[str] = Query(default=[], max_length=20),
         since: date | None = None) -> dict[str, Any]:
    """One-page brief for the live series: scouting, forecast, pinned moves and a champion budget.

    `plan` is a plan branch of this series; its picks are checked against the live series as it is now.
    `pin` repeats, as "pick:Vi" or "ban:Ashe" (pins are kept in the browser).
    """
    with state.lock:
        s = _run(state.service.get, series_id)
        if s.mode == "plan":  # a plan's sheet is the sheet of its live series with that plan chosen
            series_id, plan = state.roots.get(series_id, series_id), plan or series_id
            s = _run(state.service.get, series_id)
        chosen = None
        if plan:
            if plan not in state.budgets or state.roots.get(plan) != series_id:
                raise HTTPException(status_code=404, detail=f"{plan!r} is not a plan of {series_id!r}")
            chosen = state.budgets[plan]
        us = chosen.team if chosen else state.us.get(series_id) or s.team_a.name
        them = s.opponent_of(us)
        flt = make_filter(None, since.isoformat() if since else None, None)
        before = state.us.get(series_id)
        try:
            pinned = frozenset((k, c) for k, _, c in (p.partition(":") for p in pin))
            moves = _deny(series_id, us, flt=flt, keep=pinned)
        finally:  # reading a sheet must not change whose side the Draft Room shows
            if before is None:
                state.us.pop(series_id, None)
            else:
                state.us[series_id] = before
        budget_data, why = None, ""
        try:
            budget_data = _budget_view(series_id, chosen or Budget(us, "No plan"))
        except HTTPException as e:
            why = str(e.detail)
        matches = state.data.matches
        known = _known(them)
        return prep_sheet(
            s, state.service.ruleset(series_id), us, state.pools,
            dna=draft_dna(matches, them, flt) if known else None,
            shift=shift_map(matches, them, flt) if known else None,
            scouted=[m for m in matches if them in m.team_names and flt.keep(m)],
            deny=moves, budget=budget_data, budget_reason=why, has_plan=chosen is not None, pins=pin,
            wins=state.service.wins(series_id), built_on=date.today().isoformat(), since=flt.since,
            win_model=state.win.version if state.win else None, data_source=state.data.info(),
            label=state.labels.get(series_id, ""))


# ----- win model (F4) -----

@app.get("/api/model/win")
def win_model_card() -> dict[str, Any]:
    if state.win is None:
        raise HTTPException(status_code=404, detail=f"no trained win model: {state.win_error or 'not trained'}")
    if state.data.seed is None:
        return {**state.win.card, "note": (
            "Trained and tested on official GRID matches. Team form and ratings come only from games on earlier days, "
            "plus the score of the series so far. "
            + ("Picks and bans also move the estimate." if state.win.uses_draft else
               "Picks and bans do not move the estimate: adding them did not measurably improve predictions."))}
    return {**state.win.card, "generator": {
        "text": ("Trained and tested on generated sample data. The generator gives blue a win chance from team "
                 f"strength (drawn from {sample_module.STRENGTH_RANGE[0]}-{sample_module.STRENGTH_RANGE[1]}), "
                 f"+{sample_module.BLUE_EDGE:.0%} for blue side, and +{sample_module.COMFORT_EDGE:.0%} per comfort pick "
                 "of difference. So this card shows whether training recovers known effects, not how well it "
                 "predicts real games. On real matches, adding picks and bans did not measurably improve predictions, "
                 "so there the estimate leaves them out."),
        "comfort_edge_points": round(100 * sample_module.COMFORT_EDGE, 1),
        "blue_edge_points": round(100 * sample_module.BLUE_EDGE, 1),
    }}


if PUBLIC:
    visitors: VisitorStates = cast(Any, state)

    @app.post("/api/restart")
    def restart() -> dict[str, str]:
        """Give this visitor a fresh copy of the demo."""
        visitors.restart()
        return {"series": DEMO_ID}

    deny(DEMO_ID, seed=1, runs=400)  # work out the slowest result once, so every visitor's first page is quick
    app.add_middleware(VisitorMiddleware, states=visitors)
