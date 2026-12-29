"""F6 Fearless deny recommendations."""
from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import app.main as web
from rifttessera.recommend.deny import deny_recommendations
from rifttessera.scouting.openpicks import OpenPicks, open_picks
from rifttessera.scouting.common import Rate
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
                                runs=150,
                                open_rates=open_picks(st.data.matches, them), **kw)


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


def test_ranked_by_likely_use_and_later_harm(state):
    """Picks one of our players can make come first; within each group the highest score leads."""
    r = _run(state)
    assert [(not x.usable, -x.score) for x in r.picks] == sorted((not x.usable, -x.score) for x in r.picks)
    assert r.picks[0].score > 0
    for x in r.picks:
        assert x.score == pytest.approx(x.numbers["estimate"] * (max(x.numbers["short_gain"], 0) + 0.1), abs=2e-3)


def test_says_who_can_play_a_pick(state):
    r = _run(state, top=50)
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


def test_every_comfort_pick_is_tried(state, monkeypatch):
    """The champion with the biggest effect is not always one they pick often."""
    from rifttessera.recommend import deny
    s = state.service.get("demo")
    locked = compute_locks(s.games, state.service.ruleset("demo"), s.team_names, 3).locked_for(web.DEMO_THEM)
    comfort = {e.champion for e in state.pools[web.DEMO_THEM] if e.tier is Tier.COMFORT} - locked
    monkeypatch.setattr(deny, "AT_LEAST", 1)
    monkeypatch.setattr(deny, "FULL_RUNS", len(comfort) + 1)
    assert comfort <= {x.champion for x in _run(state, top=50).picks}


def test_bans_are_ranked_on_the_chance_they_pick_it_when_open(state):
    d = TestClient(web.app).get("/api/series/demo/deny", params={"runs": 100}).json()
    assert d["bans"] and all("when it is open" in b["headline"] for b in d["bans"])
    scores = [b["score"] for b in d["bans"]]
    assert scores == sorted(scores, reverse=True) and all(0 < x < 1 for x in scores)


def test_open_rates_match_a_hand_count(state):
    """Locked and banned games do not count against a champion."""
    them = web.DEMO_THEM
    got = open_picks(state.data.matches, them)
    games = [(m, g) for m in sorted(state.data.matches, key=lambda m: (m.date, m.id)) if them in m.team_names for g in m.games][-15:]
    for champion, rate in got.own.items():
        free = [g for m, g in games if champion not in {a.champion for a in g.bans()}
                and not any(champion in {a.champion for a in x.picks()} for x in m.games if x.number < g.number)]
        assert (rate.count, rate.total) == (sum(champion in {a.champion for a in g.picks(them)} for g in free), len(free))


def test_a_long_own_record_outweighs_what_all_teams_do():
    x = OpenPicks("A", 15, 75, {"Zed": Rate(0, 15), "Ahri": Rate(15, 15)}, {"Zed": Rate(50, 100), "Ahri": Rate(50, 100)})
    assert x.estimate("Ahri") > x.everyone_estimate("Ahri") > x.estimate("Zed") > 0
    assert x.estimate("Never seen") == pytest.approx(0.06)


def test_low_sample_is_said(state):
    """With a high minimum sample every rate is thin, and every recommendation says so."""
    s = state.service.get("demo")
    dna = draft_dna(state.data.matches, web.DEMO_THEM, min_sample=10_000)
    sm = shift_map(state.data.matches, web.DEMO_THEM, min_sample=10_000)
    r = deny_recommendations(s, state.service.ruleset("demo"), web.DEMO_US, state.pools, state.service.champions,
                             dna, sm, runs=100, open_rates=open_picks(state.data.matches, web.DEMO_THEM))
    assert r.picks and r.bans and all(x.low_sample for x in r.picks + r.bans)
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


def test_bans_use_all_teams_when_the_opponents_own_record_is_thin(state):
    s = state.service.get("demo")
    rates = replace(open_picks(state.data.matches, web.DEMO_THEM), own={})
    r = deny_recommendations(s, state.service.ruleset("demo"), web.DEMO_US, state.pools, state.service.champions,
                             draft_dna(state.data.matches, web.DEMO_THEM), runs=100, open_rates=rates)
    assert r.bans and all("teams picked it in" in b.headline and "never open" in b.evidence[0] for b in r.bans)


def _bans(state, rates, series=None):
    return deny_recommendations(series or state.service.get("demo"), state.service.ruleset("demo"), web.DEMO_US, state.pools,
                                state.service.champions, draft_dna(state.data.matches, web.DEMO_THEM), runs=100, open_rates=rates)


def test_no_bans_once_the_opponents_picks_are_done(state):
    s = state.service.get("demo")
    g, side = s.games[-1], s.games[-1].side_of(web.DEMO_THEM)
    five = ("Yuumi", "Zed", "Ziggs", "Zoe", "Zyra")
    done = replace(g, actions=tuple(DraftAction(Phase.PICK, side, c, p.role, p.name) for c, p in zip(five, s.team(web.DEMO_THEM).players)))
    r = _bans(state, open_picks(state.data.matches, web.DEMO_THEM), replace(s, games=(*s.games[:-1], done)))
    assert not r.bans and any("nothing left to ban" in n for n in r.notes)


def test_bans_say_when_the_opponent_has_no_games_or_never_picks_it(state):
    rates = open_picks(state.data.matches, web.DEMO_THEM)
    none = _bans(state, replace(rates, team_games=0, own={}))
    assert any("rest on what all teams pick" in n for n in none.notes)
    assert all("never open" not in b.evidence[0] for b in none.bans)
    never = _bans(state, replace(rates, own={c: Rate(0, 10) for c in rates.everyone}))
    assert never.bans and all("did not (0/10 games)" in b.headline for b in never.bans)


def test_no_bans_once_our_ban_turns_are_used(state):
    s, rs = state.service.get("demo"), state.service.ruleset("demo")
    g = s.games[-1]
    names = sorted(state.service.champions.names)
    steps = rs.steps_for(g.first)
    last_ban = max(i for i, (phase, _) in enumerate(steps) if phase is Phase.BAN)
    rates = open_picks(state.data.matches, web.DEMO_THEM)
    first_ban = min(i for i, step in enumerate(steps) if step == (Phase.BAN, g.side_of(web.DEMO_US)))
    for done, expected in ((first_ban, True), (last_ban + 1, False)):
        actions = tuple(DraftAction(phase, side, names[i]) for i, (phase, side) in enumerate(steps[:done]))
        r = _bans(state, rates, replace(s, games=(*s.games[:-1], replace(g, actions=actions))))
        assert bool(r.bans) is expected


def test_playable_picks_are_never_cut_for_unplayable_ones(state, monkeypatch):
    from rifttessera.recommend import deny
    monkeypatch.setattr(deny, "AT_LEAST", 3)
    everything = _run(state, top=999)
    r = _run(state, top=3)
    playable = sum(x.usable for x in everything.picks)
    assert sum(x.usable for x in r.picks) == min(3, playable)


def test_a_small_effect_is_not_called_comfortable(state):
    small = [x for x in _run(state, top=50).picks if "barely changes" in x.headline]
    assert small and all(x.numbers["worst"] is None or x.numbers["worst"][3] - x.numbers["worst"][2] < 0.05 for x in small)
    assert not any("still has comfort options" in x.headline for x in _run(state, top=50).picks)


def test_no_estimate_is_shown_without_any_matches(state):
    s = state.service.get("demo")
    r = deny_recommendations(s, state.service.ruleset("demo"), web.DEMO_US, state.pools, state.service.champions,
                             draft_dna((), web.DEMO_THEM), runs=100, open_rates=open_picks((), web.DEMO_THEM))
    assert r.picks and not r.bans
    assert not any("Estimate:" in e or "-0.0" in e for x in r.picks for e in x.evidence)
