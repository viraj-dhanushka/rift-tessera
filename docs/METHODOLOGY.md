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
| What to pick | Every comfort pick the opponent has left is tried: the simulation runs with and without us taking it, using the same seed. (With more than 12, a quick pass chooses the 12 that get a full run.) The score is how much more often an opponent then runs short of comfort picks. Champions our own players can play, and that clearly hurt (a rise of at least 5 points), are listed first. Hard Fearless only, because a pick removes nothing from the opponent under other rules. |
| What to ban | Champions the opponent picks most in this game number, with more weight on the ones their player knows best. When that game number has too few games, the count over all games is used. |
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

## Limits

- The 363 test games were used to compare model versions, so 67.5% may be slightly optimistic.
- Roles are worked out from play. In 95% of lineups, the result for one game agreed with the players' usual roles. There is no official role list to check against.
- Pick suggestions have not been tested against what real teams went on to do. They are estimates of pool pressure, not of wins.
- No professional coach has used the tool yet.
- Macro context covers the early game only. The match data does not record full jungle routes, and the cards rarely find a clear difference between champions.

## Checks

Automated tests cover the Fearless rules, the forecast, the planner, the imports, the model and the pages. Results are repeatable: the same data and seed give the same answer.
