# Methodology

How Rift Tessera works out what it shows, and how well each part has been tested.

## The problem

In a Fearless series, a champion picked in one game can't be picked again later. By Game 3 the useful question is no longer "what do they like to play?" but "what do they have left, and what do we have left?". A win-rate table does not answer that. Rift Tessera follows the whole series: what is gone, who is running out, and which pick now hurts the opponent most later.

It is built around the two coaching questions in the Category 2 brief, for Cloud9's staff: with the GRID data loaded, the app opens on a Cloud9 series with Cloud9 as "us". Any other team in the data can be scouted.

## Question 1: which pick and ban habits repeat most often?

*Scouting page, the section marked 1.*

- For the chosen opponent we count bans, bans against them, early picks, pairs of champions banned together, and whether each role picks before or after its opponent.
- Bans and early picks are counted by side, because blue and red draft differently.
- The five habits with the highest rate are listed first. A rate out of too few games (fewer than 5 by default, adjustable) is marked "low sample" and never ranked.
- Every rate is shown as a count, such as "37/59 games". Filters for patch and date recalculate all the scouting sections, but not the pool forecast.

## Question 2: how does their draft change in Fearless Games 3, 4 and 5?

*Scouting page, the section marked 2.*

- Picks and bans are counted separately for each game number, using Fearless series only.
- **Saved for later** marks champions they rarely pick in Games 1 and 2 but do pick in Games 3 to 5. The rule is printed on the page.
- **Fallbacks** show what each role turns to when its usual champion is gone.
- **Style of play** compares the share of picks that start fights, get stronger late or press early, in Games 1 and 2 against Games 3 to 5, with all teams beside it. Which champion has which style is **our own judgement**, kept in a versioned file, not something the match data says. A change is named only when chance would rarely produce it. On the GRID data that happens for 4 of 44 teams.

## Supporting detail: how easy is a team to predict?

*Scouting page, for the opponent, or for your own team with "Scout ourselves".*

- For each past pick we ask: would a rival who expected the two champions that role had picked most, over its last 20 picks, have been right? Champions already banned, picked or used up are skipped.
- Only earlier days and earlier games of the same series are used, never the result being guessed.
- On the GRID data the guess is right for about 40% of picks over all teams. Among teams with at least 100 such picks, it ranges from 29% (131/445) to 49% (255/520).
- A role is called easier or harder to guess only when the gap to other teams would rarely happen by chance.
- This is a simple yardstick for habit. It does not predict the next pick, and being hard to guess is not shown to win games.

## Supporting detail: the early game

*Scouting page, and by choosing a picked champion in the Draft Room.*

- For any champion a team has picked, a card compares the games with it and the team's other games: where the jungler starts, the first objective and its time (whenever it comes), first blood, the first dragon, and gold at 10 and 15 minutes.
- The match data does not record jungle camps, so the full jungle route is listed as not available. The starting half of the map comes from the jungler's position when the camps appear.
- A difference is named only when chance would rarely produce it. On real matches that happened on 11 of 454 cards, which chance alone could explain, so the card says so. We treat these cards as context, not advice.

## From scouting to decisions

A **comfort pick** is a champion a player knows best. The staff can mark them. From match history, it means picked at least 4 times in the player's last 60 games. That measures how often, not how well.

| Part | Method |
|---|---|
| Who runs out | 2,000 simulated series on the Scouting page. In each one, simulated teams ban and pick from the players' pools, preferring comfort picks. We count how many comfort picks each player has left before each game. |
| What to pick | A pick scores highest when the opponent is likely to use the champion and would miss it. The score multiplies the estimated chance that they pick it when it is open (as for bans) by how much more often one of their players then runs short of comfort picks, plus a small fixed amount (0.1). The second part comes from running the simulation with and without us taking the champion, using the same seed. We try every comfort pick they have left and the 12 likeliest others that our players can play. A quick pass chooses the 8 that get a full run. Champions our own players can play are listed first. Hard Fearless only, because a pick removes nothing from the opponent under other rules. |
| What to ban | Champions the opponent is most likely to pick if nobody bans them. We count how often each was picked when it was open (not banned and not locked), in the opponent's last 15 games and in the last 75 games of all teams. The opponent's own habit counts for more as it has more games with that champion open. |
| Series plan | Chooses a champion for each of our players in each remaining game, using each at most once. It first keeps two comfort picks per player for the last game where it can (adjustable). Then it favours comfort picks the opponent is unlikely to have picked or banned by then. The step that assigns champions matched a brute-force search on 150 small random cases. |
| Win estimate | A logistic regression, so each reason can be shown in points. |

A player is "short" with fewer than two comfort picks left. The simulation assumes the series goes the full distance. It does not predict actual picks.

## Data

- **Official GRID data** for development and testing: 728 series and 1,694 games, from 15 January 2025 to 12 October 2026. Its license does not allow redistribution, so it is not in the repository or the public demo.
- **Generated sample data** for the public demo: fictional teams and results from a fixed seed, labelled on every page. Champion names are real.
- **Pools** come from the staff's own CSV or Excel file, or from match history. In the public demo they are generated with the teams, so the 4-in-60 rule applies there only after pressing "Build from match data" on the Pools page.

## How good is the win estimate?

On real matches we trained on 1,197 games up to 1 February 2026 and tested on 363 later games:

| Model | Accuracy | Brier score (lower is better) |
|---|---|---|
| Always choose the blue side | 55.1% | 0.2485 |
| Recent win rate only | 64.2% | 0.2335 |
| **Current model** | **67.5%** | **0.2207** |

It uses recent results, a rating of the five players, and the series score. Each uses only what was known before the game.

**Picks and bans do not move the estimate on real matches.** We tried about ten draft features and none measurably improved predictions, so we left them out. About 1,200 games are too few to measure a modest effect, so this does not show that drafts don't matter. The app says that they are left out in "How accurate is this?".

In the public demo the bar does move with picks, but not with bans. The sample data has a known draft effect built in, so it shows that the feature works, not how real drafts behave.

## How good are the pick and ban suggestions?

Before each of 1,557 past games (653 series) we asked for the advice each team would have seen at the start of the draft, using only matches from earlier days and the earlier games of that series. We compared it with simple rules that name the same number of champions.

| Measure | Rift Tessera | Opponent's most played | Most popular lately, all teams | Any champion in their pool |
|---|---|---|---|---|
| Bans, Game 1: nobody banned it and the opponent picked it | **34.6%** (1,257/3,636) | 19.1% | 30.5% | 9.3% |
| Bans, Games 2 to 5: the same | **36.8%** (1,554/4,225) | 23.1% | 31.5% | 10.8% |
| Picks to take away: the opponent went on to play it, in that game or later | **39.8%** (2,949/7,402) | 36.7% | 31.5% | 26.2% |

**Bans.** The first version of the ban advice scored 20.6% and 19.7%, below the simple rules, so we replaced it. The settings were chosen on matches before February 2026. On the later matches (149 series) the new version scores 33.4% (635/1,904), against 30.7% for the most popular champions and 16.3% (477/2,918) for the first version.

- Most of the gain comes from counting only games where a champion was open. Ranking on that for all teams together, ignoring the opponent, scores 34.3% over all games against our 35.8%. On the later matches the two cannot be told apart (33.1% and 33.4%).
- The later matches had already been looked at while finding what was wrong with the first version, so they are not a fully independent check.
- Only champions that nobody banned are counted: about half of our suggestions, and 41% of the popular ones.

**Picks to take away.** The first version scored 34.8%, below the opponent's most played champions, so we replaced it too, again choosing the settings on matches before February 2026. On the later matches the new version scores 37.8% (718/1,898), against 33.3% for the opponent's most played.

- Ranking only on how likely they are to pick a champion, without the simulation, names about as many (40.2% against 39.8%). The simulation earns its place differently: in the same tests, its picks did more than twice as much to leave the opponent short of comfort picks later, according to our forecast.

This tests whether the advice names the right champions, not whether following it wins games. Only advice at the start of a draft was tested.

To repeat it: `python -m rifttessera.recommend.backtest --data grid` (needs the GRID data), or `--data sample`.

## Limits

- The 363 test games were used to compare model versions, so 67.5% may be slightly optimistic.
- Roles are worked out from play. In 95% of lineups, the result for one game agreed with the players' usual roles. There is no official role list to check against.
- The suggestions were tested on whether they name the right champions, not on wins (see above).
- No professional coach has used the tool yet.
- Macro context covers the early game only. The match data does not record full jungle routes, and the cards rarely find a clear difference between champions.

## Checks

Automated tests cover the Fearless rules, the forecast, the planner, the imports, the model and the pages. Results are repeatable: the same data and seed give the same answer.
