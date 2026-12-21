# Wraithboard plan

Deadline: 12 Jan 2027, 11:00 PT. Judged on JetBrains tool use, design, problem solved, originality, clarity of demo. Needs: public MIT repo, working demo, write-up naming JetBrains tools, video <= 3 min. Bonus: "Best AI-Powered Workflow Story".

Angle: take a staff's existing prep workbook, turn it into a live Fearless draft and scouting system, and prove it matches the original sheet (LibreOffice referee). Other entries are plain Fearless trackers.

## Features
1. Prep workbook import (ghost.ingest, autopsy, findings)
2. Formula-to-engine conversion of the coach's scoring formulas (ghost.converter)
3. Proof the new scorer matches the sheet (ghost.referee, verifier, report)
4. Coach Decisions on contradictory thresholds (ghost.decisions, Intended mode)
5. Fearless Series Board, Hard and Soft Fearless, Bo3/Bo5, per-player remaining pools, rules as EARS
6. Pool Exhaustion Forecast (which game a player's pool runs thin)
7. Macro Scouting Report from GRID aggregates, sample sizes shown (optional data)
8. Draft mutation stress test (ghost.mutation)
9. MCP draft tools for Junie/Air
10. Printable prep sheet, every number traced to source

## JetBrains tools
PyCharm Pro (core, pytest, debugger), DataSpell (GRID exploration), DataGrip (DuckDB/SQLite), WebStorm (front end), Junie + Air via ACP (parallel agents), Qodana (CI quality gate), MCP in Junie, optional Kotlin/Compose desktop overlay.

## Schedule
W1 repo, sample haunted draft workbook, import/autopsy/convert. W2 series board, decisions. W3 GRID aggregates, scouting, forecast. W4 proof report, mutation, MCP, prep sheet. W5 deploy, Qodana, write-up, video, workflow story. W6 buffer.

## Demo (3 min)
Upload messy prep workbook, autopsy flags contradiction, coach rules, Bo5 board with forecast warning, proof report matches sheet, ask Junie "who is left on our mid pool after Game 2?".

## Open decisions
GRID use and data license; Kotlin overlay yes/no; Hard vs Soft Fearless scope.
