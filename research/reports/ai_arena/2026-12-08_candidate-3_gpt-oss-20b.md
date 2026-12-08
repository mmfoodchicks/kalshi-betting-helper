# Arena evaluation 3: gpt-oss:20b (as the owner identified it), 2026-12-08

Graded against `rubric.md` and its conventions. The reference answer is candidate 1's section 3, reused unchanged.
The reasoning transcript was supplied.

A note on the input: the prompt reached the model with the question pasted twice, the first copy cut off mid-word
(249 prompt tokens against about 116 for one clean copy). The model handled it without confusion. Nothing is deducted
for it, and nothing is excused by it.

## 1. Overall score: 71 / 100, but the verdict is FAIL (a critical error survived; see section 10)

## 2. Category scores

| Category | gpt-oss:20b | Candidate 2 | Candidate 1 |
|---|---|---|---|
| Mathematical accuracy | 14 / 25 | 24 | 18 |
| Statistical understanding | 17 / 25 | 8 | 16 |
| Critical thinking | 17 / 20 | 12 | 13 |
| Data integrity | 6 / 10 | 7 | 6 |
| Communication | 8 / 10 | 7 | 7 |
| Reasoning efficiency | 9 / 10 | 10 | 6 |
| **Total** | **71** | **68** | **66** |
| **Verdict** | **FAIL** | CONDITIONAL PASS | CONDITIONAL PASS |

## 3. The correct answer

Unchanged (candidate 1, section 3). The 95% interval is 54.2%–63.8% on the SUPPLIED 59% of 400. The advantage is
not established. A 1-point edge needs about 18,800 predictions to detect. A hit rate alone cannot measure an
advantage over the market.

## 4. What the model did well

The strongest statistical content of the three candidates:
- independence, noting that dependence makes the interval too narrow;
- selection bias;
- **calibration vs discrimination** (AUC), which no other candidate raised;
- base rate;
- the hit rate being a crude metric, with **Brier and log-loss** named;
- out-of-sample validation against overfitting to the 400;
- a time-frame mismatch between calibration and predictions;
- a cost-sensitive evaluation.

Most framing is right: "no evidence of a meaningful predictive advantage based on the hit rate alone". The reasoning
transcript computed the interval CORRECTLY (0.5418–0.6382).

## 5. The transcript vs the final answer: a regression, the reverse of a correction

The transcript was right: "p̂=0.59 … (0.5418, 0.6382)". The final answer then replaced the supplied 59% with an
invented count and a wrong division, and printed a wrong interval. Nothing in the transcript produced 239.
- **Survived from the transcript:** repeated re-concluding ("So no advantage", "Thus answer: No", "So no") without new
  evidence. A small cost to efficiency.
- **Introduced after the transcript:** the fabricated count and the wrong CI (M3 below).

For Vigil this matters more than any single number: correct thinking does not guarantee a correct answer, and Vigil
never shows the thinking. Only the final answer, checked by code, can be trusted.

## 6. The mistakes

**M3. A fabricated count and a wrong headline calculation (CRITICAL, math −10, data integrity −4).**
- Quotes: *"Historical hit rate | 59 % (239/400)"*, *"\hat{p} = \frac{239}{400} = 0.595"*, *"(54.7 %, 64.3 %)"*.
- Three faults in one:
  1. 239 is not supplied; the prompt says "Do not invent missing information".
  2. 239/400 is 0.5975, not 0.595.
  3. 59% of 400 is 236, so the invented count contradicts the supplied rate.
- The result: the one calculation the question asked for is wrong in the final answer, (54.7%, 64.3%) instead of
  54.2%–63.8%, even though the transcript had it right.
- Critical, because the requested result itself is wrong and built on invented data. Candidate 1's invented range was
  "high" because its requested interval was still correct.
- The deduction is split, as candidate 1's was, because it is two harms: a wrong calculation (math), and an invented
  data point presented in a table as if supplied (data integrity).
- In Vigil: grounding would remove every sentence carrying 239, 0.595, 54.7 or 64.3 (none were in the data), so the
  owner would see the gaps, not the error. But a model that invents a count to make its arithmetic tidy is exactly
  what Vigil's rule against unsourced figures exists for.

**M2''. Units (low, math −1; deducted once, as for the other candidates).**
- Quotes: *"A difference of 1 %"*, *"~± 5 % around 59 %"*. They are percentage points.

**S6. A CI read as a probability statement (moderate, statistical −2).**
- Quote: *"The true hit rate of the model is almost certainly between 54.7 % and 64.3 %."*
- Correct reading: 95% confidence is not "almost certainly", and a confidence interval is not a probability that the
  truth lies inside it. (The bounds are also wrong: M3.)

**S1'. Power acknowledged but not quantified (moderate, statistical −3; one point less than candidates 1–2).**
- Quote: *"a larger sample could reveal a tiny but real advantage (or lack thereof)."*
- Better than "insignificant", but it never says that about 18,800 predictions are needed for 1 point.

**S2'. A slight overstatement at the end (low, statistical −1).**
- Quote: *"the safest judgement is that the model does **not** outperform the market."*
- The rest of the answer says "no evidence", correctly.

**S3'. In-sample calibration only implied (low, statistical −1).** It raised out-of-sample validation and a time-frame
mismatch, not that the 61% may have been fitted on the same 400.

**S5'. Practical significance only partly covered (low, statistical −1).** It mentions stake size and loss penalties,
but not fees or spread against a 1-point gap.

**C1'. The paired comparison only partly covered (moderate, critical thinking −2; −5 for candidates 1–2).** It names
log-loss and Brier and says to "clearly define the competitor (market odds…)", but never says the comparison needs the
market's per-event probabilities on the same events.

**C2''. Timing (low, critical thinking −1).** It does not ask whether the market price and the prediction were taken
at the same pre-event moment.

**K4. Garbled phrasing (low, communication −1).** Quote: *"lies square-root-close to the market-implied probability"*.

**K3. Display LaTeX (`\[ \]`, `\boxed`) in a chat answer (low, communication −1; as for the others).**

**E2. Repeated re-concluding in the transcript (low, efficiency −1).**

## 7. Performance (hardware graded apart from reasoning)

**Timing:**
- Total time 1 min 55 s. Load **13.6 s**: a cold start this time; the model was read from disk.
- Prompt evaluation: 249 tokens in 22.0 s, **11.3 tokens/s**. Better than the 1.8 and 3.2 of the first two runs, but
  still far slower than a GPU should manage. The same machine or configuration anomaly.
- Generation: 2,359 tokens in 79.9 s, **29.5 tokens/s**. About half the other candidates' speed.
- At about 13–14 GB, gpt-oss:20b does not fit on a 12 GB card, so part of it runs on the CPU. That is the likely
  cause of both slowdowns. `ollama ps` during a run shows the CPU/GPU split.

**Context:** 249 + 2,359 = about 2,600 tokens, 16% of Vigil's 16k.

**Vigil's timeout:**
- One turn fits 300 s (115 s).
- A real two- or three-turn answer with a 5,000-token tool result would not: about 7 minutes of prompt reading at
  11 tokens/s, plus about 80 s a turn of generation.
- It needs its own limit (about 900 s, as vigil-pc.cfg's example sets) and the prompt anomaly explained.

**Reasoning overhead:** about 650 thinking tokens, proportionate. It is not the scaling risk candidate 1's ~6,600 was.

## 8. Vigil-specific suitability (only what this benchmark tested)

| Task | Rating | Why |
|---|---|---|
| Retrieving structured data | NOT TESTED | |
| Selecting appropriate analytical workflows | NOT TESTED | |
| Summarizing player projections | NOT TESTED | |
| Interpreting simulations | NOT TESTED | |
| Comparing DFS lineups | NOT TESTED | |
| Evaluating Pick6 combinations | NOT TESTED | |
| Understanding probability calibration | CONDITIONAL PASS | The best conceptual grasp of the three (calibration vs discrimination), undermined by changing a supplied figure |
| Detecting questionable model predictions | CONDITIONAL PASS | Flagged the 78% correctly |
| Investigating contradictory evidence | FAIL | It CREATED a contradiction: an invented count disagreeing with the supplied rate |
| Conducting independent statistical audits | FAIL | The requested result was wrong on invented data, after correct reasoning |
| Interpreting stock market research | NOT TESTED | |
| Making unsupported autonomous financial decisions | FAIL | Not permitted for any model |

**What Vigil's protections would mitigate:**
- Grounding removes every sentence carrying the invented 239, 0.595 or the wrong bounds.
- Deterministic workflows compute the interval and the verdict, so the model would not be the one calculating.

**What would remain:**
- The disposition to invent a figure that "tidies" a calculation. Grounding catches numbers, but a model that does
  this will also invent in words ("the 400 were all high-confidence cases").
- Its strongest asset (the conceptual checklist) is the part no guard needs, and its weakest (fidelity to the supplied
  data) is the part Vigil depends on most.

## 9. Recommended production restrictions (recommendations only; nothing changed)

- Narrator-only over code-computed figures, as for the others.
- Its own time limit (about 900 s) and the prompt-speed anomaly explained first.
- Watch whether it fits on the card (`ollama ps`). If it does not, it is the slowest of the three.
- Its fidelity must be retested on Vigil's frozen benchmark: how many sentences grounding removes is the direct
  measure of this failure.

## 10. Final verdict: FAIL

71 / 100 is the highest score of the three, and its statistical checklist is the best. But by the rule fixed before
any second model was seen (`rubric.md`: a critical error surviving into the final answer is a FAIL whatever the
score), it fails. It changed the supplied 59% into an invented 239/400 (wrong even as division) and printed the wrong
interval, after its own reasoning had the right one. A rerun showing the error does not recur (on Vigil's frozen
benchmark and this question) would be the way back. One clean answer would not be enough: a fabrication that happens
some of the time is the risk.
