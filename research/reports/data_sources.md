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

## 0. The owner's decision (2026-12-16, later the same day)

The owner and ChatGPT read Disney's terms, ESPN's public endpoints, its past developer programs, and the copyright law
and cases on sports statistics. His decision: "For now, I have decided to retain Vigil's existing ESPN integration
while investigating authorized alternatives and potentially obtaining permission. Do not interpret this as
authorization to expand automated collection, bypass access restrictions, or ignore applicable terms."

Their findings, in his words:
- The JSON endpoints are not named in Disney's terms, but automated access is broadly restricted.
- No current official developer authorization was found.
- Public accessibility does not establish permission.
- Raw factual statistics are generally not copyrightable; contractual restrictions on ACCESS are a separate issue.
- Vigil is his personal hobby project: not monetized, no subscriptions, no advertising, no data sold.
- He may contact ESPN about personal-use authorization.

His rules, which bind everything below:
1. Do not abruptly remove existing ESPN integrations or destroy historical data.
2. No new bulk ESPN historical downloads without his approval and appropriate authorization.
3. Do not circumvent rate limits, access restrictions or revoked access. The two workarounds removed below were
   exactly that: they existed only to get past a refusal, and the normal read path they sat behind is unchanged.
4. Do not introduce silent fallback to a restricted source (built into the seam, section 4).
5. Everything stays free unless he approves a cost; no paid subscriptions; no access-control circumvention; no
   unauthorized redistribution of third-party data.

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
  pass and nightly deep jobs. (A plain grep finds 27 top-level modules naming espn.com; the audit also counted two
  that reach it through a helper.)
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

### 3.0 The wider reading (2026-12-16 evening, the owner's second note)

**How it was read.** Two Opus research agents read the providers' own pages: one for NBA sources, one for
multi-sport sources and the other sports. They read documentation, terms, licences, READMEs and pricing only, with no
sign-up and no data call. The full readings, every clause quoted with its link and date:
`research/reports/data_sources_research_nba.md` and `research/reports/data_sources_research_multisport.md`.

**What I checked again myself**, from the providers' own pages, the same day:
- **Sleeper's terms:** "Last Updated: December 14, 2026" (verbatim). The section 12 wording below came to both readers
  through page summaries, not verbatim text.
- **Sleeper's docs:** "free to use for non-commercial purposes", about 1,000 calls a minute, and no projections or
  stats endpoint.
- **CollegeFootballData's terms** (effective 2026-08-12): "Commercial use is permitted."; a free key gives 1,000
  calls a month.
- **The NHL's terms** (2025-10-29): use is "only for non-commercial, informational, personal use". They bar
  "unauthorized spidering, scraping, or harvesting" and copying content into "a database".
- **The Odds API:** 500 free credits a month; DraftKings listed. Its terms (2026-08-31) permit display and model
  training, and forbid resale.

Everything matched what the agents reported. This is a factual reading, not legal advice.

#### The finding that touches Vigil most: Sleeper changed its terms on 2026-12-14

- **The new terms.** Section 12 bars access "through any automated means, bot, script ... without the express written
  consent of Sleeper". Section 12.3 permits third-party access only under "a separate written agreement executed by
  Sleeper, or other approval given by Sleeper, expressly authorizing that access".
- **The documented API.** The developer docs still call it "free to use for non-commercial purposes". That plausibly
  is such an approval, but only for the DOCUMENTED endpoints: NFL state, players, leagues, drafts, and trending.
- **What Vigil reads instead.** The NFL stack reads Sleeper's UNDOCUMENTED `api.sleeper.com/projections` and `/stats`
  in eight modules:
  - `nfl_dfs_sim`: the week board, the DFS boards and the tournament engine's projections;
  - `nfl_data`, `nfl_matchup`, `nfl_usage`, `nfl_season`, `nfl_preseason`;
  - `dfslog`: grading;
  - Pick 6 grading and the props log, which go through these.

  Nothing covers those endpoints. This is the same kind of question as ESPN's, and a bigger one for the NFL, since
  Sleeper's projections are the level the NFL DFS boards stand on.
- **Under the owner's rules nothing changes now.** Integrations are not removed abruptly, and nothing new is
  collected in bulk.
- **Recommendation: ask Sleeper in writing** (section 5, step 1). Its developer contact is the one the docs give for
  "commercial use ... to discuss licensing".

#### Permitted for automated personal use, in the provider's own words

| Source | What it gives free | Notes |
|---|---|---|
| BALLDONTLIE | games for NBA, NFL, MLB, WNBA; teams; players (5 requests a minute) | "any lawful personal or commercial purpose", fantasy and wagering named; box lines, injuries and play-by-play are paid (per league) |
| CollegeFootballData.com | college football: games, box scores 2004+, play-by-play 2001+, ratings inputs (1,000 calls a month, free key) | "Commercial use is permitted."; no bulk redistribution; its own upstream is undisclosed |
| SportsDataIO Discovery Lab | last season (2025-26), a day late, incl. NBA player-game minutes, starters, InjuryStatus, DraftKings points (free account) | "personal, non-commercial use only"; whether personal betting research fits is unanswered; which endpoints the free tier includes is unconfirmed |
| The Odds API | odds incl. DraftKings, 500 credits a month (free key) | display and model training permitted; no resale |
| nflverse FTN charting and participation | as already used | CC BY-SA 4.0, credit "FTN Data via nflverse" |
| Retrosheet | MLB history | any use, with its notice |
| openfootball / OpenLigaDB | soccer results (about 10 leagues / German and some European) | CC0 / ODbL |
| NWS, Open-Meteo | weather | NWS "free to use for any purpose"; Open-Meteo free non-commercial |
| Data Golf (paid, $30/month) | golf fields, results, strokes gained | "exclusively for your own personal, non-commercial use" |

#### Unclear: needs a question or written permission

- **Sleeper**: see above.
- **NHL api-web**: Vigil's NHL deep stack reads it.
- **MLB statsapi**: "individual, non-commercial, non-bulk".
- **nflverse play-by-play, stats, schedules, rosters and injuries**: the repository is CC BY 4.0, but the NFL data
  "belong to their respective owners".
- **football-data.co.uk**: "private individuals only", "league match prediction only". It is partly ESPN-sourced.
  Vigil's soccer research used its closing prices.
- **StatsBomb open data, MySportsFeeds, Ball Exclusives, Basketball-Reference**: Basketball-Reference has a clause
  against fitting predictive models on its data.
- **Pages that would not load**: API-SPORTS, UFCStats, Tapology, Natural Stat Trick.

#### Restricted, or derived from a restricted source

- **League and media sites:** ESPN; NBA.com, stats.nba.com and WNBA.com (terms updated 2026-07-13, section 9: no
  gambling use "including legal gambling activity", no fantasy use); Sports Reference (PFR, FBref); NFL.com
  ("systematic retrieval ... is prohibited"); the ATP (no "gambling or wagering purposes"); UFC.com, Sherdog and the
  PGA Tour.
- **Packages built on them:** nba_api, pbpstats, hoopR / SportsDataverse ("the CC BY 4.0 grant doesn't override their
  terms"), shufinskiy/nba_data, ramirobentes/nba_data, WalrusQuant/sportsleader-data, the Kaggle NBA database, wehoop,
  and nflverse's NGS and PFR sets (already display-only in Vigil).
- **NBA Stat (nbastat.io):** "official NBA game feeds"; entertainment use only.
- **A repository's licence cannot grant rights its upstream withholds**, and these repositories say so themselves.

#### Replacement coverage by sport (free and licensed only)

| Sport | ESPN reads replaceable now | Not replaceable for free |
|---|---|---|
| NBA | scores and schedule (BALLDONTLIE free) | box lines, injuries, play-by-play, starters (BALLDONTLIE paid; one season from Discovery Lab); minutes restrictions (nobody publishes them: the owner's typed word) |
| NFL | schedule and kickoffs (BALLDONTLIE free games); standings (computed from results); DraftKings' line (The Odds API); weather (NWS) | live state, play-by-play (nflverse is unclear, BALLDONTLIE paid); the week from Sleeper's documented state is unclear under its new terms |
| College football | board schedule, results, ratings inputs (CollegeFootballData, free key) | CFP futures only partly (The Odds API / Kalshi) |
| NHL | none verified free (api-web is unclear) | slate and results (BALLDONTLIE $9.99/month); futures via The Odds API / Kalshi |
| Soccer | DraftKings' line (The Odds API); about 10 leagues' results (openfootball / OpenLigaDB) | the other ~70 leagues; shots on target |
| Golf | nothing | everything (Data Golf, paid) |
| UFC | cards (BALLDONTLIE events; Wikipedia, CC BY-SA) | results and fight statistics (BALLDONTLIE paid); the round-by-round box |
| Tennis | nothing | everything (Jeff Sackmann's ATP/WTA repositories answer 404; the ATP bars gambling use) |
| MLB | history (Retrosheet); current odds (The Odds API) | statsapi is unclear |
| WNBA | games (BALLDONTLIE free) | stats (WNBA.com bars gambling and fantasy use) |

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

- **Sleeper** (NFL projections and box scores): UNCLEAR since 2026-12-14. The docs cover state, players and leagues
  "for non-commercial purposes"; the projections and stats Vigil reads are undocumented (section 3.0).
- **nflverse:**
  - FTN charting and participation: CC BY-SA 4.0, credited. Permitted.
  - Play-by-play and the rest: the repository is CC BY 4.0, but the NFL data "belong to their respective owners".
    Unclear.
  - NGS and PFR: derived from restricted sources. Already display-only in Vigil (`RP.restricted`).
- **The NHL's own api-web.nhle.com**: the NHL deep stack's play-by-play. Unclear (the NHL's terms bar scraping and
  databases; the feed is undocumented).
- **statsapi.mlb.com**: MLB results. Unclear ("individual, non-commercial, non-bulk").
- **Kalshi**: markets.
- **DraftKings**: the lobby, draftables and the owner's own standings exports. Terms are a separate question,
  already noted in the DFS reports.
- **CF Benchmarks via Kalshi**: not used.
- **The owner's own pastes and typed confirmations**: attributed and stamped, as since 2026-12-16.

## 4. The provider-independent ingestion architecture (`data_sources.py`, guards DS1-DS13)

### The model

A read is asked for by what it is, `sport.kind` (for example `nba.scores` or `nfl.current_week`). It is answered by
the first configured provider that can. The layer was audited before it was built: Vigil had no shared ingestion
abstraction (each module calls its source through `racing._get_json` or its own getter), so the seam sits AROUND the
existing readers -- each adapter is a thin call into the module that already reads that source, and its guards stay
where they are. Nothing working was rewritten.

- **`PROVIDERS`** holds every source with:
  - its terms status as last read (permitted / restricted / unverified / owner) and what that rests on;
  - its attribution line;
  - whether it needs a key.
- **`order(kind)`**: the defaults reproduce the code before the seam (ESPN first where ESPN was the source), with the
  owner's own entries last. Nothing changes until the configuration does.
- **Configuration:**
  - `VIGIL_SOURCES` (JSON order per kind).
  - `VIGIL_SOURCES_OFF` (providers never to call): `espn` for every seam kind, or `espn:nba.scores` for one kind.
  - `VIGIL_SOURCES_FILE` (all of the above from a file, re-read once a minute).
  - A key-needing provider (BALLDONTLIE: `VIGIL_BDL_KEY`) is skipped without its key. Nothing subscribes or pays.
- **`fetch(kind)`** returns the data with its `source`, `attribution`, `terms`, time, and why each earlier provider
  did not answer. If none answers it raises `NoSource` with every reason. A failure is never retried under another
  identity.
- **`status()`** and **`/api/data/sources`** show the whole table, with `scope` saying what the switches reach. The
  route reads only configuration and this process's counters.

### The owner's list, piece by piece

| Asked for | How it is built |
|---|---|
| Configurable providers by sport and data type | `sport.kind` orders, from the environment or a file |
| Consistent internal schemas | `SCHEMAS`: one shape per kind (typed rows with a key, or a scalar in a range). An answer that does not fit is that provider's FAILURE, and the next one is asked |
| Identity reconciliation | `canon_team` (each provider's club codes into Vigil's), `game_key`, `player_key` (the contest center's name rule, accents folded). A club code that is not a franchise refuses the WHOLE answer, because a mapping gap would read a club's game as "no game" |
| Source attribution | every answer carries `source`, `attribution` and `terms`; the NBA card names its source |
| Source timestamps | `ts` (when read); the owner's entries also keep his `source_ts` and when he entered them |
| Validation against existing records | a fresh answer is compared with the last good one from ANOTHER provider for the same read. A disagreement is carried on the answer (`conflict`: which games only each has) and ledgered `SOURCES-conflict`, never silently resolved |
| Duplicate detection | rows repeated by key are kept once and counted (`dupes`) |
| Cache management | a kind with `ttl_s` keeps an answer that long, keyed by its parameters AND the configuration (a changed order, a switched-off provider or a new entry is a new read); bounded at 256 a process. A read nobody answered is held 60 s (`FAIL_HOLD_S`) from the ask that failed; held asks never extend it (Fable's review) |
| Last-known-good data | a kind with `max_stale_s` keeps its last fresh answer |
| Explicit stale indicators | when no provider answers, the last good answer is served with `stale`, `age_s` and `stale_reason`, never as if fresh and never past its window. The NBA card says "its last good read, N min old" |
| Manual import | `import_manual` / `POST /api/data/import` (the owner's only: the automation token is refused, and only JSON is accepted), validated by the same schema, with his source, its time and a note. The `owner` provider answers from it as "Your entry (<source>)". The Research tab's Data sources card takes and removes entries |
| Independent enable/disable | per provider, or per provider and kind |
| No silent fallback to a restricted source | a provider whose terms are "restricted" (ESPN) is never asked after a permitted provider was asked and did not answer, unless the configuration says `allow_restricted_fallback`. Then the answer carries `restricted_fallback` and the ledger records it. A permitted provider that was switched off, excluded or keyless was never asked, so ESPN behind it is simply first, not a fallback. That case is still said: the answer carries `restricted_first_because`, and the ledger records `SOURCES-restricted-first` |

Known limits:
- The kept answers are per process (Render runs a few gunicorn workers) and are lost on a restart. The owner's
  entries are a file beside the ledger database.
- Sleeper's NFL `week` rolls over on its own clock. ESPN's rule rolls on Tuesday (Eastern). On a Tuesday with ESPN
  dark, the tab may open on the finished week (Fable's review). That is still better than week 1.

### Wired so far

- **`nba.scores`:** the NBA back-to-back read. ESPN first, then BALLDONTLIE's FREE games endpoint when its key is set,
  then the owner's entry. BALLDONTLIE's rows drop postponed or cancelled games and exhibition games (neither side a
  franchise), as ESPN's franchise filter does. The card's report line names the source.
- **`nfl.current_week`:** ESPN's schedule first, then Sleeper's documented state endpoint, then the owner's entry.
  Today Sleeper is used only when ESPN's schedule is dark, and that leaves one `NFLG-week-source` ledger line.

### Each further kind

Each further kind is an adapter around the code that already reads it, plus a `SCHEMAS` entry. The migration plan
(section 5) lists them in order.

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

1. **ESPN's automated reads: DECIDED, keep for now (the owner, 2026-12-16, section 0).** They continue unchanged,
   except the two workarounds. He is investigating authorized alternatives and may ask ESPN for personal-use
   permission. Nothing is removed abruptly, nothing new is collected in bulk, and the seam never falls back to ESPN
   behind another source unless configured to.
   - If they were ever stopped: section 2's lost list goes dark at once, across five sports.
   - The getter's browser identity is still open, and goes with any later change to this decision.
1b. **Sleeper (new, 2026-12-16).** Its terms changed on 2026-12-14 (section 3.0). The NFL stack reads its
   UNDOCUMENTED projections and stats in eight modules. The recommendation: write to Sleeper asking whether a private,
   non-commercial projection tool may read those endpoints at Vigil's rate. Under the owner's rules nothing is removed
   meanwhile. If Sleeper says no, the NFL's projections have no free licensed replacement: Vigil's own engines would
   have to stand without Sleeper's level, which is a large model change, registered first.
1c. **Free keys that need the owner's own sign-up (no payment).** Each is a configuration change behind the seam,
   never a silent default:
   - **BALLDONTLIE** free: NBA, NFL, MLB and WNBA games.
   - **CollegeFootballData** free: college football; 1,000 calls a month is tight but fits a daily board.
   - **The Odds API** free: DraftKings' line on every sport.
   - **SportsDataIO Discovery Lab:** last season, for research only (section 6).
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

### Step 2: replacements that need no new money (after step 1; each needs a free key the owner signs up for)

| Data | Now | Replacement | Terms | Gap |
|---|---|---|---|---|
| NBA scores and schedule | ESPN | BALLDONTLIE free (adapter built) | permitted | none for scores |
| NFL schedule, kickoffs, standings | ESPN | BALLDONTLIE free games; standings computed from results | permitted | live in-game state not verified |
| NFL week | ESPN | Sleeper's documented state (wired) | unclear since 12-14 | the week from BALLDONTLIE's game dates is the permitted alternative |
| College football board, results, rating inputs | ESPN | CollegeFootballData free key | permitted | 1,000 calls a month: a daily board only, no live polling |
| DraftKings' line on every sport (`*_book` shadows, soccer, NFL) | ESPN's scoreboards | The Odds API free (500 credits a month) | permitted | credits limit how many sports and how often |
| Weather | (not ESPN) | NWS / Open-Meteo, already used by `weather.py` | permitted | none |
| Soccer results, about 10 top leagues | ESPN | openfootball (CC0) / OpenLigaDB (ODbL) | permitted | the other ~70 leagues; shots on target |
| UFC cards | ESPN | BALLDONTLIE free events; Wikipedia (CC BY-SA) | permitted | results and fight statistics are paid |
| NHL slate, results | ESPN | api-web.nhle.com (already in `nhl_pbp`) | UNCLEAR | the NHL's own terms bar scraping; ask, or BALLDONTLIE NHL at $9.99/month |
| NFL play-by-play for the deep engine | ESPN | nflverse (already ingested for Matchups) | UNCLEAR (NFL data) | a production converter and a registered re-validation; or BALLDONTLIE GOAT |
| MLB model-trust odds | ESPN | The Odds API (current odds; history is paid) | permitted | no history free |

### Step 3: what needs money or has no lawful free source (the owner's call each)

| Data | Situation |
|---|---|
| NBA box lines and injuries | BALLDONTLIE ALL-STAR ($9.99/month), or the owner's MANUAL entry (attributed confirmations; the pasted box for the contest center; the Research tab's entries) |
| NBA play-by-play history | none licensed free; BALLDONTLIE GOAT from 2025-26 only. The deep engine's tables stay as committed and frozen |
| NBA confirmed starters, minutes restrictions | nobody publishes minutes restrictions as data; starters only in paid feeds. The owner's typed word stays the source |
| NFL projections (Sleeper's undocumented endpoints) | Sleeper's written permission, or nothing: there is no free licensed projection feed |
| Golf | Data Golf ($30/month, personal non-commercial) or BALLDONTLIE PGA |
| UFC results and round statistics | BALLDONTLIE paid |
| Tennis | nothing free and authorized; BALLDONTLIE paid; Kalshi's tape already marks in-play |
| WNBA stats | BALLDONTLIE paid (WNBA.com bars gambling and fantasy use) |

### Manual alternatives meanwhile

- **NBA:** the attributed confirmation form with the official report link; the pasted box score for the contest
  center.
- **NFL:** Sleeper and the owner's DraftKings exports.
- **Grading:** a hand grade wherever Kalshi does not settle a market.

### Order of work once approved

1. NBA scores via BALLDONTLIE free (the adapter exists; it needs only the key).
2. DraftKings' line via The Odds API (one adapter serves every sport's `*_book` shadow).
3. College football via CollegeFootballData.
4. NFL schedule and standings via BALLDONTLIE games.
5. NHL after its question is answered.
6. The records.
7. The paid or unresolved sports last.

Each step is behind the seam's configuration: switched per kind, rehearsed with `VIGIL_SOURCES_OFF=espn` on the PC
before the server. **That switch reaches only the kinds wired through the seam** (Fable's review). Every other ESPN
read is still made directly by its module, so `VIGIL_SOURCES_OFF=espn` is not a site-wide switch until each read
has moved behind the seam. The status route says so (`scope`).

## 6. Batch B (NBA projection research): what licensed data could support it

The owner's list for Batch B: back-to-back workload, previous-game minutes and fatigue, injury-driven usage
redistribution, rotation and starting-role changes, fantasy-point tail calibration, minutes allocation, and
historical validation. Every one needs per-game player lines with minutes and dates, and most need starters and
absences. (The NBA reading's section 3 has the row-by-row table.)

| Source | Licensed | Free | What it can carry | Seasons |
|---|---|---|---|---|
| SportsDataIO Discovery Lab | yes (personal, non-commercial) | yes (an account) | `Minutes`, `Seconds`, `Started`, `InjuryStatus`, `FantasyPointsDraftKings`, `Day` per player-game | ONE: last season (2025-26), a day late |
| BALLDONTLIE ALL-STAR | yes (personal and commercial, fantasy and wagering named) | no ($9.99/month NBA) | per-game player stats from 1946 (minutes precision varies); the injuries endpoint may be a current list only | many |
| BALLDONTLIE GOAT | yes | no ($39.99/month) | play-by-play and lineups (starters) from 2025-26; advanced stats from 1996 | few for starters |
| Everything free with play-by-play or many seasons (hoopR, nba_api, shufinskiy, ramirobentes, nbadb, Basketball-Reference) | NO: derived from ESPN or NBA.com, whose terms bar it (NBA.com: no gambling or fantasy use) | | | |
| Vigil's own retained rows (the deep store's ESPN play-by-play, 2022-23 to 2025-26; the frozen pre-lock projections) | collected under the ESPN decision the owner has now taken (keep for now) | already held | everything the engines were fitted on | four seasons |

What follows:
1. **One free licensed season.** Discovery Lab's 2025-26 is enough to TEST a Batch B model on one season the engines
   were not fitted on. It is not enough for a walk-forward across seasons. It needs the owner's own sign-up and an
   answer on whether betting research is personal use. Which endpoints the free tier includes is unconfirmed.
2. **The cheapest multi-season licensed path** is BALLDONTLIE ALL-STAR at $9.99 a month. That is a cost, so it is
   the owner's call.
3. **Developing a Batch B model on the rows Vigil already holds** needs NO new collection. The owner kept the ESPN
   integration, and asked to "use existing legitimately retained data where its continued use is permitted". Whether
   that covers research on these rows is his call; it is listed as a decision (section 5).

   If yes: models are developed on 2022-23 to 2024-25. 2025-26 is held out. Any read on the current season is a
   registered test on games after its registration.

   The February minutes-fill read's window (2026-12-03 to 2027-01-31) is NEVER read before 2027-02-03, by any Batch
   B work.
4. **Minutes restrictions** are published by nobody as data. The owner's typed word (the attributed confirmation
   form) is the only lawful source found.
5. **The registered reads stay as written.**
   - The February fill read is registered against the rows `research/nba_dfs_proj_backtest.py` builds (ESPN boxes
     through 2027-01-31).
   - The overtime registration reads 2027-02-04 to 2027-04-18 from an APPROVED source, or lapses unread on
     2027-10-01.
   - Moving either to another provider's box scores would change what is read, so it is not done silently.

