# Rift Tessera: feature specification

Status: planning. Nothing in this file is built yet unless marked "from engine".
Category: Cloud9 x JetBrains "Sky's The Limit" 2026, Category 2 (League of Legends macro scouting and draft management).
Deadline: 12 Jan 2027, 11:00 PT.

Judging (from the JetBrains announcement): use of JetBrains tools, design, problem solved, originality, clarity of the working demo. Every feature below is rated against those five.

## 1. Users and problems

| User | Problem today | What Rift Tessera gives them |
|---|---|---|
| Head coach / analyst | Prep lives in several spreadsheet tabs; Fearless locks are tracked by hand or in someone's head | One board that tracks every lock across a series and shows what is left |
| Player | Does not know how much of their pool survives to Game 4 or 5 | A per-player remaining pool and a warning when it runs thin |
| Scouting analyst | Macro stats (objective timing, side splits) are copied from sources by hand | A scouting report with sample sizes and source traces |
| Staff who built the old sheet | Fears that a new tool will not agree with the sheet they trust | An import that rebuilds the sheet's formulas and proves the new tool gives the same answers |

Core promise: **replace the spreadsheet without losing what it knew, and show the proof.**

## 2. Principles

1. Every number on screen traces to a source: a GRID aggregate, a workbook cell, or a coach decision.
2. Show sample sizes. A rate from 3 games is labelled as such, not hidden.
3. Deterministic output. Same inputs give the same board, forecast and report.
4. Rules are configurable per league and patch, never hard-coded in the UI.
5. Product code calls `ghost.*` for spreadsheet work. It does not reimplement it.
6. No invented data. A check that was not run reads "not checked".
7. GRID data stays out of git, and the app works without it (synthetic sample data, clearly labelled).

## 3. Priorities

- **P0** (must ship, demo depends on it): F1 to F6, F10, F14.
- **P1** (ship if P0 is stable): F7 to F9, F11, F12.
- **P2** (stretch): F13, F15, F16.

## 4. Features

Each feature lists purpose, behaviour, acceptance criteria (EARS style), engine reuse, data, JetBrains tooling, and the judging criteria it serves.

---

### F1. Fearless Series Board (P0)

**Purpose.** Track a Bo1/Bo3/Bo5 series under Fearless rules and show, at any moment, which champions are available to each team.

**Behaviour.**
- Create a series: format (Bo1, Bo3, Bo5), rule set, two teams, five players per team, side for Game 1.
- Per game, record bans and picks in order, with the picking player and role.
- After each game is locked, the board updates the lock set and the availability grid.
- A champion grid shows each champion as available, locked by us, locked by opponent, banned this game, or picked this game.
- Undo and redo for the current game. Locked games are read-only unless the user reopens them (the reopening is logged).

**Rule sets** (a data file, not code):
- `hard_fearless`: a champion picked by either team in an earlier game is unavailable to both teams for the rest of the series.
- `soft_fearless`: a champion picked earlier is unavailable only to the team that picked it.
- `standard`: no series locks.
- Each rule set declares pick/ban order, number of bans, and whether bans carry across games. Exact league rules vary by season; the rule file must name its source and effective date, and unknown values stay "not set" instead of guessed.

**Acceptance criteria.**
- When a game is locked under `hard_fearless`, the system shall mark every champion picked in that game as unavailable to both teams in all later games.
- When a game is locked under `soft_fearless`, the system shall mark each picked champion unavailable only to the team that picked it.
- If a user tries to pick an unavailable champion, the system shall refuse and state which game and team locked it.
- When a rule set is missing a field, the system shall show the field as "not set" and shall not apply a default silently.
- The lock set shall be a pure function of the recorded games and the rule set (property-tested).

**Engine reuse.** `ghost.rules.ears` for the written rule text with stable IDs; `ghost.decisions` when the staff overrides a rule interpretation.

**Data.** `series`, `game`, `draft_action` (see section 6).

**JetBrains.** PyCharm Professional with the pytest runner and debugger; Hypothesis property tests; WebStorm for the board UI.

**Judging.** Problem solved, design.

---

### F2. Single-game Draft Organizer (P0)

**Purpose.** A modular organizer for one game: ban and pick phases in correct order, with the Fearless lock set already applied.

**Behaviour.**
- Standard phase order (ban phase 1, pick phase 1, ban phase 2, pick phase 2) taken from the rule set.
- Each slot shows team, side, role, and whether it is filled.
- Coaches can draft in two modes: **live** (record what actually happens) and **plan** (build a hypothetical draft, kept separate from the record).
- Notes can be attached to any slot.

**Acceptance criteria.**
- The system shall present slots in the order defined by the rule set.
- While in plan mode, the system shall not change the series lock set.
- When a champion is placed, the system shall remove it from the available list for the remaining slots of that game.

**Judging.** Design, clarity of demo.

---

### F3. Player Pool Manager (P0)

**Purpose.** Hold each player's champion pool and show what remains as the series progresses.

**Behaviour.**
- A pool entry: player, champion, proficiency tier (for example comfort, playable, emergency), optional games played and win rate with sample size, free-text note.
- Pools are editable by hand, imported from the prep workbook (F5), or filled from GRID aggregates (F8).
- The board shows each player's remaining pool by tier after every locked game.

**Acceptance criteria.**
- The system shall compute a player's remaining pool as their pool minus the series lock set for that team.
- When a win rate is shown, the system shall also show the number of games behind it.
- If an imported pool has a champion name that does not match the champion list, the system shall list it as unmatched and shall not drop it silently.

**Engine reuse.** `ghost.ingest` for reading the workbook; `ghost.autopsy.findings` for unmatched names.

---

### F4. Pool Exhaustion Forecast (P0)

**Purpose.** Answer "which game does this player run out of comfortable picks?" before the series starts.

**Behaviour.**
- Input: the pools, the rule set, the series format, and a pick-rate model for each team (from workbook priorities or GRID data).
- Method: simulate N series from a fixed seed. In each game, each team picks from its remaining pool weighted by priority and the opponent's likely bans. Record, per player and per game, the size of the remaining pool at each tier.
- Output: per player, the distribution of remaining comfort-tier champions at the start of Games 2 to 5, and the first game where the median falls below a threshold the coach sets.
- A "risk list" ranks players by exhaustion risk with a plain-language reason.

**Acceptance criteria.**
- The simulation shall be deterministic for a given seed and inputs.
- The system shall display the seed, the number of simulations, and the model inputs next to every forecast.
- If a pool is empty before the series starts, the system shall report "no pool entered" and shall not forecast.
- The forecast shall never present a probability without the number of simulations behind it.
- A forecast shall be labelled an estimate. It shall not claim to predict the opponent's actual picks.

**Why it is original.** Most Fearless tools show what is locked. This one shows what will be locked out of reach later.

**JetBrains.** DataSpell notebooks for tuning the model; results exported to the app.

**Judging.** Originality, problem solved.

---

### F5. Prep Workbook Import and Autopsy (P0)

**Purpose.** Let a coach bring the spreadsheet they already use.

**Behaviour.**
- Upload an `.xlsx`. The tool reads sheets, detects likely champion pool tables, priority or score columns, and series tracking tabs, and shows its guess for the coach to confirm or fix.
- The autopsy lists findings: hard-coded numbers inside formulas, inconsistent thresholds across tabs, unmatched champion names, blank cells inside tables, volatile or external formulas.
- Findings use the engine's finding IDs and are saved per project.
- The uploaded file is copied and never modified.

**Acceptance criteria.**
- The system shall reject files over the size and cell limits and say which limit was hit.
- The system shall list unsupported constructs as "not converted" with cell and reason.
- The system shall flag volatile functions (for example NOW, RAND, INDIRECT) as "not verifiable as-is" and exclude them from comparison.
- The system shall never run macros from an uploaded file.

**Engine reuse (from engine).** `ghost.ingest`, `ghost.autopsy`, limits and defusedxml pre-scan.

**Judging.** Problem solved ("eliminate spreadsheet chaos"), originality.

---

### F6. Formula-to-Engine Conversion with Proof (P0)

**Purpose.** Keep the staff's scoring logic (for example "priority score", "ban value", "comfort index") and show it still gives the same numbers.

**Behaviour.**
- The converter turns supported formulas into a pure Python scoring function with a mapping from sheet cells to named inputs and outputs.
- The verifier generates inputs, runs the original workbook through headless LibreOffice, runs the new function, and compares results.
- The proof report states the mode (faithful or intended), the seed, the number of cases, the counterexamples, and "not cross-checked against Excel" when the file holds no Excel-saved values.

**Acceptance criteria.**
- The migration shall count as verified only when the verifier passes against the referee in the selected mode.
- Where a Decision explains a difference, the system shall list it as "explained by D-xxx" and not as a failure.
- The report shall contain only values produced by the engine.

**Engine reuse (from engine).** `ghost.converter`, `ghost.referee`, `ghost.verifier`, `ghost.report`.

**Judging.** Originality (nobody else proves equivalence), clarity of demo.

---

### F7. Coach Decisions Log (P1)

**Purpose.** When the old sheet contradicts itself, a human chooses the right behaviour and the choice is recorded.

**Behaviour.**
- Each finding with two plausible readings becomes a question: "Tab A bans at pick rate >= 40%, tab B at > 40%. Which is intended?"
- The coach answers. The answer is stored with an ID, a date, and who decided.
- Switching to intended mode applies decisions. The report shows which differences are expected.

**Acceptance criteria.**
- The system shall not change behaviour relative to the original sheet unless a decision says so.
- Each decision shall name the finding it answers.
- The system shall keep decisions in a plain file that can be committed.

**Engine reuse (from engine).** `ghost.decisions`, intended mode.

---

### F8. Macro Scouting Report (P1, uses GRID data if available)

**Purpose.** Summarise how an opponent plays the macro game, from pro match data.

**Candidate metrics** (compute only what the data actually supports; confirm fields when the dataset is opened):
- First objective rates and timings (dragon, herald, tower) by side.
- Early game state at fixed minutes: gold and kill differences, where available.
- Draft tendencies: first-pick and first-ban priority, role flex, side preference.
- Comparison to league average, with sample size.

**Acceptance criteria.**
- Every metric shall show its sample size.
- If a sample is below a coach-set minimum, the system shall mark the metric "low sample" and shall not rank on it.
- If a metric cannot be computed from the available fields, the system shall list it as "not available" and shall not estimate it.
- When no GRID data is loaded, the system shall use clearly labelled synthetic sample data in demos.

**Data handling.** GRID data is stored under `data/grid/`, which is gitignored. Before publishing, read the data license and keep only what it allows. Store compact aggregates, not raw files, where the license requires.

**JetBrains.** DataSpell for exploration; DataGrip for browsing the DuckDB store; Qodana to check the pipeline code.

**Judging.** Problem solved, depth.

---

### F9. Opponent Draft Tendencies (P1)

**Purpose.** Show how an opponent drafts so the staff can plan bans and priorities.

**Behaviour.**
- Pick and ban frequency by phase and by game number in a series (Game 1 versus later games).
- Which champions an opponent keeps when locks start to bite, and which they fall back to.
- Highlight champions the opponent is likely to be missing in Game 4 or 5 based on their own pool (links to F4).

**Acceptance criteria.**
- The system shall report frequencies together with the number of series they come from.
- Where a team has fewer than the minimum series, the system shall say so instead of showing a trend line.

---

### F10. Scenario Planner (P0)

**Purpose.** Let a coach try "what if we pick X in Game 1" and see the effect on later games.

**Behaviour.**
- Branch a series from any locked game or from the start.
- Choose planned picks for a game. The board recomputes locks, remaining pools and the forecast for the branch.
- Compare two branches side by side: remaining comfort picks per player at each later game.
- Branches are saved with names and notes. Branches never alter the live record.

**Acceptance criteria.**
- When a branch is created, the system shall copy the series state and shall not share mutable state with the live series.
- The system shall show, per branch, the first game where any player's comfort pool falls under the threshold.
- Deleting a branch shall not affect other branches or the live record.

**Judging.** Originality, problem solved.

---

### F11. MCP Tools for Junie and Air (P1)

**Purpose.** Let a coding agent or assistant inside a JetBrains IDE ask the board questions.

**Tools** (names are proposals):
- `series_state(series_id)`: games, locks, availability.
- `remaining_pool(series_id, player)`: pool after locks.
- `forecast(series_id, seed)`: exhaustion forecast with seed and simulation count.
- `scouting_fact(team, metric)`: value, sample size, source.
- `list_findings(project_id)` and `list_decisions(project_id)`.

**Acceptance criteria.**
- Tools shall return structured data including source and sample size.
- Tools shall be read-only in the first release.
- The server shall run over stdio and be configurable from the IDE's MCP settings.

**Engine reuse.** Pattern from `engine/mcp_server`.

**JetBrains.** Junie and AI Assistant in the IDE consuming the MCP server. This is a good demo moment.

**Judging.** JetBrains tool use, originality.

---

### F12. Printable Prep Sheet (P1)

**Purpose.** A one-page brief for each series that can be shared with players.

**Contents.** Series format and rules, lock status, each player's remaining pool, the forecast risk list, key scouting facts with sample sizes, open findings and decisions, the proof status of the imported logic.

**Acceptance criteria.**
- Every figure shall carry its source.
- The sheet shall print on A4 or Letter without cutting content.
- The sheet shall state the date, rule set and seed it was built from.

**Engine reuse.** `ghost.report.html` styling and its "everything comes from engine output" rule.

---

### F13. Draft Logic Mutation Check (P2)

**Purpose.** Show that the tests would catch a wrong rule.

**Behaviour.** Apply small deliberate changes to the lock logic (for example flip hard to soft, or drop one lock) and confirm the tests fail. Report the share of changes the tests caught.

**Acceptance criteria.** The report shall list every change tried and whether it was caught. A change that was not caught shall be listed as a gap.

**Engine reuse.** `ghost.mutation`.

---

### F14. Series History and Audit Trail (P0)

**Purpose.** Know who changed what, when.

**Behaviour.** Every board action (pick placed, game locked, game reopened, rule set changed, decision recorded) is appended to a log. The log can be exported as a file.

**Acceptance criteria.**
- The system shall append, never overwrite, log entries.
- If a locked game is reopened, the system shall record the reason the user gives.

---

### F15. Coach Notes and Tags (P2)

Free-text notes on slots, players, champions and branches, with tags like "lane swap", "invade", "scaling". Search across notes. Notes are included in the prep sheet only when marked "share".

### F16. Sample Data Mode (P2, but needed early for development)

A generated sample series and sample prep workbook, labelled "generated", so the app and demo run without GRID data. Produced by committed scripts, never edited by hand.

---

## 5. Cross-cutting requirements

| ID | Requirement |
|---|---|
| N1 | The app shall run with no login and no external API keys. |
| N2 | Identical inputs shall give identical outputs (boards, forecasts, reports). No timestamps inside computed results. |
| N3 | A first draft board shall load in under 2 seconds on a laptop with sample data. |
| N4 | The forecast with 2,000 simulations shall finish in under 5 seconds for a Bo5. (Target; measure and record the real figure.) |
| N5 | The UI shall be usable by keyboard and shall meet WCAG AA colour contrast. |
| N6 | No secrets, tokens or data covered by a license restriction shall be committed. |
| N7 | Uploaded workbooks shall be copied, size-limited, and never executed. |
| N8 | The repository shall be public with an open-source license (MIT). |

## 6. Data model (first draft)

```
Series        id, format, ruleset_id, team_a, team_b, side_g1, created_at
Game          id, series_id, number, blue_team, red_team, locked, winner?
DraftAction   id, game_id, order, phase (ban|pick), team, player?, role?, champion, mode (live|plan)
Player        id, team, name, role
PoolEntry     id, player_id, champion, tier, games?, win_rate?, note
RuleSet       id, name, fearless_mode, pick_ban_order, source, effective_date
Branch        id, series_id, name, base_game, notes
Finding       id, source_cell, kind, text           (from engine)
Decision      id, finding_id, choice, decided_by, date  (from engine)
LogEntry      id, series_id, action, detail, actor, at
```

Storage: SQLite or DuckDB for the first version. Champion list loaded from a versioned file (patch number stored).

## 7. Module map

```
rifttessera/series/      F1, F2, F10, F14: pure functions over recorded games and rule sets
rifttessera/forecast/    F4: seeded simulation
rifttessera/scouting/    F8, F9: aggregates from GRID or sample data
rifttessera/importer/    F3, F5, F6, F7: adapters around ghost.*
rifttessera/prepsheet/   F12
app/                     web UI (FastAPI, Jinja2, HTMX or a small TypeScript board)
mcp_tools/               F11
engine/                  ghost.* (proof layer, not user-facing)
```

## 8. JetBrains tools: concrete use

| Tool | Where it is used | Evidence to show in the submission |
|---|---|---|
| PyCharm Professional | Core code, pytest runner, debugger, Hypothesis tests | Screenshots of test runs; run configurations committed (`.run/`) |
| DataSpell | GRID exploration, forecast tuning notebooks | Notebooks under `notebooks/` |
| DataGrip | Inspecting the DuckDB or SQLite store | Saved queries under `docs/queries/` |
| WebStorm | Board UI | Front-end source and screenshots |
| Junie and JetBrains Air (ACP) | Parallel agents: one on series logic, one on forecast, one on report. Junie Lite for small edits and tests | Workflow story (bonus award) with prompts, reviews, and corrections |
| MCP in Junie / AI Assistant | F11: querying the board from the IDE | Demo clip |
| Qodana | CI quality gate | `qodana.yaml`, a linked report |
| Kotlin and Compose Multiplatform (optional) | Desktop overlay | Only if time remains |

Keep a running `docs/WORKFLOW_STORY.md` from day one: what was delegated, what the agent got wrong, what was fixed. It becomes the bonus entry.

## 9. Testing plan

- Unit tests for every pure function in `series/` and `forecast/`.
- Property tests (Hypothesis, fixed seeds): the lock set equals the union of picks under hard Fearless; soft Fearless never locks the opponent; reordering games never changes the set when games are replayed in order; branches never mutate the live series.
- Golden tests for the prep sheet and the proof report.
- End-to-end: upload the sample workbook, import, rule on a finding, run a Bo5, produce the prep sheet.
- Engine tests keep running from `engine/`. Known failing engine tests are listed in the repository notes until fixed.

## 10. Build order

1. **Week 1.** Rule set files, series and game models, lock logic with property tests (F1). Sample data generator (F16). Import and autopsy of a sample prep workbook (F5).
2. **Week 2.** Draft organizer and pool manager (F2, F3). Audit log (F14). Basic web UI.
3. **Week 3.** Forecast (F4) and scenario planner (F10). Formula conversion with proof (F6).
4. **Week 4.** GRID aggregates, scouting and tendencies (F8, F9). Decisions flow (F7). MCP tools (F11).
5. **Week 5.** Prep sheet (F12), Qodana, deployment, README, video, write-up, workflow story.
6. **Week 6.** Buffer, polish, mutation check (F13) if time allows. Submit early.

## 11. Demo script (3 minutes)

1. 0:00 A coach has a messy prep workbook. Upload it. The autopsy flags a contradicting threshold.
2. 0:30 The coach rules on it. The decision is recorded.
3. 0:50 The proof report shows the new scorer matches the sheet.
4. 1:10 Open a Bo5. Lock Game 1 and 2. The board shows locks and each player's remaining pool.
5. 1:50 The forecast warns that the mid laner's comfort pool runs thin by Game 4.
6. 2:10 Branch the series: "what if we save this champion?" Compare branches.
7. 2:35 In Junie, ask the MCP tool: "Who is left on our mid pool after Game 2?"
8. 2:50 Print the prep sheet.

## 12. Risks

| Risk | Mitigation |
|---|---|
| GRID access or license limits what can be shown | Synthetic sample mode (F16); show GRID only where allowed |
| Other entries already cover Fearless tracking | Lead the demo with F4, F6 and F10, which others lack |
| Fearless rules differ by league and season | Rule sets are data files with a stated source and date |
| Forecast accuracy is questioned | Label it an estimate, show seed and model inputs |
| Time (about 5 to 6 weeks) | P0 first; P2 only after P0 is stable and demoed |
| Engine failing tests | Track them; fix those that touch features we rely on |

## 13. Submission checklist

- Public repository, MIT license, README with setup and the JetBrains tools section.
- Working demo or accessible build at a public URL.
- Description of the approach and every JetBrains tool used, with evidence (section 8).
- Demo video of 3 minutes or less.
- Optional bonus entry: the AI-powered workflow story.
- No GRID data, secrets or restricted material in the repository.

## 14. Open questions

1. Which Fearless variant and league rule set do we target first (hard, soft, or both)?
2. Do we have GRID access, and what does its license allow us to publish?
3. Do we build the optional Kotlin desktop overlay?
4. Where do we deploy the public demo, and what does it cost?
5. Which champion list and patch version do we pin?
