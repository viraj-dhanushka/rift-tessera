# GRID data

The hackathon's League of Legends match data from GRID, how Rift Tessera uses it, and what we may do with it.

## Set up

1. Clone the starter repository **beside** this one, never inside it: `stl-hackathon-2026-grid-starter`. Only `lol/` and `meta/` are needed (about 380 MB; the whole clone is about 730 MB). `STL_DATA_DIR` points to another location.
2. Build the local store (about 40 seconds): `python -m rifttessera.data.grid`. Build it again if the app says it was built by a different version. It writes `data/grid/rift.duckdb` (about 2 MB, gitignored).
3. Start the app. It uses the store when it exists.

`RIFT_DATA` chooses the data: `auto` (default), `grid`, or `sample`. **For the public demo use `RIFT_PUBLIC=1`**, which always uses sample data and gives each visitor a private copy ([DEPLOY.md](DEPLOY.md)). Tests always run on sample data and invented events.

## License rules that affect us

Read `LICENSE.md` in the starter repository; this is only a reminder.

- Never commit or upload the data, or any extract, cache or database built from it. This covers `rift.duckdb`.
- Code, charts, screenshots and aggregate results may be committed: the starter repository's README says so. The accuracy figures and game counts below are examples. Section 4b of the license also lets us show results to the judges and organizers and in hackathon demos, and include small excerpts of the data in the submission. Neither names a public video, so ask the organizers before showing real teams' figures there.
- Hackathon use only: no commercial use, and no use of the data or a model trained on it afterwards.
- It is granted to registered, eligible participants.
- AI tools that offer an opt-out from training or retention must have it turned on.

## What is in the store

Each valid series file becomes one match with teams, roles, ordered picks and bans, winner, patch and event. Built on 23 Dec 2026:

| | |
|---|---|
| Files | 745 (17 marked invalid by GRID and left out) |
| Series and games | 728 series, 1,694 games, 15 Jan 2025 to 12 Oct 2026 |
| Hard Fearless | 427 Bo3 and 130 Bo5 |
| Bo1 (standard) | 171 |
| Games left out | 3 (roles not clear) |

## What we work out ourselves

- **Roles.** Rosters are not in role order. The jungler killed the most jungle monsters, the support the fewest minions of the rest, the bot laner stood closest to the support, and mid stood nearer the middle than top. A player's usual role is then used where the five usual roles fit together. This matches the evidence from the single game in 3,218 of 3,381 lineups (95%). An earlier version used map position alone and matched only 74%, because teams swap lanes.
- **Fearless.** No file states the rule set. A Bo3 or Bo5 with no champion picked twice is recorded as hard Fearless.
- **Who drafts first.** Since 2026 this is not always blue. It is read from the recorded draft.
- **Early game.** First blood, objectives and gold are read by the game's own clock, which stops during pauses. First blood and the time of each team's first objective agree with the feed's own records in all 3,388 cases (two teams in 1,694 games), and the first dragon in all 2,864 that the feed marks. Gold is the reading closest to 10 and 15 minutes, at most 15 seconds away.
- **Jungle start.** Camps are not recorded. The start comes from where the jungler stands in the first 35 seconds after the camps appear. It is clear in 3,238 of 3,388 cases (96%): 3,038 in one half of the map and 200 in the opponent's jungle. The rest are left out. As a check, about a minute later the jungler was at a camp in the other half in 87% of the cases where they were at one of their own camps.
- **Pools.** From each player's last 60 games: comfort is 4 or more picks, playable 2 to 3, emergency 1. This is a rule of thumb, not a coach's judgement.

## Win model on GRID data

A logistic regression on three things known before the draft: recent win rate, a player-based rating that accounts for opponents, and the score of the series so far. Ratings and form use only earlier days. Trained on 1,197 games up to 1 Feb 2026, tested on 363 games from 2 Feb to 12 Oct 2026:

| Model | Accuracy | Brier (lower is better) |
|---|---|---|
| Always choose the blue side | 55.1% | 0.2485 |
| Recent win rate only | 64.2% | 0.2335 |
| First version (recent win rate and draft features) | 62.8% | 0.2318 |
| **Current model** | **67.5%** | **0.2207** |

The gain over the first version is 0.0111, 95% interval 0.0020 to 0.0212 (resampling whole series).

**Picks and bans do not move the estimate.** Features were chosen on games before February 2026 only, predicting each period from the ones before it. In that test the first version's draft features made predictions worse than recent win rate alone (0.2225 against 0.2180). These did not help either: champion win rate, player and champion record, experience, lane matchups, champion pairs, and comfort picks left after the series' locks. On the test games, adding the draft features to the current model makes it slightly worse, by 0.0008, interval -0.0005 to 0.0020: no measurable difference. (With an earlier feature for bans of comfort picks it gained 0.0007, interval -0.0012 to 0.0027. That feature was removed because it never helped measurably.)

This does not show that drafts do not matter. With a planted effect, the same test found a strong draft effect only about half the time, so about 1,200 games are too few to measure a modest one. The model card in the app repeats the draft comparison each time the model is trained. `HistoryRule(use_draft=True)` puts the draft back.

The test games have now been used to compare models. Judge further changes on the earlier games, and treat any new score on these as slightly optimistic.

## Do champions change a team's early game?

Rarely in a way we can measure. We looked at the 12 most played champions of each of the 44 teams. Of the 454 cards with at least 5 games, 11 (2.4%) name a clear difference. The rule allows up to 5% by chance alone, so those 11 may not be real. The cards say this, and are context for a coach, not advice.

## Known limits

- The replayed demo series is in the data, so its pools, scouting and win estimate include that series' later games. The banner says so. The test scores above are not affected.
- Zaahen and Locke are missing from `champions.yaml`. With GRID data they are added from the matches.
