# NFL data freshness audit (2026-12-02)

The owner saw stale Dallas and Seattle records and doubted the date conversions. This is every NFL surface's
source, cache lifetime and clock, what was wrong, and what changed. Times for the owner are Mountain time (MST in
December, UTC-7); the log is UTC. Guards: `tests/guards_auto_nfl_freshness.py` (NF1-NF8, 20 checks).

## 1. DAL and SEA, reproduced against ESPN (public API, read 2026-12-02 18:07 UTC)

| Source | DAL | SEA | Where it reaches a screen |
|---|---|---|---|
| ESPN standings `?season=2026` (truth) | 5-7 (PF 375, PA 351) | 6-5 (PF 240, PA 195) | nowhere before this change |
| ESPN standings `?season=2025` | 7-9-1 | 14-3 | `/api/nfl/week` fallback board, via `nfl_live._build_board` (it printed `rt_season = season - 1`) |
| What the fallback card printed | `7-9` (tie dropped) | `14-3` | `static/app.js` `nflGameCard` |
| ESPN week-13 scoreboard records | 5-7 (DAL @ SEA, Mon 2026-12-07 6:15 PM MT) | 6-5 | consistent with standings |

Cause: `nfl_live.board()` deliberately rates teams on the last completed season, and the same `rt` table fed the
card's `home_rec` / `away_rec`. The drive-engine slate cards print no record at all. So the stale record was the
fallback week board, and nothing labelled it. (The standings and the schedule agree for 2026: this is not an ESPN
inconsistency.)

## 2. Surface by surface

| Surface | Source | Lifetime (before -> after) | Finding | Fix |
|---|---|---|---|---|
| Fallback week board records | `team_ratings(season-1)` | 6 h | last season's record, ties dropped, unlabelled | current-season record (`rec`, ties kept), last season's beside it as `*_rec_prev`, `rec_season`, `built_at` |
| `team_ratings` (standings) | ESPN `/standings?season=` | 6 h all year -> 30 min Sep-Jan | Monday night's result reached Tuesday up to 6 h late; no season type named (CLAUDE.md: ESPN's bare standings has served the preseason until opening night on the NBA/NHL) | URL names `seasontype=2`; a payload whose `seasonType` is not 2 is refused and ledgered `NFL-standings-type`. Measured: `seasontype=1` returns the exhibition table (16 teams a group) |
| Schedule (`nfl_live.schedule`) -> slate `state`, "Watch" button, `started`, `current_week`, viewer `upcoming` | ESPN scoreboard | flat 1 h | a finished game read `pre` for up to 90 min (1 h cache + the board's own 30 min rebuild + PC grace) | lifetime read off the games (`sched_ttl`): 60 s in play or after an unanswered kickoff, 2 min within 2 h of one, 10 min while results land, 12 h when all final, 1 h quiet |
| Slate payload | `nfl_game_sim.board` (30 min TTL, PC copy up to its grace) | -- | `state`, score, records only as new as the build | `nfl_live.overlay` on the route: state, status detail, score, date, byes and current records from the caches, **never a fetch on the request path**; a stale cache is refreshed in a background thread |
| Futures board (deep) record column | nightly deep run's schedule store | up to ~26 h | record was the run's, so Monday night's final was missing all Tuesday | rows carry ESPN standings' W-L-T (ties included); `sim_behind` names the clubs the simulation predates; "records: ESPN standings Sun 6:12 PM MT" and an amber note on the page |
| Futures board (fast / drive sim) | `nfl_season._week_games` | 6 h, **failures cached 6 h** (`racing._cached` stores a `None`) | one ESPN blip left a week of finals out of `played`; a tie scored as a road win and a home loss, losses counted `games - wins` | own cache with `sched_ttl`; a failed fetch is never cached and the last good copy is served; `tie` is a result (`_banked`, `run_season`, `ties` on the row); the fetch's failure is ledgered `NFLSE-week` (it was a bare `except: return None`) |
| `nfl_season.team_detail` | same | -- | "played" = any week in which ANY game was final: on a Thursday the week counted for all 32 teams | played = this team's own finished weeks |
| Bye weeks | none displayed; `nfl_schedule` (unused) | -- | the scoreboard's `week.teamsOnBye` (week 13: IND, LV, NYJ, BAL) was dropped | kept beside the schedule and shown ("on bye: ...") |
| Calendar year as season | `nfl_schedule.schedule`, `nfl_deep_season.run_deep` default | -- | `today_et().year` in January/February is the wrong season (callers in production pass the right one, so latent) | NFL-season rule (`month >= 3`) |
| Kalshi-derived schedule fallback | `_kalshi_schedule` | -- | a ticker's date was stamped `T23:00Z` (4 PM MT) as if it were a kickoff | `date_approx`; the page prints the day only, "(day only)" |
| Player team assignments | Sleeper rows per week (`team_detail`) | 6 h stats / 24 h projections | per-week team on each row, so a traded player's remaining weeks follow the new team; `real` (past weeks) stays with the team he played for. No trade lag found beyond Sleeper's own | none; described |
| Game completion in the record (`nfl_track`) | board `state` | -- | the pre-game gate reads the board's state; with the schedule lifetime now at most 2 min near a kickoff the state at build is accurate. A kickoff-time backstop was tried and **reverted**: the tick reads boards up to 3 h old whose prices are legitimately pre-game as of their build, and the existing guard files a past-dated pre game | schedule freshness is the root fix |

## 3. Dates and the Mountain-time display

Server side was already sound: `nfl_game_sim._et_day` converts the UTC kickoff to an ET calendar day before
comparing with today's ET date (the 2026-10-20 bug), `clock.mt_date` exists, and the viewer already stamps MT
(`nflview.js _nvMT`). The wrong clocks were in the page:

* `static/app.js` printed `(g.date).slice(0, 10)` -- the UTC date -- on the NFL slate and fallback cards and the
  college cards. With real week-13 data (ESPN, UTC -> what was printed -> truth):
  * KC @ LAR `2026-12-04T01:15Z` -> "2026-12-04" -> Thu Dec 3, 6:15 PM MT (8:15 PM ET)
  * HOU @ PIT `2026-12-07T01:20Z` -> "2026-12-07" -> **Sun Dec 6**, 6:20 PM MT
  * DAL @ SEA `2026-12-08T01:15Z` -> "2026-12-08" -> Mon Dec 7, 6:15 PM MT
* NBA and NHL cards printed `HH:MMZ` (UTC clock); the NFL and college combo-maker grids formatted in the
  viewer's device zone.

All now go through `mtWhen` / `fmtStartTime` (`timeZone: "America/Denver"`), checked in node on a UTC host (NF6).
Every board's header now says "kickoffs in Mountain time".

## 4. "Last updated" in Mountain time

NFL slate and fallback week board: "updated: simulated Sun 6:12 PM MT · schedule & scores ... · records ..."
(`nflAsofLine`); futures board: "records: ESPN standings ..."; the viewer already had its build stamp. Not added
(out of this task's NFL scope, listed so nobody assumes): DFS tab, Matchups, Pick 6 lists (their own stamps were not
audited), and `nfl_track`'s record table.

## 5. Not changed, deliberately

* `nfl_track` game ids (`<UTC date>_AWAY@HOME`) are identifiers, not displays; rekeying would orphan the ledger.
* `week_teams` (`nfl_data`) keeps its 1 h cache, so the DFS/slate pairing can lag the schedule by up to an hour
  for a flexed game (the overlay corrects the date and state shown). `nfl_game_sim.py` and `nfl_data.py` are
  stamped by `research/nfl_dfs_engine_eval.ENGINE_SOURCES`; neither was edited.
* Postseason: all NFL boards are weeks 1-18; after week 18 `current_week` stays on 18 and nothing shows
  playoff games or records. The deep store's postseason fetch (`season_records(postseason=True)`) is the only part.
* The deep run's own record (it plays the schedule it fetched) is untouched; it is labelled, not rewritten.

## 6. What I could not verify

* The live app's served payloads (the app was not called). Cache behaviour is verified by replaying ESPN's real
  responses and by stubbed fetchers in the guards, not on Render.
* The age of the deployed deep run, so the real size of the futures-board gap is the design's (<= ~26 h), not measured.
* The Kalshi ticker date's timezone (the fallback is now day-only either way).
* Browser rendering beyond node evaluation of the helpers and `node --check static/app.js`.
* The full `tests/combo_audit_guards.py` was not run (shared box); the targeted files `guards_accuracy`,
  `guards_ui`, `guards_auto_c3`, `guards_auto_deep_anchor`, `guards_auto_pick6`, `guards_auto_pick6_leans`,
  `guards_auto_eligibility` pass.
