# Ghost in the Macro: Devpost write-up

**Kiroween 2026, category: Resurrection.** Live: https://gh-180dc96b077a480c8aba859ff54261f2.ecs.us-east-1.on.aws (taken down after judging).

## The problem

Many companies run a business rule that nobody can read any more. It lives in an Excel workbook: a discount threshold in one cell, a delivery rule in another, a macro that rounds the points. The person who wrote it has left. When someone rewrites it in code, nobody can say whether the rewrite agrees with the workbook, and sometimes the workbook disagrees with itself.

## Who has it

People who own one such workbook, in finance, sales operations, logistics or engineering, and who are not a large enterprise with a VBA portfolio to migrate. I had in mind the analyst or developer who inherits a pricing, commission or planning workbook and is asked to move it into a system, without being able to say which of its quirks are rules and which are mistakes.

The demand is real and recent. Public job posts on Freelancer.com in 2026 ask for exactly this, each from someone with a single workbook (read 28 November 2026; all are now closed):

- A team that runs payroll from one detailed Excel template wants it turned into a web app, and will not accept it until every calculation matches the original sheet ([post](https://www.freelancer.com/projects/web-application/excel-payroll-conversion-web-app)).
- A small client, with a budget of USD 10 to 30, wants a workbook rebuilt as a web form that returns the same outputs as the spreadsheet ([post](https://www.fi.freelancer.com/projects/web-development/convert-excel-into-web-app)).
- A weekly Excel 365 reconciliation built on VLOOKUP, XLOOKUP and IF formulas is to be rebuilt in Python, with identical pass or fail results for each record ([post](https://www.freelancer.com/projects/automation/python-excel-reconciliation-automation-40440062)).
- A calculator app is to be built from one spreadsheet, reproducing its maths ([post](https://www.br.freelancer.com/projects/web-development/excel-based-web-calculator-app)).

AWS describes the same problem from the enterprise side. Its DevOps blog article "Modernizing Excel VBA to Python at Scale with AWS Transform custom" (Somnath Chatterjee and Ankit Srivastava, 18 May 2026) opens by noting that manual migration "typically costs thousands of dollars per workbook and takes weeks" ([article](https://aws.amazon.com/blogs/devops/modernizing-excel-vba-to-python-at-scale-with-aws-transform-custom/)). Its answer is built for scale: VBA code across portfolios of dozens or hundreds of similar applications, run as bulk campaigns, and checked by tests generated from the VBA. The article does not mention worksheet formulas, small businesses, or comparing the result with the original workbook's calculated values. Ghost is for the other end: one everyday workbook, formulas first, checked against the workbook itself.

## Who can use this after the hackathon
- Anyone with Python 3.11 and LibreOffice can run Ghost on one of their own workbooks from a clone: the README section "Use it on your own workbook" lists the four commands and what is not supported.
- The proof report is a file (HTML and JSON), so it can be attached to a review or a ticket. It states what was not checked.
- `ghost challenge` takes any rewrite, human or AI, and runs it against the workbook; the line-up in `samples/suspects/MEASURED.md` shows what it finds.
- `CONTRIBUTING.md` explains how to run the tests, add a sample workbook, add a suspect and keep the honesty rule. Nothing has been used by anyone outside this project yet.

## What Ghost does

Ghost takes one workbook (formulas first, VBA read statically and never run) and produces three things (README, "What it does"):

1. Plain-English rules in EARS form, each traced to the cell it came from.
2. A pure-function Python module, `compute(inputs) -> outputs`, and a small web app around it.
3. A proof report. The new module is run against the original workbook recalculated by headless LibreOffice (the "Referee"), with property-based tests and a fixed seed (20261204). A pass reads "no difference found on N cases"; it never says "correct".

The demo that shows what is different: the bundled "haunted discount calculator" gives free delivery above 50 units but the discount from 50 units. Ghost's autopsy raises Finding F-001 on that. In Faithful mode the module reproduces the workbook, quirk included, and passes. After the person records Decision D-001, "bulk means 50 or more", Intended mode shows exactly one expected difference: at quantity 50 the workbook says 6.0 and the new code says 0 (`docs/img/verdict-card.png`, made from a real run). A mutation self-check plants bugs in the module and reports how many the verifier catches (31 of 33 on the discount sample, 33 of 35 on the haunted one, `docs/KIRO_USAGE.md`).

## What is different from existing tools

- AWS Transform custom migrates VBA code across portfolios. Its documentation says nothing about worksheet formulas or workbook size (`docs/AWS_TRANSFORM_FACTS.md`). Ghost takes one workbook, formulas included, and checks the result against the original workbook as the referee. Large VBA is routed to AWS Transform custom: `ghost handoff` writes the kit and `ghost challenge` / `ghost receipt` referee what comes back. Nothing here has been run against AWS.
- A mismatch is not always a bug in the new code. The workbook can be the one that is wrong, so a person decides and the decision is recorded (`decisions.yaml`).
- Trial by Workbook: `ghost challenge` lets the workbook referee anyone's rewrite, including code an AI agent wrote. In the repository an agent migration was corrected by the loop (`.kiro/specs/haunted-delivery-migration/README.md`); that round was not blind and one round's input domains were confirmed by the Owner afterwards (same README).

## How it was built
**Built with:** Kiro (specs, hooks, steering, MCP, skills, custom agents), Python 3.11+, openpyxl, oletools, defusedxml, pydantic, PyYAML, jsonschema, Hypothesis, pytest, FastAPI, uvicorn, Jinja2, HTMX, the `mcp` Python SDK, headless LibreOffice on Debian slim, Docker.


Python 3.11+, openpyxl, oletools (static VBA read), FastAPI with HTMX, Hypothesis, pytest, headless LibreOffice, Docker, deployed on AWS ECS Express Mode (`docs/DEPLOY_ECS_EXPRESS.md`). The web app has no login, no LLM calls and no API keys.

## How Kiro was used
Kiro features used: [specs](../.kiro/specs/), [agent hooks](../.kiro/hooks/), [steering files](../.kiro/steering/), an [MCP server](../mcp_server/), [Power skills](../plugin/skills/), [custom agents](../.kiro/agents/) and [property tests](../tests/). One concrete example of each, from `docs/KIRO_USAGE.md` and the repository:
- **Specs:** `.kiro/specs/haunted-delivery-migration/repair-log.md` records an agent migration of the haunted sample. Round 3 failed (planted by us, not blind) and round 4 passed against the workbook.
- **Hooks:** the hook-matcher property found that `regenerate-report-on-decision.json` and `reverify-on-logic-save.json` had an unanchored `\.kiro/specs/` matcher, so `x.kiro/specs/0/decisions.yaml` matched too. Both were fixed.
- **Steering:** `.kiro/steering/ghost-guardrails.md` is loaded by the custom agents as a resource (`.kiro/agents/*.json`), so they start from the same rules as the engine.
- **MCP server:** 14 tools in `mcp_server/server.py`; the Owner saw the `ghost` server Connected with 13 of them in the Kiro MCP panel on 2026-11-25.
- **Skills:** `plugin/skills/guardrails/` carries the guardrail text inside the Power, because `plugin/steering/` is not a documented location (`docs/KIRO_SURFACES_FORMATS.md`).
- **Custom agents:** the `skeptic` agent's review caught a blurb that said Ghost "converts the formulas and routes the macro logic" when `Calculator!B13` is not converted (`docs/KIRO_STORY.md`, section 2).
- **Property tests:** property 2 of the hook spec caught the two matcher bugs above; the log says three real bugs were caught by properties, and does not claim a unit test would have missed them.


The eight topics the rules ask about. Each has generated facts, quotes from the usage log, and what was not verified in `docs/KIRO_STORY.md`; the summary below is short on purpose.

1. **Surfaces (IDE, CLI, Web, Crew).** The usage log names the Kiro IDE and Kiro Crew; it does not name the CLI or Web, so those are not claimed. I built everything in the Kiro IDE. I used Kiro Crew only to install and run the Ghost Crew app (`crew-app/`), not to build Ghost.
2. **Custom agents.** Four agents in `.kiro/agents/` (clerk, coroner, medium, skeptic). Later Skeptic reviews were run by a read-only sub-agent; some earlier ones were done in role by the main agent, and one invocation returned nothing. Each review states what it could not run. Loading them in the Kiro IDE is not checked (`docs/KIRO_OWNER_CHECKLIST.md`). The Skeptic was the most useful to me, because it has to say what it could not check.
3. **Agent hooks.** Six hooks in `.kiro/hooks/`: autopsy on a workbook added to `graveyard/`, golden tests on a converter change, report regeneration on a Decision, re-verification on a `logic.py` save, an agent-action hook on new findings, and a PreToolUse guard that blocks `atx` and `aws` shell commands without the Owner's approval. Four of the five file hooks were seen to fire in the IDE. The guard blocked the agent's own shell commands twice, during its own build; a real `atx` or `aws` block was not tried, and the guard stops accidents, not a determined agent (`docs/KIRO_SURFACES_FORMATS.md`). Hooks moved the checks to the moment of the change; the guard is the one I would keep.
4. **Spec-driven development compared with vibe coding.** Ten Kiro specs (eight feature, two bugfix) with requirements, design, correctness properties and tasks (`docs/KIRO_STORY.md`, section 4). The log holds no vibe-coded run of the same work, so it has no measured comparison. The spec-driven features were slower to start and easy to review. The one vibe session, the visual theme, reached a good look faster but left two visual bugs that only screenshots caught.
5. **Steering documents.** Six files in `.kiro/steering/`: product, tech, structure and guardrails always on, the Excel semantics table when converter files are touched, and the routing thresholds on demand. `ghost-guardrails.md` mattered most: it carries the honesty rule into every agent.
6. **MCP.** A Python MCP server with 14 tools; the Owner saw it Connected with 13 tools in the Kiro MCP panel (`docs/KIRO_OWNER_CHECKLIST.md`). Kiro could call Ghost's own tools directly instead of going through a shell.
7. **Property-based testing.** The verifier uses a fixed seed (20261204); the test suite uses Hypothesis, and 19 of its 33 property files are seeded. The ledger (`docs/KIRO_PROPERTY_LEDGER.md`) has one row per spec and property number with the test that covers it or "not covered". The usage log records properties catching three real bugs (two hook matchers, one detector). It does not say unit tests would have missed them, so the write-up does not claim that. The ledger keeps the gaps visible: properties without a test are listed as not covered.
8. **Kiro Powers.** The `plugin/` folder is a Power with eight skills. On 29 November I installed it from the Powers panel; the Installed list showed it and its eight skills, and Kiro called `analyze_workbook` through the Power's own tool id and got F-001 on the haunted workbook. The tool list in the Power's detail view or the MCP panel is not checked. AWS documents an AWS Transform Kiro Power; it was not installed or tested with Ghost.
   - **Kiro Crew app.** `crew-app/` is a Kiro Crew app with the `ghost` MCP server (14 tools) and the eight skills, installed from the git subfolder; it is not in the Crew App Store. It is also published as its own repository, https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App, a copy of that folder. On 3 December 2026, in Kiro Crew 0.14.1, I installed it and enabled it in the dashboard (the command line refused until I trusted the app there). In Crew chats, 11 of the 14 tools gave answers that match the same calls run outside Crew: the autopsy found F-001, `boundary_cases` showed the discount starting at 50 and free delivery at 51, and `verify_implementation` caught the "tidied" rewrite at quantity 50 and passed the honest one. Testing in Crew also found a packaging bug: `recommend_route` and `prepare_handoff` failed in any uvx install, because they read two files the package did not ship; after the fix (commit 61d5214) both worked in Crew on 4 December. Crew asked me to approve tool calls; the first time I did not answer, and after 10 minutes Crew declined the call, so that try gave no findings. Not checked in Crew: `record_decision`, `generate_proof_report`, `mutation_check` and what Trust covers (`crew-app/README.md`).

What I would not have attempted without Kiro: a verifier this strict about its own claims in under two weeks, with 76 written correctness properties, each listed in the property ledger as covered by a test (49), ambiguous (8) or not covered (19).

## Challenges

- LibreOffice is not Excel. The Referee is LibreOffice, so a pass means a match with LibreOffice; seven known differences are listed in the README. Nothing is checked in Excel.
- Honest wording is enforced, not hoped for: the verdict card, the README and the kit avoid "correct" and "proven", and tests check that.
- A workbook that disagrees with itself needs a human, not a coin flip.

## Accomplishments

- The demo invariants hold and are tested (`scripts/demo.sh`, `tests/test_demo_invariants.py`).
- A full suite that runs the real Referee when LibreOffice is installed (2174 passed, 4 skipped on 2026-12-04, `docs/KIRO_USAGE.md`).
- Limits stated in the product, not buried (README, "Limits, stated honestly").

## What is next

Formulas beyond the 18 supported functions, TypeScript export, a real run of the AWS Transform hand-off. Nothing has been run against AWS Transform: no `atx` command and no AWS Transform call was made (the only AWS use is the Owner's ECS deployment of the web app); the rows are waiting in `docs/KIRO_OWNER_CHECKLIST.md`. Next I want to run the AWS Transform hand-off once for real on the macro sample and record the result, then widen the formula support.

## Pre-existing code and outside tools

The rules require disclosure. What the repository shows:

- **Before this repository:** a separate feasibility test bench (LibreOffice as a recalculation oracle, formula fuzzing). It was built outside this repository and is not included; nothing here depends on it (README, "About the feasibility test bench"). I wrote it on 23 November 2026, before the first commit of this repository, to check that LibreOffice could serve as the referee. Nothing else used here existed before that day.
- **First commit:** 23 November 2026 (`git log`). All code in this repository was written between that first commit and the submission deadline, within the Kiroween 2026 submission period.
- **Libraries:** openpyxl, oletools, defusedxml, Hypothesis, pydantic, PyYAML, jsonschema, FastAPI, uvicorn, Jinja2, the `mcp` Python SDK, pytest, httpx, python-multipart (`pyproject.toml`); HTMX (vendored in `web/static/`).
- **Outside tools:** LibreOffice (headless, the Referee), Docker, AWS ECS Express Mode for the live copy, and Kiro itself.
- **AI assistance:** Kiro's agent, in the Kiro IDE, wrote most of the code, specs and tests from my instructions.
