"""A recalibration of the NFL slate sim's player-prop rung probabilities: the
CANDIDATE, written and frozen before any game it will be judged on is played.
RESEARCH ONLY: nothing in the app imports this module and nothing reads its
coefficients until the registered read (research/nfl_slate_prop_recal_read.py).

Why (research/reports/live_audit_2026_12.md, section 2): on the frozen prop
logs of 2026 weeks 7-12 the slate sim's rung figures (nfl_game_sim's `marg`,
the share of simulated games in which the leg hits) are too extreme at both
ends -- rungs it prices at 7% hit 11%, rungs at 93% hit 87% -- while Kalshi's
mids on the same rungs are close to calibrated.

THE CANDIDATE, per leg type T in STATS (the props log's own type strings):

    q = sigmoid(a_T + b_T * logit(clip(p, 0.001, 0.999)))

p the sim's figure for a YES rung ("stat > line"). a_T, b_T are the weighted
maximum-likelihood logistic fit of the outcome on logit(p) over the CLOSE
sighting of every graded rung of DEV_WEEKS, each rung weighted 1 / (rungs of
its game x player x stat ladder at that sighting), rounded to 4 decimals and
written to research/data/nfl_slate_prop_recal/coefs.json. Any other leg type
is returned unchanged.

Which types, and why:
  Rec Yds, Receptions, TD   IN. Development slopes 0.69, 0.73, 0.78.
  Rush Yds                  OUT. The registered N2 read (accuracy_gaps.md 13.2:
                            role-conditional rushing SDs on the rushing rungs of
                            weeks 10-16) owns the rushing shape; a second test
                            on the same rungs would overlap its question.
  Pass Yds                  OUT. No miscalibration to correct in development
                            (slope 1.12, 172 ladders, log loss level with
                            Kalshi's).
  ML / Spread / Total       OUT. Not player props.

Rows, grading and voids are research/live_audit_2026_12/nfl_drift.py's,
imported, not copied: the props logs' `model[suffix].rungs` (first/last =
[ts, sim figure, Kalshi mid]), outcomes from Sleeper's weekly box, a prop
whose player has no recorded stat or game played that week skipped as void,
anytime TD = rushing + receiving + return/defensive TDs.

Usage (development; writes coefs.json and dev.json):
    python3 research/nfl_slate_prop_recal.py <props_dir> <outcomes.json>
"""
import collections
import hashlib
import json
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "live_audit_2026_12"))
import nfl_drift  # noqa: E402  (the audit's loader and grader, pinned by the registration)

STATS = ("Rec Yds", "Receptions", "TD")
DEV_WEEKS = ("07", "08", "09", "10", "11", "12")
CLIP = 0.001
DATA = os.path.join(_HERE, "data", "nfl_slate_prop_recal")
COEFS = os.path.join(DATA, "coefs.json")


def logit(p):
    p = min(1.0 - CLIP, max(CLIP, float(p)))
    return math.log(p / (1.0 - p))


def apply(coefs, typ, p):
    """The recalibrated figure for one rung; types outside the table unchanged."""
    c = (coefs or {}).get(typ)
    if not c:
        return float(p)
    return 1.0 / (1.0 + math.exp(-(c["a"] + c["b"] * logit(p))))


def fit_one(rs, slope_only=False):
    """Weighted ML logistic fit y ~ a + b logit(p) (Newton); a held at 0 when slope_only."""
    a, b = 0.0, 1.0
    zs = [logit(x["p"]) for x in rs]
    for _ in range(60):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, z in zip(rs, zs):
            q = 1.0 / (1.0 + math.exp(-(a + b * z)))
            e, v = x["w"] * (q - x["y"]), x["w"] * q * (1.0 - q)
            g0 += e
            g1 += e * z
            h00 += v
            h01 += v * z
            h11 += v * z * z
        if slope_only:
            if h11 <= 0:
                break
            da, db = 0.0, g1 / h11
        else:
            det = h00 * h11 - h01 * h01
            if abs(det) < 1e-12:
                break
            da, db = (h11 * g0 - h01 * g1) / det, (h00 * g1 - h01 * g0) / det
        a, b = a - da, b - db
        if abs(da) + abs(db) < 1e-10:
            break
    return {"a": round(a, 4), "b": round(b, 4)}


def fit(rows, form="per_stat"):
    """{type: {a, b}} over STATS. Forms compared in development: per_stat (the candidate's),
    per_stat_slope (a = 0) and pooled (one a, b for the three types)."""
    rows = [x for x in rows if x["type"] in STATS]
    if form == "pooled":
        c = fit_one(rows)
        return {t: dict(c) for t in STATS}
    return {t: fit_one([x for x in rows if x["type"] == t], slope_only=(form == "per_stat_slope")) for t in STATS}


def close_rows(props_dir, outcomes, weeks=None):
    """The graded CLOSE rungs of STATS (nfl_drift.load_rows), optionally of some weeks."""
    rows, skipped = nfl_drift.load_rows(props_dir, outcomes)
    rows = [x for x in rows if x["which"] == "last" and x["type"] in STATS
            and (weeks is None or x["week"] in weeks)]
    return rows, skipped


def score(rows, coefs, ref="raw"):
    """THE STATISTIC. Over `rows` (each with its ladder weight w): the weighted mean of
    (log loss of the reference - log loss of the recalibrated figure), POSITIVE = the
    recalibration is closer, and its SE clustered by game (ratio estimator:
    sqrt(G/(G-1) * sum_g (d_g - m w_g)^2) / W). ref "raw": the sim's own figure;
    ref "kalshi": Kalshi's mid on the same rung. Log loss clips at 0.001 (nfl_drift.ll)."""
    per = collections.defaultdict(lambda: [0.0, 0.0])
    lr = lq = 0.0
    for x in rows:
        q = apply(coefs, x["type"], x["p"])
        a = nfl_drift.ll(x["p"] if ref == "raw" else x["m"], x["y"])
        b = nfl_drift.ll(q, x["y"])
        lr += x["w"] * a
        lq += x["w"] * b
        per[x["game"]][0] += x["w"] * (a - b)
        per[x["game"]][1] += x["w"]
    W = sum(v[1] for v in per.values())
    G = len(per)
    if not W or G < 2:
        return {"games": G, "rungs": len(rows)}
    m = (lr - lq) / W
    se = math.sqrt(G / (G - 1.0) * sum((d - m * w) ** 2 for d, w in per.values())) / W
    return {"games": G, "rungs": len(rows), "ladders": round(W, 1), "ll_ref": round(lr / W, 5),
            "ll_recal": round(lq / W, 5), "gain": round(m, 5), "se": round(se, 5),
            "z": round(m / se, 3) if se else None}


def lowo(rows, form):
    """Leave-one-week-out: each week scored with coefficients fitted on the other weeks.
    Returns the pooled statistic and the per-game (d_g, w_g) it was built from."""
    weeks = sorted({x["week"] for x in rows})
    per = collections.defaultdict(lambda: [0.0, 0.0])
    for wk in weeks:
        c = fit([x for x in rows if x["week"] != wk], form)
        for x in rows:
            if x["week"] != wk:
                continue
            d = nfl_drift.ll(x["p"], x["y"]) - nfl_drift.ll(apply(c, x["type"], x["p"]), x["y"])
            per[x["game"]][0] += x["w"] * d
            per[x["game"]][1] += x["w"]
    W = sum(v[1] for v in per.values())
    G = len(per)
    m = sum(v[0] for v in per.values()) / W
    se = math.sqrt(G / (G - 1.0) * sum((d - m * w) ** 2 for d, w in per.values())) / W
    return {"games": G, "gain": round(m, 5), "se": round(se, 5), "z": round(m / se, 3)}, dict(per)


def power(gain, se_dev, games_dev, games_test, z_crit=2.0):
    """P(z > z_crit) on games_test games when the true gain is `gain` and the per-game
    spread is development's (normal approximation; SE scales with 1/sqrt(games))."""
    se = se_dev * math.sqrt(games_dev / float(games_test))
    return 0.5 * (1.0 + math.erf((gain / se - z_crit) / math.sqrt(2.0)))


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main(props_dir, outcomes_path):
    outcomes = json.load(open(outcomes_path))
    rows, skipped = close_rows(props_dir, outcomes, DEV_WEEKS)
    forms = {}
    for form in ("per_stat", "per_stat_slope", "pooled"):
        forms[form], _per = lowo(rows, form)
    coefs = fit(rows, "per_stat")
    cv, _per = lowo(rows, "per_stat")
    insample = score(rows, coefs)
    by_stat = {t: {"lowo": lowo([x for x in rows if x["type"] == t], "per_stat")[0],
                   "in_sample_vs_raw": score([x for x in rows if x["type"] == t], coefs),
                   "in_sample_vs_kalshi": score([x for x in rows if x["type"] == t], coefs, ref="kalshi")}
               for t in STATS}
    pw = {str(g): {"at_dev_gain": round(power(cv["gain"], cv["se"], cv["games"], g), 3),
                   "at_half_dev_gain": round(power(cv["gain"] / 2.0, cv["se"], cv["games"], g), 3)}
          for g in (60, 75, 88)}
    dev = {"weeks": list(DEV_WEEKS), "rungs": len(rows), "games": cv["games"],
           "props_files_sha256": {"nfl_props_2026_w%s.json" % w: sha256(os.path.join(props_dir,
                                                                                   "nfl_props_2026_w%s.json" % w))
                                  for w in DEV_WEEKS},
           "outcomes_sha256": sha256(outcomes_path),
           "forms_lowo": forms, "candidate_form": "per_stat",
           "lowo": cv, "in_sample_vs_raw": insample,
           "in_sample_vs_kalshi": score(rows, coefs, ref="kalshi"),
           "raw_vs_kalshi": score(rows, {}, ref="kalshi"),
           "by_stat": by_stat, "power": pw, "skipped": dict(skipped)}
    os.makedirs(DATA, exist_ok=True)
    with open(COEFS, "w") as fh:
        json.dump({"candidate": "per-stat two-parameter logistic recalibration of the slate sim's prop rung figure",
                   "formula": "q = sigmoid(a + b * logit(clip(p, 0.001, 0.999)))",
                   "fitted_on": "2026 weeks 7-12, close rungs, ladders weighted 1/rungs",
                   "stats": coefs}, fh, indent=1, sort_keys=True)
        fh.write("\n")
    with open(os.path.join(DATA, "dev.json"), "w") as fh:
        json.dump(dev, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(json.dumps({"coefs": coefs, "forms_lowo": forms, "in_sample": insample, "by_stat": by_stat,
                      "power": pw}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
