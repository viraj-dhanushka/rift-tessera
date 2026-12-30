# Workflow story

One entry per delegated task: what was asked, what the agent got wrong, how it was fixed.

## 23 Dec 2026: load the GRID data (Claude Code)

**Asked:** download the GRID starter data and load it into the app.

**What went wrong, and the fix**

- The agent assumed rosters were listed in role order. The data disproved it, so roles are worked out from play.
- The first role rule used map position and agreed with players' usual roles in only 74% of lineups. Most mismatches were top and bot exchanged, from 2025 lane swaps. Finding the bot laner by who stands next to the support raised it to 95%.
- The Draft Room assumed blue always drafts first. More than half of the 2026 games start with red, so each game now records which side starts.
- Pools built from every game would have leaked results into the win model. Training now sees only earlier days. A first version ordered same-day series by ID and could still leak; that was fixed too.

**Result:** 728 series and 1,694 games in the app. The honest finding is that the draft adds little to the win model beyond team form.

## 23 Dec 2026: improve the win model (Claude Code)

**Asked:** improve the win model's draft features.

**What went wrong, and the fix**

- The plan was to find better draft features. About ten were tried on games before February 2026, and none helped. The existing ones made predictions worse, so they were switched off for real data.
- The gain came from team strength instead: ratings that account for opponents, and the series score.
- The first ratings depended on the order of series within a day, which the data does not give. An existing test caught it.
- The trained model lost its feature list when returned. A new test caught it.

**Result:** accuracy on 363 later games rose from 62.8% to 67.5%. The win bar no longer moves with picks on real data, and the page says why.

## 23 Dec 2026: series champion budget, F7 (Claude Code)

**Asked:** continue with the next feature in the plan.

**What went wrong, and the fix**

- When a player had too few comfort picks to keep the requested reserve, the planner knew but the page did not say so. The page now shows it for each player.
- The page called a plan "suggested" even after picks were changed by hand. The wording now describes the planner, not the plan.
- The forecast had to learn to follow a plan without changing its existing results. Hashes of its output were recorded before the change and matched after it.

**Result:** two plans can be compared side by side. The planner matched a brute-force search on 150 random small cases.

## 25 Dec 2026: prep sheet, F11 (Claude Code)

**Asked:** build the prep sheet.

**What went wrong, and the fix**

- The first sheet could tell players to pick and to ban the same champion. Suggested bans now skip champions the page has them picking, and a pinned ban that clashes with the plan is called out.
- A pinned move vanished when it fell out of the top five. Pinned moves are now always worked out.
- The sheet looked right on screen but printed on two pages. Printing real A4 and Letter PDFs showed that labels had picked up styles from the Draft Room and that the dark page background was printed too.
- Two figures for the same player disagreed (short in 50% and 87% of runs). Both were right: one ignores the plan and one follows it. Each is now labelled.

**Result:** one page with every figure sourced. All 12 print cases tried fit on one page of A4 or Letter.

## 25 Dec 2026: pool import and editor, F10 (Claude Code)

**Asked:** build the pool import and editor.

**What went wrong, and the fix**

- The first version passed its own tests, but two review passes by separate agents still found about 30 problems. Each was reproduced before it was fixed.
- A crafted Excel file of a few KB could use up the server's memory. Cell length, compression type and element count are now checked first.
- A player name merged over several rows counted only for the first row, and a "Win" column of win counts was read as a win rate. Both were found by thinking about real spreadsheets, not the happy path.
- On the page, two quick edits could undo each other and a half-typed note could vanish. Edits are now queued and send only the field that changed.
- The forecast kept showing its old result after a pool changed, because its cache did not include the pools.

**Result:** pools can be imported, fixed, edited and exported. Every team's real pool exports and imports back unchanged.

## 25 Dec 2026: help for newcomers (Claude Code)

**Asked:** can someone with no background knowledge understand this? The answer was no, so: add beginner help.

**What went wrong, and the fix**

- The app opened straight into a live draft and never said what Fearless, a ban or a comfort pick is. It now has an introduction, a 3-step example and explained words.
- Three separate agents reviewed it: one as a newcomer, one for accuracy, one for page bugs. They found 17 problems.
- Some explanations were simple but not true. "The champions a player is best at" was wrong for real match data, where the lists only show what a player picks often.
- The advice said "Pick Blitzcrank now" during a ban turn. A beginner who followed it would have banned the champion.
- The app still gave draft advice after a series was over, and the guide could not be reopened once stopped on its first step.

**Result:** every page says what it shows, and the guide explains the series on screen. It has not been tried by a real newcomer yet.

## 25 Dec 2026: public demo mode and write-ups (Claude Code)

**Asked:** start the submission work.

**What went wrong, and the fix**

- The app was built for one coaching staff, so on a public link two judges would have changed each other's draft. Each visitor now gets a private copy.
- The first version of that kept a copy for every request without a cookie. A host's uptime checks would have pushed real visitors out within hours. Copies are now kept only for visitors who come back.
- A link to a plan that no longer existed opened an empty Draft Room. It now opens the demo and says why.
- The README named seven JetBrains tools that had only been planned, and described IDE tools that were not built. Both claims were removed.

- Separate agents then reviewed the write-ups and the demo, and found problems our own tests had missed:
  - Every pick the app suggested was a champion none of our own players could play, and the prep sheet's advice contradicted the plan on the same page. Playable picks now come first.
  - Only eight champions were simulated, and the one with the biggest effect was not among them. The simulation was made twice as fast with identical results, and now tries every comfort pick the opponent has left.
  - Following the app's own ban advice lowered our estimated chance of winning. The effect of bans was noise, so bans no longer count.
  - The reasons under the win bar showed a minus sign for the red team.
  - Many slow requests at once held up every visitor. Slow work now runs one at a time and the rest waits.
  - The README promised to "know what the opponent will draft", which the app does not do.

**Result:** the demo can be hosted, and runs from only the files a container would get. It has not been hosted yet.

## 25 Dec 2026: Qodana quality gate (Claude Code)

**Asked:** set up Qodana.

**What went wrong, and the fix**

- JetBrains' documented install step put the libraries where this version of Qodana does not look for them. Qodana skipped its check for undefined names and still passed the code. The libraries now go in the project's `.venv`.
- To test the gate, a file with seven bugs was added on purpose. Only an unused import was caught: with JetBrains' recommended rules, undefined names and wrong arguments do not fail the check. Now they do, and 6 of the 7 are caught.
- The seventh, an argument of the wrong type, needs the type checker. It stays off, as in the recommended rules, because nearly all of its 47 findings here were false alarms. The rest pointed to one small gap, now fixed: picks without a known player were counted as one nameless player. No pick in the current match data is affected.
- On a pull request, Qodana checks only the changed files by default. A renamed function passed, although the app could no longer start. Every file is now checked.
- Two files with syntax errors passed with 0 findings, because Qodana does not count those. Python now reads every file before the scan.
- While this was being set up, the public demo landed on `main` without the check. The first scan of it found 15 more problems. Eleven came from one line that hid the type of the app's main object, so Qodana could not check the code that uses it. It can again.

**Result:** 74 findings cleared, 59 at first and 15 in the new code. None would crash the app in normal use. Most were values that Qodana thought might be empty (None), variable names used twice, and unused imports and parameters. All tests pass, and the app's results did not change.

## 28 Dec 2026: tests on GitHub (Claude Code)

**Asked:** run the tests on every push.

**Why:** Qodana reads the code but does not run it, so the tests ran only on our own computer.

**Result:** GitHub now runs all of them on Python 3.11 and 3.13, using only generated sample data.

## 28 Dec 2026: early-game cards, F8 (Claude Code)

**Asked:** continue with the next feature in the plan.

**What went wrong, and the fix**

- The plan warned not to promise jungle paths before checking the data. Camps are indeed not recorded, but where the jungler stands when they appear shows where the jungler starts in 96% of cases. The card shows that, and says the full route is not available.
- The first rule for a "clear" difference tested ten figures on each card separately, so chance alone would have produced headlines. The limit is now shared over the card.
- Even then, only 11 of 454 real cards named a difference, which chance could explain. The card now says so next to the claim.
- The summary could say the same thing twice ("top half" and "bottom half"). It now names one difference per topic.
- Opening a card put the focus on its first explained word, so Escape closed that explanation and not the card.
- A review found a card saying "no clear difference" when there were too few other games to compare. It now says so.
- The review also found generated dragons coming back too soon, and a write-up that still said this feature was not built.

**Result:** the figures agree with GRID's own flags wherever they exist. The public demo has the same cards on generated data, with habits the tests can check for.

## 29 Dec 2026: a missing test, found by PyCharm (PyCharm and Claude Code)

**Asked:** set the project up in PyCharm, inspect the tests and fix something real.

**How it went**

- The app and the tests were set up as run configurations in PyCharm and stored with the project.
- PyCharm's inspection of `tests/` listed 1 error, 21 warnings and 12 weak warnings for Python. Qodana skips that folder.
- The error was a false alarm: the name it could not find is there when the app runs, and the test that uses it passes.
- The useful find was a plain "unused import". The pool forecast's test file loaded the tools for testing many random cases but never used them, so the forecast's main rules were only tested with a few fixed seeds.
- Claude Code wrote the missing test and applied it through PyCharm's MCP Server. It tries 25 random cases, and checks that the same seed gives the same answer and that a player's comfort picks never come back. It found no bug in the forecast.

**What went wrong, and the fix**

- The project was first opened one folder too deep, so PyCharm showed no tests.
- One test failed in the first full run and passed in the next. Two project files had been saved during that run. That test starts extra processes, which probably loaded newer code than the main one. This was not confirmed.
- After the fix, PyCharm reported no warnings at all in one file. That was wrong: its check had timed out and returned an empty list. Run again, it showed 8.

**Result:** all 245 tests pass in PyCharm. The four "unused" warnings in the two files are gone. The warnings left in them are about types and style.

## 29 Dec 2026: self-scout, style changes and agent tools, F9, F2 and F13 (Claude Code and PyCharm)

**Asked:** build what was left in the plan.

**How it went**

- Claude Code wrote the three features. Separate agents then reviewed them from three angles: the numbers, the page, and the agent tools with their tests.
- One reviewer wrote its own version of the predictability score from the rule printed on the page. All 10,496 comparisons with ours matched.
- PyCharm inspected the new Python files and ran the full test suite.

**What went wrong, and the fix**

- Clicking quickly between "Scout the opponent" and "Scout ourselves" could show one team's numbers under the other team's name, if the first answer came back late. Late answers are now dropped.
- With very few games, the page said that no role was easier to guess. Nothing had been compared, so it now says there were too few games.
- A style figure from a single game was not marked as a small sample, because it counts five picks per game.
- An agent could write a date as "last month" and get numbers for the wrong period without any warning. Such dates are now refused with a reason.
- The first tests passed even when a reviewer broke the code on purpose, such as swapping "easier" and "harder". After adding tests we broke the code in 22 ways: 19 were caught at once. Tests were then added for the other three.
- PyCharm warned that a role might be empty in the new score. The code already skipped those picks, but it was rewritten so that this is plain to see.

**Result:** all 283 tests pass in PyCharm. The agent tools were tried over a live connection, but not yet from Junie or Air.

## 30 Dec 2026: the public demo goes online (Claude Code)

**Asked:** host the demo, at the lowest cost on AWS.

**What went wrong, and the fix**

- The first setup of the server stopped halfway. Claude Code had attached the fixed address too early, which cut off a download. The setup log showed it, and the script can now be run again after a stop.
- Running it again then failed for another reason, a folder the app's own user could not read. That was found by testing the rerun, and fixed.
- A setting meant to mark the visitor cookie as "secure" did nothing, because CloudFront removes that header. It was taken out. The cookie holds only a random number that picks a demo copy.
- A check of what would be uploaded to another host found a leftover Python folder. It is now left out.

**Result:** the demo is live at https://d3oqk7ys1ojkki.cloudfront.net, with generated sample data only. Two visitors got separate drafts, and the demo came back by itself after a full restart.

## 30 Dec 2026: Redo could bring back a used-up champion (Junie and Claude Code)

**Asked:** fix one bug in the Draft Room, with a plan first.

**Why:** a coach could undo a pick or ban in Game 2, and then correct Game 1 so that it had used that champion. Redo in Game 2 still put the champion back, although the app refuses to pick or ban it in the normal way.

**How it went**

- Claude Code found the bug and wrote the task. Junie did it in PyCharm, in a separate copy of the project without match data, and asked before it ran each command.
- Junie read the project rules and the code, and its plan named the cause. Once the plan was approved, it wrote one test for a pick and one for a ban. Both failed, which showed the bug.
- It made Redo do the same check as a normal pick or ban, and give the same message. Both tests then passed, and so did all 285.
- Claude Code tried the fix in the running app, and compared Redo with a normal pick or ban in over 38,000 random cases. The answers were always the same. With the old code, 125 of 5,121 were wrong.

**What went wrong, and the fix**

- Junie's tests covered hard Fearless only. With soft Fearless, a champion can be used up for one team and not for the other. Claude Code broke the fix on purpose in 19 ways, and the tests noticed 8. With the tests it added, all 19 are noticed. The fix itself was right.
- Junie's text for this page was true, but full of code words. Claude Code rewrote it in plain words.

**Result:** Redo now refuses a champion that an earlier game has used up, and says why. All 290 tests pass.
