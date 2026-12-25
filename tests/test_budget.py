"""F7 series champion budget: the planner, plan-following forecast, and branches that never touch the live series."""
from __future__ import annotations

from itertools import product

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

import app.main as web
from rifttessera.forecast.simulate import run_forecast
from rifttessera.recommend.budget import Budget, BudgetError, Objective, _assign, budget_view, check_pick, situation, suggest_picks
from rifttessera.series.models import Series, Tier
from rifttessera.series.rules import builtin_ruleset


@pytest.fixture()
def state(monkeypatch):
    s = web.AppState(seed=7)
    monkeypatch.setattr(web, "state", s)
    return s


@pytest.fixture()
def client(state):
    return TestClient(web.app)


def _sit(state, us=web.DEMO_US):
    return situation(state.service.get("demo"), state.service.ruleset("demo"), us)


def _tiers(state, us=web.DEMO_US):
    return {(e.player, e.champion): e.tier for e in state.pools[us]}


# ---------- the assignment ----------

@settings(derandomize=True, max_examples=150, deadline=None)
@given(st.integers(1, 4), st.integers(1, 4), st.data())
def test_assignment_matches_brute_force(rows, cols, data):
    """F7: the planner's allocation is the best one, not just a good one."""
    values = [data.draw(st.dictionaries(st.integers(0, cols - 1), st.floats(0.01, 5), max_size=cols)) for _ in range(rows)]
    got = _assign(values, cols)
    used = [c for c in got if c is not None]
    assert len(used) == len(set(used)) and all(c is None or c in v for c, v in zip(got, values))
    best = max(sum(v[c] for c, v in zip(combo, values) if c is not None)
               for combo in product(*[[None, *v] for v in values])
               if len([c for c in combo if c is not None]) == len({c for c in combo if c is not None}))
    assert sum(v[c] for c, v in zip(got, values) if c is not None) == pytest.approx(best)


# ---------- suggested plans ----------

@pytest.mark.parametrize("objective", [Objective(0), Objective(2), Objective(4), Objective(1, 0.5), Objective(2, 1.0)])
@pytest.mark.parametrize("us", [web.DEMO_US, web.DEMO_THEM])
def test_suggestion_is_legal_and_deterministic(state, objective, us):
    sit = _sit(state, us)
    picks, notes = suggest_picks(sit, state.pools, objective, runs=150)
    assert (picks, notes) == suggest_picks(sit, state.pools, objective, runs=150)
    flat = [(p, g, c) for p, games in picks.items() for g, c in games.items()]
    champs = [c for _, _, c in flat]
    assert flat and len(champs) == len(set(champs))
    tiers = _tiers(state, us)
    for p, g, c in flat:
        assert g in sit.games and (p, c) in tiers and sit.blocked(c, g) is None


def test_reserve_is_kept_or_reported(state):
    sit, tiers = _sit(state), _tiers(state)
    for reserve in (1, 2, 3):
        picks, notes = suggest_picks(sit, state.pools, Objective(reserve), runs=150)
        early = {c for games in picks.values() for g, c in games.items() if g < sit.last}
        for p, games in picks.items():
            left = [c for (q, c), t in tiers.items() if q == p and t is Tier.COMFORT and c not in sit.locked and c not in early]
            assert len(left) >= reserve or any(n.startswith(f"{p}: the reserve of {reserve} cannot be met") for n in notes)


def test_deny_weight_takes_more_of_their_comfort_picks(state):
    sit = _sit(state)
    theirs = {e.champion for e in state.pools[web.DEMO_THEM] if e.tier is Tier.COMFORT}

    def early(objective):
        picks, _ = suggest_picks(sit, state.pools, objective, runs=150)
        return sum(c in theirs for games in picks.values() for g, c in games.items() if g < sit.last)
    assert early(Objective(0, 1.0)) >= early(Objective(0, 0.0))


def test_open_game_picks_and_bans_are_respected(state):
    svc = state.service
    banned = next(e.champion for e in state.pools[web.DEMO_US] if _sit(state).blocked(e.champion, 3) is None)
    svc.place("demo", banned, "test")
    sit = _sit(state)
    assert "banned" in sit.blocked(banned, 3) and sit.blocked(banned, 4) is None  # a ban lasts one game
    picks, _ = suggest_picks(sit, state.pools, Objective(0), runs=100)
    assert banned not in {games.get(3) for games in picks.values()}


def test_needs_fearless_rules_and_games_left(state):
    s = state.service.get("demo")
    with pytest.raises(BudgetError, match="Fearless"):
        situation(s, builtin_ruleset("standard"), web.DEMO_US)
    m = next(m for m in state.data.matches if m.format == "bo5" and len(m.games) == 3)
    with pytest.raises(BudgetError, match="decided"):
        situation(Series("x", "bo5", "hard_fearless", m.team_a, m.team_b, m.games), builtin_ruleset("hard_fearless"), m.team_a.name)


def test_check_pick_refuses_with_reasons(state):
    sit = _sit(state)
    p1, p2 = (p.name for p in sit.series.team(sit.us).players[:2])
    champ = next(c for (p, c) in _tiers(state) if p == p1 and sit.blocked(c, 4) is None)
    b = Budget(sit.us, "x").with_pick(p1, 4, champ)
    check_pick(sit, b, p1, 4, champ)
    with pytest.raises(BudgetError, match="already planned"):
        check_pick(sit, b, p2, 5, champ)
    with pytest.raises(BudgetError, match="Game 1 is not open"):
        check_pick(sit, b, p1, 1, champ)
    with pytest.raises(BudgetError, match="does not play"):
        check_pick(sit, b, "Nobody", 4, champ)
    gone = next(iter(sit.locked))
    with pytest.raises(BudgetError, match=gone):
        check_pick(sit, b, p1, 4, gone)


# ---------- forecast following a plan ----------

def test_plan_changes_what_is_left(state):
    """A planned comfort pick is used up; a planned pick outside comfort saves one."""
    sit = _sit(state)
    s, tiers = sit.series, _tiers(state)
    teams = (s.team(sit.us), s.team(sit.them))
    player = next(p.name for p in teams[0].players
                  if sum(t is Tier.COMFORT and c not in sit.locked for (q, c), t in tiers.items() if q == p.name) >= 2)
    mine = [(c, t) for (q, c), t in tiers.items() if q == player and c not in sit.locked]
    comfort = next(c for c, t in mine if t is Tier.COMFORT)
    other = next(c for c, t in mine if t is not Tier.COMFORT)

    def after(champ):
        fc = run_forecast(teams, state.pools, sit.ruleset, "bo5", seed=1, n_sims=400, played=s.games[:2], start_game=3,
                          plan={sit.us: {player: {3: champ}}})
        share = fc.plan_followed[(sit.us, player, 3)]
        assert 0 < share <= 1
        return next(f for f in fc.players if f.player == player).games[1].comfort_mean
    assert after(other) > after(comfort)


def test_view_numbers_add_up(state):
    sit = _sit(state)
    objective = Objective(2)
    picks, notes = suggest_picks(sit, state.pools, objective, runs=150)
    v = budget_view(sit, Budget(sit.us, "x", "", objective, picks, tuple(notes)), state.pools, runs=150)
    cells = [c for r in v["players"] for c in r["cells"]]
    planned = [c for c in cells if c["state"] == "planned"]
    assert v["summary"]["planned"] == len(planned) == sum(map(len, picks.values()))
    weight = {"comfort": 1.0, "playable": 0.4, "emergency": 0.1}
    assert v["summary"]["strength"] == pytest.approx(sum(weight[c["tier"]] * c["open_share"] for c in planned), abs=0.02)
    assert v["label"] == "estimate" and v["seed"] == 1 and v["runs"] == 150
    assert v["objective"]["text"] and any("at most once" in c for c in v["objective"]["constraints"])
    assert [c["champion"] for c in cells if c["state"] == "played"].count(None) == 0


# ---------- API ----------

def _create(client, series="demo", upto=3, **kw):
    r = client.post(f"/api/series/{series}/branch", json={"upto_game": upto, **kw})
    assert r.status_code == 200, r.text
    return r.json()["series"]["id"]


def test_plans_never_change_the_live_series_or_each_other(client, state):
    live = state.service.get("demo")
    live_log = len(state.service.log.entries("demo"))
    a = _create(client, name="Save", note="keep comfort", suggest={"reserve": 2})
    b = _create(client, series=a, name="Copy of save")
    va = client.get(f"/api/series/{a}/budget").json()
    vb = client.get(f"/api/series/{b}/budget").json()
    assert va["name"] == "Save" and va["note"] == "keep comfort" and vb["root"] == "demo"
    assert vb["players"] == va["players"]  # a branch of a plan starts from that plan
    row = va["players"][0]
    slot = next(c for c in row["cells"] if c["state"] == "planned")
    cleared = client.post(f"/api/series/{b}/budget/pick", json={"player": row["player"], "game": slot["game"], "champion": None}).json()
    assert cleared["summary"]["planned"] == vb["summary"]["planned"] - 1
    assert client.get(f"/api/series/{a}/budget").json() == va
    assert client.delete(f"/api/series/{b}").status_code == 200
    assert client.get(f"/api/series/{a}/budget").json() == va
    assert state.service.get("demo") == live and len(state.service.log.entries("demo")) == live_log
    assert b not in state.budgets and b not in state.roots


def test_live_series_has_no_plan_and_refuses_one(client, state):
    v = client.get("/api/series/demo/budget").json()
    assert v["mode"] == "live" and v["summary"]["planned"] == 0
    for path, body in (("suggest", {"reserve": 1}), ("pick", {"player": "GO Top", "game": 4, "champion": None})):
        r = client.post(f"/api/series/demo/budget/{path}", json=body)
        assert r.status_code == 409 and "branch" in r.json()["detail"]
    assert "demo" not in state.budgets


def test_each_plan_reports_who_runs_short(client):
    a = _create(client, suggest={"reserve": 0})
    v = client.get(f"/api/series/{a}/budget").json()
    expected = sorted(({"game": r["first_short_game"], "player": r["player"]} for r in v["players"] if r["first_short_game"]),
                      key=lambda x: (x["game"], x["player"]))
    assert v["summary"]["short_us"] == expected


def test_plan_that_stops_working_is_flagged(client, state):
    a = _create(client, suggest={"reserve": 0})
    v = client.get(f"/api/series/{a}/budget").json()
    player, champ = next((r["player"], c["champion"]) for r in v["players"] for c in r["cells"] if c["game"] == 3)
    assert client.post(f"/api/series/{a}/place", json={"champion": champ}).status_code == 200  # someone bans it
    after = client.get(f"/api/series/{a}/budget").json()
    assert any(champ in c and player in c for c in after["conflicts"])
    cell = next(c for r in after["players"] if r["player"] == player for c in r["cells"] if c["game"] == 3)
    assert cell["state"] == "conflict" and cell["open_share"] is None


def test_plan_from_the_start_and_refused_plan_leaves_nothing(client, state):
    a = _create(client, upto=0, name="From the start", suggest={"reserve": 1})
    v = client.get(f"/api/series/{a}/budget").json()
    assert v["start"] == 1 and v["summary"]["slots"] == 25
    client.post("/api/series", json={"id": "std", "format": "bo3", "ruleset": "standard", "team_a": web.DEMO_US, "team_b": web.DEMO_THEM})
    r = client.post("/api/series/std/branch", json={"upto_game": 1, "suggest": {"reserve": 1}})
    assert r.status_code == 409 and "Fearless" in r.json()["detail"]
    assert "std-plan1" not in state.service and "std-plan1" not in state.budgets


def test_budget_page_and_text_edit(client):
    assert "budget.js" in client.get("/budget").text and client.get("/static/budget.js").status_code == 200
    a = _create(client)
    v = client.put(f"/api/series/{a}/budget", json={"name": "Renamed", "note": "n"}).json()
    assert (v["name"], v["note"]) == ("Renamed", "n")
    assert next(s for s in client.get("/api/series").json() if s["id"] == a)["name"] == "Renamed"
