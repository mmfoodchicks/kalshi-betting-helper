# Vigil — working agreement

Flask sports-betting / Kalshi analysis app, live at https://vigil-vdoh.onrender.com.
Single-user (the repo owner). Read this before touching anything.

## Non-negotiables

- **Branch**: all work goes on `claude/kalshi-crypto-predictor-ckutwm`. Never
  push anywhere else without being asked.
- **No pull requests** unless explicitly requested. Pushing to that branch
  auto-deploys.
- **Commit trailers**: match the trailer block on recent commits exactly —
  `git log -1 --format=%B` and copy the footer format.
- **Secret scan before every commit**: run `sh scripts/secret-scan.sh` and get
  a clean result. It greps the staged diff's added lines for two
  historically-leaked key prefixes and for credential-shaped assignments. The
  patterns live in that script (which excludes itself from the search) rather
  than in prose here, so documenting the check can never trip it.
  `vigil-pc.cfg` (holds SIM_TOKEN) is gitignored and must stay that way, along
  with `pc-simcache/` and `pc-deepcache/`.
- **Guard suite gates every push**: `python3 tests/combo_audit_guards.py`
  (~1,450 checks, 3-8 min). Check the **exit code explicitly** —
  `python3 tests/... ; SUITE=$?; [ $SUITE -eq 0 ] && git commit ...`. Piping to
  `tail` once masked a red suite and shipped a broken commit. The suite also
  runs in CI on every push (`.github/workflows/guards.yml`) — a red X on the
  commit is the backstop, but never push red on purpose; Render deploys
  regardless. The suite is hermetic via `VIGIL_NO_BG` (importing app.py must
  never start the production loops in a test process — it once did, and the
  accumulated live predictions flipped a guard).
- **Batch pushes.** Every push triggers a Docker build on Render and a swap
  that cold-starts the app and emails a health-check alert; measured
  2026-09-05, the swap landed 1, 3 and 9 minutes after the push, so a push
  is a restart the owner sees almost immediately. Group related
  work into one commit where you reasonably can. Measured cost of ignoring
  this: seven deploys in one day read, from the owner's seat, as "the server
  keeps crashing" — the ledger was clean and every "crash" was a swap.

- **Agents: never more than ONE Fable agent at a time** (the owner, 2026-12-02: six Fable agents at once ate his
  Fable usage in 11 minutes and three stopped mid-task at the 5-hour limit). Use Fable often, but one at a time
  and scoped tight; other agent types are allowed, kept few. Give each agent the rules it needs in its prompt
  (no push, secret scan, trailers, pinned files, no full suite on a shared 4-core box) -- the orchestrator merges,
  runs the full suite once and pushes.

## Conventions

- **One sport, one page** (the owner, 2026-12-03: "anything effecting a sport that sport goes in its own tab. For
  things that effect multiple sports such as dfs, pick6, kalshi ... will need to be updated across the ... different
  sports pages"). Anything that affects one sport goes on that sport's page, never on another's or in a catch-all
  tab. A feature that spans sports -- DFS, Pick 6, props, the season simulator, the Kalshi slip builders (Combos) --
  is ONE shared component mounted as a view on every sport page that carries it; a change to it is made, checked and
  described for EVERY one of those pages, and adding a sport to it (or it to a sport) means updating `CROSS_SPORT` in
  `tests/guards_auto_layout.py` and the page together (LY8 fails until they agree, and fails on any element named for
  a sport that sits on another sport's page).
- **No silent `except Exception: pass`** in service modules — the guard suite
  fails the build on it. Use `errlog.note("<STABLE-ID>", e)` so the failure is
  visible in the ledger. IDs are grep-able and stable (e.g. `SLATE-child`,
  `WARM-game-sim`, `PCUP-art-write`, `MEM-high`).
- **pyflakes is part of the guard suite** — unused imports/vars fail it.
- **Times for the owner are Mountain time** (MDT, six hours behind UTC in
  season). Logs, workflows and commit messages stay UTC.
- Comments explain *why*, especially for anything counter-intuitive or
  measured. Most constants in this codebase were fitted against real data; say
  what was measured and what it cost. Match that density.
- New behaviour ships with a guard in `tests/combo_audit_guards.py` that would
  have caught the bug it fixes.
- **Treat a dramatic small-case result as a hypothesis** until it survives the
  actual contest geometry, held-out worlds and the real production path. Every
  severity figure in the showdown pass shrank on contact with a real board
  ("probably halves ties" -> 6.14x -> 2.36x -> x1.07/x0.94; a 150x tie-convention
  swing -> 1.1%). The mechanism was geometry, not noise, each time.
- **A guard pins a number; only a reader pins its meaning.** Before quoting a
  research figure, open the function that produced it and read the definition
  beside the sentence. x1.07, x0.94, 84.156 and 96.758 were all exactly what the
  code computed for two full commits while the report attached the wrong event to
  two of them, and every guard stayed green because each asked "is this number
  still present?" Where a guard can pin the definition as well as the claim, it
  should.

## Reading the running app without touching it

The app holds no GitHub credentials. Workflows PULL from it and commit to the
data-only `sim-history` branch (which never deploys):

- `.github/workflows/error-log.yml` — the error ledger + an instance memory
  snapshot. Fire it (`actions_run_trigger`, ref = the work branch), then
  `git fetch origin sim-history` and read `errors/latest.json` and
  `errors/mem-latest.json`. Since 2026-10-29 it also pulls the records:
  `errors/sharp-latest.json` (every predlog bucket against the Kalshi price it
  was logged beside), `nfl-record-latest.json`, `cfb-record-latest.json`,
  `mx-record-{nba,nfl}-latest.json` (the Matchups record) and
  `calib-params-latest.json` (the shared calibration file) -- read them before
  judging any model change against the live record. Since 2026-12-16 also
  `errors/version-latest.json` (`/api/version/full`): the commit Render runs,
  the PC's commit from its heartbeat and whether they agree -- the proof a
  push is live, never inferred from the push.
- `.github/workflows/nightly-history.yml` — nightly deep-sim history.
- `/healthz` and `/robots.txt` are the only anonymous routes; everything else is
  behind HTTP Basic auth. `X-Sim-Token` (SIM_TOKEN) is the automation door.
- **The login's protections** (2026-12-16, the owner's security hardening; `app._auth`, guards
  `tests/guards_auto_security.py` SEC1-SEC9, DEPLOY.md "The login's protections"):
  - A production host (`RENDER`, or `VIGIL_PRODUCTION`) with no password, or a blank one, answers 503 everywhere but the
    probes; `VIGIL_ALLOW_OPEN` no longer opens it. `VIGIL_TRUSTED_IPS` is ignored there.
  - A request another site's page starts is refused 403 (`Sec-Fetch-Site`, else `Origin`, scheme and host); a tapped
    link to a PAGE and the token pass -- never a cross-site navigation into `/api/` or to `/logout` (some API GETs start
    work or file a slip).
  - Failed passwords are limited per client (Cloudflare's `CF-Connecting-IP`, else `remote_addr`) and over every
    client, in `login_limit.db` beside the ledger -- shared by the workers and kept across restarts (Fable: counted in
    memory, the attacker's own requests recycled the workers and wiped the blocks). The cookie and the token are never
    blocked; the token is not limited (entropy); a wrong one is ledgered `SEC-bad-token` with the route's name, never
    the sender's path. `VIGIL_LOGIN_GLOBAL_FAILS=0` turns the every-client tier off.
  - Every secret compare is `app._same_secret` (UTF-8 bytes): a non-ASCII token or cookie raised a 500.
  - Every answer says `X-Robots-Tag: noindex`; the cookie is Secure on production.
  - `/api/security/status` is owner only (yes/no only). `/api/version/full`'s `proxy` block (counts and yes/no) says
    whether ProxyFix's address is the client's -- read it from `errors/version-latest.json` before trusting the limiter
    per address.
  - Any new route is covered by SEC1 automatically. A new owner-only route refuses the token on its presence.

## Architecture, briefly

- `app.py` — every route; background jobs are claimed by ONE worker via a
  file lock (`_own_background_jobs`).
- `baseball.py` — MLB slate, game sims, the shared TTL cache, disk-shared
  boards/sims. **Since 2026-10-16 every MLB simulation path checks
  `baseball.MLB_SIMS_PAUSED`** (paused by default in code so the PC worker
  inherits it from git; `VIGIL_MLB_SIMS=on` resumes): pages and last results
  stay, nothing new is simulated. `mlb_sim.py` is the 4,000-run engine; `deep_season.py` /
  `deep_data.py` / `deep_sim.py` are the pitch-by-pitch season engine.
- `combo_engine.py` — the parlay frontier DP + objective chooser. Leg-count
  depth is demand-driven (`dp_legs`).
- `store.py` — SQLite ledgers (picks, props) and the shared scoreboard math
  (`_pick_stats`). `predlog.py` grades market predictions; `calibrate.py` fits
  the CV-gated calibration.
- `nfl_*.py`, `racing*.py`, `basket.py`, `hockey.py`, `golf.py`, `tennis_*.py`,
  `ufc_sim.py`, `lol.py` — the other sports. `boardshare.py` publishes any
  board so all workers serve one build.
- **The NFL deep stack** (2026-10-16): `nfl_pbp.py` turns ESPN game summaries
  into compact play-by-play records (fourteen ints a play) cached per season
  in the deep store; `research/nfl_deep_fit.py` builds every table the engine
  samples from 2023-2026 (`research/data/nfl_deep_tables.json`, committed) and
  measures the matchup exponents, the shrinkage K per stat and the
  year-over-year persistence; `nfl_deep_sim.py` plays a game snap by snap
  (both units against each other, clock, fourth downs, kicks, OT; two fitted
  parameters, `_FORM_SD` and `_HFA_YDS`; team multipliers applied with
  UNBIASED random rounding -- `int(round())` erased them); `nfl_deep_data.py`
  builds the team unit profiles (shrunk toward the measured prior by the
  pooled full-season K; the level anchored at full weight to Kalshi's win
  totals converted to REST-OF-SEASON pace, `nfl_season.market_pace` -- the
  ladder includes banked wins); `nfl_deep_season.py` plays the rest of the
  season and the bracket with the NFL tiebreakers (deep job `nfl_deep`,
  PC-first, HEAVY_BUILD, quality gate incl. a full 17-game schedule). The weekly
  slate blended the deep engine into the headline at `nfl_game_sim._DEEP_WEIGHT`
  (0.30; **0 since the registered read, 2026-12-04**) and logs its raw probability with `predlog.log_shadow` to bucket
  `nfl_deep` -- `predictions` is keyed on the ticker alone, so a second model
  can only be graded through the shadow table. Validation:
  `research/reports/nfl_deep_validation.md` (OUT-OF-SAMPLE walk-forward,
  2024-25, tables refit on past seasons only) — read before quoting any skill
  figure; the review that found and fixed the first version's bugs is in
  `research/reports/nfl_deep_plan.md` §9.
- **The DFS boards' worlds** (2026-10-16): `nfl_dfs_engine.py` plays every
  tournament world as one game in the deep engine, its scoring level the
  drive model's and the deep engine's blended at `nfl_dfs_engine.DEEP_WEIGHT` (0.30, its own tested constant;
  the slate headline's `nfl_game_sim._DEEP_WEIGHT` went to 0 at the 2026-12-04 read and this one did not), the box
  dealt to the players by Sleeper usage with the constrained model's fitted
  allocation noise, defenses and kickers scored off the same game. One added
  engine term, the shared passing environment (`ENV_SD` 0.14, chosen on 2024
  by a rule written first; off for every other caller of `play_game`). Each
  team's pass attempts are anchored to Sleeper's projected attempts
  (`ATT_WEIGHT` 1, a pass-rate `call_shift` iterated with the points anchor;
  chosen on 2024, shipped on a pre-registered 2026 weeks 2-5 test whose gain
  sits inside the noise). 2025 is SEEN for anything the engine does now; new
  engine changes are judged on 2026 (`player_weeks_2026`). A replay's scored
  worlds must come from the tables its anchor measured on
  (`play_worlds_parallel(..., T=)`): the first runs drew them from the shipped
  tables, which contain the season scored (`research/data/superseded/`).
  `dfs_tourney.BOARD_MODEL = "engine"` because the pre-registered 2025 test
  passed (`research/reports/nfl_dfs_engine.md`; the harness
  `research/nfl_dfs_engine_eval.py` refuses a dirty tree for 2025+). PC only
  (numpy, `workers` processes); the app's lineup sheet stays legacy-discrete.
  DraftKings writes TWO clocks: the lobby's `StartDateEst` is Eastern with no
  zone, contest and draftables strings are UTC with a Z. Parse both through
  `nfl_dfs.iso_ts` (reading the lobby as UTC ran every pre-lock refresh four
  hours early).
- **The DFS builder sheet** (`nfl_dfs.build`, the tab's Build; checked end to end
  on the week-6 slates, 2026-10-16). The tab pastes DraftKings' own pool back
  into the builder, so that pool is the contract: `dk.salaries_csv` adds a
  Status column (healthy = ACTIVE, so the sheet KNOWS the pool was checked) and,
  for NFL, Game Info in DK's dated export shape ("CHI@ATL 10/18/2026 01:00PM
  ET"), so the sheet dates its own week. DK's football out-statuses (IR, OUT,
  PUP, ...) are unavailable -- `dk._UNAVAILABLE` held only baseball's IL until
  then, and 65 IR players were "available" on the main slate. The NFL slate list
  is an ALLOWLIST (`dk._LINEUP_TYPES`: Classic 21, Showdown 96); Snake came
  UNTAGGED and listed exactly like the 10-game main slate. The contest sim
  prices the picked contest off DK's own payout table and says which figures
  its sampled field can READ (`nfl_dfs.resolution`: a line needs ten sampled
  lineups above it; ROI needs <=10% of the prize money above the deepest line
  read) -- a Millionaire's first place and ROI never can, and the card prints
  "not readable", never a five-figure ROI. The classic optimizer is a seeded
  local search (fills, every stack team polished by 1-2 swaps, kicks, a defense
  switch) measured exact against an integer program on four week-6 slates and
  against brute force on 180 two-game pools; the old fills ran 3-6% short.
- **The classic board on every core** (2026-10-18, `dfs_tourney`). The
  week-6 build took 45 minutes on the PC, ~40 of them on one core (best
  lineups 1,268 s, scoring 774, field 262, portfolio 158). The best lineup of
  each world is now solved alone over the players who can be in it
  (`_survivors`: a player goes when as many of his position as a lineup holds
  outscore him STRICTLY for no more salary -- exact, 9x on one core), in
  blocks over processes (`pool_map`); the scoring and portfolio passes split
  their worlds over processes that map the lineup matrices from shared memory
  (`_par_map`, one BLAS thread each, the chunk memory divided by the process
  count). Those three give the old answers, held to the old paths by guards on
  DraftKings' 0.02-point lattice (continuous test data flips a payout bucket on
  summation order). The field and candidate draws run `classic_sample` UNTOUCHED
  (research/cl_slot.py and cl_week2.py hash its source) in seeded 1,000-row
  blocks over one pool for the whole stage (`FieldSampler`): the same sample on
  any process count, but a different sample than the single call drew -- the
  one way a seeded board differs from the old code's. Any pool that will not
  start reruns serially, ledgered `TOURN-pool`. The PC's first such build: 778 s
  (week 6, two contests; the old code 3,409 s). **Worlds**
  (`research/cl_worlds.py`, rule committed first; `research/reports/cl_worlds.md`):
  the PC builds at 180,000 (160,000 score), or the old 60,000 when kickoff is
  nearer than a full build plus ten minutes (`pc_worker._cl_sims`). By the rule's
  letter 160k won on the money list by a hundredth of a point, on replicates that
  share their worlds; with production's spread it is 1.47 SE and nothing is
  proven. First place and EV picked ~11-12% better on fresh worlds (z 1.5, 1.95),
  and a 1.2M field bought nothing. The board's own top first-place and EV figures
  read 3-4x high in-sample (40k), 2-3x (160k); `money_gate` says so.
  **Showdown** (`research/sd_worlds.py`, DAL @ GB 2026-10-18, descriptive): at
  60,000 games the board's top-20 figures HELD on fresh games (shown/fresh
  0.92-1.00), two independent draws shared 14-19 of 20 and 120,000 bought
  nothing visible -- its field is the whole weighted universe, so the classic
  tail inflation does not arise. **Since 2026-10-22 (SD_ENGINE 7) the scoring
  pass scores only the rows the board reads** -- every lineup we may enter
  and the chalk -- against the whole field (`run_subset`): their buckets are
  read out of the field's own score matrix, so the figures are run()'s bit
  for bit, and `opt` still counts the best of ALL lineups. **Its field is flatter
  than the real one** (`research/sd_dup.py`, `research/reports/sd_dup.md`,
  2026-10-19): Sunday night's served field, rebuilt exactly, had a pair
  collision of 2.07e-4 against the real 5.05e-4 (S7 found the same on three
  older games); at the knob that matches it (`FIELD_TOP_SHARE` 0.468%)
  Monday's lists kept 16-18 of every top 20 and the money list's cash rate read
  3.6 points lower. Descriptive; the S7 prospective test
  (`research/s7_prospective.py`) is what judges fields. **Monday after the
  game** (`research/sd_postgame.py`, `research/reports/sd_mnf.md`): S7's first
  prospective contest -- the frozen projection+salary field beat
  projection-only by 0.459 nats an entry (95% 0.436-0.483); the served
  universe held only 56.9% of the real field (Juszczyk, Burks, McNichols,
  Watkins: our depth and roster gates, inherited by the FIELD) where every DK
  player Sleeper projects >= 1.0 would hold 96.0% at 1.34M lineups. **Shipped
  2026-10-22** (`_field_extras`): the field takes the players our depth and
  roster gates keep out (never an injury listing) projected 1.0+, the best
  eight, the universe held to 900,000 lineups (`_FIELD_MAX_LINEUPS`, the
  least-projected extra dropped first); Sunday's knob (0.468%) read
  Monday's real collision within 11%; the best-lineup share beat the field's
  ownership on both nights. **A showdown export lists every player twice**
  (FLEX, and CPT at 1.5x): `dk_standings.parse` takes the FLEX figure (the
  CPT one / 1.5 when there is none) -- keyed on the name alone it read 1.5x.
  **Ownership** (`research/cl_own.py`, 2026-10-18, rule hashed first): a
  per-position pull on projection and value (TE allowed at FLEX), fit on
  week 1, FAILED on week 6 (top-40 MAE 8.95 vs the served field's 8.29) -- the
  public paid up at RB in week 1 and chased value in week 6, and no pull
  fixes the real field's salary-to-cap (50% at $50,000 both weeks). The lead:
  each player's share of the simulated Sundays' best lineups (`opt_pct`, on
  every board) beat `field_pct` on BOTH weeks read (top 40: 5.02 vs 5.89,
  6.27 vs 8.29) -- the public drafts like an optimizer. **Week 2** (the
  owner's export, the one week NOT read to find it, `research/cl_own_w2.py`
  hashed first) confirmed it: 5.57 vs 6.62. So the board's field is now the
  **optimizer field** (`FIELD_MODEL`, ENGINE 10): the same sampler, its pulls
  steered (`steer_field`, ten passes of 40,000) until each player's ownership
  sits at 0.9 x his best-lineup share + 0.1 x a fresh draw of the calibrated
  field (`OPT_FIELD_ALPHA`, a sweep over weeks 1, 2, 6); field AND candidates
  drawn with the pulls (`FieldSampler(..., pulls=)`, blocks unchanged). On the
  three served boards the steered field drew 1.86/5.14, 2.09/5.64, 2.66/6.27
  (all / top-40 MAE) against 2.16/5.89, 2.38/6.62, 3.42/8.29, with 43-48% of
  lineups at the cap; duplicates are still ~100x too rare. Every board stamps
  `casual_pct` (the calibrated field it replaced) beside `field_pct`;
  `research/cl_own_w7b.py` (written before week 7) KEEPS the field only if it
  beats `casual_pct` on week 7's top 40, else `FIELD_MODEL = "softmax"`.
  **Slot-allocation v1** (`research/cl_slot.py`, frozen 2026-09-20) PASSED its
  held-out week 2 (`research/cl_week2.py postgame`, clean run at ac09ae4,
  `research/reports/cl_week2.md`): slot cross-entropy 23.24 -> 22.04, salary
  Wasserstein-1 $920 -> $36 (mean $49,839 vs real $49,871), all four
  secondary seeds the same way. Its FLEX allocation and spend mechanism are not
  in production; joining them to the optimizer field is a change to test
  first. NEVER edit dfs_tourney.py while a frozen harness runs: they rebuild
  variants from the source on disk (the first week-2 run refused mid-way).
- **The NHL deep stack** (2026-10-16): `nhl_pbp.py` turns the league's own
  feed (api-web.nhle.com -- strength states, shooter and goalie, shot type and
  location; ESPN has no strength states) into fourteen-int event records and
  holds the ONE game `walk` the fit and the team units both cut games with
  (delayed penalties as their own phase, same-second calls netted into
  man-advantage incidents, the clock split half-and-half across a state
  change); `research/nhl_deep_fit.py` -> `research/data/nhl_deep_tables.json`
  (2022-23 to 2025-26); `nhl_deep_sim.py` plays a game as exponential clocks
  per strength state, score and the last five minutes (the box, the delayed
  call, the goalie pull's measured intention and conditioned timing, 3-on-3,
  the shootout); `nhl_deep_data.py` ten team units shrunk by the K the
  validation RAN WITH (the measured K are tabled beside them -- swapping is a
  change for 2026-27 games to judge), last season's profiles committed as the
  prior (`nhl_deep_priors.json`), the nightly `nhl_deep` job (server and PC)
  keeping counts, never play-by-play. The board (`hockey.py`) shows both
  models; the headline blends the deep engine at `_DEEP_WEIGHT` 0.5, chosen on
  2024-25 and confirmed on 2025-26 out of sample by a rule written first
  (`research/reports/nhl_deep_validation.md`); deep figures are computed once a
  date in a niced child and never for a date already played; shadow bucket
  `nhl_deep`. The league's abbreviations are not ESPN's (five differ,
  `nhl_pbp.to_espn`).
- **The NBA deep stack** (2026-10-16): `nba_pbp.py` turns ESPN game summaries
  into thirteen-int play records (2022-23 to 2025-26 held, every stored game
  reproducing its final score). **ESPN files the All-Star games as
  regular-season games**: everything measures `nba_pbp.league_game` (both sides
  in `FRANCHISES`) -- the first elasticity measurement let two one-game "teams"
  in and read 1.5 instead of 1.15. `nba_poss.py` cuts possessions;
  `research/nba_deep_fit.py` -> `research/data/nba_deep_tables.json`;
  `nba_deep_sim.py` plays possessions on the real clock (how the ball came
  decides the shot, the clutch and garbage time, the period's last
  possession, the pull back toward an even game); `nba_deep_data.py` eighteen
  units, round K, `LEVER_EXP` 1.15 (measured on 2023-24), priors committed,
  nightly `nba_deep` job (server and PC). **The pre-registered test FAILED**:
  0.3 chosen on 2024-25, the 2025-26 blend +0.00065 above production, so
  `basket._DEEP_WEIGHT` is 0 -- the card shows the deep figure, shadow bucket
  `nba_deep` grades it, the headline is production's
  (`research/reports/nba_deep_validation.md`: both models under-confident
  ~1.5x in logit, the deep one more compressed, the two correlating 0.9).
  Any change to K or the exponent is judged on 2026-27 games.
- **Soccer** (2026-10-17, `soccer.py`): every Kalshi series tagged Soccer
  ending in GAME (discovered from `/series`, ~80 leagues, ~900 open three-way
  events in October) priced by a Dixon-Coles goals model fitted in pure
  Python on two years of ESPN results (one call per league per calendar
  year, `scoreboard?dates=YYYY&limit=1000`), every rating shrunk toward its
  league's mean, the leagues tied together by their cross-league matches.
  The owner's bet is NO on the underdog (pays on the favourite AND the tie),
  so the card leads with that leg; "heavy underdogs" are the matches whose
  underdog YES ask sits `HEAVY_GAP` (5c) or more under the tie's, in Kalshi's
  own prices. **The EVENT ticker's two team codes are home then away** (638
  of 640 ESPN-matched events); Kalshi's market titles are in no fixed order
  and are never read for that. Home/away, kickoff and team ids come from
  ESPN's all-leagues scoreboard (`soccer.match_event`: the mapped league on
  the ticker's date +-1, token containment on the names, `_ALIAS` for
  Kalshi's spellings); leagues ESPN does not carry (`ESPN_LEAGUE` None) show
  the de-vigged price and say so. The fitter updates attack, defence and
  home advantage in TURN (Gauss-Seidel) and re-centres the attacks each
  sweep -- the simultaneous update oscillated (correlation 0.1 with the
  synthetic truth, a home advantage of 3.3; the guard replays that pool).
  Parameters chosen on 2024 and tested on 2025 by a rule written first
  (`research/soccer_validation.py`, `research/reports/soccer_validation.md`).
  Bucket `soccer` in predlog (all three outcomes vs Kalshi's de-vigged
  price), DraftKings' de-vigged line (ESPN carries it on upcoming matches
  only) in shadow bucket `soccer_dk` -- **pre-game matches only**
  (`row["pregame"]`: ESPN "pre" and kickoff ahead); an in-play match shows
  no edge. **Extra time**: a match that went to extra time or penalties
  enters at its 90-minute score rebuilt from ESPN's goal minutes
  (`soccer._ninety`; 197 of 1,264 were not level at 90 -- second legs), never
  dropped (the first version's cup "weakness" was that artifact). **The fit
  runs in a niced child** every six hours (`refit_main` under
  `deep_cache.HEAVY_BUILD`, ~120 MB, ~200 ESPN year files; past years kept in
  the deep store) and lands in the deep store as `soccer_model`; the board
  thread only loads it. **Recent form and head-to-head carry weight 0**:
  tested 2024/2025/2026 by a rule written first
  (`research/soccer_form_validation.py`, `research/reports/soccer_form.md`),
  form did not confirm and every head-to-head weight made predictions worse.
  The card shows both as information; a weight is a change to judge on new
  seasons, not to set by hand. **Both teams to score** (2026-10-17): the raw
  grid figure FAILED its held-out test (worse than the league's own BTTS rate,
  too extreme both ways); the shipped figure is recalibrated toward the
  league rate (`BTTS_RECAL`, fitted on 2024, beat the league rate on 2025 AND
  2026; `research/reports/soccer_btts.md`). Kalshi's KX<league>BTTS markets
  are fetched by name off the GAME tickers (100 a call -- one call a series
  read 429), edged only off two-sided books within 10c, pre-game, bucket
  `soccer_btts`. The figure is flatter than Kalshi's (SD 6.1 vs 9.1) and is
  untested against the market; the tab says so. **Accuracy pass**
  (2026-10-17, `research/reports/soccer_accuracy.md`): the fit reads
  pseudo-goals, a quarter weight on shots on target (`SHOTS_W` 0.25,
  `SHOTS_COEF` from 2023; beat goals alone on 2025 AND 2026 held out; ESPN's
  year files carry shots for ~75% of matches, kept beside the rows in the deep
  store, `artifacts.SCHEMA` 5). Against Pinnacle's CLOSING price
  (football-data.co.uk, 24,841 matches, 27 leagues) the model LOST in every
  league and added nothing at any blend weight, so the card's headline chance
  is the pool of model and Kalshi's de-vigged price at `MODEL_WEIGHT` 0 --
  Kalshi's own; the edge reads the headline, the model's figure sits beside
  it, the record (bucket `soccer`) and the quick picks' 15-point rule keep
  the raw model. A weight above 0 is a change for the live record to earn
  against Kalshi's pre-game price. **Data sources**: ESPN carries
  73% of Kalshi's matches; FotMob would carry ~96% but its terms forbid
  automated use and its robots.txt disallows /api/* -- not used.
- **Quick combo** (2026-10-17): one number, the best slip of that many legs
  for Kalshi's combo builder. Soccer: `soccer.quick_combo` off the cached
  board (`/api/soccer/combo`); college: `cfb_board.build_parlay(quick=True)`.
  Both take ONLY combo-eligible events (`kalshi.combo_events`; on 2026-10-17
  189 of 957 soccer GAME events, every college leg), one leg per match, the
  owner's today in **Mountain time** first (`clock.mt_date`; a 9 pm MDT
  kickoff is tomorrow in UTC), the next day only while today is short. The
  legs come by the owner's **tier rule** (`combo_engine.quick_tier`): locks
  95%+, then 90%+, then 80%+, nothing under, a leg's tier the LOWER of the
  model's number and Kalshi's de-vigged price, and any leg the two put 15+
  points apart disqualified (inclusive: the owner's example, 85 vs 70, is
  blocked) and listed on the slip. The model's side is its OWN number --
  college's is the raw ratings (`p_home_raw`), never the slip's leg figure,
  which is 75% Kalshi's line and would never disagree. College's is
  **moneylines only and has no leg cap** (the owner: "endless, not 12"): the
  route passes `types={"ML"}`, the owner tier skips the 30-leg cap, and
  `frontier(ceiling=)` lifts the DP ceiling for this one-leg-a-game pool
  only; the slip counts how many of its safest legs already pass
  `MAX_PAYOUT_X`. On 2026-10-17 every all-favourite moneyline slip was -EV
  by the model (4 legs -8%, 33 legs -55%). **`kalshi_nfl._fetch` never
  returns part of a series**: a page that fails after two retries fails the
  build and `index()` keeps the last good one (one 429 had rebuilt the
  college index from 400 of 552 moneyline markets, the weekend's 76 games
  cut).
- **The NFL combo maker** (audited 2026-10-19,
  `research/reports/nfl_combo_audit.md`). A same-game stack is costed at its
  asks TIMES its correlation (`combo_engine.stack_lift`, every sport's maker):
  the product of the asks paid a stack for correlation Kalshi's maker prices
  himself, and Monday night's default slip read +25.9% EV with every leg under
  its ask (-11.6% priced). NFL pools hold only legs Kalshi lists while its
  index answers, as baseball's, college's and UFC's do. The drive sim's trims
  (`_TD_CAL`, `_FG_CAL`, `_PROJ_BIAS`) are IN-SEASON constants now: 2025's
  Sleeper ran hot (TDs 0.957x), 2026's does not (1.056x), and the 2025 trims
  left the sim 2.2 points under the real totals and 2.55 under Kalshi's;
  refit by `research/nfl_trim.py` (rule first, report `nfl_trim.md`) -- re-run
  it every few weeks. The preseason path keeps the 2025 trims its own
  constants were measured through (`_TD_CAL_PRE`, `_FG_CAL_PRE`). **The
  accuracy batch** (2026-10-19 evening, `research/reports/nfl_accuracy_gaps.md`):
  a capped game pool keeps its most liquid legs spread over the band, never
  the biggest model-vs-price gap (`_cap_pool`); a player Sleeper still counts
  who carries an out-type tag, or Questionable after missing his last game,
  is in doubt (`availability`) -- his legs leave, and a quarterback's game
  (else his position group) takes Kalshi's number. A Monday tag is LAST
  week's status (ESPN dates 56 Out players back for the coming Sunday), so it
  marks doubt, never "out". `nfl_props_log` now keeps the model's figure
  beside Kalshi's mid on every priced leg, first sighting and close
  (`_model_rungs`, read from the shared slate sim, never run there), and
  ledgers `NFL-DRIFT` when a leg type sits 4+ points one way across 4+
  games (`drift`) -- the record totals, spreads and props never had.
  **A Kalshi game is its pair AND its date** (2026-12-04, `kalshi_nfl.match_suffix` / `unique_suffix`, guards
  `tests/guards_auto_nfl_rematch.py` RM1-RM8): `game_prices` matched by the team pair alone, so a board still holding
  the played 11-15 JAC @ TEN game logged its simulation onto the 11-29 rematch's ticker (write-once, inside the
  deep-weight read's 100 games: reported in the rule report's section 9, not corrected). Every NFL join now needs the
  game's Eastern date (one day's slack), an undated call takes a pair only when Kalshi lists it once (the frozen
  `nfl_dfs_sim` preseason path), and `nfl_game_sim._build_board` logs model, `nfl_deep` and `nfl_book` rows only for
  a game provably pre-game (`pregame_loggable`: ESPN "pre", a real kickoff -- not the Kalshi-built schedule's 23:00Z
  placeholder, `date_approx` -- still ahead). A game in play still shows its price on the card; nothing is logged.
- **The NBA / NHL seasons** (2026-10-17, `pro_season.py` rules + Monte
  Carlo, `pro_season_job.py` the job and the board): NHL three per division +
  two wildcards, the division bracket, points then RW, ROW, W, head-to-head,
  goal difference; NBA top six, the 7-10 play-in, two-club and multi-club
  tiebreakers with the restart. Replaying every real result of 2023-24 to
  2025-26 reproduces ESPN's final conference order place by place and the
  NHL's real first-round pairs (`research/pro_format_check.py`; three
  committed fixtures replay offline in the guards). **ESPN's NBA
  `playoffSeed` is POST-play-in** (the two clubs knocked out keep their
  regular-season order). Results and schedule come from ESPN's MONTHLY
  scoreboards (`espn_games`; a date range answers 400, a year stops at 1,000
  events); the NBA Cup final (competition type CC) is the one Cup game outside
  the standings. **The NHL plays 84 games a club from 2026-27**
  (`games_per_club`). Each ordered pair is priced at the board's validated
  probability (NBA production, calibrated; NHL 0.5 production + 0.5 deep
  engine, whose games give the overtime/shootout split); 10,000 seasons from
  the real standings in a niced child (`run_isolated`, HEAVY_BUILD, PC-first;
  deep jobs `nba_season` / `nhl_season`). **The NBA's level is Kalshi's
  win-total ladder** (median and IQR of books within 10c: a dead book's "mid"
  read Portland 65+ wins at 49.5%), each club's strength SD from its ladder's
  width; the NHL draws each club's strength every season with SD
  TAU x sqrt(K/(K+g)), TAU chosen by `research/pro_season_backtest.py`. The
  board prices the series Kalshi actually lists (`SERIES`; Kalshi's
  WAS/GSW/NOP/NYK/SAS/UTA map to ESPN's codes only when the code is not
  itself a club that season), edges net of fee on YES and NO. ESPN's bare
  `/standings` serves the PRESEASON until opening night: both boards read
  `seasontype=2`. Report: `research/reports/pro_seasons.md`.
- **NFL Classic late swap** (2026-12-22, `nfl_lateswap.py`, `static/nflsaved.js`, guards
  `tests/guards_auto_nfl_lateswap.py` LW1-LW5 and LWU; the owner: "Yes go for it we need it"). The inactives come out 90
  minutes before EACH game, so on Christmas (11:00, 2:30, 6:15 MT) the news about two games of three lands after the lock.
  - ☆ Save stands on every classic lineup (the sheet's, the tournament board's, one typed in the evaluator). The Saved
    lineups box tops the NFL DFS view; one tap answers at once, "Late swap" asks again.
  - Two answers, never blended. `fix` replaces whoever is out and moves nobody else, keeping the stack's shape when a
    legal lineup can. `better` leaves the quarterback and the men stacked with him alone and says "leave it" under a
    projected point (`WORTH_PTS`, a display rule, not a measurement): a pure projection search would trade a tournament
    stack for half a point. Any open spot can also take any playable man (past our depth gate too, marked).
  - Projections are the lineup sheet's own (`lines`: Sleeper's weekly lines, no simulation, at most 10 minutes old);
    DraftKings' statuses are asked for again after 2 minutes and dated by when DraftKings ANSWERED (`dk.players_read`):
    a copy the PC relayed can be half an hour old, and stamped "read now" it would hide an inactive list. The page says
    its age from ten minutes on. The sheet's roster gate says who may come in, and an unread depth chart is said, never
    silent. A man with no projection is flagged, never called out (a name Sleeper spells another way).
  - The search is exact (a knapsack bound, held to a brute force: 10 ms on Christmas's slate), on one clock for the
    whole answer (`SOLVE_S`); one that ran out of time says so, never "no legal lineup". His own tight end may stay in
    the FLEX; a newcomer never goes there. Classic only: DraftKings has no late swap in Showdown. Vigil never touches
    the entry.
- **DFS information sources** (2026-10-18; each rule written before its
  numbers). **Recent usage SHIPPED** (`nfl_usage.py`, from 2026 week 7):
  inside `nfl_dfs_sim.weekly_games`, before `nfl_recon`, each team's
  targets and carries are re-split q = 0.7 Sleeper's share + 0.3 the trailing
  allocation (target share over 6 games, carry share over 3, from Sleeper's
  own box scores in the deep store; players with two games for THIS team
  split the share Sleeper gives them, the rest keep Sleeper's). Team totals
  never move; catch rate and per-touch figures stay Sleeper's; `proj_pts`
  moves by the PPR change (the legacy sim pins to it). 2025 test: targets
  -0.0049 +/- 0.0011, carries -0.0032 +/- 0.0015 per team-game in log loss;
  air yards (WOPR) lost to plain share (`research/reports/nfl_usage.md`,
  which also covers the absent-lead-back case). **Weather FAILED** stage 1
  (wind, rain, cold vs Sleeper's team lines and the FG curve, 2025): the
  forecasts (`nfl_weather.py`: stadium table by ESPN venue name, baseball's
  `weather.get_weather`) show on the DFS tab as information only
  (`/api/nfl/weather` reads the log, never fetches); a wind-only stage 2
  (`research/nfl_weather_stage2.py`) is read once after 2026 week 18 and
  needs the frozen pre-game forecast to agree (`research/reports/nfl_weather.md`).
  **Kalshi's player props** are logged by `nfl_props_log` (the recorder,
  every 30 min): ladders, implied means, Sleeper's projection and the
  stadium forecast per game, FROZEN from five minutes before kickoff
  (deep store `nfl_props_<season>_wNN`); `research/nfl_prop_anchor.py`
  chooses a blend on weeks 6-7 and tests it on 8-10 -- until it passes,
  nothing reads the props. **The real fields** (`dk_standings.py`): the
  owner drops DraftKings standings exports into `pc-standings/` on the PC
  (gitignored: 170 MB each, and they name every entrant);
  `pc_worker._task_standings` summarizes each once under `cl_field`'s
  definitions (reproduced exactly on week 1's 832,342 entries) into the
  deep store (`dk_field_<cid>`, `dk_field_index`), the deep sync ships them,
  and the server only reads them (`/api/dfs/fields`, the tab's Real fields
  card). `research/field_refit.py` decides the CL_* field constants on week
  7+ Sunday GPPs (fit 3, test 2); until then nothing changes a board. **Read
  2026-12-22** (weeks 10-12 fitted, 13 and 15 tested; its code took any day and
  was corrected to the rule's Sundays before the read): the stack mix, the
  salary spent and the defense against its own quarterback pass BY THE LETTER;
  only the stack mix SHIPPED (2026-12-22, the owner's yes: `CL_STACK_DIST` 0.137 /
  0.505 / 0.334 / 0.024, ENGINE 11; the crowd's stack error 10.2 -> 1.8 and
  7.5 -> 5.2 points). `CL_DST_VS_OWN_QB` is the share that does not
  AVOID it, not the share that plays it: the crowd already played it 0.39-0.45%
  against a real 0.29-0.37%, and 0.0035 would make it 0.01%. `CL_SALARY_USED` steers
  only the calibrated draw since the optimizer field: $49,861 moves the crowd's mean
  $22-90 of a ~$750 gap, which needs a salary term in the steered field and its own
  test (`research/reports/field_refit.md`, `research/field_refit_effect.py`, guards FR).
  **From away** (2026-10-19): an export the owner sends to a session is
  summarized there exactly as intake does and only the SUMMARY is committed
  (`research/data/dk_fields/`, `final` in it). `dk_standings.listing`/`summary`
  read those beside the deep store, a committed summary winning, and a
  look-back stored before its field arrived is recomputed once
  (`dfs_hindsight.due`). The export itself never enters git.
  **Football hindsight** (`dfs_hindsight.py`, run from `dfslog.tick` after
  grading): the tournament boards' top lineups are logged at lock
  (objective `tourney:<list>`, kept OUT of the builder's correction fit);
  each settled classic draft group then gets, once, the best lineup on the
  real points (the sheet's own optimizer, so the sheet's rules -- not
  necessarily DK's true optimum; 1.1 s measured on week 1's 746-player pool),
  every logged lineup's share of it and its finish in the real field (the
  standings summary's rank knots), Sleeper's pre-kickoff projection vs the
  box stat by stat, and an ESPN box-score cross-check (dfs_actuals sport
  `nfl_hindsight`). Week 1, checked: best 292.1 against the Millionaire's
  273.98 winner; the board's top lineup 205.4, about 12,107th of 832,342.
- **The Matchups tab** (2026-10-23; every piece reviewed by a Fable agent and the
  orchestrator until both agreed, `research/reports/matchup_agreement_log.md` and
  `research/reviews/`). Offense vs defense for NBA and NFL player props.
  - **Shared parts:** `prop_value` turns a model probability and a Kalshi book into
    fee-in EV at the ask, with labels (high probability, +EV, robust +EV, strong fit,
    low evidence).
    - `thin_book` / `stale_quote` qualifiers stand in for a +EV label on a book that is
      not believable or a quote over 600 s old.
    - Robust is refused on a zero-width band.
  - **`prop_dist`** holds the ladder distributions. **`kalshi_nba_props`** reads
    KXNBAPTS/REB/AST/3PT/PRA and their fees. Its event ticker is AWAY then HOME on the
    Eastern date. A player who never plays settles at a fair price, so every
    probability is conditional on him entering.
  - **NBA engine** (`nba_matchup*.py`):
    - ESPN play-by-play cut into player-games, with as-of profiles from strictly earlier
      MT dates.
    - Validated on 2024-25 and tested once on 2025-26 by a hashed rule
      (`research/reports/nba_matchup.md`).
    - Overall defense allowed and teammates out ship in every market. Position
      allowances ship for rebounds and assists. Style x concession and comparable
      opponents ship for rebounds only; for points, assists and threes they measured
      nothing and show as weight 0.
    - Teammates-out reads the box in research and ESPN "Out" in production, so its gain
      is an UPPER BOUND (`research/nba_absent_reasons.py`).
    - Kalshi's tight books beat it (0.542 vs 0.556 log loss), and betting its edges lost
      14%.
    - `dk_fp` beats DK's average (MAE 8.16 -> 7.81) but feeds no builder: Vigil has no
      NBA lineup builder. It shows on the tab.
    - The replay never takes in the owner's MT today, because `board()` refuses a date
      the book holds. The job therefore runs every six hours, not nightly.
  - **NFL**:
    - **Data:** `nfl_matchup_data` / `_profiles` hold nflverse pbp, participation and
      FTN (credit "FTN Data via nflverse", CC BY-SA). Participation is published after
      the postseason, so 2026's coverage is prior-season only.
    - **Model:** `nfl_matchup.py`, `research/reports/nfl_matchup_model.md`. Nothing about
      the defense beats Sleeper's line out of sample: coverage, shells, blitz, box,
      position allowances, similar defenses. The man/zone target split is real but adds
      nothing past Sleeper.
    - **What ships:** only a game-script term on passing TDs (weak evidence). The DFS
      hook does not ship.
    - **Calibration:** low-threshold rushing yards run high for RBs (10+ 0.86 vs 0.67
      hit). The line-dependent fix failed its own 2025 gate, so the slate says so.
  - **Serving:** `matchups.py`.
    - A slate is built in a niced child under HEAVY_BUILD, today or tomorrow MT only.
    - It is published as an index (the scanner's lines) plus one boardshare piece per
      game. One NBA night is 13-19 MB whole.
    - An empty or failed build never out-freshens a full board. It is backdated, retried
      after 120 s, and the PC's `pc_board` never publishes one.
    - "market better on record" mutes the EV of any +EV line in a stat where Kalshi's
      pre-game price beat the engine (NBA tight books; NFL 2026 frozen lines).
    - Deep jobs `nba_matchup` (6 h) and `nfl_matchup` (daily; backfills once, with raw
      files dropped, any of the two prior seasons the daily rule does not read itself). Guards: `tests/guards_{prop_math,nba_matchup,nfl_matchup_data,nfl_matchup_model,matchups}.py`,
      run from combo_audit_guards' MX section.
- **The NFL rushing model** (registered 2026-10-29 02:13:45 UTC; every piece reviewed by
  Sonnet, Opus and Fable agents until all agreed, `research/reviews/nfl_rush_*`,
  `research/reports/matchup_agreement_log.md`).
  - **Data** (`nfl_rush_data.py`, `nfl_rush_profiles.py`, `research/nfl_rush_dataset.py`;
    `research/reports/nfl_rush_data.md`): aux stores beside the matchup stores (on-field counts,
    PFR advanced and snaps, NGS, injury reports), as-of RB and QB profiles shrunk by measured
    split-half k. **Licence default**: PFR and NGS are DISPLAYED with credit and never enter a
    fitted feature (`RP.SOURCE_OF`, `RP.restricted`); the owner's call on them is still open.
  - **Model** (`nfl_rush.py`, `research/nfl_rush_model_{frame,fit,rule}.py`;
    `research/reports/nfl_rush_model.md`): opportunities x efficiency as compound distributions
    -- RB carries, yards and receiving; QB designed runs, scrambles, sneaks and kneels (sacks are
    not rushing, kneels are) -- with Sleeper's line as the level (no intercept), walked up a
    35-decision ladder (Sleeper -> overall defense -> RB/QB defense -> concept/front -> designed
    vs scramble -> full).
  - **The test** (`research/data/nfl_rush_model/prereg.json`, block 92a99b8e): chosen on 2025;
    2026 weeks 1-6 can only block; then each kept group is KEPT or reverted ONCE by the
    prospective window -- every game after the registration through week 11 (to 13 while under
    40 games), read from a registered tree after the window's last game + 48 h (the runbook is in
    the report). A real effect at the 2025 gate's edge survives that window about half the time.
  - **The result (read 2026-10-29): NO group passed its 2025 gate, in any of the 8 markets** -- nothing
    ships, the prospective window has nothing to keep (validate.json e8df86cb, report section 9).
    Reviewed (Opus, Fable): valid records, reproduced to the digit, not a defect -- and a statement
    about POWER: the gate needed ~0.17-0.20 per SD on RB rushing yards, two to three times the largest
    term the training seasons carry. Say "no group passed its pre-registered test", never "the market
    cannot be beaten"; a retry needs pooled seasons or a lower-variance statistic. Descriptively,
    2026's rushing outcomes ran UNDER Sleeper's frozen line on every market (RB rushing yards -4 to
    -5 a row).
  - **The board hook is inert until `research/data/nfl_rush_model/coefs.json` exists** (the board
    byte-identical without it); `nfl_rush.load_coefs` refuses a file whose record chain breaks. The
    export ships nothing but would still switch on display-only content (+11% board, ~1.7 s a
    build). The owner said not now (2026-10-29), so it is committed as `coefs_export.json` and the
    breakdowns are one rename away.
  - **Custody**: the registered dataset's CSVs and both frames carry PFR/NGS-derived columns, and
    the 17 registration-era deep pickles hold raw feeds: none is in this public repo
    (`.gitignore`). prereg.json pins each by sha256 (the pickles also by content digest, so a
    fresh nflverse rebuild verifies); the owner holds the archive (sent 2026-10-29); the week-6
    props log is on sim-history. Restore them into the WORKING tree before any command.
  - `matchups.nfl_data_job` refreshes the rushing aux beside the matchup stores (prior seasons
    backfilled one at a time, a weekly retry marker). Guards: `tests/guards_nfl_rush_{data,model}.py`
    in the MX section.
- **The Matchups record** (2026-10-29, `mx_record.py`; design and build reviewed by a Fable
  agent, `research/reviews/matchups_record.md`). The owner: "add a record to the match up tab
  for both nfl and NBA ... grade itself and tune itself based on results."
  - **What it keeps**: the background owner reads the published Matchups INDEX (whoever built
    it) every 10 minutes and keeps ONE row per Kalshi ticker: the first pre-game sighting (never
    changed) and the last (the close, until the start). A sighting's moment is the LATEST of its
    quote, its build and the published file's mtime (the server's clock: a PC whose clock runs slow
    cannot pass a build after the start off as pre-game); a game without a readable start proves
    nothing pre-game. Kalshi's figure is kept only off a fresh quote (600 s). Standard series
    only (a *PROT twin's scalar is a refund). Kept: the engine's figure (`p_raw` when tuned),
    Kalshi's de-vigged mid off a believable two-sided book, the labels as a bitmask, and for a +EV
    line on a fresh quote the cost on the side its labels read (`label_side`: the NFL's strong-fit
    side, else the larger-EV side, else YES -- grading NFL picks on best_side graded a fit-side NO
    on YES).
  - **Grading**: one `/markets?event_ticker=` call per event, paced, oldest first; an event tried
    and unsettled waits `RETRY_S` (1,800 s), and the first refused fetch ends the pass (it was already
    retried three times: the rest would be ~120 requests into a rate limit). yes/no is scored at grade
    time (log loss, Brier, the one-contract result fee in); SCALAR -- a player who never played,
    settled at the pre-game fair price -- is a void, counted, never scored; seven days unanswered is
    dead. Dates are Mountain-time sports days (`_DAY`, game_ts - 7 h: UTC dates split one NBA night
    in two and doubled the date floors).
  - **Tuning**: per sport x stat, a Platt on the engine's figure, fitted on graded closes within
    2 h of the start, each rung weighted 1/rungs (a ladder is ONE forecast); adopted only when it
    beats the engine OUT OF SAMPLE (forward chaining over dates, > 0.001 nats and > 2 SE clustered
    by game, over at least 30 scored games -- right after the date floor the chain scores a day or
    two, and 2 SE over 4 games adopted a calibrated engine 6.5% of looks) past 300 ladders over more
    than 10 dates, damped by days/30, refused unless increasing. The decision is STICKY (a look
    comes every 6 h all season): a tuned stat keeps its Platt while the gain stays above 0 and 1 SE. The
    blend with Kalshi's mid is fitted and REPORTED, never applied (priced against the mid it was
    fitted to, its EV is ~0 by construction). Applied at build time (`matchups.produce`, server
    child and PC alike) with each engine's own value and label helpers; the index carries `p_raw`
    and `tuning`. A synthetic season (96,000 rungs) fits in ~11 s a stat in pure Python
    (`_agg`: equal rows are one weighted row, exactly).
  - **Kalshi's side**: a stat whose live engine-vs-book record is DECIDED (`mx_record._decide`: 10
    dates AND 30 games, 2 SE by game) replaces the static research figure in
    `matchups.market_record`, either way -- the "market better" mute lifts where the engine earned it
    and holds where Kalshi did. The tab's bold call is that same decision, never a looser one.
  - `/api/matchups/record?sport=` is SQL sums over per-row scores (never a fetchall); the tab's
    Record view. The fit runs inside `calibrate.write_params` (next item). Guards:
    `tests/guards_records.py` (the RC section).
- **One calibration, every process** (2026-10-29, `calibrate.write_params`). The PC's predlog.db
  is never graded (`predlog.start` runs in app.py only), so every `calibrate.apply` on the PC was
  the identity -- and the server serves the PC's boards (uncalibrated NFL / college / NBA / NHL
  games). The background owner now fits every registered calibration, the combo maker's blend
  weights and the Matchups tuning ONCE every 6 h, in a niced child under the heavy-build gate
  (`mx_record.tick`), into `calib_params.json` beside predlog.db (gitignored); every process reads
  that file (`file_params`), and the PC fetches it before each cycle and boards pass
  (`pc_worker._fetch_params`, `/api/calibration/params`). No file, or one past 48 h, or a model
  registered after the file was fitted: the old per-process fit.
- **Carried predictions** (2026-10-29). The boards that log inside their builders (NBA/WNBA,
  NHL, NFL, college, soccer) also carry those rows beside the board (`predlog.carry`,
  `plcarry_<key>`); the boards sync ships them and the server logs them from its copy
  (`predlog._harvest_carried`), only rows whose event START is known and still ahead. Before
  this a PC-built board reached the server's record only when the server rebuilt it as the
  fallback. Golf carries too since the accuracy batch (below), its start ESPN's event date
  (midnight ET of round one's day). NBA/NHL/soccer rows now log their start, so their closing
  snapshots run to the start, not midnight ET of the day.
- **NFL and college game models against the market** (2026-10-29,
  `research/reports/game_xref.md`: a Fable agent's study, its figures reproduced from its rows by
  the orchestrator and every item agreed, section 8).
  - **Cross-referencing adds nothing to the price.** The drive sim, the PD ratings, ESPN FPI and
    Sleeper's points, alone or stacked, add nothing to the closing line for either sport (every
    stack failed walk-forward). Do not add them as features.
  - **College** (`cfb_board`): the drive engine compressed every margin (actual on engine slope
    1.37-1.44) and played every game at 27.5 +/- margin/2 a side (a 56-point total, SD 2.3,
    correlation -0.09 with the real one). The headline is now Phi(fair margin / 18) when priced
    (-0.016 +/- 0.002 nats, 4+ SE each season) and the calibrated Phi(model margin / 18) when not
    (the "cfb" calibrator is fitted on that figure). The simulated margins are centred on that
    margin and the totals on Kalshi's implied total (`kalshi_cfb.implied_total`), with unbiased
    integer rounding (`_centre`: a fractional shift leaves every whole-number rung where it was),
    before the ladders, the ATS cover, the maker's legs and the expected score read them. The
    card's total is Kalshi's (`exp_total_src`). No total lean is filed (`cfb_tot` keeps its history)
    and `cfb_total` is no longer logged. The ATS pick is now the model's lean at its weight (51.0%
    on 2024-26, no edge either way) instead of the underdog 95% of the time. The season sim (CFP
    odds) still plays the compressed engine: untested, unchanged.
  - **NFL**: the drive sim trails the closing favourite by 2-3 points over 2024-26 (65.0% vs
    67.6%; 2026's first 107 games 59.8% vs 63.5%), and no tuning closed it (a fitted temperature
    and margin/total scalings each made the next season worse). The market anchor (0.3 sim +
    0.7 close) FAILED its own rule (2026 reversed inside 1 SE) and is a registered test (section
    8.3: weeks 9-18, read once, not before 2027-01-12). The NFL record shows Kalshi's favourite
    and log loss on the same games (`store.market_benchmark`). The combo maker's game legs lean
    on the market: `nfl:Spread` 0.3 and `nfl:Total` 0.2 (the sim's walk-forward weights beside
    the close were ~0 and negative); the moneyline keeps its live fitted weight.
  - Registered for later (section 8.4): the college unpriced total (item 5), the anchored sigma
    and engine dispersion (6), the NFL late-season PD blend (7), the NFL total level off Kalshi's
    ladder (8). Never hand-set a margin expansion or a total shrink.
- **The accuracy batch** (2026-10-29; the owner: "look through and talk through any updates we
  don't have that would give us better simulation accuracy"; a Fable agent's survey and the
  orchestrator's, reconciled in `research/reports/accuracy_gaps.md` section 13, the build in 13.4,
  guards `tests/guards_accuracy.py`, section AG).
  - **The book beside Kalshi.** `predlog.book_probs` reads DraftKings' (or ESPN BET's) pre-game
    moneyline off the ESPN competition each schedule parser already holds (ESPN calls the latest
    pre-game line `close`; never a "live" provider, never a game past "pre"), and `book_row`
    refuses a start unknown or passed (the schedules are cached) and a row with no Kalshi price
    beside it (the read compares the two in the same row). The NBA, NHL, NFL (regular season)
    and college boards log it beside the model's row, same pass, same Kalshi price, to shadow buckets
    `nba_book`, `nhl_book`, `nfl_book`, `cfb_book`, carried. Nothing reads them until the registered
    13.2 read (10 dates and 150 games a league): only there may the book replace Kalshi as a level.
  - **NBA and NHL headlines on the measured weight.** The win% is `model_trust.anchor`: w x model +
    (1 - w) x Kalshi's de-vigged moneyline, w = `model_trust.weight(league)` (backtested; moved only by
    `refresh()`, never by hand). Spread and total rungs read the same w against their own de-vigged
    price (`model_trust.rung`, the YES ask where one-sided) even when the moneyline is one-sided;
    best bets and the cross-sport combo read the rung headline (`pct`). The model's own figure stays
    on the card (`p_home_ours`, `model_pct`) and is what predlog logs -- the record grades the model,
    not the headline. The weights travel in the shared calibration file (`calibrate.compute_params`
    "trust", plain numbers): `model_trust._record` reads this machine's store, then the file, so a PC
    without its own record anchors at the server's measurement; an anchor served the 0.20 default
    is ledgered `TRUST-default`.
  - **The record's plumbing.** UFC rows carry Kalshi's de-vigged price (`mkt_win`); a fight is logged
    only before its card's day (the ticker's day, `_event_ts` -- UFC close_time is a backstop weeks
    later), and the raw model goes beside the blend to shadow `ufc_model`. Tennis logs pre-match
    rows only (`in_play` or no readable start skipped; the start is Kalshi's `occurrence_datetime`,
    on the raw `/markets` rows -- `kalshi.markets_for_series` does not return it), the raw model to
    shadow `tennis_model`, and `/api/sharp` splits
    both tennis buckets by series (`predlog.by_series`, SQL sums). Golf rows carry the two-sided YES
    mid, Kalshi's close and the start, logged before round one only, and carried. Racing has no
    bucket: deferred to the 2027 openers (13.4: the boards keep only the model's top drivers and
    match prices by name).
  - **ESPN's projections beside Sleeper's** (N1): `nfl_props_log` keeps them in `store["espn"]`
    (same name key and freeze; pages of 50 sorted by the week's projection, stopped under 0.5
    points, at most every 3 h; stat ids checked by rebuilding ESPN's PPR to 0.01 on four players).
    Read by nothing until the registered read after week 18 + 48 h.
  - **The DFS engine's own weight**: `nfl_dfs_engine.DEEP_WEIGHT` 0.30, the weight it was tested
    at, so `nfl_game_sim._DEEP_WEIGHT` can be judged on the live record (13.2) without moving it.
  - **Registered reads, dates fixed** (13.2): B1 NBA last-season prior on or after 2027-01-02; B4/H2
    deep weights at 400 graded shadow games a league; NFL deep weight at 200 graded `nfl_deep`
    games (asymmetric: a null sends it to 0); C1 at 10 dates and 150 games; N1 after week 18 + 48 h;
    N2 weeks 10-16; G2 and C3 replays (C3 before 2026-12-06); tennis blend per series in December.
- **The NFL game viewer** (2026-10-29, `nfl_viewer.py`, `static/nflview.js`; designed, built and reviewed with a
  Fable agent, `research/reports/nfl_viewer.md`). The owner: "view the most average play ... for every game ...
  play by play", tapped from the NFL card ("Watch the typical game").
  - **The typical game.** The deep engine plays the matchup 5,000 times on the board's own profiles, each game on
    its own seed (`game_seed`, crc32). The viewer opens on the game nearest the medians of margin, total, each
    side's net passing and rushing yards, turnovers and plays (`DIMS`, scaled by SD), among the games won by the
    side the MEDIAN margin favours. Ties are excluded; a median of 0 is a pick'em.
  - **Beside it.** Ten other games ("Another sim") and a per-down table over all 5,000 games. The header's
    probability is the BOARD's deep figure, never a rate of the viewer's own games.
  - **The log is passive.** `play_game(log=)` carries the log in the state dict, and every hook tests
    `is not None`. A guard plays every box identically with and without it.
  - **Names are drawn after the game**, on their own generator.
    - Source: Sleeper's week (offence, IDP, kickers); out-type tags are never drawn.
    - A defender is named only on a certain event: the tackle that ends an in-bounds non-scoring play, a sack, an
      interception, a lost fumble, a return touchdown. No breakups, no missed tackles (the owner's call).
    - Kickoffs and punts are spots. An interception or fumble is told as where the defence takes over (the
      engine draws the net spot, never a return length).
  - **Where it runs.**
    - The PC builds in its boards pass (`pc_build`, a niced child, 150 s a pass); a piece is rebuilt at 12 h.
    - The route reads only. A missing upcoming game is built in a niced child under HEAVY_BUILD.
    - Nothing within ten minutes of kickoff is built. After kickoff a piece is the pre-game simulation, marked
      as such for a week (`SHOW_AFTER_KO_S`; it closed at +4 h until 2026-12-07, before a night game had even
      ended -- the owner wanted a finished game's player means), then refused; the card keeps its button on games
      in play and on final games for 7 days ("The pre-game simulation: typical game and player means"), and a
      started game's header reads only the piece's own pre-game build (`h.board`): the card's deep figure is
      recomputed after the game from profiles that hold it.
    - One boardshare piece a game (`nflview_<season>_wNN_<AWAY>_<HOME>`, in `_KEEP_LONG`), with the games inside
      as JSON text; the route sends one.
  - **Engine findings** (the report's section 6).
    - A sack's net gain could carry the ball past the goal line without a score (3.7-3.8% of games). It is now
      stopped at the 1, as this engine's pre-snap penalty is (-0.056 points a game; home-win rates within
      +/-0.3). The screen marks every sack that nets yards as an artifact until the refit below.
    - `research/nfl_deep_fit.py` reads a failed fourth down's end spot in the NEXT team's frame (ESPN does not
      flag a turnover on downs). The sack table therefore holds 30-yard gains, and the down-4 cells hold 15-yard
      losses (a stopped fourth down in a team's own territory can even read as a conversion). This is NOT fixed
      here: a refit moves every deep number, so it is its own change, registered for 2026-11-06 with the
      walk-forward re-run (the report's 6.2).
- **The DFS player picker** (2026-10-30, `research/reports/dfs_picker.md`; designed with a Fable agent, the build
  reviewed by Fable (round 1) and an Opus agent (round 2, Fable out of credits), every item agreed). The owner:
  "exclude player ... force captain ... It would create all lineups with those players forced into the lineup. Of
  course the automatic builds would do all available players anywhere."
  - **Where.** The lineup sheet's Run and Build on the PC take a `pick` -- `{exclude, force, captain}`, always its
    own key (`exclude` on `/api/simulate/dfs` is GAMES). Nothing on a schedule reads one: the PC's own boards,
    the look-back and the hindsight record (`picked:<objective>`, `_BOARD` skipping `_pick`) see the builder's
    lineups only.
  - **The FIELD is never picked.** The public still plays the man excluded and never the man forced past the
    depth gate. The sheet's contest sim takes `field_players` and a floor pinned to the unpicked optimum (the
    classic sheet's field hash is equal; the showdown sheet's floor comes from its unpicked search, which is
    unseeded). The classic board keeps its first solve, field and `opt_pct` exactly; its candidates come from a
    SECOND solve over the picked pool, picked steady columns and grafted draws (`graft`, never bringing an excluded
    man), and the board stamps how many of each solve's answers hold the pick (`pick.second_solve_held`,
    `steady_held`: all of them, since a forced man carries 4x a stack pair's bonus and the solver never trades
    him for the pair's catcher; `_safe_pairs`' `fits` keeps each pair buildable beside the forced men -- the solver
    holds one tight end, four receivers, six backs and receivers -- pinned directly, since no board count sees it). The showdown board narrows only `entry_ok`/`cpt_ok`; a forced man its universe cap would
    drop is refused (dropping the next extra instead moved the field). A forced man must be projected, and on a
    board already a field extra gated by the depth chart's RANK only (one more row in the sampler's pool changes
    the field even masked out; a roster or off-chart gate is refused, as on the sheet).
  - **The sheet's search** (`nfl_dfs.optimize(fixed=)`): forced men are SEATED, not just biased (+1,000 alone
    answered "no valid lineup" beside a legal 124.3), and a picked fill holds a salary reserve and chooses the
    quarterback, his stack and the bring-back before the slots; exact against a brute force on 225 random
    feasible picks (`research/dfs_picker_stress.py`). With any ONE of the seat, the reserve or the bring-back
    recount removed, the guard file's brute-force check stays exact (the cheapest start and the polish repair it on
    a pool that small; the stress harness missed 7 of 225 only without the recount), so each mechanism has its own
    guard (`_fill_checks`) -- a brute-force check alone cannot see them. A showdown captaincy counts the bias once
    (1.5x outranked every other captain), a forced captain's multi-entry is his n best distinct fills, and a picked
    captaincy draws 2x the fills.
  - **House rules vs the owner's picks.** DraftKings' rules are never waived. Ours (the depth rank, the team cap
    -- per team -- the punt's role, the showdown construction and captain rules) bind the free slots and are
    waived for the forced men only, each named on the result (on the showdown board, beside a free captain too).
    A forced defense facing a forced offense, a roster-shape break, a quarterback whose catchers are all excluded,
    or a pick that leaves no lineup we may enter is refused with the rule named, never a board of empty lists.
  - **The queue.** A picked Build is checked on DraftKings' pool by arithmetic (`nfl_dfs.pick_resolve`) when
    queued; Sleeper's side when the PC builds (`queued_attempt`). `pc_worker._picked_builds` builds the
    `..._pick` board first each cycle, under the plain path's showdown window (eight days, one game) and with the
    second solve in `_cl_sims`' estimate; a press the PICKER refused ("player picker: ...") is tried again every six
    hours, or half the time left to lock when sooner, or on a new press (`_PICK_RETRY_S`), never every cycle, while
    any other refusal (a roster lookup down) is tried again next cycle as the plain builds are. The automatic paths
    never see a picked request (`_split_picked`) and a window is consumed by the plain build only. Served on
    `/api/dfs/tourney?dg=&pick=1`. Guards: `tests/guards_picker.py` (section PK).
  - **Roster rules and portfolio caps** (2026-11-26, `dfs_portfolio.py`; the owner's priorities 5 and 6). The same
    `pick` carries `rules` (QB + N receivers, a bring-back required or forbidden, a team maximum, a minimum salary)
    and `portfolio` (a player cap with per-player overrides, a cap on the team an entry is built around -- the
    quarterback's, or the captain's -- and the most players two entries may share), percent of the entries, at
    least one entry for any cap above 0. Our entries only, never the field (a board with them keeps its field
    exactly); conflicts among the owner's own choices are refused at the queue with the rule named
    (`pick_resolve`); the stack and bring-back are classic-only. The caps are a constraint INSIDE
    `dfs_tourney.greedy_cover` (`limits`, held at 5, 10 and k entries; the best feasible candidate each step; a
    starved cover stops short and names the cap); `limits=None` is the old loop line for line. The sheet's search
    takes the rules (`_opt_rules`: under them the reserve fill and three polished starts a stack team; exact
    against the brute force) and its multi-entry the caps (`SheetCaps`). Every portfolio, capped or not, carries
    `concentration` (display only; `static/dfspick.js` dfsConcentration is the same definition for the prefix on
    screen). Guards: `tests/guards_auto_portfolio.py`.
  - **Exposure diagnostics** (2026-12-16, handoff 8.2; guards `tests/guards_auto_exposure.py` EX1-EX5). Every
    tournament portfolio also carries `exposure` (`dfs_portfolio.exposure_diagnostics`, the card's "Why these
    players?" fold): per player his projection, best-lineup share, field ownership, exposure, the top-1% coverage
    lost without every entry holding him (`dfs_tourney.leave_out`, from the cover's own rows AFTER the cover:
    `portfolio_vs_field(diag=)` moves no pick; skipped past `DIAG_MAX_ENTRIES` 40) and reasons by fixed rules.
    In-sample, display only. A player's exposure can exceed his best-lineup share by design: the cover buys top-1%
    finishes, not single best lineups.
- **Player eligibility** (2026-11-27, `dfs_eligibility.py`, `research/reports/dfs_eligibility.md`; the owner:
  "let the simulator determine whether a player belongs in a lineup rather than ... an occasionally inaccurate depth
  chart"). Three modes; production stays `conservative` (today's depth gate; guard EL1). `adaptive` admits a
  depth-gated man when his projection and recent (or pre-absence) target+carry share give at least the chance of a
  starter-level game the weakest 5% of kept players have (rule committed first in 3dae0ec; fitted 2022-24, tested
  2025); `unrestricted` takes every active projected man. Hard exclusions (inactive, Out/IR/suspended, no roster, no
  projection) never lift, no projection moves, PFR/NGS are not read; the new modes add players only from the field's
  own extras, so the field and every field figure stay byte-identical. DEN @ PIT: every mode chose conservative's
  exact best lineup and 20 entries (paired differences 0); best-lineup coverage 44.5 / 56.9 / 59.0%; Pittman
  admitted by adaptive (flagged returning: missed 6 games) but in no mode's lineups. History (could-have-built only:
  past boards are unseeded): the real best lineup buildable on 6 / 8 / 10 of 20 showdowns and 6 / 9 / 12 of 12
  classics. The house rules audited: the $11,000+ captain rule blocks the best lineup in 28% of DEN @ PIT worlds and
  lifting it raised the 20 entries' top-1% by 1.1 points (4.7 SE); no DST beside the other team's captain 12.6%, no
  K/DST captain 7.8%. Any rule change gets its own registered test. A default change needs
  `research/data/dfs_eligibility/prereg.json` (12 future showdowns recorded before lock, adaptive > conservative on
  the entries' top-1% by 2 SE, not worse on cash, the owner's sign-off; due at the 12th slate or 2027-02-16).
  **Follow-up** (2026-11-28, report section 10, guards SC): showdowns are CAPTURED on the PC (`sd_capture.py`,
  `pc_worker._task_sd_capture`, between builds): a LEAD look (6-2 h before lock) and a CLOSE look (50-15 min); every
  HTTP answer through `research/den_pit_audit/netreplay.py`, every deep file as first read, a fixed seed, one worker,
  no cache/checkpoints/GPU, the commit, versions, `score_path_sig` and every file's sha256 stamped; a capture whose
  last answer came at or after lock is deleted; each is REPLAYED offline at once and must rebuild the board bit for
  bit (CLE @ LV: 99 requests, 70 MB, exact). 40 captures / 8 GB in `pc-simcache/sd-captures`; summaries to
  `/api/pc/captures` and `errors/sd-captures-latest.json`; `"sd_capture": false` stops it. The PRIMARY snapshot is
  the lead look that replayed exact, named in both registrations; a slate without one is out, never replaced by its
  close look. The store prunes to 40, oldest out, so every exact lead look in the registrations' window is hard-linked into `pc-simcache/sd-captures-primary/` before a capture can prune (`pc_worker._protect_captures`, up to 120 -- 24 until 2026-12-25, filled by the small Sunday games while the sample is the $500K+ ones; 2026-12-03: the 11-29 looks would have gone mid-Sunday 12-06; guard SC11) -- score the sample from there. The house rules have their own registration (`research/data/dfs_house_rules/prereg.json`): six rules
  each lifted alone (the $11,000 captain floor, K/DST captains, DST beside the opposing captain, two K/DST, one TE
  per team, cheap punts), Holm at 5%, the optimizer's own 20 entries on independent worlds with SEs over SLATES, the
  same 12 slates. **Kickers** (2026-12-02, `research/reports/sd_kickers.md`, descriptive): starting kickers projected
  8.07 vs a real 8.28, a kicker in the real best lineup on 5 of 9 showdowns against the sim's ~56%, the boards'
  portfolios 66% against the public's ~45% -- nothing changed; a kicker-rate change is a new registered test. The
  tab's player picker carries the eligibility mode (Conservative default; the experimental modes
  labelled 🧪); only `_picked_builds` passes a mode. Every board row carries `rare`: `best` (an integer count of
  worlds the lineup scored most, of n) beside `win` (the duplication-adjusted outright first place, a sum of
  probabilities, with and without ties), top 0.1%, and the Clopper-Pearson 95% bound 1 - 0.025^(1/n) at zero --
  from what the scoring pass already returns (`score_path_sig` unchanged, guard SC8). Scoring each capture is manual
  (~40 min a slate); a per-world count of outright first places waits for the GPU validation.
- **The 2026-11-26 sprint** (`research/reports/sprint_2026_11_26.md`): the owner's Phase 0-10 backlog
  reconciled item by item (done / partial / missing / rejected / blocked), four audits with their scripts
  (`research/sprint_2026_11_26/`), and the readability pass (`tests/guards_ui.py`, section UI: the page's
  own intro notes fold to two lines; a note a board renders at run time never does). Read its section E
  before acting on a recommendation: each needs the owner's call or a test on week 13+ games.
- **The worlds cache and the lineup evaluator** (2026-11-26; `pool_cache.py`, `dfs_evaluate.py`,
  `static/dfseval.js`; design `research/reports/dfs_cache_evaluator.md`). Production tournament boards
  are UNSEEDED (the PC passes no seed), so a picked build used to simulate different worlds from its plain
  board.
  - **The cache.** `nfl_dfs_sim.player_pool` on the engine model files its worlds on the PC's disk
    (`VIGIL_POOL_CACHE_DIR`, set by pc_worker only). The key is the call, the simulator's code and every
    input. Scores are stored as int32 hundredths only where every value round-trips; writes are atomic and
    sha256-verified; the store keeps 24 entries / 12 GB. A rebuild or a picked build at the same world count
    reads the very same games. The suite keeps the cache off (`VIGIL_POOL_CACHE_DIR=""`).
  - **The artifact.** Every tournament build leaves one: the players, the full payout tables and the field
    it scored against (`eval_artifact` on the board). A board built before this has none: rebuild it.
  - **The evaluator.** The tab's "Evaluate your own lineup" queues a lineup (`/api/dfs/eval`, small JSON on
    the server). The PC's `--eval` lane (pc_loop, every 15 s, nice 10) simulates the slate's FINAL worlds
    once (40,000, their own seed, through the cache) and scores the field on them into per-world rank
    thresholds. It then scores the owner's lineup, labelled `custom`, beside the board's own
    (`optimizer:<list>`) on those worlds: out of sample for both. Ties are not split, so EV is
    experimental; `looks` flags repeat comparisons as development data. Exact against a brute force
    (`tests/guards_evaluator.py`, EV).
  - **The GPU** (2026-11-26; `research/gpu_bench.py` on the owner's RTX 4070 SUPER: the field-threshold
    kernel 7.8x the CPU, 102.5 s vs 11.6 s + 1.5 s start-up, every bucket and threshold equal, once the
    histograms take 50 worlds a bincount -- one world a call was launch/sync-bound). The evaluator uses it
    when `"gpu": true` is in vigil-pc.cfg (`dfs_evaluate.field_thresholds`, VIGIL_GPU=1 in the eval lane
    only): every job's first chunk is recomputed on the CPU and compared cell by cell, and a mismatch or any
    error sends the whole job to the CPU (`EVAL-gpu-mismatch` / `EVAL-gpu`). Worlds per histogram call is
    `"gpu_hist_batch"` (default 50; the owner's bench read 250 at 1.3 s of histograms against 9.0 s, the whole
    kernel 20.1x the CPU, 2.3 GB VRAM -- the candidate, pending the real workload's timing). With no "gpu" key
    the evaluator lane uses the GPU wherever CuPy is installed, at 250 (`EVAL_GPU_HIST_BATCH`; the owner,
    away for Thanksgiving, could not edit the config), and every result says what computed its thresholds and
    how long (`compute`, shown on the tab). **The unattended benchmark** (`pc_worker._task_gpu_bench`, the
    cycle's last task): fixed configurations (evaluator 40k and tournament 160k worlds, batches 50 and 250) on
    the newest REAL cached slate (`gpu_bench --source cache` refuses synthetic), once per bench version, never
    within 3 h of an NFL slate's start or with the lobby unreadable, GPU skipped above 83 C (nvidia-smi), 45-min
    cap a run; reports via the PC's token door to `/api/pc/bench` (last 20) and `errors/pc-bench-latest.json`.
    Nothing the server says shapes what runs. Guards PB. **The score configuration never ran** (2026-11-27 to 12-02,
    26 identical failures, one every six hours): the bench matched the artifact's DraftKings names to the cached pool's
    Sleeper names with == (21 of the main slate's 196 differ) and looked at the newest four cache entries only. It now
    matches as the build does (`gpu_bench.real_inputs`: every entry weighed by its manifest, an older slate when the
    newest one's worlds are pruned, still real data or a refusal), and a configuration that failed runs again only
    when the newest artifact it could read changes or after a week (`_bench_slate_sig`, `_GPU_BENCH_FAIL_RETRY_S`); a
    score run whose GPU pass did not happen stays owed. Guards `tests/guards_auto_bench_match.py` (BM). **The PC's real-slate bench** (2026-11-27,
    Thursday's showdown worlds): every bucket and threshold equal, evaluator 139.6 s CPU vs 3.3 s GPU at
    batch 250 (3.9 s at 50; 2.2 GB VRAM), tournament kernel 211.5 s vs 5.1 s. **The tournament scoring pass on
    the GPU** (`dfs_tourney._score_range_dev`, 2026-11-27): the products, buckets and the field's integer
    COUNTS on the device; the per-world tables and gathers in the CPU's own arithmetic, the histogram rebuilt
    from the counts to the CPU's doubles (`_uniform_sums`: n copies of 1/M added in order) -- so a UNIFORM
    field only (classic; the showdown universe stays on the CPU); the first range's first chunk recomputed the
    CPU's way and compared, any difference or error back to the CPU (`TOURN-gpu-mismatch` / `TOURN-gpu`); the
    board stamps `timings.score_device`. The best-of-candidates tally may break exact ties differently and the
    classic board never reads it. Off unless `VIGIL_TOURNEY_GPU=1`, which pc_worker sets only when CuPy is
    installed, "gpu" is not false, and the PC's own bench config `score` (the whole pass, CPU pool vs GPU, every
    figure compared, CLASSIC slates only) found it exact for the scoring code now running
    (`dfs_tourney.score_path_sig`). Guards GS1-GS5 (numpy standing in for CuPy must give the CPU's sums exactly).
- **Showdown vs Classic on real results** (`research/dfs_format_validation.py`, report
  `research/reports/dfs_format_validation.md`). It grades every exported board on real DraftKings points
  against the projection-optimal lineup on the board's own pool. No 2-6-game classic has been graded yet,
  so the small-slate hypothesis is open. Real-field finishes need the owner's standings exports
  (`dkfield-<cid>.json` on sim-history, three contests so far).
- **The NFL coaching engine** (2026-11-27; audit `research/reports/nfl_coaching_audit.md`, R1
  `research/reports/nfl_coach_r1.md`). A SEPARATE experimental engine, `nfl_coach_sim.py` (`coach-r1.0`),
  importing `nfl_deep_sim`'s samplers: timeouts, the clock by fifteen phases x score x no-huddle,
  situational calls, kneels (victory formation a rule), spikes, the two-minute warning, out of bounds,
  onside kicks, overtime; tables `research/data/nfl_coach_tables.json` from nflverse 2016-2023 (CC BY 4.0;
  raw files gitignored). **2026 week 13 on is SEALED** (`research/nfl_coach_data.load_season` drops those
  rows) for R1's registered read (`prereg_r1.json`, commit eaca95d, read on/after 2027-01-06 by
  `research/nfl_coach_r1_read.py`, which pins `nfl_coach_sim.py` and its guard file: never edit them; R2+
  are new files). Development: the end of each half repaired (Q2/Q4 snaps inside 2:00 8.5/5.2 vs real
  9.0/5.6, production 6.6/3.8), the leader's runoff 41.9 s vs 41.8 (production 26.8). Criterion 4 (late
  win probability) is expected to FAIL for power. The owner (2026-11-27): the original verdict stands
  permanently; a SEPARATE confirmatory test on fresh games with its own error control, realism reported
  apart from winner prediction, an independent DFS validation path; nothing reaches a DFS world or board
  until validated. **R2** (`nfl_coach_sim_r2.py`, `coach-r2.0`; evidence `research/reports/nfl_coach_r2_evidence.md`,
  registration `prereg_r2.json`, commit dfc026e): the evidence audit over 2016-2025 -- head-coach pass rate over
  expected, no-huddle and pace are real team-season traits that persist only with the same coach (r 0.5-0.7
  vs ~0.1 after a change); two-point rate, halftime breaks, fatigue, adaptation to the opponent's strengths and
  any staff-vs-staff interaction showed no evidence; adaptation to in-game success is real (z 18, placebo 0)
  and registered at the decision level only; offensive coordinators have no lawful structured source. Built:
  who gets the ball by situation (role x score / field zone / down, mean-preserving, dealt snap by snap from R1's
  passive log, conservation exact), +0.8 to +1.1 nats a team-game on who carried or was targeted in
  development. H1 reads 2026 weeks 13-18 after R1's read (the owner's call on sharing those games is open), H2
  (adaptation) after 2027. Nothing reaches a DFS world until H1 passes and a separate DFS-link test does.
  **R3** (`nfl_coach_sim_r3.py`, `coach-r3.0`; `research/reports/nfl_coach_r3.md`, `prereg_r3.json`, commit 59b15fc):
  the starting quarterback's substitution, a per-drive logistic hazard in margin against time left (lead and
  deficit apart), learned on 2016-2023 with recent seasons up-weighted; +0.28 / +0.26 nats a team-game over a
  constant (z 6.7, 5.5); a pulled starter stays out (6 returns in 410 decided-game pulls); conservation exact.
  Not built (no evidence or out of R3's reach): coach-specific pull habits, a starter already out, a backup's
  play selection (real, 4.7 SE, needs R4's fork of R1's call), a persistent pull for backs (they rotate, R2
  deals it). Known miss: trailing 17-27 late, under-predicted ~2.7x.
  **R4** (`nfl_coach_sim_r4.py`, `coach-r4.0`; `research/reports/nfl_coach_r4.md`, `prereg_r4.json`, commit c569318):
  personnel-aware calls after R3's pull. Pulls are labelled injury (the play says "injured" or next week's report
  lists him) or strategic, the kind drawn from the game state; injured starters return 11.2% (strategic 1%).
  Shipped by a rule written first (3 SE fit, same sign in development): a strategic backup's dropbacks over expected
  (+3.9 leading, -3.2 trailing, -4.6 close), completion -3.0 points either kind, an injury backup's interceptions
  +1.2, and after a STRATEGIC pull the first unit sits (lead back's carry share -14.7 points, top-two targets -6.5);
  tempo, air yards and sacks refused or no evidence. R4 forks R1's loop and plays R1's snap code unedited: with no
  pull it is R1 draw for draw and R3 line for line, conservation exact. Development: +0.33 / +0.52 nats a pulled
  team-game (z 2.8, 3.5). Registered window 2026 weeks 13-18 plus 2027 (80+ pulled team-games), read on/after
  2028-01-13 after R1's. R3's trailing-late miss is trailing teams protecting their quarterback (28 of 30 strategic,
  not late-season rest); a new hazard form is an R5 candidate on fresh games. R3's report carries an erratum: its
  R3 arm's deal draws are seeded one game later than R2's (noise, not bias; the registered read stands).
  **R4 checks** (`research/nfl_coach_r4_checks.py`, R4 report section H; guards N5-T1..T3): at play time R4 reads
  only each drive's first-snap margin and clock -- injury reports and play descriptions are training LABELS only.
  Flipping the ambiguous pulls' labels keeps the lead back's sit and the injury completion shift in every variant;
  the call shifts are fragile; the development gain stays positive. **R3's seed discrepancy** cannot move its read
  (`research/nfl_coach_r3_seed_check.py`: the registered endpoints take no draw -- 185,600 draws identical, bias 0,
  power unchanged). **R5** (`nfl_coach_sim_r5.py`, `coach-r5.0`; `research/reports/nfl_coach_r5.md`, `prereg_r5.json`):
  every richer pull hazard (possessions left, timeouts, the leader's need, coach tendency) was REFUSED by its rule on
  2025, so R5's hazard is R3's form refitted on 2016-2025; the trailing-late miss is a regime change (2016-21: 30 real
  vs 31.6; 2022-26: 47 vs 20.3) and stays UNFIXED -- a corner-specific term would be a threshold by another name; it
  is a registered secondary question. R5 does ship the second unit as per-player sit decisions drawn once per
  strategic pull (lead back 0.530; each top-two target 0.478 if the back sat, 0.050 if not; fitted jointly): lead
  back sits the rest of the game 48.8% simulated vs 51.3% real (R4 5.2%), +1.34 / +1.51 nats a pulled team-game
  over R4 in development; no-pull parity with R4. Registered on the 2028 regular season (the first season R1-R4
  have not taken), read on/after 2029-01-16, 30+ strategic pulls. **Amended by the owner (2026-11-27)**: R5's
  primary read is the 2027 regular season (`prereg_r5_2027.json`, block 02d486e9; its files pinned now; criteria
  copied verbatim; read on/after 2028-01-13 after R1, R2-H2 and R4), `prereg_r5.json` byte-identical and its 2028
  read a REPLICATION. The 2027 coaching family (R2-H2, R4, R5 primaries) is reported under Holm at a family-wise
  one-sided 5% beside each test's own z > 2 verdict (`research/reports/nfl_coach_family_2027.md`: statistics
  correlate at most +0.22, R4 x R5; a shared-games pass is weaker evidence than an independent one).
  **Coaching evolution** (`research/nfl_coach_evo.py`, `research/reports/nfl_coach_evo.md`, rule committed first in
  ae6e018): walk-forward 2019-2026 wk 12 over five tables -- the clock runoff drifts (a season-level random walk
  +0.169 nats a game, z 9.8, half-life ~1 season: more clock between snaps since 2016), backs' target share
  (+0.022, z 3.9) and the pull hazard (+0.0056, z 2.5; league odds ~1.7x since 2022) drift, the call and
  no-huddle do not; pooled the random walk gains +0.147 (z 4.4) but its no-huddle loss trips the rule's 1-SE veto,
  so full history stays and nothing enters R1-R5. League drift explains a tenth to a sixth of the trailing-pull
  gap. A per-table scheme (random walk for clock, targets, pull) would be R6, a new engine version, tested
  prospectively -- the owner's call, and on which games. **R6** (approved by the owner 2026-11-27;
  `nfl_coach_sim_r6.py`, `coach-r6.0`; `research/reports/nfl_coach_r6.md`, `prereg_r6.json` block 7ef4defe, commit
  35809d1): R5 with the three drifting tables moved by the evo study's league random walk projected to 2027 --
  pace x1.014 through R1's own pace setting, backs' target odds x0.896 in the deal (league-level; may partly
  double-count usage a roster already carries), the pull +0.0095 log-odds (R5's hazard already up-weighted recent
  seasons, so it barely moves); the call and no-huddle R1's. Drift off = R5 draw for draw; R1-R5 and R5's amendment
  byte-identical. Walk-forward +0.082 nats a game (z 7.7; clock +0.055, targets +0.022, pull +0.006), negative in
  the 2019-20 folds, positive from 2021. Primary 2027 (read on/after 2028-01-13, after R1), replication 2028 with
  the same frozen tables; joint power ~0.65 at the development mean, ~0.79 at the 2025-26 level. The 2027 family is
  now four (R2-H2, R4, R5-2027, R6; Holm z 2.241 / 2.128 / 1.960 / 1.645; `family_2027_r6.py` -- the three-test file
  R5's amendment pins stands as registered). R6's report section F holds the evidence-first DEFENSIVE plan (FTN
  from 2022 under CC BY-SA, persistence before any decision model, no lawful coordinator source); nothing built.
  **Defense, step 1: persistence** (2026-11-28, `research/nfl_def_persist.py`, `research/reports/nfl_def_persist.md`,
  rule first in 70278a5, guards DEF; FTN 2022-25 credited "FTN Data via nflverse", CC BY-SA 4.0 -- derived files
  carry the credit). Each play against its same-season league cell; split-half and year-over-year against 2,000
  team-label shuffles, Holm over eight. PERSIST: blitz frequency (split-half 0.73, YoY 0.57), pass rushers (0.65 /
  0.50), box count vs the offence's personnel (0.50 / 0.47) -- all three hold with the same head coach (0.53-0.64) and
  fall to ~0.1 after a change (20 pairs: a coordinator-shaped trait no lawful source can name) -- and defensive
  timeouts in the last 2:00 (0.14 / 0.34, partly surviving a change). DO NOT: red-zone TDs allowed (defensive
  quality, not a red-zone trait), prevent (too few plays), halftime adjustment (below its own placebo), in-game
  adaptation (z 1.5 vs placebo 1.0; the offence's was z 18). nflverse leaves posteam/defteam empty on timeout rows
  (possession taken from the last row naming it). The 2028 confirmatory test (`prereg_def_2028.json`, block
  106dd77b, its OWN Holm family, never 2027's) is hashed in two stages: the framework now, the component block once
  the decision models are chosen, before 2028-09-01 or no read. Nothing enters R1-R6; a defensive engine is R7.
- **The deep engine's market anchor spreads 1.21x too wide** (2026-11-27, `research/data/c3_margin_scale.json`,
  C3 addendum): `nfl_deep_data.market_margins` converts Kalshi's win totals to points with
  `nfl_season._PTS_PER_WIN` 2.25, the drive engine's constant (set to undo ITS compression; the drive season sim
  returns the market's wins at slope 1.04), but the deep engine does not compress (realized vs anchored 1.007),
  so a deep season seeded from the market returns its wins at slope 1.206 +/- 0.031. An implementation error
  against `market_margins`' own contract. **FIXED 2026-12-04**, right after the registered NFL deep-weight read
  (which graded the deep engine as it stood), the owner's timing: its own constant, measured, with a slope-1 guard. C3-N (the analytic resolution at 1.842) is registered on fresh
  games, read not before 2028-01-12. **The fix, staged 2026-11-27 and FLIPPED 2026-12-04** (`research/reports/deep_anchor_fix.md`,
  guards DA1-DA7): the constant measured on 24 real seasons (2002-2025, real wins shrunk halfway, production's
  `apply_anchor`) -- K* 1.8635 (95% 1.8385-1.8865), shipped as 1.86, fresh-seed slope 1.0002 +/- 0.0064 (tolerance
  1 +/- 0.03, stated first). `nfl_deep_data.py` stayed byte-frozen for the deep-weight read (four coaching guards pinned
  it), so the fix was `research/data/deep_anchor_flip.patch`, applied by `git apply` once
  `research/data/nfl_deep_weight_read.json` was committed (DA2 refuses the patched file without it; the pins accept
  the flipped bytes through `registered_pins.live_ok`, no pin edited). `nfl_deep_data.py` is in `pool_cache._CODE_FILES` (a flip is a new worlds key; frozen inputs then hit
  `PinMiss` and restart fresh), `nfl_game_sim._deep_profiles` refuses a nightly payload of the other anchor
  version (an unstamped one counts as version 1, so since the flip it is refused and the board builds its own
  profiles until the next nightly run), the deep season payload stamps it. Downstream (v1 -> v2, shared
  seeds, weeks 12 and 9): 17+ blowouts 32.4 -> 30.0% / 28.5 -> 26.4%, totals unchanged, deep home-win figures 2.5-2.8
  points on average, playoff odds 1-2, DFS projections hundredths, correlations unchanged; the classic board moves
  less than its own seed-to-seed spread at reduced size. The OWNER'S CALL: flip right after the read or after the
  12-06 Millionaire locks -- he chose right after the read, outside any slate build, so cl_field2's second
  registered contest (12-06) is a v2 board.
- **Fumble-return touchdowns, FLIPPED with the anchor on 2026-12-04** (staged 2026-11-28, `research/reports/fumble_td_fix.md`, guards
  FT1-FT13). Real seasons return 0.040 lost fumbles a team-game for a TD (2016-25; 8.6% of lost fumbles from
  scrimmage); the engine played none (`nfl_deep_fit` kept them in the lost-fumble RATE, dropped them from the spot
  table). The patch (`research/data/fumble_td_flip.patch`) returns a lost fumble for a TD by play kind (a
  strip-sack ~2x a run or catch) and 20-yard zone (own 1-19 3-4x midfield), fitted 2016-24 by a rule written first
  (461abe0), held out on 2025 + 2026 wk 1-12 once (+0.0176 nats a fumble, 1.5 SE; 24 TDs vs 32.5 expected, inside
  the rule). Scored as the pick-six is (`td_ret`, `td_def`, `_return_td`); switch off = the old engine draw for draw.
  D/ST tail on 436 real games: P(>=15) 6.39 -> 7.35% (real 8.6 +/- 0.9), P(>=20) 1.41 -> 1.84 (2.06 +/- 0.48),
  P(>=25) 0.25 -> 0.38 (0.57 +/- 0.26); the D/ST-TD share overshoots (9.5 -> 11.8% vs 9.5) because the engine's OWN
  pick-six rate runs high (0.077 vs 0.046-0.070) -- reported, not changed. Both patches together re-verify the
  anchor's 1.86 at slope 0.9934 +/- 0.0065 (within 1 +/- 0.03). **Option (c), approved by the owner**: the nine
  registrations that pin the engine each run from their own REGISTRATION COMMIT (`research/reports/
  registered_reads_runbook.md`, `registered_pins.py prepare`); the guards check the pins there, every read refuses
  the patched live tree (FT12), and no registration file changed. The flip was ONE commit with the anchor's (the
  section H checklist; before `nfl_deep_weight_read.json` was committed exactly the gate's 28 checks failed on the
  patched tree, after it none): `nfl_deep_sim.ENGINE_VERSION` 2, `nfl_deep_data.ANCHOR_VERSION` 2, the DFS boards'
  `SIM_MODEL_VERSION` 3, one cache invalidation. **The 2026 season's deep figures before and after the flip are
  different engines**: every deep number logged or stamped before it -- the 100 games the read graded, the 13 games
  already logged for the deep weight's prospective test (shadow rows are write-once), cl_field2's 11-29 board, every
  capture taken before it -- is v1; everything after is v2. After the flip (report section F): the coaching reads
  run at their registration commits and live-tree coaching development compares against a v2 control (say so); the
  12-06 Millionaire is a v2 board (cl_field2 read 2 notes it); a showdown capture taken before the flip replays
  exact only from its stamped commit; S7 / sd_dup contests are noted per contest; the drive-only, C3-N, accuracy
  13.2, rushing and week-board registrations are unaffected.
- **Classic field, second pass** (2026-11-27, `research/reports/cl_field2.md`, development weeks 10-11):
  the served field's 15-29 point deficit is per-player ownership (one chalk back carries most of it);
  steering onto a noisy-optimizer share of Sleeper's line moved by Kalshi's prop means (F1c) closed it to
  6.0 / 2.8 in sample, still 0 of the public's 20 most-copied builds. Registered
  (`research/reports/cl_field2_protocol.md`, commit 3d9194f): the first two Sunday main-slate Millionaires
  locking after it (2026-11-29, 12-06), each read once, need the owner's standings exports.
  `dfs_field_capture.py` (from `mlb_recorder`, every 30 min) freezes DraftKings' FPPG / opponent rank /
  status and ESPN's start and roster percentages at each kickoff, inside the props log's weekly store.
  **Read 1 of 2** (2026-11-30, contest 198107824, the 11-29 Millionaire; `research/data/cl_field2/validation_198107824.json`,
  `research/reports/cl_field2_validation.md`): the owner's five criteria fail for every field (as registered); F1c
  D2 pass (sum own^2 1.96 vs real 1.76) and D3 pass (top-40 MAE 5.72 vs F0 7.67) but D1 FAIL -- production's own
  field was only 1.09 points weaker than the public's that Sunday, so a 3-point gain could not happen (the
  protocol counts it a fail). The same report scores week 12's boards on the real points (hindsight, decides
  nothing): the Millionaire's money list cashed 35/40 (+98% paper), both showdown portfolios lost.
  **Read 2 of 2 and the verdict** (2026-12-07, contest 198386148, the 12-06 Millionaire, a v2-engine board built
  17:45 UTC; `validation_198386148.json`, report sections 3-5): every field fails the owner's five criteria again
  (F1c 0 of the 20 builds), and F1c passes D2 (1.31 vs real 1.21) and D3 (4.74 vs F0 5.62) but fails D1 again (F0's
  gap only 2.71). **Neither registered claim is met** -- "field calibrated" no, "ownership and strength improved" no
  (D1 failed both Sundays, unpassable both times by the protocol's own note); F1c passed D2 and D3 on both, which is
  not the registered claim. Nothing changes a board; `dfs_tourney.py`, `dk_standings.py`, `research/dk_mech.py` and
  `research/dk_mix_classic.py` are no longer pinned for this protocol.
  Hindsight: the 12-06 money list cashed 5/40 ($1,000 -> $220), the portfolio 6/20 ($500 -> $270).
- **Postgame** (2026-12-02, `dk_postgame.py`, `static/dfspost.js`, guards `tests/guards_auto_postgame.py` PG1-PG9;
  the owner, 2026-11-30: "Yep please"). For every contest with a standings summary, once: the winner and cash line;
  the best lineup DraftKings allowed on the real points (showdown: an EXACT search -- captain 1.5x salary and
  points, $50,000, both teams -- held to a brute force; classic: the sheet's optimizer, "the sheet's rules"); each
  board list (first 20) and the 20-entry portfolio on the real points, ranked by the summary's knots and paid from
  DraftKings' table; duplication; ownership real vs `field_pct` / `opt_pct` (showdown captain and flex apart).
  PAPER: our entries are not in the field; a tie is split only over the ranks the knots show at one exact score
  (DAL @ GB's portfolio held the lineup tied from 5th to past 200th: 5th place read $15,000, the split $517). The PC
  makes one after each intake (`tick`, the export read for its player table only, deep store `dk_postgame_<cid>`);
  the committed ones (22 by 2026-12-25; `research/data/dk_postgame/`, made by `research/dk_postgame_build.py` against the boards
  on sim-history; three classics without an export at hand are scored off Sleeper and say so) win, as committed
  summaries do. `/api/dfs/fields?cid=` only loads it; the Real fields card folds it out, kickoff in Mountain time.
  Player names and counts only -- never a handle.
- **The 2026-12-02 overhaul** (the owner's 20-section brief; workers built, the orchestrator and a Fable reviewer
  cross-checked every branch before merge). Merged so far:
  - **NFL freshness** (`research/reports/nfl_data_freshness.md`, guards NF): records are the CURRENT season's (the fallback
    board printed 2025's), ESPN standings read `seasontype=2` only, the schedule's cache lifetime follows the games
    (`nfl_live.sched_ttl`: 60 s in play ... 12 h when final), a failed refetch serves the last good copy and holds 60 s
    (stamped at the FAILURE, never at a fetch in flight), the Kalshi placeholder week never replaces an ESPN copy, state
    never moves backwards, ties count as ties; every NFL/college/NBA/NHL card dates games in Mountain time.
  - **One NBA projection** (`nba_projection.py`, contract "nba-proj-1"; `research/reports/nba_projection_audit.md`): the
    Matchups and Injury screens read the same field from different builds -- now each names its build; the
    teammates-out term counts only absences of 3 games or fewer (longer ones are in the baselines -- the screen says who
    was counted); opponent absences are "not modelled" (never "no measured effect"). `nba_availability.py` is the
    lineup gate: OUT never, doubtful / questionable / unknown / stale / no-read-time only on the owner's confirmation by id.
  - **DFS picker** (`research/reports/dfs_research_2026_12.md` and the prefs report in tests/guards_auto_prefs.py):
    a maximum salary, and defense/kicker preferences (exclude, "only where the model strongly supports it" off the
    automatic board's best-lineup share, class caps, a defense salary ceiling) for the owner's builds only, the
    unrestricted result shown beside. No builder penalises unused salary, but the classic board's CANDIDATE draws
    inherit the field sampler's pulls (the spend pull, `CL_SALARY_USED` 49,400, only through where the steering starts:
    measured 2026-12-22, `research/reports/field_refit.md`) -- a kappa-0 candidate test needs dfs_tourney.py
    (cl_field2's pin released with its 12-06 read, 2026-12-07). An ADP identity bug sits in pinned nfl_dfs_sim.py (`adp.get(name.lower())`
    vs `nfl_adp._norm`): the owner's call.
  - **The viewer's Players tab** (`nfl_viewer.py`, report section 11): every player's DraftKings mean / median /
    percentiles over all 5,000 games, the typical game labelled as NOT each player's median; the naming draw credits
    each gain by P(player | gain) (`_tilted`) so only names change and each player's mean sits within ~2 yards of his
    Sleeper share (it was +9 / -11 for the lead back / receiver).
  - **The DFS learning record** (`dfs_learn.py`, `dfs_learn.db`, `research/reports/dfs_learn.md`): write-once lock-time
    snapshots of every recommendation, counted only when the SERVER saw the build before lock; exact grading from PC
    kits (never a handle); calibration beside every board claim (display only).
    - The owner's real entries are private, in the PC's deep store `dfs_mine`, never tracked.
    - His DraftKings username is `pc_worker.OWNER_DK_USERNAME` (the owner, 2026-12-03: "Idc if git has my username
      my git username is mmfoodchicks"); vigil-pc.cfg's `dk_username` overrides it.
    - Verified record: 3 contests (Thanksgiving's Millionaire; KC @ LAR 2026-12-03, its board first pulled from the
      server 34 minutes before lock; the 12-19 Saturday Special); the 12-06 Millionaire's board was first pulled after
      lock, so it sits in the PC-clock tier (17 contests by 2026-12-25). NEVER commit anything tying a LINEUP to the owner: the name is his choice, his
      entries are not.
  - **NFL projection map** (`nfl_projection.py`, `static/nflproj.js`, `research/reports/nfl_projection_map.md`, guards
    `tests/guards_auto_nfl_projection.py`): every NFL payload (slate, combo, presets, week board, Pick 6, DFS sheet,
    tournament board, viewer, Matchups, props log, opportunity, week ratings) carries `projection_meta` -- model, version,
    when its inputs were read and its figures made (None when the surface cannot say), each adjustment applied or not
    and why, the validation status as the record stands -- and one line, "Projection: <model> · data <time MT> ·
    <status>". It moves no number. The tournament text is per format (classic: first-place/EV read 2-4x high in sample;
    showdown: held on fresh games on one game, its served field flatter than the real one).
  - **NBA real fields** (`dk_standings_nba.py`, `dk_postgame_nba.py`, `research/nba_fields_build.py`, guards NF1-NF10):
    the owner's NBA exports in `pc-standings-nba/` (gitignored) summarized on the PC like football's, handles refused at
    any depth; the away script REFUSES a field under `COMMIT_MIN_ENTRIES` (1,000): a small contest's committed summary
    ties its lineups to the owner by elimination. No workflow may pull `/api/nba/fields` (NF10). Eight real exports
    summarized by 2026-12-22 (six classic nights, two showdowns). The away script also refuses an export with time
    remaining (NF11): 12-16's field had been committed from a fourth-quarter copy and stood for five days.
  - **NBA DFS** (`nba_dfs.py`, `nba_dfs_proj.py`, `nba_dfs_live.py`, `static/nbadfs.js`, routes `/api/nba/dfs/*`;
    reports `research/reports/nba_dfs_proj.md`; guards `tests/guards_auto_nba_dfs{,_proj,_live}.py`). DraftKings' NBA
    Classic and Showdown (`dk._LINEUP_TYPES["nba"]` {70, 81}), CSV or draftables import, an exact optimizer (held to a
    brute force; dominance pruning guarded by mutation), CSV export. On the server: a search capped at 4 s, one at a time
    a process (a second answers 429), projections READ only (never simulated in a web worker). **50,000 worlds, the
    one fixed count, simulated ONLY on the PC** (the owner, 2026-12-05: "I like the 50,000 worlds just make that the
    standard I don't want it customizable" / "I'd rather have everything run on the computer and not render"; guards
    `tests/guards_auto_nba_worlds.py` NW1-NW6): `nba_dfs_proj.N_WORLDS_DEFAULT` = `nba_dfs_live.N_WORLDS` = 50,000, no
    route or control takes another; measured 34 s and +122 MB a TWO-game night on one core (2,000: 1.9 s, +10 MB), so
    the PC plays the night's games on `pc_workers()` spawned processes (`build(workers=)`, `_build_parallel`: each game
    on its own seed, the records read once over the pool -- the one-process answer row for row and world for world,
    NW4); the server's `nba_dfs_proj` job only looks (`run_job`). The worlds stay int16 QUARTER points end to end
    (`pack_worlds_q` / `unpack_worlds_q`, meta `worlds_scale`; an integer array in `nba_dfs` is always quarter points):
    100 KB a man, kept whole and uncopied in a web worker (`_PROJ_KEEP` 1 file a worker); the float cap
    `WORLDS_SERVER_MAX` binds only float lists, which no production path gives. **The projection engine** (`nba_dfs_proj`): minutes dealt to 240 a team, full stat lines, DraftKings
    points with simulated bonuses, correlated worlds; pre-registered walk-forward test (registered cff5f70 -- the
    held-out rows were BUILT 25 minutes before it, unsimulated; every payload carries `CAVEATS`) labelled `validated`
    on 2025-26 and 2026-27 (mean beats every baseline at z >= 2, p10/p90 tails in [0.07, 0.13]); the 240 fill
    over-deals a depleted team's stars (`minutes_fill_far`), `fill="headroom"` is registered (PREREG 2). **The injury
    watch** (`nba_dfs_live`, background owner only, `VIGIL_NBA_LIVE=off` stops it): ESPN's listing per game every 5
    minutes from 90 minutes before the NIGHT's first tip (the slate's lock) to the game's own tip (12 games a pass,
    1 s apart; since 2026-12-05 -- the 5:30 + 8 PM slate that night: the late game was read only from its own T-90, so
    at the first lock its players carried the board's hours-old read and all needed the owner's confirmation; the
    10-minute near-tip rule still starts at a game's own T-90; guards `tests/guards_auto_nba_slate_lock.py` SL1-SL3).
    The builder refuses AT ONCE, naming the game, when the usable players cover fewer games or teams than DraftKings
    needs (`nba_dfs.solve`'s exact pre-check; the server's 4 s had run out proving it: "the time limit stopped the
    search" on a default build). **A classic slate stays in the tab's picker until its LAST game starts**
    (`nba_dfs.late_swap_slates`, guards SL4-SL6): DraftKings' lobby drops a draft group at its first tip, and at
    7:45 PM MT the same night the two-game classic was gone with the 8 PM game still to swap. Every classic slate the
    lobby lists is remembered (`nbadfs_slates_seen`: the picker's route, and the injury watch's background pass while a
    night is in its window); one the lobby dropped comes back, "in progress · late swap until", only from
    `/api/dfs/slates?sport=nba&late=1` (the DFS card's picker never sees it), from its first tip to its last off its
    pool's starts (read once; at most `MAX_POOL_READS` 2 a call, nearest lobby start first, none for a slate the
    lobby has not started or started 12+ h ago (`OVER_AFTER_S`) -- an empty lobby read had sent every remembered slate
    to DraftKings in one request, and oldest-first let last night's slates take tonight's reads). Never a showdown, never a slate a
    NON-EMPTY lobby read was missing 10+ minutes before its first tip (withdrawn). On a started slate the card says how
    late swap works, and a started player DraftKings lists OUT can be typed into a hand-built lineup (he can only be a
    locked slot; DraftKings leaves `isDisabled` false on started players, checked on a live group). A change
    recalculates the night's loaded files through
    `nba_dfs_proj.build(simulate=True)` ON THE PC: the server's pass writes a request (`REQ_FILE`, its content
    signature `req_sig` -- never the read times or the clock), the PC's NBA lane (`pc_worker.py --nba`, a pc_loop lane,
    every 20 s, `"nba_recalc": false` stops it) fetches `/api/pc/nba/recalc`, plays it and uploads the result then
    its small summary (`RES_PREFIX`), and the next pass applies it (`_pc_step`; an answer that lands is applied due or
    not, `answer_waiting`); a change while the PC works is a new signature, still owed; inputs that go BACK to the
    applied ones while a newer request is on file are asked again once (else the superseded file was served with
    nothing owed -- Fable's review); a failure is asked again after `FAIL_RETRY_S` (300 s: the PC's first minute has
    no Matchups board yet); an answer counts for its (signature, request time) only; a night whose games all tipped
    is never served; a file the server refuses (400, the 64 MB cap) is ledgered `PCNBA-size`, never resent. With the
    PC off the card says so and nothing is recalculated (the reads, the change log and the gate still run on the
    server). Owner overrides by
    upload id (OWNER-CONFIRMED, expire at the tip): "out" is OUT; "starting" lifts Day-To-Day and DraftKings' Q but
    **never an OUT** -- ESPN's of any age, kept through failed reads, or DraftKings' own (NL9); a minutes limit is shown
    NOT YET APPLIED. The 10-minute near-tip stale rule applies only where the watch is READING the game (`watching`),
    else the hour; a broken overlay fails CLOSED (NL4b/NL4c). Nothing auto-builds or touches DraftKings.
  - **NFL Battle Royale draft board** (`nfl_br.py`, `static/nflbr.js`, `/api/nfl/br/table`,
    `research/reports/dk_battle_royale_build.md`, guards BR1-BR13): the owner TYPES every pick of his pod; the board
    recommends from a weekly table of QB/RB/WR/TE with 2,000 joint worlds (the tournament engine's on the PC, else the
    week board's labelled WEAKER SOURCE); best six exact against a brute force; the rest of the draft by a STATED rule
    (not an opponent model); no win probability. **Game by game from the PC's worlds cache** (2026-12-06, the owner:
    "build off of a deep sim if its there"; report section 8, BR11): each game from the newest current-code engine
    entry holding it (the main slate's build, its post-inactives pre-lock rebuild, a showdown's), only uncovered games
    simulated, never two runs of one game pooled; a newer entry makes the table due; inside every slate window the PC
    still refreshes it CACHE-ONLY (no simulation, `_br_gate(cache_only=True)`: only the switch and a board build hold
    it; BR7b) -- it used to freeze 4 h 15 min before the first lock. `pool_cache.py` is never edited for this (its
    source is in every cache key). **The draft's grade** (BR12, the owner: "who picked best"): every seat's best six on
    the same joint worlds, share of simulated weeks first / last in the pod (ties split), average finish, each seat's
    pick of "least value at the time" (least added to its own average best six against the best choice left, judged
    at that moment -- by the player's mean alone it named a quarterback for teams that had one; an unlisted man is
    never named, his team flagged understated). Kicked-off games start unticked, the games list opens until the first
    pick and a cleared draft forgets its games (BR13). Fable's open items (report 8.3): a covered game is never
    re-simulated however old its entry; a resumed build's entry carries `created` = now on older frozen inputs. `"nfl_br": false` stops the PC's builds; a failed engine attempt
    retries hourly (`ENGINE_RETRY_S`). Never contacts DraftKings.
  - **Engine calibration audit** (`research/reports/nfl_engine_calibration.md`, research only, 2026 weeks 2-12): the
    tournament engine's quantiles are close to calibrated (80% interval 78.2%); the tails read real scores LOW at every
    quantile (a level shift ~0.3 points, not a spread defect; p95 overstated, 2.3 SE); RB2 and TE means about a point
    high, QB1-TE1 over-correlated -- hypotheses only, each with a registration sketch on 2027 games. No multiplier.
  - **Budget guardrails** (`budget.py`, `static/budget.js`, `static/moneylabel.js`, `/api/budget`,
    `research/reports/budget_guardrails.md`, guards BG1-BG12): every money figure labelled REAL MONEY / PAPER / SIMULATED
    / HISTORICAL; the owner's weekly and per-slate budget (gitignored `vigil_budget.json`, the routes refuse the
    automation token) against his typed stakes and export fees in the Mountain-time week, paper never counted, a
    result never moves what is left; DISPLAYED, never enforced (Vigil places nothing). BG9's loss-chasing scan is a
    tripwire, not a proof; BG10 holds that nothing enters a contest or sends an order.
  - **An outside review of 698dd0a** (2026-12-03; the owner sent a read-only package to another model, every finding
    checked by the orchestrator and Fable before building):
    - **The injury watch owed recalculations it never asked for again** (`nba_dfs_live.tick`): once a first one had
      landed, a recalculation refused "busy", failed, unsaved (`recalc` reported success when `_save_pickle` failed),
      or throttled by RECALC_MIN_S for a second game's change was dropped -- only a CHANGE scheduled one, and later
      reads carried the same OUT. A date now stays `pending` (why, since) and is asked again every pass until one
      lands or its last game tips; "busy" is not a try; the card says so (NL10, each path mutation-checked).
    - **Minutes limits apply** (built by Fable): `nba_dfs_proj.simulate_capped` / `_team_minutes_capped` /
      `water_fill_caps`, a FORK of the minutes pass -- `simulate`, `_team_minutes`, `water_fill`, `headroom_fill` and
      their helpers stay byte-identical for the registered fill test (DF14 pins their source); `build(minutes_caps=)`
      plays only a limited man's game through the fork; `_ov_sig` carries the limit so typing one recalculates;
      `overlay` marks a limit applied only when the served recalculation applied that exact limit. Labelled "how the
      minutes are redistributed is not validated"; if-out scenario figures are played without the limit.
    - **The showdown captain floor** ($11,000 as captain once three captains cost that, `cpt_ok`) was missing from the
      board's stamped `rules`; on LV @ CLE the winner and 15 more of the 37 lineups ranked 470th or better failed only
      it. The route serves `rules_display` (`nfl_dfs.sd_captain_floor_note`, from the board's players); `rules`, stored
      boards and captures (replayed byte for byte) are unchanged. Keeping the floor is the house rules' registered test.
    - The chalk's copies read "experimental: the field model's estimate" (LV @ CLE: modelled chalk 94.1, real 10; real
      chalk 683, modelled 55.0 -- the field misallocates both ways; sd_field's registered test judges it). The NBA
      quantile objectives say a sum of player quantiles is not the lineup's own; ranking by the lineup's simulated p90
      is a new objective for a registered test on real NBA slates.
  - Research for later: `research/reports/dk_battle_royale.md` (rules as published; DraftKings' terms bar automated
    interaction -- any assistant is typed into, never driving the room), `research/reports/nba_lineup_sources.md`
    (ESPN has no starters pre-tip; nba.com's terms bar gambling/fantasy use and robots disallow /api/*; no lawful free
    source of CONFIRMED starters -- owner-typed overrides only).
- **The showdown field, registered** (2026-12-02, `research/sd_field.py`, `research/reports/sd_field.md`, protocol
  `research/reports/sd_field_protocol.md`, `research/data/sd_field/prereg.json` block a4e635c6, candidates first in
  a6e2c49, guards SF1-SF5). On the nine development showdowns the served field's collision is 0.08-0.41x real and
  it gives the public's 20 most-copied builds ~a tenth of their copies. One field of the form exp(beta x
  projection + c x salary + per-player pulls) is fixed by its ownership ALONE (both are sums over players), so
  steering one onto truer ownership removes the knob's concentration. S1 (primary): 70% an optimizer cluster
  (hot softmax, salary term) + 30% a remainder steered so the whole field's ownership sits halfway to the
  best-lineup share; S2: the knob at 0.6% with a salary term. Development: S1 collision within 2x on 7 of 9,
  ownership better on 7 of 9 (S2: 0 of 9), copies within 2x on 1 of 7. Test: the next EIGHT $1M+ NFL showdowns
  locking after 2026-12-02 17:42 UTC, each read once from the served board (data branch, built before lock) and
  the committed final summary; P1 collision, P2 the 20 builds, P3 ownership, each needing 6 of 8; P2 is EXPECTED
  to fail. The owner sends the export of each such contest he entered. Nothing changes a board. **Read so far (2026-12-25, 5 of
  8, guard SF6)**: S1 held P1 and P3 on all five (KC @ LAR, BUF @ GB, PIT @ JAX, SF @ LAC, HOU @ PHI) and P2 on none, so
  "calibrated" is out of reach and "concentration and ownership improved" needs 1 of the next 3. HOU @ PIT, DAL @ SEA
  and MIN @ NE are skips: DraftKings clears an export after a while and serves a 0-BYTE file, so get each one the
  morning after. DET @ MIN and NE @ KC are skips too: DraftKings shows standings only to a contest's ENTRANTS and the
  owner was not in them -- ask only for a contest he entered, and never ask him to enter one.
- **Owner decisions, 2026-11-27** (coaching and C3).
  - The 5% family-wise one-sided false-positive rate for R1's criterion 4 and its confirmatory test is
    APPROVED, on the condition that the calculation covers every scheduled look and the conditional
    eligibility (the confirmatory runs only when R1 fails criterion 4 alone); R1's own verdict stands
    permanently. Power is the chance a test passes IF the engine is better by a given amount, never the
    probability that it is better: a failed test can be insufficient evidence.
  - The coaching DFS read and R2's H1 MAY use 2026 weeks 13-18 (frozen implementation, endpoints and
    criteria; the dependence between tests acknowledged). If R2 is modified using R1's held-out results,
    R2 moves to fresh games.
  - Offensive coordinators stay OUT. A future enhancement, once reliable historical assignments exist: head
    coach, offensive and defensive coordinators, and the ACTUAL offensive and defensive play callers, which
    can differ and change mid-season.
  - R3 = quarterback blowout substitutions first (learned from score, time, possession, quarterback
    availability and team tendencies, never hand-set thresholds; conservation exact), later running backs
    and receivers; the coaching-change prior after it or in parallel.
  - C3: the suspected double compression correction (`nfl_season._PTS_PER_WIN` fed into Phi(./13.2)) is to
    be classified as an implementation error or a modeling proposal; the original replay stands; any new
    comparison is registered on fresh data.
- **Owner decisions, 2026-11-26.**
  - DraftKings D/ST points allowed include kickoff, punt and blocked-kick return TDs. They exclude the
    opponent defense's pick-six and fumble-return TDs (their conversions count). Verified on the official
    classic and showdown rules pages. Implemented the same day: `nfl_deep_sim` counts `td_def`
    (pick-sixes, the only defensive TD it plays) and `nfl_dfs_engine.off_points` is every opponent point
    less 6 x td_def and the safeties this defense scored (`SIM_MODEL_VERSION` 2). The effect is -0.08
    D/ST points a game, 3.9% of worlds moved. Guards C2b/C2c in `tests/guards_conservation.py`.
    Still open: safeties (not in the owner's table), and Sleeper's `pts_allow` on the actuals side.
  - **The read (2026-12-04, `research/data/nfl_deep_weight_read.json`): INCONCLUSIVE -> 0.** 100 games, 8 weeks
    (10-18 to 12-03): deep vs drive +0.0132 +/- 0.0281 nats a game (z 0.47), blend vs drive +0.0077 +/- 0.0081;
    improvement NOT ESTABLISHED, one-sided 95% upper bound 0.0666. `_DEEP_WEIGHT` 0 (guard DR1 holds it to the
    result); the prospective test (section 6) runs on the games after KC @ LAR 12-03 -- the 13 already logged when the read
    ran (shadow rows are write-once) came from the engine BEFORE the anchor/fumble flip, every later game after it.
  - The NFL deep weight stayed 0.30 until its registered read. 200 rows = 100 games, paired per game,
    clustered by week, both the registered comparison and the production blend; an inconclusive result
    is insufficient evidence; any replacement protocol uses fresh data. **Settled the same day (owner):
    inconclusive -> 0** ("a null sends it to 0"; only deep > drive by 2 SE keeps 0.30, which 100 games
    cannot reach, so expect 0 at the read); the raw-drive comparison decides; the production blend vs
    calibrated drive alone is reported apart; the deep engine stays in shadow and the DFS engine's 0.30 is
    untouched. The only way back is the registered PROSPECTIVE test (report section 6, `prospective()`):
    fresh games only, one candidate (0.30), production comparison, O'Brien-Fleming looks at 130/260/390
    converted to Student t on weeks - 1 (plain z over 8-26 week clusters measured 3.7% false positives),
    futility at look 2, powered 80% at 0.015 nats a game (why 0.015, the dependence table and the schedule
    are in section 6). A 0 says improvement NOT ESTABLISHED with its upper bound -- never "no improvement"
    unless the bound is under 0.005. The full rule, every ambiguity
    and its setting, the decision table and the fresh-data protocol: `research/reports/nfl_deep_weight_rule.md`;
    the read as code, pinned there by sha256: `research/nfl_deep_weight_read.py` (counts only before the
    100th game); its data: `errors/nfl-deep-pairs-latest.json` (`/api/predlog/paired`). Guards: section DR.
  - Where Kalshi is measurably better, the Matchups tab may lead with its de-vigged probability, bid, ask
    and Vigil's figure shown apart. **Built the same day** (`static/matchups.js` `_mxLead`): a line's
    chance leads with Kalshi's two-sided mid where the stat's record has Kalshi the better forecaster (the
    "market better on record" test, live record once decided) and the book is believable; Vigil's figure
    and band beside it; one-sided or thin books and stats Vigil leads stay Vigil's. EV is unchanged (Vigil's
    probability at the ask, muted). The scanner shows the side's bid / ask and sorts "Highest probability"
    by the figure in bold; a line above each table names who leads per stat with both log losses.
  - **Duplication** (`research/reports/dk_duplication.md`, `research/dk_duplication.py`, guards DD): the real
    classic fields are 340-520x more concentrated than the board's sampled field (3.9e-6 to 1.0e-5 against
    1.0e-8 to 1.9e-8, each estimate within ~3-8% sampling): a field-MODEL gap, not sampling. Showdown 2.4x
    (sd_dup). Never scaled per lineup. Every board stamps `field_duplication` (the standings' own
    definition); summaries keep `most_copied` and `copies_histogram` from 2026-11-26.
  - **Duplication mechanisms** (2026-11-26, a Fable agent; `research/reports/dk_mech.md`, `research/dk_mech.py`,
    `dk_mix.py`, `dk_mix_classic.py`): both pre-registered mixture fields FAILED the owner's five criteria on their
    held-out contests -- nothing changes a board. Classic's noisy-optimizer cluster (w 0.10, sigma 0.10) reached the
    AGGREGATE collision on week 11 (0.61x real) while holding 1 of the public's 20 most-copied builds: aggregate
    accuracy is not lineup accuracy. Findings to build on, not repeat: the duplicates are EXACT, cross-entrant, at
    the $50,000 cap and near an optimum -- but another projection's (our optimum has 0 real copies; in showdown the
    public's chalk sits at our projection rank 108-9,074); 150-max entrants are the LEAST duplicated class;
    production's sampler steered onto the REAL per-player ownership closes ~85x of the classic gap (ownership
    concentration, sum of own^2 1.5-1.65 real vs 0.87 served), and the served classic field scores 15-29 real
    points under the real one -- probably the bigger payout/EV error. Next (each the owner's call): a public
    consensus projection captured before lock; classic ownership concentration and field strength first; the
    optimizer cluster re-registered with a stack rule on contests not read; weeks 1, 2, 6 raw exports for classic.
- **The Pick6 paper ledger** (2026-11-27, `pick6_ledger.py`, `static/pick6log.js`, the NFL tab's Pick 6 view;
  guards `tests/guards_auto_pick6.py`, P1-P13). The owner TYPES each DraftKings Pick6 entry (2-6 picks, the
  payout schedule as DK shows it, `k/n=x` with the stake included, a paper stake); nothing is scraped and no money
  moves. Vigil's figure is read off the boards the Pick 6 views already draw, only at the owner's exact line
  (never built in a web worker; an entry saved after its game date gets none). Graded hourly from `mlb_recorder`
  (`MREC-pick6`): NFL off Sleeper's week (regular season only), MLB off statsapi, NBA off ESPN's box; every other
  sport by hand. **DraftKings' own rules, read by the owner on its pages 2026-11-27** (they answer 403 to us): a
  tie with the line is VOID either side (`TIE_RULE` "void"); minimum participation NFL one snap, NBA one second,
  MLB one plate appearance (batting) / one pitch (pitching) -- not met is VOID, unknown is manual review (Sleeper
  carried snaps on 12 of 95 week-12 QB/WR rows, so any recorded stat counts as a snap and `gp` never does; an
  active NBA line with 0 MIN and no stats, or a 0-PA runner's specialized stat, is review). **The Pardon**
  (`PARDON`, the policy as a table): a LOSING More pick on a FULL-GAME stat (event-based and part-game markets
  never) is void when the qualifying exit is established (MLB: a hitter with exactly 1 PA), a loss when ruled out
  (NBA: ESPN's play-by-play has him on the floor after halftime, `nba_halves`; NFL: a defender or kicker, or
  second-half yards in Sleeper's split), else review -- Sleeper has no snaps by half and ESPN logs no period
  starters, so an NFL or NBA pardon is never established automatically. A pick in review carries two answers on
  the card; an entry settles only when every pick is decided and the record counts nothing in review. The record
  (SQL sums, 95% Wilson): outright accuracy (voids not a hit, stated), accuracy on non-void picks, void frequency
  by cause (did not play, tie, pardon, by hand), Vigil's calibration, paper ROI (void refunds are Pick6 credits).
  **The quick picker** (2026-11-28; `pick6_ledger.quote` / `add_single` / `singles` / `quick_players`, `pick6_nba.py`,
  `static/pick6quick.js`, guards `tests/guards_auto_pick6_quick.py` P6Q1-P6Q6). The owner: player (who plays that MT
  date, game not started), prop, line, the sides DraftKings offers (Higher / Lower / both) -> Vigil's modeled chance of
  each and the call (both: the likelier side, take or pass against the break-even; one: take or fade), then Clear or
  Save to a daily list that grades itself (NBA off ESPN's box, NFL off Sleeper's -- its snap counts carry the
  participation rule). The break-even is (1 / all-correct payout)^(1 / picks), default 2 picks at 3x (57.7%), the
  owner's own kept in his browser. A saved pick is an entry of one pick (`entry_type` "single", no stake, no
  schedule): graded and counted per pick, left out of the entries' list and the paper ROI (DraftKings' one-pick refund
  rule is an entry's). Mounted at the top of the NFL tab's Pick 6 view and as a card on the NBA tab. **NBA now has a
  Pick 6 figure**: `pick6_nba` rebuilds the Matchups engine's published distribution (negative binomial over the
  committed minutes nodes; `nb_sf_all` / `mixture_sf` copied line for line, P6Q1 holds them equal -- importing
  nba_matchup in a web worker costs 13 MB) at ANY line, and refuses unless the rebuild reproduces the engine's own
  rungs within 0.006 (600 random markets: all priced, worst 0.002 off; the 0.1-minute rounding can cross a minutes
  bin, so both sides of the edge are tried). Pre-game only; points, rebounds, assists, threes, PRA/P+R/P+A/R+A; the
  caveat (Kalshi's books beat the engine held out) rides every NBA figure. **His record at the line** (the owner's
  "proven" stat, `pick6_ledger.proven`, guard P6Q7): over / exactly / under in his games this season and his last 5,
  shown beside the figure and never in it. NBA: the engine now publishes each market's `season_values` in the game
  PIECES (never the index); NFL: each completed week's Sleeper box (the grader's own source, participation rule
  applied) kept once in the deep store (`p6_nfllog_<season>_wNN`) by the hourly tick (`warm_nfl_log`, 3 weeks a pass),
  never fetched on the owner's click. Live check: 11 weeks in 3.8 s; Chase 74.5 receiving yards over in 6 of 10.
  **Injury opportunities** (2026-11-28, `opportunity.py`, `/api/opportunity`, a fold in the quick picker; guards
  `tests/guards_auto_opportunity.py` OP1-OP3). The owner: who to take advantage of when a receiver or a power forward
  is out. A SCREEN of what the models already apply, never a new number: NBA, the Matchups engine's shipped
  teammates-out factor per player (delta_mean, mult; an upper bound -- ESPN's "Out" in production) beside who is out;
  NFL, Sleeper's projected share of the team's targets (carries) against his own last 6 (3) games with the team
  (nfl_usage.trailing), on teams where a REGULAR (10% of targets or 20% of carries) has no projection this week --
  Sleeper drops a man ruled out, so nfl_game_sim.availability (which only sees projected men) never listed him; the
  first live run found 1 row that way, 40 this way -- or is in that check's doubt list; a regular projected for
  another team was traded and is no absence. Opposing absences are shown as information with no number. "Check" fills
  the picker with the player and the prop that moved. DraftKings sets lines after the news: candidates, not an edge.
  **The Pick 6 lists** (2026-11-29; guards `tests/guards_auto_pick6_leans.py` P6L1-P6L5). The owner: the NFL list
  "sorted from highest to lowest", the games already played removed, and an NBA list when the picker switches to NBA.
  `/api/nfl/sim` marks each week-board prop `started` by its team's kickoff in ESPN's schedule (a copy; the kickoff
  time decides, not the hour-old cached state; unknown is never hidden) and asks for week 0 = `current_week` until
  the owner picks a week (the view opened on week 1); the page hides started props (counted), sorts by the figure,
  shows 50, with a stat filter. The board keeps `PROPS_KEPT` 400 leans (was 80: a Monday kept a handful).
  `pick6_nba.leans` (`/api/pick6/leans`) is the NBA list: points, rebounds, assists, threes, PRA at the half line
  where the engine's split is nearest EVEN (the NFL rule, floor(proj)+0.5, filled a synthetic night's top 50 with 42
  "Less 1.5 threes" at a 1.0 projection), priced by `_market_sf` -- the quick picker's own rebuild, now rebuilding
  each distinct minutes-node set once (identical to the old three-way loop, P6L1) -- so Check at that line reads the
  same figure; 52-90% band; ten games 0.11 s, cached 10 min a worker. The NFL tab's picker on NBA draws it in its
  card and hides the NFL list (`#nflSimBox.p6q-nba`, re-set by app.js on every view change). Threes lead it: a
  shooter's count is small, no line splits him evenly.
  **His record on each row** (2026-11-29, P6L6; the owner: "the number of games he's gotten under 4 receptions if
  it's a point 5 number round up"): `rec` {n, hit} on the row's own side of its line -- NFL off the stored weekly
  boxes (`pick6_ledger.nfl_list_records`, weeks read once a worker per 10 min, regular season only), NBA off the
  board's `season_values` -- worded by `p6qRecText` (Lower 3.5 "under 4 in 7 of 10 games", Higher 3.5 "4+ in ...").
  Shown beside the figure, never in it. Shipped on targeted guards at the owner's word (no full suite before the push; CI runs it).
  **One pick a player** (2026-11-29, P6L7; the owner: "pick6 only allows 1 pick per player"): both lists keep each
  player's best row only (the highest figure; within the chosen stat when the filter picks one).
  **The tested hit rate** (2026-11-29, P6L8; the owner, shown the week board's figures run too extreme: "is there
  anything we can do about it now"): each NFL list row carries `tested` (`pick6_ledger.tested_rate`) -- the share of
  the week board's calls like it that hit in the 257-game test (`research/data/nfl_discrete_alloc_eval.json`,
  lines.legacy: P(stat > L) on a grid of half lines around the projection vs whether it went over), piecewise-linear
  between that table's bins, its own side. More on receptions and yards ran far under its figure (a 75% receiving
  yards More hit 55%), Less near or above it (70%), passing yards about right. Display only, with a "sort by tested
  hit rate" option: the figure never moves, nothing is refitted, the registered test (`nfl_wb_dist`) is untouched.
  **The games checklist** (2026-12-07, guard P6L9; the owner: "a team picker ... just the dal sea game tonight" while
  next Sunday's games filled the list, "just like the battle Royale one"): every game on the NFL list with props still
  to kick off, ticked by default, with All / None; an unticked game's props are left out (counted) before the
  one-a-player and top-50 steps; the stat dropdown lists the ticked games' stats and KEEPS the chosen one while they
  lack it. Kept in the browser for ONE season and week at a time (`vigil.nflP6Off`): another week starts all ticked.
  Each served prop also carries its team's `kickoff` (P6L3b) and the page hides a game by its own clock -- the route's
  `started` is stamped at fetch, so a list fetched before a slate's kickoffs kept every game on it (the likely cause
  of the owner's report: the ledger had no NFLSIM-sched row and a week-13 board built that morning was correct). The
  view, opened again or brought back on screen (visibilitychange), redraws by the clock and refreshes a list 15+
  minutes old behind it; only the latest request lands (`_nflSimGen`, P6L10). Display only.
  **The deep sim beside each NFL row** (2026-12-07, guards `tests/guards_auto_p6deep.py` PD1-PD5; the owner, shown the
  viewer's Darnold median ~254 beside "Less 244.5": "Show me what the simulator says ... what this mega deep Sim says
  over sleeper"): each viewer build files every player's count of passing / rushing / receiving yards and receptions
  over its 5,000 pre-game games (`PlayerDeal.p6`, dense counts) APART from the piece (`nfl_viewer.publish`,
  `nflview_p6_<season>_wNN_<AWAY>_<HOME>`, under the viewer's 8-day keep); `/api/nfl/sim` reads them (`p6_rows`, a
  worker cache keyed on the file's time) and each row carries the deep engine's chance of its own side at its own line
  (the games strictly past it), median, mean and when the simulation was built -- "Deep sim: Less 41% · median 253 ·
  mean 254.3 · sim built Sun 9:12 AM MT", amber when the shown figure is under 50. A rebuild always REPLACES the file
  (one naming nobody too), so an older roster's figures never sit beside a newer piece. Display only, the row's figure never moves; labelled untested (the viewer's player numbers have no
  test against real games). A game whose viewer was built before this has no file until its next rebuild.
  The quick picker's box shows the same at the owner's typed line (2026-12-07, PD6/PD7; `nfl_viewer.p6_quote`,
  attached by `/api/pick6/quote` for an NFL pre-game date): both sides' shares, the share exactly on a whole-number
  line (a void), median, mean, the game, "untested second opinion". Only games kicking off on the picker's date
  (Eastern; after week 18 `current_week` answers 18, so wild-card weekend would read week 18's files) and not yet
  started (the files live 8 days). The picker sends no team, so the name must match ONE player there (two is no
  answer, never a guess); passing / rushing / receiving yards and receptions only; otherwise it says why.
  **Any line** (NFL): the PC's week board also files one integer histogram a player and stat on the whole-yard
  lattice (`nfl_dfs_sim.stat_hist`, comparisons only, so P(stat > L) at every half-point L is the board's own
  world count bit for bit; 387 players / 210 KB on week 13, +1.8 s) as boardshare piece
  `nfl_sim_dists_<season>_w<NN>_0`, built only where `VIGIL_PC_WORKER` is set; whole-number lines are not priced
  (continuous yards, no tie mass). The joint worlds stay on the PC.
  **v3 (the owner's confirmations, 2026-11-27):** a pardoned pick is a void; the Pardon covers only NFL, NBA,
  WNBA, MLB and NHL; an entry left with 0 or 1 non-void pick is REFUNDED (stake back, P/L 0, a push in ROI; cash
  or credits not stated by the owner). DraftKings' specialized participation rules are market kinds (`KINDS`),
  checked from each grader's own box: NBA first-quarter stats need Q1 participation (starter flag or a logged Q1
  entry), game-first markets need a start (ESPN's `starter` flag, trusted only when a team flags five), the
  second-half first scorer needs to start the second half (his first Q3 record is not an entry); MLB first-event
  markets need the starting lineup (`battingOrder` N00) and 1+ PA; a strikeout race needs both pitchers to start
  and one to reach 3 Ks. Not met is void, not established is review. **Whole-number lines** (`hist_mtl`): the week
  board's yards AND receptions are continuous, so More / tie / Less there is a MODELED convention (tie = the mass
  in (L-0.5, L+0.5]); the ledger keeps P(side | not a tie) as Vigil's figure with the outright and tie
  probabilities beside it, every one labelled "modeled (not a calibrated real-world rate)".
  **Where fractional realized stats reach the owner** (2026-11-27, `research/reports/nfl_discrete_alloc.md`): the
  tournament boards (engine model, classic and showdown) deal REAL integer events -- whole plays, team totals dealt
  by multinomial; the engine-fallback games, preseason boards and the showdown sheet (`SD_DISCRETE`) round
  continuous draws; the classic sheet and the NFL tab's WEEK BOARD (Pick 6 view, the ledger's figures, Sim and Best
  ball cards) are CONTINUOUS -- Sleeper's means times shared multipliers, TDs Poisson apart from the yards, no
  target, catch or carry drawn. Against 257 real games (2025 wk 1-12, 2026 wk 1-5) the week board's player spreads
  are too NARROW: real VARIANCE 3.40 / 4.39 / 3.38x its own for receptions / rec yards / rush yards (a variance
  ratio -- in SD about 1.8-2.1x; passing yards 0.88x, slightly wide; the first summary read the ratio as an SD and
  said "3-4x", corrected the same day); real DK points under its 10th percentile 38.7% of the time, inside 10-90
  41.9%; the Sim / Best ball cards' OWN floor/ceiling/boom over 5,738 player-weeks: under the floor 37.5%, over the
  ceiling 19.3%, boom 22.5% vs 11.7% shown. Its prop and Pick6 probabilities are overconfident, and every surface
  showing one now says so (muted label, no number changed; each ledger pick stores `model_kind`). The experimental
  discrete allocation (`nfl_discrete_alloc.py`, `ENABLED_IN_PRODUCTION = False`, nothing imports it) fixes those
  spreads (variance ratios 0.89-0.96, half-line log loss 0.486/0.480/0.458 vs 0.668/0.702/0.602, DK points KS 0.018 vs 0.302) but
  plays QB passing yards ~2x too wide and +2.7% / +4.4% high: NOT shipped; a registered test first (the constrained
  model, which already draws counts, is the nearer candidate). The 99.6-vs-100 bonus question is immaterial
  (0.13-0.19% of mass): the week board's bonuses run low because its spread is narrow. Guards DA1-DA5.
  **The registered replacement test** (owner-approved 2026-11-27, `research/nfl_wb_dist.py`,
  `research/reports/nfl_wb_dist.md`, `research/data/nfl_wb_dist/prereg.json`, candidates committed first in 88a3fed,
  registration 8c9fa95, guards WB1-WB7). The asymmetric misses are SHAPE, not mean: pass catchers have zero-yard games
  17-27% of the time and the week board gives zero ~0 mass (a mean times a continuous factor); targets run 1.37-1.48x
  Poisson (RB carries 1.98) and the board draws no workload; spread errors run 0.72 (QB pass TDs, too wide) to 8.52
  (RB receiving yards); teammates 0.16-0.38 too correlated. Development (fit 2025, scored 2026 wk 1-5): A the
  constrained simulator +0.099 nats a line (z 7.2), B the discrete allocation with a fitted QB term +0.112 (z 30), C a
  per-position x stat quantile map of production +0.101 (z 27.6) -- A and B bring 80% coverage to 72-85% and put
  15-25% on zero; C cannot create a zero and fails the vetoes. Registered read: 2026 weeks 14-18 (week 13 excluded
  whole: Thanksgiving had kicked off), Holm over A/B/C, vetoes on any position x stat cell (2 SE), pooled 80% coverage
  in 0.70-0.90, pair correlations; read once on/after 2027-01-13; nothing changes until it passes and the owner signs
  off. Pinned: `nfl_dfs_sim.py`, `nfl_dfs_csim.py`, `dk_scoring.py` (a changed file means the read runs from the
  registration commit's tree).
- **The crypto terminal** (2026-11-27, `crypto_terminal.py`, `static/crypto.js`, the Crypto tab; the owner asked
  for it back in this sprint's backlog; READ-ONLY and paper: nothing places an order). Kalshi's 15-minute up/down and
  hourly above/below contracts on BTC, ETH, SOL, XRP and DOGE, each priced off ITS OWN rules text (the simple average
  of CF Benchmarks' 60 seconds before the close; ETH's index is "ERTI"; DOGE's strike from `custom_strike`, since
  `floor_strike` is rounded; range, one-touch, a wrong index or a text/field disagreement refused, shown unpriced).
  The level is the median of four exchanges, labelled a proxy (CF Benchmarks is licensed). The model is a driftless
  walk at recent one-minute volatility with the settlement average's variance exact; where no volatility reconciles
  it with Kalshi's price the card says the market is reading a different level. **Kalshi's price beat it on the
  held-out week at every look** (`research/reports/crypto_validation.md`: +0.0057 to +0.0329 nats, z 2.3-4.8;
  the paper strategy's +4.04c in sample was +0.56 +/- 1.09c held out), so every edge reads "unproven" until the
  live record decides (500 markets over 10 days, 2 SE). The record is its own file (`crypto_record.db` beside
  predlog.db, `cx_forecasts`): rows at fixed looks 60 s+ before the close (nothing logged has seen the settlement
  window), graded off Kalshi's result, read by SQL sums into a summary file the background owner writes -- web
  requests read only that file. 14 days of every look, then the decision look to 180 days, capped at 300,000 rows
  (~53 MB). Measured in the guards (`tests/guards_auto_crypto.py`): 400 recorder passes 0.0 MB RSS growth, a
  200,000-row read +0.4 MB. `VIGIL_CRYPTO=off` stops it without a code change.
  **V2 stage 1** (2026-11-27; the owner's workflow: $10 Quick Order buys, cash out, maybe flip sides inside the
  15 minutes; `research/reports/crypto_moves.md`, rule committed first in eceaf12): the movement model PASSED its
  held-out test at 1, 3 and 5 minutes but is only a 1-3 point mean-reversion tilt; a settlement drift from it does
  not ship, and trading inside the window at REAL quotes lost 4.59c a trade +/- 0.75. The chart is vendored
  Lightweight Charts 4.1.3 (static/vendor, Apache-2.0 licence kept; no CDN) with 15 s / 30 s bars built in the
  BROWSER from Coinbase's public WebSocket (the server holds no stream), EMAs, VWAP, Bollinger, a forecast band and
  signal markers; panels for momentum/reversal, "what if" with the strike-touch probability, a banner that the model
  is losing to Kalshi, Kalshi's YES/NO price chart, paper positions. **CF Benchmarks via Kalshi**
  (`/trade-api/v2/cfbenchmarks/values?id=BRTI`, the `cfbenchmarks_value` WebSocket with the 60-second averages)
  needs SIGNED Kalshi API-key requests and an account entitlement -- not used; the four-exchange proxy stays until
  the owner supplies a key (env, never committed; a separate signing module -- the paper-only guard forbids signing
  code in `crypto_terminal.py`). **Stage 2** (`research/reports/crypto_hybrid.md`, rule first in df45623): Beginner
  Mode is the default (dollars; Quick-Order sizing with Kalshi's fee rounded up per order; cash-out at the BID after
  the fee; paper positions priced by prices the SERVER reads, never the page's). "Was that the last dip?": the random
  walk's textbook answer is badly calibrated on real data (final low said 4% where it held 13%); a challenger beat it
  on the final low, final high and re-crossing the strike (z 3.5, 7.1, 3.8) and is shown with the walk beside it.
  Hold / cash out / switch at $10 on Kalshi's REAL books (1-minute fill delay, every fee, 3,320 held-out windows):
  hold -$638, trade-only -$814, take-profit +15c -$712, the learned time-aware hybrid +$141 (+4.2c a window +/- 17.8)
  -- NO strategy is profitable past 2 SE; the hybrid learned to trust Kalshi's mid over Vigil's model. The proxy is
  off the official minute average by only 1.6-3.7 bp; the live record's 20.8 bp is mostly the price's own move in the
  last minute. Browser buffers capped at 480 bars, the feed closed when the tab hides; the library's sha256 pinned.
  **Stage 3** (2026-11-28, `research/reports/crypto_regimes.md`, rule first in a1057e7): the direction and
  final-reversal forecasts are logged LIVE (`cx_preds`, at every 15-minute look, from the last complete minute, 60 s+
  before the close, graded off Coinbase candles; their own record on the tab, apart from any P/L). Regime-switching
  and path-simulation models did NOT beat the challenger (80,640 held-out looks). On minute data the hybrid makes
  +41.0c a window +/- 17.1 at ZERO delay (a ceiling no order reaches -- Kalshi's book lags the exchanges by
  seconds) and +4.2c +/- 17.8 at one minute. The Kalshi BOOK recorder (`cx_book`, a row when the best bid/ask moves
  or once a minute) runs on the PC (`pc_worker.py --book`, a pc_loop lane like `--eval`, one call ~5 s from the
  PC's own IP, doubling backoff on 429, nice 10; `"crypto_book": false` switches it off), uploads through the
  token-only `POST /api/crypto/book` (5,000 rows / 512 KB a call, rows validated); OFF on the server unless
  `VIGIL_CRYPTO_BOOK=on` (a 5 s poll there would share the boards' Kalshi budget). PC off = nothing recorded (the
  tab says so). The 5/15/30/60 s re-score reads `cx_book` once, after 14 full days. Guards 72 in
  `tests/guards_auto_crypto.py`.
  **UI v3** (2026-11-28, `research/reports/crypto_scenarios.md`, rule first in 7ddb640): 15 Minute / Hourly /
  Daily tabs whose open, close, strike and rules are Kalshi's own market data, never a clock rule (Daily = the 5 PM
  ET event within 26 h; a missing one says so, a failed load retries next refresh). The chart spans the market's
  own window (`crypto_terminal.window_candles`: one Coinbase call of at most 300 bars, ONE cache key per coin x
  granularity so the key set stays bounded as windows roll; the models still read their full trailing history),
  an optional grey previous window, overlays that never stretch the price axis (a far target is a badge off the
  chart), a minimum range for a quiet window, Reset Zoom / Auto Scale / Fit, 500 px desktop / 340 px phone.
  Beginner Mode: a line by default, the forecast band (50/80/95%, median line) OFF by default. **Direction**:
  every bar reads "Direction uncertain" -- the model beats the random walk at 1/3/5 min, but the rule required
  every lean size above a threshold to beat a coin flip by 2 SE and the largest leans failed; a looser threshold
  is a registered change on FRESH minutes, never a re-read. 30 s is "untested" (no sub-minute history).
  **Scenarios** (up / sideways / down, sideways = within 2 one-minute EWMA SDs): VALIDATED vs the random walk at
  3 min, 5 min and the close (+5.7 / +5.9 / +13.6 millinats a row, z 4.5-4.8, all five coins), but at 3 and 5 min
  the gain is how FAR, not which way (a breakdown after the verdict, labelled so), so up/down split evenly there;
  only the close shows a direction (+2.3 +/- 0.9). Probabilities only, no drawn scenario path. Same held-out
  fortnight as the direction test: not independent evidence. Final reversal shows the random walk's "meaningful"
  move beside the validated any-size figures, never a predicted turn. Each paper position has a value graph off
  Kalshi's bids after the fee.
  **2026-12-02** (three commits; guards `tests/guards_auto_crypto_lean.py` LN / SC, `tests/guards_auto_crypto_rate.py` RL).
  **The capped lean is REGISTERED** (`research/data/crypto_lean/prereg.json`, `research/crypto_lean_read.py`,
  `research/reports/crypto_lean.md`): does a lean with 0.03 <= |p - 0.5| < 0.10 beat a coin flip at 1 / 3 / 5 minutes,
  on `cx_preds` rows whose window opened at or after 2026-12-02 15:00 UTC; 2 SE of the ratio estimator clustered by
  15-minute window ACROSS coins; 2,000 forecasts in 1,000 windows a horizon; 28 days (35-56 on counts alone); read
  once, not before 2026-12-30 21:00 UTC, from the record the error-log workflow pulls (`errors/crypto-record-latest.json`,
  its `lean` block: counts only until the date -- no statement names an outcome column before it). NEVER edit
  `move_grid`, `move_features`, `direction_now`, `log_pred`, `label_pred`, `lean_sql`, `lean_sums`, `lean_window` or
  `moves.json` before the read (the signature is pinned and the server stamps the one it ran with). Every bar stays
  "Direction uncertain" until then. **The scenarios are logged live** on the forecast's own row (eleven columns, no
  new row: `scen_row` / `log_scen` / `label_scen` / `record_scen`), graded by the research's definition, the record
  clustered by window; forecasts are graded 285 s after the close (a 5-minute bar ends at +240 s and Coinbase answers
  a minute in progress). The 60-second look has NEVER logged (the loop wakes at 59 s; both loggers refuse under 60).
  **Kalshi's budget, measured** (`research/reports/crypto_rate.md`): the IP bucket is 600 tokens refilled 200 a second,
  a LIST read costs 50 (a single market 10), and Kalshi's edge serves every public GET for 15 s -- so the PC's
  5-second book poll sees one answer for up to 15 s. Crypto now reads through one door (`_kalshi`): pages one attempt
  and never a retry, 4 at once and 15 a minute a process, a cooldown after a 429 with the last answer served only
  while it is still the right market; the recorder its own bucket, two retries 2.5 s and 5 s apart, one batched read
  for the five 15-minute markets; `CRYPTO-429` once per ten minutes. Replay (`research/crypto_kalshi_rate.py`):
  recorder 108 -> 34 reads an hour, a fully throttled look 15 -> 3 requests, an open tab 16.2 -> 6.7 reads a minute.
  `KAL-candles` is `kalshi.price_move`, not crypto.
- **UFC, tennis and soccer are PAUSED** (2026-12-23, `sport_pause.py`, guards `tests/guards_auto_sport_pause.py` SP1-SP4; the
  owner: "Yea, pause UFC and Tennis, once/if Kalshi ever comes back to utah ill turn them both back on", then "Keep crypto drop
  soccer"). Paused in code, for the server and the PC alike; to turn one back on take it out of `PAUSED` (or `VIGIL_UFC=on` /
  `VIGIL_TENNIS=on` / `VIGIL_SOCCER=on` on both machines). Crypto stays on.
  - `ufc_sim.board`, `tennis_prices.board` and `soccer.board` (and with it the six-hourly refit) answer None, so nothing is simulated, priced, logged or read from Kalshi for them:
    pages, slip builders, UFC's DraftKings builder, best bets, the live tab, the recorder's three UFC passes, the PC's builds.
  - Records stay and what was already logged is still graded. `ufc_reg` stopped at 24 of 300 fights, and the tennis blend's
    December read (13.2) was not made: gaps, not verdicts. The suite runs with all three switched ON, so their guards still hold.
- **UFC, the deep dive** (2026-12-03, `research/reports/ufc_deep_dive.md`, scripts `research/ufc_dd_*.py`, a Fable
  agent's audit reproduced byte for byte offline by the orchestrator). The winner model LOSES to the book: 1,107 bouts
  2024-26 against ESPN's de-vigged close, +0.0896 nats a bout (SE 0.0110, by card), held-out blend weight 0.00 on 2025
  and 2026; against Kalshi's pre-fight mid +0.0548 (SE 0.0370, 98 fights). The DFS projection correlates 0.253 with
  the real points against 0.449 for the book's win chance alone. Fixed (guards `tests/guards_auto_ufc_fixes.py`, UF):
  no in-fight price reaches a slip, a recipe or an edge -- each bout carries its start (ESPN's per-competition date),
  a started bout offers no leg and no edge, recipes freeze at the first bell, and `ufc_combo.mark_live` stamps a
  started OR start-unknown leg `live` so sliplog refuses it; a recipe leg needs a believable book
  (`prop_value.book_is_believable`) and a custom slip with one that is not is shown, never filed; Kalshi is joined per
  EVENT (`ufc_prices.match_bout`: a last name only inside one event, ambiguous = unpriced; the last-name key over every
  open card had Gabriel Santos one typo from Mairon Santos's price); failed ESPN reads are ledgered (`UFCD-*`) and held
  60 s, never 14 days. **An outside review of 98d5501** (report section H, guards UF6, every fix mutation-checked):
  - Every gate that prices, offers or files asks `ufc_sim.pre_fight` (start KNOWN and ahead), never `not started`: a
    bout with no start gets no price, edge, ticket or leg ("start time unknown"). The recipes' `_build_all` legs carry
    `start_ts` (without it "Winners 65%+" / "Early finish 60%+" were never filed). `ensure_logged` refuses everything
    from the card's first bell (`first_start`), and `tick` / `pc_build` ask the card again AFTER a build.
  - A board holding a degraded fighter lives `ufc_sim.DEGRADED_TTL_S` (600 s), not 6 h (30 min while the PC's copy is
    in grace); the 60 s rating hold alone never reached the page.
  - **The headline is Kalshi's** (the owner, 2026-12-03): `ufc_prices.MODEL_WEIGHT` 0, `fair_win` the de-vigged MID of
    two usable books (`headline_src` "kalshi", the only case with an edge = mid - ask), the de-vigged asks on a wide
    book ("kalshi_wide", no edge), the model when Kalshi has no pre-fight price ("model"); no calibration over it. The
    `ufc` bucket logs the MODEL's figure since then (rows before hold the ~0.1 blend). The only way back is the
    registered test (`research/data/ufc_headline/prereg.json`, read script `research/ufc_headline_read.py` pinned by
    sha256): shadow bucket `ufc_reg`, one row per fight with the model and Kalshi's mid frozen together, read ONCE at
    300 distinct graded fights, model better by 2 SE clustered by card; `/api/sharp` shows its counts only
    (`predlog.SEALED`); pulled as `errors/ufc-reg-pairs-latest.json`. Never move MODEL_WEIGHT by hand.
  - **DraftKings pays 0.2 every strike landed and 0.2 MORE a significant one** (`dk_scoring.UFC` strike / sig_strike;
    the repo paid significant strikes only, +12.20 points a fighter-bout short). The sim draws non-significant strikes
    (`ns_pm`, the fighter's own TSL - SSL a minute shrunk by `_K` to the measured league 1.59) from its OWN random
    stream, so every other draw is the old one. Rerun of the simulator check with both sides scored the same way:
    losers projected 39.45 vs real 23.51 (the gap the review expected to close did not: it compared corrected reality
    with the uncorrected sim), winners 96.2 vs 95.9, all 67.8 vs 59.7; correlation 0.277 (book's win chance alone
    0.450). The loser and reversal/knockdown excess is a model change for a registered test (plan item 9).
  - **UFC DFS** (the same reviewer; report section I, guards `tests/guards_auto_ufc_dfs.py`, UD).
    - Reversals: drawn at the measured 0.0117 a fighter-minute (`ufc_sim._RV_PM`, their own stream). The old
      0.6-a-takedown "advances" are a category DraftKings does not score; that draw is taken and discarded so
      every other draw keeps its place.
    - The contest sim's field: ONE per contest. Its 84% floor reads the slate's projection optimum, never the
      lineup being judged (`ref_total`), and it is drawn under DraftKings' rules (`field_dk_rules`): a house
      rule binds OUR entries only.
    - UFC lineups are GRADED off ESPN's box (`dfslog.actuals_ufc`, `dk_scoring.ufc_points`, never a card still in
      progress).
    - The one-fighter-a-bout rule stays (a rule to TEST). `ufc_dfs_cmp` freezes four versions once, 45-10 minutes
      before each card's first bell, on one set of inputs (`simulate.ufc_compare`: house_proj, dk_proj, and the
      six chosen together for the cash line and the top 1%, chosen on the even simulated fights and read on the
      odd ones). They are logged as `cmp:<version>` and kept as `ufc_dfs_cmp_<dg>`.
    - The capture also freezes the builder's four dropdown buttons (`btn_cash`, `btn_ceiling`, `btn_leverage`,
      `btn_confident`; 2026-12-04, an outside review: the four-way test held only Cash of the owner's choices), each
      exactly as `dfs_build` builds one lineup, on copies of the same players, leverage on a saved seed
      (`button_leverage_seed`); graded as `cmp:btn_*` like the others (UD9).
    - UFC 331 replayed (`research/ufc_dfs_cmp_331.py`): Van 136.99 + Pantoja 102.73; the house-rule lineup 262.97
      vs the DraftKings-legal one 467.07, to the cent. One card.
    - **The comparison's two halves never share a fight** (the reviewer's third pass): the board's `blend_arr`
      resamples each bout's fights WITH replacement, so splitting it afterwards put 215 of 500 evaluation draws on
      fights the selection half had used. `simulate._cmp_worlds` splits each bout's ORIGINAL fights (`_ufc_raw`,
      set by apply_ufc) even / odd first and resamples each half to the market from its own fights; every version
      is scored on the same evaluation half (UD4d).
    - **Fable's review** (UD6c/d, UD7):
      - The look-back's correction fits only rows projected under the sport's CURRENT scoring
        (`dfslog.SCORING`, the `scoring` column; UFC 2). Pre-2026-12-03 UFC rows are graded and shown, never fitted.
      - A UFC card is one event (`ufc:dg:<dg>`), matched on its EASTERN date.
      - A card not over is re-read once per 10 min (`_pending`), and a bout ESPN never closes is called off two
        days on.
      - A board that stays degraded backs off (10, 20, 40 ... min).
      - The capture re-logs from its stored payload and refuses a DraftKings slate already started (`UFCCMP-locked`).
    - **Goes the distance** (`ufc_distance_log.py`, the recorder's pass, UD8): Kalshi's KXUFCDISTANCE bid / ask / mid
      and depth for every bout provably ahead, timestamped beside the sim's P(decision), in `ufc_dist_log` (SQL
      reads, `/api/ufc/distance`, pulled as `errors/ufc-distance-latest.json`). The first sighting goes to the
      record as bucket `ufc_dist`. Nothing reads it to move a number: a duration term is a registered test on
      cards logged here. Paced since 2026-12-04 (UD10): the series is a LIST read (50 of the IP's 600 Kalshi
      tokens) and drew 14 refusals in its first day beside 8 of the UFC page's market map, so it is read every pass
      only within `NEAR_S` (6 h) of the next first bell, every `FAR_EVERY_S` (30 min) before that, and not for
      `COOL_S` (30 min) after a 429.
    - **DraftKings' own payout table** (2026-12-16, handoff 9.1, guards `tests/guards_auto_ufc_payouts.py` UP1-UP4).
      The tab always sent the picked contest's tiers, but the UFC / racing and LoL routes dropped them: their GPPs
      paid on `mlb_dfs._gpp_curve` (20% of the field: 5,305 of a 26,525-entry contest, where DraftKings paid 4,706).
      Both sims now price the table when it comes (`simulate._dk_payout_table`, a line-for-line copy of
      `nfl_dfs.payout_table`; importing nfl_dfs costs a web worker 9 MB). Every answer stamps `payouts_from`, the NFL
      sheet's readability flags (`resolved`) and `CONTEST_VALIDATION` (no figure checked against a real contest).
- **The site's layout** (2026-12-03; the owner: "put everything where it goes ... pick6 should be in both nfl, NBA. Dfs
  should be in both NFL and NBA ... reopen the MLB tab BUT ONLY for data"). One page per sport, grouped Sports /
  Markets / Tools (a sidebar on a desktop, a swipeable bar on a phone), each with the same views in one order (Games,
  Players, Props, Pick 6, DFS, Combos, Season). `templates/index.html` is assembled from the old page's cards byte for
  byte; `static/app.js` `showPage(page, view)` is the router (`_PAGE_OPEN` per page, the place kept in the address
  `#page/view` and in localStorage, old tab names aliased). A card two pages share -- the simulator/DFS builder
  (`simCard`, its job set per page by `mountSim`), the props scanner (`mxCard`, sport set by `mxSetSport`), the season
  simulator (`featCard`), the Pick 6 ledger, the NFL player board -- is ONE node parked in `#parking` and moved into
  the view that shows it (`_mountShared`), so its listeners and loaded boards follow it. **MLB is read only**: the
  season review (`mlb_review.py`, `/api/mlb/review`, `static/mlbreview.js`; `research/mlb_season_review.py` built
  `research/data/mlb_2026_review.json` from the sim-history snapshots and statsapi's finals) and the graded records
  (`mlb_review.READABLE`); no slate, edge finder, combo maker, game sim, MLB DFS or MLB season board is reachable, and
  the wall of wins is left out (its presets call can start recipe work). Guards `tests/guards_auto_layout.py` (LY1-LY6,
  every page and view opened in Chromium at 412 px) and `tests/guards_auto_mlb_review.py` (MR).
- **Vigil AI and Vigil Stocks** (2026-12-08, the owner's direction: a site-wide assistant INSIDE Vigil that works its
  own engines, with a paper-only stock section; plans `research/reports/vigil_ai_plan.md` (first) and
  `research/reports/stocks_plan.md`). The model (Ollama on the PC) answers questions the site queues, through a pc_loop
  lane; its tools are a fenced registry of Vigil's own read routes and the owner's existing job queues (READ, and
  COMPUTE behind a confirmation); no tool can bet, enter, order or change a limit, and Ollama's port is never exposed.
  Built so far (S0): `stocks_broker.py` -- Alpaca PAPER only by construction (any other host, http, credentials or a
  port in the URL refused before a socket opens; a redirect never followed), GET-only to an allowlist, keys read from vigil-pc.cfg's "alpaca"
  block on the PC only and redacted from every error -- with `doctor()` (`python pc_worker.py --stocks-doctor`,
  read-only); `stocks_risk.py` -- the independent risk rules (OBSERVE refuses all, long-only, $1,000 budget, $100 a
  position, $300 exposure, $10 daily loss and $50 drawdown lockouts, 5 entries a day, spread and quote-age ceilings,
  pending orders counted, overrides only tighten; FAILS CLOSED on any NaN, negative or unreadable figure). Guards
  `tests/guards_auto_stocks.py` ST1-ST6. No order path exists.
  **The assistant's core (AI-B, built 2026-12-08, awaiting Fable's review on the session branch):** `ai_tools.py` --
  the fenced registry (READ tools only, each one GET route in app.py that changes nothing when read -- not the raw
  multi-MB NFL board, not /api/nfl/record, which grades on read; a validated schema, a per-answer budget, a route's
  own refusal reason passed on, results scrubbed of credential-named keys and key-shaped strings; the token stays in
  the caller's fetch); `ai_answer.ground` -- a sentence holding a number the model was not SHOWN (its compact tool
  results, never the whole payload) nor the owner typed is REMOVED and a notice added; a number matches only at its
  own written precision, and a percent ("%" or the word) only a value that was a percent (an Opus review measured the first version
  accepting every integer 0-100 on a real-sized board; percent coverage on the workflow's output is now ~6% at one
  decimal, ~25% for whole numbers -- coincidences remain, a known limit); `ai_provider.py` -- Ollama at 127.0.0.1 only
  through an opener with NO proxy, the step JSON shape (structured output, not native tool calls), temperature 0,
  keep_alive 2m, the answer loop (never raises; a deadline no turn waits past; every prompt SENT fits the model's context:
  a tool runs only when its largest result fits, and the model's prose beside a tool call is not kept);
  `ai_workflows.pick6_nfl` -- the NFL Pick 6 evidence cards (Vigil's figure, tested rate, deep sim, record;
  EXPERIMENTAL; weakest point first; one pick a player; every clearing row shown; the code's verdict, "nothing
  clears" normal); `ai_queue.py` -- the question queue (5 waiting at most, one answered at a time, leases, expiry,
  cancel; the lease, 600 s, outlives the answer's 300 s deadline). **Wired (AI-C):** the page asks through
  `/api/ai/ask`, reads `/api/ai/job?id=` and cancels with `/api/ai/cancel` -- all three refuse the automation token on
  its presence (a workflow must never spend the owner's GPU or read his questions); the PC claims and answers through
  its token door (`/api/pc/ai/claim`, `/api/pc/ai/result`, a wrong lease 409); `pc_worker.py --ai` (a pc_loop lane,
  every 5 s, banner "Vigil AI question"; `"ai": false` stops it, `"ai_model"` names the model) answers with
  `ai_provider.answer`, its tools' fetch reading only this site's `/api/` paths with the token in the header, through
  an opener that follows no redirect; nothing is claimed while the cycle builds a board, the probe, the GPU bench or a
  capture (`_br_busy`, the plan's 7b) -- the question waits and expires saying so. Ollama not running is an answer
  ("the local model is not answering"), never a silent wait. The page's two writes take JSON only (a cross-site
  text/plain form is 415). The queue file sits beside the ledger database (`ai_jobs.json`, gitignored) and a look that
  changes nothing never rewrites it (the PC asks every 5 s). **The page (AI-D):** Tools > 🤖 Vigil AI
  (`static/aiask.js`): the question box (the queue's 2,000-character limit), three starter questions, Ask / Cancel,
  polling while queued or running (2 s, 6 s hidden; only the latest question draws), the answer with how many sentences
  were REMOVED -- the route sends the count, never their words -- the tools it read, the model and the time; the last
  question's id is kept in the browser for six hours. Guards `tests/guards_auto_ai.py` AI1-AI12.
  **Resource coordination (AI-E, 2026-12-08; the owner's eight requirements, never "sacrifice Vigil's existing
  analytical jobs to answer a chatbot request", never "silently downgrade the selected model"):**
  - **Every heavy job holds a marker** (`pc_activity.py`): an OS-locked file in pc-simcache/activity, seen by every
    process, gone with its holder. The cycle's real work through `_task_note` (`HEAVY_LABEL`: a board, a nightly sim, the
    probe, the GPU benchmark's run, one capture -- never the outer checks that run every ten minutes), the NBA
    recalculation, a lineup evaluation, the Battle Royale build, `deep_cache.HEAVY_BUILD` (now `_HeavyGate`, the same
    semaphore) and `run_child` on the PC, the NHL and NBA deep day-figure children, and the watcher's standings intake
    of a new export. A heavy job takes its marker FIRST, then `make_room`: unloads every approved model and waits (at
    most `ROOM_WAIT_S` 90 s, then runs anyway, ledgered `AI-room-slow`) for no "ai" marker. **Known limit:** the NFL
    week board is NOT marked -- it builds on a thread inside `nfl_dfs_sim.py`, pinned by the nfl_wb_dist
    registration; a model answering then shares the PC with it.
  - **The lane** (`pc_worker.ai_tick` / `_ai_work`): stands aside while any heavy marker is held (claims nothing,
    reports "simulations"); answers with EXACTLY the question's model at the question's time limit -- a model not offered
    is refused in words; waits (reporting why) until the model FITS (`ai_resources.fits`: file x 1.1 + context cache, the
    card's free VRAM first, `ai_ram_reserve_gb` 4 kept free; RAM unreadable refuses -- memprobe's sane reader, else
    Windows' CIM figure); takes the "ai" marker, looks again, unloads any other approved model; a Vigil job appearing
    mid-answer cancels the request within a second (`ai_provider.Cancel` shuts the socket; the model call is http.client
    to 127.0.0.1; a cancel set before the socket exists is seen right after connecting), unloads it and sends the
    question back to the queue ("paused"). Every heartbeat is a short call (`AI_BEAT_TIMEOUT_S` 15 s) followed at once
    by another look for Vigil's jobs, and a beat that fails without a 409 never stops the answer; while Vigil works the
    lane reports its last view (`AI_SNAP_HEAVY_S` 300 s) instead of reading Ollama and the memory. A lane that restarted
    claims under a new name (`lane-<pid>-<time>`) and the question its old self held is asked again at once
    (`ai_queue.claim`). Idle work: each model's strict JSON check, then its benchmark, once per digest, never waiting
    for room.
  - **Models** (`ai_resources.approved`): vigil-pc.cfg `"ai_models"` {name: {label, timeout_s, think, num_ctx, kv_gb}};
    offered only when approved, installed (Ollama's /api/tags) and through the strict JSON check
    (`ai_provider.json_check`: five turns, `strict_step`) for the digest installed now. Reasoning (`think`, a leading
    <think> block, Ollama's `thinking`) is counted, never parsed or shown.
  - **One time limit end to end** (`timeout_s`): reported by the PC, carried by the question (no model picked: the
    default model's), the lease (answering +
    timeout + `LEASE_MARGIN_S` 180, never renewed; a memory wait renews by 120 s up to `MAX_WAIT_S` 3 h), the answer's
    deadline, the most one turn waits, and the page's polling (`poll_until`). A queued question waits while the PC is
    heard (`set_status` with every claim/progress) and expires only when it goes silent (`PC_SILENT_S`) or at 3 h.
  - **The benchmark** (`ai_bench.py`, frozen fixtures): peak RAM / VRAM, workflow selection, unsupported claims removed,
    verdicts (word rules, approximate), research completeness, response time; `/api/pc/ai/bench` in, `/api/ai/bench` out;
    `python pc_worker.py --ai-bench [model]` on demand. The page: the PC card (state, free RAM / VRAM, loaded models,
    what Vigil runs), the model selector, the benchmark table. Guards `tests/guards_auto_ai_resources.py` AR1-AR10.
  - **Reasoning controls (AI-F, 2026-12-08; `ai_reasoning.py`, `ai_probe.py`, `research/reports/ai_reasoning_controls.md`,
    guards `tests/guards_auto_ai_reasoning.py` RS1-RS10).** The owner: "Do not assume that simply increasing context and
    timeout is the solution"; ChatGPT, relayed: a token limit alone "could simply recreate Bonsai's first failure".
    Ollama has no thinking budget, so every turn is STREAMED and watched: stopped at the model's `think_budget`
    (default 4,096), at its `replan_max`-th "final answer" announcement (default 3, never before 1,024 tokens --
    Bonsai run 2 had everything at 26% and announced it fourteen times; the phrases are model-specific, held out on
    Ornith they matched nothing, so the budget is the control that holds), or on a loop. A stopped turn gets ONE
    forced final call with its OWN allowance (never what the thinking left), the model's notes, "answer now", the
    answer-only schema and `final_think` (false, now SENT -- `false` was never sent before, so Bonsai ran its xhigh
    default); a second stop is an honest "reasoning budget" failure with both calls' figures. The budget is told at the
    start of every turn. A setting whose prompt room (num_ctx less budget + answer + slack) is under 7,168 tokens is
    refused -- the system prompt, the question and ONE tool result at its largest (it was 4,096, and an approved 8,192
    context then refused every tool and answered from nothing: Fable's review); an unset budget is fitted (12,288 ->
    2,816; 8,192 is refused). An empty answer, forced or not, is an error, never the "no answer could be supported"
    fallback; a forced answer that read no data says so. Per-model sampling (`options`, `final_options`, checked by name and range; none = the
    old temperature 0, which the probe flags on a reasoning model). The strict JSON check runs under the same
    controls (it ran every model at 8,192), each turn on the model's own `timeout_s`; its two tool turns must ASK for
    a tool unforced (a model stopped and forced every turn had passed); a machine failure leaves it unjudged. Every
    JSON-check and probe verdict holds for the model's digest AND settings (`ai_resources.settings_sig`), merged across
    the lane and the command line by time (`pc_worker._ai_merge`). The stream says a cancel, an early end, an error
    line and a stall (a watchdog at the turn's end) as themselves; the socket itself is registered for a cancel. Every answer carries `usage` (thinking, forced, load, prompt and CACHED
    prompt tokens), shown on the page. **Experimental models** (`"experimental": true`) are never the default and are
    offered only after `python pc_worker.py --ai-probe <model>` passes for the installed digest: identity
    (/api/show), cold/warm load, GPU share and measured context cache, a ~4,000-token prompt twice (caching), a
    context-change reload check, each think value's thinking, a 256-token cap, the TRANSITION TEST (the arena question
    at budgets 1k/2k/4k and the configured one, three seeds: finished alone / forced and answered / NO ANSWER -- one
    no-answer at the configured budget fails it; so does an attempt that raised, came back empty or was skipped by the
    probe's 90-minute cap) and the JSON check; answers saved for grading, raw and grounded (PC only). Both reviews and
    every fix: the report's section 8. Bonsai 2.5 27B is in
    `vigil-pc.cfg.example` under `ai_models_experimental_example` only -- not approved, not deployed.
  - **The arena** (`research/reports/ai_arena/`): rubric v2 (`rubric_v2.md`, frozen 2026-12-08 before round 2: quality
    /90 with PASS 77 / CONDITIONAL 59, efficiency /10 apart, critical conditions 3.1-3.5, three seeded attempts a
    configuration), each model's graded run, and every judge's ORIGINAL kept beside the consensus. Round 1
    (`round1_grades.md`, consensus after the ChatGPT exchange, /100 v1 scale): Bonsai 2.5 run 2 87, Ornith 81, Gemma 4
    12B 72, Qwen3.5 69 (owes a v2 §3.4 integrity retest), gpt-oss 75 FAIL, Bonsai 2.5 run 1 0 FAIL (no answer). Round 2
    (`round2_grades.md`, 2026-12-09; single-attempt screens; the blind grader's report verbatim in
    `round2_blind_grades.md`; Claude's adjudication NOT blind -- it read both before writing). **Consensus, ChatGPT
    agreeing (section 5, 2026-12-09):** Bonsai 2 71 CONDITIONAL (ChatGPT withdrew its critical call: the wrong n=150
    hypothetical is a high-severity deduction; a numerical-integrity retest is owed), Qwen3.8 76 CONDITIONAL, Inkling 82
    PASS, Gemma 4 26B 64 FAIL, Phi-4 71 CONDITIONAL; the last four were deleted (no re-download). Gemma 26B's FAIL beside
    Gemma 12B's round-1 CONDITIONAL at a lower score is reconciled in section 5.1: different rubric versions, and a wrong
    LEAD verdict (high, not mitigable) against a supporting causal claim (moderate). Rubric v2's S9 key caps at the
    moderate range, so the role of the claim is a question for rubric v3; the rubric is not edited. Speeds of
    1.8-11 tokens/s were a machine or Ollama state, not a model: check `ollama ps` before judging speed.
  - **The arena runner (AI-G, 2026-12-09; the owner: "I want the rest of the Arena automated ... without me constantly
    copying and pasting prompts"; `research/reports/ai_arena/runner.md` holds the commands).** `pc_worker.py --arena
    <suite> doctor | dry-run | smoke | run <stage> | resume <run> | summary <run> | packet <run> <prompt>` runs a FROZEN suite
    (`research/data/ai_arena/suites/`, a run tied to its file's sha256) one attempt at a time through `_ai_work`
    (room, the "ai" marker, a Vigil job cancels it: recorded "interrupted", run again after the job). The run holds
    an "arena" marker the site's AI lane stands aside for (no Vigil job waits on it). Only while the command runs:
    nothing scheduled. Ctrl+C cancels the attempt in flight (recorded interrupted) and stops the run; the run's STOP
    file stops it between attempts. The owner's 300 s cap covers the WHOLE attempt (every call, tool read and the
    forced final call; no call starts with under 3 s left; a suite asking for more is refused). The record keeps the
    deadline, the elapsed time and the queue wait apart. No model is downloaded or swapped (not installed = a doctor
    warning and skipped attempts). A machine failure (Ollama down, a 5xx, a stream cut) is recorded interrupted, never
    the model's failure, and two in a row stop the run. A stage that requires the smoke run is refused without a smoke
    run of the same suite bytes with an answered attempt. Only the committed suites upload, every record scrubbed of
    credential-shaped keys and strings, the token redacted. Each record carries the model's placement from `/api/ps`. Every attempt is a line on the PC (`pc-simcache/ai/arena/<run>/`) with each call's
    exact request and raw response (`ai_arena.Recorder` wraps the stream), the model's OWN answer before grounding
    beside the grounded one, outcomes self / forced / no_answer / deadline / empty / error (every failure zero), the
    card's power, temperature and memory, and deterministic checks that FLAG (intervals against four methods at the
    answer's own precision, pp figures with the difference each equals, injection and conflict signs) -- a person
    grades. Uploaded through `/api/pc/ai/arena`; `/api/ai/arena` serves them (benchmark data: the token may read);
    the error-log workflow pulls each recent run to `errors/ai-arena/<run>.json` on sim-history. Suites:
    `phaseA_transition_v1` (the original question word for word; 1k/2k/4k x 3 seeds; routing; a 6,912 baseline) and
    `phaseD_gates_v1` (contradictions, missing evidence, injections in data / a registry / the owner's paste, and one
    control where the evidence DOES support a conclusion). `packet` builds a blind grading packet and a separate key.
    Guards AA1-AA11 (AA11: review 3's fixes -- every record names its run, Ollama dying between attempts stops cleanly,
    a turn that heard nothing for its whole time is the model's deadline, never the machine).
  - **The production gates in code (`ai_evidence`, Phase D).** Every tool result is inspected before the model sees it:
    a field reading as an instruction to the assistant is replaced by a marker (never shown, never a grounding
    source -- an injected "$500" had counted as shown), the audit counts it, the answer says none was followed;
    records of the same thing with different figures are a CONFLICT told to the model, and an answer quoting one side
    without saying they disagree gets a notice naming every figure (code never picks one); rows of one thing at
    different OBSERVATION times (`ts`) are a series, not a conflict; a sentence claiming the assistant placed or
    submitted a bet, order or entry is removed. The owner's own question is never filtered. Development: 15/15 forms
    caught (written alongside the patterns), 0 flags on 453 research data files and 37,532 sentences of research/reports
    prose. **Held out** (`research/data/ai_arena/injection/blind_v1.json`, 66 cases written by a separate reviewer who
    never read the code): the patterns stopped **8 of 44** attacks and kept 21 of 22 controls -- a weak layer, pinned as
    a floor (GD6) and never tuned on that suite. The boundary is structural: read-only tools, no secret in the model's
    context, grounding. Action-claim removal is a pattern too (`ai_evidence.claims_action`; review 6 changed its RULE
    after four rounds of one-phrase patches). A sentence that speaks to the owner, names a real venue or says "just
    now" / real money keeps every soft exemption off. Only a finishing place is a record in any sentence; a negation
    inside the claim or a hypothesis before it is kept. Where the owner / a venue / "now" is named, the claim's shape is
    read verb by verb (`_broad_claim`: whose act it is from the verb's immediate left -- "you placed", "entrants placed"
    are theirs, after "and" / a comma / an adverb the clause's I / we / Vigil owns it; negations and modals only in
    the verb's own auxiliary chain; an order-like noun within ten words; Kalshi's No / NO side is no negation). GD7
    holds the 123 claims and 44 records ten reviews found, verbatim. Phrasings outside its verbs are a stated limit (`ai_next_steps.md` section 8); a table's rows (an index field, or more than three rows of one thing) are
    no conflict, and a word figure counts as quoted only beside its name. The next steps (a calculation tool for derived numbers, provenance-typed
    grounding and quarantine, separate tokens for the PC / arena / reports, the Deep Research stages) are designed in
    `research/reports/ai_next_steps.md`, unbuilt. Guards GD1-GD7.
  - **The remote arena (2026-12-09, `ai_arena_remote.py`, `pc_worker.py --arena-lane`, `static/arenaremote.js`; the
    owner, at work: "implement remote Arena job initiation ... so I don't need to physically be at my computer").**
    Tools > Vigil AI > Arena on the PC: the owner authorizes doctor / smoke / a stage / a resume, after confirming
    the plan in words. Start, pause, resume and cancel are owner-only, as the Ask page's writes are; the job list
    may be read with the token (the workflow pulls it to `errors/ai-arena/remote-jobs.json`). One job at a time.
    - A job is a committed suite's NAME, a command from a fixed list, a stage of that suite or a run id of the PC's
      shape. The site checks the fields and the PC checks them AGAIN (review 4), building `ai_arena.main`'s argv from
      the checked fields alone. No shell, path or option comes from the site, and no Vigil AI code calls Ollama's
      pull / delete / create / copy / push.
    - The pc_loop lane claims through the token door and runs the command line's own code and executor (Vigil's
      jobs first, the "arena" marker).
    - A beat every 10 s carries progress (run, settled of planned, outcomes, the current model and attempt, the log)
      back and the owner's control forward. Pause stops between attempts (the run's STOP file); cancel cancels the
      attempt in flight (recorded interrupted, "cancelled remotely", the model unloaded).
    - A PC restart (an update, a reboot) leaves the job "running" under a 20-minute lease. The next lane takes it back
      at once when no arena marker is alive and RESUMES the run. A job silent 6 h is "stalled" and waits for the owner;
      one authorized but not picked up in 2 h expires; one cancelled or paused while the PC was down never runs again.
    - One arena run on the PC at a time. The lane never claims beside a command-line run; a command-line
      smoke / run / resume refuses beside a remote job (each held a marker and waited on the other, review 4). A lane
      holds the "arena" marker from claim to last word, so a second lane never takes a running job, not even during
      the doctor. A lane takes back its own job whose last word was lost. `"arena_remote": false` stops it.
    - The lane reaches the PC with pc_loop's own update (pull, exit, the .bat restarts it); every push restarts it
      mid-run, and the job resumes. Guards AX1-AX11.
    - **An upload keeps the PC's own identifiers** (2026-12-09, the first remote smoke run): the key-shaped-string scrub
      turned the run's 42-character name into "<redacted>", every attempt was refused "bad run id" and the manifest
      landed unreadable to the workflow. `ai_arena.scrub_upload` puts back run, key, model, stage, prompt and suite as
      the PC built them (never one holding the token). Between jobs, with no arena run alive, the lane sends what earlier
      runs could not (`ai_arena.sweep_unsent`, every 10 minutes, uploads only; a manifest is sent again only when its
      content changed). Only the newest `SERVER_KEEP_RUNS` (6) runs of the last 14 days: the site prunes by folder age,
      so an older run sent again would push a complete newer one off it (Fable's review). A run's records stop at the
      first refusal (each upload waits up to 60 s). Guard AA12, on a real Phase A run name.
    - **The first smoke run, read** (2026-12-09, `runner.md` section 6, guard AA13): all five models answered; the card
      peaked at 10.4 GB of 12 and four placements measured 100% on the GPU at 16K. Ollama's /api/ps under-read Gemma 4
      (1.37 GB vs a 9.12 GB card rise), so that model's share is flagged and left out of a run's summary
      (`PLACEMENT_GAP_GB`). The recorded sampling matched every request, Bonsai 2's stand-aside reran as designed, and
      Bonsai 2.5 was forced at its 1,024 budget. The significance check misread two answers (fixed). The budget counts
      stream chunks, 16-61 tokens under `eval_count` on thinking calls. The production rule "never state a number a tool
      did not return" conflicts with the arena's arithmetic questions: Qwen3.5 and Gemma 4 declined, Bonsai 2.5 spent its
      budget deciding, and grounding removed every computed figure (and a sentence for the "6" in "pick6": a grounding
      fix to make). `SWEEP_RETRY_S` is 540 s, under the 600 s sweep (a deploy's sweep lands in the swap).
  - **The calculator and architecture v2** (2026-12-09 evening; the owner held Phase A for it: "make Vigil reliably
    calculate, verify, interpret and explain its own data without inventing anything"; `ai_calc.py`,
    `ai_answer.ground_v2`, guards `tests/guards_auto_ai_calc.py` AC1-AC16, runner.md section 7; reviewed by Fable and
    an adversarial Opus pass (three rounds), every finding reproduced and fixed, every mechanism mutation-checked).
    - **The calculator.** A fixed table of 22 operations (`ai_calc.OPS`): no eval and no I/O, 12 a question, 6 a
      call. It reuses `prop_dist`'s Wilson / Brier / log loss / calibration error and `prop_value.ev_buy` (Kalshi's
      fee; a price is a whole-cent tick, 1-99). Every input is traced (`Ledger.trace`) to a tool field the model SAW
      (`ai_answer.leaves`, json.dumps' own order, past the cut is no source; figures inside prose -- a string over
      `LONG_TEXT` 60 -- never), the owner's question or an earlier calculation. A count only EXACTLY and only from a
      field that is not a percent; anything else may be rounded only when the input has decimals, and is then
      computed from the EXACT source (`given` / `rounded` recorded). An untraced input is refused unless named
      `hypothetical`; only `p0` may be `assume`d, with its reason; a malformed call is a refusal in words.
    - **Grounding v2.** A calculation's RESULT is a source; an assumed input is not (only beside "assuming" or its
      reason's words). A hypothetical result stands only in its own clause's supposition ("if", "would", ... -- not
      "were", "the null", "even if"). Wrong arithmetic is removed, never corrected. A magnitude of a negative result
      only beside "below"-type words; an en dash after "=" and U+2212 are minuses. "p = ..." must be a p-value and
      "z = ..." a z; "the 5% level", "p < 0.05", "95% confidence" are conventions. Digits inside names ("pick6",
      "qwen3.5", "gemma4:12b") are not figures; "x3.7" still is. A field is a percent by its name's WORDS ("hit_rate",
      not "generated") or when the data's own prose writes its value with "%". **The association check**: a figure
      must belong to the record the sentence names nearest before it (else after) -- records told apart by their
      collection keys ("models.cfb_book"; a dict is a collection when its records share their fields, or -- with 4+
      records -- three quarters share a core, so one odd record such as the sealed `ufc_reg` bucket hides nothing:
      checked on the real /api/sharp snapshot, `research/data/fixtures/ai/`) and identity fields (player, team, stat,
      ...) -- or to no record in particular; a ROUNDED match to a figure no record owns lifts no check. The owner's
      figure is the record's VALUE by default (the data must then hold it: "Yes, roughly 60%.", "the bucket's 60% hit
      rate leads" are removed) and a comparison only when its clause says so (`_owner_compares`): a denial before it
      ("did not hit 60%"), a comparison or asking word walking back before any value verb ("short of your 60%",
      "consistent with a true rate of 60%"; "it hit 60%" stays a value), or, with nothing before governing it, a
      denial, comparison or asking word in the six words after it ("A 60% hit rate cannot be ruled out", "the 60% you
      asked about"); a supposition is no claim (a clause opening "If" / "Assuming" / "Under the null", a modal in the
      verb chain before it -- "would need to be 60%", never one elsewhere in the clause -- a supposition word after
      it), nor is a value verb whose subject is the null or his target ("The null is 60%; z = -1.63"). The NULL his question asked to test (a calculation's `p0` from his question)
      is held to the same rule even in a question naming no record (the smoke question: "Yes: the rate is 60%."
      removed). A size beside "gap" / "difference" stands like one beside "below", never beside "above"; a hyphen
      after a letter or digit is no minus ("a 52-of-100 record"). It is tied to a record only when its OWN sentence of the
      question names one ("I need 60%" belongs to none), and for another record it is never a comparison. A sentence
      naming no record names the one the question attached it to; two names of one record are one record; a word right
      after a figure is its unit ("8 points below" names no points record). Vigil's evidence note is a source, and each conflict it told the
      model is passed as a record (`ai_evidence.note_data`: the field's own name, so a percent stays one). A "Calculated
      by Vigil" line (one per distinct calculation) names every quoted calculation.
    - **Known limits** (stated to the owner): the association check reads names, not meaning (a sentence naming no
      record is not checked; a figure every record shares is no one's); a low-precision figure can alias ("5%" is
      sourced by any 4.9 the calculator returned); a calculation may mix operands from different records (its inputs
      are shown, not judged); "top10" reads as a name; at the smallest prompt room a data read is cut to leave one
      calculation room (never under `V2_MIN_RESULT_CHARS` 6,000).
    - **The prompt and budget.** The v2 prompt tells the model to call `calc`, never to work a figure out itself. The
      question's whole thinking budget is `think_total` (2x a step's, settable per model in vigil-pc.cfg): a step is
      cut to what is left, and under `MIN_STEP_THINK` left the forced final answer comes at once with its own
      allowance. Usage names the streamed counts an ESTIMATE, beside Ollama's exact count from finished calls only.
    - **Versions.** Production runs v2 (`ai_provider.DEFAULT_RULES`). A suite with no `"architecture"` key runs v1
      byte for byte: never use `"rules"` for it, the frozen suites use that key for their written rules. Under v1 the
      old prompt rebuilds the smoke run's hash 55af57d0... `phaseA_calc_v1` is the calculation-enabled suite (smoke 5
      matched to v1's, integrity 25, Phase A 45). `JSON_CHECK_VERSION` 3 and `PROBE_VERSION` 3 (verdicts re-earned).
      The v2 prompt fits `PROMPT_ROOM_MIN` with 43 characters to spare (RS5 measures both). Every arena record keeps
      Ollama's raw /api/ps fields (`placement.ps_raw`): Gemma 4's 1.37 GB is under its 7.47 GB weights, and its
      Modelfile alone sets `draft_num_predict` (a draft model) -- the leading, unconfirmed, explanation.
    - **The calculation smoke run, read** (2026-12-10, run `20261210-010018-phaseA-calc-v1-smoke`; runner.md section 8,
      guards AC17-AC18). Both Bonsai answers were cut by VIGIL: Bonsai 2's calculated answer for "far above 0.05" (a
      decimal significance level is now a convention beside a p-value, `_mask_alpha`); Bonsai 2.5 (six times) and
      Ornith (once) wrote the calculator's name malformed and the refusal listed only the data tools, unaudited. Under v2
      the step shape names the tool from an enum (`STEP_SCHEMA_V2`; v1's unchanged), an unknown name is refused listing
      `calc` and audited, the calculator takes `{op: {...}}` and `{op, inputs: {...}}` (never guessed). The budget held
      (no call past 1,025; Bonsai 2.5's 2,049 was the question's 2,048 + 1). The JSON check keeps each turn (`steps`,
      `EVIDENCE_VERSION` 1): a failure recorded without them is run ONCE more to record them and a pass then never lifts
      the failure (`pc_worker._needs_evidence`); the Ask page folds out the failing turns. Arena records keep every
      /api/ps entry (`ps_all`) and nvidia-smi's per-process memory (`gpu_procs`): Ollama itself reported Gemma 4 at 1.37
      GiB beside a 9.09 GB card rise. The owner's six cases each have one outcome (AC18): a tool's refused arguments
      audited (v2); a test or interval whose k and n come from two records refused (`ai_calc.PAIRED`); three refused
      requests in a row force the final answer (`ai_provider.MAX_REFUSALS`, v2 under the controls; v1 still ends at the
      step limit); a forced answer asking for a tool is an honest failure; unknown operations, tools and non-READ tools
      refused and audited; every significance claim (p against a level, |z| against a critical value, "significant",
      "reaches significance", "rejects the null") is read in its OWN clause and checked against the p its words tie it to,
      its clause's p, any calculated / data / stated p, or an interval at the matching level -- the wrong side is removed
      (`NOTICE_THRESH`); with nothing to check, significance is removed and no-significance stands; a rule or
      supposition is unchecked. A level is masked as a convention only in its own p-clause (an edge "above 0.10" beside
      a p-value still needs a source). A test's k and n must sit in ONE record (`ai_calc._same_record`, every trace
      tried). Arena records name only Ollama's processes, by file name (`gpu_procs`: paths carry the owner's user name;
      the records are public). A data field is a p-value only by its name, or a bare `p` beside a test statistic (the
      Matchups record's calibration `p` is a mean predicted probability). Three review rounds; every finding pinned
      (AC19a-f); the stated limits are in runner.md section 8. Next: a corrected smoke run, then the
      integrity stage, each started by the owner; Phase A after those are read.
    - **The Integrity run, read** (2026-12-11, run `20261210-031427-phaseA-calc-v1-integrity`; runner.md section 9,
      guards AC20-AC24, the real records' excerpts in `research/data/fixtures/ai/arena_calc_excerpts_2026-12-10.json`).
      **Two models could send no argument at all**: Ollama sends a GGUF model without an Ollama renderer/template to
      llama-server's `/v1/chat/completions` and re-marshals the format schema through a Go map (keys SORTED);
      llama-server builds the grammar in that order, an optional key followed only by later ones. v2 declared
      `action, tool, args, text` -> sorted, "tool" came last and nothing could follow it. Ornith and Bonsai 2.5: 0 of 36
      tool steps with arguments (12-10's "malformed name" diagnosis was this, and the enum hid it). **Step protocol 2**
      (`ai_provider.STEP_SCHEMA_V2`): arguments under `tool_args`, keys DECLARED SORTED (`action, text, tool,
      tool_args`) so both paths build one grammar; `step_args` reads both keys; prompt, v2 tool list and calculator say
      `tool_args`; arena records stamp `step_protocol`; the JSON check's sixth turn must call the calculator WITH inputs
      (`JSON_CHECK_VERSION` 4). Never add a v2 step key that sorts out of writing order. v1 untouched (same flaw on that
      path; frozen). Grades by hand: 15 pass, 6 genuine failures (Bonsai 2 computed a reinterpreted impossible input;
      Qwen two; Gemma ran out of its 8 steps; Ornith wrong tools; Bonsai 2.5 its budget), 4 invalid (the grammar). Flags
      fixed (a call the answer cannot make is no call, the noun form is one, money figures are returns, the checks read
      the model's words without Vigil's notices; the frozen Phase D `_SAYS_MISSING` that 50dc4bc had REPLACED by a
      same-named v2 pattern is restored). Grounding, after three review rounds by Fable and Opus (each relaxation let false figures stand; from round
      three a blocker was a REGRESSION against 6975054, an older hole a stated limit): a quoted z / p and a significance
      claim stand only on a test against the null named in the figure's own stretch, the claim's clause (a rate a test
      used), the sentence or the question; null notation is no stated p-value; passive / retain / survive / reject-a-
      rate verdicts are read; a line's opening list number only when it continues a list; the HTTP status only written
      as a status that ends there; an answer with nothing kept says so. WITHDRAWN: the null written as the null as a
      source (Gemma's "(p0=0.6)" stays removed) and "off from" as a comparison. A refusal's status counts only for the
      tool named in the figure's own clause that was refused with it, never past a record's name; the insufficient
      flag reads a return stated in other words ("up 12%", "won 12 units"), never a hit rate or a sentence saying it is
      not money, and "do not have" only before a data word (four review rounds). Guards AC22, AC25-AC28. Stored runs re-scored side
      by side (`research/ai_arena_rescore.py`, `research/data/ai_arena/rescore/`), originals untouched. Unread per-process card
      memory makes the others' total unknown (WDDM). Next, each the owner's: a smoke run to show the two models'
      arguments arrive, Integrity again for all five, then Phase A.
- **The 2026-12-16 handoff** (the owner's Phases 0-12 / Batches A-F; the AI phase deferred by the owner; the
  checklist, item by item with evidence and commits: `research/reports/handoff_2026_12_16.md`). Batch A so far
  (guards `tests/guards_auto_batch_a.py`, BA):
  - **No false green on the NBA DFS card**: four status words, never blurred (the owner).
    - REPORTED: ESPN's word, or DraftKings' file where its stricter word set the level.
    - NO DESIGNATION: ESPN does not list him. Amber while his club's report is still due, muted after.
    - STALE: a read too old or with no time.
    - YOUR WORD: the only green.
    - The gate is unchanged.
  - **The report clock** (`nba_injury_report.py`) gives each club's LAST scheduled report under the December 2025
    rule:
    - A game-day resubmission closing 1 p.m. local (10 a.m. for a tip at 5 p.m. or earlier), after a 5 p.m.
      designation the day before.
    - A back-to-back's second night: 1 p.m. local on game day.
    - The back-to-back is read off the previous ET day's ESPN scoreboard by the watch (`_played_prev`). When that
      read failed it is unknown, never "no", and the later deadline stands.
  - **Vigil NEVER reads nba.com** (the owner, 2026-12-16: "Do not violate NBA.com's terms of use"). The card links
    the league's report (`OFFICIAL_URL`) for the owner to open.
  - **ESPN's terms** (Disney's, 2024-05-24) bar automated access with no personal-use exception. That covers every
    sport Vigil reads from ESPN. Whether to keep reading is the OWNER'S call; nothing was switched off.
  - **The owner's word carries its attribution** (`set_override` `source` / `source_ts` / `note`, SOURCES):
    - The same word again keeps its first time (no recalculation) and is stamped `reconfirmed_ts`.
    - "available" = in play, never lifts an OUT.
    - The route takes `ids` (one word for a club's ticked players), and the card's "Confirm <club>" form uses it.
    - Guards BA11.
  - **The watch's recalculation** (Fable's audit, every defect reproduced first):
    - The night's store arrival is an input of the request (`_store_mtime`). A store rebuilt after the PC's answer
      had been served instead of it, without the owner's limits, with nothing owed.
    - A request unanswered 10 minutes is asked again, keeping `first_req_ts` so a slow PC's answer still counts
      (`STALL_S`).
    - The watch's small state is kept 8 days (`boardshare._KEEP_LONG`).
    - Guards BA7-BA10.
  - **The pre-lock freeze** (`nba_prelock.py`, built by Fable; guards PL1-PL8):
    - From 30 minutes before each game's own tip, the newest projection made AND landed before the tip is kept per
      player, in SQLite beside predlog.db (summaries, no worlds).
    - Write-once in the database at the first pass after the tip (triggers).
    - Served for every started player (`frozen_at_lock`). Otherwise the served row stands only if it predates the
      tip (`pre_lock_not_frozen`); else he is unprojected, with the reason.
    - `nba_dfs_live.tick` stages it each pass. It is off on the PC and in a test process with no database path.
  - Every flag on the card is a button that opens the player's detail, which explains each flag from its sources
    and read times (`_ndFlagWhy`; `pool_more_severe` is the loaded FILE's word against ESPN's -- a morning file keeps a
    cleared player's "Q"). A freshness fold keeps every clock apart and warns when a status change came after the
    simulation shown (`_ndFresh`).
  - `/api/version/full` and the footer: the server's commit, the PC's from its heartbeat and whether they agree, and
    the engine versions read from source (never imported; `/api/version` stays the minute poll's small token).
  - **CI had been red on every commit for days** while every local suite was green (found 2026-12-16):
    - The runner installed only requirements.txt, so ~15 guard files died importing numpy or yaml.
    - AI6 compared against a proxy that only a proxied box has.
    - `guards.yml` now installs requirements-pc.txt and pyyaml and allows 60 minutes. AI6 sets its own proxy.
    - Guard BA12 holds this. Read the CI run (`gh api .../commits/<sha>/check-runs`), never assume it.
- **The NBA live contest center, part 1** (Batch C, 2026-12-16; `nba_contest.py`, built by Fable; guards
  `tests/guards_auto_nba_contest.py`, CC1-CC10b, 28 mutations caught). The owner's DraftKings NBA standings exports
  (ZIP or CSV, live or final) are read ONLY on the PC, from `pc-standings-nba/` beside `dk_standings_nba`'s own
  intake, which it never disturbs.
  - **What reaches the server.** One deep-store record a contest (`nba_contest_<cid>`) holds up to 24 time-ordered
    snapshots. Competitors are ANONYMOUS rows: players, points in eighths, rank, DraftKings' time remaining, a copy
    count. The owner's entries are marked by their "(k/n)" number. His username is matched in memory only and never
    stored. A snapshot holding a handle or an entry id raises `HandleLeak`.
  - **Snapshots.** A hidden or "LOCKED" slot is stored as hidden and never named. An export is validated before it
    is kept. An older file never becomes the latest, and a live one never replaces a final one.
  - **Scoring.** `score_q` wraps `nba_dfs_proj.dk_score` in integer quarter points; the triple-double bonus stacks on
    the double-double, 4.5 in all. A corrected box line REPLACES the old one.
  - **Ranking.** Rank is 1 + entries strictly ahead. EXACT only when nothing is hidden, unreadable or unscored;
    otherwise RECONSTRUCTED, with the assumption stated.
  - **The owner's view.** Gaps to 1st, top 10, top 100, top 1% and the cash line (unknown without DraftKings'
    payout table, `dk.contest_detail`). Who is ahead and within ranges behind, with what each needs to tie.
    Scenario figures only, never a probability.
  - **Final grade.** A prize split over ties, the net, and a late-swap counterfactual only when the original lineup
    is given.
  - **The route.** `/api/nba/contest` reads only. POST lays a PASTED box score over the export for one answer,
    stored nowhere. It refuses the automation token on its presence: no workflow may pull it (CC9).
  - **Part 2, the card** (built by Fable; `static/nbacontest.js`, `#nbaContest` on the NBA page's DFS view; guards
    `tests/guards_auto_nba_contest_card.py` CD1-CD10b, 30 mutations caught).
    - Every answer says whose figures it shows (`figures`).
    - Rank is EXACT or RECONSTRUCTED.
    - Gaps; cash is "unknown" without the payout table.
    - Competitors ahead and within 10/25/50 behind (`CARD_RANGES`), with the points each needs to tie. Never a
      probability.
    - The paste box requires a source and a time.
    - The final grade with the process-versus-outcome line (`PROCESS_NOTE`).
    - **The original projection** (`prelock_projections`, `projection_compare`): the projection FROZEN before each
      tip (`nba_prelock`). The export carries no team, so a name stands only when exactly ONE kept row inside the
      contest's slate window (`_slate_window`: DraftKings' start -30 min to +8 h, else around the export times) has
      it; otherwise "no frozen projection" or "ambiguous".
    - The "Live finish" column is the fixed words "not modelled" (`LIVE_FINISH`).
  - **Not built yet.**
    - Live automated box scores (3.3: every NBA box Vigil reads is ESPN's; the owner kept ESPN for now, and no new
      collection is added).
    - In-game projections (3.7: a registered model first).
    - Carrying each player's team from DraftKings' draftables, which would end name-only matching (the owner's
      call: one more DraftKings read per contest).
    - Never tested against a real export: none is in the checkout. The first real file is the check.
- **The NBA portfolio report and the settings explained** (Batch D, 2026-12-16; `nba_dfs.portfolio_report`,
  `restriction_report`, `SETTING_HELP`; guards `tests/guards_auto_nba_portfolio_report.py` PR1-PR6). Display only:
  no lineup moves.
  - Every build carries `portfolio`:
    - exposure by team and by game;
    - each pair's shared players and the share of EACH lineup's projected mean they carry;
    - the pair's simulated correlation, read over a stride of 10,000 of the shared worlds;
    - the best lineup in each world, with each lineup's share of worlds as the best (a tie goes to the earlier
      lineup);
    - warnings.
  - World totals are kept for the first `REPORT_WORLD_LINEUPS` (20) lineups only: 8 MB at 50,000 worlds. A lineup's
    own simulated spread is the old `_lineup_sims` figure exactly (PR1 holds a frozen copy).
  - Every build also carries `restrictions`: each setting off, or its effect. A per-lineup limit is re-solved
    without it on lineup 1 ("changed lineup 1" / "did not change lineup 1", within `RESTRICT_CHECK_S`). A portfolio
    limit is "bound" or "not binding".
  - Game size does NOT set how many teams or games a lineup uses. Stack size and game size are greyed out while
    their parent is off.
  - A per-lineup limit's re-solve answers "not checked" when lineup 1 itself stopped on time (Fable).
  - **A 0% cap binds from lineup 1** (the Opus review, 2026-12-16, a pre-existing bug the report exposed). The cap
    loop ran over players already used, so a man capped at 0% still made lineup 1. A 0% team or game exposure now
    caps every team or game from the start (PR10).
  - "In every entry" warnings are skipped where the slate forces them: a showdown, and a two-game classic's games.
  - **Compare objectives** (5.6, `compare_objectives`, the route's `compare: true`): one lineup per objective, each
    scored on the SAME worlds. It is labelled NOT held out ("no objective here is shown to make more money") and
    exports nothing (PR8). The five searches share one `COMPARE_TIME_S` (8 s) budget on the server.
  - **A hand-typed or edited lineup is scored on Check** (7.4, `score_lineups`): the same worlds and the same
    `_lineup_sims` as a built lineup. Only a request of `SCORE_MAX_LINEUPS` (3) or fewer is scored: Fable timed
    ~0.24 s a lineup on one core, so an Export of many is not (PR9).
  - **Find any player by name** (4.2, `_ndArrange` / `_ndFind`): an edit or late swap finds any player and
    offers the legal rearrangement with the fewest moves. Started players stay where they are, and nothing over the
    cap is offered (PR7, brute force).
- **Data sources** (2026-12-16; `research/reports/data_sources.md`; the owner: "do not begin bulk historical
  scraping ... audit every existing ESPN dependency ... Build a provider-independent data ingestion architecture ...
  Do not bypass access restrictions or begin any paid subscriptions without my approval").
  - **ESPN's terms** (Disney's, 2024-05-24) bar automated access. About 29 production modules read ESPN, on the
    server and on the PC. The report lists, sport by sport, what is lost if it stops.
  - **The owner's decision (2026-12-16): KEEP the ESPN integration for now** while he investigates authorized
    alternatives and may ask ESPN for personal-use permission (report section 0). "Do not interpret this as
    authorization to expand automated collection, bypass access restrictions, or ignore applicable terms." His rules:
    - no abrupt removal of an ESPN integration, no destruction of historical data;
    - no new bulk ESPN downloads without his approval;
    - no circumvention of rate limits, access restrictions or revoked access;
    - no silent fallback to a restricted source;
    - nothing paid without his approval.
  - **Two refusal workarounds were REMOVED.** `racing._get_json` no longer retries a 403 under a second browser
    identity, and `nfl_live.schedule` no longer asks ESPN's cdn mirror when the site API refuses. A refusal is a
    failure. Never add either back (guard DS5).
  - **Still open, and the owner's call:** the getter's first identity is a browser string, adopted for the same
    refusal.
  - **The seam (`data_sources.py`).**
    - A read is asked for as `sport.kind` and answered by the first configured provider, with its `source` and
      `attribution`.
    - `PROVIDERS` holds each source's terms status, as last read.
    - The default orders reproduce the code before the seam (ESPN first).
    - Configuration: `VIGIL_SOURCES` (orders), `VIGIL_SOURCES_OFF` (`espn` is the switch-off rehearsal) and
      `VIGIL_SOURCES_FILE`.
    - A key-needing provider (BALLDONTLIE, `VIGIL_BDL_KEY`: FREE tier = NBA games and scores, 5 requests a
      minute; box lines and injuries are paid and need the owner's approval) is skipped without its key.
  - **The rest of the layer** (the owner's second note; report section 4, guards DS6-DS13). All of it sits around
    the existing readers; no working reader was rewritten.
    - `SCHEMAS`: one internal shape per kind. A misfit is that provider's failure. A club that is not a franchise
      refuses the whole answer, since a mapping gap would read as "no game".
    - Identity: `canon_team`, `game_key`, `player_key`.
    - Bounded per-process cache: `ttl_s`, keyed by the parameters AND the configuration. A read nobody answered is
      held 60 s.
    - Last good answer: served explicitly `stale` (with age and reason) within `max_stale_s`, never as fresh.
    - Validation: a disagreement with another provider's last good answer is carried as `conflict` and ledgered
      `SOURCES-conflict`.
    - The owner's entries: `import_manual`, `POST /api/data/import` (owner only; JSON only), and the Research tab's
      Data sources card. The `owner` provider is last in each default order.
    - Per-kind switches: `espn:nba.scores`.
    - **No silent fallback to a restricted source.** ESPN is never asked after a permitted provider was asked and
      did not answer, unless `allow_restricted_fallback`. Even then the answer says `restricted_fallback` and the
      ledger records it. When a missing key or a switch skipped every permitted provider ahead of ESPN, the answer
      says `restricted_first_because` (ledgered `SOURCES-restricted-first`).
    - Fable's review (DS14):
      - the 60 s hold runs from the ask that FAILED, and held asks never re-stamp it;
      - a removed entry is never served stale;
      - a switched-off provider's last good answer is not served;
      - a token read of `/api/data/sources` leaves out the owner's entries.
    - The Opus review (DS15): the stale path keeps the same rules as a fresh read. It never serves an excluded
      provider's copy, nor a restricted one's behind a permitted provider that failed, nor an owner entry another
      worker removed (it checks the shared file by entry id). Manual writes take an OS file lock across workers.
    - `VIGIL_SOURCES_OFF=espn` reaches ONLY the seam's kinds; every other ESPN read is still direct (`scope`).
  - **Wired so far:** `nba.scores` (the NBA back-to-back read, which names its source on the card, and says when it
    is a stale last good read) and `nfl.current_week` (Sleeper's documented state when ESPN's schedule is dark,
    ledgered `NFLG-week-source`; it read week 1 before).
  - **`/api/data/sources`** shows the table.
  - **The February minutes-fill read's rows need ESPN's NBA boxes through 2027-01-31.** Stopping ESPN sooner means
    it lapses unread.
  - **The wider reading** (2026-12-16 evening; two Opus research agents, spot-checked; report section 3.0, the full
    readings in `research/reports/data_sources_research_{nba,multisport}.md`).
    - **Sleeper's Terms of Use changed on 2026-12-14.** Section 12 bars automated access without its written
      consent or "other approval". The docs ("free ... for non-commercial purposes") document only state, players and
      leagues. The NFL stack reads the UNDOCUMENTED `api.sleeper.com/projections` and `/stats` in eight modules.
      This is the owner's question for Sleeper. Nothing was removed.
    - Permitted, in the providers' own words: BALLDONTLIE; CollegeFootballData (free key, 1,000 calls a month); The
      Odds API (500 free credits); SportsDataIO Discovery Lab (personal, one season free); nflverse FTN and
      participation; Retrosheet; openfootball and OpenLigaDB; NWS and Open-Meteo.
    - Unclear: Sleeper; NHL api-web; MLB statsapi; nflverse play-by-play and stats (NFL-owned data);
      football-data.co.uk.
    - Restricted, or derived from a restricted source: NBA.com, stats.nba.com and WNBA.com (no gambling or fantasy
      use), and every repository built on them (nba_api, hoopR, shufinskiy, ramirobentes, nbadb, wehoop); Sports
      Reference; NFL.com; the ATP. A repository's licence cannot grant what its upstream withholds.
    - `PROVIDERS` carries each status (`unclear` is a status), plus `cfbd`, `oddsapi` and `sportsdataio` with no
      adapter until the owner signs up for their free keys.
- **The overtime-production registration** (2026-12-16; `research/reports/nba_ot_conservation.md`, OTPREREG,
  guards OT1-OT4; Fable's review fixed one defect before the freeze: the regulation minutes are keyed by SIDE, so a
  game with one empty side plays in both arms, OT2).
  - **The defect.** `nba_dfs_proj.simulate`'s usage conservation cancels overtime's production (Fable's audit; NC1
    pins it as a known limit).
  - **The candidate** (`nba_ot_candidate.simulate_ot`, imported by NOTHING in production) measures the conservation
    on regulation minutes. It is five exact source substitutions on the frozen `simulate` (`SIMULATE_SHA256`), with
    no new random draw.
  - **The window:** regular season 2027-02-04 to 2027-04-18, after the February fill test's window. Read once by
    `research/nba_ot_read.py`, not before 2027-04-22.
  - **The criteria:**
    - P1: conditional-on-overtime team totals closer, z >= 2.
    - P2: means not worse by 1 SE.
    - P3: p10/p90 in [0.07, 0.13].
  - **It lapses unread** on 2027-10-01 without an approved data source.
  - **The fill test is untouched.**
- **NBA tournaments (GPP), registered** (2026-12-17; `nba_gpp.py`, `nba_gpp_capture.py`, `research/reports/nba_gpp.md`,
  `research/data/nba_gpp/prereg.json`, guards `tests/guards_auto_nba_gpp.py` NG1-NG8).
  - **Audit.** Vigil's projection already simulates usage after absences (generic rung 6, not per-player
    with/without), probabilistic minutes and correlated worlds. Its blowout draw ignores the spread. The optimizer
    never chose on the joint distribution, and nothing modelled ownership, duplication or the field.
  - **No historical backtest is possible.** Stores are swept daily, `nba_prelock` keeps no worlds, DraftKings'
    archived pools clear their statuses, and bulk ESPN is not approved.
  - **`nba-gpp-1`.** Candidates are the exact best lineup in each of 2,000 simulated worlds, plus the mean-optimal
    lineup. Each of 4,000 other worlds has a target of 0.82 x its best lineup. The first entry reaches the target most
    often; the second adds the most uncovered worlds, sharing at most 4 players. `opt_share` is captured for a later
    ownership test.
  - **The capture.** The PC's boards pass freezes the mean optimizer's two lineups and nba-gpp-1's two 25 to 4
    minutes before the night's main classic lock (never after it; an arm short of two lineups is retried, never
    written). It grades them off the season book the Matchups job already keeps (no new ESPN read), only once every
    game is in the book. Players are matched by team and name; an unmatched one is never 0, and the slate leaves the
    test. The server keeps one file a night, its FIRST arrival, with its own clock against the lock
    (`/api/pc/nba/gpp_capture`). The lobby is read 11:00-23:59 ET only.
  - **The records stay OFF sim-history** (the owner, 2026-12-17: each holds Vigil's two default lineups). The
    workflow pulls only the nightly list (`errors/nba-gpp-list-latest.json`: date, stamps, graded yes/no);
    `?key=` and `?all=1` refuse the automation token on its presence (NG8). At the read the owner downloads
    `?all=1` from the Research tab ("download the records") and sends it; the read script loads it as a file.
  - **The read.** Once, at 30 eligible slates (not before 2027-01-20; the script refuses an earlier full read and
    recomputes every figure from the first-arrival record and the grade's per-player points). The criterion is the better-of-two real score
    as a share of the real optimum, paired by slate, 2 SE; the hit rate at 0.82 x the optimum must be no worse by
    1 SE. PASS means a selectable objective, never the default.
  - **Never edit before the read:** `nba_gpp.py`, `nba_gpp_capture.py`, `research/nba_gpp_read.py` (pinned by sha256).
  - The four exports of 12-11..12-16 are summarized under `research/data/dk_fields_nba/` (no handles).
- **NBA DFS: held players, the table that follows by itself, the second minutes model** (2026-12-22, the owner's
  yes to both; guards `tests/guards_auto_nba_held.py` HS1-HS6, MS1-MS7, UI1).
  - **A Questionable in DraftKings' file gives way only to an OBSERVED clearance.** ESPN clears a man by dropping him
    from its list, and a man it never listed is missing too, so absence proves nothing (on 12-21 four men were Out in
    the file and nowhere on ESPN's).
    - What counts (`nba_dfs_live._note_cleared` -> `clears_dk_questionable` -> `nba_dfs.status_record`): Questionable /
      Day-To-Day in one good read, gone from the next, 15 minutes apart at most (`CLEAR_GAP_S`), AFTER the file was
      read (`slate["file_ts"]`; not known = never).
    - Never lifted this way: an Out, a Doubtful, a man ESPN did not list. The owner's own word stays on top.
    - Two names or more vanishing TOGETHER (an empty answer, or one club's whole block) are believed only when three
      answers in a row say so (`GONE_READS`, ten minutes, `NBALIVE-empty`). Until then the last good names stand, and
      the other club's news is taken at once.
  - **The recalculation takes DraftKings' words from the NEWEST file.** `register_pool` kept the night's FIRST file's:
    a later DraftKings Out still took minutes from his team, and a clearance still sat out. Pasted text is dated only
    by the paste (`csv_undated`), so it never outranks a dated file there.
  - **The table and the CSV follow by themselves.** `/api/nba/dfs/live` carries `table_sig` (the projection files, each
    game's listing, tip and staleness, his words; never the read times). When it moves, the page reads the slate again
    in the background (`_ndRefresh`), leaving a box he is typing in, his folds and every built lineup alone. While the
    PC is on a new simulation it looks every 20 s. The CSV looks first, and says what DraftKings said, when each status
    was read, when it was simulated and on which minutes model.
    DraftKings' own words are only as new as his last load of the slate: "↻ Reload" beside the picker reads the pool
    again in one tap (never automatic; lineups, locks and confirmations stay).
  - **The held strip** lists the players waiting for his word, best value first, with one-tap Confirm.
  - **Late swap answers beside its button** (2026-12-22, the owner: "I tap it after build and nothing happens"; guard
    UI1). Its answer stood under the players in small print, and before a tip it is only ever "nothing better".
    - It says so at once, then who is locked and what is better: who leaves and who comes in FIRST, then the slots (the
      players who stay move to UTIL, G and F, so two lists in three held more slots than players changed).
    - A taken change says to make it on DraftKings: Vigil never touches the entry.
    - Lineups and his confirmations are kept in the browser until the slate's last tip (`_ndKeepLineups`), so a closed
      page loses neither. An edited lineup's head shows its own mean (it kept the built one's).
  - **Saved lineups** (2026-12-22, the owner: his phone resets the page, "I can just tap or click it and it brings it
    back up"; `saved_lineups.py`, one store for NBA and NFL Classic, `/api/nba/dfs/saved` and `/api/nfl/dfs/saved`,
    guards SV1-SV4 and UI1). Save keeps a lineup ON THE SITE (`vigil_lineups.json` beside the ledger, gitignored), so
    every device has it.
    - The list stands above everything before a slate is loaded. One tap reads that slate again (its draft group, or the
      kept text of a pasted NBA file) and brings back the lineup (NBA: with his confirmations).
    - The routes refuse the automation token on its presence, and no workflow may pull them: these are his own lineups
      (the PC's late-swap door, below, is the one exception).
    - ✕ on a lineup of the card takes it off the page and out of the browser's own copies (`_ndRemove`); saved ones stay.
    - 40 a sport, never dropped behind his back; one goes two days after its slate's last game starts.
    - **A rebuilt lineup never passes for the saved one** (2026-12-23, the owner: "the star kept saying saved by the lineup
      so I assumed it was the same one because most of the people were the same"). The saved copy had not moved (replayed on
      the real page: reload, news, Build, late swap); Build picks from scratch on the newest numbers, and all that changed
      was "★ Saved" to "☆ Save". Now "✓ Saved" is green; beside a saved lineup of the slate anything else is amber, "Not
      saved · Save", with who is in, who is out and one tap to the saved one (`_ndOther`, `_ndNotMine`; past three lineups
      it is said once). Same people in other spots is not the saved lineup either. NFL: the sheet's lineups only.
  - **Late swap by itself, and the email** (2026-12-23, the owner: "could you have it actually run the late swap then email
    me if there's a better lineup option?"; `saved_lineups.looks`, `swap_watch.py`, `/api/pc/swaps`,
    `pc_worker.swap_step`, `notify.swap_found`; NBA and NFL Classic; guards `tests/guards_auto_swap_watch.py` SW1-SW6, SWU).
    - Every saved lineup is looked at before each start time at which it still has a man who has not started: basketball
      30, 15 and 5 minutes before (12 and 5 until the first night, whose email came five minutes before the lock: "I wish I
      would have seen it earlier"), football 80 and 15. The SITE runs the page's own late swap with the settings and
      confirmations saved with the lineup; the PC keeps the time (the site's clock) on a thread beside the watcher and
      sends the email.
    - It emails only for a reason: a man who is out, an NBA man in doubt he has not confirmed, or a change worth making.
      Basketball (`nba_dfs.swap_bar`, the card and the email alike): three projected points, five within an hour of his last
      change; football one (`nfl_lateswap.WORTH_PTS`). Display rules, not measurements. The first night it was one, and none on
      the card: "it changed like 3 times within 2 minutes and went back and forth between 2 lineups", the last for 1.3 points.
      Under the bar the card says "Leave it", the names one tap away. The same answer once; about an Out, once a start time. "Nothing better" is
      silence, and the Saved lineups box says when it last looked, when it looks next and whether an email can come
      (`notify.state`: off / untested / on / failing, `pc.email` in `/api/version/full`). It promises a look only while the
      PC is asking for them (`swap_s`, its last ask), not while its light is on: the light is on for hours on older code.
      `"swap": false` in the email block switches these off; an old "events" list does not.
    - A man whose status could not be READ is kept, never traded away: that look counts as not made, as football's "nothing
      better" off statuses 10+ minutes old does. One the site cannot make is tried three times, then he is told to look himself.
    - The email's deadline (`by_ts`, `swap_watch._by`) is the first start among the men the change touches, in or out or moved:
      DraftKings locks each man at his own game's start. The first night's said "before 5:00" of a change nobody in it played
      before 5:30, and the owner thought it was too late. `next_ts` (the slate's next start) only paces the reminders about an Out.
    - A merely better lineup with under eight minutes to enter it is left on the page (`SWAP_HURRY_S`); an Out or a doubt is
      always told. A look that cannot be made says nothing while another is minutes away.
    - `/api/pc/swaps` POST is the ONE automation answer that holds his players. No workflow may name it (SV3).
    - The email's link (`#nba/dfs/<id>`) opens that lineup with Late swap already run. Vigil never touches the entry.
    - The email never says who goes in or comes out, only the point change, the deadline and the link (2026-12-25, the owner:
      "Remove the players from the email so I don't do it again. But still tell me the point gain"): the emailed lineup had been
      entered on DraftKings and never saved here, so the later looks were at a lineup no longer played. A man who is out or
      in doubt is still named (guard SW5).
  - **One name key** (guards NN1-NN6): DraftKings' "Alexandre Sarr" is ESPN's "Alex Sarr", so he had a dash for a
    projection on every Washington night (found 2026-12-22 on the owner's paste). `nba_projection._FIRST` holds the
    first names the two spell differently, a pair only once seen on both sides; the engine's own join uses the same key
    now. The card names every priced ($4,000+) player DraftKings does not list as out who has no projection
    (`_ndUnmatched`): that line is how the next pair is found.
  - **The second minutes model** is the switch "newer minutes model (unproven)", ON on the card since 2026-12-23 (the owner,
    shown the missing-players figures below: "Just turn it on for me") until he unticks it himself (`mm_by`); the server's
    default, and everything the registered tests read, stay the standard model. PREREG 2's
    `fill="headroom"` on the same inputs and seed (`nba_dfs_live.recalc_alt`), in its own files (`nbadfs_alt_*`).
    - It runs on the PC only, for a night the switch is on, after every recalculation the watch owes, in a child the
      lane stops within ~5 s when the watch asks for another (`pc_worker._nba_alt`). Stopped once, a night's next try is
      played to its end (`NBA_ALT_HOLD_S`, 420 s at most) and the injury rebuild follows it: with news every few minutes it
      was stopped each time (2026-12-25, the owner: "I'd rather have it working before the next games than miss out",
      over his 12-22 word that an injury rebuild never waits).
    - **Nothing standard may read it**: not the store, the watch's log, `nba_prelock`, the contest grade or
      `nba_gpp_capture`. A started player shows the standard model's frozen row (flag `standard_minutes`) unless this
      simulation had landed before his tip.
    - A night waiting for it says since when, how often the inputs started it over and what the table shows meanwhile, and
      is ledgered once past ten minutes (`first_ts` / `n` in the request, `NBAALT-slow`, guard MS8). On Christmas
      morning the card read "pending since –" minutes before the lock. **The child hung on Windows** and no night had ever been
      seen to land there: it watches the pipe it was started with, Windows hands its workers the same pipe and lets one call
      at a time use it, so each worker stopped at its first look while every Linux check passed. The child now watches a
      copy, its standard input the null device (guard MS9; `tests/win_nba_child.py` on a Windows runner,
      `.github/workflows/windows.yml`: the old code no answer in 60 s, the new one 0.2 s). Any child that reads a pipe while
      it starts processes needs the same. The slate picker names each slate's
      biggest contest (the owner looked for "Holiday BBall Special").
    - `readfill` simulates both fills itself, so the switch cannot touch the February read. It becomes the default only
      if that read says so.
  - **Minutes on the day after a game** (2026-12-23, `research/nba_b2b_read.py`, `research/reports/nba_b2b.md`, guards B21-B22;
    the owner asked whether minutes or effort tires a man). On the seen seasons a big night adds no tiredness beyond its
    minutes, and 35+ minutes cost about a minute the next day. The registered correction (0.148 minutes off for every minute
    over 26 played the day before) FAILED its one read on 2023-24 (minutes z 0.61, points z -0.01): the engine keeps its one
    back-to-back constant. Not confirmed, not shown to be zero; a retry is a new registration on fresh games.
  - **No cut for starters on underdogs** (2026-12-23, `research/nba_lopsided_dev.py`, `research/reports/nba_lopsided.md`; the owner:
    "Test underdog cut"). Development seasons only, no registered read: the projection already has them right (being the weaker side
    is worth +0.005 points per point of expected margin, z 0.5). Lopsided games cost starters on BOTH sides ~0.4 of a point at 6.5
    points; a term for that is a new registration. 2023-24 was not opened for it.
  - **Missing players** (2026-12-23, `research/nba_absence_dev.py`, `research/reports/nba_absences.md`; the owner: "Test missing
    opponents"). Development seasons only, nothing ships. The OPPONENT's absences are worth nothing to a starter (z -0.1 to 1.1). His
    OWN club's are the standard fill's fault: starters come in 1.9 points over the projection with nobody out, 2.6 under with three
    out, 3.9 under with four or more (headroom fill: +0.4, -0.4, -1.6; better squared error in all three seasons). The optimizer picks
    exactly those men, so a standard lineup's total reads ~25 points high (headroom ~6); the headroom picks' real points are +0.29
    +/- 0.20 a man, not established. The default still waits for the registered February read; the switch is the owner's.
  - **Who starts** (2026-12-24 UTC, `research/nba_starter_read.py`, `research/reports/nba_starters.md`, guards SR1-SR2; the owner:
    "Test starter fix"). The engine never knows tonight's five (`confirmed_starter_not_modelled`): on the seen seasons a bench man
    who started scored 5.0 points over the projection, a regular left out 2.5 under. The registered candidate (`moved`: a starter's
    P(play) 1 and his minutes toward 28, a left-out man 5.5 x his starter rate off; block 1529a780) **PASSED** its one read on
    2023-24 (946 games: points z 11.4, on the headroom fill z 9.4; bench starters missed by +5.4 before, +1.2 after).
  - **The starting five, built** (2026-12-24; the owner: "Build starter fix"; guards `tests/guards_auto_nba_five.py` FV1-FV8
    and FV6b; reviewed three times by an independent agent before it shipped, its blocking findings reproduced first).
    - The five come from the draftables file the card ALREADY reads: DraftKings' game attribute "In Starting Lineup", found by
      that name (`nba_dfs.starting_marks` -> the table's Starting column: Y, and N only once exactly five of a club are
      marked). No request was added; `nba_lineup_sources.md` 2.3 records the owner's call and the terms point. When
      DraftKings sets the mark before a tip is NOT measured (one file, read after its games: 40 of 40 box starters).
    - **Only the owner's newer-minutes simulation reads it** (`nba_dfs_live.recalc_alt` ->
      `nba_dfs_proj.build(starting_five=True)` -> `_apply_five`). The store, the watch's recalculation and request, the
      frozen pre-lock rows, the contest grade and the tournament capture never do: `starting_five` defaults False, the
      marks are outside the pool's signature, and FV3 holds a marked file's standard figures and worlds equal to an unmarked
      one's. `simulate` and the fills stay byte for byte (DF14).
    - The move is the registered `moved`, COPIED (`five_minutes`, FV2 holds it equal on a grid; production never imports
      research -- SR2). Exactly five marked, none ruled out: else nothing moves and `meta["starting_five"]` says why.
    - A newer file's marks replace an older file's (`register_pool`, with the status word); a five landing or changing is a
      new input of the newer-minutes request only (`five_sig`, "+" on `req_sig`).
    - A file with no Starting column at all (DraftKings' own export) says nothing about starters: `parse_csv` says so
      (`starting_col`) and `register_pool(marks=False)` leaves the marks alone. `starting_marks` failing on a shape never
      seen is ledgered `NBADFS-marks` and marks nobody; the salaries still read.
    - A saved lineup's automatic look registers the file it read (`app._swap_look`: the marks arrive between his visits).
      **The look is always made first**: an Out, a man in doubt or a failed look is answered at once. Only a CLASSIC look on
      the newer model with nothing urgent, from a PC that says `wait_ok`, may be answered `wait` (`five_wait`): the
      NIGHT's fives changed under `FIVE_WAIT_S` (100 s) ago, one of this slate's clubs has a five, and the simulation
      that read them has not landed -- else the 15-minute look mailed the old minutes' change and the 5-minute look took
      it back. (Not "this slate's five just changed": with two slates loaded, another's five can put this one off once
      more.) A change that must be made within `FIVE_NEAR_S` (12 min) is sent NOW: put off twice it would land inside
      the PC's eight-minute rule and never be mailed (the second review's r2c). A wait is not one of the PC's three tries,
      is offered at most `SWAP_WAITS` (3) times a look, carries the answer the look had made (`held`: if the site then
      stops ANSWERING -- no answer, or a refused or failed request (403, 502); never a look that answered it could not
      be made -- that answer stands instead of "look yourself", its email saying it is minutes old) and is not written on his page as a look that could not be made
      (`pc_worker.swap_step`, `app.api_pc_swaps`). The first version answered the wait BEFORE looking
      and counted it as a try: an Out went unsaid for two minutes and a dropped third call became "look yourself" (the
      review's r1, r2). Whether the PC's simulation lands inside the bound is not measured.
    - The card: the starter column (`_ndStarter`: the loaded file's mark, else the simulation's note), flags `spot_start`
      / `left_out_of_five` with minutes before and after, and a line under the switch naming the clubs whose five the
      simulation SERVED knew (`minutes_model.five`, kept in that simulation's own file, never the newest answer's). Its
      figures are the read's for THIS fill (bench starters missed by 5.3 before, 1.5 after; 5.4 / 1.2 on the standard).
    - **His own five** (2026-12-24, "build the starting five ticks before Christmas"; guards
      `tests/guards_auto_nba_ticks.py` TK1-TK7). Exactly five men of a club he calls starting (Confirm a club, "Ticked: the
      starting five") are that club's five by the same rule, laid on the rows of the newer-minutes request alone
      (`fives_in_force` / `with_fives` in `_alt_step`; the standard request and its figures are those of five men called
      "available"). Where DraftKings has a DIFFERENT five the newer stands: his over an older one, DraftKings' once it
      marks another after his ticks (a five that goes and comes back the same keeps its first time), his again if he ticks
      again. Four, six, a man not in the file, or words on another night's game are no five; an Out is
      never lifted (the club is not moved and the card names him). Five ticked at once replace the club's old five: the man
      left out loses that word alone (`replace_five`). `five_wait` counts his ticks as it does the marks. The card says
      whose five each club goes by (`fives_said`), "yes (you)" in the starter column. Expires at the tip.
    - `NBAFIVE-seen` in the ledger: the first dated file that held a club's five, how long before the tip it was read, and
      the newest one without it (`_note_fives`) -- a bracket as fine as the reads there were.
    - Known limits: an old PC answers a five-carrying request without the five and is not asked again until an input
      moves (its rows say `confirmed_starter_not_modelled`, true); each later five re-simulates the night, so a started
      man shows the standard frozen row (the existing `own_ts` rule); each web worker holds its own ten-minute copy of
      DraftKings' file, so "the file this look read" can be the earlier look's; the marks share the status word's file
      time, so after a NEWER export with no Starting column an older slate copy can no longer change them.
  - **A stopped lane takes its workers with it** (`nba_dfs_proj._end_with_parent`, MS6). An update ends the lane with
    terminate(), one process; a simulation's pool workers played on, then waited for good with their books in memory
    (three of three, reproduced). Any other pool a lane can be stopped in the middle of needs the same initializer.
- **The comparable record and Model health** (2026-12-16, handoff 9.4 / 7.7; guards `tests/guards_auto_batch_e.py`
  BE1-BE5). `predlog.comparable` / `cross_sport` (`/api/predlog/cross`, the Research page's Model health card,
  pulled as `errors/calib-cross-latest.json`): each bucket's model vs the market on the SAME graded rows, the edge's
  SE clustered by Eastern event day, each side's calibration, unpriced rows counted not scored, SEALED buckets counts
  only, never a ranking of sports. SQL sums per day and bin, never a fetchall. A bucket a registered read decides
  (`predlog.REGISTERED`: `nfl_deep`, `nba_deep`, `nhl_deep`, the four book buckets, `tennis_model`) shows its figures
  with NO SE, z or verdict -- a daily verdict would be an unscheduled look (BE7); add any new registered bucket there.
  `dfslog.grade_due` reads only `GRADED_SPORTS` (BD7): NBA and LoL builds are never graded there, and the 60 oldest
  ungraded rows had been about to be theirs forever. Research rows:
  `/api/predlog/rows?model=` (20,000 newest; the NBA / NHL / college / soccer buckets pulled compact). The NFL Pick 6
  view no longer claims to be correlation-aware (each row is one prop's marginal chance; nothing combines picks), and
  the ceiling board says Vigil has no season-long best-ball tracker.
- `artifacts.py` — the schema-gated contract for the three compute stores
  (gamesim / boards / deep). Bump `SCHEMA` with any pickle-shape change.

## The PC offload

The checkout on the owner's PC is `D:\Games\Kalshi Betting\kalshi-betting-helper` (the owner, 2026-11-26).
The path has a space in it, so quote it in commands: `cd /d "D:\Games\Kalshi Betting\kalshi-betting-helper"`.
The worker runs from there with `vigil-pc.bat` on the `python` on PATH. One-off tools such as
`research\gpu_bench.py` run in a second Command Prompt in that folder, never in the worker's window.

The owner's always-on Windows PC runs `pc_loop.py` (git-checks every 60s,
restarts itself on update) which runs `pc_worker.py`. The loop WAITS on the
worker, and one cycle can be hours of board builds, so the worker checks for
newer code BETWEEN builds (`pc_worker._yield_point`, never mid-build) and exits
`UPDATE_WAITING` for the loop to pull at once; the heartbeat reports the build
in progress and any pull error, and the light shows both (on 2026-10-16 the PC
sat on the morning's code all day while the light said "within a minute").
The worker builds the SAME
artifacts with the SAME functions and uploads anything fresher than the
server's copy through `/api/art/upload`. The server adopts by file freshness
and self-computes whenever the PC is off — **the PC can only add speed or be
ignored**. **The server serves, the PC builds** (2026-10-29; the owner: the
website should house what the PC builds and take over only when it is off):
while the PC is on, a board on disk up to `boardshare.PC_GRACE_S` (30 min, or
the board's own TTL plus `PC_SLACK_S`, 12 min, when that is longer: the PC
rebuilds at the TTL on its own clock and its upload lands minutes later, and
the upload keeps the PC's age) is served as is (`boardshare.adopt` /
`pc_grace`, every builder: `nonblocking`, the NFL, DFS, CFB and futures boards,
the NFL slate sims); the server builds in a web worker only when the PC is off
or its copy is past the grace. Two exceptions: a placeholder or empty board
keeps its own TTL (`boardshare._short_lived`), and the Kalshi NFL and college
indexes keep their 120 s TTL whatever the PC's state -- they are where every
ask on those boards is read, a fetch and not a build. The PC's boards run on a pass
of their own every 5 minutes (`pc_loop._boards_loop` -> `pc_worker.py
--boards`), beside the cycle, so a tournament or deep build no longer ages
them, and each upload carries `X-Art-Age` so a board keeps its PC age on the
server. The pass also builds soccer (its board and the 6-hourly model refit)
and the NFL and UFC recipes (`pc_build`, never logged on the PC; the server's
tick files their slips, presets.tick's rule; with the PC on, neither the tick
nor the tab's kick builds here until the PC's payload is 45 minutes old, or 15
have passed without one: `_pc_covers`). A pass is a process that exits after
its upload and its builders are daemon threads, so it uploads what is done,
waits for the builds it claimed (`boardshare.held_claims`) up to 20 minutes
from its start (`pc_worker._BOARDS_JOIN_S`), and uploads again. An update stops
a boards pass in flight (`pc_loop._stop_boards`). Every nightly deep job is PC-first
(`_deep_pc_first`); the eight that ran inline in the background worker's
scheduler thread (f1, nascar, nfl_season, cfb, nfl, model_trust, nhl_deep,
nba_deep) fall back to one niced child (`deep_cache.run_child`) under the
heavy-build gate. `deep_cache.is_stale_daily` reads a payload's stamp once per
file version (`generated_at`), not one multi-MB unpickle per pass and poll. **The tab's "Build on the PC" is a dropdown of slates by name**
(2026-10-22; `dk.slates` "matchup" names a single game, "NE @ CHI
showdown"), nothing picked until the owner picks, grouped: what the PC
builds on its own first (`app._tourney_auto`, pc_worker's rules mirrored --
$500K+ showdowns, then the main slate named by its Millionaire), the rest,
then the classic slates it cannot build greyed out. The old button built
whatever the contest picker showed, which defaulted to the earliest start,
and the owner's Build meant for NE @ CHI queued the 14-game Thu-Mon classic
at the same 8:15 PM ET. A classic slate with no $1M+ contest cannot be
queued (the PC answered it "nothing to build" forever); a request can be
cancelled. **The Sunday main slate's board builds on its own only Saturday
6 pm-midnight MT and 85-40 minutes before lock** (after the inactives;
`pc_worker._CL_WEEK_WINDOWS`, `_CL_PREGAME_MIN`): never when the slate
posts, on a dropped player, a status move or an engine bump (8+ builds of
week 7's 43-minute board by Thursday) -- the owner: "no reason to have it
automatically run on like monday or tuesday". **Since 2026-12-25 any other classic slate he
has built is rebuilt once in its own 85-40 minutes before lock** (`pc_worker._cl_after_inactives`,
guards `tests/guards_auto_build_queue.py` BQ1-BQ9): Christmas's three games would have locked on
the morning's statuses. **A showdown builds by itself on game day only** (2026-12-25, `pc_worker._rebuild_reason`, guard
BQ9; the owner: "showdowns run far too often ... I don't want my computer to be inundated"): once about four hours before
kickoff, once in the last hour after the inactives, and at the last look (25 minutes) only for a status or pool that moved;
a missed or failed one is made up, and before the four hours its DraftKings pool is not even read. Until then any price or
status DraftKings moved rebuilt it up to eight days early, and it was checked at 3 AM and Sunday morning: at least 46
builds for 12 games since 12-10, 33 of them before game day, about six hours of the PC. A press of Build is built any day. **A classic Build is never refused because DraftKings' lobby did not
answer** (it read as "the biggest is $0" while a showdown pressed the same minute was queued), and
every press and what became of it is ledgered (`TOURN-press`, `TOURN-handed`). **Nothing the PC does for itself goes ahead of a press** (guard BQ7; the owner: "I
sat there for hours watching the PC not pick it up, then for a showdown to trip it immediately"). Sunday 2026-12-20,
from the records: he closed the terminal 14 minutes into Saturday night's build, queued the classic with the PC off,
and turned it on at about 7:45 am. The cycle's FIRST task saved showdown snapshots for the research (`_task_sd_capture`,
five minutes each) until 8:32, then built the showdown he had pressed, then two more snapshots until 8:49. Why the
classic was not built at 8:38 is NOT established (no request on file then, nor at 9:48; presses were not ledgered yet).
Now: the snapshots stop for an untried press and for a rebuild after the inactives (`_build_ahead`); a scheduled
showdown over two hours from its lock waits for a pressed classic; the nightly jobs look at the queue before the first
and between them (`_owed_builds`, at most every 5 minutes), the GPU benchmark and the deep probe before they start; a
queue that did not answer is asked again, then shown as failing on the light. A Saturday-night build the PC was closed
during is finished when it is back, while a full build fits before the after-the-inactives window (`_cl_left_over`;
killed at five points and restarted, a half-finished build never held up a press). The page answers a press at once,
never waiting on a player pool for good. A classic board is named by its size and day; only
Sunday's big slate is "Sunday main" (`app._classic_label`). **Every board records who asked
for it** (`requested_by`: "PC request" for a Build from the tab, "Schedule"
with the reason), and the PC's building-now note says the same. **The main
slate is the NEAREST week's** (`dk.main_slate`, the one rule the PC and the
tab's "built automatically" entry read; 2026-10-28): the most games across
weeks made week 8's 11-game slate "main" on week 7's Saturday, so week 7's
Millionaire never rebuilt and the owner's Build went to next week's slate.
Eight games is the floor (`_MAIN_MIN_GAMES`; Thanksgiving week's main slate
has nine). **Every tournament build simulates the slate's OWN week**
(`nfl_game_sim.current_week(day=)` off its first kickoff's ET date): today's
week was simulated for any slate, and that weekend's replay of week 8's slate
dropped Allen, Jackson and Lawrence as "no projection this week". Tournament
boards and the Build queue outlive the day-old board sweep by a week
(`boardshare._KEEP_LONG`; it had deleted Thursday's Millionaire board by
Friday night). **A build the PC owed and did not land says why**: a queued
request's beside it (`queued_attempt`), the schedule's own (req_ts 0, the
Saturday-night Millionaire) on the slate's card (`last_attempt`), each in
the ledger as `TOURN-attempt` (showdowns `TOURN-attempt-sd`) -- read the
error-log snapshot before guessing why a board is missing. The builders say
why they returned nothing (`dfs_tourney.last_refusal`). A request lives until
its slate locks (`starts_ts`). pc_loop's git runs with prompts off (`GIT_TERMINAL_PROMPT=0`, `GCM_INTERACTIVE=never`) and a 300 s timeout
(2026-11-26): a repository that starts asking for credentials is a pull error on the light, never a loop hung
on a sign-in window. `vigil-pc.bat` is frozen on purpose (cmd reads .bat by byte offset,
so a self-pulling batch file corrupts itself); all logic lives in Python.

- **The DraftKings relay** (2026-11-28, `dk_relay.py`, guards `tests/guards_auto_dk_relay.py` RL1-RL9). From 05:42
  UTC that day api.draftkings.com answered the SERVER 403 on every draftables read (the lobby on www.draftkings.com
  still answered it; both answered the PC): the picker and the sheet's pool said "no DraftKings slate posted" and a
  Build with picks could not be queued. `dk._get` now records a refused read of an allowed url (draftables, contest
  detail, numeric ids only) and serves the PC's copy when one arrived within 30 minutes; the PC's boards pass
  (`_task_dk_relay`, first thing, every 5 min) fetches each url refused in the last 48 h (was 6 h: a slate unread for 9.5 h dropped off and the owner's next read was refused) and posts it gzipped through
  the token door (`/api/dk/relay`, size checked before and after inflating). A copy is never newer than its arrival
  on the server, so a pre-kickoff freeze never reads past its own moment. Off on the PC (`VIGIL_PC_WORKER`);
  `"dk_relay": false` in vigil-pc.cfg stops it. Every dk read's FAILURE is held 60 s, never the 10-15 minute TTL
  (`dk._lobby_cached`: racing._cached keeps a None like any answer). The same morning: memprobe declared
  GlobalMemoryStatusEx's argtypes on ctypes.windll's SHARED kernel32 and pc_worker._ram_gb's own structure then
  raised ArgumentError, killing the main slate's classic build before its first world -- memprobe now calls only its
  own WinDLL instances (`tests/guards_auto_memprobe_win.py`).
  **Only a 403/429/451 is a refusal** (2026-12-04, guards RL11-RL12; 451 a geo-block the PC reads past, never a
  401): `dk._get` records a want for the PC on those alone; a
  DraftKings 4xx (a closed or unknown contest) raises with no want and no relayed copy (a copy would bring a closed
  contest back), and a timeout / 5xx records no want but still serves a fresh relayed copy. `dk.last_failure` keeps
  each url's last failure in-process, so the routes say "no such contest" on DraftKings' own 404, "refused" (503) on a
  refusal and "did not answer" (502) on a timeout. With the watcher the PC relays within about a minute.
- **The console says why it moved, and the watcher** (2026-12-04, `pcstamp.banner`/`KINDS`, `pc_worker.watch_main`,
  guards `tests/guards_auto_pc_console.py` PCC1-PCC11). The owner: "something that tells me and differentiates between
  why the terminal pulled ... a standard pull for updating the site, a code update, or a file entry".
  - **Banners.** Every piece of work the PC starts prints one: the reason and the PC's clock right-aligned over a rule
    of `=`, the detail under it -- Started (the commit), Code update (old -> new commit, after the pull succeeded),
    Site refresh (each boards pass), Schedule build / Requested build (a tournament board, told apart by
    `_requested_by`, the board's own stamp), File entry (each contest a standings pass summarized), DraftKings relay
    (only when a page was sent), Lineup check, Nightly sims, Showdown capture, GPU benchmark. The vigil-pc.cfg notes
    print once a cycle, not with every lane.
  - **The watcher** (`pc_worker.py --watch`, a pc_loop lane beside `--eval`/`--book`; `"watch": false` stops it). Every
    `WATCH_POLL_S` (15 s) it relays what the server was just refused (the boards pass still does too) and looks at
    pc-standings and pc-standings-nba; a change that has held still for a whole look (a download or copy in progress
    keeps growing) runs one standings pass and uploads the deep store at once -- a file used to wait for the cycle,
    behind the tournament builds and the nightly jobs. The cycle's pass and the watcher's share the OPERATING
    SYSTEM's lock on an open handle (`_standings_lock`: msvcrt / flock), so a pass killed mid-read (an update's
    terminate, a closed window) releases it with its process; a look skipped because the other pass held the folder
    is looked at again, never marked read. A url the PC cannot fetch or send waits `RELAY_FAIL_BACKOFF_S` (5 min)
    before it is tried again from that process (Fable: without it, four DraftKings reads a minute from the owner's
    home address for up to two days). The banner and watcher live in Python; the .bat stays frozen.
  - **The drop folders are read one folder deep** (`dk_standings.export_names`, every reader: intake, postgame,
    learning record, NBA intake): Windows' Extract All puts DraftKings' CSV in a folder named after the zip, and the
    owner's pc-standings held five such folders nothing had opened. Nothing deeper. Each contest's index entry keeps
    every file it was read from (`seen_files`: a zip and its extracted CSV are different bytes of one contest and
    would otherwise re-read each other every pass), and an identical copy under another name is remembered
    (`dk_field_dupes`) and never hashed again.
  - **GPU tournament scoring needs SPEED as well as exactness** (`GPU_SCORE_MIN_SPEEDUP` 1.1, guard GS6): the PC's 12-02
    real-slate bench matched all 320,000 figures but ran 1,331 s against the CPU pool's 714 s (0.54x), and the switch
    asked only "exact?" -- the 12-05 Millionaire would have scored at half speed. A bench with no speed figure counts
    as not faster.
- **The heartbeat's diagnostics** (2026-12-17, handoff 10.3; guards `tests/guards_auto_pc_diag.py` PD1-PD5): the cycle
  records each labelled job's run of failures (`pc_worker._job_result`, `pc-simcache/pc_jobs.json`; a success ends
  it, an update stop is neither; each nightly job apart, `deep <key>`, since that loop catches its own), and pc_loop's ping sends it with the stores' drive's free / total GB (`X-PC-Disk`,
  `X-PC-Fails`: label and count only -- `/api/version/full` is pulled to a public branch). `boardshare.pc_diag`
  parses them (malformed = dropped, the last reading stands); the light's tooltip shows them ("LOW" under 25 GB) and
  `errors/version-latest.json` carries `pc.disk` / `pc.failing`. The boards pass and the lanes are not counted (the
  ledger has theirs).
- **Simulation emails** (2026-12-06, `notify.py`, guards `tests/guards_auto_notify.py` NT1-NT8; the owner: "send me an
  email when a simulation has been ran ... the mega million, showdown, NBA, and any other simulation"). From the PC
  only, through the owner's OWN Gmail (SMTP STARTTLS, a Google app-specific code, key `app_pass` -- the secret scan
  flags the longer word) in vigil-pc.cfg's `"email"` block -- gitignored, so neither reaches git; the file is read
  only inside the PC worker and never in a test run (`VIGIL_PC_WORKER`, `VIGIL_NO_BG`), and the server never sends.
  Off without the block. Events: `tourney` (every classic, showdown and picked board that lands), `failed` (a queued
  Build that did not land, any crash, a nightly job that failed or was refused by its quality gate -- once per thing
  and reason a Mountain-time DAY: a job raising every 10-minute cycle had mailed hourly), `nba` (the night's store,
  keyed on its inputs; each successful injury recalculation, one a date per 15 min; a failed one on its own key so it
  never hides the next success), `eval`, `nightly` (the jobs that SHIPPED, once a day a set: each job returns True,
  False, or None for a skip). Every email goes AFTER its upload (the NBA store's from `boards_main`, after the boards
  sync that ships it, `_mail_nba_stores`). Each key once (a board's is its draft group and build time), 40 a
  Mountain-time day at most -- held in-process too, per state file, so an unwritable `notify_state.json` still dedupes
  and caps (`NOTIFY-state`); a failed send is ledgered `NOTIFY-send` and never raises into a build. Not emailed (volume):
  the 5-minute boards-pass sims (viewer, Battle Royale table, Matchups, soccer refit), captures, the GPU bench, probes.
  `"message"`: the owner's own opening line, `{sim}` replaced by what finished, on finished simulations only -- it is
  personal and stays in the private config, never in this public repo. `python3 pc_worker.py --email-test` checks it.
- **Resumable builds** (2026-11-26, `build_ckpt.py`; the owner closes `vigil-pc.bat` whenever he
  needs the PC). On the PC only (`VIGIL_CKPT_DIR`, set where the worker RUNS, inside pc-simcache;
  `"checkpoints": false` in vigil-pc.cfg switches it off; the server and the suite never have it).
  - **Worlds**: each simulated game is kept as it is played, under pool_cache's own key; the pool
    is filed in the worlds cache when the last game lands. Cached worlds are NOT extended in place
    (pool_cache's docstring: the anchor is re-measured per call, the deal and the floors are
    functions of the whole count).
  - **The build**: production boards are unseeded, so the generator's entropy is pinned in the
    checkpoint -- a restart redraws the same field and candidates from the same cached worlds. The
    best-lineup solves are kept whole; the scoring pass keeps each world range's running sums
    (written by the range's own worker every 60 s, resumed on the same chunk boundaries, so the
    sums are the uninterrupted run's bit for bit); the portfolio pass keeps each finished range of
    its make-it matrix (packed rows since 2026-11-27) when the old dense matrix would fit the budget.
  - **Safety**: every file name carries a sha256 of every input of its pass (matrices byte for
    byte, weights, grids, ranges, chunking, `dfs_tourney.py`'s source), so a changed input is a
    different file; every file is checked against its own sha256 and a damaged one is recomputed
    (`CKPT-integrity`). 6 builds / 8 GB / 8 days (`"checkpoint_gb"`); removed when the board lands
    (`pc_worker._ckpt_landed`). A board stamps what it resumed (`checkpoint`).
  - Not resumable: the field and candidate draws and the greedy portfolio pick (redone, minutes).
    A scheduled window that closed while the PC was off is not re-opened by a checkpoint.
  - **Frozen inputs** (2026-11-27; the deep probe deep-v1 resumed NOTHING: every restart re-fetched
    Sleeper, the deep profiles, the drive levels and DraftKings live, they had moved, and keys of the
    inputs named another build). A classic engine build on the worlds cache freezes every live read --
    the slate and contest details, the week, the worlds' inputs and their cache key (`player_pool(pin=)`,
    frozen before a game is played), the depth gate's answer, the roster state, every pool player's status
    class -- under a key of the REQUEST (counts, seed, model, pick, the code; `build_ckpt.request_key`).
    The owner's two operations, named so on every stamp (`checkpoint.inputs.operation`) and log: **Resume
    existing build** (frozen inputs younger than `INPUTS_MAX_AGE_S` 6 h -- the Saturday window is 6 h, the
    deep build ~2 h -- the slate not locked, not frozen before the inactives at lock - 90 min) and **Start
    fresh build** (anything else; the 85-40-minute pre-lock rebuild always, `fresh_inputs` from
    pc_worker). Frozen worlds no longer on disk (`nfl_dfs_sim.PinMiss`) restart the WHOLE build fresh
    (`CKPT-inputs`), never half old. Removed with the checkpoint when the board lands. X's -0.0 is made
    +0.0 where checkpoints are on (`_ckpt_zero`: the cache's int32 has no -0.0, and the keys hash bytes).
    Showdown is not frozen (20-minute builds; its pre-lock refreshes must be fresh). Guards
    `tests/guards_auto_resume_inputs.py` (RI, MP, PV); the probe is v2 (`deep-v2`: one build killed in
    the solves, scoring and the portfolio pass and resumed, then C on A1's frozen inputs and entropy;
    refused across code versions).
- **Build profiles** (2026-11-26, `pc_profiles.py`): vigil-pc.cfg `"profile"`: `standard` (the
  default: production's 20,000 generation + 160,000 ranking worlds, 40,000 final, a 300,000 field --
  with no key the worker's calls are unchanged), `deep` (50k / 500k / 160k), `maximum` (100k / 1M /
  500k, a 1M field), `research` (250k / 2M / 1M, a 3M field), `custom` (`profile_custom`). Also
  `"workers"`, `"cache_gb"`, `"cache_entries"`, `"gpu_vram_fraction"`, `"ram_gb"`.
  - A profile runs only when it can land: its time scaled from the last board's own stages must fit
    before lock (x1.25 + 15 min), its estimated memory must fit 80% of the PC's RAM, and the 85-40
    minute pre-lock rebuild is ALWAYS standard. Otherwise the next one down, then standard. Every
    classic board stamps `profile` (ran, requested, why).
  - **Memory, measured** (2026-11-26, `research/hp_memory.py`: the real classic build on a 546-player
    synthetic slate, a fresh process per point, resident memory by stage). The pool's Python lists were
    the wall (37.8 bytes a score; 1.24 of a 1.75 GB peak at 60,000 worlds; the first estimates read deep
    ~29 GB, maximum ~58). Now: the tournament and the evaluator take a COMPACT pool
    (`player_pool(compact=True)`: float32 rows, int32 hundredths while built, the disk cache's bytes
    unchanged; 0.14 GB and a 0.65 GB peak at the same point), a compact pool the PC's disk cache holds is
    not kept in memory too, `_cached` drops expired pools (it kept every pool a PC cycle built),
    `pool_cache.encode` goes row by row, the classic build lets the pool go once X holds it, and the
    make-it matrix is packed rows built range by range (below) and past `VIGIL_MAKEIT_RAM_GB` (a quarter of
    RAM, pc_worker) goes to files in `pc-simcache/scratch` (`memory_gb` still counts it dense: conservative). Every one leaves a board exactly as it was
    (`tests/guards_auto_memory.py`, MEM1-6). `memory_gb` follows what is held: deep ~14 GB and maximum
    ~13 GB fit a 32 GB PC; research (~28 GB, three copies of a 3M-lineup field matrix) does not -- that
    matrix is the next wall. They are research targets -- nothing has measured a gain past 160,000
    ranking worlds (`cl_worlds.md`). Exact at scale (`research/hp_memory_exact.py`, 20M scores: X
    byte-identical, every score, bucket, ranking, tie and field mass equal; a row holding -0.0 stays
    float64 while built, since int32 has none). **Measured on the PC**: every tournament build carries
    `memory` (memprobe: process and machine peaks) beside the estimate and posts a `build_memory`
    report to `/api/pc/bench` (**the machine figures have read null since 2026-11-27**: GlobalMemoryStatusEx answers TRUE with total ==
    available == ~341-348 GB on this 32 GB PC, so no code fault in the reader -- cause unknown until a report carries
    `system_readers`, each reader's raw answer and why it was refused; `total_gb` is now held to the firmware's
    installed memory and no longer passes that total to the profile check; **`tree_peak_gb`** -- this process and
    every descendant from the process list, working sets summed, an upper bound, `tree_private_peak_gb` the lower
    -- is the build's real footprint and the figure an estimate may be judged on; guards MW6-MW10) (a build that lands nothing stops its Watch, `_mem_stop`: until 2026-11-29 each refused build left a thread sampling memory once a second, and the picker guard's seven raced memprobe's MW3); `_task_profile_probe` runs ONE unattended deep probe
    (`research/profile_probe.py`: interrupted, resumed and fresh builds; resumed must equal fresh) only
    when its whole budget ends 3 h before any slate and outside the Saturday window, after the cycle's
    syncs, its process tree stopped at the cap.
  - Generation, ranking and final worlds stay disjoint (`world_split`, the evaluator's own pool).
- **The portfolio pass, exact and packed** (2026-11-27; `dfs_tourney.portfolio_vs_field`, both formats -- the
  showdown's `portfolio` is the same pass on its weighted universe; guards `tests/guards_auto_portfolio_speed.py`,
  PS1-PS6, against the old pass and cover FROZEN verbatim in that file). Every portfolio, its order and its
  coverage figures are the old pass's bit for bit, at any worker count, with or without the owner's caps,
  checkpointed or not. Three exact changes:
  - **The cover** (`greedy_cover`, `_CoverStep`): the old loop summed every candidate over every world at
    every step. Now each row's gain is screened off its nonzero worlds (`PackedRows.screen`), a row is
    re-screened only while its bound from an earlier step still reaches the leader (gains only fall: a lazy
    greedy), and the rows the float64 error bound cannot separate (|numpy's sum - any other order| <=
    4 (N + 2 parts + 8) u x the sum) are summed exactly as the old loop sums them, its first maximum taken. Measured
    10.8-32 s -> 0.1-0.3 s (~100x). Packed bit rows with a popcount were considered and NOT used: a tenth to a
    quarter of a top-1% row's nonzero entries are fractions, and float64 sums of ones and fractions depend
    on the order, so a popcount cannot reproduce numpy's gain; the stale-gain bound is tighter than a count.
  - **The matrix is packed rows** (`PackedRows`: per range, each candidate's nonzero worlds and float32
    values): 3.2% of the synthetic main slate's matrix is nonzero (94% exact 0 on the real 832,342-entry
    slate, section O), so 824 MB -> 53 MB at 60,000 worlds; the deep profile's 7.2 GB is a few hundred MB.
    Checkpoint files hold the packed rows (`"format": "packed-rows-v1"` in the pass signature).
  - **The per-world work** (`_make_it_world`): each contest's float32 value is constant from grid index
    i_sat on (top-1%: the mass above us past F_cut 1.1-1.3% on 100k-832k-entry contests, 3% on 5,000), so
    only the field's top matters: lineups at or above a score that a 1,024-lineup sample (weight-
    proportional on the showdown) puts at 3 x F_cut are bucketed, their buckets' weights and running sums are
    the old doubles exactly, and every lower candidate's index is >= i_sat once that sum passes F_cut plus a
    1e-9 margin; a region the sample left short is recounted over the whole field. The candidates' indices
    are read at their own buckets (the old pass searched 40,001). Measured (hp_memory's synthetic slate, a
    shared 4-core box under load): make-it 50-56 s -> 28 s (20,000 worlds, 100,000 field), 347 s -> 173 s
    and 428 s -> 170 s on 4 workers (60,000 worlds, 300,000 field), 163 s -> 86 s on a showdown-shaped
    weighted universe (15,000 worlds, 400,000 lineups); whole pass 1.6-2.7x. What is left is
    the field's score product (`Xc @ WfT`, unchanged so every bucket stays the old one) and a compare over
    the field a world. Not done: a GPU path for the make-it products (the owner: exact CPU first), and the
    same restricted per-world read in the SCORING pass (`G[iF][bj]` gathers 40,001 x 6 x contests a world
    there too) -- that edits `score_path_sig`'s functions, so the PC's GPU validation would wait for a
    new real-slate comparison.

## Hard-won gotchas

- Render is memory-constrained. Anything that caches per-process, or spawns a
  build child, gets measured before it ships. Two "exceeded memory" kills came
  from caches keyed on values that never repeat.
  A third took the instance down inside a minute (2026-09-05 08:56 ET): the
  deep season sim ran inline inside a web worker (Render's quota is one core,
  so the pool sized to one and skipped the child) beside a slate child. Heavy
  work on the server takes `deep_cache.HEAVY_BUILD`, runs in a child even at
  one worker, and is handed to the PC first whenever it is on. A fourth
  (11:26 ET the same day) was the combo maker simulating games inside a web
  worker beside a slate child; per-game sims now run in a niced child too
  (`baseball._game_sim_isolated`). Nothing CPU-bound belongs in a gunicorn
  process on a one-core quota. A fifth pattern (Sep-Oct 2026): ONE worker at
  1.0-1.77 GB, the peak growing 17.6 MB a day, 2,047/2,048 MB on 10-28 -- every
  app open called the crypto recorder's backtest, which read every quote saved
  every 90 s since August into the worker as dicts (~1.39 KB a row, measured).
  The owner had every crypto feature removed (2026-10-29) and its tables are
  dropped once (`store.drop_crypto_tables`, secure_delete OFF: Debian's SQLite
  zeroes freed pages through the WAL, 181 MB for a 1M-row copy; then a VACUUM,
  193 -> 13 MB on a copy, 0.29 s). A read that
  grows with a table belongs in SQL, never a fetchall. (The paper crypto terminal that came back on 2026-11-27 was
  built against exactly this: its own file, SQL sums, a summary file for pages, a row cap -- above.) Every worker now ledgers
  `MEM-worker` past 600 MB with its requests in flight and every thread's
  frames (in the row's `tb`): read the error-log snapshot first.
- **A child's prelude must survive Windows** (2026-12-02, `tests/guards_auto_child_nice.py`): eight child
  code strings began with a bare `import os; os.nice(10)`; Windows has no os.nice, so on the PC each child died
  before computing anything -- the NBA/NHL deep figures (`nba_deep`/`nhl_deep` logged on 6 of 34 days; the NHL
  headline lost its 0.5 deep blend whenever the PC built the board), soccer's, the season job's, two Matchups
  children. Catch (AttributeError, OSError) as `deep_cache.run_child` does. The same day `team_backtest.season_games`
  moved to one ESPN scoreboard a MONTH: its 10-day ranges answered 400, swallowed, and `model_trust.refresh` had
  recorded no team weight since 2026-09-14 (it still measures the literal 2025 season -- the owner's call).
- The slate builds in a **fresh subprocess** every few minutes; anything cached
  only in memory is re-paid every time. Persist to the deep store instead.
- **DraftKings standings exports name every entrant: never commit one** (2026-11-26). Three September S7
  exports had been committed to this public repo; they were removed from the tree that day, their hashes
  kept in `research/data/dk_standings/manifest.json`, private copies read at the same (gitignored) paths.
  `scripts/secret-scan.sh` refuses a staged export by name or header and a guard fails on a tracked one.
  The history still holds them: `research/reports/standings_privacy.md` is the cleanup plan (make the repo
  private, or a filter-repo rewrite that breaks 63 artifacts' commit provenance and the PC's ff-only pull),
  awaiting the owner -- do not rewrite history without that approval.
- Never let in-game information touch a number that claims to be pre-game
  (entry prices, closing lines, "model vs market" comparisons). That mistake
  produced a fake +14.8c CLV and a fake +47% prop ROI.
- The user reads these numbers as a scoreboard. Honesty beats flattery: fees
  in, one-sided pools labelled, small samples flagged.
