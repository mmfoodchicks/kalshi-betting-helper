# NBA: who is in the starting five

The owner, 2026-12-23, after a night's lineup missed: "is there really nothing else we can think of were missing?", then
"Test starter fix".

The engine knows how often a man HAS started (`st_e`, in the minutes model and the script draw) and never who starts tonight
(`confirmed_starter_not_modelled`). Clubs submit their five 30 minutes before each tip.

## What the seen seasons say (2024-25, 2025-26, 2026-27 to 2026-12-01; exploratory, every game, 56,670 men)

| Against the engine's projection | n | a night | Minutes | DraftKings points |
|---|---|---|---|---|
| Bench man (starts under 25% of the time) who started | 2,157 | 5.8 | +5.5 +/- 0.2 | +5.0 +/- 0.2 |
| ... projected under 20 points | 1,196 | 3.2 | +8.1 +/- 0.2 | +6.5 +/- 0.3 |
| Bench man off the bench as usual | 18,706 | 50.6 | +1.1 | +0.9 +/- 0.1 |
| Part-time starter (25-75%) who started | 4,499 | 12.2 | +1.9 +/- 0.1 | +1.8 +/- 0.2 |
| Part-time starter who did not | 5,774 | 15.6 | -0.7 +/- 0.1 | -0.9 +/- 0.1 |
| Regular (75%+) who started | 20,451 | 55.3 | +0.3 +/- 0.1 | +0.7 +/- 0.1 |
| Regular who came off the bench | 884 | 2.4 | -2.3 +/- 0.2 | -2.5 +/- 0.3 |

(The rows are men who played; the model below is fitted on everyone, a man who sat counting 0.)

- The bench man's +5.0 is the same in each season (+5.4, +4.6, +4.5); 30% of them beat the projection by 10 or more.
- **A man in the five plays about 27.5 minutes whatever his history** (27.5, 27.5, 27.5, 28.1, 28.3 by starter-rate band; 31.2
  for a 90%+ regular). So what the engine misses grows with how far under that his projection sits: +10.5 minutes for one
  projected 10-15, +7.7 at 15-20, +3.6 at 20-25, nothing at 28 and over.
- A man left out loses minutes with how often he starts (about 5 at a full starter rate), whatever his projection.

## The candidate

`research/nba_starter_read.moved`, applied to a side only when exactly five starters are flagged:

- a starter: P(play) 1, and minutes + 0.60 x (1 - 0.67 x st_e) x max(0, 28 - minutes);
- anyone else: minutes - 5.5 x st_e, floor 1; his P(play) as it was.

Per-minute rates, the nodes, the script draw and the 240-minute deal are the engine's. Fitted on every third game of the three
seen seasons through the simulator: least squares on what the engine missed with the starters' P(play) at 1, then once more on
what the first pass left (0.54 -> 0.60, 4.6 -> 5.5: the 240 deal hands part of a move back).

- **Not taken:** a left-out man's loss shrinking with his projected minutes (it fitted a little better; one more constant on
  339 regulars). A starter's or bench man's script loading by tonight's role (it moves no mean).
- Development, the fitting sample (914 games, 100 worlds; optimistic): squared error of points, everyone, +4.21 +/- 0.39 (z 10.8)
  on the standard fill and +3.03 +/- 0.36 (z 8.4) on the headroom fill; minutes z 16.5; positive in each season. Bench men who
  started: missed by +4.9 points before, +0.3 after. Regulars left out: -3.8 before, +0.3 after. Tails 0.123 / 0.110
  (the engine's own there: 0.121 / 0.108).

## Where the five would come from

- **DraftKings' own file.** Its draftables carry game attribute 100 "In Starting Lineup" (and 99, the order); `dk.players`
  already parses those attributes for baseball. On the 2026-12-16 file (fetched after the games) the flag matched ESPN's box
  starters for eight clubs of eight, forty men of forty. When DraftKings sets it before a tip was NOT measured.
- `research/reports/nba_lineup_sources.md` 2.3 ruled DraftKings out as a source on its terms. The flag sits in the file Vigil
  already loads for salaries and statuses, so reading it adds no request; whether to use it is the OWNER'S call. His own typed
  word ("starting") is the other lawful route and already exists on the card.
- The five are known about 30 minutes before each game, so this helps the last look before a lock and every late swap; it does
  nothing for a lineup set in the afternoon.

<!-- STARTPREREG BEGIN -->
PRE-REGISTRATION (research/nba_starter_read.py, written 2026-12-24 UTC before 2023-24 was opened for this question).

Frozen: TARGET 28, UP 0.60, UP_ST 0.67, DOWN 5.5 (`moved`); `five`, `_parts_new`, `_game`, `score` and `decide` as committed
with this text.

Held-out data: the 2023-24 regular season, games dated 2023-12-01 or later (Mountain time), every game; the rows file the
back-to-back read used (research/nba_dfs_proj_backtest.py `rows` on 2023-24's cut games alone; 2022-23's are not on hand, hence
the start). That season was read once before, for minutes on the day after a game (research/reports/nba_b2b.md), and never by
who started. Known: the engine's minutes model was itself fitted on 2022-23 and 2023-24, so the arm "now" is flattered here, not
the candidate; the play model, the debut prior and the copula were fitted on 2024-25. The five are the box score's: in
production they are known about 30 minutes before a tip, and a starter scratched after that is a miss the box never shows.

Population: g_hist >= 5, m_hat >= 10, a season average (nba_dfs_proj_backtest._pool) on the engine's own projection, the same
men in every arm. A man who did not play counts 0 minutes and 0 points.

Arms: "now" (the engine) and "new" (every projected man of a side with exactly five flagged starters moved by `moved`, its
starters' P(play) 1), each on the standard proportional fill and on the headroom fill ("now_h", "new_h"; H and gamma as
committed in research/data/nba_dfs_proj/fill_headroom.json), through nba_dfs_proj.simulate with production's parameters, 200
worlds a game, the same seed.

PASS only if ALL hold, squared errors paired "now" minus "new", SE clustered by game:
(P1) everyone, simulated mean minutes against the real ones: z >= 2;
(P2) everyone, simulated mean DraftKings points against the real ones: z >= 2;
(P3) everyone, points, both arms on the headroom fill: z >= 2;
(P4) the men with st_e < 0.25 who started, points: z >= 2;
(P5) the men with st_e >= 0.75 who did not start, points: not worse by more than one SE (z >= -1);
(P6) everyone under "new": the share below the p10 and the share above the p90 each inside [0.07, 0.13], or no farther from
0.10 than the same share under "now" plus 0.005.

Read ONCE by `read`, which refuses another text or a second read. Expected before the read, from development (optimistic: the
numbers were fitted there): P1 z about 16, P2 about 11, P3 about 8, P4 about 8, P5 about 3.

A PASS makes it a change that may go into the projection for games whose five are known, off the path the registered tests
read (their rows and `simulate` stay as they are), on the owner's word about the source of the five. A FAIL leaves the engine
as it is; another shape is a new registration on fresh games.
<!-- STARTPREREG END -->

## The read (2026-12-24 03:46 UTC, once; `research/data/nba_starters/read.json`): PASS

The rule was committed (6ab5cae) before the read. 946 games, 19,409 men.

| Registered criterion | Result | |
|---|---|---|
| P1 minutes, everyone, z >= 2 | +4.20 +/- 0.28, z 15.1 | holds |
| P2 points, everyone, z >= 2 | +3.85 +/- 0.34, z 11.4 | holds |
| P3 points, everyone, headroom fill, z >= 2 | +2.89 +/- 0.31, z 9.4 | holds |
| P4 points, bench men who started (692), z >= 2 | +37.5 +/- 4.8, z 7.8 | holds |
| P5 points, regulars left out (246), z >= -1 | +24.2 +/- 7.8, z 3.1 | holds |
| P6 tails under "new" | 0.120 / 0.108 (the engine's: 0.117 / 0.111) | holds |

| What was missed (real less projected) | The engine: minutes, points | The candidate | On the headroom fill |
|---|---|---|---|
| Bench men who started | +6.1, +5.4 | +1.2, +1.2 | +1.6, +1.5 |
| Regulars left out | -4.4, -4.0 | -0.2, -0.1 | +0.7, +0.7 |

- The gains are the size development showed (points z 10.8 there, 11.4 here), on a season the constants never saw.
- The candidate still leaves a bench starter about a point low: fitted on later seasons, where the jump was a little smaller.
- **What this does not show.** That it wins money. That the five are known in time: the box score's five stand in for a list
  known 30 minutes before a tip, and when DraftKings sets its flag was not measured. A starter scratched after the list is in.

**Nothing is in production** was true when this was read. By the rule a PASS makes it a change that MAY go into the
projection for games whose five are known, on the owner's word about where the five come from. A build keeps the standard
store as it is (the registered tournament capture and the frozen pre-lock rows read that one) and moves only parts' minutes
and P(play) before `simulate`, which stays byte for byte.

## The build (2026-12-24; the owner: "Build starter fix"; guards `tests/guards_auto_nba_five.py` FV1-FV8)

- **Where the five come from.** DraftKings' draftables file, the one the card already reads for salaries and statuses, marks
  each starter (game attribute "In Starting Lineup"). `nba_dfs.starting_marks` writes it into the table's Starting column: Y
  for a marked man, N for his teammates only once exactly five of the club are marked. No request was added.
- **Who reads it.** Only the owner's newer-minutes simulation on the PC (`nba_dfs_live.recalc_alt`,
  `nba_dfs_proj.build(starting_five=True)`). The night's store, the injury watch's recalculation and its request, the frozen
  pre-lock rows, the contest grade and the registered tournament capture never do: with the marks in the file their figures
  and worlds are those of a file with none (FV3), and the marks are outside the standard request's signature (FV5).
- **What it does** (`nba_dfs_proj._apply_five`, `five_minutes`: the registered `moved`, copied and held equal on a grid,
  FV2). A club with exactly five marked men, none of them ruled out: every projected man's minutes are moved before the 240
  are dealt, and the five are sure to play. Four or six marked, or a marked man the statuses rule out, move nothing and the
  simulation says why. `simulate` and the fills are untouched.
- **How it reaches a lineup.** A newer file's marks replace an older file's in the remembered pool (a file with no Starting
  column, DraftKings' own export, says nothing and changes nothing); a club's five landing (or changing) is a new input of
  the newer-minutes request, and the PC plays it. A saved lineup's automatic check remembers the file it just read, so the
  marks arrive between the owner's visits. The check is always made first -- a man who is out or in doubt is told at once.
  Only when nothing in the answer is urgent, on a classic lineup on the newer model, may it be put off: the night's fives
  changed in the last 100 seconds, one of the slate's clubs has a five, and the PC has not played them yet. A change that
  must be made within twelve minutes is sent at once. The PC asks again a minute later; the wait is not one of its three
  tries, is offered at most three times, and carries the answer the check had made, which stands if the site then stops
  answering (FV6, FV6b). Whether the simulation lands inside that is not measured.
- **On the card.** The starter column; `spot_start` (a bench man in the five) and `left_out_of_five` (a regular who is not),
  each with his minutes before and after; a line under the minutes switch naming the clubs whose five the simulation shown
  knew. The card quotes the read's figures for the fill this is built on: bench men who started were missed by 5.3 points
  before and 1.5 after (headroom; 5.4 and 1.2 on the standard fill, where it is not built).
- **Reviewed** (an independent pass before it went anywhere): the first version answered "wait" before it looked, so an
  Out went unsaid for two minutes and could end as "look yourself"; a newer file without the column blanked the marks; the
  card quoted the standard fill's figures and a timing nobody measured. All fixed above, each with a check.
- **The owner's own five** (2026-12-24; "build the starting five ticks before Christmas"; guards
  `tests/guards_auto_nba_ticks.py` TK1-TK7). DraftKings may be slow, so exactly five men of a club he calls starting on the
  card are that club's five by the same rule, in the same one simulation. Where DraftKings marks a different five the newer
  of the two stands. Four, six, or a man not in the file are no five, an Out is never lifted, and his words expire at the
  tip. Ticking five at once replaces the club's old five. The rule was read on box-score starters, so a five he ticks early
  and wrong costs what a wrong mark would.
- **What is still not known.** When DraftKings sets the mark before a tip (each first sighting is now ledgered,
  `NBAFIVE-seen`, with the newest read that did not have it); a look more than a few minutes before it finds
  nothing and the simulation is the one there was. To be measured on the 2026-12-25 slate. The read above was on box-score
  starters: a starter scratched after the mark is the same miss it always was.
- **What it is not.** Evidence the newer minutes model is better (its own test is February's), or that either makes money.
