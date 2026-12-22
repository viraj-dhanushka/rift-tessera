# Rift Tessera plan

Deadline: 12 Jan 2027, 11:00 PT (about 3 weeks from 22 Dec 2026).
Judged on: Technological Implementation (JetBrains tools), Design, Potential Impact, Quality of the Idea, Presentation.
Needs: public repo with MIT license, working demo, description naming each JetBrains tool, methodology write-up, YouTube video of 3 minutes or less. Bonus: Best AI-Powered Workflow Story.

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

PyCharm (backend, tests, debugger), WebStorm (front end), DataSpell (GRID exploration, model training), DataGrip (DuckDB queries), JetBrains Air (parallel agents), Junie (guided tasks with `.junie/guidelines.md`), Qodana (CI gate). Commit `.idea/`, `.junie/` and `.air/`. Keep `docs/WORKFLOW_STORY.md` from day one.

## Schedule

- **Week 1 (22 to 28 Dec).** Repo cleanup (done 22 Dec: `.kiro/` and `engine/` removed, `.junie/guidelines.md` added). Set up Air agents. Download GRID data and write `docs/GRID_DATA.md`. Sample data generator. Rule sets and lock logic with property tests (F3 core). DuckDB store.
- **Week 2 (29 Dec to 4 Jan).** F1 and F2 on GRID and sample data. Draft Room UI. Forecast (F5). Train the first win model in DataSpell (F4).
- **Week 3 (5 to 11 Jan).** Win bar in the UI, deny recommendations (F6), champion budget (F7) if time allows, prep sheet (F11). Deploy the demo, Qodana, README, write-ups, video, workflow story. Submit by 11 Jan.

## Demo (3 min)

Problem setup; Opponent Draft DNA (Q1); Fearless Shift Map (Q2); Draft Room with Games 1 and 2 locked and the win bar moving; deny recommendation and opponent target list; champion budget branches; prep sheet and a short IDE clip. Details in `docs/FEATURES.md` section 10.

## Open decisions

GRID fields and license; first rule set and league details; featured opponent for the demo; hosting for the public demo; champion list and patch range.
