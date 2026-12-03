# Budget guardrails (2026-12-03)

The owner's brief, section 18: "respect user-configured entertainment budgets and spending limits; clearly
distinguish historical, simulated, hypothetical, actual entry fees, actual winnings, real financial performance;
never automatically enter contests, place bets, increase stakes, or recommend chasing losses."

Three pieces were built: (a) one label for every money figure, (b) a budget the owner types, shown against the
app's own record of his real money, and (c) checks that nothing in git ties a lineup to him. Everything here is
**displayed, never enforced against DraftKings or Kalshi**. Vigil places nothing, so a limit can only be shown.

Guards: `tests/guards_auto_budget.py` (BG1-BG12, 15 checks).

## 1. One label for every money figure (`static/moneylabel.js`)

| kind | chip | meaning |
|---|---|---|
| `real` | REAL MONEY | your own money: typed in the bet log, or your entries read off your own DraftKings exports |
| `paper` | PAPER | hypothetical: as if entered or bought; no money moved |
| `simulated` | SIMULATED | computed from simulated games against a modelled field (a board's EV, ROI, claims) |
| `historical` | HISTORICAL | a real past figure that is not your money (a contest's fee, its first prize) |

- `vigilMoneyTag(kind)` draws the chip a section carries. A phone has no hover, so the chip is always visible.
- `vigilMoney(text, kind)` wraps an amount the caller has already formatted. It adds `data-money="<kind>"` and a
  title that says the kind in words.
- `vigilSalary(text)` marks a DraftKings salary as cap units, not money.
- An unknown kind draws as "UNLABELLED", never as one of the four. A guard holds every call site to the four kinds.

Where it is used:

| surface | figure | kind |
|---|---|---|
| Learning record (`dfslearn.js`) | the boards' claimed EV | simulated |
| | the graded lineups' fees, payouts, net (each entered once on paper) | paper |
| | the owner's own entries: fees, winnings, net, each payout | real |
| | "What these numbers mean" fold | a chip beside each of Simulated / Historical / Real money |
| Postgame (`dfspost.js`) | the contest's entry fee and first prize | historical |
| | each list's fees, paid and net; the portfolio's prizes | paper |
| | the best lineup's salary | salary (not money) |
| Pick 6 ledger (`pick6log.js`) | stakes, P/L, the paper ROI table | paper |
| Crypto (`crypto.js`) | every HTML dollar: paper positions, the $10 buy preview, the research figures in the warning | paper |
| Budget card (`budget.js`) | this week's spend, the budget, the left, settled net | real |
| | Pick 6 and crypto paper this week | paper |

The crypto tab keeps its bare formatter only for the one plain-text message line ("Paper-bought N contracts ...
for $X."), which already says "paper".

BG8b renders all four surfaces in node off synthetic data. Every dollar amount must sit inside its label, and the
kinds must be exactly those in the table. Contest names are left out, because a name like "NFL $5M Millionaire" is
text, not a figure.

## 2. The budget (`budget.py`, `static/budget.js`, `/api/budget`)

**What the owner types.** Two limits, typed on the DFS view in the Budget card under the sheet's lineups and
entry $ row:

- a WEEKLY budget;
- a PER-SLATE budget.

Rules for a typed limit:

- It is kept to the cent.
- An empty box clears it.
- 0 is a real limit.
- A negative, non-numeric, NaN, infinite, true/false or over-$1M amount is refused with a reason.

**Where it is kept.** `vigil_budget.json` sits beside the ledger database, on Render's disk with it
(`VIGIL_BUDGET_PATH` overrides). The file is written atomically and is gitignored. No workflow reads it. Both
routes refuse any caller carrying the automation token (`X-Sim-Token`, 403). So the PC and the workflows can
neither read the real-money summary nor set the owner's limit.

**The week.** Monday 00:00 to the next Monday 00:00, Mountain time (America/Denver). The week is built from local
dates, so a week across a clock change runs 169 hours (November) or 167 hours (March).

**Real money this week.**

- **The bet log** (`store.bets`): stakes typed in the week, dated when typed. A voided bet refunds its stake and
  is not counted.
- **His DraftKings exports**: dfs_learn's private view (deep store `dfs_mine_view`), dated by each contest's start.
  Fees and winnings come from DraftKings' payout table. A contest without a payout table leaves the week's settled
  net unknown (shown as unknown, never as zero). An undated contest is counted nowhere, and the card says so (its count beside the exports line, since the review of eb21285).
- **No double count.** The same DFS entry can be in both sources: typed, and later read off its export. DFS spend
  is therefore the LARGER of the typed DFS stakes and the export fees, never their sum. This is exact when either
  source holds every entry. It undercounts when some typed entries and some exported ones are different entries.
  The card says so.
- **What is left** = the weekly budget less the spend, floored at 0. **A result never moves it**: a win adds no
  room and a loss adds none either. BG3 settles the same bet won and then lost, and the spend and the left stay
  identical.

**Paper this week**: Pick 6 paper entries (one-pick saves left out: they carry no stake) and crypto paper
positions. They are shown apart, labelled PAPER, and never counted. BG4 adds paper rows to the same week and checks
that every real figure and the warning stay identical.

**The warning** (`budget.check`, mirrored line for line by `vigilBudgetCheck`). BG6 runs both on 840 cases and
they agree word for word. Money is compared in whole cents. A note is "over" when:

- the week's recorded real spend has reached the weekly budget;
- the entries about to be built (entries x fee) pass the per-slate budget; or
- those entries would take the week past the weekly budget.

The lines state amounts only, for example: "20 entries at $3.00 is $60.00, over your per-slate budget ($50.00)."
Nothing suggests entering more, entering less, or doing anything after a result. With no budget set, no note is
drawn.

**Where the note sits** (beside every Build and every entries count on the DFS view):

- **The lineup sheet**: the note sits under Run, beside its lineups and entry $ boxes. It reads both boxes as they
  are typed, when a DraftKings contest fills the fee, and when the recommendation's "Use these" sets the count.
- **Build on the PC**: the note sits on the Build line. It has no count, so it shows the week's state.
- **The tournament board's portfolio**: the shown portfolio's entries x the contest's fee.

## 3. Nothing ties a lineup to the owner in git

- **The username lives in `vigil-pc.cfg` alone.** dfs_learn reads his entries by it and never stores it. The file
  is gitignored and untracked (BG11).
- **No tracked file gives `dk_username` a value.** The budget file, the real-entries store and the learning
  database are never tracked.
- **No workflow pulls `/api/budget` or `/api/dfs/learn/mine`.**
- **New: the pre-commit scan refuses the username.** Where the checkout's `vigil-pc.cfg` names a username,
  `scripts/secret-scan.sh` refuses any staged added line carrying it as a word. It does not print the lines, so
  the name is not repeated in the terminal. BG11 checks this in a scratch repository with a made-up name. The scan's
  old patterns are unchanged (NF8 pins its pattern line by sha256). It runs only where `vigil-pc.cfg` exists -- the
  owner's PC: commits made in a cloud session never have the file, so this check does not cover them (the review
  of eb21285, N1), and it reads added lines, not staged file names (N2).
- **On the owner's PC**, where `vigil-pc.cfg` exists, BG11 also checks that his name is in no tracked file. On CI
  there is no such file, so that check is skipped there.

## 4. The audit

**Wording that chases losses.** I grepped every template and page script. The patterns:

- win it back, recover, recoup, make up for, get even, bounce back, double down;
- "you're due", a losing streak, "after a loss";
- raising the stake or the entries, "one more" slate.

No such copy exists. There were three hits on "recover", none of them about the owner's money:

- **A code comment in `app.js`.** Comment lines are not scanned.
- **Football's fumble recovery in `nflview.js`.** Allowed: the one exception, keyed on "fumble" nearby.
- **The crypto scenario card's "a recovery or a decline".** This described the price. It is reworded to "a rise
  or a fall" so the rule needs no other exception.

BG9 keeps the scan running and catches a planted sentence.

**Copy that steers stakes or entry counts.** None of it reacts to a result. It is reported here for the owner:

- **The Kelly stake line** ("💰 Stake $X (~N @ Y¢, ½-Kelly)" on market cards; `static/app.js` `stakeText`). It is
  sized from the bankroll and Kelly multiplier the owner types in the header (browser storage), times the model's
  fee-in edge. It reads neither the bet log nor any result, so a loss cannot raise it. **It does not consult the
  budget.** Whether it should cap at the week's left is the owner's call. It was not changed here.
- **The DFS recommendation** ("Recommended: ... + 3 / 5 entries" for a showdown, by contest size). It is set by
  contest size, never by a result. The budget note now sits directly above it and follows "Use these".
- **The tournament board's portfolio sizes** ("k entries · X% any top 1% (in-sample)"). Coverage rises with
  entries by construction. The budget note now prices the shown portfolio against the per-slate and weekly limits.

**Automation that enters contests or sends orders: none** (BG10, every tracked .py / .js / .html / .sh outside the
tests).

- No Kalshi order or signing code: no `portfolio/orders`, no `KALSHI-ACCESS-*` header, no create / place / amend
  order.
- No DraftKings entry or lineup-upload endpoint.
- The one outbound request with a body is `pc_worker._api`, which talks to Vigil's own server.
- The pages fetch only Vigil's own routes. The crypto tab opens one public market-data socket (Coinbase's ticker).
- DraftKings reads (`dk._get`, the PC relay) are GETs of public lobby, draftables and contest pages.
- Crypto "paper" trades are rows in Vigil's own file, priced from quotes the server reads.

## 5. Not built, and what is unproven

- **The typed record is dated by typing, not by when the contest runs.** A bet typed Monday for Sunday's slate
  counts in Monday's week. The exports are dated by the contest start, but they arrive only after a contest
  finishes (a standings export). Until then, a DFS entry is in the week only if the owner typed it.
- **Mixed sources undercount.** When some DFS entries are only typed and others only exported, the "larger of"
  rule undercounts. The card says so. Matching a typed bet to a contest would need a contest field in the bet log.
- **The per-slate budget checks only the build about to happen.** The bet log does not say which slate a typed
  entry was for.
- **Scope of the notes.** No monthly or per-sport budget: the latest spec asked for weekly and per-slate. The
  notes are on the DFS view only, not on the combo makers' Build buttons or the bet-log form, and the Kelly line
  does not read the budget.
- **The tournament board's own EV / ROI columns are not wrapped in the label.** They were outside the four
  surfaces named for this pass. The board's "What these numbers mean" fold calls them simulated, and the fold now
  carries the chips.
- **Checked by guards and node renders only.** The page layout at phone width was not looked at on a screenshot.
  The new rules are short, wrapping blocks (`.vb-spot`, `.vb-form` flex-wrap), and the chips never wrap inside
  themselves.

## Review corrections (eb21285)

- The loss-chasing scan (BG9) is a TRIPWIRE, not a proof: it now covers the get/earn/claw/make-it-back family, 'back to even', 'break even with', 'overdue', 'enter/add more lineups', 'press your bets', and counts the ambiguous words ('recover', 'after a loss') only beside a second-person or money cue; the reviewer's ten paraphrases are planted and caught, and seven harmless card strings (Pick 6's 'break-even', 'recovered from the saved copy', a record 'after a loss to a division rival') are planted and pass.
- A typed bet is dated when typed and an export by its contest's start, so an entry typed on Sunday for a Monday-night contest can count in both weeks: an overcount (the budget reads tighter), stated on the card.
- BG10 reads DraftKings' published game-type RULES (lineups/v1/gametypes/<id>/rules, a GET the NBA DFS core documents) as a read, not an entry endpoint.
