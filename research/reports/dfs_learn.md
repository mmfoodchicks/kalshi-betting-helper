# The postgame as a learning system (2026-12-02)

Module `dfs_learn.py`; from-away build `research/dfs_learn_build.py`; committed data `research/data/dfs_learn/`
(`graded_<cid>.json`, `kit_<cid>.json`, `record.json`, `regression_198214967.json`); the DFS tab's "Learning record"
card (`static/dfslearn.js`, `/api/dfs/learn`) and its REAL section (`/api/dfs/learn/mine`); guards
`tests/guards_auto_learn.py` (LN1-LN12) and PG10 in `tests/guards_auto_postgame.py`. Priorities 1 and 4 of the DFS
backlog. Descriptive: nothing here changes a board.

## 1. What was already there, and what this adds

- `dfs_hindsight.capture_tourney` logs the TOP 3 rows of three lists per contest into `dfs_builds` at lock
  (`tourney:<list>`), graded on Sleeper's box against the best lineup. Kept as it is.
- `dk_postgame` (merged today) scores each list's first 20 rows and the 20-entry portfolio against the summary's
  rank KNOTS (linear between them), ties split only over a span the knots show.
- New: (1) a WRITE-ONCE snapshot of everything the board showed, frozen at lock with what it claimed, with the
  SERVER's own evidence that the build existed before lock; (2) a grading kit from a contest's standings export --
  every entry's score (exact ranks and ties), DraftKings' payout table, exact copies of every lineup the served
  boards printed -- so each snapshot lineup is graded exactly; (3) the owner's REAL entries, private (section 7);
  (4) a calibration record pooled across slates.

## 2. Snapshot (the server, `dfs_hindsight.tick` -> `dfs_learn.tick`)

Every NFL tournament board on disk, plain and picked: STAGED before lock (overwritable, one per build), FROZEN for
each of its contests at the first recorder pass after lock -- from the board on disk if it was built before lock,
else from the staged copy, else not at all (ledgered once, `LEARN-postlock`). A board this server never staged and
that is already too old to read is ledgered once (`LEARN-unseen`); a draft group's contests are frozen one by one,
so one contest's failure never leaves its sibling unfrozen. The lineup sheet's builds logged before lock are frozen
beside them ("sheet"). Frozen per lineup: projection, salary, cash / money / top-1% / top-0.1% / win /
first-or-share, EV, ROI, expected copies, best-lineup share, `rare`, each player's field share; per board: build
time, minutes before lock, contest (capacity, places paid, money places), versions (board, engine, simulator, field
model, profile, signatures). `dfs_snapshots` is write-once in SQLite itself: triggers abort UPDATE and DELETE and
drop a second INSERT (INSERT OR REPLACE included). Neither board prints a highest-ceiling or lowest-duplication
list; the chalk and the classic probes are frozen, and the sheet's projection / ceiling / leverage builds stand for
the rest.

**Before lock by whose clock.** A board's `built_ts` is the PC's clock: a PC running slow could stamp a post-lock
build pre-lock, and a build finished before lock but uploaded after it was never on the server before lock. So every
snapshot carries `server_seen`: the earliest SERVER-clock evidence of that exact build -- the upload route's log of
when its bytes first arrived (`dfs_learn.note_arrival`), or the recorder staging it -- and whether that came before
lock. Only snapshots seen before lock are pooled into the record's verdicts; the rest are frozen labelled "not seen
by the server before lock", graded, and reported apart.

**Storage, measured.** One frozen board is 110-255 KB of JSON (8-18 KB through zlib), a grade 33-62 KB (3-4 KB). At
about 6-8 frozen snapshots a week (the $1M+ showdowns, the main slate's two contests, picked boards, the sheet) over
a 22-week season, that is 33-46 MB a season as JSON and ~3-4 MB packed. A table that may never be pruned does not
belong in the main store: the snapshots, grades and record rows live in their own SQLite file beside it
(`dfs_learn.db`, as the crypto record does), every payload zlib-packed.

## 3. Grading

Exact on a kit: rank = entries strictly above + 1; hits by the BOARD's own lines (places paid, money places,
int(1% x maximum entries), int(0.1% x maximum entries), nobody above / nobody above or level); paper payout with our
entry added at its score and the tied positions' prizes split. Without an export (from away), the committed summary:
cash and first place exact, top 1% / 0.1% against the summary's own lines (one place deeper), rank and payout off
the knots -- each row says "summary". A kit is refused for a non-final export (time remaining) or one whose row
count or listed points differ from the summary's. A kit names no entrant and holds no lineup the boards did not
print.

LV @ CLE against the knot postgame: the 20-entry portfolio paid $260 exactly ($250 off the knots), best rank 2,625
(2,776); the top-1% list's #2 lineup ranks 5,539, tied with 75 other entries (the knots read 5,968).

## 4. Which builds were graded (committed record)

RETRO snapshots of the boards the data branch holds (`errors/tourney-<dg>.json`, the LAST build pulled), each
checked against its lock by its own stamp: built 5.6-1,289 minutes before lock. Excluded: **196653900** (week-7
Millionaire) -- its board was built 115 s AFTER lock; **198005475** (CIN @ WAS) -- its board priced the $444 Field
General (1,251 entries, 275 paid), not the $1.2M Monday Night Showdown (section 6).

Server-side evidence for the retro boards is the data branch itself: the error-log workflow pulls each board from
the server and then commits, so the first commit holding a build bounds when the server served it, on a clock that
is not the PC's. That workflow runs every few hours: only **197897298** (Thanksgiving, plain and picked) was pulled
before lock. The other eleven were first pulled 42-432 minutes AFTER their locks, so their pre-lock status rests on
the PC's stamp alone (5.6-110 minutes before lock): graded, shown, and kept out of every verdict.

Graded exactly on a standings export: 197897298, 198107824 (classic); 198130093, 198174394, 198214967, 198215064
(showdown). On the summary: 196786588, 196786690, 197912905, 198150093 (showdown, the listed players' DraftKings
points); 197645153, 197882014 (classic, Sleeper's box scored by DraftKings' rules -- can differ by a two-point
conversion). Every lineup of every pooled contest was scored. Picked boards (197897298, 198215064) are graded and
shown, never pooled.

## 5. The record (rows within a contest share one game; the contest count is the honest sample size)

**Verified (seen by the server before lock): 1 contest** (Thanksgiving, 93 lineups). Every claim "cannot be judged
yet": cash 21 real of 39.4 claimed, top 1% 0 of 4.4, EV paid $172.50 of a claimed $15,386.

**On the PC's clock alone (no verdict): 11 contests** (3 classic, 8 showdown; 1,751 lineups):

| claim | contests | claimed hits | real hits | real / claimed (SE by contest) | Brier (flat) |
|---|---|---|---|---|---|
| cash | 11 | 580.4 | 417 | 0.72 (0.14) | 0.1858 (0.1901) |
| top 1% | 11 | 60.6 | 28 | 0.46 (0.16) | 0.0160 (0.0161) |
| top 0.1% | 5 | 4.3 | 1 | below the rule | |
| first or a share | 11 | 0.9 | 0 | below the rule | |
| outright first | 11 | 0.2 | 0 | below the rule | |

By format in that tier: showdown cash 280 of 430 claimed (0.65 +/- 0.13, 8 contests), top 1% 14 of 45 (0.31 +/-
0.08); classic cash 137 of 150 (0.91 +/- 0.42) and top 1% 14 of 15 (0.91 +/- 0.54) over 3 contests. EV: claimed
$200,059 back on $36,815 of paper fees (+443%); paid $17,662 (-52%), 0.088 +/- 0.021 of the claim -- most of a
claimed EV is first-place and top-0.1% money nobody reached, so that SE cannot see the tail. Expected against real
copies of the boards' own lineups (exact, from the exports): showdown 2.25x (under 50k entries, 2 contests) and 3.17x
(50-150k, 2); classic 1.94x (Thanksgiving, verified) and 2.66x (11-29). Committed counts include any entries of our
own (from away they cannot be separated; on the server they are taken out).

The judgement rule -- a claim is judged once the boards expected 10+ hits of it over 5+ contests -- was set in the
same commit as the first record, not before its numbers were seen; a change to it is a change to report as such.

## 6. The regression case and the formula

A lineup the LV @ CLE board printed (the top-1% list's #2 and every portfolio size: Jeanty captain; Gay, Raiders,
Watson, Mendoza, Concepcion), printed with 6.4 expected copies. Rebuilt from the served board by production's own
functions (`enumerate_showdown`, `field_weights`, `contest_capacity`): C = 47,058 (maximum entries), beta 0.44775
(bisected so the top lineup, projected 78.05, holds 0.2%), this lineup projected 72.05, so f = 0.002 x
exp(-0.44775 x 6.00) = 1.3623e-4 and C x f = 6.4109. The export holds 67 entries with that exact lineup: 0.1426%
of entries, 10.45x the model (ln 2.35). **The formula computes what it says** -- the expected number of identical
entries among all C entries if each were an independent draw from the softmax field. Two caveats on its meaning,
both small: C includes any entries we enter ourselves, and the universe is the board's 24 players while 1.40% of
real entries held another. The miss is the FIELD (a 0.2% top share taken from one 2021 contest; the real top build
held 683 = 1.45%), which `research/sd_field.py`'s registered test judges.

Found on the way: `dk_postgame.board_node` read any showdown board as pricing any contest, so the committed CIN @ WAS
postgame placed the Field General's lists in the Monday Night Showdown and said it had priced it. Fixed (the
board's own contest id must match; PG10), that postgame regenerated (no lists). The week-7 Millionaire's postgame
now says its board was built after lock.

## 7. The owner's REAL entries

On the PC, after each standings intake: `vigil-pc.cfg` `"dk_username"` (absent = skipped). The entries (lineup,
points, rank, tie group, DraftKings' split prize, entry fee, exact copies) go to the deep store's `dfs_mine` --
never the username, never git, never a kit, never a route a workflow pulls. The server attaches each board's claim
to any lineup it printed and sums real fees and winnings apart from every paper figure. Winnings are computed from
DraftKings' payout table at the entry's rank (the export carries no winnings column). No committed file says which
lineup anyone entered (guard LN10b).

## 8. Unproven / open

- Every committed snapshot is retro (the last pulled build, not proven to be the last before lock), and eleven of
  twelve rest on the PC's clock. The verified record is one contest; it grows with every contest from now on (the
  upload log and the recorder's staging are on the server's clock).
- At today's claim sizes a showdown board claims ~0.1 first places (or shares), so 10 claimed hits needs ~95
  showdowns; top 0.1% (~1 a board where it is printed) needs about another 5 contests.
- The summary-tier contests' top-1% hits are against a line one place deeper than the board's.
- Rebuild: `python3 -I research/dfs_learn_build.py <boards dir> --exports <dir> --details <json>` (the data branch
  fetched: it reads the first-pull times off `origin/sim-history`).

## 9. Beside the board's figures (display only)

The owner: "do not present a lineup as having high tournament expected value if its projected payout ignores
realistic duplication" and "display uncertainty and confidence intervals; do not imply more simulations make an
inaccurate model accurate". Nothing on a board changes; no figure is rescaled. On every tournament board table
(portfolio and lists, classic and showdown) a history row sits under the header, one cell under each claimed column
(top 1%, top 0.1%, first place, cash / win money, EV, copies). Each cell carries the VERIFIED tier's verdict over the
PC-clock tier's figure, and each claimed cell's title reads "board claims X; boards' <claim> claims (<format>) --
verified before lock: ...; on the PC's clock alone: ...". The words come from the record's own numbers on the server
(`dfs_learn.claim_notes`, added by `load_record`), so a guard holds them to the record (LD1). The record also freezes
and grades the portfolio's "any entry in the top 1%" claim (the largest portfolio only, one row a contest: its
smaller sizes are its prefixes) and splits EV and copies by format. EV is judged only once first place is, for that
format, because most of an EV claim is first-place money.

A lineup the board expects to share (2+ expected copies) shows "⚠ dup" beside its EV, the chalk too. The flag says
the EV already splits a tied prize among the board's own expected copies, while real copies of the boards' lineups
ran higher -- 2.3-3.2x on the 4 showdowns with exports (PC clock), 1.9x on the verified Thanksgiving classic, and
one LV @ CLE lineup 10.45x -- so a shared prize is likely smaller than shown. These copies figures come from the 6
contests with exports, not all 12. The fold "What these numbers mean" separates simulated (the board), historical
(the record, verified or PC clock) and real money (the REAL entries card). It explains calibration and the
judgement rule, and why more worlds do not fix a field model, citing `research/reports/cl_worlds.md` (160,000 worlds
instead of 40,000: top 1% +0.004 points, money +0.010 at 1.47 SE; a 1.2M field bought nothing; in-sample first
place and EV 2-4x high). It ends with the sample sizes. Guards LD1-LD5 (`tests/guards_auto_learn_display.py`).
