# Ghost in the Macro

**Bring the business logic out of the spreadsheet and check it against the original.**

**Kiroween 2026, category: Resurrection.** What is resurrected: business logic that has been trapped in one Excel workbook (and its macros) for years, brought back as plain-English rules and a Python module that a person can read, review and test.

**Live:** https://gh-180dc96b077a480c8aba859ff54261f2.ecs.us-east-1.on.aws (the hosted copy will be taken down after judging)

The live site runs the build of commit bbd4559 (deployed and checked on 2026-12-04 with `scripts/preflight_demo.sh` and one haunted-sample run in a browser), so its `/kiro` page shows the same counts as the table below (10 specs, 76 correctness properties). The screenshot is from a local run of an earlier commit, 3e5e510 (2026-11-26); the web templates and styles changed after it, including the animated Halloween background, and whether the verdict card looks different now is not checked.

```mermaid
flowchart LR
  W[Workbook .xlsx / .xlsm] --> A[Autopsy: roles, thresholds, findings]
  A --> R[Rules: plain-English EARS text, traced to cells]
  R --> C[Code: pure-function Python module]
  W -. recalculated by LibreOffice .-> F[Referee]
  C --> V[Verifier: property-based tests, fixed seed]
  F --> V
  V --> P[Proof report: pass, or a counterexample]
```

![The verdict card for the haunted discount calculator, Intended mode with Decision D-001: passed, one expected difference at quantity 50, the workbook says 6.0 and the new code says 0](docs/img/verdict-card.png)

*The verdict card from a real run of the bundled "haunted discount calculator" (made by `scripts/make_verdict_screenshot.py`, nothing typed in). Free delivery uses `>50` while the discount uses `>=50`; the autopsy raised Finding F-001, the Decision D-001 "bulk means 50 or more" was recorded, and the one remaining difference is shown as expected. A pass means "no unexplained difference found on 311 cases" against LibreOffice's recalculation of the workbook. It is not checked in Excel.*

## Built with Kiro

This repository was built with Kiro [specs](.kiro/specs/), [agent hooks](.kiro/hooks/), [steering files](.kiro/steering/), an [MCP server](mcp_server/), [Power skills](plugin/skills/), [custom agents](.kiro/agents/) and [property tests](tests/); the counts below come from those folders.

<!-- kiro-table:begin -->
| What | Count | Counted from |
|---|---|---|
| Kiro specs | 10 | `.kiro/specs/*/.config.kiro` |
| Spec folders that are not specs | 1 | `.kiro/specs` |
| Requirements headings | 101 | `.kiro/specs/*/requirements.md` |
| Correctness properties written in design.md | 76 | `.kiro/specs/*/design.md` |
| Spec tasks done | 319 | `.kiro/specs/*/tasks.md` |
| Spec tasks open | 34 | `.kiro/specs/*/tasks.md` |
| Steering files | 6 | `.kiro/steering/*.md` |
| Hooks | 6 | `.kiro/hooks/*.json` |
| Custom agents | 4 | `.kiro/agents/*.json` |
| MCP tools | 14 | `mcp_server/server.py (TOOLS)` |
| Power skills | 8 | `plugin/skills/*/SKILL.md` |
| Test files that use Hypothesis | 33 | `tests/**/*.py` |
| Property ledger rows | 76 | `docs/KIRO_PROPERTY_LEDGER.md` |
<!-- kiro-table:end -->

The story behind these numbers, with what was not used or not verified, is in [`docs/KIRO_STORY.md`](docs/KIRO_STORY.md); the property-by-property table is [`docs/KIRO_PROPERTY_LEDGER.md`](docs/KIRO_PROPERTY_LEDGER.md); the web app serves the same counts at `/kiro` (the live copy runs the build of commit bbd4559).

## What it does

Ghost takes the business logic trapped in one Excel workbook (formulas first, VBA read statically) and produces three things:

1. Plain-English business rules (EARS style), each traced to a source cell.
2. A pure-function Python module (`logic.py` with `compute(inputs) -> outputs`) and a web UI around it.
3. A proof report. The new module is run against the original workbook recalculated by headless LibreOffice (the "Referee"), using property-based tests with a fixed seed.

When the new code and the workbook disagree, the workbook may be the one that is wrong. A human records a Decision (`decisions.yaml`) and Ghost checks the migration in two modes: Faithful (reproduce the workbook, quirks included) and Intended (apply the Decisions).

## Try it

The web app has no login, makes no LLM calls and needs no API keys. Pick a bundled sample, review the autopsy, confirm the inputs, and run the verification.

## Quick start

You need Python 3.11 or newer and LibreOffice Calc. LibreOffice is the Referee; without it the verifier cannot run.

### 1. Install LibreOffice

- **macOS:** install LibreOffice and put `LibreOffice.app` in `/Applications` or `~/Applications`. Ghost finds `Contents/MacOS/soffice` in either place. If it lives elsewhere, set `GHOST_SOFFICE=/path/to/soffice`.
- **Debian or Ubuntu:**
  ```
  sudo apt-get update
  sudo apt-get install -y libreoffice-calc-nogui libreoffice-script-provider-python
  ```
  Ghost looks in `/usr/bin/soffice`, `/usr/lib/libreoffice/program/soffice` and `/opt/libreoffice*/program/soffice`. Otherwise set `GHOST_SOFFICE`.

If the Referee cannot be found, the error names every path that was searched.

### 2. Create the virtual environment

From the repository root:

```
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python -m ghost.cli --help
```

The last command should list the twelve subcommands `autopsy`, `rules`, `convert`, `verify`, `report`, `decide`, `mutate`, `route`, `challenge`, `handoff`, `receipt` and `demo`.

### 3. Run the CLI demo

```
scripts/demo.sh            # writes to demo-out/
scripts/demo.sh /tmp/out   # or pick a folder
```

This generates the sample workbooks with the committed scripts in `samples/`, then runs the whole flow on sample (a), the discount calculator, and sample (b), the "haunted" discount calculator. It prints, for the haunted sample:

- Finding F-001: free delivery compares the quantity with `>` 50 while the discount uses `>=` 50.
- Faithful mode passes (300 generated + 11 targeted cases, 200 distinct, 0 mismatches).
- After Decision D-001 ("bulk means 50 or more") Intended mode passes on the same cases, with one difference expected by the Decision and the minimal example at quantity = 50.

Proof reports are written to `demo-out/<sample>/reports/<mode>/proof-report.html`. Open them in a browser.

Each step is also available on its own, for example:

```
.venv/bin/python -m ghost.cli autopsy path/to/workbook.xlsx
.venv/bin/python -m ghost.cli rules   path/to/workbook.xlsx --migration .kiro/specs/my-migration
.venv/bin/python -m ghost.cli convert path/to/workbook.xlsx --migration .kiro/specs/my-migration
.venv/bin/python -m ghost.cli verify  .kiro/specs/my-migration --mode both
.venv/bin/python -m ghost.cli decide  .kiro/specs/my-migration --finding F-001 \
    --behaviour "bulk means 50 or more" --reason "..." --author you \
    --set-operator Calculator!B9 '>' '>='
```

The twelve subcommands. There is no `ghost` executable (only `ghost-mcp` is installed): run them as `.venv/bin/python -m ghost.cli <command>`, and read `ghost <command>` in the running text below as that.

| Command | What it does |
|---|---|
| `autopsy` | analyse a workbook (read-only) |
| `rules` | write `rules.md`, `traceability.yaml`, `findings.yaml` |
| `convert` | write `mapping.yaml` and `logic.py` |
| `verify` | verify `logic.py` against the Referee and write proof reports |
| `report` | regenerate proof reports for a migration |
| `decide` | record a human Decision |
| `mutate` | mutation self-check of the verifier; adds the score to the report |
| `route` | recommend a migration route (dry run only); measures a workbook over the limits without loading it |
| `challenge` | check someone else's `compute()` against the workbook (Faithful mode) |
| `handoff` | write a hand-off kit for AWS Transform custom (runs nothing, calls no AWS service) |
| `receipt` | referee the code that came back from AWS Transform and write `transform-receipt.json` |
| `demo` | run the full flow on samples (a) and (b) |

Run `.venv/bin/python -m ghost.cli <command> --help` for every option. Macros are never run unless you pass `--trust-macros` to `verify` for a local file you trust.

### 4. Run the tests

```
.venv/bin/python -m pytest -q
```

Most tests need LibreOffice (they start the Referee). Tests that need something missing skip with a message.

```
.venv/bin/python -m pytest -q -m golden        # golden semantics tests (tests/golden/), one per in-scope row of the Excel semantics table
.venv/bin/python -m pytest -q -m "not slow"    # everything except the 500-case performance test (about a minute)
.venv/bin/python -m pytest -q tests/test_excel_saved_fixtures.py   # skips with a message while tests/fixtures/excel-saved/ is empty
```

The formula-fuzzing property test (Hypothesis, fixed seed) and the CLI end-to-end test (runs `scripts/demo.sh` into a temp folder) are part of the normal run.

### Kiro hooks

There are six hooks in `.kiro/hooks/`. Four run `scripts/ghost-py scripts/ghost_hook.py <name>` (autopsy on a new file in `graveyard/`, golden tests on a converter save, re-verify on a `logic.py` save, regenerate the report on a decision). One is an agent hook (`review-findings-on-create`, a prompt on a new `findings.yaml`). One is a PreToolUse guard (`guard-atx-aws`, `scripts/ghost_guard.py`) that blocks a shell command naming `atx` or `aws` as a program unless the Owner approved the session; it stops accidents, not a determined agent, and one approval covers every `atx` or `aws` command, read-only included. In the hooks that run `ghost_hook.py`, `scripts/ghost-py` runs `.venv/bin/python` from the repository root whatever the caller's working directory or `PATH`, so create the venv first (step 2). Run one by hand to check it, for example `scripts/ghost-py scripts/ghost_hook.py golden`.

## Use it on your own workbook

From a fresh clone, with the install steps above done, these commands work on a copy of your workbook (the file is read, never changed). Replace `mine.xlsx` and `my-migration` with your own names.

```
.venv/bin/python -m ghost.cli autopsy mine.xlsx
.venv/bin/python -m ghost.cli rules   mine.xlsx --migration my-migration
.venv/bin/python -m ghost.cli convert mine.xlsx --migration my-migration
.venv/bin/python -m ghost.cli verify  my-migration --mode faithful
```

`autopsy` lists the sheets, formulas, guessed inputs and outputs, and any Finding. `rules` writes `rules.md`, `traceability.yaml` and `findings.yaml`. `convert` writes `mapping.yaml` and `logic.py`. `verify` compares `logic.py` with the workbook recalculated by LibreOffice and writes a proof report (`my-migration/proof-report.html`). If a Finding is raised, record your answer with `decide` (see above) and verify again with `--mode both`. This sequence was run on a copy of the haunted sample outside the repository.

Not supported:
- Worksheet functions outside the 18 Ghost converts. They are listed as "not converted" with the cell and the reason.
- Volatile or external constructs (`NOW`, `TODAY`, `RAND`, `OFFSET`, `INDIRECT`, external links). They are left out of the comparison.
- Converting VBA to Python. VBA is read statically and never run unless you pass `--trust-macros` on a file you trust.
- Files over 5 MB, 20,000 formulas or 200,000 cells. Use the route command for those: `.venv/bin/python -m ghost.cli route mine.xlsx`.
- Checking against Excel itself. The Referee is LibreOffice; a pass means a match with LibreOffice on the cases that were run.

To add a sample, a suspect or a test, see [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Run the web app locally

```
.venv/bin/python -m uvicorn web.app:app --port 8080
```

Open http://127.0.0.1:8080. `GET /healthz` returns `{"status":"ok","referee":{"available":true}}` when LibreOffice was found. The bundled samples are generated by the scripts in `samples/` and are used through two routes: `POST /sample/{id}` starts a sample (it builds the workbook and loads it into your session) and `GET /sample/{id}/workbook` downloads it (the Docker build writes the first three to `samples/`).

### What the proof report shows

Everything in the report comes from engine output. A check that did not run is written as "not checked".

- **Cases:** generated cases, targeted cases (boundary and flip probes) and distinct cases, for example "300 generated + 11 targeted, 200 distinct". Many generated cases can repeat, so the distinct count is the honest one.
- **Tested domains:** for each input, its type, minimum, maximum and decimal places. A pass only covers those domains. The domain includes the workbook's own sample value when that is above the default cap, and targeted cases stay inside it.
- **Boundaries:** for each threshold, a change-point bracket shown as "below → above" (the two input values on either side of the flip, found by probing every `IF` condition), the threshold constant or "calculated", and the exact hits, where an input value equals the threshold. An exact hit is listed only when the compared values confirm it, together with the other input values needed to reach it. Notes say when only a bracket was found.
- **Mutation self-check:** the share of injected bugs the verifier caught. A surviving mutant is worded "no difference found on N distinct cases" with the tested domain. That does not mean the mutant is equivalent to the original. Ghost aims cases at changing which row `MAX`, `MIN` or `MATCH` picks, and when survivors remain on rows that never win on any tested input, the report says so.
- **Not converted:** cells Ghost could not convert are listed with the cell and the reason.
- **Excel errors** appear in reports as their text (`#VALUE!`). If a job fails while writing the report, the page says "The report could not be written".
- **Excel cross-check:** "not cross-checked against Excel" unless the workbook has Excel-saved values.
- **Both modes:** when Faithful and Intended both ran, the job page links the Faithful report as well (`/run/<job id>/report.html?mode=faithful`).

**One verification at a time per session.** A session can have at most one queued or running verification job. If you press "Verify" again while one is active, the server answers `429 Too Many Requests` with the message "This session already has a verification queued or running. Wait for it to finish, then start a new run." The page shows that message above the job that is still in progress. The second request is refused, not queued, and the running job is untouched. Once the job has finished (passed, failed or timed out) you can start a new run. `GHOST_MAX_JOBS` still limits how many jobs from different sessions run at once.

## Run with Docker

The image is based on `debian:bookworm-slim` and installs `libreoffice-calc-nogui` and `libreoffice-script-provider-python`. Give the container at least 1 GB of RAM.

```
docker build -t ghost-in-the-macro .
docker run --rm -p 8080:8080 ghost-in-the-macro
```

Open http://127.0.0.1:8080.

Environment variables (all optional):

| Variable | Default | Meaning |
|---|---|---|
| `GHOST_SOFFICE` | found automatically; `/usr/bin/soffice` in the image | Path to the `soffice` executable |
| `GHOST_MAX_JOBS` | `2` | Verification jobs that run at once; extra jobs wait in a queue |
| `GHOST_MUTATION_CASES` | `100` | Cases per mutant for the web mutation self-check; `0` turns the check off (reported as "not checked") |
| `GHOST_SESSION_SECRET` | random per process | Secret that signs the session cookie. Set it if you run more than one process or want sessions to survive a restart |
| `GHOST_COOKIE_SECURE` | off | Set to `1` to mark the session cookie `Secure` (use behind HTTPS) |
| `GHOST_SESSION_IDLE_S` | `1800` | Seconds of inactivity before a session and its files are deleted |
| `PORT` | `8080` in the image | Port the container listens on |

Example:

```
docker run --rm -p 8080:8080 -e GHOST_MAX_JOBS=1 -e GHOST_COOKIE_SECURE=1 \
  -e GHOST_SESSION_SECRET="$(openssl rand -hex 32)" ghost-in-the-macro
```

### Deploy

`scripts/deploy_ecs_express.sh` and `docs/DEPLOY_ECS_EXPRESS.md` deploy the image to Amazon ECS Express Mode. Read the guide first: it lists the IAM permissions and roles and what each command creates. Use `scripts/deploy_ecs_express.sh --dry-run` to print every command without running anything.

## Check someone else's rewrite: `ghost challenge`

```
.venv/bin/python -m ghost.cli challenge workbook.xlsx --code candidate.py [--mapping mapping.yaml] [--out DIR]
```

The workbook, recalculated by LibreOffice, referees a `compute(inputs) -> dict` that someone else wrote (a person, or an AI agent). The command runs in Faithful mode and prints the cases tried, the seed, the LibreOffice version and either "no difference found on N cases" or one counterexample with the rule it belongs to. Exit 0: no difference found. Exit 1: a difference found (a `compute()` that raises counts as a difference, shown with the failing input and the exception). Exit 2: anything else (unreadable candidate, a candidate that raises at import or calls `exit`, a result with a missing or `None` output, missing file, Referee unavailable), with one line saying why. There is no sandbox: the command defends against a careless candidate, not a hostile one.

- `ghost challenge` runs the candidate's code on this machine, with your permissions. A candidate that loops will hang it. Do not challenge code you do not trust.
- Without `--mapping` the input and output names are derived from the workbook, and the command says they were not confirmed by a person.
- Without `--out` the migration folder is temporary. With `--out DIR` (new or empty) the folder and the proof report are kept.
- It is a command-line tool only: the web app and the MCP server do not offer it. Macros stay off. Generated Ghost code is refused, because the verifier would regenerate it.

## Large workbooks and the AWS Transform hand-off
Nothing has been run against AWS Transform: no `atx` command and no AWS Transform call was made (the only AWS use is the Owner's ECS deployment of the web app).


AWS Transform custom migrates VBA code. Its documentation says nothing about worksheet formulas, cell counts or workbook size, so Ghost asks it to migrate the VBA only and never says it converts formulas. The kit does restate the formulas, though: rules.md restates the worksheet formulas in English so the agent can meet the contract, and it is uploaded with the rest. The workbook file and its cell values are not in the kit. Two kinds of "large" are kept apart:

- **Large in VBA:** the VBA goes to AWS Transform custom. `ghost handoff` prepares the kit; `ghost challenge` and `ghost receipt` referee the formula-fed outputs of the Python that comes back.
- **Large in cells or formulas** (over 5 MB, 200,000 cells or 20,000 formulas): Ghost does not load or convert the workbook. The route command (`.venv/bin/python -m ghost.cli route <file>`) measures it by streaming the sheet XML and answers with a route, the measured sizes, the reasons, and what happens to each part (VBA, formulas). A number that could not be counted is shown as "not counted" or "at least N", never guessed. A file under 5 MB over the cell or formula limit gets a route card in the web app where the error text was. A file over 5 MB cannot be uploaded to the public demo ("too large for the public demo; run Ghost locally"); the upload cap is unchanged.

```
.venv/bin/python -m ghost.cli route big.xlsx                       # route and sizes; the workbook is not loaded if it is over a limit
.venv/bin/python -m ghost.cli handoff discount_vba.xlsm --out kit  # writes the kit; runs nothing, calls no AWS service
.venv/bin/python -m ghost.cli challenge wb.xlsx --code kit/logic.py --mapping kit/mapping.yaml --out result
.venv/bin/python -m ghost.cli receipt wb.xlsx --kit kit --definition AWS/vba-to-python-migration --log <path> --out receipt
```

The kit holds `vba/` (each module as text, read statically), `GHOST_CONTRACT.md`, `mapping.yaml`, `rules.md`, `excel-semantics.md`, `atx-config.yaml` (the `-g` file) and `RUN.md`, which starts with a warning to review `vba/`, `rules.md` and `mapping.yaml` for passwords, connection strings and file paths and states AWS's documented position on using content for service improvement. The suggested `atx` command is labelled "suggested command, not run", and its `-p` is always the kit folder. **Nothing has been run against AWS**: no `atx` command and no AWS call was made while building this; the facts and their sources are in `docs/AWS_TRANSFORM_FACTS.md` (the AWS Transform Kiro Power is documented by AWS and was not installed or tested with Ghost; the failure line `Execution was not successful` comes from that power's steering, is not in the AWS user guide, and was not observed by Ghost). A non-interactive `atx` run exits 0 even when the transformation failed, so the exit code is never read as a result.

`ghost receipt` runs `ghost challenge` in a separate process group with an absolute `--out` under the receipt's own folder, from a working directory it owns, under a timeout. It reads the exit code and the proof report only, never the candidate's printed output. It records a pass only when the exit code is 0, the report exists, its `passed` is true, `cases_tested` is above 0, the seed is the expected one, the mode is faithful and the report names a LibreOffice version; exit 0 with no report is an error. It also re-derives the mapping as `ghost handoff` does and records the mapping's hash and its name-to-cell pairs; if the kit's `mapping.yaml` differs from the derived one the result is an error, not a pass. The definition name and the log path are recorded as "stated by the owner, not verified by Ghost". The candidate runs in the verifier's own process, so the result holds for code that is not trying to defeat the check. A timeout stops the challenge's process group; LibreOffice runs in its own session and may be left running.

**What a pass covers:** The check covers only outputs calculated by worksheet formulas. Values produced by the VBA itself are not refereed, so a pass says nothing about the migrated VBA.

**Known limits of `ghost challenge` and `ghost receipt`:** no sandbox; a candidate must be one self-contained file; recorded Decisions are not consulted; the Referee is LibreOffice, nothing is checked in Excel; the mapping is derived from the workbook unless you give one, and a derived mapping is not confirmed by a person. **VBA-fed outputs are "not verifiable by the Referee":** On Ghost's generated macro sample a cell that calls a VBA function reads #MACRO? with macros off and with macros trusted. The cause was not found, an Excel-saved workbook was not tried, and listing the procedures works with macros off too. `ghost challenge` has no `--trust-macros`: it refuses an output fed by a VBA function with exit 2.

## Use the Kiro Power

The `plugin/` folder is a Kiro Power: `plugin.json`, `mcp.json` (an MCP server over stdio, started with `uvx --from git+https://github.com/viraj-dhanushka/Ghost-in-the-Macro ghost-mcp`) and eight skills in `plugin/skills/`: `getting-started` (onboarding), `autopsy`, `write-rules-spec`, `implement-from-rules`, `verify-migration`, `record-decision`, `route-migration` and `guardrails` (which carries copies of the two steering files in its `references/` folder). There is no `POWER.md` and no `plugin/steering/`; the Power follows the documented `plugin.json` format.

Status in Kiro: there are six hooks. Four of the five file hooks were seen to fire in the Kiro IDE (shown by side effects, 2026-11-25); the agent-action file hook was not checked. The sixth, the PreToolUse guard, blocked the agent's own shell commands twice in this IDE; a real `atx` or `aws` block was not tried. The workspace MCP server `ghost` (`.kiro/settings/mcp.json`) was observed Connected with 13 tools in the Kiro MCP panel by the Owner on 2026-11-25 (checklist row). The Power was installed from the Kiro Powers panel on 2026-11-29: the Installed list showed it and its eight skills, and Kiro called `analyze_workbook` through the Power's own tool id and got F-001 on the haunted workbook. The Power starts Ghost with the same uvx command as the Crew app, so before commit 61d5214 its `recommend_route` and `prepare_handoff` could not work either (see the Crew app section); the Power after the fix: not checked. The tool list in the Power's detail view or the MCP panel is not checked. The four agents and the `review-findings-on-create` hook are not checked in Kiro; `docs/KIRO_OWNER_CHECKLIST.md` lists the steps, and a row stays empty until the Owner records an observed result.

In this path an AI agent in Kiro writes `logic.py` from the rules spec, and the same verifier that checks the web app's transpiler output checks it against the Referee.

Prerequisites on the machine that runs Kiro:

- LibreOffice Calc (the Referee). On macOS install it to `/Applications/LibreOffice.app`; set `GHOST_SOFFICE` if `soffice` is somewhere else. On Debian use `libreoffice-calc-nogui` and `libreoffice-script-provider-python`.
- [`uv`](https://docs.astral.sh/uv/) (provides `uvx`). The Power starts the server with `uvx --from git+https://github.com/viraj-dhanushka/Ghost-in-the-Macro ghost-mcp`. `uvx` downloads Python 3.11+ and Ghost's dependencies by itself, so no `python` command, virtual environment or working directory is needed. The first start takes a minute.

1. Install `uv` and LibreOffice (above).
2. Install the Power in Kiro from the GitHub URL (`docs/KIRO_OWNER_CHECKLIST.md` lists what to check). To run from a local checkout instead, change `args` in `plugin/mcp.json` to `["--from", "/path/to/Ghost-in-the-Macro", "ghost-mcp"]`.
3. Ask the agent to migrate a workbook. The skills guide it: autopsy, write the rules, implement `compute(inputs)`, verify, and record a Decision when the workbook contradicts itself.

The agent must not change behaviour without a recorded Decision (see the `guardrails` skill).

The `.kiro/` folder (steering, hooks, specs, agents) is committed to this repository on purpose and is not ignored by `.gitignore`. `docs/KIRO_USAGE.md` logs how Kiro was used.

## Kiro Crew app

The folder [`crew-app/`](https://github.com/viraj-dhanushka/Ghost-in-the-Macro/tree/main/crew-app) is a Kiro Crew app: the `ghost` MCP server (14 tools) and the eight skills of the Power, with no UI page, backend process or cron job. It is installed from the git subfolder and is not in the Crew App Store:

```
kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro.git --ref main --subdirectory crew-app
```

The same files are also published as their own repository, [Ghost-in-the-Macro-Crew-App](https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App), made from `crew-app/` with `git subtree split`. To install from it: `kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App.git --ref main`. Installed from that repository on 4 December 2026, the "Try it" autopsy in a new Crew chat reported Finding F-001.

The app starts disabled. Crew refused the command-line enable, and enabling it in the dashboard (Apps, Library, Ghost in the Macro, Enable) worked. Command-line enable after that: not checked. `crew-app/README.md` has the details and what it needs (Kiro Crew 0.13.0 or later, `uv`, LibreOffice).

Checked by the owner in Kiro Crew 0.14.1 on 3 December 2026 (one re-check on 4 December): installed from the git subfolder and enabled in the dashboard. In Crew chats, 11 of the 14 tools gave answers that match the same calls run directly outside Crew, among them the autopsy prompt in `crew-app/README.md` (Finding F-001), `boundary_cases` (Crew's step record names `@ghost-in-the-macro:ghost/boundary_cases`) and `verify_implementation`, which caught the "tidied" rewrite at quantity 50 and passed the honest one on 309 cases. A chat also listed the 14 tools and 8 skills (its own account). These checks found a packaging bug: `recommend_route` and `prepare_handoff` failed in any uvx install until commit 61d5214, and worked in Crew after it. Crew asked for approval before running a Ghost tool; one request left for 10 minutes was declined. Not checked in Crew: `record_decision`, `generate_proof_report` and `mutation_check`, which tools the other chats' steps called (only the `boundary_cases` step was opened), what Trust covers, and the command-line enable after trust. The repository tests check the manifest, the paths, the skill copies and the MCP command.

## Excel-saved test files

Ghost can only say "checked against Excel" when a workbook carries values that Excel itself calculated and saved. Files written by openpyxl or LibreOffice have no such values, and the report then says "not cross-checked against Excel" instead of "pass".

To make a fixture without desktop Excel:

1. Generate a sample, for example `.venv/bin/python -m samples.make_haunted`.
2. Upload it to Excel for the web (office.com), make a tiny edit and undo it so Excel recalculates and saves, then File > Create a Copy > Download a Copy.
3. Put the `.xlsx` in `tests/fixtures/excel-saved/` (see the README there). The `.gitignore` already lets files in `tests/fixtures/` through.
4. Run `.venv/bin/python -m pytest -q tests/test_excel_saved_fixtures.py`. The folder is empty until someone adds files, and the test skips with a message naming it.

The cross-check reads the saved values with openpyxl (`data_only=True`) and compares them with the Referee.

## Safety

- **Macros never run from uploads.** The web app opens every upload with macros off (`NEVER_EXECUTE`) and reads VBA statically with oletools. Macros are only enabled for a bundled sample, or for a local file when you pass `--trust-macros` on the command line.
- The uploaded file is copied. The original is never modified.
- XML is parsed with defusedxml, and a zip-bomb guard limits the total uncompressed size (200 MB).
- The Referee listens on 127.0.0.1 only, one process per job.
- Each browser session gets its own folder, deleted after the idle timeout. There are no accounts.
- No API keys, tokens or credentials belong in this repository or in generated reports.

## Limits, stated honestly

- Upload limits: 5 MB per file, 20,000 formulas, 200,000 cells (`MAX_CELLS`) and 2,000,000 XML start tags in all parts of the file (`MAX_XML_ELEMENTS`, "Workbook has too many XML elements; rejected."), both counted while streaming the XML, before the workbook is loaded, and checked against the processing deadline every 20,000 tags; the upload is not accepted: a file under 5 MB over the cell or formula limit gets a route card, a file over 5 MB gets "too large for the public demo; run Ghost locally", and locally the route command measures any size), and a processing timeout (60 s by default). Only `.xlsx` and `.xlsm` are accepted. The uncompressed size is capped at 200 MB. A workbook with very heavy rich text can exceed the XML element cap inside the cell limit. The formulas together may read at most 2,000,000 cells (10 times the cell limit, counting every cell each formula reads): a running total down about 2,000 rows or more (`=SUM(A$1:A2000)` and so on) is refused with "Workbook formulas read too many cells in total; rejected." A 1,000-row running total loads. Files with more than 200,000 rows, or more than 20,000 columns, validations, formats or names, are refused as well. A session may have one queued or running verification at a time (a second gets 429), and `GHOST_MAX_JOBS` caps jobs across sessions.
- Named ranges that point at one cell or one rectangular range are converted, and rule text uses the name. Names defined by `OFFSET`, `INDIRECT` or other dynamic formulas are listed as "not converted" with the cell and reason.
- Volatile or external constructs (`NOW`, `TODAY`, `RAND`, `RANDBETWEEN`, `OFFSET`, `INDIRECT`, external links) are reported as "not verifiable as-is" and left out of the comparison.
- Anything Ghost cannot convert is listed as "not converted" with the cell and the reason. It does not guess.
- Comparison tolerance: absolute 1e-6 for numbers, exact for strings, Excel errors compared by error type.
- The live site's Referee is LibreOffice 7.4.7.2 (Debian bookworm's package in the Docker image); local runs on the development Mac used LibreOffice 26.8. Results can differ between the two where the steering file says so.
- **LibreOffice is not Excel.** The Referee is LibreOffice, so a pass means "matches LibreOffice", and matches Excel only where the two agree. They differ on seven known cases (R-24): `0^0`, `(-8)^(1/3)`, `MATCH("2",numbers,0)`, `MATCH(TRUE,numbers,0)`, `TRUE>1`, `SUM("5",1)` and `TRUE&""`. Ghost's generated code follows Excel in these, so a workbook that relies on one shows a false mismatch. The table in `.kiro/steering/excel-semantics.md` lists each result; the Excel column there is documented behaviour, not measured. Those cases are left out of golden tests and formula fuzzing, and `tests/test_referee_libreoffice_differences.py` pins today's LibreOffice results so an upgrade is noticed.
- Very large or small numbers converted to text (`&""`) use scientific notation as Excel does ("1E+20"). LibreOffice writes "1E+020"; the verifier treats scientific strings of the same value as equal (R-08).
- `INDEX` with a 0 row or column uses implicit intersection the way the Referee does: in a single-cell formula it returns the element on the formula's own row or column, or `#VALUE!` outside the range's span. Excel 365 spills the whole row or column instead, and Excel's result was not checked. An `INDEX` that can select a whole row or column and is passed through `IF`, `IFERROR` or `CHOOSE` into an aggregate is "not converted". The rules and measurements are in `.kiro/steering/excel-semantics.md` ("INDEX with a 0 row or column"). The live site runs LibreOffice 7.4.7; a current macOS install is newer, so edge cases can differ between the two Referees.
- Two differences were found and not fixed (details in the same steering file): an `INDEX` past the end of its range gives `#REF!` on LibreOffice 26.8.3 but `#VALUE!` on 7.4.7.2 (the live version), and Ghost gives `#REF!`; and `SUM(IF(TRUE,N5))` with text in N5 gives 0 on the Referee but `#VALUE!` in Ghost. Excel was not checked for either.
- Outputs that are "not converted" or "not verifiable" are not offered as outputs in the web app. If you choose one explicitly, the request is rejected with the cell and the reason.
- Worksheet `ROUND` is half away from zero on 15 significant digits. Its behaviour on numbers with more than 15 significant digits has not been checked against Excel. Unverified example: `=ROUND(123456789012345.67,1)` gives `123456789012345.7` in the Referee (LibreOffice 26.8.3.1 and 7.4.7.2) and `123456789012346.0` in Ghost's generated code. The owner will confirm Excel's result in Excel for the web; until then, treat a match or mismatch on such values as unverified (see `.kiro/steering/excel-semantics.md`).
- The mutation self-check, which injects bugs to see whether the verifier notices, runs on request with `ghost mutate` or `ghost verify --mutation-cases N`, and in the web app with `GHOST_MUTATION_CASES` cases per mutant. When it did not run, the report says "not checked".
- VBA is read statically. Conversion of VBA to Python is a stretch goal; portfolios with a lot of VBA are routed to AWS Transform custom by the route command (dry run only, nothing is executed).
- A known-issues list from the latest review is in `docs/TEST_REPORT_2026-11-24.md`.

## About the feasibility test bench

Before the spec was written, the feasibility of the approach (LibreOffice as a recalculation oracle, formula fuzzing against it) was tested with a separate test bench. That test bench was built outside this repository and is not included here. Nothing in the repository depends on it. The tests that ship in `tests/` are the ones this repository runs.

## Repository layout

- `ghost/`: the engine (ingest, autopsy, rules, referee, converter, verifier, mutation, report, decisions, router) and the `ghost` CLI.
- `web/`: the FastAPI app (templates, static files, jobs, sessions).
- `mcp_server/`: the MCP server used by the Power.
- `plugin/`: the Kiro Power (manifest, MCP config, skills).
- `crew-app/`: the Kiro Crew app (manifest, skill copies, README); installed from the git subfolder.
- `samples/`: scripts that generate the sample workbooks (they are not committed as files).
- `scripts/`: `demo.sh`, `ghost-py` (runs the venv's Python for hooks), `ghost_hook.py` and the ECS deploy script.
- `.kiro/`: steering, hooks, specs and agents.
- `docs/`: deploy guide, Kiro usage log, test report.

## License

MIT, see `LICENSE`.
