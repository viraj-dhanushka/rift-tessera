"""F9 predictability and F2 style changes, on small series made for each check."""
from __future__ import annotations

from dataclasses import replace

import pytest

from rifttessera.data.champions import load_champions
from rifttessera.data.sample import generate
from rifttessera.scouting.common import Filter, Rate, team_games
from rifttessera.scouting.predict import everyone_hits, predictability, role_hits
from rifttessera.scouting.styles import StyleList, load_styles, style_shift
from rifttessera.scouting.view import predict_view, style_view
from rifttessera.series.models import DraftAction, Game, MatchRecord, Phase, Side, Team

A, B = Team("A", ()), Team("B", ())


def series(day: int, *mids: str, sid: str | None = None, rules: str = "hard_fearless", bans: tuple[str, ...] = ()) -> MatchRecord:
    """A series in which A's mid picks these champions, one per game. Opponents' picks are fillers."""
    games = tuple(Game(n, "A", "B", (*(DraftAction(Phase.BAN, Side.RED, b) for b in bans),
                                     DraftAction(Phase.PICK, Side.BLUE, c, "mid", "x")), locked=True, winner="A")
                  for n, c in enumerate(mids, 1))
    return MatchRecord(sid or f"s{day}", "test", f"2026-01-{day:02d}", "1", "bo5", rules, A, B, games)


def mid(*matches, need=1):
    return role_hits(team_games(matches, "A"), need)[0]["mid"]


def test_a_guess_is_right_when_it_is_one_of_the_two_usual_champions():
    past = [series(1, "Ahri"), series(2, "Ahri"), series(3, "Azir"), series(4, "Azir"), series(5, "Corki")]
    # Corki was new on day 5, Azir new on day 3; days 2 and 4 repeat a known champion. Day 1 had nothing to go on.
    assert mid(*past) == Rate(2, 4, "picks")
    assert mid(*past, series(6, "Corki")) == Rate(2, 5, "picks")  # only third by count
    assert mid(*past, need=4) == Rate(0, 1, "picks")


def test_champions_that_are_gone_are_not_guessed():
    past = [series(1, "Ahri"), series(2, "Ahri"), series(3, "Azir"), series(4, "Azir"), series(5, "Corki")]
    base = mid(*past)
    assert mid(*past, series(6, "Corki", bans=("Azir",))).count == base.count + 1       # banned: Corki moves up
    later = mid(*past, series(6, "Ahri", "Corki"))                                       # Ahri used in Game 1
    assert later.count == base.count + 2
    standard = mid(*past, series(6, "Ahri", "Corki", rules="standard"))                  # nothing is used up
    assert standard.count == base.count + 1


def test_other_series_of_the_same_day_are_not_known_yet():
    assert mid(series(1, "Ahri", sid="a"), series(1, "Ahri", sid="b")).total == 0
    assert mid(series(1, "Ahri", sid="a"), series(1, "Ahri", sid="b"), series(2, "Ahri")) == Rate(1, 1, "picks")


def test_a_guess_never_depends_on_the_future():
    ms = sorted(generate(7).matches, key=lambda m: (m.date, m.id))
    cut = ms[len(ms) // 2].date
    early = [m for m in ms if m.date <= cut]
    a = role_hits(team_games(early, "Ember Tide"), 5)[0]
    b = role_hits(team_games(ms, "Ember Tide", Filter(until=cut)), 5)[0]
    assert a == b and any(r.total for r in a.values())
    every = role_hits(team_games(ms, "Ember Tide"), 5)[0]
    assert all(every[r].count >= a[r].count and every[r].total >= a[r].total for r in a)


def test_other_teams_leave_this_team_out_and_order_does_not_matter():
    ms = generate(7).matches
    p = predictability(ms, "Ember Tide")
    every = everyone_hits(ms)
    assert all(r.team.count + r.others.count == every[r.role].count for r in p.roles)
    assert p == predictability(tuple(reversed(ms)), "Ember Tide", everyone=every)
    assert p.overall.total == sum(r.team.total for r in p.roles)


def test_few_games_make_no_claim():
    p = predictability([series(1, "Ahri"), series(2, "Ahri")], "A")
    assert "Too few games" in p.summary and not any(r.clear for r in p.roles)
    assert next(r for r in p.roles if r.role == "mid").expect == (("Ahri", Rate(2, 2, "picks")),)


def test_the_guess_uses_the_last_twenty_picks_and_the_latest_breaks_a_tie():
    old = [series(d, "Ahri") for d in range(1, 13)] + [series(d, "Azir", "Corki", rules="standard") for d in range(13, 23)]
    assert mid(*old, series(25, "Ahri")).count == mid(*old).count  # Ahri fell out of the window
    p = predictability(old, "A", min_sample=1)
    assert next(r for r in p.roles if r.role == "mid").expect == (("Corki", Rate(10, 20, "picks")), ("Azir", Rate(10, 20, "picks")))
    tie = [series(1, "Ahri"), series(2, "Azir"), series(3, "Corki")]
    assert mid(*tie, series(4, "Azir")).count == 1 and mid(*tie, series(4, "Ahri")).count == 0


def test_opponent_picks_and_earlier_games_of_the_series_count():
    past = [series(1, "Ahri"), series(2, "Ahri"), series(3, "Azir"), series(4, "Azir"), series(5, "Corki")]
    m = series(6, "Corki")
    g = m.games[0]
    m = replace(m, games=(replace(g, actions=(DraftAction(Phase.PICK, Side.RED, "Azir", "mid", "y"), *g.actions)),))
    assert mid(*past, m).count == mid(*past).count + 1
    assert mid(series(1, "Ahri", "Ahri", rules="standard")) == Rate(1, 1, "picks")


def renamed(m: MatchRecord, name: str) -> MatchRecord:
    """The same series played by another team."""
    return replace(m, id=f"{name}-{m.id}", team_a=Team(name, ()), games=tuple(replace(g, blue=name, winner=name) for g in m.games))


MANY = ("Ahri", "Azir", "Corki", "Syndra", "Orianna", "Viktor", "Ryze")


def test_the_sentence_names_the_right_direction():
    same = [series(d, "Ahri") for d in range(1, 29)]
    mixed = [renamed(series(d, MANY[d % 7]), "C") for d in range(1, 29)]
    a, c = predictability(same + mixed, "A"), predictability(same + mixed, "C")
    assert a.summary == ("A's mid picks are easier to guess than other teams': 23/23 picks, against 0/23 picks. "
                         "Too few games to compare: top, jungle, bot, support.")
    assert c.summary.startswith("C's mid picks are harder to guess than other teams': 0/23 picks, against 23/23 picks.")
    alike = predictability(same + [renamed(m, "C") for m in same], "A")
    assert alike.summary.startswith("No role of A is clearly easier or harder")


def test_a_gap_that_chance_explains_when_five_roles_are_compared_is_not_named():
    # 10 of 10 against 6 of 10 happens by chance in 1 of 12 cases; 10 against 5 in 1 of 31: not rare enough for five roles.
    def score(ours: int, others: int):
        every = {r: Rate(ours + others, 20, "picks") for r in ("top", "jungle", "mid", "bot", "support")}
        ms = [series(d, "Ahri") for d in range(1, 16)]
        return next(r for r in predictability(ms, "A", everyone=every).roles if r.role == "mid")
    assert score(10, 5).compared and not score(10, 5).clear
    assert score(10, 2).clear


def test_five_picks_from_one_game_are_a_low_sample():
    p = predict_view(predictability([series(d, "Ahri") for d in range(1, 13)], "A"))
    assert p["overall"]["total"] == 7 and p["overall"]["low"]
    st = style_view(style_shift([series(d, "Ahri", "Azir", "Corki") for d in range(1, 11)], "A"), 5)  # 10 picks: two full games
    assert all(x["low"] for r in st["rows"] for x in [*r["games"], r["early"], r["late"]])


# ----- styles -----

def test_the_style_sentence_names_the_direction_and_the_other_teams():
    tags = StyleList(1, "test", {"late": "Late strength"}, {"late": "x"}, {"Ahri": (), "Azir": ("late",)})
    up = [series(d, "Ahri", "Ahri", "Azir") for d in range(1, 21)]
    down = [renamed(series(d, "Azir", "Azir", "Ahri"), "C") for d in range(1, 21)] * 2
    s = style_shift(up + down, "A", styles=tags, min_sample=1)
    assert s.summary == ("More late strength in Games 3-5: 20/20 picks, against 0/40 picks in Games 1-2 (teams overall do not).")
    assert (s.rows[0].all_early, s.rows[0].all_late) == (Rate(80, 120, "picks"), Rate(20, 60, "picks"))
    assert style_shift(up + down, "C", styles=tags, min_sample=1).summary.startswith("Less late strength")
    assert "move the same way" in style_shift(up, "A", styles=tags, min_sample=1).summary
    v = style_view(s, 1)["rows"][0]
    assert (v["early"]["text"], v["late"]["text"]) == ("0/40 picks", "20/20 picks")


def test_three_styles_share_the_chance_of_a_false_alarm():
    # 5 of 10 against 1 of 20: a 1.1% chance, rare enough for three styles. 4 of 10 against 1 of 20: 3.1%, only for one.
    def clear(hits: int, n_styles: int) -> bool:
        tags = StyleList(1, "t", {f"s{i}": "S" for i in range(n_styles)}, {f"s{i}": "x" for i in range(n_styles)},
                         {"Ahri": (), "Azir": ("s0",)})
        ms = [series(d, "Azir" if d == 1 else "Ahri", "Ahri", "Azir" if d <= hits else "Ahri") for d in range(1, 11)]
        return style_shift(ms, "A", styles=tags, min_sample=1).rows[0].clear
    assert clear(5, 3) and clear(4, 1) and not clear(4, 3)


def test_filters_apply_to_all_teams_too():
    ms, flt = generate(7).matches, Filter(patches=("sample-1",))
    kept = [m for m in ms if m.patch == "sample-1"]
    assert predictability(ms, "Ember Tide", flt) == predictability(kept, "Ember Tide")
    assert style_shift(ms, "Ember Tide", flt) == style_shift(kept, "Ember Tide")

def test_style_file_covers_the_champion_list_and_explains_itself():
    s = load_styles()
    assert set(s.champions) == load_champions().names
    assert s.version >= 1 and "judgement" in s.source and set(s.names) == {"engage", "scaling", "early"}


def test_styles_are_counted_by_game_in_fearless_series_only():
    tags = StyleList(1, "test", {"late": "Late"}, {"late": "x"}, {"Ahri": (), "Azir": ("late",)})
    ms = [series(d, "Ahri", "Ahri", "Azir") for d in range(1, 21)] + [series(25, "Azir", rules="standard")]
    row = style_shift(ms, "A", styles=tags, min_sample=1).rows[0]
    assert (row.early, row.late) == (Rate(0, 40, "picks"), Rate(20, 20, "picks")) and row.clear
    assert row.games == (Rate(0, 20, "picks"), Rate(0, 20, "picks"), Rate(20, 20, "picks"), Rate(0, 0, "picks"), Rate(0, 0, "picks"))
    new = style_shift([*ms, series(26, "Locke")], "A", styles=tags, min_sample=1)
    assert new.unlisted == ("Locke",) and new.rows[0].early == row.early


def test_no_style_change_is_claimed_without_enough_games_or_a_clear_gap():
    tags = StyleList(1, "test", {"late": "Late"}, {"late": "x"}, {"Ahri": (), "Azir": ("late",)})
    assert "Too few games" in style_shift([series(1, "Ahri", "Ahri", "Azir")], "A", styles=tags).summary
    same = [series(d, "Ahri", "Azir", "Ahri", "Azir") for d in range(1, 21)]
    assert "No clear change" in style_shift(same, "A", styles=tags, min_sample=1).summary


def test_a_style_must_be_defined(tmp_path):
    f = tmp_path / "x.yaml"
    f.write_text("version: 1\nsource: s\nstyles: {a: {name: A, what: w}}\nchampions: {Ahri: [b]}\n")
    with pytest.raises(ValueError, match="does not define"):
        load_styles(f)


def test_removed_role_is_ignored():
    m = series(1, "Ahri")
    g = m.games[0]
    m = replace(m, games=(replace(g, actions=tuple(replace(a, role=None) for a in g.actions)),))
    assert mid(m, series(2, "Ahri")).total == 0
