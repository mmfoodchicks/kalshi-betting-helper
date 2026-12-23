"""Minutes on the day after a game (RESEARCH ONLY; research/reports/nba_b2b.md holds the rule, registered before the
held-out season was opened).

The owner, 2026-12-23: "Does the minutes only matter or the amount of work or how hard they worked matter?" On the seasons
already seen how well a man played changed nothing; how LONG he played did. The projection's minutes model knows only
that a man played yesterday (one constant, the same for a starter who went 40 minutes and a reserve who went 12). The
candidate takes K minutes off his projection for every minute over FREE he played yesterday, counted to CAP: 1.0 off after
33, 1.3 after 35, 2.1 after 40, nothing at 26 or under. The team's 240 minutes are then dealt as ever, so his teammates get
them.

    python3 research/nba_b2b_read.py dev  <work> <season>            # a season already seen: development only
    python3 research/nba_b2b_read.py rows <store> <work>             # 2023-24's rows, no outcome printed
    python3 research/nba_b2b_read.py read <work>                     # once: research/data/nba_b2b/read.json
"""
import datetime
import hashlib
import json
import math
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")

import nba_dfs_proj as X                          # noqa: E402
from research import nba_dfs_proj_backtest as B    # noqa: E402

K, FREE, CAP = 0.148, 26.0, 40.0                    # fitted on 2024-25, 2025-26 and 2026-27 to 2026-12-01
HELD_OUT = 2023
FROM = "2023-12-01"                                 # 2022-23's book is not on hand: a man needs games behind him first
REPORT = os.path.join(ROOT, "research", "reports", "nba_b2b.md")
OUT = os.path.join(ROOT, "research", "data", "nba_b2b", "read.json")
BEGIN, END = "<!-- B2BPREREG BEGIN -->", "<!-- B2BPREREG END -->"
PREREG_SHA256 = "4bb6fa5a1eb2f71d871da30b93dc9d6a4e264ade957d497583cca89335e2d959"


def shift(yesterday):
    """Minutes added to a man's projection the day after he played `yesterday` minutes (never above 0)."""
    return -K * max(0.0, min(CAP, yesterday) - FREE)


def prereg_hash():
    with open(REPORT, encoding="utf-8") as fh:
        t = fh.read()
    return hashlib.sha256(t[t.index(BEGIN):t.index(END) + len(END)].encode()).hexdigest()


def mark(recs):
    """Each man's minutes in a game the day before, `y` (absent: he did not play the day before). Games in date order."""
    last = {}
    for g in sorted(recs, key=lambda g: (g["day"], g["gid"])):
        d = datetime.date.fromisoformat(g["day"])
        for sd in g["sides"]:
            for m in sd["men"]:
                pv = last.get(m["pid"])
                if pv and (d - pv[0]).days == 1:
                    m["y"] = pv[1]
        for sd in g["sides"]:
            for m in sd["men"]:
                if m["act"]["played"]:
                    last[m["pid"]] = (d, m["act"]["min"])
    return recs


def _shifted(g):
    """The game with every next-day man's projected minutes moved, floor 1."""
    return dict(g, sides=[dict(sd, men=[dict(m, m_hat=max(1.0, m["m_hat"] + shift(m["y"]))) if m["proj"] and "y" in m
                                        else m for m in sd["men"]]) for sd in g["sides"]])


def _game(args):
    g, n = args
    out, p = {}, X.params()
    for arm, gg in (("now", g), ("new", _shifted(g))):
        parts, keys = B._parts(gg, p)
        res = X.simulate({"parts": parts}, p, n, random.Random(X._game_seed(20261223, g["gid"])))
        for s in (0, 1):
            for i, man in enumerate(keys[s]):
                if man is not None:
                    sm = X.summarize(res[(s, i)], n)
                    out.setdefault((s, man["pid"]), {"gid": g["gid"], "s": s})[arm] = (
                        sm["minutes"]["mean"], sm["fp"]["mean"], sm["fp"]["p10"], sm["fp"]["p90"])
    men = {(s, m["pid"]): m for s in (0, 1) for m in g["sides"][s]["men"]}
    rows = []
    for k, r in out.items():
        m = men[k]
        if B._pool(m):                              # on the engine's own projection, the same men in both arms
            rows.append(dict(r, y=m.get("y"), min=m["act"]["min"] if m["act"]["played"] else 0.0, fp=m["act"]["fp"]))
    return rows


def score(recs, n=500):
    """Both arms over every game with a next-day man in the pool; the registered figures."""
    import multiprocessing as mp
    recs = [g for g in recs if any(m["proj"] and "y" in m and B._pool(m) for sd in g["sides"] for m in sd["men"])]
    with mp.Pool(int(os.environ.get("NBADFS_WORKERS", "4"))) as pool:
        rows = [r for o in pool.imap(_game, [(g, n) for g in recs], chunksize=4) for r in o]

    def gain(rs, j, key):
        d, se = B._paired(rs, [(r["now"][j] - r[key]) ** 2 for r in rs], [(r["new"][j] - r[key]) ** 2 for r in rs],
                          lambda r: r["gid"])
        return {"gain": d, "se": se, "z": d / se if se else None, "n": len(rs)}
    nxt = [r for r in rows if r["y"] is not None]
    tails = {arm: [sum(B._below(r["fp"], r[arm][2]) for r in nxt) / len(nxt),
                   sum(1.0 - B._below(r["fp"], r[arm][3]) - (0.5 if r["fp"] == r[arm][3] else 0.0) for r in nxt) / len(nxt)]
             for arm in ("now", "new")}
    out = {"games": len(recs), "points_next_day_men": gain(nxt, 1, "fp"), "minutes_next_day_men": gain(nxt, 0, "min"),
           "points_everyone": gain(rows, 1, "fp"), "tails_below_p10_above_p90": tails, "bands": []}
    for lo, hi in ((0, 20), (20, 30), (30, 35), (35, 60)):
        q = [r for r in nxt if lo <= r["y"] < hi]
        if q:
            avg = lambda f, q=q: round(sum(f(r) for r in q) / len(q), 2)
            out["bands"].append({"yesterday": [lo, hi], "n": len(q), "points_missed_now": avg(lambda r: r["fp"] - r["now"][1]),
                                 "points_missed_new": avg(lambda r: r["fp"] - r["new"][1]),
                                 "minutes_missed_now": avg(lambda r: r["min"] - r["now"][0]),
                                 "minutes_missed_new": avg(lambda r: r["min"] - r["new"][0])})
    return out


def decide(m):
    """The registered rule on `score`'s figures."""
    z = lambda k: m[k]["z"] if m[k]["z"] is not None and math.isfinite(m[k]["z"]) else 0.0
    P = {"P1 minutes, next-day men": z("minutes_next_day_men") >= 2.0, "P2 points, next-day men": z("points_next_day_men") > 0.0,
         "P3 points, everyone in those games": z("points_everyone") >= -1.0,
         "P4 tails": all(0.07 <= t <= 0.13 for t in m["tails_below_p10_above_p90"]["new"])}
    return dict(P, verdict="PASS" if all(P.values()) else "FAIL")


def main(argv):
    if argv[0] == "dev":
        if int(argv[2]) == HELD_OUT:
            raise SystemExit("the held-out season is read by `read`, once")
        t = time.time()
        m = score(mark(B.load_rows(argv[1], int(argv[2]))), int(argv[3]) if len(argv) > 3 else 300)
        print(json.dumps(dict(m, rule=decide(m), seconds=round(time.time() - t)), indent=1))
    elif argv[0] == "rows":
        from research import nba_matchup_walk as W
        real = W.load_entries
        W.load_entries = lambda store, seasons: real(store, [s for s in seasons if s == HELD_OUT])       # no 2022-23
        try:
            B.rows(argv[1], argv[2], HELD_OUT)
        finally:
            W.load_entries = real
    elif argv[0] == "read":
        if PREREG_SHA256 is None or prereg_hash() != PREREG_SHA256:
            raise SystemExit(f"read refuses: the rule is not frozen, or its text changed ({prereg_hash()})")
        if os.path.exists(OUT):
            raise SystemExit("read refuses: it has been read (research/data/nba_b2b/read.json)")
        recs = mark(B.load_rows(argv[1], HELD_OUT))
        m = score([g for g in recs if g["day"] >= FROM])
        path = os.path.join(argv[1], f"rows_{HELD_OUT}.pkl.gz")
        with open(path, "rb") as fh:
            sha = hashlib.sha256(fh.read()).hexdigest()
        out = dict(m, rule=decide(m), rule_sha256=PREREG_SHA256, rows_sha256=sha, season=HELD_OUT, since=FROM,
                   K=K, FREE=FREE, CAP=CAP, worlds=500, read_utc=datetime.datetime.utcnow().isoformat(timespec="seconds"))
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1, sort_keys=True)
        print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
