# UFC deep dive (2026-12-03)

Research only. Nothing in production was changed. Every figure below names the
function that produced it; the scripts are `research/ufc_dd_*.py`, their
outputs `research/data/ufc_dd/*.json`, and all of them replay offline from the
committed bout table (`bouts.json`, built by production's own
`ufc_backtest.bouts` / `ufc_data.fighter_rating` behind a URL cache).

The short version, for a reader with one minute:

1. **The fight-winner model is far behind the book and adds nothing to it.**
   On 1,107 priced bouts of 2024-2026 its log loss is 0.6806 against the
   closing line's 0.5909 (+0.0896 a bout, SE 0.0110 clustered over 152 cards).
   The best blend weight is 0.00 in 2024 and in 2025. The 10% the board gives
   it today made the blend *worse* than the book alone (+0.0030, SE 0.0011).
2. **The DraftKings projection is worse than the book's win probability with
   nothing else attached.** Correlation with the real DK score: the sim's
   projection 0.253, the book's P(win) alone 0.449 (2,214 fighter-rows).
   Losers are projected at 25.1 points and score 14.0.
3. **Kalshi trades five UFC prop series a bout; the app prices the thinnest
   one and ignores a liquid one that beats the simulator.** Kalshi's "goes the
   distance" price: log loss 0.586 on 85 fights; the sim 0.671; a base rate
   0.689.
4. **Three correctness defects touch the record**: slips are built and logged
   off in-fight prices, recipes are built and logged off empty books days
   before the card (a 33% slip paying 1.13x), and Kalshi names are joined to
   ESPN names by last name across every open card.

---

## A. How the stack works, end to end

### A.1 Data sources

| Source | What is read | Where | Terms / robots status (read 2026-12-03) |
|---|---|---|---|
| ESPN core API `sports.core.api.espn.com/v2/sports/mma` | the card, each athlete's event log, per-bout status and box score, career record, bio, a sportsbook moneyline | `ufc_data.py:21-22`, `ufc_backtest.py:46` | Undocumented. `robots.txt` on the API host answers 403 (no file served). Terms not read here. The whole app already depends on this host. |
| Kalshi public API | `KXUFCFIGHT` (one market a fighter), `KXUFCROUNDS` (ends before round N) | `ufc_prices.py:19-43`, `ufc_combo.py:60-122` | Documented public market data (`docs.kalshi.com`, robots allow). Rate-limited: `UFCC-rounds` / `UFCC-fights` 429s appear in 16 of November's daily ledger snapshots (each a 7-day window); none in the current one. |
| DraftKings | the MMA slate CSV and contests | `dk.py` (`"ufc": "MMA"`), `simulate.dfs_build` | As the rest of the app. Not fetched in this pass. |

One ESPN call pattern matters for cost: a fighter's rating is one event log,
up to 25 competitions, up to 24 status/statistics reads and up to 9 career
records (`ufc_data.py:83-167`). Measured here: 59 requests for one veteran;
this audit's three-year table took 39,047 distinct URLs.

### A.2 Ratings (`ufc_data.py`)

- `fighter_rating(fid, as_of)` (`:75-195`): the 8 most recent completed bouts
  (`_MAX_FIGHTS`, `:23`) by date, each read for significant strikes landed and
  absorbed, takedowns, knockdowns, minutes (`_minutes`, `:50-61`; ESPN's
  `displayClock` is elapsed time in the round -- checked: on 882 finishes the
  two fighters' control time never exceeds the elapsed time it implies).
- Every rate is shrunk toward a league constant by 4.5 pseudo-fights
  (`_shrink`, `:198-202`; constants `_LG`, `:24-25`, hand-set).
- Output rates (strikes, takedowns, knockdowns per time) are multiplied by a
  strength-of-schedule factor from the recent opponents' **career** win rate,
  clamped 0.88-1.12 (`:151-166`).
- Finish rate and durability come from the **career** record, pre-UFC fights
  included (`career_profile`, `:205-241`), not the box scores (`:171-176`).
- Regional bouts are in the event log but carry no `statistics` key, so
  `detail` drops them (`:118-123`); they still occupy slots among the "8 most
  recent".
- `power_rating` (`:270-288`) is a display number only. It does not enter the
  win probability.
- `card()` (`:310-336`): `events?limit=3`, first item. Cached 6 h.
- Nothing in `_LG`, `_K`, `_SOS_K`, `_RW` was fitted; the file says so in
  places and not in others.

### A.3 The fight simulator (`ufc_sim.py`)

- `win_prob` (`:45-52`): a logistic of a "dominance" sum -- strike
  differential (volume x opponent's defence), takedown differential x 0.45,
  knockdown rate x opponent's (1 - durability) x 4 -- over `_SCALE` 3.6 (`:19`).
  None of the four constants is fitted.
- `_apply_bio` (`:193-222`): durability fades 3.5% a year past 34 (output and
  wrestling at half that), 1% of striking volume per inch of reach, a southpaw
  vs orthodox nudge. Applied on the live board only (`_compute_board`,
  `:225-243`); the backtest never calls it.
- `simulate_bout` (`:79-190`), 15,000 fights a bout on the board:
  - the winner is a coin at `win_prob`;
  - a finish happens with `p_finish` = both fighters' finish threat x
    (1.3 - opponent's durability), x 0.7, clamped 0.15-0.80 (`:86-88`),
    **independent of who wins**;
  - the finish round is 1 + Poisson(0.45 to 0.90) (`:116-117`), a finish past
    the last round becomes a decision;
  - KO vs submission from the winner's knockdown and takedown rates (`:123-125`);
  - each fighter's strikes, takedowns and knockdowns are independent Poissons
    at his matchup rate x the fight's length (`:137-144`) -- the **same** rate
    whether he won or lost; control time is 30-110 s a takedown capped at 70%
    of the fight (`:147-148`); "advances" are Poisson(0.6 x takedowns) paid at
    the reversal price (`:149`);
  - DraftKings points from `dk_scoring.UFC` (`dk_scoring.py:23-32`).
- The board keeps 1,000 index-aligned samples a fighter (`dk_arr`, `won_arr`)
  and per-sample end round and method (`:159-190`).
- `board()` (`:250-263`): non-blocking, 6 h, shared through boardshare as
  `ufc_board2`; the PC builds it on its boards pass (`pc_worker.py:478`).

### A.4 Kalshi pricing and the blend (`ufc_prices.py`)

- `_market_map` (`:19-43`): every **open** `KXUFCFIGHT` market keyed by the
  normalised `yes_sub_title`, plus a last-name key (`setdefault`, `:39`).
- `attach` (`:87-155`): market win % = the two YES **asks** normalised
  (`:113-115`); model weight w = min(n / (n + 4), cap) with n the smaller
  UFC fight count (`:116-118`); `fair_win` = w x model + (1 - w) x market
  (`:141`), then `calibrate.ufc` (the identity today: params `[1.0, 0.5, 0.0,
  509]` in `errors/calib-params-latest.json`); `edge` = fair - ask, no fee
  (`:152`).
- The cap is `model_trust.weight("ufc")` (`ufc_prices.py:46-84`,
  `model_trust.py:77-92`): the fitted weight shrunk toward 0.20 by
  n / (n + 150), floored at 0.05. Server today: fitted 0.05 on n = 299 ->
  **effective 0.10** (`errors/sharp-latest.json`, `trust.weights.ufc`). So
  every bout where both fighters have a UFC fight blends at exactly 0.10, and
  a debutant's bout at 0.
- An unpriced fighter's `fair_win` is the raw model figure (`:138-140`).

### A.5 The record (`predlog.py`)

- `_harvest_ufc` (`:802-834`), every 15 minutes on the server: one row per
  fighter market, the **blend** (`fair_win_raw`) to bucket `ufc`, the raw
  model to shadow bucket `ufc_model`, both beside the two-ask de-vig, only
  while now is before midnight ET of the ticker's day (`_event_ts`, `:380-409`).
- Graded off Kalshi's result at the row's stored `close_time` (`resolve_due`,
  `:666-743`). Draws, no-contests and cancellations settle "scalar" and are
  kept out of the binary record.

### A.6 Combos, recipes, wall (`ufc_combo.py`, `ufc_presets.py`)

- Two leg types, YES only: "X wins" at the board's fair win, and "fight ends
  before round N" read off the sim's end-round samples and market-blended by
  `combo_engine.blend_candidates` (`ufc_combo.py:137-197`).
- Same-fight stacks are priced off the joint samples (`mlb_sim.game_bundles`).
- Eight locked recipes (`ufc_presets.py:33-83`), rebuilt when the card changes
  or every 30 minutes (`_STALE_S`, `:31`), filed in the slip ledger by leg set
  (`ensure_logged`, `:236-257`; `sliplog.log_from_item`).
- Routes: `/api/ufc` (`app.py:4455`), `/api/ufc/parlay` (`:5321`),
  `/api/ufc/presets` (`:5479`).

### A.7 DFS (`simulate.py`)

- `apply_ufc` (`:1039-1113`) replaces each DraftKings fighter's CSV projection
  with the board's, after `_reblend_bout` (`:984-1036`) resamples the bout's
  win and loss branches to the blended fair win. The cross-bout correlation
  defect of the 331 receipt is fixed at HEAD (`rng.shuffle(idx)`, `:1026`).
- Lineups never hold both fighters of a bout (`exclusive`, `:1164`).
- Objectives: projection, ceiling, leverage, median, and `confidence`
  (`:560-591`): projection x sqrt(fair win), x 0.75 for a fade of the book,
  x 0.85 thin, x 0.60 defaulted. All four multipliers are hand-set.
- UFC lineups are logged but **not graded** (`dfslog.py:50`: "no feed we read
  carries them").

---

## B. How good it is, measured

### B.1 The live record against Kalshi (errors/sharp-latest.json, read 2026-12-03)

Definition (`predlog.vs_market`, `:519-559`): graded rows that carry a market
figure; log loss and Brier of the logged probability and of the two-ask
de-vig logged beside it. **One row per fighter market, so two rows a fight.**

| Bucket | What was logged | Rows | Log loss | Kalshi's | Edge | Brier / Kalshi's |
|---|---|---|---|---|---|---|
| `ufc` | the blend | 96 (48 fights) | 0.6022 | 0.5980 | -0.0042 | 0.2057 / 0.2035 |
| `ufc_model` (shadow) | the raw model | 96 (48 fights) | 0.6657 | 0.5980 | -0.0677 | 0.2370 / 0.2035 |

- 509 `ufc` rows are graded in all; 413 of them were logged before
  2026-10-29, carry no market figure, and predate the pre-fight rule.
- The published record is sums only: **it has no standard error**, and its 96
  rows are 48 fights, each counted twice.
- `close.n` is 0 for both buckets: no closing snapshot has ever been taken for
  a UFC row (defect C.6).

### B.2 The same comparison rebuilt with a standard error (`ufc_dd_kalshi_eval.py`)

122 fights Kalshi still lists as settled (2026-09-26 to 2026-11-21), joined to
ESPN; 98 are modelled (16 more have fewer than two rated fights between the
fighters, 8 did not join by name). One row a **fight**. "Kalshi" is the two
YES mids normalised, from the last hourly candle ending at least one hour
before the market closed (a market closes when the winner is declared).
"Model" is production's `win_prob` on point-in-time ratings with the career
record rolled back and the bio as of the bout -- not the stored trust state,
not the 15,000-sim draw.

| On 98 fights, 10 cards | Log loss | minus Kalshi (SE by card) |
|---|---|---|
| Kalshi pre-fight mid | 0.6194 | |
| Model alone | 0.6742 | +0.0548 (0.0370) |
| Blend at 0.05 | 0.6188 | -0.0006 (0.0019) |
| Blend at 0.10 (served) | 0.6187 | -0.0007 (0.0038) |
| Blend at 0.20 | 0.6196 | +0.0002 (0.0074) |

- The model alone loses by about the amount the live record shows (+0.055
  here, +0.068 there). With 10 cards the SE is 0.037: this sample alone does
  not prove it. B.3 does.
- No blend weight is distinguishable from Kalshi on 98 fights.
- Kalshi's fight books are deep and tight before the fight: ask sum mean
  101c, max 102c; lifetime volume median 1.40 million contracts a fight,
  minimum 373,050.
- Kalshi against ESPN's closing book on the 88 fights that have both: 0.6101
  vs 0.6143, ESPN minus Kalshi +0.0043 (SE 0.0031); mean absolute gap 1.07
  points. They are the same price.
- Kalshi's price moved 0.66 points on average (max 3.0) between midnight ET
  and the last hour before the bout.
- Where the model and Kalshi differed by 20+ points (27 fights) the model's
  side was given 55.1% by the model, 28.9% by Kalshi, and won 29.6%.

### B.3 The model against the closing book, three years (`ufc_dd_backtest.py`)

Bout set: completed UFC bouts with a flagged winner, an ESPN moneyline pair
and a model figure. Market: ESPN's `moneyLine` from the first odds provider,
de-vigged (`ufc_backtest.bouts`, `:65-124` -- the closing line on a finished
bout). Three model figures, all production's `win_prob`:

- `p_prod`: `ufc_backtest.predict` exactly as shipped.
- `p_pit`: the same with each fighter's career record rolled back to the bout
  date (defect C.4 removed).
- `p_live`: `p_pit` plus `_apply_bio` with age as of the bout -- what the live
  board simulates from.

| Year | Bouts / cards | Book log loss | `p_prod` | `p_live` | `p_live` minus book (SE) | Model accuracy / book's |
|---|---|---|---|---|---|---|
| 2024 | 489 / 68 | 0.5784 | 0.6931 | 0.6915 | +0.1130 (0.0169) | 57.3% / 71.6% |
| 2025 | 495 / 65 | 0.5946 | 0.6680 | 0.6682 | +0.0736 (0.0164) | 60.8% / 68.3% |
| 2026 | 123 / 19 | 0.6258 | 0.6793 | 0.6869 | +0.0611 (0.0254) | 52.0% / 68.3% |
| All | 1,107 / 152 | 0.5909 | 0.6803 | 0.6806 | **+0.0896 (0.0110)** | 58.3% / 69.7% |

(2026 has 123 priced bouts because ESPN carries a 2026 moneyline only from
September: 129 of 561 bouts.)

- **Blend weight**, fitted in sample: 0.00 on 2024, 0.00 on 2025, 0.05 on
  2026's 123. Fitted on earlier years and applied to the next: 0.00 both
  times, so the held-out blend IS the book.
- **The served weight costs**: 0.10 x `p_live` + 0.90 x book against the book
  alone is +0.0055 (SE 0.0017) in 2024, +0.0014 (0.0018) in 2025, -0.0004
  (0.0027) in 2026, **+0.0030 (0.0011)** pooled.
- **What `model_trust` recorded is reproduced**: the first 300 priced 2025
  bouts give model 0.6681, book 0.5947, best weight 0.05 here; the server's
  record says 0.6683, 0.5961, 0.05 on 299. That figure is **in sample** (the
  weight is fitted and scored on the same bouts), covers 2025-01 to
  2025-08-02 only, and its 0.05 beats 0.00 by less than 0.0001 nats.
- **Calibration**: a logistic of the result on logit(model) has slope 0.59
  (1 = calibrated): over-confident. In ten-point bins of the model's
  favourite: 60-70% said, 60.3% won (305); 80-90% said, 77.8% won (18);
  90%+ said, 1 of 3 won. The book: 60-70 -> 62.7% (405), 70-80 -> 78.3% (286),
  80-90 -> 87.8% (139).
- **Its disagreements are its errors.** The model sits 10+ points from the
  book on 711 of 1,107 bouts (64%) and 20+ on 337 (30%). On those 337 the
  side the model likes more was 53.4% by the model, 26.3% by the book, and
  won 22.6%.
- **The backtest's leak is real and small**: `p_prod` beats `p_pit` by 0.0050
  nats a bout (SE 0.0004) -- today's career record flatters the model by that
  much. It does not change any conclusion.
- **The bio adjustments** (never backtested before): `p_live` minus `p_pit` is
  -0.0048 (SE 0.0024). A weak gain, 2.0 SE, from constants nobody fitted.
- The closing line beats the opening line by 0.0085 nats (SE 0.0037, 1,131
  bouts); the line moves 4.6 points on average between them.

### B.4 Method and round (`ufc_dd_simcheck.py`)

Production's `simulate_bout`, 4,000 fights a bout, point-in-time inputs (career
rolled back for durability **and** finish rate), against ESPN's result on
1,490 modelled bouts. "Base" is the previous year's realised rate for the
same scheduled length; skill = base log loss minus sim log loss (positive =
the sim beats a stale constant), SE by card, 988 bouts of 2025-2026.

| Event | Sim mean | Realised | Skill vs base (SE) |
|---|---|---|---|
| Finish (KO or sub) | 43.7% | 50.6% | +0.026 (0.009) |
| KO/TKO | 26.0% | 33.4% | +0.034 (0.011) |
| Submission | 17.7% | 17.2% | +0.015 (0.004) |
| Ends before round 2 | 22.5% | 26.0% | +0.025 (0.008) |
| Ends before round 3 | 38.1% | 40.9% | +0.041 (0.009) |
| Ends before round 4 (5-rounders, 154) | 43.3% | 44.8% | +0.060 (0.023) |
| Ends before round 5 (5-rounders, 153) | 44.7% | 51.0% | +0.058 (0.025) |

- The simulator carries real information about how a fight ends: it beats a
  base rate on every row. That is its one measured strength.
- It under-states finishes by 7 points, and the realised rate is rising
  (three-round bouts: 43.7% in 2024, 50.3% in 2025, 56.1% in 2026), so a
  fixed formula falls further behind each year.
- A five-round fight almost never finishes late in the sim: round 4 holds
  1.4 points of finish mass against a realised 6.2.
- `_method` files a DQ as a decision (3 of 1,686) and a doctor stoppage as a
  KO (13); neither moves a figure above.

**Against Kalshi** (`ufc_dd_kalshi_props.py`): on the 85 settled
`KXUFCDISTANCE` fights that join a modelled bout (9 cards), pre-fight mid as in
B.2:

| Forecast of "goes the distance" | Mean | Log loss | minus Kalshi (SE) |
|---|---|---|---|
| Kalshi | 39.0% | 0.5864 | |
| The sim's P(decision) | 54.3% | 0.6711 | +0.085 (0.058) |
| 2025 base rate | 49.4% | 0.6888 | +0.102 (0.046) |
| Realised | 37.6% | | |

Kalshi's distance price beats a base rate at 2.2 SE and the sim at 1.5 SE on
9 cards. A small sample; the direction is the same as every other comparison
in this report. Kalshi's "distance = YES" agreed with ESPN's decision on all
85.

### B.5 DraftKings points (`ufc_dd_simcheck.py`)

Realised points from ESPN's box under the app's own table
(`dk_scoring.UFC`): 0.2 x significant strikes + 5 x takedowns + 10 x
knockdowns + 0.03 x control seconds + 5 x reversals + the win bonus. 2,980
fighter-rows. This is the first time the UFC projection has been scored
against anything.

| | Sim | Realised |
|---|---|---|
| Mean points | 53.27 | 47.48 (bias -5.78, SE 0.29) |
| Given a win | 81.43 | 81.00 |
| Given a loss | **25.14** | **13.97** |
| Significant strikes | 54.3 | 43.2 |
| Takedowns | 1.22 | 1.07 |
| Knockdowns | 0.45 | 0.23 |
| Control seconds | 84.9 | 124.4 |
| "Reversals" | 0.73 | 0.13 |
| Win bonus | 25.6 | 26.9 |
| Fight minutes | 11.56 | 11.08 |

- **Coverage**: a realised score falls under the sim's 10th percentile 19.9%
  of the time, inside 10-90 69.2%, over the 90th 11.0% (10 / 80 / 10 is
  calibrated). The floor is the broken end.
- **Losers** are projected 11 points high: the sim gives a loser the same
  strike rate and the same fight length as a winner. Real losers are out-struck
  and finished.
- **The sim pays for something DraftKings stopped scoring**: 0.6 "advances" a
  takedown at 5 points each. ESPN's reversals average 0.13 a fighter-bout;
  the sim's term 0.73 (3.0 points of phantom score, wrestlers most).
- **Knockdowns are double** the real rate.
- **Signal**: correlation of the raw projection with the real score 0.253;
  of the sim's own win/loss branches reweighted to the *book's* win
  probability (what the DFS reblend does at a small model weight) 0.423; of
  the **book's win probability alone** 0.449 (2,214 priced fighter-rows).
  MAE 32.3 raw, 29.7 reweighted. The fighter-specific part of the projection
  subtracts information from the price. Correlations, nothing fitted, so
  nothing here is in sample; it is still one statistic on one table, and the
  replacement needs its own test (plan item 9).
- The receipt's shadow study (Van + Pantoja in every DK-legal build) rested on
  these loser projections: a pair's joint value is overstated by roughly the
  loser's 11 points.

---

## C. Defects

Severity: **high** = corrupts a record or a number the owner reads as a
scoreboard; **medium** = wrong figure or silent degradation; **low** = cosmetic
or latent.

### C.1 HIGH -- slips are built and logged off in-fight prices

- `ufc_presets.tick` (`ufc_presets.py:342-373`) rebuilds every 30 minutes for
  as long as the card is "the card"; `ufc_combo.build_parlay` reads live asks;
  `sliplog.log_from_item` (`sliplog.py:28-86`) refuses a live leg only when the
  leg says `live` or the matchup carries a red dot (`:38-42`). No UFC leg ever
  carries either, or a start time. `/api/ufc/parlay` files every custom build
  the same way (`app.py:5405`).
- Scenario: Saturday, main card under way. A fighter two rounds up trades 93c.
  His fair win is 0.9 x 93 + 0.1 x model, the likeliest leg on the card. The
  next tick builds "5 Favorites" with him in it, a new leg set, logged under
  `ufc_fav5`, graded a win. The recipe's record and the wall of wins now hold a
  slip that knew two rounds of the fight.
- The Fights view has the same hole: `/api/ufc` attaches the live ask to a
  bout in progress and prints fair win and edge with no "live" mark
  (`app.py:4455-4474`). `predlog` is safe (midnight-ET cutoff, checked against
  262 settled markets: the earliest real close is 10.3 h after it).
- Fix: carry each bout's start (ESPN's per-competition `date`, already in the
  event JSON `card()` reads) on the board; a leg whose bout has started is
  `live`; recipes stop rebuilding at the first bout's start; the Fights card
  marks started bouts. Guard: a synthetic board with one started bout yields
  no logged slip. Not verified in the slip ledger itself (not on the data
  branch) -- the code path is proven, the count of polluted slips is unknown.

### C.2 HIGH -- recipes are built and logged off empty books

- Kalshi lists a card days ahead (settled fight markets opened a median 107 h
  before the ticker's midnight; Saturday's opened Wednesday). On 2026-12-03
  05:20 MT, 51 hours before the first bout, 28 of 32 open `KXUFCROUNDS` rungs
  were 50c+ wide (typically bid 3 / ask 96), total lifetime volume 16 contracts.
  `ufc_combo._rec` (`:74-87`) calls any ask in 1-99c a price.
- Run through production's own `ufc_presets.build_all` on that card
  (`ufc_dd_live_card.py`): "3 Finishes" and "Early finish 60%+" are the same
  three legs at 94c, 97c and 96c -- a 33.1% slip paying 1.13x, EV -62.5%. Both
  have 2+ ticketed legs, so both are filed.
- The books do fill: settled rungs have a median lifetime volume of 14,461
  contracts. The ledger keeps the first build of a leg set, so the recipe is
  graded at Thursday's price. (One snapshot of one card; how early the rung
  books usually fill was not measured.)
- Fix: a recipe leg needs a believable book (two-sided, a spread ceiling, or
  `combo_engine.tradeable` plus a spread test); a recipe with an unbelievable
  leg waits and says why. Guard: the 2026-12-03 book replayed builds neither
  recipe.

### C.3 HIGH -- Kalshi and DraftKings names are joined by last name, across cards

- `ufc_prices._market_map` (`:39`) and `ufc_combo.markets` (`:104`) add a
  last-name key over **every open card** (52 markets, two cards, on
  2026-12-03) with `setdefault`, so the first fighter of that surname wins.
  `attach` (`:107-108`) and `bout_cands` (`:155`) fall back to it, and
  `attach` never checks that the two markets it de-vigs are the same event.
- Measured on Saturday's card (`name_match_20261203.json`): 4 of 28 fighters
  match only by last name (Kalshi "Sharabutdin Magomedov", ESPN "Shara
  Magomedov"). Over 98 settled fights, 18 needed it. And this card holds
  **Mairon Santos and Gabriel Santos** in different bouts: both match exactly
  today; one spelling difference and Gabriel takes Mairon's price, his "market
  win" is de-vigged against a man from another fight, and `_harvest_ufc` logs
  his probability under Mairon's ticker (the record is keyed on the ticker).
- `simulate._norm_name` (`:397-400`) does not strip suffixes: the 331
  receipt's "Michael Aswell Jr." still falls to the CSV projection, and its
  last-name fallback has the same collision (`:1072-1078`).
- Fix: join per bout -- find the Kalshi **event** whose two `yes_sub_title`s
  match the two ESPN names (exact, then last name *within that event*), drop a
  last name that is ambiguous, require one event key for the pair, strip
  generational suffixes. Guard: the Santos card with one name misspelt.

### C.4 MEDIUM -- the measurement that sets the model's weight is not what it says

`ufc_backtest` (`model_trust.refresh`, `model_trust.py:182-195`):

1. **In sample**: the weight is fitted and scored on the same bouts
   (`ufc_backtest.py:180-185`). Held out it is 0.00 (B.3).
2. **Not point-in-time**: `fighter_rating(as_of)` filters box scores by date
   but reads today's `career_profile` for durability, finish rate and strength
   of schedule (`ufc_data.py:151-176`), so the bout being predicted is inside
   the durability figure. Worth 0.0050 nats (SE 0.0004) to the model.
3. **Not the live model**: `predict` (`:127-142`) skips `_apply_bio`.
4. **A fixed stale window**: `years=(2025,)` with `rows[:limit]` (`:164`) is
   the first 300 priced bouts of 2025, through 2025-08-02, forever.
5. **A live line as the close**: `bouts` takes the first odds provider
   (`:100`); on 8 bouts of 2024 that provider is "ESPN Bet - Live Odds".
6. **Zero is unreachable**: `weight()` floors at 0.05 and shrinks toward 0.20
   (`model_trust.py:41-43, 89-92`). A fit of 0.00 on 299 bouts serves 0.067; a
   fit of 0.00 on any sample serves at least 0.05.

Fix: roll the career back (this pass's `career_asof` does it from the event
log), apply the bio as of the bout, refuse live providers, a rolling window
ending at the last settled card, fit on the earlier half and score on the
later, and let a sport's weight be 0.

### C.5 MEDIUM -- the board gives the model weight it has not earned, and hides when it has all of it

- At the served 0.10 the blend is measurably worse than the closing book
  (B.3) and indistinguishable from Kalshi on 98 fights (B.2). A positive
  "edge" on the Fights card can only be the model rating a fighter above the
  book: on Saturday's card all seven positive edges are such sides, five of
  them outright `fades_market` rows (`live_card_20261203.json`), and "Pays 5x"
  / "Pays 10x" read +0.8% / +2.4% EV on two and three of those underdogs. On 337 historical bouts those sides won 22.6%
  against the book's 26.3%.
- When Kalshi does not answer, `attach` sets `fair_win` to the raw model
  (`ufc_prices.py:138-140`) and the page prints it as the big number with no
  label (`static/app.js:4922-4924`). `_market_map` swallows the failure with a
  bare `break` (`:30-31`): no ledger entry, while the same 429 on the combo
  path is ledgered as `UFCC-fights`.
- Fix (the owner's call, see plan item 5): headline = Kalshi's de-vigged mid,
  the model beside it, as soccer does (`MODEL_WEIGHT` 0); an unpriced bout
  says "no Kalshi price - model only"; `errlog.note("UFCP-market-map", e)`.

### C.6 MEDIUM -- the UFC record cannot see a closing line and grades late

- `predlog.snapshot_closes` (`:412-446`) takes the 40 nearest ungraded rows by
  `(event time, ticker)` each pass. A UFC row's event time is midnight ET of
  its day, the same instant as every day-only tennis ticker, and "KXATP..." /
  "KXITF..." sort before "KXUFC...". Tennis has 56,002 logged rows and 4,357
  closing snapshots; UFC has **0** of 551. (The mechanism is read from the
  code and fits both counts; it was not watched happening.)
- `resolve_due` waits for the stored `close_time`, which is Kalshi's backstop
  (2 days after the card today, 14 in September); the market itself settles
  minutes after the fight (`can_close_early`). Its comment says "Tennis/UFC
  close at event time" (`predlog.py`, the early-probe note), which is false
  for UFC.
- The log-time market is the two-**ask** de-vig; on a wide prelim book (ask
  sums up to 125c on Thursday) that is a noisy level. The mid is available.
- `calibrate`'s "ufc" pairs (`calibrate.py:307`) include the 413 rows logged
  before the pre-fight rule. It fits the identity today; if it ever moves, it
  moves on those.
- Fix: a per-bucket share of the snapshot budget (or a fair round-robin),
  probe UFC rows from the evening of the card, log the mid, and start the
  calibration's sample at 2026-10-29.

### C.7 MEDIUM -- a failed ESPN read is cached as "no data" for two weeks, silently

- `racing._cached` (`racing.py:456-470`) stores a `None` like any answer.
  `fighter_rating`'s `build` returns `None` when the event log read fails
  (`ufc_data.py:84-87`), so one timeout makes that fighter a league-average
  placeholder (`_default`, "no data") for 14 days in that process; a failed
  per-bout read (`:118-123`) silently drops the bout and the rating is shrunk
  harder; `card()` failing caches "no card" for 6 h. None of it is ledgered.
- Scenario: the server builds the board as the fallback while ESPN is
  throttling. Three fighters come back defaulted, the board is published for
  6 h, DFS projects them at the league average, and nothing says why.
- Fix: failures get a 60 s hold (the rule `dk._lobby_cached` already follows),
  an `errlog.note("UFCD-rating", e)`, and a `degraded` flag on the fighter.

### C.8 MEDIUM -- the simulator's scoring and distributions (B.5)

Each is a model change and wants a held-out test before it ships (plan item
9), except the first, which is a fact to check:

1. **DraftKings' table.** `dk_scoring.UFC` pays 0.2 a significant strike and
   nothing for other strikes. My recollection of DraftKings' current MMA rules
   is +0.2 a strike **and** +0.2 more a significant strike (0.4 a significant
   strike), with the old "advances" removed in favour of control time. **I
   could not verify it today** (DraftKings refuses this network) and the guard
   at `tests/combo_audit_guards.py:5505` pins the repo's number, not
   DraftKings'. The owner can settle it in a minute on the rules page. The
   stake if I am right: 0.2 x 61.0 total strikes = +12.2 points a fighter-bout
   missing from every projection, on a 47.5 mean.
2. The phantom reversals (0.73 vs 0.13), `ufc_sim.py:149`.
3. Losers at the winner's rates (25.1 vs 14.0), `:137-139`.
4. Knockdowns at twice the real rate, `:141-144`.
5. Control time 32% low, `:147-148`.
6. Finishes 7 points low; no late finishes in five-rounders, `:86-88, 116-117`.

### C.9 LOW -- the UFC page

- "it keeps ~16%" is hard-coded twice (`static/app.js:4923`, `:4940`); the
  served weight is 0.10 and rides on the payload as `confidence`.
- The card's date is ESPN's **UTC** date (`ufc_data.py:335`), printed raw.
  A bout's UTC date differs from its Mountain date on 661 of 1,686 bouts
  (100 of 155 cards): a Saturday-evening card shows Sunday. The same date
  files the recipes' slips. No bout shows a start time; the owner's times are
  Mountain.
- The KO / SUB / DEC bar is the raw sim (finishes 7 points low, never tested
  until this pass) with no label; "DK proj / ceil" on the Fights card is the
  **unblended** projection while the DFS view builds on the blended one.
- "Edge" is fair minus ask with no fee, and no stamp says how old the board or
  the prices are; the view loads once (`dataset.loaded`) and never refreshes.
- Fighter names go into `innerHTML` unescaped (`:4932`).
- The page has no record: nothing on it says the model is 0.068 nats behind
  Kalshi on its own graded fights.
- `dfslog.NOT_GRADED["ufc"]` says no feed carries strikes and control time.
  ESPN's box does (`SSL`, `TSL`, `TDL`, `KD`, `TIC`, `RV`), on every one of
  the 1,686 bouts read here. UFC lineups can be graded.

### C.10 LOW -- smaller things

- `_method` (`ufc_data.py:64-72`): a DQ is a decision.
- `fighter_rating` reads only the event log's first page (25, newest first;
  the `[-60:]` at `:94` suggests 60 were expected). Harmless live.
- Kalshi's `occurrence_datetime` is **after** the market's real close on 86% of
  settled fight markets (median 4.0 h late). Never use it as a start.
- 5 of 122 settled fights had markets that opened AFTER the ticker's midnight
  ET: the pre-fight rule can never log those. Lost rows, not a leak.
- The ticker's date can be the day before the fights (`26NOV06` markets closed
  46 h after its midnight). The pre-fight cutoff is conservative there.
- Two stray files from a mis-typed shell line in this session sit outside the
  repo: `/fetch25.log` (empty) and `/ufc_dd/http.sqlite`. The safety check
  refused my removal; they are harmless and can be deleted by hand.

---

## D. Data gaps and lawful sources

What is missing, in order of what it would buy:

1. **Kalshi's own prop prices -- free, documented, already reachable.**
   Lifetime volume on the settled markets Kalshi still lists (126 bouts):

   | Series | Markets | Median volume a market | Total | Used today |
   |---|---|---|---|---|
   | `KXUFCFIGHT` winner | 262 | 620,773 | 282.7 M | yes |
   | `KXUFCMOV` method by fighter | 882 | 64,380 | 102.9 M | no |
   | `KXUFCDISTANCE` goes the distance | 126 | 95,789 | 13.8 M | no |
   | `KXUFCVICROUND` round of victory | 922 | 5,681 | 12.1 M | no |
   | `KXUFCMOF` method of finish | 504 | 5,548 | 7.7 M | no |
   | `KXUFCROUNDS` ends before round N | 272 | 14,461 | 5.2 M | yes |

   The app prices the smallest. The distance price beats the sim (B.4), and
   P(finish) x the 90 / 70 / 45-point win bonus is the largest single term in a
   DraftKings projection.
2. **A graded DFS record.** The box score to grade UFC lineups is already in
   the feed the app reads (C.9).
3. **The real DraftKings field.** The owner's standings exports, as football's
   (`dk_standings.py`). None has been read for UFC.
4. **Things ESPN already carries and the model does not read**: layoff length
   and short-notice bookings (dates in the event log), weight class and a
   change of class (`type.text`), the opening line and the total-rounds line
   (`odds`: `overUnder`, `open`, `close`), total strikes (`TSL`).
5. **Per-round and positional stats, weigh-in results.** Not in ESPN.

Sources, and what I can say about each today:

| Source | Would give | Status |
|---|---|---|
| Kalshi public API | every series above, hourly candles | Documented and public. Lawful. Mind the 429s. |
| ESPN core API | as in use | Terms not read; robots not served on the API host. The app-wide dependency, not new risk. |
| The Odds API, Sportradar, SportsDataIO | sportsbook MMA lines, official stats | Licensed feeds with a key and a fee. Lawful by contract. |
| The owner's DraftKings exports | the real field | Lawful; never committed (they name entrants). |
| ufcstats.com, bestfightodds.com, sherdog.com | per-round stats, historical multi-book odds, records | robots.txt allows or redirects; **terms not read**. Not to be used until someone reads them and they allow it. |
| tapology.com | bookings, records | robots.txt disallows AI agents by name. **Do not use.** |
| draftkings.com rules page | the scoring table | A page the owner reads by hand (C.8.1). |

---

## E. Ranked plan for the next sprint

Correctness first, then measurement, then modelling. "Test" says whether the
item needs a rule written before its numbers.

| # | Item | Expected gain, and how it is measured | Test first? | Cost / risk |
|---|---|---|---|---|
| 1 | **No in-fight price reaches a slip or an edge** (C.1): bout start on the board, started bouts are `live`, recipes freeze at the first bell | The recipe records and the wall become pre-fight records. Measured by a guard (a started bout logs nothing) and by counting ledger slips whose first log time is after the card's start | No (correctness) | Half a day. Touches `ufc_data.card`, `ufc_sim`, `ufc_combo`, `ufc_presets`, the page. Bump the board name |
| 2 | **Recipes wait for a real book** (C.2) | Removes slips like the 33% / 1.13x one. Guard replays the 2026-12-03 book | No | Two hours. Risk: recipes appear later in the week; say so on the card |
| 3 | **Join names per bout, not per surname** (C.3), suffixes stripped | Removes a wrong-ticker log and a wrong price; fixes the DFS fallback. Guard: the two-Santos card | No | Half a day, three call sites |
| 4 | **Failures are loud and short-lived** (C.5 ledger, C.7) | Defaulted fighters stop appearing silently. Measured in the error ledger | No | Two hours |
| 5 | **The headline is Kalshi's price; the model sits beside it** -- weight 0 until earned, `model_trust` allowed to say 0, an unpriced bout labelled | The blend at 0.10 is +0.0030 (SE 0.0011) worse than the book on 1,107 bouts; the sides the model rates 20+ points above the book have won 22.6% where the book said 26.3%. Measured on the live record: bucket `ufc` should equal Kalshi's log loss | **The owner's call**, then a registered way back: `ufc_model` shadow must beat Kalshi's mid by 2 SE clustered by card, read once at 300 graded fights | Small. Risk: the Fights card shows no edges, which is the honest state |
| 6 | **Repair the instrument** (C.4): point-in-time career, bio, no live provider, rolling window, held-out weight | Nothing moves on the board; the number that sets the weight becomes true. Check: reproduces this report's `p_live` rows | No | Half a day; `research/ufc_dd_backtest.py` is the reference |
| 7 | **The record's plumbing** (C.6): closing snapshots for UFC, grade the night of the card, log the mid, a record card on the UFC page | Beat-the-close and a timely record for the first time. Measured: `close.n` > 0 after one card | No | Half a day in `predlog.py`; shared code, so its guards matter |
| 8 | **Grade UFC DFS from ESPN's box** (C.9) and settle DraftKings' table (C.8.1) | Every logged UFC lineup gets a real score; the lookback fit can start. If the table is wrong, +12 points a fighter | No for grading. The table is a fact to read | One day for the grader. The owner reads one page |
| 9 | **Market-first DFS projection**: points = f(book P(win), Kalshi P(distance), scheduled rounds) with the fighter's rates as a small correction; losers on their own rates; no phantom reversals; real knockdown and control levels | Correlation with the real score 0.253 today; the book's win probability alone reaches 0.449. Also floor coverage (19.9% under a 10% floor). Measured on `bouts.json` | **Yes.** Rule first: fit on 2024-2025, test once on 2026 (968 fighter-rows): correlation, MAE, and 10 / 80 / 10 coverage against today's projection and against the book-alone baseline | Three to four days. The biggest modelling gain on offer. Risk: Kalshi's distance history is only 126 bouts, so that term's weight is fitted on little |
| 10 | **Log Kalshi's distance and method prices beside the sim** (shadow buckets `ufc_dist`, `ufc_mov`), then anchor the method / round model to them | Kalshi's distance price is 0.085 nats (SE 0.058) better than the sim on 85 fights. A registered read at 250 fights decides how far to anchor | **Yes** for the anchor; logging needs none | One day to log (two more Kalshi list reads a pass -- budget them). Anchor later |
| 11 | **Offer `KXUFCMOV` and `KXUFCDISTANCE` legs** in the combo maker, drop or demote the thin round ladder | Legs on books 4-18x deeper than the rungs. Only after 10 says how the sim's method figures compare | After 10 | Two days |
| 12 | **The page** (C.9): Mountain dates and start times, the real weight, a stamp, labels on the method bar and the unblended DK figure, escaped names, periodic refresh | Readability and honesty; the UI guard file | No | Half a day |
| 13 | **The real field** (the UFC S7): the owner exports standings for the next three cards; reconcile ownership, same-fight pairs, duplicates; then test the no-same-bout rule | Decides the one house rule UFC has. The receipt's "Van + Pantoja" result rested on loser projections 11 points high, so re-run it after 9 | **Yes** for the rule; needs the owner's exports | Open-ended; starts with one export |
| 14 | **A new winner model** (ratings from the result graph plus age, layoff, weight-class moves, short notice) | Expect little: the docstring's Elo already lost (0.665 vs 0.587 on 385 bouts), and Kalshi equals the closing book. Worth doing only as the registered challenger for item 5's way back | **Yes**: train to 2024, choose on 2025, test once on 2026 and on live shadow | A week. Lowest expected value on this list |

Items 1-4 are one commit's worth of correctness and should ship together
with their guards. Item 5 is a decision, not a build. Items 9 and 10 are where
accuracy can actually move.

---

## F. What I could not measure, and why

- **The live record's standard error.** `errors/sharp-latest.json` carries
  sums. B.2 is a rebuild on Kalshi's settled list, not the server's rows; a
  paired pull for UFC (as `/api/predlog/paired` does for the NFL) would close
  this.
- **How many logged slips are in-fight or empty-book slips.** The slip ledger
  is not on the data branch. C.1 and C.2 are proven from the code and one live
  book, not counted in the ledger.
- **The closing-snapshot starvation directly.** Inferred from the sort and the
  two counts (C.6).
- **DraftKings' scoring table and anything about the real field.** DraftKings
  was not fetched; no UFC standings export exists; the 331 capture's CSV has
  an empty `AvgPointsPerGame` column, so even an indirect check was not
  possible.
- **The model against Kalshi before 2026-09-26.** Kalshi's public list keeps
  about ten weeks of settled markets. Older prices need its historical
  endpoints or the server's own predlog.
- **Kalshi's method (`KXUFCMOV`) and round-of-victory prices against the
  sim.** Only the distance series was read with candles (one market a bout).
  Method needs 882 candle reads and a per-fighter join; left for item 10.
- **Strength of schedule point-in-time.** Opponents' career records are
  today's in every figure here, `p_pit` included. Non-UFC bouts after a date
  are not rolled back either (not in the table).
- **The 2024 vs 2025 gap in the model's own skill** (slope 0.41 vs 0.83). Not
  explained; within noise on the log loss (0.691 vs 0.668, SE about 0.017
  each).
- **What ESPN returns for `events?limit=3` between cards.** The board's
  behaviour on the Sunday after a card was not observed.
- **The full guard suite** was not run (by instruction); only pyflakes on the
  new research files.

---

## H. After an outside review of 98d5501 (2026-12-03)

The owner sent the branch to an outside reviewer before it went live. Every finding was checked against the code
and the committed data, then fixed and guarded (`tests/guards_auto_ufc_fixes.py`, UF6a-UF6o). Each fix was
mutation-checked: its guard fails with that one fix removed.

| Finding | Verified | Fix |
|---|---|---|
| "Winners 65%+" and "Early finish 60%+" built legs with no start, so the unknown-start gate (0a52729) refused every slip they built | yes: `_build_all` wrote no `start_ts` | the legs carry the bout's start and the book's verdict (UF6a, control UF6b) |
| A slip of later bouts could be filed after the card's first bell: `tick` checked the card before building, and the filing checked only the slip's own bouts | yes | `ensure_logged` refuses everything from `first_start`; `tick` and `pc_build` check the card again after the build, and neither publish nor file one that straddled the bell (UF6c, UF6d) |
| A board with no start time priced the bout: `started` was False, so a 64c ask, a ticket and an edge were shown | yes | `ufc_sim.pre_fight` (start known AND ahead) gates pricing, legs, best bets, the cross-sport maker and the record; the page says "start time unknown" (UF6e, UF6f) |
| "Recovers in a minute" was wrong: the rating is retried after 60 s, but the finished board kept the degraded fighter for 6 h | yes | a board holding a degraded fighter lives 600 s (`DEGRADED_TTL_S`; 30 min while the PC's copy is in grace), checked through `/api/ufc` itself (UF6g) |

**The headline (the owner's call).** `ufc_prices.MODEL_WEIGHT` = 0.
- The big number is Kalshi's de-vigged MID when both fighters' books are usable (`ufc_combo.believable`).
- On a wide book it is the de-vigged asks, labelled, with no edge.
- Where Kalshi has no pre-fight price it is the model, labelled "model only".
- No calibration is applied over it (UF6h, UF6i).
- The edge is mid minus ask, so it is never positive: the page no longer prints the model's disagreements as edges.
- The record's `ufc` bucket logs the model's own figure from now on (UF6j).
- The way back is registered (`research/data/ufc_headline/prereg.json`, read script pinned by sha256):
  - Shadow bucket `ufc_reg` holds one row per fight, the model and Kalshi's mid frozen at the same moment.
  - It is read once, at 300 distinct graded fights.
  - The model must be better by 2 SE, clustered by card.
  - The record page shows the bucket's counts only (UF6k, UF6l).

**DraftKings' strike scoring.** DraftKings pays 0.2 for every strike landed and 0.2 more for a significant one;
the repo paid only for significant strikes. The fix is in `dk_scoring.UFC`, the simulator, the page's scoring card and
the historical grader (UF6m).

The simulator now draws each fighter's non-significant strikes:
- The rate is the fighter's own TSL - SSL a minute over his last 8 bouts, shrunk by `_K` toward the league 1.59 measured on 2024.
- On 2025-26 held out that rate beat the league constant: MAE 13.52 strikes vs 14.38.
- The draws come from their own random stream, so every other draw is unchanged (UF6n).

The reviewer's arithmetic reproduces exactly: +12.20 points a fighter-bout on the 2,980 graded, and the losers'
real mean rises from 13.97 to 23.51. Their inference does not. It set the corrected real figure against the
UNCORRECTED simulator (25.14). With both sides scored the same way (`ufc_dd_simcheck.py` rerun,
`research/data/ufc_dd/simcheck.json`; the method, round and minutes sections are byte-identical):

| All 2,980 fighter-bouts | before (0.2 sig only) | after (DK's table) |
|---|---|---|
| Projection mean / real mean | 53.27 / 47.48 | 67.82 / 59.68 |
| Winners: sim / real | 81.43 / 81.00 | 96.23 / 95.85 |
| Losers: sim / real | 25.14 / 13.97 | 39.45 / 23.51 |
| Non-significant strikes: sim / real | (not simulated) | 18.46 / 17.84 |
| Correlation projection vs real | 0.260 | 0.277 |
| Correlation book P(win) alone vs real (priced) | 0.449 | 0.450 |
| Real under the 10th pct / over the 90th | 19.9% / 11.0% | 20.1% / 11.7% |

So the losers are still projected about 16 points high. The excess comes from:
- significant strikes (54.3 simulated vs 43.2 real for every fighter, now worth 0.4 each);
- reversals (0.73 vs 0.13);
- knockdowns (0.45 vs 0.23).

Control time runs the other way (85 s vs 124 s). Section C.8 stands, and every change it lists is still a model
change for a registered test (plan item 9).

---

## I. The same reviewer on UFC DFS (2026-12-03)

Each claim was verified in the code before anything changed (guards `tests/guards_auto_ufc_dfs.py`, UD1-UD6,
each mutation-checked).

| Claim | Verified | What changed |
|---|---|---|
| The builder never puts both fighters of one bout in a lineup; DraftKings has no such rule | yes: `dfs_build` passes `exclusive = game` for UFC, a house rule | nothing in the builder. It is a rule to TEST, so every card from now on freezes both versions (below) |
| "Max ceiling" adds each fighter's own 90th percentile, picks the six, then simulates them | yes: `_set_values(..., "ceiling")` then the knapsack | a whole-lineup chooser exists as a test (below), not as the default |
| The field is floored at 84% of OUR best lineup, so a different lineup meets different opponents | yes | the floor reads the slate's projection optimum under DraftKings' rules, so one field per contest. The field is also drawn under DraftKings' rules: our house rule binds our entries, never the public's. UD3 |
| The simulator invents reversals from takedowns | yes: 0.6 "advances" a takedown, paid as reversals (5) | reversals at the measured 0.0117 a fighter-minute (2024; ESPN's RV), their own random stream; the old draw is taken and discarded, so every other draw is unchanged. ESPN's advances column reads 0 on all 3,372 fighter-bouts. UD2 |
| Grade every recommended lineup | UFC was not graded | `dfslog.actuals_ufc`: ESPN's box scored by `dk_scoring.ufc_points` (the research grader's table), never a card still in progress. UD5 |

**The review's UFC 331 figures reproduce to the cent** (UD1). Off ESPN's box at DraftKings' table:
- Van 136.99 and Pantoja 102.73.
- The house-rule max-projection lineup scored 262.97; the DraftKings-legal one 467.07.

`research/ufc_dfs_cmp_331.py` replays that card through the current simulator: the capture's own ratings, the corrected
scoring, the four builders on one set of inputs, each version scored on the box
(`research/data/ufc_dd/dfs_cmp_331.json`).

| Version | Projected | Real | Same-bout pairs | Fresh-half cash / top 1% |
|---|---|---|---|---|
| dk_proj | 555.9 | 485.96 | 1 | 85.6% / 10.0% |
| house_proj | 535.5 | 365.56 | 0 | 77.6% / 4.6% |
| joint_cash | 555.9 | 485.96 | 1 | 85.6% / 10.0% |
| joint_top1 | 552.0 | 467.07 | 1 | 82.2% / 10.8% |

This is one card. With the halves made disjoint (section J), the cash pick is the DraftKings-rules max-projection lineup, and the top-1% pick swaps O'Neill for Shahbazyan: exactly the DraftKings-legal lineup the review scored. It is a hypothesis,
not a verdict: the capture's ownership-led lineup did better WITH the rule.

**Before every card's lock** (`ufc_dfs_cmp.py`, the recorder's ten-minute pass, 45 to 10 minutes before the first
bell), the four versions are frozen ONCE (UD6), all on:
- the same DraftKings salaries;
- the same projections (the builder's own, with its look-back correction);
- the same simulated fights;
- the same field (`simulate.ufc_compare`).

The joint picks are chosen on half the simulated fights, and every version is read on the other half. Each version
goes into the look-back as `cmp:<version>`, where ESPN's box grades it. The capture is kept as
`ufc_dfs_cmp_<draft group>` for the standings export (`/api/ufc/dfs/compare` reads it). A version's contest finish
needs the owner's DraftKings export for the card; no UFC standings summarizer exists yet, so the first one will be
read by hand.

The simulator check after the reversal fix (`research/data/ufc_dd/simcheck.json`, all 2,980 fighter-bouts):

| | Figure |
|---|---|
| Projection mean vs real | 64.83 vs 59.68 (bias -5.14) |
| Winners vs losers, simulated vs real | 92.97 vs 95.85; 36.72 vs 23.51 |
| Reversals per fighter-bout | 0.14 vs 0.13 (was 0.73) |
| Correlation, projection vs real | 0.272 (book's P(win) alone 0.45) |
| Real under the 10th / over the 90th pct | 19.7% / 15.1% |

The loser excess that remains is significant strikes (54.3 vs 43.2) and knockdowns (0.45 vs 0.23). Both are model
changes for plan item 9's registered test.

**Not built here: fight duration beside win probability** (the review's item 4). Kalshi's goes-the-distance price
already beat the sim on 85 fights (B.4). A DraftKings projection built on it needs that price frozen before each
fight, which nothing records yet (plan item 10), and then a test written before its numbers.

---

## J. Fable's review and the reviewer's third pass (2026-12-03)

**Fable blocked the push on one finding, confirmed.** Making UFC a graded sport would have graded every UFC lineup
already logged on the server at DraftKings' full table, against projections made without the strike term.

The look-back's correction would then have fitted actual/projected of about 1.1-1.15 and scaled Saturday's
projections up, including the frozen comparison. Each row now carries the scoring its projections were made under
(`dfslog.SCORING`, column `scoring`; UFC 2), and the fit reads only the current one. Old rows are graded and shown,
never fitted.

The rest of Fable's findings, all fixed (guards UD6c/d, UD7):
- A UFC card is ONE event for that count (`ufc:dg:<draft group>`; the key carried the build day, so one card built
  on five days counted five).
- A card is matched on its Eastern date, so a Sunday build never grades against last night's card.
- A card not yet over is re-read once per ten minutes, not once per ungraded lineup.
- A bout ESPN never closes is treated as called off two days on.
- A board that stays degraded backs off: 10, 20, 40 ... minutes.
- The capture re-logs from its stored payload, so a failed write cannot strand the four versions.
- The capture refuses a DraftKings slate that has already started (`UFCCMP-locked`).
- The record page shows the sealed bucket as sealed, and notes that `ufc` changed meaning on 2026-12-03.

**The resampling check (the reviewer's third pass) was right.**
- The board's `blend_arr` resamples each bout's fights WITH replacement to the market's win chance.
- Splitting it afterwards into choosing and scoring halves reused fights across the halves: the reviewer counted 215
  of 500 on Van-Pantoja, and UD4d's control finds hundreds on synthetic bouts.

`simulate._cmp_worlds` now splits each bout's ORIGINAL fights first. Each half is resampled to the market from its
own fights only, and the four versions are scored on the same evaluation half. The two halves share no fight (UD4d).

**The losing fighter by how the fight ended**, real against the simulator (the reviewer's three rows plus later
finishes), on the 1,490 graded bouts of 2024-26. Share of eligible bouts: decisions are counted over bouts of that
length, finishes over all.

| How it ended | Real fights | Real share | Sim share | Loser real | Loser sim |
|---|---|---|---|---|---|
| First-round finish (KO/TKO or submission) | 388 | 26.0% | 22.5% | 5.33 | 8.72 |
| Later finish (rounds 2-5) | 366 | 24.6% | 21.2% | 22.07 | 29.27 |
| Three-round decision | 668 | 50.0% | 56.5% | 32.26 | 47.02 |
| Five-round decision | 68 | 44.4% | 54.9% | 49.14 | 82.63 |

The losing fighter's line inside each ending, real / simulated:

| How it ended | Sig. strikes | Other strikes | Takedowns | Control s | Knockdowns |
|---|---|---|---|---|---|
| First-round finish (KO/TKO or submission) | 8.7 / 12.6 | 2.1 / 4.3 | 0.14 / 0.27 | 14.3 / 17.1 | 0.01 / 0.08 |
| Three-round decision | 47.5 / 67.4 | 18.5 / 24.0 | 0.96 / 1.54 | 110.6 / 107.4 | 0.06 / 0.35 |
| Five-round decision | 79.9 / 119.1 | 26.5 / 41.0 | 1.21 / 2.64 | 146.1 / 184.1 | 0.07 / 0.66 |

Both mechanisms are at work, and the stat line is most of it. The simulator's loser mean is 36.62 against a real
23.51, a 13.11-point gap that splits exactly into two parts:
- **Duration, 2.31 points.** The simulator plays too many decisions and too few finishes: 50.6% three-round
  decisions against 44.8%, and 22.5% first-round finishes against 26.0%.
- **The stat line inside each ending, 10.80 points.** A losing fighter lands strikes, takedowns and knockdowns at his
  FULL rate whoever is winning. In a five-round decision he lands 119 significant strikes against a real 80, and
  takes 0.66 knockdowns against 0.07.

A flat deduction would wrongly cut the five-round underdog who really does score. The fix is outputs conditioned on
who is winning, and a finish rate that matches the record. Both are model changes for plan item 9's registered test.

**Goes the distance, kept from now on** (`ufc_distance_log.py`, UD8). Every recorder pass stores, for each bout still
provably ahead:
- Kalshi's KXUFCDISTANCE bid, ask, mid and depth, timestamped beside the simulator's P(decision).
- The first sighting also enters the record as bucket `ufc_dist`.

This is the evidence a duration model needs, and nothing reads it to move a number.

---

## G. Reproducing this

```
# 1. network once (about 25 minutes cold; the cache lives outside the repo)
python3 research/ufc_dd_fetch.py 2024 2025 2026     # -> data/ufc_dd/bouts.json
python3 research/ufc_dd_kalshi.py                    # -> kalshi_settled.json
python3 research/ufc_dd_live_card.py 20261203        # -> live_card_20261203.json
# 2. offline, deterministic (UFC_DD_OFFLINE=1 refuses the network)
python3 research/ufc_dd_backtest.py                  # -> backtest.json      (B.3)
python3 research/ufc_dd_kalshi_eval.py               # -> kalshi_eval.json   (B.2)
python3 research/ufc_dd_simcheck.py                  # -> simcheck.json      (B.4, B.5; about 6 minutes)
python3 research/ufc_dd_kalshi_props.py              # -> kalshi_props.json  (B.4, D; reads Kalshi candles once)
```

`ufc_dd_simcheck.components` is a line-for-line copy of `simulate_bout`'s loop
that also returns event means; `check_copy` asserts it reproduces production's
DraftKings samples draw for draw on one seed before any figure is read. Run
from `research/` (the scripts import each other by bare name). A Kalshi
re-read after 2026-12-03 returns a different settled list; pass a new stamp.
