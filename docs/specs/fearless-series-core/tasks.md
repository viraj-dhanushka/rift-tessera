# Implementation Plan: Fearless Series Core

## Overview

Build the pure-Python domain core in `rifttessera/series/` and `rifttessera/forecast/`, with pytest and Hypothesis tests under `tests/`. Order: models and rules, locks, pools, service and audit log, serialisation and storage, branches, forecast, sample data, integration.

## Tasks

- [ ] 1. Set up models, rule sets and champion list
  - [ ] 1.1 Create immutable dataclasses and typed errors
    - Add `models.py` (RuleSet, DraftAction, Game, Series, PoolEntry, LogEntry, Branch) and `errors.py`
    - _Requirements: 2.1, 5.1_
  - [ ] 1.2 Implement rule set loader with "not set" handling
    - Add `rules.py`, `rulesets/hard_fearless.yaml`, `soft_fearless.yaml`, `standard.yaml` with source and effective date fields
    - Reject unknown Fearless_Mode naming the value
    - _Requirements: 1.1, 1.2, 1.3, 1.4_
  - [ ]* 1.3 Write property test for rule set round trip and no defaults
    - **Property 1: Rule set round trip and no defaults**
    - **Validates: Requirements 1.1, 1.2**
  - [ ] 1.4 Implement versioned champion list loader
    - Add `champions.py` reading a versioned file with patch number
    - _Requirements: 2.3, 5.3_

- [ ] 2. Implement lock computation
  - [ ] 2.1 Implement `compute_locks`, `champion_status` and `check_pick`
    - Support hard, soft and standard modes and ban carry-over from the rule set
    - Exclude plan-mode and unlocked games
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 7.7_
  - [ ]* 2.2 Write property test for lock set by mode
    - **Property 5: Lock set matches the Fearless mode**
    - **Validates: Requirements 3.1, 3.2, 3.3**
  - [ ]* 2.3 Write property test for purity and single-valued status
    - **Property 6: Lock computation is pure and status is single-valued**
    - **Validates: Requirements 3.4, 3.7, 8.5**
  - [ ]* 2.4 Write property test for refused locked picks
    - **Property 7: Locked picks are refused with a reason**
    - **Validates: Requirements 3.5**
  - [ ]* 2.5 Write example test for ban carry-over
    - _Requirements: 3.6_

- [ ] 3. Implement player pools
  - [ ] 3.1 Implement `validate_entry` and `remaining_pool`
    - Return unmatched champions instead of dropping them; keep games count with win rate
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_
  - [ ]* 3.2 Write property test for entry validation
    - **Property 9: Pool entry validation and win rate pairing**
    - **Validates: Requirements 5.2, 5.3, 5.5**
  - [ ]* 3.3 Write property test for remaining pool
    - **Property 10: Remaining pool equals pool minus locks**
    - **Validates: Requirements 5.4**

- [ ] 4. Checkpoint
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 5. Implement series service and audit log
  - [ ] 5.1 Implement append-only `AuditLog` with JSON Lines export and injected clock
    - _Requirements: 8.1, 8.2, 8.4, 8.5_
  - [ ] 5.2 Implement `SeriesService` create, place action, undo, redo, lock
    - Reject unknown or duplicate champions, locked-game edits and extra games
    - Log every action
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 8.1_
  - [ ] 5.3 Implement `reopen_game` with required reason and conflict listing
    - Store the reason in the log entry
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 8.3_
  - [ ]* 5.4 Write property test for action recording
    - **Property 2: Action recording preserves order and validity**
    - **Validates: Requirements 2.2, 2.3, 2.4**
  - [ ]* 5.5 Write property test for locked games
    - **Property 3: Locked games are read-only**
    - **Validates: Requirements 2.5**
  - [ ]* 5.6 Write property test for undo and redo
    - **Property 4: Undo and redo are inverses**
    - **Validates: Requirements 2.6**
  - [ ]* 5.7 Write property test for reopen
    - **Property 8: Reopen requires a reason and recomputes locks**
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4**
  - [ ]* 5.8 Write property test for the audit log
    - **Property 15: Audit log is append-only and exportable**
    - **Validates: Requirements 8.1, 8.2, 8.4**
  - [ ]* 5.9 Write unit tests for series creation, format limit and reopen reason in the log
    - _Requirements: 2.1, 2.7, 8.3_

- [ ] 6. Implement serialisation and storage
  - [ ] 6.1 Implement canonical JSON serialisation with schema version
    - Reject unknown schema versions naming the version
    - _Requirements: 9.1, 9.2, 9.3_
  - [ ] 6.2 Implement SQLite `SeriesRepository`
    - Tables for series, branches and log; no update or delete on the log table
    - _Requirements: 9.4, 8.2_
  - [ ]* 6.3 Write property test for round trip and canonical bytes
    - **Property 16: Serialisation round trip and canonical bytes**
    - **Validates: Requirements 9.1, 9.3**
  - [ ]* 6.4 Write unit tests for unknown schema version and repository save/load
    - _Requirements: 9.2, 9.4_

- [ ] 7. Implement scenario branches
  - [ ] 7.1 Implement branch create, edit and delete with deep copy isolation
    - Planned actions use plan mode and stay out of the live lock set
    - _Requirements: 7.1, 7.2, 7.3, 7.7_
  - [ ] 7.2 Implement `evaluate_branch` and `compare_branches`
    - Report first game under a coach-set threshold or "not reached"
    - _Requirements: 7.4, 7.5, 7.6_
  - [ ]* 7.3 Write property test for branch isolation
    - **Property 13: Branches are isolated from the live series**
    - **Validates: Requirements 7.1, 7.2, 7.3, 7.7**
  - [ ]* 7.4 Write property test for comparison and threshold report
    - **Property 14: Branch comparison is antisymmetric and branch threshold report is consistent**
    - **Validates: Requirements 7.5, 7.6**
  - [ ]* 7.5 Write example test for branch evaluation output
    - _Requirements: 7.4_

- [ ] 8. Checkpoint
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 9. Implement pool exhaustion forecast
  - [ ] 9.1 Implement `PickModel` and seeded `run_forecast`
    - Use a local `random.Random(seed)`; validate simulation count; skip empty pools with "no pool entered"
    - Echo seed, simulation count, model inputs and "estimate" label
    - _Requirements: 6.1, 6.2, 6.3, 6.5, 6.6, 6.7_
  - [ ] 9.2 Implement exhaustion detection and `risk_list`
    - Median-based first exhaustion game, "not reached", and `standard` mode shortcut
    - _Requirements: 6.4, 6.8, 6.9_
  - [ ]* 9.3 Write property test for determinism and self-description
    - **Property 11: Forecast is deterministic and self-describing**
    - **Validates: Requirements 6.2, 6.3, 6.7**
  - [ ]* 9.4 Write property test for exhaustion and risk list
    - **Property 12: Forecast exhaustion and risk list are consistent**
    - **Validates: Requirements 6.1, 6.4, 6.8, 6.9**
  - [ ]* 9.5 Write unit tests for empty pool and invalid simulation count
    - _Requirements: 6.5, 6.6_

- [ ] 10. Implement sample data generator
  - [ ] 10.1 Add `sample.py` and `scripts/make_sample_series.py`
    - Generate series, pools and champion list from a seed; label output "generated"; never touch `data/grid/`
    - _Requirements: 10.1, 10.2, 10.3, 10.4_
  - [ ]* 10.2 Write property test for deterministic sample generation
    - **Property 17: Sample generation is deterministic**
    - **Validates: Requirements 10.2, 10.3**
  - [ ]* 10.3 Write unit test that the generator does not access `data/grid/`
    - _Requirements: 10.4_

- [ ] 11. Integration
  - [ ] 11.1 Write end-to-end test on a generated Bo5
    - Lock two games, check remaining pools, create a branch, run a forecast, export the audit log
    - _Requirements: 3.1, 5.4, 6.1, 7.4, 8.4_

- [ ] 12. Final checkpoint
  - Ensure all tests pass, ask the user if questions arise.

## Task Dependency Graph

```json
{
"waves": [
  { "id": 0, "tasks": ["1.1"] },
  { "id": 1, "tasks": ["1.2", "1.4", "5.1"] },
  { "id": 2, "tasks": ["1.3", "2.1", "6.1"] },
  { "id": 3, "tasks": ["2.2", "2.3", "2.4", "2.5", "3.1", "6.2", "6.3", "6.4"] },
  { "id": 4, "tasks": ["3.2", "3.3", "5.2"] },
  { "id": 5, "tasks": ["4", "5.3", "5.4", "5.5", "5.6", "5.8", "5.9"] },
  { "id": 6, "tasks": ["5.7", "7.1", "9.1"] },
  { "id": 7, "tasks": ["7.2", "9.2", "10.1"] },
  { "id": 8, "tasks": ["7.3", "7.4", "7.5", "9.3", "9.4", "9.5", "10.2", "10.3"] },
  { "id": 9, "tasks": ["8", "11.1"] },
  { "id": 10, "tasks": ["12"] }
]
}
