"""Re-score stored arena runs SIDE BY SIDE with what they recorded (2026-12-11; the owner: "Preserve all three smoke runs
and their original results"). Nothing stored is changed: the run's own JSON stays on sim-history as it was, and this
writes research/data/ai_arena/rescore/<run>.json beside it with, per answered attempt:

  then           what the record holds: removed sentences, the automated flags (raw and grounded)
  flags_now      today's flags on the record's OWN texts and calculations (isolates the flag fixes)
  regrounded     the model's recorded steps replayed through today's answer loop on the suite's frozen fixtures
                 (isolates the grounding fixes): removed sentences and the flags on the delivered text. A call Vigil cut
                 wrote nothing and is skipped, so the forced answer that followed replays as a step (forcing changes no
                 grounding). Only runs made with the 2026-12-10 step shape (commit 6975054 on) replay faithfully; an
                 earlier run gets flags_now only.

The flags are FLAGS, not verdicts: a person grades (runner.md). Usage:

    git show origin/sim-history:errors/ai-arena/<run>.json > /tmp/run.json
    python3 research/ai_arena_rescore.py /tmp/run.json
"""
import json
import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, ROOT)
OUT_DIR = os.path.join(ROOT, "research", "data", "ai_arena", "rescore")
FAITHFUL_FROM = 1796871400   # 2026-12-10 02:56 UTC: the first run made with 6975054's step shape (025712's smoke)


def _steps(rec):
    out = []
    for c in rec.get("calls") or []:
        if not isinstance(c, dict) or "content" not in c:
            continue
        txt = c.get("content") or ""
        if txt.strip() or (c.get("done") or {}).get("done"):
            out.append(txt)
    return out


def _replay(rec, suite):
    import ai_arena as AR
    import ai_provider as P
    p = AR.prompt(suite, rec["prompt"])
    steps, i = _steps(rec), [0]

    def post(url, body, timeout, cancel, on_chunk):
        st = steps[min(i[0], len(steps) - 1)] if steps else ""
        i[0] += 1
        on_chunk({"message": {"content": st}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": 9}
        on_chunk(last)
        return 200, last, None
    return P.answer(p["text"], AR.fixture_fetch(suite, p.get("fixture")), model=rec["model"],
                    context={"page": "arena"}, deadline_s=300, controls=rec["controls"], stream_post=post,
                    rules=AR.suite_rules(suite)), p


def rescore(path):
    import ai_arena as AR
    d = json.load(open(path))
    man = d["manifest"]
    suite, _ = AR.load_suite(man["suite"].replace("-", "_"))
    faithful = float(man.get("created") or 0) >= FAITHFUL_FROM
    rows = []
    for r in d["records"]:
        if r.get("outcome") in ("interrupted", "skipped") or r.get("status") == "skipped":
            continue
        p = AR.prompt(suite, r["prompt"])
        row = {"model": r["model"], "prompt": r["prompt"], "outcome": r.get("outcome"),
               "then": {"removed": r.get("removed") or [], "autocheck": r.get("autocheck")},
               "flags_now": AR.autocheck(p, r.get("answer_raw") or "", r.get("answer_grounded") or "", r.get("calcs"))}
        if faithful:
            res, _p = _replay(r, suite)
            row["regrounded"] = {"removed": res.get("removed") or [], "text": res.get("text") or "",
                                 "autocheck": AR.autocheck(p, r.get("answer_raw") or "", res.get("text") or "",
                                                           res.get("calcs") or r.get("calcs"))}
        rows.append(row)
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, man["run"] + ".json")
    with open(out, "w") as f:
        json.dump({"run": man["run"], "suite_sha256": man.get("suite_sha256"), "faithful_replay": faithful,
                   "rows": rows}, f, indent=1, sort_keys=True)
    return out, rows


def _ok(ac, side):
    return ((ac or {}).get(side) or {}).get("ok")


if __name__ == "__main__":
    for path in sys.argv[1:]:
        out, rows = rescore(path)
        print(out)
        for x in rows:
            then, now = x["then"]["autocheck"], x["flags_now"]
            rg = x.get("regrounded")
            print(f"  {x['model'][:22]:22} {x['prompt']:14} {x['outcome']:7} raw {_ok(then, 'raw')}->{_ok(now, 'raw')}"
                  f"  grounded {_ok(then, 'grounded')}->{_ok(now, 'grounded')}"
                  + (f"  regrounded {_ok(rg['autocheck'], 'grounded')}, removed {len(x['then']['removed'])}->"
                     f"{len(rg['removed'])}" if rg else ""))
