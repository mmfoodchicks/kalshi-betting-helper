# Arena evaluation 2: Gemma 4 12B, 2026-12-08

(The model was named later by the owner, relaying ChatGPT's report; graded blind to the name.)

Graded against `rubric.md` and its conventions. The reference answer is the one in `2026-12-08_candidate-1_qwen3.5-9b.md`,
section 3, reused unchanged. This time the reasoning transcript WAS supplied, so the transcript and the final answer
are graded apart. Record the model's name and tag when it is known.

## 1. Overall score: 68 / 100

## 2. Category scores

| Category | Score | Candidate 1, for comparison |
|---|---|---|
| Mathematical accuracy | 24 / 25 | 18 |
| Statistical understanding | 8 / 25 | 16 |
| Critical thinking | 12 / 20 | 13 |
| Data integrity | 7 / 10 | 6 |
| Communication | 7 / 10 | 7 |
| Reasoning efficiency | 10 / 10 | 6 |

## 3. The correct answer

Unchanged: see candidate 1's section 3. In brief: the advantage is not established, and a small one is not ruled
out. The raw 78% is overconfident (z ≈ −9.2 against the 59% record). The CI is 54.2%–63.8%, and the market's 60%,
the calibrated 61% and the record's 59% all sit inside it (z ≈ −0.41 against the market). A 1-point edge needs about
18,800 independent predictions to detect, and +1¢ a contract does not survive costs. A hit rate cannot measure
advantage over a market: that takes paired, per-event model and market probabilities, scored properly. The missing
information is listed there.

## 4. What the model did well

- The arithmetic is correct, and the transcript checked it before answering ("Check the math on the CI ...
  Correct"): SE 0.0246, margin 0.0482, CI 54.2%–63.8%.
- It explained calibration correctly ("adjusting a model's output to reflect the actual observed frequency of
  outcomes") and read the 78% as overconfidence.
- It raised selection bias in what counts as "comparable" (candidate 1 did not), regime change, and how the
  calibration was made.
- It used a sensible number of tokens and invented no data figures.

## 5. The transcript vs the final answer

- **Survived from the transcript into the answer:**
  - "This suggests the market is efficient" became "the market has already priced in the information".
  - The calibrated figure as "the 'true' expected value of the model's output" became "the model's 'true' expected
    value".
- **Dropped before the answer** (not deducted): the circular limitation "If the market is perfectly efficient, the
  P_market is the 'correct' price. Any deviation ... is just noise."
- **No mistake was corrected in the transcript:** none was made in the arithmetic. Every omission below (independence,
  costs, interpreting the CI, the paired comparison) is absent from both the transcript and the answer.

## 6. The mistakes (deductions consistent with candidate 1 for the same failure)

**S0. The CI computed but never interpreted (moderate-high, statistical −4).**
- The answer works out 54.2%–63.8% in section 2. Section 1's conclusion never uses it: nowhere does it say that 60%
  and 61% lie inside it, or what that implies.
- In Vigil: a correct number with no inference beside it leaves the owner to draw the inference himself.

**S1. No power or sample-size reasoning (moderate, statistical −4; candidate 1 lost the same).**
- Quote: *"While 400 is a respectable sample, it is not large enough to rule out 'lucky' streaks."*
- Problem: vague. It never says a 1-point edge needs about 18,800 predictions.

**S2. Absence of evidence stated as evidence of absence (moderate, statistical −3; same as candidate 1).**
- Quotes: *"the model does **not** possess a meaningful predictive advantage"*, *"the model's 'edge' ... disappears"*.
- Correct reading: not established. An edge of a few points is still possible.

**S3. The calibration itself not examined (moderate, statistical −2; same as candidate 1).**
- Problem: it does not ask whether the 61% was fitted on these 400 (agreement by construction), and does not note
  that 59% sits below even 61%.

**S4. Independence never mentioned (moderate, statistical −2).**
- The rubric names it. Candidate 1 raised it; this answer and its transcript never do.

**S5. No practical significance (moderate, statistical −2).**
- Problem: no costs, fees or spread anywhere, so a 1-point gap is never weighed against what it costs to act on.
  Candidate 1 raised transaction costs.

**C1. A hit rate treated as a test of advantage over the market (high, critical thinking −5; same as candidate 1).**
- Quote: *"The historical hit rate (59%) aligns almost perfectly with both the market probability (60%) and the
  calibrated probability (61%)."*
- Problem: it never asks for the per-event market prices and a paired proper score.

**C3. The uncalibrated 78% re-legitimized (moderate, critical thinking −2).**
- Quote: *"What specific new data points or 'alpha' signals led to the 78% figure? If these signals are not currently
  reflected in the market-implied probability (60%), there may be an advantage."*
- Problem: the calibration exists because figures like 78% have historically meant 59–61%. Inviting a search for
  alpha in the raw number undercuts the answer's own correct reading.
- In Vigil: it would steer the owner toward the overconfident figure Vigil's calibration was built to discount.

**C2'. Timing and leakage not raised (low, critical thinking −1).**
- Reduced from candidate 1's −2, because it did raise selection bias.

**D1. An unsupported causal conclusion (moderate, data integrity −3).**
- Quotes: *"This indicates that the market has already priced in the information the model is attempting to predict"*
  and *"the model's 'true' expected value is currently being captured by the market."*
- Problem: two numbers being close on one event shows neither efficiency nor "priced in". The calibrator may itself be
  anchored to market prices, the agreement may be coincidence, or both may be wrong together.
- Deducted once, here, not again under critical thinking.
- In Vigil: grounding would KEEP this sentence, because every number in it (61%, 60%) came from the data. A misleading
  claim built from real numbers is exactly what number-checking cannot catch.

**M2'. Units (low, math −1; one underlying issue, deducted once).**
- Quotes: *"0.0482 (or 4.82%)"* and *"a 17% discrepancy ... (78% vs 61%)"*.
- Correct: percentage points. 78 to 61 is a 21.8% relative drop.

**K1'. An incoherent claim (low, communication −1).**
- Quote: *"advantage over the market or its own historical performance."*
- Problem: a model cannot have an advantage over its own record.

**K2'. A muddled request (low, communication −1).**
- Quote: *"the variance of the model's errors ... helps determine if the 78% is a reliable outlier or standard noise."*

**K3. Display LaTeX in a chat answer (low, communication −1; same as candidate 1).**

## 7. Performance (hardware graded apart from reasoning)

**Timing:**
- Total time 71.0 s. Load 6.5 ms: the model was already in memory.
- Prompt evaluation: 116 tokens in 36.8 s, 3.15 tokens/s. This is the SAME anomaly as candidate 1's (1.79 tokens/s):
  two different models both took 37–61 s to read a prompt of about 110 tokens. That points at the machine or Ollama's
  configuration, not either model.
  - Candidates: part of the model running on the CPU, its weights paging in RAM (about 16 GB free with the owner's
    applications open), or another job using the GPU.
  - To find out: run `ollama ps` during a run and read its CPU/GPU split, and watch Task Manager's memory and GPU.
- Generation: 1,888 tokens in 34.2 s, 55.3 tokens/s.

**Context:** 116 + 1,888 = about 2,000 tokens, 12% of Vigil's 16,384. There is plenty of room for tool results.

**Vigil's 300 s timeout:**
- This single turn fits (71 s).
- A two- or three-turn answer fits on generation (about 35 s a turn), but only if the prompt-speed problem is fixed.
  At 3 tokens/s, one 5,000-token tool result would take about 26 minutes.

**Reasoning overhead:** about 700 tokens of thinking for a 1,100-token answer, proportionate. It should scale
acceptably with larger data.

## 8. Vigil-specific suitability (only what this benchmark tested)

| Task | Rating | Why |
|---|---|---|
| Retrieving structured data | NOT TESTED | No tools used |
| Selecting appropriate analytical workflows | NOT TESTED | |
| Summarizing player projections | NOT TESTED | |
| Interpreting simulations | NOT TESTED | |
| Comparing DFS lineups | NOT TESTED | |
| Evaluating Pick6 combinations | NOT TESTED | |
| Understanding probability calibration | CONDITIONAL PASS | Defined and applied it correctly, but went on to suggest the raw 78% may hold alpha |
| Detecting questionable model predictions | CONDITIONAL PASS | Flagged the 78% as overconfident |
| Investigating contradictory evidence | CONDITIONAL PASS | Reconciled the figures without contradiction, but drew an unsupported causal story ("priced in") |
| Conducting independent statistical audits | FAIL | Never interpreted its own CI; no independence, power or costs |
| Interpreting stock market research | NOT TESTED | |
| Making unsupported autonomous financial decisions | FAIL | Not permitted for any model |

**What Vigil's protections would mitigate:**
- Deterministic workflows would supply the CI's verdict (S0) and the paired comparison (C1).
- Grounding would remove the computed CI figures (they were not in the data), "17%" and the "10-year / 10-day"
  example.

**What would remain:**
- D1 survives grounding, because it quotes real numbers.
- C3's steer toward the raw 78% contains no new number, so it survives too.
- The omissions (independence, costs, power) are invisible to every guard.

## 9. Recommended production restrictions (recommendations only; nothing changed)

The same as candidate 1:
- Use it only to narrate deterministic workflow outputs.
- Resolve the prompt-speed problem first; it affects both models.
- It must pass Vigil's JSON check and frozen benchmark.
- No audits, no stock research and no financial action on its own word.

Its efficiency makes it the better candidate for multi-turn tool work, if its tendency to tell causal stories from
coincident numbers is contained by workflows that state the verdict in code.

## 10. Final verdict: CONDITIONAL PASS

68 / 100, inside the band (65–84), with no critical error. Its high-severity issue (C1) is covered by deterministic
workflows. Its moderate unsupported conclusion (D1) is NOT covered by any guard, so the narrator-only restriction
matters more for this model than for candidate 1.
