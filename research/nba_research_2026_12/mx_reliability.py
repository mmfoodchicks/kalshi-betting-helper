"""What the published Matchups record says about the NBA prop engine, from the
record's own summary (snapshot/mx-record-nba-latest.json; no row-level data
leaves the server, so everything here is arithmetic on the published sums).

1. Reliability by stat: the record's ten bins of the engine's CLOSE figure
   (c_p, the last pre-game sighting within 2 h of the start) against the hit
   rate. A binned calibration slope: weighted logistic regression of the
   bin's hit rate on logit(bin's mean p). Slope < 1 = the engine's figures
   are too extreme (over-confident / too narrow a distribution on the
   tails); > 1 = too compressed. BINNED, so it understates curvature inside
   a bin; and the bin z-scores use a design effect n / n_eff from the same
   file (a ladder's rungs are one forecast), which is the record's own
   "ladder counts once" weighting, not a game-clustered SE.

2. Engine vs Kalshi, close and first sighting, per stat: diff, SE (the
   record's, clustered by game), z; and the same in "share of the way from a
   coin to Kalshi".

3. +EV picks: ROI and its SE beside the cost of betting blind -- Kalshi's
   taker fee 0.07 x P x (1 - P) per contract (prop_value.py's reading of the
   fee schedule) plus half the book's spread. The spread is NOT in the file;
   1.0c (half of the ~2c believable-book spread measured in the 2026-12-02
   cross-section) is used and labelled an assumption.

Usage: python3 research/nba_research_2026_12/mx_reliability.py
"""
import json
import math
import os

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "snapshot")


def logit(p):
    return math.log(p / (1 - p))


def sig(x):
    return 1.0 / (1.0 + math.exp(-x))


def slope(bins):
    """Weighted logistic fit hit ~ a + b * logit(p) on binned data (Newton)."""
    a, b = 0.0, 1.0
    for _ in range(50):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for r in bins:
            x = logit(r["p"])
            q = sig(a + b * x)
            e = r["n"] * (q - r["hit"])
            v = r["n"] * q * (1 - q)
            g0 += e
            g1 += e * x
            h00 += v
            h01 += v * x
            h11 += v * x * x
        det = h00 * h11 - h01 * h01
        da = (h11 * g0 - h01 * g1) / det
        db = (h00 * g1 - h01 * g0) / det
        a, b = a - da, b - db
        if abs(da) + abs(db) < 1e-12:
            break
    return a, b, math.sqrt(h00 / det)          # SE of b, rows taken as independent


def main():
    m = json.load(open(os.path.join(D, "mx-record-nba-latest.json")))
    out = {}
    for stat, s in m["stats"].items():
        c = s["close"]
        deff = c["n"] / c["n_eff"]
        a, b, se = slope(s["calibration"])
        bins = []
        for r in s["calibration"]:
            sd = math.sqrt(r["p"] * (1 - r["p"]) / r["n"] * deff)
            bins.append({"p": round(r["p"], 3), "hit": round(r["hit"], 3), "n": r["n"],
                         "z_design": round((r["hit"] - r["p"]) / sd, 2)})
        blk = {"design_effect": round(deff, 2), "binned_slope": round(b, 3),
               "slope_se_design": round(se * math.sqrt(deff), 3), "intercept": round(a, 3), "bins": bins}
        for sg in ("first", "close"):
            v = s[sg]["vs_market"]
            pk = s[sg]["picks_ev"]["muted"]
            hp = s[sg]["picks_hp"]
            blk[sg] = {
                "n": v["n"], "games": v["games"], "ll_engine": round(v["ll_eng"], 4),
                "ll_kalshi": round(v["ll_mkt"], 4), "kalshi_better_by": round(v["diff"], 4),
                "se": round(v["se"], 4), "z": round(v["diff"] / v["se"], 2), "decided": v["decided"],
                "ev_picks": pk["n"], "ev_roi": round(pk["roi"], 4), "ev_roi_se": round(pk["se"], 4),
                "hp_said": round(hp["pred"], 4), "hp_hit": round(hp["hit"], 4), "hp_n": hp["n"]}
        out[stat] = blk
    # the cost of a blind one-contract bet at a ~45c ask: fee + half-spread, over the stake
    fee = 0.07 * 0.45 * 0.55 * 100.0
    out["blind_bet_cost"] = {"ask_c": 45, "fee_c": round(fee, 2), "half_spread_c_ASSUMED": 1.0,
                             "roi": round(-(fee + 1.0) / (45 + fee), 4)}
    print(json.dumps(out, indent=1))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mx_reliability.json"), "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
