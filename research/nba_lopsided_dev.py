"""Does the projection overrate starters on underdogs, or in games expected to be lopsided? (RESEARCH ONLY, development
seasons only; research/reports/nba_lopsided.md.)

The owner, 2026-12-23, after a night of three blowouts: "Could we have known ...? Does vigil take game score into a factor?"
The expected margin is each club's season margin before the game, shrunk by SHRINK games, plus home court: betting lines
for past seasons are not on hand. 2023-24 was NOT opened for this question and stays available for a registered test.

    python3 research/nba_lopsided_dev.py <deep store folder> <walk-forward rows folder>      # ~2 minutes on 4 cores
"""
import collections
import math
import multiprocessing as mp
import os
import pickle
import random
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")

import nba_dfs_proj as X                          # noqa: E402
from research import nba_dfs_proj_backtest as B    # noqa: E402

SEASONS = (2024, 2025, 2026)                        # all seen before; 2026-27 to 2026-12-01
SHRINK, NEED, WORLDS = 6, 10, 200                   # games; both clubs need NEED games behind them


def margins(deep, season):
    """{game id: (expected home margin before home court, real home margin)} for the regular season."""
    with open(os.path.join(deep, f"nba_matchup_{season}.pkl"), "rb") as fh:
        games = pickle.load(fh)["payload"]["games"].values()
    past, out = collections.defaultdict(list), {}
    for g in sorted((g for g in games if g["st"] == 2), key=lambda g: (g["date"], g["id"])):
        h, a, m = past[g["home"]], past[g["away"]], g["home_score"] - g["away_score"]
        if min(len(h), len(a)) >= NEED:
            out[str(g["id"])] = (sum(h) / (len(h) + SHRINK) - sum(a) / (len(a) + SHRINK), m)
        h.append(m)
        a.append(-m)
    return out


def _game(g):
    p = X.params()
    parts, keys = B._parts(g, p)
    res = X.simulate({"parts": parts}, p, WORLDS, random.Random(X._game_seed(20261223, g["gid"])))
    out = []
    for s in (0, 1):
        for i, m in enumerate(keys[s]):
            if m is not None and B._pool(m):
                u, on = X.summarize(res[(s, i)], WORLDS), m["act"]["played"]
                out.append((str(g["gid"]), 1 if s == 0 else -1, m["st_e"], m["act"]["fp"] if on else 0.0, u["fp"]["mean"],
                            m["act"]["min"] if on else 0.0, u["minutes"]["mean"]))
    return out


def ols(cols, y, game):
    """Coefficients and standard errors clustered by game."""
    A = np.column_stack(cols)
    V = np.linalg.inv(A.T @ A)
    b = V @ (A.T @ y)
    _u, i = np.unique(game, return_inverse=True)
    U = np.zeros((i.max() + 1, A.shape[1]))
    np.add.at(U, i, A * (y - A @ b)[:, None])
    return b, np.sqrt(np.diag(V @ (U.T @ U) @ V))


def main(deep, work):
    M = {s: margins(deep, s) for s in SEASONS}
    d, m = (np.array([v[j] for s in SEASONS for v in M[s].values()], float) for j in (0, 1))
    b = np.linalg.lstsq(np.column_stack([np.ones(len(d)), d]), m, rcond=None)[0]
    e = b[0] + b[1] * d
    print(f"{len(d)} games; real margin = {b[0]:.2f} + {b[1]:.2f} x expected, SD of the miss {(m - e).std():.1f}")
    for lo, hi in ((0, 3), (3, 6), (6, 9), (9, 12), (12, 40)):
        k = (abs(e) >= lo) & (abs(e) < hi)
        f = (m * np.sign(e))[k]
        print(f"  favored by {lo}-{hi}: n {k.sum()}, won by 20+ {100 * np.mean(f >= 20):.0f}%, lost by 20+ {100 * np.mean(f <= -20):.0f}%")
    rows = []
    with mp.Pool(4) as pool:
        for s in SEASONS:
            recs = [g for g in B.load_rows(work, s) if str(g["gid"]) in M[s]]
            for o in pool.imap(_game, recs, chunksize=8):
                rows += [(s, int(r[0]), r[1] * (b[0] + b[1] * M[s][r[0]][0]), r[1] * M[s][r[0]][1], *r[2:]) for r in o]
    s, gid, E, real, st, fp, proj, mn, pm = np.array(rows).T
    print(f"{len(s)} men; starters are starter rate 0.5+")
    for lo, hi in ((-40, -9), (-9, -6), (-6, -3), (-3, 0), (0, 3), (3, 6), (6, 9), (9, 40)):
        k = (st >= .5) & (E >= lo) & (E < hi)
        (p, se), (q, sq) = ((v[0][0], v[1][0]) for v in (ols([np.ones(k.sum())], y[k], gid[k]) for y in (fp - proj, mn - pm)))
        print(f"  starters expected {lo:+d}..{hi:+d}: n {k.sum()}, points over the projection {p:+.2f} +/- {se:.2f}, minutes {q:+.2f} +/- {sq:.2f}")
    for ss in (0,) + SEASONS:
        k = (st >= .5) & ((s == ss) if ss else True)
        for name, y in (("points", fp - proj), ("minutes", mn - pm)):
            c, se = ols([np.ones(k.sum()), E[k], abs(E[k])], y[k], gid[k])
            u, su = ols([np.ones(k.sum()), np.maximum(0, -E[k])], y[k], gid[k])
            print(f"  {ss or 'all'} {name} per point of expected margin: side {c[1]:+.3f} (z {c[1] / se[1]:.1f}), lopsided "
                  f"{c[2]:+.3f} (z {c[2] / se[2]:.1f}); underdog alone {u[1]:+.3f} (z {u[1] / su[1]:.1f})")
    for name, k in (("lost by 20+", real <= -20), ("won by 20+", real >= 20), ("within 9", abs(real) < 10)):
        print(f"  after the fact, starters who {name}: {np.mean((fp - proj)[k & (st >= .5)]):+.1f}")
    assert math.isfinite(proj.sum())


if __name__ == "__main__":
    main(*sys.argv[1:3])
