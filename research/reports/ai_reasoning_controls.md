# Vigil AI: reasoning controls, and Bonsai as an experimental candidate (2026-12-08)

The owner: *"Please investigate configurable reasoning budgets, model-specific thinking controls, context limits,
output token limits, structured final-answer enforcement, and protection against reasoning loops. Do not assume that
simply increasing context and timeout is the solution. We need the model to complete useful analytical work
efficiently."* He also asked to *"investigate caching, initialization, and runtime overhead rather than extrapolating
earlier anomalously slow prompt timings"*, and: *"Do not deploy Bonsai automatically. Include it as an experimental
Arena candidate once its resource requirements and compatibility have been verified."*

ChatGPT's review, relayed by the owner: *"a hard token limit alone could simply recreate Bonsai's first failure ... We
need to test whether the model can transition into a final answer before exhausting its reasoning allowance, not
merely terminate generation."*

## 1. What the runtime offers, and what it does not

**Ollama** (docs.ollama.com, read 2026-12-08: /capabilities/thinking, /api/chat, /capabilities/structured-outputs):
- **`think`** is true / false, or a model's NAMED level. Each model's values and default come from `/api/show`
  (`"thinking": {"values", "default"}`); numbers are not accepted. A model that cannot turn thinking off runs its
  lowest level on `false`.
- **There is no thinking-token budget.**
- **`options.num_predict`** caps the generated tokens. Whether that cap includes thinking, and which `done_reason` it
  reports, are not documented; the probe measures both.
- **`format`** takes a JSON schema. The docs do not say whether it applies only after thinking.
- **The final response** carries `load_duration`, `prompt_eval_count`, `prompt_eval_duration` (the UNCACHED tokens
  only), `prompt_eval_cached_count` (tokens read from the cache), `eval_count` and `eval_duration`. What makes a
  loaded model reload is not documented; the probe measures it.

**Ternary Bonsai 2.5 27B** (huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF, read 2026-12-08):
- Built on Qwen3.8-27B (architecture `qwen35`).
- *"This is a reasoning model and it thinks by default."* Reasoning efforts are `xhigh` (the default) or `medium`;
  *"`low` reasoning effort is not supported and when selected the model will behave close to `xhigh`."* It names no
  thinking switch for Ollama, and points reasoning budgets to its own server (a llama.cpp fork).
- Thinking-mode sampling: temperature 1.0, top_p 0.95, top_k 20, min_p 0, presence 0. Non-thinking mode: 0.7, 0.8,
  20, 0, presence 1.5.
- *"a small cap such as 256 tokens ends generation mid-thought, before any answer"*.
- Q2_0 runs on stock llama.cpp from b11556. *"Older stock builds load Q2_0 without any warning and produce
  garbage"*; the owner's Ollama produced sound output, so his build reads it.

**Vigil before this change:**
- Every turn ran at temperature 0. Qwen-family model cards warn that greedy decoding on a reasoning model can cause
  endless repetition.
- `think: false` was never sent (`THINK_LEVELS` held only true, low, medium and high), so "no thinking" meant the
  model's own default. For Bonsai that is `xhigh`.
- The strict JSON check ran every model at 8,192 tokens while its answers used the model's own context. Bonsai would
  have failed the check exactly as its first arena run failed, and reloaded between the check and every answer.

## 2. What the transcripts show (measured, `research/data/ai_arena/thinking/`)

Replaying each run's thinking through Vigil's watch, about one token a chunk, as Ollama streams:

| Run | Thinking | Loop rule (sentence repeats / phrase reuse) | Stopped by the 4,096 budget | Stopped for re-planning |
|---|---|---|---|---|
| Bonsai run 1 (8k context, no answer) | ~8,000 tokens | never (2 / peak 17%) | yes, at 48% | at 84% |
| Bonsai run 2 (16k, answered) | ~9,800 tokens | never (3 / peak 29%) | — | **at 26%**, its 3rd "Let's produce final" |
| Ornith 1.5 9B (held out) | ~4,650 tokens | never (2 / peak 29%) | yes, at ~71% | not matched until the phrases were widened (below) |

Phrase reuse is the PEAK share of a 300-word window over the whole replay (the rule fires at 50%); the first version
of this table gave end-of-run shares (4%, 17%), which understated how close the runs come (Fable's review, section 8).

- **Neither Bonsai run is a degenerate loop.** Its failure is RE-PLANNING: run 2 announced its final answer 14
  times. By its third announcement (26% of the way) it had both intervals, the tests, the limitations and the outline.
- **Announcement phrasing is model-specific.** Held out on Ornith, the Bonsai-built phrases matched nothing; its
  wording is "Let me write the answer". The "let me / I'll ... write / present" family was then added, so Ornith is
  no longer held out. **The budget is the control that holds for every model; re-planning is second.**
- **The loop rule** (a sentence 6+ times, or a 300-word window mostly written before) fires on none of the three real
  runs, and catches a synthetic repeated sentence within 188 tokens and a repeated paragraph within ~2,160.

## 3. The design (`ai_reasoning.py`, `ai_provider.py`)

1. **Every turn is streamed and watched** (`Watch`), and stopped:
   - at the model's thinking budget (`think_budget`, default 4,096);
   - at the `replan_max`-th announcement (default 3, never before 1,024 thinking tokens, and never once the answer
     has begun);
   - on a loop;
   - when the answer passes `answer_tokens`.
   Reasoning arriving inline (`<think>` in the content) is followed too. Reasoning is read for its SHAPE only (counts,
   repeats, announcements), never parsed or shown.
2. **A stopped turn is never the end.** One forced final call follows, with its OWN allowance (768 thinking + the
   answer + slack), never what the thinking left. It carries:
   - the model's own notes (the last 4,000 characters);
   - "stop deliberating: <why>. Write the final answer now";
   - the answer-only JSON shape;
   - `final_think` (default `false`, now actually sent) and the model's non-thinking sampling (`final_options`).
   If that call is stopped too, the answer says so ("kept reasoning past its budget and gave no answer, even when
   asked to answer at once"), with both calls' figures. Never silence, never another model.
3. **The budget is told at the start of every turn**, so a model can finish on its own. Whether it does is measured,
   not assumed (section 5).
4. **The context is budgeted.** A setting is refused when its prompt room (the context less thinking budget + answer
   + slack) falls under 7,168 tokens -- the system prompt with the tools, the question and ONE tool result at its
   largest (~17,000 characters). An unset budget is fitted to the context (12,288 gives 2,816; 8,192 is refused: it
   cannot hold one result beside any budget). The answer loop's prompt cap is that room, no longer the whole context (it
   counted the generation's room as prompt room). At the default (16,384 with a 4,096 budget) the cap is ~25,000
   characters: one full-size result always fits, and a SECOND read is refused "the context is full" when the first
   was over ~10,000 characters -- the model is told to answer from what it has. Run 1's failure was exactly this: one
   8,192-token context shared by thinking and answer. (Corrected 2026-12-09: the first version kept 4,096 tokens, which
   left an approved 8,192 context room for no tool result at all -- Fable's review, section 8.)
5. **Sampling per model** (`options`, `final_options`): temperature, top_p, top_k, min_p, presence, frequency and
   repeat penalties, and a seed, each checked by name and range. A model with none keeps temperature 0 and seed 7, as
   before, and the probe warns when that is greedy decoding on a reasoning model.
6. **Structured output is enforced at both stages:** the step shape on every turn, the answer-only shape on the
   forced one. Ollama's own length stop with no JSON is treated as a stop (forced final), not a parse error.
7. **The JSON check runs as answers run** (the model's own context, options and controls), counting forced answers.
8. **Every answer carries `usage`:**
   - each call's thinking and answer tokens, announcements, phrase reuse and why it stopped;
   - Ollama's load time, prompt tokens and CACHED prompt tokens, and generation figures;
   - the forced count.
   The page shows "Thinking N tokens · answer forced: <why> · prompt N tokens, M from the cache · model load S s". The
   benchmark adds thinking per answer, forced answers, and answers that never came.

## 4. Prompt overhead and caching: what the arena's figures can and cannot say

- **The prompt speeds** (1.8, 3.2, 11.3, 19.4, 258 and 303 tokens/s) all came from 100–250-token prompts. They are
  start-up costs, not throughput.
- **The same 151-token Bonsai prompt read 19.4 tokens/s warm and 303 after a reload.** The cause is not known (an
  interactive session's history, cache reallocation and the GPU's clock state are candidates), and nothing should be
  extrapolated from either figure.
- **Vigil now measures this in two ways:**
  - every real answer records load time, prompt tokens and cached prompt tokens per call;
  - the probe (below) measures a COLD load, a warm repeat, a ~4,000-token prompt twice (the second shows caching), and
    whether a different `num_ctx` reloads the model.
- **Keep one `num_ctx` for a model everywhere** (check, benchmark, answers): Vigil now does. Whether Ollama reloads
  on a change is measured, not assumed.

## 5. The probe: verifying a model before it is offered (`ai_probe.py`)

`python pc_worker.py --ai-probe <model>`, on the PC, on demand. It is idle work: it stands aside for Vigil's jobs and
holds the "ai" marker.

**Identity.** `/api/show`: capabilities, the `think` values and default, family, quantization, the model's context
length.

**Resources.**
- The file size, then a cold load (unloaded first) and a short answer.
- `/api/ps`: the loaded size, the GPU share, and the context cache measured, giving the `kv_gb` to set.
- A warm repeat; a long prompt twice; half the context, to see whether the model reloads.

**Thinking controls.**
- One reasoning question at each `think` value the model reports, plus its default and `false`: the thinking tokens
  each spends, and whether `false` really stops it.
- A 256-token cap, to see Ollama stop it with no answer.

**The transition test** (ChatGPT's point).
- The arena question through Vigil's own answer loop, at budgets of 1,024, 2,048, 4,096 and the configured budget,
  three seeded attempts each.
- Per budget: finished on its own / forced and answered / NO ANSWER, thinking tokens, median and worst time.
- Every answer is saved (`pc-simcache/ai/probe-<model>.json`) for grading on the arena rubric: the grounded text, the
  model's OWN text before grounding (`text_raw`) and the sentences grounding removed -- a computed interval is not in
  the question, so grounding removes it, and the rubric grades exactly that (corrected 2026-12-09). That grading is the
  test of whether a short-thinking answer loses quality against Bonsai's 10,000-token answer; section 2's 26% suggests
  not, but that is a hypothesis.

**The strict JSON check**, under the controls.

**PASS needs** a short structured answer, the JSON check, and **an answer on every attempt at the configured budget**.
An attempt with no answer fails that setting; it is never averaged away. Everything else is reported as a warning:
- under 95% on the GPU;
- a configured `think` the model does not list;
- `false` not honoured;
- greedy decoding on a reasoning model;
- a reload on a context change;
- a context cache larger than vigil-pc.cfg's `kv_gb`.

The PC keeps the verdict against the model's DIGEST and the SETTINGS it was reached under (`ai_resources.settings_sig`:
the reasoning controls, the check's and the probe's versions) -- a changed budget, context or sampling is a new
verdict to earn. The lane reads a verdict another process wrote (the command-line probe) at its next look, and a save
merges, never overwrites. The site's copy goes to the benchmark log without the long answers or the raw text, and the
AI page's probe card shows it. The probe stops at `PROBE_MAX_S` (90 minutes; it prints its worst case first), and an
attempt skipped by that cap, one that raised or one that came back empty is NO answer.

## 6. Bonsai as an experimental Arena candidate (not deployed)

Nothing downloads, approves or enables a model. The owner's steps:
1. Copy the `ai_models_experimental_example` entry from `vigil-pc.cfg.example` into vigil-pc.cfg's `"ai_models"`. It
   carries `"experimental": true`, the card's sampling, `think: "medium"`, a 4,096 budget, a 16,384 context and
   `kv_gb` 2.0 as starting points.
2. Run `python pc_worker.py --ai-probe hf.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF:Ternary-Bonsai-2.5-27B-Q2_0.gguf`.
3. Read the verdict, the warnings (set `kv_gb` from the measured cache, and `think` from the values Ollama lists) and
   the transition table. Send the saved answers for grading.
4. Until the probe passes for the digest installed, the model is listed but NOT offered. After it passes, it is
   offered as "🧪 experimental" and is still never the default.

## 7. Open, and how each is decided

- **Does Ollama pass `think: "medium"` to Bonsai's template?** `/api/show`'s values and the per-level thinking counts
  say.
- **Does `false` stop it?** The card names no switch. If not, the forced final answer thinks within its 768-token
  allowance; the probe's no-answer count says whether that is enough.
- **Do forced answers keep their quality?** The saved answers, graded on the rubric.
- **The announcement phrases** were fitted on two models. A new model's probe shows its own re-planning count; the
  budget is the backstop either way.
- **The three approved models keep temperature 0** until each has its card's sampling set and has been probed. The
  probe warns where that is greedy decoding on a reasoning model.

Guards: `tests/guards_auto_ai_reasoning.py` (RS1–RS9). Also `guards_auto_ai.py` AI10 (the lane passes the controls;
the JSON check runs at the model's own context).

## 8. Reviews (2026-12-09): what two reviewers found, and what changed

An Opus reviewer and a Fable reviewer read the staged batch (read only). Both said DO NOT PUSH. The orchestrator
checked every finding against the code before changing anything. Each one below held, and each now has a guard that
fails on the old behaviour.

| # | Finding | Fixed by | Guard |
|---|---|---|---|
| O1 | An empty forced answer was accepted ("No answer could be supported", `error` None), and the probe counted it as a transition | `run_turn` raises `NoAnswer` ("the forced answer was empty"); an empty answer of the model's own is the error "empty answer" | RS4 |
| O2 | A `</think>` split across chunks was never found, so the answer was counted as thinking | the tag's possible start is held for the next chunk | RS2 |
| O3 | A final-answer phrase ending exactly at a chunk's end was counted ("final" \| "ized") | a match at the buffer's end waits for the next chunk | RS2 |
| O4 | The probe had no overall time cap | `PROBE_MAX_S` 90 min, its worst case printed first | RS7 |
| O5 | `think: 1` / `final_think: 0` passed validation (`1 == True`) | booleans by type, or a named level | RS5 |
| O6 | An attempt that raised was dropped from the probe's verdict | every attempt at the configured budget must have answered | RS7 |
| O7 | One sum on the page was not forced to numbers | `Number()` | (display) |
| S1 | The 4,096-token prompt room could not hold one tool result: an approved 8,192 context refused every tool and answered from nothing | `PROMPT_ROOM_MIN` 7,168, derived from the real need | RS5 (a 60,000-character payload read at the smallest approved setting) |
| S2 | The JSON check and the probe passed a model that is stopped on every turn and forced to "I cannot tell" | the two tool turns must ASK for a tool, unforced; a forced answer that read no data carries a notice | RS8, AR7, RS4 |
| S3 | A cancel mid-stream read as "the model answered outside its JSON shape" | an early end is told as cancelled / deadline / "ended before it finished"; an error line is surfaced | RS3 (real socket) |
| S4 | A probe verdict written by the command line did not reach the running lane, and the lane's save could erase it | read-merge-write by `at`; the lane re-reads on a changed mtime | RS9 |
| S5 | A JSON check that failed for the machine (Ollama down) failed the model's digest for good; 600 s for five turns | machine failures leave it unjudged (ok None); each turn on the model's own `timeout_s` | RS8, AR7, AI10 |
| S6 | The probe saved grounded answers, so the rubric could not grade the interval | `text_raw` and the removed sentences kept on the PC (never sent to the site) | RS7 |
| S7 | One failed post lost a finished answer; a failed heartbeat while waiting for memory dropped the question | the result post retried 150 s; the wait loop's beat caught | AI13 |
| S8 | Verdicts were keyed to the digest alone | keyed to digest + settings (`settings_sig`) | AR6, RS6 |
| — | A stream that stalls after a late chunk could run to ~2x its turn | a watchdog shuts the socket at the turn's end | RS3 |
| — | A forced call could think 768 tokens under a smaller turn budget | `final_budget` = min(768, the turn's budget) | RS4 |
| — | The idle JSON check loaded an experimental model before any probe | experimental models are checked only inside the owner's probe | AI13 |

Found while fixing S3: `http.client` drops `conn.sock` once a response that will close the connection arrives, so a
cancel (or the watchdog) had nothing to shut and the read waited out the stream. The socket itself is now registered.

Not changed:
- The PC's door (`/api/pc/ai/claim`, `/api/pc/ai/result`) uses the same SIM_TOKEN the workflows hold. "The automation
  token cannot read the owner's questions" is true of the `/api/ai/*` routes only. A token holder could claim a
  question. This is by design (one PC token), and stated here.
- Bonsai's own effort name `xhigh` cannot be set: Ollama's `think` takes true / false / low / medium / high.

### 8.1 Addendum, 2026-12-09 (later): the arena batch's review, and the owner's deadline concern

Fable reviewed the arena runner and the Phase D gates. Its two blockers and ten serious findings are listed, each with
its fix and guard, in `research/reports/ai_next_steps.md` section 4. Two of them changed code described here:

- **The deadline is the whole answer's.** Before, each turn received the full `timeout_s`, so three tool turns and a
  forced call could run well past it. Now:
  - every turn gets the time LEFT;
  - no turn starts with under `MIN_TURN_S` (3 s) left, and that case is an honest "deadline" failure, with usage;
  - a tool read gets the time left, at most 30 s.

  The owner asked for exactly this ("300 seconds for the complete attempt, not for each model call"). Guard AI11
  checks it behaviourally on a real clock.
- **The machine's failures are told apart.** `is_infra` classes "not answering", a stream ended early and an HTTP 5xx
  as the machine's failure, and a 4xx as the setting's own. The JSON check leaves the first kind unjudged (AR7, RS8,
  AI13: a 400 is judged, a 503 is not).
  - Fable's review 3 (B1): a turn whose request went out and then heard nothing for its whole time is the DEADLINE,
    not "not answering". The socket's own timeout fired before the watchdog and read as the machine, so the arena
    re-ran the model's slowest attempts. RS10 holds it on a real silent socket.

The two "(lane)" rows in the table above now have a behavioural guard (AI13): the result post retried and then
reported undelivered, and an experimental model skipped by the idle check. AI13 also covers the state refresh,
standing aside for another process's model use, Ctrl+C cancelling and unloading, and the backoff after a machine
failure.
