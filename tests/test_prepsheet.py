"""F11 prep sheet: what is on it, that every figure is sourced, and that it changes nothing."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as web

GOLDEN = Path(__file__).parent / "golden" / "prep_sheet.json"
US, THEM = web.DEMO_US, web.DEMO_THEM
DENIES, BUDGETS = {}, {}  # simulation results, keyed by everything they depend on, so tests can share them


@pytest.fixture()
def state(monkeypatch):
    s = web.AppState(seed=7)
    s.denies, s.budget_views = DENIES, BUDGETS
    monkeypatch.setattr(web, "state", s)
    return s


@pytest.fixture()
def client(state):
    return TestClient(web.app)


def _get(client, series="demo", **params):
    r = client.get(f"/api/series/{series}/prep", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _plan(client, series="demo", upto=3, **kw):
    r = client.post(f"/api/series/{series}/branch", json={"upto_game": upto, "name": "Save", "suggest": {"reserve": 2}, **kw})
    assert r.status_code == 200, r.text
    return r.json()["series"]["id"]


def test_golden_sheet_on_sample_data(client):
    """The whole sheet for the demo series. Set UPDATE_GOLDEN=1 to accept a change."""
    got = _get(client, plan=_plan(client))
    got["built"]["on"] = "DATE"
    assert got["built"]["win_model"].startswith("win-v")
    got["built"]["win_model"] = "MODEL"
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(got, indent=1, ensure_ascii=False) + "\n")
    assert got == json.loads(GOLDEN.read_text())


def test_every_figure_has_its_sample_or_runs(client):
    s = _get(client, plan=_plan(client))
    for t in s["tendencies"]["items"]:
        assert t["rate"]["total"] and f"{t['rate']['count']}/{t['rate']['total']}" in t["rate"]["text"]
    for c in s["shifts"]["columns"]:
        assert c["games"] and all(p["rate"]["total"] == c["games"] for p in c["picks"])
        assert c["low_sample"] == (c["games"] < s["built"]["min_sample"])
    b = s["built"]
    assert b["forecast"]["runs"] and b["forecast"]["seed"] == 1 and b["deny"]["runs"]
    assert b["patches"] and b["dates"] and b["ruleset"] == "hard_fearless" and b["win_model"] and b["on"]
    assert b["data_source"]["seed"] == 7 and b["pools"] == ["generated"]


def test_pins_choose_the_moves(client):
    deny = client.get("/api/series/demo/deny").json()
    pick, ban = deny["picks"][-1]["champion"], deny["bans"][-1]["champion"]
    s = _get(client, pin=[f"ban:{ban}", f"pick:{pick}", "pick:Nobody"])
    assert s["moves"]["pinned"] and [(m["kind"], m["champion"]) for m in s["moves"]["items"]] == [("pick", pick), ("ban", ban)]
    assert s["moves"]["dropped"] == ["pick Nobody"]


def test_a_pin_below_the_top_five_is_still_shown(client, state):
    top = {r["champion"] for r in client.get("/api/series/demo/deny").json()["bans"]}
    gone = {a.champion for g in state.service.get("demo").games for a in g.picks()}
    dna = web.draft_dna(state.data.matches, THEM)
    other = next(c.champion for c in dna.picks if c.champion not in top | gone)
    s = _get(client, pin=[f"ban:{other}"])
    assert [m["champion"] for m in s["moves"]["items"]] == [other] and not s["moves"]["dropped"]
    assert {r["champion"] for r in client.get("/api/series/demo/deny").json()["bans"]} == top  # the Draft Room list is unchanged


def test_default_moves_do_not_contradict_the_page(client):
    s = _get(client, plan=_plan(client))
    picks = {m["champion"] for m in s["moves"]["items"] if m["kind"] == "pick"}
    bans = {m["champion"] for m in s["moves"]["items"] if m["kind"] == "ban"}
    now = {c["champion"] for p in s["plan"]["players"] for c in p["cells"] if c["game"] == 3}
    assert picks and bans and not bans & (picks | now)


def test_pinned_ban_on_a_planned_pick_is_called_out(client, state):
    plan = _plan(client)
    ban = client.get("/api/series/demo/deny").json()["bans"][0]["champion"]
    b = state.budgets[plan]
    state.budgets[plan] = b.with_pick("GO Top", 3, ban)
    s = _get(client, plan=plan, pin=[f"ban:{ban}"])
    assert any(ban in c and "GO Top" in c for c in s["moves"]["clashes"])


def test_plan_is_checked_against_the_live_series(client, state):
    plan = _plan(client)
    before = _get(client, plan=plan)
    assert not before["plan"]["warnings"] or all("reserve" in w for w in before["plan"]["warnings"])
    cell = before["plan"]["players"][0]["cells"][0]
    assert client.post("/api/series/demo/place", json={"champion": cell["champion"]}).status_code == 200  # banned in the live game
    after = _get(client, plan=plan)
    assert any(cell["champion"] in w and "no longer works" in w for w in after["plan"]["warnings"])
    assert after["plan"]["players"][0]["cells"][0]["state"] == "conflict"


def test_backups_are_open_and_not_already_planned(client, state):
    s = _get(client, plan=_plan(client))
    planned = {c["champion"] for p in s["plan"]["players"] for c in p["cells"]}
    locked = {a.champion for g in state.service.get("demo").games[:2] for a in g.picks()}
    for p in s["plan"]["players"]:
        assert len(p["cells"]) == 3 and not {b["champion"] for b in p["backups"]} & (planned | locked)


def test_reading_a_sheet_changes_nothing(client, state):
    plan = _plan(client)
    state.us["demo"] = THEM
    live, n_log = state.service.get("demo"), len(state.service.log.entries())
    s = _get(client, plan=plan)
    assert s["us"] == US and state.us["demo"] == THEM  # the plan is ours; the Draft Room view stays as it was
    assert state.service.get("demo") == live and len(state.service.log.entries()) == n_log
    assert _get(client, series=plan) == s  # a plan's own sheet is the live series' sheet with that plan


def test_since_filters_scouting_and_moves(client):
    full = _get(client)
    cut = full["built"]["dates"][1]
    late = _get(client, since=cut)
    assert late["built"]["dates"] == [cut, cut] and 0 < late["tendencies"]["games"] < full["tendencies"]["games"]
    none = _get(client, since="2099-01-01")
    assert "since 2099-01-01" in none["tendencies"]["note"] and none["built"]["patches"] is None
    assert client.get("/api/series/demo/prep", params={"since": "soon"}).status_code == 422


def test_standard_rules_and_unknown_team_say_why_parts_are_missing(client):
    client.post("/api/series", json={"id": "std", "format": "bo3", "ruleset": "standard", "team_a": US, "team_b": THEM})
    s = _get(client, series="std")
    assert "Fearless" in s["watch"]["note"] and s["plan"]["players"] == [] and s["tendencies"]["items"]
    client.post("/api/series", json={"id": "new", "format": "bo5", "ruleset": "hard_fearless", "team_a": US, "team_b": "Brand New"})
    s = _get(client, series="new")
    assert "No games of Brand New" in s["tendencies"]["note"] and s["moves"]["notes"] and len(s["plan"]["games"]) == 5


def test_targets_name_only_unused_comfort_picks(client, state):
    s = _get(client)
    used = {a.champion for g in state.service.get("demo").games for a in g.picks()}
    assert s["watch"]["targets"] and s["watch"]["risks"]
    for team, key in ((THEM, "targets"), (US, "risks")):
        comfort = {(e.player, e.champion) for e in state.pools[team] if e.tier.value == "comfort"}
        for r in s["watch"][key]:
            named = {c["champion"] for c in r["comfort"]}
            assert named == {c for p, c in comfort if p == r["player"]} - used
            assert r["median"] < s["built"]["forecast"]["threshold"] and r["game"] >= 3


def _draft(client, series, n):
    """Place the next n champions, taking the first one the grid allows. Picks get a role, as in the Draft Room."""
    v = client.get(f"/api/series/{series}").json()
    for _ in range(n):
        champ = next(t["champion"] for t in v["grid"] if t["can_place"])
        step = v["current_step"]
        role = step["open_roles"][0] if step["phase"] == "pick" else None
        r = client.post(f"/api/series/{series}/place", json={"champion": champ, "role": role})
        assert r.status_code == 200, r.text
        v = r.json()


def test_sheet_at_every_stage_of_a_series(client):
    """End to end: draft a Bo3 in the Draft Room and build the sheet before, during, between and after games."""
    client.post("/api/series", json={"id": "e2e", "format": "bo3", "ruleset": "hard_fearless", "team_a": US, "team_b": THEM})
    plan = _plan(client, "e2e", upto=1)
    s = _get(client, "e2e", plan=plan)
    assert s["next_game"] == {"number": 1, "last": 3, "our_side": "blue", "we_draft_first": True}
    _draft(client, "e2e", 9)  # six bans and three picks into Game 1
    s = _get(client, "e2e", plan=plan)
    states = {c["state"] for p in s["plan"]["players"] for c in p["cells"] if c["game"] == 1}
    assert "picked" in states and s["moves"]["game"] == 1
    _draft(client, "e2e", 11)
    assert client.post("/api/series/e2e/lock", json={"game": 1, "winner": US}).status_code == 200
    s = _get(client, "e2e", plan=plan)  # between games: Game 2 has no sides yet
    assert s["next_game"] == {"number": 2, "last": 3, "our_side": None, "we_draft_first": None}
    assert s["score"] == {US: 1, THEM: 0} and s["plan"]["games"] == [2, 3]
    assert client.post("/api/series/e2e/start", json={"blue": THEM}).status_code == 200
    assert _get(client, "e2e", plan=plan)["next_game"]["our_side"] == "red"
    _draft(client, "e2e", 20)
    assert client.post("/api/series/e2e/lock", json={"game": 2, "winner": US}).status_code == 200
    s = _get(client, "e2e", plan=plan)
    assert s["score"][US] == 2 and "decided" in s["watch"]["note"] and s["plan"]["players"] == []


def test_unknown_plan_is_refused(client):
    r = client.get("/api/series/demo/prep", params={"plan": "nope"})
    assert r.status_code == 404 and "nope" in r.json()["detail"]


def test_page_is_served(client):
    assert "prep.js" in client.get("/prep").text and client.get("/static/prep.js").status_code == 200


def test_the_sheet_lists_only_picks_our_players_can_make(client, state):
    deny = client.get("/api/series/demo/deny").json()
    moves = _get(client, plan=_plan(client))["moves"]
    picks = [m["champion"] for m in moves["items"] if m["kind"] == "pick"]
    assert picks == [r["champion"] for r in deny["picks"] if r["usable"]][:3]
    # A suggested pick may differ from the plan. The sheet then says so, and only about picks it lists.
    assert all(any(f"Picking {c} changes the plan" in x for c in picks) for x in moves["clashes"])
    from rifttessera.prepsheet.sheet import _moves
    first = {**deny["picks"][0], "champion": "Zyra", "usable": False}
    assert "Zyra" not in {m["champion"] for m in _moves({**deny, "picks": [first, *deny["picks"]]}, (), None)["items"]}


def test_moves_that_change_the_plan_say_so():
    from rifttessera.prepsheet.sheet import _moves
    rec = {"kind": "pick", "champion": "Fiora", "headline": "", "evidence": [], "low_sample": False, "taker": "GO Top", "usable": True}
    deny = {"game": 3, "picks": [rec], "bans": [], "notes": []}
    budget = {"players": [{"player": "GO Top", "cells": [{"game": 3, "state": "planned", "champion": "Gnar"}]}]}
    assert _moves(deny, (), budget)["clashes"] == ["Picking Fiora changes the plan, which has GO Top on Gnar in Game 3."]
    assert not _moves(deny, (), None)["clashes"]
    shared = {"players": [*budget["players"], {"player": "GO Mid", "cells": [{"game": 3, "state": "planned", "champion": "Fiora"}]}]}
    assert not _moves(deny, (), shared)["clashes"]  # a teammate already plays it in the plan
    nobody = _moves({**deny, "picks": [{**rec, "taker": None, "usable": False}]}, (), budget)
    assert not nobody["items"] and "not in the pools" in nobody["notes"][0]
