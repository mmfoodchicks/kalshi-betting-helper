"""The registered read of the NBA tournament test (research/data/nba_gpp/prereg.json; research/reports/nba_gpp.md
section 6). Read ONCE, by the rule in prereg.json, from the nightly records the error-log workflow pulls:

    git fetch origin sim-history
    git archive origin/sim-history errors/nba-gpp | tar -x -C /tmp
    python3 research/nba_gpp_read.py /tmp/errors/nba-gpp [--counts-only]

--counts-only prints how many records are eligible and nothing about any outcome (allowed at any time). Without it
the decision statistic is computed only when the schedule allows (not before READ_FROM; then at MIN_SLATES eligible
slates, or at FALLBACK_DATE with FALLBACK_MIN or more) -- an early run prints the counts and refuses.

Every figure is RECOMPUTED here from the first-arrival record itself (the server keeps its arms, pool and lock as they
first came): each arm's two lineups and the real optimum from the grade's per-player points, never the grade's own
summary.
"""
import datetime
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")

TOP_FRAC = 0.82          # nba_gpp.TOP_FRAC at registration (the secondary's hit line)
MIN_SLATES = 30
FALLBACK_MIN = 20
READ_FROM = "2027-01-20"
FALLBACK_DATE = "2027-03-15"
MATCHED_MIN = 0.95


def _score(rec):
    """(arm -> best of two, real optimum) recomputed from the record, or (None, why)."""
    import nba_dfs as ND
    import nba_gpp as GP
    g = rec.get("graded") or {}
    pts = {int(k): v for k, v in (g.get("points") or {}).items()}
    best = {}
    for arm in ("mean", "gpp"):
        lus = (rec.get("arms") or {}).get(arm, {}).get("lineups") or []
        if len(lus) < 2:
            return None, f"the {arm} arm holds fewer than two lineups"
        reals = [GP.lineup_real(lu, pts) for lu in lus[:2]]
        if any(x is None for x in reals):
            return None, f"a {arm} lineup holds a player the box did not match"
        best[arm] = max(reals)
    slate = {"mode": "classic", "slots": list(ND.CLASSIC_SLOTS),
             "players": [{"pid": p["pid"], "slots": frozenset(p["slots"]), "salary": p["salary"], "team": p["team"],
                          "game": p["game"]} for p in rec.get("pool") or []]}
    opt = GP.real_optimum(slate, pts)
    if not opt or not opt.get("proven") or not opt.get("points"):
        return None, "the real optimum was not proven"
    return (best, opt["points"]), None


def eligible(recs):
    """[(record, best, optimum)] the rule counts (prereg.json "population"), one a date, and why the others are out."""
    by_date, out = {}, []
    for r in recs:
        g = r.get("graded") or {}
        why = None
        if r.get("refused"):
            why = f"refused: {r['refused']}"
        elif r.get("ungradable"):
            why = f"ungradable: {r['ungradable']}"
        elif not r.get("server_pre_lock"):
            why = "did not reach the server before the lock"
        elif not g:
            why = "not graded"
        elif not g.get("pool") or len(g.get("points") or {}) / g["pool"] < MATCHED_MIN:
            why = f"fewer than {MATCHED_MIN:.0%} of the pool matched the box"
        if why is None:
            got, why = _score(r)
        if why:
            out.append((r.get("date"), r.get("dg"), why))
            continue
        prev = by_date.get(r["date"])
        if prev is None or len(r.get("games") or []) > len(prev[0].get("games") or []):
            by_date[r["date"]] = (r,) + got
    return [by_date[d] for d in sorted(by_date)], out


def paired(xs):
    n = len(xs)
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else float("nan")
    se = sd / math.sqrt(n) if n > 1 else float("nan")
    return m, se, (m / se if se and se > 0 else float("nan"))


def read(recs, counts_only=False, today=None):
    el, out = eligible(recs)
    today = today or datetime.date.today().isoformat()
    res = {"eligible": len(el), "excluded": len(out), "excluded_why": out}
    if counts_only:
        return res
    due = today >= READ_FROM and (len(el) >= MIN_SLATES or (today >= FALLBACK_DATE and len(el) >= FALLBACK_MIN))
    if not due:
        res["verdict"] = (f"not read: the schedule allows the read from {READ_FROM} at {MIN_SLATES} eligible slates "
                          f"(or from {FALLBACK_DATE} at {FALLBACK_MIN}); today {today}, {len(el)} eligible")
        if today >= FALLBACK_DATE and len(el) < FALLBACK_MIN:
            res["verdict"] = f"insufficient: {len(el)} eligible slates at {today}"
        return res
    share = {a: [b[a] / opt for _r, b, opt in el] for a in ("mean", "gpp")}
    hit = {a: [1.0 if b[a] >= TOP_FRAC * opt else 0.0 for _r, b, opt in el] for a in ("mean", "gpp")}
    d_share = [g - m for g, m in zip(share["gpp"], share["mean"])]
    d_hit = [g - m for g, m in zip(hit["gpp"], hit["mean"])]
    p_m, p_se, p_z = paired(d_share)
    h_m, h_se, _hz = paired(d_hit)
    res.update(primary={"mean_diff": round(p_m, 5), "se": round(p_se, 5), "z": round(p_z, 3),
                        "mean_share": round(sum(share["mean"]) / len(el), 4),
                        "gpp_share": round(sum(share["gpp"]) / len(el), 4)},
               secondary={"mean_hits": sum(hit["mean"]), "gpp_hits": sum(hit["gpp"]),
                          "diff": round(h_m, 4), "se": round(h_se, 4)})
    passed = p_z >= 2.0 and (h_m >= -h_se if math.isfinite(h_se) else h_m >= 0)
    res["verdict"] = ("PASS: nba-gpp-1's two entries reached a larger share of each slate's best lineup than the mean "
                      "optimizer's two, by 2 SE, and reached the target line no less often") if passed else (
        "NOT PASSED: no improvement established on these slates (the mean optimizer stays; nba-gpp-1 stays research)")
    return res


def load(path):
    if os.path.isdir(path):
        recs = []
        for f in sorted(os.listdir(path)):
            if f.endswith(".json"):
                with open(os.path.join(path, f)) as fh:
                    recs.append(json.load(fh))
        return recs
    with open(path) as fh:
        d = json.load(fh)
    return d.get("captures") if isinstance(d, dict) else d


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    print(json.dumps(read(load(args[0]), counts_only="--counts-only" in sys.argv), indent=1))
