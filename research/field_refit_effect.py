"""What does each constant research/field_refit.py passed DO to the crowd a classic board scores against?
(2026-12-22; descriptive -- it decides nothing the rule decided, it reads what the rule's words mean.)

The rule compared each constant with a figure read off real contests. Two of the three that passed are not what
their names say in the served sampler (research/reports/field_refit.md): CL_SALARY_USED steers only the calibrated
draw, a tenth of the optimizer field's ownership target, and CL_DST_VS_OWN_QB is the share of the crowd that does
not AVOID a defense facing its quarterback, not the share that plays one. So each is changed ALONE here, on the
rule's two test contests' own boards, with production's own sampler, calibration and steering (dfs_tourney,
imported and untouched), and the crowd that comes out is set beside the real one.

Smaller than production's draws (steering passes of 10,000 lineups, a crowd of 40,000; the board draws 40,000 and
300,000), so the "now" row is read against the figures stamped on the board itself: they must agree first.

    git show origin/sim-history:errors/tourney-<dg>.json > DIR/tourney-<dg>.json        (157298 and 157983)
    python3 -m research.field_refit_effect DIR [workers]        -> research/data/field_refit_effect.json
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")
OUT = os.path.join(ROOT, "research", "data", "field_refit_effect.json")
CONTESTS = ((157298, 198386148), (157983, 198794564))      # the rule's two TEST contests: (draft group, contest)
CONFIGS = ("now", "stack_dist", "salary_used", "dst_vs_own_qb")
SEED, STEER_N, CROWD_N, CAL_N = 20261222, 10000, 40000, 4000
STACK_THEN = (0.174, 0.490, 0.289, 0.047)      # the mix the boards ran with; the refit shipped the same day


def one(job):
    """One board, one constant at its refit value (or none, "now"): the crowd's figures beside the real field's."""
    boards, dg, cid, cfg = job
    import numpy as np
    import dfs_tourney as T
    import dk_postgame as PG
    board = json.load(open(os.path.join(boards, f"tourney-{dg}.json")))
    real = json.load(open(os.path.join(ROOT, "research", "data", "dk_fields", f"dk_field_{cid}.json")))
    dec = json.load(open(os.path.join(ROOT, "research", "data", "field_refit.json")))["decision"]
    ents = [dict(p) for p in board["players"]]
    fm, n = board["field_model"], len(ents)
    kw = {"stack_dist": STACK_THEN}
    if cfg == "stack_dist":
        tot = sum(dec[cfg]["refit"])
        kw["stack_dist"] = tuple(x / tot for x in dec[cfg]["refit"])
    if cfg == "dst_vs_own_qb":
        kw["dst_own_p"] = float(dec[cfg]["refit"])
    base = T.FieldSampler(ents, 1)

    def draw(m, rng, beta, kappa, report=None, pulls=None, **k):
        return base(m, rng, beta, kappa, report=report, pulls=pulls, **{**kw, **k})
    rng = np.random.default_rng(SEED)
    beta, kappa = fm["beta"], fm["kappa"]           # the board's own calibration
    if cfg == "salary_used":
        beta, kappa = T.calibrate_field(ents, rng, n=CAL_N, salary_used=float(dec[cfg]["refit"]), sample=draw,
                                        rounds=1)[:2]
    sal = np.asarray([p["salary"] for p in ents])
    cas = draw(STEER_N * 2, rng, beta, kappa)
    casual = 100.0 * np.bincount(cas.ravel(), minlength=n) / len(cas)
    opt = np.asarray([float(p.get("opt_pct") or 0.0) for p in ents])
    pulls, _st = T.steer_field(draw, ents, rng, beta, kappa,
                               (1.0 - T.OPT_FIELD_ALPHA) * opt + T.OPT_FIELD_ALPHA * casual, n=STEER_N)
    idx = draw(CROWD_N, rng, 1.0, 0.0, pulls=pulls)
    st = T.field_stats(idx, ents)
    own = 100.0 * np.bincount(idx.ravel(), minlength=n) / len(idx)
    by = {PG._norm(p["name"]): own[i] for i, p in enumerate(ents)}
    top = sorted(real["ownership"], key=lambda r: -r["pct"])[:40]
    sh = real["shape"]
    return {"draft_group_id": dg, "contest_id": cid, "changed": cfg,
            "mean_salary": round(st["mean_salary"]), "real_mean_salary": round(sh["salary_mean"]),
            "calibrated_draw_salary": round(float(sal[cas].sum(axis=1).mean())),
            "stack_pct": [round(100 * x, 1) for x in st["stack_dist"]], "real_stack_pct": sh["stack_pct"],
            "stack_error": round(sum(abs(100 * a - b) for a, b in zip(st["stack_dist"], sh["stack_pct"])), 1),
            "dst_vs_own_qb_pct": round(100 * st["dst_vs_own_qb"], 3), "real_dst_vs_own_qb_pct": sh["dst_vs_own_qb_pct"],
            "top40_ownership_mae": round(float(np.mean([abs(by.get(PG._norm(r["name"]), 0.0) - r["pct"])
                                                        for r in top])), 2),
            "stamped_on_the_board": fm["achieved"] if cfg == "now" else None}


def main(argv):
    import concurrent.futures as cf
    boards, workers = argv[0], int(argv[1]) if len(argv) > 1 else 4
    jobs = [(boards, dg, cid, c) for dg, cid in CONTESTS for c in CONFIGS]
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        rows = list(ex.map(one, jobs))
    with open(OUT, "w") as f:
        json.dump({"what": __doc__.split("\n\n")[0], "steer_n": STEER_N, "crowd_n": CROWD_N, "seed": SEED,
                   "rows": rows}, f, indent=1, sort_keys=True)
    for r in rows:
        print(r["contest_id"], r["changed"], r["mean_salary"], r["stack_pct"], r["stack_error"],
              r["dst_vs_own_qb_pct"], r["top40_ownership_mae"])


if __name__ == "__main__":
    main(sys.argv[1:])
