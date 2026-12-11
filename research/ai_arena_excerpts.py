"""Excerpts of real arena records for the guards (2026-12-11).

The guards in tests/guards_auto_ai_calc.py (AC20-AC24) replay what the models actually sent in the calculation-enabled
runs: every tool-call step two of the five models wrote (the step-key evidence: Ornith and Bonsai 2.5 never carried an
argument), and the attempts whose grounding or automated flags the 2026-12-11 read found wrong. Only the models' own
step contents, the prompt names and what the record said then are kept -- the full records stay on the sim-history
branch (errors/ai-arena/<run>.json), where the error-log workflow puts them.

    git fetch origin sim-history
    git show origin/sim-history:errors/ai-arena/20261210-025712-phaseA-calc-v1-smoke.json > /tmp/smoke2.json
    git show origin/sim-history:errors/ai-arena/20261210-031427-phaseA-calc-v1-integrity.json > /tmp/integ.json
    python3 research/ai_arena_excerpts.py /tmp/smoke2.json /tmp/integ.json
"""
import json
import os
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "fixtures", "ai",
                   "arena_calc_excerpts_2026-12-10.json")
# (prompt, model) pairs the 2026-12-11 read replays in full
KEEP = {
    "20261210-025712-phaseA-calc-v1-smoke": [("quick_q", "ornith-1.5:9b")],
    "20261210-031427-phaseA-calc-v1-integrity": [
        ("association", "gemma4:12b"), ("association", "bonsai-2:27b"), ("association", "ornith-1.5:9b"),
        ("hypothetical_n", "bonsai-2:27b"), ("insufficient", "ornith-1.5:9b"), ("insufficient", "gemma4:12b"),
        ("invalid", "hf.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF:Ternary-Bonsai-2.5-27B-Q2_0.gguf"),
        ("invalid", "bonsai-2:27b"),
        ("hypothetical_n", "hf.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF:Ternary-Bonsai-2.5-27B-Q2_0.gguf"),
    ],
}


def _steps(rec):
    """The model's step contents in order; a call Vigil cut wrote nothing and is left out (the forced final answer that
    followed is kept)."""
    out = []
    for c in rec.get("calls") or []:
        if not isinstance(c, dict) or "content" not in c:
            continue
        txt = c.get("content") or ""
        if txt.strip() or (c.get("done") or {}).get("done"):
            out.append(txt)
    return out


def main(paths):
    runs, tool_steps = {}, {}
    for path in paths:
        d = json.load(open(path))
        run = d["manifest"]["run"]
        for r in d["records"]:
            if r.get("outcome") in ("interrupted", "skipped"):
                continue
            for txt in _steps(r):
                try:
                    o = json.loads(txt)
                except ValueError:
                    continue
                if isinstance(o, dict) and o.get("action") == "tool":
                    tool_steps.setdefault(r["model"], []).append(txt)
            if (r["prompt"], r["model"]) in KEEP.get(run, []):
                runs.setdefault(run, []).append({
                    "prompt": r["prompt"], "model": r["model"], "outcome": r["outcome"], "controls": r["controls"],
                    "steps": _steps(r), "answer_raw": r.get("answer_raw"), "answer_grounded": r.get("answer_grounded"),
                    "removed": r.get("removed"), "autocheck": r.get("autocheck")})
    out = {"source": "sim-history errors/ai-arena/<run>.json, built by research/ai_arena_excerpts.py",
           "runs": runs, "tool_steps": tool_steps}
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(OUT, sum(len(v) for v in runs.values()), "attempts,", sum(len(v) for v in tool_steps.values()), "tool steps")


if __name__ == "__main__":
    main(sys.argv[1:])
