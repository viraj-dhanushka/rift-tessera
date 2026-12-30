# Rift Tessera plan

Deadline: 12 Jan 2027, 11:00 PT (about 3 weeks from 22 Dec 2026).
Judged on: Technological Implementation (JetBrains tools), Design, Potential Impact, Quality of the Idea, Presentation.
Needs: public repo with MIT license, working demo, description naming each JetBrains tool, methodology write-up, YouTube video under 3 minutes. Bonus: Best AI-Powered Workflow Story.

Angle: a draft-first Fearless coaching tool. It answers the two coaching questions in the brief (what the opponent repeats, and how they shift in Games 3 to 5), then turns them into Fearless-specific "how to win" moves: deny picks, a series champion budget, and a live win-probability bar. Other entries will mostly be Fearless trackers; we lead with prediction and planning.

Full spec: `docs/FEATURES.md`.

## Features

P0 (the demo depends on these)
1. F1 Opponent Draft DNA: repeating pick and ban tendencies, with counts and sample sizes
2. F2 Fearless Shift Map: priorities by game number, "saved for later" picks, fallbacks
3. F3 Fearless Draft Room: Bo1/Bo3/Bo5, hard and soft Fearless as data files, plan and live modes
4. F4 Live win-probability bar with a model card and calibration
5. F5 Pool exhaustion forecast for both teams
6. F12 Series log

P1: F6 deny recommendations, F7 series champion budget, F10 pool import and editor, F11 prep sheet.
P2: F8 macro context cards, F9 self-scout, F13 IDE agent tools.

## JetBrains tools

This is a plan, not a record. The README will list what was really used.

PyCharm (backend, tests, debugger), WebStorm (front end), DataSpell (GRID exploration, model training), DataGrip (DuckDB queries), JetBrains Air (parallel agents), Junie (guided tasks with `.junie/guidelines.md`), Qodana (CI gate). Commit `.idea/`, `.junie/` and `.air/`. Keep `docs/WORKFLOW_STORY.md` from day one.

## Schedule

- **Week 1 (22 to 28 Dec).** Repo cleanup (done 22 Dec: `.kiro/` and `engine/` removed, `.junie/guidelines.md` added). Set up Air agents. Download GRID data and write `docs/GRID_DATA.md`. Sample data generator. Rule sets and lock logic with property tests (F3 core). DuckDB store.
- **Week 2 (29 Dec to 4 Jan).** F1 and F2 on GRID and sample data. Draft Room UI. Forecast (F5). Train the first win model in DataSpell (F4).
- **Week 3 (5 to 11 Jan).** Win bar in the UI, deny recommendations (F6), champion budget (F7) if time allows, prep sheet (F11). Deploy the demo, Qodana, README, write-ups, video, workflow story. Submit by 11 Jan.

## Progress (28 Dec 2026)

Built and tested (290 tests, `pytest`):
- Help for newcomers (`app/web/src/help.ts`):
  - An introduction on every page that can be hidden, a "New here?" window with the pages and the words used, and dotted words that explain themselves.
  - A 3-step guided example in the Draft Room, written from the series on screen.
  - Everyday wording in place of internal names. Seeds and weights stay available in tooltips, settings and the prep sheet footer.
- Public demo mode (`RIFT_PUBLIC=1`, `app/visitors.py`): sample data only, with a private copy for each visitor. Live since 30 Dec at https://d3oqk7ys1ojkki.cloudfront.net (see `docs/DEPLOY.md`).
- F3 core: rule sets as data (`rifttessera/series/rulesets/`), hard/soft/standard locks, `SeriesService` (start game, place in rule-set order, undo/redo, lock, reopen with reason, conflicts, plan-mode branches), champion grid status.
- F3 Draft Room web UI (`uvicorn app.main:app`):
  - FastAPI JSON API (`app/main.py`) over a library view model (`rifttessera/series/view.py`). The web layer has no draft logic.
  - TypeScript front end (`app/web/src/draftroom.ts`, compiled to `app/static/`).
  - The page shows the team panels, the 20-step draft timeline, and a champion grid with each champion's lock status and the game that locked it.
  - Keyboard-first: type to search, Enter to place. Refusals give their reason. Role defaults to the champion's main open role.
  - Lock (with winner) and reopen (with reason) dialogs; start next game; plan-mode branches; series log drawer with JSONL export; new-series dialog that shows rule set fields as "not set".
  - Remaining pools for both teams by tier.
  - The demo series is a generated 1-1 Bo5 between Granite Owls and Ember Tide, with Game 3 open.
  - F4 live win bar:
    - It shows the blue-side estimate with model version and a "why" line naming the top factors and their points.
    - Hovering a champion, or searching for one, previews the change ("+5.2 percentage points for Granite Owls"). Tiles show the change for each pick.
    - If no model is trained, the bar is hidden and says why.
- Scouting dashboards (`/scout`, view model in `rifttessera/scouting/view.py`):
  - Every rate is shown as a count with a percentage, and low-sample rates are marked. A source list is included, and patch, date and minimum-sample filters recompute everything. The view is kept in the URL so it can be shared.
  - Q1 Draft DNA: the top 5 tendencies, bans by and against them by side, first-rotation picks, blind vs counter by role, ban pairs and flex picks.
  - Q2 Fearless Shift Map:
    - Summary lines, and picks or bans by game number with low-sample columns marked.
    - Saved-for-later champions, with the rule shown, and fallbacks when their main pick is gone.
    - Style changes: the share of picks that start fights, get stronger late or press early, in Games 1-2 and 3-5, next to all teams. The styles are our own judgement (`rifttessera/data/champion_styles.yaml`, versioned).
  - F9 self-scout: "Scout ourselves" shows our own team. Every team gets a predictability score per role (`rifttessera/scouting/predict.py`).
  - F5 forecast:
    - A heatmap for both teams: median comfort picks left (10th–90th percentile) and the first game each player runs short.
    - A risk list for us and a target list for the opponent.
    - It shows the seed, runs and model weights, and is labelled "estimate".
    - It can start from a live series' locked games. Results are cached.
- F4 win model (`rifttessera/model/win.py`, `live.py`):
  - Method: an explainable logistic regression (ridge, Newton's method; no numpy, no randomness), trained on every draft state of every game.
  - Features: team form from other series, comfort, playable and off-pool picks, and champion priority. Bans do not count: no effect was measurable. Each uses only what is known at that draft step; a property test checks this.
  - Holdout: the latest 20% of series.
  - Model card (`/api/model/win`, dialog in the Draft Room): accuracy, Brier score (full draft, before the draft, and baseline), a calibration chart, weights and sources.
  - Trained on generated data for now. The generator now has a stated draft effect (+8 points per comfort pick, team strength 0.25–0.75), so the card is a check that training recovers that known effect, not a claim about real games. On seed 7 the learned comfort effect is about 6.9 points. The holdout Brier scores are 0.205 for the full draft, 0.231 before the draft, and 0.249 for the baseline. On seeds 1 to 5 it beats the baseline on four and is level on one (seed 3: 0.2498 against 0.2492).
  - Retrained on GRID data with form, player ratings and series score: 67.5% accuracy on 363 later games. Draft features are off there because they did not measurably help.
- F6 Fearless deny recommendations (`rifttessera/recommend/deny.py`, `/api/series/{id}/deny`, panel under the Draft Room grid):
  - Deny picks (hard Fearless only): champions the opponent has left that we can pick now. Ones our own players can play come first, and the text says when nobody can. Each is scored by the estimated chance the opponent picks it when it is open, times how much more often one of their players then starts a later game short of comfort picks, from the F5 forecast run with and without that champion locked (same seed).
  - Bans: champions the opponent is most likely to pick if left open, from its last 15 games and the last 75 games of all teams (`rifttessera/scouting/openpicks.py`), with the fallback they used when it was gone.
  - Each recommendation is one sentence plus its evidence: pool tier, count/total, forecast runs and seed, cost to us when the champion is in our pool too, and the F4 change when it is our turn. Thin evidence says "low sample".
  - Unavailable champions are never recommended. Pin and dismiss are kept per series in the browser; pinned items move to the top and go on the prep sheet (F11).
- F7 Series Champion Budget (`rifttessera/recommend/budget.py`, `/api/series/{id}/budget`, page `/budget`):
  - A plan is a named branch with a note. It says which champion each of our players uses in each remaining game. Two plans, or a plan and "no plan", are compared side by side.
  - The planner solves the assignment exactly (Hungarian method, tested against brute force). It maximises planning weight times the share of runs in which the champion is still open, and keeps a reserve of comfort picks for the last game. It can also prefer the opponent's comfort picks. The objective and constraints are on the page.
  - The F5 forecast can now follow a plan, so each plan shows comfort picks left per player and game, who runs short first on both teams, and how often each planned pick was still open.
  - Picks can be changed by hand. Champions that are locked, banned or already planned are refused with the reason, and a plan that stops working is flagged.
  - The weights are planning weights, not win chances: on GRID data comfort picks did not measurably predict wins.
  - A plan is a snapshot. It does not follow the live series after it is made.
- F10 Pool Import and Editor (`rifttessera/pools/`, `/api/pools`, page `/pools`):
  - Reads CSV and `.xlsx` with the standard library. Only cell values are read; macros are never opened. Limits (1 MB, 2,000 rows, 40 columns) are named when a file is refused.
  - Finds the separator, header row and columns, and lets the user change the sheet, header and columns. Names merged over several rows count for each row.
  - A champion, player or tier it does not know is listed with its row numbers and suggestions. The import waits until each has an answer or is left out. Rows left out, and why, are shown.
  - Import can add and update, or replace the pools of the players in the file. A win rate without its number of games is left out, and says so.
  - Pools can be edited by hand, built from the last N games (labelled "derived"), undone, reset, and exported to CSV that imports back unchanged.
  - Pools are kept in memory, like the rest of the app, so they last until it restarts.
- F8 Macro Context Cards (`rifttessera/scouting/macro.py`, `/api/macro`):
  - Choosing a champion on the Scouting page, or a picked champion in the Draft Room, opens a card. It shows the team's jungle start, first objective and time, first blood, first dragon, and gold at 10 and 15 minutes.
  - Each figure is shown for the games with the champion and the team's other games, with the number of games. The games behind the card are listed.
  - The card names a difference only if it would rarely happen by chance (Fisher's exact test at 5%, shared over the rates on the card), and still says it could be chance.
  - Scouting also shows the same figures for the team as a whole. The cards use the page's patch, date and sample filters.
  - The win model does not read any of this, because it happens after the draft.
- F11 Prep Sheet (`rifttessera/prepsheet/sheet.py`, `/api/series/{id}/prep`, page `/prep`):
  - One printable page per opponent: top 5 tendencies, picks by game number, Fearless shifts, pinned moves, targets and risks, and the chosen plan with each player's planned pool.
  - Every rate shows its count and total, and every estimate its runs and seed. The footer states the build date, patches, scouting dates, rule set, seeds and win model version.
  - With nothing pinned it shows the top three picks and bans, and never tells players to ban a champion the same page has them picking. A pinned ban that clashes with the plan is called out.
  - A pin stays on the sheet when it falls out of the top five, and is listed as no longer possible once the champion is gone.
  - The plan is checked against the live series as it is now, so a pick that has gone is flagged. "Scouting since" limits the scouting to recent games.
  - Print check: the demo, a full five-game plan and ten moves each fit on one page of A4 and Letter (Chrome). A fuller sheet shrinks a little first, then runs on to a second page; nothing is cut.
- F12: append-only series log with JSON Lines export.
- Pools: validation (unmatched champions, win rate without games) and remaining pool.
- GRID ingest and DuckDB store (`rifttessera/data/grid.py`, `rifttessera/data/dataset.py`, `docs/GRID_DATA.md`): roles worked out from play, pools derived from match history, either side can draft first.
- Generated sample league (`rifttessera/data/sample.py`): 6 fictional teams, 90 hard Fearless series, deterministic per seed, labelled "generated". Results depend on team strength and, by a stated amount, on comfort picks, so the win model has a known effect to recover.
- F1 Opponent Draft DNA: bans by and against, first-rotation picks, flex picks, blind/counter by role, ban pairs, top 5 tendencies with sample filtering.
- F2 Fearless Shift Map: priorities by game number, "saved for later" with the rule shown, fallbacks when a primary is gone.
- F5 forecast for both teams with risk lists (2,000-run Bo5 in about 1.2 s).
- `python -m rifttessera.brief "<team>"` prints a text brief from sample data.
- Qodana quality gate (`qodana.yaml`, `.github/workflows/qodana.yml`): checks the Python code on every push to `main` and every pull request, and one problem fails it. The tests and the TypeScript are not covered.
- Tests on GitHub (`.github/workflows/tests.yml`): all of them on Python 3.11 and 3.13, on every push to `main` and every pull request.
- F13 agent tools (`mcp_tools/server.py`, `.junie/mcp/mcp.json`): five read-only tools that answer from the running app. Tested over a live connection, not yet inside Junie or Air.

Not done yet:
- Submission: more work in JetBrains tools (PyCharm, Junie and Qodana are in use) and the README entries for it, the video.

## Demo (3 min)

Problem setup; Opponent Draft DNA (Q1); Fearless Shift Map (Q2); Draft Room with Games 1 and 2 locked and the win model card (tested, 67.5% on later games, draft left out on purpose); deny recommendation and opponent target list; champion budget branches; prep sheet and a short IDE clip. Details in `docs/FEATURES.md` section 10.

## Open decisions

GRID fields and license; first rule set and league details; featured opponent for the demo; hosting for the public demo; champion list and patch range.
