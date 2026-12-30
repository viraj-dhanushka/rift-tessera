# Design Document

## Overview

The Fearless series core is a pure-Python domain library in the `rifttessera` package. State is held in immutable dataclasses. Every derived value (lock set, availability, remaining pool, forecast, branch comparison) is a pure function of recorded games, the rule set and pools. Mutation happens only through a small `SeriesService` that validates, applies a change, and appends to the audit log.

Key decisions:

- **Immutable models, pure functions.** Locks are recomputed from the recorded games each time, never stored. This satisfies Requirement 3.4 and makes reopen and branch logic simple.
- **Rule sets are YAML data files** with explicit `not set` handling. No defaults are applied.
- **Deterministic forecast.** A `random.Random(seed)` instance is created per run; no global state, no wall-clock time. The pick model is a weighted choice by tier weight, with weights part of the echoed model inputs.
- **No dependency on the earlier Ghost engine.** This spec is self-contained; `engine/` was removed from the repository on 22 Dec 2026.
- **Storage:** SQLite via a `SeriesRepository` interface. Serialisation is canonical JSON (sorted keys, no whitespace variance) with a `schema_version`.
- **Timestamps only in the audit log.** `LogEntry.at` is injected through a `Clock` callable so tests stay deterministic.
- **Language and test tools:** Python 3.11+, pytest, Hypothesis (fixed seed, at least 100 examples per property).

## Architecture

```mermaid
flowchart TD
  RS[Rule set YAML] --> LOCK[locks.py: compute_locks, availability]
  CL[Champion list] --> SVC
  SVC[SeriesService] --> LOCK
  SVC --> LOG[AuditLog append-only]
  SVC --> REPO[SeriesRepository SQLite]
  LOCK --> POOL[pools.py: remaining_pool]
  POOL --> FC[forecast: simulate]
  POOL --> BR[branches.py: evaluate, compare]
  GEN[sample.py generator] --> SVC
```

Package layout:

```
rifttessera/series/   models.py, rules.py, champions.py, locks.py, pools.py,
                      service.py, branches.py, auditlog.py, serialise.py,
                      repository.py, sample.py, rulesets/*.yaml
rifttessera/forecast/ model.py, simulate.py, risk.py
tests/                unit, property
```

## Components and Interfaces

### rules.py

```python
class RuleSetError(ValueError): ...
NOT_SET = "not set"
def load_ruleset(path: Path) -> RuleSet            # raises RuleSetError on unknown mode
def missing_fields(rs: RuleSet) -> list[str]       # fields equal to NOT_SET
```

### locks.py

```python
def compute_locks(games: Sequence[Game], rs: RuleSet, upto_game: int) -> LockSet
def champion_status(games, rs, game_no, champion, champions) -> Status
def check_pick(games, rs, game_no, team, champion) -> None | LockViolation  # names game and team
```

`LockSet` holds `locked_for_a`, `locked_for_b` as frozensets plus a `source` map champion -> (game number, team). Only locked, non-plan games contribute.

### pools.py

```python
def validate_entry(e: PoolEntry, champions: ChampionList) -> list[Problem]
def remaining_pool(entries, locks: LockSet, team) -> dict[Tier, list[PoolEntry]]
```

### service.py

```python
class SeriesService:
    def create_series(...) -> Series
    def place_action(series_id, action, actor) -> Series      # validates, logs
    def undo(series_id, actor) / redo(series_id, actor)
    def lock_game(series_id, game_no, actor)
    def reopen_game(series_id, game_no, reason, actor) -> ReopenResult  # reason required; reports conflicts
    def create_branch(series_id, base_game, name) -> Branch
    def delete_branch(series_id, name)
```

### branches.py

```python
def evaluate_branch(branch, pools, threshold: int | None) -> BranchEval
def compare_branches(a: BranchEval, b: BranchEval) -> dict[(player, game), int]
```

A branch is a deep copy of the series up to its base game plus its own planned games; it is stored separately and never referenced by the live series.

### forecast

```python
def run_forecast(pools, rs, fmt, model: PickModel, seed: int, n_sims: int,
                 threshold: int | None) -> ForecastResult
def risk_list(result) -> list[RiskItem]
```

Simulation per series: for each game, each team picks five champions, one per player, drawn from that player's remaining pool with weights `model.tier_weights[tier]`, excluding champions already picked in the game; locks are applied after each game under the rule set. Record per player and game the remaining count by tier. Players with an empty pool are reported "no pool entered" and are skipped. `ForecastResult` carries `seed`, `n_sims`, `model`, `label="estimate"`, per player per game median and quantiles, and `first_exhaustion_game` or `"not reached"`.

### auditlog.py

Append-only list with `append(entry)`, `entries()` returning a tuple, and `export_jsonl(path)`. No update or delete methods exist.

## Data Models

```python
Team = Literal["A", "B"]; Tier = Literal["comfort","playable","emergency"]
Phase = Literal["ban","pick"]; Mode = Literal["live","plan"]

@dataclass(frozen=True) class RuleSet: id, name, fearless_mode, pick_ban_order, bans_carry, source, effective_date
@dataclass(frozen=True) class DraftAction: order, phase, team, champion, player=None, role=None, mode="live"
@dataclass(frozen=True) class Game: number, blue_team, actions: tuple[DraftAction,...], locked: bool, winner=None
@dataclass(frozen=True) class Series: id, format, ruleset, team_a, team_b, players, games, schema_version=1
@dataclass(frozen=True) class PoolEntry: player, champion, tier, games=None, win_rate=None, note=None
@dataclass(frozen=True) class LogEntry: seq, series_id, action, detail, actor, reason=None, at
@dataclass(frozen=True) class Branch: name, base_game, series, notes=""
```

Fields that a rule file leaves out hold the string `"not set"`.

SQLite tables: `series(id, json)`, `branch(series_id, name, json)`, `log(seq, series_id, json)`. The `log` table has no UPDATE or DELETE statements in the repository.

## Error Handling

| Condition | Behaviour |
|---|---|
| Unknown rule mode | `RuleSetError` naming the value |
| Missing rule field | Value is `"not set"`; nothing defaulted |
| Unknown champion | `ValidationError` naming champion; action not stored |
| Duplicate champion in game | `ValidationError`; action not stored |
| Pick of locked champion | `LockViolation` with game and team |
| Reopen without reason | `ReasonRequired`; game stays locked |
| Reopen creating conflicts | Result lists conflicts; later picks left in place |
| Edit of locked game | `GameLocked` |
| Too many games | `FormatLimitReached` |
| Bad pool entry | `ValidationError`; unmatched champions returned in `unmatched` list |
| Bad simulation count | `ValueError` before any simulation |
| Unknown schema version | `SchemaVersionError` naming the version |

All errors are typed exceptions with messages that a UI can show directly.

## Testing Strategy

- **Property-based tests** with Hypothesis (`derandomize=True` or an explicit seed, `max_examples >= 100`). Each test carries a comment `# Feature: fearless-series-core, Property N: ...` and cites its requirements.
- **Unit and example tests:** shipped rule sets, series creation, pool storage, ban carry-over, estimate label, SQLite repository, sample generator, no access to `data/grid/`, unknown schema version, empty pool and invalid simulation count.
- **Generators:** `champion_lists`, `rule_sets`, `series_histories` (valid sequences of games), `pools`, `pick_models`.
- **Integration:** one end-to-end test builds a Bo5 from the sample generator, locks two games, checks remaining pools and runs a forecast.

## Correctness Properties

### Property 1: Rule set round trip and no defaults

*For any* valid rule set, dumping and loading it returns an equal rule set, and *for any* rule set with fields removed, every removed field loads as "not set" and no other field changes.

**Validates: Requirements 1.1, 1.2**

### Property 2: Action recording preserves order and validity

*For any* sequence of valid actions recorded into a game, the game's action list equals the sequence in order, and *for any* action naming an unknown champion or a champion already used in that game, the action is rejected and the game is unchanged.

**Validates: Requirements 2.2, 2.3, 2.4**

### Property 3: Locked games are read-only

*For any* locked game and any attempted edit, the edit is rejected and the series is unchanged.

**Validates: Requirements 2.5**

### Property 4: Undo and redo are inverses

*For any* unlocked game with at least one action, undo followed by redo returns the original game, and undo alone returns the game without its last action. The one exception: if the current locks would refuse that same pick or ban as a new action, the redo is refused too, and nothing changes.

**Validates: Requirements 2.6**

### Property 5: Lock set matches the Fearless mode

*For any* valid series history, under `hard_fearless` each champion picked in a locked game is in both teams' lock sets for all later games; under `soft_fearless` it is only in the picking team's lock set; under `standard` both sets are empty.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 6: Lock computation is pure and status is single-valued

*For any* series history and rule set, computing the lock set twice returns equal results, equal to the result for a structurally copied history, and each champion has exactly one status.

**Validates: Requirements 3.4, 3.7, 8.5**

### Property 7: Locked picks are refused with a reason

*For any* champion in a team's lock set for a game, attempting that pick is refused and the error names the game and team that locked it.

**Validates: Requirements 3.5**

### Property 8: Reopen requires a reason and recomputes locks

*For any* locked game, reopening with an empty or blank reason is rejected and the game stays locked; reopening with a reason unlocks it, recomputes later lock sets from the recorded games, and lists, without removing, any later picks that are now in conflict.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4**

### Property 9: Pool entry validation and win rate pairing

*For any* pool entry, an entry with win rate outside [0,1] or negative games is rejected; an entry with an unknown champion appears in the unmatched list; a returned win rate always comes with its games count.

**Validates: Requirements 5.2, 5.3, 5.5**

### Property 10: Remaining pool equals pool minus locks

*For any* pool, lock set and team, the remaining pool is exactly the pool entries whose champion is not in that team's lock set, grouped by tier, with no entry duplicated or dropped.

**Validates: Requirements 5.4**

### Property 11: Forecast is deterministic and self-describing

*For any* valid forecast input and seed, two runs return equal results, and the result contains the seed, the simulation count, the model inputs and the "estimate" label.

**Validates: Requirements 6.2, 6.3, 6.7**

### Property 12: Forecast exhaustion and risk list are consistent

*For any* forecast with a threshold, a player's reported first exhaustion game is the earliest game whose median comfort count is below the threshold (or "not reached"), the risk list is sorted by that game, and under `standard` mode no player is reported as exhausted by locks.

**Validates: Requirements 6.1, 6.4, 6.8, 6.9**

### Property 13: Branches are isolated from the live series

*For any* series and branch operations (create, edit, delete) on any branch, the live series and all other branches are unchanged, and planned actions never appear in the live lock set.

**Validates: Requirements 7.1, 7.2, 7.3, 7.7**

### Property 14: Branch comparison is antisymmetric and branch threshold report is consistent

*For any* two branch evaluations, comparing a branch with itself gives all zeros, `compare(a, b)` equals the negation of `compare(b, a)`, and the reported first game under threshold equals the earliest game where any player's comfort count is below it.

**Validates: Requirements 7.5, 7.6**

### Property 15: Audit log is append-only and exportable

*For any* sequence of board actions, each action adds one entry, earlier entries are never changed, and exporting then parsing the JSON Lines file returns the same entries in order.

**Validates: Requirements 8.1, 8.2, 8.4**

### Property 16: Serialisation round trip and canonical bytes

*For any* series, loading its serialised form returns an equal series, and serialising the same series twice produces identical bytes.

**Validates: Requirements 9.1, 9.3**

### Property 17: Sample generation is deterministic

*For any* seed, the sample generator run twice produces identical output, and every output file is labelled "generated".

**Validates: Requirements 10.2, 10.3**
