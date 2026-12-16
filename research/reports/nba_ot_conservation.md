# NBA projection engine: overtime production (registered 2026-12-16)

The owner (2026-12-16): "Preserve the registered February minutes-fill experiment and register the overtime scoring
correction separately."

## The finding (Fable's audit, 2026-12-16; guard NC1 pins it as a known limit)

`nba_dfs_proj.simulate` adds overtime's 25 team-minutes a period correctly. Its usage-conservation factor
f = (ref / vol) ^ eta (eta 1.0 as fitted) is the problem. It measures each world's volume on ALL its minutes, against
the mean over worlds. Two things follow:

- An overtime world's larger volume is scaled straight back, so its extra minutes produce nothing.
- Regulation worlds are scaled UP slightly to pay for it. The mean contains the overtime worlds, so the reference sits
  above a regulation world's volume.

| Run (synthetic roster, committed fits) | Result |
|---|---|
| Overtime forced to 30% of worlds | One-period worlds score 0.9996x regulation worlds, with 10.4% more minutes. Conservation off: 1.108x |
| The committed rate, 4.7%, 5,000 worlds | Means unchanged (51.37 vs 51.40 for a star); a star's p95 about half a point low; a 4+2 stack's p95-p99 1-4 points low |

## The candidate (`nba_ot_candidate.simulate_ot`)

The same function with the conservation measured on REGULATION minutes:

- The reference volume is the mean over worlds of each team's volume at its regulation minutes.
- Each world's factor is computed from its regulation minutes.
- Overtime minutes therefore produce at the conserved regulation rate.

It is built by five exact source substitutions on the frozen `simulate`. `SIMULATE_SHA256` pins the source, and the
candidate refuses to build on any other. It takes no new random draw: a world without overtime is the engine's draw
for draw (guard OT2).

It is a FORK because `simulate` is frozen by the registered fill test (`research/reports/nba_dfs_proj.md` PREREG2,
window 2026-12-03 to 2027-01-31, read once on/after 2027-02-03). This registration does not touch that test, its
code, its window or its read. Its own window starts after the fill window ends.

<!-- OTPREREG BEGIN -->
PRE-REGISTRATION (nba_ot_candidate.simulate_ot, written 2026-12-16 before any game of its window is played).

Frozen: nba_ot_candidate.py as committed with this rule (SIMULATE_SHA256 2cc54c7cc05f905c6ec4e8288c837f154d11508cf538f1752f3f9b65c88e011a, the
five substitutions); research/nba_ot_read.py as committed with this rule.

Window: every regular-season game dated (Mountain time) 2027-02-04 through 2027-04-18, rows by `research/
nba_dfs_proj_backtest.py rows` for 2026 (each date projected before it enters the book), read ONCE by
`research/nba_ot_read.py read`, which refuses before 2027-04-22 UTC. Population: the fill rule's POOL (g_hist >= 5,
m_hat >= 10, a season average). Data: the rows need every player's real minutes and box line; they are built only
from a source the owner has approved by the read date (2026-12-16: ESPN's terms bar automated access and the owner
is deciding). With no approved source by 2027-10-01 the registration lapses UNREAD; it is never read from an
unapproved source.

Arms: the engine (nba_dfs_proj.simulate) and the candidate (nba_ot_candidate.simulate_ot), both with the default
parameters the read finds in nba_dfs_proj.params() (the same fill for both arms -- whichever the February read left
the default), on the same seed per game (nba_dfs_proj._game_seed(20270422, game id)); 1,000 worlds a game, 4,000 for
a game that went to overtime.

Overtime is read from the rows: a game went to k overtime periods when its rows' `periods` is 4 + k (the box's own
period count); k >= 1 is an overtime game.

Adopt the candidate (the conservation of both simulate and simulate_capped measured on regulation minutes, a new
engine version) only if ALL hold:
(P1) on the window's overtime games, each side's predicted team total of its POOL men's fantasy points CONDITIONAL on
the realized k (the mean over the arm's worlds whose team minutes are 240 + 25k) is closer to the real total under
the candidate: the per-side squared error, engine minus candidate, paired, SE clustered by game, z >= 2;
(P2) over every POOL man in the window, the candidate's fantasy-point mean squared error is not worse than the
engine's by more than one SE (paired, clustered by game; z <= 1);
(P3) the candidate's share of POOL men below their p10 and above their p90 each inside [0.07, 0.13].
Otherwise the engine's conservation stays, NC1 keeps pinning it as a known limit, and any new correction is a new
registration on fresh games. The verdict is written to research/data/nba_ot/read.json; any change to the engine is a
commit after it.
<!-- OTPREREG END -->

OTPREREG_SHA256: recorded in `research/nba_ot_read.py` as `PREREG_SHA256`. `read` refuses any other text, a date
before 2027-04-22 UTC, and rows that do not reach the window's end.

## Power, stated before any data

- **The window.** About 530 regular-season games, of which about 6% go to overtime: roughly 30 games, 25-28 of them
  single-period.
- **P1's effect.** About +10% of a side's pool total in an overtime game, roughly +23 points against a residual SD
  of about 33. That puts P1's expected z around 2.6, a pass probability of about 0.7.
- **If P1 misses.** That would be insufficient evidence, not proof that the engine is right.
- **P2 and P3.** These guard against harm. The candidate moves means by hundredths of a point, so neither is expected
  to bind.
- **Multi-period games (Fable's review, measured on the guard's synthetic teams at 4,000 worlds).** P1 conditions on
  the worlds whose team minutes match the realized periods. The measured split was 3,825 regulation, 163 one-period,
  12 two-period and 0 three-period worlds.
  - A real double-overtime game therefore rests on about a dozen worlds.
  - A triple-overtime-or-longer game has none. Its side is skipped, and the read's JSON shows it (`p1_sides` beside
    `overtime_games`).
  - Both arms condition on the same worlds, so the paired difference is not biased by this.
- **One fix before the freeze (Fable's review of 010e5d4).** The first candidate kept each world's regulation minutes
  as a list in side order. A game with one side holding no men skipped that side's entry, so the candidate raised
  IndexError where the engine did not, and one such row would have stopped the whole read. The two substitutions now
  key the minutes by side. The rule text is unchanged. OT2 plays an empty side in both arms.

## What this does not change

- The February fill read: its rule, code, window and read date.
- `nba_dfs_proj.py`, which stays byte-identical.
- The shipped projections, the PC's recalculations and the NC guards.
