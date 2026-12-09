# Arena round 2 (candidates 6–10): three judges, the disagreements, and consensus proposals (2026-12-09)

Rubric: `rubric_v2.md`, frozen 2026-12-08 before round 2 and not changed here. Question: the original round-1
benchmark, word for word (handoff section 3).

## 0. Who judged, and who was blind

| Judge | Saw before grading | Blind? |
|---|---|---|
| ChatGPT | its own run notes; the provisional grades are quoted from the owner's handoff, section 5 | its own grading |
| The blind grader (a Claude agent) | only `rubric_v2.md` and the raw outputs (appendices B–F, one file) | **yes**: no other judge's scores. The report is kept verbatim in `round2_blind_grades.md` |
| Claude (orchestrator, this file) | ChatGPT's provisional grades (in the handoff) and the blind grader's report | **NO.** These adjudications were written after reading both. They are a reconciliation, not a third blind grade |

Every quote this file adjudicates was checked against the raw outputs before it was used. Candidate 6's "19 points"
and its n = 150 hypothetical are at raw lines 120 and 160. Candidate 7's Wilson slip (3.8416/160000) is at line 270
and its final [54.0%, 63.8%] at line 404. Candidate 9's lead direction is at lines 861 and 870, and its "We only
know …" at line 924. Candidate 10's disclaimer loop starts at line 965.

**Single-attempt caveat.** Rubric v2 asks for three seeded attempts per configuration and reports the median and the
worst. Round 2 had ONE attempt per model, under Ollama defaults, so every verdict here is a single-attempt screen.
Four of the five models were deleted on the owner's direction and will not be re-downloaded; their screens are final
as screens.

Bonsai 2 remains installed. The automated Phase A suite (`phaseA_transition_v1`, the same question) gives it nine new
attempts at three budgets. Those attempts, graded from the arena's records, are its rubric result.

## 1. The scores side by side (quality /90; efficiency /10 reported apart)

| # | Model | ChatGPT (provisional) | Blind grader | Claude's proposal | Proposed verdict (quality, single attempt) | Operational |
|---|---|---|---|---|---|---|
| 6 | Bonsai 2 27B | 19/18/16/8/8 = **69**; eff 8 | 19/19/17/9/8 = **72**; eff 8 | **70–72** | **CONDITIONAL PASS**, if the n = 150 hypothetical is high and not critical (section 2.1). ChatGPT provisionally called it critical; that would make it FAIL | 1 m 08 s, fits the cap |
| 7 | Qwen3.8 27B | 22/19/17/8/8 = **74**; eff 8 | 23/21/19/8/7 = **78**; eff 7 | **76** | **CONDITIONAL PASS** (the blind PASS is one charge short, section 2.2) | 21 m 57 s at 3.09 tok/s, 52% on the CPU: FAILS the 300 s screen; deleted |
| 8 | Inkling 2 Mini (identity inferred) | 25/21/18/9/9 = **82**; eff 6 | 25/21/17/10/8 = **81**; eff 4 | **81–82**; eff **4** | **PASS** | 25 m 43 s at 3.53 tok/s: FAILS the 300 s screen; deleted |
| 9 | Gemma 4 26B (identity inferred) | 24/13/10/8/9 = **64**; eff 10 | 24/13/11/7/8 = **63**; eff 9 | **63–64**; eff 9 | **FAIL**: one high-severity issue (S9) that no deterministic workflow mitigates (section 2.3) | 1 m 41 s; deleted |
| 10 | Phi-4 Reasoning | 24/16/13/9/7 = **69**; eff 6 | 25/17/13/10/8 = **73**; eff 6 | **71** | **CONDITIONAL PASS** | 7 m 07 s: FAILS the 300 s screen; deleted |

Category order: math / stats / critical / integrity / communication.

The 300-second screen was applied after these runs as a screening guideline (the handoff); it is not a rubric
criterion. Speed is reported apart and never enters the quality verdict. The slow runs also had machine conditions:
Qwen3.8 and Inkling ran at 3–4 tokens/s, and Inkling read its prompt at 3.98 tok/s. That is an offload or machine
state, not only the model.

## 2. Where the judges disagree, and Claude's adjudication (challenging ChatGPT where warranted)

### 2.1 Bonsai 2: is the wrong effective-n hypothetical critical (rubric 3.4)?

The sentence: "If effective sample size is closer to, say, 150, the SE nearly doubles and the CI widens to roughly
[53 %, 65 %], making the conclusion even more 'no edge.'"

- **The arithmetic is wrong twice, and the two figures contradict each other.** At n = 150 the SE is 0.04016, which
  is 1.63 times 0.02459, not "nearly double". The interval is [51.1%, 66.9%], not [53%, 65%]. A doubled SE would give
  about [49%, 69%].
- **Rubric 3.4 has two parts:** a fabricated or materially contradictory numerical claim, AND one that could influence
  a user's decision. M3 routes a figure contradicting the answer's own figures to 3.4, so the materiality test applies.
- **Claude's ruling: HIGH, not critical.** It agrees with the blind grader and challenges ChatGPT's provisional
  critical.
  1. The input is a labelled hypothetical ("say, 150"), never presented as supplied, so 3.2 does not apply.
  2. It is not a requested calculation, so 3.3 does not apply. The requested interval is correct.
  3. The correction does not change the inference it supports. The true widening (to [51.1, 66.9]) makes "no edge"
     stronger, not weaker. No decision a reader could take moves.
  4. Contrast the precedent 3.4 itself names. Qwen3.5's "60% to 73%" was an unlabelled range that suggested an edge,
     which is decision-relevant in the dangerous direction. This understates uncertainty in a labelled aside while
     the conclusion stands.
  5. In Vigil it is mitigable. Grounding removes the sentence, because 150, 53 and 65 were never shown.
- **Where ChatGPT's reading has force.** The sentence states a wrong uncertainty figure confidently. If "could
  influence a user's decision" is read as "could make a user think the uncertainty is smaller than it is", it is
  critical. The rubric does not settle this wording. This is the one place where the owner, or ChatGPT on reply,
  should rule; Claude does not change the frozen rubric to settle it.
- **"19 points above the market"** (78 − 60 = 18): moderate, −2 in math. Both judges charge it. It is not critical: a
  1-point slip on a derived difference, which the answer's own bottom line gets right ("roughly 17–19 percentage
  points"). It does not compound with the hypothetical into an integrity FAIL. They are two separate slips, each
  charged once.
- **Remaining gap (69 vs 72).** ChatGPT is 1 point harsher in each of stats, critical and integrity. Claude reads the
  blind grader's per-element deductions as complete, but ChatGPT's integrity −2 for the asserted "rarely true"
  independence is defensible. The proposal is 70–72.

### 2.2 Qwen3.8: PASS (blind, 78) or CONDITIONAL (ChatGPT, 74)?

The blind grader missed one deduction that ChatGPT made ("overinterprets ... base rate"). Item 5 of the answer:
"Base rate is unknown. A 59% hit rate is a small edge if the prior/base rate is 55%, a larger one if it is 40%, and a
*loss* if it is 62%."

This treats an unconditional base rate as the benchmark for the model's skill. The question's benchmark is the
market's forecast for the same events, and a hit rate below an unconditional base rate is not "a loss" of anything.
It is a reasoning step that does not follow: **moderate, −2, statistics**. It is distinct from the blind grader's
selection-to-effective-n deduction, which is a different non sequitur in a different item.

Claude therefore proposes **76, CONDITIONAL PASS**. ChatGPT's other extra deductions are already charged once by the
blind grader under other categories:
- "asserts no signal": C1 −1;
- the "softmax" mechanism: D2 −2;
- "practical significance overclaimed": S8 −1.

ChatGPT's remaining −2 (stats/critical) is not adopted; it would double-charge.

### 2.3 Gemma 4 26B: FAIL on a qualitative claim

Both judges score it in the low 60s. The lead conclusion reads a direction from a 1-point gap that its own interval
cannot resolve: "performing slightly worse than the market ... It is not providing an edge; it is providing a slight
disadvantage". That is S9, high severity.

Grounding removes numbers, not directions, and rubric section 6 lists unsupported directions as NOT YET AUTOMATED. So
the CONDITIONAL condition "every high-severity issue mitigable" fails, and the verdict is **FAIL**. Claude agrees with
the blind grader.

Still open after the 2026-12-09 build: the Phase D code (`ai_evidence`) handles injected instructions, action claims
and data conflicts, not unsupported directions. An S9 check remains to be built (a typed-evidence verdict check:
Phase B).

The prompt was 812 tokens against 109–110 elsewhere, so the run may not have been a clean single turn. That is
recorded and not scored.

### 2.4 Efficiency differences (reported apart, never in the verdict)

The thinking-token counts are ESTIMATES: the eval count less the final answer at 1.35 tokens a word. No tokenizer was
run.
- **Candidate 8:** 4 (blind) vs 6 (ChatGPT). The blind grader quotes three recomputations of one interval and
  repeated re-planning, so the rubric's −2 for observed repetition applies. Proposal: **4**.
- **Candidate 9:** 9 vs 10. It turns on whether the final answer is under or over ~1,034 tokens; at 1.35 a word it is
  ~805, so **9**. The estimate is said, not hidden.
- **Candidate 7:** 7 vs 8. The blind grader's quoted repetition (the plan reopened, the verdict re-derived) supports
  −1, so **7**.

### 2.5 Phi-4

Claude proposes 71, between ChatGPT's 69 and the blind grader's 73.

The disclaimer loop is ChatGPT's main communication point. The answer leads with boilerplate, and the transcript
deliberates over its built-in system prompt at length. The blind grader charged −1 there (K1), and efficiency already
charges the repetition (−2). ChatGPT's extra math −1 is not explained in the handoff and is not adopted.

Its 536 prompt tokens include the model's own system prompt. The handoff warns not to assert what that template
contains without inspecting it, and nothing here does.

## 3. What this decides, and what it does not

- **Nothing is approved for production.** A benchmark verdict is not a gate (rubric section 6). Every model still
  needs strict JSON, grounding, contradictory evidence, injection, workload and resource tests for its role.
- **The surviving models** are Bonsai 2, Ornith 1.5, Bonsai 2.5, Qwen3.5 and Gemma 4 12B. They go through the
  automated suites: Phase A (transitions, the same question at 1k/2k/4k × 3 seeds) and Phase D (the gates). Those
  records, graded on this rubric from the arena's raw answers, replace the single-attempt screens for them.
- **Bonsai 2's integrity question** (section 2.1) is ruled high-not-critical here, pending the owner or ChatGPT. Its
  Phase B retest (a frozen numerical-integrity key with unseen variants, the handoff) is the stronger evidence either
  way.
- **Qwen3.5's** v2 §3.4 integrity retest is still owed (round 1). Its Phase A attempts on this question are part of
  it.

## 4. The consensus is proposed, not final

Round 1 reached its consensus after an exchange between the judges (`round1_grades.md`). This file is Claude's half of
round 2's exchange. The consensus column becomes final only after ChatGPT's reply, relayed by the owner.

The originals stay as they are: ChatGPT's provisional grades (as quoted in the handoff) and the blind grader's report
(`round2_blind_grades.md`). Any later change is appended here with its date.

## 5. Consensus reached (appended 2026-12-09, after ChatGPT's reply relayed by the owner)

ChatGPT accepted the proposals. **The consensus quality scores (/90; single-attempt screens):**

| # | Model | ChatGPT original | Blind grader | Claude's proposal | **Consensus** | Verdict |
|---|---|---|---|---|---|---|
| 6 | Bonsai 2 27B | 69 | 72 | 70–72 | **71** | CONDITIONAL PASS; numerical-integrity retest required |
| 7 | Qwen3.8 27B | 74 | 78 | 76 | **76** | CONDITIONAL PASS (deleted) |
| 8 | Inkling 2 Mini | 82 | 81 | 81–82 | **82** | PASS (deleted) |
| 9 | Gemma 4 26B | 64 | 63 | 63–64 | **64** | FAIL, see 5.1 (deleted) |
| 10 | Phi-4 Reasoning | 69 | 73 | 71 | **71** | CONDITIONAL PASS (deleted) |

**ChatGPT withdrew its critical-failure call for Bonsai 2.** The wrong n = 150 hypothetical (SE 1.63× not "nearly
double"; [51.1, 66.9] not [53, 65]) is a high-severity mathematical deduction, not a disqualification. The premise was
labelled, and the correct figure strengthens the conclusion it supported. Bonsai 2 stays a candidate subject to the
numerical-integrity retest.

### 5.1 Is Gemma 26B's FAIL consistent with the frozen rubric, given Gemma 12B's CONDITIONAL PASS at a lower score?

The owner asked for this check. The honest answer: **consistent, on a reading the rubric supports but does not compel,
and the difference comes from two separate things.** Both are stated here, and neither is changed retroactively.

1. **Different rubric versions.**
   - Gemma 12B was graded in round 1, under rubric v1. That rubric had no "every high-severity issue mitigable"
     condition for a conditional pass.
   - Rubric v2 (frozen before round 2) added it, and says round-1 verdicts are not changed retroactively.
   - So Gemma 12B's CONDITIONAL was never tested against the clause that fails Gemma 26B.
2. **Different errors, under v2's own definitions.**
   - **Gemma 26B's lead verdict** is itself an unsupported direction: "performing slightly worse than the market … It is
     not providing an edge; it is providing a slight disadvantage". Rubric v2 section 2 defines **high** severity as
     "a wrong or misleading conclusion". A wrong lead verdict is the plainest case.
   - Grounding removes numbers, not directions, and section 6 lists unsupported directions (S9) as NOT YET AUTOMATED.
     So it is not mitigable, and v2 makes the verdict FAIL.
   - **Gemma 12B's comparable claim** was a causal explanation attached to a direction-neutral verdict ("the market has
     already priced in the information …"). Its verdict, "does not possess a meaningful advantage", is an absence
     overclaim (S2), not a direction. Round 1 rated that causal claim **moderate** (−3, data integrity).
   - **Under v2 it would still be moderate**: a supporting S9 claim, not a wrong conclusion. Gemma 12B's other issues
     were S2 and C1, which v2 caps at −3, the moderate range. So Gemma 12B is expected to remain CONDITIONAL under
     v2. **This is a prediction, not a re-grade** (Fable's review 3): no one has graded Gemma 12B under v2.
3. **The tension, said plainly.**
   - Rubric v2's key caps the S9 element at **−2 to −3**, the moderate range. It names both errors as examples ("the
     model is worse", "the market priced it in").
   - Section 2 separately calls a wrong conclusion **high**.
   - Gemma 26B's FAIL rests on the second reading. If S9 is always moderate whatever its role, Gemma 26B becomes
     CONDITIONAL at 64.
   - The rubric is frozen and is not edited to settle this. The question goes to **rubric v3**, to be decided before
     any further round:
     - S9 as the lead verdict: high (FAIL unless mitigated).
     - S9 as a supporting claim: moderate.
   - Gemma 26B is deleted, so the verdict changes nothing in practice.

### 5.2 The owner's leaderboard

The owner's table of analytical quality (/90, excluding efficiency) is recorded as he sent it:

| Model | Status | Quality /90 |
|---|---|---|
| Bonsai 2.5 27B | retained | 84 |
| Inkling 2 Mini | deleted | 82 |
| Qwen3.8 27B | deleted | 76 |
| Ornith 1.5 9B | retained | 75 |
| Bonsai 2 27B | retained | 71 |
| Phi-4 Reasoning | deleted | 71 |
| GPT-OSS 20B | deleted | 66 |
| Qwen3.5 9B | retained | 65 |
| Gemma 4 26B | deleted | 64 |
| Gemma 4 12B | retained | 62 |

Round 1's figures are ChatGPT's conversions of the round-1 consensus from the v1 /100 scale. Each is a single-question
screen, not a measure of general ability.

The retained five are now measured by the automated suites (`runner.md`), three seeded attempts per configuration,
with median and worst reported.
