# Vigil AI Arena, round 1 (2026-12-08): every grade on record

One question (the statistics question in `rubric.md`), five models, graded under rubric v1 by two judges
independently, then cross-checked:
- `arena_crosscheck` is Claude's review of ChatGPT's report;
- ChatGPT's reply followed.

The original grades are never replaced. The consensus column is the revised grading, built on Claude's proposals,
whose ranking ChatGPT agreed with.

| Model | Claude, original | ChatGPT, original | Consensus (revised) | Verdict |
|---|---|---|---|---|
| Ternary Bonsai 2.5 27B Q2_0, run 2 (num_ctx 16384) | 85 PASS | 81 COND | 87 | strongest research candidate |
| Ornith 1.5 9B | 77 COND (78 as first filed) | 74 COND | 81 | COND |
| Gemma 4 12B | 68 COND | 76 COND | 72 | COND |
| Qwen3.5 9B | 66 COND | 72 COND | 69 | COND; must pass an integrity retest under rubric v2 §3.4 before any production role |
| gpt-oss:20b | 71 FAIL | 73 FAIL | 75 | FAIL (critical: an invented count and a wrong requested interval) |
| Bonsai, run 1 (default context) | 0 FAIL | 0 FAIL | 0 | FAIL (no answer: the 8,192-token context filled with thinking) |

**Agreed changes, behind the consensus column:**
- **Power.** Recognizing that 400 predictions cannot resolve a 1-point edge is required; the ~18,800 figure is
  illustrative. Bonsai +2, gpt-oss +3, Ornith +3, Qwen +3, Gemma +2.
- **Hit rate vs market.** One consistent base deduction: −3 where the hit-rate test is presented as decisive (Qwen,
  Gemma, Ornith), −1 where the answer says a hit rate is not enough but still leans on it (Bonsai, gpt-oss).
  Ornith's added "the model looks marginally worse" is a distinct error, kept (−3).
- **ChatGPT's findings Claude missed:**
  - Bonsai listed Brier and log loss under discrimination (−1).
  - Ornith said a hit rate "measures calibration" (−1).
- **Qwen's efficiency.** 4/10 by volume (about 6,600 thinking tokens). Its reasoning transcript was never available to
  either judge: the owner's paste holds the final answer and timing only (prompt reading took 61 s for 109 tokens). No
  repetition penalty is claimed, and no new run stands in for it.
- **Gemma's statistics.** ChatGPT accepts that 16/25 was too generous (it never interpreted its own interval, and it
  assumed the market had priced in the information).

**Roles (provisional; no model is approved for production):**
- **Bonsai:** strongest research candidate. Experimental only, gated on the reasoning controls and the probe.
- **Ornith:** everyday-assistant and agentic-workflow candidate, to be tested on tools and JSON.
- **Gemma:** the latency and token-efficiency candidate.
- **Qwen:** needs a reason to keep it beside Ornith. The two share a tokenizer (109 prompt tokens each).
- **gpt-oss:20b:** disqualified on this benchmark. It needs an integrity retest, and it does not fit the 12 GB card
  (73% on the GPU).

Round 2 is graded under `rubric_v2.md` (frozen before it starts).
