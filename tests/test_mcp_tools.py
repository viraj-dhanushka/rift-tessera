"""F13 agent tools: they answer from the app, carry sample sizes, and cannot change anything."""
from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import Client

import app.main as web
from mcp_tools import server as tools


@pytest.fixture()
def asked(monkeypatch):
    """The tools connected to a sample app in this process. Returns every request they make."""
    monkeypatch.setattr(web, "state", web.AppState(seed=7))
    seen = []

    class Recorder(TestClient):
        def request(self, method, url, **kw):
            seen.append((method, str(url), kw.get("params") or {}))
            return super().request(method, url, **kw)

    monkeypatch.setattr(tools, "client", lambda: Recorder(web.app))
    return seen


def call(name, **args):
    async def go():
        async with Client(tools.server) as c:
            return await c.call_tool(name, args)
    return asyncio.run(go())


def answer(name, **args):
    r = call(name, **args)
    assert not r.is_error, r.content
    return r.structured_content


def test_the_five_tools_are_offered_as_read_only():
    async def go():
        async with Client(tools.server) as c:
            return (await c.list_tools()).tools
    found = {t.name: t for t in asyncio.run(go())}
    assert set(found) == {"series_state", "remaining_pool", "opponent_tendencies", "forecast", "recommendations"}
    assert all(t.annotations.read_only_hint and t.description for t in found.values())


def test_tools_match_the_app_and_change_nothing(asked):
    before = web.state.service.get("demo"), dict(web.state.pools), dict(web.state.us)
    s = answer("series_state")
    assert s["series"]["teams"] == ["Granite Owls", "Ember Tide"] and s["turn"]["phase"] == "ban"
    assert s["win_estimate"]["label"] == "estimate" and s["data_source"]["label"] == "generated"
    pool = answer("remaining_pool", team="Granite Owls")
    assert [t["team"] for t in pool["teams"]] == ["Granite Owls"]
    top = next(p for p in pool["teams"][0]["players"] if p["player"] == "GO Top")
    assert "Jayce" not in top["open"]["comfort"] and top["gone"] >= 1  # picked in Game 1
    habits = answer("opponent_tendencies", team="Ember Tide")
    assert habits["habits"] and all(h["rate"]["total"] >= 5 for h in habits["habits"]) and habits["sources"]
    assert answer("forecast", runs=200)["runs"] == 200
    assert answer("recommendations")["picks"][0]["evidence"]
    assert {m for m, _, _ in asked} == {"GET"}
    assert before == (web.state.service.get("demo"), dict(web.state.pools), dict(web.state.us))


@pytest.mark.parametrize("name, args, words", [
    ("series_state", {"series_id": "nope"}, "nope"),
    ("series_state", {"series_id": "../meta"}, "only letters"),
    ("recommendations", {"series_id": "demo/budget"}, "only letters"),
    ("opponent_tendencies", {"team": "Ember Tide", "since": "last month"}, "since"),
    ("remaining_pool", {"team": "Nobody"}, "not in this series"),
    ("opponent_tendencies", {"team": "Nobody"}, "no scouting data"),
    ("forecast", {"runs": 1}, "runs"),
])
def test_mistakes_get_a_reason(asked, name, args, words):
    r = call(name, **args)
    assert r.is_error and words in r.content[0].text


def test_answers_are_the_apps_own_for_any_series_and_settings(asked):
    app = TestClient(web.app)
    app.post("/api/series", json={"id": "two", "format": "bo3", "ruleset": "hard_fearless", "team_a": "Ember Tide", "team_b": "Harbor Wolves"})
    v = app.get("/api/series/two").json()
    s = answer("series_state", series_id="two")
    assert (s["series"], s["open_game"], s["win_estimate"]["p_blue"]) == (v["series"], v["game"], v["win"]["p_blue"])
    assert answer("series_state")["locked_champions"] == app.get("/api/series/demo").json()["locked_count"] != {}
    both = answer("remaining_pool")
    assert len(both["teams"]) == 2
    for t, seen in zip(app.get("/api/series/demo").json()["pools"], both["teams"]):
        for p, q in zip(t["players"], seen["players"]):
            entries = [e for es in p["tiers"].values() for e in es]
            assert q["gone"] + sum(map(len, q["open"].values())) == len(entries)
            assert q["gone"] == sum(e["state"] != "available" for e in entries)
    q = {"since": "2026-09-05", "until": "2026-09-25", "min_sample": 7}
    want = app.get("/api/scout", params={"team": "Ember Tide", **q}).json()
    got = answer("opponent_tendencies", team="Ember Tide", **q)
    assert got["filter"] == want["filter"] and got["habits"] == want["dna"]["top"] and got["predictability"] == want["predict"]
    assert got["fearless"]["saved_for_later"] == want["shift"]["saved_for_later"] and got["fearless"]["style"] == want["shift"]["styles"]["summary"]
    q = {"runs": 150, "seed": 4, "threshold": 3}
    assert answer("forecast", series_id="two", **q) == app.get("/api/forecast", params={"series": "two", **q}).json()
    assert answer("recommendations", series_id="two") == app.get("/api/series/two/deny").json()


@pytest.mark.parametrize("reply, words", [
    (httpx.Response(200, text="<html>"), "does not look like"), (httpx.Response(200, json=[]), "does not look like"),
    (httpx.Response(302, headers={"location": "http://example.com"}), "does not look like"), (httpx.Response(500, text="x"), "HTTP 500"),
    (httpx.ReadTimeout("slow"), "still working"),
])
def test_odd_answers_are_explained(monkeypatch, reply, words):
    def handle(_):
        if isinstance(reply, Exception):
            raise reply
        return reply
    monkeypatch.setattr(tools, "client", lambda: httpx.Client(base_url="http://127.0.0.1", transport=httpx.MockTransport(handle)))
    r = call("series_state")
    assert r.is_error and words in r.content[0].text


def test_says_when_the_app_is_not_running(monkeypatch):
    monkeypatch.setattr(tools, "client", lambda: httpx.Client(
        base_url="http://127.0.0.1", transport=httpx.MockTransport(lambda _: (_ for _ in ()).throw(httpx.ConnectError("no")))))
    r = call("series_state")
    assert r.is_error and "Start the app" in r.content[0].text


def test_only_an_app_on_this_computer(monkeypatch):
    assert tools.client().trust_env is False  # a proxy would see the requests
    monkeypatch.setenv("RIFT_URL", "https://example.com")
    r = call("series_state")
    assert r.is_error and "this computer" in r.content[0].text
