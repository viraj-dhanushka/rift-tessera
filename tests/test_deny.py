"""F6 Fearless deny recommendations."""
from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import app.main as web
from rifttessera.recommend.deny import deny_recommendations
from rifttessera.scouting.shift import shift_map
from rifttessera.scouting.tendencies import draft_dna
from rifttessera.series.locks import compute_locks
from rifttessera.series.rules import builtin_ruleset


@pytest.fixture()
def state(monkeypatch):
    s = web.AppState(seed=7)
    monkeypatch.setattr(web, "state", s)
    return s


def _run(st, series_id="demo", **kw):
    s = st.service.get(series_id)
    us = st.us.get(series_id, web.DEMO_US)
    them = s.opponent_of(us)
    return deny_recommendations(s, st.service.ruleset(series_id), us, st.pools, st.service.champions,
                                draft_dna(st.data.matches, them), shift_map(st.data.matches, them),
                                runs=150, **kw)


def test_recommendations_are_deterministic_and_show_their_numbers(state):
    a, b = _run(state), _run(state)
    assert a == b and a.picks and a.bans and a.label == "estimate"
    for r in a.picks:
        if "run short" in r.headline:  # a forecast claim names its runs and seed
            assert any("150 runs, seed 1" in e for e in r.evidence)
        assert any("/" in e for e in r.evidence)  # a count/total behind every pick
    for r in a.bans:
        assert "/" in r.evidence[0]


def test_never_recommends_an_unavailable_champion(state):
    s = state.service.get("demo")
    rs = state.service.ruleset("demo")
    locks = compute_locks(s.games, rs, s.team_names, 3)
    r = _run(state)
    for rec in r.picks:
        assert rec.champion not in locks.locked_for(web.DEMO_US) and rec.champion not in locks.locked_for(web.DEMO_THEM)
    for rec in r.bans:
        assert rec.champion not in locks.locked_for(web.DEMO_THEM)
    # Once placed in this game, a champion is no longer recommended.
    top = r.picks[0].champion
    state.service.place("demo", top, web.ACTOR)
    after = _run(state)
    assert top not in {x.champion for x in after.picks + after.bans}


def test_ranked_by_forecast_effect(state):
    r = _run(state)
    assert [x.score for x in r.picks] == sorted((x.score for x in r.picks), reverse=True)
    assert r.picks[0].score > 0


def test_low_sample_is_said(state):
    """With a high minimum sample every rate is thin, and every recommendation says so."""
    s = state.service.get("demo")
    dna = draft_dna(state.data.matches, web.DEMO_THEM, min_sample=10_000)
    sm = shift_map(state.data.matches, web.DEMO_THEM, min_sample=10_000)
    r = deny_recommendations(s, state.service.ruleset("demo"), web.DEMO_US, state.pools, state.service.champions,
                             dna, sm, runs=100)
    assert r.picks and all(x.low_sample for x in r.picks + r.bans)
    assert all("(low sample)" in " ".join(x.evidence) for x in r.picks + r.bans)


def test_no_deny_picks_outside_hard_fearless(state):
    s = state.service.get("demo")
    r = deny_recommendations(s, builtin_ruleset("soft_fearless"), web.DEMO_US, state.pools, state.service.champions,
                             None, None, runs=100)
    assert r.picks == () and any("does not take a champion away" in n for n in r.notes)


def test_api_returns_recommendations_and_caches(state):
    c = TestClient(web.app)
    d = c.get("/api/series/demo/deny", params={"runs": 150}).json()
    assert d["game"] == 3 and d["them"] == web.DEMO_THEM and d["picks"] and d["bans"]
    assert d["our_turn"] == {"phase": "ban"}
    assert len(state.denies) == 1
    assert c.get("/api/series/demo/deny", params={"runs": 150}).json()["picks"] == d["picks"]
    assert len(state.denies) == 1
    assert c.get("/api/series/nope/deny").status_code == 404


def test_no_advice_once_the_series_is_decided(state):
    s = state.service.create_series("over", "bo5", "standard", state.data.team("Granite Owls"), state.data.team("Ember Tide"), actor="test")
    games = tuple(replace(g, number=i, winner="Granite Owls", locked=True) for i, g in enumerate((state.service.get("demo").games[0],) * 3, 1))
    r = deny_recommendations(replace(s, games=games), state.service.ruleset("over"), "Granite Owls", state.pools, state.service.champions)
    assert not r.picks and not r.bans and "has won the series" in r.notes[0]
