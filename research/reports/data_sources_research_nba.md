<!-- Read by an Opus research agent on 2026-12-16 from the providers' own pages (documentation, terms, licences, pricing; no sign-up, no data call). Spot-checked by the orchestrator the same day: Sleeper's terms date and docs, CollegeFootballData's terms and limits, the NHL's terms, The Odds API's free plan and terms (research/reports/data_sources.md section 3). Long clauses arrive as short quoted fragments: check a quote on the live page before it goes into a registration. A factual reading, not legal advice. -->

# NBA data sources for Vigil: a due-diligence reading

Read 2026-12-16. **This is not legal advice.** It records what each provider's own pages say, read once, and keeps that apart from my own reading of them.

## How this was read

- **Method.** I read only web pages: documentation, terms, licences, READMEs, pricing and policy pages, through WebFetch and WebSearch.
  - No account was created and no key was requested.
  - No data API, dataset, release file or repository was called, downloaded or cloned.
  - No ESPN, nba.com/stats or stats.nba.com API was called.
  - The only nba.com pages read were its terms of use, its robots.txt and the injury-report information page.
- **Markers.**
  - **VERIFIED** means the text is quoted from the provider's own page.
  - **INFERRED** means it is my reading, and the reason is given.
  - **3P** means a third party said it and it was not confirmed on the provider's page.
  - **NOT LOADED** means the page failed to load and the error is given. Nothing was filled in from memory.
- **Quote limit.** WebFetch passes pages through a summarizing model. That model returns verbatim quotes of at most about 125 characters, so many long clauses appear here as consecutive fragments. Every string in quotation marks is exactly what the tool returned as a quotation. Text without quotation marks is the tool's paraphrase and is labelled that way.
  - **Before any of these quotes is pinned in a commit or a registration, open the live page and check it.** The tool is a model and can mistranscribe.
- **Dates.** Each source gives the page's own "last updated" date when it shows one. Many pages show none.

---

## 0. Top findings

1. **Only two sources license automated personal use of NBA box-level data in writing, and both are mostly paid.**
   - **BALLDONTLIE.** Its terms (2026-10-20) permit "any lawful personal or commercial purpose", including "fantasy sports, games, lawful sportsbook and wagering products". Its official API is the permitted automated door.
     - The free tier covers only teams, players and games.
     - Player box lines and injuries need ALL-STAR at $9.99 a month for the NBA.
     - Play-by-play (2025-26 onward) and lineups need GOAT at $39.99 a month.
   - **SportsDataIO Discovery Lab.** It is licensed for "personal, non-commercial use only" and gives "free access to last season's data".
     - Its NBA player-game table carries `Minutes`, `Seconds`, `Started`, `InjuryStatus` (from 2016), `FantasyPointsDraftKings` and `Day`.
     - Its data is "delayed by one day", so it is research data, not live data.
     - Current-season data is a paid personal package. The price was not confirmed on a page I could read.
2. **Upstream provenance is undisclosed at every distributor.**
   - BALLDONTLIE says it is "not the original producer of underlying sports facts". It does not name a source. Its advanced endpoints (hustle, tracking, matchups, "8 different NBA data sources") mirror NBA.com's stats family. That match is INFERRED, not stated.
   - Ball Exclusives labels its feed "BTL_DATA_PRIV" and calls it "official league data".
   - NBA Stat says its figures "come from official NBA game feeds".
3. **NBA.com's own terms bar exactly Vigil's uses.** Its Terms of Use (updated 2026-07-13), Section 9, say NBA Statistics:
   - "may not be used in connection with any gambling activity (including legal gambling activity)"
   - and "may not be used in connection with any fantasy game".

   WNBA.com carries the same clause. Every wrapper of stats.nba.com inherits this as a matter of provenance: nba_api, pbpstats, shufinskiy/nba_data, ramirobentes/nba_data, Kaggle nbadb and hoopR's `nba_stats_*` releases.
4. **A repository's licence cannot clear upstream terms, and the repositories say so themselves.**
   - SportsDataverse: "Upstream provider terms apply separately" and "the CC BY 4.0 grant doesn't override their terms".
   - CC BY 4.0 licenses only rights "that the Licensor has authority to license".
   - sportsleader-data: "No other license is granted here; the underlying data remains under the terms of its source."
5. **Free play-by-play with substitutions exists only in derivative repositories** (hoopR from ESPN and NBA Stats, ramirobentes, shufinskiy). No licensed free source provides historical play-by-play.
6. **Nobody publishes minutes restrictions as data.** The only lawful route found is the owner's own typed word, which Vigil already has. Confirmed pre-game starters are licensed only in paid feeds (BALLDONTLIE GOAT, RotoWire B2B) or for manual copy and paste (Lineups.com).

---

## 1. Source by source

### 1.1 Ball Exclusives: https://ballexclusives.com/data/api/

| Item | Reading |
|---|---|
| Terms / licence | **No terms of use found.** VERIFIED absence: the API page and data page link no terms, and the fetch of /data/ reported "No terms-of-use page was found". A privacy policy, an about page and an editorial policy exist. The API page asks: "If you use the data, please credit Ball Exclusives with a link to https://ballexclusives.com/data/" and "Please cache what you download, and poll a live game no more than every 10 seconds." VERIFIED. |
| Provenance | "Source: BTL_DATA_PRIV." The slate JSON also carries `"source": "BTL_DATA_PRIV"`. VERIFIED. About page: produced "from official league data". Editorial policy (Effective April 29, 2026; Last Reviewed December 8, 2026): "Game previews, recaps and score updates are generated from official league data such as schedules, box scores and standings." VERIFIED. The operator is not named; the site "started in 2022 as a hobby covering the NBA" (VERIFIED). **INFERRED:** the box-score shape ("players: for each team, a `columns` list and each athlete's `stats` in that column order", plus `leaders`) and the play-by-play's `win_prob_home` and shot coordinates resemble ESPN's summary JSON. This is a resemblance, not evidence. |
| Personal use | Not addressed (no terms). |
| Fantasy / gambling | Not addressed. |
| Automated access | Invited by design: "Free, read-only, no key and no sign-up", "Every request is a GET", "Browsers can call it from any site (CORS is open)" (VERIFIED). There is no licence grant. |
| Historical coverage | NBA: "342 games, Oct 1, 2026 through Dec 9, 2026" (VERIFIED, data page). Slate dates go "up to 400 days back and 14 ahead". Season zips list only "2026-27 NBA"; "New games are added each morning" (VERIFIED). Slate, box score and play-by-play (shot location, win probability) are covered. No injuries were found. Whether box columns include minutes or a starter flag is not stated. |
| Live frequency | Tool paraphrase: "live games refresh every 10 to 30 seconds". |
| Rate limits | None stated, beyond the polite-poll request above. |
| Accuracy notes | The CSVs carry corrections ("Fields we set from the play itself where the source disagreed with it.") (VERIFIED). |
| Sports | NBA, NFL, college football, men's and women's college basketball, NHL, WNBA, MLB, Premier League. |
| Key / cost | No key. Free. |
| **Class** | **UNCLEAR.** The access is free and open, but there is no licence, the operator is anonymous, and the upstream is undisclosed while claiming "official league data". |

### 1.2 NBA Stat: https://nbastat.io/developers/api

| Item | Reading |
|---|---|
| Terms | Terms "Last updated: October 10, 2026". VERIFIED quotes: §7 "All data made available through the service is limited to your personal, non-commercial entertainment use." §8 "You may access the service and its data only for personal, non-commercial entertainment." §8 "you may not reproduce, extract, aggregate, redistribute, republish, sell, license, sublicense," and "You must also obtain permission from any applicable third-party rights holder." §4 "Providing API access does not grant ownership, redistribution, republication, resale, or commercial-use rights." API page: "API data is provided for personal, non-commercial entertainment only and is not financial or betting advice." |
| Provenance | Editorial policy ("Last updated: October 25, 2026"): "Scores, box scores, schedules, and player statistics come from official NBA game feeds." (VERIFIED). FAQ: "Automated jobs retrieve schedule, score, and statistics updates throughout the day." IDs "are not NBA feed identifiers". The DraftKings endpoints are "Unofficial; not affiliated with DraftKings." |
| Personal use | Yes, as personal non-commercial "entertainment". |
| Fantasy / gambling | §7, under "Sports data, analysis, and odds": "Predictions, analysis, rankings, and betting odds are provided only for general information and entertainment." "They do not guarantee any result and must not be relied upon to make a wager, investment, or financial decision." (VERIFIED; "They" refers to the predictions, not the raw data.) Fantasy is not addressed. |
| Automated access | §4 "Registered users may create one personal API token to access the read-only NBA Stat REST API." §5 bars "Scrape, overload, disrupt, reverse engineer, or interfere with the service". §4: "You may not evade those limits, share tokens between accounts, automate abusive traffic". |
| Coverage | Teams, players, game logs, player movements, injuries (`scope=all` "also includes historical snapshots"), games, schedules, scores, box scores, lineups ("the five projected or confirmed starters for each team"), DraftKings slates and salaries. No play-by-play and no standings. The coverage range is not stated; examples show 2025-26 and 2026-27. |
| Live frequency | "throughout the day" (FAQ). |
| Rate limits | "The default limit is 10 authenticated requests in any rolling 60-minute window." (VERIFIED) |
| Accuracy | "Availability and play probability are estimates, not official designations or betting advice." "API data is provided "as is," may be delayed, incomplete, corrected, or unavailable". |
| Key / cost | Registration and token required. No pricing page. Footer: "Commercial use requires prior written agreement." |
| **Class** | **RESTRICTED / DERIVATIVE** for Vigil. It is "entertainment" only, it bars "extract, aggregate", it is fed from "official NBA game feeds" (whose terms bar gambling and fantasy use, §1.10), and it allows 10 requests an hour. |

### 1.3 BALLDONTLIE: https://www.balldontlie.io/terms, https://docs.balldontlie.io

| Item | Reading |
|---|---|
| Terms | "Last Updated: October 20, 2026" (VERIFIED). §6: "You may use Data you lawfully obtain for any lawful personal or commercial purpose, subject to these Terms." The permitted uses listed include "fantasy sports, games, lawful sportsbook and wagering products, and artificial intelligence". Also permitted: "copying, caching, storing, archiving, modifying, combining, analyzing, publishing, displaying, distributing". "These Terms impose no fixed retention or deletion deadline for lawfully obtained Data." The restriction: "You may not use Data to build or operate a sports-data API or equivalent data feed that serves as a substitute". The permissions "do not expand your subscription tier, rate limits, or right to access the Services." §17: "Termination does not revoke the permissions in Section 6 for Data you lawfully obtained before termination." |
| Provenance | §1: "Data may be compiled and aggregated from a variety of third-party sources." "We are not the original producer of underlying sports facts and are not affiliated with..." §8: no guarantee of "origin, official status, accuracy, completeness, consistency, reliability". §7(f) bars stating or implying "that Data is official league data". **No upstream is named** on the terms page, the docs (read through 140,000 characters) or the home page. **INFERRED:** the advanced endpoints read "V2 provides comprehensive advanced stats from 8 different NBA data sources, with per-period breakdowns where available" and "Hustle, defensive, and tracking stats are only available for full game (period=0)". Hustle, tracking, shot defense, matchups and win probability from 2018-19 are the vocabulary and coverage of NBA.com's stats box-score family. That suggests NBA.com lineage for at least those endpoints. It is not stated. |
| Personal use | Yes (§6). |
| Fantasy / gambling | Expressly permitted (§6). §2: "BALLDONTLIE LLC is NOT a gambling website, sportsbook, gambling operator, or wagering platform." §8 tells users to verify independently, especially for "wagering, grading, or settlement decisions" (tool paraphrase around that quote). |
| Automated access | §7(d) bars "use automated means to collect information from or interact with the Services except through our official interfaces;" (VERIFIED). **INFERRED:** the key-authenticated API is the official interface, so automated API calls within the tier's limits are permitted. §7(c) bars "evade rate limits or subscription restrictions". §5: "API keys and account credentials may not be shared, sold, transferred, or distributed to third parties." |
| Tiers (docs) | Free $0; ALL-STAR $9.99/mo or $95.90/yr; GOAT $39.99/mo or $383.90/yr; ALL-ACCESS $299.99/mo or $2,879.90/yr. "ALL-STAR and GOAT pricing is per league." The home page offers a "7-day free trial available in your dashboard". |
| Endpoints by tier (docs) | **Free:** Teams, Players, Games. **ALL-STAR adds:** Game Player Stats, Active Players, Player Injuries. **GOAT adds:** Season Averages, Team Season Averages, Game Advanced Stats, Game Tracking Stats, Game Shot Defense, Game Shooting Splits, Lineup Stats, Matchups, Win Probabilities, Box Scores (incl. live), Projected Lineups, Lineups, Shot Charts, Team Standings, Leaders, Betting Odds, Player Props, Daily Fantasy Sports, Team and Player Contracts, Plays. |
| Historical coverage | Docs (tool paraphrase): data from 1946 to the present. Season averages and v1 advanced stats from 1996. VERIFIED: "V2 advanced stats are only available starting from the 2015 season". Tracking, lineup stats, matchups and win probability: "Available from 2018–19; coverage varies." "Play-by-play data is only available starting from the 2025 NBA season." "Lineup data is only available from the 2025–26 NBA season onward." Odds: "only available for the 2025 season and beyond." Per-quarter, bonus and timeout scores from 2023. **Injuries:** "This endpoint retrieves all player injuries." The fields are `status`, `return_date` and `description`. No history is stated (INFERRED: a current list). |
| Live frequency | "Game data is realtime for in-progress games." "Player stats are realtime for in-progress games." Live box scores: "Data from this endpoint is LIVE." Tracking-type endpoints arrive a few hours to a day after the game (paraphrase). §9: live data is "provided on a BEST EFFORT BASIS ONLY and is not guaranteed to be instantaneous." |
| Rate limits | Free 5/min; ALL-STAR 60/min; GOAT 600/min; ALL-ACCESS 600/min. |
| Accuracy notes | `min`: "Available precision varies: some records contain whole minutes, while others include seconds (for example, `21:35`)." This matters for minutes modelling. Projected Lineups: "Returns one record per game and team with five projected starters, ordered PG, SG, SF, PF, C." "For actual starters and bench players, use [Lineups](#lineups)." The source of the projection is not stated. |
| Sports | "20+ leagues across all major sports and e-sports", including NBA, WNBA, NCAAB, NFL, MLB, NHL, soccer, F1 and esports. |
| Key | "An API key is required" (free account). |
| **Class** | **VERIFIED PERMITTED** for automated personal use, including fantasy and wagering. The caveat is undisclosed upstream provenance (INFERRED NBA.com lineage for the advanced endpoints). |

### 1.4 SportsDataIO Discovery Lab: https://discoverylab.sportsdata.io/

| Item | Reading |
|---|---|
| Terms | ToS at /terms-of-service. **No date on the page.** §15.8 grants "a limited, non-exclusive, non-transferable, non-sublicenseable right and license," and the copyright notice says: "No content may be copied, distributed, republished, uploaded, posted or transmitted in any way". §13: "INTENDED TO BE USED FOR INFORMATIONAL AND ENTERTAINMENT PURPOSES ONLY". §10: SportsDataIO may "with or without cause or any notice to you, terminate these Terms." Help centre (no date): "Discovery Lab is licensed for personal, non-commercial use only;" and "public-facing, revenue-generating, or business-operated products require a commercial license." The developer page lists "Not licensed for commercial redistribution". |
| Provenance | SportsDataIO is a primary commercial distributor. Discovery Lab "is a lighter product than the commercial APIs and draws on the same underlying data." (VERIFIED). Its own upstream is not stated. §9 says content belongs to SportsDataIO "or its content suppliers". |
| Personal use | Yes, personal non-commercial (VERIFIED). |
| Fantasy / gambling | Not addressed in the ToS. The help centre lists "paid personal-use packages (Fantasy, Odds, or both)", and the developer page lists "Fantasy sports tools for personal use" as a use case. **INFERRED:** a personal fantasy and odds product contemplates personal DFS and betting research. The ToS's "informational and entertainment purposes only" is a disclaimer, not a use ban. Ask before relying on it. |
| Automated access | §7(a) bars "use any robot, spider, scraper or other automated means or interface not authorized by us to access SportsDataIO." (VERIFIED). **INFERRED:** the keyed API is the authorized interface. |
| Coverage (free) | Home page: "Completly free access to last season's data." (sic). The help centre says "free access to last season's data with no credit card". **INFERRED:** today "last season" is 2025-26. Which NBA endpoints the free tier includes is not stated; the endpoint doc shows only a generic "Subscription required". |
| NBA fields (data dictionary) | Player Game Stats by Date includes "Minutes … Total number of minutes played", "Seconds", "Started … Indicates whether or not the player started the game", "InjuryStatus **from 2016** … The player's current injury status;", "FantasyPointsDraftKings … Total DraftKings daily fantasy points scored" and "Day … The day of the game". Also listed: Team Game Stats by Date, Schedules, Standings, Player and Team Season Stats, projections (with injuries), pre-game odds and DFS slates. Play-by-play, depth charts and a pregame starting-lineup endpoint were not seen on the Discovery Lab dictionary page I read; the commercial NBA docs list them. |
| Live frequency | "Data is delayed by one day — not suitable for live applications" and "Next-day delayed (not live)" (VERIFIED, developer page, Discovery Lab section). |
| Rate limits | "100–1,000 API calls per day depending on tier" (VERIFIED). |
| Sports | "8 sports only (no Soccer, Tennis, MMA, WNBA, or College Women's Basketball)" (VERIFIED). No WNBA. |
| Cost | Free last season. Paid personal packages: a search summary of a SportsDataIO page gave Fantasy $99/mo, Odds $99/mo, both $149/mo. **UNVERIFIED:** /pricing returned 404, and my direct read of /developers showed no price table. |
| Key | A sign-in, no credit card. |
| **Class** | **VERIFIED PERMITTED** (personal non-commercial; automated through the API). The caveats: betting use is not addressed, it is one free season only, and it is next-day. |

### 1.5 SportsDataverse / hoopR / hoopR-data

| Item | Reading |
|---|---|
| Repos | https://github.com/sportsdataverse/sportsdataverse-data ("Automated SportsDataverse data repository"), https://github.com/sportsdataverse/hoopR, https://github.com/sportsdataverse/hoopR-nba-data |
| Provenance | **ESPN and NBA Stats, by their own description.** DATA-USE.md: "Most of the data starts with ESPN, the NBA, WNBA, NHL, PWHL, NCAA, MLB, NFL or another provider." The README has two NBA sections: "NBA (ESPN)", "Produced by `hoopR-nba-data` from `hoopR-nba-raw`" (tags `espn_nba_pbp`, `espn_nba_player_boxscores`, `espn_nba_team_boxscores`, `espn_nba_schedules`, `espn_nba_rosters`, `espn_nba_standings`, `espn_nba_shots`, ... through 2026/2027), and "NBA Stats API", "Produced by `hoopR-nba-stats-data` from `hoopR-nba-stats-raw`" (`nba_stats_pbp`, `nba_stats_player_boxscores`, `nba_stats_game_lineups`, `nba_stats_hustle`, `nba_stats_matchups`, `nba_stats_synergy`, `nba_stats_possessions`, ... through 2025/2026). The README also shows an `espn_nba_injuries` tag; the tool placed it oddly, so check it. hoopR README: "the NBA Stats API (`nba_*`, about 200 functions), ESPN (`espn_nba_*`)". hoopR-nba-data: "hoopR NBA Data 2002 - Present", source listed as ESPN. |
| Licence | DATA-USE.md: "SportsDataverse licenses its own work in the data under the Creative Commons Attribution 4.0 International license." "Upstream provider terms apply separately." "the CC BY 4.0 grant doesn't override their terms". "League and team names and logos, and betting lines or odds that appear in the data, aren't covered by it." It "can't clear commercial use of upstream data". hoopR-nba-data: "It doesn't grant rights a source holds itself, such as league or team names and logos or a provider's own terms". hoopR code: "MIT License". No date shown. |
| Personal use | SportsDataverse's side: "needs no fee and no permission from SportsDataverse". Upstream terms still apply. |
| Fantasy / gambling | No guidance. Odds are excluded from the licence. |
| Automated access | Downloading GitHub release files is GitHub's matter. The data was collected from ESPN's and NBA.com's endpoints, which the upstream terms bar (§1.9, §1.10). |
| Coverage | `load_nba_pbp()` "covers 2002-2027". Player and team box scores, schedules, rosters, standings, shots; NBA Stats game lineups, hustle, matchups, synergy, possessions. |
| Live frequency | A nightly automation status is referenced; no live data. |
| Cost / key | Free, no key. |
| **Class** | **DERIVATIVE OF RESTRICTED SOURCES** (ESPN, NBA.com), by its own statement. |

**Can a repository licence grant rights the upstream terms withhold?**
- **CC BY 4.0, VERIFIED.** The licence (https://creativecommons.org/licenses/by/4.0/legalcode.en) limits Licensed Rights to copyright and similar rights "that the Licensor has authority to license". Its Section 5 disclaims warranties of "non-infringement, absence of latent or other defects, accuracy, or the presence or absence of errors".
- **SportsDataverse, VERIFIED.** It says the same itself ("doesn't override their terms").
- **My reading, INFERRED, not legal advice.**
  - No. A licensor can pass on only what it holds. Website terms of use are contracts with whoever accepted them, here the collector who called ESPN or NBA.com.
  - Whether those contracts bind a downstream user who never visited ESPN is a legal question this reading cannot settle. So is how far US law protects bare facts: Sports Reference's own page says "copyright law is clear that facts cannot be copyrighted," "so you are free to reuse facts found on this site in accordance with copyright laws." (VERIFIED, https://www.sports-reference.com/data_use.html).
  - For the owner's stated goal, *authorized* alternatives, a CC BY repository of ESPN or NBA.com data is the same provenance one step removed. It does not make the data authorized.

### 1.6 ramirobentes/nba_data: https://github.com/ramirobentes/nba_data

| Item | Reading |
|---|---|
| Licence | **None.** No licence is shown on the page, and raw `LICENSE` on main returned **404**. The README describes "Free, public NBA data" and states no licence or terms. |
| Provenance | "The data is derived from the NBA's public play-by-play feeds and processed into the tables above." "This project is not affiliated with or endorsed by the NBA." (VERIFIED). |
| Coverage | "Play-by-play, lineup, and possession data for every NBA game since the 1996-97 season". "Free, public NBA data covering 30 seasons (1996-97 through 2025-26), for both the regular season and the playoffs". Tables `pbp` (with substitutions), `possessions` and `lineup_stats` ("One row per stint: each uninterrupted stretch of a game with the same ten players on the floor."). Parquet files on GitHub Releases. |
| Update | "During the season, the current season's files are updated once a day. Files for past seasons don't change." |
| **Class** | **DERIVATIVE OF A RESTRICTED SOURCE** (NBA feeds), with no licence at all. |

### 1.7 WalrusQuant/sportsleader-data: https://github.com/WalrusQuant/sportsleader-data

| Item | Reading |
|---|---|
| Licence | Sidebar: MIT (code). The README: "No other license is granted here; the underlying data remains under the terms of its source." "These files are a convenience copy of that data." "sportsleader-data is not affiliated with ESPN, those sources, or the leagues." (VERIFIED) |
| Provenance | Rows "collected from public sources, chiefly ESPN". NBA injuries: "Injury entries: ESPN (all leagues), NBA official report, NFL practice report." NBA lineups: "NBA.com starting lineups are refreshed for the last eight days through the next day." "NBA and men's college basketball box line, one row per player per game." (VERIFIED) |
| Coverage | NBA from the 1993-94 season (tool paraphrase). Games, team box scores, player game logs, rosters, injuries, transactions, lineups. Parquet. |
| Update | Nightly: "`15 9 * * *` and `15 10 * * *` (09:15 and 10:15 UTC)". |
| **Class** | **DERIVATIVE OF RESTRICTED SOURCES** (ESPN, nba.com and the NBA's injury report), by its own words. |

### 1.8 shufinskiy/nba_data: https://github.com/shufinskiy/nba_data

| Item | Reading |
|---|---|
| Licence | Sidebar: "Apache-2.0 license". The README states no data licence. |
| Provenance | "Dataset contains play-by-play data from three sources: stats.nba.com, data.nba.com and pbpstats.com and also shots details." "Due to the limits on requests on the NBA website", collecting "is a very long process". (VERIFIED) |
| Coverage | stats.nba.com play-by-play and shot detail from 1996/97; pbpstats from 2000/01; data.nba.com from 2016/17; "Update 2025-02-26" "Added matchups NBA data from 2017/18 to 2024/25". Seasons to 2024/25. Also mirrored on Kaggle and Google Drive. |
| Update | Ad hoc dated updates. Not current-season. |
| **Class** | **DERIVATIVE OF A RESTRICTED SOURCE** (nba.com). The Apache licence cannot clear it (see §1.5). |

### 1.9 ESPN, for reference: https://disneytermsofuse.com/english/

"Last Updated: May 24, 2024". §2.B(x), VERIFIED fragments:
- "x. access, monitor, copy or extract the Disney Products using a robot, spider, script, or other automated means,"
- "including, for the avoidance of doubt, for the purposes of creating or developing any AI Tool, data mining or web scraping"
- "or otherwise compiling, building, creating or contributing to any collection of data, data set or database"

The only exception is "a public search engine's use of spiders". **RESTRICTED.**

### 1.10 NBA.com, stats.nba.com, the official injury report and WNBA

| Item | Reading |
|---|---|
| Terms | https://www.nba.com/termsofuse, "LAST UPDATED: July 13, 2026". §1: "download material displayed on the Services to any single computer only for your personal, noncommercial use". **§9 (NBA Statistics)**, VERIFIED in order: "By using such NBA Statistics, you agree that: (i) any use, display, or publication of the NBA Statistics shall include" / "a prominent attribution to NBA.com in connection with such use, display, or publication;" / "(ii) the NBA Statistics may only be used, displayed, or published for legitimate news reporting" / "or private, non-commercial purposes;" / "(iv) the NBA Statistics may not be used in connection with any gambling activity (including legal gambling activity);" / "(v) the NBA Statistics may not be used in connection with any fantasy game or other commercial product or service;" / "(vi) ... any product or service that presents a live, near-live," / "or other real-time or archived play-by-play account or depiction of any NBA game;" / "(vii) ... database (in any medium or format) of comprehensive, regularly updated statistics from NBA, WNBA or G-League games," / "competitions, or events without the Operator's express prior consent." Searching the page found no "robot", "spider", "crawl", "scrape", "harvest" or "data mining" (VERIFIED absence). The "Services" definition names nba.com, bal.nba.com, gleague.nba.com and 2kleague.nba.com "including, but not limited to"; stats.nba.com is not named (INFERRED: probably within "digital platforms"). |
| robots.txt | https://www.nba.com/robots.txt: "Disallow: /api/*" under "User-agent: *"; the AI crawlers' groups mostly "Disallow: /". stats.nba.com/robots.txt redirects to www.nba.com/stats/robots.txt, which is **404**. |
| WNBA | https://www.wnba.com/terms-of-use, "LAST UPDATED: June 13, 2023". The same §9 text: "the NBA Statistics may not be used in connection with any gambling activity (including legal gambling activity)", "...any fantasy game or other commercial product or service". No automated-access clause was found. stats.wnba.com is not named. |
| Injury report | https://www.nba.com/players/injury-report (official.nba.com's report page 301s here): "NBA teams must report information concerning player injuries, illnesses, other medical conditions, or rest". Timings: "5 p.m. local time the day before a game"; second night of a back-to-back "1 p.m. local time on the day of the game"; game day "11 a.m. and 1 p.m. local time", or "between 8 and 10 a.m." for tips at 5 p.m. or earlier; "Reports are updated on a continual basis throughout the day." "Links open as PDF files." (VERIFIED). **INFERRED:** whether injury designations are "NBA Statistics" under §9 is unclear. §1's "personal, noncommercial" download clause applies either way. |
| Sportradar's NBA addendum | https://developer.sportradar.com/NBA_Addendum ("Last Updated: 08/11/2017") §2.1: the NBA, WNBA or G League "is the sole owner of all right, title and interest in the NBA Content." (VERIFIED). The league asserts ownership of its official stats content. |
| **Class** | **RESTRICTED** for gambling and fantasy uses. The owner's standing rule (2026-12-16) is also that Vigil never reads nba.com. |

### 1.11 nba_api (Python): https://github.com/swar/nba_api

- It wraps stats.nba.com: "`nba_api` wraps 130+ `stats.nba.com` endpoints and the live game feeds behind NBA.com".
- On terms: "Data retrieved with this package comes from NBA.com and is subject to the NBA.com Terms of Use." (VERIFIED)
- On access: "`stats.nba.com` throttles rapid requests and does not respond to many cloud-hosting IP ranges (AWS, GCP, Azure, Colab, and others)." The code is MIT.
- **Class: WRAPPER OF A RESTRICTED SOURCE.**

The same applies to **pbpstats** (https://github.com/dblackrun/pbpstats): "A package to scrape and parse NBA, WNBA and G-League play-by-play data." "Supports both stats.nba.com and data.nba.com endpoints." No licence is stated in its README.

### 1.12 Kaggle: Wyatt Walsh's NBA Database (https://www.kaggle.com/datasets/wyattowalsh/basketball)

- **NOT LOADED.** The Kaggle page rendered only its title, "NBA Database | Kaggle".
- **The code repository** (https://github.com/wyattowalsh/nbadb) says the data comes from stats.nba.com through the `nba_api` client (v1.11.4). Coverage is 1946-47 to present for supported endpoints: box scores (traditional, advanced, hustle, tracking), play-by-play, shot charts, win probability, standings and lineups. Updates run daily, plus a monthly 3-season refresh. The code is MIT. **The data licence is not stated in the repository.**
- **3P:** a class notebook shows the Kaggle licence as CC-BY-SA-4.0. That is unconfirmed.
- **Class: DERIVATIVE OF A RESTRICTED SOURCE.** Other Kaggle NBA sets seen in search (for example "scraped with the nba_api package") look the same, also 3P.

### 1.13 Basketball-Reference / Sports Reference

| Item | Reading |
|---|---|
| Terms | https://www.sports-reference.com/termsofuse.html: "Effective Date: October 1, 2004", "Last Updated: May 19, 2023". §5 item 9 bars, "without our express written permission, use any automated means to access or use the Site," / "including scripts, bots, scrapers, data miners, or similar software," / "in a manner that adversely impacts site performance or access; or". Item 10 bars creating "any database, archive, or other data store that competes with or constitutes a material substitute" for the Site or "the Site's Data Providers". **Item 11** bars using Content "for purposes of training, fine-tuning, prompting, or instructing artificial intelligence models or technologies" / "(ii) supporting machine learning methods used to predict, classify, label, or score inputs into the models; or". §5 also says: "(1) sharing, using, modifying, repackaging, or publishing data found on individual SRL webpages is welcomed," / "whether for commercial or non-commercial purposes, but" (credit required). |
| Data use | https://www.sports-reference.com/data_use.html: "Please do not attempt to aggressively spider data from our web sites," and "For some of our datasets, our licenses completely preclude any redistribution of the data." Bot policy (https://www.sports-reference.com/bot-traffic.html, "Update: May 29, 2024"): blocked above "more often than twenty requests in a minute" (ten for FBref and Stathead); "your session will be in jail for up to a day"; the site "can not provide the data available as a download". |
| Provenance | The footer and the sources page: "Data Provided By SportRadar the official stats partner of the NBA, NHL and MLB." (VERIFIED). Historical box scores: "Dick Pfander's work formed the foundation of our collection of historical NBA box scores." |
| Gambling / fantasy | The terms do not address them. A separate Gambling Revenue Policy concerns Sports Reference's own affiliate revenue (search summary only). |
| **Class** | **UNCLEAR.** Polite automated access (under 20 requests a minute) is not barred by item 9's wording. But item 11(ii) ("machine learning methods used to predict ... or score inputs") plausibly reaches Vigil's fitted projection models (INFERRED), and the upstream is licensed Sportradar data. Written permission is needed before fitting models on it. |

### 1.14 Other sources read

| Source | Terms / licence (quoted) | Provenance | NBA usefulness | Class |
|---|---|---|---|---|
| **MySportsFeeds** (https://www.mysportsfeeds.com/feed-pricing/) | Pricing page: "If you're researching for your own use, betting, etc." "If you qualify, you will be provided with even lower personal pricing for individual use." NBA personal: "starting at $5 per month for CORE feeds and Non-Live access". "By default, an API subscription grants you access to the two most recent seasons." Older seasons $19-69 each (paraphrase). Home page: "Affordable and FREE options for API access for personal/private use also available." Site terms (/terms-use/, no date, "© 2012-2026 Be A Contender Software Services Inc.") are generic and silent on automation and betting. The API docs are behind sign-in (not read). | "an unofficial and independent source of information"; no upstream named. | Add-ons: CORE (schedules, scores), STATS (game logs), DETAILS ("boxscores, lineups, play-by-play"), DFS, ODDS, PROJECTIONS. Injuries were not mentioned on the pages read. Commercial NBA from $29/mo (CAD). | **UNCLEAR.** Betting is named for personal use, but no API licence text could be read without an account. |
| **FantasyPros API** (https://api.fantasypros.com/public/v2/terms-of-use, "Last Updated: October 27, 2020") | §2: a key on approval ("such determination to be made in our sole discretion"); licence to "use the Data for personal, non-commercial purposes only; except that you are not licensed to use any Data that constitutes historical player statistics or player image URLs, and you must promptly delete any such Data that you receive." "one API call per second and up to 100 API calls per day." §4 Non-Compete. §3 Attribution if published. | FantasyPros' own (consensus rankings and projections). | No historical stats by licence. Projections or rankings only. | **PERMITTED** for current personal use, but useless for Batch B. |
| **TheSportsDB** (https://www.thesportsdb.com/docs_terms_of_use.php, "Last updated: 14/12/2026") | "You may use the free API to look up data and artwork while developing and testing your projects." Paid subscribers: "for any personal or commercial purpose, except reselling the API itself" (paraphrase around that quote). "You can scrape, copy and modify content returned from the API using the official end points." "Please do not scrape our website." Guide: "The current free API key is: `123`", "Free users 30 requests per minute." "[$9 monthly supporters]" get a production key and livescores. | Not stated (community-built artwork). | Events and results; player statistics endpoints with small "Free Limit"s; no NBA box scores, play-by-play or injuries were evident. | **PERMITTED** (free tier for development and testing only); thin for NBA. |
| **Sportradar trial** (https://developer.sportradar.com/terms-and-conditions, "Last Updated: November 13, 2026") | Free Trial is "non-commercial use of the Service" "for internal testing and evaluation purposes only." §3.1 bars "any use involving publication or display of the Data or Content in any form or media." §8: Products "will not be used in a betting, gaming, gambling, or wagering capacity without express, written approval from Sportradar." Trial: 30 days, 1,000 requests, 1 QPS (from a search summary of Sportradar's Getting Started page; not read directly). | The NBA's official data provider (the addendum above). | Full NBA, for evaluation only. | **RESTRICTED** (evaluation only; betting barred). |
| **RotoWire** (https://www.rotowire.com/termsandconditions.php, "Effective as of September 19, 2026") | Art. V "The Services are provided only for your own personal, non-commercial use." Art. VI bars access "by any automated means" without consent, naming "web scraping, data mining, harvesting, crawling, spidering" and "robots, bots, crawlers, spiders", and bars derived analysis "for redistribution, resale, or use outside of your own personal, non-commercial use." About page: "Portions copyright by STATS LLC. Any commercial use or distribution without the express written consent of STATS LLC is strictly prohibited." Swish lawsuit page: "RotoWire's player injury data, in particular, is the lifeblood of player prop odds making." | Own editorial staff, plus STATS LLC. | Its B2B API (https://www.rotowire.com/partner/) offers "Expected and confirmed lineup data for all teams across all supported leagues" and injuries. Sales only; no personal tier seen. | **RESTRICTED** (site); the B2B feed needs a contract. |
| **Underdog** (https://legal.underdogsports.com/, "These Terms of Use have been updated as of November 12, 2026") | §6 ix bars to "scrape, access, monitor, index, frame, link, or copy any content or information on the Services" "using any robot, spider, scraper, web crawler". | n/a | No public NBA feed. | **RESTRICTED.** |
| **Lineups.com** (https://www.lineups.com/license, no date) | "Personal use is defined as non-published, non-commercial use." "Do not scrape our website, please copy and paste the CSV data." "Data provided on Lineups.com is free for personal use." | Not stated. | Starting lineups and stats CSVs, by hand only. | **RESTRICTED for automation**; manual personal use is allowed. |
| **BigDataBall** (https://www.bigdataball.com/tos/, "last updated on July 3rd, 2024") | "only for your personal, non-commercial use"; "You may NOT use BigDataBall's works for commercial purposes."; "you may not resell files that you downloaded from BigDataBall." "All content, stats, and exportable files are the exclusive property of BigDataBall or its content providers or licensors." | "Cleaning, enriching, and organizing all the noisy data collected across many sources are on us." Built by the NBAstuffer team; upstream not named. | Paid season files: player and team box 2006-07 to 2025-26; play-by-play 2002-03 to 2025-26 with "The players on the court for the away team (in five-man lineups) during the event"; DFS 2016-17+. $30 a season ($40 for play-by-play); season passes $75 / $80. | **PERMITTED** personal use of purchased files (no automation needed); provenance **UNCLEAR**. |
| **Sleeper** (https://docs.sleeper.com/) | "free to use for non-commercial purposes." "No API Token is necessary." "stay under 1000 API calls per minute". | n/a | "We only support "nfl" right now" (VERIFIED). | Not applicable to NBA. |
| **API-SPORTS / API-NBA** | **NOT LOADED**: api-sports.io/sports/nba, /documentation/nba/v2, api-football.com/terms and its NBA guide all returned **403 Forbidden**, and RapidAPI's pricing page rendered no content. A search summary of api-sports.io says "free plan available including 100 requests per day" (**UNVERIFIED**). | Unknown. | Unknown. | **UNCLEAR** (unread). |
| **Highlightly** | The terms URL tried (/terms-of-service) returned **404**. Its own blog (a vendor, undated) says: "Pricing starts with a free tier at 100 requests per day." | Not stated. | Unknown. | **UNCLEAR** (unread). |

---

## 2. (a) Comparison matrix against Vigil's NBA needs

Key: **F** = free; **P** = paid; **N** = none found; **?** = unclear or not stated. "F*" = free with an account. "(ls)" = last season only.

### 2.1 Licensed or authorized distributors

| Need | BALLDONTLIE | SDIO Discovery Lab | MySportsFeeds | NBA Stat | Ball Exclusives | BigDataBall |
|---|---|---|---|---|---|---|
| Live scores | F (Games, "realtime") | N (next-day) | P (live tiers) | F* (intraday) | F (10-30 s, paraphrase) | N |
| Schedules | F | F(ls) / P | P ($5+ CORE) | F* | F (400 days back, 14 ahead) | P ($10/season) |
| Player stats (per game) | P (ALL-STAR) | F(ls) / P | P (STATS) | F* | F (box, 2026-27) | P |
| Team stats | P (Box Scores GOAT; Team Season Averages GOAT) | F(ls) / P | P | ? | F | P |
| Historical box scores | P (1946-, paraphrase) | F(ls) / P | P (2 seasons, older $19-69) | ? | F (from Oct 2026 only) | P (2006-07+) |
| Play-by-play | P (GOAT, 2025-26+) | ? | P (DETAILS) | N | F (2026-27) | P (2002-03+, on-court fives) |
| Injuries | P (ALL-STAR, current list) | F(ls) / P (`InjuryStatus` field, from 2016) | ? | F* (incl. history snapshots; "estimates") | N | N |
| Confirmed starters | P (GOAT Lineups 2025-26+; Projected Lineups) | F(ls) post-game `Started`; pregame ? | P? (DETAILS "lineups") | F* ("projected or confirmed") | ? | ? (derivable from the on-court fives, INFERRED) |
| Minutes restrictions | N | N | N | N | N | N |
| Rosters | F (Players); P (Active Players) | F(ls) / P | P | F* | ? | N |
| Transactions | N (contracts only, GOAT) | ? | ? | F* ("player movements") | N | N |
| Standings | P (GOAT) | F(ls) / P | ? | N | N (site only) | N |
| Season stats | P (GOAT, 1996+) | F(ls) / P | P | ? | ? (season zip CSVs) | ? |
| Advanced stats | P (GOAT; v1 1996+, v2 2015+, tracking 2018-19+) | ? | ? | ? | N | ? |
| **Licence status** | **VERIFIED: personal + commercial incl. fantasy and wagering; API = the permitted door. Upstream undisclosed (INFERRED NBA.com lineage for advanced).** | **VERIFIED: personal non-commercial; API authorized (INFERRED); betting not addressed; no WNBA.** | **UNCLEAR: "betting" named for personal use; API licence unread.** | **Entertainment-only personal; bars "extract, aggregate"; "official NBA game feeds" → RESTRICTED/DERIVATIVE.** | **UNCLEAR: no terms; source "BTL_DATA_PRIV".** | **VERIFIED personal non-commercial (files); provenance unclear.** |

### 2.2 Redistributions, wrappers and the leagues' own sites

| Need | hoopR / SportsDataverse | sportsleader-data | ramirobentes | shufinskiy | nba_api → stats.nba.com | Kaggle nbadb | Basketball-Reference |
|---|---|---|---|---|---|---|---|
| Live scores | N (nightly) | N (nightly) | N | N | F (restricted) | N | N |
| Schedules | F | F | N | N | F | F | F (site) |
| Player stats | F | F | N | N | F | F | F (site) |
| Team stats | F | F | N | N | F | F | F (site) |
| Historical box | F (2002-) | F (1993-94-) | N | N | F | F (1946-47-) | F (site) |
| Play-by-play | F (2002-, ESPN + NBA Stats) | N | F (1996-97 to 2025-26, substitutions, stints) | F (1996/97 to 2024/25) | F | F | F (site) |
| Injuries | ? (`espn_nba_injuries` tag) | F (ESPN + NBA report) | N | N | N | N | N |
| Confirmed starters | F (`nba_stats_game_lineups`; ESPN box) | F (NBA.com starting fives) | F (derivable from stints) | N | F | F | F (site) |
| Minutes restrictions | N | N | N | N | N | N | N |
| Rosters | F | F | N | N | F | F | F |
| Transactions | N | F | N | N | ? | ? | ? |
| Standings | F | ? | N | N | F | F | F |
| Season stats | F | ? | N | N | F | F | F |
| Advanced stats | F (hustle, synergy, matchups) | N | F (possessions) | F (matchups 2017/18+) | F | F | F |
| **Licence status** | **DERIVATIVE of ESPN / NBA.com; CC BY 4.0 on their own work only** | **DERIVATIVE; "No other license is granted here"** | **DERIVATIVE; no licence** | **DERIVATIVE; Apache-2.0 repo** | **RESTRICTED (NBA.com §9: no gambling, no fantasy)** | **DERIVATIVE; Kaggle licence unverified** | **UNCLEAR (item 11 ML clause; Sportradar-licensed data)** |

---

## 3. (b) Batch B: what lawful, free data could support each question

The minimum data in every row assumes Vigil computes DraftKings points and absences itself from box lines.

| Batch B question | Minimum data needed | Licensed and FREE | Licensed and PAID | Only in derivative / restricted sources |
|---|---|---|---|---|
| **Back-to-back workload** | Every team's game dates (and venue) across seasons, plus per-player minutes per game with the date. | **Schedule half:** BALLDONTLIE free `Games` (dates, teams, status; 5 req/min; fantasy and wagering permitted). **Minutes half:** Discovery Lab free, one season only (2025-26, INFERRED): `Minutes`, `Seconds`, `Day`, `Started`. | BALLDONTLIE ALL-STAR Game Player Stats, multi-season ($9.99/mo); BigDataBall season files; MySportsFeeds STATS. | hoopR box scores, sportsleader logs, nbadb, Basketball-Reference. |
| **Previous-game minutes and fatigue** | The same as above: lagged minutes by player-game with dates. Travel would add venue and time zone from schedules. | Discovery Lab (one season) plus BALLDONTLIE free games. | BALLDONTLIE ALL-STAR (note `min` precision "varies": whole minutes vs `21:35`). | As above. |
| **Injury-driven usage redistribution** | Per-game box lines with minutes for every player, plus who was absent each game (a box row missing, or an injury status per player-game), plus usage proxies (FGA, FTA, TOV). True usage rate needs play-by-play or advanced data. | Discovery Lab (one season): `InjuryStatus` "from 2016" sits on each player-game row. Whether non-playing players get rows is unclear (ask). | BALLDONTLIE ALL-STAR: stats plus Player Injuries, a current list with no history stated, so past absences must be inferred from box rows (INFERRED). GOAT adds advanced (usage) stats from 1996. | hoopR, nbadb (inactive lists via NBA Stats), sportsleader (ESPN and NBA report injuries). |
| **Rotation and starting-role changes** | A starter flag per player-game plus minutes. Better: play-by-play substitutions or stints. | Discovery Lab (one season): `Started`. | BALLDONTLIE GOAT: Lineups (starters and bench, 2025-26+) and Plays (2025-26+); BigDataBall play-by-play with on-court fives (2002-03+, purchased files). | ramirobentes stints (1996-97+), hoopR lineups and play-by-play, shufinskiy. |
| **Fantasy-point tail calibration** | Per-game box lines (PTS, REB, AST, STL, BLK, TOV, 3PM) per player with dates over several seasons. DraftKings points are computed by Vigil's own scorer. | Discovery Lab (one season), which also carries `FantasyPointsDraftKings` (useful for checking Vigil's scorer). | BALLDONTLIE ALL-STAR multi-season box lines (field list not checked in this reading); BigDataBall DFS and box files. | hoopR, nbadb, sportsleader, Basketball-Reference. |
| **Minutes allocation** | Per-game minutes for every player on both teams, plus starters, plus absences. | Discovery Lab (one season). | BALLDONTLIE ALL-STAR (minutes), plus GOAT for starters and bench. | hoopR, nbadb. |
| **Historical model validation** | Several seasons of the above, keyed by game date, held out from fitting. Pre-game projections must be Vigil's own frozen records (no vendor supplies them). | Discovery Lab: exactly one held-out season (2025-26), free, next-day. | BALLDONTLIE ALL-STAR (back to 1946 per docs); MySportsFeeds (2 seasons, older ones bought); BigDataBall (2006-07+). | All the derivative repositories. |

**Notes for Batch B.**
1. **Free coverage.**
   - The only free and licensed path to player-game minutes, starters and injury status is Discovery Lab's single "last season". It is enough for one development or held-out season. It is not enough for a walk-forward across seasons.
   - The lowest-cost multi-season licensed path is BALLDONTLIE ALL-STAR at $9.99 a month for the NBA. It needs the owner's approval, as `data_sources.py` already notes.
2. **No licensed free source has historical play-by-play substitutions.** BALLDONTLIE's Plays start in 2025-26 and are GOAT-only. BigDataBall sells them as files.
3. **The registered February minutes-fill read** (CLAUDE.md, the data-sources item) depends on ESPN's NBA box scores through 2027-01-31. Swapping in another provider's box scores mid-registration would change what is being read. That is the owner's call, flagged here, not a recommendation.
4. **Discovery Lab sign-up.** It needs the owner's own sign-in, and "Completly free access to last season's data" does not list which NBA endpoints are included. Confirm `PlayerGame` by date is in the free tier before planning around it.

---

## 4. (c) The short lists

**VERIFIED PERMITTED for automated personal use** (by the provider's own terms):
- **BALLDONTLIE.** Its API is the permitted door (§7(d)), and personal and commercial use is allowed "including fantasy sports ... lawful sportsbook and wagering products" (§6).
  - Free: teams, players, games.
  - Paid: stats and injuries (ALL-STAR), box scores, play-by-play and lineups (GOAT).
  - Caveat: undisclosed upstream (INFERRED NBA.com lineage for the advanced endpoints).
- **SportsDataIO Discovery Lab.** "licensed for personal, non-commercial use only"; the automated-access ban covers only means "not authorized by us".
  - Free last season; next-day delayed.
  - Betting use is not addressed (INFERRED acceptable given its "Odds" personal package; confirm).
- **FantasyPros API.** Personal non-commercial with an approved key, but it bars "historical player statistics". It has no Batch B value.
- **TheSportsDB.** The free key is for "developing and testing"; the $9 Premium key is for production. Thin NBA coverage.
- **BigDataBall** (purchased files, not an API). Personal non-commercial; provenance not disclosed.

**UNCLEAR** (needs written permission or a question first):
- **Ball Exclusives.** No terms, an anonymous operator, and source "BTL_DATA_PRIV" described as "official league data". Ask about the licence and the source.
- **MySportsFeeds.** It names "betting" for personal use, but the API licence sits behind sign-in. Ask for the licence text and what the personal and free tiers include.
- **Basketball-Reference / Sports Reference.** Item 11(ii) on "machine learning methods used to predict ... or score inputs", plus Sportradar-licensed data. Ask before fitting.
- **API-SPORTS (API-NBA)** and **Highlightly.** Their terms pages would not load (403 / 404).
- **The NBA official injury report.** It is unclear whether it is "NBA Statistics" under §9. It is out of bounds anyway by the owner's rule (Vigil never reads nba.com).

**RESTRICTED, or DERIVATIVE OF A RESTRICTED SOURCE:**
- **ESPN** (Disney §2.B(x)).
- **NBA.com, stats.nba.com and WNBA.com** (§9: no gambling, no fantasy, no play-by-play product, no comprehensive database without consent).
- **nba_api and pbpstats** (wrappers of stats.nba.com and data.nba.com).
- **SportsDataverse / hoopR / hoopR-nba-data** (ESPN and NBA Stats; "Upstream provider terms apply separately").
- **WalrusQuant/sportsleader-data** (ESPN, the NBA injury report and NBA.com lineups; "No other license is granted here").
- **ramirobentes/nba_data** (NBA feeds; no licence).
- **shufinskiy/nba_data** (stats.nba.com, data.nba.com and pbpstats).
- **Kaggle nbadb** (stats.nba.com through nba_api).
- **NBA Stat (nbastat.io)**: "official NBA game feeds", entertainment-only, no "extract, aggregate".
- **Sportradar trial** (evaluation only; betting barred).
- **RotoWire site**: automated means barred; the B2B feed is by contract only.
- **Underdog**: scraping barred.
- **Lineups.com** for automation (copy and paste by hand only).

---

## 5. Questions worth sending (the owner's call; none was sent)

1. **BALLDONTLIE:**
   - Where does the NBA data come from, especially box lines, injuries and lineups?
   - Is Player Injuries historical or a current list only?
   - Does Game Player Stats carry a starter flag?
2. **SportsDataIO Discovery Lab:**
   - Which NBA endpoints does the free "last season" tier include?
   - Are DNP or inactive players present in `PlayerGame`?
   - Does a personal DFS and prediction-market research tool count as personal non-commercial use?
   - What are the paid personal package prices?
3. **Ball Exclusives:** What licence applies to the free API, and what is "BTL_DATA_PRIV"?
4. **MySportsFeeds:** What is the API licence text? What exactly is in "FREE for limited personal/private use"? Are injuries included?
5. **Sports Reference:** Does fitting private projection models on game logs fall under §5 item 11?

## Pages that did not load (nothing inferred from them)

| Page | Result |
|---|---|
| api-sports.io/sports/nba, api-sports.io/documentation/nba/v2, api-football.com/terms, the api-football.com NBA guide | 403 |
| rapidapi.com api-nba pricing | Empty render |
| kaggle.com/datasets/wyattowalsh/basketball | Title only |
| discoverylab.sportsdata.io/pricing | 404 |
| highlightly.net/terms-of-service | 404 |
| mysportsfeeds.com/terms-of-use/ | 404 (the /terms-use/ variant loaded) |
| rotowire.com/terms.php | 404 (termsandconditions.php loaded) |
| raw LICENSE of ramirobentes/nba_data | 404 |
| www.nba.com/stats/robots.txt | 404 |
| www.pbpstats.com | Title only |
