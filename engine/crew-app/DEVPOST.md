https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App

The app gives Crew the `ghost` MCP server (14 tools) and eight skills: autopsy, write-rules-spec, implement-from-rules, verify-migration, record-decision, route-migration, getting-started and guardrails. Crew can then examine an Excel workbook, write its logic as plain-English rules traced to cells, check a Python rewrite against the workbook recalculated by LibreOffice, and record a human decision when the workbook contradicts itself. It runs no macros and needs no credentials. This repository copies `crew-app/` from https://github.com/viraj-dhanushka/Ghost-in-the-Macro, and `uvx` installs the engine from there.

Install: `kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App.git --ref main`

It is not in the Crew App Store. Tested by the owner in Kiro Crew 0.14.1 on 3 December 2026 (one re-check on 4 December), installed from `crew-app/`: 11 of the 14 tools gave answers in chats matching Ghost's own output, including F-001. Installed from this repository on 4 December: the autopsy reported F-001. Not checked in Crew: record_decision, generate_proof_report, mutation_check.
