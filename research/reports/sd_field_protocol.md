# Showdown opponent field: the prospective protocol (registered 2026-12-02 UTC)

Registered by the commit that adds this file and `research/data/sd_field/prereg.json` (this file's sha256, the
module's sha256, the frozen candidates, the criteria). After that commit this file is never edited: a change is
a new protocol with a new name. A guard (`tests/guards_auto_sd_field.py`, SF1-SF5) fails if the file, the
constants or the criteria drift from the registration, and the read refuses to run when they do.

Why it exists: `research/reports/sd_field.md`. The owner approved a pre-registered test of the showdown field on
2026-11-30, after the Sunday-night LV @ CLE field (contest 198214967) was laid beside its board: 90.4% of entries
shared a lineup with another entry, the most-copied build had 683 copies, and the board expected a fraction of
the real copies of the builds the public piled into. Every showdown read so far is DEVELOPMENT data and can
validate nothing; everything below is judged on contests that had not locked when this was registered.

## 1. The test contests

- **Which.** NFL showdowns (DraftKings' showdown type, one game) whose largest tournament has a prize pool of
  $1,000,000 or more, locking AFTER the registration commit's author time. One contest a slate: the one with
  the largest prize pool that the served board priced (`board["contest"]["id"]`).
- **How many.** The FIRST EIGHT such contests, in the calendar's order of lock, that have both inputs of
  section 5. A slate missing an input is skipped and recorded as skipped with the reason, in
  `research/reports/sd_field.md`; it is not replaced by choice. No contest is chosen after its result is known.
  The owner is asked for the export of EVERY such contest; an export that never arrives is a skip, recorded.
- **Not the development contests.** 196786588, 196786690, 197912905, 198005475, 198130093, 198150093,
  198174394, 198214967, 198215064 (`sd_field.DEVELOPMENT`) are refused by the read.
- **Once.** `python3 -m research.sd_field read --contest CID --board PATH` writes
  `research/data/sd_field/read_<CID>.json` and refuses to run again for that contest. It refuses a development
  contest, a tree whose module or protocol differs from the registration, a board that is a player picker's or
  another slate's, a board built at or after the contest's start, and a summary that is not a FINAL export's.
- **A verdict needs all eight.** Fewer are reported as what they are. If the 2026 season ends (the Super Bowl)
  with fewer than eight, the test is INCOMPLETE: no claim passes, and the reads stand as descriptive.

## 2. The fields compared (each a probability over the served board's own universe; no board changes)

The universe is the board's: `dfs_tourney.enumerate_showdown` on the served board's `players` (the players it
projected plus its field extras), 1 captain + 5 flex, $50,000, both teams. Its `lineups_legal` must rebuild.

| | What it is |
|---|---|
| F0 | The served field, rebuilt exactly (`dfs_tourney.field_weights`): softmax of projected points, the most popular lineup at 0.2%. Its beta must equal the board's stamped beta. This is "production" in every criterion. |
| **S1 (PRIMARY)** | A mixture: 70% an OPTIMIZER CLUSTER (softmax of projection minus 0.9 per $1,000 left, its own top lineup at 1.0% of the cluster) + 30% THE REST (F0's log-weights minus 0.6 x ($1,000s left)^2, then per-player captain and flex pulls fitted in 30 proportional-fitting passes so that the WHOLE field's ownership sits at 0.5 x the board's best-lineup share (`opt_cpt_pct`, `opt_flex_pct`) + 0.5 x F0's own ownership). |
| S2 (secondary) | One field: softmax of projection minus 1.2 per $1,000 left, its most popular lineup at 0.6%. The "turn the knob up" answer. |

Frozen (`research/sd_field.FROZEN`, equal to `prereg.json`'s): mix 0.7, cluster_top_share 0.01, cluster_sal_left
0.9, rest_sal_quad 0.6, steer 0.5, ipf_passes 30, own_floor_pct 0.02, top_share 0.006, sal_left 1.2, beta_iters
40, top_k 200. Chosen in sample on five development contests from a few dozen cells walked by hand
(`sd_field.md` section 3): expect the development figures to shrink.

Why S1 is a mixture, stated so nobody rediscovers it: projection and salary are sums over a lineup's players, so
any ONE field of the form exp(beta x projection + c x salary + per-player pulls) is fixed entirely by its
ownership. Steering one onto the flatter, truer ownership removes the concentration the knob put in (guard
SF2b). The real fields are flatter per player and more concentrated per lineup than any such field.

The candidates read from the board ONLY each player's name, team, salary, captain salary, projection and
best-lineup shares. They read nothing from the contest being tested.

## 3. The measures (`sd_field.measures`; the real side is the committed SUMMARY, never an export)

- **Collision ratio.** Sum of f^2 over the universe (the chance two independent entries of the field hold the
  same lineup; the board's own `field_duplication` basis) divided by the real field's distinct-entry pair
  collision (`dk_standings.summarize`'s `distinct_pair_collision`).
- **Captain MAE, flex MAE.** Mean |model - real| in percentage points over the UNION of the board's players and
  the summary's listed players (its 40 most owned). A real player the universe cannot hold counts with a model
  share of 0; a board player the summary does not list counts with a real share of 0. Flex = any slot minus
  captain.
- **The public's 20 most-copied builds** (the summary's `most_copied`; a lineup is its captain plus the set of
  five flex). COVERED = among the field's 200 most probable lineups; a build the universe cannot hold is a
  miss. EXPECTED COPIES = entries with a lineup x the lineup's field weight; the median of expected / real
  copies over the 20, an absent build counting 0.

## 4. The criteria (chosen before any test contest; `sd_field.CRITERIA`, `verdict`, `test_verdict`)

On EACH contest, for each field, with F0 beside it:

- **P1 concentration.** The collision ratio within a factor 2 of real: 0.5 <= ratio <= 2.0.
- **P2 the builds the public piles into.** At least 10 of the real 20 most-copied builds covered, AND the
  median expected / real copies in [0.5, 2.0].
- **P3 ownership.** Captain MAE at least 0.12 points BELOW F0's AND flex MAE at least 0.25 points below F0's
  (each about half the mean development gain).

A criterion PASSES THE TEST when it holds on at least 6 of the 8 contests.

- **"Showdown field calibrated"** = P1, P2 and P3 all pass the test, for S1.
- **"Concentration and ownership improved"** = P1 and P3 pass the test, for S1. A smaller claim.

Said in advance: on the development contests S1 held P1 on 7 of 9, P3 on 7 of 9 and **P2 on 1 of 7** (its
median expected / real copies ran 0.20-0.55: the public's top builds still get a quarter to a half of their
real copies). **P2 is EXPECTED TO FAIL.** That is the registered expectation, not an excuse: if it fails the
showdown field is not calibrated, and `field_duplication`, expected copies and every showdown dollar figure
stay experimental. F0 held none of the three on any development contest. S2 is reported beside S1 by the same
three; it decides nothing.

Also reported, deciding nothing: each field's salary mean against the real, its most popular lineup's expected
copies against the real most-copied build's, the geometric mean of expected / real copies, and how many of the
20 the universe cannot hold.

## 5. What must exist, and where it is kept

| Input | Kept by | When it is fixed |
|---|---|---|
| The served board (its `players`: projection, salary, captain salary, team, best-lineup shares; its beta and `lineups_legal`) | the PC's tournament build, exported as `errors/tourney-<dg>.json` on the data branch: the LAST automatic (not picked) build before lock | before the contest's start (`built_ts` < the start; the read refuses otherwise) |
| The real field | the owner's FINAL standings export, summarized by `dk_standings` (`final` in the index); only the summary is committed, `research/data/dk_fields/dk_field_<cid>.json` | after the contest |

The read stamps both files' sha256. Beside them, as provenance and read by no candidate: the PC's showdown
capture of the slate (`sd_capture.py`: every input of a seeded rebuild, replayed exactly offline) where one
exists, by its summary on `errors/sd-captures-latest.json`. The capture is why a served board's inputs can be
rebuilt later; the board is what the public's field is compared with, because it is the field we actually
served. A slate with a board and no capture still counts; a slate with a capture and no served board does not.

One limit, stated so nobody finds it later: the summary keeps the 40 most-owned players and the 20
most-copied builds, so ownership is judged on those 40 (plus the board's own) and the copies on those 20. A
summary made before 2026-11-26 has no `most_copied`; every summary made since has.

## 6. What a result permits

Nothing here changes a board. A pass of "concentration and ownership improved" is evidence that a
two-component field is as concentrated as the public's and closer in ownership on eight more showdowns;
whether production's showdown field changes is the owner's decision, and a change to `dfs_tourney` is its own
tested change (the board's EV and money figures would have to be re-read under the new field first). A pass of
"showdown field calibrated" would be the first calibrated showdown field; it is not expected. A fail of
either is a result, is committed as it falls, and the frozen candidates are not re-tuned on the test contests:
a new candidate is a new protocol on newer contests.
