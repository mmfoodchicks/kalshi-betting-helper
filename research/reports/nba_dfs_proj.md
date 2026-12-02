# NBA DFS projections: DraftKings fantasy-point distributions from simulated team-games

`nba_dfs_proj.py` (production), `research/nba_dfs_proj_backtest.py` (fit and walk-forward backtest),
`research/data/nba_dfs_proj/params.json` (the fit), `research/data/nba_dfs_proj/validation.json` (the verdict),
`tests/guards_auto_nba_dfs_proj.py` (guards). Seasons are named by their start year (2025 = 2025-26).

## The rule, written before any 2025-26 or 2026-27 row was simulated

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
