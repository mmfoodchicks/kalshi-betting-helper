# Classic field, second pass: the prospective reads, and week 12 in hindsight

The protocol (`research/reports/cl_field2_protocol.md`, registered in 3d9194f) is never edited; this file
records its reads as they fall, and beside them, kept apart, a hindsight look at the same Sunday's boards.

**Read 2 (the 2026-12-06 Millionaire) will score a board built on a DIFFERENT deep engine.** The deep engine's
market anchor and fumble-return touchdowns were flipped on 2026-12-04, right after the registered deep-weight
read (the owner's timing; `deep_anchor_fix.md`, `fumble_td_fix.md` H; `nfl_deep_sim.ENGINE_VERSION` 2,
`nfl_deep_data.ANCHOR_VERSION` 2, the DFS boards' `SIM_MODEL_VERSION` 3). Read 1's board (11-29) is v1 and read
2's is v2. The two contests are not the same engine, and read 2 must say so beside its verdict. The protocol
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
