# The NFL Battle Royale draft board: what was built

2026-12-02/03. The owner's section 15, built to the design in `research/reports/dk_battle_royale.md` (the contest's
rules as DraftKings' explainer states them, its gaps, and the design in its section 2.4). Code: `nfl_br.py` (the
table), `static/nflbr.js` (the board, on the DFS tab), `/api/nfl/br/table` (app.py, read only), the PC's boards pass
(`pc_worker._br_build`) and the server's `nfl_br` deep job. Guards: `tests/guards_auto_nfl_br.py` (BR1-BR10, BR-UI).

**Every figure on the board is MODELED.** It comes from simulated worlds. No Battle Royale result has graded any of
it, and the page says so.

## 1. The contest, as far as it is known

- **Stated by DraftKings' explainer** (S1 in the design report): a live snake draft in a pod, 30 seconds a pick, seven
  rounds (QB, RB, WR, WR, TE, FLEX from RB/WR/TE, plus one bench of any of the four), no defense and no kicker. A
  lineup needs players from at least two NFL teams or it is void. Best ball: the starters are picked from the seven
  after the games, and the bench does not count. No swaps. Every pod's lineups are ranked on one leaderboard.
- **Scoring**: every item the explainer lists equals `dk_scoring.NFL_OFF` (DraftKings Classic offense). The items it
  does not list (two-point conversions, return and fumble-recovery touchdowns) are ASSUMED Classic. The board says so.
- **Not known**: pod size (the owner types it), payouts, the exact slate (the owner ticks its games), the full scoring
  table, and how opponents draft (no public ADP exists for these contests).

## 2. DraftKings is never touched

DraftKings' terms bar automated interaction with the site (design report 1.4). So the owner TYPES every pick of his
pod, his own and every other seat's, into the board, the way he types Pick 6 entries. The board never reads or drives
the draft room.

- The page fetches only `/api/nfl/br/table`.
- `nfl_br.py` and the route import neither `dk` nor `dk_relay`.
- The table is built from Vigil's own simulators. Their only network reads are their usual Sleeper and ESPN ones.

Guard BR6 checks all of this in the source. It also builds tables with every socket and `dk._get` refused, and calls
the route with the table builder replaced by one that raises.

## 3. The table (one per NFL week, built off the web worker)

**Contents.** Every QB / RB / WR / TE of the week (defenses and kickers are filtered out, guard BR3), up to
2 / 4 / 6 / 3 a team by mean, means under 0.5 dropped. For each player:

- position, team, opponent, game and kickoff;
- his DraftKings-points mean, median, p90, p95 and SD over ALL the source's worlds;
- his points in the first 2,000 worlds, as base64 int16 of 50 x points.

World i is the same simulated world for every player: the worlds are JOINT. Each player's worlds are the first 2,000
of his source's, so the order is kept (guard BR5). The engine deals integer events, so every score sits on a 0.02
lattice and int16 x 50 is exact. A continuous legacy draw rounds within 0.01.

**Source: never a new projection.**

1. **"engine"**: the tournament engine's own worlds (`nfl_dfs_engine` through `nfl_dfs_sim.player_pool`, model
   "engine").
   - The PC's worlds cache is read when an entry covers the WHOLE week. A showdown's or a main slate's entry holds
     only some games and is never used.
   - Otherwise the same call simulates the whole week (4,000 worlds), and `player_pool` files the result in that cache.
   - Assembling the week game by game from slate entries was NOT done. It would be legitimate, since games are
     independent, but it is more code than the measured cost justifies.
2. **"legacy"**: the week board's simulator. This is the WEAKER source, and the table and the board say so in
   amber. Its worlds are joint, but its player spreads were measured too narrow: real variance is 3.4-4.4x its own on
   receptions and yards (`nfl_discrete_alloc.md`), so the upper tails a best-ball tournament pays on understate. It is
   used only where numpy and the deep tables are absent (the server).

The week board's per-stat histograms (`nfl_sim_dists_*`) were not used. They are marginals of single stats and cannot
give a roster's DraftKings points.

**Measured on week 13 of 2026** (this cloud box, a shared 4-core machine, 2026-12-02; real Sleeper/ESPN inputs):

| | time | memory | players | shipped |
|---|---|---|---|---|
| legacy table (2,000 worlds) | 5.6 s | 78 MB peak | 314 | 1.74 MB JSON |
| engine table (4,000 worlds, 2 workers) | 107 s | 94 MB peak (main process) | 309 | 1.71 MB JSON |
| `/api/nfl/br/table` read (a stored engine table) | 6-35 ms | ~27 MB peak in a fresh process | | |

**The joint structure, descriptive** (week 13: the mean over 28 teams of the correlation between a QB and his
team's top player at each position, by mean):

| | QB-WR1 | QB-TE1 | QB-RB1 | QB-opposing QB | QB-QB of another game |
|---|---|---|---|---|---|
| engine | 0.42 | 0.33 | 0.13 | 0.25 | -0.00 |
| legacy | 0.58 | 0.50 | 0.30 | 0.17 | -0.01 |

On the same players (mean 8+), the engine's SDs are 1.42x the legacy's. Regulars score 0 or less in 2.6% of the
engine's WR worlds and 0.0% of the legacy's. That matches the measured shape miss: real pass catchers have zero-yard
games 17-27% of the time, and the week board gives zero ~0 mass (`nfl_wb_dist.md`). This is descriptive; nothing is
graded.

**Where it is built.**

- **The PC's boards pass** (`pc_worker._br_build`, last in the pass, since it builds inline) runs
  `nfl_br.pc_build`: the current week's table, in a niced child. It rebuilds when the table is missing, older than
  6 h, or came from the legacy source.
- **The PC's gate** (`_br_gate`, guard BR7). The table is a convenience and never worth slowing a slate's board, so
  the PC does NOT build it:
  - with `"nfl_br": false` in vigil-pc.cfg;
  - in or running into the Saturday-night main-slate window;
  - within 4 h 15 min of ANY NFL DraftKings slate's start (the showdown pre-lock refreshes start 4 h out; the main
    slate's 85-40 minutes sits inside that);
  - with the lobby unreadable;
  - while the cycle's note says it is building a classic or showdown board, the profile probe, the GPU bench or a
    showdown capture.

  On a game day this freezes the table from 4 h 15 min before the first slate. The board shows its age.
- **The server** (`run_nfl_br`, deep job `nfl_br`, a look every 30 min). It is PC-first. With the PC off, it runs one
  niced child under `deep_cache.HEAVY_BUILD`, legacy only. It never replaces an ENGINE table younger than 36 h with a
  legacy one, because the PC holds its rebuild through a game day's windows (guard BR8). The boards sweep keeps
  `nflbr_` pieces a week (`boardshare._KEEP_LONG`), not a day.
- **The route** only reads (guard BR6).

## 4. The board (static/nflbr.js, the DFS tab, NFL only)

The board is a folded card that loads nothing until it is opened.

**Setup.** Pod size (2-12, typed), your seat, the ranking (upside, the 90th percentile of your best six, by default;
or its mean), the week, and the contest's games (tick the slate DraftKings lists; every game by default).

**Typing the draft.** The status line says whose pick it is in the snake. Type the name just drafted (autocomplete
over the players left) and press Enter. The pick is recorded for the seat on the clock.

- A name the table does not hold can be recorded as "unlisted" with a position. It scores 0 in every world.
- A pick that breaks that seat's roster rules is recorded anyway (it is what happened in the room) and flagged, since
  a mistyped name is the likelier cause.
- Undo and clear are available.
- The draft is kept only in the owner's browser (localStorage, wrapped).

**The recommendation** is computed in the browser. On the real week-13 engine table, at every turn of a 6-seat draft,
it took 34-351 ms under node on this box. Steps:

1. **The others before your turn.** If it is not your turn, the other seats' picks until it are assumed by the stated
   rule (below), and listed.
2. **Screen.** Every player still on the board, in the ticked games, whose position still fits your roster (and who
   brings a second team on your seventh pick). Each is scored on your best six with him added, over all 2,000 worlds.
   The 12 best by your ranking go on, plus the 3 best by mean at each position.
3. **Simulate the rest of the draft for each.** Every other seat takes **the best player left by mean who fits his open
   spots** (and brings a second team on his seventh pick). Your own later picks take **whichever of the 12 best by mean
   left adds most to your ranking over 500 of the worlds**. The roster you end with is scored on all 2,000 worlds.
4. **Show the pick and three alternatives**, ranked by the end-of-draft figure, each with its reasons:
   - your best six at the end (mean, 90th, 95th);
   - the gain now (mean and 90th of your best six);
   - the next man at his position left for you at your next turn, how far below him, and how many of that position the
     others take before then;
   - a same-team or same-game link to men you hold (their worlds move together);
   - his rank by mean among those left.

**The page states the rule and what it is not.** It is a stated rule, not a model of your opponents. Real drafters
follow DraftKings' default rankings, their own reads or auto-draft, and no ADP exists to fit one to. Who is left at
your next turn is a guess under that rule.

Guard BR9 pins that the rule is the one simulated. With every other seat drafting by it, the others' picks the board
assumed before each of your turns are the picks they made. The man it named as the best left at the top pick's
position when your turn came back is the best left then.

The end-of-draft figure is what the PLAN reaches, not a promise. The live recommender re-plans at each turn with the
full simulation, and the plan's own later picks use the cheaper one-pick-ahead rule. On the real week-13 table the
two agreed for a whole 6-seat draft (p90 158.2 predicted at pick 3, reached at pick 39). On a synthetic table they
parted at your fourth pick, which is why BR9 pins the rule and not the final roster.

**After the draft** (shown from the first pick on):

- your roster's best-six distribution over all the worlds: mean, median, 90th and 95th (guard BR10 holds it to
  Python's `best_six` over the same worlds);
- each man's share of worlds in which he is one of the six who count (six count in every world of a full roster);
- VOID if all seven are from one team.

**No win probability.** Every pod's lineups are ranked on one leaderboard, and Vigil has no model of that field or of
the payouts. The page says so.

## 5. The rules as code (guards)

| guard | what it pins |
|---|---|
| BR1 | the best six (QB, RB, WR, WR, TE, FLEX) against a brute force over every slot assignment, on 2,504 rosters of 0-7 men with negative and tied scores: the most slots filled, then the highest sum, as DraftKings fills every starting spot it can. Python's `best_six`, the page's `brBestSixVec`, and the starters `brChosenAt` names; roster shapes |
| BR2 | the two-team rule for the owner's seventh pick, the stated rule's and every recommendation; a one-team seven reads VOID |
| BR3 | no DST or K in the table or on the page, even when fed one; the roster and the scoring constants |
| BR4 | the recommendation uses only undrafted players in the ticked games; the simulated rest of the draft never takes a drafted man or one man twice (six drafts at 3-23 picks) |
| BR5 | the table's definition (section 3), and the worlds cache's whole-week entry preferred to a slate's |
| BR6 | never contacts DraftKings (section 2); the route reads only |
| BR7 | the PC's gate and its vigil-pc.cfg switch |
| BR8 | who rebuilds: PC vs server, legacy vs engine, the 36 h keep |
| BR9 | the stated rule is the one simulated |
| BR10 | the post-draft distribution, six counting in every world, "no win probability" and "modeled" on the page |
| BR-UI | mounted on the DFS tab, every table- or owner-supplied string escaped, no inline handlers |

Three planted faults each turned a guard red, then were reverted:

- the two-team check removed: BR2;
- the screen reading the whole pool instead of the players left: BR4;
- FLEX never taking a third WR: BR1.

## 6. NBA Battle Royale: not built (later)

It needs NBA JOINT worlds. Those are `nba_dfs_proj`'s: the date's store `nbadfs_<date>` holds every man's 2,000 worlds
(int16 x 4), simulated together per game (minutes conserved, copula, game/team script). An NBA table would read that
store as this one reads the worlds cache.

Three things block it today:

1. **NBA Battle Royale scoring is not stated.** DraftKings' NBA explainer lists no table, and the design report says not
   to assume Classic.
2. **The roster varies by contest.** The explainer's example is 2 G, 2 F/C, 2 UTIL + a bench. DraftKings' NBA
   positions are multi-eligible, so the best-of-slots step is a true matching (a small exact search), not this file's
   greedy. That needs its own brute-force guard.
3. **The NBA projections' own caveats ride along** (`nba_dfs_proj.CAVEATS`).

## 7. Open items

- **The owner's inputs** (design report 1.3): one contest's details page, meaning pod size, payouts, the slate and the
  full scoring table. He should also confirm the terms clause (design report 1.4) before relying on the typed-board
  reading.
- **A paper record.** Logging each finished draft and grading its best six off Sleeper's box (as Pick 6 does) is the
  only way any of this earns trust. It is not built.
- **An opponent model** (design report 2.5): (a) DraftKings' default ranking typed once a slate, or (b) Vigil's
  projection plus noise. Either is a stated assumption until the owner's own drafts measure it.
- **Not measured on the PC.** The engine table's build time and memory on the owner's machine, and whether the
  4 h 15 min clearance leaves a fresh enough table before Sunday drafts.

## 8. 2026-12-06: the table game by game from the worlds cache, the draft's grade

The owner's first real draft (a 6-seat pod, week 13's 11 Sunday-afternoon games; KC @ LAR had played
Thursday, HOU @ PIT and DAL @ SEA were the night games his contest did not hold). Two requests came out of it.

### 8.1 "Could the engine also build off of a deep sim if its there?"

**Before.** The table read the PC's worlds cache only for an entry covering the WHOLE week. The main slate's
tournament build (160,000+ worlds, the Saturday-night window) and its post-inactives pre-lock rebuild hold only some
games, so the PC simulated the week again at 4,000 worlds -- and on a game day the gate (`_br_gate`) froze the table
from 4 h 15 min before the first slate, before the inactives.

**Now** (`nfl_br._engine_assembled`, guard BR11):

- Each game comes from the NEWEST entry of the cache that holds it, by the manifest's `created` (a load moves an
  entry's mtime). Only entries of the engine model, this season and week, no csim knob, filed by the simulator code
  now running (`pool_cache.code_sig()`: an entry from before an engine change is another engine's worlds).
- This is sound because the engine plays every game on its own (`nfl_dfs_engine.play_worlds`: the passing
  environment is drawn per game), so one game's worlds can come from one run and another game's from another.
- Two runs of ONE game are never pooled. They are two moments' inputs, and the newest is the better read; pooling
  the same inputs would only cut noise the board's paired comparisons barely feel.
- Only games no entry holds are simulated (4,000 worlds), and filed in the cache like any engine call.
- Each man's summary reads ALL of his entry's worlds, one row at a time off the memory-mapped matrix; the browser
  still gets his first 2,000.
- `pool_cache.py` is NOT edited: its source is part of every cache key (`_CODE_FILES`), and an edit would orphan
  every entry on the PC, the deep run included. The entry's arrays are sha256-checked as `pool_cache.load` checks them.
- **The table follows fresher worlds**: `due()` on the PC fires when an entry newer than the table lands.
- **Inside every slate window the PC still refreshes it, cache-only** (`_br_gate(cache_only=True)`, guard BR7b): no
  simulation, seconds, held only by the vigil-pc.cfg switch and the cycle's own board builds. A game the cache does not
  hold yet means no build (checked off the manifests before any child starts) and the old table stands; a cache-only
  build never falls back to the weaker legacy source.

### 8.2 "A quick grader -- who picked best"

`brGrade` (guard BR12), drawn under the roster as **Grade the draft** once every seat has a pick:

- every seat's best six on the SAME joint worlds (one simulated week for every team at once): mean, median, p90;
- the share of simulated weeks each team scored most and least in the pod (ties split evenly), and its average finish;
- each seat's pick of **least value at the time**: the pick that added least to that team's own average best six
  (over the board's 500-world subset) against the best choice still left that fitted (of the 40 best by mean), judged
  at that moment. A first version ranked picks by the player's mean alone; nearly every "reach" then read "a
  quarterback was left" (quarterbacks score the most) even for teams that already had one, where a second adds only
  bench value. It is myopic and on the mean, where the board ranks by the end of the draft and by upside, so a pick
  the board recommended can show here (Fable found 5 of 6 seats flagged for a recommended quarterback on a synthetic
  pool); the column and the note say so. An unlisted man (no worlds, 0 in every one) is never named, and his team's
  row says it is understated.
- Modeled, said so; DraftKings pays on the whole tournament's leaderboard, not the pod.

**Checked on a real draft** (a 6-seat pod on week 13's engine table, the 11 contest games): the grader's figures
equal a Python recomputation over the same 2,000 worlds (ties aside: the page splits them), and the costliest picks
it named were each a pick made while a better immediate fit for that team's own best six was still on the board. The draft
itself is NOT recorded here: it is the owner's DraftKings entry, and this repository is public. Replayed through
`brRecommend` with the right games ticked, the board's first choice at his first pick was the man he took; with every
game of the week ticked it was a receiver from a night game his contest did not hold. The games list now opens itself
until the first pick, and a game already kicked off starts unticked (BR13).

### 8.3 Fable's review (2026-12-06): fixed in the same commit, and open

Fixed: an unlisted pick named a team's weakest pick (his 0 in every world is no measure of it); "clear draft" kept the
games chosen for the last draft, so a second draft that day could recommend from games already started; an entry
that NAMES a game without holding its players (filed while the week's games lacked one) counted as covering it and the
table silently lacked the game -- coverage now needs both teams among the entry's players; an entry filed while the
table was building was older than its stamp and waited for the 6 h rule -- `newer_worlds` reads the build's START; a
damaged entry was hashed again every boards pass of a slate window -- it is removed, as `pool_cache.load` removes one;
on a name shared across games the OLDER entry's row won -- the newest now does. Guards BR11b, BR12, BR13.

Open (not regressions; the old whole-week read did the same):
- **A covered game is never re-simulated however old its entry.** The cache has no clock: a game whose newest entry is
  Tuesday's stays on Tuesday's inputs until a build files it again (in season the Saturday-night main slate and the
  showdowns do). Each source's filing time is printed on the table. A fix must not replace a 160,000-world run with a
  4,000-world one of the SAME inputs (`player_pool` keys on n, so it would not be a cache hit).
- **A resumed build** (`build_ckpt`, frozen inputs up to 6 h old) files its entry with `created` = now, so it can
  outrank an entry filed in between on fresher inputs.
- On Windows a prune during a read can leave a locked `arrays.npy` behind (`pool_cache.load` has the same exposure).
- `brGrade` recomputes from scratch after every typed pick: ~100 ms a 6-seat draft, ~220 ms a 12-seat one under node.
