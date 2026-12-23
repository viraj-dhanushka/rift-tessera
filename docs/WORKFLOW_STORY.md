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
