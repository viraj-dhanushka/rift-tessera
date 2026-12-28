"""GRID ingest, derived pools and history-only training, on small invented events (never GRID data)."""
from __future__ import annotations

import json
from dataclasses import replace

import pytest
import zstandard
from fastapi.testclient import TestClient

import app.main as web
from rifttessera.data import dataset, grid
from rifttessera.data.champions import load_champions, with_observed_roles
from rifttessera.data.sample import generate
from rifttessera.model.live import live_estimate
from rifttessera.model.win import HistoryRule, _History, train
from rifttessera.pools.derive import PoolRule, derive_entries, derive_tiers
from rifttessera.series.models import ROLES, Phase, Side, Tier
from rifttessera.series.rules import builtin_ruleset
from rifttessera.series.service import SeriesService, play_draft

# Where each role stands early on (top lane is high y, low x), and what it kills.
SPOT = {"top": (2000, 12000), "jungle": (5000, 8000), "mid": (7000, 7200), "bot": (12000, 2000), "support": (12200, 2300)}
KILLS = {"top": (200, 5), "jungle": (30, 150), "mid": (210, 8), "bot": (230, 10), "support": (25, 0)}
CHAMPS = sorted(load_champions().names)


def lineup(team: str, spots=SPOT) -> list[dict]:
    """Five players, listed in an order that is not role order."""
    return [{"id": f"{team}-{r}", "name": f"{team} {r}", "spot": spots[r], "kills": KILLS[r]}
            for r in ("support", "mid", "top", "bot", "jungle")]


def series_events(sid: str, n_games: int = 2, fmt: str = "best-of-3", valid: bool = True, repeat: bool = False,
                  first: str = "blue", drop: str | None = None) -> list[dict]:
    order = builtin_ruleset("hard_fearless").steps_for(Side(first))
    out = [{"occurredAt": "2026-01-01T10:00:00Z", "events": [{"type": "grid-started-feed", "includesFullState": True}]}]
    games = []
    for n in range(1, n_games + 1):
        gid = f"{sid}-g{n}"
        champs = iter(CHAMPS[0 if repeat else (n - 1) * 20:])
        draft, picked = [], {"A": [], "B": []}
        side_team = {"blue": "A", "red": "B"}
        for i, (phase, side) in enumerate(order, start=1):
            c, t = next(champs), side_team[side.value]
            draft.append({"sequenceNumber": i, "type": phase.value, "drafter": {"id": t}, "draftable": {"name": c}})
            if phase is Phase.PICK:
                picked[t].append(c)
        if drop == "ban":
            del draft[1]
        if drop == "pick":
            del draft[-1]
        teams, live = [], []
        for t, side in (("A", "blue"), ("B", "red")):
            ps = lineup(t)
            teams.append({"id": t, "side": side, "won": t == ("A" if n % 2 else "B"), "players": [
                {"id": p["id"], "name": p["name"], "participationStatus": "active", "character": {"name": c},
                 "unitKills": [{"unitName": "minion", "count": p["kills"][0]}, {"unitName": "neutralMinion", "count": p["kills"][1]}]}
                for p, c in zip(ps, picked[t])]})
            live.append({"players": [{"id": p["id"], "position": {"x": p["spot"][0], "y": p["spot"][1]}} for p in ps]})
        out.append({"occurredAt": f"2026-01-01T1{n}:00:00Z", "events": [{"type": "series-started-game", "target": {"id": gid}}]})
        for minute in (2, 5, 8):
            out.append({"occurredAt": f"2026-01-01T1{n}:0{minute}:00Z", "events": [
                {"type": "player-moved", "seriesState": {"games": [{"id": gid, "teams": live}]}}]})
        games.append({"id": gid, "sequenceNumber": n, "titleVersion": {"name": "16.1"}, "teams": teams,
                      "draftActions": draft[::-1]})
    out.append({"occurredAt": "2026-01-01T19:00:00Z", "events": [{"type": "grid-ended-series", "includesFullState": True, "seriesState": {
        "id": sid, "format": fmt, "valid": valid, "startedAt": "2026-01-01T10:00:00Z", "games": games}}]})
    return out


@pytest.fixture
def source(tmp_path):
    """Writes invented series files in the layout of the GRID starter repository."""
    def make(**series: list[dict]):
        (tmp_path / "lol").mkdir()
        (tmp_path / "meta").mkdir()
        rows = ["series_id,title,event,stage,scheduled_start,file"]
        for sid, events in series.items():
            name = f"lol/events_{sid}_grid.jsonl.zst"
            (tmp_path / name).write_bytes(zstandard.compress("\n".join(json.dumps(e) for e in events).encode()))
            rows.append(f"{sid},lol,Test Cup,Finals,2026-01-01T10:00:00Z,{name}")
        (tmp_path / "lol/series.csv").write_text("\n".join(rows))
        (tmp_path / "meta/teams.csv").write_text("team_id,title,name\nA,lol,Alpha\nB,lol,Beta\n")
        (tmp_path / "meta/players.csv").write_text("player_id,title,name\n" + "\n".join(
            f"{t}-{r},lol,{t} {r} " for t in "AB" for r in ROLES))
        return tmp_path
    return make


def build(src):
    out = src / "store.duckdb"
    info = grid.build(src, out, workers=1)
    matches, events, stored, _ = grid.load_store(out)
    return matches, events, stored, info


def test_build_and_load_keep_drafts_roles_and_event(source):
    matches, events, stored, info = build(source(s1=series_events("s1")))
    m = matches[0]
    assert (m.id, m.source, m.format, m.ruleset_name, m.team_names) == ("s1", "GRID", "bo3", "hard_fearless", ("Alpha", "Beta"))
    assert events == {"s1": "Test Cup, Finals"} and stored["games"] == info["games"] == 2
    assert [g.winner for g in m.games] == ["Alpha", "Beta"]
    for g in m.games:
        assert [(a.phase, a.side) for a in g.actions] == list(builtin_ruleset("hard_fearless").steps)
        for team, letter in (("Alpha", "A"), ("Beta", "B")):
            # Names are trimmed, and roles come from play rather than from the listed order.
            assert {a.role: a.player for a in g.picks(team)} == {r: f"{letter} {r}" for r in ROLES}
        assert all(a.role is None and a.player is None for a in g.actions if a.phase is Phase.BAN)


def test_lane_swap_does_not_change_roles():
    swapped = {**SPOT, "top": SPOT["bot"], "bot": SPOT["top"], "support": (2200, 11800)}
    players = []
    for p in lineup("A", swapped):
        x, y = p["spot"]
        near = {q["id"]: ((q["spot"][0] - x) ** 2 + (q["spot"][1] - y) ** 2) ** 0.5 for q in lineup("A", swapped) if q["id"] != p["id"]}
        players.append({"id": p["id"], "minions": p["kills"][0], "monsters": p["kills"][1], "diag": y - x, "near": near})
    assert grid.roles_from_play(players) == {f"A-{r}": r for r in ROLES}
    assert grid.roles_from_play(players[:4]) is None


def test_invalid_series_repeats_and_incomplete_drafts(source):
    matches, _, _, info = build(source(
        bad=series_events("bad", valid=False), rep=series_events("rep", repeat=True),
        short=series_events("short", n_games=1, drop="pick"), noban=series_events("noban", n_games=1, drop="ban")))
    by_id = {m.id: m for m in matches}
    assert set(by_id) == {"rep", "noban"}
    assert by_id["rep"].ruleset_name == "standard"  # the same champions twice: not Fearless
    assert len(by_id["noban"].games[0].actions) == 19
    assert info["invalid_series"] == 1
    assert info["skipped"] == {"incomplete draft": 1, "series without a usable game": 1}


def test_red_can_draft_first(source):
    matches, *_ = build(source(s1=series_events("s1", first="red")))
    g = matches[0].games[0]
    assert g.first is Side.RED and g.actions[0].side is Side.RED
    svc = SeriesService()
    m = matches[0]
    svc.create_series("x", "bo3", "hard_fearless", m.team_a, m.team_b, "test")
    svc.start_game("x", g.blue, "test", first=g.first)
    play_draft(svc, "x", [a.champion for a in g.actions], "test", roles=[a.role for a in g.actions])
    assert [(a.phase, a.side, a.champion) for a in svc.get("x").games[0].actions] == [(a.phase, a.side, a.champion) for a in g.actions]


def test_missing_files_are_reported(source):
    src = source(s1=series_events("s1"))
    next((src / "lol").glob("*.zst")).unlink()
    with pytest.raises(FileNotFoundError, match="1 of 1"):
        grid.build(src, src / "store.duckdb", workers=1)


def test_pool_rule_counts_only_recent_games():
    rule = PoolRule(window=6, comfort_min=3, playable_min=2)
    picks = ["Old"] * 5 + ["Ahri"] * 3 + ["Azir"] * 2 + ["Zed"]
    assert derive_tiers(picks, rule) == {"Ahri": Tier.COMFORT, "Azir": Tier.PLAYABLE, "Zed": Tier.EMERGENCY}
    e = derive_entries("P", [(c, c == "Ahri") for c in picks], rule)
    assert [(x.champion, x.tier, x.games, x.win_rate, x.source) for x in e][0] == ("Ahri", Tier.COMFORT, 3, 1.0, "derived")
    assert "Old" not in {x.champion for x in e}


def test_observed_roles_replace_listed_ones():
    ms = generate(7).matches
    champs = with_observed_roles(load_champions(), ms)
    seen = {(a.champion, a.role) for m in ms for g in m.games for a in g.picks()}
    assert all((c, r) in seen for c, rs in champs.roles.items() for r in rs if any(c == s for s, _ in seen))
    assert set(load_champions().names) <= set(champs.names)


def test_history_uses_only_earlier_days():
    """No leakage: changing a series, or anything on or after its day, cannot change what was known before it."""
    ms = sorted(generate(7).matches, key=lambda m: (m.date, m.id))
    rule = HistoryRule(min_team_games=1, min_player_games=1)
    m = ms[-1]
    past = _History(rule)
    past.add_day([x for x in ms if x.date < m.date])
    ctx = past.context(m)
    before = {a.champion for x in ms if x.date < m.date for g in x.games for a in g.picks()}
    assert {c for _, c in ctx.tiers} <= before
    # Two series on one day do not see each other, so their ids (and so their order) must not matter.
    # The windows are long enough here that no old game drops out.
    rule = HistoryRule(form_games=10**6, priority_games=10**6, min_team_games=1, min_player_games=1,
                       pool=PoolRule(window=10**6))
    same_day = [replace(x, date=ms[i // 2 * 2].date) for i, x in enumerate(ms)]
    renamed = [replace(x, id=f"{'ba'[i % 2]}{i // 2:03}") for i, x in enumerate(same_day)]
    a, b = (train(v, generate(7).pools, history=rule).card["holdout"] for v in (same_day, renamed))
    assert a == b


def test_picks_without_a_known_player_are_not_pooled():
    """Picks whose player is not known belong to nobody. They must not add up to one nameless player's pool."""
    ms = sorted(generate(7).matches, key=lambda m: m.date)[-20:]
    unknown = [replace(m, games=tuple(replace(g, actions=tuple(replace(a, player=None) for a in g.actions))
                                      for g in m.games)) for m in ms]
    past = _History(HistoryRule(min_team_games=1, min_player_games=1))
    past.add_day(unknown[:-1])
    ctx = past.context(unknown[-1])
    assert not ctx.players_with_pool and not ctx.tiers


def test_app_runs_on_grid_store(source, monkeypatch):
    """The whole app on a built store: labels say GRID, and the demo opens Game 3 with its real draft order."""
    src = source(s1=series_events("s1", n_games=3, fmt="best-of-5", first="red"))
    grid.build(src, src / "store.duckdb", workers=1)
    data = replace(dataset.grid_dataset(src / "store.duckdb"), demo_teams=("Beta", "Alpha"), demo_match="s1")
    monkeypatch.setattr(web, "train_win_model", lambda *a, **k: train(generate(7).matches, generate(7).pools))
    monkeypatch.setattr(web, "state", web.AppState(data))
    c = TestClient(web.app)
    v = c.get("/api/series/demo").json()
    assert v["data_source"]["label"] == "GRID" and v["data_source"]["seed"] is None
    assert v["series"]["us"] == "Beta" and "Test Cup, Finals" in v["series"]["label"]
    assert v["current_step"]["side"] == "red" and v["games"][2]["first"] == "red"
    s = c.get("/api/scout", params={"team": "Alpha"}).json()
    assert s["dna"]["sources"] == ["GRID:s1 · 2026-01-01 · Test Cup, Finals · Alpha vs Beta"]
    card = c.get("/api/model/win").json()
    assert "generator" not in card and "earlier days" in card["note"]
    assert v["win"]["uses_draft"]  # the sample-trained stand-in does use the draft


HISTORY = HistoryRule(min_team_games=1, min_player_games=1)


def test_history_model_uses_strength_only_and_reports_the_draft_test():
    s = generate(7)
    m = train(s.matches, s.pools, history=HISTORY)
    assert m.keys == ("form", "rating", "score") and not m.uses_draft and m.version.startswith("win-v2-")
    dt = m.card["draft_test"]
    assert dt["used"] is False and dt["gain_low"] <= dt["gain"] <= dt["gain_high"]
    assert dt["brier_without"] == m.card["holdout"]["brier_full_draft"]
    assert m.card == train(s.matches, s.pools, history=HISTORY).card  # the resampling is seeded
    with_draft = train(s.matches, s.pools, history=replace(HISTORY, use_draft=True))
    assert with_draft.uses_draft and with_draft.card["holdout"]["brier_full_draft"] == dt["brier_with"]


def test_ratings_reward_beating_stronger_teams():
    base = generate(7).matches[0]
    a, b = base.team_names
    g = next(g for g in base.games if g.winner)
    past = _History(HISTORY)
    upset, expected = (dict.fromkeys((x.player for x in g.picks(g.winner)), r) for r in (-1.0, 1.0))
    gains = []
    for start in (upset, expected):
        past.ratings = dict(start)
        past.add_day([replace(base, games=(g,))])
        p = next(iter(start))
        gains.append(past.ratings[p] - start[p])
        assert abs(sum(past.ratings.values()) - sum(start.values())) < 1e-9  # what one side gains the other loses
    assert gains[0] > gains[1] > 0


def test_live_estimate_follows_series_score_not_picks():
    s = generate(7)
    model = train(s.matches, s.pools, history=HISTORY)
    m = next(x for x in s.matches if len(x.games) >= 3 and x.games[0].winner == x.games[1].winner)
    svc = SeriesService()
    svc.create_series("x", m.format, "hard_fearless", m.team_a, m.team_b, "test")
    for g in m.games[:2]:
        svc.start_game("x", g.blue, "test", first=g.first)
        play_draft(svc, "x", [a.champion for a in g.actions], "test", roles=[a.role for a in g.actions])
        svc.lock_game("x", g.number, "test", winner=g.winner)

    def live(n):
        x = svc.get("x")
        return live_estimate(model, x, x.game(n), None, s.pools, svc.champions, (), ())
    score = {f["key"]: (f["blue"], f["red"]) for f in live(2)["factors"]}["score"]
    assert score == ((1, 0) if m.games[1].blue == m.games[0].winner else (0, 1))  # only games before this one
    assert {f["key"]: (f["blue"], f["red"]) for f in live(1)["factors"]}["score"] == (0, 0)
    assert live(1)["candidates"] == {} and live(1)["uses_draft"] is False


def test_data_choice(monkeypatch, tmp_path):
    monkeypatch.setattr(grid, "STORE", tmp_path / "none.duckdb")
    assert dataset.load_dataset("auto").source == "generated"
    assert dataset.load_dataset("sample").source == "generated"
    with pytest.raises(ValueError, match="RIFT_DATA"):
        dataset.load_dataset("real")
    with pytest.raises(Exception):
        dataset.load_dataset("grid")
