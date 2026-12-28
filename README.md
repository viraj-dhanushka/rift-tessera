# Rift Tessera

[![Tests](https://github.com/viraj-dhanushka/rift-tessera/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/viraj-dhanushka/rift-tessera/actions/workflows/tests.yml)
[![Qodana](https://github.com/viraj-dhanushka/rift-tessera/actions/workflows/qodana.yml/badge.svg?branch=main)](https://github.com/viraj-dhanushka/rift-tessera/actions/workflows/qodana.yml)

Fearless Draft prep and opponent scouting for League of Legends coaches: see what an opponent usually drafts in each game of a series and who will run short of champions, and plan your own picks so you still have answers in Game 5.

Entry for the Cloud9 x JetBrains "Sky's The Limit" Hackathon 2026, Category 2 (LoL: Macro Scouting & Draft Management System).

How it works and how well: [docs/METHODOLOGY.md](docs/METHODOLOGY.md). Full specification: [docs/FEATURES.md](docs/FEATURES.md). Progress: [docs/PLAN.md](docs/PLAN.md).

## What it does

- **Opponent Draft DNA:** the pick and ban tendencies an opponent repeats most, with counts and sample sizes.
- **Fearless Shift Map:** how the opponent's priorities change from Game 1 to Game 5, which champions they save for later, and what they fall back to.
- **Early-game cards:** how a team plays the early game when it picks a champion, next to its other games: jungle start, first objective, first blood and gold.
- **Fearless Draft Room:** simulate or track a Bo1, Bo3 or Bo5 under hard or soft Fearless rules, with both teams' remaining pools.
- **Live win-probability bar:** an estimate of each side's chances, with a model card showing its accuracy. On sample data it moves with each pick. On real matches it rests on team strength and the series score, because the draft did not measurably improve predictions.
- **Pool exhaustion forecast:** in which game each player, on either team, runs out of comfortable picks.
- **Deny recommendations and champion budget:** Fearless-specific moves, such as picking a champion to remove it from the opponent for the rest of the series.
- **Pool import and editor:** bring in the pools staff keep in CSV or Excel files, fix unknown names, edit by hand and export.
- **Prep sheet:** the scouting, suggested or pinned moves, pool forecast and your plan on one printable page per opponent, to share with players.

Every scouting rate shows its sample size. Predictions are labelled as estimates.

## New to League of Legends?

Before each game, the two teams take turns to block ("ban") and choose ("pick") characters, called champions. Under the Fearless rule, a champion used in one game can't be used again later in the series, so players can run out of the ones they know best. Rift Tessera shows a coach what is gone, who is running out, and what to pick next.

Open the app and press **Show me in 3 steps** for a short guided example. Words with a dotted underline explain themselves, and **New here?** on every page lists them all.

## Why the name

A tessera is a single tile in a mosaic. In a Fearless series, every game locks in a set of champions, and the picture a coach needs only appears once those tiles are laid side by side: what each player has used, what is left in their pool, and what the opponent can no longer play. Each game's picks and bans are one tile; the series board, forecast and scouting views are the mosaic. "Rift" ties it to League of Legends and Summoner's Rift.

## Layout

- `rifttessera/`: the core library (data, scouting, series, model, forecast, recommend, pools, prepsheet).
- `app/`: web UI (FastAPI in `app/main.py`, TypeScript in `app/web/src`, static files in `app/static`). `mcp_tools/`: a placeholder for read-only IDE agent tools, not built yet.
- `data/grid/`: GRID data (gitignored; see the data license).
- `docs/`: plan, specification and specs. `.junie/`: guidelines for coding agents.

## Setup and run

You need Python 3.11 or newer. Check with `python3 --version`: the one that comes with macOS can be 3.9, and the install then fails with an unrelated message.

```
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/uvicorn app.main:app
```

Then open http://127.0.0.1:8000. No GRID data, login or API keys are needed; without them everything runs on generated sample data, labelled as such. If you have built the local GRID store ([docs/GRID_DATA.md](docs/GRID_DATA.md)), the app uses it; set `RIFT_DATA=sample` to force sample data.

- **Draft Room** (`/`): opens on a demo Bo5 with Games 1 and 2 locked and Game 3 ready to draft. The win bar shows the model's estimate. On sample data, hover a champion during a pick to see how it would change the estimate. The "How accurate is this?" link shows the model's accuracy and calibration. Under the grid, "What to pick or ban next" lists picks that take a champion from the opponent for the rest of the series, and bans for this game, each with its evidence. Useful picks your own players can play come first.
- **Series Budget** (`/budget`): plans which champion each player uses in each remaining game, and compares two plans side by side. Plans are copies, so the live series never changes.
- **Scouting** (`/scout`): has four sections. Choose an underlined champion name in the first three, or a picked champion in the Draft Room, to open its early-game card.
  - The first shows the habits the opponent repeats (Draft DNA).
  - The second shows how they play the early game.
  - The third shows how they change in later Fearless games (Shift Map).
  - The pool forecast covers both teams. It can start from the live series' locked games. The Draft Room's "Pool forecast" button opens it that way.
- **Pools** (`/pools`): imports a CSV or `.xlsx` file, with a screen to match its columns and fix names it does not know. Pools can also be edited by hand, built from match data and exported. Changes last until the app restarts, so export to keep them.
- **Prep Sheet** (`/prep`): one page per opponent to print or save as a PDF. It puts the scouting, your pinned moves, who runs short and your chosen plan together, with the sample size behind every figure.

Draft Room keys: `/` search, `Enter` place, arrow keys move, `Alt`+`1`–`5` choose the pick's role, `Ctrl/⌘`+`Z` undo, `Ctrl/⌘`+`Shift`+`Z` redo.

Other commands:

```
.venv/bin/pytest                                              # tests; GitHub also runs them on every push to main
.venv/bin/python -m rifttessera.brief "Ember Tide" --us "Granite Owls"   # text scouting brief
cd app/web && npm install && npm run build                    # rebuild the front end after editing app/web/src
```

The front end is TypeScript in `app/web/src`, compiled to `app/static/*.js`. The compiled file is committed so the app runs without Node.

## JetBrains tools

`.junie/guidelines.md` holds the project rules for Junie and other coding agents. The JetBrains tools used, and what each one did, will be listed here before submission.

In use now: **Qodana** checks the Python code on every push to `main` and every pull request, and one problem fails the check. The rules are in [qodana.yaml](qodana.yaml), and the results are under [Actions](https://github.com/viraj-dhanushka/rift-tessera/actions/workflows/qodana.yml). It does not cover the tests or the TypeScript front end.

## Host the public demo

`RIFT_PUBLIC=1` is the mode for a public link. It always uses generated sample data, and a cookie gives each visitor a private copy of the demo, so nobody can change someone else's draft. "Start again" in the yellow bar resets it. The `Dockerfile` sets it. See [docs/DEPLOY.md](docs/DEPLOY.md).

## License and notices

The code is under the MIT license. The GRID match data is not part of this repository and has its own license.

Rift Tessera isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
