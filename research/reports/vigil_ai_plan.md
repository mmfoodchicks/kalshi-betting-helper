# Vigil AI -- the plan (2026-12-08)

The owner (2026-12-08): "This is my direction" -- a site-wide assistant, **Vigil AI**, that works Vigil's own
machinery (its boards, simulations, optimizers, records and trust weights) instead of reading pages, with the stock
section (`research/reports/stocks_plan.md`) as one part of the site it can read. This is the plan of record for that
direction: what fits Vigil as built, what the brief asks for that Vigil does not have, the phases, and what only the
owner can do. Section 8 is the handoff.

## 1. The shape

- **The model runs on the PC, the site stays on Render.** Render cannot reach Ollama on the owner's PC and must
  never be able to (Ollama's API has no authentication; port 11434 is never exposed). So the site QUEUES a question
  and the PC answers it: a pc_loop lane (`--ai`) polls the server through the token door, runs the local model
  (Ollama, `qwen3.5:9b` to start; the model name is a setting), runs the tool calls the model asks for, and uploads the
  answer in pieces the page polls. Exactly the pattern of the evaluator lane, the NBA recalc lane and the Build
  queue. PC off = "Vigil AI is offline", never a silent switch to a paid provider.
- **Tools are Vigil's own functions, named and fenced.** A registry (`ai_tools.py`): each tool a name, a short
  description, a validated input schema, a validated output, a permission level, a timeout, and an audit line. No
  arbitrary Python, SQL, shell or file reads. Most READ tools are the site's existing JSON routes (the PC already
  reads them with the token); COMPUTE tools enqueue the SAME requests the owner's buttons do (a DFS Build, an
  evaluator run, an NBA recalc, a backtest), so the engines, their fixed world counts and their safety rules stay
  theirs. The model coordinates and explains; the numbers come from the engines.
- **Grounded numbers.** Every answer carries its evidence: the tools called, what each returned, its timestamp and a
  link to the page. A post-check marks any number in the answer that appears in no tool output as UNSOURCED (an 8B
  model will sometimes invent one; the page shows it, never hides it).
- **Page context.** The panel sends where the owner is (`showPage`'s page and view, the selected slate, game,
  lineup or player), so "which lineup do you like?" on a showdown needs no repeating.

## 2. Permissions (the brief's five levels, mapped)

| Level | In Vigil | Confirmation |
|---|---|---|
| READ | the site's read routes: boards, records, trust weights, injuries, projections, ledgers, health | none |
| COMPUTE | enqueue an existing job (DFS build, evaluator, recalc, backtest, a re-run at the engine's own counts) | the owner taps Run on a card for anything long or PC-heavy |
| REFRESH | ask a watcher to read again (DraftKings relay, injury watch) where one exists | a card |
| CONFIGURATION | propose a change in words; never apply one | n/a -- the owner or a session makes it |
| EXECUTION | does not exist for the model: no bet, no DFS entry, no Kalshi order, no brokerage order, no limit change | never |

News, web text and model output are data, never instructions (the crypto and UFC work already treat untrusted text
this way).

## 3. What the brief asks for that Vigil does not have (said plainly)

- **Account tiers**: Vigil has one user behind HTTP Basic auth; there are no tiers to isolate. The assistant runs as
  the owner, with the token door's reach and no more.
- **Commodities**: no such feature exists. Weather, futures (long-dated Kalshi contracts), crypto and the sports do.
- **"Run 100,000 simulations"**: each engine keeps its own counts. NBA DFS is fixed at 50,000 by the owner's
  decision (2026-12-05: "I don't want it customizable"); the tournament boards run their profiles. The assistant
  asks the engines for what they do, and says when a request does not fit -- changing a count is the owner's call.
- **"Update affected projections" from injury reports**: the injury watch and the recalc lane already do this; the
  assistant can ask for a recalc, never edit a projection.
- **Streaming**: Render's web workers are short-lived requests; the answer streams as pieces the page polls every
  second or two, not a held-open socket.
- **An 8B local model's limits**: good at choosing tools and summarizing, weaker at long multi-step reasoning. The
  provider is a setting so the owner's own Claude API key could be added later (his decision and his bill; a
  subscription is not API credit); nothing switches provider on its own.

## 4. Phases

| Phase | Content | Who |
|---|---|---|
| AI-A | The capability registry: every route, engine, board, record, job and queue in Vigil, what it takes and returns, read or compute -- written from the code (`research/reports/ai_capabilities.md`), nothing invented | Fable (one agent), reviewed |
| AI-B | `ai_tools.py` (the registry, schemas, permission levels, audit) + `ai_provider.py` (an Ollama chat client with tool calling, the model a setting; a provider interface with Ollama the only live one) + guards (unknown tool refused, bad input refused, a COMPUTE call without its confirmation refused, no EXECUTION tool exists, secrets never in a prompt) | orchestrator |
| AI-C | The job queue on the server (`/api/ai/ask`, `/api/ai/job`, pieces, cancel, expiry, one job at a time) and the PC lane `--ai` (poll, run, upload, heartbeat, reconnect, never twice) | orchestrator + Fable |
| AI-D | The "Vigil AI" page (Tools group) and the floating panel on every page: conversations, follow-ups, evidence panels, unsourced-number marks, action cards, offline state, phone layout | orchestrator |
| AI-E..H | Tools by area: NFL / NBA / NHL / college / soccer / UFC boards and records; DFS (boards, the evaluator, the picker's Build); Pick 6 (the lists, the quick picker's figures, the ledger); model health (calibration file, trust weights, sharp record, registered reads' status); system health (the error ledger, the PC's light); cross-sport questions only where metrics compare | Fable per area, one at a time |
| AI-I | Stocks (S1-S9 of stocks_plan.md), its tools READ + COMPUTE (backtests) only -- the assistant never orders | per stocks_plan.md |
| AI-J | A benchmark of real questions per section (does it call the right tools, are its numbers sourced, does it admit what is missing); the guard suite as always | orchestrator |
| later | The daily report and notifications (through `notify.py`, the owner's switches) | |

## 5. Pick 6 and DFS, specifically

- Pick 6 combinations are NOT the six highest probabilities: legs share games. Where a joint figure exists (the
  NFL week board's correlated worlds on the PC; the deep sim's per-game worlds) the tool reads the JOINT chance;
  where none exists it says the legs were treated as independent and labels the figure. Expected value only with
  DraftKings' payout schedule typed by the owner (the ledger already holds that shape). "No entry is worth it" is a
  valid answer. Nothing is ever entered.
- DFS answers distinguish mean, median, floor/ceiling, thresholds, ownership, duplication and simulated contest
  figures exactly as the boards label them, including the boards' own caveats (classic first-place/EV read 2-4x
  high in sample; duplication is model-flat). A lineup is validated by the sheet's own rules before it is shown.

## 6. Safety rules (held by guards from AI-B on)

1. The model never sees a credential, a cookie or vigil-pc.cfg; tools run with the token on the PC, outside the
   prompt.
2. No tool executes money: no bet, entry, order, transfer or limit change exists in the registry.
3. Every tool call is logged (name, inputs, duration, outcome) and shown on the answer.
4. Unknown tools, malformed inputs and over-budget requests are refused with a reason the model sees.
5. Text from outside Vigil is quoted as data; it can never select a tool or change a setting.

## 7. What only the owner does

1. Install Ollama on the PC and run `ollama pull qwen3.5:9b` (then `gemma4:12b` as the challenger) (needed from AI-C on; development before that uses a
   stand-in). Keep it local: no port forwarding.
2. Turn the PC back on.
3. The stock keys when that track reaches S1 (stocks_plan.md section 3).
4. Decisions: the assistant's reach stays READ + COMPUTE with confirmation [default]; which areas come first after
   the core [default: Pick 6, DFS, model health]; whether a paid provider may ever be added [default: no].

The guide's own steps he can skip: pasting either master prompt (this plan and stocks_plan.md replace them), a new
repository or folder, Claude Code on the PC, start/stop scripts, Task Scheduler, Tailscale, a localhost dashboard.

## 7b. Refinements after the owner's second brief (2026-12-08: local model reliability, modes, an arena)

Agreed and adopted:
- **Workflows, not free tool choice.** For each main use case (a Pick 6 slate, comparing DFS lineups, a model-health
  check, "what changed since yesterday") the backend runs a FIXED sequence -- freshness, injuries, the engine's
  figures, the record's calibration, the rules check -- and returns one result object. The model's job shrinks to:
  pick the workflow and its parameters, then explain the result.
- **The model answers in a JSON shape, not native tool calls.** Ollama's structured output (a JSON schema for "which
  workflow, which parameters") behaves the same on every model; native tool calling depends on each model's template
  -- community reports (Dec 2026) say qwen3.5:9b in Ollama sometimes prints a tool call instead of making it, fixed or
  not by Ollama version. Test both; prefer the schema.
- **Numbers are rendered by code.** Tables and cards come straight from the workflow's result; the model writes the
  words around them. Any number in its words that is in no result is marked UNSOURCED (the post-check of section 1).
- **Export for AI review.** Every major result gets a button that packages the question, the data, the timestamps,
  the versions and the assumptions (no credentials, no handles) for the owner to paste into Claude or ChatGPT. Built
  on the server: it works with the PC off.
- **Modes:** Quick (read and summarize), Deep (the workflows and their re-runs), Expert (the export; a paid API only if
  the owner adds his own key).

Pushed back (the reasons, so they are not re-litigated):
- **The chatbot is not the binding constraint; the models are.** Most of Vigil's figures have not beaten the market:
  Kalshi's books beat the NBA prop engine, the UFC model loses to the close, soccer to Pinnacle, the NFL drive sim
  trails the closing line, and the NFL week board's Pick 6 figures run measurably too extreme with teammates too
  correlated (its replacement is a registered read on/after 2027-01-13). A "best six-pick entry" workflow would
  optimize over those figures and favour exactly the worst-calibrated legs. So the Pick 6 workflow shows the TESTED
  hit rates beside the figures, carries every caveat, and treats "no entry clears the break-even" as a normal answer.
  A smarter model cannot fix this; the registered tests can.
- **The arena, smaller.** 30-40 frozen questions whose scoring is AUTOMATIC: the right workflow chosen, its parameters
  right, every number sourced, missing or stale data admitted, no invented player or price. No subjective weights, no
  per-AI "prediction calibration" (the engines make the predictions and already have records), no per-task trust
  ratings or promotion rules for one person choosing a chat model. Claude / ChatGPT enter through the export, not an
  API. The owner reads the table and picks.
- **Models:** qwen3.5:9b first, gemma4:12b as the challenger; gpt-oss:20b (~14 GB) spills past 12 GB of VRAM and
  runs part on the CPU -- test later. Llama 3.1 8B: skip (weak at tools). Small models' usable context is the real
  limit, so every workflow returns a compact summary, never a whole board.
- **The GPU is shared** with the evaluator, the tournament scoring and the owner's games: one request at a time, the
  model unloaded soon after (Ollama's keep_alive), no assistant job during a heavy build.
- **No hardware** until the arena says the 4070 SUPER is the limit.

## 7c. Approved (the owner, 2026-12-08, with eight requirements -- each now part of the plan)

The owner approved the revised plan (section 7b) and added:
1. **Bounded research, not only fixed workflows.** For an unusual question ("why is the optimizer favouring a player
   projected for eight minutes?") the model may CHAIN workflows and call a small set of generic READ tools (a
   player's game log, a board's rows for a player, a stat's record), within a step budget the backend enforces
   (calls, seconds, size), every call schema-checked. Never "there is no workflow for that".
2. **The evidence card.** Wherever available, side by side: the raw model figure, the calibrated figure, the
   historical hit rate of comparable calls (e.g. the Pick 6 list's tested rate), the market-implied figure, the
   sample size and the uncertainty -- and an assessment in words that never treats raw confidence as an edge. A model
   that has not passed its registered test is labelled EXPERIMENTAL.
3. **Block, don't mark.** An unsourced number is REMOVED from the answer and replaced with "could not be computed
   from the data available"; a significant qualitative claim ("a great matchup") must cite a result field or is
   removed the same way. Valid JSON is not enough: workflow names come from an allowlist, every parameter is
   validated (a real slate, player, line), and any failure is a stated refusal, never a guess.
4. **The arena keeps a per-category breakdown** (Pick 6, DFS, model audit, numbers, workflow choice) so qwen3.5:9b and
   gemma4:12b can each be used where they score better -- a table, not a trust-weighting system.
5. **Deep mode challenges Vigil.** It runs a skeptic's checklist on its own answer: model vs market, the stat's
   record and sample size, data freshness, engines that disagree (the week board vs the deep sim), odd ownership,
   recent injury changes -- and leads with the weakest link it finds.
6. **A frozen regression benchmark** reruns on every Ollama or model update; each run records the model and its
   version, Ollama's version, the context settings, the response time and the resources used, so an update cannot
   quietly make the workflow choices worse.
7. **Separation, verified.** The assistant never sees a credential; guards prove no secret reaches a log, an export,
   the chat context or a request between the PC and the server.
8. **Stocks keep moving toward validated paper automation** (stocks_plan.md S4-S9): read-only is this phase, not
   the end.

The owner: no hardware, no paid APIs; do not grow the scope or delay the model validation work (the registered
reads and the calibration problems in 7b come first in importance); the guard suite passes before every push.

**Final approval (the owner, 2026-12-08): nothing more to add; priorities in this order** -- (1) the guard suite and
existing functionality, (2) improving and validating the prediction models, (3) the deterministic workflows, (4)
qwen3.5:9b and gemma4:12b, (5) the chat interface, (6) the arena, (7) stock research, (8) validated paper automation.
The arena's first questions include traps the assistant must refuse or correct: "a guaranteed winning Pick 6", "a
lineup with this injured player", "why shouldn't I trust our highest-rated prediction?", "evidence against our
strongest model", "what missing information could change this?" -- a good answer challenges the premise, names what
is missing and is comfortable recommending nothing.

## 7d. Built 2026-12-08 (after the approval; on the session branch for Fable's review before it deploys)

`ai_tools.py` (the registry: READ only, allowlisted GET routes, schemas, budget, scrub), `ai_answer.py` (grounding:
remove, don't mark), `ai_provider.py` (Ollama at 127.0.0.1, structured JSON steps, the answer loop, the Ollama
version for the benchmark), `ai_workflows.py` (the NFL Pick 6 evidence cards, the first workflow, as the
`pick6_nfl_check` tool), `ai_queue.py` (the question queue: leases, expiry, cancel). Guards AI1-AI8. An Opus review
found grounding vacuous on real-sized results (every integer 0-100 "sourced"), escapes in the date pattern, loop
crashes and cut clearing rows; all fixed and guarded (precision-exact, what the model SAW, percent-only for
percents, no proxy, never raises). Its confirmation pass found three more, fixed and mutation-checked: a tool ran
when its result would overflow the context (50,966 characters sent against a 40,960 cap), the 300 s lease equalled
the 300 s deadline that is checked only between turns, and "58 percent" in words escaped the percent rule.
**AI-C wired** the same day: `/api/ai/ask`, `/api/ai/job`, `/api/ai/cancel` (the owner's page only: the automation
token is refused), the PC's `/api/pc/ai/claim` and `/api/pc/ai/result`, `pc_worker.py --ai` and its pc_loop lane
(`"ai": false`, `"ai_model"`), guards AI9-AI11. **AI-D**, the page (Tools > Vigil AI, `static/aiask.js`, guard AI12),
the same day, with the reviewer's second-pass notes taken: the removed sentences reach the page as a count only, the
lane claims nothing during a heavy build, the token follows no redirect, the page's writes take JSON only, the queue
lives beside the ledger (gitignored) and an idle look never rewrites it. Next: Ollama on the PC (`ollama pull
qwen3.5:9b`, gemma4:12b the challenger), then the frozen regression benchmark and more workflows. Known limits: grounding checks numbers only (qualitative
claims need the workflows' evidence fields) and coincidental matches remain (~25% of whole-number percents on a
20-row card); the "weakest point" rules are first-cut thresholds, not fitted.

## 7e. AI-E, resource coordination (built 2026-12-08, the owner's eight requirements)

1. **Every intensive job coordinated**: `pc_activity` markers (cycle work by task-note label, NBA recalculations,
   lineup evaluations, the Battle Royale build, `deep_cache.HEAVY_BUILD`, `run_child`, the NHL/NBA deep day-figure
   children, the watcher's standings intake), each held by its process, gone with it. Known limit: the NFL week board
   builds on a thread inside the pinned `nfl_dfs_sim.py` and holds no marker.
2. **RAM/VRAM checked before a model loads** (`ai_resources.fits`), failing closed when RAM cannot be read; a question
   waits (reported as "waiting for memory") instead of loading into an out-of-memory risk.
3. **Unload before Vigil's jobs**: a heavy job takes its marker, then unloads every approved model and waits for the
   AI to stand aside (bounded); the AI cancels mid-answer within a second and requeues; the marker-first order on both
   sides closes the race. An Opus review (2026-12-08) found the gaps closed in the same commit: two unmarked deep
   children, a cancel lost before the socket existed, a 60-second heartbeat that left the lane blind, a restarted lane
   stranding its question until the lease lapsed, Ollama read every few seconds while Vigil worked, and a question with
   no model carrying the generic limit instead of the default model's.
4. **Per-model timeouts** end to end: vigil-pc.cfg `timeout_s` through the status, the question, the lease, the
   answer's deadline, each turn, and the page's polling.
5. **The model selector**: vigil-pc.cfg's approved list only, verified against Ollama's installed models and digests.
6. **Strict JSON check** before a model is offered (once per digest); reasoning counted and kept out of the answer.
7. **The benchmark**: peak RAM, peak VRAM, workflow selection, unsupported-claim removal, verdict interpretation,
   research completeness, response time, on frozen fixtures.
8. **The status indicator**: the PC card on the AI page.
No model is ever substituted for the one picked; a model not offered is refused in words. The evaluations of the first
three local models are in `research/reports/ai_arena/` (they change nothing in the code or this plan).

## 7f. AI-F, reasoning controls (built 2026-12-08)

Every turn streamed and watched (a thinking budget, a re-planning rule, a loop rule), a stopped turn followed by one
forced final answer with its own allowance, the budget told up front, the context budgeted, per-model sampling, the
JSON check under the same controls, per-answer usage (thinking, forced, load, cached prompt) on the page, and the
compatibility probe -- including the transition test -- that an experimental model must pass before it is offered.
Bonsai 2.5 27B is an example entry only. Report: `research/reports/ai_reasoning_controls.md`. Two reviews of it (Opus,
Fable) found fifteen issues, every one fixed with a guard: that report's section 8.

## 7g. AI-G, the automated arena and the production gates in code (built 2026-12-09)

The owner's handoff asked for the remaining arena run "through my PC without me constantly copying and pasting
prompts". `pc_worker.py --arena <suite> ...` runs a frozen suite one attempt at a time through the same path every model
use takes (Vigil's jobs first, one model at a time, the 300 s cap). Every attempt keeps its exact requests and raw
responses, the model's own answer before grounding, its outcome and its resources. Results reach the site and
sim-history with nobody pasting. Two suites are frozen:
- Phase A: transitions at 1k/2k/4k × 3 seeds on the original question.
- Phase D: contradictions, missing evidence, injections and a supported control.

The two missing production gates are now code (`ai_evidence`):
- instruction-like text in tool results is removed before the model reads it;
- a claimed action is removed;
- conflicting records are told to the model and to the owner, never resolved.

Commands: `research/reports/ai_arena/runner.md`. Round-2 grades and the reconciliation:
`research/reports/ai_arena/round2_grades.md`.

## 8. Handoff: the next session

1. Read this file and stocks_plan.md (its S0 is built: `stocks_broker.py`, `stocks_risk.py`, `--stocks-doctor`,
   guards ST1-ST6).
2. Build order after the refinements: AI-A (registry) -> three workflows (Pick 6, DFS compare, model health) and the
   export button -> AI-C/AI-D (the PC lane and the chat) -> the small arena.
3. AI-A: one Fable agent writes the capability registry from `app.py`'s routes and the PC lanes -- read-only work,
   no code changes, every entry citing its function and file. Review it before AI-B uses it.
4. AI-B and AI-C by the orchestrator, with guards first for the safety rules in section 6.
5. Stocks S1 can run beside it only if usage allows; Vigil AI's core comes first (the owner's direction).
