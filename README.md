# Rift Tessera

Fearless Draft and macro scouting for League of Legends coaches, rebuilt from the spreadsheets they already use, with proof.

Entry for the Cloud9 x JetBrains "Sky's The Limit" Hackathon 2026, Category 2 (LoL: Macro Scouting & Draft Management).

## Why the name

A tessera is a single tile in a mosaic. In a Fearless Draft series, every game locks in a set of champions, and the picture a coach needs only appears once those tiles are laid side by side: what each player has used, what is left in their pool, and what the opponent can no longer play. Rift Tessera builds that picture. Each game's picks and bans are one tile, and the series board, pool forecast and scouting map are the mosaic. "Rift" ties it to League of Legends and Summoner's Rift.

The name also fits the proof layer. The coach's old spreadsheet is rebuilt tile by tile (each formula becomes a rule), and every tile is checked against the original, so the finished board matches the sheet it replaced.

## Layout

- `engine/`: copy of Ghost in the Macro (workbook ingest, autopsy, formula converter, LibreOffice referee, verifier, mutation check, decisions, report, MCP server, web app, tests). It is the proof layer. Run its tests from `engine/` (see `engine/README.md`).
- `rifttessera/`: new product code (series board, pool forecast, scouting, importer, prep sheet). Calls `ghost.*`; no spreadsheet logic is reimplemented.
- `app/`: web UI. `mcp_tools/`: draft tools for Junie/Air. `data/grid/`: GRID aggregates (gitignored; check the data license).
- `docs/`: plan and design. Start with `docs/PLAN.md`, then `docs/FEATURES.md` for the full feature specification.
- `.kiro/`: steering and hooks (Ghost guardrails still apply).

## Setup

```
python3 -m venv .venv && .venv/bin/pip install -e engine -e .
```

LibreOffice (`soffice`, or `GHOST_SOFFICE`) is needed for the proof referee.

License: MIT.
