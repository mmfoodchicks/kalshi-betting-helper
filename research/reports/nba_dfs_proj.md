# NBA DFS projections: DraftKings fantasy-point distributions from simulated team-games

`nba_dfs_proj.py` (production), `research/nba_dfs_proj_backtest.py` (fit and walk-forward backtest),
`research/data/nba_dfs_proj/params.json` (the fit), `research/data/nba_dfs_proj/validation.json` (the verdict),
`tests/guards_auto_nba_dfs_proj.py` (guards). Seasons are named by their start year (2025 = 2025-26).

## The rule: registered at cff5f70, after the held-out rows were built, before any was simulated

<!-- PREREG BEGIN -->
PRE-REGISTRATION (nba_dfs_proj, written 2026-12-02 before any 2025-26 or 2026-27 row is simulated).

Frozen before the read: nba_dfs_proj.simulate and its helpers as committed with this rule, the fit in
research/data/nba_dfs_proj/params.json (2024-25 rows only: the play model, the debut prior, overtime, the
copula, the game and team script loadings, the usage-conservation exponent), and the Matchups engine's
committed fit (research/data/nba_matchup, fit 2022-23 + 2023-24).

Data. ESPN game summaries cut by research/nba_matchup_build.py; rows by `research/nba_dfs_proj_backtest.py
rows`: the season before and the target season walked through nba_matchup_profiles.Book exactly as
nba_matchup.replay does, each date's games projected BEFORE they enter the book. Held-out seasons: 2025-26
(complete) and 2026-27 through 2026-12-01.

Population (POOL). Every man dressed for a game (the box lists him: he played, or sat with no reason a
pre-game report announces -- nba_dfs_proj.known_out) with an engine snapshot, 5+ games in the current and
previous season before the game, the engine's minutes projection 10+, and a season-to-date (else last
season's) DraftKings average. The outcome is his DraftKings points by nba_dfs_proj.dk_score, 0 when he did
not play. ENTERED = the POOL men who played. The men announced out are given to rung 6 and the minutes fill
as known (an upper bound, as the engine's own research rows were).

Simulation. nba_dfs_proj.simulate, 1,000 worlds a game, seed nba_dfs_proj._game_seed(20261202, game id).

Baselines (means, each as of the same moment): the season-to-date DraftKings average (this season's games
played, else last season's: the reconstruction of DraftKings' AvgPointsPerGame, whose own figure was never
recorded for the NBA), the last-10-games average, last-5 minutes x season FP per minute, the engine's minutes
projection x season FP per minute, and the engine's own dk_fp (nba_matchup._dk_sf's mean, what
nba_matchup.dfs_projections serves).

Primary decision, per held-out season, on POOL: nba_dfs_proj's mean squared error of its mean is below each
baseline's, the paired difference (baseline minus nba_dfs_proj, per row) at z >= 2 with a standard error
clustered by game.

Interval criterion, per held-out season, on POOL: the share of rows below nba_dfs_proj's p10 and the share
above its p90 each inside [0.07, 0.13] (a tie with the quantile counts half).

Label (written to research/data/nba_dfs_proj/validation.json and carried by every row): "validated" when
BOTH held-out seasons pass the primary decision AND the interval criterion; "validated_mean" when both pass
the primary decision only; otherwise "unproven". A season too small to reach z >= 2 against a baseline fails
the decision for that baseline -- it is not extended or re-read.

Reported, deciding nothing: MAE, RMSE, bias, the median's absolute error and the share below it, the pinball
loss over p10/p25/p50/p75/p90, minutes MAE, the ENTERED population (where nba_dfs_proj's mean given he plays
is compared with the engine's dk_fp, which is conditional on entering), double-double reliability, and the
joint checks (teammates' and opponents' fantasy-point correlation, two starters' minutes, the team total's
variance, simulated against real).
<!-- PREREG END -->

PREREG_SHA256: dfe7b099957e0a94049487334e8b59cb8d4f928f2ab259be981ab60ea1ab3bc5 (recorded in research/nba_dfs_proj_backtest.py; `eval` refuses any other text)

Registration commit: cff5f70, 2026-12-02 18:50:16 UTC (the rule, `nba_dfs_proj.simulate` and `params.json`).
**What that order does and does not show** (added after the review of the read):

- **The held-out rows existed before the rule.** The 2025-26 and 2026-27 rows -- every man's real outcome and every
  baseline's figure, everything but the simulation -- were built at 18:23-18:25 UTC, 25 minutes BEFORE the
  registration commit. So the pool thresholds (5+ games, 10+ engine minutes), the five baselines and the tail band
  [0.07, 0.13] were fixed while those rows were on disk. Nothing in the record shows whether they were read in that
  window; the commit order proves only that no held-out row was SIMULATED before the rule (the heading's claim, and
  no more). The PREREG block's own sentence "written ... before any 2025-26 or 2026-27 row is simulated" is literally
  true and reads stronger than this; it cannot be edited (its text is the hashed rule).
- **The code that applies the rule was written after the read.** `decide` and `report` are new in the read commit
  b9ce6a5. What scored the seasons is not: `metrics`, `eval_` and `_eval_game` are AST-identical between cff5f70 and
  b9ce6a5, and `decide` transcribes the block's criteria (a reader can check it against the text above, and guard
  DF10 re-applies it to the stored metrics).
- `eval` ran after the commit, once per season (2026-27 at 18:52, 2025-26 at 18:59 UTC); `report` applied the rule
  once (19:00). The files' sha256 are in validation.json (`inputs`, below "Reproducing").

## The verdict: `validated` (both held-out seasons pass both criteria)

`research/data/nba_dfs_proj/validation.json` (label `validated`, the rule applied by `report` to its own stored
metrics; guard DF10 re-applies it). What "validated" means here, and nothing more: on the DFS pool, as of the lock,
the simulated mean beats every baseline below on mean squared error by 2+ SE clustered by game, and the simulated
p10 / p90 tails each hold 7-13% of real outcomes, in both seasons. It is **not** an edge over DraftKings' field or
over Kalshi's prices (Kalshi's tight books beat the underlying engine held out, `nba_matchup.md`). It is also a
weaker registration than "written before the data existed": the held-out rows were on disk, unsimulated, when the
rule was committed, and the rule's code was written after the read (the paragraph above).

**The label travels with its caveats.** Every payload's `meta["validation"]` is `{label, detail, caveats}`
(`nba_dfs_proj.CAVEATS`, guard DF13), so any surface printing "validated" can print beside it: the registration's
timing (above); announced absences treated as known in the test (an upper bound); the play model fitted on dressed
players (P(play) overstated for an undressed two-way man); the 240 fill over-dealing a depleted team's stars
(`minutes_fill_far`, the fill section); 2026-27 projections 0.66 FP high and double-double probabilities high in the
0.2-0.5 bins.

### POOL (dressed and not announced out; a coach's DNP scores 0) -- the DFS task

2025-26: 25,368 player-games, 1,213 games, 7.2% of them coach's DNPs. 2026-27 (through 2026-12-01): 6,394, 302 games,
8.0%.

| model (means as of the lock) | MAE 25-26 | RMSE 25-26 | bias 25-26 | MSE gain of nba_dfs_proj (SE, z) 25-26 | MAE 26-27 | RMSE 26-27 | bias 26-27 | MSE gain (SE, z) 26-27 |
|---|---|---|---|---|---|---|---|---|
| **nba_dfs_proj** (simulated mean) | **7.865** | **10.042** | +0.05 | -- | **7.827** | **9.928** | -0.66 | -- |
| engine dk_fp (nba_matchup._dk_sf, conditional on playing) | 8.141 | 10.211 | -0.90 | 3.43 (0.50, **6.9**) | 8.195 | 10.210 | -1.80 | 5.67 (0.93, **6.1**) |
| engine minutes x season FP/min | 8.232 | 10.385 | -0.69 | 7.00 (0.66, **10.7**) | 8.257 | 10.516 | -1.07 | 12.01 (2.17, **5.6**) |
| last-5 minutes x season FP/min | 8.363 | 10.611 | -0.76 | 11.74 (0.84, **14.1**) | 8.662 | 11.215 | -1.42 | 27.20 (3.70, **7.4**) |
| last-10 average | 8.444 | 10.668 | -0.89 | 12.95 (0.76, **17.1**) | 8.734 | 11.015 | -2.03 | 22.76 (1.74, **13.1**) |
| season average = DraftKings FPPG, reconstructed | 8.464 | 10.746 | -0.25 | 14.62 (0.89, **16.4**) | 8.117 | 10.396 | -0.59 | 9.51 (1.69, **5.6**) |

Bias is actual minus projected. "DraftKings FPPG" is RECONSTRUCTED from ESPN box scores (season-to-date DK points
per game played, last season's when none): DraftKings' own AvgPointsPerGame was never recorded for the NBA. The
simple minutes x FP/min model needs a minutes projection other than the season average (season minutes x season
FP/min IS the season average), so two are shown: the last five games' minutes and the engine's minutes.

Distribution figures (POOL):

| | median abs. error 25-26 | share below median | below p10 | above p90 | pinball (p10..p90) | 26-27 below p10 / above p90 | pinball 26-27 |
|---|---|---|---|---|---|---|---|
| **nba_dfs_proj** | **7.79** | 0.498 | **0.113** | **0.101** | **2.693** | **0.121 / 0.086** | **2.662** |
| engine dk_fp (its own survival table) | 7.98 | 0.524 | 0.166 | 0.082 | 2.782 | 0.185 / 0.069 | 2.778 |
| season average, Normal sd 0.55 x mean (the builder's old arm) | 8.46 | 0.540 | 0.131 | 0.110 | 3.134 | 0.138 / 0.107 | 3.001 |

Minutes MAE (POOL, a DNP is 0 minutes): nba_dfs_proj 5.32 / 5.37 (2025-26 / 2026-27), the engine's minutes 5.53 /
5.59, last-5 average 5.74 / 6.09.

### Where the gain comes from (ENTERED: the men who played) -- read this before quoting the table above

| (2025-26 / 2026-27) | MAE | RMSE | bias |
|---|---|---|---|
| nba_dfs_proj, mean GIVEN he plays | 7.808 / 7.746 | 9.979 / 9.852 | -0.05 / -0.69 |
| engine dk_fp | 7.815 / 7.793 | 9.959 / 9.863 | -0.01 / -0.84 |
| season average | 8.168 / 7.939 | 10.511 / 10.271 | +0.69 / +0.24 |

On the men who played, the simulation's mean given he plays TIES the engine's own dk_fp (MSE difference -0.40 +/-
0.52, z -0.8; +0.21 +/- 0.90, z 0.2): it is the same engine's rates, and the 240 fill moves the minutes of men who
play no closer (minutes MAE 4.87 vs 4.85, 4.80 vs 4.78). The pool gain over the engine is therefore the play model --
7-8% of a dressed pool are coach's DNPs that score 0, which no per-game average carries -- plus a calibrated spread
(the engine's own survival table puts 17-18% below its p10). The gain over the averages is the engine's.

### The joint structure, simulated against real (held out)

| | 2025-26 sim / real | 2026-27 sim / real |
|---|---|---|
| teammates' FP correlation (standardized, per pair) | -0.037 / -0.035 (177,310 pairs) | -0.036 / -0.035 |
| opponents' FP correlation | -0.004 / +0.004 | -0.004 / +0.006 |
| two projected starters' minutes | 0.319 / 0.263 | 0.285 / 0.267 |
| a team's total FP, real variance / simulated | 1.012 | 0.974 |

Double-double reliability (POOL, forecast -> observed): 2025-26 0.020 -> 0.023 (n 19,805), 0.142 -> 0.135, 0.244 ->
0.250, 0.346 -> 0.313, 0.447 -> 0.420, 0.542 -> 0.568, 0.649 -> 0.612, 0.744 -> 0.533 (n 75), 0.841 -> 0.804; 2026-27
runs high in the 0.2-0.5 bins (0.245 -> 0.193, 0.441 -> 0.339, n 127): small samples, watched, not fixed.

## What it is

`nba_dfs_proj.build(players, game_date, now=None, n_worlds=2000, seed=None, ...)` -> one row per pool entry (in
order), `worlds` (each row's n DraftKings points; world w is one draw of the whole slate; None for a row not
projected) and `meta`. Every world is a whole team-game:

1. **Who plays.** P(enters | dressed, not announced out): a logistic on his last ten box listings (Laplace-smoothed
   play rate), the count of them, the engine's minutes (capped at 40), log days since his last game, his starter
   rate and whether he missed his team's last game. Fitted on 30,795 2024-25 rows: played 84.2%, log loss 0.271 vs
   0.436 for a constant. A debut (no history in the two seasons held) plays 44.2% of dressed nights at 8.6 minutes
   when he does (276 rows) -- he takes minutes, his stats are not projected (fp None, a reason).
2. **Minutes.** Each man's draw from the engine's 20 equal-mass minutes nodes (interpolated), at the quantile
   Phi(l_g B + l_t B_t + e): B the game's script draw (both teams), B_t the team's; loadings a x (2 x starter rate - 1)
   with a = 0.5 (game) and 0.4 (team), chosen on 2024-25 so two starters' minutes (sim 0.249, real 0.263),
   starter-bench (-0.232 / -0.238), two bench men (0.011 / 0.032) and starters across the floor (0.159 / 0.166) match.
   Then the 240 fill (exactly 240 a team, 48 a man; at least five men). Overtime: 4.75% of 2024-25 games, another
   period 6.9% of those; 25 team minutes a period dealt to the men on the floor most, at most 5 a man.
3. **Stat lines.** Seven components a man -- threes and the REST of the points (pts - 3 x 3PM, so a line never has
   fewer points than three times its threes), rebounds, assists, steals, blocks, turnovers -- each the engine's
   negative binomial at his minutes (the rest's variance set so points keep the engine's fitted variance given minutes,
   with the measured count correlation -0.061 between threes and the rest). Drawn through a Gaussian copula measured on
   2024-25 (randomized-PIT normal scores under the engine's distribution given ACTUAL minutes): a team block (what
   teammates share, and its correlation across the floor), a sum-to-zero competition term per stat (where teammates'
   same-stat scores are negative: one ball, one rebound), a player block. Only entries clearly measured enter (|z| >= 3
   with game-clustered SEs: 25 of 49 within a player, 15 of 49 between teammates, 15 of 49 between opponents --
   opponents' steals against turnovers 0.054 the largest), each divided by the discreteness attenuation of its two
   margins (blocks 0.61 ... the rest of the points 0.95, measured by simulation). The team block's diagonal was raised
   just enough to be positive semidefinite, the competition term raised by (n - 1) x the same so teammates'
   correlations stay as measured; the player block's off-diagonal shrunk x0.67 to stay positive definite (its within-
   player correlations are two-thirds of measured: they were 0.02-0.10).
4. **Usage conserved.** Each team's expected volume per stat (the worlds' mean of sum rate x minutes, which already
   excludes the men ruled out) is held against who plays the minutes: rate multiplier (expected / this world's)^eta,
   eta = 1 (the grid's top; chosen on 2024-25 against teammates' real FP covariance by pair kind -- two starters sim
   8.65 vs real 7.0, starter-bench -9.4 / -7.4; the team total's real/sim variance 0.92 -> 1.02). Measured reason: a
   starter's minutes move AGAINST his teammates' production per minute (-1.31 per pair, 2024-25): when one plays less
   (foul trouble, an exit, a blowout), the others take his usage.
5. **Scoring.** `dk_score`, line by line; double- and triple-doubles from the simulated line.

The engine's per-player numbers are the canonical record's (next section).

## Where it runs: the web path reads, the store is simulated elsewhere

The DFS tab's routes call `nba_dfs_proj.build(players, game_date)` INSIDE a gunicorn web worker (the NBA DFS core,
`nba_dfs.load_projections`: it passes whichever of players / pool / date / game_date / slate / mode the signature
takes, matches rows to DraftKings' upload by `dk_id` -- the salary file's ID, the draftable id -- or the showdown
`cpt_id`, then by name + team, and reads `status` as an nba_projection status record). So:

- **`build()` by default simulates nothing and loads no book** (guard DF12 replaces the simulator, the book loader and
  the engine fill with functions that raise). It reads the canonical records (`nba_projection.for_pool`, no engine
  fill: the published board only) and the date's **precomputed store**, and fills the pool's own fields (dk_id,
  cpt_id, positions, salary, value per $1k, the pool's status word as `pool_status`). `status` is the canonical record
  UNCHANGED (read_ts kept); the pool's word never alters it (`pool_more_severe` flags a stricter one). A man the store
  does not hold but the board does gets the record's own figures (dk_fp mean and SD, CONDITIONAL on playing, quantiles
  Normal, no worlds, flagged `no_simulation`); anyone else fp None with a reason. A store built before the board's
  latest inputs is used flagged `simulation_older_than_board`, a man the board now rules out is never projected, and
  his teammates carry `teammate_out_after_simulation`.
- **The store** (`precompute(date)`, boardshare piece `nbadfs_<date>`): every man of the board's games -- its players,
  ruled-out ones included, and every man the book holds for those teams, so the bench has rows -- simulated together
  (`build(simulate=True)`), 2,000 worlds seeded by date (a rebuild on unchanged inputs is identical, DF12), each row's
  worlds packed as int16 of 4 x FP (every DraftKings NBA score is a multiple of 0.25, so exact). Rebuilt only when the
  board's inputs change (`due`: its book's last day, its fit, its games, every status it read), not on every
  15-minute board rebuild. Built by the PC's boards pass right after the Matchups NBA board (`pc_build`, a niced
  child), shipped by the boards sync; on the server the `nba_dfs_proj` deep job (a look every 10 minutes, PC-first,
  then one niced child under `deep_cache.HEAVY_BUILD`).
- `build(..., simulate=True)` is the pool-aware simulation (the PC, the child, research, the guards).
- **Which date** (`board_date`, guard DF13). The Matchups board for date D is ESPN's US scoreboard for D, published
  on the owner's Mountain-time day D. The DFS core passes the EASTERN date of the slate's first tip; the owner's pages
  pass his MOUNTAIN date. The two name the same board for any tip at or after 02:00 ET (00:00 MT) -- every NBA tip,
  the earliest being international games in the Eastern morning or afternoon -- which is the schedule, not a
  guarantee. So `build()` takes the convention explicitly (`date_basis="mt"`, the default, or `"et"`), and when a tip
  time is known (`tip_ts=`, else the earliest `start_ts` on the pool's rows) derives the date from it with
  `clock.mt_date`; a date passed that disagrees with the tip is overridden and the disagreement stated.
  `meta["date"]` records the date passed, its convention, how the board date was read and the board date.

**Measured on a real 9-game night** (2026-11-25: the book replayed to the day before, the real board published, a
DraftKings-shaped pool of the 276 men of those games):

| | time | memory |
|---|---|---|
| web path, a fresh process: import | 0.017 s | RSS 9 -> 13 MB |
| web path: `build(players, game_date)`, cold / warm / warm | 0.117 / 0.104 / 0.102 s | RSS 56 MB after, 66 MB peak (228 rows x 2,000 worlds as Python lists included) |
| `precompute` (PC or niced child, never a web worker) | 12.0 s | 214 MB peak including a full book replay (production loads the book instead); store 1.27 MB |

A real 7-game night (2026-11-30, 184 pool rows) simulated pool-aware at 2,000 worlds took 8-10 s and 195 MB.

## DraftKings scoring, verified

`dk_score`: point +1, made three +0.5, rebound +1.25, assist +1.5, steal +2, block +2, turnover -0.5,
double-double +1.5, triple-double +3, each bonus at most once, counted over points, rebounds, assists, blocks and
steals -- DraftKings' own NBA guide ("NBA Daily Fantasy 101", dknetwork.draftkings.com, 2025-10-17: "Max 1 Per Player:
Points, Rebounds, Assists, Blocks, Steals"). A triple-double ALSO earns the double-double's 1.5 (4.5 in all): stated by
third parties (RotoWire's DFS guides), not on the DraftKings page read; DraftKings' rules pages answer 403 to this host
(as for the NFL rules, CLAUDE.md). Showdown's captain: 1.5x points and 1.5x salary (RotoWire's showdown strategy
pages: "50 points ... 75 points in the contest"), the whole line including bonuses -- also third-party. `dk_score`
equals `nba_matchup.dk_points` on 3,000 random lines (guard DF1); verify the stacking against one settled DraftKings
FPTS when the owner has an NBA export.

## The canonical projection and the injury term (integration with nba_projection)

Merged `worktree-agent-ad3161d9f6aaf8997` (the NBA projection audit: `nba_projection.py`, contract nba-proj-1, and
`nba_availability.py`) at c5e3a6c. `build()` takes its per-player baseline THROUGH `nba_projection.for_pool` (engine
fill on): a man on the published Matchups board is simulated on his record's own `dist.rate_adj` (points, rebounds,
assists, threes), `minutes.projected` and `minutes.nodes`; a man under the board's 18-minute floor, and the men outside
the pool who still take minutes, come from the engine with the BOARD's status read and games -- exactly for_pool's
fill. The book supplies only what the record does not carry: steals / blocks / turnovers (no injury term exists for
them), the play model's history and the copula's inputs. A book that is not the board's (`data_through` differs) is
named in `meta.snapshot_matches_board`; a board player whose record and the book disagree by more than 0.2% is flagged
`board_build_differs` and keeps the record's figures.

**Teammates-out is applied once.** The record carries rung 6 already (`injury.applied`); the engine never multiplies
it again. When the pool rules a regular out AFTER the board's read (or `questionable="out"`, or a questionable man's
if-out scenario), the new absence set goes the contract's way: `without_teammates_out(record)` (rung 6 divided out of
each `rate_adj`), `claim_injury` on that copy (a record already adjusted raises `InjuryAppliedTwice`), then the
engine's term for the new set -- equal to the engine's own figure from scratch (guard DF7, to 2e-5, the record's
six-figure rounding). The 240 fill moves the ruled-out men's MINUTES (the engine's minutes model does not; its
teammates-out version, M6, failed its test); per-minute rates are untouched by it; the usage conservation acts on
world-to-world deviations around an expected volume that already excludes them. Each is named in the row's
`meta.adjustments`.

**Availability.** Every row carries `status` -- the canonical status RECORD (ESPN's word, level, source, read time;
a more severe DraftKings pool word wins and says so) -- with `availability` (`nba_availability.classify`) and `gate`
(`nba_availability.gate`), and the flags (`out`, `doubtful`, `questionable`, `probable`, `status_unknown`,
`status_stale`, `status_no_read_time`, `gate_confirm`, `gate_blocked`). `nba_availability.filter_pool(rows,
id_key="dk_id" or "player_id", confirmed=...)` and `check_lineup` gate the rows directly (guard DF8). OUT: zero
minutes, no projection, no world. Questionable / doubtful / day-to-day: simulated as available, flagged, gate
"confirm", and `scenarios.if_out` gives every pool teammate's mean FP and minutes with him out; `questionable="out"`
rules them all out instead.

**Interface note for the optimizer.** `status` is the status record (a dict with `level`), not a string;
`status_level` holds the string. Added fields beyond the brief: `player_id`, `status_level`, `availability`, `gate`,
`starter_prob`, `minutes.p_play`, `minutes.mean_if_plays`, `uncertainty` {fp_sd, sim_se_mean, mean_band},
`scenarios`, `canonical`, `dk_fppg` (the pool's own AvgPointsPerGame, kept apart from `hist_fppg`, which is rebuilt
from box scores), `meta.rates_used`. `starter` is "confirmed" only when the pool says so (`starter: True`; no minutes
effect is modelled for it), "projected" when his starter rate is 0.5+, else "unknown".

## The 240 fill: a measured weakness, and its registered alternative

The registered fill scales every playing man's draw by one factor. Where a team is far from its usual minutes it
mis-deals them (the top man by the engine's minutes; bias = simulated mean minutes - real, DNP = 0):

| team's fill scale (240 / expected raw minutes) | top man, 2024-25 (fit) | top man, 2025-26 (descriptive) | the engine's own minutes, top man 25-26 |
|---|---|---|---|
| under 0.95 (crowded) | -2.50 | -2.81 | +0.28 |
| 0.95-1.05 | -0.19 | +0.51 | +0.23 |
| 1.05-1.15 | +2.82 | +3.72 | +0.16 |
| 1.15-1.30 (short-handed) | +7.90 | +6.52 | -0.12 |
| 1.30 and up | **+11.86** | **+12.15** | -0.51 |

Most team-games sit near 1 (which is why the registered test passes), but injury-heavy slates are where DFS value
lives. On 2026-11-30 with five Denver regulars inactive, the fill took Jokic to a 47.4-minute mean (real: 36).
Shipped now: every row of a team whose scale is outside [0.95, 1.15) carries `minutes_fill_far`, with the team's
scale and the measured bias for his rank in `meta.adjustments`.

The alternative, **`fill="headroom"` (opt-in, UNPROVEN)**: the difference D = 240 - sum(draws) is dealt by headroom --
an addition in proportion to (H - draw)^gamma, a cut in proportion to draw x (1 - draw/H)^gamma -- so the bench moves
and the 36-minute star barely does (exact: sums to 240, every man in [0, 48]). H = 28, gamma = 1, chosen on 2024-25
by the minutes MAE of minutes-only worlds (`research/nba_dfs_proj_backtest.py fitfill`,
`research/data/nba_dfs_proj/fill_headroom.json`); the surface is flat (4.741-4.765 for H 28-36), so the grid's edge
is not a lead. 2024-25: minutes MAE 5.028 -> 4.741, the top man at scale 1.30+ +11.6 -> +2.1. 2025-26, run AFTER the
registered read and therefore descriptive only: 5.196 -> 4.896, +12.1 -> +3.0. (A guard caught the first version
restarting the whole deal proportionally once every free man passed H -- the star then got the proportional share; it
now deals only the remainder by current minutes, and the refit chose the same H and gamma.) Its own prospective test:

<!-- PREREG2 BEGIN -->
PRE-REGISTRATION 2 (nba_dfs_proj fill="headroom", written 2026-12-02 before any game of its window is played).

Frozen: nba_dfs_proj.simulate, headroom_fill and their helpers as committed with this rule; params.json as
registered in cff5f70; research/data/nba_dfs_proj/fill_headroom.json as committed with this rule (H 28, gamma 1).

Window: every regular-season game dated (Mountain time) 2026-12-03 through 2027-01-31, rows by `research/
nba_dfs_proj_backtest.py rows` (2025-26 + 2026-27 walked, each date projected before it enters the book), read
ONCE by `readfill`, which refuses before 2027-02-03 UTC. Population: POOL as in the first rule.

Arms: the registered proportional fill and the headroom fill, both through nba_dfs_proj.simulate at 1,000 worlds a
game on the same seed (nba_dfs_proj._game_seed(20270203, game id)).

Adopt the headroom fill as the default only if ALL hold: (A) minutes MAE (each man's simulated mean minutes against
his real minutes, a DNP 0) lower than the proportional fill's, the paired difference at z >= 2 with an SE clustered
by game; (B) the fantasy-point mean's squared error not worse than the proportional fill's by more than one SE
(paired, clustered by game; z <= 1); (C) the headroom arm's share below its p10 and above its p90 each inside
[0.07, 0.13]. Otherwise the proportional fill stays the default and `fill="headroom"` stays opt-in and unproven.
The verdict is written to research/data/nba_dfs_proj/fill_read.json; any change of default is a commit after it.
<!-- PREREG2 END -->

PREREG2_SHA256: cee518a9d03eab056285ace6deb6d9bae4fb0048202b4e399b26f6a729d79fb5 (recorded in
research/nba_dfs_proj_backtest.py as FILL_PREREG_SHA256; `readfill` refuses any other text and any date before
2027-02-03 UTC)

### The owner's switch to the headroom fill (2026-12-22)

The NBA DFS card can show this fill before its test is read: a switch, off by default, labelled unproven wherever its
figures appear. The owner asked for it after the players of short-handed teams kept coming out high and those of
crowded teams low, which is the weakness tabled above. Turning it on changes no rule, no window and no default.
**On since 2026-12-23** on his card until he unticks it himself: shown what the fault costs in points
(`research/reports/nba_absences.md`), "Just turn it on for me". The server's default stays the standard fill.

- **What it plays.** `nba_dfs_live.recalc_alt`: `build(fill="headroom")` on exactly the recalculation's own inputs (the
  pool, the statuses, the owner's words and minutes limits) and the same seed, 50,000 worlds, on the PC only. It runs
  after every injury recalculation the watch owes and is stopped when another is asked for.
- **What it cannot touch.** Its files are its own (`nbadfs_alt_<date>`), and nothing the standard model feeds reads
  them: the night's store, the injury watch's change log, the rows frozen at lock, the contest grade, the registered
  tournament capture. `readfill` simulates both arms itself from its own rows, so the test above is unaffected by the
  switch or by anything built with it. A lineup built on it is stamped in the ledger (`settings.minutes_model`).
- **Started games.** Only the standard model's rows are frozen at the tip. A started player keeps this model's row when
  that simulation had landed before his tip; otherwise the frozen standard row is shown, flagged `standard_minutes`.
- **What it does not claim.** The figures on the card are the ones above (2025-26, descriptive: 4.90 minutes missed a
  player against 5.20). Nothing here says it wins contests.

## Limits, unproven parts, and what was not done

- **Announced-out is an upper bound.** The backtest treats every man not dressed, and every DNP whose box reason a
  report would carry, as known before the lock -- as the engine's own research did. Production reads ESPN's report
  (through the board) and the pool's status: a late scratch or an unlisted inactive is a miss there.
- **The play model was fitted on DRESSED men.** Production applies it to the DraftKings pool less those announced out,
  which also holds two-way men not dressed; their P(play) is overstated (they matter little: small minutes). A pool
  that omits rotation men still has them take minutes (they are the book's candidates), with their status read off
  the board.
- **Confirmed starters move nothing** (`confirmed_starter_not_modelled`): no pre-tip starter data was available to
  measure a spot start's minutes.
- **Within-player correlations are two-thirds of measured** (the positive-definite shrink) and two starters' FP
  covary more in the simulation than in reality (8.6 vs 4.3 in 2024-25 development); the team totals and teammates'
  correlations are right on average (table above).
- **2026-27 runs high**: the pool bias is -0.66 (projections 0.66 FP above outcomes), the engine's own -1.80; DD
  probabilities run high in the 0.2-0.5 bins on its small sample.
- **Steals / blocks / turnovers** carry only the engine's rung-1 terms (pace, home): no matchup term was ever built
  for them, and none is added here.
- Not an edge, not a field model: the worlds are for lineup building; ownership, duplication and payouts are the
  optimizer's.

## Guards (`tests/guards_auto_nba_dfs_proj.py`, DF1-DF13, ~5 s)

DF1 scoring on hand-worked lines (DD, TD = +4.5, steals toward the bonus, negative, empty, captain 1.5x; equal to
`nba_matchup.dk_points` and the inner loop's scorer on 3,000 random lines). DF2 240 (+25 an overtime period) in every
world, 48 (+5) cap, five men minimum, on 13-man, 5-man and mostly-DNP rosters. DF3 OUT: zero minutes, no projection,
no world, gate blocked, teammates' minutes up. DF4 the interface: every key, worlds aligned (None exactly where fp is
None), quantiles ordered, P(DD) >= P(TD), E[fp] = the weighted stat means + 1.5 P(DD) + 3 P(TD), a debut fp None
with a reason. DF5 one seed one answer (any pool order); another seed another draw. DF6 no leakage: a book holding the
date refused; a game dated on the lock's day changes nothing (and the same game read a day later does). DF7 the
injury term once (the record's own rates; claim again raises; a newer absence set re-derived from
without_teammates_out equals the engine's figure from scratch; a record still carrying the term refused). DF8 the
availability gate on the rows (filter_pool, check_lineup, confirmation by id; questionable flagged with its if-out
scenario; questionable="out"). DF9 engine_inputs equals nba_matchup.predict. DF10 the fit factors back, the debut
volume is the league's rates, both rule digests recorded, validation.json's label is the rule applied to its own
metrics. DF11 the headroom fill: exact 240 and bounds, stars kept nearer their draw than the proportional fill, the
default path unchanged, `minutes_fill_far` on a short-handed team, `readfill` refusing before its date. DF12 the web
path: nothing simulated and no book loaded, both of the DFS core's matching rules (the upload id or the captain id,
and name + team alone), statuses unchanged with their read time, worlds equal to the store's, the no-store and
stale-store answers, a deterministic store. DF13 the review's fixes: `meta["validation"]["caveats"]` on the web,
simulated, headroom and refused payloads (a fresh copy each call); the board date -- Mountain by default, an Eastern
date the same board with identical rows, a tip time (passed or the pool's `start_ts`) deciding through `clock.mt_date`
over a wrong date, the disagreement stated, an unknown convention refused; the children's ledger rows keeping the last
400 bytes of stderr (300 in the message on a timeout). DF10 also checks validation.json pins the read's uncommitted
rows and eval files by sha256.

## Reproducing

    python3 research/nba_matchup_fetch.py <raw> --seasons 2023,2024,2025,2026      # ESPN summaries (never committed)
    DEEP_CACHE_DIR=<store> python3 research/nba_matchup_build.py <raw> --seasons 2023,2024,2025,2026
    python3 research/nba_dfs_proj_backtest.py rows <store> <work> 2024    # and 2025, 2026
    python3 research/nba_dfs_proj_backtest.py fit <work>                  # 2024-25 only -> params.json
    python3 research/nba_dfs_proj_backtest.py eval <work> 2025            # and 2026 (refuses another rule text)
    python3 research/nba_dfs_proj_backtest.py report <work>               # the rule, once -> validation.json
    python3 research/nba_dfs_proj_backtest.py fitfill <work>              # 2024-25 only -> fill_headroom.json
    python3 research/nba_dfs_proj_backtest.py readfill <work>             # not before 2027-02-03 UTC

Cut games kept: 2023-24 1,218, 2024-25 1,222, 2025-26 1,213, 2026-27 302 (through 2026-12-01) -- the engine's own gate,
the same counts as `nba_matchup.md` for 2024-25 and 2025-26.

**Not reproducible from committed files alone.** The rows (`rows_<season>.pkl.gz`, 1.7-6.9 MB) and the per-season eval
files (`eval_<season>.pkl.gz`, 16-62 MB) are ESPN-derived and not committed; guard DF10 re-applies the rule to the
metrics validation.json stores, not to the rows. validation.json now pins every file the read used (`inputs`: sha256,
size, UTC build time; `report` writes them on any rerun), and the stored metrics were recomputed from the pinned eval
files after the review and came back identical for both seasons. A rebuild from ESPN's summaries can be checked
against those digests; whether it reproduces them byte for byte (ESPN revises summaries, pickles are not canonical)
has not been tested.

| file | sha256 | built (UTC) |
|---|---|---|
| rows_2025.pkl.gz | 884f18d5e56e6b0dd89e361f1c21e685171dc1c919067e0b78cb2b4c6bb49839 | 18:25:37 |
| rows_2026.pkl.gz | 03eed4449cc137efd5880579c6d314e56bb1e54654788e4b7b5851b85a48cedb | 18:23:33 |
| eval_2025.pkl.gz | 8753b1c2fe2a6dd9f02753f856ea8f00093338772c85ec70663313287786b2e1 | 18:59:56 |
| eval_2026.pkl.gz | 23885e4a717a5998032166fc8ac17e8e18862dddbdd65c765697a718b62ce94b | 18:52:18 |
