"""Scouting dashboards API: F1 Draft DNA, F2 Shift Map and F5 forecast as served to the page."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import app.main as web
from rifttessera.scouting.predict import predictability
from rifttessera.scouting.view import predict_view


@pytest.fixture(scope="module")
def client():
    old = web.state
    web.state = web.AppState(seed=7)
    yield TestClient(web.app)
    web.state = old


def all_rates(obj):
    """Every rate dict anywhere in a payload."""
    if isinstance(obj, dict):
        if {"count", "total", "low", "text"} <= obj.keys():
            yield obj
        for v in obj.values():
            yield from all_rates(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from all_rates(v)


def test_scout_page_served(client):
    r = client.get("/scout")
    assert r.status_code == 200 and "scout.js" in r.text
    assert client.get("/static/scout.js").status_code == 200
    assert client.get("/static/common.js").status_code == 200
    assert client.get("/static/scout.js").headers["cache-control"] == "no-cache"


def test_every_rate_carries_count_and_total(client):
    v = client.get("/api/scout", params={"team": "Ember Tide"}).json()
    rates = list(all_rates(v))
    assert len(rates) > 50
    for r in rates:
        assert r["text"] == f"{r['count']}/{r['total']} {r['unit']}"
        assert r["low"] == (r["total"] < v["filter"]["min_sample"])


def test_top5_excludes_low_sample_and_lists_sources(client):
    v = client.get("/api/scout", params={"team": "Ember Tide", "min_sample": 40}).json()
    assert all(not t["rate"]["low"] for t in v["dna"]["top"])
    assert v["dna"]["sources"] and all(s.startswith("generated:") for s in v["dna"]["sources"])
    assert v["data_source"]["label"] == "generated"


def test_patch_filter_recomputes_from_filtered_games(client):
    full = client.get("/api/scout", params={"team": "Ember Tide"}).json()
    one = client.get("/api/scout", params={"team": "Ember Tide", "patch": ["sample-1"]}).json()
    assert 0 < one["dna"]["games"] < full["dna"]["games"]
    assert one["filter"]["patches"] == ["sample-1"]
    assert one["shift"]["series"] < full["shift"]["series"]
    dated = client.get("/api/scout", params={"team": "Ember Tide", "until": "2026-09-20"}).json()
    assert dated["dna"]["games"] < full["dna"]["games"]


def test_shift_map_shows_rule_columns_and_styles(client):
    s = client.get("/api/scout", params={"team": "Ember Tide"}).json()["shift"]
    assert [c["number"] for c in s["columns"]] == [1, 2, 3, 4, 5]
    assert "Games 1-2" in s["saved_rule"]["text"]
    assert any(c["low_sample"] for c in s["columns"]) or all(c["games"] >= 5 for c in s["columns"])
    saved = {p["champion"] for p in s["saved_for_later"]}
    flagged = {p["champion"] for c in s["columns"] for p in c["picks"] if p["saved"]}
    assert flagged <= saved
    st = s["styles"]
    assert st["version"] >= 1 and "judgement" in st["source"] and st["summary"] and len(st["rows"]) == 3
    assert all(len(r["games"]) == 5 for r in st["rows"])


def test_any_team_can_be_scouted_our_own_included(client):
    p = client.get("/api/scout", params={"team": "Granite Owls"}).json()["predict"]
    assert p["team"] == "Granite Owls" and "earlier games" in p["rule"] and p["summary"]
    assert [r["role"] for r in p["roles"]] == ["top", "jungle", "mid", "bot", "support"]
    assert p["overall"]["total"] == sum(r["rate"]["total"] for r in p["roles"])


def test_unknown_team_is_404(client):
    assert client.get("/api/scout", params={"team": "Nobody"}).status_code == 404


def test_forecast_between_teams_is_labelled_and_deterministic(client):
    q = {"us": "Granite Owls", "them": "Ember Tide", "runs": 300, "seed": 3}
    a = client.get("/api/forecast", params=q).json()
    web.state.forecasts.clear()
    b = client.get("/api/forecast", params=q).json()
    assert a == b
    assert a["label"] == "estimate" and a["seed"] == 3 and a["runs"] == 300 and a["start_game"] == 1
    assert [t["team"] for t in a["teams"]] == ["Granite Owls", "Ember Tide"]
    assert all(len(p["games"]) == 5 for t in a["teams"] for p in t["players"])


def test_forecast_from_live_series_starts_after_locked_games(client):
    f = client.get("/api/forecast", params={"series": "demo", "runs": 200}).json()
    assert f["series"] == "demo" and f["played"] == 2 and f["start_game"] == 3
    assert all([o["game"] for o in p["games"]] == [3, 4, 5] for t in f["teams"] for p in t["players"])


def test_forecast_rejects_bad_input(client):
    assert client.get("/api/forecast", params={"us": "Ember Tide", "them": "Ember Tide"}).status_code == 422
    assert client.get("/api/forecast", params={"us": "Granite Owls", "them": "Ember Tide", "format": "bo7"}).status_code == 422
    assert client.get("/api/forecast", params={"us": "Granite Owls", "them": "Ember Tide", "runs": 10}).status_code == 422
    assert client.get("/api/forecast", params={"series": "nope"}).status_code == 404


def test_comparisons_follow_the_filter_and_bad_dates_are_refused(client):
    full = client.get("/api/scout", params={"team": "Ember Tide"}).json()["predict"]
    one = client.get("/api/scout", params={"team": "Ember Tide", "patch": ["sample-1"]}).json()["predict"]
    kept = [m for m in web.state.data.matches if m.patch == "sample-1"]
    assert one == predict_view(predictability(kept, "Ember Tide")) and one["others"] != full["others"]
    strict = client.get("/api/scout", params={"team": "Ember Tide", "min_sample": 20}).json()["predict"]
    assert strict["others"]["total"] < full["others"]["total"]
    for bad in ("10/01/2026", "last month", "2026-9-1"):
        assert client.get("/api/scout", params={"team": "Ember Tide", "since": bad}).status_code == 422
