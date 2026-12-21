# Implementation Plan: kiro-crew-app

## Overview

Build `crew-app/` and its repository tests. Everything that needs Crew is left as "not checked in Crew".

## Standing rules

- Baseline: 2154 passed, 4 skipped at commit 07b40a8, from the agent's own run in this session (not recorded elsewhere).
- No change in `ghost/`, `web/`, `mcp_server/`, `plugin/`, the Dockerfile or existing tests unless a test fails because of the new folder.
- No push, no co-author line, no AWS command.

## Tasks

- [x] 1. Write `crew-app/app.json` (Requirements 1.1 to 1.10)
- [x] 2. Copy `plugin/skills/` into `crew-app/skills/` as real files (Requirements 1.6, 2.6)
- [x] 3. Write `tests/test_crew_app.py` with Properties 1 to 8 (Requirements 2, 4, 6, 7)
  - [ ]* 3.1 Property tests for paths and manifest fields
- [x] 4. Write `crew-app/README.md` (Requirement 4)
- [x] 5. Write `crew-app/DEVPOST.md` (Requirement 6)
- [x] 6. Add the "Kiro Crew app" section to `README.md` (Requirements 5.1 to 5.3)
- [x] 7. Add the usage-log entry in `docs/KIRO_USAGE.md` (Requirements 5.4, 5.5)
- [x] 8. Regenerate the ledger outputs with `scripts/kiro_ledger.py` and run `--check`
- [x] 9. Run the new tests, the full suite and `scripts/preflight_demo.sh --submit`
- [x] 10. Commit locally, no push
- [x] 11. Owner checks in Crew, done on 3 December 2026 in Kiro Crew 0.14.1: doctor run and reported (its only failure was the missing KAS engine), install, dashboard enable, and the F-001 autopsy
- [x] 12. After the Owner's report: write-up lines (Requirement 5.6) and Submission_Text (Requirement 6.6) updated
- [x] 13. Owner checks in Crew on 3 and 4 December 2026: tool and skill listing in a chat, `boundary_cases` with Crew's step record, the autopsy again with the "Try it" prompt, six read-only tools, `verify_implementation` on two rewrites, `recommend_route` and `prepare_handoff` before and after the packaging fix (61d5214), tool-call approvals; build agent: direct runs of the same calls, the listing comparison, the `kirocrew app info` manifest comparison and `kirocrew doctor`
- [ ] 14. Still not checked in Crew: `record_decision`, `generate_proof_report`, `mutation_check`, which tool each unopened chat step called, what Trust covers, a Crew screen listing the tools and skills, the command-line enable after trust
- [x] 15. Publish the app as its own repository (`git subtree split` of `crew-app/`), link it from `README.md`, `crew-app/README.md`, `crew-app/DEVPOST.md` and the write-up, and check the install from it in Crew
