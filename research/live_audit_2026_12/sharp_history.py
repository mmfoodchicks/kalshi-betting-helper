"""Every predlog bucket against the Kalshi price it was logged beside, with a
date-blocked SE the published aggregates do not carry.

errors/sharp-latest.json (/api/sharp, predlog.vs_market) is a running
aggregate: per bucket n, the model's and the market's mean log loss and Brier
on the SAME graded rows -- no rows, no SE. The data branch keeps every
snapshot since 2026-10-29, so the sums can be differenced:

    S_model(t) = n(t) * model_logloss(t)      (4-decimal means: each sum is
    S_mkt(t)   = n(t) * market_logloss(t)      known to +/- n * 5e-5)

and the rows graded between two snapshots form a block. Blocks are pooled
per UTC day of the snapshot that first held them. The paired difference
(model - market; POSITIVE = Kalshi's price was closer) over the window is a
ratio estimate sum(d_t) / sum(n_t), and its SE is clustered by day:
sqrt(T/(T-1) * sum_t (d_t - m n_t)^2) / N.

What this is and is not:
  * `mkt` is the de-vigged price at the row's FIRST logging (predlog.log_many),
    not the close; game buckets hold BOTH sides of a moneyline (two mirrored
    rows a game), so games = rows / 2 there.
  * the window is the rows graded since the first snapshot; `all` repeats the
    latest aggregate, whose SE cannot be computed (no blocks before 10-29).
  * a day block is the grading day, not the event day; rounding adds noise to
    each block (so the SE is, if anything, slightly wide).

Usage: python3 sharp_history.py [out.json]     (run inside the repository,
after `git fetch origin sim-history`; reads only that branch)
"""
import collections
import datetime
import json
import math
import subprocess
import sys

REF = "origin/sim-history"
PATH = "errors/sharp-latest.json"
GAME_BUCKETS = {"nfl", "nfl_deep", "nfl_book", "nfl_pre", "cfb", "cfb_book", "nba", "nba_deep", "nba_book",
                "nhl", "nhl_deep", "nhl_book", "wnba", "mlb", "ufc", "ufc_model", "tennis", "tennis_model"}


def git(*a):
    return subprocess.run(["git"] + list(a), capture_output=True, check=True, text=True).stdout


def snapshots():
    out = []
    for line in git("log", "--format=%H %ct", REF, "--", PATH).split("\n"):
        if not line.strip():
            continue
        h, ct = line.split()
        try:
            d = json.loads(git("show", "%s:%s" % (h, PATH)))
        except (subprocess.CalledProcessError, ValueError):
            continue
        out.append((int(ct), d))
    out.sort(key=lambda x: x[0])
    return out


def series(snaps, getter):
    """[(ts, n, S_model, S_mkt, B_model, B_mkt)] for one bucket."""
    out = []
    for ts, d in snaps:
        v = getter(d)
        if not v or not v.get("ready"):
            continue
        n = v["n"]
        out.append((ts, n, n * v["model_logloss"], n * v["market_logloss"],
                    n * v["model_brier"], n * v["market_brier"]))
    return out


def blocked(ser):
    if len(ser) < 2:
        return None
    days = collections.OrderedDict()
    for a, b in zip(ser, ser[1:]):
        dn = b[1] - a[1]
        if dn <= 0:
            continue
        day = datetime.datetime.utcfromtimestamp(b[0]).strftime("%Y-%m-%d")
        blk = days.setdefault(day, [0, 0.0, 0.0, 0.0])
        blk[0] += dn
        blk[1] += (b[2] - a[2]) - (b[3] - a[3])
        blk[2] += b[2] - a[2]
        blk[3] += b[3] - a[3]
    N = sum(v[0] for v in days.values())
    T = len(days)
    if not N or T < 2:
        return {"n": N, "days": T}
    m = sum(v[1] for v in days.values()) / N
    se = math.sqrt(T / (T - 1.0) * sum((v[1] - m * v[0]) ** 2 for v in days.values())) / N
    return {"n": N, "days": T, "first_day": next(iter(days)), "last_day": list(days)[-1],
            "ll_model": round(sum(v[2] for v in days.values()) / N, 4),
            "ll_market": round(sum(v[3] for v in days.values()) / N, 4),
            "diff": round(m, 4), "se_by_day": round(se, 4), "z": round(m / se, 2) if se else None,
            "days_market_closer": sum(1 for v in days.values() if v[1] > 0)}


def main(out_path=None):
    snaps = snapshots()
    last = snaps[-1][1]
    res = {"snapshots": len(snaps),
           "first": datetime.datetime.utcfromtimestamp(snaps[0][0]).isoformat(),
           "last": datetime.datetime.utcfromtimestamp(snaps[-1][0]).isoformat(), "buckets": {}, "tennis_series": {},
           "growth": {}}
    print("%d snapshots %s .. %s" % (len(snaps), res["first"], res["last"]))
    print("\n%-13s %6s %6s %7s %7s %8s | %6s %4s %8s %7s %6s  %s" % (
        "bucket", "logged", "graded", "n_vs", "units", "all diff", "win n", "days", "win diff", "se(day)", "z", "note"))
    for b in sorted(last["models"]):
        cur = last["models"][b]
        vm = cur.get("vs_market") or {}
        blk = blocked(series(snaps, lambda d, b=b: ((d.get("models") or {}).get(b) or {}).get("vs_market")))
        units = (vm.get("n") or 0) // 2 if b in GAME_BUCKETS or b.startswith("cfb") else None
        rec = {"logged": cur.get("logged"), "graded": cur.get("graded"), "abandoned": cur.get("abandoned"),
               "shadow": bool(cur.get("shadow")), "all": vm, "window": blk, "close": cur.get("close"),
               "two_sided_units": units}
        res["buckets"][b] = rec
        diff_all = (vm["model_logloss"] - vm["market_logloss"]) if vm.get("ready") else None
        note = []
        if vm.get("ready") and cur.get("graded") and vm["n"] < 0.8 * cur["graded"]:
            note.append("only %d of %d graded rows carry a price" % (vm["n"], cur["graded"]))
        if not vm.get("ready"):
            note.append("not ready (n %s)" % vm.get("n"))
        print("%-13s %6s %6s %7s %7s %8s | %6s %4s %8s %7s %6s  %s" % (
            b, cur.get("logged"), cur.get("graded"), vm.get("n"), units if units is not None else "",
            "" if diff_all is None else "%+.4f" % diff_all,
            (blk or {}).get("n", ""), (blk or {}).get("days", ""),
            "" if not blk or "diff" not in blk else "%+.4f" % blk["diff"],
            "" if not blk or "diff" not in blk else "%.4f" % blk["se_by_day"],
            "" if not blk or "diff" not in blk else blk["z"], "; ".join(note)))
    print("\ntennis by series (the bucket's own split, predlog.by_series):")
    for b in ("tennis", "tennis_model"):
        for sname in sorted((last["models"].get(b) or {}).get("by_series") or {}):
            blk = blocked(series(snaps, lambda d, b=b, s=sname: (((d.get("models") or {}).get(b) or {})
                                                               .get("by_series") or {}).get(s)))
            cur = last["models"][b]["by_series"][sname]
            res["tennis_series"]["%s/%s" % (b, sname)] = {"all": cur, "window": blk}
            print("  %-13s %-22s all n %6s diff %+.4f | window n %6s days %3s diff %s se %s z %s" % (
                b, sname, cur.get("n"), cur["model_logloss"] - cur["market_logloss"] if cur.get("ready") else 0,
                (blk or {}).get("n"), (blk or {}).get("days"), (blk or {}).get("diff"),
                (blk or {}).get("se_by_day"), (blk or {}).get("z")))
    # is each bucket still logging and grading? counts at the first snapshot, 14 and 7 days back, and now
    print("\nlogged / graded over time (first snapshot, 14 d ago, 7 d ago, now):")
    now = snaps[-1][0]

    def at(ts_cut):
        best = snaps[0]
        for s in snaps:
            if s[0] <= ts_cut:
                best = s
        return best[1]
    marks = [snaps[0][1], at(now - 14 * 86400), at(now - 7 * 86400), last]
    for b in sorted(last["models"]):
        row = [((m.get("models") or {}).get(b) or {}) for m in marks]
        res["growth"][b] = [[r.get("logged"), r.get("graded")] for r in row]
        print("  %-13s %s" % (b, "  ".join("%6s/%-6s" % (r.get("logged", "-"), r.get("graded", "-")) for r in row)))
    # rows LOGGED per UTC day (last snapshot of each day), owner bucket beside its shadows: a shadow that
    # logs fewer rows than its owner is a forecast that was missing when the row was first written
    fam = ["nba", "nba_deep", "nba_book", "nhl", "nhl_deep", "nhl_book", "nfl", "nfl_deep", "nfl_book",
           "cfb", "cfb_book"]
    by_day = collections.OrderedDict()
    for ts, d in snaps:
        by_day[datetime.datetime.utcfromtimestamp(ts).strftime("%m-%d")] = d
    print("\nrows logged per day:\nday   " + " ".join("%8s" % b for b in fam))
    prev, res["logged_per_day"] = None, {}
    for day, d in by_day.items():
        cur = {b: (((d.get("models") or {}).get(b) or {}).get("logged") or 0) for b in fam}
        if prev:
            res["logged_per_day"][day] = {b: cur[b] - prev[b] for b in fam}
            print(day, " ".join("%8d" % (cur[b] - prev[b]) for b in fam))
        prev = cur
    trust = [(datetime.datetime.utcfromtimestamp(ts).strftime("%m-%d"),
              {k: (v.get("weight"), v.get("n"), v.get("effective_weight"),
                   datetime.datetime.utcfromtimestamp(v.get("at") or 0).strftime("%Y-%m-%d"))
               for k, v in ((d.get("trust") or {}).get("weights") or {}).items()}) for ts, d in snaps]
    res["trust_first"], res["trust_last"] = trust[0], trust[-1]
    print("\nmodel_trust at the first snapshot:", trust[0])
    print("model_trust at the last snapshot: ", trust[-1])
    if out_path:
        with open(out_path, "w") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(*sys.argv[1:2])
