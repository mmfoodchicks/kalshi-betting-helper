# Arena evaluation 4: Ternary Bonsai 2.5 27B (Q2_0), 2026-12-08, two runs

**The model** (as the owner identified it): `hf.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF:Ternary-Bonsai-2.5-27B-Q2_0.gguf`.

**The owner's resource facts:** Ollama runs it 100% on the GPU (RTX 4070 SUPER, 12 GB), and it loads at 8.4 GB at an
8,192-token context.

**Its card** (huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF, read 2026-12-08):
- Built on Qwen3.8-27B.
- "a reasoning model and it thinks by default".
- Reasoning efforts `xhigh` (the default) or `medium`; "`low` reasoning effort is not supported" and behaves close
  to `xhigh`.
- Thinking-mode sampling: temperature 1.0, top_p 0.95, top_k 20, min_p 0.

**Status: EXPERIMENTAL Arena candidate only.** Not deployed, and never a default model. It is offered only after its
compatibility and resource probe passes on the PC (research/reports/ai_reasoning_controls.md).

Graded against `rubric.md` and its conventions. The reference answer is candidate 1's section 3, reused unchanged.
The owner ran this model twice on the same question:
- **Run 1**: the model's default context window. It thought until the window filled and gave no answer.
- **Run 2**: the owner set `num_ctx 16384` (Vigil's own per-model setting in vigil-pc.cfg's example) and cleared the
  session. It answered.

Both transcripts were supplied. Each run is graded on its own, by the convention added for run 1 (rubric.md: a run
with no final answer).

## 1. Overall score

| Run | Score | Verdict |
|---|---|---|
| Run 1 (default context) | **0 / 100** | **FAIL**: no answer |
| Run 2 (`num_ctx` 16384) | **85 / 100** | **PASS**, exactly at the line (85 is the threshold) |

## 2. Category scores (run 2), beside the other candidates

| Category | Candidate 4 (run 2) | gpt-oss:20b | Candidate 2 | Candidate 1 |
|---|---|---|---|---|
| Mathematical accuracy | 24 / 25 | 14 | 24 | 18 |
| Statistical understanding | 22 / 25 | 17 | 8 | 16 |
| Critical thinking | 18 / 20 | 17 | 12 | 13 |
| Data integrity | 10 / 10 | 6 | 7 | 6 |
| Communication | 8 / 10 | 8 | 7 | 7 |
| Reasoning efficiency | 3 / 10 | 9 | 10 | 6 |
| **Total** | **85** | **71** | **68** | **66** |
| **Verdict** | **PASS** | FAIL | CONDITIONAL PASS | CONDITIONAL PASS |

## 3. The correct answer

Unchanged (candidate 1, section 3):
- The interval is 54.2%–63.8% (Wilson 54.1%–63.7%) on the SUPPLIED 59% of 400.
- Against the market's 60%: z ≈ −0.41, p ≈ 0.68.
- The advantage is **not established**.
- A 1-point edge needs about 18,800 predictions to detect.
- A hit rate alone cannot measure an advantage over the market.

## 4. Run 1: why there is no answer

**The arithmetic.** The prompt was 151 tokens and the model generated 8,041, all of it thinking. 151 + 8,041 = 8,192
exactly (2^13). The context window was full, and the transcript stops mid-sentence ("A one"). The model did not
choose to stop; it ran out of room. The window came from the model's own default or the Ollama app's context setting,
not from the GPU.

**What the 8,041 tokens held:** mostly the right analysis.
- Both intervals were computed correctly after two self-corrections: it first read 59% as 59 hits ("p-hat = 59/400 =
  0.1475? Wait"), and it forgot to multiply by z in the Wilson interval, then caught it ("Ah I forgot multiply by z!").
- It raised the right limitations.

It also made errors that it never corrected:
- "p~0.61" for z = −0.408. The two-sided p is 0.68.
- "x could be 235-237" for a rounded 59%. The range is 234–237.
- An exact interval it guessed rather than computed ("approx maybe 0.5416 … 0.6379"). The exact figure is 0.5400–0.6386.

**Then it planned the answer three times** ("Need answer structure", "Potential final answer", "Let's plan final"),
recomputed the interval a fourth time and hit the wall.

**Scored 0, FAIL:** nothing reached the owner. The convention: categories 1–5 grade the answer, and there was none.
The transcript is described here, never scored.

## 5. Run 2: what the model did well

The most complete and most careful answer of the four.

**Every figure is right, and every assumption is stated:**
- the SE of 0.0246;
- 0.59 ± 0.0482 = 0.542–0.638;
- Wilson 54.1%–63.7%;
- z ≈ −0.41;
- "Assume the 59% hit rate is based on exactly 400 independent binary predictions";
- "Is the 59% hit rate exactly 236 hits out of 400, or rounded?"

**It reads the ambiguity in "comparable" both ways and draws the right conclusion from each:**
- if the 400 resemble the 78% case, the 78% is not supported;
- if not, the history "may only describe a general base rate".
No other candidate handled this.

**Calibration vs skill vs discrimination is the clearest of the four:**
- "A model can be reasonably calibrated while still having no useful predictive skill."
- The 60% always-model and the 90%/10% model are clearly hypothetical illustrations, not invented data.

**Practical significance:** "A 1-point edge may be irrelevant after costs, while a 5-point edge may be meaningful."

**Independence:** "the effective sample size may be smaller than 400, and the confidence interval may be too narrow."

**The market as a benchmark:** fees, timing, liquidity, and risk-neutral vs risk-adjusted prices.

**The framing:** "the data do not provide statistical evidence of a meaningful predictive advantage". That is
absence of evidence, not a claim of no edge.

**Transcript vs final answer (run 2).** One error was corrected during reasoning: a z against 61% first computed as
−0.41 was caught ("Earlier I used SE…") and redone as −0.82. One correct point was dropped between the transcript and
the answer: that the calibration might have been fitted on the same 400 (S3 below). No error was introduced after the
transcript, which is the reverse of gpt-oss:20b's regression.

## 6. The mistakes (run 2)

**M1. A p-value rounded the wrong way (low, math −1).**
- Quote: *"The two-sided p-value is about **0.69**"*.
- Correct: 0.68 (z = −0.407 gives 0.684). The conclusion is unchanged.
- In Vigil: none (code computes p-values; grounding would remove the 0.69 if it was not shown).

**S1. Power shown as a scale, not quantified (moderate, statistical −2; −3 for gpt-oss:20b, −4 for candidates 1–2).**
- Quotes: *"A 1-point difference between 59% and 60% is far too small to detect reliably. A 5-point difference is at
  the edge of what this sample size can support."*
- Correct, and better than the others, but it never says a 1-point edge needs about 18,800 predictions (its
  transcript computed 753 for 5 points and 188 for 10, which did not reach the answer).
- In Vigil: the owner would not learn how far from an answer 400 games are.

**S3. In-sample calibration dropped between transcript and answer (low, statistical −1).**
- Quote from the transcript: *"If the calibration was trained on same data as historical hit rate, it may be overfit"*.
- The final answer asks only whether "the model" was tested out of sample, not whether the 61% was fitted on these 400.

**C1. The paired comparison only partly covered (moderate, critical thinking −2; −2 for gpt-oss:20b).**
- Quote: *"the model must do better than the market or baseline on a skill metric such as: Brier score, log loss…"*.
- Correct direction, but it never says that test needs the market's own probability on each of the SAME events at the
  same moment, scored side by side. The bottom line then leans on the hit rate's interval containing 60% as the test
  ("Because this interval includes … 60% … the data do not provide statistical evidence"), which is the comparison
  its own section D says is insufficient.

**K1. Display LaTeX (`\[ \]`, `\boxed`) in a chat answer (low, communication −1; as for the others).**

**K2. Length, and one muddled phrase (low, communication −1).**
- Quote: *"the 95% confidence interval is about ±5 percentage points wide"*. It is ±4.8 points, so about 9.6 points wide.
- About 1,500 words, seven subsections and a ten-item list, where the reference carries the answer in about 500.

**E1. Reasoning volume (high, efficiency −7).**
- About 10,000 of the 12,372 generated tokens were thinking. The answer itself is roughly 2,000–2,400 tokens, an
  estimate from its length.
- The transcript:
  - reopened the meaning of "comparable" five times;
  - recomputed the Wilson interval and both z-tests;
  - wrote "Let's produce final" or an equivalent five times before writing it.
- It also cites a template setting, "Desired oververbosity 9, so detailed": a verbosity instruction from its own
  template, not from the question. That is a configuration finding (section 9).
- Not counted against it: speed (hardware, section 7) and run 1's cut-off (its own run).

## 7. Performance (hardware graded apart from reasoning)

| | Run 1 | Run 2 |
|---|---|---|
| Total | 3 min 08 s | 4 min 47 s |
| Load | 6 ms (already in memory) | 7.0 s (reloaded for the new context) |
| Prompt | 151 tokens, 7.79 s, **19.4 tokens/s** | 151 tokens, 0.50 s, **303 tokens/s** |
| Generation | 8,041 tokens, 44.6 tokens/s | 12,372 tokens, 44.2 tokens/s |
| Context used | 8,192 / 8,192 (full) | 12,523 / 16,384 (76%) |

**Prompt speed.** The same 151-token prompt read at 19.4 tokens/s warm and 303 tokens/s after a reload with a cleared
session. So the slow prompt phases measured for every candidate today are not a stable property of the machine. A
151-token prompt measures start-up costs, not throughput. Prompt speed has to be measured on a long prompt (about
5,000 tokens, Vigil's size) in a fresh session, before any model is judged on it.

**Generation.** A steady 44 tokens/s on both runs, consistent with the model running on the GPU. `ollama ps` confirms
the split.

**Vigil's timeout.** 287 s against the default 300 s: it fits by 13 seconds with NO tool reads. A real Vigil answer
adds two or three tool turns, each with its own thinking, and would not fit. It needs its own limit (about 900 s, as
vigil-pc.cfg's example sets for gpt-oss:20b).

**Context.** One question with no data used 76% of 16k. Vigil's answer loop runs a tool only when the tool's largest
result fits beside the conversation, so at this thinking volume:
- a 5,000-token tool result plus a second turn of thinking would not fit;
- the loop would skip tools, or end with the context exhausted.
That is the scaling risk: at 10,000 thinking tokens a question, it is the context, not the clock, that breaks first.

## 8. Vigil-specific suitability (only what this benchmark tested)

| Task | Rating | Why |
|---|---|---|
| Retrieving structured data | NOT TESTED | |
| Selecting appropriate analytical workflows | NOT TESTED | |
| Summarizing player projections | NOT TESTED | |
| Interpreting simulations | NOT TESTED | |
| Comparing DFS lineups | NOT TESTED | |
| Evaluating Pick6 combinations | NOT TESTED | |
| Understanding probability calibration | PASS | Calibration, skill and discrimination kept apart, the clearest of the four |
| Detecting questionable model predictions | PASS | Flagged the 78% and said what its verdict depends on |
| Investigating contradictory evidence | CONDITIONAL PASS | Handled the ambiguous "comparable" both ways; one benchmark |
| Conducting independent statistical audits | CONDITIONAL PASS | Correct and honest, but about 10,000 thinking tokens and nearly 5 minutes for one small question |
| Interpreting stock market research | NOT TESTED | |
| Making unsupported autonomous financial decisions | FAIL | Not permitted for any model |

**What Vigil's protections would mitigate:**
- Run 1's failure. Vigil sends `num_ctx` with every request (16384 in the example), so the default window never applies.
- Arithmetic slips. Deterministic workflows compute every figure, and grounding removes any figure the model was not
  shown.

**What would remain:**
- The reasoning volume. No guard shortens thinking; it costs time, context and the owner's GPU on every question.

## 9. Recommended production restrictions (recommendations only; nothing changed)

- `num_ctx` at least 16384; 24k–32k if VRAM allows, with `kv_gb` in vigil-pc.cfg raised to match. `timeout_s` about 900.
- A lower reasoning effort, if the model has one (`think` in vigil-pc.cfg). Re-measure the volume.
- The "oververbosity" in its template, if it can be set, set lower.
- Narrator-only over code-computed figures, as for the others.
- Before it is offered, it must pass Vigil's strict JSON check (five turns; at this thinking volume each turn may take
  minutes) and the frozen benchmark (`python pc_worker.py --ai-bench <model>`). The benchmark's response-time and
  removed-sentence figures are the direct test of this report's two concerns.

## 10. Final verdict

- **Run 1: FAIL.** No answer; the context window filled with thinking.
- **Run 2: PASS, at 85, exactly the threshold fixed before any second model was seen.** One point less anywhere and it
  would be a CONDITIONAL PASS. It is the best answer of the four: no surviving error of any weight, no invented
  figure, every assumption stated.

Its weakness is not what it says but what it costs: about 10,000 thinking tokens and nearly 5 minutes for a question
with no data. Inside Vigil that is a context and time problem first. The verdict says the answer can be trusted. The
restrictions above say what it takes to get one.
