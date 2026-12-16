# Data sources: ESPN's terms, the alternatives, and the migration plan (2026-12-16)

The owner (2026-12-16): "Regarding ESPN, do not begin bulk historical scraping. Before making any drastic changes to
Vigil, audit every existing ESPN dependency across all sports and identify what functionality would be lost if
automated access were disabled. Research BALLDONTLIE's documented API and SportsDataIO Discovery Lab's free
historical datasets. Verify their licensing, available endpoints, historical coverage, rate limits and suitability
for our research. Build a provider-independent data ingestion architecture so Vigil is not permanently dependent on
one provider. Add source attribution and configurable provider selection. Do not bypass access restrictions or begin
any paid subscriptions without my approval. Prepare a migration plan for existing automated ESPN access, including
manual alternatives where necessary."

Nothing here changes what Vigil reads today. Every figure below was read from the providers' own pages on
2026-12-16; it is a factual reading, not legal advice.

## 1. ESPN's terms

The Disney Terms of Use ("Last Updated: May 24, 2024", disneytermsofuse.com/english/) cover "Disney Products",
which they define to include ESPN. espn.com/terms-of-use answered an empty 202 and points to the same terms.

- **Section 2.A** licenses use "for your personal, noncommercial use only".
- **Section 2.B(x)** bars accessing the products "using a robot, spider, script, or other automated means" and "data
  mining or web scraping". The only exception is a public search engine's indexing. There is none for personal use.
- **Betting, gambling and fantasy** are not named anywhere.

As written, Vigil's automated reads of ESPN's JSON are not permitted. That covers every sport (section 2).

## 2. Every ESPN dependency

The sweep (2026-12-16) was read-only and made no network request. Every item was cited to file:line in the audit; the
complete table is in the session record.

### Scale

- About 29 production modules read ESPN automatically: on the server, and on the owner's PC in its 10-minute boards
  pass and nightly deep jobs.
- The browser never calls ESPN. No workflow does.
- ESPN is the ONLY automated source for the NBA, college football, golf, UFC and soccer models.

### What would be LOST if automated ESPN access were turned off

| Sport | Lost |
|---|---|
| NBA | the Games board and its record rows; the deep engine's updates; the Matchups book, slate, injury statuses and Kalshi prop matching; DFS projections (so the builder refuses); the injury watch; Pick 6 NBA pricing and automatic grading; the season futures; Opportunity; the Live tab; collection for THREE registered reads (the February minutes-fill read's rows run through 2027-01-31, `acc_b4_h2`, `acc_c1`) |
| NFL | the older week board; the futures records column; the deep play-by-play store's new games (deep profiles, viewer, DFS tournament engine and Battle Royale go stale; the deep futures stop republishing); the roster-aware futures; the fast season sim; the props log and the DFS field capture (they stop at "no week", so Kalshi's and Sleeper's data stop being frozen too); DFS-tab weather; the ESPN projections registered read (`acc_n1`); `nfl_book`; the Live tab |
| College | the board, the parlay and the CFP futures |
| NHL | the Games board and its records (the deep engine's own data comes from the NHL's API and keeps updating, unseen); the season futures |
| Soccer | model figures and refits; DraftKings' line; pre-game logging of the records |
| Golf | everything |
| UFC | everything (card, ratings, sims, DFS, the records, the lineup grader) |
| Tennis | live scores, draws, fatigue (the board itself does not need ESPN) |
| MLB | only the model-trust weight's refresh |
| Racing, LoL, crypto, weather | nothing (OpenF1, jolpica, NASCAR, Leaguepedia, exchanges) |
| Cross-sport | the Live tab; the model-vs-market weights (`model_trust`, which freeze at their last values); DraftKings' book lines read off ESPN's scoreboards |

### Degraded but working

- **NFL drive slate and DFS:** they run on Sleeper and Kalshi. Kickoffs become placeholders.
- **NFL and college records:** graded off Kalshi's settlement, without the real totals.
- **NBA DFS card:** keeps DraftKings' file status and the owner's attributed words.
- **Tennis:** surfaces from keywords and SerpAPI.

### What survives

- **Committed fits:** `nba_matchup/params.json`, `nba_deep_*.json`, `nba_dfs_proj/*`, `nfl_deep_tables.json`. Production
  reads these at runtime, but they cannot be refit without a new source.
- **Graded history:** predlog.db, the Pick 6 db, `nba_prelock`, the DFS actuals.
- **Data already in the deep stores.**
- **Unaffected sources:** Sleeper, nflverse, Kalshi and DraftKings themselves.

### Two places that GOT AROUND a refusal (removed 2026-12-16, guards DS5)

- **A second browser identity.** `racing._get_json` retried a refused (403) request once under a second browser
  identity. Every ESPN read goes through this getter.
- **ESPN's cdn mirror.** `nfl_live.schedule` asked ESPN's cdn mirror when the site API's WAF refused the server.

Both were adopted after ESPN's edge refused the production host. Under the owner's "Do not bypass access
restrictions", a refusal is now a failure: the callers serve their last good copy, and the ledger says why.

**STILL OPEN (the owner's call):** the getter's FIRST identity is itself a browser string. It was adopted for the same
refusal. Turning it off now would blind most sport pages, so it waits for the migration decision below.

### Other findings

- **Week 1 when ESPN is dark (inference, now fixed).** With ESPN dark, the NFL week would have resolved to week 1:
  every week of the Kalshi-derived schedule holds the same real games. It now asks Sleeper's documented state endpoint
  through the seam (DS4).
- **Persistent disk.** `app.py` says the host has no persistent disk, while render.yaml and DEPLOY.md mount `/data`.
  Unverified.

## 3. The alternatives

### BALLDONTLIE

**Pages read:** docs.balldontlie.io, www.balldontlie.io, and the terms at www.balldontlie.io/terms ("Last Updated:
October 20, 2026").

**NBA tiers** (the docs' tier table):

| Tier | Price | Rate | Endpoints |
|---|---|---|---|
| Free | $0 | 5 requests/minute | Teams, Players, Games (scores and schedules) |
| ALL-STAR | $9.99/month, per league | 60/minute | Game player stats (`/v1/stats`, per-game box lines), active players, injuries |
| GOAT | $39.99/month, per league | 600/minute | Season averages, advanced stats, box scores, play-by-play, lineups, projected lineups, standings, odds, player props, DFS |
| ALL-ACCESS | $299.99/month | | Every league |

- A 7-day GOAT trial exists, and a payment method is required at signup.

**Coverage:**
- "The API contains data from 1946-current."
- Advanced stats from 1996.
- Tracking, matchups and lineups from 2018-19.
- Play-by-play and odds from the 2025 season.
- Lineups from 2025-26.
- No start season is stated for per-game player stats.

**Other leagues:** NFL, MLB, NHL, NCAAF, NCAAB, WNBA, MMA, PGA, the major soccer leagues, tennis and F1 each have
their own site and their own per-league pricing. Their tier breakdowns were NOT read.

**Terms:**
- Section 6: "You may use Data you lawfully obtain for any lawful personal or commercial purpose, subject to these
  Terms". Caching, storing and archiving are allowed, with no retention deadline.
- No attribution is required.
- "fantasy sports" and "lawful sportsbook and wagering products" are named as permitted uses. Section 2 says not to
  rely on the data "as the sole source for accepting, grading, or settling a wager without independent
  verification".
- Barred:
  - Building a substitute data API.
  - Sharing keys.
  - Automated access other than "through our official interfaces" (the API is one).
  - Calling the data "official league data".
- Rate limits are not waived.

**Suitability:**
- The terms fit Vigil's use cleanly; they are the clearest of the three providers.
- The FREE tier gives only schedules and final scores. It covers neither box scores nor injuries, so it cannot feed
  the projection research, live box scores or the injury watch.
- The data Batch B needs (per-game player lines, injuries) is ALL-STAR at $9.99 a month for NBA alone: a paid
  subscription, the owner's call.
- Throughput:
  - At 60 requests a minute, a season of per-game lines (1,230 games) is a few hundred requests, paged.
  - Play-by-play is GOAT-only and covers only 2025 onward, so the deep engine's 2022-26 play-by-play could not be
    rebuilt from it.

### SportsDataIO Discovery Lab

**Pages read:** discoverylab.sportsdata.io, its NBA page, sportsdata.io/pricing, sportsdata.io/terms-of-service, the
data-rights FAQ and sportsdata.io/historical-sports-data.

**Free:** "Completly free access to last season's data" (sic). The NBA page says: "Start FREE with last season's
rosters, schedules, and results". Box scores, game logs and play-by-play are not mentioned for the free tier.

**Paid:** paid Discovery Lab packages (Fantasy, Odds) exist; their prices did not render. Deeper history is the
commercial "Vault" ("from 2010 onwards"), with no published price.

**Licence:** "Discovery Lab is licensed for personal, non-commercial use only; public-facing, revenue-generating, or
business-operated products require a commercial license".
- The general terms bar "any robot, spider, scraper or other automated means or interface not authorized by us".
  The API itself is presumably authorized; no page says how a personal-tier app may poll it.
- The commercial FAQ treats betting as a commercial use case. No Discovery Lab clause on betting, fantasy or storage
  was found.

**Suitability:**
- The free data (last season's rosters, schedules and results) does not cover what the research needs (per-game
  player lines, play-by-play, injuries).
- The licence is personal and non-commercial. Vigil is private and single-owner, but whether a betting-research
  tool fits "personal, non-commercial" for SportsDataIO is unanswered; it is a question to ask them in writing
  before any use.
- The free trial's data is "scrambled (intentionally inaccurate)" and is useless for research.

### Sources Vigil already uses, besides ESPN

These are listed so the migration plan uses what is already lawful or already the owner's:

- **Sleeper** (NFL projections and box scores): its API is documented for NFL.
- **nflverse:**
  - Play-by-play: CC BY 4.0.
  - FTN charting: CC BY-SA 4.0.
  - Already credited in the code.
- **The NHL's own api-web.nhle.com**: the NHL deep stack's play-by-play.
- **statsapi.mlb.com**: MLB results.
- **Kalshi**: markets.
- **DraftKings**: the lobby, draftables and the owner's own standings exports. Terms are a separate question,
  already noted in the DFS reports.
- **CF Benchmarks via Kalshi**: not used.
- **The owner's own pastes and typed confirmations**: attributed and stamped, as since 2026-12-16.

## 4. The provider-independent ingestion architecture (`data_sources.py`, guards DS1-DS5)

### The model

A read is asked for by what it is, `sport.kind` (for example `nba.scores` or `nfl.current_week`). It is answered by
the first configured provider that can.

- **`PROVIDERS`** holds every source with:
  - its terms status as last read (permitted / restricted / unverified / owner) and what that rests on;
  - its attribution line;
  - whether it needs a key.
- **`order(kind)`**: the defaults reproduce the code before the seam (ESPN first where ESPN was the source). Nothing
  changes until the configuration does.
- **Configuration:**
  - `VIGIL_SOURCES` (JSON order per kind).
  - `VIGIL_SOURCES_OFF` (providers never to call: `espn` is the switch-off rehearsal).
  - `VIGIL_SOURCES_FILE` (both, from a file).
  - A key-needing provider (BALLDONTLIE: `VIGIL_BDL_KEY`) is skipped without its key. Nothing subscribes or
    pays.
- **`fetch(kind)`** returns the data with its `source`, `attribution`, time, and why each earlier provider did not
  answer. If none answers it raises `NoSource` with every reason. A failure is never retried under another identity.
- **`status()`** and **`/api/data/sources`** show the whole table. The route reads only configuration.

### Wired so far

- **`nba.scores`:** the NBA back-to-back read. ESPN first, then BALLDONTLIE's FREE games endpoint when its key is set.
  The card's report line names the source.
- **`nfl.current_week`:** ESPN's schedule first, then Sleeper's documented state endpoint. Today Sleeper is used
  only when ESPN's schedule is dark.

### Each further kind

Each further kind is an adapter around the code that already reads it, so its guards stay where they are. The
migration plan (section 5) lists them in order.

## 5. The migration plan (proposed; each step is the owner's to approve)

Principles:
- No bulk historical collection, from any source, without the owner's approval.
- No paid subscription without it.
- Never get around a refusal.
- Every number keeps its source beside it.
- Registered reads keep their data clause: they are read only from an approved source, or lapse unread.

### Step 0: done (2026-12-16)

- The two refusal workarounds are removed.
- The seam (`data_sources.py`) is built.
- The NBA back-to-back and NFL week reads go through it.
- Owner-attributed confirmations, and the official NBA report link, are on the NBA DFS card.

### Step 1: the owner's decisions

1. **ESPN's automated reads: keep, phase out, or stop.** Today they continue unchanged, except the two workarounds.
   - If stopped: section 2's lost list goes dark at once, across five sports.
   - The getter's browser identity question goes with this decision.
2. **The February minutes-fill read.** Its rows need ESPN's NBA box scores through 2027-01-31.
   - Keeping ESPN until then keeps the registered read possible.
   - Stopping sooner means it lapses unread (its own rule). The overtime registration (2027-04 read) is in the same
     position.
3. **BALLDONTLIE.**
   - The FREE key: an account, no payment, 5 requests a minute. It gives NBA schedules and final scores now. Approve
     to configure it.
   - ALL-STAR at $9.99/month for the NBA: per-game box lines and injuries. That is a paid subscription, so it needs
     approval. It would replace the NBA box and injury reads.
   - GOAT at $39.99/month: play-by-play from 2025 only. It cannot rebuild the deep engine's 2022-26 history.
4. **SportsDataIO Discovery Lab.**
   - Its free tier is last season's rosters, schedules and results only. That does not serve the research.
   - Its personal, non-commercial licence leaves betting research unanswered. Ask them in writing before any use.

### Step 2: replacements that need no new money (after step 1)

| Data | Now | Replacement | Gap |
|---|---|---|---|
| NHL slate, results, schedule | ESPN | the NHL's own api-web.nhle.com (already in `nhl_pbp`) | its terms are to be read first; DraftKings' line is lost |
| NFL week, schedule, kickoffs | ESPN | Sleeper state (wired) + Kalshi's list (existing) | real kickoffs and byes |
| NFL play-by-play for the deep engine | ESPN | nflverse (CC BY 4.0, already ingested for Matchups; a converter exists in research) | a production converter and a re-validation of the deep tables on nflverse rows (registered first) |
| NFL standings and records | ESPN | computed from final scores (nflverse or Kalshi settlements) | none of substance |
| MLB model-trust odds | ESPN | none free | the weight freezes at its last value |
| NBA scores and schedule | ESPN | BALLDONTLIE free (key) | none for scores |

### Step 3: what needs money or has no lawful free source (the owner's call each)

| Data | Situation |
|---|---|
| NBA box lines and injuries | BALLDONTLIE ALL-STAR, or the owner's MANUAL entry: the attributed confirmations exist; a pasted box score is built for the contest center |
| NBA play-by-play history | the deep engine's tables stay as committed and frozen; no refit until a source is approved |
| College football | no free source found yet: research next |
| Golf, UFC and soccer box data and results | none found yet; UFC and golf would go dark; soccer's headline is already Kalshi's price |
| Tennis live scores | Kalshi's tape already marks in-play; scores are lost |

### Manual alternatives meanwhile

- **NBA:** the attributed confirmation form with the official report link; the pasted box score for the contest
  center.
- **NFL:** Sleeper and the owner's DraftKings exports.
- **Grading:** a hand grade wherever Kalshi does not settle a market.

### Order of work once approved

1. NBA scores via BALLDONTLIE free.
2. NHL via nhle.
3. NFL via Sleeper, nflverse and Kalshi.
4. The records.
5. The paid or unresolved sports last.

Each step is behind the seam's configuration: switched per kind, rehearsed with `VIGIL_SOURCES_OFF=espn` on the PC
before the server.
