# NBA research, December 2026: data, market structure, methods, and where the record points

Written 2026-12-02 (container clock 12:40-13:30 UTC). Scope: the NBA game board (`basket.py`,
`model_trust.py`), the Matchups prop engine (`nba_matchup*.py`, `mx_record.py`), the Pick 6 figure
(`pick6_nba.py`) and the records on the data-only branch at 84249e7 (2026-12-02 12:41 UTC), pinned in
`research/nba_research_2026_12/snapshot/`. Nothing in production was changed and no registered
criterion was read or moved. Every script named here is in `research/nba_research_2026_12/`.

Reading rule for this report: a published effect size is a hypothesis until it survives Vigil's own
held-out games. Where something was not verified, the sentence says so.

## 0. The short version

1. **Against Kalshi's price there is no NBA model edge on the record today**, in games or props, and
   nothing in the literature or in the free data surveyed here is large enough to create one on a tight
   book. The live gaps: game model 0.6477 vs Kalshi 0.5958 log loss (264 games); props 0.5375 vs 0.5266
   at the close (228 games, z 6.8). The engine's +EV picks at the close return -5.1% +/- 1.0%, which is
   what a blind bet costs in fee and half-spread (section 4.3).
2. **Kalshi's prop books already sit on the sportsbook's line.** One cross-section today (6 games):
   Kalshi's believable mids were a mean 1.4c from DraftKings' de-vigged over/under figure (115 rungs),
   1.7% of them more than 5c away, on Kalshi spreads of 1.3c -- with 53% of those rungs never traded.
   The books are quoted, not discovered (section 2.2).
3. **The useful free source found: ESPN's core API carries DraftKings' full NBA player-prop board**
   (over/under pairs AND "N+" milestone ladders, which are Kalshi's own rung shape) on the host the app
   already reads the moneyline book from. 5,721 items for six games (section 2.3). Two hazards found and
   written down: its `lastUpdated` is not wall-clock UTC, and one type id holds two different ladders.
4. **Where the record does NOT show Kalshi ahead** is narrow and unproven: rebounds (and nominally
   assists and PRA) at the FIRST sighting, where only 15% of lines carry a fresh believable Kalshi quote
   at all (section 4.2). That is the place a test is worth its cost.
5. **Three plumbing defects surfaced while reading the records** (section 5). They are not proposals;
   they decide whether registered reads can happen at all: (a) `model_trust.refresh` has recorded no
   NBA/NHL/NFL/MLB weight since 2026-09-14 00:04 UTC, because ESPN now answers 400 to the date-range scoreboard
   call it uses and the failure is swallowed -- verified live; (b) the `nba_deep` shadow bucket has
   180 rows against the parent's 574 and none pending, so the registered 400-game read is starving --
   the likely cause is an unguarded `os.nice` in the child command on the Windows PC (hypothesis, not
   verified on the PC); (c) the NHL carries the same pattern, where it also changes the headline.
6. **Rest and back-to-backs did not survive a held-out check on Vigil's own replay rows** (fit 2024-25,
   scored 2025-26: +0.0025 +/- 0.0027 worse). A plain stretch of the under-confident production figure
   did (-0.0091 +/- 0.0032), but the live calibrator sits on the identity this season (section 3.2).

The ranked proposals are in section 6; the top five are a prop-book shadow beside Kalshi, an
injury-to-price latency recorder, status-weighted teammates-out with production's own figure shadowed,
a second projection source for the prop means, and a frozen stretch shadow for the game model.

## 1. Data that could move a forecast (question 1)

Each row: what it is, when it exists, what the terms say, the published effect, how it would enter.
"Terms" quotes what was read today; it is not legal advice, and the calls marked OWNER are his.

### 1.1 The official injury report

- **What and when.** The league's page (https://www.nba.com/players/injury-report, reached by redirect
  from https://official.nba.com/nba-injury-report; fetched today) states: a status and reason by 5 p.m.
  local time the day before a game, except the second day of a back-to-back, where the report is due by
  1 p.m. local on game day; and a game-day report submitted between 11 a.m. and 1 p.m. local (8-10 a.m.
  for tips at 5 p.m. or earlier). The page lists timestamped reports at 15-minute intervals ("12:00 a.m.
  ET report" through "7:30 a.m. ET report" at the time of the fetch) and says links open as PDF files.
  The 15-minute cadence dates from a league memo of 2025-12-19 reported by ESPN and carried by NBC
  Sports (https://www.nbcsports.com/nba/news/nba-lays-out-injury-reporting-policies-reviewing-other-sports-betting-policies-tanking-rules,
  which says the earlier rule was an update "every hour on game days"). NOT VERIFIED: the PDF host
  (ak-static.cdn.nba.com) answered 502 through this sandbox's proxy, so the file format, the current
  file-name pattern and how far back the archive goes were not checked; `accuracy_gaps.md` B2 says
  "public since 2019-20" and that remains unverified from here.
- **Terms.** https://www.nba.com/termsofuse (fetched today), section 9: NBA Statistics "may not be used
  in connection with any gambling activity ... (including legal gambling activity)", nor in "any fantasy
  game or other commercial product or service"; section 1 allows downloads "only for your personal,
  noncommercial use". Whether a list of who is hurt is "NBA Statistics" is not settled by the text.
  robots.txt on www.nba.com disallows `/api/*` and `/stats/events/` and does not disallow
  `/players/injury-report`. OWNER'S CALL before any automated read; the conservative reading is not to.
- **What the app reads today.** ESPN's injury statuses inside each game summary
  (`nba_matchup.py:741-766`), "Out" only counted as absent. Free, the same unofficial ESPN API status as
  everything else the app reads there (`matchup_data_sources.md`: no official API; Disney's terms bar
  scraping of "Disney Products", ESPN's coverage unverified).
- **Effect.** In Vigil's own research, teammates-out (rung 6) is the largest single prop improvement:
  +0.0020 nats a rung on points (z 10), essentially the whole points gain, with production's figure an
  upper bound because it reads a subset (`nba_matchup.md`, "Rung 6 in production"). For games,
  `nba_deep_validation.md` states the limit itself: "no player, no injury, no rest day, no lineup".
- **Latency vs Kalshi.** Unknown, and it is the question that matters: Kalshi prices absences (the
  record's 0.05-nat game gap is most plausibly exactly that). Practitioner sources claim repricing "in
  seconds" at sportsbooks (https://www.actionnetwork.com/education/how-injuries-affect-betting-lines-a-guide-to-market-movement,
  cited by search summary only; a claim, not a measurement). No study with timestamps was found.
  Proposal P2 measures it on Vigil's own tickers.
- **How it would enter.** Not as a new feed first: (i) log ESPN's status with our own fetch time
  (P2), (ii) weight Questionable/Doubtful by a measured play rate in the existing rung 6 (P3).

### 1.2 Confirmed starting lineups

- **When.** Teams submit starters 30 minutes before the tip (Board of Governors, September 2019, up
  from 10 minutes; https://pr.nba.com/nba-board-of-governors-approves-clarification-of-rule-governing-traveling-violations/
  and https://www.thescore.com/nba/news/1837331, by search summary; whether it has changed since was
  not checked).
- **Terms / source.** The league's lineup page is under the same nba.com terms. RotoWire and similar
  sites' terms were not read. NOT VERIFIED: whether ESPN's game summary carries the `starter` flag
  before the tip; a one-night probe from the PC (poll one summary from T-45 to T) would answer it at
  no cost.
- **Effect.** The engine's stated largest uncertainty is minutes (MAE 4.47 on 2025-26,
  `nba_matchup.md` Limitations) and a bench-to-starter move is the biggest single minutes shock. No
  published effect size was found; practitioner pieces say prop lines move "four or five points in
  minutes" on a role change (Fox Sports, by search summary).
- **Latency.** T-30 is after most pre-game price formation; the Matchups record's "close" window is the
  last 2 h, so only the last quarter of it could use this. Low priority until P2 shows the price lags.

### 1.3 Rest, back-to-backs, travel, altitude

- **Published.** Mixed and mostly not in points. Charest et al., J Clin Sleep Med 2021
  (https://pmc.ncbi.nlm.nih.gov/articles/PMC8636381; 3,005 two-city back-to-backs, 2013-2020): the
  away-then-home team won 54.4%, away-away 39.2%, home-away 36.8% -- which is mostly home court -- and
  about 4% lower win likelihood per extra 500 km for the returning-home case only (P = .038). Stephen,
  Yep and Fain (https://arxiv.org/abs/2112.14649): "the impact of fatigue in the NBA is overstated".
  The league's own note: 117.2 points allowed per 100 possessions on the second night against 114.8
  with a day's rest in 2022-23, and back-to-backs down to 13-15 a team
  (https://www.nba.com/nbabet/trends-on-back-to-back-sets-league-details-for-the-2023-24-season).
  Altitude: Lopez, Matthews and Baumer's estimate of Denver's home edge (about 66-67% against an equal
  team vs a typical 62%) reached only through a university news piece
  (https://red.msudenver.edu/2018/advantage-altitude-exploring-the-largest-home-advantage-in-sports/);
  the paper itself was not read.
- **On Vigil's own rows** (`rest_and_stretch.py`, section 3.2): not confirmed. Do not build it alone.

### 1.4 Referee assignments

- **When.** "Posted at approximately 9:00am ET each game day"
  (https://official.nba.com/referee-assignments/, fetched today; the page showed the crews). Its
  footer: "No portion of NBA.com may be duplicated, redistributed or manipulated in any form."
- **Effect.** No effect size on totals or fouls was found that survives adjustment for the teams on the
  floor. Duma and Benaharon (https://arxiv.org/abs/2605.17845, CC BY 4.0, ESPN summaries 2021-22 to
  2024-25) find most officials "cluster near the mean" on a leverage metric and call their outliers
  "observational screening signals". ESPN's summaries name the crew for played games, so a history
  exists on a host the app already reads; whether the crew is there BEFORE the tip was not checked.
- **Verdict.** Not proposed. Small, unproven, and the only pre-game source is under the nba.com terms.

### 1.5 Minutes projections and a second projection source

- No free, lawful minutes projection was found. Sleeper's API ("free to use for non-commercial
  purposes", `matchup_data_sources.md` 3.10) serves per-game NBA projections (points, rebounds,
  assists, threes; `company` "rotowire"; no minutes key) as a live snapshot with no archive. That is
  the NBA twin of the NFL's registered N1 (a second projection source logged beside the first). P4.

### 1.6 Late scratches

- The contract already takes part of this risk away: a player who never takes the court settles at a
  "fair price" (5.1% of the record's lines, 2,805 of 54,740, were such voids). The risk that remains is
  the teammate's scratch, which is rung 6's leak: about one absence in six is a coach's decision no
  report shows (`nba_matchup.md`). Nothing lawful and free sees those earlier than the box.

## 2. Market structure (question 2)

### 2.1 Does Kalshi lag the sportsbooks? What the record and the literature say

- **Vigil's own moneyline record says no.** The shadow book buckets (DraftKings via ESPN, logged in
  the same pass as Kalshi's de-vigged price; `predlog.book_row`), log loss book minus Kalshi:
  NBA +0.0097 (414 rows, 207 games; the book WORSE), NFL +0.0071 (144), NHL -0.0012 (432), college
  -0.0021 (1,080), soccer +0.0003 (6,843). No league shows the book meaningfully ahead. Caveats: the
  published summary has no paired SE; ESPN's display may lag DraftKings itself; rows are
  first-write-wins, so this is mostly the first sighting, not the close. The registered C1 read (10
  dates and 150 games, book better by more than 2 SE to replace Kalshi as the level) has its sample for
  the NBA; this report does not perform that read, and its point estimate does not favour the book.
- **The NBA board's own disagreements predict nothing about Kalshi's later price**: closing capture
  -0.03c over 436 rows, 49.1% of prices moving toward the model. (NHL: -0.74c, 37.3% toward.)
- **Literature.** Thin, recent, and not NBA-specific. Cotti, "Prediction Markets vs. Sportsbooks: A
  Comparison of NFL Forecast Accuracy" (https://scholarship.claremont.edu/cmc_theses/4214, 2026, 285
  NFL games, abstract only read): Kalshi "slightly more accurate" than DraftKings, marginally
  significant, the gap largely explained by how each quotes. Moshrefi, "Prices, Probabilities, and
  Parlays" (https://arxiv.org/abs/2607.14430, 23 million Kalshi moneyline trades, abstract only read):
  calibration near perfect mid-contract and distorted in the final ten minutes before settlement
  (in-play, not pre-game); cross-game parlays priced above the product of their legs, more with each
  leg. An equity analyst's pricing check (https://www.casino.org/news/kalshi-week-11-nfl-pricing-lags-nba-not-much-better/,
  2025-11-17, 12 NBA games): Kalshi's all-in cost 4.80% against DraftKings' 4.51% -- cost, not
  accuracy. No source measured the speed of Kalshi's reaction to news.
- **Reading.** The Moshrefi parlay result agrees with what `combo_engine.stack_lift` already encodes
  (the maker prices correlation himself). Nothing here supports treating a sportsbook as sharper than
  Kalshi on NBA moneylines.

### 2.2 Where Kalshi's NBA prop book is thin or stale

From the Matchups record (`mx_reliability.py`):

- At the FIRST sighting only 7,694 of 51,935 graded lines (15%) carried a Kalshi figure the record
  would keep (a quote under 600 s old off a believable two-sided book); at the close, 37,870 of 49,172
  (77%). The 15% mixes two things the summary cannot separate -- a thin early book and a stale quote in
  the build -- but either way the early board is mostly unpriced by Kalshi's own book, and a quarter of
  closing lines still are.
- From today's cross-section (`espn_props_probe.py`, `props_dedup.py`; six games, 12:52 UTC, about
  eleven hours before the first tip), on rungs with a believable Kalshi book:

  | DraftKings figure vs Kalshi mid | rungs | mean gap | mean abs | over 5c | Kalshi spread | never traded |
  |---|---|---|---|---|---|---|
  | over/under pair, de-vigged, all five stats | 115 | +0.89c | 1.39c | 1.7% | 1.32c | 53% |
  | milestones "N+", pts/ast/3s/PRA, vig-adjusted | 821 | +1.58c | 2.18c | 5.2% | 2.11c | 56% |
  | of which PRA | 180 | +2.56c | 3.04c | 17.8% | 2.81c | 51% |

  Definitions are in the scripts' docstrings: the pair figure is the two-way multiplicative de-vig of
  two consecutive items (the first is the over in 282 of 289 checks against the player's own
  milestone); the milestone figure is one-sided odds divided by ONE pooled overround (1.07, the median
  of milestone/pair where they coincide), so its +1.6c mean is partly vig this crude adjustment leaves
  in, more of it on combos. Rebounds milestones are excluded: ESPN files a second (first-quarter)
  ladder under the same type id and the offline fix could not remove it from the saved rows.
- **Reading.** One moment on one date. It shows a quoted book tracking the sportsbook to within about
  its own spread, on rungs half of which have never traded: Kalshi's prop makers are pricing off the
  same lines. A stale-quote edge would live in the 2-5% tail, and PRA is where the two differ most --
  also the stat where Vigil's engine trails Kalshi most (0.0178 nats) and where its own reliability is
  weakest (section 4.1). Whether DraftKings or Kalshi is right in that tail needs outcomes (P1).
- **Overnight / news timing.** Not measured: no intraday series was collected, and Kalshi answered
  429 to this session's third pull (three back-to-back runs at 0.12 s a page) and to two retries paced at
  1.5 s a page some minutes later; no further Kalshi request was made. P2 is the measurement.

### 2.3 A source of sportsbook player-prop lines: ESPN's core API (found and probed today)

`https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/<id>/competitions/<id>/odds/100/propBets`
(provider 100 = DraftKings; the `propBets` link sits on the same odds item `team_backtest.odds_for`
already reads). Unauthenticated, 200 items a page.

- **Coverage (six games, 5,721 items).** Over/under pairs for points, rebounds, assists, threes,
  P+R, P+A, R+A, PRA, steals, blocks; "N+" milestone ladders for points (591 items), rebounds (813),
  assists (433), threes (358), PRA (457), P+A, P+R, R+A, steals, blocks, first-quarter points and
  assists; double and triple doubles; first basket. Each item: current and opening odds and target, an
  athlete reference, `lastUpdated`.
- **Hazards, both seen in today's pull.**
  1. `lastUpdated` ran up to 15:45Z in a response fetched at 12:52 UTC. It is not wall-clock UTC
     (zone unverified). Stamp the fetch with our own clock and never read that field as a time -- the
     same lesson as DraftKings' two clocks in `nfl_dfs.iso_ts`.
  2. Type 220 "Rebounds Milestones" holds TWO ladders for one player (Jokic 7+ ... 20+ at -1760 ...
     +1780, then 2+ ... 8+ at -1740 ... +850: a first-quarter ladder with no type of its own). The type
     id cannot separate them; a ladder that restarts at a lower threshold is a second market. The
     probe now drops it on the full item list. Checked offline on the saved DEN @ PHI pages (the
     full-game ladder alone survives, 66 items of that game dropped); no clean LIVE run (Kalshi 429).
  3. The over/under pair is unlabelled. First-is-over held in 282 of 289 checks; an ingest must
     verify per pair against the milestone ladder, not assume.
- **Terms.** The same status as every ESPN read in the app: no official API, Disney's terms bar
  scraping of its products, ESPN's coverage of that clause unverified. DraftKings' odds are its own;
  logging them privately for a comparison is what the moneyline book already does. OWNER'S CALL is the
  same one already made for `nba_book`.
- **A paid alternative, for the record.** The Odds API (https://the-odds-api.com/): free 500 credits a
  month, $30 a month for 20,000; player props for "selected US sports and bookmakers"; historical
  props from May 2023 on paid plans only. Its terms (https://the-odds-api.com/terms-and-conditions.html)
  allow "analytical tools", storing "indefinitely" and derived values, and bar reselling the raw feed.
  Its historical props would let the 2025-26 Kalshi comparison in `nba_matchup.md` be re-run with a
  book beside it without waiting for new games; the credit cost of that was not worked out.

## 3. Methods (question 3)

### 3.1 Prop distributions

- **What the literature offers.** Little that is specific and peer-reviewed. Searches found season-level
  hierarchical models (https://www.degruyterbrill.com/document/doi/10.1515/jqas-2023-0038/html),
  shot-level ones (https://arxiv.org/abs/2405.10453) and a student capstone
  (https://digital.wpi.edu/downloads/s7526g506), none modelling a game's box-score counts through
  minutes. The standard structure -- playing time times a per-minute rate, a count distribution wider
  than Poisson, the combos' dependence carried by shared minutes -- is what the engine already is:
  a negative binomial given minutes with variance phi x mu + kappa x mu^2, mixed over minutes nodes,
  combos on their own fitted dispersion (`nba_matchup.py:50-54`).
- **What the record says about it** (section 4.1): the engine's distributions are calibrated. Binned
  slope 0.998 +/- 0.018 over all stats; no bin of points, rebounds, assists or threes is more than
  1.3 design-adjusted SEs off. The loss to Kalshi is not a shape problem; it is information (means).
  So no distribution work is proposed. One watch item: PRA's binned slope is 0.92 +/- 0.05 and its
  lowest bin hit 25% against a stated 8% (67 lines) -- too narrow in the tails if real, 1.5 SE on the
  slope, so not yet a finding.
- **The compound-variance identity worth keeping in view**: Var(stat) = E[Var(stat | minutes)] +
  Var(E[stat | minutes]). A minutes shock (a scratch, a blowout) moves every stat of a player together,
  so P, R and A are positively dependent through minutes even when their per-minute rates are not --
  which is why PRA needs its own dispersion and why the first place to look, if PRA's slope holds, is
  the spread of the minutes nodes, not kappa.

### 3.2 Recalibrating an under-confident model (the ~1.5x logit finding)

- **Literature.** Ranjan and Gneiting, "Combining probability forecasts", JRSS-B 2010
  (https://econpapers.repec.org/RePEc:bla:jorssb:v:72:y:2010:i:1:p:71-91): any non-trivial linear pool
  of calibrated forecasts is itself uncalibrated and under-confident; their beta-transformed pool
  pushes a pooled probability away from 0.5. Relevant twice: a rating that shrinks hard toward the
  league mean behaves like a pool with a coin, and `model_trust.anchor` is a linear pool. From memory,
  not re-fetched today: Platt scaling (a slope and intercept in logit), temperature scaling (Guo et al.
  2017, arXiv:1706.04599), and Satopaa et al., "Combining multiple probability predictions using a
  simple logit model" (Int. J. Forecasting 2014), which pools in logit space and extremizes.
- **On Vigil's replay rows** (`rest_and_stretch.py`; EXPLORATORY -- both seasons had been read before
  the idea was formed):
  - Slope of the outcome on the production figure's logit: 1.439 +/- 0.117 (2024-25), 1.563 +/- 0.122
    (2025-26), intercepts -0.119 and -0.095 (the home side over-rated by about 3 points of
    probability at an even game, both seasons).
  - The 2024-25 fit applied unchanged to 2025-26: log loss 0.60867 -> 0.59956, -0.0091 +/- 0.0032
    (z -2.85). More than every other candidate in this report, and one line of code.
  - The compression is worst early: slope 1.71 +/- 0.35 and 2.36 +/- 0.40 over each season's first 264
    games, 1.38 and 1.53 after day 60. That is the signature of regressing every club to the league
    mean (K 12), which the registered B1 prior addresses at its source.
  - **The live record does not agree, and that is the open question.** `calibrate` holds the NBA at the
    identity on 528 graded rows (and `accuracy_gaps.md` records a SHRINKING temperature of 1.331 on the
    first 106), while the replays say stretch hard in exactly those weeks. The live model's 0.6477 over
    264 games sits 1.1 and 2.5 SE above the two replays' first-264-game figures (0.633, 0.615; SE
    0.013). Either 2026-27 opened differently or the live figure is not the replayed one. The cheapest
    way to know is a parity check when B1's registered replay runs (on or after 2027-01-02): the
    replay's probability beside the logged one, game by game.
  - **Rest:** with the stretch in, a back-to-back difference term fitted on 2024-25 (-0.40 +/- 0.13 in
    logit) made 2025-26 WORSE (+0.0025 +/- 0.0027); its 2025-26 in-sample value is -0.10 +/- 0.13.
    Pooled -0.25 +/- 0.09, which would move a 60% home side to 54% -- larger than any published
    estimate, and it shrank on contact with the second season exactly as CLAUDE.md warns. Three or more
    days' rest: nothing (-0.02 +/- 0.19 pooled).
- **Where it matters.** The headline is 0.066 model + 0.934 Kalshi, so a better raw figure changes the
  card by hundredths. It matters for the record (the model is graded raw), for any future weight, and
  for the season simulator, which prices every remaining game at the calibrated production figure
  (`pro_season.py`; its level is anchored to Kalshi's win totals, its game-to-game spread is not).

## 4. Vigil's own records: real or noise (question 4)

All from the snapshot; `mx_reliability.py` and `dump.py` reproduce every figure.

### 4.1 The prop engine is calibrated and uninformed relative to the price

| stat | binned slope (+/-) | Kalshi better by, close (SE, z) | Kalshi better by, first (SE, z) |
|---|---|---|---|
| all | 0.998 (0.018) | 0.0110 (0.0016, 6.8) | 0.0108 (0.0026, 4.2) |
| points | 1.014 (0.041) | 0.0156 (0.0025, 6.2) | 0.0190 (0.0039, 4.9) |
| PRA | 0.920 (0.053) | 0.0178 (0.0038, 4.7) | 0.0116 (0.0070, 1.7) |
| assists | 0.994 (0.040) | 0.0107 (0.0028, 3.9) | 0.0086 (0.0047, 1.8) |
| threes | 0.990 (0.041) | 0.0080 (0.0020, 3.9) | 0.0098 (0.0042, 2.3) |
| rebounds | 1.033 (0.038) | 0.0051 (0.0019, 2.7) | 0.0015 (0.0041, 0.4) |

The slope's SE uses the record's own design effect (lines / effective lines, about 3-5), not a
game-clustered SE. The tuning gate agrees: no stat's Platt beat the identity out of sample (gains
-0.0012 to +0.0002). The reported-only blend with Kalshi's mid gains 0.004-0.015 nats over the engine,
which is the market's lead restated; the blend's fitted WEIGHT is computed and discarded
(`mx_record.py`, `_forward(br, 3, base_k=2)` returns it as `_bw`), so the record cannot yet say whether
the engine adds anything beside the price. That number is the direct answer to "is any of it real" and
costs nothing to publish (P6).

### 4.2 The one place the market is not ahead: early rebounds

- Rebounds at the first sighting: Kalshi better by 0.0015 +/- 0.0041 (z 0.4) on 1,566 lines in 187
  games -- a tie. Rebounds are also the only market where style x concession and position allowances
  ship, and the 2025-26 research had the model nominally ahead of the mid on rebounds on all books
  (0.5497 vs 0.5649; within noise there).
- The picks at the first sighting, one contract at the ask, fee in: rebounds +0.7% +/- 3.8% (875),
  assists -0.5% +/- 2.7% (845), PRA -0.4% +/- 4.1% (669), against points -7.3% +/- 2.3% and threes
  -7.2% +/- 3.9%. A blind bet at a 45c ask costs about 5.9% (1.73c fee plus an ASSUMED 1.0c
  half-spread). So three of five stats sit about 5-6 points above blind at the first sighting -- each
  under 2 SE, five stats times two sightings looked at, no correction applied. At the close all five
  are at the blind cost (-3.5% to -6.4%).
- **Reading.** If there is an NBA edge on this record it is here and only here: early, on the thin
  book, in rebounds first. "Break-even before the book fills" is not a profit, and the sample cannot
  tell 0% from -5%. It is a hypothesis with a cheap test (P5), not a finding.

### 4.3 What is noise or selection

- **"High probability" picks say 86% and hit 83%** (close: 85.9 vs 82.9 on 16,713; PRA 79.4 vs 73.5),
  although the same engine is calibrated bin by bin. Not verified which lines carry the label's side;
  if it is the side the labels read (the +EV side), this is selection on disagreement with a better
  forecaster -- the winner's curse the "market better" mute exists for -- and the label should be read
  3 points down while the mute is on.
- **The deep engine "beating the market"** (`nba_deep` +0.0085 on 180 rows): those 90 games are a
  different set from the parent's 264 -- the market's own log loss on them is 0.6867 against 0.5958
  overall -- because the shadow rows stopped (section 5.2). It is a statement about which games were
  logged, not about the engine.
- **The game model**: 0.6477 vs 0.5958, 0.052 nats behind on 264 games. Not noise, and not closable by
  anything in section 1 short of player availability inside the ratings.

## 5. Defects found in passing (they gate registered reads; none was changed)

### 5.1 `model_trust.refresh` has not recorded a team-league weight since 2026-09-14 (verified)

- `sharp-latest.json`: `trust.weights.{nba,nhl,nfl,mlb}.at` = 1789344xxx (2026-09-14 00:01-00:05 UTC); `ufc.at` =
  2026-12-02 05:46 UTC. The jobs snapshot (runs of 2026-11-23 and 11-27) shows `deep:model_trust` finishing without error in 32-34 s.
- Cause, reproduced today: `team_backtest.season_games` asks ESPN's scoreboard for ten-day date ranges
  (`?dates=YYYYMMDD-YYYYMMDD&limit=1000`). ESPN answers **400** to a date range for the NBA, NHL and
  NFL (curl today: range 400, single day 200, month 200) -- the behaviour CLAUDE.md already records
  for `espn_games`. `one()` swallows the exception and returns no games, `run()` returns
  `{"error": "no completed games for nba 2025"}` (reproduced here with `eval_n=12`), and
  `model_trust.refresh` skips a result with no `best_blend_weight`; its own `except Exception:
  continue` (model_trust.py:207-208) would hide a raise as well. The guard against silent `pass` does
  not see either.
- Consequence: the NBA and NHL headlines anchor on a weight measured once, on 2024-25 games, with
  `team_backtest`'s own simplified rating (K 4), against ESPN's closing line rather than Kalshi's
  price. The served 0.066 points the right way on the live record, so no number on the card is wrong
  today; but "the weight is only ever moved by refresh()" currently means it cannot move.

### 5.2 The `nba_deep` shadow bucket is starving (cause is a hypothesis)

- `nba_deep`: logged 180, graded 180, none pending; the parent `nba`: logged 574, 46 pending. No deep
  row exists for any game still ahead. The registered B4 read needs 400 graded shadow games "about the
  turn of the year"; at 90 games and none arriving it will not get there.
- Likely cause: `nba_deep_data.day_figures` runs its child as `"import os; os.nice(10)\n..."`
  (nba_deep_data.py:407). `os.nice` does not exist on Windows; the child exits non-zero, the function
  returns `{}`, and the board is built with no deep figure and no deep rows. Since 2026-10-29 the PC
  builds the boards whenever it is on. `deep_cache.py:143` and `matchups.py:295` guard the same call
  with `except (AttributeError, OSError)`; this one does not. The server's ledger shows no
  `NBADEEP-child` row, as it would not: the failure would be in the PC's own ledger. NOT VERIFIED on
  the PC -- one look at its console or ledger for `NBADEEP-child` settles it.
- The NHL has the identical line (nhl_deep_data.py:391) and `nhl_deep` holds 254 rows against the
  parent's 684. There it is more than a record: `hockey._DEEP_WEIGHT` is 0.5, so a board built without
  the deep figure serves a different headline from one built with it.
- `nba_matchup.py:1355` and `:1408` carry the same unguarded call (`board_isolated`,
  `run_job_isolated`); `matchups.py` uses its own guarded child, so they may be unused on the PC.

### 5.3 Smaller

- The Matchups blend's weight is fitted and thrown away (section 4.1).
- ESPN `propBets`: the two hazards in section 2.3, for whoever ingests it.

## 6. Proposals, ranked

Ranked by expected gain against Kalshi's price, then cost, then terms. Expected gains are stated with
their evidence and are small on purpose: nothing here is expected to beat a tight Kalshi book. Each
test is on 2026-27 games after its rule is committed, one primary criterion, one read date; every
"pass" is more than 2 SE clustered by game unless it says otherwise. All sketches need their rule file
hashed before the first row is scored, as the repo's registrations do.

### P1. A sportsbook prop line beside Kalshi (shadow), and the book's figure where Kalshi has none

- **Data / method.** ESPN core `propBets` (section 2.3) read in the Matchups build's child, once a
  build: the de-vigged over/under figure and the milestone ladder per player and stat, matched to
  `kalshi_nba_props`' players by ESPN athlete id through the rosters it already loads (no per-player
  call). Kept on the index row beside `p_raw` and Kalshi's mid, with our own fetch time; recorded by
  `mx_record` as one more column. Display only until the read.
- **Evidence.** Kalshi's believable mids sit 1.4c from the book's figure (section 2.2), so on a priced
  line the gain is about nil. The gain is on the lines Kalshi does not price: 85% of first sightings
  and 23% of closes carry no fresh believable Kalshi quote, and there the tab leads with an engine
  that is 0.011 nats behind the price wherever a price exists.
- **Expected gain.** On unpriced lines, roughly the engine's deficit to a market (0.008-0.018 nats a
  line), if the book is as good as Kalshi there. Against Kalshi's own price: none expected.
- **Cost.** Small to medium: about 5 calls a game a build (55 a night's pass), a parser with the three
  hazards handled, one column in `mx_lines`. Memory: a parsed game is a few hundred rows.
- **Terms.** ESPN's unofficial API, the status `nba_book` already has. Owner's existing call.
- **Test sketch.** Window: lines first sighted from the commit of the rule through 45 Mountain-time
  dates with at least 150 games. PRIMARY: on lines with NO believable Kalshi book at the close
  sighting, the book's de-vigged figure against the engine's, log loss, clustered by game; pass = the
  book better by more than 2 SE. Then those lines lead with the book's figure (labelled), and the
  "market better" mute extends to them. Reported apart, deciding nothing: book vs Kalshi's mid on the
  priced lines, by stat, and the 5c-gap tail's hit rate. Read date: the first Monday after the 45th
  date, not before 2027-02-01.

### P2. Measure the injury-to-price latency before building anything on injuries

- **Data / method.** A PC lane in the mould of the crypto book recorder (paced, off by default on the
  server): every 5 minutes from 10:00 MT to the last tip, ESPN's injury statuses for the day's games
  with our own fetch time; on each flip of a regular (15+ minutes in his team's last game) to Out or
  back to Available, the Kalshi quotes of that game's moneyline and of his teammates' points rungs at
  the flip and at +5, +15 and +60 minutes. No model.
- **Evidence.** None either way: practitioner claims of "seconds" at sportsbooks, no timestamped study,
  and a quoted Kalshi prop book that tracks the sportsbook line (section 2.2). The record's closing
  capture of zero says the model sees nothing the price lacks; it says nothing about speed.
- **Expected gain.** Most likely nil: the price will have moved before ESPN's feed shows the flip. If
  so the injury question is closed for timing and every later injury proposal is about level only. If
  not, it is the only route in this report to a positive expectation, as a timing edge, not a model.
- **Cost.** Medium: one lane, one small table, about 150 ESPN reads and a few hundred Kalshi reads a
  night from the PC's own address (Kalshi's 429 at this session's pace is the warning).
- **Terms.** ESPN as above; Kalshi's public market data under its developer agreement, as the boards
  already read it. The official 15-minute report would be the better clock; it is under the nba.com
  terms and stays out unless the owner decides otherwise.
- **Test sketch.** Window: flips observed from the lane's first night through 2027-02-28, at least 60
  flips to Out. PRIMARY: the moneyline mid's move from the observation to +60 minutes, signed in the
  direction of the absence, mean over flips clustered by date; pass = more than 1.0c by more than
  2 SE. A fail closes it. Read once, on or after 2027-03-03.

### P3. Teammates-out by status, and production's own figure in shadow

- **Data / method.** Rung 6 counts ESPN "Out" only. Log, per prediction, production's `tm_out` and the
  statuses it ignored; measure each status's play rate from Vigil's own log (status at the last
  pre-game sighting against ESPN's box); a shadow figure weights each doubtful regular's share by
  one minus his status's measured play rate. This is the follow-up `nba_matchup.md` names ("the live
  figure needs production's own tm_out logged beside each prediction and graded") plus B5's open gap.
- **Evidence.** Rung 6 is the engine's largest term (points +0.0020 nats a rung, z 10, an upper bound
  for production), and production feeds it a subset by construction. No published play rates by
  status are quoted here; they would be measured, not assumed.
- **Expected gain.** At most a fraction of rung 6's 0.002 on the affected rows; against Kalshi it
  narrows a 0.011-0.016 deficit, it does not close it.
- **Cost.** Small: two fields logged, one shadow probability through the existing value helpers.
- **Terms.** No new source.
- **Test sketch.** Two stages so the weights are not fitted on the rows they are scored on: play rates
  measured on sightings through 2027-01-15 and written into the rule; scored on 2027-01-16 to
  2027-03-15. PRIMARY: on points rungs of players with at least one teammate regular listed
  Questionable or Doubtful at the close sighting, the shadow figure against the shipped one, log loss
  clustered by game. Read on or after 2027-03-18.

### P4. A second projection source for the prop means (Sleeper's per-game NBA projections)

- **Data / method.** `api.sleeper.com/projections/nba/<season>/<week>` logged beside the engine's
  adjusted mean for the same player-game, frozen before the tip (it is a live snapshot with no
  archive). The candidate is the engine's distribution re-centred on 0.5 engine + 0.5 Sleeper.
- **Evidence.** By analogy only: in the NFL nothing about the matchup beat Sleeper's line out of
  sample, and the engine's weakest input is minutes, which a hand-maintained projection updates on
  news the engine cannot read. No NBA measurement exists; it could as easily add nothing.
- **Expected gain.** Unknown; the plausible range is 0 to about half the deficit to Kalshi.
- **Cost.** Small for the log (one call a build); the candidate is a few lines.
- **Terms.** "Free to use for non-commercial purposes" (Sleeper's docs); the payload's `company` is
  RotoWire, whose own terms were not read. Owner's call, as for the NFL.
- **Test sketch.** Window: player-games logged from the rule's commit through 2027-02-28. PRIMARY: the
  re-centred figure against the engine's on every graded rung of points, rebounds, assists and threes,
  log loss clustered by game. Read on or after 2027-03-03. Reported apart: the mean absolute error of
  each mean alone.

### P5. The early rebounds book, tested as a hypothesis

- **Data / method.** No new data: the Matchups record's first sightings.
- **Evidence.** Section 4.2: a tie with Kalshi at the first sighting on rebounds (z 0.4) and
  break-even picks (+0.7% +/- 3.8%), against a market lead everywhere else.
- **Expected gain.** Probably none; if the tie is real, a few points of ROI on a few hundred small
  early fills a month.
- **Cost.** Nil to log; the read is one query. It needs each line's lead time (first sighting to tip),
  which `mx_lines` holds as two timestamps.
- **Test sketch.** Window: rebounds lines whose first sighting is at least 4 h before the tip and
  carries a fresh believable quote, from the rule's commit through 60 dates. PRIMARY: the +EV picks'
  ROI at the ask, fee in, clustered by game; pass = above 0 by more than 2 SE. Power, stated first: 31
  dates gave an SE of 3.8%, so 60 give about 2.7% and the test passes only on a true ROI near 5.5% or
  more -- a fail is the expected outcome and means "not established". Read not before 2027-02-15.

### P6. Publish what is already computed: the blend's weight on the engine, per stat

- **Method.** Return `_bw` in `blend_report` (and its SE over the forward chain). A weight on the
  engine above zero by 2 SE in any stat is the first evidence the engine carries something the price
  does not; zero everywhere says the engine is a description of the market, as the research concluded.
- **Cost.** One field. No test: it is a report, applied to nothing.

### P7. A frozen stretch of the game model, in shadow

- **Method.** One shadow row a game: sigmoid(-0.119 + 1.439 x logit(raw production)), the 2024-25
  fit, frozen.
- **Evidence.** -0.0091 +/- 0.0032 on 2025-26 out of sample for the coefficients (exploratory in
  design); contradicted so far by the live calibrator's identity (section 3.2).
- **Expected gain.** 0.005-0.01 nats on the raw record if the replays describe this season; nothing
  on the headline at a 0.066 weight.
- **Cost.** A few lines; no new data.
- **Test sketch.** Window: games from the rule's commit through 2027-04-11 (the regular season's end).
  PRIMARY: the frozen stretch against the raw figure on the same tickers, log loss clustered by date.
  Read on or after 2027-04-14. If B1's prior passes first, the comparison is reported on both. It does
  not touch `calibrate`, which keeps its own gate.

### Not proposed

- **Rest, back-to-backs, travel, altitude as game terms**: failed the held-out check here (section
  3.2); published sizes are small and mixed. Revisit only inside an availability-aware model.
- **Referees**: no adjusted effect size; pre-game source under nba.com terms.
- **Starting lineups**: T-30 is late and the lawful pre-tip source is unverified; the one-night ESPN
  probe in 1.2 is free and worth doing before anything else is said.
- **Prop distribution changes**: the engine is calibrated; PRA is a watch item.
- **Any use of stats.nba.com, RotoWire, Basketball-Reference or FotMob-style sources**: terms, as
  `matchup_data_sources.md` already records.
- **Availability inside the game ratings (B2)**: still the only thing large enough to matter for the
  raw game model, still a multi-session build, and at a 0.066 weight it cannot move the headline.
  P2 should run first: if the price moves before the feed does, B2 buys a better record and nothing
  else.

## 7. What was not verified

- The official injury report's PDF host, file format, naming and archive depth (502 from here).
- Whether ESPN's summary shows starters or officials before the tip.
- The zone of ESPN `propBets`' `lastUpdated`; the cause of the 7 of 289 pairs whose first item is not
  the over; the vig on each milestone ladder (one pooled 1.07 was used).
- The probe's second-ladder fix on a live pull (offline on one game only; Kalshi answered 429 twice
  more, after which no further request was made).
- The `os.nice` hypothesis on the PC itself.
- Paired standard errors for every `sharp-latest.json` comparison (the summary carries none); which
  side the "high probability" label is scored on; the play rate of any injury status.
- Papers read by abstract or search summary only are marked so where cited; RotoWire's, DraftKings' and
  Sportradar's own terms were not read.
- Nothing here was run through the guard suite (no production file changed; four cores shared).

## 8. Reproduce

    python3 research/nba_research_2026_12/dump.py                 # the snapshot's NBA figures
    python3 research/nba_research_2026_12/mx_reliability.py       # section 4 -> mx_reliability.json
    nice -n 10 python3 research/nba_research_2026_12/rest_and_stretch.py   # section 3.2 -> rest_and_stretch.json
    nice -n 10 python3 research/nba_research_2026_12/espn_props_probe.py YYYYMMDD 6 out.json   # live, paced
    python3 research/nba_research_2026_12/props_dedup.py research/nba_research_2026_12/props_cross_section_20261202.json

(The per-rung cross-section itself -- 313 KB of DraftKings-derived probabilities beside Kalshi quotes -- is not
committed: this repo is public and the rows are a third party's odds. `espn_props_probe.py` rebuilds it; the
summary above, `props_cross_section_20261202_summary.json`, is what the report quotes.)
    python3 research/nba_research_2026_12/ledger_scan.py LATEST.json JOBS.json   # section 5's ledger and job rows
