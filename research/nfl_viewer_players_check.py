"""The game viewer's player figures against the DFS boards' deal, on the SAME games
(2026-12-02; research/reports/nfl_viewer.md section 11). Descriptive, development only.

The viewer names every play by Sleeper's shares (nfl_viewer.tell) with no game-to-game
share noise; the DFS boards deal each game's box with the constrained model's fitted
share, yards-per-catch and carry noise (nfl_dfs_engine.deal_team), and that deal is the
one research/reports/nfl_dfs_engine.md tested on 2025. This plays N league-average games
once, deals each team's box both ways to the same eight Sleeper-shaped lines (a
mid-range offence, both sides alike), scores both with DraftKings classic, and prints
each role's mean, SD, 10th / 90th percentiles and target dispersion (variance / mean;
real targets run 1.37-1.48, research/reports/nfl_wb_dist.md). The team totals are
identical by construction, so every difference is the allocation's.

Needs numpy (the dev box or the PC).

    python3 research/nfl_viewer_players_check.py [N]       # default 5000
"""
import json
import os
import random
import sys

_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")

# Per-game means, Sleeper's shape: a mid-range offence (34 attempts, 245 yards,
# 1.6 passing TDs; a lead back at 16 carries). Not any real team.
LINES = {
    "QB": dict(pass_att=34, pass_cmp=22.5, pass_yd=245, pass_td=1.6, int=0.7, rush_att=4, rush_yd=18,
               rush_td=0.15, fum=0.1),
    "RB1": dict(rush_att=16, rush_yd=70, rush_td=0.55, rec_tgt=4, rec=3.1, rec_yd=24, rec_td=0.12, fum=0.08),
    "RB2": dict(rush_att=6, rush_yd=26, rush_td=0.2, rec_tgt=1.8, rec=1.4, rec_yd=10, rec_td=0.05, fum=0.03),
    "WR1": dict(rec_tgt=8.5, rec=5.6, rec_yd=75, rec_td=0.5, rush_att=0.3, rush_yd=2),
    "WR2": dict(rec_tgt=6.5, rec=4.2, rec_yd=52, rec_td=0.33),
    "WR3": dict(rec_tgt=4.5, rec=2.9, rec_yd=34, rec_td=0.2),
    "TE1": dict(rec_tgt=5.5, rec=3.9, rec_yd=40, rec_td=0.3),
}
SLEEPER_KEYS = {"pass_att": "pass_att", "rush_att": "rush_att", "rush_td": "rush_td", "rec": "rec",
                "rec_td": "rec_td", "rec_tgt": "rec_tgt"}


def _rows(team, base):
    rows = []
    for j, (role, ln) in enumerate(LINES.items()):
        pos = role.rstrip("0123456789")
        st = {k: ln[k] for k in SLEEPER_KEYS if k in ln}
        rows.append({"player_id": str(base + j), "team": team, "stats": st,
                     "player": {"first_name": role, "last_name": team, "position": pos, "injury_status": None}})
    rows.append({"player_id": str(base + 50), "team": team, "stats": {"fga": 2, "xpa": 2.5},
                 "player": {"first_name": "K", "last_name": team, "position": "K", "injury_status": None}})
    return rows


def main(n=5000):
    import numpy as np
    import nfl_deep_sim as E
    import nfl_dfs_engine as NE
    import nfl_viewer as V
    T = E.tables()
    hp, ap = E.league_profile(T, "AAA"), E.league_profile(T, "BBB")
    teams = ("AAA", "BBB")
    rows_h, rows_a = _rows("AAA", 100), _rows("BBB", 200)
    off = [r for r in rows_h + rows_a if r["player"]["position"] != "K"]
    ks = [r for r in rows_h + rows_a if r["player"]["position"] == "K"]
    import nfl_data
    canon = nfl_data._canon
    nfl_data._canon = lambda t: t                  # synthetic codes pass through
    try:
        players, roles = V.rosters((off, [], ks), teams)
    finally:
        nfl_data._canon = canon
    deal = V.PlayerDeal(players, roles, teams, {}, 2026, 1, n)
    boxes = ([], [])
    for i in range(n):
        lg = []
        g = E.play_game(hp, ap, random.Random(V.game_seed(2026, 1, "AAA", "BBB", i)), T, log=lg)
        deal.add(i, lg, g)
        boxes[0].append(g["h"])
        boxes[1].append(g["a"])
    out = {"n": n, "check": {"exact_games": n - deal.miss_games, "unassigned": deal.miss}, "roles": {}}
    rng = np.random.default_rng(20261202)
    for side, team in enumerate(teams):
        bx = {k: np.asarray([b[k] for b in boxes[side]], dtype=np.int64)
              for k in ("pts", "pass_att", "comp", "pass_yds", "td_pass", "int", "rush_att", "rush_yds", "td_rush",
                        "kneels", "fum_lost")}
        dfs_players = [{"name": f"{r}{team}", "pos": r.rstrip("0123456789"), "team": team, "means": dict(ln)}
                       for r, ln in LINES.items()]
        comps = NE.deal_team(dfs_players, list(range(len(dfs_players))), bx, rng)
        for k, role in enumerate(LINES):
            pi = next(i for i, p in enumerate(players) if p["f"] == f"{role} {team}")
            v_fp = np.asarray(deal.fp[pi], dtype=np.float64) / 100
            d_fp = NE.dk_offense(comps[k], n)
            v_tg = np.asarray(deal.st[pi].get("tg") or [0] * n, dtype=np.float64)
            d_tg = np.asarray(comps[k].get("rec_tgt", np.zeros(n)), dtype=np.float64)

            def s(x):
                return {"mean": round(float(x.mean()), 2), "sd": round(float(x.std()), 2),
                        "p10": round(float(np.sort(x)[int(0.1 * n)]), 2),
                        "p90": round(float(np.sort(x)[int(0.9 * n)]), 2)}
            rec = {"viewer": s(v_fp), "dfs_deal": s(d_fp),
                   "sd_ratio": round(float(v_fp.std() / d_fp.std()), 3) if d_fp.std() > 0 else None}
            v_rc = np.asarray(deal.st[pi].get("rc") or [0] * n, dtype=np.float64)
            v_rcy = np.asarray(deal.st[pi].get("rcy") or [0] * n, dtype=np.float64)
            d_rc = np.asarray(comps[k].get("rec", np.zeros(n)), dtype=np.float64)
            d_rcy = np.asarray(comps[k].get("rec_yd", np.zeros(n)), dtype=np.float64)
            if v_rc.sum() > 0 and d_rc.sum() > 0:
                # yards per catch: the viewer's catcher is drawn by receptions alone,
                # whatever the play gained; the boards' deal splits by his own
                rec["yds_per_catch"] = {"sleeper": round(LINES[role]["rec_yd"] / LINES[role]["rec"], 2),
                                        "viewer": round(float(v_rcy.sum() / v_rc.sum()), 2),
                                        "dfs_deal": round(float(d_rcy.sum() / d_rc.sum()), 2)}
            if v_tg.mean() > 0.5:
                rec["tgt_dispersion"] = {"viewer": round(float(v_tg.var() / v_tg.mean()), 2),
                                         "dfs_deal": round(float(d_tg.var() / d_tg.mean()), 2)}
            out["roles"].setdefault(role, []).append(rec)
    return out


if __name__ == "__main__":
    res = main(int(sys.argv[1]) if len(sys.argv) > 1 else 5000)
    print(json.dumps(res, indent=1))
