# Rift Tessera: guidelines for Junie and other coding agents

Read `docs/PLAN.md`, then `docs/FEATURES.md`, before starting any task. Feature IDs (F1 to F13) and requirement IDs (N1 to N8) come from `docs/FEATURES.md`.

## Product

Rift Tessera is a Fearless Draft and opponent scouting tool for League of Legends coaches. It is the entry for the Cloud9 x JetBrains "Sky's The Limit" Hackathon 2026, Category 2. Deadline: 12 Jan 2027, 11:00 PT.

It must answer two coaching questions:
1. What pick/ban tendencies repeat most often for this opponent? (F1)
2. How does the opponent's draft strategy shift in Fearless Games 3, 4 and 5? (F2)

Then it turns them into moves: the Fearless Draft Room (F3), a live win-probability bar (F4), a pool exhaustion forecast for both teams (F5), deny recommendations (F6) and a series champion budget (F7).

Insights are shown visually on screen. Agent or chat access (F13) is secondary.

## Rules

1. **No invented data.** Every number on screen comes from match data, generated sample data or a model run. A metric the data cannot support reads "not available". A check that was not run reads "not checked".
2. **Show the evidence.** Every rate shows its count and sample size ("7/10 games"), patch range and source. A rate below the minimum sample setting is marked "low sample" and is never ranked on.
3. **Predictions are estimates.** Every forecast or probability shows its seed, number of runs or model version. Never claim to predict actual picks.
4. **Deterministic.** The same inputs, seed and model version give the same output. No timestamps or unseeded randomness in computed results.
5. **Rules are data.** Fearless rule sets live in `rifttessera/series/rulesets/` with a source and effective date. A missing field stays "not set"; never apply a default silently.
6. **No feature leakage.** The win model uses only information known at the current draft step.
7. **Sample data is generated.** Sample data comes from committed scripts and is labelled "generated". Do not hand-edit sample files.
8. **GRID data stays out of git.** It lives under `data/grid/` (gitignored). Commit only aggregates the data license allows.
9. **Uploads are untrusted.** Imported spreadsheets are copied, size-limited and never executed (no macros).
10. **No secrets** in code, logs, notebooks or reports.

## Stack

- Python 3.11+, package `rifttessera`. pydantic models, pyyaml, DuckDB for match data.
- Web: FastAPI backend in `app/`, TypeScript front end.
- Tests: pytest and Hypothesis with explicit seeds, under `tests/`.
- MCP tools (F13): the `mcp` Python SDK over stdio, read-only.

## Layout

```
rifttessera/data/        GRID ingest, sample generator, DuckDB store
rifttessera/scouting/    F1, F2, F8, F9
rifttessera/series/      F3, F12 (pure functions)
rifttessera/model/       F4
rifttessera/forecast/    F5
rifttessera/recommend/   F6, F7
rifttessera/pools/       F10
rifttessera/prepsheet/   F11
app/                     web UI
mcp_tools/               F13
rifttessera/series/rulesets/  rule set data files
```

Front ends (web, MCP) contain no draft or scouting logic. They call `rifttessera.*`.

## Workflow

- Run `pytest` before reporting a task done. Property tests name the requirement they check.
- Add an entry to `docs/WORKFLOW_STORY.md` for each delegated task: what was asked, what the agent got wrong, how it was fixed. It becomes the bonus prize entry.
- Qodana checks the Python code on every push to `main`, and one problem fails it. The usual causes: a value that may be None where Qodana cannot see the check, an unused import or parameter, or a lambda or nested function that reuses an outer variable's name.
