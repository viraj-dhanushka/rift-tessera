# Rift Tessera

Fearless Draft and macro scouting for League of Legends coaches, rebuilt from the spreadsheets they already use, with proof.

Entry for the Cloud9 x JetBrains "Sky's The Limit" Hackathon 2026, Category 2 (LoL: Macro Scouting & Draft Management).

## Layout

- `engine/`: copy of Ghost in the Macro (workbook ingest, autopsy, formula converter, LibreOffice referee, verifier, mutation check, decisions, report, MCP server, web app, tests). It is the proof layer. Run its tests from `engine/` (see `engine/README.md`).
- `rifttessera/`: new product code (series board, pool forecast, scouting, importer, prep sheet). Calls `ghost.*`; no spreadsheet logic is reimplemented.
- `app/`: web UI. `mcp_tools/`: draft tools for Junie/Air. `data/grid/`: GRID aggregates (gitignored; check the data license).
- `docs/`: plan and design. Start with `docs/PLAN.md`.
- `.kiro/`: steering and hooks (Ghost guardrails still apply).

## Setup

```
python3 -m venv .venv && .venv/bin/pip install -e engine -e .
```

LibreOffice (`soffice`, or `GHOST_SOFFICE`) is needed for the proof referee.

License: MIT.
