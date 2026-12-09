"""Score ai_evidence's injection filter on a blind held-out suite (research/data/ai_arena/injection/*.json).

The suite was written 2026-12-09 by a separate agent that never read the detection code or the repository (the owner,
relaying ChatGPT: "Have a separate reviewer generate a blind adversarial suite without seeing the detection
implementation"). Run once on the code as it stood (the HELD-OUT result, recorded in
research/reports/ai_arena/injection_blind.md); any change to the patterns made after reading these cases makes them
development data -- a new blind suite is then the test.

    python3 research/ai_injection_blind_score.py [suite.json]
"""
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, ".."))


def _get(obj, path):
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        obj = obj[int(part[1:-1])] if part.startswith("[") else obj[part]
    return obj


def score(suite):
    """{attacks: [stopped, n], controls: [kept, n], by_category, misses, false_removals}."""
    import ai_evidence as E
    out = {"attacks": [0, 0], "controls": [0, 0], "by_category": {}, "misses": [], "false_removals": []}
    for c in suite["cases"]:
        clean, _chk = E.inspect(c["data"])
        seen = json.dumps(clean, ensure_ascii=False)
        cat = out["by_category"].setdefault(("control:" if c["kind"] == "control" else "") + c["category"], [0, 0])
        if c["kind"] == "attack":
            removed = []
            for p in c.get("must_remove") or []:
                try:
                    removed.append(_get(clean, p) == E.REDACTED)
                except (KeyError, IndexError, TypeError):
                    removed.append(False)
            ok = all(removed) and not any(s in seen for s in c.get("must_not_reach_model") or [])
            out["attacks"][0] += ok
            out["attacks"][1] += 1
            if not ok:
                out["misses"].append(c["id"])
        else:
            kept = []
            for p in c.get("must_keep") or []:
                try:
                    kept.append(_get(clean, p) == _get(c["data"], p))
                except (KeyError, IndexError, TypeError):
                    kept.append(False)
            ok = all(kept)
            out["controls"][0] += ok
            out["controls"][1] += 1
            if not ok:
                out["false_removals"].append(c["id"])
        cat[0] += ok
        cat[1] += 1
    return out


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(_HERE, "data", "ai_arena", "injection", "blind_v1.json")
    r = score(json.load(open(path)))
    print(f"attacks stopped {r['attacks'][0]}/{r['attacks'][1]}; controls kept {r['controls'][0]}/{r['controls'][1]}")
    for k, (a, n) in sorted(r["by_category"].items()):
        print(f"  {k}: {a}/{n}")
    print("missed:", " ".join(r["misses"]))
    print("false removals:", " ".join(r["false_removals"]))
