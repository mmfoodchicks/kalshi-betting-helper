"""Who is in the starting five, and the projection (RESEARCH ONLY; research/reports/nba_starters.md holds the rule,
registered before the held-out season was opened for this question).

The owner, 2026-12-23: "is there really nothing else we can think of were missing?", then "Test starter fix". The engine
knows how often a man HAS started (st_e) and never who starts tonight (`confirmed_starter_not_modelled`). The five are
submitted 30 minutes before each tip. On the seasons already seen a bench man who started played 5.5 minutes and
scored 5.0 DraftKings points over the projection, and a regular who did not start came in 2.5 points under it.

The candidate, given a side's five: a starter plays (P(play) 1) and his projected minutes move toward what starters
play, less so the more he usually starts; a man left out of the five loses minutes in proportion to how often he
starts. The team's 240 minutes are then dealt as ever.

    python3 research/nba_starter_read.py dev  <work> <season> [worlds] [every nth game]   # a seen season: development
    python3 research/nba_starter_read.py read <work>                                        # once: research/data/nba_starters/read.json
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

# fitted on every third game of 2024-25, 2025-26 and 2026-27 to 2026-12-01, through the simulator (two passes)
TARGET, UP, UP_ST, DOWN = 28.0, 0.60, 0.67, 5.5
HELD_OUT = 2023
FROM = "2023-12-01"                                 # 2022-23's book is not on hand: a man needs games behind him first
WORLDS = 200
ARMS = ("now", "new", "now_h", "new_h")             # the engine and the candidate, on each minutes fill
REPORT = os.path.join(ROOT, "research", "reports", "nba_starters.md")
OUT = os.path.join(ROOT, "research", "data", "nba_starters", "read.json")
FILL = os.path.join(ROOT, "research", "data", "nba_dfs_proj", "fill_headroom.json")
BEGIN, END = "<!-- STARTPREREG BEGIN -->", "<!-- STARTPREREG END -->"
PREREG_SHA256 = "1529a7802398a70270710abc4afed9143f02562aa861f1e331453ba657784bfa"


def moved(m_hat, st_e, started):
    """A man's projected minutes once his side's five are known."""
    if started:
        return m_hat + UP * (1.0 - UP_ST * st_e) * max(0.0, TARGET - m_hat)
    return max(1.0, m_hat - DOWN * st_e)


def prereg_hash():
    with open(REPORT, encoding="utf-8") as fh:
        t = fh.read()
    return hashlib.sha256(t[t.index(BEGIN):t.index(END) + len(END)].encode()).hexdigest()


def five(side):
    """True when the box flags exactly five starters for the side: only then is anything moved."""
    return sum(1 for m in side["men"] if m["act"]["starter"]) == 5


def _parts_new(g, p):
    """The engine's own parts with every projected man of a five-flagged side moved, and its starters sure to play."""
    parts, keys = B._parts(g, p)
    for s in (0, 1):
        if not five(g["sides"][s]):
            continue
        for part, man in zip(parts[s], keys[s]):
            if man is None:
                continue
            on = bool(man["act"]["starter"])
            part.m_hat = moved(man["m_hat"], man["st_e"], on)
            if on:
                part.pp = 1.0
    return parts, keys


def _game(args):
    g, n = args
    with open(FILL) as fh:
        hf = json.load(fh)
    base, out = X.params(), {}
    for arm in ARMS:
        p = dict(base, fill={"mode": "headroom", "H": hf["H"], "gamma": hf["gamma"]}) if arm.endswith("_h") else base
        parts, keys = (_parts_new if arm.startswith("new") else B._parts)(g, p)
        res = X.simulate({"parts": parts}, p, n, random.Random(X._game_seed(20261224, g["gid"])))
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
        if B._pool(m):                              # on the engine's own projection, the same men in every arm
            rows.append(dict(r, st_e=m["st_e"], started=int(bool(m["act"]["starter"])),
                             min=m["act"]["min"] if m["act"]["played"] else 0.0, fp=m["act"]["fp"]))
    return rows


def score(recs, n=WORLDS):
    """Every arm over every game; the registered figures."""
    import multiprocessing as mp
    with mp.Pool(int(os.environ.get("NBADFS_WORKERS", "4"))) as pool:
        rows = [r for o in pool.imap(_game, [(g, n) for g in recs], chunksize=4) for r in o]

    def gain(rs, a, b, j, key):
        d, se = B._paired(rs, [(r[a][j] - r[key]) ** 2 for r in rs], [(r[b][j] - r[key]) ** 2 for r in rs],
                          lambda r: r["gid"])
        return {"gain": d, "se": se, "z": d / se if se else None, "n": len(rs)}

    def tails(rs, arm):
        return [sum(B._below(r["fp"], r[arm][2]) for r in rs) / len(rs),
                sum(1.0 - B._below(r["fp"], r[arm][3]) - (0.5 if r["fp"] == r[arm][3] else 0.0) for r in rs) / len(rs)]

    def miss(rs, arm):
        return [round(sum(r["min"] - r[arm][0] for r in rs) / len(rs), 2), round(sum(r["fp"] - r[arm][1] for r in rs) / len(rs), 2)]
    spot = [r for r in rows if r["started"] and r["st_e"] < 0.25]
    sat = [r for r in rows if not r["started"] and r["st_e"] >= 0.75]
    return {"games": len(recs), "minutes_everyone": gain(rows, "now", "new", 0, "min"),
            "points_everyone": gain(rows, "now", "new", 1, "fp"),
            "points_everyone_headroom": gain(rows, "now_h", "new_h", 1, "fp"),
            "points_bench_men_who_started": gain(spot, "now", "new", 1, "fp"),
            "points_regulars_left_out": gain(sat, "now", "new", 1, "fp"),
            "tails_below_p10_above_p90": {arm: tails(rows, arm) for arm in ARMS},
            "missed_minutes_points": {"bench_men_who_started": {arm: miss(spot, arm) for arm in ARMS},
                                      "regulars_left_out": {arm: miss(sat, arm) for arm in ARMS}}}


def decide(m):
    """The registered rule on `score`'s figures."""
    z = lambda k: m[k]["z"] if m[k]["z"] is not None and math.isfinite(m[k]["z"]) else 0.0
    t = m["tails_below_p10_above_p90"]
    P = {"P1 minutes, everyone": z("minutes_everyone") >= 2.0, "P2 points, everyone": z("points_everyone") >= 2.0,
         "P3 points, everyone, headroom fill": z("points_everyone_headroom") >= 2.0,
         "P4 points, bench men who started": z("points_bench_men_who_started") >= 2.0,
         "P5 points, regulars left out": z("points_regulars_left_out") >= -1.0,
         "P6 tails": all(0.07 <= new <= 0.13 or abs(new - 0.10) <= abs(now - 0.10) + 0.005
                         for new, now in zip(t["new"], t["now"]))}
    return dict(P, verdict="PASS" if all(P.values()) else "FAIL")


def main(argv):
    if argv[0] == "dev":
        if int(argv[2]) == HELD_OUT:
            raise SystemExit("the held-out season is read by `read`, once")
        t = time.time()
        recs = B.load_rows(argv[1], int(argv[2]))[::int(argv[4]) if len(argv) > 4 else 1]
        m = score(recs, int(argv[3]) if len(argv) > 3 else 100)
        print(json.dumps(dict(m, rule=decide(m), seconds=round(time.time() - t)), indent=1))
    elif argv[0] == "read":
        if PREREG_SHA256 is None or prereg_hash() != PREREG_SHA256:
            raise SystemExit(f"read refuses: the rule is not frozen, or its text changed ({prereg_hash()})")
        if os.path.exists(OUT):
            raise SystemExit("read refuses: it has been read (research/data/nba_starters/read.json)")
        recs = [g for g in B.load_rows(argv[1], HELD_OUT) if g["day"] >= FROM]
        m = score(recs)
        path = os.path.join(argv[1], f"rows_{HELD_OUT}.pkl.gz")
        with open(path, "rb") as fh:
            sha = hashlib.sha256(fh.read()).hexdigest()
        out = dict(m, rule=decide(m), rule_sha256=PREREG_SHA256, rows_sha256=sha, season=HELD_OUT, since=FROM,
                   TARGET=TARGET, UP=UP, UP_ST=UP_ST, DOWN=DOWN, worlds=WORLDS,
                   read_utc=datetime.datetime.utcnow().isoformat(timespec="seconds"))
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1, sort_keys=True)
        print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
