"""Series core tests: rule sets, locks, service and audit log (F3, F12)."""
import pytest
from hypothesis import given, settings, strategies as st

from rifttessera.data.champions import load_champions
from rifttessera.series.auditlog import AuditLog
from rifttessera.series.locks import Status, compute_locks
from rifttessera.series.models import ROLES, DraftAction, Game, Phase, Player, PoolEntry, Side, Team, Tier
from rifttessera.series.pools import remaining_pool, validate_entry
from rifttessera.series.rules import NOT_SET, RuleSetError, builtin_ruleset, parse_ruleset
from rifttessera.series.service import SeriesError, SeriesService

CHAMPS = load_champions()
NAMES = sorted(CHAMPS.names)
A = Team("Alpha", tuple(Player(f"A-{r}", r) for r in ROLES))
B = Team("Bravo", tuple(Player(f"B-{r}", r) for r in ROLES))


def clock():
    return "2026-12-22T00:00:00+00:00"


def new_service():
    return SeriesService(log=AuditLog(clock))


def draft(service, sid, champs):
    for c in champs:
        service.place(sid, c, "coach")


def full_game(offset):
    """20 distinct champions starting at `offset` in the sorted list."""
    return NAMES[offset:offset + 20]


# ----- rule sets -----

def test_builtin_rulesets_load():
    for name in ("hard_fearless", "soft_fearless", "standard"):
        rs = builtin_ruleset(name)
        assert rs.fearless_mode == name
        assert len(rs.steps) == 20
        assert sum(1 for p, _ in rs.steps if p is Phase.PICK) == 10
        assert rs.bans_carry_over is False
        assert rs.missing_fields() == ["effective_date"]


def test_missing_fields_stay_not_set():
    rs = parse_ruleset({"name": "x", "fearless_mode": "hard_fearless"})
    assert rs.phase_order == NOT_SET
    assert rs.bans_carry_over == NOT_SET
    assert set(rs.missing_fields()) == {"phase_order", "bans_carry_over", "source", "effective_date"}
    with pytest.raises(RuleSetError, match="phase_order is not set"):
        rs.steps


def test_unknown_mode_rejected_with_value():
    with pytest.raises(RuleSetError, match="'chaos'"):
        parse_ruleset({"name": "x", "fearless_mode": "chaos"})


def test_locks_refuse_unset_carry_over():
    rs = parse_ruleset({"name": "x", "fearless_mode": "hard_fearless"})
    with pytest.raises(RuleSetError, match="bans_carry_over"):
        compute_locks([], rs, ["Alpha", "Bravo"], 2)


# ----- lock properties -----

@st.composite
def locked_games(draw):
    """1 to 4 locked games with disjoint champions, random sides and random pick/ban sides."""
    n = draw(st.integers(1, 4))
    champs = draw(st.permutations(NAMES))
    games = []
    for i in range(n):
        blue = draw(st.sampled_from(["Alpha", "Bravo"]))
        red = "Bravo" if blue == "Alpha" else "Alpha"
        acts = []
        for c in champs[i * 6:(i + 1) * 6]:
            acts.append(DraftAction(draw(st.sampled_from(list(Phase))), draw(st.sampled_from(list(Side))), c))
        games.append(Game(i + 1, blue, red, tuple(acts), locked=True))
    return games


@settings(max_examples=150, derandomize=True)
@given(locked_games())
def test_hard_fearless_locks_union_of_picks_for_both(games):
    rs = builtin_ruleset("hard_fearless")
    nxt = len(games) + 1
    locks = compute_locks(games, rs, ["Alpha", "Bravo"], nxt)
    picks = {a.champion for g in games for a in g.picks()}
    assert locks.locked_for("Alpha") == picks == locks.locked_for("Bravo")


@settings(max_examples=150, derandomize=True)
@given(locked_games())
def test_soft_fearless_locks_only_the_picking_team(games):
    rs = builtin_ruleset("soft_fearless")
    locks = compute_locks(games, rs, ["Alpha", "Bravo"], len(games) + 1)
    for team in ("Alpha", "Bravo"):
        own = {a.champion for g in games for a in g.picks(team)}
        assert locks.locked_for(team) == own


@settings(max_examples=100, derandomize=True)
@given(locked_games())
def test_standard_has_no_locks_and_unlocked_games_never_count(games):
    assert compute_locks(games, builtin_ruleset("standard"), ["Alpha", "Bravo"], 9).locked_for("Alpha") == frozenset()
    unlocked = [Game(g.number, g.blue, g.red, g.actions, locked=False) for g in games]
    assert compute_locks(unlocked, builtin_ruleset("hard_fearless"), ["Alpha", "Bravo"], 9).locked_for("Alpha") == frozenset()


@settings(max_examples=100, derandomize=True)
@given(locked_games(), st.randoms(use_true_random=False))
def test_locks_do_not_depend_on_game_order(games, rnd):
    rs = builtin_ruleset("hard_fearless")
    shuffled = list(games)
    rnd.shuffle(shuffled)
    a = compute_locks(games, rs, ["Alpha", "Bravo"], 9)
    b = compute_locks(shuffled, rs, ["Alpha", "Bravo"], 9)
    assert a == b


def test_ban_carry_over_locks_bans():
    rs = parse_ruleset({"name": "x", "fearless_mode": "standard", "bans_carry_over": True,
                        "phase_order": [["ban", "blue"]]})
    g = Game(1, "Alpha", "Bravo", (DraftAction(Phase.BAN, Side.BLUE, "Azir"),), locked=True)
    locks = compute_locks([g], rs, ["Alpha", "Bravo"], 2)
    assert "Azir" in locks.locked_for("Alpha") and "Azir" in locks.locked_for("Bravo")


# ----- service -----

def test_series_flow_hard_fearless():
    svc = new_service()
    svc.create_series("s1", "bo5", "hard_fearless", A, B, "coach")
    svc.start_game("s1", "Alpha", "coach")
    assert svc.next_step("s1") == (Phase.BAN, Side.BLUE)
    draft(svc, "s1", full_game(0))
    assert svc.next_step("s1") is None
    assert svc.lock_game("s1", 1, "coach", winner="Alpha") == []

    svc.start_game("s1", "Bravo", "coach")
    g1 = svc.get("s1").game(1)
    picked = g1.picks()[0]
    # Game 2's first steps are bans; burn them, then try to pick a Game 1 champion.
    draft(svc, "s1", full_game(20)[:6])
    with pytest.raises(SeriesError, match="can't pick .*: .* picked it in Game 1"):
        svc.place("s1", picked.champion, "coach")
    grid = svc.grid("s1", 2, "Alpha")
    assert grid[picked.champion] is Status.LOCKED_BOTH
    assert grid[full_game(20)[0]] is Status.BANNED


def test_service_rejections():
    svc = new_service()
    svc.create_series("s", "bo3", "hard_fearless", A, B, "c")
    with pytest.raises(SeriesError, match="no game started"):
        svc.place("s", "Azir", "c")
    svc.start_game("s", "Alpha", "c")
    with pytest.raises(SeriesError, match="not in the champion list"):
        svc.place("s", "Notachamp", "c")
    svc.place("s", "azir", "c")  # case-insensitive match
    with pytest.raises(SeriesError, match="already picked or banned"):
        svc.place("s", "Azir", "c")
    with pytest.raises(SeriesError, match="not complete"):
        svc.lock_game("s", 1, "c")
    with pytest.raises(SeriesError, match="before starting"):
        svc.start_game("s", "Alpha", "c")


def test_format_limit_and_decided_series():
    svc = new_service()
    svc.create_series("s", "bo3", "standard", A, B, "c")
    for i in range(2):
        svc.start_game("s", "Alpha", "c")
        draft(svc, "s", full_game(i * 20))
        svc.lock_game("s", i + 1, "c", winner="Alpha")
    with pytest.raises(SeriesError, match="already decided"):
        svc.start_game("s", "Alpha", "c")


@settings(max_examples=50, derandomize=True)
@given(st.integers(1, 20), st.integers(0, 20))
def test_undo_redo_are_inverses(n, k):
    k = min(k, n)
    svc = new_service()
    svc.create_series("s", "bo1", "standard", A, B, "c")
    svc.start_game("s", "Alpha", "c")
    draft(svc, "s", full_game(0)[:n])
    before = svc.get("s").game(1)
    for _ in range(k):
        svc.undo("s", "c")
    assert len(svc.get("s").game(1).actions) == n - k
    for _ in range(k):
        svc.redo("s", "c")
    assert svc.get("s").game(1) == before


def test_locked_game_is_read_only_and_reopen_needs_reason():
    svc = new_service()
    svc.create_series("s", "bo3", "hard_fearless", A, B, "c")
    svc.start_game("s", "Alpha", "c")
    draft(svc, "s", full_game(0))
    svc.lock_game("s", 1, "c")
    with pytest.raises(SeriesError, match="locked"):
        svc.undo("s", "c")
    with pytest.raises(SeriesError, match="needs a reason"):
        svc.reopen_game("s", 1, "  ", "c")
    svc.reopen_game("s", 1, "wrong champion recorded", "c")
    entry = svc.log.entries("s")[-1]
    assert entry.action == "reopen_game" and entry.reason == "wrong champion recorded"


def test_relock_reports_conflicts_in_later_games():
    svc = new_service()
    svc.create_series("s", "bo3", "hard_fearless", A, B, "c")
    svc.start_game("s", "Alpha", "c")
    g1 = full_game(0)
    draft(svc, "s", g1)
    svc.lock_game("s", 1, "c")
    svc.start_game("s", "Alpha", "c")
    g2 = full_game(20)
    draft(svc, "s", g2)
    svc.lock_game("s", 2, "c")
    svc.start_game("s", "Alpha", "c")
    # Reopen Game 1 and change its last pick to a champion Game 2 later picked.
    svc.reopen_game("s", 1, "fix record", "c")
    svc.undo("s", "c", game_no=1)
    g2_pick = svc.get("s").game(2).picks()[0].champion
    svc.place("s", g2_pick, "c", game_no=1)
    svc.undo("s", "c", game_no=1)
    svc.redo("s", "c", game_no=1)  # allowed, like the pick itself: a later game never limits an earlier one
    conflicts = svc.lock_game("s", 1, "c")
    assert [(c.game, c.champion) for c in conflicts] == [(2, g2_pick)]


def _service_with_redo_invalidated_by_relock(phase, ruleset="hard_fearless", first=Side.BLUE):
    svc = new_service()
    svc.create_series("s", "bo3", ruleset, A, B, "c")
    svc.start_game("s", "Alpha", "c")
    draft(svc, "s", full_game(0))
    svc.lock_game("s", 1, "c")
    svc.start_game("s", "Alpha", "c", first=first)

    g2 = full_game(20)
    index = 0
    while svc.next_step("s", 2)[0] is not phase:
        svc.place("s", g2[index], "c", game_no=2)
        index += 1
    champion = g2[index]
    svc.place("s", champion, "c", game_no=2)
    svc.undo("s", "c", game_no=2)

    svc.reopen_game("s", 1, "fix record", "c")
    svc.undo("s", "c", game_no=1)
    svc.place("s", champion, "c", game_no=1)
    svc.lock_game("s", 1, "c")
    return svc, champion


def test_redo_refuses_pick_invalidated_by_relock():
    svc, champion = _service_with_redo_invalidated_by_relock(Phase.PICK)
    with pytest.raises(SeriesError) as normal_error:
        svc.place("s", champion, "c", game_no=2)
    assert f"can't pick {champion}" in str(normal_error.value)

    actions_before = svc.get("s").game(2).actions
    log_before = tuple(svc.log.entries("s"))
    assert svc.can_redo("s", 2)
    with pytest.raises(SeriesError) as redo_error:
        svc.redo("s", "c", game_no=2)

    assert str(redo_error.value) == str(normal_error.value)
    assert svc.get("s").game(2).actions == actions_before
    assert svc.can_redo("s", 2)
    assert tuple(svc.log.entries("s")) == log_before


def test_redo_refuses_ban_invalidated_by_relock():
    svc, champion = _service_with_redo_invalidated_by_relock(Phase.BAN)
    with pytest.raises(SeriesError) as normal_error:
        svc.place("s", champion, "c", game_no=2)
    assert f"{champion} is already unavailable to both teams; banning it has no effect" in str(
        normal_error.value
    )

    actions_before = svc.get("s").game(2).actions
    log_before = tuple(svc.log.entries("s"))
    assert svc.can_redo("s", 2)
    with pytest.raises(SeriesError) as redo_error:
        svc.redo("s", "c", game_no=2)

    assert str(redo_error.value) == str(normal_error.value)
    assert svc.get("s").game(2).actions == actions_before
    assert svc.can_redo("s", 2)
    assert tuple(svc.log.entries("s")) == log_before


@pytest.mark.parametrize("phase, first, refused", [
    (Phase.PICK, Side.RED, True), (Phase.PICK, Side.BLUE, False),
    (Phase.BAN, Side.RED, False), (Phase.BAN, Side.BLUE, False)])
def test_soft_fearless_redo_follows_the_team_that_acts(phase, first, refused):
    # Bravo (red) uses the champion in Game 1, so only Bravo can't pick it again. Either team may still ban it.
    svc, champion = _service_with_redo_invalidated_by_relock(phase, "soft_fearless", first)
    for act in (lambda: svc.redo("s", "c", game_no=2), lambda: svc.place("s", champion, "c", game_no=2)):
        if refused:
            with pytest.raises(SeriesError, match="Bravo can't pick .*: Bravo picked it in Game 1"):
                act()
        else:
            act()
            assert svc.get("s").game(2).actions[-1].champion == champion
            svc.undo("s", "c", game_no=2)


def test_soft_fearless_redo_refuses_ban_gone_for_both_teams():
    svc = new_service()
    svc.create_series("s", "bo3", "soft_fearless", A, B, "c")
    for n in (1, 2):
        svc.start_game("s", "Alpha", "c")
        draft(svc, "s", full_game(20 * n - 20))
        svc.lock_game("s", n, "c")
    champion = svc.get("s").game(2).picks("Alpha")[0].champion
    svc.start_game("s", "Alpha", "c")
    svc.place("s", champion, "c")  # only Alpha has used it, so the ban still matters
    svc.undo("s", "c")
    svc.reopen_game("s", 1, "fix record", "c")
    svc.undo("s", "c", game_no=1)
    svc.place("s", champion, "c", game_no=1)  # now Bravo has used it too
    svc.lock_game("s", 1, "c")
    for act in (lambda: svc.redo("s", "c"), lambda: svc.place("s", champion, "c")):
        with pytest.raises(SeriesError, match="already unavailable to both teams"):
            act()


def test_branch_never_changes_live_series():
    svc = new_service()
    svc.create_series("live", "bo5", "hard_fearless", A, B, "c")
    svc.start_game("live", "Alpha", "c")
    draft(svc, "live", full_game(0))
    svc.lock_game("live", 1, "c")
    before = svc.get("live")
    svc.branch("live", "plan-1", 1, "c")
    svc.start_game("plan-1", "Bravo", "c")
    draft(svc, "plan-1", full_game(20)[:8])
    assert svc.get("live") == before
    assert svc.get("plan-1").mode == "plan"
    svc.delete("plan-1", "c")
    assert svc.get("live") == before
    with pytest.raises(SeriesError, match="only plan-mode"):
        svc.delete("live", "c")


def test_audit_log_append_only_and_round_trip():
    svc = new_service()
    svc.create_series("s", "bo1", "standard", A, B, "c")
    svc.start_game("s", "Alpha", "c")
    draft(svc, "s", full_game(0)[:3])
    entries = svc.log.entries("s")
    assert [e.seq for e in entries] == list(range(1, len(entries) + 1))
    first = entries[0]
    svc.undo("s", "c")
    assert svc.log.entries("s")[0] == first
    assert AuditLog.parse_jsonl(svc.log.export_jsonl("s")) == list(svc.log.entries("s"))


# ----- pools -----

def test_pool_validation_and_remaining():
    bad = PoolEntry("A-mid", "Azirr", Tier.COMFORT)
    wr = PoolEntry("A-mid", "Azir", Tier.COMFORT, win_rate=0.6)
    assert [p.kind for p in validate_entry(bad, CHAMPS)] == ["unmatched_champion"]
    assert [p.kind for p in validate_entry(wr, CHAMPS)] == ["win_rate_without_games"]
    pool = [PoolEntry("A-mid", c, t) for c, t in
            [("Azir", Tier.COMFORT), ("Orianna", Tier.COMFORT), ("Ahri", Tier.PLAYABLE)]]
    rem = remaining_pool(pool, "A-mid", frozenset({"Azir"}))
    assert [e.champion for e in rem[Tier.COMFORT]] == ["Orianna"]
    assert [e.champion for e in rem[Tier.PLAYABLE]] == ["Ahri"]
