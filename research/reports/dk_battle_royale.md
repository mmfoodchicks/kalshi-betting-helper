# DraftKings Battle Royale (NFL, NBA): the rules as stated, and a draft-assistance design

2026-12-02. Research only; no code. Read from this cloud host on 2026-12-02 22:40-22:50 UTC.

## 0. Sources, and what each can carry

| # | Source | Kind | Terms / access |
|---|---|---|---|
| S1 | dknetwork.draftkings.com/2026/12/01/draftkings-nfl-battle-royale-how-to-play/ | DraftKings' own explainer (DK Network, its editorial site) | public page, read once by hand-driven fetch; not the contest rules page |
| S2 | dknetwork.draftkings.com/2026/11/30/draftkings-nba-battle-royale-how-to-play/ | the same, NBA | as S1 |
| S3 | www.draftkings.com/help/rules/nfl and /help/terms | the OFFICIAL rules and Terms of Use | **answered this host 403; not read, and not worked around** |
| S4 | conductatlas.com/platform/draftkings/draftkings-terms-of-use/provision/CA-P-039377/ | SECONDARY: a third party's copy of one Terms of Use clause, captured 2026-09-13; it says a newer version (2026-11-22) was not rechecked | secondary, dated |
| S5 | podkey.fm "DraftKings Adds NBA Battle Royale" (search snippet only) | SECONDARY news | snippet only |

Everything in section 1 is S1 or S2 unless marked. **Both explainers defer to "the contest details page" and "the
rules and scoring page" for pod size, fees, payouts, entry limits, the slate and the full scoring table, and those
pages are S3 (not read).** Before anything is built the owner should open one contest's details in the app and paste
them; section 1.3 lists exactly which fields.

## 1. The rules as stated

### 1.1 Both sports

- **Draft**: a live snake draft in a "pod"; the order is assigned at random when the pod fills and reverses each
  round. NFL: a two-minute countdown before the first pick. **30 seconds a pick.**
- **A missed pick** is made for you: from your draft queue, then your edited pre-draft rankings, then DraftKings'
  default rankings. Auto-draft can be switched on; it switches itself on after six consecutive missed manual picks.
- **Prize eligibility**: an entry must do at least one of: edit the pre-draft rankings, queue a player during the
  draft, or make one manual pick. An entry that does none stays in the tournament, cannot win, and is not refunded.
- **Exclusivity is per pod**: a drafted player is gone for that pod only; other pods draft him too.
- **Starters are chosen for you after the games**: the highest-scoring eligible players fill the starting spots
  (a best-ball rule). Bench points do not count.
- **Nothing after the draft**: no adds, drops, trades, waivers or lineup changes -- so **no late swap**. A player who
  is or becomes ineligible stays on the roster and scores nothing (NFL explainer; the NBA one is silent). Neither
  page says anything more about injuries, inactives or postponed games.
- **One leaderboard**: every completed pod's lineups are ranked against the whole tournament field. No prize for
  winning the pod. Prizes follow the contest's own structure (not stated).
- **A pod that does not fill** is cancelled and refunded; an entrant may withdraw before it fills (NFL explainer).
- **Entries**: more than one only where the tournament allows; the maximum is on the details page. Each lineup is
  drafted and ranked on its own.
- **One round**: no advancing, no redraft.

### 1.2 By sport

| | NFL (S1) | NBA (S2) |
|---|---|---|
| Rounds / roster | 7: QB, RB, WR, WR, TE, FLEX (RB/WR/TE) + 1 bench (QB/RB/WR/TE) | the example: 7 rounds; 2 guards, 2 forwards/centers, 2 utility + 1 bench. "Roster requirements and draft size vary by contest" |
| Pod size | not stated ("listed on the tournament details page") | not stated; the example is a six-person draft |
| Other roster rule | players from at least two NFL teams, or the lineup is VOID (even if a later team change causes it) | none stated |
| No defense, no kicker | yes -- neither is a roster slot | n/a |
| Scoring listed | pass TD 4; 1 per 25 pass yards; rush/rec TD 6; 1 per 10 rush/rec yards; 1 per reception; -1 per interception or lost fumble; +3 at 300 pass / 100 rush / 100 rec yards | none listed: "fantasy points from the NBA games included in the contest", full table on the rules page |
| Is it Classic scoring? | **Not stated.** Every figure listed equals Vigil's `dk_scoring.NFL_OFF` (DraftKings Classic offense). The list is headed "key rules", so two-point conversions, fumble-recovery and return touchdowns are unconfirmed | **Unknown.** Do not assume Classic NBA scoring |
| Slate | "the scoring period is listed on the contest details page" | "the NBA games included in the contest" |

S5 (secondary, snippet): the NBA contests launched Monday 2026-11-30 and it calls the drafts "weekly", where
DraftKings' own pages say "daily fantasy". Unresolved; the contest's own scoring period decides.

### 1.3 Not established -- the owner reads these off one contest's details page

Pod size; entry fee; maximum entries; the payout table; the exact games in the scoring period; the full scoring
table (NBA entirely; NFL's unlisted items); the tie rule; what happens to a postponed game; whether DraftKings
publishes its default rankings or any draft-position data.

### 1.4 Third-party draft tools

- S1 and S2 say nothing.
- S4 (secondary, dated 2026-09-13): the Terms of Use list as prohibited "Using automated means (including but not
  limited to scripts and third-party tools) to interact with the Website in any way (this includes, but is not limited
  to: creating a contest, entering a contest, withdrawing from a contest, creating a lineup, and editing a lineup)."
  DraftKings' player-protection language (search snippet) likewise bars "automation tools such as browser scripts or
  bots".
- **Reading for Vigil**: a tool that READS DraftKings' draft room, or CLICKS in it, is automated interaction and is
  out. A tool the owner types into -- he enters each pick as it happens, Vigil answers on its own page -- touches
  nothing of DraftKings'. That is the Pick6 ledger's model ("the owner TYPES each entry; nothing is scraped") and the
  only shape proposed here. The current terms (S3) were not read: the owner should confirm the clause before relying
  on this reading. The server's existing draftables reads (`dk.py`) are a separate, older question this does not settle.

## 2. A draft-assistance mode against what Vigil has

### 2.1 What the contest asks of a model

A roster's score is the sum of its best six of seven by slot, on ONE slate, ranked against the whole field. So the
value of a pick is its effect on the DISTRIBUTION of that best-six sum -- the tail, since only the top of a
tournament pays -- given the six other men, and it needs the players' JOINT outcomes: two players in one game, a
quarterback and his receiver, and a bench that only matters when a starter fails.

### 2.2 Reuse

| Need | Piece | State |
|---|---|---|
| Joint NFL outcomes for every player on a slate | `nfl_dfs_engine` worlds through `nfl_dfs_sim.player_pool` (the PC's worlds cache; integer events, DK points per player per world) | exists; PC only. Per-player DK points are QB/RB/WR/TE offense, which is all this roster holds |
| NFL scoring | `dk_scoring.NFL_OFF` | matches every figure S1 lists |
| Best-six-of-seven by slot per world | none; a small exact assignment (seven men, six slots with one FLEX) over the cached worlds | missing, simple |
| Per-player NFL distributions for display | the week board's any-line histograms (`nfl_sim_dists_*`), `nfl_viewer`'s per-game play logs | exist; the histograms are marginal, so display only |
| NBA per-player means and distributions | `nba_projection` (contract nba-proj-1) off the Matchups board: per-stat negative-binomial ladders over minutes nodes, a `dk_fp` mean / sd | exists; MARGINAL per player |
| NBA availability | `nba_availability.gate` (OUT never; doubtful / questionable / unknown / stale only on the owner's confirmation) | exists |
| Typed-entry UI and a paper record | the Pick6 quick picker and ledger pattern | pattern exists |
| A queue from the tab to the PC | the evaluator lane (`--eval`, 15 s) | exists, but see 2.4 on the 30-second clock |

### 2.3 Missing

1. **NBA joint worlds.** `nba_projection` gives each player alone; teammates' and opponents' points are correlated
   (shared pace, shared minutes when one sits, blowouts). The NBA DFS projection engine being built is the place.
   Until it draws joint worlds, an NBA assistant can rank by mean and tail of ONE player and cannot honestly value
   a pair. `nba_deep_sim` plays team possessions, not player boxes.
2. **NBA scoring for this contest.** `dk_scoring` has no NBA table, and S2 does not state one.
3. **The contest's shape as data**: pod size, slots, slate -- typed once by the owner per contest (1.3).
4. **A model of the other drafters** (2.5).
5. **The tournament's field**: thousands of pods' rosters. Unlike a salary-cap field it is fully determined by the
   draft model, so 4 gives 5 -- and inherits all of its uncertainty.

### 2.4 The design

- **Before the draft (PC, minutes, off the cached worlds).** For the contest's slate: every player's mean, SD and
  upside (his share of worlds in his position's top-k, k = pods' starters at that slot); **positional scarcity** as
  the drop from each player to the next man at his slot in expected best-six contribution; a first ranking the
  owner can paste into DraftKings' pre-draft rankings BY HAND (which also meets the prize-eligibility rule).
- **During the draft (30 seconds a pick).** The owner taps each pick as it is made; the page keeps the board of
  who is left, each slot's remaining depth, and whose turn it is. The recommendation must come from a table built
  BEFORE the draft and shipped to the browser (players x summary columns, plus a compact world sample -- e.g. 2,000
  worlds x ~150 relevant players as int16, about 600 KB), so the page recomputes "best six of my roster plus
  candidate X" locally per pick. A round trip to the PC's 15-second lane does not fit a 30-second timer, and
  nothing CPU-bound runs in a Render web worker.
- **The pick**: for each candidate, the gain in the roster's simulated best-six distribution (mean, 90th and 99th
  percentile) now, less what is expected to be still available at the owner's NEXT turn (2.5). Shown as the pick and
  three alternatives with the reason in words ("last WR of his tier: 2 left before your next turn").
- **Simulating the rest of the draft**: the other seats pick from the remaining board by the draft model; the owner's
  later picks by the same rule; repeated a few hundred times in the browser. Output: the chance each target survives
  to the next turn, and the distribution of the finished roster.
- **After the draft**: the finished seven on all cached worlds -- the best-six score distribution, which man is the
  bench in how many worlds, the roster's correlation structure, and (only if 2.5 is resolved) a rank against a
  simulated field. Logged as a paper entry and graded off Sleeper's box (NFL) / ESPN's box (NBA), as Pick6 is.
- **Never**: reading or driving DraftKings' draft room.

### 2.5 Unknowable today

- **How opponents draft.** No ADP for these contests is known to exist publicly; DraftKings' default rankings (the
  auto-pick order, and so the strongest single predictor of a casual pod) are in the app, not read here. Options,
  each a stated assumption until measured: (a) the owner types DraftKings' default ranking for the slate once and
  opponents are drawn near it; (b) opponents draft by Vigil's own projection plus noise; (c) the owner's own draft
  logs accumulate into an empirical model -- dozens of drafts before it means anything.
- **Therefore the field and any win probability.** A "top 1%" figure needs the whole tournament's rosters. With (a)
  or (b) it is a model of a model; it must be labelled so, and the paper record is what would earn it trust.
- **Pod composition** (six sharp drafters or five auto-drafts) changes availability more than any projection does.
- **Late news.** With no late swap, a player ruled out after the draft is a zero the bench may or may not cover;
  the assistant can price bench insurance but cannot fix it.
- **Whether any of it has an edge.** Vigil's NBA engine lost to Kalshi's tight books held out, and its NFL week
  board is over-confident; the tournament worlds are the better-tested piece. A registered test would be the
  owner's drafts against a fixed baseline (DraftKings' default ranking), on paper first.

### 2.6 Order of work, if the owner wants it

1. The owner pastes one contest's details (1.3) for each sport and confirms the terms clause (1.4).
2. NFL first (worlds, scoring and positions all exist): the pre-draft table, the typed draft board, the post-draft
   distribution. Opponents by option (a) or (b), labelled.
3. NBA only after the NBA DFS engine draws joint worlds and the contest's scoring is confirmed.
