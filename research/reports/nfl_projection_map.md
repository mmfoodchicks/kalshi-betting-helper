# NFL projection map: which model each screen reads, and where two screens can differ for one player

2026-12-02. The owner's section 16 (unified data architecture and projection transparency), NFL side; the NBA side is
`research/reports/nba_projection_audit.md`. Code at this commit; guards `tests/guards_auto_nfl_projection.py` (NJ1-NJ6).
Nothing here moves a model number, and no pinned file changed. Where a statement is a measured figure it is quoted from
the report or constant named beside it; where it is read from the code the function is named; section 5 lists what was
not verified.

## 0. Answers

1. **There are two Sleeper readers, and they give one player two different numbers by design.** The slate (`/api/nfl/slate`),
   the combo maker and Best Bets read Sleeper through `nfl_data` and then pin each line to Sleeper x a measured bias
   (`nfl_game_sim._PROJ_BIAS`). The week board (`/api/nfl/sim`, so Best ball and the Pick 6 list), the lineup sheet and the
   tournament boards read it through `nfl_dfs_sim.weekly_games`, which re-splits targets and carries 0.7 Sleeper + 0.3
   recent usage (`nfl_usage`) from week 7, and carries no bias trim. A running back's rushing yards are Sleeper x 0.922 on
   the slate and Sleeper's (re-split) on the week board: -7.8% on one screen against the other, for one player, in one
   week. Neither is wrong; the screens did not say which they were. They now do (section 3).
2. **No adjustment is applied twice.** Each candidate was read to its call site (section 4). The closest cases are the
   slate's opponent-defence factor on top of Sleeper's already-matchup-adjusted lines, which is deliberately only the
   RESIDUAL exponent (0.225 of a measured 0.349, `nfl_game_sim._DEF_EXP`), and the usage re-split followed by the matchup
   hook, which today moves nothing (no matchup term earned weight; `nfl_matchup.apply`).
3. **One identity defect, in a pinned file, display only.** `nfl_dfs_sim._build_board` looks the Best-ball ADP up by the raw
   lowercased name (`adp.get(p["name"].lower())`) while `nfl_adp.consensus()` is keyed by `nfl_adp._norm`. Every name with a
   Jr., a III, a hyphen, an apostrophe or a period misses: "Marvin Harrison Jr.", "Brian Thomas Jr.", "Michael Pittman Jr.",
   "Kenneth Walker III", "Amon-Ra St. Brown", "D.J. Moore", "Ja'Marr Chase". The `#rank` chip on Best ball is blank for them.
   The exact change is in section 4.1; it needs the owner (pinned file). Guard NJ2d pins the line as it is.
4. **Every NFL payload now names its model.** `projection_meta` on the slate, the combo maker and Best Bets, the week board
   (Sim, Best ball, Pick 6 list), the Pick 6 quote, the lineup sheet, the tournament boards, the viewer, NFL Matchups, the
   props-log export, the NFL opportunity screen and the week-ratings board; each screen draws one line:
   `Projection: <model> · data <time MT> · <validation>`.

## 1. The surfaces

`refresh` is the cache that decides how old a figure on screen can be. `data` is when the inputs were read.

| surface | route -> code | model and data | refresh | meta surface |
|---|---|---|---|---|
| NFL week slate (game cards, props, default parlay) | `/api/nfl/slate` -> `nfl_game_sim.board` | drive-level Monte Carlo on Sleeper lines via `nfl_data`; Kalshi's spread, total and player ladders set the level where the game is listed; deep engine blended into the headline at 0.30 | `_BOARD_TTL` 1,800 s, shared on disk, PC first | `slate` |
| Combo maker / Best Bets | `/api/nfl/parlay`, `/api/nfl/presets` -> `nfl_game_sim.build_parlay`, `nfl_presets` | the slate's legs, priced at Kalshi's asks; a same-game stack costed at asks x correlation; game legs lean on the market (Spread 0.3, Total 0.2) | per click / the presets tick | `combo` |
| Week board: Sim, Best ball, **Pick 6 list** | `/api/nfl/sim` -> `nfl_dfs_sim.board` | Sleeper's weekly lines (usage re-split from week 7) -> correlated per-game sim, continuous; means pinned to Sleeper | `_BOARD_TTL` 1,800 s; the week's Sleeper read cached 1 h | `week_board` |
| Pick 6 quote / ledger / any line | `/api/pick6/quote`, `pick6_ledger` | the week board's histograms (`nfl_sim_dists_*`, PC-built) at the owner's exact line; the ledger stores `model_kind` | per request | `pick6` |
| Lineup sheet | `/api/simulate/dfs` -> `nfl_dfs.build` | `nfl_dfs_sim.player_pool` (legacy-discrete, Sleeper-pinned) + depth gate + the look-back correction (classic only) | built when Run is pressed | `dfs_sheet` |
| Tournament boards | `/api/dfs/tourney` (PC-built) | `dfs_tourney`, engine model: every world one deep-engine game, box dealt by Sleeper usage | built on the PC; scheduled windows or a Build | `tourney` |
| Game viewer | `/api/nfl/viewer` -> `nfl_viewer.serve` | 5,000 deep-engine games on the board's own profiles; names drawn after the game from Sleeper's week | piece rebuilt at 12 h (PC), refused 4 h after kickoff | `viewer` |
| NFL Matchups | `/api/matchups?sport=nfl` -> `matchups.board`, `nfl_matchup` | nflverse play-by-play + Sleeper's frozen line + Kalshi's ladders; only a game-script passing-TD term ships | `TTL` 900 s | `matchups` |
| Props log | `/api/nfl/props_log` -> `nfl_props_log.export` | a recorder: Kalshi's ladders and Sleeper's (and ESPN's) projections, frozen five minutes before kickoff; no model | every 30 minutes | `props_log` |
| Injury opportunity (NFL) | `/api/opportunity?sport=nfl` -> `opportunity.nfl` | a screen: Sleeper's raw projected share against his own trailing share; no new number | 15 minutes a worker | `opportunity` |
| Week ratings board (fallback) | `/api/nfl/week` -> `nfl_live.board` | team ratings and records; the slate's fallback | live overlay per request | `week_ratings` |

Not stamped: the futures and season boards (`/api/nfl/futures`, the deep season job) and the track record. They show team
and season probabilities, carry their own build stamps, and are not a player or game projection of the week.

## 2. Adjustments, by surface

`yes` applied, `no` not applied, `-` not applicable. Read from the code at this commit.

| adjustment | slate / combo | week board / Pick 6 | sheet | tournament | viewer | Matchups |
|---|---|---|---|---|---|---|
| Sleeper's line as the level | x bias per stat (`_PROJ_BIAS`: pass 1.011, rush 0.922, rec yds 0.986, rec 1.025) | yes, unscaled | yes | yes (deal by usage) | profiles from Sleeper | frozen line is the level |
| recent-usage re-split (0.7 / 0.3) | **no** (`nfl_data` never imports `nfl_usage`) | yes, from week 7 | yes | yes | n/a | no |
| matchup hook (`nfl_matchup.apply`) | no | yes, moves nothing today | yes | yes | no | the engine itself |
| opponent defence | residual exponent 0.225, clamped 0.88-1.14 | no | no | the engine's own | the engine's own | the engine's own |
| TD / FG trims | `_TD_CAL` 0.992, `_FG_CAL` 1.073 (in-season) | no | no | no | no | no |
| Kalshi's ladders as the level | yes where the game is listed | no | no | no | anchor to win totals (staged fix) | priced against |
| calibration (`calibrate.apply("nfl")`) | on the win probability | no | no | no | no | `mx_record` tuning where earned |
| deep engine blend | 0.30 in the headline | no | no | the worlds are the engine's | the engine | no |
| availability (doubtful players) | legs removed in the combo maker | no | the depth gate; questionable stays tagged | the depth gate | names never drawn for out-type tags | status flags |
| look-back correction (`dfslog.adjust`) | no | no | **classic only**; the showdown sheet has none | no | no | no |
| the owner's picks | - | - | bind our lineups | bind our lineups, never the field | - | - |

## 3. Where two surfaces legitimately differ for the same player, and why

1. **Slate vs week board / Pick 6.** The bias trims and the Sleeper reader (section 0.1). For a receiver the slate adds
   the target re-split's absence: on the slate his share is Sleeper's, on the week board 70% Sleeper's and 30% his trailing
   share. The Kalshi ladder, where the game is listed, sets the slate's level instead of Sleeper's. A Pick 6 line is priced
   off the week board, so it can disagree with the slate's prop probability for the same line.
2. **Week board vs sheet.** The same pool; the classic sheet then applies the look-back correction in force (proj, ceiling,
   floor and the samples scaled by the position group's factor, once, on fresh dicts per build). The week board and the
   boards do not. The showdown sheet has no correction at all (`_build_showdown` never calls `dfslog.adjust`).
3. **Sheet vs tournament board.** Different simulators: the sheet's legacy-discrete sim (Sleeper-pinned) against the board's
   engine worlds (the drive model's level blended with the deep engine's, the box dealt by usage, attempts anchored to
   Sleeper's). The board's `proj` per player is still Sleeper's number (the field is built on what the public reads); its
   distribution is the engine's.
4. **Viewer vs slate.** The viewer's header is the BOARD's deep figure (`nfl_game_sim` at `deep_n()`), never a rate of its
   own 5,000 games; the games on screen are the viewer's own seeds. Two runs of the same matchup differ by sampling.
5. **Matchups vs everything else.** Matchups shows Kalshi's de-vigged price first where its record says Kalshi was better.
   Its figure for a stat is the frozen Sleeper line, not the re-split week board's.
6. **Opportunity vs week board.** The screen reads Sleeper's RAW projected share (its own fetch), deliberately: the week
   board's share already carries 30% of the trailing share, and comparing that against the trailing share would shrink every
   jump by construction.

## 4. Double application and identity: findings

### 4.1 Identity: the Best-ball ADP lookup (pinned file; the owner's call)

`nfl_dfs_sim.py` line 1571, `p2 = dict(p, matchup=s["label"], adp=adp.get(p["name"].lower()))`. The map `adp` is built from
`nfl_adp.consensus()`, whose keys are `nfl_adp._norm(name)`: accents dropped, `Jr/Sr/II/III/IV/V` removed, anything
non-alphabetic turned into a space. The lookup key is the raw lowercased Sleeper name. Evidence (run at this commit):

| Sleeper name | lookup key | map key | |
|---|---|---|---|
| Marvin Harrison Jr. | `marvin harrison jr.` | `marvin harrison` | miss |
| Amon-Ra St. Brown | `amon-ra st. brown` | `amon ra st brown` | miss |
| D.J. Moore | `d.j. moore` | `d j moore` | miss |
| Ja'Marr Chase | `ja'marr chase` | `ja marr chase` | miss |
| Kenneth Walker III | `kenneth walker iii` | `kenneth walker` | miss |
| Josh Allen | `josh allen` | `josh allen` | hit |

Effect: `adp` is None for those players, so the `#rank` chip beside them on Best ball is blank. It is display only: nothing
sorts or prices by it (`app.js` draws it; `has_adp` is true when the map is non-empty). **Fix, one line in a pinned file:**
`adp=adp.get(nfl_adp._norm(p["name"]))` (with `import nfl_adp` already in scope in that function). The comment above it
("keyed by lowercased name") is also wrong. Not changed here; guard NJ2d pins the current line so the fix shows up as that
check changing.

### 4.2 Identity: three name normalizers

`nfl_adp._norm`, `kalshi_nfl._norm` and `nfl_preseason._key` agree on every name tried; `pick6_ledger._norm` differs by
design (apostrophes and periods JOIN: "D.J. Moore" -> `dj moore`, "Ja'Marr" -> `jamarr`; documented in its docstring, both
sides of every Pick 6 match go through it). Not a defect while each match stays inside one module. It becomes one if a key
from `pick6_ledger._norm` is ever compared with a key from the other three: "d j moore" against "dj moore". Today nothing does.

### 4.3 Identity: keys without a team

`nfl_props_log` keys both Sleeper's and ESPN's rows by `kalshi_nfl._norm(name)` alone. Two live players with one normalized
name in a week would overwrite each other without a trace (last write wins). No collision was found, and none can be
seen from the store (the key is unique by construction); this is a latent risk, not an observed defect. `nfl_adp._build`
handles the same case by keeping the better rank. Left as is.

### 4.4 Double application considered and cleared

| candidate | why it is applied once |
|---|---|
| opponent defence on top of Sleeper's matchup-adjusted lines (slate) | only the residual exponent 0.225 is applied, of a measured total 0.349 whose first 0.124 Sleeper already carries (`nfl_game_sim._DEF_EXP`'s comment, fitted on 1,708 team-games) |
| usage re-split then the matchup hook (week board) | the hook applies validated factors only; none earned weight, so it moves nothing and says why (`weekly_stamps["matchup"]`); the DFS hook "does not ship" |
| look-back correction on the sheet | `dfslog.adjust` runs once per classic build on that build's own player dicts; it rebinds `arr` to a new list rather than editing the cached pool's, so the 30-minute pool cache is not corrected twice (read: `dfslog.adjust`) |
| slate trims on the week board | `_PROJ_BIAS` is applied only inside `nfl_game_sim.simulate_game` (NJ2c); the week board's module has none |
| deep blend and the drive sim's Kalshi anchor | not double counting, but the two engines share the market as their level (the drive sim's ladders, the deep engine's win-total anchor), so the blend's two inputs are correlated and its gain over either is smaller than independent models would give |
| the opportunity screen against the re-split | it reads raw Sleeper rows on purpose (section 3.6) |

### 4.5 A real asymmetry worth the owner's attention (not a defect)

Pick 6 figures come from the week board, which has no measured bias trim; the slate's props do (`_PROJ_BIAS`: rushing yards
x0.922, the bias the engine measured against Sleeper). The week board's prop probabilities are separately known to run
overconfident (`pick6_ledger.WEEK_BOARD_CAVEAT`, the registered replacement test). So the surface that prices a Pick 6 line
is the one without the trim measured for the same quantity on the slate. A change would be a new registered test, not a
hand edit.

## 5. What this audit did not verify

- Boards are overwritten in place and `sim-history` keeps none, so no two builds of one board could be compared; every claim
  about two surfaces differing rests on the code paths, not on a pair of observed figures.
- The slate's and week board's DATA time: the slate has no stamp of when Sleeper was read (cached up to an hour inside
  `nfl_data` and `weekly_games`), so its `data_ts` is the board file's time and `data_basis` says so; the week board's is the
  weekly build's own stamp (`weekly_stamps["built_ts"]`, per process: a PC-built board read on the server shows the file's
  time with no `data_ts` when the server never built that week).
- The sheet's `data_ts` is None unless the process built that week; its `projection_ts` is when Run was pressed.
- The Pick 6 quote's meta names the week board as the model; it does not say which build of the histograms priced the line.
- Validation sentences quote the registered figures (CLAUDE.md, the named reports); they are not recomputed.

## 6. What changed

- `nfl_projection.py`: the contract and one builder per surface (`slate`, `combo`, `week_board`, `pick6`, `dfs_sheet`,
  `tourney`, `viewer`, `matchups`, `props_log`, `opportunity`, `week_ratings`), `attach`, `safe`, `line`. It reads the engine's
  constants live, so the label cannot drift from the code.
- `app.py`: the routes attach the meta to the response (the payload is copied, never edited in place; the parlay's wrapper sits
  inside the job so a reattached result carries it). `nfl_viewer.serve` adds it to the head, `nfl_props_log.export` to the export.
- `static/nflproj.js` draws the line; the summaries, banners, the Matchups status, the viewer head and the quick picker call it.
- `tests/guards_auto_nfl_projection.py`: 14 checks. No number, no model, no pinned file changed.
