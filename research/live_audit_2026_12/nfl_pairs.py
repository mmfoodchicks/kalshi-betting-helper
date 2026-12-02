"""The one row-level predlog export on the data branch (errors/nfl-deep-pairs-latest.json,
predlog.paired_rows: every `nfl` row some shadow model also logged, since 2026-10-16):
the drive model and DraftKings' line against Kalshi's price per GAME, calibration, and the
rows' plumbing.

NOT the registered NFL deep-weight read (research/nfl_deep_weight_read.py): that read
compares the deep engine with the drive model, and this script never forms that
difference. It scores each figure against Kalshi's price only.

Definitions:
  game      the two mirrored rows of one moneyline (p and 1 - p, y and 1 - y) are ONE
            observation: the game's loss is the mean of its rows' losses.
  mkt       Kalshi's two-ask de-vig at the row's first logging (predlog.devig).
  close     close_mkt, the last YES mid snapshotted before the start (predlog.snapshot_closes).
  diff      figure's log loss minus Kalshi's; POSITIVE = Kalshi closer. SE over games, and
            clustered by NFL week (Tuesday-to-Monday blocks of event_ts) beside it.
  slope     logistic fit y ~ a + b logit(p) on one row a game (the home/first ticker), with
            a forced to 0 by using both mirrored rows; b > 1 = under-confident.

Usage: python3 nfl_pairs.py <nfl-deep-pairs-latest.json> [out.json]
"""
import collections
import json
import math
import sys


def ll(q, y):
    q = min(0.999, max(0.001, float(q)))
    return -math.log(q if y else 1.0 - q)


def event_key(ticker):
    return ticker.rsplit("-", 1)[0]


def week_of(ts):
    return int((ts - 4 * 86400 - 5 * 3600) // (7 * 86400))     # weeks starting Tuesday ET-ish


def slope(rows):
    """b of y ~ b * logit(p) over mirrored rows (the intercept is 0 by symmetry)."""
    b = 1.0
    zs = [(math.log(min(0.999, max(0.001, p)) / (1 - min(0.999, max(0.001, p)))), y) for p, y in rows]
    for _ in range(50):
        g = h = 0.0
        for z, y in zs:
            q = 1.0 / (1.0 + math.exp(-b * z))
            g += (q - y) * z
            h += q * (1 - q) * z * z
        if h <= 0:
            break
        step = g / h
        b -= step
        if abs(step) < 1e-9:
            break
    return b, (1.0 / math.sqrt(h) * math.sqrt(2.0)) if h > 0 else None    # mirrored rows doubled h: undo it


def compare(games, fig, ref):
    """Paired log-loss difference of `fig` against `ref` over games that carry both."""
    ds, wk = [], collections.defaultdict(list)
    lf = lr = 0.0
    for g in games.values():
        vals = [(r[fig], r[ref], r["outcome"]) for r in g if r.get(fig) is not None and r.get(ref) is not None]
        if not vals:
            continue
        a = sum(ll(f, y) for f, _m, y in vals) / len(vals)
        b = sum(ll(m, y) for _f, m, y in vals) / len(vals)
        ds.append(a - b)
        lf += a
        lr += b
        wk[week_of(g[0]["event_ts"] or g[0]["close_time"])].append(a - b)
    n = len(ds)
    if n < 2:
        return {"games": n}
    m = sum(ds) / n
    se = math.sqrt(sum((d - m) ** 2 for d in ds) / (n - 1) / n)
    W = len(wk)
    se_w = math.sqrt(W / (W - 1.0) * sum((sum(v) - m * len(v)) ** 2 for v in wk.values())) / n if W > 1 else None
    return {"games": n, "weeks": W, "ll_fig": round(lf / n, 4), "ll_ref": round(lr / n, 4), "diff": round(m, 4),
            "se_game": round(se, 4), "se_week": None if se_w is None else round(se_w, 4),
            "z_week": None if not se_w else round(m / se_w, 2)}


def main(path, out_path=None):
    d = json.load(open(path))
    rows = d["rows"]
    res = {"rows": len(rows), "owner": d.get("owner"), "shadows": d.get("shadows")}
    # ---- plumbing ----
    pl = collections.Counter()
    seen = collections.Counter(r["ticker"] for r in rows)
    pl["duplicate tickers"] = sum(1 for v in seen.values() if v > 1)
    now = max(r["ts"] for r in rows)
    for r in rows:
        ev = r.get("event_ts")
        pl["graded"] += r["graded"] == 1
        pl["no mkt at logging"] += r.get("mkt") is None
        pl["no event_ts"] += ev is None
        pl["no close_mkt"] += r.get("close_mkt") is None
        if ev:
            pl["logged at/after the start"] += r["ts"] >= ev
            if r.get("close_mkt_ts"):
                pl["close snapshot at/after the start"] += r["close_mkt_ts"] >= ev
                pl["close snapshot > 2 h before the start"] += ev - r["close_mkt_ts"] > 7200
            pl["ungraded, started > 2 days before the newest row"] += (r["graded"] == 0 and ev < now - 2 * 86400)
        for m, s in (r.get("shadow") or {}).items():
            pl["%s rows" % m] += 1
            pl["%s logged at/after the start" % m] += bool(ev and s.get("ts") and s["ts"] >= ev)
            pl["%s logged > 6 h after the owner row" % m] += bool(s.get("ts") and s["ts"] - r["ts"] > 6 * 3600)
        pl["graded with a null outcome"] += (r["graded"] == 1 and r.get("outcome") is None)
    by_ev = collections.defaultdict(list)
    for r in rows:
        by_ev[event_key(r["ticker"])].append(r)
    pl["events"] = len(by_ev)
    pl["events with one side only"] = sum(1 for v in by_ev.values() if len(v) != 2)
    pl["events whose two rows do not sum to 1 (|p+p'-1| > 0.01)"] = sum(
        1 for v in by_ev.values() if len(v) == 2 and abs(v[0]["prob"] + v[1]["prob"] - 1) > 0.01)
    res["plumbing"] = dict(pl)
    print("rows %d; plumbing:" % len(rows))
    for k, v in sorted(pl.items()):
        print("   %-55s %d" % (k, v))
    # ---- scores ----
    games = {}
    for k, v in by_ev.items():
        g = [dict(r, deep=(r["shadow"].get("nfl_deep") or {}).get("prob"),
                  book=(r["shadow"].get("nfl_book") or {}).get("prob"))
             for r in v if r["graded"] == 1 and r.get("outcome") in (0, 1)]
        if g:
            games[k] = g
    res["compare"] = {}
    print("\n%-34s %5s %5s %8s %8s %8s %8s %8s %6s" % ("figure vs reference", "games", "weeks", "ll_fig", "ll_ref",
                                                        "diff", "se_game", "se_week", "z_wk"))
    for name, fig, ref in (("drive model vs Kalshi at logging", "prob", "mkt"),
                           ("drive model vs Kalshi's close", "prob", "close_mkt"),
                           ("deep engine vs Kalshi at logging", "deep", "mkt"),
                           ("DraftKings line vs Kalshi at logging", "book", "mkt"),
                           ("DraftKings line vs Kalshi's close", "book", "close_mkt"),
                           ("Kalshi at logging vs Kalshi's close", "mkt", "close_mkt")):
        c = compare(games, fig, ref)
        res["compare"][name] = c
        if c.get("games", 0) >= 2:
            print("%-34s %5d %5d %8.4f %8.4f %+8.4f %8.4f %8s %6s" % (
                name[:34], c["games"], c["weeks"], c["ll_fig"], c["ll_ref"], c["diff"], c["se_game"], c["se_week"],
                c["z_week"]))
    res["slope"] = {}
    print("\ncalibration slope b (y ~ b logit p; > 1 under-confident), +/- SE over games:")
    for name, f in (("drive model", "prob"), ("deep engine", "deep"), ("Kalshi at logging", "mkt"),
                    ("Kalshi's close", "close_mkt"), ("DraftKings line", "book")):
        rs = [(r[f], r["outcome"]) for g in games.values() for r in g if r.get(f) is not None]
        if len(rs) >= 40:
            b, se = slope(rs)
            res["slope"][name] = [round(b, 3), round(se, 3), len(rs) // 2]
            print("   %-20s b %.2f +/- %.2f  (%d games)" % (name, b, se, len(rs) // 2))
    # reliability of the drive model's favourite, one row a game
    bands = collections.defaultdict(lambda: [0, 0.0, 0])
    for g in games.values():
        r = max(g, key=lambda x: x["prob"])
        i = min(4, int((r["prob"] - 0.5) / 0.1))
        bands[i][0] += 1
        bands[i][1] += r["prob"]
        bands[i][2] += r["outcome"]
    res["favourite_bands"] = [[round(0.5 + 0.1 * i, 1), v[0], round(v[1] / v[0], 3), round(v[2] / v[0], 3)]
                              for i, v in sorted(bands.items())]
    print("\ndrive model's favourite [band low, games, said, won]:", res["favourite_bands"])
    if out_path:
        with open(out_path, "w") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(*sys.argv[1:3])
