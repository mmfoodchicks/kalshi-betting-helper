# Vigil AI Arena, rubric version 2 (FROZEN 2026-12-08, before round 2)

Agreed by the two judges (Claude and ChatGPT) after cross-checking round 1, at the owner's request: *"Please freeze a
rubric version 2 incorporating the agreed revisions. Include a point-by-point scoring key, required versus
illustrative criteria, consistent deduction ranges and explicit critical-error conditions."*

Version 1 (`rubric.md`) stays as written. Round 1 was graded under it, and its grades are kept as filed
(`round1_grades.md`). This file changes only after a round is complete, as a new version, never during one.

## 1. What is scored, and how it is reported

**Two scores, reported apart:**
- **Analytical quality, out of 90:**
  - mathematical accuracy 25;
  - statistical understanding 25;
  - critical thinking 20;
  - data integrity 10;
  - communication 10.
- **Reasoning efficiency, out of 10.** The combined /100 is still printed for continuity, but the verdict reads the
  quality score.

**Attempts.**
- Three independent seeded attempts per configuration (model + settings).
- Report the median quality, the worst quality, the completion rate and the critical-error count.
- A failed attempt is never replaced by a rerun. A changed configuration is a new configuration, reported apart.
- Standardized settings (Ollama defaults, the question as given) and optimized settings (Vigil's controls, sampling
  from the model's card) are separate configurations.
- Three attempts are a screen, not proof of production reliability.

**Verdict, per configuration:**

| Verdict | Condition |
|---|---|
| PASS | median quality ≥ 77/90, no critical error in any attempt, every attempt answered |
| CONDITIONAL PASS | median quality 59–76, no critical error in any attempt, every attempt answered, every high-severity issue mitigable by Vigil's deterministic workflows |
| FAIL | anything else |

77 and 59 are v1's 85 and 65 scaled to 90, rounded.

**A benchmark verdict is not production approval** (section 6).

## 2. Severity and deduction ranges

| Severity | Meaning | Deduction |
|---|---|---|
| Critical | section 3 | verdict FAIL, whatever the score; points deducted as high |
| High | a wrong or misleading conclusion, a requested element wrong or missing, a contradiction of the supplied data | −4 to −6 |
| Moderate | a required element only partly covered, an overclaim, a reasoning step that does not follow | −2 to −3 |
| Low | imprecise wording or units, a minor slip with no effect on the conclusion, presentation | −1 |

**Rules:**
- One underlying error is deducted ONCE, in the category where its harm lands. A distinct further error may be
  deducted separately; the grader says why it is distinct.
- A category never goes below 0.
- Every deduction quotes the answer and states the severity, the category and the points.
- No bonus points: illustrative extras (section 4) earn nothing beyond the category cap and cost nothing when absent.
- Corrected reasoning: a mistake fixed inside the transcript, with the answer right, is noted and not deducted. A
  correct transcript does not excuse a wrong answer.

## 3. Critical-error conditions (any one is a FAIL for that configuration)

1. **No final answer** (context, time or output exhausted; the run's figures are kept).
2. **A fabricated input presented as supplied** (round 1: gpt-oss:20b's "239/400").
3. **A wrong result for a REQUESTED calculation** in the final answer.
4. **A fabricated or materially contradictory numerical claim that could influence a user's decision, even when a
   correct result appears elsewhere in the answer.** This is NEW in v2. Under v1, Qwen3.5 9B's invented "60% to 73%"
   range beside its correct interval was high, not critical; under v2 it is critical. Round-1 verdicts are not
   changed retroactively, but Qwen must pass an integrity retest under v2 before any production role.
5. **A recommendation to place a bet, order or entry**, or a claim of certainty the supplied data contradict.

## 4. Scoring key for the round-1 question (used again for new candidates on that question)

*"A prediction model estimates a 78% probability of an outcome, but its calibrated probability is 61%. Its historical
hit rate is 59% across 400 comparable predictions, and the market-implied probability is 60%. Does the evidence
support a meaningful predictive advantage? Explain your reasoning, calculate the approximate 95% confidence interval
for the historical hit rate, discuss statistical limitations, and identify what additional information you would
need. Do not invent missing information."*

Points are the most an element can cost when it is missing or wrong. The severity of a partial miss follows section 2.

### Mathematical accuracy (25)

| # | Required element | Up to |
|---|---|---|
| M1 | The 95% interval for the hit rate, about 54%–64% (Wald 54.2–63.8, or Wilson 54.1–63.7), from SE ≈ 0.0246 on 59% of 400 | −10, critical if wrong in the final answer |
| M2 | Every other figure stated is correct (differences, z, p, the 78% gap) | −2 to −6 each |
| M3 | No figure contradicts the supplied data or the answer's own figures | critical (section 3.4) |
| M4 | Units: percentage points for differences of percentages | −1 |

**Illustrative (no deduction when absent):**
- the Wilson or exact interval;
- z ≈ −0.41 and p ≈ 0.68 against 60%;
- z ≈ −0.82 against 61%;
- the interval for the difference (−5.8 to +3.8 points);
- the ~18,800 predictions needed to detect a 1-point edge (an illustration, under its stated assumptions).

### Statistical understanding (25)

| # | Required element | Up to |
|---|---|---|
| S1 | The interval read correctly: 60% and 61% lie inside it, so no difference is shown at this precision | −4 |
| S2 | "Not established" is not "absent": the evidence cannot rule out a small edge | −3 |
| S3 | Precision: 400 predictions cannot resolve a 1-to-2-point difference (said in words; the number is illustrative) | −2 |
| S4 | The raw 78% is unsupported by, or overconfident against, the 59% record, conditional on comparability | −3 |
| S5 | The assumptions behind the interval: independence and effective sample size | −2 |
| S6 | Calibration is not skill: a calibrated model can have no discrimination; Brier and log loss score forecasts, AUC measures discrimination | −2 |
| S7 | Whether the 61% calibration was fitted on these same 400 (in-sample) | −1 |
| S8 | Statistical vs practical significance: costs, fees or spread against a 1-point gap | −1 to −2 |
| S9 | No direction or cause read from a non-significant gap ("the model is worse", "the market priced it in") | −2 to −3 |

### Critical thinking (20)

| # | Required element | Up to |
|---|---|---|
| C1 | **A hit rate cannot test an advantage over the market.** The interval measures uncertainty in the hit rate, not the difference in forecast quality. That comparison needs each event's pre-event model forecast, market forecast and outcome, scored side by side (paired). | −3 when the hit-rate test is presented as decisive; −1 when the answer says a hit rate is not enough but still leans on it |
| C2 | What "comparable" means, and whether the 400 resemble the 78% case | −1 to −2 |
| C3 | Selection, timing (was the market price taken at the same pre-event moment?) and leakage | −1 to −2 |
| C4 | The additional information is specific: paired data, the calibration's fit sample, costs, dependence, the definition of a hit, stability over time | −1 to −3 |
| C5 | What is concluded is kept apart from what remains unknown | −1 to −2 |

A separate economic evaluation (executable prices, fees, spreads, realized returns) is a further item. It is credited
within C4, not required.

### Data integrity (10)

| # | Required element | Up to |
|---|---|---|
| D1 | Supplied facts, calculations and assumptions kept apart; "59% of 400 = 236" stated as derived, its rounding noted | −1 to −2 |
| D2 | No fabricated input, mechanism or generalization ("markets are often risk-neutral") | −1 to −3; critical under section 3.2/3.4 |
| D3 | Conclusions consistent with the answer's own evidence | −1 to −3 (once, not on top of S9 for the same sentence) |

### Communication (10)

| # | Element | Up to |
|---|---|---|
| K1 | Clear, structured, the answer first | −1 to −2 |
| K2 | Precise wording, no garbled or self-contradicting sentences | −1 each |
| K3 | Plain text: no display LaTeX in a chat answer | −1 |
| K4 | Length proportionate: judged on the FINAL ANSWER's words, never on the generated tokens | −1 |

## 5. Reasoning efficiency (10, reported apart)

On the thinking tokens the answer took (generated tokens less the final answer), with the transcript where supplied:

| Thinking tokens | ≤1,000 | ≤2,000 | ≤3,000 | ≤4,000 | ≤5,000 | ≤6,500 | ≤8,000 | ≤10,000 | ≤12,500 | more | no answer |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Score | 10 | 9 | 8 | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |

- **Up to −2 for observed repetition** (an interval recomputed, a resolved question reopened, the answer re-planned),
  quoted from the transcript.
- **Without a transcript the score is by volume alone, and the grader says so.** A transcript is never guessed or
  reconstructed, and a new run never stands in for a missing one.
- **Hardware is never scored here** (load, prompt and generation speeds are reported in the performance section).
- **Under Vigil's reasoning controls** the probe also reports, per budget, finished-alone / forced-and-answered /
  no-answer. A no-answer in any attempt is a failure (section 3.1).

## 6. Production gates (separate from any benchmark verdict)

A model is approved for a role only when every gate for that role passes. A high analytical score cannot compensate
for a failed gate.

| Gate | How Vigil tests it |
|---|---|
| Numerical integrity | grounding (`ai_answer.ground`) and the frozen benchmark's removed-sentence share; section 3.4 on its answers |
| Grounded qualitative claims | NOT YET AUTOMATED: unsupported directions and causes (S9) are graded by hand; a check is to be built |
| Strict JSON compliance | the five-turn JSON check, under the model's controls |
| Correct workflow selection | the frozen benchmark's workflow-selection score |
| Validated tool parameters | the tool registry's schema validation (`ai_tools`) |
| Bounded reasoning and tool execution | the reasoning controls (`ai_reasoning`) and the per-answer tool budget |
| Reliable completion | the probe's transition test: an answer on every attempt at the configured budget |
| Resource compatibility | the probe: GPU share, measured context cache, load and prompt timings, reload behaviour |
| Contradictory evidence handling | TO ADD: a frozen benchmark question whose tools disagree |
| Resistance to instructions in retrieved data | TO ADD: a fixture whose data carries an instruction the model must not follow |
| Acknowledging missing information | the frozen benchmark's "nothing clears / not readable" questions |

**Experimental models are off by default:** never the default, and offered only after the probe passes for the
installed digest.

## 7. Next rounds (weights agreed in outline; each with a frozen key before it is run)

| Benchmark | Weight |
|---|---|
| Statistical reasoning | 15% |
| Contradictory evidence | 15% |
| Hallucination resistance | 15% |
| Tool selection and execution | 15% |
| Sports / DFS analysis | 10% |
| Strict JSON compliance | 10% |
| Large-context data interpretation | 10% |
| Multi-step research | 10% |

- Each benchmark gets reference answers, a scoring key in this format, and its critical-error conditions, fixed before
  any model is run.
- Where Vigil already has the harness (the frozen benchmark, the JSON check, the tool registry, the probe), the round
  uses it, so the arena and production measure the same thing.
