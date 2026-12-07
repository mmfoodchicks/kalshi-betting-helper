# Classic field, second pass: the prospective reads, and week 12 in hindsight

The protocol (`research/reports/cl_field2_protocol.md`, registered in 3d9194f) is never edited; this file
records its reads as they fall, and beside them, kept apart, a hindsight look at the same Sunday's boards.

**Read 2 (the 2026-12-06 Millionaire, section 3) scored a board built on a DIFFERENT deep engine.** The deep engine's
market anchor and fumble-return touchdowns were flipped on 2026-12-04, right after the registered deep-weight
read (the owner's timing; `deep_anchor_fix.md`, `fumble_td_fix.md` H; `nfl_deep_sim.ENGINE_VERSION` 2,
`nfl_deep_data.ANCHOR_VERSION` 2, the DFS boards' `SIM_MODEL_VERSION` 3). Read 1's board (11-29) is v1 and read
2's is v2. The two contests are not the same engine, and section 3 says so beside its verdict. The protocol
itself is unchanged.

## 1. Read 1 of 2: contest 198107824 (2026-11-29, week 12, the $2.5M Millionaire)

Run once, 2026-11-30 04:40 UTC, in the live tree (the harness, sampler and protocol clean; the protocol's
sha256 the registered de6736...), by
`python3 -m research.cl_field2_fields validate <export dir> --contest 198107824 --dg 157066 --week 12`.
Result: `research/data/cl_field2/validation_198107824.json`. Inputs: the board as served (`errors/tourney-157066.json`
on the data branch: the scheduled pre-lock build, finished 17:21 UTC, 39 minutes before the 18:00 lock, 180,000
worlds), the frozen week-12 props log (`props/nfl_props_2026_w12.json`, 16 games), and the owner's final export
(140,853 entries, every TimeRemaining 0; never committed, its summary is `research/data/dk_fields/dk_field_198107824.json`).

**The owner's five criteria** (section 3): every field fails, as registered in advance for criteria 1 and 2. F1c
holds 5 of the public's 20 most-copied builds among its 200 most-copied (F0 0, F1 0) and passes the unique-lineup
share and the 2-10-copy mass; it fails the 11+-copy mass and the score quantiles (P50/P90/P99 against F0).

**The diagnostics** (section 4), against F0:

| | D1 strength gap (real 119.07) | D2 sum own^2 (real 1.757) | D3 top-40 MAE | verdict |
|---|---|---|---|---|
| F0 (production) | 1.09 | 1.017 | 7.67 | -- |
| F1 (secondary) | 1.33: fail | 1.321 (ratio 1.3305 > 1.33): fail | 5.13: pass | fail |
| **F1c (primary)** | 1.81: **fail** | 1.958 (ratio 1.114): **pass** | 5.72: **pass** | **fail** |

D1 could not pass on this Sunday: production's own field was already only 1.09 points weaker than the public's
(development: 28.9 and 15.2), and D1 asks for a 3-point improvement. The protocol said so in advance and counts it
as a fail. So on this contest F1c reached the public's concentration and cut the top-40 ownership error by 1.95
points, and was not stronger because there was nothing to close. **One contest is reported as one contest**: the
verdict waits for the second (the 2026-12-06 Millionaire).

Two things a reader might take for faults, checked: every field's stack shares are identical (17.38 / 49.02 /
28.95 / 4.65) because production's sampler draws the stack count from its own distribution and steering moves only
which players fill it -- the development reads (`fit_c_w10.json`, `fit_c_w11.json`) show the same. And the
read was quick (about two minutes): the noisy-optimizer pool and the three fields at 140,853 entries.

## 2. Week 12 in hindsight (descriptive; decides nothing)

Each board's own lists scored on the real DraftKings points from the owner's exports (each player's FPTS as the
export lists it; a showdown captain x1.5), each score placed in the real field by the summary's rank knots
(linear between knots), and paid from DraftKings' own payout table (`dk.contest_detail`). Approximate: our
entries are not added to the field, and ties are not split.

**The Sunday main Millionaire** (board 157066, 40-lineup lists, $20 entry, cash line 136.64, field median 118.4):

| List | Best (rank of 140,853) | Median | Cashed | $800 in -> back |
|---|---|---|---|---|
| top_money | 181.6 (~586) | 155.4 | 35/40 | $1,580 |
| top_top1 | 179.7 (~746) | 150.0 | 32/40 | $1,350 |
| top_top01 | 179.4 (~771) | 149.2 | 32/40 | $1,280 |
| top_ev | 176.5 (~1,034) | 138.9 | 25/40 | $910 |
| top_win | 176.5 (~1,034) | 138.2 | 23/40 | $860 |

The winning score was 217.64; the best lineup DraftKings' rules allowed on the real points was 252.64 (Stroud;
Robinson, Taylor, Stevenson; Flowers, Tate, Fields; Dulcich; the Commanders). Jonathan Taylor, projected 17.7 at
$6,900 and expected at 19.4% ownership, scored 35.9 at 6.7% owned; he was in 30 of the money list's 40. Breece Hall,
the public's back (24.6% owned against the board's 11.2%), scored 2.3. One Sunday: a list that holds the slate's
second-best low-owned scorer three times in four looks good once.

**The showdowns** (20-lineup lists):

| Contest | Board built | top_money | top_win | the 20-entry portfolio |
|---|---|---|---|---|
| DEN @ PIT, Black Friday ($20; cash 59.48) | 6 min before lock | 2/20 cashed, $400 -> $30 | 10/20, $400 -> $280 | 4/20, $400 -> $130 |
| LV @ CLE, Sunday night ($25; cash 80.0) | 33 min before lock | 5/20, $500 -> $245 | 3/20, $500 -> $130 | 6/20, $500 -> $250 |

The Black Friday winner captained the Steelers' defense (28 points, 42 as captain). The board's house rules forbid
a K/DST captain, so it could not have built that lineup; whether the rule costs money is the registered house-rule
test's question (`research/data/dfs_house_rules/prereg.json`, twelve captured slates), not one slate's.

Scripts: the summaries by the intake path (`dk_standings.read_text`/`parse`/`summarize`, the same contest detail and
pool calls); the hindsight scoring is a read of the exported board JSON against the export's player table.

## 3. Read 2 of 2: contest 198386148 (2026-12-06, week 13, the $2.5M Millionaire)

Run once, 2026-12-07 01:13 UTC, in the live tree (the harness, sampler and protocol clean; the protocol's sha256
the registered de6736...), by
`python3 -m research.cl_field2_fields validate <export dir> --contest 198386148 --dg 157298 --week 13`.
Result: `research/data/cl_field2/validation_198386148.json`. Inputs:
- **The board as served** (`errors/tourney-157298.json` on the data branch): the scheduled pre-lock build, finished
  17:45 UTC, 15 minutes before the 18:00 lock. It was the last build before lock; the data branch holds no later one.
- **The frozen week-13 props log** (`props/nfl_props_2026_w13.json`).
- **The owner's final export**: 117,647 entries, every TimeRemaining 0, 117,607 with a lineup. It is never
  committed; its summary is `research/data/dk_fields/dk_field_198386148.json`.

**This board ran on the v2 deep engine.** The market anchor and fumble-return touchdowns were flipped on
2026-12-04 (the note at the top of this file). Read 1's board was v1. The protocol is unchanged and the verdict
below counts both contests as it registered them.

**The contest.** This Sunday's real field was much less concentrated than 11-29's:
- 94.6% of entries were unique lineups, against 82.6%.
- The sum of squared ownership was 1.212, against 1.757.
- The pair collision was 3.30e-6, against 1.53e-5.

**Which contest.** The protocol names "the" Millionaire ($1M+ to first). Both Sundays' slates carried more than one:
- 11-29: a $555, 4,504-entry $2.25M Fantasy Football Millionaire (198107827) beside the $20 flagship read 1 took.
- 12-06: a $4,444, 634-entry $2.5M MEGA Millionaire (198386150) beside this $25, 117,647-entry flagship.

Both reads take the same contest: the low-fee flagship with 100,000+ entries, the public field the protocol is
about. Here that is also the one the owner exported.

**The owner's five criteria.** Every field fails on this contest, as registered in advance for criteria 1 and 2:
- F1c holds 0 of the public's 20 most-copied builds among its 200 most-copied (read 1: 5). F0 and F1 hold 0.
- F1c passes the unique-lineup share and the 2-10-copy mass. It fails the 11+-copy mass and the score quantiles,
  as on 11-29.
- F1 passes the unique-lineup share and fails the rest of criterion 4 and the score quantiles.

**The diagnostics** (section 4), against F0:

| | D1 strength gap (real 120.17) | D2 sum own^2 (real 1.212) | D3 top-40 MAE | verdict |
|---|---|---|---|---|
| F0 (production) | 2.71 | 0.797 (ratio 1.52) | 5.62 | -- |
| F1 (secondary) | 1.84: fail | 0.955 (ratio 1.27): pass | 3.79: pass | fail |
| **F1c (primary)** | 1.80: **fail** | 1.306 (ratio 1.08): **pass** | 4.74: **pass** | **fail** |

Again D1 could not pass. Production's own field was 2.71 points weaker than the public's, and D1 asks the
candidate to close 3.0 points of that gap. F1c closed 0.91.

## 4. The verdict (both contests, as registered)

- **"Field calibrated"** (all five owner criteria on both contests): **not met.** Every field fails on both
  Sundays. As registered: `field_duplication`, `money_gate` and every dollar figure on the classic board stay
  experimental.
- **"Ownership and field strength improved"** (D1, D2 and D3 on both contests, for F1c): **not met.** D1 failed on
  both Sundays because production's field was already within 1.09 and 2.71 points of the public's, under the
  3-point gain D1 asks for. The protocol said in advance that such a Sunday "cannot pass it" and counts as a fail.
- **What the reads did show, as they fell:** F1c passed D2 and D3 on BOTH contests.
  - Its ownership concentration was within a factor 1.33 of the public's (1.11, 1.08).
  - Its top-40 ownership error was 1.95 and 0.88 points below production's.
  - F1 passed D3 on both, and D2 on read 2 only (read 1's ratio was 1.3305 against a 1.33 limit).

  These are two passes of two diagnostics on two Sundays. They are not the registered claim, which needed D1 too.
- **What this permits:** nothing changes a board (section 6). Changing `steer_field`'s target is the owner's call. It
  would be its own tested change on newer contests, and the frozen candidates are not re-tuned on these two. A new
  candidate is a new protocol.
- **The pin is released.** The protocol has read both of its contests. Its harness refused to read while any of
  `dfs_tourney.py`, `dk_standings.py`, `research/dk_mech.py` or `research/dk_mix_classic.py` was edited, and none of
  them is held for it any longer. Other registrations' pins on those files still hold.

## 5. Week 13 in hindsight (descriptive; decides nothing)

The served board (157298, the 17:45 UTC build) scored the way section 2 scored week 12's boards. Each list holds 40
lineups. The entry fee was $25, the cash line 137.66 (24,400 places paid of 117,647), the field median 118.9 and the
winner 213.30. The best finishes are DraftKings' own ranks for those scores, read off the export. The summary's
rank knots interpolate them at ~2,653 and ~5,966 (the postgame file's figure), and the payouts below use the knots.

| List | Best (rank of 117,647) | Median | Cashed | $1,000 in -> back |
|---|---|---|---|---|
| top_ev | 166.22 (2,492) | 116.21 | 6/40 | $260 |
| top_win | 166.22 (2,492) | 116.21 | 6/40 | $260 |
| top_money | 166.22 (2,492) | 116.32 | 5/40 | $220 |
| top_top01 | 166.22 (2,492) | 114.41 | 4/40 | $180 |
| top_top1 | 166.22 (2,492) | 113.29 | 4/40 | $180 |
| the 20-entry portfolio | 157.58 (5,728) | 119.48 | 6/20 | $500 -> $270 |

**The best lineup DraftKings' rules allowed scored 261.62:**
- QB Purdy
- RB Barkley, Allgeier
- WR Jefferson, Odunze, Tate, Pat Bryant
- TE Likely
- DST the Bears

**What decided the day:**
- **The top scorers.** Justin Jefferson scored 43.9 (11.3% owned; the board had 13.1%). Pat Bryant scored 34.5 at
  $3,900 (4.2% on the board). Carnell Tate scored 33.7, Rome Odunze 32.9 and Brock Purdy 32.3.
- **Ownership.** The public's ownership ran far above the board's on its chalk: Jahmyr Gibbs 38.7% real against
  15.3%, Bucky Irving 40.0% against 26.3%, Bijan Robinson 30.1% against 20.7%. Joe Milton III and Malachi Fields
  were both near 20% real against 4-5%.
- **Compared with week 12.** Week 12's money list cashed 35 of 40 and this week's 5 of 40. One Sunday each, in
  opposite directions: neither is evidence about the board.

Scripts:
- **The summary:** by the intake path (`dk_standings.read_text` / `parse` / `summarize`, the same contest detail
  and pool calls), marked final, and checked against all 41,340 entrant handles. None appears in it; the one string
  match was the field name "collision".
- **The postgame:** `research/dk_postgame_build.py`, points from the export's player table only.
- **This hindsight:** `dk_postgame.score_lists` on the same inputs with 40-row lists.
