"""UFC deep dive, step 5: the next card through production's own code, read-only.

Builds the board (ufc_sim.simulate_bout per bout, seeded here so the run is
repeatable; production is unseeded), attaches Kalshi through ufc_prices.attach
at the SERVER's effective model weight (0.10 on 2026-12-03: model_trust's
fitted 0.05 at n=299 shrunk toward 0.20; this container has no trust store, so
the weight is pinned by hand to what errors/sharp-latest.json reports), then
builds every locked recipe with ufc_presets.build_all on Kalshi's live books.
Nothing is logged or published. Every HTTP answer goes through the dd cache, so
a re-run replays the same card and books.

Output: research/data/ufc_dd/live_card_<stamp>.json -- per bout the model,
market and fair figures and the edge the tab prints; per recipe the slip, its
probability, Kalshi payout and EV; per round-ladder leg the book it was priced
off (bid, ask, lifetime volume).
"""
import sys
import zlib

import ufc_dd_common as C

racing, ufc_data, ufc_backtest, ufc_sim = C.install()
import kalshi          # noqa: E402
import ufc_combo       # noqa: E402
import ufc_prices      # noqa: E402
import ufc_presets     # noqa: E402

SERVER_WEIGHT = 0.10


def main(stamp):
    kalshi._get_json = lambda url, timeout=12, headers=None: C.get_json(url + ("&" if "?" in url else "?") + "_dd=" + stamp)
    ufc_prices._model_weight_cap = lambda: SERVER_WEIGHT
    card = ufc_data.card()
    bouts = []
    for bt in card["bouts"]:
        ra = dict(ufc_data.fighter_rating(bt["a_id"], bt["a_name"]))
        rb = dict(ufc_data.fighter_rating(bt["b_id"], bt["b_name"]))
        ufc_sim._apply_bio(ra, rb)
        res = ufc_sim.simulate_bout(ra, rb, rounds=bt.get("rounds", 3), n=15000,
                                    seed=zlib.crc32(f"{bt['a_id']}|{bt['b_id']}".encode()))
        res["weight"] = bt.get("weight")
        bouts.append(res)
    board = {"sport": "ufc", "event": card.get("event"), "date": card.get("date"), "n_sims": 15000, "bouts": bouts}
    ufc_prices.attach(board)
    mk = ufc_combo.markets()
    out = {"stamp": stamp, "event": board["event"], "date": board["date"], "weight": SERVER_WEIGHT, "bouts": [], "rounds_legs": [],
           "presets": {}}
    for bt in bouts:
        row = {"rounds": bt["rounds"], "method": bt["method"]}
        for k in ("a", "b"):
            f = bt[k]
            row[k] = {x: f.get(x) for x in ("name", "fights", "thin", "debut", "win_pct", "mkt_win", "fair_win",
                                            "kalshi_cents", "edge", "fades_market", "confidence", "proj", "ceil")}
        out["bouts"].append(row)
        cands, _n = ufc_combo.bout_cands(bt, mk)
        ek = next((ufc_combo.event_key(c["ticker"]) for c in cands if c.get("ticker")), None)
        for c in cands:
            if c["type"] == "Rounds":
                q = (mk["rounds"].get(ek) or {}).get(c["kref"]["n"], {}).get("q") or {}
                out["rounds_legs"].append({"bout": f"{bt['a']['name']} vs {bt['b']['name']}", "N": c["kref"]["n"],
                                           "sim_pct": round(100 * c["marg_model"], 1), "used_pct": round(100 * c["marg"], 1),
                                           "ask": c["price_cents"], "bid": q.get("bid"), "vol": q.get("vol"), "oi": q.get("oi"),
                                           "size": q.get("size"), "fillable": c.get("fillable"),
                                           "ev_pct_at_ask": round(100 * (c["marg"] / (c["price_cents"] / 100.0) - 1), 1)})
    payload = ufc_presets.build_all(board, mk)
    for pid, p in payload["presets"].items():
        it = p.get("item")
        if not it:
            out["presets"][pid] = None
            continue
        out["presets"][pid] = {"label": p["label"], "n_legs": it.get("n_legs"), "prob_pct": it.get("combined_prob_pct"),
                               "kalshi_x": it.get("kalshi_payout_x"), "kalshi_net_x": it.get("kalshi_payout_net_x"),
                               "ev_pct": it.get("ev_pct"),
                               "legs": [[leg.get("pick"), leg.get("prob_pct"), leg.get("market_cents")]
                                        for g in it.get("groups") or [] for leg in g.get("legs") or []]}
    C.save(f"live_card_{stamp}.json", out)
    import json
    print(json.dumps(out, indent=1)[:9000])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "20261203")
