# DFS research pass, December 2026: public projections, the literature, the gaps, contest selection

Written 2026-12-02. Research only: no production code, no board, no registered criterion and no registration
file is touched. Reproducible checks: `research/dfs_research_2026_12/checks.py` (reads only the committed
summaries in `research/data/dk_fields/` and the served boards on the data branch; output committed beside it as
`checks.json` and `checks.out.txt`, data-branch commit 84249e7). Web sources were read on 2026-12-02 and are listed
with their terms in section 6.

**How to read this.** Everything measured here is descriptive, on five classic Millionaires and nine showdowns,
with at most five listed top lineups a contest. Every outside claim is a hypothesis until it survives Vigil's own
held-out contests; where a source is a vendor grading itself, or a strategy column with no sample, it says so.
Nothing below is a result that changes a board. Each proposal ends in a test written before its data.

## Summary

1. **The board believes its own classic lineups are less owned than they are.** Summed over the nine players, the
   money list's REAL ownership was 165 / 196 / 200 / 276 / 191 points on the five Millionaires; by the board's own
   `field_pct` it read 107 / 138 / 132 / 257 / 148. That is 1.07-1.55x (four of five at 1.29x or more). The real
   top-five finishers on the same slates summed 146 / 174 / 198 / 240 / 160: **the board's lists were as chalky as
   or chalkier than the lineups that actually finished on top**, while its field model told it they were
   contrarian. This is the flat-field finding (`dk_mech.md` A.1) seen from the entries' side, and it is the error
   every EV, leverage and duplication figure inherits (section 3.1).
2. **A lawful ownership source exists for about $150-200 a year, and a lawful consensus-projection API for about
   $9 a month.** Both license personal, non-commercial use, both forbid redistribution (so nothing from them may
   enter this public repository), and one forbids any collection "outside the tools" it provides. The paid DFS
   sites the public's optimizers run on forbid automated capture outright; a subscriber's own hand-downloaded
   CSV is the only route (section 1).
3. **The showdown portfolio carries its own duplication.** By the board's own field (which reads real collision
   2.4x low), the 20-entry portfolio's lineups expected a mean 11-34 copies on eight of nine slates and up to
   42-145 for its most-copied entry; first place was split on 7 of 9 real showdowns (five or more ways on
   three). The portfolio objective is top-1% coverage, which does not see copies (section 3.3).
4. **Contest structure, not modelling, sets most of what an entry can get back.** With 15% rake and 40% of the
   pool on first, an average Millionaire entry that never takes first gets back 51 cents on the dollar; a
   showdown entry 64 cents (25% on first). A fair 1% chance at a Millionaire's first prize takes ~1,470 entries
   ($29,400). The $20 Millionaire did not fill on two of the four Sundays read (effective rake 13.5% and 11.25%); the
   $150-$4,444 Millionaires run 10% rake (section 4).
5. **The academic literature supports three things and is silent on most of the rest**: high-variance correlated
   lineups, a diversified portfolio (greedy construction with an overlap limit), and modelling the opponents'
   ownership. Late swap, leverage scores, salary-left rules and captain folklore have no independent evidence I
   could find; Vigil's own nine showdowns contradict two pieces of the folklore (section 2).

The ranked proposals are in section 5.

---

## 1. Public projections and projected ownership (question 1)

### 1.1 What the earlier studies leave open

`dk_mech.md` and `cl_field2.md` established: the public's duplicated builds are exact, at the cap, and near an
optimum of somebody else's projection (our optimum: 0 real copies both weeks); no FREE source (Sleeper, ESPN,
their midpoint, the Kalshi-moved line, DraftKings' FPPG, the price list) finds more than 0-1 of the public's 20
most-copied builds in its optimizer's top 200; and the served field's per-player ownership is half as
concentrated as the public's. Two different inputs are missing, and they are not the same product:

- a **projection set the public's optimizers run on** (to name the builds: the owner's criteria 1 and 2), and
- a **projected ownership** (to fix the marginals: field strength, concentration, the top-40 error).

One more clue from Vigil's own data narrows the first: in showdown, single-entry entrants are the MOST duplicated
(a mean 34-95 copies of their lineup) and 150-max entrants the least (`dk_mech.md` A.2); in classic, exact $0
left rises with copies. The copies come from people who build one lineup, which points at free optimizers and
published "optimal lineup" content before it points at the paid multi-entry tools. That is an inference, not a
measurement.

### 1.2 The sources

Robots files were fetched on 2026-12-02 with a generic client; "terms" is what the cited page says, quoted where
short. A row that says "not read" means the page refused the fetch (HTTP 403) and was left alone.

| Source | What it has before lock | Price | Automated capture | Storage / display | Notes |
|---|---|---|---|---|---|
| **FantasyPros API** [S1][S2] | consensus weekly projections (NFL), rankings, injuries; no DFS ownership listed | Free tier = sample data, non-production; Premium $8.99/mo (or with HOF) | **Yes, with an API key**: "one API call per second and up to 100 API calls per day" (2020 terms), caching asked for | "personal, non-commercial purposes only"; historical player statistics and image URLs must be deleted; attribution if anything based on it is published; non-compete; redistribution only on the Commercial plan | The only consensus projection found with an API a single user may license. Its website robots disallows /api/, /ajax/, /json/ (the site, not the API host) and signals "ai-train=no" |
| **FantasyTeamAdvice (FTA)** [S3]-[S6] | projected ownership for every DraftKings slate, showdown captain and flex apart; projections; free view = the top few players a position | $39.99/mo, $149.99/yr; **$199.99/yr adds "full historical DFS ownership ... back to 2020, DraftKings and FanDuel, as CSV"** | Only through its own tools: collection "outside the tools FTA provides" is barred (scraping and crawling named). It offers CSV exports, an AI connector tied to one account, and an Enterprise API (price unpublished; "numbers must stay inside your own product") | "for your own lawful, personal, non-commercial use"; no selling, publishing or redistributing "FTA Data", including in spreadsheets, APIs or feeds; exports are FTA Data | Self-graded accuracy, below. Robots allows the site with a 6 s crawl delay. The accuracy page carried text addressed to automated readers; it was treated as page content and ignored |
| **Daily Fantasy Fuel** [S7][S8] | DraftKings projected points, value, an ownership column (blank in the public view); "Download CSV" | free account for the full table | Terms silent on automation; robots disallows only /lineup/ | "research & entertainment purposes only"; nothing on reuse | A free optimizer's projection: a candidate for "what single-entry players run" |
| **Stokastic** [S9]-[S11] | projections, ownership, sims; showdown slates | NFL Core $549.95 a season (vendor page) | robots disallows /api/; CSV downloads are a member feature; terms not found | not read | free page showed nothing to a fetch |
| **Establish The Run** [S12][S13] | projections and projected ownership "large, medium, small field"; showdown projections | $259.99-$299.99 a season (vendor pages) | **No**: terms bar "copying, distributing, or sharing any part of the Service ... by any automated or non-automated 'scraping'" (search-result excerpt; the terms page refused the fetch) | not read | The board's stack rates already cite its Milly Maker record |
| **RotoGrinders** [S14] | projections, ownership, LineupHQ | not checked | **No** by default: "unauthorized spidering, 'scraping,' data mining"; robots disallows /api/ and `.csv` | not read | |
| **SaberSim** [S15] | its own projections and ownership; contest sims | Ultimate plan for sims; price not found | not checked | not read | Builds opponent fields "using ownership projections for 13 different contest types" and four stakes buckets |
| **SportsDataIO** [S16] | projections with real-time updates; ownership endpoints listed on a third-party mirror of its docs, not on its own product page | unpublished; free trial | API (keyed) | terms linked, not read | commercial data vendor; a quote is the next step |
| **FTN** [S17] | "game and player projections ... ownership projections" by API (search-result excerpt) | cheapest listed tier $599 (CSV, stats only) | API | not read (403) | FTN charting is already used, with credit |
| **ESPN start/roster %, Sleeper, Kalshi props, DraftKings FPPG** | already captured (`dfs_field_capture.py`, `nfl_props_log`) | free | as today | as today | F1c is built from these; awaiting read 2 of 2 on 12-06 |
| **DraftKings** | no ownership before lock | | **See 1.5** | | answered 403 to the robots fetch; nothing further tried |

### 1.3 Does a vendor's ownership beat the board's?

Unknown, and the vendor's own figure cannot settle it. FTA grades itself at **1.4 points** mean absolute error on
DraftKings classic slates (6,144 graded players since 2026-11-07), **3.3** on showdown FLEX and **1.8** on
showdown captain [S3]. Vigil's figures are over the real 40 most-owned players only: `field_pct` read 8.28, 6.39,
7.23, 4.86 and 7.62 on the five Millionaires (`checks.py`; F1c 5.05-5.91 in development and 5.72 on read 1).
The two are **not comparable**: an all-player average is dominated by players near 0%, and FTA's own page lists
its worst misses on the last graded slate as 11.0% projected against 34.2% real, 24.8 against 40.4 and 57.8
against 47.0, i.e. chalk errors of 10-23 points, the same size as ours. A like-for-like comparison needs their
projection and ours on the same top 40, on contests neither was tuned on (proposal P1).

### 1.4 How early before lock are they stable?

No source publishes a stability measurement. What they say: FTA posts main-slate ownership Monday or Tuesday,
says it "changes most in the two days before kickoff" and should be re-read Saturday night and Sunday morning
[S4]; Daily Fantasy Fuel first updates Wednesday morning and adjusts for injuries Sunday morning [S7]; SaberSim
tells users to rebuild when news breaks near lock [S15]. Inactives post 90 minutes before each kickoff, and the
board's scheduled build runs 85-40 minutes before lock for that reason. The honest answer is that stability has to
be measured by capturing the same source at fixed offsets (T-48 h, T-24 h, T-3 h, T-60 min, T-15 min) and
scoring each against the real field; P1 and P4 include that.

### 1.5 A terms question the owner should see

A third-party tracker of DraftKings' Terms of Use [S18] records, in the version it captured on 2026-09-13, a
prohibition on "using automated means (including but not limited to scripts and third-party tools) to interact
with the Website", with creating and editing lineups among its examples and no listed exception. I could not read
the terms on DraftKings' own site (it answered 403 and I stopped there), so this is second-hand. It matters in
two ways: (a) any late-swap or entry workflow must stay the owner's own hands or DraftKings' own upload tool,
never a script; (b) Vigil's existing reads of the lobby, draftables and contest details (and the PC relay added
on 2026-11-28 after the server was refused) are automated reads of DraftKings' API. I changed nothing; whether
those reads are within the terms is the owner's call, and it deserves a look at the current text.

### 1.6 Which source would best explain the public's chalk

Ranked by what Vigil's own evidence says, cost and lawfulness:

1. **A projected-ownership feed read by its own export (FTA)** for the marginals. It answers the larger payout
   error directly, is the cheapest paid item, and its historical CSV (2020 on) would turn a five-contest
   development set into several seasons for an ownership model of our own. Risk: personal-use licence, nothing
   may be committed, and its chalk misses may be as large as ours.
2. **A free optimizer's projection (Daily Fantasy Fuel) and a consensus (FantasyPros API)** for the builds. They
   are the cheapest test of "single-entry players run a free tool". Risk: FantasyPros' consensus is a
   season-long-style projection, not a DFS one; the midpoint of Sleeper and ESPN already failed to name the builds.
3. **One paid DFS projection set by hand-dropped CSV** (the owner's subscription, his download, his PC), the
   input `cl_field2.md` already called "the single input most likely to pass criteria 1 and 2". Which one is
   unknowable from here; the most-copied builds are the test.

---

## 2. The literature and expert practice (question 2)

### 2.1 Peer-reviewed and preprint work

| Work | What it shows | What it does not | Bearing on Vigil |
|---|---|---|---|
| Hunter, Vielma, Zaman, "Picking Winners in Daily Fantasy Sports Using Integer Programming" (arXiv 1604.01455, v3 2019) [A1] | Objective: the probability at least one of k entries exceeds a threshold; it is submodular, so greedy construction has a (1 - 1/e) guarantee. Entries should have high mean AND high variance (stacking) and low correlation with each other (an overlap cap). Best overlap cap depended on slate size: 7 shared players on nights under four games, 4 on nights over nine. 38 DraftKings hockey contests, up to 200 lineups; with ONE lineup the median profit was -100%; profit came from a few outlier contests; creation order barely predicted performance (Spearman 0.09) | No model of opponents or ownership at all; hockey (9 skaters), 2015; point predictions with R^2 0.01-0.24; results "dominated by outliers" | Supports the greedy portfolio (`greedy_cover`) and an overlap cap as a real lever; says the overlap cap should loosen on small slates, which the showdown portfolio (max overlap 5 of 6 observed) already does. Does not support any ownership claim |
| Haugh and Singal, "How to Play Fantasy Sports Strategically (and Win)", Management Science 67(1), 2021 [A2][A3] | Opponents modelled explicitly: each position's ownership is a Dirichlet whose parameters are a regression on player features, opponents' lineups drawn as Dirichlet-multinomial with a stacking copula; the payoff structure modelled exactly; mean-variance against a stochastic benchmark (the r-th order statistic of the field); greedy portfolio justified by submodularity and by exact optimality in a parimutuel special case. FanDuel 2017 NFL, 50 entries and $50 a week: the opponent-aware portfolio beat a Hunter-style benchmark, "ROI of over 350% in just 17 weeks" with "a very high variance" (their words on the slides). Also estimates the value of knowing ownership in advance and of colluding (expected P&L +13% to +44% for 2-5 colluding accounts, with their own caveat that the real value is "likely much smaller") | One season, one site, $850 staked a strategy: the realised result is one draw. Duplication and ties are not modelled; "heuristics for re-optimizing portfolios in event of late-breaking news" is listed as future work | The strongest outside support for what Vigil already does (simulate the field, pay the real table, greedy cover) and for P1: the opponent model is the part they found worth building, and its input is a regression of ownership on features. Their list of open problems matches ours: late news, strategic opponents |
| Bergman, Cardonha, Imbrogno, Lozano, "Optimizing the Expected Maximum of Two Linear Functions Defined on a Multivariate Gaussian Distribution", INFORMS J. Computing, 2023 (arXiv 2112.07002) [A4] | Exact optimization of the expected maximum of TWO correlated entries; NP-hard even unconstrained; reports entries with positive returns on 2018-19 NFL | Two entries; Gaussian scores | Says the two-entry problem is already hard: a 20-entry cover cannot be exact, and greedy is the defensible choice |
| Miller and Singer (McKinsey), "For daily fantasy-sports operators, the curse of too much skill", 2015 [A5] | First half of the 2015 MLB season: 1.3% of players took 91% of profits (reported in secondary coverage: the top 1% paid 40% of entry fees) | Baseball, 2015, publicly scraped data; the article itself would not load (503), figures are from secondary reports | The base rate: most of the money goes to high-volume players. A 20-entry player is not in that class |

I could not find a peer-reviewed or preprint study of DFS **duplication**, **late swap**, **showdown/captain
formats**, or **ownership-projection accuracy**. Vigil's `dk_mech.md` is, as far as this search went, more
detailed on duplication than anything published.

### 2.2 Practitioner claims, each marked evidence or folklore, with Vigil's own reading beside it

| Claim | Source and its sample | Status | Vigil's contests |
|---|---|---|---|
| Stack the quarterback with a catcher | every source; Milly winners 2021: a QB + one catcher with no bring-back was the most common primary stack, 27.8% of 18 winners [P1] | **Evidence, mechanism clear** (correlated scores raise variance; Hunter et al.) | Real top-five distinct lineups: a naked QB in 4 of 23; the public 13-17%; the board's lists 0% by rule. The public's stacking rises with entry count (naked QB 21-24% of single entries, 5-8% of 150-max: `cl_field2.md` 4) |
| A bring-back is the standard build | "the most common starting point", but only 22.2% of a season's winners used QB + catcher + bring-back [P1] | **Folklore as a rule**; mixed in the data | Public 32-44% (Thanksgiving 69%); real top-five 20 / 60 / 80 / 0 / 40%; the board's money list 2.5 / 2.5 / 42.5 / 75 / 0%. n too small to say more |
| Leave salary on the table to avoid duplicates (showdown) | ETR 2020 season: lineups at or under $49,500 averaged ~4.9 duplicates, above it ~23.7 (search-result excerpt; page refused the fetch) [P2]; "duplicates rose significantly above $49,600" (no sample given) [P3] | **Evidence that salary predicts duplication; not that leaving salary pays** | Agrees on duplication: $0 left is 19-43% of 101+-copy builds against 0.1-2.5% of unique ones (`dk_mech.md`). And the nine real winners used $48,400 at the median; four used $46,900 or less. The board's portfolio used $49,070-49,870, more than the field's mean ($48,126-49,339) on all nine, by $210-1,320 |
| Multiply ownership, don't add it, to predict duplicates | ETR 2020: the product of roster-spot ownership correlated more strongly with duplicates than the sum [P2] | **Plausible, one vendor's season** | Untested here; P2 would test it with real copies |
| Winning captains are low-owned | "only two winning captains above 20% rostered", average 11% (Thursday games, one season, year unstated) [P3] | **Folklore-grade sample** | Not what nine games show: winning captain's captain-ownership 12.7, 13.2, 28.3, 22.8, 32.9, 16.7, 1.2, 2.8, 12.2 (median 13.2; three above 20%). Two were true longshots |
| Ignore kicker and defense at captain | "we can largely ignore DST/K in our captain spot" [P4]; a defense the optimal captain in 2 Thursday games over 2019-20 [P3] | **Roughly right on frequency, wrong as a rule** | One of nine winners captained a defense (DEN @ PIT, 1.15% owned). The field puts 3-8% of captains on K/DST. Already a registered house-rule test |
| Kickers are underpriced flex pieces | [P4] | **Consistent with Vigil's descriptive read** | `sd_kickers.md`: kicker in the real best lineup on 5 of 9, sim ~56%; real winners' top five held a kicker on 5 of 9 slates here; the portfolios 50-85% |
| 5-1 "onslaught" builds | columns | **No sample found** | Public 14-22% (38% on one lopsided game); at least 2 of 9 winners; the board's win list 33-97% (it is the list that chases uniqueness) |
| Late swap is an edge because most of the field never re-opens a lineup | vendor columns [P5]; one FantasyPros piece | **Folklore: no measurement found anywhere** | Not measurable from summaries; P4 measures it |
| Contest selection: lower rake at higher stakes; single-entry and 3-max softer | [P6] (2022: single-entry 11-17%, 3-max under 14%, "some push 18+%"); a 2025 column: single-entry 12% and 16%, 3-max 8.5% (search-result excerpt) | **Rake is arithmetic (evidence); "softer" is folklore** | Section 4: 15% at $15-25, 15.9% at $5, 10% at $150-$4,444, straight from DraftKings' own contest details |
| Sims that model the field beat projection optimizers | every sim vendor [S15] | **No independent evidence**; Haugh-Singal is the closest, one season | `dfs_format_validation.md`: the money list's first lineup beat the projection optimum by +4.0 +/- 3.2 points of "% of best" on 17 showdowns, inside noise elsewhere |

---

## 3. Gaps: what strong players and tools do that the builder does not (question 3)

Each row is checked against the committed summaries and served boards where they allow it (`checks.py`).

### 3.1 Ownership leverage targets: the board cannot compute leverage it can trust

Strong tools rank a lineup by its ownership (a sum, a product, or a "leverage" score against the optimal rate).
The board has the pieces (`opt_pct` beside `field_pct`), but its `field_pct` is the flat field. The check, on the
five Millionaires, each list's nine-player ownership sum in percentage points:

| list (40 lineups; portfolio 20) | REAL ownership sum, weeks 6 / 10 / 11 / Thanksgiving / 12 | as the board believed | real / believed |
|---|---|---|---|
| top_money | 165 / 196 / 200 / 276 / 191 | 107 / 138 / 132 / 257 / 148 | 1.55 / 1.42 / 1.51 / 1.07 / 1.29 |
| top_top1 | 159 / 197 / 207 / 269 / 184 | 103 / 137 / 132 / 251 / 144 | 1.54 / 1.44 / 1.58 / 1.07 / 1.27 |
| top_ev | 149 / 189 / 194 / 261 / 180 | 91 / 129 / 127 / 246 / 137 | 1.65 / 1.47 / 1.53 / 1.06 / 1.31 |
| top_win | 144 / 182 / 188 / 261 / 179 | 88 / 124 / 125 / 246 / 136 | 1.65 / 1.46 / 1.51 / 1.06 / 1.32 |
| portfolio | 135 / 165 / 167 / 253 / 179 | 100 / 125 / 121 / 241 / 136 | 1.34 / 1.31 / 1.38 / 1.05 / 1.31 |
| the real top-five distinct lineups | 146 / 174 / 198 / 240 / 160 | 80 / 91 / 120 / 217 / 117 | |

Caveats: the summaries list only the 40 most-owned players (the smallest listed figure is 6.6-7.6%), so a player
outside them is given half the smallest listed figure, a guess that can be wrong by at most 3.3-3.8 points a slot
either way. On the four Sunday slates that is 36-112 of a list's slots (0.9-2.8 a lineup, so at most about 10
points on a sum near 190: the smallest ratio it could leave is about 1.2); on Thanksgiving 1-3 slots. The
three-game Thanksgiving slate is concentrated by construction, which is why it reads 1.06; week 6 was built on an
earlier engine. With those said: on four of five slates the board's entries were 30-65% more owned than it
thought, and they were not less owned than the lineups that finished in the real top five. **A leverage target
built on today's `field_pct` would steer toward lineups that only look contrarian.** This is why the ownership
input (P1) ranks first: every downstream lever needs it.

### 3.2 Salary left on the table: no gap in our entries; the gap is the field model (known)

| | weeks 6 / 10 / 11 / Thanksgiving / 12 |
|---|---|
| real field, mean salary | $49,879 / 49,868 / 49,874 / 49,783 / 49,840 |
| real field at exactly $50,000 | 49.6 / 47.5 / 48.5 / 37.0 / 44.3% |
| the board's FIELD MODEL, mean salary | $49,110 / 49,305 / 49,274 / 49,109 / 48,922 |
| the board's money list, mean salary | $49,915 / 49,912 / 49,910 / 49,805 / 49,885 |
| real top-five distinct, mean salary | $49,960 / 49,920 / 49,900 / 49,533 / 49,840 |

The classic entries spend like the public and like the winners. The field model is $560-920 short (`cl_slot.md`
fixed it on a held-out week and is still not joined to the optimizer field: an existing, already-validated lever).
In showdown the picture is reversed and is section 3.3.

### 3.3 Duplication awareness in the portfolio (showdown)

| | DAL@GB | WAS@SF | IND@HOU | CIN@WAS | KC@BUF | GB@LAR | DEN@PIT | LV@CLE | CAR@TB |
|---|---|---|---|---|---|---|---|---|---|
| real first place tied (5 = five or more) | 2 | 5 | 5 | 1 | 3 | 2 | 1 | 2 | 5 |
| real winner's salary | 48,400 | 49,400 | 50,000 | 48,500 | 46,900 | 43,800 | 43,300 | 44,800 | 50,000 |
| real field, mean salary | 49,266 | 49,243 | 48,880 | 49,339 | 49,216 | 48,912 | 48,201 | 48,126 | 49,002 |
| board 20-entry portfolio, mean salary | 49,870 | 49,825 | 49,755 | 49,835 | 49,430 | 49,670 | 49,070 | 49,445 | 49,785 |
| portfolio, mean expected copies (board's field) | 14.4 | 33.6 | 17.1 | 0.3 | 15.0 | 11.2 | 27.0 | 14.7 | 28.1 |
| portfolio, most-copied entry's expected copies | 58 | 145 | 65 | 1.1 | 75 | 72 | 110 | 42 | 97 |
| board win list (60), mean expected copies | 0.27 | 0.46 | 0.26 | 0.07 | 0.40 | 0.17 | 0.27 | 0.10 | 0.17 |

- The portfolio spends $210-1,320 more than the field's mean on every slate and holds entries the board itself
  expects 42-145 other people to enter. The board's field reads real collision 2.4x low (`sd_dup.md`), and it
  under-counts exactly the most-copied builds (`dk_mech.md` C.1: an eighth of their real copies), so the true
  figures are probably higher. I cannot check the real copies of the board's own lineups: the summaries keep only
  the public's 20 most-copied builds. That count is the missing measurement (P2).
- Why it matters only at the top: DraftKings splits the tied positions' prizes, so copies barely move a min-cash
  and divide a first place. First is 22.5-33% of a showdown pool.
- The win list is the opposite extreme (0.1-0.5 copies, down to $42,680 a lineup and 97% 5-1 builds on one
  slate), and `dfs_format_validation.md` has its first lineup 14 points of "% of best" under a plain projection
  optimum. Neither list is a duplication-aware portfolio; the gap is the middle.

### 3.4 Lineups the builder cannot enter

- **A tight end at FLEX (classic).** `dfs_tourney._CL_FINALS` ends every lineup with one tight end; 0 of the 900
  list lineups read here holds two. The public plays a tight end at FLEX in 15-23% of entries (`dk_mech.md`),
  and 5 of the 23 real top-five distinct lineups did (three in week 6, two in week 11, none in the other three
  contests). Two slates of five is not a rate; it is a reason to add the rule to the registered house-rule
  family rather than leave it unexamined.
- **Showdown winners.** The real winning lineup was buildable from the board's own pool and rules on 4 of 9
  slates (all six players present and enterable, captain not K/DST). The misses: two winners with a player not on
  the board at all (WAS @ SF, IND @ HOU), two with a field-only player the depth gate kept out of our entries
  (Croskey-Merritt, Mitchell Evans), one defense captain. `dfs_eligibility.md` and its two registrations already
  own these questions; the count is here because it is the same picture from the committed summaries.

### 3.5 Late swap

DraftKings' classic contests lock each player at his own kickoff. The board is built once, 85-40 minutes before
the slate's FIRST kickoff; the late window's inactives (4:05 and 4:25 PM ET games) post about two and a half
hours after that. Nothing in the app revisits an entered lineup. No source measures what this costs (2.2), and
the summaries cannot (they hold no entry-level timeline). What is certain is the mechanism: a late scratch in an
entered lineup is a zero unless swapped, and a replacement at 4 PM is chosen knowing the early games' scores.
P4 measures first and builds second. Any swap is the owner's own action (1.5).

### 3.6 One field for every contest of a slate

A classic board prices every contest on its slate against the same sampled field: the $20 Millionaire and the
$555 or $4,444 one differ only in payout table and size. SaberSim documents separate opponent fields by stakes
bucket [S15]. On all 11 slates where the board priced a contest at $25 or less beside a higher-stakes one, its EV
list read a higher simulated ROI in the cheaper contest; that is the payout table and field size speaking, since
the field's skill cannot differ. It is a real gap, and it cannot be closed without a standings export from a
high-stakes contest, which the owner has no reason to have. Recorded, not proposed.

### 3.7 Already covered elsewhere, not repeated

Correlation stacks (the engine deals whole games; the stack rule and the picker's QB + N rule exist), exposure
caps and overlap caps (`dfs_portfolio.py`), the lineup evaluator, the worlds counts (`cl_worlds.md`), the field
mixtures (`dk_mech.md`, failed), slot allocation (`cl_slot.md`, passed, not joined), kickers (`sd_kickers.md`).

---

## 4. Contest selection (question 4)

All from DraftKings' own contest details as the summaries and boards stored them (`checks.py`, section 1).

| contest type (n) | fee | field | rake as filled | first place, share of pool | paid | 150-max entrants' share of entries | entries in a duplicated lineup | first split |
|---|---|---|---|---|---|---|---|---|
| Sunday $2.5-2.75M Millionaire (4) | $20 | 141k-159k | 15.0, 15.0, **13.5, 11.25** | 36-40% | 21-24% | 16-19% | 8-17% | 1 of 4 |
| Thanksgiving Millionaire (1) | $5 | 594,530 | 15.9% | 40% | 21% | 28% | 63% (three games) | 1 of 1 |
| $800K-$1.5M showdown (9) | $15-25 | 38k-87k | 15.0 (one 14.25) | 22.5-33% | 21-22% | 25-32% | 88-93% | 7 of 9 |
| higher-stakes Millionaires the boards priced (16, sizes at full) | $150-$4,444 | 634-16,666 | 9.98-10.0 at full | 20-44% | 19-24% | not exported | not exported | - |

**The arithmetic an entry lives under** (no model): an entry that never takes first place can get back at most
(1 - rake) x (1 - first's share) of what the average entry pays in.

| | average entry's return below first | to break even without first, be this many times the average entry below first | entries for a fair 1% chance at first |
|---|---|---|---|
| $20 Millionaire, full | 0.510 | 1.96x | 1,471 ($29,412) |
| $20 Millionaire, week 12 (95.8% filled) | 0.532 | 1.88x | 1,409 ($28,171) |
| $5 Thanksgiving Millionaire | 0.505 | 1.98x | 5,945 ($29,726) |
| showdown, 25% to first (6) | 0.637 | 1.57x | 376-784 ($9,400-14,100) |
| showdown, 22.5% to first (2) | 0.659 | 1.52x | 654 ($13,072) |
| showdown, 33% to first (WAS @ SF) | 0.572 | 1.75x | 875 ($17,493) |

What follows, in order of how sure it is:

1. **Overlay is the one certain edge on the table, and it happened on two of the four Sundays read.** The week-6 and
   week-12 Millionaires closed 1.8% and 4.2% short; the guaranteed pool made the effective rake 13.5% and 11.25%.
   The board already stores `entered` beside `max_entries` at build time (116,023 of 147,058 thirty-nine minutes
   before week 12's lock). A fill forecast from that reading is cheap (P3).
2. **For a 20-entry player the Millionaire's first prize is not part of any season he will live through**: 360
   entries a season is a 0.24% fair share of first, so realised results are the below-first game, where the
   Millionaire returns 51 cents and a showdown 64. The showdown's flatter table is worth 13 cents on the dollar
   of average return before any skill, against the same 15% rake (one showdown here paid 33% to first and
   returns 57 cents: read the table, not the format).
3. **But the showdown field is the more professional one by the only measure exported**: 150-max entrants hold
   25-32% of showdown entries (25-28% on the four games through 11-24, 30-32% on the five since, on smaller
   fields) against 16-19% of the Sunday Millionaire. And first is split on 7 of 9. Whether the flatter table or
   the tougher field dominates is exactly what Vigil's record cannot yet say: seven contests with a real finish
   (`dfs_format_validation.md`), week 12's lists cashing 35 of 40 in the Millionaire and losing both showdowns.
4. **The 10%-rake Millionaires** save five points of rake, at 7-220 times the entry fee and against a field the
   board cannot model (3.6). Not a recommendation without a field.
5. **Where the board's own figures are most trustworthy**: showdown (collision 2.4x low, top-20 figures held on
   fresh games: `sd_worlds`), not classic (340-520x low, tails read 2-4x high in sample). An edge the board can
   measure is worth more than one it cannot.
6. Small-field single-entry and 3-max contests: third-party columns put their rake anywhere from 8.5% to 17%
   [P6], no standings from one have ever been exported, and the board has never been judged on one. The cheapest
   way to learn is for the owner to export one.

No contest type can be ranked by MEASURED edge: no edge is established. The ranking above is structure.

---

## 5. Proposals, ranked by expected payout gain, cost and lawfulness

"Gain" is a judgement with its evidence named; none is a measured dollar figure. Each test is a sketch to be
written out, hashed and committed before its first contest, in the house style.

### P1. A projected-ownership source as the field's steering target (and its history as a development set)

- **Build / capture.** The owner subscribes to one projected-ownership product whose licence allows personal use
  and whose own export is the collection route (section 1.2: FTA at $149.99-199.99 a year is the one found; its
  Enterprise API is the alternative if a program must read it). He drops the pre-lock export into a gitignored
  folder on the PC (the `pc-standings/` pattern); intake freezes it with the props log, never commits it, and the
  board stamps a third ownership column beside `field_pct` and `casual_pct`, read by nothing. With the historical
  CSV, fit an ownership regression of our own on salary, projection, position and price rank (the Haugh-Singal
  form) on 2020-2025 and keep 2026 as its test.
- **Expected gain and evidence.** The largest known error: the field 15-29 real points weak on two development
  weeks, per-player concentration half the public's, and the board's own lists 30-65% more owned than it believed
  on four of five Millionaires (3.1). Every EV, leverage and copies figure inherits it. The vendor's accuracy is
  self-graded and not comparable (1.3), so the gain is unknown until tested; F1c (free inputs) already closed the
  concentration and 1.95 points of top-40 error on read 1.
- **Cost.** $150-200 a year; about a day for intake and the stamp; the regression a second day.
- **Terms.** Personal, non-commercial; no redistribution: **no row of it, and no per-player figure derived from
  it, enters this public repository** (custody as for the PFR/NGS-derived files). The owner should read the
  current terms and, since Vigil's use is wagering for himself, decide whether "personal" covers it.
- **Test sketch.** Data: the vendor's ownership as exported at T-60 min or earlier, the served board, the owner's
  final standings summary. Contests: the first four Sunday main-slate Millionaires and the first six $1M-class
  showdowns locking after registration, none before; each read once. **Single primary criterion (classic):
  the real-top-40 ownership MAE of the sampler steered onto the vendor's ownership is at least 0.5 points lower
  than F1c's on the same contest, on at least three of four, and lower on the pooled mean.** Secondary, reported
  only: field strength gap, sum of squared ownership, the owner's five criteria, showdown captain and flex MAE
  against the served field. Read rule: one script, clean tree, refuses a second run; a contest whose export was
  taken after T-60 min is out, not replaced. A pass changes nothing by itself: it earns a registered board test.

### P2. Count the real copies of the board's own lineups, then a duplication-aware showdown portfolio

- **Build / capture.** Step 1 (measurement, no model): `dk_standings.summarize` already holds every lineup's
  count in memory; add to the summary the real copies of each lineup on the matching board's lists and portfolio
  (a count per lineup, no entrant). Backfill from the exports on the PC. Step 2, only if step 1 shows the board's
  `expected_copies` is miscalibrated: a calibrated copies estimate (salary left and the product of ownership are
  the two published predictors, 2.2) and a portfolio variant that pays the top places divided by expected holders.
- **Expected gain and evidence.** The portfolio expects 11-34 copies a lineup on eight of nine slates by a field
  that reads collision 2.4x low; first was split on 7 of 9; first is 22.5-33% of the pool (3.3). The gain is
  confined to the top places and is unmeasured; step 1 costs almost nothing and says whether there is anything
  to fix.
- **Cost.** Step 1: hours. Step 2: days, plus a registration.
- **Terms.** None new (the owner's own exports; counts only, as now).
- **Test sketch.** Step 1 is descriptive: real copies / expected copies for every board-listed lineup, by list.
  Step 2: data, the twelve captured slates of the eligibility and house-rule registrations plus their real
  standings. **Single primary criterion: over the showdowns locking after registration (at least eight), the
  median over slates of [real copies of the variant portfolio's entries / real copies of the production
  portfolio's entries] is at most 0.5, while the variant's mean real points per entry is not lower by more than
  one standard error over slates.** Real points and real copies are both facts; no simulated dollar enters the
  criterion. Read once after the eighth slate.

### P3. A contest card: effective rake at the expected fill, first place's share, the below-first return

- **Build / capture.** For every contest on a slate the board prices: rake at full and at the current `entered`,
  a fill forecast from readings the board already takes at each build, first's share of the pool, the
  below-first return, entries for a 1% chance at first, the share of the last comparable field held by 150-max
  entrants. A display, not a model.
- **Expected gain and evidence.** Arithmetic (section 4): 1.5-3.75 points of rake on the two Sundays of four the
  Millionaire closed short; 13 cents on the dollar of average return between a Millionaire and a showdown table.
  These are as large as any model edge the record could show in a season, and they are certain.
- **Cost.** A day. No new data.
- **Terms.** None new (figures DraftKings publishes on each contest; see 1.5 for the standing question).
- **Test sketch.** The card is arithmetic and needs no test. Its one forecast does: **primary criterion, the
  fill forecast made at the scheduled pre-lock build is within 2 percentage points of the final fill on at least
  8 of the next 10 Sunday Millionaires and $1M showdowns**; until then the card shows the reading, not a forecast.

### P4. Late swap: measure the exposure, then a swap sheet

- **Build / capture.** Step 1: at each Sunday's late kickoff window, log (read-only) the status of every player
  in the lineups the board listed at lock, and after the games his real points; count listed lineups holding a
  late-window player who was ruled out after the board was built. Step 2, if the count is not negligible: a
  sheet at about 3:30 PM ET that, for each entered lineup, lists the legal same-slot replacements among unlocked
  players and their projection, for the owner to apply by hand.
- **Expected gain and evidence.** Mechanism certain, size unknown: no measurement exists anywhere (2.2). The
  expected case is a small number of dead roster spots a season, each worth most of a lineup.
- **Cost.** Step 1 half a day; step 2 two to three days.
- **Terms.** The swap itself is the owner's own action; no script touches DraftKings (1.5).
- **Test sketch.** Step 1 descriptive over the rest of the season. Step 2: data, weeks after registration with at
  least one late-window scratch in a listed lineup. **Single primary criterion: over those lineups, the real
  points of the sheet's swap minus the unswapped lineup, paired, is positive by 2 standard errors clustered by
  week, with at least 15 affected lineups over at least 5 weeks.** Read once at season's end; too few events is
  "not established", not a failure.

### P5. A public projection set, to name the public's builds

- **Build / capture.** Three candidates in rising cost: Daily Fantasy Fuel's free CSV, the FantasyPros API on a
  personal key ($8.99 a month), one paid DFS projection set by the owner's hand-dropped CSV. Each frozen before
  lock beside the props log, gitignored, stamped on the board, read by nothing.
- **Expected gain and evidence.** The duplicated builds sit near another projection's optimum; no free source so
  far finds more than 0-1 of the 20 (`cl_field2.md` 3). Naming the builds is what criteria 1 and 2 need, and it
  is what would make a classic copies estimate possible at all. The gain is on first-place EV only, and classic
  duplication is rare per lineup (8-17% of entries duplicated), which is why this ranks below P1.
- **Cost.** $0-9 a month plus a subscription if the owner chooses one; a day for intake.
- **Terms.** FantasyPros: API key, personal non-commercial, attribution if published, 100 calls a day in the
  2020 text. Daily Fantasy Fuel: terms silent on automation, so ask or download by hand. Paid sites: hand
  download only. Nothing committed.
- **Test sketch.** Data: each source frozen before lock, the owner's standings summaries (`most_copied`).
  Contests: the first four Sunday Millionaires after registration. **Single primary criterion (the owner's
  criterion 1, unchanged): at least 10 of the public's 20 most-copied builds are among the 200 most frequent
  lineups of a 10,000-draw sigma-0.25 exact optimizer on the source, on at least two of four contests.** One
  source is named primary in advance; the others are reported under Holm. Read once each.

### P6. Add "a tight end at FLEX" to the registered house-rule family (classic)

- **Build / capture.** One more rule lifted alone, in the form of `research/data/dfs_house_rules/prereg.json`
  but as a NEW registration for classic (the existing file is showdown and is not edited).
- **Expected gain and evidence.** 5 of 23 real top-five distinct lineups, on two of five slates; the public
  15-23%; the board 0 by construction (3.4). Thin, cheap, and it is a construction the board cannot currently
  judge at all.
- **Cost.** A day, plus build time per slate.
- **Terms.** None.
- **Test sketch.** As the house-rule registration: the optimizer's own 20 entries with and without the rule on
  independent worlds, standard errors over slates. **Single primary criterion: the entries' top-1% rate with the
  rule lifted exceeds production's by 2 standard errors over the first eight Sunday main slates captured after
  registration.** Its own family, never pooled with the showdown rules.

### Not proposed

- A stakes-specific field (3.6): no data exists to fit one.
- Joining slot allocation v1 to the optimizer field: already identified as its own test in the working agreement; nothing
  new here except that 3.2 shows the field model's salary gap is still $560-920.
- A kicker cap, a captain-ownership rule, a salary-left rule: each is folklore or a nine-slate reading (2.2);
  the registered house-rule and eligibility tests already hold the questions that are testable.
- Any automated read of a paid site, or of DraftKings beyond what exists.

---

## 6. Sources (read 2026-12-02)

Academic.
- [A1] Hunter, Vielma, Zaman, "Picking Winners in Daily Fantasy Sports Using Integer Programming", arXiv
  1604.01455 (v3, 2019): https://arxiv.org/abs/1604.01455 (full text read at https://ar5iv.arxiv.org/html/1604.01455,
  first 100,000 characters).
- [A2] Haugh, Singal, "How to Play Fantasy Sports Strategically (and Win)", Management Science 67(1):72-92, 2021:
  https://pubsonline.informs.org/doi/10.1287/mnsc.2019.3528 ; SSRN https://papers.ssrn.com/abstract=3393127 (both
  refused the fetch; the paper itself was NOT read).
- [A3] Haugh's slides of the same work (Columbia-Bloomberg workshop, 17 May 2019), read in full; every Haugh-Singal
  figure above is from these slides:
  https://cfe.columbia.edu/sites/default/files/content/slides/How%20to%20Play%20Fantasy%20Sports%20Strategically%20(and%20Win).pdf
- [A4] Bergman, Cardonha, Imbrogno, Lozano, arXiv 2112.07002 (abstract only): https://arxiv.org/abs/2112.07002
- [A5] Miller, Singer, McKinsey 2015 (the page returned 503; figures from secondary coverage in search results):
  https://www.mckinsey.com/industries/technology-media-and-telecommunications/our-insights/for-daily-fantasy-sports-operators-the-curse-of-too-much-skill

Practitioner (strategy columns and vendor pages; none independent).
- [P1] NBC Sports, "DFS Turnaround", 2022-09-26: https://www.nbcsports.com/fantasy/football/news/article-dfs-turnaround-dfs-turnaround
  (the 22.2% figure is from a sibling column, search-result excerpt).
- [P2] Establish The Run showdown breakdowns (pages refused the fetch; figures are search-result excerpts):
  https://establishtherun.com/showdown-breakdown-buccaneers-at-football-team/ , https://establishtherun.com/showdown-breakdown-super-bowl-2/
- [P3] The Fantasy Footballers, "How to Win Showdown Contests", 2021-09-01:
  https://www.thefantasyfootballers.com/dfs/dfs-strategy-how-to-win-showdown-contests-fantasy-football/
- [P4] Establish The Run, "NFL Showdown 101" and year-in-review (search-result excerpts; pages refused the fetch):
  https://establishtherun.com/nfl-showdown-101/ , https://establishtherun.com/showdown-year-in-review-trends/
- [P5] Stokastic late-swap columns (search-result excerpts): https://www.stokastic.com/articles/nfl-dfs/nfl-dfs-late-swap
- [P6] The Fantasy Footballers, "NFL DFS Contest Selection for DraftKings", 2022-08-23:
  https://www.thefantasyfootballers.com/dfs/nfl-dfs-contest-selection-for-draftkings/
- PFF's showdown primer (~100 slates, 2019) is paywalled past its introduction and gave no figure:
  https://www.pff.com/news/fantasy-football-draftkings-showdown-primer-breaking-down-the-dfs-strategies-and-approaches-draftkings-single-game-dfs-contests

Sources and terms.
- [S1] FantasyPros API tiers: https://www.fantasypros.com/api-data/
- [S2] FantasyPros API Terms of Use (last updated 2020-10-27; read in full): https://api.fantasypros.com/public/v2/terms-of-use
- [S3] FTA ownership accuracy (self-graded): https://fantasyteamadvice.com/nfl/dfs-ownership-accuracy?window=season
- [S4] FTA ownership projections: https://fantasyteamadvice.com/nfl/dfs-ownership-projections ; plans:
  https://fantasyteamadvice.com/nfl/dfs
- [S5] FTA Terms of Service (updated 2026-11-27): https://fantasyteamadvice.com/terms_of_service
- [S6] FTA Enterprise data API: https://fantasyteamadvice.com/dfs-data-api
- [S7] Daily Fantasy Fuel, DraftKings NFL projections: https://www.dailyfantasyfuel.com/nfl/projections/draftkings
- [S8] Daily Fantasy Fuel Terms: https://www.dailyfantasyfuel.com/terms-of-service
- [S9]-[S11] Stokastic: https://www.stokastic.com/data/nfl/slate-central-free ,
  https://www.stokastic.com/nfl/nfl-ownership-projections , https://www.stokastic.com/articles/nfl-dfs/stokastic-nfl-core-vs-max-vs-mvp
- [S12][S13] Establish The Run: https://establishtherun.com/draftkings-projected-ownership-large-medium-small-field/ ,
  https://establishtherun.com/terms/ (both refused the fetch; terms from a search-result excerpt)
- [S14] RotoGrinders Terms of Service (search-result excerpt): https://rotogrinders.com/terms-of-service
- [S15] SaberSim, "How contest sims work": https://support.sabersim.com/en/articles/12079199-how-contest-sims-work
- [S16] SportsDataIO fantasy API: https://sportsdata.io/fantasy-sports-api
- [S17] FTN data (refused the fetch; search-result excerpt): https://ftnfantasy.com/data
- [S18] ConductAtlas' record of a DraftKings Terms of Use provision (third party; DraftKings' own page not read):
  https://conductatlas.com/platform/draftkings/draftkings-terms-of-use/provision/CA-P-039377/automated-means-to-interact-with-website-prohibited/

Robots files fetched (generic client, one request each): fantasyteamadvice.com (allow, crawl-delay 6),
fantasylife.com (disallows /api/, /players/, /datatable/), stokastic.com (disallows /api/), rotogrinders.com
(disallows /api/ and .csv), establishtherun.com (disallows /feed/), fantasypros.com (disallows /api/, /ajax/,
/json/, /xml/; ai-train=no), dailyfantasyfuel.com (disallows /lineup/), linestarapp.com (disallows /contest/),
sportsdata.io, pff.com, 4for4.com, rotowire.com (named crawlers only), draftkings.com (403, not retried).

## 7. What this pass did not do

- It read no standings export; every real figure is from a committed summary. Real top-1% shapes (stack rates,
  salary, ownership of the top 1%) are NOT in the summaries, only the top five lineups; P2's summary change would
  be the natural place to add a top-1% shape block (counts only).
- It did not read Haugh and Singal's paper, only the first author's slides; the paper's regression covariates and
  its own estimate of the value of knowing ownership should be read before P1's regression is designed.
- It did not verify any vendor's price or terms beyond the page fetched on the day; they change.
- It ran no simulation and built no field. Nothing here is evidence that any proposal pays.
