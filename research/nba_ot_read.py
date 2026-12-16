"""The registered read of the overtime-production candidate (research/reports/nba_ot_conservation.md, OTPREREG).

    python3 research/nba_ot_read.py read <work>     # refuses before READ_NOT_BEFORE, on any other rule text, on rows
                                                    # that do not reach the window's end

`<work>` holds rows_2026.pkl.gz from `research/nba_dfs_proj_backtest.py rows` -- built only from a data source the
owner has approved (the rule's Data clause). Everything here is the frozen rule as code; nothing else reads it.
"""
import hashlib
import json
import os
import random
import sys
import time

_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REPORT = os.path.join(_ROOT, "research", "reports", "nba_ot_conservation.md")
OUT_DIR = os.path.join(_ROOT, "research", "data", "nba_ot")
BEGIN, END = "<!-- OTPREREG BEGIN -->", "<!-- OTPREREG END -->"
PREREG_SHA256 = "d065b0c1a7282c2e0e5d742cf13110fcc149f2a9bd448e46b8c29b781adebf48"   # frozen 2026-12-16 (guard OT1)
WINDOW = ("2027-02-04", "2027-04-18")
READ_NOT_BEFORE = "2027-04-22"
LAPSE = "2027-10-01"
SEED = 20270422
N_WORLDS, N_WORLDS_OT = 1000, 4000


def prereg_hash():
    txt = open(REPORT, encoding="utf-8").read()
    a, b = txt.index(BEGIN), txt.index(END)
    return hashlib.sha256(txt[a:b + len(END)].encode()).hexdigest()


def overtime_k(g):
    """k overtime periods from the rows' period count (4 + k); None when the rows carry no readable count."""
    p = g.get("periods")
    return p - 4 if isinstance(p, int) and p >= 4 else None


def in_pool(man):
    return man["g_hist"] >= 5 and man["m_hat"] >= 10.0 and man["base"]["avg"] is not None


def _arm(name):
    import nba_dfs_proj as X
    if name == "engine":
        return X.simulate
    import nba_ot_candidate as C
    return C.simulate_ot


def eval_game(args):
    """Both arms on one game, one seed: per POOL man the fantasy-point summary; for an overtime game, each side's pool
    total conditional on the realized k."""
    import nba_dfs_proj as X
    import nba_dfs_proj_backtest as BT
    g = args
    k_real = overtime_k(g) or None
    n = N_WORLDS_OT if k_real else N_WORLDS
    Xp = X.params()
    out = {"gid": g["gid"], "k": k_real, "men": {}, "cond": {}}
    for arm in ("engine", "candidate"):
        parts, keys = BT._parts(g, Xp)
        res = _arm(arm)({"parts": parts}, Xp, n, random.Random(X._game_seed(SEED, g["gid"])))
        for s in (0, 1):
            pool_i = [i for i, man in enumerate(keys[s]) if man is not None and in_pool(man)]
            for i in pool_i:
                man = keys[s][i]
                sm = X.summarize(res[(s, i)], n)
                o = out["men"].setdefault((s, man["pid"]), {"act_fp": man["act"]["fp"]})
                o[arm] = sm["fp"]
            if k_real:
                tot_min = [sum(res[(s, i)]["min"][w] for i in range(len(parts[s]))) for w in range(n)]
                ws = [w for w in range(n) if abs(tot_min[w] - (240.0 + 25.0 * k_real)) <= 0.5]
                pred = (sum(sum(res[(s, i)]["fp"][w] for i in pool_i) for w in ws) / len(ws)) if ws else None
                real = sum(keys[s][i]["act"]["fp"] for i in pool_i)
                out["cond"].setdefault(s, {"real": real})[arm] = {"pred": pred, "worlds": len(ws)}
    return out


def read(work, today=None):
    import datetime
    import multiprocessing as mp
    import nba_dfs_proj_backtest as BT
    today = today or datetime.datetime.utcnow().date().isoformat()
    if today < READ_NOT_BEFORE:
        raise SystemExit(f"nba_ot_read refuses: the registered read is not before {READ_NOT_BEFORE} UTC")
    if today >= LAPSE:
        raise SystemExit(f"nba_ot_read refuses: the registration lapsed unread on {LAPSE} (its Data clause)")
    if PREREG_SHA256 is None or prereg_hash() != PREREG_SHA256:
        raise SystemExit("nba_ot_read refuses: the rule is not frozen, or its text changed")
    recs = [g for g in BT.load_rows(work, 2026) if WINDOW[0] <= g["day"] <= WINDOW[1]]
    if not recs or max(g["day"] for g in recs) < WINDOW[1]:
        raise SystemExit("nba_ot_read refuses: the rows do not reach the window's end")
    with mp.Pool(int(os.environ.get("NBADFS_WORKERS", "3"))) as pool:
        res = list(pool.imap(eval_game, recs, chunksize=4))
    # P1: overtime games, per side, conditional on the realized k
    p1_rows = []
    for o in res:
        if not o["k"]:
            continue
        for s, c in o["cond"].items():
            e, cd = c["engine"]["pred"], c["candidate"]["pred"]
            if e is None or cd is None:
                continue
            p1_rows.append((o["gid"], (e - c["real"]) ** 2 - (cd - c["real"]) ** 2))
    d1, se1 = _clustered([v for _g, v in p1_rows], [g for g, _v in p1_rows])
    # P2, P3: every POOL man
    men = [(o["gid"], m) for o in res for m in o["men"].values() if "engine" in m and "candidate" in m]
    d2, se2 = _clustered([(m["candidate"]["mean"] - m["act_fp"]) ** 2 - (m["engine"]["mean"] - m["act_fp"]) ** 2
                          for _g, m in men], [g for g, _m in men])
    below = sum(BT._below(m["act_fp"], m["candidate"]["p10"]) for _g, m in men) / len(men)
    above = sum(1.0 - BT._below(m["act_fp"], m["candidate"]["p90"])
                - (0.5 if m["act_fp"] == m["candidate"]["p90"] else 0.0) for _g, m in men) / len(men)
    P1 = se1 > 0 and d1 / se1 >= 2.0
    P2 = se2 <= 0 or d2 / se2 <= 1.0
    P3 = 0.07 <= below <= 0.13 and 0.07 <= above <= 0.13
    out = {"rule_sha256": PREREG_SHA256, "window": WINDOW, "games": len(recs),
           "overtime_games": sum(1 for o in res if o["k"]), "p1_sides": len(p1_rows), "pool_rows": len(men),
           "p1_sqerr_engine_minus_candidate": [d1, se1], "p2_mse_candidate_minus_engine": [d2, se2],
           "candidate_below_p10": below, "candidate_above_p90": above, "P1": P1, "P2": P2, "P3": P3,
           "verdict": "adopt the regulation-minute conservation" if P1 and P2 and P3 else "keep the engine's",
           "built": time.time()}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "read.json"), "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    print(f"[nba_ot_read] {out['verdict']}: {out}")
    return out


def _clustered(vals, groups):
    """Mean of `vals` and its SE clustered by `groups` (the cluster sums' spread)."""
    if not vals:
        return 0.0, 0.0
    n = len(vals)
    mean = sum(vals) / n
    sums = {}
    for v, g in zip(vals, groups):
        sums[g] = sums.get(g, 0.0) + (v - mean)
    G = len(sums)
    if G < 2:
        return mean, 0.0
    var = sum(x * x for x in sums.values()) / (n * n) * G / (G - 1)
    return mean, var ** 0.5


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "read":
        read(sys.argv[2])
    else:
        print(__doc__)
