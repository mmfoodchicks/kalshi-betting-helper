<!-- Read by an Opus research agent on 2026-12-16 from the providers' own pages (documentation, terms, licences, pricing; no sign-up, no data call). Spot-checked by the orchestrator the same day: Sleeper's terms date and docs, CollegeFootballData's terms and limits, the NHL's terms, The Odds API's free plan and terms (research/reports/data_sources.md section 3). Long clauses arrive as short quoted fragments: check a quote on the live page before it goes into a registration. A factual reading, not legal advice. -->

# Free and open sports data for Vigil: multi-sport providers and non-NBA sports

Due-diligence reading, 2026-12-16. **Not legal advice.** NBA-only sources are covered by a separate report.

**Method.** I read only documentation, terms, licence, README, pricing and policy pages, using WebFetch and WebSearch. I made no sign-up, no key request, no data or API call, no dataset or release download and no clone. I made no ESPN API call. One licence PDF (StatsBomb's user agreement) was read as a document.

**Labels.**
- **V (VERIFIED)**: quoted from the provider's own page, read today.
- **I (INFERRED)**: my reading, with the reason given.
- **NL (NOT LOADED)**: the page refused the fetch or was empty. Nothing about it is filled from memory.
- **S (search snippet)**: from a web-search summary, not from a page I loaded. Treat it like NL.

One limit of the tool: WebFetch returns quotes of at most about 125 characters. Long clauses are therefore quoted as consecutive excerpts, joined by "...".

---

## 0. Top findings

1. **Sleeper changed its terms two days ago.** V: the Terms of Use say "Last Updated: December 14, 2026". They now bar automated access "without the express written consent of Sleeper" (§12.1). §12.3 allows access only "pursuant to a separate written agreement executed by Sleeper, or other approval given by Sleeper, expressly authorizing that access".
   - The developer docs still say the API is "free to use for non-commercial purposes" (V).
   - The **projections and stats endpoints Vigil reads are not documented** (V: the docs list no such endpoint).
   - I: the docs plausibly count as Sleeper's "approval" for the documented endpoints (state, players, leagues). Nothing covers `/projections` or `/stats`. **UNCLEAR: ask Sleeper in writing.**
2. **No single free source replaces ESPN.** The only multi-sport provider whose own terms clearly permit automated personal and commercial use is BALLDONTLIE. Its terms (V, last updated 2026-10-20) say: "You may use Data you lawfully obtain for any lawful personal or commercial purpose". Its free tier is thin:
   - 5 requests a minute.
   - NFL, MLB and WNBA free tiers give games; NHL and NCAAF give no games at all.
   - Paid tiers are $9.99 or $39.99 a month per league, or $299.99 a month for every league.
3. **The cleanest authorized replacements by sport:**
   - College football: CollegeFootballData.com (free key, 1,000 calls a month; "Commercial use is permitted.").
   - Golf: Data Golf, paid ($30 a month or $270 a year, "exclusively for your own personal, non-commercial use").
   - Historical MLB: Retrosheet (any use, with a notice).
   - Soccer results: openfootball (CC0, top European leagues only) and OpenLigaDB (ODbL, no key).
   - The DraftKings line on every sport: The Odds API (500 free credits a month).
   - Weather: NWS ("free to use for any purpose").
4. **Several "free" datasets are wrappers of restricted upstreams:**
   - nflverse says (V): "NFL data accessed by this package belong to their respective owners, and are governed by their terms of use."
   - SportsDataverse says (V): "Most of the data starts with ESPN, the NBA, WNBA, NHL, PWHL, NCAA, MLB, NFL or another provider" and "the CC BY 4.0 grant doesn't override their terms."
   - football-data.co.uk lists "ESPN Soccer" among its match-statistics sources (V).
5. **Tennis is the hardest sport.** V: `github.com/JeffSackmann/tennis_atp` and `tennis_wta` return **404 today**, and his profile lists only `tennis_MatchChartingProject` (CC BY-NC-SA 4.0). ATP's terms forbid use "for any commercial, gambling or wagering purposes" without written permission (V). No free, authorized live or results feed was found. BALLDONTLIE's ATP matches are paid.
6. **The WNBA's own stats are barred from gambling use.** V: WNBA.com terms §9 say the stats "may not be used in connection with any gambling activity (including legal gambling activity)" or with "any fantasy game". wehoop wraps ESPN and stats.wnba.com, so it inherits this.
7. **The NHL's api-web.nhle.com and MLB's statsapi are undocumented, unlicensed league feeds.**
   - NHL terms (V, last updated 2025-10-29) allow "non-commercial, informational, personal use" of the "Services" but bar "unauthorized spidering, scraping, or harvesting". Whether the API is a "Service" is not stated (I).
   - MLBAM's notice (V) permits "Only individual, non-commercial, non-bulk use of the Materials". MLB.com's full terms would not load (HTTP 406).
   - Both are **UNCLEAR**.
8. **Unreachable or closed sources.**
   - Understat shows only "We will come back soon." (V).
   - Sports Reference (PFR and FBref) is restricted (V): "you should not create websites or tools based on data you scrape from Sports Reference". The bot limit is 10 requests a minute on FBref and 20 on its other sites.
   - API-SPORTS / API-Football, the PGA Tour, Tapology, UFCStats and Natural Stat Trick would not load.

---

## 1. Source by source

Each entry follows the same order:
- terms and licence (quoted);
- provenance;
- personal use;
- fantasy and gambling;
- automated access;
- history;
- live updates;
- rate limits;
- accuracy;
- sports;
- key;
- cost.

### 1.1 Sleeper: docs.sleeper.com and the Sleeper Terms of Use

- **Terms (V)**, https://docs.sleeper.com/ (no date shown):
  - "The Sleeper API is a read-only HTTP API that is free to use for non-commercial purposes"
  - "For commercial use of the Sleeper API, please reach out to us directly at ... to discuss licensing."
  - "No API Token is necessary, as you cannot modify contents via this API."
- **Terms (V)**, https://support.sleeper.com/en/articles/5486620-terms-of-use, "Last Updated: December 14, 2026":
  - §12.1: "Crawl or scrape the Services in any way, shape, or form, for any purpose whatsoever, without the express written consent of Sleeper;"
  - §12.1: "Access, query, extract, or receive any data or content from the Services through any automated means, bot, script, spider, robot, and/or other technology, or through manual means performed at a scale, frequency, or systematic pattern inconsistent with ordinary individual human use, without the express written consent of Sleeper;"
  - §12.3: "No third-party is authorized to access, use, scrape, crawl, query, or retrieve any data or content from the Services, whether directly, through automated means, or through any account, credential, or authentication mechanism belonging to a user, except pursuant to a separate written agreement executed by Sleeper, or other approval given by Sleeper, expressly authorizing that access."
  - §10.2 licence: "for your personal and non-commercial use, as the Services were intended to be used".
  - V: §12 does not mention the API or the developer docs.
- **Documented endpoints (V):** user, avatars, leagues, rosters, users, matchups, playoff bracket, transactions, traded picks, "Get NFL state", drafts, "Fetch all players", "Trending Players".
  - **No projections and no stats endpoint is documented.**
  - Players: "Please use this call sparingly, as it is intended only to be used once per day at most to keep your player IDs updated."
  - Trending: "Please give attribution to Sleeper you are using our trending data."
- **Provenance:** not stated. Its ToS §14.1 disclaims "ANY STATISTICS, CONTEST RESULTS, OR OTHER INFORMATION PROVIDED THROUGH THE SERVICES", and §5.26 says "Sleeper cannot and does not guarantee the accuracy of the data used." (V)
- **Fantasy and gambling:** the docs say nothing (V). Sleeper itself runs paid contests and Kalshi-priced event contracts (ToS §5, §6; V).
- **Rate limit (V):** "stay under 1000 API calls per minute, otherwise, you risk being IP-blocked."
- **Key:** none. **Cost:** free for non-commercial use. **Sports:** NFL state; players cover several sports (I, from the field names). **History:** not stated.
- **Verdict:**
  - Documented endpoints: UNCLEAR, leaning permitted. I: the docs are a published approval that §12.3 may count.
  - Undocumented `/projections` and `/stats`: UNCLEAR, needs Sleeper's written permission.

### 1.2 SportsDataIO Discovery Lab

- **Terms (V)**, https://sportsdata.io/help/data-rights-and-licensing-questions (no date; footer "Copyright © 2026"):
  - "Discovery Lab ... is SportsDataIO's personal-use platform."
  - "It provides free access to last season's data with no credit card, and paid personal-use packages (Fantasy, Odds, or both)".
  - "Discovery Lab is licensed for personal, non-commercial use only; public-facing, revenue-generating, or business-operated products require a commercial license."
  - "Personal, non-commercial projects do not need a commercial license".
- **The product (V)**, https://sportsdata.io/developers:
  - "Data is delayed by one day — not suitable for live applications"
  - "100–1,000 API calls per day depending on tier"
  - "8 sports: NFL, NBA, MLB, NHL, College Football, College Basketball, Golf, NASCAR"
  - "Not licensed for commercial redistribution"
- **Site terms (V)**, https://discoverylab.sportsdata.io/terms-of-service (no date):
  - §7(a) bars "any robot, spider, scraper or other automated means or interface not authorized by us".
  - §13: "THIS CONTENT IS INTENDED TO BE USED FOR INFORMATIONAL AND ENTERTAINMENT PURPOSES ONLY."
  - Gambling is not mentioned.
- **Automated access:** I: the keyed API is the "authorized" interface, so calling it is permitted.
- **Betting (V):** the Help Center says betting products need a licence ("Licenses cover betting analytics, modeling, and decision-support products"). I: Vigil is a personal, non-public, non-revenue tool, so it reads as "personal, non-commercial". That is not stated for private betting, so ask if in doubt.
- **Key:** an account is needed (sign-in). **Cost:** last season free; paid personal packages, price not shown. The pricing URL returned 404.
- **Not covered:** soccer, UFC, tennis, WNBA.
- **Verdict:** VERIFIED PERMITTED for personal use. The free tier cannot replace live or current-season needs.

### 1.3 BALLDONTLIE (multi-sport)

- **Terms (V)**, https://www.balldontlie.io/terms.html, "Last Updated: October 20, 2026":
  - §6: "You may use Data you lawfully obtain for any lawful personal or commercial purpose, subject to these Terms."
  - §6 permits "sublicensing, selling or reselling Data in its original or modified form" but not to "build or operate a sports-data API or equivalent data feed that serves as a substitute".
  - §7(d) bars automated collection "except through our official interfaces".
  - §2: "BALLDONTLIE LLC is NOT a gambling website, sportsbook, gambling operator, or wagering platform."
  - §1: "Data may be compiled and aggregated from a variety of third-party sources."
- **Provenance:** unnamed upstreams (V, above).
- **Rate limits (V):** Free 5 a minute; ALL-STAR 60; GOAT 600.
- **Prices (V):**
  - ALL-STAR: $9.99 a month per league.
  - GOAT: $39.99 a month per league.
  - ALL-ACCESS: $299.99 a month for every league.
  - Paid plans have a 7-day trial.
- **Free endpoints by league (V, each league's docs page):**

| League | Free | ALL-STAR adds | GOAT adds |
|---|---|---|---|
| NFL | teams, players, games | stats, season stats, standings, injuries | advanced stats, odds, props, play-by-play |
| NHL | teams, players | games, standings, box scores | lineups (projected), period stats, play-by-play, injuries, season stats, odds |
| MLB | teams, players, games | standings, injuries, player stats | season stats, play-by-play, odds, lineups |
| NCAAF | teams, players, standings | games, rankings, play-by-play | player/team stats, odds |
| WNBA | teams, players, games | injuries, standings, play-by-play | stats, odds, props |
| EPL | teams, players, standings | matches, lineups, match events | match stats, injuries, odds, props |
| MMA | events, fighters | fights, rankings | fight statistics, odds |
| PGA | players, tournaments, courses, rounds | results, matches, course stats | competitors, tee times, round results and stats, scorecards, season stats, odds |
| ATP | players, tournaments, rankings | matches | match statistics, odds |

- **Coverage notes (V):**
  - EPL "contains data from 2010-current". xG and advanced metrics start in 2025-26.
  - MMA: UFC is comprehensive; other organizations "may be limited or incomplete".
- **I:** whether the free `games` endpoints carry in-game state was not read.
- **Verdict:** VERIFIED PERMITTED, but most of what Vigil needs is paid.

### 1.4 TheSportsDB

- **Terms (V)**, https://www.thesportsdb.com/docs_terms_of_use.php, "Last updated: 14/12/2026":
  - "You may use the free API to look up data and artwork while developing and testing your projects."
  - "All Premium and Business subscribers, including those on the Single Developer and Small Business plans, ... may use TheSportsDB API and its data for any personal or commercial purpose".
  - "You can scrape, copy and modify content returned from the API using the official end points." and "Please do not scrape our website."
- **Pricing (V)**, https://www.thesportsdb.com/pricing:
  - Free: "$0 /mo", "30 requests per minute", "Most queries limited".
  - Premium: "$9 /mo", "100 requests per minute", "2 min livescore (Soccer, NFL, NBA, MLB, NHL)".
- **Provenance:** artwork "is created by our users" (V). The data's source is not stated; I: it is community-edited, given its editor and contributor sections.
- **Gambling:** not mentioned (V).
- **Verdict:**
  - Free tier: UNCLEAR. The terms speak of developing and testing only.
  - $9 Premium: VERIFIED PERMITTED.

### 1.5 API-SPORTS / API-Football

- **NL:** https://www.api-football.com/pricing, /terms, https://api-sports.io/terms and /sports/afl all returned **403**.
- **S:** search summaries claim 100 free requests a day. Not verified.
- **Verdict:** UNCLEAR until the terms can be read.

### 1.6 The Odds API (replaces the DraftKings line ESPN carries)

- **Terms (V)**, https://the-odds-api.com/terms-and-conditions.html, "Last updated: 31 August 2026":
  - Permits "Displaying our data in a UI, website, or mobile app, including for commercial use" ... "provided our data is not the primary product being sold or redistributed."
  - "Do not resell, repackage, or redistribute our data as a standalone data product."
  - "All market data provided via the Service is aggregated from publicly accessible sources".
  - "We are not a wagering operator, we do not accept bets".
- **Free tier (V)**, https://the-odds-api.com/:
  - "500 credits per month", "All sports", "Most bookmakers".
  - Historical odds are "Available on paid usage plans" (from $30 a month).
- **I:** whether DraftKings is in the free tier's bookmakers was not read.
- **Verdict:** VERIFIED PERMITTED.

### 1.7 nflverse (NFL)

- **Repo licence (V):** https://github.com/nflverse/nflverse-data is "CC-BY-4.0" (LICENSE.md, the generic CC text, no dataset carve-out). The README says only that it holds "all of the data powered/scraped via GitHub Actions".
- **Upstream caveat (V)**, https://nflreadr.nflverse.com/: "NFL data accessed by this package belong to their respective owners, and are governed by their terms of use."
- **Per dataset** (V where quoted, from nflreadr's reference and schedule pages):

| Dataset | Upstream | Licence as stated | Update | History |
|---|---|---|---|---|
| pbp (`load_pbp`) | NFL JSON. V credits: "JSON-formatted NFL play-by-play back to 1999" (nflfastR). I: NFL GSIS | repo CC BY 4.0, NFL terms apply | "after each game window"; Thursday re-run "the cleanest data we have" | 1999+ |
| player and team stats | computed from pbp | as pbp | as pbp | 1999+ |
| schedules (`load_schedules` / nfldata games) | not named; carries NFL `gsis`, PFR, PFF and ESPN game ids (V) | as repo | "every few minutes on game days" | 2006+ (V: "Data begins with the 2006 NFL season") |
| rosters and depth charts | not named. Depth: "the data source has changed after the 2024 season", fields include `espn_id` (V). I: possibly ESPN-derived from 2025; unconfirmed | as repo | daily | depth 2001+ |
| injuries | V: "Data collected from an API for weekly injury report data" (unnamed) | as repo | daily, in season | 2009+ |
| participation | V: "prior to 2023 is from NFL NGS"; "from 2023 onwards is courtesy of FTN" | V: "CC-BY-SA 4.0 ... attribution must be made to ... FTN Data via nflverse" / "NFL NextGenStats via nflverse" | after the postseason | 2016+ |
| FTN charting | FTN | V: "released under the CC-BY-SA 4.0 Creative Commons license"; attribute "FTN Data via nflverse" | several times a day in season | 2022+ |
| Next Gen Stats | V: "NFL Next Gen Stats (NGS)" | no licence stated | nightly | 2016+ |
| snap counts, PFR advanced, draft, combine | V: "Pro Football Reference (PFR)" | no licence stated | several times a day in season | – |
| ESPN QBR | V: "Load ESPN's QBR" | none stated | – | – |
| contracts / FantasyPros rankings | V: "OverTheCap.com" / "FantasyPros" | none stated | – | – |

- **Upstream restrictions:**
  - NFL.com terms (V), https://www.nfl.com/legal/terms/, "Updated: May 16, 2024", §1.3: "You may use the Services solely for your own individual non-commercial and informational purposes only." Also: "Systematic retrieval of data or other content from the Services, whether to create or compile, directly or indirectly, a collection, compilation, database, or directory, is prohibited absent our express prior written consent."
  - Sports Reference restricts reuse (§1.9). ESPN is restricted.
- **Gambling:** nflverse says nothing (V).
- **Automated access:** nflverse publishes release files for loaders. I: downloading them is the intended use.
- **Key:** none. **Cost:** free.
- **Verdict:**
  - FTN charting and participation: VERIFIED PERMITTED (an explicit CC BY-SA). I: this rests on nflverse's right to license FTN's data, which is "courtesy of FTN".
  - pbp, stats, schedules, rosters, injuries, depth: UNCLEAR, derivative of NFL data under the NFL's terms.
  - NGS weekly, PFR-sourced, QBR, OTC, FantasyPros: DERIVATIVE OF A RESTRICTED SOURCE.

### 1.8 SportsDataverse (cfbfastR, wehoop, fastRhockey, hoopR, sportsdataverse-py)

- **Licence (V):** the repo is "CC-BY-4.0". The packages' code is MIT (V on each package page).
- **DATA-USE.md (V)**, https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md:
  - "Most of the data starts with ESPN, the NBA, WNBA, NHL, PWHL, NCAA, MLB, NFL or another provider."
  - "the CC BY 4.0 grant doesn't override their terms."
  - "League and team names and logos, and betting lines or odds that appear in the data, aren't covered by it."
  - "Downloading, storing, analyzing and modeling the data for private, personal or academic research needs no fee."
  - "SportsDataverse can't clear commercial use of upstream data for you."
- **Provenance per package (V):**
  - cfbfastR: "an R API wrapper around https://collegefootballdata.com/". Its ESPN families are "ESPN-derived". NCAA data comes from stats.ncaa.org. The pbp release runs 2014+.
  - wehoop: "live wrappers for ESPN, the WNBA Stats API, the NCAA". WNBA pbp runs 2002–2026.
  - fastRhockey: NHL "api-web.nhle.com" and "api.nhle.com/stats"; PWHL "via the HockeyTech API"; college hockey from "ESPN's site, web and core APIs".
- **Verdict:** DERIVATIVE.
  - ESPN families: restricted.
  - NHL, WNBA and NCAA families: UNCLEAR or restricted, per upstream.
  - CFBD-derived files: follow CFBD's terms (§1.10).

### 1.9 Sports Reference (Pro-Football-Reference, FBref, Baseball-Reference ...)

- **Terms (V)**, https://www.sports-reference.com/data_use.html:
  - "you should not create websites or tools based on data you scrape from Sports Reference or any of our sites or use our data to train generative artificial intelligence models without our permission."
  - The terms bar using, "without our express written permission, use any automated means to access or use the Site".
  - "For some of our datasets, our licenses completely preclude any redistribution of the data."
  - "copyright law is clear that facts cannot be copyrighted, so you are free to reuse facts found on this site".
- **Bot policy (V)**, https://www.sports-reference.com/bot-traffic.html (published 2022-10-26, updated 2024-05-29):
  - No more than "ten requests in a minute" on "FBref and Stathead sites", and "twenty requests in a minute" on its other sites.
  - "If you violate this rule your session will be in jail for up to a day."
- **Verdict:** RESTRICTED. Anything scraped from it is derivative: nflverse's PFR sets, and FBref-based soccer scrapers.

### 1.10 CollegeFootballData.com (CFBD)

- **Terms (V)**, https://collegefootballdata.com/terms, "Effective date: August 12, 2026":
  - §4: "Commercial use is permitted."
  - §4: use is allowed "in free or paid websites, applications, dashboards, newsletters, research products, client work".
  - §4: "Scraping, excessive polling, or activity that degrades the Services is prohibited."
  - §5 bars providing "API Data as a standalone dataset or bulk download".
  - §10: "You are responsible for ensuring that your Application, including betting-related analysis, paid picks, ..."
  - §6: "Attribution is appreciated but not required." Suggested credit: "Data provided by CollegeFootballData.com."
  - §9: "provided 'as-is'".
- **Tiers (V)**, https://collegefootballdata.com/api-tiers:

| Tier | Price | Calls a month | Adds |
|---|---|---|---|
| Free | free | 1,000 | games, teams, conferences, team and player stats, recruiting, historical "Betting Lines", "Advanced Metrics: EPA, PPA, Win Probability" |
| Academic | free | 3,000 | needs a .edu or .ac.uk email |
| Tier 1 | $1 | 5,000 | "Live Scoreboard", "Weather Data", opponent-adjusted metrics |
| Tier 2 | $5 | 30,000 | "Live Play-by-Play" |
| Tier 3 | $10 | 75,000 | GraphQL |
| Tiers 4–6 | $15 / $20 / $30 | 125k / 200k / 500k | – |

- **Coverage (V)**, https://apinext.collegefootballdata.com/data-availability ("Coverage was last verified on September 3, 2026"):
  - Games "1869–present"; plays "2001–present".
  - Box and player stats "2004–present"; betting lines "2013–present".
  - CFP rankings "2014–latest completed season".
  - "Play-by-play coverage and individual fields can vary by game and source."
- **Provenance:** not stated by CFBD (V, absent). I: unknown upstream. cfbfastR's docs say ESPN supplies much of cfbfastR's own game data, which is not a statement about CFBD.
- **Key:** required (free, email). **Gambling:** not barred; the user is responsible (§10).
- **Verdict:** VERIFIED PERMITTED. The upstream is undisclosed (flag).

### 1.11 NHL (api-web.nhle.com, nhl.com terms)

- **Terms (V)**, https://www.nhl.com/info/terms-of-service, "Last Updated: October 29, 2025":
  - §7: users may use the Services "only for non-commercial, informational, personal use, without modification or alteration in any way".
  - §7: "you may not copy, reproduce, distribute, publish, enter into a database, display ..."
  - §2 bars: "Engage in unauthorized spidering, scraping, or harvesting of content or information".
  - §1: the Services are "digital platforms, websites and online services that display or provide an authorized link to these Terms", including "nhl.com, and NHL mobile applications".
  - Gambling and fantasy are not addressed.
- **API docs:** none official. S: community references only.
- **robots.txt (V):** nhl.com's file does not mention api-web.
- **Verdict:** UNCLEAR. I: the API serves JSON with no link to the terms, so whether it is a "Service" is open. Personal non-commercial use is allowed where the terms apply; "enter into a database" and scraping are not. Vigil already depends on it.

### 1.12 MoneyPuck (NHL)

- **Terms (V)**, https://moneypuck.com/data.htm:
  - "The data below is free to use for non-commercial purposes and by journalists for ad-hoc use."
  - "Please clearly credit MoneyPuck.com in all cases where you are showing anything using our data as an input."
  - "Non-approved scraping of the MoneyPuck website will be blocked."
  - Users must message for approval before scraping data not listed on that page.
- **Coverage (V):**
  - Season and game-by-game skater, goalie, line and team files, 2008-09 to 2026-27.
  - Shots from 2007-08, 2026-27 shots "updated nightly".
- **Provenance:** not stated (I: NHL-derived).
- **Verdict:** VERIFIED PERMITTED for non-commercial use of the listed files. Credit is required, and nothing beyond the listed files may be scraped.

### 1.13 Natural Stat Trick

- **NL:** the page returned 403. **Verdict:** UNCLEAR.

### 1.14 MLB (statsapi.mlb.com, the gdx notice, MLB.com terms)

- **Notice (V)**, http://gdx.mlb.com/components/copyright.txt (no date or year):
  - "The accounts, descriptions, data and presentation in the referring page (the "Materials") are proprietary content ..."
  - "Only individual, non-commercial, non-bulk use of the Materials is permitted."
  - "any other use of the Materials is prohibited without prior written authorization from MLBAM."
- **NL:** https://www.mlb.com/tou, /official-information/terms-of-use and https://www.milb.com/about/terms-of-use all returned **406**. S: the MiLB terms bar "automated scripts to collect information".
- **I:** whether statsapi responses point to this same notice was not checked (that would need an API call).
- **Verdict:** UNCLEAR. Individual, non-commercial, non-bulk use reads as permitted. "Non-bulk" and the terms that did not load are the open points.

### 1.15 Retrosheet and Lahman (MLB history)

- **Retrosheet (V)**, https://www.retrosheet.org/notice.txt:
  - "Recipients of Retrosheet data are free to make any desired use of the information, including (but not limited to) selling it, giving it away, or producing a commercial product based upon the data."
  - The required statement: "The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org"."
  - "Retrosheet makes no guarantees of accuracy".
  - Coverage (V): play-by-play "1907 - 2026"; box scores 1871–2026; "second semi-annual release of 2026" dated 12/11/2026. Not live.
  - **Verdict:** VERIFIED PERMITTED.
- **Lahman (V)**, https://sabr.org/lahman-database/: "stats from 1871-2025 seasons", annual. **No licence is stated on that page** (V). S: a mirror tags it CC BY-SA 3.0.
  - **Verdict:** UNCLEAR until the readme in the download is read.

### 1.16 Soccer

**football-data.co.uk** (Vigil used its CSVs)
- **Terms (V)**, https://www.football-data.co.uk/data.php (page "Updated: 15/12/26"):
  - "What's more, it's all FREE, however its use is intended for private individuals only, NOT commerical or data training products using automated bots/scrapers/AI." (sic)
  - "All data provided by Football-Data are made available for the purposes of league match prediction only."
  - Home page: "All Rights Reserved."
  - Disclaimer: "Football-Data cannot guarantee the correctness of information contained within".
- **Provenance (V)**, https://www.football-data.co.uk/notes.txt:
  - Results: "XScores - http://www.xscores .com".
  - Match statistics: "BBC, Flashscore, ESPN Soccer, Bundesliga.de, Gazzetta.it and Football.fr".
  - Odds: Betbrain, Oddsportal and individual bookmakers.
- **Coverage (V):** 11 main countries and 16 extra countries.
- **Verdict:** UNCLEAR, leaning permitted for a private individual's match prediction. I: the bot ban attaches to "commerical or data training products". The match statistics (shots) are **partly ESPN-derived**.

**football-data.org**
- **Free plan (V)**, https://www.football-data.org/pricing and /coverage:
  - "€0,00 /mo", "10 calls/minute", "12 competitions", "Scores delayed", "Schedules delayed".
  - Fixtures and league tables only.
  - "Free Plan is Free Forever."
- **Policies (V):** "X-Auth-Token" required; unauthenticated clients get 100 requests a day.
- **NL:** the terms (https://www.football-data.org/terms and api.football-data.org/register) returned 404.
- **Verdict:** UNCLEAR (no terms read).

**openfootball** (https://github.com/openfootball/football.json)
- **Licence (V):** "The football.json schema, data and scripts are dedicated to the public domain." (CC0-1.0)
- **Coverage (V):**
  - Leagues: England (top 4), Germany (top 2), Spain (top 2), Italy (top 2), France (top 2).
  - Seasons 2010-11 to 2026-27.
  - Files "get auto-updated once a day (5 o'clock UTC)".
- **Verdict:** VERIFIED PERMITTED. It covers about 10 of Vigil's ~80 leagues.

**OpenLigaDB** (https://www.openligadb.de/)
- **Terms (V):**
  - "Die über diese API bereitgestellten Daten stehen unter der Open Database License (ODbL)." (The data provided through this API are under the ODbL.)
  - "Das Abrufen der Daten über den Webservice erfordert keinerlei Authentifizierung." (Reading the data needs no authentication.)
  - The data are community-entered: "ein kostenloses Community-Projekt" (a free community project).
- **Coverage (V):** German leagues and some European competitions (snapshot).
- **Verdict:** VERIFIED PERMITTED. ODbL requires attribution and share-alike only on a public database.

**StatsBomb open data** (user agreement PDF in https://github.com/statsbomb/open-data, "last updated 8 September 2023")
- **Terms (V):**
  - 1.1: "to be used for analysis, research and to facilitate the shared ideas & understanding of the data".
  - The user may not, under 1.2.1, "edit, distort, distribute, reproduce, sell or in any way provide the data to any external or third party", or, under 1.2.2, "commercially exploit the data or any analysis derived from the use of the Service".
  - 1.4: publications must carry "the StatsBomb brand logo".
- **Coverage:** selected historical competitions only (V: listed in `competitions.json`, not read).
- **Verdict:** UNCLEAR for betting. I: wagering on "analysis derived" may be "commercially exploit"; personal research is permitted. Not useful for live work.

**Understat**
- **V:** https://understat.com/ shows only "We will come back soon." No terms were found.
- **Verdict:** UNCLEAR and unavailable.

**FBref:** see §1.9, RESTRICTED.

### 1.17 Golf

**Data Golf**
- **Terms (V)**, https://datagolf.com/terms-and-conditions (only "Copyright 2024" shown):
  - Content "whether on the website or via the Application Processing Interface" is for use "exclusively for your own personal, non-commercial use".
  - "you will not redistribute or transfer any of the Data Golf Services or Contents".
  - Betting is not addressed. I: Data Golf sells betting tools to members, so personal betting use is plainly expected.
- **API (V)**, https://datagolf.com/api-access:
  - "To get access to the API, you must become a Scratch Plus member."
  - "45 requests per minute"; exceeding it suspends access for 5 minutes.
  - Endpoints: field updates, schedules, live model and live stats, historical rounds, odds and DFS points.
  - Raw data: 1983–2026 for Majors and the Players, 2004–2026 for the PGA Tour, 2017–2026 for other tours.
- **Price (V)**, https://datagolf.com/subscribe: Scratch PLUS "$30/month" or "$270/year". The monthly plan excludes "historical data (archive) endpoints".
- **Verdict:** VERIFIED PERMITTED (paid).

**PGA Tour**
- **NL:** https://www.pgatour.com/company/terms-of-use, /company/tos, /content/company/tou and statsperform.com/pgaterms all returned 403.
- **S:** the terms reportedly bar bots, crawlers and scrapers of "live scoring and statistics", and limit stats to news and personal non-commercial use, with gambling needing permission.
- **Verdict:** RESTRICTED (search-level evidence only).

**Other golf sources:** BALLDONTLIE PGA (§1.3) and SportsDataIO Discovery Lab golf (§1.2).

### 1.18 UFC / MMA

**UFC.com** (https://www.ufc.com/terms; no date, "© 2017 Copyright Zuffa LLC")
- **Terms (V):**
  - Scope: "all Ultimate Fighting Championship® web sites". The Service includes "data feeds".
  - "You may not use any "deep-link", "page-scrape", "robot", "spider" or other automatic device".
  - "these files may not be used to construct any kind of database".
  - Use is "for home, noncommercial and personal use only".
- **Verdict:** RESTRICTED.

**UFCStats.com**
- **NL:** the page sits behind a browser check, and I found no terms. S: no operator statement.
- **Verdict:** UNCLEAR. I: if UFC-operated, it falls under the UFC terms above.

**Sherdog** (https://www.sherdog.com/terms-of-use, "last revised on January 10, 2021")
- **Terms (V):**
  - "You agree not to use or launch any automated system, including without limitation, "robots," "spiders," ..."
  - "you agree not to aggregate or collate any of the content available through the Service for use elsewhere."
- **Verdict:** RESTRICTED.

**Tapology**
- **NL:** 403.

**Wikipedia** (event pages for cards and results)
- **Licence (V)**, https://en.wikipedia.org/wiki/Wikipedia:Copyrights: "Permission is granted to copy, distribute and/or modify Wikipedia's text" under CC BY-SA 4.0 (and the GFDL).
- **API etiquette (V)**, https://www.mediawiki.org/wiki/API:Etiquette:
  - "There is no hard speed limit on read requests, but be considerate"
  - "API requests to Wikimedia wikis must include a meaningful User-Agent header."
- **I:** card and result coverage is good on the main event pages but not checked. There are no round-by-round stats.
- **Verdict:** VERIFIED PERMITTED.

**BALLDONTLIE MMA:** see §1.3. Events and fighters are free; fights cost $9.99 a month; fight statistics cost $39.99 a month.

### 1.19 Tennis

**Jeff Sackmann's repositories**
- **V:** https://github.com/JeffSackmann/tennis_atp and /tennis_wta returned **404** on 2026-12-16. The profile shows one public repo, `tennis_MatchChartingProject`.
- **S:** mirrors exist (Hugging Face tags them "cc-by-nc-sa-4.0"). Why the originals are gone is unknown.
- **I:** mirrors are third-party copies with no update guarantee.

**Match Charting Project** (https://github.com/JeffSackmann/tennis_MatchChartingProject)
- **Licence (V):**
  - "licensed under a Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License."
  - "Attribution is required. Non-commercial use only."
  - "If violations continue, I may stop updating the repo entirely."
- **Coverage (V):** "over 5,000 matches", crowdsourced shot by shot.

**What "NonCommercial" means (V)**, CC BY-NC-SA 4.0 §1: "NonCommercial means not primarily intended for or directed towards commercial advantage or monetary compensation."
- **I:** a private, unmonetized tool is non-commercial in its use of the data. Whether betting one's own money counts as "monetary compensation" is **not clear**. The licence does not address it; ask the licensor if it matters.

**ATP Tour** (https://www.atptour.com/en/terms-and-conditions; no date, "©2025 ATP Tour, Inc." in the terms)
- **Terms (V):**
  - "Systematic retrieval of data or other Content from the Website, including but not limited to scores, statistics, and/or rankings, whether to create or compile, directly or indirectly, a collection, compilation, database, or directory, is prohibited absent prior express written permission from ATP."
  - "Any other use, including for any commercial, gambling or wagering purposes, is strictly prohibited without ATP's express prior written permission."
- **Verdict:** RESTRICTED.

**Not loaded:** the WTA terms (https://www.wtatennis.com/terms-of-use) returned 404, and tennis-data.co.uk returned 403.

**BALLDONTLIE ATP:** see §1.3. Players, tournaments and rankings are free; matches cost $9.99 a month; match stats cost $39.99 a month.

### 1.20 WNBA

**WNBA.com** (https://www.wnba.com/terms-of-use, "LAST UPDATED: June 13, 2023")
- **Scope (V):** the terms cover "League websites (including, but not limited to wnba.com), apps ... and online content offerings".
- **Section 9, "NBA Statistics" (V):** stats "may only be used, displayed, or published for legitimate news reporting or private, non-commercial purposes", and:
  - "may not be used in connection with any gambling activity (including legal gambling activity)";
  - "may not be used in connection with any fantasy game or other commercial product or service";
  - "may not be used in connection with any website, product, or service that features a database (in any medium or format) of comprehensive, regularly updated statistics ... without the Operator's express prior consent."
- **I:** stats.wnba.com is linked from wnba.com's navigation and is probably within "League websites".
- **Verdict:** RESTRICTED for Vigil's purpose (Pick 6, Kalshi).

**wehoop:** wraps ESPN and the WNBA Stats API (V). DERIVATIVE of restricted sources.

**BALLDONTLIE WNBA:** see §1.3. Teams, players and games are free.

### 1.21 Weather

**NWS** (https://www.weather.gov/documentation/services-web-api)
- **Terms (V):**
  - "All of the information presented via the API is intended to be open data, free to use for any purpose."
  - "A User Agent is required to identify your application."
  - "The rate limit is not public information, but allows a generous amount for typical use."
- **Verdict:** VERIFIED PERMITTED. US venues only.

**Open-Meteo** (https://open-meteo.com/en/terms; no date)
- **Terms (V):**
  - Users "may only use the free API services for non-commercial purposes".
  - Free use means you "accept to the CC-BY 4.0 licence".
  - Limits: "Less than 10'000 API calls per day, 5'000 per hour and 600 per minute".
  - An example of non-commercial use: "Private or non-profit websites or apps that do not have subscriptions or advertising".
- **Verdict:** VERIFIED PERMITTED (Vigil has no subscriptions or ads).

---

## (a) Comparison matrix per sport

**Cell codes:**
- **F+**: free, and the licence verifiably permits it.
- **F?**: free, licence unclear.
- **Fx**: free but restricted or derivative.
- **P**: paid.
- **N**: none found.
- **U**: unclear whether the endpoint is covered at all.
- **I**: inferred, not read.
- **–**: not applicable.

**Source abbreviations:**

| Code | Source | Code | Source |
|---|---|---|---|
| BDL | BALLDONTLIE | FDUK | football-data.co.uk |
| SDL | SportsDataIO Discovery Lab (free = last season, 1-day delay) | FDO | football-data.org |
| SLd | Sleeper, documented endpoints | OF | openfootball |
| SLu | Sleeper, undocumented endpoints | OLDB | OpenLigaDB |
| NV | nflverse | SB | StatsBomb open data |
| CFBD | CollegeFootballData.com | DG | Data Golf |
| NHL | api-web.nhle.com | WP | Wikipedia |
| MP | MoneyPuck | MCP | Match Charting Project |
| MLB | statsapi | RS | Retrosheet |
| ODDS | The Odds API | TSDB | TheSportsDB |

| Need | NFL | College FB | NHL | Soccer |
|---|---|---|---|---|
| Live scores | F+ BDL games (in-game state unverified); F? NV; P BDL | P CFBD $1 (Tier 1); P BDL | F? NHL; P BDL | N free (FDO delayed); P BDL EPL, TSDB $9 |
| Schedules | F+ BDL; F+ SLd (week); F? NV | F+ CFBD | F? NHL; P BDL | F+ OF, OLDB; F? FDO |
| Player stats | U SLu; F? NV; P BDL | F+ CFBD | F+ MP; F? NHL; P BDL | F? SB (historical); P BDL; Fx FBref |
| Team stats | F? NV; P BDL | F+ CFBD | F+ MP; F? NHL | F? FDUK (partly ESPN); P BDL |
| Historical box scores | F? NV; F+ SDL (one season) | F+ CFBD (2004+) | F+ MP (game files); F? NHL; P BDL | F+ OF (scores); F? FDUK |
| Play-by-play | F? NV; P BDL | F+ CFBD (2001+); P CFBD live $5 | F? NHL; F+ MP (shots); P BDL | F? SB (limited); P BDL events |
| Injuries | F? NV; P BDL | N | P BDL | P BDL EPL |
| Confirmed starters / lineups | F? NV depth (not confirmed); N confirmed | N | P BDL (projected); N confirmed | P BDL EPL lineups |
| Rosters | F+ SLd players; F+ BDL; F? NV | F+ BDL; I CFBD | F+ BDL; F? NHL | F+ BDL (EPL) |
| Transactions | F? NV trades | N | N | N |
| Standings | P BDL; I derivable from F+ BDL games | F+ BDL; F+ CFBD | F? NHL; P BDL | F+ BDL EPL, OLDB; F? FDO |
| Season stats | F? NV; P BDL | F+ CFBD | F+ MP; P BDL | P BDL; Fx FBref |
| Advanced stats | F+ NV-FTN; Fx NV-NGS/PFR; P BDL | F+ CFBD (EPA, PPA, WP) | F+ MP (xG, non-commercial) | F? SB; P BDL (xG 2025-26+); Fx FBref |

| Need | Golf | UFC/MMA | Tennis | MLB | WNBA |
|---|---|---|---|---|---|
| Live scores | P DG; P BDL? (no leaderboard read) | P BDL fights | P BDL matches | F? MLB; F+ BDL games | F+ BDL games; Fx stats.wnba |
| Schedules | F+ BDL tournaments | F+ BDL events; F+ WP | F+ BDL tournaments; Fx ATP | F+ BDL; F? MLB | F+ BDL |
| Player stats | P DG; P BDL | P BDL (fight statistics) | P BDL; F? MCP (non-commercial) | F? MLB; P BDL | P BDL; Fx wehoop |
| Team stats | – | – | – | F? MLB; F+ RS (historical) | P BDL |
| Historical box scores | P DG; F+ SDL (one season) | P BDL; F+ WP (results) | F? Sackmann mirrors (NC); P BDL | F+ RS (1871–2026); U Lahman | P BDL; Fx wehoop |
| Play-by-play | N | N free; P BDL? (round detail unverified) | F? MCP | F+ RS (historical, semi-annual); F? MLB | P BDL; Fx wehoop |
| Injuries | P DG (field updates) | N | N | P BDL; F? MLB | P BDL |
| Confirmed starters / lineups | P DG field, BDL tee times | N | N | P BDL; F? MLB | N |
| Rosters | F+ BDL players | F+ BDL fighters | F+ BDL players | F+ BDL; F? MLB | F+ BDL |
| Transactions | – | – | – | F? MLB (not checked) | N |
| Standings | P DG (FedExCup) | P BDL rankings | F+ BDL rankings | P BDL; F? MLB | P BDL |
| Season stats | P DG; P BDL | N | N | F+ RS; U Lahman; P BDL | P BDL |
| Advanced stats | P DG (strokes gained) | N | F? MCP | N verified free (Statcast not researched) | N |

---

## (b) What can replace ESPN, sport by sport

| Sport | ESPN dependency | Replaceable with a licensed free source? | With what |
|---|---|---|---|
| NFL | schedule and kickoffs | **Yes** | BDL games (F+, 5 a minute), with NV `gametime` (F?) as a cross-check |
| NFL | live state | **Partly / unclear** | BDL free `games`; in-game state not verified. Otherwise paid (BDL $9.99–$39.99 a month) |
| NFL | standings and records | **Yes, derived** | compute from BDL game results (I); BDL standings $9.99 a month |
| NFL | play-by-play for the deep engine | **No free licensed source** | NV remains UNCLEAR (NFL-owned); BDL plays $39.99 a month (BDL's own upstream unnamed) |
| NFL | week number | **Yes (unclear)** | Sleeper's documented "Get NFL state" (documented, but see the ToS tension) |
| NFL | DraftKings line | **Yes** | The Odds API free (500 credits a month; DraftKings' presence unverified) |
| NFL | weather venue names | **Yes** | a hand-kept stadium table (I), or NV `stadium` (F?); forecasts from NWS (F+) |
| College FB | board schedule and results, rating inputs | **Yes** | CFBD free key (1,000 calls a month is tight; Tier 1 $1 adds the live scoreboard) |
| College FB | CFP futures | **Partly** | The Odds API (futures coverage not verified) or Kalshi itself |
| NHL | slate and results | **No free verified source** | NHL api-web (UNCLEAR, already used); BDL games $9.99 a month; MP nightly game files (results derivable, non-commercial, I) |
| NHL | season futures | **Partly** | The Odds API / Kalshi |
| Soccer | 80-league results, two years | **No (partial)** | OF (CC0, ~10 leagues) + OLDB (ODbL, German and some European) + FDUK (~27 countries, UNCLEAR). 80 leagues are not covered free |
| Soccer | shots on target | **No clean source** | FDUK (UNCLEAR, partly ESPN-sourced); BDL match stats $39.99 a month per league |
| Soccer | DraftKings line | **Yes** | The Odds API |
| Soccer | kickoffs | **Partly** | OF / OLDB dates (kickoff times not verified); FDO free (delayed, terms unread) |
| Golf | fields, results, leaderboards | **No free; yes paid** | Data Golf Scratch PLUS ($30 a month or $270 a year, personal non-commercial); BDL PGA paid |
| UFC/MMA | cards | **Yes** | BDL events (free), Wikipedia (CC BY-SA) |
| UFC/MMA | results, fighter stats | **Paid** | BDL fights $9.99 a month; fight statistics $39.99 a month |
| UFC/MMA | round-by-round box for DFS grading | **No free; paid unverified** | BDL fight statistics (round granularity not read) |
| Tennis | live scores, draws, fatigue | **No** | BDL matches $9.99 a month, match stats $39.99 a month; Sackmann's repos are gone; ATP bars gambling use |
| MLB | model-trust weight (game odds) | **Current yes, history paid** | The Odds API free (no history; history from $30 a month) |
| MLB | game data (statsapi) | **Historical yes** | RS (F+); live stays statsapi (UNCLEAR) or BDL games (free) |
| WNBA | games | **Yes** | BDL free games (F+). Avoid stats.wnba.com / wehoop for betting use |

---

## (c) Three lists

### VERIFIED PERMITTED for automated personal use (the provider's own words)

- BALLDONTLIE, all leagues. "any lawful personal or commercial purpose"; API only; free tier 5 a minute.
- CollegeFootballData.com. "Commercial use is permitted."; free key, 1,000 calls a month; no scraping beyond the API.
- SportsDataIO Discovery Lab. "personal, non-commercial use only"; free = last season; one-day delay.
- The Odds API. Free 500 credits; display allowed; no resale.
- Data Golf API (paid). "exclusively for your own personal, non-commercial use".
- TheSportsDB **Premium** ($9 a month). "any personal or commercial purpose".
- Retrosheet. "free to make any desired use", with the notice.
- openfootball. Public domain (CC0).
- OpenLigaDB. ODbL, no authentication.
- nflverse **FTN charting and participation**. Explicit CC BY-SA 4.0, credit "FTN Data via nflverse" / "NFL NextGenStats via nflverse". I: this rests on nflverse's grant.
- MoneyPuck listed files. Non-commercial, credit required, no other scraping.
- Wikipedia via the API. CC BY-SA 4.0; a meaningful User-Agent.
- NWS API. "free to use for any purpose"; User-Agent required.
- Open-Meteo free. Non-commercial, CC BY 4.0, 10,000 calls a day.

### UNCLEAR (needs written permission or a question to the provider)

- **Sleeper.** Docs ("free to use for non-commercial purposes") against ToS §12.1/§12.3 (2026-12-14). The undocumented `/projections` and `/stats` are not covered by anything.
- **NHL api-web.nhle.com.** Undocumented. NHL ToS: personal non-commercial use, but no scraping or "enter into a database".
- **MLB statsapi.** MLBAM: "individual, non-commercial, non-bulk". MLB.com's terms would not load.
- **nflverse pbp, stats, schedules, rosters, injuries, depth charts.** CC BY 4.0 compilation, but "belong to their respective owners".
- **football-data.co.uk.** "private individuals only" and "league match prediction only"; the bot clause aims at commercial and AI products; partly ESPN-sourced.
- **football-data.org.** Terms page 404.
- **TheSportsDB free.** "while developing and testing your projects".
- **StatsBomb open data.** Research use allowed; "commercially exploit ... any analysis derived" barred; betting unclear.
- **Match Charting Project and Sackmann mirrors.** CC BY-NC-SA; whether personal betting is "monetary compensation" is unclear.
- **Lahman.** No licence on the SABR page.
- **CFBD's upstream.** Undisclosed.
- **API-SPORTS / API-Football, UFCStats, Tapology, Natural Stat Trick.** Pages would not load.
- **Understat.** Offline.

### RESTRICTED, or DERIVATIVE OF A RESTRICTED SOURCE

- **Sports Reference** (PFR, FBref, B-Ref). No tools from scraped data; automated access needs permission. This also covers nflverse's PFR sets (snap counts, PFR advanced, draft, combine) and FBref-based scrapers.
- **NFL.com.** "Systematic retrieval ... is prohibited absent our express prior written consent". This covers nflverse NGS weekly, and is the upstream of NV pbp (UNCLEAR above).
- **ESPN-derived.** SportsDataverse ESPN families (cfbfastR `espn_*`, wehoop, fastRhockey college, hoopR), nflverse `load_espn_qbr`, and FDUK's ESPN-sourced match statistics.
- **WNBA.com / stats.wnba.com.** No gambling, fantasy or comprehensive-database use. wehoop's WNBA Stats family inherits this.
- **ATP Tour.** No "commercial, gambling or wagering purposes"; no systematic retrieval.
- **UFC.com.** No robots or page-scrapes; no database.
- **Sherdog.** No automated systems; no aggregating content "for use elsewhere".
- **PGA Tour.** Bots barred (search-level evidence; pages returned 403).
- **nflverse OverTheCap contracts and FantasyPros rankings.** I: derivative of sites whose terms were not read.

---

## Pages that would not load

| Page | Result |
|---|---|
| mlb.com/tou; mlb.com/official-information/terms-of-use; milb.com/about/terms-of-use | 406 |
| api-football.com /pricing and /terms; api-sports.io /terms and /sports/afl | 403 |
| pgatour.com terms (three URLs); statsperform.com/pgaterms | 403 |
| tapology.com /terms and home | 403 |
| naturalstattrick.com; tennis-data.co.uk; pro-football-reference.com | 403 |
| ufcstats.com | a browser check, no content |
| football-data.org/terms; api.football-data.org/register | 404 |
| wtatennis.com/terms-of-use; lpga.com/terms-of-use | 404 |
| github.com/JeffSackmann/tennis_atp and tennis_wta | 404 (also a finding) |
| github.com/fastRhockey/fastRhockey | 404 (docs site loaded) |
| discoverylab.sportsdata.io/pricing | 404 |
| ncaa.com/tos | empty |
| understat.com | maintenance page |
| football-data.co.uk | 429 at first, loaded on retry |
