"""UFC 331 replayed through simulate.ufc_compare (2026-12-03; an outside review's suggestion).

The capture of 2026-09-19 (research/data/ufc/20260919T210108Z) re-simulated from its OWN captured ratings with the
current simulator (DraftKings' strike table, reversals at the measured rate; no bio pass -- the captured ratings
are as simulated then, bio included), each bout on a fixed seed, the captured Kalshi blend copied onto the
fighters, then the four builders on that one set of inputs, each version scored on ESPN's box for the card
(research/data/ufc_dd/bouts.json, dk_scoring.ufc_points). One card: a hypothesis, not a verdict.

    python3 research/ufc_dfs_cmp_331.py          # -> research/data/ufc_dd/dfs_cmp_331.json, deterministic
"""
import json, os, sys, time, zlib
W = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, W)
os.environ["VIGIL_NO_BG"] = "1"
import dk_scoring, simulate, ufc_data, ufc_prices, ufc_sim
D = W + "/research/data/ufc/20260919T210108Z"
board0 = json.load(open(D + "/board.json"))
rat = json.load(open(D + "/ratings.json"))["fighters"]
sl = json.load(open(D + "/dk_slate.json"))["slate"]
pairs = {}
for row in rat:
    a, b = row["as_simulated"]["a"], row["as_simulated"]["b"]
    pairs[frozenset((a["id"], b["id"]))] = (a, b)
ufc_data.career_profile = lambda fid: None
bouts = []
t0 = time.time()
for bt in board0["bouts"]:
    a0, b0 = bt["a"], bt["b"]
    ra, rb = pairs[frozenset((a0["id"], b0["id"]))]
    if ra["id"] != a0["id"]:
        ra, rb = rb, ra
    res = ufc_sim.simulate_bout(dict(ra), dict(rb), rounds=bt["rounds"], n=15000,
                                seed=zlib.crc32(f"{a0['id']}|{b0['id']}".encode()))
    for side, f0 in (("a", a0), ("b", b0)):
        for k in ("fair_win", "kalshi_cents", "confidence", "edge", "fades_market", "ticker", "close_time"):
            res[side][k] = f0.get(k)
    res["weight"] = bt.get("weight")
    bouts.append(res)
board = {"sport": "ufc", "event": board0["event"], "date": board0["date"], "bouts": bouts}
print("rebuilt", len(bouts), "bouts in", round(time.time() - t0, 1), "s")
out = {"card": board0["event"], "draft_group_id": sl.get("draft_group_id"), "versions": {}}
ufc_sim.board = lambda *a, **k: board
ufc_prices.attach = lambda b: b
players = simulate.parse_dk_csv(sl["csv"])
st = simulate.apply_ufc(players)
simulate._estimate_ownership(players, 6, "ufc")
print("matched", st.get("matched"), "of", len(players))
t0 = time.time()
cmp = simulate.ufc_compare(players)
print("compare in", round(time.time() - t0, 1), "s; field", cmp["field_n"], "worlds", cmp["worlds"], "candidates", cmp["candidates"])
# the real points off ESPN's box (research/data/ufc_dd/bouts.json)
d = json.load(open(W + "/research/data/ufc_dd/bouts.json"))
card = json.load(open(D + "/card.json"))
nm = {}
for b in card["bouts"]:
    nm[b["a_id"]] = b["a_name"]; nm[b["b_id"]] = b["b_name"]
real = {}
for r in d["bouts"]:
    if r["date"] not in ("2026-09-19", "2026-09-20"):
        continue
    for tag, fid, won in (("a", r["a"], r["y"] == 1), ("b", r["b"], r["y"] == 0)):
        box = dict(zip(d["box_cols"], r["box_" + tag]))
        real[ufc_prices._norm(nm.get(fid, fid))] = dk_scoring.ufc_points(box, won, r["method"], r.get("period"),
                                                                         r.get("clock"), int(r.get("rounds") or 3))
for k, v in cmp["versions"].items():
    pts = [real.get(ufc_prices._norm(n)) for n in v["names"]]
    out["versions"][k] = dict(v, real=round(sum(x or 0 for x in pts), 2), missing=sum(1 for x in pts if x is None))
    print(f"{k:11s} proj {v['proj']:6.1f} real {sum(x or 0 for x in pts):7.2f} pairs {v['same_bout_pairs']} "
          f"fresh cash {v['fresh']['cash_pct']:5.1f}% top1 {v['fresh']['top1_pct']:5.1f}% mean {v['fresh']['mean']:6.1f}  {v['names']}"
          + ("  MISSING" if None in pts else ""))
out.update({k: cmp[k] for k in ("field_hash", "field_n", "worlds", "candidates", "inputs_sig", "seed")})
# the two max-projection lineups the review read off the capture's saved builds (old scoring), on the same box
for lab, names in (("receipt_house_440_1", ["Gable Steveson", "Ryan Gandra", "Giga Chikadze", "Mauricio Ruffy",
                                            "Iwo Baraniewski", "Alexandre Pantoja"]),
                   ("receipt_dk_459_1", ["Ryan Gandra", "Iwo Baraniewski", "Edmen Shahbazyan", "Joshua Van",
                                         "Alexandre Pantoja", "Mauricio Ruffy"])):
    out[lab] = round(sum(real[ufc_prices._norm(n)] for n in names), 2)
out["van"], out["pantoja"] = real[ufc_prices._norm("Joshua Van")], real[ufc_prices._norm("Alexandre Pantoja")]
json.dump(out, open(os.path.join(W, "research", "data", "ufc_dd", "dfs_cmp_331.json"), "w"), indent=1, sort_keys=True)
print(json.dumps({k: out[k] for k in ("receipt_house_440_1", "receipt_dk_459_1", "van", "pantoja")}))
