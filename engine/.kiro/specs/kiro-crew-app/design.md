# Design Document: kiro-crew-app

## Overview

A folder `crew-app/` holds a Kiro Crew app that contributes the `ghost` MCP server and the eight Power skills. It has no UI, backend, cron job or install script. Everything checkable without Crew is checked by `tests/test_crew_app.py`. Everything that needs Crew is left as "not checked in Crew" until the Owner reports.

## Layout

```
crew-app/
  app.json
  README.md
  DEVPOST.md
  skills/<8 folders>/SKILL.md   (real copies of plugin/skills/, plus guardrails/references/)
```

No symlinks. No `package.json`, `pyproject.toml` or `setup.py`, so Crew has no build step to run.

## app.json decisions

- Required: `name` `ghost-in-the-macro`, `version` `0.1.0`, `displayName`, `description`.
- Also: `author`, `license` `MIT`, `tags`, `minKiroCrewVersion` `0.13.0` (the version the docs name for git-URL install; the Owner can raise it to the installed version).
- `mcpServers.ghost`: `command` and `args` copied from `plugin/mcp.json`. `type` and `$schema` are not copied (the docs do not settle them).
- `skills`: `skills/<name>` for each of the eight names.
- `dependencies.commands`: `["uv"]`. The manifest page documents this field, and a missing command blocks install. `uv` provides `uvx`. LibreOffice is not declared; the Crew_README states it instead.
- `permissions`: none declared (Owner decision). With none declared, Crew 0.14.1 ran 11 Ghost tools in chat after asking the Owner to approve tool calls; whether another setup needs `network` or `mcpTools`: not checked.
- No `agents`, `ui`, `backend`, `crons`, `setup`, `platform`, `openCommand` (Owner decision: no Crew agent).

## Tests (`tests/test_crew_app.py`)

A helper `manifest_problems(manifest, root)` returns a list of problems. Tests run it on the real manifest (expects none) and on mutated copies (expects the right problem), so the checks are shown to fail when they should. A fixed list of unsafe paths (parent, absolute, drive, empty) is used for Property 2. Hypothesis is not used, so the seeded-file counts in the write-up do not change.

## Correctness Properties

### Property 1: Required fields

For the manifest, `name`, `version`, `displayName` and `description` are non-empty strings, `name` is kebab-case and `version` is `X.Y.Z`. Validates: Requirements 1.2, 2.1, 2.2.

### Property 2: Paths inside the root

Every path in `agents`, `skills` and `sops` is relative, has no `..` segment and names an existing location inside the App_Root; a skill path names a folder with a `SKILL.md` that has frontmatter. Validates: Requirements 1.6, 2.3, 2.4.

### Property 3: No symlinks and no build files

The App_Root has no symlink, `package.json`, `pyproject.toml` or `setup.py`. Validates: Requirements 2.7, 2.8.

### Property 4: MCP command equality

The `command` and `args` of `mcpServers.ghost` equal those of `plugin/mcp.json`. Validates: Requirements 1.5, 2.5.

### Property 5: Skill copies match

The skill folder names and the bytes of every file in `crew-app/skills/` equal those in `plugin/skills/` (ignoring `.gitkeep`). Validates: Requirements 1.6, 2.6.

### Property 6: Forbidden fields

The manifest has no `setup`, `crons`, `backend`, `ui` or `agents` field. Validates: Requirements 1.7, 1.8, 7.4, 7.5.

### Property 7: No secrets or absolute paths

No file in the App_Root contains a key-like string or a home-folder path. Validates: Requirements 1.10, 7.3, 7.6.

### Property 8: Honest wording

`crew-app/README.md` says the app is not in the Crew App Store, says "not checked in Crew" for what was not checked, and contains the install command. `crew-app/DEVPOST.md` starts with the public URL, names the `crew-app/` folder, has at most 150 words (by `text.split()`), contains the install command, says "not in the Crew App Store" and "Not checked in Crew", and names Kiro Crew 0.14.1, 3 December 2026 and F-001. Validates: Requirements 4.5, 4.7, 6.2 to 6.6.

## Not designed here

The Owner_Checks (install, enable, tools and skills visible, autopsy of `graveyard/haunted.xlsx` reporting F-001) have no test. The write-up lines stay unchanged until the Owner reports.
