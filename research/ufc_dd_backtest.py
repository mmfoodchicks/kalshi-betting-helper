"""UFC deep dive, step 3: the fight-winner model against the book, offline.

Reads research/data/ufc_dd/bouts.json (ufc_dd_fetch.py) and writes
research/data/ufc_dd/backtest.json. Deterministic: no network, no random draw.

DEFINITIONS (every figure in the report's section B.3 is one of these)

  bout set        completed UFC bouts of a calendar year with a flagged winner,
                  BOTH an ESPN moneyline pair and a model figure
                  (ufc_backtest.predict returns None when the two fighters have
                  fewer than 2 rated fights between them).
  market          ESPN's `moneyLine` per athlete from the first odds provider,
                  de-vigged a/(a+b): ufc_backtest.bouts' own market. On a
                  finished bout this is the CLOSING line.
  p_prod          ufc_backtest.predict as shipped: ufc_sim.win_prob on
                  ufc_data.fighter_rating(as_of = bout date). Box-score rates
                  are point-in-time; `career` (durability, finish rate) and the
                  strength-of-schedule multiplier read TODAY's records, so the
                  bout being predicted is inside the durability figure.
  p_pit           the same with each fighter's career record rolled back:
                  today's (wins, losses, finish losses) minus his bouts in the
                  table dated on or after this bout. Strength of schedule is
                  NOT rolled back (opponents' records are today's); non-UFC
                  bouts after the date are not removed (not in the table).
  p_live          p_pit plus ufc_sim._apply_bio's adjustments (age over 34,
                  reach, stance) with AGE AS OF THE BOUT -- the figure the live
                  board would have simulated from, less its Monte-Carlo noise.
  log loss/Brier  per bout, probability of side A against A's result.
  paired diff     model log loss minus market log loss per bout; its SE is
                  clustered by card (bouts of one date are one cluster),
                  ratio-estimator form.
  blend weight    argmin over w in {0, 0.05, ..., 1} of the log loss of
                  w*model + (1-w)*market. "in sample" = fitted and scored on the
                  same bouts (what model_trust records); "held out" = fitted on
                  earlier years, scored on the next.
  slope           logistic regression of the result on logit(model): 1 is
                  calibrated, under 1 is over-confident.
"""
import datetime
import math

import ufc_dd_common as C

racing, ufc_data, ufc_backtest, ufc_sim = C.install()


def ll(p, y):
    p = min(1 - 1e-9, max(1e-9, p))
    return -math.log(p if y else 1 - p)


def cluster_se(rows):
    """rows: [(cluster, value)] -> (mean, clustered SE, n, clusters)."""
    n = len(rows)
    if not n:
        return None, None, 0, 0
    mean = sum(v for _c, v in rows) / n
    by = {}
    for c, v in rows:
        s = by.setdefault(c, [0.0, 0])
        s[0] += v
        s[1] += 1
    G = len(by)
    if G < 2:
        return mean, None, n, G
    ss = sum((s - mean * k) ** 2 for s, k in by.values())
    return mean, math.sqrt(G / (G - 1.0) * ss) / n, n, G


def metrics(rows, key):
    n = len(rows)
    if not n:
        return {"n": 0}
    return {"n": n,
            "acc": round(sum(1 for r in rows if (r[key] >= 0.5) == bool(r["y"])) / n, 4),
            "brier": round(sum((r[key] - r["y"]) ** 2 for r in rows) / n, 4),
            "logloss": round(sum(ll(r[key], r["y"]) for r in rows) / n, 4)}


def paired(rows, key, ref="mkt"):
    m, se, n, G = cluster_se([(r["date"], ll(r[key], r["y"]) - ll(r[ref], r["y"])) for r in rows])
    return {"n": n, "cards": G, "diff": round(m, 4) if m is not None else None,
            "se": round(se, 4) if se is not None else None,
            "z": round(m / se, 2) if se else None}


def fit_w(rows, key):
    best = (None, None)
    for i in range(21):
        w = i / 20.0
        v = sum(ll(w * r[key] + (1 - w) * r["mkt"], r["y"]) for r in rows) / len(rows)
        if best[1] is None or v < best[1]:
            best = (w, v)
    return best[0], round(best[1], 4)


def slope(rows, key):
    """1-D logistic fit y ~ sigmoid(a + b*logit(p)) by Newton; returns (a, b)."""
    xs = [math.log(min(1 - 1e-6, max(1e-6, r[key])) / (1 - min(1 - 1e-6, max(1e-6, r[key])))) for r in rows]
    ys = [r["y"] for r in rows]
    a = b = 0.0
    for _ in range(50):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, y in zip(xs, ys):
            p = 1 / (1 + math.exp(-(a + b * x)))
            g0 += p - y
            g1 += (p - y) * x
            w = p * (1 - p)
            h00 += w
            h01 += w * x
            h11 += w * x * x
        det = h00 * h11 - h01 * h01
        if abs(det) < 1e-12:
            break
        a -= (h11 * g0 - h01 * g1) / det
        b -= (h00 * g1 - h01 * g0) / det
    return round(a, 3), round(b, 3)


def career_asof(table):
    """at(fid, date, career) -> (wins, losses, finish losses, finish wins): today's
    record minus the fighter's table bouts on or after `date`."""
    later = {}
    for r in table:
        for me, won in ((r["a"], r["y"] == 1), (r["b"], r["y"] == 0)):
            later.setdefault(me, []).append((r["date"], won, r.get("method") in ("ko", "sub")))

    def at(fid, date, car):
        if not car:
            return None
        w, l, fin, ffor = car[0], car[1], car[4], car[2] + car[3]
        for d, won, finish in later.get(fid, ()):
            if d >= date:
                if won:
                    w -= 1
                    if finish:
                        ffor -= 1
                else:
                    l -= 1
                    if finish:
                        fin -= 1
        return max(0, w), max(0, l), max(0, fin), max(0, ffor)
    return at


def age_at(dob, date):
    if not dob:
        return None
    b = datetime.date.fromisoformat(dob)
    d = datetime.date.fromisoformat(date)
    return d.year - b.year - ((d.month, d.day) < (b.month, b.day))


def apply_bio_asof(ra, rb, bios, date):
    """ufc_sim._apply_bio with the bio read from the table and age as of the bout."""
    orig = ufc_data.fighter_bio
    def bio(fid):
        b = bios.get(fid) or {}
        return {"age": age_at(b.get("dob"), date), "reach": b.get("reach"), "stance": b.get("stance") or ""}
    ufc_data.fighter_bio = bio
    try:
        ufc_sim._apply_bio(ra, rb)
    finally:
        ufc_data.fighter_bio = orig


def build_rows(d):
    table, bios = d["bouts"], d["bios"]
    at = career_asof(table)
    rows, n_roll = [], 0
    for r in table:
        if r.get("p_prod") is None:
            continue
        ra, rb = dict(r["ra"], id=r["a"]), dict(r["rb"], id=r["b"])
        pit = []
        for fid, rt in ((r["a"], ra), (r["b"], rb)):
            c = at(fid, r["date"], rt.get("career"))
            x = dict(rt)
            if c is not None:
                n = c[0] + c[1]
                if (c[0], c[1], c[2]) != tuple(rt["career"][i] for i in (0, 1, 4)):
                    n_roll += 1
                du = (1 - c[2] / n) if n > 0 else ufc_data._LG["durability"]
                x["durability"] = round(ufc_data._shrink(du, ufc_data._LG["durability"], n), 3)
            pit.append(x)
        p_pit = ufc_sim.win_prob(pit[0], pit[1])
        la, lb = dict(pit[0]), dict(pit[1])
        apply_bio_asof(la, lb, bios, r["date"])
        p_live = ufc_sim.win_prob(la, lb)
        rows.append({"date": r["date"], "year": int(r["date"][:4]), "y": r["y"], "mkt": r["mkt_a"],
                     "p_prod": r["p_prod"], "p_pit": p_pit, "p_live": p_live,
                     "min_f": min(r["ra"].get("fights", 0), r["rb"].get("fights", 0))})
    return rows, n_roll


def main():
    d = C.load("bouts.json")
    rows, n_roll = build_rows(d)
    priced = [r for r in rows if r["mkt"] is not None]
    out = {"table_bouts": len(d["bouts"]), "modelled": len(rows), "priced": len(priced),
           "career_rows_rolled_back": n_roll, "by_year": {}, "variants": {}, "blend": {}, "calibration": {}}
    years = sorted({r["year"] for r in priced})
    for y in years + ["all"]:
        S = [r for r in priced if y == "all" or r["year"] == y]
        o = {"market": metrics(S, "mkt")}
        for k in ("p_prod", "p_pit", "p_live"):
            o[k] = {**metrics(S, k), "vs_market": paired(S, k), "slope": slope(S, k)}
        o["pit_vs_prod"] = paired(S, "p_pit", "p_prod")
        o["live_vs_pit"] = paired(S, "p_live", "p_pit")
        o["in_sample_w"] = {k: fit_w(S, k) for k in ("p_prod", "p_live")}
        # the served blend (effective weight 0.10) against the market alone
        for r in S:
            r["b10"] = 0.10 * r["p_live"] + 0.90 * r["mkt"]
        o["blend_0.10_live_vs_market"] = paired(S, "b10")
        o["thin_min_fights_lt3"] = {"n": sum(1 for r in S if r["min_f"] < 3)}
        out["by_year"][str(y)] = o
    # model_trust's own measurement: the first 300 priced 2025 bouts, in sample
    first = [r for r in priced if r["year"] == 2025][:300]
    if first:
        w, v = fit_w(first, "p_prod")
        out["trust_replica"] = {"n": len(first), "model": metrics(first, "p_prod"), "market": metrics(first, "mkt"),
                                "best_w": w, "best_ll": v, "last_date": first[-1]["date"]}
    # held-out blend: fit on the past, score on the next year
    for i, y in enumerate(years[1:], 1):
        train = [r for r in priced if r["year"] in years[:i]]
        test = [r for r in priced if r["year"] == y]
        for k in ("p_prod", "p_live"):
            w, _v = fit_w(train, k)
            for r in test:
                r["bw"] = w * r[k] + (1 - w) * r["mkt"]
            out["blend"][f"{k}:fit<{y}:test{y}"] = {"w": w, **paired(test, "bw")}
    # reliability of the model's favourite, 10-point bins (both years pooled)
    for k in ("p_live", "mkt"):
        bins = {}
        for r in priced:
            p, y = (r[k], r["y"]) if r[k] >= 0.5 else (1 - r[k], 1 - r["y"])
            b = min(9, int(p * 10))
            s = bins.setdefault(b, [0, 0.0, 0])
            s[0] += 1
            s[1] += p
            s[2] += y
        out["calibration"][k] = {f"{b * 10}-{b * 10 + 10}": {"n": s[0], "mean_p": round(s[1] / s[0], 3),
                                                              "hit": round(s[2] / s[0], 3)}
                                 for b, s in sorted(bins.items())}
    # how far the model sits from the book, and what its big disagreements did
    gaps = [(abs(r["p_live"] - r["mkt"]), r) for r in priced]
    for cut in (0.10, 0.20, 0.30):
        S = [r for g, r in gaps if g >= cut]
        if S:
            # the side the model likes MORE than the book: did it win as often as either said?
            side = [((r["p_live"], r["mkt"], r["y"]) if r["p_live"] > r["mkt"] else
                     (1 - r["p_live"], 1 - r["mkt"], 1 - r["y"])) for r in S]
            out["variants"][f"gap>={cut}"] = {"n": len(S), "model_says": round(sum(a for a, _b, _c in side) / len(S), 3),
                                              "book_says": round(sum(b for _a, b, _c in side) / len(S), 3),
                                              "won": round(sum(c for _a, _b, c in side) / len(S), 3)}
    C.save("backtest.json", out)
    import json
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
