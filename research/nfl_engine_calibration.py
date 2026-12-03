"""How the tournament engine's per-player DraftKings distributions calibrate against real 2026 outcomes. RESEARCH
(2026-12-02; research/reports/nfl_engine_calibration.md). Nothing here changes a model, a constant or a board.

The surface measured is the one the tournament boards play: `nfl_dfs_engine.simulate_game` at its shipped settings
(`ENV_SD` 0.14, `ATT_WEIGHT` 1.0, the blend weight 0.30), replayed game by game on 2026 weeks the engine had not
seen, exactly as `research/nfl_dfs_engine_eval.py` replays a season: the deep tables REFIT on 2023-2025 only (the
seasons before the one scored), the team profiles from 2026's games before the week, the levels anchored to the
points-differential ratings (no Kalshi win totals exist for a replay), the drive model's expectation on the week's
Sleeper projections, `play_worlds_parallel(..., T=)` drawing the worlds from those same tables. The week board's
narrowness (research/reports/nfl_wb_dist.md) is a different surface and is not measured here.

This driver differs from `nfl_dfs_engine_eval.run` in three ways, none of which touches the engine:
  * it plays the engine arm only (the legacy and constrained arms are not under test) and keeps each world's team
    box (`keep_boxes`) and the dealt components, for the team-total checks;
  * the player table is the committed 2026 weeks 1-5 plus weeks 6-12 built here with the SAME builder
    (`research.hist_data.build`) from a fresh Sleeper fetch, the projections overwritten with the props log's
    five-minutes-before-kickoff values wherever the log froze them (the archive differs from them in 4-20% of the
    values it shares; see the report);
  * the Sleeper kicker / defence feed cache is written to a scratch directory, never the repository.

    nice -n 10 python3 -m research.nfl_engine_calibration run <pbp store dir> <extra table .csv.gz> <feeds dir> \
        --weeks 6-12 --k 400 --workers 3 --out <results .pkl>
"""
import argparse
import os
import pickle
import sys
import time
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from research import nfl_dfs_engine_eval as E  # noqa: E402
from research import hist_data as H  # noqa: E402
from research import seeds as SEEDS  # noqa: E402

SEASON = 2026
ARM = (0.14, 1.0)                    # the shipped ENV_SD and ATT_WEIGHT (nfl_dfs_engine)
EXTRA_TABLE = [None]


def _table_rows():
    rows = H.read_csv_gz(os.path.join(E.DATA, "player_weeks_2022_2025.csv.gz"))
    rows += H.read_csv_gz(os.path.join(E.DATA, "player_weeks_2026.csv.gz"))
    if EXTRA_TABLE[0]:
        rows += H.read_csv_gz(EXTRA_TABLE[0])
    return rows


def _week_engine(w):
    """nfl_dfs_engine_eval._week for the engine arm alone, keeping the boxes and the dealt components."""
    import nfl_dfs_engine as G
    T, store, season, K = E._W["T"], E._W["store"], E._W["season"], E._W["k"]
    feeds = E._W["feeds"].get(w) or {}
    k_by_team = {}
    for r in feeds.get("proj_k") or []:
        kl = E.kicker_line(r["stats"])
        if kl and r["team"] and r["team"] not in k_by_team:
            k_by_team[r["team"]] = kl
    dst_proj = {r["team"]: float(r["stats"].get("pts_ppr") or 0.0) for r in feeds.get("proj_def") or [] if r.get("team")}
    import dfslog
    dst_act = {r["team"]: dfslog._nfl_points("DEF", r["stats"]) for r in feeds.get("stats_def") or [] if r.get("team")}
    k_act = {}
    for r in feeds.get("stats_k") or []:
        st_ = r.get("stats") or {}
        if r.get("team") and (st_.get("xpm") is not None or st_.get("fgm") is not None):
            k_act.setdefault(r["team"], E.kicker_actual(st_))
    profiles = E.week_profiles(store, season, w, T)
    pa_tab = E.points_allowed(store, w)
    real_pts = {}
    for r in store["games"].values():
        if r.get("st") == 2 and r.get("week") == w:
            real_pts[(r["home"], r["away"])] = (r["home_pts"], r["away_pts"])
    out = []
    for key, g in E._W["games"].items():
        if g["week"] != w:
            continue
        ha = E.home_away(store, w, g["teams"])
        if not ha:
            continue
        g = dict(g, home=ha[0], away=ha[1], neutral=ha[2])
        teams = [ha[0], ha[1]]
        try:
            drive = E.drive_expectation(g, k_by_team, pa_tab, season, w)
        except Exception as e:
            print(f"[cal] {key}: drive model failed ({type(e).__name__}: {e})", flush=True)
            drive = (None, None)
        rec = {"key": key, "season": season, "week": w, "home": ha[0], "away": ha[1], "neutral": ha[2],
               "players": [{k: p.get(k) for k in ("name", "pos", "team", "opp", "role", "proj_pts", "player_id", "actual_only")}
                           for p in g["players"]],
               "drive": drive, "dst_proj": {t: dst_proj.get(t) for t in teams}, "dst_act": {t: dst_act.get(t) for t in teams},
               "k_act": {t: k_act.get(t) for t in teams}, "k_proj": {t: (k_by_team.get(t) or {}).get("pts") for t in teams},
               "real_team_pts": real_pts.get((E._espn(ha[0]), E._espn(ha[1]))), "models": {}}
        env, w_att = ARM
        ctx = {"T": T, "profiles": profiles, "drive": {ha[0]: drive[0], ha[1]: drive[1]}, "env_sd": env, "workers": 1,
               "att_weight": w_att, "keep_boxes": True}
        es = G.simulate_game(g, K, np.random.default_rng(SEEDS.child_seed(E.BASE_SEED, season, w, key[2], "engine")), ctx)
        if es is None:
            continue
        epts = np.asarray([p["arr"] for p in es["players"]], dtype=np.float32)
        # the team boxes and the sum of the dealt components, per world: the engine's own conservation, and the
        # engine's team scoring against what the team scored
        comp = {}
        for i, p in enumerate(g["players"]):
            if p.get("actual_only"):
                continue
            for c, v in (es["components"].get(i) or {}).items():
                comp.setdefault((p["team"], c), np.zeros(K, dtype=np.float64))
                comp[(p["team"], c)] += np.asarray(v, dtype=np.float64)
        box = {t: {k: np.asarray(es["boxes"][t][k], dtype=np.float32) for k in
                   ("pts", "pass_att", "comp", "pass_yds", "td_pass", "rush_att", "rush_yds", "td_rush", "int", "fum_lost")
                   if k in es["boxes"][t]} for t in teams}
        rec["models"][E.arm_key(env, w_att)] = {
            "pts": epts, "dst": {t: es["dst"][t].astype(np.float32) for t in teams},
            "k": {t: es["k"][t].astype(np.float32) for t in teams},
            "team_box": box, "dealt": {k: v.astype(np.float32) for k, v in comp.items()},
            "anchor": {k: es["anchor"].get(k) for k in ("deep", "target", "landed", "att_deep", "att_target", "att_landed")}}
        out.append(rec)
    return w, out


_week_engine.__name__ = _week_engine.__qualname__ = "_week"
_week_engine.__module__ = E.__name__


def patch(extra_table, feeds_dir):
    EXTRA_TABLE[0] = extra_table
    E._table_rows = _table_rows
    E.FEEDS = feeds_dir
    E._week = _week_engine


def run(store_dir, weeks, k, workers):
    res, meta = E.run(store_dir, SEASON, envs=[ARM], k=k, workers=workers, weeks=weeks)
    return res, meta


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument("store")
    ap.add_argument("extra_table")
    ap.add_argument("feeds")
    ap.add_argument("--weeks", default="6-12")
    ap.add_argument("--k", type=int, default=400)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    lo, _, hi = a.weeks.partition("-")
    weeks = list(range(int(lo), int(hi or lo) + 1))
    patch(a.extra_table if a.extra_table != "-" else None, a.feeds)
    E.kdef_feeds(SEASON, weeks=range(1, weeks[-1] + 1))      # once, here: the workers then only read the scratch copy
    t0 = time.time()
    res, meta = run(a.store, weeks, a.k, a.workers)
    meta.update(arm=list(ARM), engine_sources_sha=E.engine_sources_sha(), table_extra=os.path.basename(a.extra_table),
                crc=zlib.crc32(repr(sorted(r["key"] for r in res)).encode()))
    with open(a.out, "wb") as fh:
        pickle.dump({"res": res, "meta": meta}, fh, protocol=pickle.HIGHEST_PROTOCOL)
    print(f"[cal] {len(res)} games, K={a.k}, weeks {weeks[0]}-{weeks[-1]}, {time.time() - t0:.0f}s -> {a.out}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
