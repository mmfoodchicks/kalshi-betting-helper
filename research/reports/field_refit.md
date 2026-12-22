# The October field refit: what passed, and what each setting does

`research/field_refit.py` (rule written 2026-10-18, before any export after week 1 had been read) was read once on
2026-12-22: `research/data/field_refit.json`. Fitted on the Sunday Millionaires of weeks 10, 11 and 12, tested on
weeks 13 and 15. This page is what that read means. It corrects the first note about it (commit 93a83e4), which
called all three passes improvements waiting to ship.

## 1. The read

Error on each test contest, today's constant -> the refit value.

| Constant | Now | Refit | 12-06 | 12-20 | By the rule |
|---|---|---|---|---|---|
| Stack mix (0 / 1 / 2 / 3+ of the QB's catchers) | 17.4 / 49.0 / 28.9 / 4.7% | 13.7 / 50.5 / 33.4 / 2.4% | 0.104 -> 0.018 | 0.067 -> 0.058 | pass |
| Salary spent | $49,400 | $49,861 | $495 -> $34 | $481 -> $20 | pass |
| Defense against its own quarterback | 8% | 0.35% | 0.0763 -> 0.0002 | 0.0771 -> 0.0006 | pass |
| Top ownership | 38% | 60.8% | 0.020 -> 0.208 | 0.175 -> 0.053 | stays |
| Bring-back | 35% | 37.3% | 0.014 -> 0.037 | 0.092 -> 0.069 | stays |

## 2. What the constants are in the sampler that runs now

The rule compared each constant with a figure of a real field. Two of the three are not that figure.

- **`CL_STACK_DIST` is what its name says**: every simulated lineup draws its stack size from it.
- **`CL_DST_VS_OWN_QB` is the share of the crowd that does not AVOID** a defense facing its own quarterback
  (`careful = rng.random(n) >= dst_own_p`). The rest take one only by chance, so the crowd plays one far less often
  than 8%: 0.39% on the 12-06 board and 0.45% on the 12-20 board, as stamped. The real shares were 0.374% and 0.29%.
  The rule compared 8% (who does not avoid it) with 0.35% (who plays it).
- **`CL_SALARY_USED` steers the calibrated draw only**, as `CL_FIELD_MAX_OWN` does. Since the optimizer field
  (2026-10-18) that draw is a tenth of each player's ownership target and the start of the steering.
  `research/cl_own.py` had said it of its own steered field beforehand: those two "stop steering the board (the pulls
  do), so field_refit reports them rather than ships them".

## 3. Measured (`research/field_refit_effect.py`, one setting changed at a time)

Production's own sampler, calibration and steering on the two test contests' boards; a crowd of 40,000.

| Contest | Changed | Mean salary | Stacks 0 / 1 / 2 / 3+ | Stack error | Defense vs own QB | Top-40 ownership error |
|---|---|---|---|---|---|---|
| 12-06 | nothing (today's settings) | $49,147 | 17.4 / 49.2 / 28.8 / 4.6 | 10.2 | 0.385% | 5.51 |
| 12-06 | stack mix | $49,146 | 13.7 / 50.6 / 33.4 / 2.3 | 1.8 | 0.378% | 5.5 |
| 12-06 | salary spent | $49,169 | 17.4 / 49.0 / 28.9 / 4.7 | 10.4 | 0.378% | 5.46 |
| 12-06 | defense vs own QB | $49,148 | 17.4 / 49.2 / 28.8 / 4.6 | 10.2 | 0.007% | 5.51 |
| 12-06 | **the real contest** | **$49,895** | **14.5 / 50.6 / 32.5 / 2.4** | - | **0.374%** | - |
| 12-20 | nothing (today's settings) | $49,141 | 17.8 / 48.8 / 28.7 / 4.7 | 7.5 | 0.562% | 6.8 |
| 12-20 | stack mix | $49,146 | 14.0 / 50.5 / 33.1 / 2.4 | 5.2 | 0.547% | 6.8 |
| 12-20 | salary spent | $49,231 | 17.3 / 48.7 / 29.2 / 4.8 | 6.8 | 0.477% | 6.88 |
| 12-20 | defense vs own QB | $49,142 | 17.8 / 48.8 / 28.7 / 4.7 | 7.5 | 0.015% | 6.8 |
| 12-20 | **the real contest** | **$49,881** | **16.6 / 50.0 / 31.2 / 2.1** | - | **0.290%** | - |

The first row of each block reproduces the board's own stamps: mean salary $49,171 and $49,141, defense vs own QB
0.39% and 0.45% (12-20 reads 0.56% here, a smaller draw).

- **Stack mix**: closer on both, by a lot on 12-06. Ownership does not move.
- **Salary spent**: the crowd's mean salary moves $22 and $90 of a gap of about $750. The gap is real; this
  constant does not close it. One limit (the Fable review): the calibration behind this row is a short one (one round
  of 4,000-lineup draws; production runs up to four of 40,000), and its draw reached $48,726 and $49,683 of the
  $49,861 it was asked for. On 12-06 the board's own calibration falls short the same way ($48,627 of $49,400: that
  slate cannot meet the ownership and salary targets together). A calibration that hit its target would move the
  crowd somewhat more, but it is a tenth of the ownership target either way.
- **Defense vs own QB**: the crowd goes from near the real share to almost never (0.007% and 0.015%).

## 4. What follows

- The **stack mix** is the one change. **Shipped 2026-12-22** on the owner's yes: `CL_STACK_DIST` (0.137, 0.505,
  0.334, 0.024), the refit to three decimals, and the classic board's `ENGINE` 11. It is a small change: the crowd's
  stacks, and the random draws among our own candidates (two-catcher stacks 35% -> 39% of those). Nothing here shows
  it changes what a lineup wins. The finished classic-field studies (`research/cl_*.py`) drew with the old mix; a
  re-run that should reproduce them passes `stack_dist=(0.174, 0.490, 0.289, 0.047)`.
- **Salary spent** and **defense vs own QB** stay as they are. The rule said a constant ships "only if" it passes;
  passing by the letter is not enough when the number compared is not the number the sampler uses. This departs from
  the rule's intent and is written down for that reason. The rule's text, its read and its decision file are unchanged.
- The **$750 salary gap** is a real miss of the simulated crowd (it leaves about $850 a lineup, the public about
  $110). Closing it takes a salary term inside the steered field, as the showdown candidate S1 has. That is a new
  candidate with its own rule, tested on contests not read yet.
