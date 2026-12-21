# Requirements Document

## Introduction

This spec makes Ghost in the Macro eligible for the Kiroween 2026 bonus prize "Best Kiro Crew App". The rule quoted by the Owner from https://kiroween.devpost.com/ is: "Provide the public URL to the GitHub repo for your Kiro Crew app. Describe its features and functionality." The Devpost page was not re-read for this spec; the rule is taken from the Owner's message. The submission deadline is Friday 4 December 2026, 2:00 PM Pacific.

The deliverable is a Kiro Crew app in a new folder `crew-app/` of this repository. Its public link will be https://github.com/viraj-dhanushka/Ghost-in-the-Macro/tree/main/crew-app. The app contributes only two kinds of resource: the `ghost` MCP server (the same `uvx` command as `plugin/mcp.json`, 14 tools) and the eight skills that exist today in `plugin/skills/`. It has no UI pages, no backend process, no cron jobs and no install scripts. It is installed from the git subfolder for testing and is not submitted to the Crew App Store registry.

Only requirements are written now. `design.md`, `tasks.md` and code come after the Owner's review.

### Where the documentation differs from, or does not settle, the request

These findings come from the four pages listed under Sources. Where a page differs from the request, the page is followed.

1. **Page dates.** The fetched text of the Crew overview shows "Page updated: October 20, 2026" and the publishing page shows "Page updated: November 18, 2026". The fetched text of the Apps page and of the manifest reference shows no "Page updated" line. Those two are cited as "no date shown".
2. **Which fields are required.** The manifest page lists four required fields: `name`, `version`, `displayName`, `description`. Install-time enforcement matches: `name` is kebab-case (`/^[a-z0-9]+(?:-[a-z0-9]+)*$/`), `version` is semver `X.Y.Z`, and all required fields are non-empty strings. `author`, `license`, `minKiroCrewVersion`, `tags` and `jobFamilies` sit in a second group whose heading did not survive in the fetched text, so this spec does not call that group "recommended". The publishing checklist does ask for `author` and `tags`.
3. **`minKiroCrewVersion`.** No page names a value for it. Git-URL install is documented as "Kiro Crew 0.13.0 or later", so `0.13.0` is the lowest value the documentation supports for this app. Open Question 2 asks the Owner to confirm.
4. **Validity check.** The publishing page gives two checks: `kirocrew doctor`, and `curl http://localhost:5476/api/apps/<name>/manifest`. The second needs the app to be installed first. The pages do not say what `kirocrew doctor` checks inside an app manifest (the overview describes it only as "verify everything is wired up"). This spec therefore does not claim that `doctor` validates `app.json`.
5. **Paths and symlinks.** Paths in `agents`, `skills` and `sops` must be relative and stay inside the app root; absolute paths and `..` are rejected. On install, a symlink that resolves outside the app source tree is dropped. A reference such as `../plugin/skills` would therefore fail, so the skills must be real copies inside `crew-app/`. Copies can drift from `plugin/skills/`, so a test compares them (Requirement 2).
6. **MCP server entries.** `mcpServers` uses the `mcp.json` format (`command`, `args`, `url`, `env`) and is not path-checked.
7. **Install starts disabled.** `kirocrew app install <git-url> --ref <ref> --subdirectory <dir>` (Crew 0.13.0 or later) installs the folder that holds `app.json`, and the app starts disabled. It must then be enabled.
8. **App Store.** Listing in the App Store registry needs a pull request to the Crew repository. This spec does not make one.
9. **Build step.** On install from a source, Crew runs a build step (`npm install && npm run build` for JS/TS packages, `pip install .` for Python). The pages do not say how Crew detects a package. See Open Question 4.
10. **Dependency checks.** `dependencies.commands` lists system commands, and a missing one blocks installation. `optionalCommands` is probed and reported but never blocks. See Open Question 3.

## Glossary

- **Ghost**: The repository in which this spec lives and the `ghost` engine it contains.
- **Crew_App**: The Kiro Crew app delivered by this spec, in `crew-app/`.
- **App_Root**: The folder `crew-app/`, which holds `app.json`.
- **Manifest**: `crew-app/app.json`.
- **Plugin_MCP_Config**: `plugin/mcp.json`.
- **Plugin_Skills**: The eight skill folders in `plugin/skills/`: `autopsy`, `getting-started`, `guardrails`, `implement-from-rules`, `record-decision`, `route-migration`, `verify-migration`, `write-rules-spec`.
- **App_Skills**: The copies of the Plugin_Skills inside `crew-app/skills/`.
- **Ghost_Tools**: The 14 MCP tools exposed by the `ghost` server, listed in `mcp_server/server.py` (`TOOLS`).
- **Crew**: Kiro Crew, the local agent platform described at https://kiro.dev/docs/crew/.
- **Crew_Gateway**: The Crew server, by default at `http://localhost:5476`.
- **Owner**: The repository owner, who runs Crew on their own machine.
- **Owner_Check**: A criterion marked `[OWNER-CHECKED]`. It can only be verified with Crew running on the Owner's machine. Until the Owner reports the result it is written as "not checked".
- **Sample_Workbook**: `graveyard/haunted.xlsx`.
- **Crew_README**: `crew-app/README.md`.
- **Submission_Text**: The text ready to paste into the Devpost field for "Best Kiro Crew App".
- **Repo_Test**: A pytest test in `tests/` that runs without Crew installed.
- **Write_Up_Lines**: The lines in `docs/KIRO_STORY.md`, `docs/KIRO_OWNER_NOTES.md` and `docs/DEVPOST_WRITEUP.md` that say Kiro Crew is not claimed.

## Requirements

### Requirement 1: The manifest

**User Story:** As a Crew user, I want the app to declare its identity and resources in `app.json`, so that Crew can install and register it.

#### Acceptance Criteria

1. THE Crew_App SHALL contain a Manifest at `crew-app/app.json`, at the App_Root.
2. THE Manifest SHALL set `name` to `ghost-in-the-macro`, `version` to `0.1.0`, a non-empty `displayName` and a non-empty `description`.
3. THE Manifest SHALL set `author` and `license` (`MIT`, matching the repository `LICENSE`) and a `tags` list.
4. THE Manifest SHALL set `minKiroCrewVersion` to the value confirmed in Open Question 2, and WHILE that value is not confirmed, THE Manifest SHALL set `0.13.0`, the version the documentation names for git-URL install.
5. THE Manifest SHALL declare `mcpServers` with one entry, `ghost`, whose `command` and `args` equal the `command` and `args` in the Plugin_MCP_Config.
6. THE Manifest SHALL declare `skills` as eight relative paths, one for each App_Skills folder.
7. THE Manifest SHALL declare no `agents` entry unless Requirement 9 is met.
8. THE Manifest SHALL declare no `ui`, `backend`, `crons`, `setup`, `platform.clientInstall` or `openCommand` field.
9. THE Manifest SHALL declare no `permissions` field (Owner decision on Open Question 3). With none declared, Crew 0.14.1 ran 11 Ghost tools in chat after asking the Owner to approve tool calls, and `kirocrew app info` showed empty `approvedGrants`; whether another Crew setup needs a `permissions` field: not checked.
10. THE Manifest SHALL contain no secret, token, credential or absolute path.
11. THE Manifest SHALL declare `dependencies.commands` as `["uv"]`, because the manifest page documents that field (Owner decision on Open Question 3). LibreOffice is stated in the Crew_README and not declared.

### Requirement 2: Validity of the app folder

**User Story:** As the Owner, I want the manifest and its files checked by a test, so that a broken app is caught before the push.

#### Acceptance Criteria

1. THE repository SHALL contain a Repo_Test that loads the Manifest and fails WHEN `name`, `version`, `displayName` or `description` is missing or is not a non-empty string.
2. THE Repo_Test SHALL fail WHEN `name` does not match `/^[a-z0-9]+(?:-[a-z0-9]+)*$/` or WHEN `version` does not match `X.Y.Z`.
3. THE Repo_Test SHALL fail WHEN any path in `agents`, `skills` or `sops` is absolute, contains a `..` segment, or resolves outside the App_Root.
4. THE Repo_Test SHALL fail WHEN a path in `skills` does not name a folder that exists inside the App_Root and holds a `SKILL.md` file with frontmatter.
5. THE Repo_Test SHALL fail WHEN the `command` or `args` of the `ghost` entry in the Manifest differ from the Plugin_MCP_Config.
6. THE Repo_Test SHALL fail WHEN any file in the App_Skills differs in content from the matching file in the Plugin_Skills, or WHEN the two sets of skill folders differ in name.
7. THE Repo_Test SHALL fail WHEN the App_Root contains a symlink.
8. THE Repo_Test SHALL fail WHEN the App_Root contains a `package.json`, `pyproject.toml` or `setup.py` file, so that Crew has no build step to run (see Open Question 4).
9. THE Repo_Test SHALL run without Crew installed and without network access.
10. WHERE the `kirocrew` command is on the path, THE Owner SHALL run `kirocrew doctor` and report the output, and the Crew_README SHALL say "not checked" for this step until the Owner has done so. `[OWNER-CHECKED]`
11. WHEN the Crew_App is installed in Crew, THE Owner SHALL fetch `http://localhost:5476/api/apps/ghost-in-the-macro/manifest` and confirm it returns the Manifest. `[OWNER-CHECKED]`

### Requirement 3: Install and use in Crew

**User Story:** As a Crew user, I want to install the app from the repository and use the Ghost tools and skills in chat, so that I can check a workbook from Crew.

#### Acceptance Criteria

1. THE Crew_App SHALL be installable with `kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro.git --ref main --subdirectory crew-app`. `[OWNER-CHECKED]`
2. WHEN the install finishes, THE Crew_App SHALL appear in the installed apps with the state "disabled", and WHEN the Owner enables it, THE Crew_App SHALL register the `ghost` MCP server and the eight skills. `[OWNER-CHECKED]`
3. WHEN the Crew_App is enabled, THE Crew chat SHALL list the 14 Ghost_Tools. `[OWNER-CHECKED]`
4. WHEN the Crew_App is enabled, THE Crew SHALL list the eight App_Skills by name. `[OWNER-CHECKED]`
5. WHEN the Owner asks Crew in chat to run an autopsy of `graveyard/haunted.xlsx`, THE Crew SHALL call the Ghost autopsy tool and return a result that reports Finding F-001. `[OWNER-CHECKED]`
6. THE Owner SHALL record in the Crew_README or in `docs/KIRO_USAGE.md` the Crew version, the date, the exact prompt and whether F-001 was reported. `[OWNER-CHECKED]`
7. IF any Owner_Check in this requirement has not been done, THEN every document SHALL write "not checked in Crew" for that step.
8. THE Crew_App SHALL start the MCP server only through the `uvx` command in the Manifest.

### Requirement 4: Honesty of the app documentation

**User Story:** As a judge reading the repository, I want the app's README to say exactly what was and was not run, so that I can trust it.

#### Acceptance Criteria

1. THE Crew_App SHALL contain `crew-app/README.md`.
2. THE Crew_README SHALL state what the app does in no more than five sentences, using only facts that exist in the repository.
3. THE Crew_README SHALL give the install command from Requirement 3 and the commands to enable the app.
4. THE Crew_README SHALL list what the app needs: `uv` (for `uvx`), LibreOffice (`GHOST_SOFFICE` when `soffice` is not on the path), and Kiro Crew 0.13.0 or later.
5. THE Crew_README SHALL state that the app is not listed in the Crew App Store and has not been submitted to its registry.
6. THE Crew_README SHALL state that the app has no UI page, backend process or cron job.
7. THE Crew_README SHALL describe each check as "run" with its result, or as "not checked".
8. THE Crew_README SHALL contain no claim that is not backed by a test result or an Owner_Check recorded in this spec.
9. THE Crew_README SHALL contain no timestamp or value that was not produced by a run.
10. IF a Repo_Test that checks the Crew_README for the phrase "not in the Crew App Store" fails, THEN THE build SHALL be treated as failing.

### Requirement 5: Repository documentation

**User Story:** As a reader of the main README, I want to find the Crew app quickly, so that I can try it.

#### Acceptance Criteria

1. THE main `README.md` SHALL contain a short section titled "Kiro Crew app" with the install command from Requirement 3 and the link https://github.com/viraj-dhanushka/Ghost-in-the-Macro/tree/main/crew-app.
2. THE "Kiro Crew app" section SHALL state that the app is installed from the git subfolder and is not in the Crew App Store.
3. THE "Kiro Crew app" section SHALL be written outside the two marker lines of the table that `scripts/kiro_ledger.py` generates.
4. THE file `docs/KIRO_USAGE.md` SHALL contain an entry for this spec, in the style of the existing entries, listing what was built and what was verified.
5. THE entry SHALL name the Kiro surface used to write the app. WHERE the Owner used Crew, THE entry SHALL say so, and WHERE the Owner did not use Crew, THE entry SHALL say that Crew was used only to test the install.
6. WHEN every Owner_Check in Requirement 3 has passed and the Owner has said so, THE Write_Up_Lines SHALL be changed to say what was done in Crew, with the date and Crew version the Owner recorded.
7. WHILE any Owner_Check in Requirement 3 has not passed, THE Write_Up_Lines SHALL remain unchanged.
8. THE documentation changes SHALL claim no more than the checks that ran.

### Requirement 6: Submission text

**User Story:** As the Owner, I want paste-ready text for the Devpost field, so that the prize entry describes the app accurately.

#### Acceptance Criteria

1. THE repository SHALL contain `crew-app/DEVPOST.md`, holding the Submission_Text (Owner decision: inside the App_Root, replacing the earlier proposal of `docs/DEVPOST_CREW_APP.md`).
2. THE Submission_Text SHALL start with the public repository URL https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App.
3. THE Submission_Text SHALL describe the features and functionality in no more than 150 words: the 14 Ghost_Tools, the eight skills, the Referee-based proof, and the install command.
4. THE Submission_Text SHALL say which install the Owner checks were made on, and that the app is not in the Crew App Store.
5. WHILE the Owner_Checks in Requirement 3 have not passed, THE Submission_Text SHALL say "not checked in Crew" for the end-to-end autopsy and SHALL NOT say that the app was demonstrated in Crew.
6. WHEN the Owner_Checks have passed, THE Submission_Text SHALL state the autopsy result (Finding F-001) and the Crew version the Owner recorded.
7. THE Submission_Text SHALL contain no figure that was not produced by a run recorded in the repository. The test count, if given, SHALL be the count from a full run made after the last code change, stated with its date.

### Requirement 7: Safety

**User Story:** As a Crew user, I want the app to run only what it declares, so that installing it is safe.

#### Acceptance Criteria

1. THE Crew_App SHALL run no macro. THE Manifest SHALL declare no field that enables macro execution, and the `ghost` server SHALL keep macros off (`NEVER_EXECUTE`) as in the rest of the repository.
2. THE Crew_App SHALL run no AWS command and SHALL contain no AWS credential.
3. THE Crew_App SHALL need no credential, API key or token.
4. THE Crew_App SHALL contain no install script, `setup` hook, cron job, backend process or UI page.
5. THE Repo_Test SHALL fail WHEN the Manifest contains a `setup`, `crons`, `backend` or `ui` field.
6. THE Repo_Test SHALL fail WHEN any file in the App_Root contains a string that looks like a key, token or password.
7. THE work for this spec SHALL make no `git push`, no co-author line and no AWS command.

### Requirement 8: Scope and unchanged code

**User Story:** As the Owner, I want the change limited to the new app and its documentation, so that the deployed demo is not put at risk.

#### Acceptance Criteria

1. THE work for this spec SHALL change no file in `ghost/`, `web/`, `mcp_server/` or `plugin/`, no `Dockerfile`, and no existing test.
2. WHERE an existing test lists repository folders and fails because `crew-app/` is new, THE work SHALL change only that test and SHALL say which one in the report.
3. THE work SHALL NOT change or redeploy the deployed site.
4. THE work SHALL add no entry to the Crew App Store registry and SHALL open no pull request against the Crew repository.
5. WHEN the work is complete, THE full test suite SHALL report no failure that the baseline did not have. The baseline is the full run made before this spec was written (2154 passed, 4 skipped, in 606 s). That run is not recorded in `docs/`, so the Owner should confirm it as the baseline.

### Requirement 9: Optional Crew agent

**User Story:** As a Crew user, I would like one ready-made agent, so that I can start a verification chat without writing a prompt.

#### Acceptance Criteria

1. WHERE the Crew pages show the format of an agent JSON file that Crew accepts, THE Crew_App MAY declare one agent in `agents`, copied from an existing file in `.kiro/agents/` (for example `skeptic.json`) with no new code.
2. IF the pages do not show that format, THEN THE Crew_App SHALL declare no agent and the Manifest SHALL contain no `agents` field.
3. WHERE an agent is declared, THE Repo_Test SHALL check that its file exists inside the App_Root, parses as JSON, and matches the source file in `.kiro/agents/` apart from fields Crew requires.
4. WHERE an agent is declared, THE Crew_README SHALL say whether it was run in Crew, or write "not checked".

## Correctness Properties (placeholders, checkable without Crew)

To be refined in `design.md`. Each will cite the requirements it validates.

- **Property 1, required fields:** For the Manifest, `name`, `version`, `displayName` and `description` are non-empty strings, `name` is kebab-case and `version` is `X.Y.Z`. Validates: 1.2, 2.1, 2.2.
- **Property 2, paths inside the root:** Every path in `agents`, `skills` and `sops` is relative, has no `..` segment, and resolves to an existing location inside the App_Root. Validates: 1.6, 2.3, 2.4.
- **Property 3, no symlinks and no build files:** The App_Root contains no symlink, `package.json`, `pyproject.toml` or `setup.py`. Validates: 2.7, 2.8.
- **Property 4, MCP command equality:** The `command` and `args` of the `ghost` entry equal those in the Plugin_MCP_Config. Validates: 1.5, 2.5.
- **Property 5, skill copies match:** The set of skill folder names and the content of every file in the App_Skills equal those in the Plugin_Skills. Validates: 1.6, 2.6.
- **Property 6, forbidden fields:** The Manifest has no `setup`, `crons`, `backend` or `ui` field. Validates: 1.8, 7.4, 7.5.
- **Property 7, no secrets or absolute paths:** No file in the App_Root contains a key-like string or an absolute path. Validates: 1.10, 7.3, 7.6.
- **Property 8, honest wording:** The Crew_README contains the phrase "not in the Crew App Store" (or equivalent fixed wording chosen in design) and no text saying the app is listed. Validates: 4.5, 4.8, 6.4.

## Open Questions

1. **Crew availability.** Is Kiro Crew 0.13.0 or later installed on the Owner's machine, and is there time before 2:00 PM PT on 4 December 2026 to run the Owner_Checks? If not, the app can still be pushed with every Crew step written as "not checked in Crew", but the prize entry would then rest on the repository alone.
2. **`minKiroCrewVersion`.** No page names a value. This spec uses `0.13.0`. The Owner can replace it with the version actually installed.
3. **Dependencies and permissions.** The `ghost` server starts through `uvx` and downloads the package from GitHub on first run, which needs network access. The pages do not say whether `permissions.network` applies to MCP server processes or only to app-owned code. They also do not say whether `permissions.mcpTools` must list tool names for an MCP server to be callable. Should the Manifest add `dependencies.commands: ["uvx"]` (a missing command then blocks install) and `optionalCommands: ["soffice"]`? This spec proposes both, and the design should settle `network` and `mcpTools` once tested in Crew.
4. **Build-step detection.** The pages say Crew runs `npm install && npm run build` or `pip install .` but do not say how it detects a package. Requirement 2.8 avoids the question by keeping `package.json`, `pyproject.toml` and `setup.py` out of `crew-app/`. The Owner's install test will show whether this holds.
5. **MCP entry format.** The page says `mcpServers` uses "the same format as mcp.json". `plugin/mcp.json` also has `type: "stdio"` and a `$schema` key. Whether Crew accepts or ignores those is not stated. The design should copy `command` and `args` and add `type` only if testing shows it is needed.
6. **Agent format.** The four pages show an `agents` path field but no agent JSON schema. The `.kiro/agents/*.json` files (for example `skeptic.json` with `name`, `description`, `prompt`) may not match Crew's format. Requirement 9 is therefore optional and defaults to "no agent".
7. **Repository counters.** `scripts/kiro_ledger.py` counts spec folders, and a test checks that its generated files are not stale. A new spec folder without a `.config.kiro` file may be counted as "a folder that is not a spec", and the README, `docs/KIRO_STORY.md` and `web/kiro_facts.json` would then need regenerating. Should the design allow running the ledger script to refresh those files, or should the spec add `.config.kiro`? Both touch files outside the list in Requirement 8.
8. **Prize rule.** The prize rule was quoted by the Owner and not re-read on the Devpost page. The Owner should confirm that a repository link to a subfolder is accepted, and whether the prize also expects the app to be listed in the App Store, which this spec does not do. Answered by decision 9.
9. **Where the submission text lives.** Decided by the Owner: `crew-app/DEVPOST.md`. The existing `docs/DEVPOST_WRITEUP.md` has uncommitted edits that are not part of this spec; the design should say whether to leave it alone.

## Sources

Read on the day this spec was written; each date is the "Page updated" line in the fetched text.

- Kiro Crew overview, https://kiro.dev/docs/crew/. Page updated: October 20, 2026.
- Apps, https://kiro.dev/docs/crew/apps/. No "Page updated" date shown in the fetched text.
- Manifest reference, https://kiro.dev/docs/crew/apps/manifest/. No "Page updated" date shown in the fetched text.
- Publishing & guidelines, https://kiro.dev/docs/crew/apps/publishing/. Page updated: November 18, 2026.
- Kiroween 2026 rule text: quoted by the Owner when this spec was written (https://kiroween.devpost.com/ not re-read then). The Best Kiro Crew App line on https://kiroween.devpost.com/rules was re-read by the Owner's reviewer on 4 December 2026 (decision 9).

## Owner decisions after review

1. Crew is being installed; everything that does not need Crew is built, and Owner_Checks stay "not checked in Crew".
2. No permissions; `uv` declared as a required command.
3. The ledger outputs are regenerated with `scripts/kiro_ledger.py`, then `--check`.
4. No Crew agent.
5. The prize rule accepts the subfolder link; the description names the `crew-app/` folder.
6. Baseline: 2154 passed, 4 skipped at 07b40a8, from the agent's own run, recorded as such in the usage log.
7. 3 December 2026: the Owner chose to update the write-up lines and Submission_Text after the install, enable and F-001 autopsy, with the remaining Requirement 3 checks kept as 'not checked in Crew'. This sets aside 5.6, 5.7 and 6.5 for those checks.
8. 3 and 4 December 2026: Requirements 3.3 and 3.4 rest on a chat's own listing, compared by the build agent with `TOOLS` and `skills/`, not on a Crew screen; 3.5 rests on the autopsy answers, which match `analyze_workbook` run directly, with the autopsy chats' steps not opened.
9. 4 December 2026: the Devpost rules (https://kiroween.devpost.com/rules), re-read by the Owner's reviewer, list the Best Kiro Crew App entries as "All Eligible Submissions that include a separate repo submission to a Kiro Crew app (GitHub account must match overall submission)". The Owner chose to publish the app also as its own repository, https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App, a `git subtree split` of `crew-app/`, and to push it. The Submission_Text links to it. This replaces decision 5.
