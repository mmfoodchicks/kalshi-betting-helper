"""UFC deep dive, step 7: Kalshi's other UFC series -- what is actually traded,
and Kalshi's "goes the distance" price against the simulator's.

The app prices ONE prop series, KXUFCROUNDS ("fight ends before round N").
Kalshi lists five per bout. For each series this counts the settled markets
Kalshi still lists and their LIFETIME volume (contracts, `volume_fp`), and for
KXUFCDISTANCE reads the hourly candles to get the pre-fight YES mid ("pre":
the last two-sided candle ending at least an hour before the market closed,
spread at most 20c) for a three-way comparison on the same fights:

    Kalshi's P(distance)  vs  the sim's P(decision)  vs  last year's base rate

`sim` is ufc_dd_simcheck's figure (production simulate_bout on point-in-time
inputs). Log loss per fight, paired differences clustered by card.

Output: research/data/ufc_dd/kalshi_props.json
"""
import math
import zlib

import ufc_dd_common as C
import ufc_dd_backtest as BT
import ufc_dd_kalshi as K

racing, ufc_data, ufc_backtest, ufc_sim = C.install()
import ufc_prices  # noqa: E402

SERIES = ("KXUFCFIGHT", "KXUFCROUNDS", "KXUFCDISTANCE", "KXUFCMOV", "KXUFCMOF", "KXUFCVICROUND")


def main(stamp="20261203"):
    out = {"read": stamp, "series": {}}
    lists = {}
    for s in SERIES:
        ms = K.settled(s, stamp)
        lists[s] = ms
        vol = sorted(float(m.get("volume_fp") or 0) for m in ms)
        n = len(vol)
        out["series"][s] = {"settled_markets": n, "events": len({m["event_ticker"] for m in ms}),
                            "volume_total": round(sum(vol)), "volume_median": round(vol[n // 2]) if n else None,
                            "zero_volume": sum(1 for v in vol if v == 0),
                            "under_100": sum(1 for v in vol if v < 100),
                            "results": {r: sum(1 for m in ms if m.get("result") == r) for r in ("yes", "no", "scalar")}}
    # distance: Kalshi pre-fight mid vs the simulator
    d = C.load("bouts.json")
    bios = d["bios"]
    at = BT.career_asof(d["bouts"])
    by_key = {}
    for r in d["bouts"]:
        by_key.setdefault(r["date"], []).append(r)
    names = {}
    for m in lists["KXUFCFIGHT"]:
        names.setdefault(m["event_ticker"].split("-", 1)[1], []).append(ufc_prices._norm(m.get("yes_sub_title")))
    import datetime
    rows, no_price, no_bout = [], 0, 0
    for m in lists["KXUFCDISTANCE"]:
        if m.get("result") not in ("yes", "no"):
            continue
        ek = m["event_ticker"].split("-", 1)[1]
        nm = names.get(ek)
        if not nm or len(nm) != 2:
            no_bout += 1
            continue
        day = datetime.datetime.utcfromtimestamp(K.event_ts(m["ticker"]) + 6 * 3600).date()
        hit = None
        for off in (0, 1, 2, -1, 3):
            for r in by_key.get((day + datetime.timedelta(days=off)).isoformat(), ()):
                na, nb = ufc_prices._norm(bios[r["a"]]["name"]), ufc_prices._norm(bios[r["b"]]["name"])
                ok = lambda x, y: x == y or x.split()[-1] == y.split()[-1]
                if (ok(na, nm[0]) and ok(nb, nm[1])) or (ok(na, nm[1]) and ok(nb, nm[0])):
                    hit = r
                    break
            if hit:
                break
        if not hit or hit.get("p_prod") is None:
            no_bout += 1
            continue
        cs = K.candles(m)
        close = K._ts(m["close_time"])
        px = None
        for end, b, a, _v in cs:
            if end <= close - 3600 and a is not None and b is not None and 0 < b <= a < 100 and a - b <= 20:
                px = (a + b) / 200.0
        if px is None:
            no_price += 1
            continue
        pit = []
        for fid, rt in ((hit["a"], hit["ra"]), (hit["b"], hit["rb"])):
            x = dict(rt, id=fid, name=fid)
            c = at(fid, hit["date"], rt.get("career"))
            if c is not None:
                n = c[0] + c[1]
                x["durability"] = round(ufc_data._shrink((1 - c[2] / n) if n else 0.75, 0.75, n), 3)
                x["finish_rate"] = round(ufc_data._shrink((c[3] / n) if n else 0.45, 0.45, n), 3)
            x["career"] = None
            pit.append(x)
        BT.apply_bio_asof(pit[0], pit[1], bios, hit["date"])
        res = ufc_sim.simulate_bout(pit[0], pit[1], rounds=int(hit.get("rounds") or 3), n=4000,
                                    seed=zlib.crc32(f"{hit['a']}|{hit['b']}|{hit['date']}".encode()))
        y = 1 if m["result"] == "yes" else 0
        # Kalshi's "distance" must agree with ESPN's decision on the matched bout
        rows.append({"date": ek[:7], "y": y, "kalshi": px, "sim": res["method"]["dec"] / 100.0,
                     "espn_dec": 1 if hit["method"] == "dec" else 0, "vol": float(m.get("volume_fp") or 0),
                     "rounds": int(hit.get("rounds") or 3)})
    sc = C.load("simcheck.json")["realised_rates"]
    for r in rows:
        r["base"] = 1 - sc[f"2025:{r['rounds']}rd"]["fin"]
    ll = lambda p, y: -math.log(min(0.999, max(0.001, p)) if y else 1 - min(0.999, max(0.001, p)))
    n = len(rows)
    dist = {"n": n, "cards": len({r["date"] for r in rows}), "no_two_sided_pre_price": no_price, "not_matched_or_not_modelled": no_bout,
            "kalshi_yes_agrees_with_espn_decision": sum(1 for r in rows if r["y"] == r["espn_dec"])}
    if n:
        for k in ("kalshi", "sim", "base"):
            dist[k] = {"mean_p": round(sum(r[k] for r in rows) / n, 3), "logloss": round(sum(ll(r[k], r["y"]) for r in rows) / n, 4)}
        dist["went_distance"] = round(sum(r["y"] for r in rows) / n, 3)
        for a, b in (("sim", "kalshi"), ("base", "kalshi"), ("sim", "base")):
            m_, se, _n, G = BT.cluster_se([(r["date"], ll(r[a], r["y"]) - ll(r[b], r["y"])) for r in rows])
            dist[f"{a}_minus_{b}"] = {"diff": round(m_, 4), "se": round(se, 4) if se else None}
        dist["volume_median"] = sorted(r["vol"] for r in rows)[n // 2]
    out["distance"] = dist
    C.save("kalshi_props.json", out)
    import json
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
