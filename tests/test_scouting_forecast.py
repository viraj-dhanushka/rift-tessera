"""Tests for generated sample data, scouting (F1, F2) and the forecast (F5)."""
import pytest
from hypothesis import given, settings, strategies as st

from rifttessera.data.sample import generate
from rifttessera.forecast.simulate import run_forecast, risk_list
from rifttessera.scouting.common import Filter, Rate, placed_actions
from rifttessera.scouting.shift import shift_map
from rifttessera.scouting.tendencies import draft_dna
from rifttessera.series.locks import compute_locks
from rifttessera.series.models import Phase, Tier
from rifttessera.series.rules import builtin_ruleset

SAMPLE = generate(7)
TEAM = "Ember Tide"
HARD = builtin_ruleset("hard_fearless")


# ----- sample data -----

def test_sample_is_deterministic_and_labelled():
    assert generate(7) == SAMPLE
    assert generate(8) != SAMPLE
    assert all(m.source == "generated" for m in SAMPLE.matches)
    assert all(e.source == "generated" for pool in SAMPLE.pools.values() for e in pool)


def test_sample_series_obey_hard_fearless_and_draft_order():
    for m in SAMPLE.matches:
        wins = {}
        for g in m.games:
            assert [(a.phase, a.side) for a in g.actions] == list(HARD.steps)
            assert len(g.champions) == 20
            locks = compute_locks(m.games, HARD, m.team_names, g.number)
            for a in g.picks():
                assert a.champion not in locks.locked_for(g.team_on(a.side))
            wins[g.winner] = wins.get(g.winner, 0) + 1
        need = {"bo3": 2, "bo5": 3}[m.format]
        assert max(wins.values()) == need and sum(wins.values()) == len(m.games)


# ----- shared -----

def test_rate_text_and_low_sample():
    r = Rate(7, 10)
    assert str(r) == "7/10 games" and r.value == 0.7
    assert r.low_sample(11) and not r.low_sample(10)
    assert Rate(0, 0).value is None


def test_rotations_follow_recorded_order():
    g = SAMPLE.matches[0].games[0]
    rot = [(p.action.phase, p.rotation) for p in placed_actions(g)]
    assert rot[:6] == [(Phase.BAN, 1)] * 6
    assert rot[6:12] == [(Phase.PICK, 1)] * 6
    assert rot[12:16] == [(Phase.BAN, 2)] * 4
    assert rot[16:] == [(Phase.PICK, 2)] * 4


# ----- F1 -----

def test_dna_counts_and_evidence():
    dna = draft_dna(SAMPLE.matches, TEAM)
    games = sum(len(m.games) for m in SAMPLE.matches if TEAM in m.team_names)
    assert dna.games == games
    series = sum(1 for m in SAMPLE.matches if TEAM in m.team_names)
    assert dna.series == series
    assert len(dna.sources) == series and all(s.startswith("generated:") for s in dna.sources)
    for s in dna.bans_by:
        assert s.overall.total == games
        assert s.blue.count + s.red.count == s.overall.count
        assert s.blue.total + s.red.total == games


def test_dna_finds_planted_ban_targets():
    for team, truth in SAMPLE.truth.items():
        dna = draft_dna(SAMPLE.matches, team)
        top_bans = {s.champion for s in dna.bans_by[:6]}
        assert len(top_bans & set(truth.ban_targets)) >= 3, team


def test_dna_top_list_excludes_low_sample():
    dna = draft_dna(SAMPLE.matches, TEAM, min_sample=28)
    assert all(t.rate.total >= 28 for t in dna.top)
    assert len(dna.top) <= 5


def test_dna_filter_by_patch():
    one = draft_dna(SAMPLE.matches, TEAM, Filter(patches=("sample-1",)))
    allp = draft_dna(SAMPLE.matches, TEAM)
    assert 0 < one.games < allp.games


# ----- F2 -----

def test_shift_map_columns_and_saved_rule():
    sm = shift_map(SAMPLE.matches, TEAM)
    assert [c.number for c in sm.columns] == [1, 2, 3, 4, 5]
    assert sm.columns[0].games == sm.series == sum(1 for m in SAMPLE.matches if TEAM in m.team_names)
    assert all(c.low_sample == (c.games < sm.min_sample) for c in sm.columns)
    for s in sm.saved_for_later:
        assert s.early.value <= sm.saved_rule.early_max
        assert s.late.value >= sm.saved_rule.late_min
    assert "Games 1-2" in str(sm.saved_rule)


def test_shift_map_finds_some_planted_reserves():
    found = 0
    for team, truth in SAMPLE.truth.items():
        saved = {s.champion for s in shift_map(SAMPLE.matches, team).saved_for_later}
        found += len(saved & set(truth.reserves))
    assert found >= 4  # of 12 planted reserves; the rest are hidden by locks and small samples


def test_fallbacks_only_count_games_where_primary_was_gone():
    sm = shift_map(SAMPLE.matches, TEAM)
    for f in sm.fallbacks:
        assert sum(k for _, k in f.replacements) == f.unavailable
        assert f.primary not in dict(f.replacements)


# ----- F5 -----

def teams():
    return SAMPLE.team("Ember Tide"), SAMPLE.team("Granite Owls")


def test_forecast_is_deterministic_and_echoes_inputs():
    a = run_forecast(teams(), SAMPLE.pools, HARD, "bo5", seed=3, n_sims=200)
    b = run_forecast(teams(), SAMPLE.pools, HARD, "bo5", seed=3, n_sims=200)
    assert a == b
    assert a.label == "estimate" and a.seed == 3 and a.n_sims == 200 and a.ruleset == "hard_fearless"


def test_forecast_pools_only_shrink_under_fearless():
    r = run_forecast(teams(), SAMPLE.pools, HARD, "bo5", seed=1, n_sims=200)
    for p in r.players:
        meds = [o.comfort_median for o in p.games]
        assert meds == sorted(meds, reverse=True)
        assert p.games[0].comfort_median == sum(
            1 for e in SAMPLE.pools[p.team] if e.player == p.player and e.tier is Tier.COMFORT)


@settings(max_examples=25, deadline=None)
@given(seed=st.integers(0, 2**31 - 1), threshold=st.integers(1, 5))
def test_forecast_holds_for_any_seed(seed, threshold):
    """Whatever the seed: the same answer twice, and no player's comfort picks ever come back."""
    a, b = (run_forecast(teams(), SAMPLE.pools, HARD, "bo5", seed=seed, n_sims=20, threshold=threshold) for _ in range(2))
    assert a == b
    for p in a.players:
        left = [o.comfort_median for o in p.games]
        assert left == sorted(left, reverse=True)


def test_standard_rules_never_shrink_pools():
    r = run_forecast(teams(), SAMPLE.pools, builtin_ruleset("standard"), "bo5", seed=1, n_sims=100)
    for p in r.players:
        assert len({o.comfort_median for o in p.games}) == 1
        assert p.first_short_game is None or p.first_short_game == 1


def test_forecast_reports_missing_pool_and_respects_played_games():
    a, b = teams()
    pools = {a.name: [e for e in SAMPLE.pools[a.name] if e.player != a.players[0].name], b.name: SAMPLE.pools[b.name]}
    m = next(m for m in SAMPLE.matches if set(m.team_names) == {a.name, b.name} and len(m.games) >= 2)
    r = run_forecast((a, b), pools, HARD, m.format, seed=2, n_sims=100, played=m.games[:2])
    assert f"{a.name}: {a.players[0].name}" in r.no_pool
    assert r.start_game == 3
    assert all(o.game >= 3 for p in r.players for o in p.games)


def test_risk_list_sorted_and_worded():
    r = run_forecast(teams(), SAMPLE.pools, HARD, "bo5", seed=1, n_sims=300, threshold=2)
    risks = risk_list(r, "Granite Owls")
    assert risks == sorted(risks, key=lambda x: (x.game, x.comfort_median, x.player))
    for x in risks:
        assert "median of 300 simulated series" in x.text


def test_unknown_format_rejected():
    with pytest.raises(KeyError):
        run_forecast(teams(), SAMPLE.pools, HARD, "bo7", seed=1, n_sims=10)
