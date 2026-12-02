"""The game viewer's player figures against Sleeper's lines and the DFS boards' deal, on the SAME games
(2026-12-02; research/reports/nfl_viewer.md section 11). Descriptive, development only.

The viewer names every play from Sleeper's shares (nfl_viewer.tell). Its first version drew who caught a pass
by projected receptions alone, whatever the play gained, so every catch carried the team's average gain; since
the gain tilt (nfl_viewer._tilted) the catcher of a completion and the carrier of a run are drawn by his share
TIMES how likely THIS gain is at his own yards a catch / a carry. The DFS boards deal each game's box with the
constrained model's fitted share, yards-per-catch and carry noise (nfl_dfs_engine.deal_team), the deal
research/reports/nfl_dfs_engine.md tested on 2025.

This plays N league-average games once and deals each team's box three ways to the same eight Sleeper-shaped
lines (a mid-range offence, both sides alike, not a real team): the first version (rosters(gains=False)), the
tilt (the default) and the boards' deal. Team totals are identical by construction, so every difference is
the allocation's. Per role it prints:

- the BIAS of the mean against Sleeper: his mean catches (receiving yards, rushing yards) minus his share of
  Sleeper's team figure times the team's simulated one -- what he would get if the game dealt them in
  Sleeper's proportions (carries: of the men the draw holds, _MIN_SHARE);
- yards a catch (a carry): Sleeper's, the first version's, the tilt's, the deal's;
- DraftKings points, mean and SD, and the SD over the deal's.

Kneel-downs (-1 yard each, the quarterback's) are left out of the rushing comparison. Needs numpy.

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
SLEEPER_KEYS = ("pass_att", "rush_att", "rush_yd", "rush_td", "rec", "rec_yd", "rec_td", "rec_tgt")


def rows(team, base):
    out = []
    for j, (role, ln) in enumerate(LINES.items()):
        pos = role.rstrip("0123456789")
        st = {k: ln[k] for k in SLEEPER_KEYS if k in ln}
        out.append({"player_id": str(base + j), "team": team, "stats": st,
                    "player": {"first_name": role, "last_name": team, "position": pos, "injury_status": None}})
    out.append({"player_id": str(base + 50), "team": team, "stats": {"fga": 2, "xpa": 2.5},
                "player": {"first_name": "K", "last_name": team, "position": "K", "injury_status": None}})
    return out


def _rosters(V, teams, gains):
    import nfl_data
    rh, ra = rows(teams[0], 100), rows(teams[1], 200)
    off = [r for r in rh + ra if r["player"]["position"] != "K"]
    ks = [r for r in rh + ra if r["player"]["position"] == "K"]
    canon = nfl_data._canon
    nfl_data._canon = lambda t: t                  # synthetic codes pass through
    try:
        return V.rosters((off, [], ks), teams, gains=gains)
    finally:
        nfl_data._canon = canon


def main(n=5000):
    import numpy as np
    import nfl_deep_sim as E
    import nfl_dfs_engine as NE
    import nfl_viewer as V
    T = E.tables()
    hp, ap = E.league_profile(T, "AAA"), E.league_profile(T, "BBB")
    teams = ("AAA", "BBB")
    arms = {}
    for name, gains in (("first", False), ("tilt", True)):
        players, roles = _rosters(V, teams, gains)
        arms[name] = (players, roles, V.PlayerDeal(players, roles, teams, {}, 2026, 1, n))
    boxes = ([], [])
    for i in range(n):
        lg = []
        g = E.play_game(hp, ap, random.Random(V.game_seed(2026, 1, "AAA", "BBB", i)), T, log=lg)
        for _p, _r, deal in arms.values():
            deal.add(i, lg, g)
        boxes[0].append(g["h"])
        boxes[1].append(g["a"])
    tp, tr, _td = arms["tilt"]
    out = {"n": n,
           "fits": {kind: {tp[pi]["f"]: [round(v[0], 3), round(v[1], 3)] for pi, v in (tr[0].get(kind) or {}).items()}
                      for kind in ("rec_s", "car_s")},
           "check": {k: {"exact_games": n - d.miss_games, "unassigned": d.miss} for k, (_p, _r, d) in arms.items()},
           "roles": {}}
    rng = np.random.default_rng(20261202)
    sl_rec = sum(ln.get("rec_yd", 0) for ln in LINES.values())
    sl_rush = sum(ln.get("rush_yd", 0) for ln in LINES.values())
    # the shares the naming draws from: projected catches, and carries of the men
    # past _MIN_SHARE (the WR1's 0.3 carries are under it -- the first version's rule)
    sl_cat = sum(ln.get("rec", 0) for ln in LINES.values())
    sl_car = sum(ln.get("rush_att", 0) for ln in LINES.values() if ln.get("rush_att", 0) >= 0.02 * 26.3)
    for side, team in enumerate(teams):
        bx = {k: np.asarray([b[k] for b in boxes[side]], dtype=np.int64)
              for k in ("pts", "pass_att", "comp", "pass_yds", "td_pass", "int", "rush_att", "rush_yds", "td_rush",
                        "kneels", "fum_lost")}
        team_rec = float(bx["pass_yds"].mean())
        team_rush = float(bx["rush_yds"].mean())            # the engine's rushing, kneel-downs apart
        team_cat = float(bx["comp"].mean())
        team_car = float(bx["rush_att"].mean())
        dfs_players = [{"name": f"{r}{team}", "pos": r.rstrip("0123456789"), "team": team, "means": dict(ln)}
                       for r, ln in LINES.items()]
        comps = NE.deal_team(dfs_players, list(range(len(dfs_players))), bx, rng)
        for k, role in enumerate(LINES):
            ln = LINES[role]
            d_fp = NE.dk_offense(comps[k], n)
            d = {s: np.asarray(comps[k].get(s, np.zeros(n)), dtype=np.float64) for s in ("rec", "rec_yd", "rush_att",
                                                                                         "rush_yd", "rec_tgt")}
            if role == "QB":                  # deal_team puts the kneel-downs (-1 each) on the quarterback
                d["rush_yd"] = d["rush_yd"] + bx["kneels"]
                d["rush_att"] = d["rush_att"] - bx["kneels"]
            rec = {"sleeper": {"rec_yd": ln.get("rec_yd", 0), "rush_yd": ln.get("rush_yd", 0),
                               "ypc": round(ln["rec_yd"] / ln["rec"], 2) if ln.get("rec") else None,
                               "ypr": round(ln["rush_yd"] / ln["rush_att"], 2) if ln.get("rush_att") else None},
                   "expected": {"rec": round(ln.get("rec", 0) / sl_cat * team_cat, 3),
                                "car": round((ln.get("rush_att", 0) if ln.get("rush_att", 0) >= 0.02 * 26.3 else 0)
                                             / sl_car * team_car, 3),
                                "rec_yd": round(ln.get("rec_yd", 0) / sl_rec * team_rec, 2),
                                "rush_yd": round(ln.get("rush_yd", 0) / sl_rush * team_rush, 2)},
                   "dfs_deal": {"fp_mean": round(float(d_fp.mean()), 2), "fp_sd": round(float(d_fp.std()), 2),
                                "rec_yd": round(float(d["rec_yd"].mean()), 2),
                                "rush_yd": round(float(d["rush_yd"].mean()), 2),
                                "catch_bias": round(float(d["rec"].mean()) - ln.get("rec", 0) / sl_cat * team_cat, 3),
                                "rec_bias": round(float(d["rec_yd"].mean()) - ln.get("rec_yd", 0) / sl_rec * team_rec, 2),
                                "rush_bias": round(float(d["rush_yd"].mean()) - ln.get("rush_yd", 0) / sl_rush * team_rush,
                                                   2),
                                "ypc": round(float(d["rec_yd"].sum() / d["rec"].sum()), 2) if d["rec"].sum() else None,
                                "tgt_disp": round(float(d["rec_tgt"].var() / d["rec_tgt"].mean()), 2)
                                if d["rec_tgt"].mean() > 0.5 else None}}
            for arm, (players, _r, deal) in arms.items():
                pi = next(i for i, p in enumerate(players) if p["f"] == f"{role} {team}")
                col = lambda s: np.asarray(deal.st[pi].get(s) or [0] * n, dtype=np.float64)   # noqa: E731
                fp = np.asarray(deal.fp[pi], dtype=np.float64) / 100
                ry = col("ry") + col("kn")                   # the kneel-downs' -1 each put back
                rc, rcy, ra = col("rc"), col("rcy"), col("ra") - col("kn")
                tg = col("tg")
                rec[arm] = {"fp_mean": round(float(fp.mean()), 2), "fp_sd": round(float(fp.std()), 2),
                            "sd_vs_deal": round(float(fp.std() / d_fp.std()), 3) if d_fp.std() > 0 else None,
                            "rec_yd": round(float(rcy.mean()), 2), "rush_yd": round(float(ry.mean()), 2),
                            "rec_bias": round(float(rcy.mean()) - rec["expected"]["rec_yd"], 2),
                            "catch_bias": round(float(rc.mean()) - rec["expected"]["rec"], 3),
                            "carry_bias": round(float(ra.mean()) - rec["expected"]["car"], 3),
                            "rush_bias": round(float(ry.mean()) - rec["expected"]["rush_yd"], 2),
                            "ypc": round(float(rcy.sum() / rc.sum()), 2) if rc.sum() else None,
                            "ypr": round(float(ry.sum() / ra.sum()), 2) if ra.sum() else None,
                            "tgt_disp": round(float(tg.var() / tg.mean()), 2) if tg.mean() > 0.5 else None}
            out["roles"].setdefault(role, []).append(rec)
    return out


def table(res):
    """The before / after table of the report (both sides averaged)."""
    lines = ["| role | catches bias, first -> tilt (deal) | rec yds bias, first -> tilt (deal) | rush yds bias, first "
             "-> tilt (deal) | "
             "yds a catch: Sleeper / first / tilt / deal | yds a carry: Sleeper / first / tilt | DK pts mean: first / "
             "tilt / deal | SD vs deal: first / tilt |", "|---|---|---|---|---|---|---|---|"]
    avg = lambda xs: None if any(x is None for x in xs) else round(sum(xs) / len(xs), 2)   # noqa: E731
    for role, recs in res["roles"].items():
        g = lambda arm, key: avg([r[arm][key] for r in recs])     # noqa: E731
        s = recs[0]["sleeper"]
        lines.append(
            f"| {role} | {g('first', 'catch_bias'):+.2f} -> {g('tilt', 'catch_bias'):+.2f} "
            f"({g('dfs_deal', 'catch_bias'):+.2f}) | "
            f"{g('first', 'rec_bias'):+.2f} -> {g('tilt', 'rec_bias'):+.2f} ({g('dfs_deal', 'rec_bias'):+.2f}) | "
            f"{g('first', 'rush_bias'):+.2f} -> {g('tilt', 'rush_bias'):+.2f} ({g('dfs_deal', 'rush_bias'):+.2f}) | "
            f"{s['ypc'] if s['ypc'] else '--'} / {g('first', 'ypc') or '--'} / {g('tilt', 'ypc') or '--'} / "
            f"{g('dfs_deal', 'ypc') or '--'} | {s['ypr'] if s['ypr'] else '--'} / {g('first', 'ypr') or '--'} / "
            f"{g('tilt', 'ypr') or '--'} | {g('first', 'fp_mean')} / {g('tilt', 'fp_mean')} / {g('dfs_deal', 'fp_mean')} | "
            f"{g('first', 'sd_vs_deal')} / {g('tilt', 'sd_vs_deal')} |")
    return "\n".join(lines)


if __name__ == "__main__":
    res = main(int(sys.argv[1]) if len(sys.argv) > 1 else 5000)
    print(json.dumps(res, indent=1))
    print(table(res))
