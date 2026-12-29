"""The suggestion test (F6): it may only use what was known before each game, and must count correctly."""
from dataclasses import replace

import pytest

from rifttessera.data.dataset import sample_dataset
from rifttessera.recommend import backtest as b
from rifttessera.series.models import Phase

RUNS = 5


@pytest.fixture(scope="module")
def matches():
    return sample_dataset().matches


@pytest.fixture(scope="module")
def late(matches):
    """A series near the end of the data with at least three games."""
    return next(m for m in reversed(sorted(matches, key=lambda m: (m.date, m.id))) if len(m.games) >= 3)


def spy(monkeypatch):
    """Record what the advice was given and what it answered."""
    calls = []
    real = b.deny_recommendations

    def wrapped(*args, **kwargs):
        out = real(*args, **kwargs)
        calls.append((args, out))
        return out

    monkeypatch.setattr(b, "deny_recommendations", wrapped)
    return calls


def test_only_earlier_days_are_known(matches, late):
    known = b.known_before(matches, late.date)
    assert known.matches and all(m.date < late.date for m in known.matches)


def test_advice_does_not_change_when_the_future_does(matches, late, monkeypatch):
    """Rewrite this game, every later game and every match from that day on: the advice must be the same."""
    calls = spy(monkeypatch)

    def scramble(game):
        return replace(game, actions=tuple(replace(a, champion=c) for a, c in
                                           zip(game.actions, reversed([x.champion for x in game.actions]))),
                       winner=game.red if game.winner == game.blue else game.blue)

    changed = tuple(m if m.date < late.date else
                    replace(m, games=tuple(g if m.id == late.id and g.number < 2 else scramble(g) for g in m.games))
                    for m in matches)
    other = next(m for m in changed if m.id == late.id)
    us = late.team_a.name
    b.score_game(late, 2, us, b.known_before(matches, late.date), RUNS)
    b.score_game(other, 2, us, b.known_before(changed, late.date), RUNS)
    assert calls[0][1] == calls[1][1]
    assert [g.number for g in calls[0][0][0].games] == [1]


def test_counts_match_a_hand_count(matches, late, monkeypatch):
    calls = spy(monkeypatch)
    us, them = late.team_names
    r = b.score_game(late, 1, us, b.known_before(matches, late.date), RUNS)
    advice = calls[0][1]
    game = next(g for g in late.games if g.number == 1)
    ours = {a.champion for a in game.actions if a.phase is Phase.PICK and game.team_on(a.side) == us}
    banned = {a.champion for a in game.actions if a.phase is Phase.BAN and game.team_on(a.side) == us}
    theirs = {a.champion for a in game.actions if a.phase is Phase.PICK and game.team_on(a.side) == them}
    wanted = {a.champion for g in late.games for a in g.actions if a.phase is Phase.PICK and g.team_on(a.side) == them}
    bans = [x.champion for x in advice.bans]
    assert r.tallies["bans: mattered, Game 1"][b.OURS] == (sum(c in banned or c in theirs for c in bans), len(bans))
    left = [c for c in bans if c not in {a.champion for a in game.actions if a.phase is Phase.BAN}]
    assert r.tallies["bans: nobody banned it, they picked it, all games"][b.OURS] == (sum(c in theirs for c in left), len(left))
    picks = [x.champion for x in advice.picks if x.usable and x.champion not in ours]
    assert r.tallies["picks: mattered"][b.OURS] == (sum(c in wanted for c in picks), len(picks))


def test_picks_are_not_scored_when_no_later_game_was_played(matches, late):
    last = max(g.number for g in late.games)
    r = b.score_game(late, last, late.team_a.name, b.known_before(matches, late.date), RUNS)
    assert not [m for m in r.tallies if m.startswith("picks")]


def test_picks_are_not_scored_when_the_series_is_cut_short(matches, late):
    cut = replace(late, games=tuple(replace(g, winner=None) for g in late.games))
    r = b.score_game(cut, 1, late.team_a.name, b.known_before(matches, late.date), RUNS)
    assert r.tallies and not [m for m in r.tallies if m.startswith("picks")]


def test_gap_and_interval():
    def result(series, ours, simple):
        row = {b.OURS: (ours, 5), b.POPULAR: (simple, 5), b.MOST_PLAYED: (ours, 5), b.POOL: (0.5, 5)}
        return b.Result(series, 1, "A", {"bans: mattered": row})

    lines = {x.method: x for x in b.summarise([result("s1", 3, 1), result("s2", 3, 1)], resamples=200)}
    assert lines[b.OURS].rate == pytest.approx(0.6)
    x = lines[b.POPULAR]
    assert (x.gap, x.low, x.high) == (pytest.approx(0.4),) * 3
    assert lines[b.MOST_PLAYED].gap == 0


def test_same_answer_with_more_workers(matches):
    few = tuple(sorted(matches, key=lambda m: (m.date, m.id)))[:24]
    one, two = b.backtest(few, runs=2), b.backtest(few, runs=2, workers=2)
    assert one and one == two
    assert "Suggestion test on generated matches" in b.report(one, "generated", 2)
