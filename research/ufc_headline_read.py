"""The registered read of the UFC headline test (registered 2026-12-03).

The question. Since 2026-12-03 the UFC page's big number is Kalshi's own price (ufc_prices.MODEL_WEIGHT 0): the
fight model lost to the closing line by 0.0896 nats a bout on 1,107 priced bouts, its held-out blend weight was
0.00, and on 98 settled fights it trailed Kalshi's pre-fight mid by 0.0548 (SE 0.0370) -- research/reports/
ufc_deep_dive.md B.2, B.3. The model earns weight back only here: does it beat Kalshi's mid on fights nobody has
read, both forecasts frozen at the same pre-fight moment?

THE RULE is research/data/ufc_headline/prereg.json, committed with this file BEFORE any row it reads existed. This
docstring describes it; the file decides.

  Data: the server's predlog shadow bucket `ufc_reg` (predlog._harvest_ufc), one row per FIGHT (the smaller of its
    two KXUFCFIGHT tickers), logged at the first look where both fighters' books were usable (ufc_combo.believable:
    a real bid and ask within 20c, something traded), the bout's start known and ahead, and before midnight ET of
    the card's day: `prob` = the model's figure for that ticker's fighter, `mkt` = Kalshi's de-vigged MID for the
    same fighter, written in ONE row at ONE moment (first write wins). Graded off the owning `ufc` row's
    settlement; only a yes/no outcome is scored (a draw, a no-contest or a void is left out, counted).
  Population: rows logged at or after the registration time; the FIRST 300 distinct graded fights in event order
    (event_ts, then ticker). Nothing later enters this read.
  Statistic: d_i = LL(Kalshi) - LL(model) per fight, LL the log loss with p clipped to [0.001, 0.999] (predlog._ll);
    D = mean d (positive = the model better); SE clustered by CARD (the event ticker's date, e.g. 26DEC05):
    Var(D) = G/(G-1) x sum_g (sum_{i in g} (d_i - D))^2 / N^2.
  Criterion: PASS when D > 2 SE. Read once, at the first pull where 300 graded fights exist.
  Decision: PASS -> the model may return to the headline; the weight is the owner's decision with this read in hand
    (the in-sample log-loss-minimising blend weight is reported as information, nothing more). Not a pass -> the
    weight stays 0 and the result is "improvement not established", never "the model has no information"; any new
    test uses only fights after this read.
  Reported, deciding nothing: each side's log loss and Brier, the blend weight, the per-card table.

    python3 research/ufc_headline_read.py status --pairs ufc-reg-pairs-latest.json   # counts only, any time
    python3 research/ufc_headline_read.py read --pairs ufc-reg-pairs-latest.json     # once, at 300 graded fights

`--pairs` is the server's /api/predlog/paired?owner=ufc&shadow=ufc_reg, pulled to sim-history as
errors/ufc-reg-pairs-latest.json by the error-log workflow. Stdlib only.
"""
import argparse
import calendar
import json
import math
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
REG = os.path.join(_HERE, "data", "ufc_headline", "prereg.json")
OUT = os.path.join(_HERE, "data", "ufc_headline", "read.json")
BUCKET = "ufc_reg"


def _rule():
    with open(REG) as fh:
        return json.load(fh)


def _reg_ts(rule):
    return calendar.timegm(time.strptime(rule["registered_utc"], "%Y-%m-%dT%H:%M:%SZ"))


def _ll(q, y):
    q = min(0.999, max(0.001, float(q)))
    return -math.log(q if y else 1 - q)


def card_of(ticker):
    """The card a fight belongs to: the event ticker's date (KXUFCFIGHT-26DEC05RILSAN-RIL -> 26DEC05)."""
    parts = (ticker or "").split("-")
    return parts[1][:7] if len(parts) >= 3 else None


def fights(rows, rule):
    """(scored, counts): the distinct graded fights of the registered bucket in event order, and the counts
    (logged, graded yes/no, settled otherwise, ungraded) -- no outcome is read for `counts`."""
    t0 = _reg_ts(rule)
    seen, cand = set(), []
    counts = {"logged": 0, "graded": 0, "settled_not_yes_no": 0, "ungraded": 0, "before_registration": 0}
    for r in sorted(rows or [], key=lambda r: (r.get("event_ts") or 0, r.get("ticker") or "")):
        s = (r.get("shadow") or {}).get(BUCKET)
        if not s or s.get("prob") is None or s.get("mkt") is None:
            continue
        if (s.get("ts") or 0) < t0:
            counts["before_registration"] += 1
            continue
        ek = (r.get("ticker") or "").split("-")[1] if len((r.get("ticker") or "").split("-")) >= 3 else None
        if ek is None or ek in seen:
            continue                    # one row per fight (the logger writes one; a second is never counted)
        seen.add(ek)
        counts["logged"] += 1
        if r.get("graded") != 1:
            counts["ungraded"] += 1
            continue
        if r.get("outcome") not in (0, 1, 0.0, 1.0):
            counts["settled_not_yes_no"] += 1
            continue
        counts["graded"] += 1
        cand.append({"ticker": r["ticker"], "card": card_of(r["ticker"]), "p_model": float(s["prob"]),
                     "p_kalshi": float(s["mkt"]), "y": int(r["outcome"]), "event_ts": r.get("event_ts")})
    return cand, counts


def statistic(F):
    """D, its card-clustered SE, N, G for fights F (each with p_model, p_kalshi, y, card)."""
    d = [_ll(f["p_kalshi"], f["y"]) - _ll(f["p_model"], f["y"]) for f in F]
    N = len(d)
    if N == 0:
        return None, None, 0, 0
    D = sum(d) / N
    by = {}
    for f, x in zip(F, d):
        by.setdefault(f["card"], 0.0)
        by[f["card"]] += x - D
    G = len(by)
    if G < 2:
        return D, None, N, G
    var = G / (G - 1) * sum(v * v for v in by.values()) / (N * N)
    return D, math.sqrt(var), N, G


def blend_weight(F):
    """In-sample log-loss-minimising w in w x model + (1 - w) x Kalshi on a 0.01 grid (information only)."""
    best = None
    for k in range(101):
        w = k / 100.0
        ll = sum(_ll(w * f["p_model"] + (1 - w) * f["p_kalshi"], f["y"]) for f in F) / len(F)
        if best is None or ll < best[1] - 1e-15:
            best = (w, ll)
    return best


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("status", "read"))
    ap.add_argument("--pairs", required=True)
    a = ap.parse_args(argv)
    rule = _rule()
    with open(a.pairs) as fh:
        rows = (json.load(fh) or {}).get("rows") or []
    F, counts = fights(rows, rule)
    need = int(rule["minimum"]["graded_fights"])
    if a.mode == "status":
        print(json.dumps({"counts": counts, "cards_graded": len({f["card"] for f in F}), "minimum": need,
                          "readable": counts["graded"] >= need}, indent=1))
        return 0
    if os.path.exists(OUT):
        print("refused: this test has been read (research/data/ufc_headline/read.json); a read is once")
        return 2
    if counts["graded"] < need:
        print(f"refused: {counts['graded']} graded fights of the {need} the rule needs")
        return 2
    F = F[:need]
    D, se, N, G = statistic(F)
    w, _llw = blend_weight(F)
    out = {"id": rule["id"], "read_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "n_fights": N, "n_cards": G, "D_nats_model_better": round(D, 5), "se": round(se, 5) if se else None,
           "z": round(D / se, 3) if se else None,
           "verdict": "PASS" if (se and D > 2 * se) else "NOT ESTABLISHED",
           "reported_only": {
               "logloss_model": round(sum(_ll(f["p_model"], f["y"]) for f in F) / N, 5),
               "logloss_kalshi": round(sum(_ll(f["p_kalshi"], f["y"]) for f in F) / N, 5),
               "brier_model": round(sum((f["p_model"] - f["y"]) ** 2 for f in F) / N, 5),
               "brier_kalshi": round(sum((f["p_kalshi"] - f["y"]) ** 2 for f in F) / N, 5),
               "blend_weight_in_sample": w},
           "counts_at_read": counts}
    with open(OUT, "w") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
