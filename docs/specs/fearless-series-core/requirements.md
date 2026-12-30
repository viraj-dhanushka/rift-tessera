# Requirements Document

## Introduction

This spec covers the P0 domain core of Rift Tessera for Category 2 (League of Legends Macro Scouting and Draft Management): a deterministic Python library that tracks a Fearless Draft series, computes champion locks, manages player pools, forecasts pool exhaustion, branches scenarios, and keeps an audit log. It corresponds to features F3 (lock logic), F5 (forecast), F7 (branches), F10 (pools) and F12 (log) in `docs/FEATURES.md`. It was written before the 22 Dec 2026 spec rewrite, so check it against `docs/FEATURES.md` before building. The library lives in `rifttessera/series/` and `rifttessera/forecast/`, has no UI and no network access, and works without GRID data. The web UI, workbook import, scouting, MCP tools and prep sheet are separate later specs.

Assumptions: rule sets are data files with a stated source and effective date; unknown rule values stay "not set"; champion names are validated against a versioned champion list; all computed outputs are deterministic for the same inputs.

## Glossary

- **Series_Engine**: The Python library in `rifttessera/series/` that records games and computes locks and availability.
- **Forecast_Engine**: The Python library in `rifttessera/forecast/` that runs seeded pool exhaustion simulations.
- **Rule_Set**: A data file declaring Fearless mode, pick and ban order, ban carry-over, source and effective date.
- **Fearless_Mode**: One of `hard_fearless`, `soft_fearless` or `standard`.
- **Series**: A Bo1, Bo3 or Bo5 match between two teams, each with five players.
- **Game**: One game in a Series, with ordered Draft_Actions and a locked flag.
- **Draft_Action**: A ban or pick of one champion by a team in a game, with order, phase, optional player and role.
- **Lock_Set**: The set of champions unavailable to each team for a given game, derived from the Rule_Set and earlier locked Games.
- **Champion_List**: A versioned file of valid champion names with its patch number.
- **Pool_Entry**: A player's champion with a proficiency tier, and optional games played and win rate.
- **Tier**: One of `comfort`, `playable` or `emergency`.
- **Remaining_Pool**: A player's Pool_Entries minus the champions in the Lock_Set of the player's team.
- **Comfort_Threshold**: A coach-set minimum count of comfort-tier champions in a Remaining_Pool.
- **Forecast**: A seeded simulation result showing per-player Remaining_Pool size by tier at the start of each game.
- **Branch**: A named copy of Series state used for what-if planning, never altering the live Series.
- **Audit_Log**: An append-only list of Log_Entries for a Series.
- **Log_Entry**: A record of one board action with actor, action, detail and reason where required.

## Requirements

### Requirement 1: Rule set loading

**User Story:** As a coach, I want rules stored as data with a stated source, so that I can adapt to each league and season without code changes.

#### Acceptance Criteria

1. WHEN a Rule_Set file is loaded, THE Series_Engine SHALL parse Fearless_Mode, pick and ban order, ban carry-over, source and effective date.
2. IF a Rule_Set field is missing, THEN THE Series_Engine SHALL report the field as "not set" and SHALL NOT apply a default value.
3. IF a Rule_Set file contains an unknown Fearless_Mode, THEN THE Series_Engine SHALL reject the file and name the invalid value.
4. THE Series_Engine SHALL ship Rule_Sets for `hard_fearless`, `soft_fearless` and `standard` as data files.

### Requirement 2: Series and game recording

**User Story:** As a coach, I want to record each game's bans and picks in order, so that the series state is always accurate.

#### Acceptance Criteria

1. WHEN a Series is created with format, Rule_Set, two teams of five players and a Game 1 side, THE Series_Engine SHALL store the Series with zero Games.
2. WHEN a Draft_Action is recorded, THE Series_Engine SHALL append it to the current Game in order.
3. IF a Draft_Action names a champion that is not in the Champion_List, THEN THE Series_Engine SHALL reject the action and name the champion.
4. IF a Draft_Action names a champion already picked or banned in the same Game, THEN THE Series_Engine SHALL reject the action.
5. WHEN a Game is locked, THE Series_Engine SHALL make the Game read-only.
6. WHEN the user undoes the last Draft_Action of an unlocked Game, THE Series_Engine SHALL remove it, and WHEN the user redoes it, THE Series_Engine SHALL restore it. IF the current Lock_Set would refuse it as a new Draft_Action, THEN THE Series_Engine SHALL refuse the redo with the same message and change nothing.
7. IF a Series already holds the number of Games its format allows, THEN THE Series_Engine SHALL reject creating another Game.

### Requirement 3: Fearless lock computation

**User Story:** As a coach, I want locks computed from the rules and recorded games, so that I always see which champions each team can still use.

#### Acceptance Criteria

1. WHILE the Rule_Set Fearless_Mode is `hard_fearless`, THE Series_Engine SHALL mark every champion picked in a locked Game as unavailable to both teams in all later Games.
2. WHILE the Rule_Set Fearless_Mode is `soft_fearless`, THE Series_Engine SHALL mark each champion picked in a locked Game as unavailable only to the team that picked it in all later Games.
3. WHILE the Rule_Set Fearless_Mode is `standard`, THE Series_Engine SHALL produce an empty series Lock_Set for every Game.
4. THE Series_Engine SHALL compute the Lock_Set as a pure function of the recorded Games and the Rule_Set.
5. IF a user tries to pick a champion in the Lock_Set, THEN THE Series_Engine SHALL refuse the pick and state the Game and team that locked it.
6. WHERE the Rule_Set declares that bans carry across Games, THE Series_Engine SHALL mark banned champions unavailable for later Games as the Rule_Set specifies.
7. THE Series_Engine SHALL expose, for each champion, one status: available, locked by team A, locked by team B, banned this game or picked this game.

### Requirement 4: Reopening locked games

**User Story:** As a coach, I want to correct a mistake in a locked game, with the correction on record, so that the series remains trustworthy.

#### Acceptance Criteria

1. WHEN a user reopens a locked Game, THE Series_Engine SHALL require a non-empty reason.
2. IF a user reopens a locked Game without a reason, THEN THE Series_Engine SHALL reject the request and leave the Game locked.
3. WHEN a locked Game is reopened, THE Series_Engine SHALL recompute the Lock_Set of every later Game from the recorded Games.
4. IF reopening a Game would leave a later Game containing a pick that is now locked, THEN THE Series_Engine SHALL list the conflicting picks and SHALL NOT remove them silently.

### Requirement 5: Player pools

**User Story:** As a player, I want to see how much of my pool survives each game, so that I can prepare fallback champions.

#### Acceptance Criteria

1. THE Series_Engine SHALL store Pool_Entries with player, champion, Tier, optional games played, optional win rate and optional note.
2. WHEN a win rate is returned, THE Series_Engine SHALL return the number of games behind it in the same record.
3. IF a Pool_Entry names a champion not in the Champion_List, THEN THE Series_Engine SHALL list it as unmatched and SHALL NOT drop it silently.
4. WHEN the Remaining_Pool is requested for a player and a Game, THE Series_Engine SHALL return the player's Pool_Entries minus the champions in the Lock_Set of the player's team for that Game, grouped by Tier.
5. IF a win rate is outside 0 to 1 or games played is negative, THEN THE Series_Engine SHALL reject the Pool_Entry.

### Requirement 6: Pool exhaustion forecast

**User Story:** As a coach, I want to know which game each player runs out of comfortable picks, so that I can plan earlier.

#### Acceptance Criteria

1. WHEN a Forecast is requested with pools, Rule_Set, format, a priority model, a seed and a simulation count, THE Forecast_Engine SHALL simulate that many series and return per-player Remaining_Pool size by Tier for the start of each Game after Game 1.
2. THE Forecast_Engine SHALL return identical results for identical inputs and seed.
3. THE Forecast_Engine SHALL return the seed, the simulation count and the model inputs in every Forecast result.
4. WHEN a Comfort_Threshold is supplied, THE Forecast_Engine SHALL report, for each player, the first Game where the median comfort-tier count falls below the threshold, or "not reached" if it does not.
5. IF a player has an empty pool, THEN THE Forecast_Engine SHALL report "no pool entered" for that player and SHALL NOT forecast for that player.
6. IF the simulation count is not a positive integer, THEN THE Forecast_Engine SHALL reject the request.
7. THE Forecast_Engine SHALL label every result as an estimate.
8. WHEN a Forecast is returned, THE Forecast_Engine SHALL provide a risk list ranking players by earliest exhaustion Game, each with a plain-language reason.
9. WHILE the Fearless_Mode is `standard`, THE Forecast_Engine SHALL report no exhaustion from locks.

### Requirement 7: Scenario branches

**User Story:** As a coach, I want to test "what if we pick X in Game 1", so that I can compare plans without touching the live record.

#### Acceptance Criteria

1. WHEN a Branch is created from a Series and a base Game, THE Series_Engine SHALL copy the Series state up to that Game with no shared mutable state with the live Series.
2. WHILE a Branch is edited, THE Series_Engine SHALL leave the live Series and all other Branches unchanged.
3. WHEN a Branch is deleted, THE Series_Engine SHALL leave the live Series and all other Branches unchanged.
4. WHEN a Branch is evaluated, THE Series_Engine SHALL return, for each player, the Remaining_Pool by Tier at each later Game.
5. WHEN two Branches are compared, THE Series_Engine SHALL return per player and Game the difference in comfort-tier counts.
6. WHEN a Comfort_Threshold is supplied, THE Series_Engine SHALL report for a Branch the first Game where any player's comfort count falls under it, or "not reached".
7. WHERE plan mode is used for a Game, THE Series_Engine SHALL keep the planned Draft_Actions out of the live Lock_Set.

### Requirement 8: Audit log

**User Story:** As a staff member, I want every board action recorded, so that I can see who changed what and when.

#### Acceptance Criteria

1. WHEN a Draft_Action is placed, a Game is locked, a Game is reopened, a Rule_Set is changed or a Decision is recorded, THE Series_Engine SHALL append a Log_Entry.
2. THE Series_Engine SHALL NOT modify or delete an existing Log_Entry.
3. WHEN a Game is reopened, THE Series_Engine SHALL store the user's reason in the Log_Entry.
4. WHEN the Audit_Log is exported, THE Series_Engine SHALL write all Log_Entries in order to a JSON Lines file.
5. THE Series_Engine SHALL keep timestamps only in Log_Entries and SHALL NOT include them in computed Lock_Sets, Remaining_Pools or Forecasts.

### Requirement 9: Persistence and serialisation

**User Story:** As a developer, I want series saved and loaded without loss, so that the board survives restarts.

#### Acceptance Criteria

1. WHEN a Series is serialised and then loaded, THE Series_Engine SHALL return a Series equal to the original.
2. IF a stored Series file has an unknown schema version, THEN THE Series_Engine SHALL reject it and name the version.
3. THE Series_Engine SHALL serialise the same Series to identical bytes on every run.
4. THE Series_Engine SHALL store Series data in SQLite through a repository interface that the UI and MCP layers call.

### Requirement 10: Sample data

**User Story:** As a developer, I want generated sample data, so that the demo and tests run without GRID data.

#### Acceptance Criteria

1. THE Series_Engine SHALL provide a script that generates a sample Series, pools and Champion_List.
2. THE Series_Engine SHALL label generated sample data as "generated" in every output file.
3. THE Series_Engine SHALL produce identical sample data from the same seed.
4. THE Series_Engine SHALL NOT read from or write to `data/grid/` in this spec.
