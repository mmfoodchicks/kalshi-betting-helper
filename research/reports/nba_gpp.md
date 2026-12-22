# NBA DFS for large-field tournaments: audit, four real fields, the 349.25 winner, and a registered test

2026-12-17. The owner: "Improve Vigil's NBA DFS optimizer for large-field GPP tournaments, rather than simply
maximizing projected mean points ... Use tonight's winning lineup (349.25 points) as a diagnostic case, not a target
to overfit ... Backtest improvements using strictly pre-lock data across historical slates, prevent data leakage, and
retain changes only if they demonstrate measurable out-of-sample improvement. Keep the existing mean optimizer
available."

**Bottom line.** No change to what the NBA DFS card builds: the mean optimizer is untouched and stays the default.
No out-of-sample improvement can be shown tonight, because Vigil never kept a pre-lock NBA projection with its joint
worlds (section 3). A tournament method was built (`nba_gpp.py`). A nightly pre-lock capture now freezes its two
entries beside the mean optimizer's two (`nba_gpp_capture.py`, on the PC). A test written before any capture is read
(`research/data/nba_gpp/prereg.json`) decides whether the method earns a place.

## 1. Audit: what Vigil already does, against the five asks

| The owner's ask | What exists | Gap |
|---|---|---|
| Injury-adjusted usage; production with specific teammates absent | `nba_dfs_proj` takes each player's rates from the Matchups engine with its measured teammates-out term (rung 6) applied. A player OUT gets zero minutes, and the 240-minute fill hands his minutes to the men who play, in proportion to their own draws. The injury watch (`nba_dfs_live`) re-reads ESPN every 5 minutes from 90 minutes before the night's first tip and recalculates on the PC. | The teammates-out term is a **generic** redistribution by role, measured league-wide. It is not each player's own history with a specific teammate absent ("with/without", WOWY). Its research gain is an upper bound (it read the box in research, ESPN's "Out" in production). Only absences of 3 games or fewer count. |
| Probabilistic rotations and minutes, blowouts | Each player plays with a fitted probability. His minutes are drawn from 20 measured nodes (actual / projected, which include blowouts, foul trouble and early exits). A shared game-script draw moves starters together against the bench. Overtime is simulated. | The script draw is a standard normal for **every** game: blowout risk does not grow with the point spread. OKC -15.5 and a pick'em sit their starters equally often. |
| Joint lineup upside from correlated outcomes | Every night's store holds 50,000 correlated worlds per player: a copula across a player's stats, his teammates and his opponents, plus the minutes coupling above. `portfolio_report` reads each built lineup's simulated spread. | The optimizer never **chooses** on the joint distribution. Its "ceiling" objective sums each player's own 90th percentile, and a sum of quantiles is not the lineup's quantile (`nba_dfs` says so). |
| Ownership, leverage, duplication, opposing field | `dk_standings_nba` summarizes the owner's exports (ownership, duplication, salary use). | **None** of it reaches a build: "there is no NBA field or ownership model yet" (`dk_standings_nba` docstring). |
| Two-entry portfolios with diversification | `nba_dfs.build(n=2)`: the best lineup, then the best remaining (one player different at least by default; `min_unique` and exposure caps on request). | Sequential, and judged by each lineup's own mean. Nothing asks whether the PAIR covers more of the outcomes that win. |

## 2. Four real fields (the owner's exports, 2026-12-11 to 12-16)

Summaries are committed under `research/data/dk_fields_nba/` (no handle; every contest has 1,000+ entries). The
exports themselves stay out of git. The "real optimum" is the best lineup DraftKings allowed on the actual points (an
exact search over the draft group's pool). Ownership sums are the sum of the eight players' DraftKings %Drafted.

| Contest | Slate | Entries | Winner | Top 0.1% | Top 1% | Real optimum | Winner / optimum |
|---|---|---|---|---|---|---|---|
| 198863468 Zone Special ($5) | 12-16, 12 games | 64,542 | 349.25 | 314.5 | 294.5 | 395.75 | 0.883 |
| 198821701 Shootaround ($20) | 12-15, 2 games | 17,647 | 290.0 | 280.0 | 267.5 | 297.0 | 0.976 |
| 198724525 Fadeaway ($18) | 12-12, 6 games | 11,154 | 334.5 | 316.0 | 301.75 | 375.0 | 0.892 |
| 198675109 Cup showdown ($20) | 12-11, SAS @ BOS | 20,588 | 243.75 (4 copies) | 238.75 | 235.0 | 243.75 | 1.000 |

| Contest | Ownership sum: field / top 1% / top 0.1% | Most players from one game: field / top 1% | Distinct lineups |
|---|---|---|---|
| 12-16 (12 games) | 114.9% / 103.6% / 101.6% | 2.40 / 2.35 | 60,410 of 64,458 |
| 12-15 (2 games) | 250.6% / 227.8% / 210.8% | 4.93 / 4.94 | 12,120 of 17,623 |
| 12-12 (6 games) | 159.3% / 163.8% / 152.4% | 3.11 / 2.83 | 10,552 of 11,149 |
| 12-11 (showdown) | 247.5% / 273.8% / 269.2% | 6 / 6 | 4,106 of 20,529 |

Read with care: four contests are anecdotes, not a fitted relationship.

- On two of the three classics, the top 0.1% was less owned than the field. On 12-12 the top 1% was slightly more
  owned. In the showdown the top was more owned.
- Large game stacks did not win more often than the field played them. On 12-16 the top 1% took 2.35 players from
  one game against the field's 2.40.
- On the two multi-game classics, winning took about 0.88-0.89 of the best possible lineup. The top 0.1% took
  0.79-0.84 of it. `nba_gpp.TOP_FRAC` (0.82) was set between those two values, before any test slate.
- The 12-16 export was downloaded while MIL @ HOU was still in the fourth quarter (DraftKings' time remaining was not
  0 for every entry). The winner's line was already final. **Corrected 2026-12-22** from the owner's final export, which
  replaced the committed summary: eight players' points moved (at most 3.5, none over 3.7% owned), so the top 0.1% and
  top 1% lines read 314.5 and 294.5 (they read 314.25 and 294.25) and the cash line 248.25 (248.0). The winner and the
  best possible lineup are unchanged. The ownership and stacking figures of the 12-16 row below the first table are
  still the first export's. The registered test does not read this contest.

## 3. Why there is no historical backtest

A strictly pre-lock backtest of an NBA tournament objective needs, for every past slate, Vigil's projection as it
stood before lock, with its joint worlds, plus the salaries and the outcomes. Vigil has none of the projection
history:

- The night's 50,000-world store (`nbadfs_<date>`) is swept a day after it is written, on the server and on the PC.
- The pre-lock freeze (`nba_prelock`, since 2026-12-16) keeps per-player summaries without the joint worlds, on the
  server only.
- DraftKings' archived pools still answer, but their injury status is cleared after the games. Every row read
  "None" on all four draft groups. The season averages they carry (FPPG) are each pool's snapshot from when it was
  posted: Stephon Castle reads 37.8 in both the 12-15 and 12-16 pools despite his 56-point game on 12-15.
- Rebuilding the projections from historical box scores would need a bulk ESPN download, which the owner has not
  approved (2026-12-16). It would also put leakage back in: a late scratch looks "known" in a box score.

So the test is prospective (section 6). The four exports serve as diagnostics only. A dry run of the method on them
with stand-in projections (DraftKings' own averages and a crude correlated generator) checked the mechanics, and
showed exactly why stand-ins are not evidence: they cannot see injuries, so they picked players who were ruled out
that night.

## 4. The 349.25 winner (12-16, contest 198863468): which picks had a pre-lock signal

| Slot | Player | Team | Salary | Owned | DK average | Actual |
|---|---|---|---|---|---|---|
| PG | Mike Conley | BOS | $3,400 | 0.2% | 12.3 | 31.5 |
| SG | Baylor Scheierman | BOS | $4,400 | 15.0% | 17.2 | 27.25 |
| SF | Jayson Tatum | BOS | $10,000 | 19.9% | 49.4 | 56.75 |
| PF | Anthony Davis | WAS | $9,100 | 3.0% | 47.6 | 64.25 |
| C | Neemias Queta | BOS | $5,400 | 2.7% | 24.6 | 53.75 |
| G | Cam Spencer | MEM | $6,600 | 20.8% | 28.3 | 49.5 |
| F | Aday Mara | OKC | $6,000 | 26.9% | 26.9 | 47.0 |
| UTIL | Derik Queen | NOP | $5,100 | 10.1% | 27.7 | 19.25 |

Salary $50,000; ownership sum 98.5% (the field's average 114.9%); five players from WAS @ BOS (1.1% of the field
played exactly five from one game). One entry held it.

- **Boston's depleted rotation (the core).** ESPN listed three Boston players OUT: Paul George (knee), Derrick White
  (rest) and Payton Pritchard (personal). Tatum played 40 minutes, Queta started (28), Scheierman 30 and Conley 28.
  The field priced it unevenly:
  - George was 0.35% owned and White 0.0%: the field knew those two absences early.
  - Scheierman was 15.0% owned and Queta 2.7%.
  - Pritchard was still **43.9%** owned (all slots) and scored 0, while Conley was 0.2%.

  So Pritchard's absence reached the field late. Whether it was public before lock cannot be read from the archive:
  DraftKings clears the statuses, and ESPN's game summary does not say when a status was posted. WAS @ BOS was the
  slate's first tip, so nobody could late-swap after lock. **The signal is redistributed minutes after
  absences**, which Vigil's engine models (rung 6 and the 240-minute fill). The fill reacts only to what ESPN had
  posted when the injury watch last read it.
- **A low-owned star in the same game.** Anthony Davis ($9,100, 3.0%) scored 64.25. WAS @ BOS was BOS -9.5 with a
  215.5 total, not a high-total game, but it ended 119-114 and the starters played full minutes. A five-man
  correlated stack paid off because the game stayed close. A world-optimal method finds exactly that: worlds where the
  script and the minutes broke the same way. A sum of means never does.
- **The field's injury values.** Cam Spencer (MEM without Ty Jerome, Quinten Post, Karim Lopez and Cameron Boozer:
  32 minutes) and Aday Mara (OKC without Isaiah Hartenstein, Jalen Williams, Thomas Sorber and Cason Wallace: 31
  minutes as a starter) were 20.8% and 26.9% owned. The field saw these; they were not leverage.
- **The miss.** Derik Queen (10.1%) scored 19.25.

What Vigil itself projected that night cannot be checked here: the store is swept. If the pre-lock freeze was
already running that night (it shipped on 12-16), it kept the per-player summaries on the server. The owner can then
read them on the NBA page's contest card: load this contest's export on the PC, and the "original projection" column
shows each player's frozen pre-lock figure, or "no frozen projection". From tonight on,
the capture (section 5) keeps the whole record.

## 5. What was built (none of it changes a build)

- **`nba_gpp.py` (`nba-gpp-1`)**, PC and research only. The method:
  - **Candidates:** in 2,000 simulated worlds, the best lineup DraftKings allows, found by the builder's own exact
    search (0.026 s a world on the 12-game pool). Tonight's mean-optimal lineup is added as a candidate.
  - **Targets:** 4,000 other worlds; in each, the target is 0.82 x that world's own best lineup.
  - **Selection:** the first entry is the candidate that reaches the target most often. The second is the candidate
    that adds the most worlds where neither reached it, sharing at most 4 players with the first.
  - **Reported beside the pair:** each player's share of the best lineups (`opt_share`). The NFL boards found the
    public drafts like an optimizer, so this is captured as the candidate ownership signal for the exports to judge.
    No ownership or duplication figure is applied: the four exports cannot fit one that Vigil's own pre-lock
    projection would feed.
  - **Limits:** classic slates of 4+ games only.
  - **Speed:** about 3 minutes in this sandbox at the registered settings.
- **`nba_gpp_capture.py`**, run from the PC's boards pass (`pc_worker._task_nba_gpp_capture`, before the boards build;
  `"nba_gpp_capture": false` stops it).
  - **When:** 25 to 4 minutes before the night's main classic slate locks, once per draft group.
  - **What it freezes:** the pool, the projection exactly as the builder reads it, the mean optimizer's two-entry build
    and nba-gpp-1's two entries.
  - **Never after lock:** nothing is taken at or after the lock, and a computation that ends after the lock is marked
    refused.
  - **Grading, with no new ESPN read:** off the season book that the Matchups engine's nightly job already keeps
    (`nba_matchup_data.load_state`).
    - A record is graded only when EVERY game of its slate is in the book; 72 h after lock it is written
      ungradable.
    - Players are matched by team and name, with a unique last name within the team as the fallback.
    - A player who was listed but did not play scores 0. One the box does not hold is UNMATCHED, never 0; a lineup
      holding him cannot be scored, and the slate leaves the test.
    - The grade carries every matched player's points.
  - **Upload:** both the capture and its grade go to `/api/pc/nba/gpp_capture`, one file a night on the server,
    re-posted each pass until the server has it. The server keeps the FIRST arrival: a later post adds the grade
    once and cannot change the arms. It stamps its own clock against the lock (`server_pre_lock`).
  - **Kept off the public branch** (the owner, 2026-12-17, before any capture): each night's record holds Vigil's
    two default lineups, so it never goes to sim-history. The error-log workflow pulls only the nightly list (date,
    stamps, graded yes/no) to `errors/nba-gpp-list-latest.json`. A night's record (`?key=`) and the whole set
    (`?all=1`, a download) are owner only: the automation token is refused on its presence (guard NG8).
  - **At the read:** the owner downloads the set from the Research tab ("download the records" on this test)
    and sends the file; `python3 research/nba_gpp_read.py <file>` loads it as it is. Two pinned files still name
    the old path -- the read script's docstring and `nba_gpp_capture.py`'s module docstring ("pulled by the
    error-log workflow") -- and were not edited; this section supersedes both.
  - **If the server's copy is lost** (Fable's review, 2026-12-17): sim-history no longer holds the records, so a
    lost Render disk would leave two partial copies. The PC keeps every record it posted (the last 400 nights,
    `pc-simcache/nba-gpp-captures/`, gitignored), and the published nightly list keeps the server's own stamps
    (`server_ts`, `server_pre_lock`) in git history. Rebuilding a record from the two is a recovery, not the
    registered source: the read would say so and name each slate rebuilt. The owner downloading `?all=1` now and
    then keeps a true copy.
  - **Light on DraftKings:** the lobby is read only from 11:00 to 23:59 Eastern, never all night.
  - **Never empty:** a capture whose arm holds fewer than two lineups (every player held for a confirmation when the
    board's injury read is stale) is not written. It is retried at the next pass inside the window.
- Guards `tests/guards_auto_nba_gpp.py` NG1-NG8 (NG2c: the same answer in two processes). Fifteen deliberate breaks of the code were all caught by checks
  other than the file pins.
- **Fable's review (before any capture existed) and the fixes:**
  - A night would have been graded while its late games were still being played. Grading now waits for every game.
  - A name mismatch scored 0. It is now unmatched, and the slate leaves the test.
  - The read did not enforce its own schedule; now it does.
  - Pritchard's ownership was misquoted as 20.6%, his SG-slot share alone. It is 43.9% across all slots.
  - The grade could not be audited. It now carries per-player points, and the read recomputes from them.
  - An arm scored on one lineup is excluded.
  - The method has a deadline, the lock.
  - An unsent record is re-posted.
  - The lobby is read only in its hours.
  - The server keeps one file a night, and its size cap reads the body itself.
  - The registration was amended and the files re-pinned the same day, before any capture.

## 6. The registered test (`research/data/nba_gpp/prereg.json`)

Written before any capture exists, and pinned. `nba_gpp.py`, `nba_gpp_capture.py` and `research/nba_gpp_read.py`
are hashed and must not be edited before the read (guard NG7).

- **Population:** one record a night that reached the server before lock, was not refused or ungradable, was
  graded with every game present, has 95%+ of its pool matched by team and name, has all four lineups fully scored,
  and has a proven real optimum.
- **Recomputed at the read:** every figure comes from the first-arrival record and the grade's per-player points,
  never from the grade's own summary.
- **The arms read the same projection:** both use the PC builder's projection through the same availability gate.
  The tab's live overlay and your confirmations live on the server, so the mean arm is not exactly your own build.
  GPP candidates use only players with simulated worlds.
- **Primary measure:** per slate, the better of each arm's two lineups on the real points, as a share of the real
  optimum. The difference is GPP minus mean, paired by slate. PASS needs a mean difference of 2 SE or more.
- **Secondary measure (must not fail):** how often the better entry reaches 0.82 x the optimum; GPP minus mean no
  lower than minus one SE.
- **Descriptive only:** the rank and paper payout in the owner's exports where a captured slate has one.
- **Schedule:** read ONCE at 30 eligible slates, not before 2027-01-20. If 30 are not reached by 2027-03-15, read
  then with 20 or more, else the result is "insufficient". The script refuses an earlier full read.
  `--counts-only` may be run at any time; it prints no outcome.
- **Decision:**
  - PASS: nba-gpp-1 becomes a selectable tournament objective on the NBA DFS card, labelled with the test's figures,
    never the default.
  - Otherwise it stays research. Nothing is tuned on these slates and re-read; a revised method is a new
    registration on slates captured after it.
- **Power:** unknown, since no development slate carries Vigil's own worlds. A NOT PASSED is insufficient evidence,
  not proof the method fails.

## 7. Open items, each needing data or the owner's call

1. **Player-specific with/without history (WOWY)** against the engine's generic teammates-out term. The test needs
   the season's play-by-play book, which only the PC holds. The question is the held-out log loss of minutes and
   usage for the players next to an absence, the Conley case.
2. **Blowout risk that grows with the spread** (the script draw's scale or shift by |spread|). This is a change to
   the projection's minutes model, so it needs its own registered test on new games, with the spread captured
   pre-game.
3. **Ownership, duplication and a simulated field.** These need Vigil's pre-lock projection beside the real ownership
   for the same slate, so they need the captures above plus the owner's exports. `opt_share` is captured for exactly
   that. A field model is fitted on the first exported captures and tested on later ones, by a rule written first.
4. **Late news on the first game.** Pritchard's 43.9% at 0 points is a late-scratch cost no optimizer can remove once
   the first game locks. The injury watch already reads every 5 minutes from T-90. Whether ESPN carried the news
   before lock is checkable only going forward, from the watch's own change log.
