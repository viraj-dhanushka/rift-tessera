# Ghost in the Macro: Kiro Crew app

This is a Kiro Crew app. It gives Crew the `ghost` MCP server (14 tools) and eight skills (`autopsy`, `getting-started`, `guardrails`, `implement-from-rules`, `record-decision`, `route-migration`, `verify-migration`, `write-rules-spec`). With them, Crew can examine an Excel workbook, write its business logic as plain-English rules traced to cells, and check a Python rewrite against the original workbook recalculated by headless LibreOffice. The tools and skills are the same ones as in the Kiro Power (`plugin/`) of the Ghost in the Macro repository.

The same files are in two places: the `crew-app/` folder of https://github.com/viraj-dhanushka/Ghost-in-the-Macro, and their own repository, https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App, made from that folder with `git subtree split`. Ghost's engine stays in the Ghost in the Macro repository; `uvx` installs it from there.

The app has no UI page, no backend process, no cron job and no install script. It runs no macro, runs no AWS command and needs no credential.

## Not in the Crew App Store

This app is not in the Crew App Store and has not been submitted to its registry. It is installed from git, from either place above. Crew labelled both installs, from the subfolder and from its own repository, with origin "local" and kept the source in its own git checkout (see the table below).

## Needs

- Kiro Crew 0.13.0 or later (the version the docs name for installing from a git URL). The checks below were run on 0.14.1.
- [`uv`](https://docs.astral.sh/uv/). The server starts with `uvx`, which downloads Ghost from GitHub on first use. The manifest declares `uv` as a required command.
- LibreOffice Calc (`soffice`). Verification uses it as the referee. Set `GHOST_SOFFICE` if `soffice` is not on the path. LibreOffice is not declared in the manifest, so Crew does not check for it.

If `kirocrew doctor` reports the KAS engine (Crew's chat engine) as missing, run `kirocrew kas install`.

## Install and enable

```
kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App.git --ref main
```

Or from the folder in the Ghost in the Macro repository:

```
kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro.git --ref main --subdirectory crew-app
```

Both install an app named `ghost-in-the-macro`. Uninstall one (`kirocrew app uninstall ghost-in-the-macro`) before installing the other; having both installed at once: not checked.

The app starts disabled. Crew refuses to enable a third-party app from the command line until you trust it. The first time, enable it in the Crew dashboard: Apps, Library, Ghost in the Macro, Enable, and trust it when Crew asks. What that trust covers, this app only or all third-party apps: not checked. After that first trust, `kirocrew app enable ghost-in-the-macro` is expected to work (not checked).

To show the manifest Crew read, and whether the app is enabled:

```
kirocrew app info ghost-in-the-macro
```

## Try it

First clone the Ghost in the Macro repository, which holds the sample workbook: `git clone https://github.com/viraj-dhanushka/Ghost-in-the-Macro.git`. Then, in a new Crew chat, ask: "Run an autopsy of `<full path to your clone>/graveyard/haunted.xlsx` and list the findings." Crew may ask you to approve a Ghost tool before it runs; answer promptly. In the Owner's first try nobody answered, and after 10 minutes Crew declined the call and that try ended with no findings. The Owner chose Trust when asked. Use the full path to `graveyard/haunted.xlsx` in that clone. The expected result is Finding F-001, with sheets Calculator and Tests and 6 formulas: free delivery uses `>50` while the discount uses `>=50`.

## What was checked

Checks marked "Owner" were run by the repository owner in Kiro Crew 0.14.1 on 3 December 2026, one on 4 December, and the install from its own repository on 4 December. Checks marked "Build agent" were run by Kiro's agent on the same Mac, outside Crew chats (directly through Ghost's `TOOLS`, or with the `kirocrew` command line). A chat's answer is the chat's own account; "Crew's step record" is a step opened in the Crew chat view. Commit hashes and paths outside this folder named below (for example bfd4cc0, 61d5214, `plugin/`, `mcp_server/`, `samples/`, `docs/` and `tests/`) are in the Ghost in the Macro repository. The copies of the crew-app commits in its own repository have other hashes, because `git subtree split` rewrites them.

| Check | Result |
|---|---|
| Manifest required fields, paths inside this folder, skill copies identical to `plugin/skills/`, MCP command identical to `plugin/mcp.json`, no `package.json`, `pyproject.toml` or `setup.py` | Run by `tests/test_crew_app.py` in the Ghost in the Macro repository; passes |
| `kirocrew doctor` | Owner, before the KAS install: its only failure was the missing KAS engine; `kirocrew kas install` then installed KAS 0.66.117. Build agent, 4 December 2026: run once, no failed check; it ended "Kiro Crew is ready!" |
| Install from the git subfolder | Installed at commit bfd4cc0. Crew shows origin "local", with the source in its own git checkout |
| Install from its own repository | Build agent, after an uninstall and a fresh install from this repository: `kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App.git --ref main` fetched commit 0849a7e and installed v0.1.0; `kirocrew app info ghost-in-the-macro` showed origin "local", the source in Crew's own git checkout, `"enabled": false`, the manifest identical to `app.json` and empty `approvedGrants`; `kirocrew app enable ghost-in-the-macro` was refused ("third-party app execution is disabled"). Owner, 4 December 2026: enabled in the dashboard, which asked to trust the app again, and the Owner did; in a new chat, the "Try it" prompt word for word gave one finding, F-001, an operator conflict on the constant 50 at Calculator!B2 (Calculator!B7 tests >= 50, Calculator!B9 tests > 50), with sheets Calculator and Tests, 6 formulas, inputs B2, B3 and B4, output B11, no VBA, external links or volatile functions, nothing it cannot convert, and no Excel-saved values. Two lines are the chat's own words, not tool fields: "At exactly 50, B7 is true and B9 is false" and "Nothing was changed". Approval, model, time and credits: not noted. Step not opened: which tool it called is not checked in Crew |
| Enable | The command-line enable was refused until the app was trusted in the dashboard. Enabled in the dashboard; `kirocrew app info ghost-in-the-macro` then showed `"enabled": true` |
| Manifest Crew read | Build agent: `kirocrew app info ghost-in-the-macro` prints the manifest Crew holds; it is identical to `app.json`. The Crew Gateway's manifest endpoint was not used (it needs a gateway token) |
| Permissions | The manifest declares none, and none were asked for at install or enable. Build agent, after the chats: `kirocrew app info` shows `approvedGrants` with empty `api` and `events`. Approving tool calls in chat is separate (next row) |
| Approving tool calls | Owner: in the first autopsy try nobody answered an approval request; after 10 minutes Crew showed "A tool needed your approval and nothing came back within 10 minutes, so I declined it on your behalf", the chat named the call as `analyze_workbook`, and that try ended with no findings (0.74 credits, 10 min 29 s). In the second try of that chat, the `boundary_cases` chat and the "Try it" chat, Crew asked for approval and the Owner chose Trust. Whether Crew asks before every call, and what Trust covers: not checked in Crew |
| Tool and skill listing (a chat asked to list them without calling a tool or reading a file) | Owner: the chat named 14 tools, each as `ghost-in-the-macro:ghost::<tool>`, and said their schemas were not loaded yet. It gave the skill total as 9, then listed eight names and corrected the total to 8. Build agent: the 14 names equal the keys of `TOOLS` in `mcp_server/server.py`; the eight equal the folders in `skills/`. This is the chat's account of what it was given; a Crew screen listing them: not checked |
| Autopsy of `graveyard/haunted.xlsx`, first chat (model auto, 38 s, 0.32 credits) | Owner: one finding, F-001, an operator conflict on `Calculator!B2` with the constant 50 (`Calculator!B7` uses `>= 50`, `Calculator!B9` uses `> 50`). Workbook facts reported: sheets Calculator and Tests, 6 formulas, inputs B2, B3 and B4, output B11, no VBA, external links, volatile functions or unsupported constructs, nothing not converted. The chat listed as not checked: no Excel-saved values in the file, and `boundary_cases` was not run. The Owner reports this matches Ghost's own `analyze_workbook` output for the same file. This was the second try in that chat; the first timed out (see "Approving tool calls"). Neither try's steps were opened (8 steps, including 1 message, in the first; 2 in the second): which tools they called is not checked in Crew |
| Autopsy, new chat, the "Try it" prompt word for word (model auto, 39 s, about 0.41 credits) | Owner: one finding, F-001, with the same cells, constant and workbook facts as the row above. Two lines are the chat's own reasoning, not tool fields: "At exactly 50, B7 is true and B9 is false" and "No decision is recorded for F-001". Crew showed "Worked through 1 step", not opened: which tool it called is not checked in Crew. Build agent: `analyze_workbook` run directly on the same file gives the same facts |
| `boundary_cases`, new chat (model auto, 29 s, 0.43 credits) | Owner: Crew's step record shows one step, `@ghost-in-the-macro:ghost/boundary_cases`, and in its output the first boundary (Calculator!B7 against Calculator!B2: 49 then 50, "at"). The chat reported four boundaries: that one; Calculator!B9 against Calculator!B2, 50 then 51 ("above"); and the condition flips B7#1 (below 49, above 50) and B9#1 (below 50, above 51) against quantity. Build agent: the tool run directly gives the same four |
| Six read-only tools, new chat | Owner: the chat's answers for `list_rules` (6 rules, with the B7 and B9 rule texts), `get_dependencies` (Calculator!B11 depends on B10, B8 and B9; no dependents), `find_inconsistencies` (F-001), `extract_vba` (0 modules), `check_against_excel_cache` ("not cross-checked against Excel") and `evaluate_original` (unit price 19.95, distance 12; quantity 50: B7 99.75, B9 5.8, B11 1084.26; quantity 51: 101.75, 0, 1098.84). Steps not opened. Build agent: the same calls run directly give the same values |
| `verify_implementation` on two rewrites, new chat | Owner: with `samples/suspects/haunted/mapping.yaml`, `tidied.py` passed false after 2 cases, first mismatch at quantity 50 (unit price 19.95, distance 12): workbook 1084.26, rewrite 1077.30, class "translation bug"; `honest.py` passed true on 309 cases (300 generated, 9 targeted), no mismatches. Steps not opened. Build agent: the same calls run directly give the same results |
| `recommend_route` and `prepare_handoff` | Owner, 3 December, before the fix: both failed in Crew (`invalid_thresholds`; "the Excel semantics table was not found in this installation"), a packaging bug fixed in commit 61d5214 (`docs/KIRO_USAGE.md`). Owner, 4 December, new chat after the fix: `recommend_route` returned "Ghost converts" with no atx command made or run; `prepare_handoff` returned "Ghost converts", `executed: false`, and wrote seven files (GHOST_CONTRACT.md, RUN.md, atx-config.yaml, excel-semantics.md, mapping.yaml, rules.md, vba/README.txt) to a new folder. Steps not opened. Build agent: the same calls run directly give the same results |
| `record_decision`, `generate_proof_report`, `mutation_check` | not checked in Crew (they write into a migration folder) |
| Command-line enable after the dashboard trust | not checked |

The skills in `skills/` are copies of `plugin/skills/` in the Ghost in the Macro repository, where a test fails if they differ.
