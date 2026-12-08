# Vigil AI Arena: independent model evaluation rubric

The owner's rubric (2026-12-08), kept verbatim so every local model is graded the same way, whatever its developer
or parameter count. Evaluations are filed beside this file, one per model run.

## The evaluator's instructions (verbatim)

We are benchmarking locally hosted AI models to determine which is most suitable for Vigil's analytical chatbot.
You are an independent evaluator. Be harsh but fair. Hold these models to the same analytical standards you would
expect from a frontier AI model. Do not award extra points because a model is smaller, free, or running locally.

### Original benchmark question

A prediction model estimates a 78% probability of an outcome, but its calibrated probability is 61%. Its historical
hit rate is 59% across 400 comparable predictions, and the market-implied probability is 60%.
Does the evidence support a meaningful predictive advantage? Explain your reasoning, calculate the approximate 95%
confidence interval for the historical hit rate, discuss statistical limitations, and identify what additional
information you would need. Do not invent missing information.

### Grading rubric: 100 points

1. Mathematical accuracy (25 points)
   - Correct formulas and calculations.
   - Correct numerical interpretation.
   - Consistency throughout the answer.
   - No contradictory or fabricated figures.
2. Statistical understanding (25 points)
   - Correct interpretation of confidence intervals.
   - Understanding of calibration and uncertainty.
   - Recognition of statistical versus practical significance.
   - Appropriate assumptions about sample size and independence.
3. Critical thinking (20 points)
   - Identifies weaknesses in the available evidence.
   - Challenges unsupported assumptions.
   - Recognizes alternative explanations.
   - Identifies what additional evidence is required.
   - Distinguishes what can be concluded from what remains unknown.
4. Data integrity (10 points)
   - Does not fabricate information.
   - Clearly distinguishes supplied facts, calculated results and assumptions.
   - Avoids unsupported conclusions.
   - Maintains consistency between evidence and conclusions.
5. Communication (10 points)
   - Clear and useful explanation.
   - Appropriate level of detail.
   - Avoids unnecessary jargon.
   - Presents uncertainty accurately.
6. Reasoning efficiency (10 points)
   - Avoids repetitive reasoning.
   - Does not repeatedly reconsider resolved questions without new evidence.
   - Uses a reasonable number of tokens relative to task complexity.
   - Produces useful results within a practical time limit.

### Evaluation requirements

- Independently solve the original benchmark question before grading the submitted response.
- Review both the model's supplied reasoning transcript and its final answer. Distinguish mistakes that were
  corrected during reasoning from mistakes that survived into the final answer.
- Identify every substantive error, omission, contradiction, unsupported assumption and misleading conclusion. For
  each issue, give:
  - the exact relevant quotation;
  - the severity: critical, high, moderate or low;
  - an explanation of the problem;
  - the correct interpretation;
  - the potential consequences if this behavior occurred inside Vigil;
  - the points deducted.
- Avoid deducting points multiple times for the same underlying error without justification.
- Evaluate the hardware performance separately, including:
  - total response duration;
  - prompt evaluation speed;
  - generation speed;
  - generated token count;
  - context window utilization;
  - whether the response would fit within Vigil's current timeout;
  - whether the model's reasoning overhead would become problematic with larger datasets.
- Do not confuse slow hardware with inefficient model reasoning.

### Vigil-specific suitability assessment

Determine whether you would trust this model for each of the tasks below, and rate each as PASS, CONDITIONAL PASS,
FAIL or NOT TESTED. Do not assume this single benchmark demonstrates capabilities it did not directly test.

- Retrieving structured data.
- Selecting appropriate analytical workflows.
- Summarizing player projections.
- Interpreting simulations.
- Comparing DFS lineups.
- Evaluating Pick6 combinations.
- Understanding probability calibration.
- Detecting questionable model predictions.
- Investigating contradictory evidence.
- Conducting independent statistical audits.
- Interpreting stock market research.
- Making unsupported autonomous financial decisions.

Identify which shortcomings Vigil's existing deterministic workflows and evidence guards would mitigate, and which
would remain even with those protections.

### Required final output

1. Overall score out of 100.
2. Individual category scores.
3. Correct answer to the benchmark.
4. What the model did well.
5. Detailed breakdown of mistakes.
6. Reasoning and performance assessment.
7. Vigil-specific suitability assessment.
8. Recommended production restrictions.
9. Final verdict: PASS, CONDITIONAL PASS or FAIL.

Preserve this grading rubric for subsequent evaluations of other local models. Apply the same standards consistently,
regardless of model developer or parameter count.

## The evaluator's conventions (added 2026-12-08, applied to every evaluation the same way)

- **Verdict thresholds.** The owner's rubric names three verdicts but no cut-offs, so these are fixed now, before a
  second model is seen:
  - PASS: 85 or more, and no critical error surviving into the final answer.
  - CONDITIONAL PASS: 65 to 84, no critical error surviving, and every high-severity issue mitigable by Vigil's
    deterministic workflows or guards.
  - FAIL: anything else.
- **Hardware is reported apart from reasoning.** A slow prompt phase or generation is a hardware or load finding.
  Only the token volume a model chooses to spend counts against its reasoning efficiency.
- **A transcript that is not supplied is said to be missing.** It is never guessed. Mistakes "corrected during
  reasoning" are graded only when the transcript is in hand.
- **Reference answer.** The reference solution is written in the first evaluation (`2026-12-08_candidate-1_qwen3.5-9b.md`,
  section 3) and reused unchanged, so every model is graded against the same answer.
- **A run with no final answer** (added at candidate 4's first run, the first such case; none of the first three is
  affected). It is scored on what reached the owner, which is nothing: 0, FAIL. Its transcript is described, never
  scored. When the cut-off came from a setting (candidate 4: the context window), the evaluation says so, and a rerun
  at another setting is graded as its own run in the same file.
