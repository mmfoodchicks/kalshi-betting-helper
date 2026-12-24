"""Missing players and the projection: the OTHER club's, and a man's own (RESEARCH ONLY, development seasons only;
research/reports/nba_absences.md).

The owner, 2026-12-23: "Test missing opponents". Every regular out is production's own definition (nba_matchup_profiles
Book.rotation, within 3 games, out by the box as research reads it: an upper bound on what a pre-game report shows). Both
minutes fills are played on every second game of 2024-25 and 2025-26 and all of 2026-27 to 2026-12-01. No game of the
registered fill window (PREREG 2 of nba_dfs_proj.md, 2026-12-03 on) is read, and 2023-24 was not opened.

    python3 research/nba_absence_dev.py <deep store folder> <walk-forward rows folder>      # ~80 s on 4 cores
"""
import json
import math
import multiprocessing as mp
import os
import random
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")

import nba_dfs_proj as X                          # noqa: E402
import nba_matchup_data as D                      # noqa: E402
import nba_matchup_profiles as M                  # noqa: E402
from research import nba_dfs_proj_backtest as B    # noqa: E402
from research import nba_matchup_walk as W         # noqa: E402

SEASONS, WORLDS, BEFORE = (2024, 2025, 2026), 120, "2026-12-02"


def missing(deep, season):
    """{(game, side): (regulars out, their usual minutes / 48)} as each club stood before the game."""
    book, out = M.Book(), {}
    for day, games in W.by_day(W.load_entries(deep, (season - 1, season))):
        book.roll(games[0]["season"])
        for g in games if games[0]["season"] == season else ():
            dnp = g.get("dnp") or {}
            for s, ab in ((0, g["home"]), (1, g["away"])):
                here = {pid for pid, r in g["players"].items() if r[D.PI["side"]] == s
                        and (r[D.PI["played"]] or not X.known_out(dnp.get(pid)))}
                gone = [book.player(pid, day) for pid in book.rotation(ab) if pid not in here]
                gone = [sn["m_e"][1] / 48.0 for sn in gone if sn]
                out[(str(g["id"]), s)] = (len(gone), sum(gone))
        book.add_date([dict(g, date=day) for g in games])
    return out


def _game(a):
    g, new = a
    p, out = X.params(), {}
    for q in (p, dict(p, fill=new)):
        parts, keys = B._parts(g, q)
        res = X.simulate({"parts": parts}, q, WORLDS, random.Random(X._game_seed(20261223, g["gid"])))
        for s in (0, 1):
            for i, m in enumerate(keys[s]):
                if m is not None and B._pool(m):
                    on, u = m["act"]["played"], X.summarize(res[(s, i)], WORLDS)
                    out.setdefault((s, m["pid"]), [g["season"], int(g["day"].replace("-", "")), int(g["gid"]), s, m["st_e"],
                                                   m["base"]["avg"], m["act"]["min"] if on else 0.0,
                                                   m["act"]["fp"] if on else 0.0]).extend((u["minutes"]["mean"], u["fp"]["mean"]))
    return list(out.values())


def ols(cols, y, game):
    A = np.column_stack(cols)
    V = np.linalg.inv(A.T @ A)
    b = V @ (A.T @ y)
    _u, i = np.unique(game, return_inverse=True)
    U = np.zeros((i.max() + 1, A.shape[1]))
    np.add.at(U, i, A * (y - A @ b)[:, None])
    return b, np.sqrt(np.diag(V @ (U.T @ U) @ V))


def mean(v, game):
    b, se = ols([np.ones(len(v))], v, game)
    return f"{b[0]:+.2f} +/- {se[0]:.2f}"


def main(deep, work):
    with open(os.path.join(ROOT, "research", "data", "nba_dfs_proj", "fill_headroom.json")) as fh:
        hf = json.load(fh)
    new, games, gone = {"mode": "headroom", "H": hf["H"], "gamma": hf["gamma"]}, [], {}
    for s in SEASONS:
        rows = B.load_rows(work, s)
        assert max(g["day"] for g in rows) < BEFORE, "a game of the registered window"
        games += rows if s == 2026 else rows[::2]
        gone.update(missing(deep, s))
    with mp.Pool(4) as pool:
        R = np.array([r for o in pool.imap(_game, [(g, new) for g in games], chunksize=8) for r in o], float)
    s, day, gid, side, st, avg, mn, fp, m0, p0, m1, p1 = R.T
    own = np.array([gone[(str(int(a)), int(b))] for a, b in zip(gid, side)])
    opp = np.array([gone[(str(int(a)), 1 - int(b))] for a, b in zip(gid, side)])
    first = st >= .5
    print(f"{len(games)} games, {len(R)} men")
    for name, p in (("standard", p0), ("newer", p1)):
        for who, k in (("everyone", st >= 0), ("starters", first)):
            b, se = ols([np.ones(k.sum()), opp[k, 1], own[k, 1]], (fp - p)[k], gid[k])
            print(f"{name}, {who}: points over the projection per 48 usual minutes out -- the opponent's {b[1]:+.2f} (z {b[1] / se[1]:.1f}), "
                  f"his own club's {b[2]:+.2f} (z {b[2] / se[2]:.1f})")
    for lo, hi in ((0, 0), (1, 1), (2, 2), (3, 3), (4, 20)):
        k = first & (own[:, 0] >= lo) & (own[:, 0] <= hi)
        print(f"starters, {lo}-{hi} own regulars out: n {k.sum()}, points standard {mean((fp - p0)[k], gid[k])}, newer "
              f"{mean((fp - p1)[k], gid[k])}; minutes {mean((mn - m0)[k], gid[k])}, newer {mean((mn - m1)[k], gid[k])}")
    for ss in SEASONS:
        k = s == ss
        print(f"{ss}: squared points error, standard less newer {mean((fp - p0)[k] ** 2 - (fp - p1)[k] ** 2, gid[k])}; minutes missed "
              f"{mean(abs(mn - m0)[k] - abs(mn - m1)[k], gid[k])}")
    nights = {"standard": [], "newer": []}
    for d in np.unique(day):
        k = np.where((day == d) & (avg >= 15))[0]
        if len(k) >= 40:
            for name, p in (("standard", p0), ("newer", p1)):
                q = k[np.argsort(-(p[k] - avg[k]))[:8]]
                nights[name].append(((p[q] - avg[q]).mean(), (fp[q] - avg[q]).mean()))
    for name, v in nights.items():
        v = np.array(v)
        print(f"{name}: the 8 men a night furthest over their season average, {len(v)} nights: promised {v[:, 0].mean():+.1f}, got {v[:, 1].mean():+.1f}")
    d = np.array(nights["newer"])[:, 1] - np.array(nights["standard"])[:, 1]
    print(f"newer picks less standard picks, real points a man: {d.mean():+.2f} +/- {d.std() / math.sqrt(len(d)):.2f}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
