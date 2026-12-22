"""Guards for what the October field refit's passed constants MEAN (2026-12-22; research/reports/field_refit.md,
research/field_refit_effect.py). The rule's own read is pinned in combo_audit_guards.py; this file pins the
definitions, because two of the three constants that passed are not the figure the rule compared them with.

    python3 tests/guards_auto_field_refit.py      # exits 1 on any failed check
"""
import json
import os
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _slate():
    """Eight teams, four games: enough of every position that a careful lineup always completes."""
    out = []
    for g in range(4):
        for a, b in ((2 * g, 2 * g + 1), (2 * g + 1, 2 * g)):
            t, o = f"T{a}", f"T{b}"
            rows = [("QB", 6000, 18.0), ("RB", 6500, 15.0), ("RB", 4800, 9.0), ("WR", 7000, 16.0), ("WR", 5200, 11.0),
                    ("WR", 3600, 7.0), ("TE", 4200, 9.0), ("TE", 2900, 5.0), ("DST", 2500 + 200 * a, 7.0)]
            out += [{"name": f"{t} {p}{i}", "pos": p, "team": t, "opp": o, "salary": s + 100 * (a % 3), "proj": x}
                    for i, (p, s, x) in enumerate(rows)]
    return out


def run(ck):
    import numpy as np
    import dfs_tourney as T
    pool = _slate()

    def crowd(**kw):
        return T.field_stats(T.classic_sample(pool, 12000, np.random.default_rng(5), 0.1, 0.0, **kw), pool)
    none, some, every = crowd(dst_own_p=0.0), crowd(dst_own_p=0.08), crowd(dst_own_p=1.0)
    ck("FR1 CL_DST_VS_OWN_QB is the share of the crowd that does not AVOID a defense facing its own quarterback, never "
       "the share that plays one: with nobody avoiding it only a chance few do, with 8% a small part of 8%, with "
       "everyone avoiding it none -- the October rule compared the 8% with the real 0.35% that PLAYS one, and "
       "shipping 0.0035 would have made the crowd play it a thirtieth as often as the public",
       none["dst_vs_own_qb"] == 0.0 and 0.0 < some["dst_vs_own_qb"] < 0.04 and 0.02 < every["dst_vs_own_qb"] < 0.5
       and some["dst_vs_own_qb"] < 0.2 * every["dst_vs_own_qb"],
       str([round(x["dst_vs_own_qb"], 4) for x in (none, some, every)]))

    eff = json.load(open(os.path.join(_ROOT, "research", "data", "field_refit_effect.json")))["rows"]
    dec = json.load(open(os.path.join(_ROOT, "research", "data", "field_refit.json")))
    by = {(r["contest_id"], r["changed"]): r for r in eff}
    tests = dec["contests"][3:]
    now = {c: by[(c, "now")] for c in tests}
    ck("FR2 the measured effect of each passed constant, on the rule's two test contests' own boards: today's settings "
       "reproduce the board's stamped crowd; the stack mix brings the crowd's stacks closer on both and leaves "
       "ownership alone; the salary constant moves the crowd's mean salary by under $150 of a gap over $600; the "
       "defense constant takes the crowd from near the real share to under a tenth of it",
       len(eff) == 8 and set(by) == {(c, k) for c in tests for k in ("now", "stack_dist", "salary_used", "dst_vs_own_qb")}
       and all(abs(now[c]["mean_salary"] - now[c]["stamped_on_the_board"]["mean_salary"]) < 60
               and abs(now[c]["dst_vs_own_qb_pct"] - 100 * now[c]["stamped_on_the_board"]["dst_vs_own_qb"]) < 0.2
               and max(abs(a - 100 * b) for a, b in zip(now[c]["stack_pct"], now[c]["stamped_on_the_board"]["stack_dist"])) < 1.0
               and by[(c, "stack_dist")]["stack_error"] < now[c]["stack_error"] - 1.0
               and abs(by[(c, "stack_dist")]["top40_ownership_mae"] - now[c]["top40_ownership_mae"]) < 0.1
               and now[c]["real_mean_salary"] - now[c]["mean_salary"] > 600
               and abs(by[(c, "salary_used")]["mean_salary"] - now[c]["mean_salary"]) < 150
               and by[(c, "dst_vs_own_qb")]["dst_vs_own_qb_pct"] < 0.1 * now[c]["real_dst_vs_own_qb_pct"]
               and abs(now[c]["dst_vs_own_qb_pct"] - now[c]["real_dst_vs_own_qb_pct"]) < 0.3 for c in tests), str(eff)[:300])

    rep = open(os.path.join(_ROOT, "research", "reports", "field_refit.md")).read()
    ck("FR3 production keeps the two constants the measurement refused -- $49,400 and 0.08 -- while the stack mix is "
       "either today's or the rule's own refit value (renormalised), nothing else, and the report says which ships and why",
       T.CL_SALARY_USED == 49400.0 and T.CL_DST_VS_OWN_QB == 0.08
       and (tuple(T.CL_STACK_DIST) == (0.174, 0.490, 0.289, 0.047)
            or max(abs(a - b) for a, b in zip(T.CL_STACK_DIST, dec["decision"]["stack_dist"]["refit"])) < 0.001)
       and "does not AVOID" in rep and "steers the calibrated draw only" in rep and "The **stack mix** is the one that ships" in rep,
       f"{T.CL_SALARY_USED} {T.CL_DST_VS_OWN_QB} {T.CL_STACK_DIST}")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
