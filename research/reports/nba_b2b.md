# NBA: minutes on the day after a game

The owner, 2026-12-23: "Does the minutes only matter or the amount of work or how hard they worked matter? Is there a way to
correlate between players who played 35+ minutes and [went off] and other 35 minute players who had a mediocre night", then
"why not while your not doin anything".

## What the seen seasons say (2024-25, 2025-26, 2026-27 to 2026-12-01; exploratory)

Regular starters who had just played 35+ minutes (6,583 games), against what the engine expected of the next one:

| The night before | Next game the next day | Next game after 2-4 days |
|---|---|---|
| Went off (top third, points for the minutes) | -0.65 +/- 0.65 | +0.98 +/- 0.31 |
| Normal | -1.23 +/- 0.58 | +0.08 +/- 0.28 |
| Mediocre (bottom third) | -2.30 +/- 0.62 | -0.85 +/- 0.27 |

- **How well he played adds no tiredness.** The gap between a big night and a mediocre one is the same rested or not
  (difference -0.18 +/- 0.99 points).
- **How long he played does.** Extra minutes lost the next day against the same night followed by rest, everyone in the
  DraftKings pool: +1.08 +/- 0.19 after under 20, +0.15 after 20-26, -0.16 after 26-30, -0.47 after 30-33, -0.86 after 33-35,
  -0.94 after 35-37, -1.20 +/- 0.33 after 37-40.
- **Suggestive only:** after a close game about 1.6 points worse than after a blowout (z 1.4), after 30+ real points about
  1.6 worse than after under 15 (z 1.3). No shot attempts or distance run are in the data, so effort itself is not measured.
- **Sitting out:** 9.9% missed the club's next game when it was the next day, 5.1% otherwise (injuries included). Not modelled
  here.

The minutes model has one back-to-back constant (+0.64 minutes, everyone alike). It cannot tell a man who went 40 from one
who went 12.

## The candidate, and what development rejected

`research/nba_b2b_read.shift`: 0.148 minutes off for every minute over 26 he played the day before, counted to 40.

- **Rejected: a line through every man**, which also ADDS minutes to those who played little. By itself it fitted best; through
  the full simulator (P(play), the 240-minute fill) it made nothing better in 2024-25 (points z -0.2) and turned the reserves'
  small miss the other way (+0.30 to -0.32 points).
- **Compared, one-sided:** over 26, over 28 and over 30, each with its own least-squares slope. Over 26 had the largest gain in
  points and minutes on the two full seasons together (next-day men: points +0.36 +/- 0.14 squared, minutes +0.38 +/- 0.09) and
  left the smallest miss after 35+ and after 30-35 minutes. 2025-26 carries most of it (points z 3.1 against 0.6 in 2024-25).

<!-- B2BPREREG BEGIN -->
PRE-REGISTRATION (research/nba_b2b_read.py, written 2026-12-23 before 2023-24 was opened for this question).

Frozen: K 0.148, FREE 26, CAP 40 (`shift`); `mark`, `_shifted`, `_game`, `score` and `decide` as committed with this text.

Held-out data: the 2023-24 regular season, games dated 2023-12-01 or later (Mountain time) in which at least one man of the
DraftKings population played a game the day before; rows by research/nba_dfs_proj_backtest.py `rows` on 2023-24's cut games
alone (2022-23's are not on hand, hence the start). It was never looked at for this question. Known: the engine's minutes
model was itself fitted on 2022-23 and 2023-24, its back-to-back constant included, so the arm "now" is flattered here, not
the candidate; the play model, the debut prior and the copula were fitted on 2024-25.

Population: g_hist >= 5, m_hat >= 10, a season average (nba_dfs_proj_backtest._pool) on the engine's own projection.
"Next-day men" are those of them who played a game the day before.

Arms: "now" (the engine) and "new" (every next-day man's m_hat moved by `shift`, floor 1), both through nba_dfs_proj.simulate
with production's parameters, 500 worlds a game, the same seed. A man who did not play counts 0 minutes and 0 points.

PASS only if ALL hold, squared errors paired "now" minus "new", SE clustered by game:
(P1) next-day men, simulated mean minutes against the real ones: z >= 2;
(P2) next-day men, simulated mean DraftKings points against the real ones: better (z > 0);
(P3) every man of the population in those games, points: not worse by more than one SE (z >= -1);
(P4) next-day men under "new": the shares below their p10 and above their p90 each inside [0.07, 0.13].

Read ONCE by `read`, which refuses another text or a second read. Expected before the read, from development (optimistic: the
numbers were fitted there): P1 z about 2.8, P2 about 1.6.

A PASS makes it a change that may go into the projection, off the path the registered tests read (their rows and `simulate`
stay as they are), on the owner's word. A FAIL leaves the engine as it is; another shape is a new registration on fresh games.
<!-- B2BPREREG END -->

## The read (2026-12-23 21:41 UTC, once; `research/data/nba_b2b/read.json`): FAIL

The rule was committed (cd3e38a) before the season's rows were built. 283 games, 2,976 next-day men.

| Registered criterion | Result | |
|---|---|---|
| P1 next-day men's minutes, z >= 2 | +0.09 +/- 0.15, z 0.61 | fails |
| P2 next-day men's points, better | -0.002 +/- 0.24, z -0.01 | fails |
| P3 everyone in those games, points, z >= -1 | +0.07 +/- 0.13, z 0.57 | holds |
| P4 tails in [0.07, 0.13] | 0.122 / 0.104 | holds |

**Nothing changes in the engine.** In 2023-24 men who had played 35+ minutes came in 0.65 minutes and 0.39 points under the
engine (475 men); the candidate took off more than that and left them 0.53 points over. The effect is not shown to be zero:
the interval on minutes (-0.20 to +0.39) still holds the development figure (+0.38), and the engine's own minutes model
had 2023-24 in its fit, which flatters it here. It is not confirmed, so it does not ship; another shape, or this one again,
is a new registration on fresh games.
