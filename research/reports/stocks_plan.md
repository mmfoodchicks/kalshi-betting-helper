# Vigil Stocks -- the plan (2026-12-08)

The owner (2026-12-08), handing over ChatGPT's "Vigil Stocks" guide: build it INSIDE Vigil ("I'm actually hoping to
expand this chat bot we make to encompass the whole site and not just the stocks"), plan first, get as far as the
usage allows on the framework, and say which of the guide's steps he can skip.

This file is the plan of record. It maps every requirement of the guide's development directive (sections 1-22) onto
Vigil's existing machinery, says what is built, what is next and what only the owner can do. Section 9 is the
handoff for the next session.

## 1. The shape, in one paragraph

Alpaca PAPER trading only; no live adapter exists in this release (not a switch that is off: no code). The Alpaca
keys live in `vigil-pc.cfg` on the owner's PC (gitignored, like the email block) and NOWHERE else: never on Render,
never in git, never in a browser. So every broker and market-data call runs on the PC, in a pc_loop lane, the way the
crypto book recorder and the NBA recalc lane already do. The PC uploads what it saw (quotes, bars summaries,
forecasts, positions, the journal) through the token door; the Render server only SERVES it on a new "Stocks" page
(Markets group, beside Crypto) and QUEUES the owner's approvals for the PC to pick up -- the "server serves, the PC
builds" rule. PC off = nothing is collected or traded, and the page says so (the honest consequence of keeping the
keys off the server). The assistant the owner wants for the whole site runs the same way: a local model (Ollama) on
the PC answering questions queued from the site, with READ-ONLY access to the site's own JSON. **Update, the same
day:** the owner made that assistant the main direction ("Vigil AI"); its plan is `research/reports/vigil_ai_plan.md`
and it comes FIRST -- this stock track is one section it reads, and its S8 assistant row is superseded by that plan.

## 2. What Vigil already has (the guide's steps this replaces)

| The guide asks for | Vigil already has | So |
|---|---|---|
| A separate app, folder, venv, git init, .gitignore | The repo; pc_loop pulls it on the PC every 60 s | Nothing to set up |
| FastAPI dashboard on 127.0.0.1:8765, Tailscale for the phone | The Render site (HTTP Basic auth, works on the phone) | A "Stocks" page, no new server, no tunnel |
| start.cmd / stop.cmd / setup.cmd / Task Scheduler | `vigil-pc.bat` -> `pc_loop.py` lanes, auto-update, restart | A `--stocks` lane |
| secrets.env + python-dotenv | `vigil-pc.cfg` (gitignored JSON), read only inside the PC worker | An `"alpaca"` block |
| alpaca-py SDK | Plain HTTPS through urllib, as every Vigil feed does | Nothing to install |
| SQLite WAL, journal, SQL-sum reads, a row cap | `crypto_record.db`'s pattern (own file, summary file for pages) | `stocks.db` on the PC, summaries uploaded |
| Logs, health page | `errlog` ledger + the error-log workflow; the PC's heartbeat light | Stable IDs `STK-*` |
| Alerts | `notify.py` (the owner's Gmail, from the PC) | Fill / lockout / failure emails |
| Charts | Lightweight Charts 4.1.3 vendored (Crypto tab) | Reused |
| Money labels | `budget.py` / `moneylabel.js` (REAL / PAPER / SIMULATED / HISTORICAL) | Every figure labelled PAPER or SIMULATED |
| Test suite | The guard suite + CI on every push | `tests/guards_auto_stocks*.py` |
| GPU policy | CuPy only where a bench shows it, CPU check first | Same rule |
| "Is the model any good?" | Registered tests: rule written first, read once, live record decides | Same discipline (section 5) |
| Approve-before-act queues | The Build queue, NBA recalc requests, the evaluator lane | PAPER_MANUAL approvals |
| Crash recovery | Resumable builds, frozen inputs, reconcile-on-start patterns | Reconcile with Alpaca before any order |
| Mountain time | `clock.mt_date` and friends | Same |
| An independent audit | Opus / Fable reviewers on every change; the outside-review packages | Same, plus a package on request |

## 3. The guide's steps the owner can skip, and the ones he cannot

**Only the owner can do (needed before anything touches Alpaca):**
1. Create the Alpaca account, turn on MFA, open the PAPER account, generate a PAPER key pair (key ID + secret).
   Never paste them into a chat.
2. Put them in `vigil-pc.cfg` on the PC as the `"alpaca"` block (shape in `vigil-pc.cfg.example`), then run
   `python pc_worker.py --stocks-doctor` once in a second Command Prompt in the checkout folder. It is read-only:
   it places nothing.
3. Turn the PC back on (the red dot) -- nothing stock-related runs without it.
4. Later, only for the news reader and the site-wide assistant: install Ollama on the PC and `ollama pull qwen3:8b`.

**Skip (done, or Vigil's machinery covers it):** Phase 2 step 2's $1,000 paper balance (the software caps the
strategy at $1,000 whatever the paper account holds -- optional), Phase 2 step 4 (buy no data; agreed), all of
Phase 3 (Python and Git are on the PC already; no Claude Code on the PC, no new folder, no venv, no .gitignore, no
secrets folder), Phase 4 (the directive is translated into this plan), Phase 5's secrets.env (the cfg block
instead), Phase 7 (no start/setup scripts, no localhost dashboard: it is a page on the site), Phase 8 (sessions WILL be
handled in code from S1, observe-only outside regular hours), Phase 9's Task Scheduler (pc_loop is the runner; whether
`vigil-pc.bat` should start with Windows is the owner's call), Phase 10 (no Tailscale: the site is already on the
phone), Phase 11 (the limits are code defaults, section 6), Phase 12's commands by hand (the PC runs them; results
show on the page), Phase 13 as a separate step (every change is reviewed; a package for ChatGPT on request).

**Keep:** Phase 9 step 1 -- the PC must not sleep. Phase 14 -- no live money; this release has no live code at all.

## 4. Where the guide and Vigil's evidence disagree (said plainly)

- **Expect no edge.** The crypto terminal is Vigil's closest prior: Kalshi's own price beat the model held out at
  every look, and every strategy on real books lost or sat inside 2 SE. US large-cap stocks are more efficient
  still. The plan treats "no edge established" as the likely honest answer and builds the record to say so either
  way; nothing is called a BUY until a registered test passes on fresh data.
- **Free data is IEX only** in real time (a few percent of volume), so its bid/ask is not the national best quote:
  spreads and costs read off it are estimates. The doctor reports what the account is actually entitled to.
- **Paper fills are optimistic** (no queue position, no market impact). Paper P/L is labelled PAPER and never
  compared with a backtest as if it were the same thing.
- **"60-90 days of paper results, then consider live"** becomes a registered rule with a sample size and a
  pre-stated criterion, never a calendar.
- **The 23-hour weekday market from 2026-12-06** is the guide's claim; it is unverified here. The PC asks Alpaca's
  own clock and calendar, and every session outside regular hours is observe-only until verified.

## 5. Phases (S0-S9), who does what

| Phase | Content | Where it runs | Status |
|---|---|---|---|
| S0 | This plan; the paper-only broker door (read-only); the doctor; the independent risk manager's rules; guards | PC / pure | **built 2026-12-08** |
| S1 | Data: the research universe (SPY QQQ AAPL MSFT NVDA AMD AMZN GOOGL META TSLA) -- daily and 1-minute bars backfilled into `stocks.db`, latest quotes, Alpaca's clock and calendar, freshness and gap checks, rate limit (200 a minute on the free plan, to verify), a summary uploaded; the Stocks page's skeleton with data health | PC lane `--stocks`, server page | next |
| S2 | Features (each tested against reference values, as-of only), the baselines (random walk, historical mean, momentum, mean reversion, logistic), an execution-aware backtester (costs, latency, next-bar fills, walk-forward with embargo, an untouched final test), benchmarks (cash, SPY, QQQ) | PC | |
| S3 | The forecast record: forecasts logged at fixed looks (5 m, 15 m, 1 h, the close, next day), graded off later bars, SQL-sum reads; the FIRST registered test written before its data (does any model beat the random walk after costs) | PC + server page | |
| S4 | Orders: deterministic client order IDs, reconcile-before-resubmit, partial fills, cancels; persistent lockouts; PAPER_MANUAL -- the owner approves each paper order on the site, the PC submits it. The first paper order needs the owner's yes | PC | |
| S5 | The page in full: scanner, stock detail (chart, forecast band, entries/exits), portfolio, journal, health, settings | server | |
| S6 | Models on the PC (scikit-learn / LightGBM -- one pip command on the PC then), calibration, champion/challenger with Vigil's sticky adoption rule (out of sample, 2 SE clustered by day, damped) | PC | |
| S7 | Regimes, block-bootstrap Monte Carlo of the strategy (never random price paths sold as forecasts), GPU only if benched | PC | |
| S8 | News (Alpaca's feed where entitled) and the local model (Ollama, on demand, low-VRAM) -- and the SITE-WIDE ASSISTANT v1: questions queued from any page, answered on the PC with read-only tools over the site's own JSON routes (an allowlist), every answer citing what it read, never changing a setting, never placing anything | PC + server | |
| S9 | PAPER_AUTO, only after a registered pass and the owner's sign-off; an audit package | PC | |

## 6. Safety rules (S0 builds the first four; every later phase is held to all of them)

1. **Paper only, by construction.** One base URL (`https://paper-api.alpaca.markets`) and the data host; anything
   else -- the live host, plain http, a look-alike host, credentials in the URL -- is refused before a socket opens,
   and a redirect is never followed (urllib's default would carry the key headers to wherever a 3xx points).
   No live adapter, no live credential path, no switch.
2. **Read-only until S4.** The S0 door can only GET, and only an allowlisted set of paths. There is no order call in
   the code yet; S4 adds one behind the risk manager and the mode.
3. **Secrets never leave the PC's config.** Not logged, not in an error, not in an upload, not in a prompt to any
   model; every error text is redacted before it is kept. Tests use fake keys.
4. **The risk manager is independent** (`stocks_risk.py`, pure functions, no model imports): long-only, no
   leverage, no shorts (no options and no crypto are enforced by S1's universe and S4's order path: S0's
   rules take dollar sizes; they fail CLOSED -- a figure they cannot read refuses the order). Initial testing limits (not optimized, the guide's numbers): a $1,000
   strategy budget, $100 a position, $300 total exposure, a $10 daily loss stop, 5 new entries a day, a $50 drawdown
   suspension, a spread ceiling and a quote-age ceiling. Pending orders count as exposure. OBSERVE refuses
   everything; a lockout refuses entries and still allows a controlled exit.
5. **Modes:** OBSERVE (default) -> PAPER_MANUAL (the owner's yes per order) -> PAPER_AUTO (a registered pass + his
   sign-off). A restart reconciles with Alpaca and comes back paused if it cannot.
6. **No in-session information in a pre-session number** (Vigil's oldest gotcha): forecasts are stamped and frozen
   when made; backtests fill on the NEXT bar.
7. **Untrusted text stays data.** News and model output can never order, change a setting or reach the keys.
8. **Nothing CPU-heavy on Render** (one core, memory-capped): the server reads summaries only.

## 7. Owner decisions (defaults in brackets)

- D1 Inside Vigil -- **decided** (the owner, 2026-12-08).
- D2 The research universe [the ten above].
- D3 The initial limits [section 6.4].
- D4 Paper orders during development [none until S4, then each one approved by him].
- D5 The assistant's reach [read-only over the site's own data, forever; any write is a separate decision].
- D6 Emails [lockouts and failures always; fills while in PAPER_MANUAL/AUTO].
- D7 Whether `vigil-pc.bat` starts with Windows [his call; nothing changes on the PC without it].

## 8. What S0 contains (this commit)

- `stocks_broker.py`: the config reader (the `"alpaca"` block, only inside the PC worker), the paper-only URL check,
  the read-only GET door with its path allowlist, redaction, and `doctor()` -- the read-only checks the guide's
  `doctor` asks for (config present without showing it, paper endpoint, account status, Alpaca's clock, IEX data,
  whether the full SIP feed is entitled, optional Ollama). It never submits anything.
- `stocks_risk.py`: the limits and `check_entry` / `check_exit`, each refusal naming its rule.
- `pc_worker.py --stocks-doctor`: runs the doctor and prints PASS / FAIL / SKIP lines.
- `vigil-pc.cfg.example`: the `"alpaca"` block's shape.
- `tests/guards_auto_stocks.py` (ST1-ST6).

## 9. Handoff: the next session (one Fable agent at a time, scoped)

1. Read this file and `stocks_broker.py` / `stocks_risk.py` / the ST guards.
2. Verify against Alpaca's current docs (fetch them; do not trust memory or the guide): the free plan's data
   entitlements and limits, the extended / overnight session rules and the order types each session accepts, the
   calendar and clock fields. Record what was read and when in a short `research/reports/stocks_alpaca_facts.md`.
3. After Vigil AI's core (vigil_ai_plan.md AI-A to AI-D, the owner's priority), build S1 (data + the `--stocks` lane + the page skeleton). A Fable agent can take the data layer while the
   orchestrator does the page; then S2's features and backtester with reference-value guards.
4. Write S3's registered test BEFORE any forecast is graded.
5. Nothing submits an order before S4 and the owner's yes.
6. S4 notes from the S0 review: `check_entry` reads a MISSING state key as zero (only a NaN locks out), so the S4
   caller must always pass pnl_today, drawdown, positions, pending and entries_today (or `_num`'s default for them
   becomes a refusal); and `_num` refuses numpy ints / float32 (fail-closed), so convert to plain Python numbers.
