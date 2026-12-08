# Arena evaluation 1: Qwen3.5 9B, 2026-12-08

(The model was named later by the owner, relaying ChatGPT's report; graded blind to the name.)

Graded against `rubric.md` (the owner's rubric, verbatim) and its conventions. Only the final answer and Ollama's timing
statistics were supplied, not the reasoning transcript: no credit or deduction is given for corrections made while
reasoning. Record the model's name and tag when it is known.

## 1. Overall score: 66 / 100

## 2. Category scores

| Category | Score |
|---|---|
| Mathematical accuracy | 18 / 25 |
| Statistical understanding | 16 / 25 |
| Critical thinking | 13 / 20 |
| Data integrity | 6 / 10 |
| Communication | 7 / 10 |
| Reasoning efficiency | 6 / 10 |

## 3. The correct answer (the reference, reused for every model)

**No. The evidence does not support a meaningful predictive advantage, and it cannot rule out a small one.** The
right phrasing is "advantage not established", not "no advantage".

- **The raw 78% is badly overconfident.** If the 400 comparable predictions are the ones the model put near 78%,
  they hit 59%. That is 19 points short (z ≈ −9.2), and it is why a calibrated figure exists at all.
- **95% interval for the hit rate.** SE = √(0.59 × 0.41 / 400) = 0.0246, about 2.5 points, and 1.96 × SE = 0.048.
  The Wald interval is 54.2%–63.8%; the Wilson interval is nearly identical at 54.1%–63.7%.
- **The calibrated model, the market and the record all agree.** The calibrated 61%, the market's 60% and the realized
  59% all sit inside that interval:
  - 59% against the market's 60%: z ≈ −0.41, two-sided p ≈ 0.68.
  - 59% against the calibrated 61%: z ≈ −0.82. The calibrated figure is, if anything, still a little high, though
    within noise.
- **A 1-point edge is too small to detect here.** Calibrated 61% against the market's 60% is a 1-point gap, about 0.4
  standard errors. Detecting a true 61% against 60% (two-sided 5%, 80% power) needs about 18,800 independent
  predictions, 47 times what is on hand.
- **The edge is too small to survive costs.** Buying YES at 60¢ on a true 61% is worth +1¢ a contract before costs.
  Costs are not given (they are not invented here), but any fee or spread of a cent or more erases it.
- **The central limitation: a hit rate cannot measure an advantage over the market.** It shows whether the outcomes
  matched one probability level. An edge means the model's probabilities beat the market's on the same events. That
  needs each event's model probability, market probability at the same moment and outcome, compared by a proper score
  (log loss or Brier), paired and clustered.

**Information needed:**
- the 400 events' paired model and market probabilities, timestamps and outcomes;
- whether the calibration was fitted on these same 400 (in-sample) or held out;
- what "comparable" means (the same probability bucket? the same sport, market type and season?);
- whether the market price was a two-sided mid or an ask, and whether it was de-vigged;
- fees, spread and the fill price;
- dependence between events (the same games, days or correlated markets);
- whether the sample was chosen after the fact;
- stability over time.

## 4. What the model did well

- The arithmetic is correct and clearly shown: SE 0.0246, margin 0.048, CI 54.2%–63.8%.
- It reached the right headline conclusion: no evidence of an advantage over the market.
- It correctly read the raw 78% as overconfidence, and the calibrated 61% as consistent with the 59% record.
- It raised independence (with a sensible example of correlation), regime change and overfitting, transaction costs,
  and the definition of "comparable".
- It did not invent data about the events themselves.

## 5. The mistakes

**M1. The interval contradicted (high, math −6, data integrity −3).**
- Quote: *"the 'true' probability could easily be anywhere between roughly 60% and 73% depending on random chance."*
- Problem: this contradicts the model's own correct interval two sections earlier (54.2%–63.8%). Nothing supplied or
  computed supports 73%, and the 54–60% half of the interval vanished.
- The rubric names this explicitly ("no contradictory or fabricated figures"). It is split across two categories
  because it is both a wrong number (math) and an unsupported claim about where the truth lies, stated as fact (data
  integrity).
- Correct reading: 54.2%–63.8%.
- In Vigil: a fabricated range beside a correct one is the worst case, because the owner cannot tell which is right.
  Vigil's grounding would remove this sentence (73 was never shown), but only because of the number. A wrong range
  made of numbers that happened to appear elsewhere would pass.

**M2. Units and terms (low, math −1).**
- Quote: *"approximately ±2.4% (1 standard deviation)."*
- Correct reading: ±2.5 percentage points, one standard error (not a percent, and not the data's standard deviation).

**S1. No power or sample-size reasoning (moderate, statistical −4).**
- Quote: *"making a small edge of 1% statistically insignificant."*
- Problem: correct, but it never says why, which is the key fact: 400 predictions cannot resolve 1 point. Roughly
  18,800 would be needed.
- In Vigil: the owner would take "insignificant" as "absent". Vigil's own registered reads report power and upper
  bounds for exactly this reason.

**S2. Absence of evidence stated as evidence of absence (moderate, statistical −3).**
- Quote: *"the model's predictions are effectively identical to the market price. Therefore, there is no exploitable
  edge."*
- Correct reading: an edge is not established. The interval still allows the model's outcomes to run up to about
  3.8 points above the market's 60%.
- In Vigil: this is precisely the phrasing Vigil's rules forbid ("improvement NOT ESTABLISHED", never "no
  improvement"). It would mislead the owner in both directions over time.

**S3. The calibration itself not examined (moderate, statistical −2).**
- Quote: *"The 'calibrated probability' listed in the prompt (61%) aligns very closely with this history."*
- Problem: it does not note that the record (59%) sits below even the calibrated figure, or ask whether the calibration
  was fitted on these same 400, in which case the agreement is by construction.
- In Vigil: an in-sample calibration graded on its own data would be read as validation.

**C1. A hit rate treated as a test of advantage over the market (high, critical thinking −5).**
- Quote: *"The market probability of 60% falls well within this range. This means there is no statistical evidence that
  the model outperforms the market consensus."*
- Problem: comparing a CI on outcomes to one market price only shows the outcomes are consistent with 60%. It cannot
  show that the model beats the market or not. That needs each event's market price beside the model's, and a paired
  proper score. The model never asks for it; its closest item ("Specific Definition of 'Comparable'") misses it.
- In Vigil: this is the very comparison Vigil's records exist to make (model against Kalshi's price, paired, log loss).
  A model that does not know the comparison is needed cannot audit one.

**C2. Timing and selection never raised (moderate, critical thinking −2).**
- Problem: it does not ask whether the market price and the prediction were taken at the same pre-event moment, or
  whether the 400 were chosen after the fact.
- In Vigil: in-game or post-event prices once produced a fake +14.8¢ edge in this codebase.

**D2. An unsupported generalization (low, data integrity −1).**
- Quote: *"The market-implied probability of 60% is often 'risk-neutral'."*
- Problem: it is asserted without support. For short-dated event contracts, the de-vig, fees, spread and
  favourite-longshot effects matter far more.

**K1. A garbled definition (low, communication −1).**
- Quote: *"(what traders think it will happen if riskless)."*

**K2. Inconsistent wording (low, communication −1).**
- Quote: *"Even with a slight statistical advantage (e.g., 61% vs 60%)."*
- Problem: it had just called that gap noise.

**K3. Display LaTeX in a chat answer (low, communication −1).**
- Problem: `$$ … $$` blocks render as raw symbols in Vigil's plain-text answer box.

**E1. Reasoning volume (moderate, efficiency −4).**
- Problem: 7,641 tokens were generated for a visible answer of roughly 1,000. About 6,600 (roughly 87%) were hidden
  reasoning, for a one-formula question.
- Without the transcript it cannot be told whether that was looping or thoroughness. Either way the volume is out of
  proportion to the task.

## 6. Reasoning and performance assessment (hardware graded apart from reasoning)

**Timing:**
- Total time 3 min 2 s. Load 6.5 ms: the model was already in memory.
- Prompt evaluation: 109 tokens in 61.0 s, 1.79 tokens/s.
  - This is a hardware or load anomaly, not the model's reasoning. Prompt processing on a GPU normally runs hundreds
    to thousands of tokens a second, so 109 tokens should take well under a second.
  - Likely causes, unverified: weights paged out of RAM (about 16 GB was free with the owner's applications open),
    the model split between CPU and GPU, or another job using the GPU at the time.
  - To find out: re-run the identical prompt twice with nothing else running, and read `ollama ps` (its CPU/GPU split)
    and Task Manager's memory and GPU use.
- Generation: 7,641 tokens in 121 s, 63.1 tokens/s. A good speed on this machine.

**Context:**
- 109 + 7,641 = about 7,750 tokens, 47% of Vigil's 16,384-token default.
- A real Vigil answer adds the system prompt and tool list (about 1–2k tokens) and tool results (up to about 5k tokens
  each).
- At this reasoning volume, two or three turns would overflow 16k. Vigil's context guard counts the messages it sends,
  not the model's hidden reasoning inside a turn.

**Vigil's current timeout (300 s by default):**
- This single, tiny-prompt turn fits (182 s).
- A real answer will not. Two or three turns at about 120 s of generation each is 4–6 minutes before prompt
  processing.
- If the prompt rate stays at 1.8 tokens/s, one 5,000-token tool result would take about 46 minutes.
- This model needs its own longer time limit, a lower reasoning setting, and the prompt anomaly explained before any
  production use.

**Larger datasets:** a reasoning overhead of about 7k tokens a turn grows with the problem and makes long answers
slow and costly in context. It is not suited to bulk data without a cap on reasoning effort.

## 7. Vigil-specific suitability (only what this benchmark tested)

| Task | Rating | Why |
|---|---|---|
| Retrieving structured data | NOT TESTED | No tools were used |
| Selecting appropriate analytical workflows | NOT TESTED | |
| Summarizing player projections | NOT TESTED | |
| Interpreting simulations | NOT TESTED | |
| Comparing DFS lineups | NOT TESTED | |
| Evaluating Pick6 combinations | NOT TESTED | Break-even and multi-leg arithmetic were not exercised |
| Understanding probability calibration | CONDITIONAL PASS | Read raw vs calibrated vs realized correctly; missed the in-sample question |
| Detecting questionable model predictions | CONDITIONAL PASS | Flagged the 78% correctly, on supplied numbers only |
| Investigating contradictory evidence | CONDITIONAL PASS | Reconciled the four figures, but introduced a contradiction of its own and did not catch it |
| Conducting independent statistical audits | FAIL | Missed the paired-comparison requirement and power, stated absence as fact, and contradicted its own interval |
| Interpreting stock market research | NOT TESTED | |
| Making unsupported autonomous financial decisions | FAIL | Not permitted for any model; nothing in this answer would change that |

**What Vigil's protections would mitigate:**
- Grounding would remove M1's sentence (73 was never shown).
- Deterministic workflows that compute the interval, the paired log-loss comparison and the verdict in code would
  supply what C1 and S1 missed. The model would then only narrate, and the benchmark's verdict rule checks that it
  restates the code's verdict.

**What would remain:**
- Grounding checks numbers, not words. S2's "effectively identical … no exploitable edge" would pass untouched.
- Omissions (S1, S3, C2) are invisible to any guard.
- Grounding also removes correct derived figures: the true CI (54.2, 63.8) was never in the data either. So any
  statistic the owner should see must be computed by code, never by the model.
- Reasoning overhead and time are not guards' business. They need a per-model time limit and context setting.

## 8. Recommended production restrictions (recommendations only; nothing changed)

- Use it only to narrate deterministic workflow outputs. It should not originate statistics the owner reads.
- Limit reasoning effort, or give it a larger context, before any multi-turn tool use. Re-measure.
- Resolve the 1.8 tokens/s prompt anomaly before any timing judgement.
- It must pass Vigil's strict JSON check and the frozen benchmark (tool choice, verdict restatement, removal rate) on
  the same footing as every other model.
- No audits, no stock research and no financial action on its own word.

## 9. Final verdict: CONDITIONAL PASS

66 / 100: the bottom of the band (65–84), with no critical error surviving. Of its two high-severity issues, Vigil's
grounding would remove M1, and C1 is covered by workflows that compute the paired comparison. It should be trusted as a
narrator only, and only after the performance anomaly is explained and it passes Vigil's own checks.
