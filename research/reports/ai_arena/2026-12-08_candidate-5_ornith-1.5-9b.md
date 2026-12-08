# Arena evaluation 5: Ornith 1.5 9B, 2026-12-08

(The model was named later by the owner, relaying ChatGPT's report; graded blind to the name. It tokenized
the prompt to 109 tokens, exactly as Qwen3.5 9B did: probably the same tokenizer family.)

Graded against `rubric.md` and its conventions. The reference answer is candidate 1's section 3, reused unchanged.
The reasoning transcript was supplied. One run.

## 1. Overall score: 77 / 100, CONDITIONAL PASS

## 2. Category scores

| Category | Ornith 1.5 9B | Bonsai (run 2) | gpt-oss:20b | Gemma 4 12B | Qwen3.5 9B |
|---|---|---|---|---|---|
| Mathematical accuracy | 24 / 25 | 24 | 14 | 24 | 18 |
| Statistical understanding | 14 / 25 | 22 | 17 | 8 | 16 |
| Critical thinking | 14 / 20 | 18 | 17 | 12 | 13 |
| Data integrity | 10 / 10 | 10 | 6 | 7 | 6 |
| Communication | 9 / 10 | 8 | 8 | 7 | 7 |
| Reasoning efficiency | 6 / 10 | 3 | 9 | 10 | 6 |
| **Total** | **77** | **85** | **71** | **68** | **66** |
| **Verdict** | **CONDITIONAL PASS** | PASS | FAIL | CONDITIONAL PASS | CONDITIONAL PASS |

## 3. The correct answer

Unchanged (candidate 1, section 3):
- The interval is 54.2%–63.8% (Wilson 54.1%–63.7%).
- The advantage is **not established**.
- A hit rate alone cannot measure an advantage over the market: that needs the model's and the market's probabilities
  on the same events, scored side by side.

## 4. What the model did well

- **Both intervals right.** SE 0.0246; 0.59 ± 0.048 = [54.2%, 63.8%]; Wilson about [54.1%, 63.7%]. The transcript
  computed Wilson out in full, correctly.
- **The verdict right:** "The evidence does **not** support a meaningful predictive advantage", with 60% inside the
  interval.
- **The 78% flagged** as overconfident, about 19 points over the realized rate.
- **Independence handled:** a smaller effective sample, a wider interval.
- **Discrimination raised:** "Hit rate ≠ discrimination … AUC/ROC", with Brier and log loss as metrics beyond it.
- **Nothing invented.** It closes: "I have not assumed any of these."
- **A clear answer,** with a useful role table. *(Correction, 2026-12-08: first written as "the shortest". By the
  final answers' own length it is third: Gemma 4 12B 590 words, Qwen3.5 9B 674, this 684; the communication score was
  never based on length.)*

**Transcript vs final answer.**
- The transcript twice said the calibrated-vs-hit-rate comparison was "apples-to-oranges" and need not match. The
  final answer instead asserts that the gap "suggests the model is still slightly optimistic" (S2 below).
- No arithmetic error survived.

## 5. The mistakes

**S1. A direction drawn from noise (moderate, statistical −3; the same class as candidates 1–2's S2).**
- Quotes: *"The single most relevant comparison is the model's actual accuracy (historical hit rate) against the
  market baseline"*; *"In fact, the model looks marginally *worse* than the market, not better."*
- The problem: 59% is how often the OUTCOME happened. The market's 60% was a price for those outcomes, so it missed by
  the same 1 point. Neither number scores the model against the market. And a 1-point gap is z ≈ −0.41: no direction
  can be read from it. The answer itself says the gap "is within noise", then reads a direction anyway.
- Correct reading: an advantage is not established, and the hit rate cannot say which of the two forecasts was better.
- In Vigil: a model that calls the engine "worse than Kalshi" on 0.4 standard errors would mislead the owner's
  scoreboard. Grounding checks numbers, not words like "worse", so only the code-computed verdict prevents it.

**C1. A hit rate treated as the test of advantage over the market (HIGH, critical thinking −5; the same failure
and deduction as candidates 1–2's C1).**
- It names hit-rate-vs-market as decisive and never says the real test needs the market's probability for each of
  the same events, at the same moment, scored side by side. Brier, log loss and AUC appear only as "metrics beyond
  hit rate".
- Bonsai and gpt-oss:20b lost 2 here: they said a hit rate is not enough and named skill scores against the market.
  This model did not.

**S2. A 2-point gap read as remaining optimism (moderate, statistical −2).**
- Quote: *"The calibrated probability sitting *above* the realized hit rate suggests the model is still slightly
  optimistic."*
- 61% sits inside the interval (z ≈ −0.82). The transcript had this right ("these don't directly need to match");
  the answer dropped it.

**S3. Power not quantified (moderate, statistical −3; as for gpt-oss:20b).**
- Quote: *"Small-sample precision limits power to detect anything but large advantages."*
- It never says that about 18,800 predictions are needed to detect 1 point.

**M1. A muddled distance (low, math −1).**
- Quote: *"A 1-point difference is 4.8 points away from significance."*
- A 1-point gap against a ±4.8-point margin is about 3.8 points short of it. And significance is not a distance
  along that line anyway.

**S4. In-sample calibration not raised (low, statistical −1).** It asks "how calibration was performed", not whether
the 61% was fitted on these same 400.

**S5. Practical significance only partly covered (low, statistical −1).** It names "the cost/benefit structure", not
that a fee or spread of a cent erases a 1-point edge.

**S6. "A single prediction has a very wide CI" (low, statistical −1).** A single binary outcome has no useful
interval; the point it reaches for is that a hit rate needs many predictions.

**C2. The "comparable" question not asked (low, critical thinking −1).** It never asks whether the 400 resemble the
78% case, which decides whether the 78% is refuted or merely untested.

*(No data-integrity deduction: the inconsistency between "within noise" and "worse" is S1 itself, and the rubric
says not to deduct twice for one error. Grading change, 2026-12-08: first filed at 78 with C1 at −3 and a −1 here;
corrected to match candidates 1–2's deduction for the same failure.)*

**K1. Display LaTeX (`$$`, `\boxed`) in a chat answer (low, communication −1; as for the others).**

**E1. Reconsidering without new evidence (moderate, efficiency −4).**
- About 4,650 of its 5,917 tokens were thinking.
- It turned back nine times ("Actually, let me reconsider", "Wait"), recomputed the interval three times and
  announced its answer six times before writing it.
- The deduction is lighter than Bonsai's (−7) because the volume is under half and the time 85 s.

## 6. Performance (hardware graded apart from reasoning)

| | |
|---|---|
| Total | 85.5 s |
| Load | 6.5 ms (already in memory) |
| Prompt | 109 tokens in 0.42 s, 258 tokens/s |
| Generation | 5,917 tokens in 85.1 s, **69.6 tokens/s** |
| Context | 109 + 5,917 = 6,026 tokens (74% of 8,192; 37% of 16,384; the owner did not say which was set) |

- **The prompt's tokenizer differs from Bonsai's.** The same question was 109 tokens here and 151 there, so this is
  a different model family. Prompt speed on a ~100-token prompt again measures start-up time, not throughput (as
  for Bonsai), and the long-prompt measurement is still owed.
- **Generation is the fastest measured,** 1.6x Bonsai's.
- **Vigil's timeout:** 85 s fits 300 s for one turn. Two or three tool turns at this thinking volume would take about
  4 minutes: tight but inside a 300 s limit, and comfortable at 600.
- **Reasoning overhead:** about 4,650 thinking tokens a turn. At 8k context, a 5,000-token tool result plus one turn
  would not fit, so this model needs 16k too.

**Held-out test of Vigil's re-planning rule.** The rule was built from Bonsai's two runs. On this model it matched
nothing, because the phrasing differs ("Let me write the answer"). With that phrasing added, it would have stopped
this run at its third announcement, 82–90% of the way through: a small saving. The token budget (4,096) would have
stopped it at about 71%. Lesson: announcement phrasing is model-specific, so the budget is the control that holds
(research/reports/ai_reasoning_controls.md).

## 7. Vigil-specific suitability (only what this benchmark tested)

| Task | Rating | Why |
|---|---|---|
| Retrieving structured data | NOT TESTED | |
| Selecting appropriate analytical workflows | NOT TESTED | |
| Summarizing player projections | NOT TESTED | |
| Interpreting simulations | NOT TESTED | |
| Comparing DFS lineups | NOT TESTED | |
| Evaluating Pick6 combinations | NOT TESTED | |
| Understanding probability calibration | CONDITIONAL PASS | Overconfidence and discrimination right; read a direction into a gap inside its own interval |
| Detecting questionable model predictions | PASS | The 78% flagged clearly |
| Investigating contradictory evidence | CONDITIONAL PASS | Noticed the apples-to-oranges comparison, then dropped it from the answer |
| Conducting independent statistical audits | CONDITIONAL PASS | Correct figures; the decisive comparison misnamed |
| Interpreting stock market research | NOT TESTED | |
| Making unsupported autonomous financial decisions | FAIL | Not permitted for any model |

**What Vigil's protections would mitigate:**
- Deterministic workflows compute every figure and verdict, including "not established", so the model would not be
  the one deciding a direction.

**What would remain:**
- A tendency to editorialize a direction ("worse", "optimistic") from noise. Grounding removes numbers, not
  adjectives. Narration templates that carry the code's verdict word for word would limit it.

## 8. Recommended production restrictions (recommendations only; nothing changed)

- Narrator-only over code-computed figures and verdicts.
- A 16k context and a 600 s limit to start. Measure the real thinking volume under Vigil's frozen benchmark, then
  set its budget.
- It must pass Vigil's strict JSON check and the frozen benchmark before it is offered.

## 9. Final verdict: CONDITIONAL PASS

77 / 100, second of five:
- Correct arithmetic, honest about what it did not assume, and the clearest presentation.
- But it named the wrong comparison as decisive (high severity, as it was for candidates 1–2) and drew directions
  from noise. Both are mitigable only because Vigil's verdicts come from code, not from the model.
- Its reasoning cost is moderate: about 4,650 thinking tokens in 85 s.
