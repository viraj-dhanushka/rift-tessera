"""F8 Macro Context Cards: the figures, the event reader (on invented events) and the API."""
from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest
import zstandard
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as hs

import app.main as web
from test_grid import series_events  # invented events; pytest puts this folder on the path
from rifttessera.data import grid
from rifttessera.data.sample import generate
from rifttessera.scouting.common import Filter, Rate
from rifttessera.scouting.macro import CLEAR, chance_of_gap, macro_view
from rifttessera.series.models import JUNGLE_STARTS, OBJECTIVES, EarlyGame


@pytest.fixture(scope="module")
def league():
    return generate(7)


def rows(card):
    return {r["key"]: r for g in card["groups"] for r in g["rows"]}


# ---------- the card ----------

def test_card_splits_games_with_and_without_the_champion(league):
    team, champion = "Ember Tide", league.early_truth["Ember Tide"].dragon_champion
    card = macro_view(league.matches, league.early, team, champion)
    games = [(m, g) for m in league.matches if team in m.team_names for g in m.games]
    with_it = [(m, g) for m, g in games if champion in {a.champion for a in g.picks(team)}]
    assert (card["games"], card["other_games"]) == (len(with_it), len(games) - len(with_it))
    assert card["wins"]["count"] == sum(g.winner == team for _, g in with_it)
    facts = [league.early[(m.id, g.number, team)] for m, g in with_it]
    assert rows(card)["start_top"]["here"]["count"] == sum(e.jungle_start == "top" for e in facts)
    assert rows(card)["ahead_15"]["here"]["count"] == sum(e.gold_15 > 0 for e in facts)
    assert [(g["series"], g["game"]) for g in card["from_games"]] == [(m.id, g.number) for m, g in reversed(with_it)]


def test_every_value_has_its_sample_size_and_low_flag(league):
    for team in league.truth:
        for champion in (None, league.early_truth[team].dragon_champion):
            for r in rows(macro_view(league.matches, league.early, team, champion, min_sample=17)).values():
                for cell in (r["here"], r["rest"]):
                    if cell:
                        assert cell["total"] > 0 and cell["low"] == (cell["total"] < 17)


def test_missing_facts_leave_the_count_and_unrecorded_rows_are_listed(league):
    team = "Ember Tide"
    keys = [k for k in league.early if k[2] == team]
    early = {k: EarlyGame(first_blood=True) if i < 6 else EarlyGame() for i, k in enumerate(keys)}
    card = macro_view(league.matches, early, team)
    assert rows(card).keys() == {"first_blood"}  # nothing else was recorded, so nothing else is shown
    assert rows(card)["first_blood"]["here"]["text"] == "6/6 games"
    assert "Gold: ahead at 10 minutes" in {n["label"] for n in card["not_available"]}
    assert macro_view(league.matches, {}, team)["groups"] == []


def test_jungle_route_is_always_named_as_not_available(league):
    assert "Full jungle route" in {n["label"] for n in macro_view(league.matches, league.early, "Ember Tide")["not_available"]}


def test_summary_never_claims_from_few_games_or_none(league):
    team = "Ember Tide"
    champion = league.early_truth[team].dragon_champion
    few = macro_view(league.matches, league.early, team, champion, min_sample=50)
    assert few["low"] and len(few["summary"]) == 1 and "too few" in few["summary"][0]
    unplayed = next(c for c in ("Garen", "Teemo", "Yuumi", "Ahri", "Jinx", "Zed") if not macro_view(league.matches, league.early, team, c)["games"])
    card = macro_view(league.matches, league.early, team, unplayed)
    assert card["summary"] == [f"{team} did not play {unplayed} in these games."] and card["wins"] is None
    assert card["from_games"] == []


def test_summary_says_when_there_is_nothing_to_compare_with(league):
    team, champion = "Ember Tide", league.early_truth["Ember Tide"].dragon_champion
    games = [(m, g) for m in league.matches if team in m.team_names for g in m.games]
    used = [replace(m, games=(g,)) for m, g in games if champion in {a.champion for a in g.picks(team)}]
    other = [replace(m, games=(g,)) for m, g in games if champion not in {a.champion for a in g.picks(team)}]
    assert "nothing to compare" in macro_view(used, league.early, team, champion)["summary"][0]
    assert macro_view(used + other[:1], league.early, team, champion)["summary"] == ["Only 1 other game: too few to compare with."]


def test_filter_limits_both_columns(league):
    team, champion = "Ember Tide", league.early_truth["Ember Tide"].dragon_champion
    full = macro_view(league.matches, league.early, team, champion)
    part = macro_view(league.matches, league.early, team, champion, Filter(patches=("sample-1",)))
    assert part["games"] < full["games"] and part["other_games"] < full["other_games"]
    assert {g["patch"] for g in part["from_games"]} == {"sample-1"}


@settings(max_examples=150, deadline=None)
@given(hs.integers(1, 30), hs.integers(1, 90), hs.data())
def test_chance_of_gap_is_a_symmetric_probability(n, m, data):
    a, b = Rate(data.draw(hs.integers(0, n)), n), Rate(data.draw(hs.integers(0, m)), m)
    p = chance_of_gap(a, b)
    assert 0 < p <= 1 and math.isclose(p, chance_of_gap(b, a))


def test_chance_of_gap_matches_known_values():
    assert chance_of_gap(Rate(3, 4), Rate(1, 4)) == pytest.approx(34 / 70)  # the lady tasting tea, two-sided
    assert chance_of_gap(Rate(5, 10), Rate(50, 100)) == pytest.approx(1)


def test_planted_habits_are_found_and_chance_rarely_makes_a_headline():
    found = planted = false_alarms = cards = 0
    for seed in range(1, 9):
        d = generate(seed)
        for team, habit in d.early_truth.items():
            for champion in {p["champion"] for p in macro_view(d.matches, d.early, team)["picks"]}:
                claims = [s for s in macro_view(d.matches, d.early, team, champion)["summary"] if "without." in s and "No clear" not in s]
                if champion == habit.dragon_champion:
                    planted, found = planted + 1, found + bool(claims)
                else:
                    cards, false_alarms = cards + 1, false_alarms + bool(claims)
    assert planted >= 30 and found / planted > 0.6
    # Other champions have no effect of their own, though a few share games with the dragon champion.
    assert cards > 300 and false_alarms / cards < 2 * CLEAR


# ---------- the generated sample ----------

def test_sample_early_games_are_complete_and_agree_between_teams(league):
    for m in league.matches:
        for g in m.games:
            a, b = (league.early[(m.id, g.number, t)] for t in (g.blue, g.red))
            assert a.first_blood != b.first_blood and a.first_dragon != b.first_dragon
            assert a.gold_10 == -b.gold_10 and a.gold_15 == -b.gold_15
            for e in (a, b):
                assert e.objective in (*OBJECTIVES, "none") and e.jungle_start in JUNGLE_STARTS
                assert (e.objective_at is None) == (e.objective == "none")
            if a.objective == b.objective == "dragon":
                assert abs(a.objective_at - b.objective_at) >= 300  # a dragon needs five minutes to come back
    assert len(league.early) == 2 * sum(len(m.games) for m in league.matches)
    assert generate(7).early == league.early


# ---------- reading events ----------

BLUE_BUFF, RED_BUFF = (3821, 7901), (7772, 4011)


def mirrored(spot):
    return 14850 - spot[0], 14900 - spot[1]


@pytest.mark.parametrize("spot,side,expected", [
    (BLUE_BUFF, "blue", "top"), (RED_BUFF, "blue", "bottom"), (mirrored(BLUE_BUFF), "red", "bottom"),
    (mirrored(RED_BUFF), "red", "top"), (mirrored(RED_BUFF), "blue", "enemy"), (BLUE_BUFF, "red", "enemy"), ((7400, 7400), "blue", None)])
def test_jungle_start_reads_the_half_of_the_map(spot, side, expected):
    stood = [(t, *spot) for t in (95, 100, 110)]
    assert grid.jungle_start(stood, 207, side) == expected
    assert grid.jungle_start([(t - 35, x, y) for t, x, y in stood], 172, side) == expected  # camps appear earlier since 2026


def test_jungle_start_needs_agreement_and_a_plausible_clock():
    mixed = [(95, *BLUE_BUFF), (100, *RED_BUFF)]
    assert grid.jungle_start(mixed, 207, "blue") is None
    assert grid.jungle_start([(95, *BLUE_BUFF)], None, "blue") is None
    assert grid.jungle_start([(230, *BLUE_BUFF)], 344, "blue") is None  # the feed missed the first scuttler
    assert grid.jungle_start([(60, *BLUE_BUFF), (150, *RED_BUFF)], 207, "blue") is None  # outside the window


def event(kind, at, actor_team=None, target=None, gold=None, gid="g1", **actor):
    g = {"id": gid, "clock": {"currentSeconds": at}, "teams": [{"id": t, "totalMoneyEarned": v} for t, v in (gold or {}).items()]}
    return {"type": kind, "actor": {"type": "player", "id": "p", "state": {"teamId": actor_team}, **actor}, "target": target or {},
            "seriesState": {"games": [g]}}


def read(events):
    start = {"type": "series-started-game", "target": {"id": "g1"}}
    s = grid.summarise_sessions([{"occurredAt": "2026-01-01T10:00:00Z", "events": [e]} for e in (start, *events)])[0]
    return grid.early_facts(s["early"]["g1"], [{"id": "A", "side": "blue", "players": []}, {"id": "B", "side": "red", "players": []}])


def test_first_blood_objective_and_dragon():
    def victim(team):
        return {"id": "v", "state": {"teamId": team}}
    f = read([
        event("game-killed-player", 100, target=victim("A"), type="game"),  # an execution is not first blood
        event("player-killed-player", 200, "B", victim("A")),
        event("player-killed-player", 210, "A", victim("B")),
        event("player-killed-BTierNPC", 215, "A", {"id": "riftScuttlerTop"}),  # not an objective here
        event("player-killed-ATierNPC", 400, "A", {"id": "voidGrub2"}),
        event("team-killed-ATierNPC", 500, None, {"id": "infernalDrake"}, type="team", id="B"),
        event("player-killed-ATierNPC", 900, "A", {"id": "hextechDrake"})])
    assert (f["A"]["first_blood"], f["B"]["first_blood"]) == (False, True)
    assert (f["A"]["objective"], f["A"]["objective_at"]) == ("void grubs", 400)
    assert (f["B"]["objective"], f["B"]["objective_at"]) == ("dragon", 500)
    assert (f["A"]["first_dragon"], f["B"]["first_dragon"]) == (False, True)


def test_gold_uses_the_nearest_reading_and_only_a_near_one():
    f = read([event("x", 590, gold={"A": 100, "B": 0}), event("x", 602, gold={"A": 900, "B": 400}), event("x", 612, gold={"A": 0, "B": 0}),
              event("x", 880, gold={"A": 5000, "B": 1})])
    assert (f["A"]["gold_10"], f["B"]["gold_10"]) == (500, -500)
    assert f["A"]["gold_15"] is None


def test_nothing_recorded_reads_as_unknown():
    f = read([])
    assert f["A"]["first_blood"] is None and f["A"]["first_dragon"] is None and f["A"]["gold_10"] is None
    assert grid.early_facts(None, []) == {}


def test_early_games_go_through_the_store(tmp_path):
    events = series_events("s1")
    gid = "s1-g1"
    live = {"id": gid, "clock": {"currentSeconds": 600}, "teams": [{"id": "A", "totalMoneyEarned": 9000}, {"id": "B", "totalMoneyEarned": 8000}]}
    at = next(i for i, e in enumerate(events) if e["events"][0]["type"] == "series-started-game")
    crab = {"type": "game-respawned-BTierNPC", "target": {"id": "riftScuttlerTop"}, "seriesState": {"games": [{"id": gid, "clock": {"currentSeconds": 207}}]}}
    stand = {"type": "player-moved", "seriesState": {"games": [{"id": gid, "clock": {"currentSeconds": 100}, "teams": [
        {"players": [{"id": "A-jungle", "position": {"x": 3821, "y": 7901}}, {"id": "A-mid", "position": {"x": 7772, "y": 4011}}]}]}]}}
    for e in ({"type": "x", "seriesState": {"games": [live]}}, crab, stand):
        events.insert(at + 1, {"occurredAt": "2026-01-01T11:00:30Z", "events": [e]})
    (tmp_path / "lol").mkdir()
    (tmp_path / "meta").mkdir()
    (tmp_path / "lol/s1.zst").write_bytes(zstandard.compress("\n".join(map(json.dumps, events)).encode()))
    (tmp_path / "lol/series.csv").write_text("series_id,title,event,stage,scheduled_start,file\ns1,lol,Cup,Final,2026-01-01T10:00:00Z,lol/s1.zst")
    (tmp_path / "meta/teams.csv").write_text("team_id,title,name\nA,lol,Alpha\nB,lol,Beta\n")
    (tmp_path / "meta/players.csv").write_text("player_id,title,name\n" + "\n".join(
        f"{t}-{r},lol,{t} {r}" for t in "AB" for r in ("top", "jungle", "mid", "bot", "support")))
    grid.build(tmp_path, tmp_path / "store.duckdb", workers=1)
    early = grid.load_store(tmp_path / "store.duckdb")[3]
    assert set(early) == {("s1", n, t) for n in (1, 2) for t in ("Alpha", "Beta")}
    assert early[("s1", 1, "Alpha")] == EarlyGame(None, "none", None, None, 1000, None, "top")  # the jungler's start, not mid's
    assert early[("s1", 1, "Beta")].gold_10 == -1000


# ---------- the API ----------

@pytest.fixture(scope="module")
def client():
    old = web.state
    web.state = web.AppState(seed=7)
    yield TestClient(web.app)
    web.state = old


def test_api_card_and_scout_summary(client):
    r = client.get("/api/macro", params={"team": "Ember Tide", "champion": "miss fortune", "patch": ["sample-1", "sample-2"], "min_sample": 3}).json()
    assert r["champion"] == "Miss Fortune" and r["min_sample"] == 3 and r["data_source"]["label"] == "generated"
    assert r["games"] == len(r["from_games"]) > 0 and {g["patch"] for g in r["from_games"]} <= {"sample-1", "sample-2"}
    page = client.get("/api/scout", params={"team": "Ember Tide"}).json()["macro"]
    assert page["champion"] is None and page["games"] > 50 and len(page["picks"]) == 12


def test_api_refuses_unknown_names(client):
    assert client.get("/api/macro", params={"team": "Nobody", "champion": "Vi"}).status_code == 404
    assert client.get("/api/macro", params={"team": "Ember Tide", "champion": "Nobody"}).status_code == 404
