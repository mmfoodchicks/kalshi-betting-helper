# Live audit, 2026-12-02: every live model against Kalshi's pre-game price and the outcomes

*Read-only. Nothing in production, no weight, constant, registration or pinned file was changed, and no
registered read was run. Data: the `sim-history` branch at `84249e7` (snapshot 2026-12-02 12:41 UTC), plus
fourteen public requests (Sleeper's weekly box and ESPN's scoreboard, weeks 7-13) for the NFL outcomes.
Scripts and their outputs: `research/live_audit_2026_12/`.*

## 0. The short version

1. **Kalshi's price beats every game model that has an SE to read.** NFL drive model +0.051 +/- 0.016 nats
   a row (72 games since week 9), NBA +0.048 +/- 0.016, NHL +0.026 +/- 0.007, college +0.020 +/- 0.004,
   soccer +0.050 +/- 0.007. Positive = Kalshi closer; SEs clustered by grading day (section 1 says how).
   The one bucket that beats its price is tennis, on the two ITF series only, against thin books.
2. **NFL-DRIFT is mostly a SHAPE error in the slate sim's player props, and Kalshi was right.** On 18,925
   graded prop rungs (86 games, weeks 7-12) the sim's log loss is 0.021 +/- 0.004 worse than Kalshi's mid.
   Its prop distributions are too narrow: rungs it prices at 7% hit 11%, rungs at 93% hit 87%
   (calibration slope 0.80; Kalshi's 0.96). Sleeper's frozen MEANS were unbiased on these players.
   **Totals are the exception**: the alarm rings (+3.1 points) but the outcomes side with neither.
3. **Three faults in the record's plumbing matter to registered reads.** The `nba_deep` and `nhl_deep`
   shadow rows are logged on 6 days of 34 (the 400-game B4/H2 reads cannot arrive); tennis grades about
   14 days late (the 2027-01-01 tennis read would see December only to mid-month); about 3,300 college
   picks sit ungraded with no route to a grade.
4. **The game-bucket calibrator adopts corrections on noise.** `calibrate._fit`, run unmodified on synthetic
   seasons of a perfectly calibrated 145-game model, adopts a correction in 39.5% of seasons (79 of 200),
   most often the grid floor T = 0.80 -- exactly what the NFL bucket holds today.
5. **Due now:** C1 (the book against Kalshi) has passed its count floor for NBA, NHL and college;
   `nfl_prop_anchor`'s test weeks (8-10) are complete and unread; `nfl_trim` is six weeks past its last run.

## 1. Each bucket against the price it was logged beside

### 1.1 What the numbers are

`errors/sharp-latest.json` is `predlog.vs_market`: per bucket, the model's and the market's mean log loss and
Brier on the SAME graded rows that carry a price. Read from the function, not the file:

- **The price** (`mkt`) is Kalshi's two-ask de-vig at the row's FIRST logging (`predlog.log_many`,
  first write wins), not the close. For NFL and college that is the week board's first pass, days out.
- **Game buckets hold both sides of each moneyline**: two mirrored rows a game. Games = rows / 2.
- **The model's figure is the RAW model** (the drive sim, the possession sim), not the card's headline.
  The headline is calibrated, blended and, for NBA/NHL, anchored 93% on Kalshi.
- **Shadow buckets** (`*_deep`, `*_book`, `soccer_dk`, `tennis_model`, `ufc_model`) are graded off the
  owning row's settlement, each beside the Kalshi price of its own logging pass.

The file carries no rows and no SE. The data branch holds 97 snapshots of it since 2026-10-29, so
`sharp_history.py` differences the running sums (n x mean) and pools the newly graded rows by UTC day.
"Window" below is the rows graded since the first snapshot; the SE is a ratio-estimator SE clustered by day.
Limits: the means are published to 4 decimals (adds a little noise to each block); the block is the grading
day, not the event day; rows graded before 10-29 have no SE at all.

### 1.2 The table

Diff = model log loss minus Kalshi's. **Positive = Kalshi closer.**

| bucket | graded rows with a price (games) | all-time diff | window rows / days | window diff +/- SE | z |
|---|---|---|---|---|---|
| nfl (drive sim) | 290 (145) | +0.0195 | 144 / 20 | +0.0510 +/- 0.0155 | 3.3 |
| nfl_deep (shadow) | 198 (99) | +0.0215 | 144 / 20 | +0.0194 +/- 0.0197 | 1.0 |
| nfl_book (DraftKings, shadow) | 144 (72) | +0.0071 | 114 / 16 | +0.0058 +/- 0.0038 | 1.5 |
| cfb | 1,100 (550) | +0.0176 | 1,046 / 21 | +0.0196 +/- 0.0035 | 5.6 |
| cfb_ats | 911 | +0.0007 | 878 / 20 | +0.0005 +/- 0.0010 | 0.5 |
| cfb_book (shadow) | 1,080 (540) | -0.0021 | 1,026 / 21 | **-0.0019 +/- 0.0005** | -4.0 |
| nba | 528 (264) | +0.0519 | 422 / 31 | +0.0476 +/- 0.0158 | 3.0 |
| nba_deep (shadow) | 180 (90) | -0.0085 | 102 / 9 | -0.0369 +/- 0.0324 | -1.1 |
| nba_book (shadow) | 414 (207) | +0.0097 | 378 / 28 | +0.0102 +/- 0.0039 | 2.6 |
| nhl | 646 (323) | +0.0275 | 452 / 33 | +0.0263 +/- 0.0068 | 3.9 |
| nhl_deep (shadow) | 252 (126) | +0.0154 | 146 / 13 | +0.0230 +/- 0.0118 | 2.0 |
| nhl_book (shadow) | 432 (216) | -0.0013 | 392 / 30 | -0.0012 +/- 0.0024 | -0.5 |
| soccer (three-way rows) | 7,902 | +0.0414 | 6,006 / 35 | +0.0498 +/- 0.0067 | 7.5 |
| soccer_dk (shadow) | 6,843 | +0.0003 | 5,547 / 35 | -0.0001 +/- 0.0009 | -0.1 |
| soccer_btts | 2,109 | +0.0066 | 1,876 / 35 | +0.0074 +/- 0.0046 | 1.6 |
| tennis (the blend) | 49,518 (24,759) | -0.0261 | 16,694 / 35 | **-0.0235 +/- 0.0028** | -8.3 |
| tennis_model (raw, shadow) | 7,476 (3,738) | -0.0233 | 7,374 / 20 | -0.0252 +/- 0.0075 | -3.4 |
| ufc (the blend) | 96 (48) of 509 graded | +0.0042 | 50 / 3 | too few days | -- |
| ufc_model (raw, shadow) | 96 (48) | +0.0677 | 50 / 3 | too few days | -- |
| golf | 125 of 483 graded | +0.0265 | no new priced rows | -- | -- |
| nfl_pre | 62 (31) | -0.0149 | season over | -- | -- |
| wnba | 0 priced | -- | -- | -- | -- |

MLB (season over, sims paused since 10-16; aggregates only, no SE possible): the model loses to the price in
9 of 12 buckets -- `mlb_ks` +0.0318 (4,699 rows), `mlb_total` +0.0217 (4,604), `mlb_hrr` +0.0067, `mlb_hit`
+0.0059, `mlb_bases` +0.0056, `mlb_hr` +0.0055, `mlb` +0.0045, `mlb_rbi` +0.0041, `mlb_runline` +0.0030 --
and is nominally ahead in `mlb_sb` -0.0037 (2,594), `mlb_extras` -0.0023 (425) and `mlb_rfi` -0.0004 (436).

### 1.3 Reading it

- **NFL.** The whole-season figure (+0.0195 on 145 games) hides a turn: the first 73 games (weeks 1-8) were
  about -0.011 (model slightly ahead), the 72 since are +0.051 +/- 0.016. The row-level export
  (`nfl_pairs.py`, 99 games since 10-16) agrees on direction with a week-clustered SE: +0.031 +/- 0.017
  at logging, +0.036 +/- 0.019 against Kalshi's close. The NFL tab's own benchmark
  (`store.market_benchmark`, 146 picks) reads 0.6222 against Kalshi's 0.5943, favourites 67.8% vs 70.5%.
  Small sample: one bad stretch of 72 games. It is the same sign `game_xref.md` found over 2024-26.
- **College.** The raw model loses by 0.020 (z 5.6). The headline has been Kalshi-anchored since 10-29, so
  this is the record of the figure shown beside it. `cfb_ats` is a coin against its price, as designed.
- **DraftKings beside Kalshi (the C1 buckets).** College: the book is ahead by 0.0019 +/- 0.0005 (z -4.0,
  513 games in the window). NBA: Kalshi is ahead by 0.0102 +/- 0.0039 (z 2.6). NHL and NFL: no difference.
  These are this audit's block estimates, NOT the registered C1 read (section 3).
- **NBA / NHL.** Both raw models lose clearly. The headline anchor (`model_trust.anchor`, effective weight
  0.066 / 0.065) already hands 93% to Kalshi, which is the right side of this evidence.
- **Soccer.** The goals model loses by 0.050 (z 7.5); DraftKings' de-vigged line and Kalshi's price are
  indistinguishable (-0.0001 +/- 0.0009 on 5,547 rows). `MODEL_WEIGHT` 0 is what the record supports.
- **Tennis.** The only win, and it lives in two series. By series (window, day-clustered):

  | series | blend diff +/- SE | raw model diff +/- SE |
  |---|---|---|
  | ITF women (KXITFWMATCH) | -0.0442 +/- 0.0050 | -0.0722 +/- 0.0169 |
  | ITF men (KXITFMATCH) | -0.0219 +/- 0.0038 | -0.0260 +/- 0.0104 |
  | ATP (KXATPMATCH) | -0.0139 +/- 0.0076 | +0.0207 +/- 0.0278 |
  | WTA (KXWTAMATCH) | -0.0054 +/- 0.0078 | -0.0056 +/- 0.0206 |
  | ATP Challenger | +0.0056 +/- 0.0054 | **+0.0334 +/- 0.0119** |
  | WTA Challenger | +0.0097 +/- 0.0091 | +0.0426 +/- 0.0255 |

  The raw model beats the ITF price and LOSES on the Challengers (z 2.8 on the men's). The comparator is a
  two-ask de-vig at first logging; ITF books are the thinnest Kalshi lists, and the close moves toward the
  model by 4.5c on average (`close_report`: 55.6% toward, 4,317 rows). That pattern fits a soft early quote
  as well as it fits skill, and nothing here says the price was fillable. A hypothesis, not an edge.
- **UFC, golf.** 48 fights and 125 priced rows: nothing to conclude. Only 96 of 509 graded UFC rows and 125
  of 483 golf rows carry a price (the price columns arrived 2026-10-29).

### 1.4 Calibration

Reliability by decile is NOT available for the predlog buckets: the export carries no rows and no bins. What
can be read:

- **The fitted calibrators** (`calib-params-latest.json`, `[T, q0, b, n]`; T divides the log-odds, so the
  implied slope is 1/T): `nhl` T 1.95 (slope 0.51, the raw model strongly over-confident), `tennis` T 0.68
  (slope 1.47, the blend under-confident), `nfl` T 0.80 (slope 1.25), `cfb` T 0.90 (1.11), `nba` identity.
  Section 4.2 explains why the NFL and college entries deserve little trust.
- **NFL, row level** (`nfl_pairs.py`, 99 games): slope of the drive sim 1.13 +/- 0.31, the deep engine
  0.91 +/- 0.24, Kalshi at logging 1.22 +/- 0.29, DraftKings 1.57 +/- 0.39 (72 games). Every figure,
  Kalshi's included, was under-confident on this stretch: favourites ran hot. None is distinguishable
  from 1.
- **NFL headline, four bands** (`nfl-record-latest.json`, 174 graded picks): said 55.4 / 64.1 / 74.4 / 84.8,
  won 55.4 / 68.8 / 71.9 / 81.8. No visible miscalibration.
- **College headline** (1,004 graded picks, mixed eras: before 10-29 the compressed engine, after it the
  Kalshi anchor): said 55.5 / 64.8 / 74.8 / 88.0, won 67.1 / 67.6 / 73.3 / 92.4. The 50-60% band won 67.1%
  on 210 picks, 3.6 SE over what it said.
- **Matchups engines, by decile** (section 4.4).

## 2. NFL-DRIFT against the outcomes

### 2.1 What the alarm measures

`nfl_props_log.drift`: per leg type, the mean of (the slate sim's figure minus Kalshi's mid) over liquid
rungs of games still ahead, in PROBABILITY points, not yards. It rings at 4 points across 4 games and 30
rungs. The 7-day ledger holds 427 rings: Total 209 (latest +4.1), Rush Yds 193 (-4.8 to -5.4), Receptions 25
(-6.1). A ringing type is priced at Kalshi's number by the combo maker (`nfl_game_sim.drift_types`).

### 2.2 The graded rungs

`nfl_drift.py`: every rung in the frozen logs of weeks 7-12 (86 games, all final), close sighting (frozen at
least 5 minutes before kickoff). Outcomes from Sleeper's box and ESPN's finals. Each rung weighted
1 / rungs of its ladder, SE clustered by game, as `mx_record` does. 238 prop rungs skipped as void (the
player has no row with a recorded stat that week).

| type | rungs | ladders | log loss: sim | Kalshi | diff +/- SE | z | gap (sim - mid) | sim bias +/- SE | Kalshi bias +/- SE |
|---|---|---|---|---|---|---|---|---|---|
| **Rush Yds** (rings) | 3,556 | 515 | 0.5719 | 0.5479 | +0.0240 +/- 0.0103 | 2.3 | -3.4 | **-3.1 +/- 1.4** | +0.3 +/- 1.4 |
| **Receptions** (rings) | 4,374 | 1,057 | 0.5819 | 0.5593 | +0.0226 +/- 0.0080 | 2.8 | -3.9 | -1.4 +/- 1.2 | **+2.5 +/- 1.2** |
| **Total** (rings) | 1,562 | 86 | 0.5202 | 0.5265 | -0.0064 +/- 0.0092 | -0.7 | +3.1 | +1.9 +/- 3.3 | -1.2 +/- 3.3 |
| Rec Yds | 7,638 | 1,087 | 0.5967 | 0.5711 | +0.0256 +/- 0.0068 | 3.7 | -3.0 | **-2.8 +/- 1.1** | +0.1 +/- 1.1 |
| TD | 1,934 | 1,468 | 0.4387 | 0.4196 | +0.0191 +/- 0.0033 | 5.8 | +0.4 | +0.5 +/- 0.9 | 0.0 +/- 0.9 |
| Pass Yds | 1,423 | 172 | 0.5012 | 0.5022 | -0.0010 +/- 0.0109 | -0.1 | +1.0 | +1.0 +/- 2.5 | -0.1 +/- 2.5 |
| Spread | 2,134 | 172 | 0.4856 | 0.4646 | +0.0210 +/- 0.0085 | 2.5 | +1.0 | -0.3 +/- 1.8 | -1.2 +/- 1.8 |
| ML | 172 | 86 | 0.5874 | 0.5517 | +0.0356 +/- 0.0113 | 3.2 | 0.0 | -- | -- |
| all props | 18,925 | 4,299 | 0.5323 | 0.5109 | +0.0214 +/- 0.0040 | 5.4 | -1.9 | -1.2 +/- 0.8 | +0.7 +/- 0.8 |

Gap and bias are in probability points; bias = figure minus outcome (negative = the figure ran low). The
first pre-game sighting gives the same picture (all props +0.0227 +/- 0.0041).

### 2.3 The answer, type by type

- **Rush Yds: a model fault the outcomes confirm.** Kalshi's mid was unbiased (+0.3); the sim ran 3.1 points
  low and lost 0.024 nats a ladder. Not uniform by week: in weeks 7-10 Kalshi ran about 2 points high and
  the sim about 1 low; in weeks 11-12 rushing ran over both (sim -5.9 and -9.1, Kalshi -1.8 and -5.3).
- **Receptions: both are off, the sim loses on shape.** The LEVEL splits the gap: Kalshi's mid ran 2.5 points
  high (2.1 SE), the sim 1.4 low. The sim still loses 0.023 nats because of its shape (below).
- **Totals: not confirmed either way.** The sim sits 3.1 points above Kalshi on overs; the outcomes put the
  truth between them, and the log losses are equal (-0.006 +/- 0.009, the sim nominally ahead). 86 games
  cannot separate a 3-point level gap. The alarm is right to price the leg at Kalshi's number, and wrong as
  evidence that the sim's total level needs a cut.
- **The shape.** The sim's prop distributions are too narrow. Reliability at the close (weighted ladders):

  | figure said | sim: hit (all props) | Kalshi: hit |
  |---|---|---|
  | under 10% (7.1% / 6.7%) | 11.2% | 6.3% |
  | 10-25% (16.8% / 16.9%) | 19.8% | 17.4% |
  | 25-40% | 32.8% | 31.0% |
  | 40-60% | 48.3% | 47.6% |
  | 60-75% | 62.7% | 62.9% |
  | 75-90% (82.0% / 81.3%) | 75.1% | 80.7% |
  | 90%+ (92.7% / 91.9%) | 87.1% | 89.6% |

  Calibration slope (y on logit of the figure; 1 is calibrated, under 1 is over-confident): sim 0.69
  receiving yards, 0.73 receptions, 0.78 TD, 0.83 rushing yards, 1.12 passing yards; Kalshi 0.93, 0.96,
  1.06, 0.91, 1.03. Kalshi's ladders hold more rungs above a player's median than below it, so a
  too-narrow distribution reads as a negative mean gap: that is the drift the alarm sees.
- **It is not Sleeper's mean.** On the same players (those with a Kalshi ladder who played), Sleeper's
  frozen projection minus the box: rushing +0.6 +/- 1.0 yards, receiving +0.4 +/- 0.8, receptions
  +0.03 +/- 0.06, passing +5.2 +/- 5.9. `nfl_rush_model.md`'s "2026 rushing ran under Sleeper's line" was
  weeks 1-6; it did not continue on prop-listed players in weeks 7-12.
- **In-sample blend.** The weight on the sim that minimises the weighted log loss beside Kalshi's mid:
  0.15 rushing and receiving yards, 0.20 receptions, 0.55 passing yards, 0.00 TD, spread and ML. The combo
  maker's priors already sit near that (`_MODEL_TRUST` 0.6 on yardage and receptions is a model weight of
  0.17-0.25 across book quality; TD 0.4 is 0.12-0.18). They are sensible; TD's could be lower.

### 2.4 The trims, on their own definition

`research/nfl_trim.py`'s player ratio (sum actual / sum Sleeper, players projected at or over the sim's prop
floor who played), recomputed on weeks 7-12 from the FROZEN projections (week-jackknife SE):

| stat | shipped `_PROJ_BIAS` (fit on weeks 1-6) | weeks 7-12 |
|---|---|---|
| receptions | 1.025 | 0.945 +/- 0.011 |
| passing yards | 1.011 | 0.977 +/- 0.011 |
| receiving yards | 0.986 | 0.954 +/- 0.022 |
| rushing yards | 0.922 | 0.974 +/- 0.047 |

Receptions and passing have moved by several SEs; rushing has not moved detectably. This is descriptive
(the harness reads Sleeper's projection endpoint, this reads the frozen copy). The report's own instruction
is to re-run the harness "every few weeks"; the last run was 2026-10-19.

## 3. Registered reads: due now, due soon, and what each still needs

From `research_registry.listing()` on 2026-12-02 (33 entries: 4 read, 20 sealed, 8 waiting, 1 readable),
checked against the data branch.

| read | rule | where it stands | what it needs |
|---|---|---|---|
| **NFL deep weight** | 100 graded games | 99 games graded, 113 logged | being run by the orchestrator; not touched here |
| **C1, the book vs Kalshi** | 10 dates AND 150 games a league | **met**: NBA 207 games / 28+ days, NHL 216 / 30, college 540 / 21. NFL 72 of 150 (about week 17) | row-level pairs by date. The route is generic (`/api/predlog/paired?owner=nba&shadow=nba_book`) but the workflow pulls only `owner=nfl` |
| **nfl_prop_anchor** | select weeks 6-7, test weeks 8-10 | test weeks complete since 11-10; no `research/data/nfl_prop_anchor.json`; **not in the registry** | one run from a clean tree; the props logs are on the data branch |
| **nfl_trim re-run** | "every few weeks" | last run 10-19 | `python3 -m research.nfl_trim 2026 12 13`; ships only by its own rule |
| **Matchups NFL Platt** | 30 scored games past the first 10 dates | 17 dates, 72 games; "nothing scored out of sample yet" | week 13's games: first real look about 12-08 |
| **cl_field2, read 2 of 2** | the 12-06 Millionaire | read 1 done 11-30 | the owner's standings export |
| **B4 / H2 deep weights** | 400 graded shadow games a league | NBA 90, NHL 126, and starved (section 5.1) | the logging fault fixed first |
| **dfs_eligibility, house rules** | 12 captured showdowns | `sd-captures-latest.json` holds 0 captures | captures on the PC |
| **N2 rushing shape** | weeks 10-16 | sealed to 2026-12-30 | week 16 |
| **Tennis blend per series** | chosen before 12-01, tested on December | sealed to 2027-01-01 | December's rows GRADED: at the current 14-day lag a 01-01 read sees rows to about 12-17 |
| **B1 NBA prior** | games through 12-31 | sealed to 2027-01-02 | -- |
| **N1, weather stage 2, coaching R1 / DFS / R2-H1 / R3** | week 18 + 48 h | sealed to 2027-01-06 | the coaching DFS read needs its `--dry` rehearsal on the PC BEFORE 01-06 |
| **NFL market anchor** | weeks 9-18 | sealed to 2027-01-12 | -- |
| **nfl_wb_dist** | weeks 14-18 | sealed to 2027-01-13 | `player_weeks_2026.csv.gz` rebuilt |
| **acc_g2** (college prior replay) | none stated | "readable" | a replay on stored opening lines; wanted for the 2027 preseason |

Also found, outside this audit's inputs and not verified further:

- **The fourth-down refit** (`nfl_viewer.md` 6.2) was registered for 2026-11-06. `research/nfl_deep_fit.py`
  and the tables have no commit since 11-01. It moves every deep number, so it is presumably waiting on the
  deep-weight read; it is in no registry entry.
- **`cl_own_w7b`** (keep or revert the optimizer field on week 7) has no result file in `research/data/`.
- **The crypto record's** decision (500 markets over 10 days) and the `cx_book` re-score (14 full days from
  11-28, so about 12-12) are not on the data branch.

## 4. The tuning the rules already permit

### 4.1 Is it firing

Yes. `calib_params.json` was written 2026-12-02 12:27 UTC (commit `2e21b46`, schema 1), 14 minutes before
the snapshot; the 6-hourly child timed out once in the last 7 days (`MXR-params`, 11-27). No `TRUST-default`,
`CAL-params-*` or `MXR-fit` in the ledger.

### 4.2 The calibrators (`calibrate._fit`)

| model | [T, q0, b, n] | reading |
|---|---|---|
| nfl | [0.80, 0.5, 0, 290] | stretch, at the temperature grid's FLOOR, full weight (row floor 250) |
| cfb | [0.90, 0.5, 0, 1108] | mild stretch |
| nhl | [1.95, 0.5, 0, 646] | strong shrink |
| nba | identity, 528 | -- |
| tennis | [0.68, 0.5, 0, 49496] | strong stretch on 24,748 matches |
| ufc, nfl_pre, win, prop, six MLB props | identity | -- |
| mlb_total / hr / sb / bases / hrr / rbi | Platt, b -0.12 to -0.38 | downward shifts, 2,594-23,415 rows over 30+ days |

**The game buckets' gate is weak, by measurement.** Three facts from the code: (i) the game buckets hold two
mirrored rows a game, written one after the other; (ii) `_cv_loss` folds by stride (`pairs[f::5]`), so a
validation row's mirror is always in the training folds, and for a symmetric temperature the mirror IS the
validation row; (iii) the row floors count mirrored rows, so the NFL's 250 ("about a season" in the comment)
is 125 games, about eight weeks. `calib_mirror_sim.py` runs production's own functions on synthetic seasons
where the model is exactly right (logit p ~ N(0, 0.75), an NFL-like spread):

| games | rows as production holds them | one row a game |
|---|---|---|
| 145, `calibrate._fit` (200 seasons) | adopted **39.5%**; every one moved T or b by 0.15+ | 26.5%; 28 of 53 by 0.15+ |
| 145, temperature alone (600 seasons) | 35.2%; 58% of adoptions at the floor T = 0.80 | 23.7% |
| 323, `calibrate._fit` (60 seasons) | 21.7% | 20.0% |
| 323, temperature alone (400 seasons) | 27.5%; T >= 1.5 in 1.5% of seasons | 18.0% |

So a calibrated NFL model gets a full-strength correction about two seasons in five, and the modal false
correction is T = 0.80: what the file holds. The mirror leak costs about 12 points of that; the rest is the
0.001-nat margin, which is far inside the noise of a 145-game cross-validation. The row-level slope
(1.13 +/- 0.31, and Kalshi's own 1.22 on the same games) says the stretch is a hot stretch for favourites,
not a property of the sim. `game_xref.md` already found that a fitted NFL temperature "made the next season
worse".

What this does NOT show: that T = 0.80 is hurting. The headline's four bands look calibrated (1.4). And
NHL's T = 1.95 is probably real: a calibrated model drew T >= 1.5 in 1.5% of 323-game seasons (with the
caveat that the simulation's spread is NFL-like; a narrower real spread makes T harder to pin).

`mx_record` already uses the stronger gate: forward chaining by date, a gain over 0.001 AND over 2 SE
clustered by game, at least 30 scored games, sticky.

### 4.3 `model_trust`

| sport | fitted weight | n | fitted | effective |
|---|---|---|---|---|
| nba | 0.00 | 304 | 2026-09-14 | 0.066 |
| nhl | 0.00 | 310 | 2026-09-14 | 0.065 |
| nfl | 0.00 | 152 | 2026-09-14 | 0.099 |
| mlb | 0.05 | 291 | 2026-09-14 | 0.101 |
| ufc | 0.05 | 299 | 2026-12-02 | 0.100 |

- **The team weights have not moved in 79 days**; UFC refreshes daily. Every one of the 97 snapshots since
  10-29 shows the same four `at` stamps. The cause (found by a sibling research pass, confirmed here):
  `team_backtest.season_games` asks ESPN's scoreboard for a DATE RANGE (`?dates=A-B&limit=1000`), ESPN
  answers HTTP 400 (one request made today: 400), `one()` swallows it and returns `[]`, `run()` returns
  "no completed games", and `refresh()` records nothing -- no exception, no ledger row. The orchestrator is
  fixing it; this audit changed nothing. Effect on the records: the four team weights are a 2026-09-14
  measurement frozen in place. The first successful refresh will rewrite them, and under `record()`'s rule
  a new fit replaces the old outright (the old one is far past 48 h), so expect the NBA / NHL effective
  weights to step when it lands.
- **What the weight measures.** `team_backtest.run(lg, 2025)`: the year is a literal, and the "model" is
  season scoring rates fed to `quick_game`, scored against ESPN's closing moneyline -- last season, a
  stand-in rating, a different book. It is not the live model against Kalshi.
- **The decision is still the right one.** The live record says the same thing louder (NBA +0.048 +/- 0.016,
  NHL +0.026 +/- 0.007 against Kalshi). The effective 0.066 is the shrink toward the 0.20 default, not
  evidence of skill; with more n behind a fitted 0 it would fall toward 0.04.
- `cfb_board._model_weight` reads a `"cfb"` trust record that nothing writes, so college runs on
  `_ANCHOR_W_DEFAULT` 0.25 by construction. No `TRUST-default` is ledgered for it (that note lives in
  `anchor()`, which college does not call).

### 4.4 `mx_record`: the Matchups tuning and verdicts

Definitions from the file: close = the last pre-game sighting within 2 h of the start; log loss on the same
graded lines, believable two-sided books; SE clustered by game; decided past 10 dates and 30 games at 2 SE.

| sport / stat | graded rows (games, dates) | engine - Kalshi +/- SE | verdict | Platt |
|---|---|---|---|---|
| NBA points | 8,733 (228, 30) | +0.0156 +/- 0.0025 | market better | not adopted (gain -0.0012) |
| NBA PRA | 5,384 | +0.0178 +/- 0.0038 | market better | not adopted |
| NBA assists | 6,605 | +0.0107 +/- 0.0028 | market better | not adopted |
| NBA threes | 8,529 | +0.0080 +/- 0.0020 | market better | not adopted |
| NBA rebounds | 8,619 | +0.0051 +/- 0.0019 | market better | not adopted |
| NFL rushing yards | 3,383 (72, 17) | +0.0339 +/- 0.0108 | market better | waiting on 30 scored games |
| NFL TD | 2,367 | +0.0118 +/- 0.0029 | market better | waiting |
| NFL receptions | 4,330 | +0.0111 +/- 0.0055 | market better | waiting |
| NFL receiving yards | 7,624 | +0.0090 +/- 0.0052 | undecided | waiting |
| NFL passing yards | 1,234 | +0.0025 +/- 0.0112 | undecided | below the floors (144 ladders) |

- **NBA: the decisions are sensible.** The engine is well calibrated by decile (said 5.7 / 14.9 / 24.8 /
  34.9 / 44.9 / 55.1 / 64.9 / 74.9 / 84.8 / 93.6, hit 6.3 / 15.4 / 24.1 / 35.5 / 45.0 / 56.7 / 64.9 / 75.1
  / 85.7 / 93.5 on 49,172 close rows), so a Platt has nothing to fix and was rightly refused. It loses on
  resolution. The +EV lines it would have shown, all muted: 24,140 one-contract picks, ROI -5.1% +/- 1.0%
  fee in. The mute is earning its place. The reported-only blend with Kalshi's mid gains 0.004-0.015 over
  the engine alone, which is the case for the owner's "lead with Kalshi" display.
- **NFL: the Platt has something to fix.** The engine is over-confident at the top: rushing yards said
  84.6% hit 70.7% (184 rows), said 92.3% hit 78.9%; all stats pooled, said 84.5% hit 80.9%, said 92.0% hit
  85.9%. The "high probability" picks said 88.7%, hit 85.1% (9,486). Muted +EV picks: -0.5% +/- 1.5%.
  The gate is not stuck: 17 Mountain-time dates leave only week 12 past the 10-date floor, under 30 games.
- No "shown" +EV pick exists in either sport (every stat with a verdict is muted), so the record cannot yet
  say anything about a line the tab would actually have shown.

### 4.5 The combo maker's blend weights (`calibrate._blend_fit`)

Fitted where a bucket clears 150 rows over 10 days: `nfl` 0.00 on 290 rows (the moneyline leans fully on
Kalshi, floored at 0.02), `mlb` 0.05, `mlb_total` / `mlb_ks` / `mlb_bases` / `mlb_hr` 0.00, `mlb_hit` 0.05,
`mlb_hrr` / `mlb_rbi` 0.10, `mlb_runline` 0.20, `mlb_rfi` 0.55 (436 rows), `mlb_sb` 0.65, `mlb_extras` 1.00
(425 rows). Each matches its bucket's sign in 1.2. The 0.55 / 0.65 / 1.00 weights rest on differences of
0.0004-0.0037 nats with no SE: in-sample grid fits, to be treated as unproven when baseball resumes.
`_blend_rows` counts mirrored rows too, and its days are LOGGING days, so the NFL's 10-day floor was met by
ten slate-logging days.

## 5. Plumbing faults in the records

1. **`nba_deep` and `nhl_deep` shadow rows are mostly missing.** Rows logged per UTC day since 10-30:
   `nba` and `nba_book` on 31 of 34 days; `nba_deep` on 6 (11-14, 11-17, 11-18, 11-19, 11-23, 11-28), none
   at all before 11-14. `nhl_deep` the same six days. Totals: nba 574 logged, nba_deep 180; nhl 684,
   nhl_deep 254. `nfl_deep` logs every row its owner does. Consequences: B4/H2 cannot reach 400 games, and
   on those days the NHL card's "0.5 production + 0.5 deep" headline was production alone
   (`deep_weight: None`). Likely cause (a sibling research pass; the code agrees, the PC was not
   read): the deep child's command starts `import os; os.nice(10)` with no guard (`nba_deep_data.py:407`,
   `nhl_deep_data.py:391`); Windows has no `os.nice`, so on the PC -- the builder since 10-29 -- the child
   exits non-zero, `day_figures` returns `{}`, and the `*DEEP-child` note lands in the PC's ledger, which
   the server's export does not carry. The six days with rows would then be days the server built. The
   orchestrator is fixing it. Effect on the records: the shadow buckets hold 180 of 574 and 254 of 684
   rows, and the rows they do hold are a SELECTED sample (server-built days, i.e. days the PC was off), so
   B4/H2 should count its 400 games from the fix forward or state that selection.
2. **Tennis grades about 14 days late.** `tennis_model`: 7,716 logged 14 days ago, 7,476 graded now;
   `tennis`: 50,282 and 49,520. `resolve_due` waits for `close_time` and its early probe covers only MLB,
   NFL and college, on the stated assumption that tennis closes at event time. UFC and golf lag similarly
   (golf: 692 logged two weeks ago, 483 graded now). Nothing is lost; everything is late.
3. **About 3,300 college picks have no route to a grade** (inferred from `cfb-record-latest.json`'s counts,
   not from the database): totals leans 1,693 pending and 0 graded (they grade off `predlog` tickers under
   a `cfb_total` bucket that holds no rows); ATS 1,311 pending against 911 graded; FCS straight-up 328
   pending against 241 graded. The college buckets were empty at the first snapshot (10-29) and filled only
   once carried rows began, so picks filed before then point at tickers the server never logged.
4. **Missing prices on old rows.** UFC 96 of 509 graded rows carry Kalshi's price, golf 125 of 483. By
   design since 10-29; it caps what those buckets can say for months.
5. **The NFL export is clean** (`nfl_pairs.py`, 226 rows): no duplicate tickers, every event has both sides
   summing to 1, no missing price or start, no close snapshot after a start, nothing ungraded more than two
   days past its start. Two rows (one game) were first logged at or after the listed start; 26 `nfl_book`
   rows were logged more than 6 h after their owner row, each beside its own Kalshi price.
6. **Nothing has stopped logging** except by season (MLB, WNBA, NFL preseason).
7. **Kalshi rate limits**: `MXR-grade-fetch` 3, `KNFL-index-build` 1, `KAL-candles` 10 in 7 days. The
   Matchups grader's design absorbs them; no backlog shows in the record.
8. **The export itself.** `/api/sharp` carries means only. An SE, a reliability table and a per-date
   breakdown all had to be reconstructed here from 97 snapshots; only the NFL has rows.

## 6. What published work says, and how it bears on this

- **Kalshi's sports prices are close to calibrated at pre-game horizons.** Le (2026), on 292 million
  Kalshi and Polymarket trades, reports logistic calibration slopes for Kalshi sports of 0.90-1.10 from 0 to
  48 hours before resolution, 1.24 at one week to one month and 1.74 beyond a month; no trade-size effect
  in sports. That matches this record: Kalshi's prop mids here have slopes 0.91-1.06, and a model must beat
  a calibrated price on resolution, not on calibration. It also says prices logged days out (the NFL and
  college rows' `mkt`) are a slightly softer benchmark than the close.
  [arXiv:2602.19520](https://arxiv.org/html/2602.19520v1)
- **Kalshi moneyline calibration breaks down only near expiry; parlays carry their own markup.** Moshrefi
  (2026), 23 million Kalshi moneyline trades: mid-life prices sit near perfect calibration, the last ten
  minutes do not; cross-game parlays are overpriced relative to the product of their legs, more with each
  leg. Supports freezing at five minutes and never reading in-play prices; relevant to the combo maker's
  pricing of multi-leg slips. Abstract only read. [arXiv:2607.14430](https://arxiv.org/abs/2607.14430)
- **Favourite-longshot bias on Kalshi overall.** Burgi, Deng and Whelan (2025, CESifo WP 12122, "Makers and
  Takers"), over 300,000 contracts across all categories: prices are informative and improve toward the
  close, with low-priced contracts winning less often than their price. Known here only from a search
  summary; the paper itself was not retrieved (the pages returned errors).
  [CESifo page](https://www.ifo.de/en/cesifo/publications/2025/working-paper/makers-and-takers-economics-kalshi-prediction-market)
- **Player props.** No peer-reviewed test of NFL or NBA prop closing-line efficiency was found. The one
  quantitative piece (Chanchani 2024, not peer-reviewed, 12,624 NFL prop bets at four books) finds the
  books' Brier scores within 0.002 of each other, Pinnacle best, and the power de-vig handling
  favourite-longshot bias better than the multiplicative one. Thin evidence; it does not contradict what
  this record shows (Kalshi's prop mids beat both of Vigil's prop models).
  [article](https://shaanchanchani.github.io/articles/sportsbook-props)
- **Combining a model with a price.** Ranjan and Gneiting (2010) show a linear pool of calibrated forecasts
  is itself under-dispersed and needs recalibrating (their beta-transformed pool). That is the statistical
  reason `mx_record` reports its blend but does not apply it un-recalibrated, and a caution for the
  `model_trust.anchor` linear mix at larger weights. Read from a search summary of the paper.
  [JRSS-B 72(1)](https://econpapers.repec.org/RePEc:bla:jorssb:v:72:y:2010:i:1:p:71-91)
- Temperature and Platt scaling as used in `calibrate.py` are the standard post-hoc methods (Guo et al.
  2017; Platt 1999). Cited from memory, not retrieved.

## 7. Recommendations, ranked

**(a)** allowed now under an existing rule; **(b)** needs a new registered test; **(c)** needs the owner's
decision. Nothing below was done.

1. **(a) Fix the `nba_deep` / `nhl_deep` shadow logging** (in hand with the orchestrator: the unguarded
   `os.nice(10)` in the deep child, section 5.1) and carry the PC's ledger to the data branch so a
   PC-only failure is visible. No model changes. Without it B4/H2 never reach 400 games (90 and 126 now,
   about 4 and 13 a week), and the NHL headline is quietly one model on most days. The same goes for
   `model_trust.refresh` (ESPN's 400 on a date range, section 4.3): fix, and ledger an empty season.
2. **(a) Run the reads that are due, once, from a clean tree.** C1 for NBA, NHL and college: add
   `owner=nba&shadow=nba_deep,nba_book`, `owner=nhl&shadow=nhl_deep,nhl_book` and
   `owner=cfb&shadow=cfb_book` to the error-log workflow's pulls, then read by date as registered. This
   audit's block estimates suggest college passes for the book (z -4.0, 0.0019 nats: real but tiny), NBA
   and NHL stay on Kalshi. And `nfl_prop_anchor` (test weeks 8-10 complete, never read): add it to the
   registry. Section 2.3's means (Sleeper's MAE at or under the Kalshi-implied mean's on three of four
   stats) suggest a null.
3. **(a) Re-run `research.nfl_trim`** as its report instructs. Receptions (0.945 +/- 0.011 against the
   shipped 1.025) and passing (0.977 +/- 0.011 against 1.011) have moved. It ships only by its own rule and
   guard. It will not cure the drift: that is dispersion (item 5).
4. **(c) Tighten `calibrate._fit`'s gate for the two-sided game buckets.** Measured: 39.5% false adoption
   at 145 games. The repo already has the stronger rule in `mx_record.fit_stat` (forward chaining by date,
   0.001 AND 2 SE clustered by game, 30 scored games, sticky); the proposal is to use it, fold by game, and
   state the floors in games. Expected effect: `nfl` returns to identity, `nhl` and `tennis` stay. The
   owner's call because it moves the NFL headline (a 70% drive figure reads 74.3% under T = 0.80) and
   changes a rule every sport reads. Validate before shipping: under 5% adoption on calibrated synthetic
   seasons, and adoption of a truly over-confident model (slope 0.6) in most seasons at 300 games.
5. **(b) A registered dispersion fix for the slate sim's player props.** Data: the frozen props logs' close
   rungs. Candidate: per stat (receiving yards, receptions, TD; rushing left to N2), a two-parameter
   logistic recalibration of the sim's `marg`, fitted on weeks 7-12 (development, already read here) and
   frozen. Single primary criterion: on weeks 14-18, weighted (1 / rungs) log loss of the recalibrated
   figure against the raw sim on the pooled three stats, clustered by game, better by more than 2 SE.
   Reported beside it, deciding nothing: each stat alone, and the gap to Kalshi's mid. Read once, on or
   after 2027-01-06 (week 18 + 48 h). Development effect size: the sim trails Kalshi by 0.019-0.026 nats on
   these stats, so there is room; the honest expectation is a narrower loss to Kalshi, not a win.
   Register before week 14's first kickoff or week 14 is lost.
6. **(a) Tennis and the late grades.** Either read the December tennis test on or after 2027-01-16 (the
   registry's date is a not-before, so waiting is within the rule), or give tennis an early probe off its
   start time as MLB, NFL and college have. Otherwise the test's sample is half of December.
7. **(b) Tennis ITF: test the edge where it would be paid.** Data: new ITF men's and women's pre-match
   rows with the ask, its size and the bid-ask spread recorded at logging. Single primary criterion: paper
   P/L of one contract on the raw model's side at the ASK, fee in, on rows where the model and the de-vigged
   price differ by 5+ points and the spread is 10c or less, above 0 by 2 SE clustered by day. Read after 30
   days and 1,500 qualifying rows. Until then the -0.044 and -0.022 are a soft-quote hypothesis.
8. **(a) Clear the college backlog.** Grade the roughly 3,300 pending picks off Kalshi's settlement by
   ticker (or ESPN's finals for FCS), or void them and say so on the tab. The ATS record is 911 graded of
   about 2,200 filed.
9. **(c) What `model_trust.refresh` should measure, once it runs again.** Two choices for the owner beyond
   the fetch fix: replace the literal 2025 with the last completed season; or let it read the live
   `predlog` record the way `_blend_fit` does, which is the measurement the docstring describes. The second
   changes what "the measured weight" means and is a rule change.
10. **(a) Watch, do not touch: the Matchups NFL Platt.** Its first out-of-sample look comes with week 13's
    grades (about 12-08). The record says it has a real over-confidence to correct at 75%+.
11. **(a) Add an SE and bins to `/api/sharp`.** Per-day sums (or a paired SE) and a ten-band reliability
    table per bucket, in SQL sums as `by_series` already does. Every table in section 1 had to be
    reconstructed; the next audit should read them.
12. **(c) TD and spread legs in the combo maker.** In sample the sim adds nothing beside Kalshi's mid on
    TD (weight 0.00, the sim 0.019 +/- 0.003 behind) and spreads (0.00). Their priors are already low
    (0.12-0.18 and 0.10-0.14). Lowering them further on an in-sample fit would be hand-setting; if wanted,
    it belongs inside item 5's registration as a second, separately read question.
13. **No action: the Total drift.** The alarm's Kalshi pricing is the safe default and the outcomes do not
    call for a level cut. `game_xref.md` 8.4 item 8 remains the registered route.

## 8. What was not verified

- **No row-level data exists for any bucket but `nfl`.** Every other SE in section 1 comes from day blocks
  of differenced 4-decimal aggregates since 10-29, and no decile reliability can be computed for them.
- **The PC.** Its own ledger and store were not read. The trust staleness is confirmed to the fetch (ESPN's
  400, one request); the `os.nice` cause of the missing deep rows fits the code and the pattern of days but
  was not observed failing.
- **The college backlog and the tennis lag** are read off counts, not off the databases.
- **NFL outcomes come from Sleeper's box**, not Kalshi's settlements: TD is rushing + receiving + return
  TDs in the box; a player with no recorded stat is treated as void (238 rungs). The Kalshi-settled
  Matchups record covers a different model and different rung sets, so the two were not reconciled row for
  row; they agree in sign on every stat.
- **`trim_ratios`** uses the frozen projections, not the harness's endpoint; it is a pointer to re-run the
  harness, not its result.
- **The calibration simulation** uses one spread (logit SD 0.75) for both sizes; the NHL's real spread is
  narrower.
- **The live app was not called.** Kalshi's endpoints were not queried at all.
- **Sources:** Burgi et al. and Ranjan-Gneiting are quoted from search summaries; Moshrefi from the
  abstract; Guo et al. and Platt from memory.

## 9. Reproduce

```
git fetch origin sim-history
python3 research/live_audit_2026_12/fetch.py /tmp/sh                 # the branch's files, nothing else
python3 research/live_audit_2026_12/sharp_history.py out.json        # sections 1, 4.3, 5.1, 5.2
python3 research/live_audit_2026_12/nfl_pairs.py /tmp/sh/nfl-deep-pairs-latest.json    # 1.3, 1.4, 5.5
python3 research/live_audit_2026_12/nfl_drift.py /tmp/sh research/live_audit_2026_12/outcomes_2026.json   # 2
python3 research/live_audit_2026_12/calib_mirror_sim.py 145 600 200  # 4.2 (about 10 minutes, one core)
python3 research/live_audit_2026_12/fetch_outcomes.py out.json 7 13  # only to rebuild outcomes_2026.json
```

The four `*_result*.json` files beside the scripts are the outputs this report quotes.
