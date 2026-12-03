# The tournament engine's player distributions against real 2026 outcomes

Research only: nothing in production changed. Question (owner, section 3): "the highest median is not the lineup
with the highest probability of winning; audit the actual player and game simulation models used by DFS; do not
generate a ceiling by multiplying a mean by a constant." This report measures whether the distributions the
tournament boards actually sample are calibrated, and where they are not.

Descriptive audit, no rule was registered before it. Anything it flags as a miscalibration is a HYPOTHESIS; section 6
sketches the registered test each would need. No multiplier is proposed anywhere.

## 1. What was measured, and where the ceilings come from

The tournament engine is `nfl_dfs_engine.simulate_game` (ENV_SD 0.14, ATT_WEIGHT 1.0, `DEEP_WEIGHT` 0.30): each world
plays one game in the deep engine and deals the box to players (`deal_team`), so a player's "ceiling" is a quantile
of his own simulated DraftKings points across worlds (`nfl_dfs_engine.py`, `q(0.10)`, `q(0.50)`, `q(0.90)`), never a
mean times a constant. That is the thing audited here. The week board's continuous model (`nfl_dfs_sim`, the Pick 6 /
Sim / Best ball cards) is NOT measured here; `nfl_wb_dist.md` covers it.

Replay (`research/nfl_engine_calibration.py`, analysis `research/nfl_engine_calibration_analyze.py`, numbers
`research/data/nfl_engine_calibration.json`): 163 games of 2026 weeks 2-12, K = 1,000 worlds a game, 3,869
player-games, 2,041 of them "relevant" (the roles below), 210 s on three workers. It reuses the harness's own
`_week` for the engine arm and the harness's `kdef_feeds`, `week_profiles`, `drive_expectation`; deep tables refit on
seasons BEFORE the one scored (2023-2025 for 2026, as `play_worlds_parallel(..., T=)` requires); the club levels are
the PD ratings (no Kalshi win totals exist for replay), so a replay is slightly less sharp than a production board.
Source stamp in the file: engine files sha256 prefix 670604a5c72da25a at b30283e, clean tree.

Seen / held out. 2025 is SEEN for the engine (its constants were chosen on 2024 and confirmed on 2025). 2026 is the
held-out season for every figure here, with one disclosure: weeks 2-5 were already read once by the committed ATT
test (`research/data/nfl_dfs_engine_att_2026.json`), so they are reported as a SECONDARY block and weeks 6-12 are the
PRIMARY block. Weeks 13+ are not used (sealed for the coaching tests, and not yet played at the replay).

Projections. Sleeper's archived weekly projections were overwritten, for weeks 6-12, with the values the props log
froze before kickoff (`research/data/nfl_engine_calibration_frozen_inputs.json`: 285-358 rows a week, 264-544 values a
week differ from the archive, i.e. the archive is NOT a frozen pre-game read and the correction matters). Weeks 2-5
carry the archive only (no frozen log), the weaker side of the secondary block.

Bands. The replay table holds no DraftKings salary, so "salary band" is impossible; the bands are projection terciles
within a position (the same ordering salary mostly proxies).

## 2. Coverage of the simulated quantiles

Randomized probability-integral transform, so ties on the lattice do not bias the count. Share of real scores at or
below each simulated quantile; the target is 10 / 25 / 75 / 90 / 95%. SEs are clustered by game (bootstrap).

All weeks 2-12, 163 games, relevant n = 2,041 (SE: .008 / .011 / .011 / .009 / .005; 80% interval .012):

| group | n | <=p10 | <=p25 | <=p75 | <=p90 | <=p95 | inside p10-p90 | mean sim | mean real |
|---|---|---|---|---|---|---|---|---|---|
| all | 2041 | .120 | .270 | .748 | .902 | .961 | .782 | 12.05 | 11.74 |
| QB | 324 | .111 | .231 | .756 | .914 | .975 | .802 | 17.55 | 17.29 |
| RB | 564 | .103 | .271 | .736 | .913 | .968 | .810 | 12.13 | 11.86 |
| WR | 799 | .118 | .259 | .740 | .885 | .952 | .767 | 10.84 | 10.81 |
| TE | 354 | .158 | .331 | .780 | .910 | .955 | .751 | 9.59 | 8.60 |

Primary (weeks 6-12, 100 games, n 1,258): .124 / .275 / .758 / .907 / .967, interval .783, mean 12.06 sim vs 11.60 real.
Secondary (weeks 2-5, 63 games, n 783): .112 / .263 / .733 / .893 / .950, interval .780, mean 12.02 vs 11.97. The
secondary block is the better calibrated of the two; the primary (frozen inputs) is where the sim runs a little high
in its own mean.

Reading. Pooled, the distributions are close to calibrated: the 80% interval holds 78.2% (target 80, 1.5 SE low).
The departures all point ONE way: real scores sit low against the simulated quantiles at every level -- .120 at or
below p10 (2.4 SE above .10), .270 at p25, .748 at p75, .902 at p90, .961 at p95 (2.3 SE above .95: only 3.9% of real
scores land above the simulated p95, fewer than the 5% it claims). With the simulated mean 0.30 points above the real
one, that is a LOCATION shift, not a spread defect; nothing here supports widening or narrowing the centre (an earlier
draft of this paragraph read it as "too little spread in the centre" -- the review of 2e23b3d, corrected). The upper
tail is therefore NOT on target: the engine's p95 is exceeded less often than it claims, which agrees with the
primary block's reliability table in section 4 (top-5% chances overstated). Only TE departs further: its lower quantiles are over-hit (.158 below
p10, .331 below p25) because the TE mean is too high (section 3), and its tails are not otherwise wider than they
should be.

Bands (projection terciles, all weeks; full rows in the JSON). The notable cells: WR low tercile inside p10-p90 .711
(under-dispersed at the bottom: .162 below p10), RB high tercile .670 below p75 / .878 below p90 (real RBs of the
top tercile score above the engine's p75 more often than 25%, mean real 18.6 vs sim 17.9), TE mid sim 9.09 vs real
7.63, TE low 6.76 vs 5.94. Each band has 108-267 rows, so SEs run 2-4 points: only the TE rows and the RB-high
p75 are beyond 2 SE.

## 3. Mean bias by role (the only miscalibration that survives)

Simulated mean minus real mean, DraftKings points, clustered by game; `sim_minus_sleeper` is how far the engine
moves the line, `real_minus_sleeper` how far real outcomes did. All weeks 2-12 (`mean_bias` in the JSON):

| role | n | sim - real | SE | z | sim - Sleeper | real - Sleeper |
|---|---|---|---|---|---|---|
| QB1 | 324 | +0.27 | .49 | 0.5 | +0.57 | +0.30 |
| RB1 | 324 | -0.27 | .47 | -0.6 | +0.31 | +0.59 |
| RB2 | 224 | +1.13 | .32 | 3.6 | +0.59 | -0.54 |
| TE1 | 312 | +0.95 | .43 | 2.2 | +0.24 | -0.71 |
| TE2 | 42 | +1.29 | .71 | 1.8 | +0.13 | -1.16 |
| WR1 | 323 | -0.30 | .47 | -0.6 | +0.38 | +0.68 |
| WR2 | 300 | +0.20 | .38 | 0.5 | +0.09 | -0.11 |
| WR3 | 169 | +0.53 | .42 | 1.3 | +0.11 | -0.43 |

RB3 (n 16, -0.66) is in the JSON and left out of the table for its sample size.

By position: QB +0.27 (z 0.5), RB +0.27 (0.9), WR +0.03 (0.1), TE +0.99 (2.8). Two things stand out, and neither is a
dispersion problem. (a) RB2 and TE (both TE1 and the rarely used TE2) are simulated about a point above reality
(RB2 is in both the primary, +0.72 z 1.8, and the secondary, +1.76 z 3.8; TE is the primary's +1.59 z 4.0 and absent
in the secondary, -0.08). (b) Sleeper's own TE line also ran high in weeks 6-12 (real - Sleeper -1.34), so the engine's
+0.26 over Sleeper is the smaller part of the miss: most of the TE gap is Sleeper's, passed through by design (the
level is Sleeper's line, "no intercept"). Weeks 6-12 TE miss and weeks 2-5 non-miss are different seasons' slices of
the same noisy position (TE2 n = 35), so I do NOT call it a TE bias; I call it a hypothesis the prospective read
below can decide.

## 4. Ceiling games

Definition (`_ceiling_stats`): a "ceiling game" is a player-game in the top 5% of that position's real scores for
the block (threshold T by position, weeks 6-12: QB 31.4, RB 31.3, WR 26.8, TE 18.7; 66 such games). For each, the
engine's own probability of exceeding T for THAT player (`pe_T`) is read from his simulated array. Because the
number of ceiling games and the discrimination ability both matter, the same statistic is computed on 300 NULL
seasons whose "real" outcomes are drawn from the engine itself (one world per game), which is what a perfectly
calibrated engine would show.

Weeks 6-12: the engine gave 74% of real ceiling games (49 of 66) at least a 10% chance of exceeding T (QB 70%, RB 56%,
WR 85%, TE 83%); the null expectation is 54% (95% range 38-69%), so the real share is ABOVE the null's range
(rank .96-1.00 for QB, WR and TE, .50 for RB). The engine did not fail to anticipate real ceilings: real big games
came disproportionately from players it already rated high. Using each player's own threshold (his own p95), the
shares are 20 / 11 / 46 / 67% against null means 13 / 26 / 30 / 22%.

Weeks 2-5: 51% of 41 ceiling games, null 50% (28-71%), TE the exception (14%, 7 games, null rank .23): nothing
distinguishable.

Reliability of the exceedance probability itself (weeks 6-12, 1,258 player-games; predicted vs hit rate of
the player's own T-threshold event): 0.9% vs 0.5%, 3.3% vs 2.3%, 7.0% vs 3.6%, 14.2% vs 10.9%, 26.7% vs 23.8%, 44.2%
vs 33.3% (n 12). The engine OVER-states the chance of a top-5% game in every bin, by ~10-50% relative. The weeks
2-5 block says the opposite for 5-10% and 20-40% (9.3% vs 7.1%, 33.3% vs 25.7%) with far fewer events, so the two
blocks together give no direction. The statistic is dominated by a few dozen events; I would not move a figure
on it.

What this does NOT say: the engine's ceiling is not "mean times a constant" (it is a simulated quantile), and the
engine does not systematically under-assign ceilings. Nor is its upper tail shown to be well calibrated: the pooled
p95 coverage (.961, 2.3 SE above .95) and the primary block's reliability table point the same way -- the engine
OVER-states top-5% chances -- while the secondary block is too thin to say.

## 5. Correlations and team totals

Pair correlations among the same team's players and against the opposing team's, simulated (engine, the 100 games of
the primary block) vs real (weekly DraftKings points, Pearson). `scale` is the real pair's sampling SD.

| pair | real | engine | scale | note |
|---|---|---|---|---|
| QB1 / WR1 | .397 | .407 | .059 | match |
| QB1 / WR2 | .370 | .329 | .062 | match |
| QB1 / WR3 | .208 | .252 | .080 | match |
| QB1 / TE1 | .136 | .348 | .075 | engine +2.8 SD high |
| QB1 / RB1 | .089 | .124 | .076 | match |
| QB1 / RB2 | -.004 | .124 | .081 | engine +1.6 SD high |
| WR1 / WR2 | .020 | -.034 | .067 | match |
| WR1 / TE1 | -.045 | -.021 | .074 | match |
| QB1 / opp QB1 | .356 | .243 | .132 | within 1 SD |
| QB1 / opp WR1 | .171 | .144 | .108 | match |
| WR1 / opp WR1 | -.014 | .070 | .107 | within 1 SD |
| RB1 / opp RB1 | -.064 | -.065 | .167 | match |
| QB1 / opp RB1 | .134 | .009 | .096 | engine -1.3 SD low |

RMSE over the pairs: 0.080 (own team), 0.078 (opposing), against the real pairs' own sampling SD of 0.06-0.17. So
the correlation structure is consistent with reality within sampling error, with one exception worth a test: the
QB-TE pair (real .136, simulated .348) is the only pair beyond 2.5 SD, and the QB1-RB2 pair also reads high. This is
the place where "the same box dealt to players" pays: when a team's pass game goes up, the engine's TE catches
proportionally more than real TEs do (the same TE mean excess of section 3). The weeks 2-5 secondary block's pair
RMSE is 0.137 own / 0.150 opposing -- worse, with fewer games (63), the pairs' scale roughly doubles.

Team totals vs player sums (`teams`, `real_sum_relation`, primary, 200 team-games). Team points coverage: .055 below
p10, .240 below p25, .745 below p75, .920 below p90 (mean 22.68 simulated vs 22.94 real, so the engine's game level
is fine). Conservation, `dealt` vs the engine's team box: pass yards, pass TDs, rush TDs, receiving yards and TDs and
pass attempts 100.0%; **rush yards 99.3%** and **targets 95.0%** -- the dealt box is slightly short of the team's
rushing yards and short by about 1.6 of 31.8 targets a game. These are conservation leaks, not a bias in the totals:
the cause was not traced (a plausible one, NOT verified: targets to men the pool does not carry); the guard C2 family checks
conservation of the team box, not this named-player share. Two slopes of the starters' DraftKings sum on team points
were computed, and they are NOT the same regression, so they are not compared here: 2.08 (`teams`) is the mean,
over team-games, of a WITHIN-game slope across that game's simulated worlds (cov(sim player sum, team points) /
var(team points)); 1.90 (`real_sum_relation`, corr .73) is a through-origin slope ACROSS the 200 real team-games of
the real surprise in the player sum on the real surprise in team points. A like-for-like comparison needs the
simulated slope computed the second way (one world per team-game, across games) with a clustered SE; until then no
gap between them is claimed (an earlier draft called it "9% steeper" -- the review of 2e23b3d, corrected).

## 6. What is calibrated, what is not, and the registered tests each hypothesis needs

Calibrated, as far as 2,041 player-games can say: the pooled 80% interval (78.2%, 1.5 SE low) -- the tails read
p10 .120 (2.4 SE) and p95 .961 (2.3 SE), both consistent in direction with real scores sitting ~0.3 points low against the
simulation (a level, not a spread; section 2 -- a direction, not a recomputed magnitude); QB, RB and WR means; QB-receiver, receiver-receiver and the opposing-pair
structure; team points level; conservation of passing and TD totals; ceiling anticipation (nothing in the engine's
upper tail is shown to be too narrow -- though its top-5% probabilities read high, section 4).

Not calibrated (each is a hypothesis; none is fixed):

1. **RB2 and TE means run about a point high** (z 3.6 and 2.8 over 11 weeks). Test: register a replay-free
   prospective read on 2027 games (fresh, the same frozen-projection protocol). 2026 weeks 13-18 are NOT proposed:
   they are already read by R1, R2-H1 and the coaching DFS read (weeks 13+) and by nfl_wb_dist (weeks 14-18); using
   them again is the owner's call and would need a statement of the dependence between those tests (the review of
   2e23b3d). The read: the statistic
   the difference of simulated and real mean points by role, clustered by game, TE1 and RB2 (2 tests) under Holm
   at 5%; fail = the gap's CI includes zero. Only on a pass does a DATA-DRIVEN fix get fitted (a role-specific
   pre-draw mean, never a hand-set shrink), and only on earlier seasons (2023-25: does the same sign hold there?).
   Before that, check the same gap on 2025 (seen) as a descriptive consistency read.
2. **QB1-TE1 and QB1-RB2 over-correlation** (2.8 and 1.6 SD). Test: pair correlations with weekly clustered
   bootstrap on the same fresh window; a pair "fails" at |sim - real| > 2 SD of the real pair; fix would be in the
   engine's dealing of a team's pass volume among TEs, fitted on prior seasons, not a scalar on the pair.
3. **Targets 95.0% and rush yards 99.3% dealt**: a conservation audit by named player, with the unnamed remainder
   attributed (who got the missing targets in the real data?). Descriptive; a guard is due once the cause is known.
4. **Team-sum slopes**: the two figures in section 5 are different regressions; first compute the simulated slope
   the real one's way (one world per team-game, across games) with a clustered SE. Only a gap beyond 2 SE on that
   like-for-like pair is a cross-position allocation question, tested as a team-total sum conditioned on the points.
5. **Top-5% exceedance probability reads 10-50% high in weeks 6-12 but low in weeks 2-5**: no test; too few
   events (66 and 41). A pooled read after the 2026 season, and 2024-25 with refit tables, would have the n.

Limits. No salary, so bands are projection terciles (a $3,000 TE and a projection-tercile TE are not the same
population). The frozen-input correction covers weeks 6-12 only; weeks 2-5 use the archived projection (the
engine's inputs for those weeks are not the pre-game ones). The replay's code is not the committed ATT run's (its
means differ 1-4% from `nfl_dfs_engine_att_2026.json` because the engine changed after ae3728f and K is 1,000, not
400). K and DST player-level distributions were not analysed (no player table here); nflverse and the PFR/NGS
sources were not read. The correlations use 100 games for the primary block: the scale column is the honest
uncertainty. The null-season ceiling comparison draws one world per game, so each null season has the engine's
own distribution as truth: an engine that is wrong in the centre looks fine on it only if that error is symmetric
(it reads the share of real ceilings the engine foresaw, a one-sided summary).

Compute: three workers at nice 10, 210 s for the replay at K = 1,000 (163 games), the analysis ~2 minutes with 300
null seasons; the 50 MB replay pickle is not committed.

## 7. Files

- `research/nfl_engine_calibration.py` -- the replay driver; `research/nfl_engine_calibration_analyze.py` -- the
  analysis; both reuse `nfl_dfs_engine_eval.py` unedited.
- `research/data/nfl_engine_calibration.json` -- every number above (coverage by position, band and role,
  mean bias, ceiling and null, correlations, team tables); `research/data/nfl_engine_calibration_frozen_inputs.json`
  -- the frozen-input overwrite counts.
- Function next to each figure: coverage `coverage_tables` / `_cov`; clustering `_cluster_se`; ceilings
  `_ceiling_stats` / `ceiling`; teams `teams`, `real_sum_relation`; correlations `correlations` (the harness's
  `score`); mean bias `mean_bias`. The engine's own quantiles come from `nfl_dfs_engine.py`'s `q(0.10/0.50/0.90)`.
