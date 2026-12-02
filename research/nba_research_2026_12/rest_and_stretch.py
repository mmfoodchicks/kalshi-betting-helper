"""Two small checks on the committed out-of-sample NBA rows.

Data: research/data/nba_deep_validation_2024.json (2024-25, 1,216 games) and
..._2025.json (2025-26, 1,202 games). Each row carries the date, the two
clubs, `prod` = the production board model's home-win probability replayed out
of sample (basket.py's ratings as of the game; see nba_deep_validation.md),
`deep` = the deep engine's, and y = 1 when the home side won.

EXPLORATORY, written 2026-12-02 AFTER both seasons had been read by the deep
engine's own validation. Nothing here is a registered test and nothing ships
from it: "fit on 2024-25, score on 2025-26" below is honest out-of-sample
arithmetic for the coefficients, but the idea of looking was formed with both
seasons already seen. The registered sketches in the report use 2026-27 games.

Check A -- the stretch. logit(p') = a + b * logit(prod), (a, b) fitted on
2024-25, scored on 2025-26. How much log loss does recalibrating the
under-confident production figure recover, by itself?

Check B -- rest. On top of A's stretched figure, three schedule terms known
before the tip, each as (home flag - away flag):
    b2b     the side played yesterday (calendar date in the row, which is the
            UTC date of the tip: a late West-coast game can land on the next
            UTC day, so a few back-to-backs are missed or split -- the flag is
            "previous game on the previous or same UTC date")
    rest3   the side has had 3+ days off
Fitted on 2024-25, scored on 2025-26 against A alone (paired, SE over games).
A side's first game of the file has no flags. The file holds 1,216 of 1,230
(1,202 of 1,230) games, so a handful of flags are wrong by omission.

Usage: nice -n 10 python3 research/nba_research_2026_12/rest_and_stretch.py
"""
import datetime
import json
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def logit(p):
    p = min(1 - 1e-6, max(1e-6, p))
    return math.log(p / (1 - p))


def sig(x):
    return 1.0 / (1.0 + math.exp(-x)) if x >= 0 else math.exp(x) / (1.0 + math.exp(x))


def load(year):
    rows = json.load(open(os.path.join(ROOT, "research", "data", f"nba_deep_validation_{year}.json")))["rows"]
    rows = sorted(rows, key=lambda r: (r["date"], r["id"]))
    last = {}
    out = []
    for r in rows:
        d = datetime.date.fromisoformat(r["date"])
        f = {}
        for side in ("home", "away"):
            prev = last.get(r[side])
            gap = (d - prev).days if prev else None
            f[side] = {"b2b": 1.0 if gap is not None and gap <= 1 else 0.0,
                       "rest3": 1.0 if gap is not None and gap >= 4 else 0.0}
        out.append({"y": float(r["y"]), "lp": logit(r["prod"]), "ld": logit(r["deep"]),
                    "b2b": f["home"]["b2b"] - f["away"]["b2b"],
                    "rest3": f["home"]["rest3"] - f["away"]["rest3"],
                    "hb": f["home"]["b2b"], "ab": f["away"]["b2b"], "date": r["date"]})
        last[r["home"]] = d
        last[r["away"]] = d
    return out


def fit(rows, feats, ridge=1e-6, iters=60):
    """Logistic regression by Newton's method, intercept first. Pure Python."""
    k = len(feats) + 1
    w = [0.0] * k
    for _ in range(iters):
        g = [0.0] * k
        h = [[0.0] * k for _ in range(k)]
        for r in rows:
            x = [1.0] + [r[f] for f in feats]
            p = sig(sum(a * b for a, b in zip(w, x)))
            e = p - r["y"]
            v = p * (1 - p)
            for i in range(k):
                g[i] += e * x[i]
                for j in range(k):
                    h[i][j] += v * x[i] * x[j]
        for i in range(k):
            g[i] += ridge * w[i]
            h[i][i] += ridge
        # solve h d = g (Gaussian elimination)
        m = [h[i][:] + [g[i]] for i in range(k)]
        for i in range(k):
            piv = max(range(i, k), key=lambda q: abs(m[q][i]))
            m[i], m[piv] = m[piv], m[i]
            for q in range(i + 1, k):
                t = m[q][i] / m[i][i]
                for c in range(i, k + 1):
                    m[q][c] -= t * m[i][c]
        d = [0.0] * k
        for i in reversed(range(k)):
            d[i] = (m[i][k] - sum(m[i][c] * d[c] for c in range(i + 1, k))) / m[i][i]
        w = [a - b for a, b in zip(w, d)]
        if max(abs(x) for x in d) < 1e-10:
            break
    # standard errors from the inverse Hessian's diagonal (independent games)
    inv = []
    for col in range(k):
        m = [h[i][:] + [1.0 if i == col else 0.0] for i in range(k)]
        for i in range(k):
            piv = max(range(i, k), key=lambda q: abs(m[q][i]))
            m[i], m[piv] = m[piv], m[i]
            for q in range(i + 1, k):
                t = m[q][i] / m[i][i]
                for c in range(i, k + 1):
                    m[q][c] -= t * m[i][c]
        d = [0.0] * k
        for i in reversed(range(k)):
            d[i] = (m[i][k] - sum(m[i][c] * d[c] for c in range(i + 1, k))) / m[i][i]
        inv.append(d[col])
    return w, [math.sqrt(max(0.0, v)) for v in inv]


def ll_rows(rows, w, feats):
    out = []
    for r in rows:
        p = sig(w[0] + sum(a * r[f] for a, f in zip(w[1:], feats)))
        p = min(1 - 1e-9, max(1e-9, p))
        out.append(-math.log(p if r["y"] else 1 - p))
    return out


def mean_se(xs):
    n = len(xs)
    m = sum(xs) / n
    return m, math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1) / n)


def main():
    tr, te = load(2024), load(2025)
    ident = [0.0, 1.0]
    res = {}
    for name, rows in (("2024-25", tr), ("2025-26", te)):
        m, _ = mean_se(ll_rows(rows, ident, ["lp"]))
        w, se = fit(rows, ["lp"])
        res[name] = {"n": len(rows), "prod_logloss": round(m, 5),
                     "own_season_slope": round(w[1], 3), "slope_se": round(se[1], 3),
                     "own_season_intercept": round(w[0], 3),
                     "home_b2b_games": int(sum(r["hb"] for r in rows)),
                     "away_b2b_games": int(sum(r["ab"] for r in rows))}
    # A: stretch fitted on 2024-25, scored on 2025-26
    wa, sea = fit(tr, ["lp"])
    base = ll_rows(te, ident, ["lp"])
    a = ll_rows(te, wa, ["lp"])
    d, se = mean_se([x - y for x, y in zip(a, base)])
    res["A_stretch"] = {"fit_2024_25": [round(x, 4) for x in wa], "fit_se": [round(x, 4) for x in sea],
                        "test_logloss_identity": round(sum(base) / len(base), 5),
                        "test_logloss_stretched": round(sum(a) / len(a), 5),
                        "diff": round(d, 5), "se": round(se, 5), "z": round(d / se, 2)}
    # A by season phase on the test season (own-season slope, first 60 days vs after)
    d0 = datetime.date.fromisoformat(te[0]["date"])
    for lab, sel in (("first_60_days", lambda r: (datetime.date.fromisoformat(r["date"]) - d0).days < 60),
                     ("after_60_days", lambda r: (datetime.date.fromisoformat(r["date"]) - d0).days >= 60)):
        for nm, rows in (("2024-25", tr), ("2025-26", te)):
            dd = datetime.date.fromisoformat(rows[0]["date"])
            sub = [r for r in rows if ((datetime.date.fromisoformat(r["date"]) - dd).days < 60) == (lab == "first_60_days")]
            w, s = fit(sub, ["lp"])
            res.setdefault("slope_by_phase", {})[f"{nm} {lab}"] = {"n": len(sub), "slope": round(w[1], 3),
                                                                  "se": round(s[1], 3)}
    # the replayed model's log loss over each season's first 264 games (the live
    # 2026-27 record held 528 rows = 264 games on 2026-12-02), to read the live
    # 0.6477 against
    for nm, rows in (("2024-25", tr), ("2025-26", te)):
        m, s_ = mean_se(ll_rows(rows[:264], ident, ["lp"]))
        w, s2 = fit(rows[:264], ["lp"])
        res.setdefault("first_264_games", {})[nm] = {"prod_logloss": round(m, 4), "se": round(s_, 4),
                                                    "slope": round(w[1], 3), "slope_se": round(s2[1], 3),
                                                    "home_win_rate": round(sum(r["y"] for r in rows[:264]) / 264, 3)}
    # B: rest terms on top of the stretch
    feats = ["lp", "b2b", "rest3"]
    wb, seb = fit(tr, feats)
    b = ll_rows(te, wb, feats)
    d, se = mean_se([x - y for x, y in zip(b, a)])
    res["B_rest"] = {"features": feats, "fit_2024_25": [round(x, 4) for x in wb],
                     "fit_se": [round(x, 4) for x in seb],
                     "test_logloss": round(sum(b) / len(b), 5),
                     "diff_vs_A": round(d, 5), "se": round(se, 5), "z": round(d / se, 2)}
    # the same coefficients fitted on the TEST season, for the size only (in sample)
    wt, set_ = fit(te, feats)
    res["B_rest"]["fit_2025_26_in_sample"] = [round(x, 4) for x in wt]
    res["B_rest"]["fit_2025_26_se"] = [round(x, 4) for x in set_]
    # pooled size of the b2b term in points: d logit / d margin ~ 1 / (0.55 * 12.5) is NOT assumed;
    # report the logit coefficient and what it does to a 60% favourite
    wp, sep = fit(tr + te, feats)
    p60 = sig(logit(0.60) + wp[2])
    res["B_rest"]["pooled_fit"] = [round(x, 4) for x in wp]
    res["B_rest"]["pooled_se"] = [round(x, 4) for x in sep]
    res["B_rest"]["pooled_b2b_moves_a_60pct_home_side_to"] = round(p60, 4)
    print(json.dumps(res, indent=1))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rest_and_stretch.json"), "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
