"""UFC deep dive, step 6: the model against KALSHI's own pre-fight price.

The live record (errors/sharp-latest.json, buckets "ufc" / "ufc_model") is 96
rows = 48 fights and is published as sums only, so it has no standard error.
This rebuilds the same comparison on every fight Kalshi still lists as settled
(kalshi_settled.json, 122 fights, 2026-09-26 to 2026-11-21) with the model
figure replayed point-in-time (ufc_dd_backtest's p_live), one row per FIGHT.

DEFINITIONS

  kalshi price    the two fighters' YES mids (bid+ask)/2 from the hourly candle,
                  normalised to sum to 1. "pre" = the last candle ending at
                  least an hour before the market closed (closes when the
                  winner is declared); "mid0" = the last candle ending by
                  midnight ET of the ticker's day (predlog's cutoff).
                  NOTE the live record's `mkt` is the two-ASK de-vig at log
                  time, a slightly different convention.
  model           p_live: production's win_prob on point-in-time ratings with
                  the career record rolled back and the bio as of the bout. Not
                  the 15,000-sim figure the board showed (no Monte-Carlo noise)
                  and not the trust-store state of the day.
  blend w         w * model + (1 - w) * kalshi price (ufc_prices.attach's form,
                  before calibrate, which is the identity for UFC today).
  paired diff     log loss minus Kalshi's, per fight; SE clustered by card
                  (the ticker's date).
  match           a Kalshi fight is joined to an ESPN bout when both fighters'
                  normalised names match exactly or by last name and the ESPN
                  date is within two days of the ticker's; unmatched are counted.
"""
import datetime

import ufc_dd_common as C
import ufc_dd_backtest as BT

racing, ufc_data, ufc_backtest, ufc_sim = C.install()
import ufc_prices  # noqa: E402


def main():
    d = C.load("bouts.json")
    k = C.load("kalshi_settled.json")
    bios = d["bios"]
    rows, _ = BT.build_rows(d)                     # same order as modelled bouts
    mod = [r for r in d["bouts"] if r.get("p_prod") is not None]
    assert len(mod) == len(rows)
    idx = {}
    for r, m in zip(mod, rows):
        na, nb = ufc_prices._norm(bios[r["a"]]["name"]), ufc_prices._norm(bios[r["b"]]["name"])
        idx.setdefault(r["date"], []).append((na, nb, r, m))
    # every table bout (modelled or not), to tell "not modelled" from "not found"
    allb = {}
    for r in d["bouts"]:
        allb.setdefault(r["date"], []).append((ufc_prices._norm(bios[r["a"]]["name"]), ufc_prices._norm(bios[r["b"]]["name"])))

    def same(x, y):
        return x == y or x.split()[-1] == y.split()[-1]
    out_rows, unmatched, unmodelled, how = [], 0, 0, {"exact": 0, "last": 0}
    for f in k["fights"]:
        s0, s1 = f["sides"]
        if not (s0["pre"] and s1["pre"]):
            unmatched += 1
            continue
        day = datetime.datetime.utcfromtimestamp(f["ev_ts"] + 6 * 3600).date()
        n0, n1 = ufc_prices._norm(s0["name"]), ufc_prices._norm(s1["name"])
        hit = None
        for off in (0, 1, 2, -1, 3):
            dt = (day + datetime.timedelta(days=off)).isoformat()
            for na, nb, r, m in idx.get(dt, ()):
                if same(na, n0) and same(nb, n1):
                    hit = (m, False, na == n0 and nb == n1)
                elif same(na, n1) and same(nb, n0):
                    hit = (m, True, na == n1 and nb == n0)
                if hit:
                    break
            if hit:
                break
        if not hit:
            found = any((same(na, n0) and same(nb, n1)) or (same(na, n1) and same(nb, n0))
                        for off in (0, 1, 2, -1, 3)
                        for na, nb in allb.get((day + datetime.timedelta(days=off)).isoformat(), ()))
            unmodelled += 1 if found else 0
            unmatched += 0 if found else 1
            continue
        m, flip, exact = hit
        how["exact" if exact else "last"] += 1
        sa, sb = (s1, s0) if flip else (s0, s1)          # sa = the ESPN "a" fighter's market

        def mid(s, key):
            return (s[key][1] + s[key][2]) / 2.0 if s[key] else None
        row = {"date": f["event"].split("-")[1][:7], "y": m["y"], "p_live": m["p_live"], "espn": m["mkt"],
               "asksum_pre": sa["pre"][2] + sb["pre"][2], "spread_pre": max(sa["pre"][2] - sa["pre"][1], sb["pre"][2] - sb["pre"][1]),
               "vol": sa["volume"] + sb["volume"]}
        assert sa["yes"] == m["y"], (f["event"], sa["name"], sa["yes"], m["y"])
        for key in ("pre", "mid0"):
            a, b = mid(sa, key), mid(sb, key)
            row[key] = a / (a + b) if (a and b) else None
        row["mkt"] = row["pre"]
        out_rows.append(row)

    def block(S, ref):
        for r in S:
            r["mkt"] = r[ref]
        o = {"n": len(S), "cards": len({r["date"] for r in S}), "kalshi": BT.metrics(S, "mkt"),
             "model": {**BT.metrics(S, "p_live"), "vs_kalshi": BT.paired(S, "p_live")}}
        for w in (0.05, 0.10, 0.20):
            for r in S:
                r["bw"] = w * r["p_live"] + (1 - w) * r["mkt"]
            o[f"blend_{w}"] = {**BT.metrics(S, "bw"), "vs_kalshi": BT.paired(S, "bw")}
        o["in_sample_w"] = BT.fit_w(S, "p_live")
        return o
    out = {"kalshi_fights": len(k["fights"]), "matched_and_modelled": len(out_rows), "matched_not_modelled": unmodelled,
           "unmatched": unmatched, "match_how": how, "scalar_events": k["scalar_events"]}
    out["pre"] = block(out_rows, "pre")
    S0 = [r for r in out_rows if r["mid0"] is not None]
    out["mid0"] = block(S0, "mid0")
    both = [r for r in out_rows if r["espn"] is not None]
    if both:
        for r in both:
            r["mkt"] = r["pre"]
        out["kalshi_vs_espn_close"] = {"n": len(both), "kalshi_pre": BT.metrics(both, "pre"), "espn": BT.metrics(both, "espn"),
                                       "espn_minus_kalshi": BT.paired(both, "espn", "pre"),
                                       "mean_abs_gap": round(sum(abs(r["espn"] - r["pre"]) for r in both) / len(both), 4)}
    # movement midnight -> pre-fight
    mv = [abs(r["pre"] - r["mid0"]) for r in S0]
    out["move_mid0_to_pre"] = {"n": len(mv), "mean_abs": round(sum(mv) / len(mv), 4), "max": round(max(mv), 3),
                               "share_over_3pts": round(sum(1 for x in mv if x > 0.03) / len(mv), 3)}
    out["book"] = {"asksum_pre_mean": round(sum(r["asksum_pre"] for r in out_rows) / len(out_rows), 2),
                   "asksum_pre_max": max(r["asksum_pre"] for r in out_rows),
                   "spread_pre_over_5c": sum(1 for r in out_rows if r["spread_pre"] > 5),
                   "volume_median": sorted(r["vol"] for r in out_rows)[len(out_rows) // 2],
                   "volume_min": min(r["vol"] for r in out_rows)}
    bins = {}
    for r in out_rows:
        p, y = (r["pre"], r["y"]) if r["pre"] >= 0.5 else (1 - r["pre"], 1 - r["y"])
        s = bins.setdefault(min(9, int(p * 10)), [0, 0.0, 0])
        s[0] += 1
        s[1] += p
        s[2] += y
    out["kalshi_calibration"] = {f"{b * 10}-{b * 10 + 10}": {"n": s[0], "mean_p": round(s[1] / s[0], 3), "hit": round(s[2] / s[0], 3)}
                                 for b, s in sorted(bins.items())}
    gaps = [r for r in out_rows if abs(r["p_live"] - r["pre"]) >= 0.20]
    if gaps:
        side = [((r["p_live"], r["pre"], r["y"]) if r["p_live"] > r["pre"] else (1 - r["p_live"], 1 - r["pre"], 1 - r["y"])) for r in gaps]
        out["gap>=0.20"] = {"n": len(gaps), "model_says": round(sum(a for a, _b, _c in side) / len(side), 3),
                            "kalshi_says": round(sum(b for _a, b, _c in side) / len(side), 3),
                            "won": round(sum(c for _a, _b, c in side) / len(side), 3)}
    C.save("kalshi_eval.json", out)
    import json
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
