"""F4 win model: determinism, no feature leakage, recovery of the generator's known effect, API."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

import app.main as web
from rifttessera.data.sample import COMFORT_EDGE, generate
from rifttessera.model.live import auto_role
from rifttessera.model.win import KEYS, fit_logistic, side_values, train

SAMPLE = generate(7)
MODEL = train(SAMPLE.matches, SAMPLE.pools)


def test_training_is_deterministic():
    again = train(SAMPLE.matches, SAMPLE.pools)
    assert again.version == MODEL.version and again.weights == MODEL.weights and again.card == MODEL.card


def test_card_reports_holdout_brier_calibration_and_version():
    c = MODEL.card
    assert c["version"].startswith("win-v1-") and c["label"] == "estimate"
    h = c["holdout"]
    for k in ("brier_full_draft", "brier_before_draft", "brier_baseline", "accuracy_full_draft"):
        assert 0 <= h[k] <= 1
    assert sum(b["games"] for b in c["calibration"]) == h["games"]
    assert c["sources"] == ["generated"]
    # Holdout series are later than every training series.
    assert c["training"]["last_date"] < h["first_date"]


def test_recovers_generator_comfort_effect_and_beats_baseline():
    """The generator adds COMFORT_EDGE per comfort pick; the learned effect should be positive and close."""
    comfort = next(f["weight"] for f in MODEL.card["features"] if f["key"] == "comfort")
    learned_points = 100 * comfort / 4  # slope of the logistic curve at 50%
    assert 0 < learned_points < 2.5 * 100 * COMFORT_EDGE
    h = MODEL.card["holdout"]
    assert h["brier_full_draft"] < h["brier_baseline"]


game_ids = st.integers(min_value=0, max_value=len(SAMPLE.matches) - 1)


@settings(derandomize=True, max_examples=40, deadline=None)
@given(game_ids, st.integers(min_value=0, max_value=20), st.data())
def test_features_use_only_the_draft_so_far(mi, k, data):
    """N/rule 6: changing anything after step k cannot change the features at step k."""
    m = SAMPLE.matches[mi]
    g = m.games[0]
    teams = {m.team_a.name: m.team_a, m.team_b.name: m.team_b}
    blue, red = teams[g.blue], teams[g.red]
    other = data.draw(st.sampled_from([x for x in SAMPLE.matches if x is not m])).games[0]
    tail = list(g.actions[:k]) + list(other.actions[k:])
    assert side_values(g.actions[:k], blue, red, MODEL.ctx) == side_values(tail[:k], blue, red, MODEL.ctx)


def test_estimate_is_deterministic_and_explained():
    m = SAMPLE.matches[0]
    g = m.games[0]
    teams = {m.team_a.name: m.team_a, m.team_b.name: m.team_b}
    a = MODEL.estimate(g.actions, teams[g.blue], teams[g.red])
    b = MODEL.estimate(g.actions, teams[g.blue], teams[g.red])
    assert a == b and 0 < a.p_blue < 1 and a.version == MODEL.version and a.label == "estimate"
    assert {f.key for f in a.factors} == set(KEYS)


def test_logistic_fit_finds_a_clear_signal():
    xs = [[x] for x in (-2, -1, -1, 0, 0, 1, 1, 2)] * 5
    ys = [0, 0, 1, 0, 1, 0, 1, 1] * 5
    w = fit_logistic(xs, ys, ridge=0.1)
    assert w[1] > 0.5


def test_auto_role_prefers_main_open_role():
    assert auto_role(["mid", "top"], ["top", "mid"]) == "mid"
    assert auto_role(["mid"], ["top"]) == "top"
    assert auto_role(["mid"], []) is None


# ----- API -----

@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(web, "state", web.AppState(seed=7))
    return TestClient(web.app)


def test_view_carries_estimate_and_candidate_deltas(client):
    v = client.get("/api/series/demo").json()
    w = v["win"]
    assert w["available"] and w["label"] == "estimate" and w["version"].startswith("win-v1-")
    assert v["current_step"]["phase"] == "ban" and w["candidates"] == {}
    # A ban never moves the estimate: no measurable effect was found, and following our own ban advice must not lower it.
    before = w["p_blue"]
    ban = client.get("/api/series/demo/deny", params={"runs": 100}).json()["bans"][0]["champion"]
    v = client.post("/api/series/demo/place", json={"champion": ban}).json()
    assert v["win"]["p_blue"] == before
    while v["current_step"]["phase"] == "ban":
        v = client.post("/api/series/demo/place", json={"champion": next(t["champion"] for t in v["grid"] if t["can_place"])}).json()
    w = v["win"]
    placeable = {t["champion"] for t in v["grid"] if t["can_place"]}
    assert set(w["candidates"]) == placeable
    # Placing a champion moves the estimate to exactly the previewed value.
    champ, cand = next(iter(sorted(w["candidates"].items())))
    after = client.post("/api/series/demo/place", json={"champion": champ, "role": cand["role"]}).json()
    assert after["win"]["p_blue"] == cand["p_blue"]


def test_locked_game_shows_estimate_and_result(client):
    w = client.get("/api/series/demo", params={"game": 1}).json()["win"]
    assert w["available"] and w["winner"] and w["candidates"] == {}


def test_model_card_endpoint_states_generated_source(client):
    c = client.get("/api/model/win").json()
    assert "generated" in c["generator"]["text"] and c["generator"]["comfort_edge_points"] == round(100 * COMFORT_EDGE, 1)


def test_bar_hidden_with_reason_when_no_model(client):
    web.state.win = None
    web.state.win_error = "not enough series to train and hold out"
    w = client.get("/api/series/demo").json()["win"]
    assert w == {"available": False, "reason": "not enough series to train and hold out"}
    assert client.get("/api/model/win").status_code == 404
