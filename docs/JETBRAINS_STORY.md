# Two gaps our tests had missed, found and fixed with PyCharm and Junie

Rift Tessera helps League of Legends coaches prepare a Fearless series, where a champion picked in one game can't be picked again later. If the app gets that rule wrong, a coach could plan around a champion that is no longer allowed.

By 29 December our tests passed, but they had gaps. This page shows two of them, and what each tool did:

| Tool | Its part |
|---|---|
| **PyCharm** | Its code inspection led us to a missing test. We applied the new test through the IDE, and ran the app and the tests there. |
| **Junie**, in PyCharm's Air window | Planned and wrote the fix for a bug in the Fearless rules, with two tests. |
| **Claude Code**, a separate coding agent | Wrote the PyCharm edits, found the bug that Junie fixed, wrote Junie's task and checked the result. |

## 1. PyCharm: an unused import that meant a missing test

**29 December 2026**

We opened the project in PyCharm and set up two shared run configurations, one for [the app](../.idea/runConfigurations/Rift_Tessera_app.xml) and one for [all the tests](../.idea/runConfigurations/Python_tests_in_tests.xml). Then we ran PyCharm's code inspection on the `tests/` folder. Our automatic Qodana check skips that folder.

For Python, it listed 1 error, 21 warnings and 12 weak warnings. The error was a false alarm. The useful find looked harmless: an unused import.

The test file for our pool forecast loaded the tools for trying many random cases, but never used them. The forecast tells a coach which players will run out of the champions they know best. Its main rules had only been tested with a few fixed starting numbers.

Claude Code wrote the missing test and applied it through **PyCharm's built-in MCP Server**. That server lets a coding agent use the IDE's own edit, inspection and run tools. The [new test](../tests/test_scouting_forecast.py) tries 25 random cases and checks two promises:

- The same starting number always gives the same forecast.
- The number of comfort picks a player has left never goes back up during a series.

**Result:** the test found no bug, and it now guards the forecast against future mistakes. All 245 tests passed in PyCharm.

Later that day we used PyCharm again to inspect three new features and run the full test suite, then 283 tests. It warned that a player's role might be empty in one calculation. The code already handled that, but we rewrote it so that it is plain to see.

## 2. Junie: Redo broke the Fearless rule

**30 December 2026**

**The bug.** A coach picks a champion in Game 2, then undoes it. They go back and correct Game 1, and that same champion is now used there. A normal pick in Game 2 is refused, as it should be. But pressing Redo put the champion back.

**The setup.** Junie worked in the Air window built into PyCharm, on the free Lite model. It had its own clean copy of the project, without the licensed match data. It had to show a plan first, and ask before it ran a command.

**The task**, shortened:

> Fix one bug in the draft rules. Show me a plan first and wait for my OK before you change any file.
>
> Redo follows the same rules as a new pick or ban. If the champion is no longer allowed, Redo refuses it with the same message as a normal pick or ban, and nothing changes.

**What Junie did**

1. **Read** the project rules in [`.junie/guidelines.md`](../.junie/guidelines.md), the plan and the code.
2. **Planned.** Its plan named the cause: "`redo()` currently pops the saved `DraftAction` and appends it without rechecking those rules." It also said that a refused Redo must not change the draft, use up the Redo or add a line to the log. We approved the plan.
3. **Showed the bug.** It wrote one test for a pick and one for a ban. Both failed.
4. **Fixed it.** Redo now makes the same check as a normal pick or ban, before it changes anything.
5. **Ran everything.** Both new tests passed, and so did all 285.

**See it:** [Junie's commit](https://github.com/viraj-dhanushka/rift-tessera/commit/81bc4e2) holds the fix, the two tests and its own notes, exactly as Junie wrote them.

## 3. We checked Junie's work before trusting it

Passing tests were not enough for us, so Claude Code tested the fix in three ways:

| Check | What it showed |
|---|---|
| Used Redo in the running app | It refuses a used-up champion and says why |
| Compared Redo with a normal pick or ban in 38,470 random cases | The same answer every time. The old code was wrong in 125 of 5,121 |
| Broke the fix on purpose in 19 ways | The tests noticed only 8 |

The last check found a gap. Junie had tested hard Fearless, where a used champion is gone for both teams. In soft Fearless it can be gone for one team only. The fix was already right there, but no test proved it. With [five more tests](https://github.com/viraj-dhanushka/rift-tessera/commit/b0d2471), all 19 are noticed.

The fix is in the [live demo](https://d3oqk7ys1ojkki.cloudfront.net).

## What went wrong

- **PyCharm:** we first opened the project one folder too deep, and it showed no tests.
- **PyCharm:** after the fix, it reported no warnings at all in one file. That was wrong. The check had timed out and returned an empty list. Run again, it showed 8.
- **Junie:** its tests missed soft Fearless, as described above.
- **Junie:** its text for our workflow story was true, but full of code words. We rewrote it in plain words.

## What we learned

- **Read the small warnings.** "Unused import" sounded like tidying up. It was a missing test.
- **An empty list of warnings is not proof.** Check that the inspection really finished.
- **Ask for a plan and a failing test first.** The plan was easy to check before any code changed, and the failing tests proved that the bug was real.
- **Let someone else check the agent's work.** Junie's fix was right, but its tests were not complete. A second agent, told to break the fix, showed where.

## What we did not do

Most of Rift Tessera's code was written with Claude Code, not with JetBrains tools. Junie did one job. The app also has five read-only tools that let a coding agent ask about the draft. They are [set up for Junie](../.junie/mcp/mcp.json), but we have not tried them from Junie yet.

The full record, with every tool and every mistake, is in our [workflow story](WORKFLOW_STORY.md).
