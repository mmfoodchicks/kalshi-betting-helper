# The showdown opponent field: development, and a registered test (2026-12-02)

Module `research/sd_field.py`; development table `research/data/sd_field/dev.json`; registration
`research/data/sd_field/prereg.json` and `research/reports/sd_field_protocol.md` (never edited after their
commit). Research only: no board, no payout and no EV figure changes, and `field_duplication`, expected copies
and every showdown dollar figure stay experimental.

**Summary.** The served showdown field is 2.4-12x too flat on every showdown read (collision 0.08-0.41x real)
and expects about a tenth of the real copies of the builds the public piles into. Turning its one knob up fixes
the collision and makes ownership WORSE. A two-component field (an optimizer cluster mixed with a remainder
steered toward the best-lineup share) reaches the public's collision on 7 of 9 development contests and cuts the
captain and flex ownership error on all 9, but still gives the public's top builds a quarter to a half of their
real copies. It is registered as S1 and will be judged on the next eight $1M+ showdowns; the copies criterion is
expected to fail.

## 1. What was asked, and the data

The owner (2026-11-30), on the Sunday-night LV @ CLE field (contest 198214967): 9,641 distinct lineups, 90.4% of
entries sharing theirs, the most-copied build 683 copies, Watson a 28.6% captain on the board against 15.7%,
Fannin 4.7% against 11.7%. Approved: a pre-registered test of the showdown field.

Development used ONLY committed data: the nine showdown summaries in `research/data/dk_fields/` (196786588,
196786690, 197912905, 198005475, 198130093, 198150093, 198174394, 198214967, 198215064; for the three whose
summary predates `most_copied`, the 20 most-copied builds in `research/data/dk_mech/<cid>.json`; the two October
contests have none), each against the board served for it (`errors/tourney-<dg>.json` on the data branch, built
6-109 minutes before lock). No standings export was read for it. All nine were already read by `sd_dup`,
`dk_mech`, `sd_kickers` or the 2026-11-30 look, so none can test anything.

Prior work, not repeated (`dk_mech.md` section 0): a temperature fitted by likelihood (s7_beta), the
33-parameter entrant mixture (dk_mix: failed), the one-night knob (sd_dup). No outside source was used.

## 2. Definitions (the code: `sd_field.measures`)

- **Field.** A probability over the served board's own universe (every legal 1 CPT + 5 FLEX of the board's
  players; each universe rebuilt to the board's stamped `lineups_legal`, and F0 to its stamped beta).
- **Collision ratio.** Sum f^2 over the universe / the real distinct-entry pair collision.
- **Captain / flex MAE.** Mean |model - real| points over the union of the board's players and the summary's
  40 listed players (a real player the universe cannot hold counts in full).
- **Covered.** Of the real 20 most-copied builds, how many are among the field's 200 most probable lineups.
- **Copies ratio.** Entries x field weight / real copies, the median over the 20.

## 3. How the constants were chosen

On the five FIT contests (196786588, 196786690, 197912905, 198005475, 198150093), by one equal-weight loss:
mean |log2 collision ratio| + mean |log2 median copies ratio| + mean (20 - covered) / 10 + mean captain MAE /
F0's + mean flex MAE / F0's. S2: a 4 x 5 grid (top share 0.3-0.9%, salary term 0-1.2); the minimum, 4.79, is at
the grid's salary edge. S1: about thirty cells walked by hand, not a full grid; cells within 0.02 of the
minimum (4.74) were broken toward the smaller cluster and then the smaller salary error. The loss is nearly
flat across S1's good cells and S1's best barely beats S2's: the loss does not separate them, the ownership
columns below do. The other four contests (CHECK) were looked at once the constants were chosen. Everything is
in sample: expect shrinkage.

What the walk found. (a) Any one field of the form exp(beta x projection + c x salary + per-player pulls) is
fixed by its ownership alone, because projection and salary are sums over players: steered onto flatter
ownership, every knob gave a collision of 0.07-0.40x real (guard SF2b). (b) A small very hot cluster matches
the collision and none of the copies (median ratio 0.14): the public's top builds are not our projection's top
lineups (`dk_mech`: rank 108-9,074). A large mild cluster does better on both.

## 4. Development results (frozen constants; `dev.json`)

| contest | real collision | F0 ratio | S1 ratio | S2 ratio | captain MAE F0 / S1 / S2 | flex MAE F0 / S1 / S2 | covered F0 / S1 / S2 | copies ratio F0 / S1 / S2 |
|---|---|---|---|---|---|---|---|---|
| DAL @ GB (fit) | 5.05e-4 | 0.41 | 1.31 | 1.56 | 1.24 / 1.00 / 1.35 | 3.63 / 2.98 / 3.85 | - | - |
| WAS @ SF (fit) | 6.32e-4 | 0.36 | 1.43 | 1.74 | 1.17 / 1.04 / 1.29 | 4.44 / 3.96 / 4.36 | - | - |
| IND @ HOU (fit) | 8.04e-4 | 0.13 | 0.50 | 0.68 | 1.21 / 0.86 / 1.18 | 3.09 / 2.87 / 2.91 | 11 / 14 / 14 | 0.08 / 0.21 / 0.28 |
| CIN @ WAS (fit) | 9.06e-4 | 0.17 | 0.59 | 0.66 | 1.31 / 0.80 / 1.29 | 2.75 / 2.53 / 2.68 | 15 / 18 / 18 | 0.12 / 0.38 / 0.39 |
| GB @ LAR (fit) | 5.70e-4 | 0.29 | 0.93 | 1.09 | 1.11 / 0.82 / 1.12 | 3.34 / 2.57 / 3.13 | 6 / 10 / 11 | 0.11 / 0.21 / 0.28 |
| KC @ BUF (check) | 6.14e-4 | 0.24 | 0.86 | 0.94 | 0.81 / 0.57 / 0.79 | 3.13 / 2.73 / 2.69 | 11 / 14 / 16 | 0.12 / 0.28 / 0.37 |
| DEN @ PIT (check) | 1.48e-3 | 0.08 | 0.31 | 0.36 | 0.94 / 0.67 / 0.89 | 3.09 / 2.16 / 2.95 | 14 / 17 / 15 | 0.09 / 0.20 / 0.21 |
| LV @ CLE (check) | 8.67e-4 | 0.21 | 0.92 | 1.10 | 1.01 / 0.87 / 1.10 | 3.15 / 2.56 / 2.72 | 9 / 11 / 11 | 0.09 / 0.27 / 0.30 |
| CAR @ TB (check) | 6.64e-4 | 0.29 | 1.24 | 1.34 | 0.83 / 0.62 / 0.94 | 2.76 / 2.10 / 2.57 | 13 / 15 / 14 | 0.22 / 0.55 / 0.49 |

Under the registered criteria (protocol section 4), contests held of those that can be judged:

| | P1 collision within 2x | P2 covered 10+ and copies within 2x | P3 captain -0.12 and flex -0.25 vs F0 |
|---|---|---|---|
| F0 (served) | 0 of 9 | 0 of 7 | - |
| **S1** | 7 of 9 | 1 of 7 | 7 of 9 |
| S2 | 8 of 9 | 0 of 7 | 0 of 9 |

Reading it. F0's "covered" is not bad (6-15 of 20): the served field ranks the public's builds high and gives
them far too few copies (median 0.08-0.22 of real). S2 buys the collision by concentrating ownership, and its
captain MAE is worse than F0's on 5 of 9. S1 is the only one closer on ownership. Salary: F0 leaves $600-2,500
too much, S1 within $700 on all 9, S2 up to $1,200 the other way. DEN @ PIT (collision 1.5e-3,
1,206 copies of one build) is outside every field. One caution on the copies ratio: the 20 builds are chosen
FOR being copied, so even a correct field reads below 1 on them; the 0.5 floor allows for that, and S1 still
misses it.

The LV @ CLE facts again: Watson captain 28.6% served, 15.7% real; Fannin captain 4.7% served, 11.7% real
(the best-lineup shares were 19.0% and 8.3%, and S1's target is halfway).

## 5. The registered test

`research/reports/sd_field_protocol.md`: the next eight $1M+ NFL showdowns locking after the registration,
each read once from the served board and the committed final summary; P1, P2, P3 each need 6 of 8.
"Showdown field calibrated" = all three for S1 (P2 expected to fail). "Concentration and ownership improved" =
P1 and P3. Reads and skips are recorded below as they fall; nothing above is edited.

## 6. Reads

**5 of 8 (2026-12-25; the first four 2026-12-22). No verdict until all eight.** Each from the served board on the data branch (built before
lock, the last automatic build) and the owner's final export, summarized as the PC does; `research/data/sd_field/
read_<contest>.json` holds every figure. The columns are section 4's.

| contest | real collision | F0 ratio | S1 ratio | S2 ratio | captain MAE F0 / S1 / S2 | flex MAE F0 / S1 / S2 | covered F0 / S1 / S2 | copies ratio F0 / S1 / S2 |
|---|---|---|---|---|---|---|---|---|
| KC @ LAR, 12-03 | 3.76e-4 | 0.52 | 1.83 | 2.26 | 1.45 / 1.16 / 1.65 | 3.48 / 2.79 / 3.90 | 5 / 5 / 5 | 0.06 / 0.06 / 0.09 |
| BUF @ GB, 12-13 | 3.20e-4 | 0.52 | 1.78 | 1.99 | 1.47 / 0.93 / 1.49 | 2.88 / 2.27 / 2.95 | 6 / 6 / 6 | 0.09 / 0.15 / 0.23 |
| PIT @ JAX, 12-14 | 4.66e-4 | 0.31 | 1.28 | 1.55 | 1.98 / 1.42 / 1.95 | 4.15 / 3.40 / 4.06 | 9 / 10 / 10 | 0.11 / 0.23 / 0.32 |
| SF @ LAC, 12-17 | 4.75e-4 | 0.40 | 1.59 | 1.79 | 1.43 / 1.17 / 1.44 | 4.54 / 3.37 / 4.56 | 7 / 7 / 7 | 0.10 / 0.15 / 0.20 |
| HOU @ PHI, 12-24 | 4.49e-4 | 0.39 | 1.27 | 1.40 | 1.63 / 1.25 / 1.54 | 3.71 / 3.08 / 3.33 | 3 / 5 / 7 | 0.06 / 0.13 / 0.20 |

| | P1 collision within 2x | P2 covered 10+ and copies within 2x | P3 captain -0.12 and flex -0.25 vs F0 |
|---|---|---|---|
| F0 (served) | 2 of 5 | 0 of 5 | - |
| **S1 (primary)** | 5 of 5 | 0 of 5 | 5 of 5 |
| S2 | 4 of 5 | 0 of 5 | 0 of 5 |

So far, as registered: S1 holds P1 and P3 everywhere and P2 nowhere (P2 was expected to fail). To pass, P1 and P3
must each hold on 6 of the 8, so on 1 of the 3 still to come. The smaller claim ("concentration and ownership
improved") is what is left in reach; "showdown field calibrated" is not: P2 can reach at most 3 of 8. Nothing
changes a board, and nothing about the candidates changes between reads (`sd_field.py` and the protocol are pinned).

**Skipped** (protocol section 1: a slate missing an input is skipped with its reason, never replaced by choice).
The first three the owner had entered: on 2026-12-22 DraftKings served an empty file (0 bytes) for each, so it had
cleared them. The last two the owner never entered, and DraftKings shows standings only to a contest's entrants.

| slate | contest | why |
|---|---|---|
| HOU @ PIT, 12-06 | 198502028 | no export: cleared by DraftKings before it was downloaded |
| DAL @ SEA, 12-07 | 198502097 | the same |
| MIN @ NE, 12-10 | 198629234 | the same |
| DET @ MIN, 12-20 | 198946261 | no export: the owner had no entry in it |
| NE @ KC, 12-21 | 198946367 | the same |

A game the owner does not enter is a skip, recorded here, and nobody is asked to enter one for the test: with fewer than
eight reads by the Super Bowl the test is INCOMPLETE and claims nothing (protocol section 1). The reads and the skips
are every showdown whose largest contest was $1M or more among the boards on the data branch since the registration (the
PC builds one for each of $500,000 or more). How long DraftKings keeps an export is not known exactly: 12-10's was gone
twelve days later, and the two of 12-13 and 12-14 were written on game night, so they may have been downloaded then. For
a game the owner entered, ask the morning after.
