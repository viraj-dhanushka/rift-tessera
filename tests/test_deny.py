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
from rifttessera.series.models import DraftAction, Phase, Tier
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
    """Picks one of our players can make come first; within each group the biggest effect leads."""
    r = _run(state)
    assert [(not x.usable, -x.score) for x in r.picks] == sorted((not x.usable, -x.score) for x in r.picks)
    assert r.picks[0].score > 0


def test_says_who_can_play_a_pick(state):
    r = _run(state)
    ready = {(e.player, e.champion) for e in state.pools[web.DEMO_US] if e.tier is not Tier.EMERGENCY}
    assert {x.usable for x in r.picks} == {True, False}
    for x in r.picks:
        if x.usable:
            assert (x.taker, x.champion) in ready and f"{x.taker} can play it" in x.headline
        else:
            assert x.taker is None and not any(c == x.champion for _, c in ready)
            assert "none of your players still to pick can play it" in x.headline and not x.headline.startswith("Pick")
    # Once that player has picked, the same champion is no longer something we can do.
    first = r.picks[0]
    s = state.service.get("demo")
    g = s.games[-1]
    role = next(p.role for p in s.team(web.DEMO_US).players if p.name == first.taker)
    done = replace(g, actions=(*g.actions, DraftAction(Phase.PICK, g.side_of(web.DEMO_US), "Yuumi", role, first.taker)))
    later = deny_recommendations(replace(s, games=(*s.games[:-1], done)), state.service.ruleset("demo"), web.DEMO_US, state.pools,
                                 state.service.champions, runs=100, keep=frozenset({("pick", first.champion)}))
    assert not next(x for x in later.picks if x.champion == first.champion).usable


def test_without_our_pool_it_does_not_guess_who_can_play(state):
    s = state.service.get("demo")
    r = deny_recommendations(s, state.service.ruleset("demo"), web.DEMO_US, {**state.pools, web.DEMO_US: ()}, state.service.champions, runs=100)
    assert r.picks and all(x.usable and x.taker is None and "can play it" not in x.headline for x in r.picks)
    assert any(f"No pool for {web.DEMO_US}" in n for n in r.notes)


def test_every_comfort_pick_is_tried(state):
    """The champion with the biggest effect is not always one they pick often."""
    from rifttessera.recommend import deny
    s = state.service.get("demo")
    locked = compute_locks(s.games, state.service.ruleset("demo"), s.team_names, 3).locked_for(web.DEMO_THEM)
    comfort = {e.champion for e in state.pools[web.DEMO_THEM] if e.tier is Tier.COMFORT} - locked
    assert deny.AT_LEAST < len(comfort) <= deny.FULL_RUNS
    assert comfort <= {x.champion for x in _run(state, top=50).picks}


def test_bans_use_this_game_numbers_own_counts(state):
    d = TestClient(web.app).get("/api/series/demo/deny", params={"runs": 100}).json()
    assert d["bans"] and all("in Game 3" in b["headline"] for b in d["bans"])  # 28 Game 3s are plenty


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


def test_a_player_without_a_pool_is_unknown_not_unable(state):
    s, rs = state.service.get("demo"), state.service.ruleset("demo")
    pools = {**state.pools, web.DEMO_US: tuple(e for e in state.pools[web.DEMO_US] if e.player != "GO Top")}
    r = deny_recommendations(s, rs, web.DEMO_US, pools, state.service.champions, runs=100)
    assert any("No pool for GO Top" in n for n in r.notes)
    assert r.picks and not any("none of your players" in x.headline for x in r.picks)


def test_no_pick_advice_once_our_picks_are_done(state):
    s = state.service.get("demo")
    g, side = s.games[-1], s.games[-1].side_of(web.DEMO_US)
    five = ("Yuumi", "Zed", "Ziggs", "Zoe", "Zyra")
    done = replace(g, actions=(*g.actions, *(DraftAction(Phase.PICK, side, c, p.role, p.name) for c, p in zip(five, s.team(web.DEMO_US).players))))
    r = deny_recommendations(replace(s, games=(*s.games[:-1], done)), state.service.ruleset("demo"), web.DEMO_US, state.pools,
                             state.service.champions, runs=100)
    assert not r.picks and any("picks for Game 3 are done" in n for n in r.notes)


def test_bans_fall_back_to_all_games(state):
    """Nothing they picked in this game number is left, but they have picked others."""
    s = state.service.get("demo")
    dna, sm = draft_dna(state.data.matches, web.DEMO_THEM), shift_map(state.data.matches, web.DEMO_THEM)
    only = tuple(replace(c, picks=()) for c in sm.columns)
    r = deny_recommendations(s, state.service.ruleset("demo"), web.DEMO_US, state.pools, state.service.champions, dna,
                             replace(sm, columns=only), runs=100)
    assert r.bans and all("across all games" in b.headline for b in r.bans)
