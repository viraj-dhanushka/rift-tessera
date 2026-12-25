"""Draft Room API (F3 UI, F12): the web layer over SeriesService."""
from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

import app.main as web


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(web, "state", web.AppState(seed=7))
    return TestClient(web.app)


def first(view, pred):
    return next(t for t in view["grid"] if pred(t))


def test_page_and_static_assets_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "draftroom.js" in r.text
    assert client.get("/static/draftroom.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200


def test_demo_series_is_labelled_generated_and_starts_at_game_3(client):
    v = client.get("/api/series/demo").json()
    assert v["data_source"]["label"] == "generated"
    assert [g["locked"] for g in v["games"]] == [True, True, False]
    assert v["viewing"] == 3
    assert sorted(v["series"]["wins"].values()) == [1, 1]  # demo picks a 1-1 series so Games 3 to 5 stay possible
    assert v["current_step"]["index"] == 0 and v["current_step"]["phase"] == "ban"
    # Hard Fearless: every pick from Games 1 and 2 is gone for both teams.
    picked = {a["champion"] for g in (1, 2) for a in client.get(f"/api/series/demo?game={g}").json()["game"]["actions"]
              if a["phase"] == "pick"}
    gone = {t["champion"] for t in v["grid"] if t["status"] == "locked_for_both"}
    assert picked == gone and len(gone) == 20


def test_locked_pick_is_refused_with_game_and_team(client):
    v = client.get("/api/series/demo").json()
    # Fill the six opening bans with open champions, reaching the first pick.
    for _ in range(6):
        champ = first(v, lambda t: t["can_place"])["champion"]
        v = client.post("/api/series/demo/place", json={"champion": champ}).json()
    assert v["current_step"]["phase"] == "pick"
    gone = first(v, lambda t: t["status"] == "locked_for_both")
    assert gone["can_place"] is False and "in Game" in gone["blocked"]
    r = client.post("/api/series/demo/place", json={"champion": gone["champion"], "role": "mid"})
    assert r.status_code == 409
    assert re.search(r"can't pick .*: .+ picked it in Game \d", r.json()["detail"])


def test_pick_records_role_and_player_then_undo_redo(client):
    v = client.get("/api/series/demo").json()
    for _ in range(6):
        v = client.post("/api/series/demo/place", json={"champion": first(v, lambda t: t["can_place"])["champion"]}).json()
    champ = first(v, lambda t: t["can_place"] and "mid" in t["roles"])["champion"]
    v = client.post("/api/series/demo/place", json={"champion": champ, "role": "mid"}).json()
    last = v["game"]["actions"][-1]
    assert (last["champion"], last["role"]) == (champ, "mid") and last["player"].endswith("Mid")
    assert "mid" not in v["current_step"]["open_roles"] or v["current_step"]["team"] != last["team"]
    v = client.post("/api/series/demo/undo", json={}).json()
    assert len(v["game"]["actions"]) == 6
    v = client.post("/api/series/demo/redo", json={}).json()
    assert v["game"]["actions"][-1]["champion"] == champ


def test_lock_requires_complete_draft_and_reopen_requires_reason(client):
    r = client.post("/api/series/demo/lock", json={"game": 3})
    assert r.status_code == 409 and "not complete" in r.json()["detail"]
    r = client.post("/api/series/demo/reopen", json={"game": 1, "reason": "  "})
    assert r.status_code == 409 and "reason" in r.json()["detail"]
    r = client.post("/api/series/demo/reopen", json={"game": 1, "reason": "wrong side recorded"})
    assert r.status_code == 200
    log = client.get("/api/series/demo/log").json()
    assert log[-1]["action"] == "reopen_game" and log[-1]["reason"] == "wrong side recorded"


def test_plan_branch_never_changes_live_series(client):
    live_before = client.get("/api/series/demo").json()
    b = client.post("/api/series/demo/branch", json={"upto_game": 3}).json()
    assert b["series"]["mode"] == "plan" and b["series"]["id"] == "demo-plan1"
    champ = first(b, lambda t: t["can_place"])["champion"]
    client.post("/api/series/demo-plan1/place", json={"champion": champ})
    live_after = client.get("/api/series/demo").json()
    assert live_after["game"] == live_before["game"]
    assert client.delete("/api/series/demo").status_code == 409  # live series cannot be deleted
    assert client.delete("/api/series/demo-plan1").status_code == 200


def test_create_series_with_custom_team_has_no_pool(client):
    r = client.post("/api/series", json={"id": "s1", "format": "bo3", "ruleset": "soft_fearless",
                                         "team_a": "Granite Owls", "team_b": "New Team", "blue": "New Team"})
    assert r.status_code == 200
    v = r.json()
    assert v["game"]["blue"] == "New Team" and v["current_step"]["team"] == "New Team"
    pools = {p["team"]: p for p in v["pools"]}
    assert pools["Granite Owls"]["has_pool"] and not pools["New Team"]["has_pool"]
    assert client.post("/api/series", json={"id": "s1", "format": "bo3", "ruleset": "standard",
                                            "team_a": "A", "team_b": "B"}).status_code == 409
    assert client.post("/api/series", json={"id": "s2", "format": "bo7", "ruleset": "standard",
                                            "team_a": "A", "team_b": "B"}).status_code == 409
    assert client.post("/api/series", json={"id": "bad id!", "format": "bo3", "ruleset": "standard",
                                            "team_a": "A", "team_b": "B"}).status_code == 422


def test_log_export_is_jsonl(client):
    r = client.get("/api/series/demo/log.jsonl")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = [json.loads(line) for line in r.text.splitlines()]
    assert rows[0]["action"] == "create_series" and [x["seq"] for x in rows] == sorted(x["seq"] for x in rows)


def test_perspective_switch_and_unknown_series(client):
    v = client.get("/api/series/demo", params={"us": "Ember Tide"}).json()
    assert v["series"]["us"] == "Ember Tide"
    assert client.get("/api/series/demo", params={"us": "Nobody"}).status_code == 404
    assert client.get("/api/series/nope").status_code == 404


def test_view_is_deterministic(client):
    a = client.get("/api/series/demo?game=2").json()
    b = client.get("/api/series/demo?game=2").json()
    assert a == b


def test_redo_is_offered_only_after_an_undo(client):
    view = client.get("/api/series/demo").json()
    assert view["game"]["can_redo"] is False
    champion = first(view, lambda t: t["can_place"])["champion"]
    assert client.post("/api/series/demo/place", json={"champion": champion}).json()["game"]["can_redo"] is False
    assert client.post("/api/series/demo/undo", json={}).json()["game"]["can_redo"] is True
    assert client.post("/api/series/demo/redo", json={}).json()["game"]["can_redo"] is False


def test_a_new_plan_does_not_inherit_a_deleted_plans_redo(monkeypatch):
    monkeypatch.setattr(web, "state", web.AppState(seed=7))
    c = TestClient(web.app)
    first = next(t["champion"] for t in c.get("/api/series/demo").json()["grid"] if t["can_place"])
    c.post("/api/series/demo/place", json={"champion": first})
    branch = lambda: c.post("/api/series/demo/branch", json={"upto_game": 3}).json()["series"]["id"]
    a = branch()
    assert c.post(f"/api/series/{a}/undo", json={}).json()["game"]["can_redo"]
    assert c.delete(f"/api/series/{a}").status_code == 200
    b = branch()
    assert a == b and not c.get(f"/api/series/{b}").json()["game"]["can_redo"]
