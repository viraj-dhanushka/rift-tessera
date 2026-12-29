# Rift Tessera: feature specification

Status: F1 to F8 and F10 to F12 are built, except style drift in F2. F9 and F13 are not. `docs/PLAN.md` has the details.
Category: Cloud9 x JetBrains "Sky's The Limit" Hackathon 2026, Category 2 (LoL: Macro Scouting & Draft Management System).
Deadline: 12 Jan 2027, 11:00 PT.

## 0. What the brief asks for

Source: the Devpost overview and Submission Specifics pages (read 21 Dec 2026).

- **Required.** The tool must support Cloud9 draft preparation "through draft-tendency analysis, draft organization, or another clearly useful draft capability".
- **Coaching questions judges test against:**
  - Q1. "What pick/ban tendencies repeat most often for this opponent?"
  - Q2. "How does the opponent's draft strategy shift in a Fearless Draft Game 3, 4, or 5 scenario?"
- **Core capabilities listed:** draft tendency analysis and recommendations; a modular draft organizer that supports Fearless and shrinking pools; supporting macro context (jungle pathing, early objective setups) for draft insights.
- **Next level:** data-backed "How to win" counter-strategies; live draft win-rate impact as the draft progresses.
- **Judging criteria:** Technological Implementation (JetBrains tool use, non-trivial working build), Design (complete product, not a proof of concept), Potential Impact (a real problem for a real audience), Quality of the Idea (novelty), Presentation (video shows the tool working end to end).
- **Judges include** Cloud9's League of Legends head coach. Every screen must make sense to a coach in seconds.
- **Submission:** public repo with a license file at the root; working demo link or judge-accessible build; text description naming each JetBrains tool and what it did; methodology write-up; public YouTube video up to 3 minutes. Committing `.idea`, `.junie` or `.air` folders is encouraged as evidence.
- **Bonus:** Best AI-Powered Workflow Story (case study or short video about JetBrains IDEs, Junie or Air).
- Category 1's brief asks for visual insights "instead of a chat-bot prompt format". We apply the same rule here: insights are shown on screen, and any agent or chat access is secondary.

## 1. Users and problems

| User | Problem today | What Rift Tessera gives them |
|---|---|---|
| Head coach | Opponent pick/ban habits live in scattered sheets and VOD notes; Fearless locks are tracked by hand | Opponent Draft DNA and a Fearless Draft Room in one place |
| Analyst | Building a draft report for each opponent takes hours of copying from match histories | A report built from match data, with sample sizes and sources |
| Coach during a series | Between games there are minutes to decide what to save and what to deny | Live remaining pools, a deny list and a win-probability bar |
| Players | Do not know how much of their pool survives to Game 4 or 5 | A per-player pool forecast and a series champion budget |

Core promise: **see what an opponent usually drafts in each game of a Fearless series, and plan your own picks so you still have answers in Game 5.**

## 2. Principles

1. Every number shows its evidence: sample size (games or series), patch range and data source.
2. A rate from fewer games than the coach-set minimum is marked "low sample" and is never ranked on.
3. Deterministic output. The same inputs, seed and model version give the same screens.
4. Fearless rules are data files with a stated source and effective date, never hard-coded.
5. No invented data. A metric the data cannot support reads "not available".
6. Predictions are labelled as estimates, and each one shows its model, calibration and sample size.
7. The app runs without GRID data, using clearly labelled generated sample data.
8. GRID data stays out of git. Publish only what the data license allows.

## 3. Priorities

- **P0** (the demo depends on it): F1 to F5, F12.
- **P1** (ship once P0 is stable): F6, F7, F10, F11.
- **P2** (stretch): F8, F9, F13.

Out of scope: the LibreOffice spreadsheet proof, formula conversion, mutation checks and Coach Decisions carried over from the earlier project. The `engine/` copy and the Kiro configuration are not part of this product (see section 8).

## 4. Features

Each feature lists purpose, behaviour, acceptance criteria (EARS style), data and the judging criteria it serves.

---

### F1. Opponent Draft DNA (P0)

**Purpose.** Answer Q1: which pick and ban habits repeat for this opponent.

**Behaviour.**
- Pick a team, a patch range and a date range. Recent games can be weighted higher; the weighting is shown.
- Panels:
  - **Ban priority:** champions banned by the team and against the team, split by side and by ban phase.
  - **Pick priority:** first-rotation picks by side, with the role each was played in.
  - **Flex picks:** champions the team has played in more than one role.
  - **Blind or counter:** per role, how often the team picks early (blind) or last-pick (counter).
  - **Repeat patterns:** pick and ban pairs that recur together (for example "ban A and B together in 6 of 9 blue-side games").
- Each cell shows a count, such as "7/10 games", not only a percentage.
- A "top 5 repeating tendencies" summary at the top answers Q1 in one glance.

**Acceptance criteria.**
- The system shall show the number of games and series behind every rate.
- If a rate rests on fewer games than the minimum sample setting, the system shall mark it "low sample" and shall exclude it from the top 5 list.
- When the patch or date filter changes, the system shall recompute all panels from the filtered games only.
- The system shall list the source of each game (GRID series ID or "generated sample").

**Data.** Draft actions per game (order, phase, side, team, champion), player and role per pick, patch, date, result.

**Judging.** Potential Impact (answers Q1 directly), Design.

---

### F2. Fearless Shift Map (P0)

**Purpose.** Answer Q2: how the opponent's draft changes as their pool shrinks in Games 3, 4 and 5.

**Behaviour.**
- For each game number in a series (1 to 5), show the team's pick and ban priorities next to each other, so a change in priority is visible at a glance.
- **Saved for later:** champions the team rarely picks in Games 1 and 2 but picks in Games 3 to 5. These are their reserve picks.
- **Fallbacks:** when a team's top champion for a role is locked, which champion they pick instead, with counts.
- **Style drift:** change in composition tags (for example engage, scaling, early pressure) by game number.
- A plain-language summary line per finding, for example "In Game 3+, they move from early jungle pressure to scaling picks (5 of 7 series)".

**Acceptance criteria.**
- The system shall build the map only from series played under a Fearless rule set, and shall show the number of series per game number.
- If a game number has fewer series than the minimum sample, the system shall mark that column "low sample".
- The system shall define "saved for later" with a stated rule (for example a pick rate below X in Games 1 and 2 and above Y in Games 3 to 5) and shall show that rule on screen.
- Composition tags shall come from a versioned data file, and the system shall show its version.

**Why it is original.** Fearless trackers show what is locked. This shows how a specific opponent adapts once locks bite.

**Judging.** Quality of the Idea, Potential Impact.

---

### F3. Fearless Draft Room (P0)

**Purpose.** The modular draft organizer: simulate and track the pick/ban phases of a Bo1, Bo3 or Bo5 under Fearless rules.

**Behaviour.**
- Create a series: format, rule set, two teams with five players each, side for Game 1.
- The draft follows the rule set's phase order (ban phase 1, pick phase 1, ban phase 2, pick phase 2).
- A champion grid shows each champion as available, picked earlier by us, picked earlier by the opponent, banned this game, or picked this game.
- Both teams' remaining pools are shown by role and tier beside the grid.
- **Plan mode** builds hypothetical drafts. **Live mode** records the real series between games. Plan mode never changes the live record.
- Undo and redo within the current game. Reopening a locked game requires a reason, which is logged (F12).
- Keyboard-first input: type to search a champion, Enter to place it.

**Rule sets** (data files under `rifttessera/series/rulesets/`):
- `hard_fearless`: a champion picked in an earlier game is unavailable to both teams for the rest of the series.
- `soft_fearless`: a champion picked earlier is unavailable only to the team that picked it.
- `standard`: no series locks.
- Each file declares phase order, bans per phase, whether bans carry over, any per-game exceptions, its source and effective date. A missing value stays "not set".

**Acceptance criteria.**
- When a game is locked under `hard_fearless`, the system shall mark every champion picked in it unavailable to both teams in later games.
- When a game is locked under `soft_fearless`, the system shall mark each picked champion unavailable only to the team that picked it.
- If a user picks an unavailable champion, the system shall refuse and name the game and team that locked it.
- If a rule set is missing a field, the system shall show "not set" and shall not apply a default silently.
- The lock set shall be a pure function of the locked games and the rule set (property-tested).

**Judging.** Design, Technological Implementation.

---

### F4. Live Win-Probability Bar (P0)

**Purpose.** The "live draft win-rate impact" item: show how the current draft state affects predicted odds as picks and bans are made.

**Decision, 23 Dec 2026.** On real matches the bar stays still while drafting. It rests on team strength and the series score, because adding the draft did not measurably improve predictions (see `docs/GRID_DATA.md`). The hover change below applies to sample data only. Revisit if more data becomes available.

**Behaviour.**
- A bar above the Draft Room shows the estimated blue-side win probability for the current draft state.
- Hovering a candidate pick or ban shows the change it would make ("+3.1 pts").
- A "why" panel lists the top factors behind the estimate (for example comfort on pick, champion priority on patch, composition balance), with their contributions.
- Model: an explainable model (logistic regression or gradient boosting with feature contributions) trained on pro games from GRID data. Features use only information available at that point in the draft.
- A model card shows training games, patch range, holdout accuracy and Brier score, and a calibration chart.

**Acceptance criteria.**
- The system shall label every probability as an estimate and shall show the model version next to it.
- The system shall show the model's holdout Brier score and calibration chart on the model card.
- The system shall not use features that would be unknown at the current draft step.
- If no trained model is available, the system shall hide the bar and say why, not show a placeholder number.
- For a fixed model version and draft state, the system shall return the same probability.

**Judging.** Technological Implementation, Quality of the Idea, Presentation.

---

### F5. Pool Exhaustion Forecast, both teams (P0)

**Purpose.** Show in which game a player runs out of comfortable picks, for Cloud9 and for the opponent.

**Behaviour.**
- Inputs: player pools (F10 or derived from match data), the rule set, the series format and pick-priority models for both teams (from F1 data).
- Method: simulate N series from a fixed seed. In each game each team picks from its remaining pool, weighted by priority and the other team's likely bans. Record each player's remaining pool by tier at the start of each game.
- Output: per player, the remaining comfort picks at the start of Games 2 to 5, and the first game where the median falls below the coach's threshold.
- **Risk list** for Cloud9 and a **target list** for the opponent, for example "Their mid has 2 comfort picks left by Game 4 (median, 2,000 runs)".

**Acceptance criteria.**
- The simulation shall be deterministic for a given seed and inputs.
- The system shall show the seed, number of runs and model inputs next to every forecast.
- If a player has no pool, the system shall report "no pool" and shall not forecast that player.
- The system shall label the forecast an estimate and shall not claim to predict actual picks.

**Judging.** Quality of the Idea, Potential Impact.

---

### F6. Fearless Deny Recommendations (P1)

**Purpose.** "How to win" counter-strategies that only exist under Fearless: a pick removes a champion from the opponent for the rest of the series, while a ban lasts one game.

**Behaviour.**
- For the current draft state, rank candidate picks by **deny value**: how likely the opponent is to pick the champion when it is open, times how much losing it leaves them short of comfort picks later (F5's forecast).
- Rank candidate bans by the estimated chance the opponent picks the champion when it is open, and show the fallback they used when it was gone (from F2).
- Each recommendation is one sentence with its evidence, for example "Pick Azir now: it is their mid's top comfort pick (9/12 games); the forecast drops their Game 4 mid comfort pool from 3 to 1."
- The coach can pin, dismiss or note each recommendation. Pinned items go to the prep sheet (F11).

**Acceptance criteria.**
- Each recommendation shall show the numbers it rests on, with sample sizes and the forecast seed.
- The system shall not recommend a champion that is unavailable under the rule set.
- If the evidence for a recommendation is "low sample", the system shall say so in the recommendation.

**Judging.** Quality of the Idea, Potential Impact.

---

### F7. Series Champion Budget (P1)

**Purpose.** Plan which comfort picks Cloud9 uses in which game, so strong options remain for Game 5.

**Behaviour.**
- Branch a series from the start or from any locked game. Assign planned picks per game, or let the planner suggest an allocation.
- The planner allocates each player's comfort picks across games to maximise a stated objective (for example total expected strength with a minimum reserve for the last game), using a small integer program or greedy search.
- Compare two branches side by side: remaining comfort picks per player at each game, deny value used, and forecast risk.
- Branches have names and notes, and never change the live record.

**Acceptance criteria.**
- A new branch shall copy the series state and shall share no mutable state with the live series.
- The system shall show, per branch, the first game where any player's comfort pool falls under the threshold.
- The planner shall state its objective and constraints on screen.
- Deleting a branch shall not affect other branches or the live record.

**Judging.** Quality of the Idea, Design.

---

### F8. Macro Context Cards (P2)

**Purpose.** Supporting macro context for draft insights, as the brief describes.

**Behaviour.**
- When a champion appears in a draft or a tendency panel, a card shows how that team plays games with it: jungle first-clear side, first objective type and timing, first-blood and early gold difference at fixed minutes.
- Cards link back to the games they come from.

**Acceptance criteria.**
- The system shall compute only metrics the loaded data supports, and shall list others as "not available".
- Every card value shall show its sample size.

**Confirmed on the GRID data (28 Dec 2026).** Objectives, kills, team gold and player positions are recorded with the game clock. Jungle camps are not, so a card shows which half of the map the jungler starts in, worked out from positions, and lists the full route as "not available". `docs/GRID_DATA.md` has the checks.

---

### F9. Self-Scout (P2)

**Purpose.** Run F1, F2 and F8 on Cloud9's own games to answer "how predictable are we?"

**Behaviour.** Same panels as F1 and F2, with a predictability score per role (for example the share of games where the first-rotation pick was one of the top two champions).

**Acceptance criteria.** The predictability score shall show its definition and sample size.

---

### F10. Pool Import and Editor (P1)

**Purpose.** Bring in the pools and notes staff already keep in spreadsheets.

**Behaviour.**
- Import CSV or `.xlsx` with columns player, role, champion, tier, note. A column-mapping screen handles other layouts.
- Unmatched champion names are listed for the user to fix, never dropped silently.
- Pools can also be derived from match data (champions played in the last N games), labelled as derived.
- Edit pools by hand in the app; export them back to CSV.

**Acceptance criteria.**
- If an imported champion name does not match the champion list, the system shall list it as unmatched with its row number.
- The system shall never run macros from an uploaded file, and shall reject files over the size limit with the limit named.
- When a win rate is shown for a pool entry, the system shall also show the number of games behind it.

---

### F11. Prep Sheet (P1)

**Purpose.** A one-page brief per opponent to share with players.

**Contents.** Opponent top 5 tendencies (F1), Fearless shifts (F2), target list and Cloud9 risk list (F5), pinned recommendations (F6), chosen budget branch (F7), each player's planned pool.

**Acceptance criteria.**
- Every figure shall carry its sample size and source.
- The sheet shall print on A4 or Letter without cut content.
- The sheet shall state the date, patch range, rule set, seed and model version it was built from.

---

### F12. Series Log (P0)

**Purpose.** Know who changed what during a live series.

**Behaviour.** Every action (pick placed, game locked, game reopened, rule set changed) is appended to a log, exportable as a file.

**Acceptance criteria.**
- The system shall append and never overwrite log entries.
- If a locked game is reopened, the system shall record the reason given.

---

### F13. IDE Agent Tools (P2)

**Purpose.** Let Junie or an agent in Air query the board from a JetBrains IDE. A secondary access path, not the main interface.

**Tools** (read-only): `series_state`, `remaining_pool`, `opponent_tendencies`, `forecast`, `recommendations`. Each returns structured data with sample sizes and sources, over stdio MCP.

---

## 5. Data

**Sources.**
- GRID official esports data for League of Legends (optional per the rules). First task: download it, record its format and fields in `docs/GRID_DATA.md`, and read its license.
- Champion list and composition tags: versioned files with a patch number.
- Generated sample data (`scripts/generate_sample.py`) for development and for a demo that works without GRID, always labelled "generated".

**Model (first draft).**

```
Team          id, name, region
Player        id, team_id, name, role
Match         id, source, source_id, date, patch, format, ruleset_id, team_a, team_b
Game          id, match_id, number, blue_team, red_team, winner?
DraftAction   id, game_id, order, phase (ban|pick), side, team_id, player_id?, role?, champion
GameEvent     id, game_id, t_seconds, kind, team_id?, detail      (only fields GRID provides)
PoolEntry     id, player_id, champion, tier, source (import|derived|manual), games?, win_rate?, note
RuleSet       id, name, fearless_mode, phase_order, bans_carry, source, effective_date
Series        id, ruleset_id, format, team_a, team_b, side_g1, mode (live|plan)
Branch        id, series_id, name, base_game, notes
ModelVersion  id, trained_on, patch_range, n_games, brier, created_from_seed
LogEntry      id, series_id, action, detail, actor, reason?
```

Storage: DuckDB for match data and aggregates, SQLite or JSON files for series and branches.

## 6. Cross-cutting requirements

| ID | Requirement |
|---|---|
| N1 | The app shall run with no login and no external API keys. |
| N2 | Identical inputs, seed and model version shall give identical outputs. |
| N3 | The Draft Room shall load in under 2 seconds on a laptop with sample data. |
| N4 | A 2,000-run Bo5 forecast shall finish in under 5 seconds (target; record the measured figure). |
| N5 | The UI shall be keyboard-usable and meet WCAG AA contrast. |
| N6 | No secrets, tokens or license-restricted data shall be committed. |
| N7 | The repository shall be public with an MIT license file at the root. |
| N8 | The public demo shall work without GRID data, using labelled sample data. |

## 7. Module map

```
rifttessera/data/        GRID ingest, sample generator, DuckDB store
rifttessera/scouting/    F1, F2, F8, F9: tendency and shift analysis
rifttessera/series/      F3, F12: rule sets, locks, series log (pure functions)
rifttessera/model/       F4: win-probability training, model card, inference
rifttessera/forecast/    F5: seeded pool simulation
rifttessera/recommend/   F6, F7: deny ranking and champion budget planner
rifttessera/pools/       F10: import, editor, export
rifttessera/prepsheet/   F11
app/                     web UI (FastAPI backend, TypeScript front end)
mcp_tools/               F13
rifttessera/series/rulesets/  rule set data files
```

## 8. JetBrains tools: concrete use

This is a plan, not a record. The README will list what was really used.

Technological Implementation is the first judging criterion. Each tool below must leave evidence in the repo or the video.

| Tool | Use | Evidence |
|---|---|---|
| PyCharm | Backend, pytest and Hypothesis tests, debugger | Committed `.idea/` run configurations, test screenshots |
| WebStorm | Draft Room and dashboard front end | Front-end source, run configurations |
| DataSpell | GRID exploration, model training notebooks, calibration charts | Notebooks under `notebooks/` |
| DataGrip | DuckDB store, saved scouting queries | Queries under `docs/queries/` |
| JetBrains Air | Parallel agents: one on data and model, one on the UI, one on rules and tests | Committed `.air/` setup, workflow story |
| Junie | Guided tasks with project guidelines; reviews of agent changes | Committed `.junie/guidelines.md` |
| Qodana | CI quality gate | `qodana.yaml`, linked report |

Repository changes:
- Done 22 Dec 2026: the useful Kiro steering moved into `.junie/guidelines.md`; `.kiro/` and `engine/` removed; `.idea/` is no longer gitignored (personal state still is).
- To do: Air agent setup. Check the Official Rules on pre-existing code before reusing anything from the earlier project.
- Keep `docs/WORKFLOW_STORY.md` updated from day one (what was delegated, what the agent got wrong, how it was fixed). It becomes the bonus entry.

## 9. Testing plan

- Unit tests for every pure function in `series/`, `forecast/`, `recommend/` and `scouting/`.
- Property tests (Hypothesis, fixed seeds): under hard Fearless the lock set equals the union of earlier picks; soft Fearless never locks the other team; plan mode and branches never change the live series; the forecast is deterministic for a seed.
- Model tests: no feature leaks information from later draft steps; holdout metrics are recomputed and match the model card.
- Golden tests for the prep sheet and the F1 and F2 summaries on sample data.
- End to end: load sample data, open an opponent, run a Bo5 in the Draft Room, produce the prep sheet.

## 10. Demo script (3 minutes)

1. **0:00** Problem: Cloud9 prepares for a Bo5 Fearless series. Today this takes hours of sheets and VODs.
2. **0:20** Opponent Draft DNA: top 5 repeating tendencies, with counts (Q1).
3. **0:45** Fearless Shift Map: what they save for Games 3 to 5 and what they fall back to (Q2).
4. **1:10** Draft Room with Games 1 and 2 locked. The win bar shows team strength and the series score. Open the model card: we tested the draft, found no measurable gain, and do not show a number we cannot support. Then place a pick and show the deny list update.
5. **1:45** Deny recommendation and the opponent target list from the forecast.
6. **2:10** Champion budget: two branches compared; one keeps a comfort mid pick for Game 5.
7. **2:35** Prep sheet, then a short clip of the build in PyCharm and Air.

## 11. Risks

| Risk | Mitigation |
|---|---|
| GRID fields do not support a planned metric | Confirm fields in week 1; mark metrics "not available"; F8 is P2 |
| Too few Fearless series for strong Shift Map samples | Show sample sizes, pool across a patch range, label "low sample" |
| Win model is weak or poorly calibrated | Keep it simple, show Brier score and calibration honestly, hide the bar if no model |
| Other entries also build Fearless trackers | Lead with F2, F5 and F6, which trackers lack |
| Fearless rules differ by league and season | Rule sets as data files with source and date |
| Only about 3 weeks left | P0 first; P1 only once P0 is demoable; P2 only if time remains |
| GRID license limits what can be shown publicly | Public demo runs on generated sample data; GRID results shown in the video only if allowed |

## 12. Submission checklist

- Public repository, MIT `LICENSE` at the root, README with setup and a JetBrains tools section.
- `.idea/`, `.junie/` and `.air/` committed as evidence.
- Working demo at a public URL, running on sample data.
- Text description of the features and of each JetBrains tool and what it did.
- Methodology write-up: data, tendency definitions, model and forecast method, how it answers Q1 and Q2.
- Public YouTube video under 3 minutes.
- Optional bonus: the AI-powered workflow story (link to `docs/WORKFLOW_STORY.md` or a short video).
- No GRID data, secrets or restricted material in the repository.

## 13. Open questions

1. What exactly does the GRID LoL dataset contain (draft events, in-game events, positions), and what does its license allow us to publish?
2. Which rule set ships first? Hard Fearless is the default for current pro play; confirm the details per league.
3. Which opponent and team set do we feature in the demo?
4. Where do we host the public demo?
5. Which champion list and patch range do we pin?
