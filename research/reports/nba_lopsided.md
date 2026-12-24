# NBA: does the projection overrate starters on underdogs?

The owner, 2026-12-23, after three of the five games in one lineup turned into blowouts: "Could we have known these were gonna
be blowouts? Does vigil take game score into a factor when choosing players?", then "Test underdog cut".

**Answer: no cut. DEVELOPMENT ONLY, no registered read, nothing ships.** `research/nba_lopsided_dev.py` on seasons already seen
(2024-25, 2025-26, 2026-27 to 2026-12-01; 20,890 starts-by-rate, 2,267 games with 10+ behind both clubs). The expected margin is
each club's own season margin before the game plus home court (betting lines for past seasons are not on hand; its miss has an SD
of 14.5 points). 2023-24 was NOT opened for this question.

| Starters expected to | Points over the engine's projection | Minutes |
|---|---|---|
| lose by 9+ | +0.11 +/- 0.27 | -0.42 +/- 0.18 |
| lose by 6-9 | +0.06 +/- 0.27 | -0.10 +/- 0.19 |
| lose by 3-6 | +0.11 +/- 0.25 | -0.10 +/- 0.17 |
| lose by 0-3 | +0.77 +/- 0.22 | +0.44 +/- 0.16 |
| win by 0-3 | +0.57 +/- 0.22 | +0.34 +/- 0.16 |
| win by 3-6 | +0.66 +/- 0.24 | -0.01 +/- 0.17 |
| win by 6-9 | +0.61 +/- 0.24 | +0.04 +/- 0.18 |
| win by 9+ | -0.11 +/- 0.23 | -0.94 +/- 0.18 |

- **Underdogs are not projected too high.** Against their own recent average they do score 1-2 points less, but the engine
  already lowers them (the opponent's defense); what is left of being the weaker side, once the size of the gap is in, is
  +0.005 points per point of margin (z 0.5).
- **What is left is lopsided games, either way:** -0.062 points (z -3.0) and -0.087 minutes (z -5.2) per point of expected
  margin, the same in both full seasons: about 0.4 of a point for a 6.5-point favorite or underdog. Small, and found by looking.
  The minutes model with this term and teammates' minutes (M6) already failed its test on 2025-26
  (`research/reports/nba_matchup.md`).
- **A blowout is mostly not foreseeable.** Favored by 6-9: won by 20+ 18% of the time, lost by 20+ 3%; favored by 0-3: 11% and 7%.
  After the fact a starter who lost by 20+ came in 5.6 under the projection, one who won by 20+ 1.0 over it.

A lopsided-game term on starters' minutes is a candidate for a registered test (2023-24 from 2023-12-01, or new games with the
real pre-game line beside them, which knows who is hurt).
