# KC @ LAR, 2026 week 13: Vigil's DFS engine against Kalshi's books (2026-12-03, before kickoff)

The owner forwarded an outside review of the game viewer for KC @ LAR (ESPN 401873096, kickoff 2026-12-04 01:15
UTC = 6:15 PM MT). Its question: does Vigil's high view of the Rams' backup receivers (Xavier Smith, CJ Daniels,
Tutu Atwell -- promoted because Puka Nacua and Davante Adams are out) reach the DFS simulation the lineups are
chosen from, or is it a viewer artefact or a few long catches lifting a mean? Trace and narrative:
`research/reports/nfl_viewer.md` section 12. Descriptive; one game; nothing here changes a board.

## Files

| file | what |
|---|---|
| `kalshi_kclar_backups_20261203T171517Z.json` | Snapshot 1 (read 17:14:44-17:15:17 UTC): every KXNFLRECYDS and KXNFLREC market for the three backups, the API's whole record (ticker, title, wording `rules_primary`/`rules_secondary`, bid/ask in dollars and sizes, last price, volume, open interest) and each market's orderbook, with our read time. Kalshi's `updated_time` is when the LISTING changed, not the quote; the read time is the quote's. `research/kclar_2026w13_quotes.py` wrote it. |
| `kalshi_kclar_passing_20261203T172820Z.json` | Stafford and Mahomes passing yards / attempts / touchdowns and both team totals (read 17:28:20 UTC), best bid and ask per rung, written by a one-off read (the market list for each series, `kalshi_mlb._q` for the quote). |
| `replay_run1_60k.json` | Replay run 1 (simulated 17:17:51 UTC, Kalshi read 17:17:53): per player the mean, median, P(0) and the chance of each Kalshi rung for receiving yards, receptions and rushing yards, beside that rung's bid / ask / mid read in the same run. |
| `replay_run2_60k.json`, `replay_run2_hist.json` | Run 2 (Kalshi read 17:30:13): the same, plus integer histograms of every player's line and both teams' box (any threshold recomputable), with the quarterbacks' lines and team points. The replay script wrote the JSON and an uncommitted per-world `.npz`; the histograms were folded from that `.npz` by a one-off step (np.bincount per player and stat), as was `targets_run2.json`. |
| `targets_run2.json` | Run 2, every Ram: mean targets, share of the team's, P(1+) and P(2+) targets, mean catches and catch rate, beside Sleeper's raw line and the line after the `nfl_usage` re-split. |

## What the replay is -- and is not

`research/kclar_2026w13_replay.py` calls the board's own engine path, `nfl_dfs_engine.simulate_game`, on
`nfl_dfs_sim.weekly_games(2026, 13)`'s KC @ LAR entry (Sleeper's line with the `nfl_usage` re-split), with
`week_context`'s shape: the deep profiles rebuilt from the local play-by-play store (`src: built`, not the
nightly payload), the drive model's level for this game (LAR 21.4, KC 21.7), `DEEP_WEIGHT` 0.30, 60,000 games.

It is NOT the board's own simulation. The board's worlds (draft group 157403, built 2026-12-03 08:12:33 UTC on
commit 698dd0a -- the engine files are unchanged from there to this commit -- unseeded, this game's engine seed
770151953, read from sim-history commit a2ab806 `errors/tourney-157403.json`) live only in the PC's worlds cache,
and that cache keeps each player's DraftKings points per world, never yards or catches. So this is a fresh
simulation of the same matchup on the same code with this morning's inputs. As a check, every player's 10th and
90th percentile DraftKings points sit within 0.9 points of the board's stored floor and ceiling (most within
0.4), and run 2 reproduced run 1's chances within 1 point at every receiving-yard and reception rung (rushing rungs
within 1.6: Corum's and Kyren Williams's).

Kalshi's rules settle a player who is active but never in a live play at the pre-game fair price, so its prices
are conditional on his playing; the engine's worlds all deal him his share, so the comparison is like for like.

## Findings (run 1 unless noted; Kalshi as bid/ask in cents)

| chance of | Smith Vigil | Kalshi | Daniels Vigil | Kalshi | Atwell Vigil | Kalshi |
|---|---|---|---|---|---|---|
| 10+ rec yds | 72.3% | 50/51 | 65.1% | 51/52 | 69.0% | 45/46 |
| 20+ rec yds | 52.1% | 29/30 | 44.3% | 32/33 | 51.4% | 28/29 |
| 30+ rec yds | 35.2% | 15/16 | 28.7% | 20/21 | 36.8% | 16/17 |
| 2+ receptions | 61.9% | 34/35 | 50.7% | 35/36 | 49.6% | 26/27 |
| mean / median rec yds | 25.8 / 21 | | 21.8 / 17 | | 26.5 / 20 | |

Two or more catches cannot come from one long gain, so the excess is VOLUME, not a long-catch tail. The team's
passing is not inflated (run 2): Stafford P(32+ attempts) 49.6% against 50/51, passing yards median 211 against
~218 (interpolated between the 200+ and 225+ mids; 200+ 56.8% vs 61/62), touchdowns 2+ 37.3% vs 35/36, Rams points over 20.5 50.0% vs 52/53. Higbee,
Parkinson and Kyren Williams's receiving agree with Kalshi within a few points; Mumpfield (3+ receptions 50.8%
vs 68/69) and Blake Corum's receiving (2+ receptions 53.3% vs 68/69) run under it. So the engine and the market
part over how the Rams' catches are SHARED, not how many there are. Which part -- targets or catch rate -- Kalshi's
books cannot say (it lists no target market): in the engine (`targets_run2.json`) Mumpfield draws the most
targets, 5.35 a game (17.7%), at Sleeper's own 52% catch rate; the three backups draw 2.8-3.2 each (29% between
them) at 54-78%; Corum 2.6 at 70%. Kenneth Walker's
rushing in the DFS engine runs UNDER Kalshi (median 55, 60+ 45.4% vs 52/53): the 74-yard median the review saw is
the viewer's (raw Sleeper shares on the unanchored deep engine), not the board's.

A disagreement with the morning market is not a verdict on which forecast is right; the game settles that for
one game, and only many games could. Exposure on the 08:12 UTC board: 5 entries Daniels 3, Atwell 0, Walker 0;
20 entries Daniels 6, Atwell 4, Walker 8 (3 as captain); Smith in none (WR4 by the depth chart, field only).
