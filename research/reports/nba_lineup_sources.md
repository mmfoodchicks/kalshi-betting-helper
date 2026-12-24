# NBA starting lineups, injury designations and late scratches: what Vigil may read

2026-12-02. Research only; no code. Pages read from this cloud host 2026-12-02 22:40-22:50 UTC. Terms are quoted as
read; none of this is legal advice, and two items (sections 2.1 and 2.2) are the owner's call.

## 0. Summary

- **ESPN's game summary, which Vigil already reads, carries NO starters before the tip.** Measured below.
- **The league's own injury report is the best source in substance** (every team, a status and reason, republished
  every 15 minutes) **and nba.com's terms bar using "NBA Statistics" with any gambling activity or fantasy game.**
  Whether an injury report is "NBA Statistics" is not something the terms read here define. Default: not read
  automatically.
- **No lawful free automatic source of CONFIRMED starters was found.** Confirmed fives exist 30 minutes before the
  tip (league rule) and reach the public through nba.com, team accounts and licensed feeds.
- **Recommendation**: recalculate on ESPN's injury listing (already read) on a tighter clock near the tip, show how
  old each read is, and let the owner TYPE a confirmed scratch or starter; a licensed feed is the only route to
  automatic confirmed lineups.

## 1. What exists, and when

| Fact | When it exists | Source of the timing |
|---|---|---|
| Participation status (the injury report) | by 5 p.m. local the day before (not the second night of a back-to-back: 1 p.m. local on game day) | nba.com/players/injury-report, read today |
| Game-day report | between 11 a.m. and 1 p.m. local; between 8 and 10 a.m. for tips at 5 p.m. or earlier | the same page |
| Updates | "on a continual basis throughout the day"; the page lists a timestamped PDF every 15 minutes (`ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MMAM.pdf`); a team that has not filed reads NOT YET SUBMITTED | the same page; search snippets of the PDFs |
| Starting lineups | submitted **30 minutes before the scheduled start** (Board of Governors, September 2019; was 10 minutes); may be amended for exceptional circumstances such as a warm-up injury | SECONDARY: thescore.com, actionnetwork.com, pr.nba.com (search results) |
| A late scratch | any time up to the tip; after the 30-minute submission only by amendment | the same |

So before T-30 min every "starting lineup" anywhere is a PROJECTION; from T-30 it can be confirmed; a scratch after
that is rare and visible only on fast sources.

## 2. Sources

### 2.1 ESPN site API (`site.api.espn.com/apis/site/v2/sports/basketball/nba/...`) -- what Vigil uses

- **Used by**: `nba_matchup.fetch_statuses_read` (`/summary?event=` -> `injuries`), `nba_pbp` / `nba_matchup_data`
  (scoreboard, summary, the box's `starter` flag after the game), `pick6_ledger` (grading).
- **Injuries pre-tip: yes.** Read today 22:44 UTC, 76 minutes before the first tip: MEM @ DET listed Duren and
  Cunningham "Out" (INJURY_STATUS_OUT) dated 20:03Z and 18:05Z the same day, Reed and Huerter "Day-To-Day"; MIN @
  LAC listed Gobert Day-To-Day at 21:04Z and three Clippers updated 21:18-21:23Z. Each listing carries its own
  `date`, so staleness is readable. Only "Out" and "Day-To-Day" were seen (as `nba_projection_audit.md` found);
  doubtful / questionable / probable are unobserved.
- **Starters pre-tip: NO.** The same two summaries had `boxscore.players` empty and no `rosters` key at all (keys:
  boxscore, gameInfo, header, injuries, lastFiveGames, leaders, odds, pickcenter, predictor, ...). The `starter`
  flag Vigil reads appears with the box, i.e. at or after the tip. Not checked: whether it appears in the minutes
  between T-30 and the tip -- one read at T-20 on any night settles it and is worth doing before building.
- **Terms**: Disney's Terms of Use (disneytermsofuse.com, last updated 2024-05-24, covering ESPN) bar "access,
  monitor, copy or extract the Disney Products using a robot, spider, script, or other automated means", "data
  mining or web scraping", and "any commercial or business-related use". **robots.txt**: www.espn.com's generic
  group does not disallow `/apis/` or `/nba/`; it blocks ten named AI crawlers site-wide. site.api.espn.com's own
  robots.txt answered this host 403.
- **Standing**: an undocumented endpoint with no key and no published licence. Every ESPN read Vigil makes sits
  under those terms already; this report adds no new ESPN dependence, and whether the existing one is acceptable
  for a single-user, non-commercial app is the owner's standing call, not settled here.
- **Failure modes**: 403 from a cloud host (seen for the NFL: `nfl_live.schedule`'s cdn mirror exists for that);
  a listing lagging the team's announcement by minutes to hours; a player ruled out with no listing; schema drift.

### 2.2 The NBA's own pages

- **The injury report** (2.1's better twin: official, complete, every 15 minutes) and **nba.com/players/todays-lineups**
  (linked from the injury page as "Starting Lineups"; not read -- whether it labels expected vs confirmed is unverified).
- **Terms** (nba.com/termsofuse, last updated 2026-07-13, section 9): NBA Statistics "may only be used, displayed, or
  published for legitimate news reporting or private, non-commercial purposes", need "a prominent attribution to
  NBA.com", "may not be used in connection with any gambling activity (including legal gambling activity)", and "may
  not be used in connection with any fantasy game or other commercial product or service"; a product featuring "a
  database ... of comprehensive, regularly updated statistics" needs the Operator's consent. The terms as read do not
  mention scraping or automated access.
- **What that covers**: the clause is about "NBA Statistics". The reading made here did not retrieve that term's
  definition, so whether an injury designation or a starting five is a "statistic" is NOT established. Vigil's use
  is exactly the two named purposes (Kalshi props; DraftKings fantasy). **Default: do not read nba.com
  automatically for this feature.** If the owner wants it, the definition in section 9 is the first thing to read.
- **robots.txt** (www.nba.com): the generic group disallows `/api/*`, `/stats/events/`, `/search` and some team
  paths; `/players/` is not disallowed. Named AI agents (ClaudeBot, anthropic-ai, GPTBot, CCBot, PerplexityBot, ...)
  are disallowed everything except team `/game/*` pages. The PDFs live on `ak-static.cms.nba.com` (its robots.txt
  not read).
- **Access**: `stats.nba.com` and `cdn.nba.com` do not answer Vigil's hosts at all (`nba_pbp.py`, `nba_matchup_data.py`).

### 2.3 DraftKings

Its draftables carry a status per player and, for NBA, lineup-confirmation flags in the app. The server is answered
403 on draftables (the relay, 2026-11-28), and DraftKings' terms bar automated interaction (see
`dk_battle_royale.md` 1.4). ~~Not a source for this.~~

**Since 2026-12-24, the owner's call** ("Build starter fix", to the question of reading the mark from DraftKings'
player file): the draftables file Vigil ALREADY reads for salaries and statuses also carries game attribute 100,
"In Starting Lineup" (found by that name in the file's own attribute list), and the NBA card reads it out of that same
file -- `nba_dfs.starting_marks`, the table's Starting column. No request was added for it: the page's load and Reload,
and a saved lineup's automatic late-swap check, are the reads there already were. The terms point above is unchanged
and is the owner's to weigh; it is the same file the salaries come from. What is NOT known: how long before a tip
DraftKings sets the mark (one file, read after its games: five a club, 40 of 40 the box score's starters). The five the
owner ticks himself for a club (Confirm a club) count the same way, the newer of the two standing.

### 2.4 Licensed feeds and aggregators

RotoWire, Sportradar, SportsDataIO and similar sell projected and confirmed lineups with a licence that names
permitted uses; that is the lawful route to AUTOMATIC confirmed starters. Not priced or read here. Free aggregator
pages (lineup sites) republish under their own terms, generally barring scraping; not proposed.

### 2.5 The owner

The app and team accounts show the confirmed five at T-30 to any person. A typed entry is lawful, exact, and what
the Pick6 ledger already does.

## 3. Recommendation for late swap / injury recalculation

1. **Status**: keep ESPN's `injuries` as the automatic source (2.1), but read it on the feature's own clock near a
   lock -- every 5 minutes from T-90 to the tip for the slate's games -- rather than only at the board's 15-minute
   build. Each read is 1 request a game; a 10-game slate is ~200 requests over 90 minutes.
2. **Recalculate through the existing path**: a changed "Out" set is a new status read handed to the same engine
   (`nba_projection.for_pool` with the board's book), so teammates-out is applied once, inside it, exactly as
   now. No second injury adjustment anywhere (`claim_injury` guards it).
3. **Gate**: `nba_availability` already blocks OUT and holds doubtful / questionable / unknown / stale / unread for
   the owner's confirmation. Keep the 60-minute stale limit for display; for a swap decision inside T-30 treat a
   read older than 10 minutes as stale.
4. **Starters**: do not claim "confirmed" from any automatic source. Show Vigil's own expected five (the minutes
   model's top five by projected minutes with ESPN's last-game `starter` flags beside them) labelled PROJECTED, and
   give the owner a one-tap override per player: "confirmed starting", "confirmed out", "on a minutes limit". An
   override is stamped with its time and the owner as source, expires at the tip, and feeds step 2.
5. **Say what was missed**: every recalculated figure shows the injury read's age and whether any override is in
   force; a scratch ESPN never listed is, by construction, invisible until the owner types it.
6. **Before building**: one T-20 read of ESPN's summary to learn whether starters appear between submission and the
   tip (2.1). If they do, step 4 can show them as "ESPN lists" -- still not "confirmed".
7. **Only with the owner's decision**: the NBA's injury-report PDF (2.2) or a licensed feed (2.4).

## 4. Not verified

The definition of "NBA Statistics"; nba.com's lineups page; ESPN's summary between T-30 and the tip; ESPN's full
status vocabulary; DraftKings' current terms (403 here); any licensed feed's price or terms; whether ESPN's
listing times track the league's 15-minute reports (today's ESPN stamps fell at 18:05Z-21:23Z, consistent with
same-day updates, no more).
