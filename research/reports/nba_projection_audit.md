# NBA projection audit: two screens, the injury term, opponent absences, ruled-out players

2026-12-02. The owner's priority 1. Code at this commit; guards `tests/guards_auto_nba_projection.py` (NP1-NP10).
Evidence read: the code paths named below, `research/reports/nba_matchup.md`, the committed fit
(`research/data/nba_matchup/{params,coefs}.json`), the error-ledger snapshots on `sim-history`
(`errors/2026-12-01.json`, `errors/2026-12-02.json`), and ESPN's public NBA scoreboard, schedule and game summaries
(21 paced reads: the Dec 1-2 slates, MIN / POR / UTAH schedules and box scores, the two Dec 1 injury lists).
Nothing about either Dec 1 build was recorded anywhere (boards are overwritten in place; `sim-history` keeps no board),
so the two builds themselves could not be re-read. Section 7 lists what that leaves unverified.

## 0. Answers

1. **Different numbers on Matchups and Injury.** Both screens read the same field from the same function: the
   `adjusted_mean` of the player's points market in his game's published piece of the Matchups NBA board
   (`nba_matchup.board` -> `matchups.publish`). Two different figures are two different **builds** of that board. Rounding
   (one decimal against two) accounts for at most 0.05 of a point. A status change cannot account for it either: one
   moves every teammate by the same ratio (NP4), and the six players moved by unequal ratios inside one team
   (Minnesota 1.03 and 0.90). So the two builds differed in the players' own inputs, meaning the book (box scores) or
   the minutes. Neither screen said which build it showed. That gap was the defect, and it is now fixed: every figure
   names its build (section 1.5).
2. **Minnesota's +3.25.** The seven deltas invert to ONE team multiplier, x1.0371, i.e. usage-minutes out of about
   0.18. That is **consistent with** rung 6 counting a single absence, LaMelo Ball (the only one of the four with a
   recent game, missing two straight). It is not proven: the board's counted list was not published then, and Ball's
   usage share is inferred, not read. Edwards, DiVincenzo and Clark had missed far more than three straight
   games. The term is fitted on, and applied to, absences of three games or fewer: a longer absence is already in the
   teammates' minutes and most of their per-minute rates. This is the design, not a failure to redistribute, and the
   evidence supports the term's size. The screen's defect was listing all four as "Out" beside a boost that only one of
   them produced. It is fixed: counted and not counted are listed separately, each with its reason. No coefficient
   changed.
3. **"No measured effect" for opponent absences** was the wrong wording. The engine has **no opponent-absence term**:
   none was ever built or tested. That is missing implementation, not a mapping failure, not shrinkage and not a
   measured null. The screen now says "not modelled".
4. **Ruled-out players.** By design (and correctly) a player ESPN lists "Out" **when the board is built** has no
   projection. Kalshi settles a player who never enters at the pre-game price, so every figure is conditional on him
   playing. Four gaps could still put an OUT player on screen with a full projection, and all four are fixed:
   - the status was read only at build time and no read time was shown;
   - a game whose injury report failed to load read its players as "active";
   - ESPN words that mean out but are not literally "Out" (a suspension, out for season) read "unknown";
   - the scanner showed no status at all.

   Every NBA screen now flags OUT, DOUBTFUL, QUESTIONABLE, PROBABLE, STATUS UNKNOWN and stale reads, with the source and
   the read time. `nba_availability` is the gate the DFS engine uses: OUT never enters a new lineup, and a questionable
   player enters only when the owner confirms him.
5. **The canonical NBA projection** is the published Matchups board, read through `nba_projection`. Teammates out is
   applied once, inside the engine. A record cannot be adjusted for injuries twice (section 5).

## 1. Two screens, two figures

### 1.1 What each screen computes

| screen | route -> code | reads | figure shown | refresh |
|---|---|---|---|---|
| Matchups, player card | `/api/matchups?game=` -> `matchups.game` | the game's piece | `markets[pts].adjusted_mean`, one decimal (`_mxNum`) | piece fetched when the card opens; the list reloads at most every 15 min |
| Matchups, scanner / Proven | `/api/matchups` -> `matchups.board` | the index | probabilities only, no mean | as above |
| Injury opportunities (quick picker) | `/api/opportunity` -> `opportunity.nba` | every game's piece | `adjusted_mean` as published, two decimals, beside the teammates-out factor's `delta_mean` | **was** cached 15 min per worker keyed on the date alone, and loaded once when the picker mounts |
| Pick 6 leans | `/api/pick6/leans` -> `pick6_nba.leans` | the pieces | `adjusted_mean`, one decimal | 10 min per worker, keyed on the index's publish time |
| Pick 6 quick picker | `pick6_nba.players` / `price` | index / piece | `adjusted_mean` / the rebuilt distribution | per request |
| (no screen) `nba_matchup.dfs_projections` | the engine at call time | its own book and its own status read | DK points | no production caller; guards only |

`adjusted_mean` (`nba_matchup.predict`) is a **mean**, never a median and never a line. It equals the adjusted
per-minute rate x the projected minutes x the mean of the minutes model's twenty nodes:

- **Adjusted rate.** The as-of rate x exp(intercept) x the product of the shipped terms, each exp(coef x value):
  pace and home court; overall defence (`oe_all`, and `def_pts` for points); the defence's recent form; teammates out.
- **Baseline window** (`rate_W`, points). This season, plus 0.2 x last season, plus 4 x a recent average with a 10-game
  half-life, shrunk toward his position's league rate by 120 minutes.
- **Minutes** (`m1`). His own minutes over his last 2 / 6 / 15 games, this and last season's averages, his starts and
  rest. The minutes do **not** react to teammates out: M6, the version that read teammates' missing minutes, failed its
  2025-26 test (-0.00035 +/- 0.00077, `nba_matchup.md`).
- **Conditional on his playing.**

### 1.2 Everything that can make two readings differ (from the code)

1. **Rounding.** One decimal against two: at most 0.05.
2. **Two builds.** The board is rebuilt every 15 minutes (`matchups.TTL`). While the PC is on, the server serves the
   PC's copy for up to 30 minutes plus 12 of slack (`boardshare.pc_grace`). Each build re-reads ESPN's injury reports
   and uses the book its machine holds (`nba_matchup_book_<season>`, replayed by the `nba_matchup` job every 6 h on
   the PC or the server). The index and each game piece are separate files, adopted from the PC one at a time.
   Between builds:
   - a **status change** moves every teammate's per-minute rate by one team multiplier per stat, and moves nobody's
     minutes (NP4: ruling one AAA player out moves every AAA mean by the same factor, and nobody else);
   - a **book change** (new box scores) moves each player's own rate and minutes. In NP4, one more game in the book
     moves teammates by different factors.
3. **Dates.** The quick picker's date is fixed when it mounts. That is ruled out here: Utah and Portland play Dec 1 and
   not Dec 2.
4. **Tuning** (`mx_record.apply_tuning`) changes probabilities, never means, and no NBA stat is tuned.
5. **Code or fit.** No engine file changed between 2026-11-10 and 2026-12-02 except the Pick 6 fields (git log). The fit
   is unchanged since 2026-10-23.

### 1.3 The six players

| player | Matchups | Injury | Injury / Matchups |
|---|---|---|---|
| Deni Avdija (POR) | 24.0 | 21.23 | 0.885 |
| Keyonte George (UTAH) | 23.6 | 22.13 | 0.938 |
| Ayo Dosunmu (MIN) | 19.1 | 19.60 | 1.026 |
| Jaden McDaniels (MIN) | 18.3 | 16.46 | 0.899 |
| Darryn Peterson (UTAH) | 18.1 | 16.19 | 0.894 |
| Ace Bailey (UTAH) | 14.8 | 13.60 | 0.919 |

Rounding allows about +/-0.3% on each ratio. Inside Minnesota the two ratios run in opposite directions; inside Utah
they range from 0.894 to 0.938. A status change gives one ratio per team (NP4), so the two figures came from builds
with **different per-player inputs**.

On a Dec 1 board, the only games of these teams' own that can separate two books are those of Nov 29 (MT):
NO @ POR, PHX @ UTAH and MIN @ SAC. Read off ESPN's box scores:

| player | Nov 29 line | fits "the Injury build held Nov 29, the Matchups build did not"? |
|---|---|---|
| Dosunmu | 34 pts / 38 min | yes |
| McDaniels | 6 pts / 29 min | yes |
| Avdija | 7 pts / 15 min (an early exit: e2 minutes collapse) | yes |
| George | 32 pts / 39 min | **no** |
| Bailey | 18 pts / 34 min (24 min on Nov 27) | **no** |
| Peterson | 19 pts / 33 min | ambiguous |

The reverse ordering fits neither Minnesota player. No single pair of builds reconciles all six from the box scores
alone. Either the six figures were read at more than two moments (the card fetches its piece when opened, and the
injury list was cached separately), or a Utah status change came on top of a book change. Utah had players who were
absent and are now Day-To-Day: Mykhailiuk missed Nov 29 and Dec 1, and Green played 3 minutes.

What is proven: the same function, the same field, two or more builds, differing by more than a status change. What
is not, and cannot be without the builds: which builds they were. It is not assumed to be a bug in the math. The
failure was that no screen named its build.

### 1.4 How a book can lag

The `nba_matchup` job is PC-first: while the PC is on, the server defers it and the PC runs it in its main cycle.
Sunday 11-29 and Monday 11-30 carried NFL tournament builds, so a book can stay a day behind on both machines while the
PC's 5-minute boards pass keeps rebuilding the Matchups board from it. This is a plausible reading, not a verified one:
no snapshot of the books was kept. `projection_meta.data_through` and `data_ts` now show it on every screen.

### 1.5 What changed

- **`nba_matchup.board`** (payload version 2) publishes `projection_meta` on the index and every piece: model, fit id,
  build time (`projection_ts`), the book's `data_through` and save time, each game's injury-report read (`ok`,
  `read_ts`), the full ESPN listing it read, the status rule, the minutes model and that it ignores teammates out, the
  baseline weights, and the validation (each market's shipped rungs and test z, plus Kalshi's tight-book record).
  It also publishes `injury_context` (section 2). `matchups._TOP_KEYS` carries both.
- **Matchups.** The status line names the injury report's read time and any game whose report was not read. Each NBA
  card has a "Projection source" fold: build, data, injury read, minutes, baseline, teammates counted and not counted,
  the opponent's absences (not modelled), validation, and a bold note when the game's piece came from a different
  build than the list.
- **Injury opportunities.** The list is cached on the board's file time, so a rebuilt board is re-read at once and the
  list can no longer trail the Matchups tab by up to 15 minutes. It names its build (built at, games through, injury
  report read), flags each candidate's own status, says when a row's piece is a different build from the list, and
  prints projections to one decimal, as the card does.

## 2. Minnesota: +3.25 over seven teammates for four players out

### 2.1 What the term is

Rung 6 (`team_context`, `tm_out_x`) sums, over the team's **counted** absences, usage x six-game minutes / 48
(`use`). Points get exp(0.2186 x ln(1 + use)) on **every** teammate's per-minute rate. That is one multiplier per
team per stat, a usage pool rather than "who absorbs it". The screen's `delta` is mean x (1 - 1/mult).

A player is **counted** when ESPN lists him "Out" and `Book.rotation` holds him: six-game minutes of 15 or more, and
no more than 3 straight team games missed (the function's docstring says "played in one of the last 3"; the code's
`t.tg - p.last_tg <= 3` keeps a player who missed exactly 3).

### 2.2 Who was counted (measured where measurable; the single absence is an inference)

The inversion proves ONE team multiplier (use about 0.18). That rung 6 counted Ball and only Ball is **consistent
with** it and with the rotation rule applied to the box scores below, not proven: that build did not publish its
counted list (boards now do, `injury_context`), and Ball's usage share is inferred, not read from the book.

- **Inversion of the shown deltas.** Dosunmu +0.70 on 19.60 gives a multiplier of 1.0370; McDaniels +0.59 on 16.46
  gives 1.0372. One multiplier, 1.0371 (+/-0.0003 rounding), so ln(1 + use) = 0.1667 and use = 0.181. The other five
  deltas fit the same multiplier at plausible means (Kuminga 13.7, Shannon 13.1, Hyland 11.7, Gobert 9.2, Lyles 7.0).
  The seven deltas sum to 0.0358 x about 91 points.
- **ESPN box scores** for Minnesota's games, read on Oct 21, Oct 28, Oct 30 and Nov 17 through Dec 1:
  - **Ball** played Nov 17-25 (29-35 min), then missed Nov 27 and 29. Two straight games missed, so the rule counts
    him. 0.181 is a plausible figure for his usage-minutes (for example a usage share of 0.28 at 31 minutes); his
    actual shrunk usage share was not read.
  - **Edwards** played the opener (45 points) and none of the games read from Oct 28 on. ESPN's "Out" listing is dated
    Oct 29: at least 9, most likely 17, straight games missed. Not counted.
  - **DiVincenzo** appears in none of the ten boxes read. Not counted.
  - **Clark** played 3-17 minutes in October and none of Nov 17-29: 7 or more straight, and not a 15-minute regular.
    Not counted.

  Edwards alone would have added about 0.24 to `use`, and all four together about 0.55 (x1.10, roughly +1.9 points to
  Dosunmu).

### 2.3 Why the three long absences were not counted, and whether that is right

- **The fit used this rule.** `research/nba_matchup_fit.py` pass3 builds research's rung 6 with the same
  `team_context` and `Book.rotation`, reading each absence off the box. The coefficient therefore measures absences of
  three games or fewer. Applying it to a long absence would apply it outside the population it was fitted on.
- **The baseline absorbs a long absence**, computed from the model's own weights:
  - **Minutes.** The minutes model is driven by the 2-game average (coefficient 0.837 on it; 6-game -0.386,
    15-game 0.182, this season's average 0.199). Minnesota's last five boxes are the post-absence rotation (Dosunmu
    34-38 min, Kuminga 26-40, McDaniels 29-37).
  - **Per-minute rate.** For a teammate who played all 21 games, the four games he shared with Edwards carry 9.7% of
    the recent average's weight (0.933^17..20 of 11.45) and 19% of this season's sums. With the recent average at 4x
    weight, games with Edwards make up roughly 10% of the points rate, plus last season's 0.2-weighted share if the
    player was on Minnesota then.

  The absence is therefore almost entirely in the minutes and 72-90% in the rates. The residual is **unmeasured**: no
  test has checked residuals by the length of a teammate's absence.
- **The term's size.** On validation it was the largest single gain for points (+0.0014, z 9.9) and assists, and its
  shipped size is what the held-out test chose (`nba_matchup.md`: teammates ruled out add 1-9% to points). Ball alone
  at +3.7% sits inside that range. Because production feeds it ESPN's "Out" listings only, the gain is an upper bound.
  Nothing supports a larger figure. A player's points do not move 1:1 to teammates: his minutes go to replacements and
  the team scores less.

Checking each candidate explanation the owner listed:

| explanation | finding |
|---|---|
| absorbed in baselines | yes, for Edwards, DiVincenzo and Clark |
| shrinkage | no (the term itself is not shrunk; usage and six-game minutes are the shrunk role values) |
| sample size | no |
| minutes adjusted elsewhere | no (minutes move only through his history) |
| double-count avoidance | yes, in effect (the rotation rule) |
| failure to redistribute | no |

The defect was the display. Fixed: the injury list now shows "Out, counted in this boost" and "Not counted", each
not-counted player with his reason ("has missed MIN's last N games: his absence is largely already in his teammates' recent
minutes and per-minute rates", or "listed Doubtful: only 'Out' counts"). The board publishes the same as
`injury_context[team]` = {counted, not_counted, x, mult}. Guards: NP3 (the published context is exactly what was
applied) and NP5. **No coefficient, threshold or rule changed.**

### 2.4 A test that would settle the residual (not run, not registered)

Fit on 2024-25 and test once on 2026-27 games, with a rule written first: a term in log(days or games since a
teammate's absence began) x his usage-minutes, over absences longer than 3 games. It is kept only if it beats the
shipped model on held-out ladder log loss by 2 SE clustered by game. This is new research, and the owner's call.

## 3. Opponent absences: "no measured effect"

- **Missing implementation**, never built or tested. `nba_matchup.features` has no opponent-absence feature, and
  `RUNGS` 1-6 hold none. Research builds `team_context` for both sides but feeds a player only his own side
  (`c = ctx[side]` in pass3; M6's minutes row too). The opponent's profile is the club's season concessions (shrunk),
  which take in a long absence over time, as a teammate's baseline does. A fresh absence moves nothing.
- **Not a mapping failure.** The opponent's out list comes from the same game piece with the same club codes (NP5
  checks the row). **Not shrinkage. Not a measured null.**
- The wording is now "not modelled", with the reason. On the Matchups card the opponent's listed absences appear under
  "not modelled". A term would be new research, tested on 2026-27 games.

## 4. Ruled-out players on the Matchups screen

### 4.1 By design

Kalshi's NBA props are conditional on the player entering: a player who never plays is settled at the pre-game fair
price (`mx_record` grades those settlements as voids), and DraftKings Pick6 voids him. So the engine's figure is
P(stat >= k | he plays). `nba_matchup.board` gives a player ESPN lists "Out" **at build time** no markets at all.

### 4.2 How an OUT player could still show a full projection

| gap | effect | fix | guard |
|---|---|---|---|
| ESPN's report was read only when the board was built; the board is served 15 min (TTL), longer under the PC's grace; no read time anywhere | a player ruled out after the build showed his projection with nothing saying when the status was read | every status carries `read_ts`; every screen flags a read over 60 min old as stale; the status line names the read | NP7, NP10 |
| a game whose report failed to load: its unlisted players read "active (not listed)" whenever another game's report had answered | its OUT players were priced as active and missing from teammates' rung 6 | a per-game read ledger (`fetch_statuses_read`); a game not read leaves its players "unknown", flagged | NP2 |
| ESPN words that mean out but are not literally "Out" (suspension, out for season, an INJURY_STATUS_OUT type) | read "unknown": priced as playing, never counted for teammates | `status_level`: all of them are out | NP1 |
| the scanner, Proven and the injury list showed no status | doubtful and questionable players read as normal projections | status chips on the Matchups scanner, Proven rows and card (OUT shows "No projection"); the injury list; the leans; the Pick 6 quote's text | NP9, NP10 |

**Which gap occurred on Dec 1 is not verifiable.** The server ledger holds no `NBAM-injuries` in its 7 days to
2026-12-02 12:41 UTC, but most boards are PC builds, and the PC's ledger stays on the PC.

### 4.3 Historical snapshots

Nothing rewrites a published board, a predlog row or a Matchups record row. Flags are computed when a screen reads a
status, so a past board shows the status it was built with, and a board built before this change shows its
version-1 statuses without levels. `nba_availability.level_of` reads those as out / questionable / active / unknown,
never guessing doubtful or probable.

### 4.4 The gate for new lineups (`nba_availability`)

| level | decision | when it may enter a new lineup |
|---|---|---|
| out (Out, suspended) | **blocked** | never, no override |
| doubtful | confirm | only when the owner confirms the player by id |
| questionable (incl. Day-To-Day, game-time decision) | confirm | only when the owner confirms the player by id |
| unknown (report not read, or a word the board does not know) | confirm | only when the owner confirms the player by id |
| probable | ok, flagged | yes |
| active (not listed on a report that was read) | ok | yes |
| any "ok" level read more than an hour ago | confirm | only if confirmed, unless the caller accepts stale reads for the whole pool (`accept_stale=True`, a deliberate choice: the real fix is a fresh board) |
| any "ok" level with NO read time (a version-1 board, statuses handed in) | confirm | the same: its age is unknown, so it is treated as possibly stale (review F2) |

OUT wins when either the record's `level` or its `value` says out (review F2: a record whose two fields disagree is
never let through on the milder one). `filter_pool` splits a pool and `check_lineup` raises `LineupBlocked` naming each
player. Lineups already entered are
history and are never re-checked. The stale limit equals `nba_matchup.STATUS_STALE_S` (guarded). Guard: NP7.

## 5. The canonical NBA projection (the contract for the NBA DFS engine)

**One computation.** `nba_matchup.predict`, with teammates out applied **once**, inside it, from `team_context`.

**One snapshot.** The published Matchups NBA board (`matchups.produce` -> `nba_matchup.board`), which names its build
(`projection_meta`) and its teammates-out assumption (`injury_context`).

**One reader.** `nba_projection`:

- `load(date)`: a record per board player (ruled-out players included, with `projection: None`).
- `for_pool(date, pool, engine_fill=True)`: a DraftKings pool, in order.
  - A player on the board gets the board's record.
  - A player under the board's 18-minute floor is projected by the engine with **the board's own status read and
    games**, so rung 6 reads the same absences. His record says so, names its book, and sets
    `meta.snapshot_matches_board`.
  - Two board players sharing a match key are ambiguous and match nobody.
  - PC or a child process only: it loads the book.

**The record (`CONTRACT = "nba-proj-1"`):**

- **Identity:** `player_id`, `name`, `team`, `opp`, `game_id`, `pos`, `start_ts`.
- **`status`:** the board's record, untouched. **`availability`:** the flag. **`gate`:** the new-lineup rule.
- **`projection`:**
  - `minutes` {projected, model, nodes, reacts_to_teammates_out};
  - `stats.{pts, reb, ast, fg3m}` {mean, baseline_mean, dist, adjustments {intercept, pace_home, defense,
    teammates_out}}, whose product x the as-of rate is the adjusted rate (NP6);
  - the combos {mean, baseline_mean};
  - `dk_fp` {mean, sd, p};
  - conditional on playing.
- **`injury`:** {applied: True, by: "nba_matchup rung 6 (teammates out)", counted, not_counted, mult}.
- **`meta`:** {contract, model, payload_version, fit_id, projection_ts, data_through, data_ts, status_read_ts,
  board_age_s, validation, source}.

**Double-count protection.** Every canonical record has `injury.applied = True`. A consumer with its own absence model
must start from `without_teammates_out(record)`, which divides rung 6 back out **exactly**, from each mean AND from
the distribution's adjusted rate (`dist.rate_adj`, marked `teammates_out_removed`). NP6 checks both against the board
built with nobody out, to rounding. The first version divided the means only, so a consumer simulating from `dist`
and then claiming its own adjustment would have counted twice (review F1). A multiplier the copy cannot read drops
`dist` from it. It then stamps its own adjustment with `claim_injury(record, by)`. `claim_injury` raises
`InjuryAppliedTwice` on a record already adjusted. dk_fp is not separable (its bonuses are not linear in the rates) and
is dropped from the unadjusted copy.

**Tuned stats on Pick 6 (review F3).** `mx_record.apply_tuning` writes a tuned stat's figure into each rung's `p` and
keeps the engine's in `p_raw`. `pick6_nba` used to check its rebuild against `p`, so the first tuned NBA stat would
have refused every quote and lean for it (no NBA stat is tuned today). It now checks against the engine's figure
(`p_raw` when present), then applies the stat's adopted tuning exactly as the tab does (round(sigmoid(a + b logit p), 4)
on every rung), verified against the tab's own tuned rungs. The choice was to apply the tuning, not to label the
figure raw, so that the Pick 6 figure is the tab's figure on the same line. The quote says it is tuned, with the
engine's raw figure beside it. A tuned market whose tuning is not on the board is refused with that reason (NP11).

**For `nba_dfs_proj.py`** (built by another worker; not read here):

- consume `nba_projection.for_pool`;
- apply `nba_availability.filter_pool` / `check_lineup` before any new lineup;
- never multiply a canonical figure for injuries;
- treat `meta.snapshot_matches_board == False` as a stale snapshot.

`nba_matchup.dfs_projections` is **not** canonical: it runs on its own clock with its own status read. Its only callers
are the guards and `for_pool`, which hands it the board's statuses.

**Parity (NP8).** For a player on the board, the board's dk_fp mean equals `dfs_projections` given the board's status
read and book, to rounding: one snapshot, one figure.

## 6. Guards (`tests/guards_auto_nba_projection.py`)

NP1 status words. NP2 a report not read means unknown. NP3 the published context is what was applied. NP4 status vs
book signatures. NP5 every screen reads one figure and names its build. NP6 the canonical record, exact removal, no
double application (with the review's F1: the distribution too). NP7 the lineup gate (with F2: no read time, and a
level / value disagreement). NP8 `for_pool` and parity. NP9 the Pick 6 quote's status. NP10 the screens. NP11 a tuned
stat on Pick 6 (F3). NP12 an NFL Doubtful flags DOUBTFUL, its `value` and pricing unchanged (F4: the NFL board keeps
"questionable" as the value of a Doubtful tag and now adds `level` and Sleeper's raw tag).

Each would have failed on the code before its commit:

| guard | what the old code did |
|---|---|
| NP1 | "Suspension" read unknown |
| NP2 | the failed game read active |
| NP3 / NP5 / NP6 / NP8 | no `injury_context` / `projection_meta` / `nba_projection` |
| NP6's dist check | `rate_adj` kept rung 6 |
| NP7's additions | no read time passed as ok, and the level won over `value` "out" |
| NP9 | "no distribution" |
| NP10 | no chips |
| NP11 | a tuned stat refused |
| NP12 | the chip read QUESTIONABLE |

The existing files touched still pass: `guards_nba_matchup`, `guards_matchups`, `guards_auto_opportunity`,
`guards_auto_pick6`, `guards_auto_pick6_quick`, `guards_auto_pick6_leans`, `guards_records`, `guards_ui`,
`guards_nfl_matchup_model`.

## 7. Not verified

- **The two Dec 1 builds.** No snapshot was kept, so which builds the owner's six figures came from is reconstructed
  only as far as section 1.3 goes.
- **Whether a status-fetch failure happened on a PC build** that day: the PC's ledger is local.
- **ESPN's full injury vocabulary.** Live reads showed only "Out" and "Day-To-Day" (types INJURY_STATUS_OUT and
  INJURY_STATUS_DAYTODAY). Suspension, doubtful, questionable and probable are mapped from their words and types
  defensively, unobserved on live data.
- **The size of the long-absence residual** (section 2.4), and any opponent-absence effect (section 3).

## 8. For the owner

On ESPN's observed vocabulary ("Out", "Day-To-Day"), nothing here moved a model number: no coefficient, threshold, rule,
registered criterion or pinned file changed. One mapping widens what counts as OUT: Suspension, Inactive, Not With
Team, and any *_OUT or suspension type. When those words appear, the player's markets are removed and, if he is a
regular, his teammates' rung-6 multiplier moves. That was accepted in review as closer to the fit, whose rung 6 read
every box absence. Pick 6 now applies an NBA stat's tuning when one is adopted (none is today), so its figure stays the
tab's.

Optional new research, each the owner's call and tested on 2026-27 games:

- a long-absence term (section 2.4);
- an opponent-absence term (section 3);
- logging production's own `injury_context` beside each graded line, so rung 6's live gain is measured instead of
  bounded (the follow-up `nba_matchup.md` already names).
