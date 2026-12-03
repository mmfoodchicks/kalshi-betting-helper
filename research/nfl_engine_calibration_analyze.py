"""The tables of research/reports/nfl_engine_calibration.md, from a replay saved by research.nfl_engine_calibration.
RESEARCH; reads only. Definitions, in the order the report uses them:

  PIT       the randomized probability integral transform of a player's real DraftKings points y in his engine
            distribution x (K worlds): u = (#x < y + U * #x == y) / K, U uniform. Under a calibrated model u is
            uniform; "coverage at p" is the share of player-games with u <= p (p = .10 is the engine's p10, so the
            nominal value is .10). Ties are common (zero, and the whole-yard lattice), which is why it is randomized.
  relevant  a player-game whose Sleeper projection is >= 5.0 DraftKings points and who played (act_gp >= 1): the
            lineup-relevant population. Every other projected player is reported apart (`all`).
  band      the position's projection tercile among the relevant sample (DraftKings salary is NOT in the replay
            table: no archive of the weeks' salary pools exists, so projection stands in for it, and the report says so).
  ceiling   a relevant player-game whose real points are >= T_pos, the 95th percentile of that position's real
            relevant points over the whole sample (pooled: a week holds one or two such games a position). The engine's
            chance for it: pe_T = P(x >= T_pos) and pe_own = P(x >= y).
  null      the same statistic on B synthetic seasons drawn from the engine itself: one world j per game, every player
            of the game takes his value in that world (so the game's correlation is kept), the played mask and the
            relevant mask are the real ones, thresholds recomputed per draw. A calibrated engine's real figure sits
            inside the null's spread; the report gives the null's mean and 95% interval beside every ceiling figure.

    python3 -m research.nfl_engine_calibration_analyze <replay .pkl> <extra table .csv.gz> --out <json>
"""
import argparse
import collections
import json
import os
import pickle
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from research import nfl_dfs_engine_eval as E  # noqa: E402
from research import nfl_engine_calibration as CAL  # noqa: E402

REL_MIN = 5.0
POS = ("QB", "RB", "WR", "TE")
QS = (0.10, 0.25, 0.75, 0.90, 0.95)
BOOT = 400
NULL_B = 300
PRIMARY = range(6, 13)         # frozen-checked weeks (the props log's values), never read by an engine evaluation
SECONDARY = range(2, 6)        # the committed table: read once by the attempts-anchor test, freeze unverified


def load(path, extra_table):
    CAL.patch(extra_table, os.path.join(ROOT, "research", "data", "feeds"))
    with open(path, "rb") as fh:
        d = pickle.load(fh)
    res, meta = d["res"], d["meta"]
    arm = E.arm_key(*CAL.ARM)
    sample, obs = E.samples(res, arm)
    by_key = {r["key"]: r for r in res}
    return res, meta, arm, sample, obs, by_key


def table(sample, obs, rng):
    """Player-game rows: {g, week, pos, role, proj, y, u, x (K,), played}."""
    rows = []
    for g, (s, o) in enumerate(zip(sample, obs)):
        K = s["pts"].shape[1]
        for i, p in enumerate(s["players"]):
            if p.get("actual_only") or (p.get("proj_pts") or 0) <= 0:
                continue
            y = float(o["pts"][i, 0])
            played = not np.isnan(y)
            x = s["pts"][i]
            u = None
            if played:
                lo, hi = int((x < y).sum()), int((x <= y).sum())
                u = (lo + rng.random() * (hi - lo)) / K
            rows.append({"g": g, "week": s["key"][1], "key": s["key"], "pos": p["pos"], "role": p.get("role"),
                         "team": p["team"], "proj": float(p["proj_pts"]), "y": y if played else None, "u": u, "x": x,
                         "played": played, "name": p["name"]})
    return rows


def _cov(rows, qs=QS):
    """{p: coverage} over rows with a PIT, plus the 80% interval's coverage."""
    u = np.asarray([r["u"] for r in rows if r["u"] is not None])
    if not len(u):
        return {"n": 0}
    out = {"n": int(len(u))}
    for p in qs:
        out[f"le_{int(p * 100)}"] = float((u <= p).mean())
    out["in_80"] = float(((u > 0.10) & (u <= 0.90)).mean())
    out["mean_sim"] = float(np.mean([r["x"].mean() for r in rows if r["u"] is not None]))
    out["mean_real"] = float(np.mean([r["y"] for r in rows if r["u"] is not None]))
    return out


def _cluster_se(rows, rng):
    """Game-cluster bootstrap SE of each coverage figure."""
    gs = sorted({r["g"] for r in rows if r["u"] is not None})
    if len(gs) < 5:
        return {}
    idx = {g: [r["u"] for r in rows if r["g"] == g and r["u"] is not None] for g in gs}
    stats = []
    for _ in range(BOOT):
        pick = rng.integers(0, len(gs), len(gs))
        u = np.concatenate([idx[gs[k]] for k in pick]) if len(pick) else np.array([])
        if not len(u):
            continue
        stats.append([(u <= p).mean() for p in QS] + [((u > 0.10) & (u <= 0.90)).mean()])
    sd = np.std(np.asarray(stats), axis=0)
    return {f"le_{int(p * 100)}": float(s) for p, s in zip(QS, sd[:-1])} | {"in_80": float(sd[-1])}


def coverage_tables(rows, rng, weeks):
    sel = [r for r in rows if r["week"] in weeks]
    rel = [r for r in sel if r["proj"] >= REL_MIN]
    out = {"weeks": [min(weeks), max(weeks)], "n_games": len({r["g"] for r in sel})}
    out["relevant_all_positions"] = _cov(rel) | {"se": _cluster_se(rel, rng)}
    out["all_projected"] = _cov(sel)
    out["by_position"] = {}
    out["by_band"] = {}
    for pos in POS:
        rp = [r for r in rel if r["pos"] == pos]
        out["by_position"][pos] = _cov(rp) | {"se": _cluster_se(rp, rng)}
        pj = sorted(r["proj"] for r in rp)
        if len(pj) >= 12:
            c1, c2 = pj[len(pj) // 3], pj[2 * len(pj) // 3]
            for name, f in (("low", lambda r: r["proj"] < c1), ("mid", lambda r: c1 <= r["proj"] < c2),
                            ("high", lambda r: r["proj"] >= c2)):
                grp = [r for r in rp if f(r)]
                out["by_band"][f"{pos} {name}"] = _cov(grp) | {"proj_range": [round(min(r["proj"] for r in grp), 1),
                                                                                 round(max(r["proj"] for r in grp), 1)],
                                                                 "se": _cluster_se(grp, rng)}
    out["by_role"] = {}
    for role in sorted({r["role"] for r in rel if r["role"]}):
        grp = [r for r in rel if r["role"] == role]
        if len(grp) >= 15:
            out["by_role"][role] = _cov(grp)
    return out


# ---- ceiling games ---------------------------------------------------------------------------------------------
def _ceiling_stats(items):
    """items: [(pos, y, x (K,), proj)] of the relevant played player-games. Returns the statistics of one season
    (real or synthetic): thresholds, n ceiling games, the share the engine gave >= 10%, expected count, reliability."""
    out = {"T": {}, "n": {}, "share_pe_T_ge_10": {}, "share_pe_own_ge_10": {}, "expected": {}}
    pe_all, hit_all = [], []
    for pos in POS:
        it = [t for t in items if t[0] == pos]
        if len(it) < 20:
            continue
        T = float(np.quantile([t[1] for t in it], 0.95))
        out["T"][pos] = T
        pe = np.asarray([(t[2] >= T).mean() for t in it])
        hit = np.asarray([t[1] >= T for t in it])
        pe_own = np.asarray([(t[2] >= t[1]).mean() for t in it])
        out["n"][pos] = int(hit.sum())
        out["expected"][pos] = float(pe.sum())
        out["share_pe_T_ge_10"][pos] = float((pe[hit] >= 0.10).mean()) if hit.any() else None
        out["share_pe_own_ge_10"][pos] = float((pe_own[hit] >= 0.10).mean()) if hit.any() else None
        pe_all.append(pe); hit_all.append(hit)
    if pe_all:
        pe, hit = np.concatenate(pe_all), np.concatenate(hit_all)
        out["pooled"] = {"n": int(hit.sum()), "expected": float(pe.sum()),
                         "share_pe_T_ge_10": float((pe[hit] >= 0.10).mean()) if hit.any() else None}
        bins = [0, 0.02, 0.05, 0.10, 0.20, 0.40, 1.01]
        rel = []
        for lo, hi in zip(bins[:-1], bins[1:]):
            m = (pe >= lo) & (pe < hi)
            rel.append({"bin": [lo, min(hi, 1.0)], "n": int(m.sum()), "mean_pred": float(pe[m].mean()) if m.any() else None,
                        "rate": float(hit[m].mean()) if m.any() else None})
        out["reliability"] = rel
    return out


def ceiling(rows, sample, weeks, rng):
    sel = [r for r in rows if r["week"] in weeks and r["proj"] >= REL_MIN and r["played"]]
    real = _ceiling_stats([(r["pos"], r["y"], r["x"], r["proj"]) for r in sel])
    # the null: B synthetic seasons from the engine itself, one world per game
    games = sorted({r["g"] for r in sel})
    by_g = collections.defaultdict(list)
    for r in sel:
        by_g[r["g"]].append(r)
    K = sample[0]["pts"].shape[1]
    nulls = []
    for _ in range(NULL_B):
        js = {g: int(rng.integers(0, K)) for g in games}
        items = [(r["pos"], float(r["x"][js[r["g"]]]), r["x"], r["proj"]) for g in games for r in by_g[g]]
        nulls.append(_ceiling_stats(items))

    def spread(get):
        v = [get(n) for n in nulls]
        v = [x for x in v if x is not None]
        return {"mean": float(np.mean(v)), "lo": float(np.quantile(v, 0.025)), "hi": float(np.quantile(v, 0.975))} if v else None
    null = {"share_pe_T_ge_10": {pos: spread(lambda n, p=pos: (n["share_pe_T_ge_10"] or {}).get(p)) for pos in POS},
            "share_pe_own_ge_10": {pos: spread(lambda n, p=pos: (n["share_pe_own_ge_10"] or {}).get(p)) for pos in POS},
            "n": {pos: spread(lambda n, p=pos: (n["n"] or {}).get(p)) for pos in POS},
            "pooled_share": spread(lambda n: (n.get("pooled") or {}).get("share_pe_T_ge_10")),
            "pooled_n": spread(lambda n: (n.get("pooled") or {}).get("n"))}
    # which side of its null each real figure sits on (share of null draws at or below the real value)
    pos_rank = {}
    for pos in POS:
        rv = (real["share_pe_T_ge_10"] or {}).get(pos)
        vs = [(n["share_pe_T_ge_10"] or {}).get(pos) for n in nulls]
        vs = [v for v in vs if v is not None]
        if rv is not None and vs:
            pos_rank[pos] = float(np.mean([v <= rv for v in vs]))
    return {"weeks": [min(weeks), max(weeks)], "n_player_games": len(sel), "real": real, "null": null, "null_rank_share_pe_T": pos_rank,
            "null_B": NULL_B}


# ---- teams ------------------------------------------------------------------------------------------------------
def teams(res, arm, rows, weeks, rng):
    pit, mean_sim, mean_real = [], [], []
    cons = collections.defaultdict(list)
    sums = []
    for r in res:
        if r["week"] not in weeks:
            continue
        m = r["models"].get(arm)
        if not m or not r.get("real_team_pts"):
            continue
        for t, real in zip((r["home"], r["away"]), r["real_team_pts"]):
            x = np.asarray(m["team_box"][t]["pts"], dtype=np.float64)
            K = len(x)
            lo, hi = int((x < real).sum()), int((x <= real).sum())
            pit.append((lo + rng.random() * (hi - lo)) / K)
            mean_sim.append(float(x.mean())); mean_real.append(float(real))
            d = m["dealt"]
            bx = m["team_box"][t]
            for c, bk in (("pass_yd", "pass_yds"), ("pass_td", "td_pass"), ("rush_yd", "rush_yds"), ("rush_td", "td_rush"),
                          ("rec_yd", "pass_yds"), ("rec_td", "td_pass"), ("pass_att", "pass_att"), ("rec_tgt", "pass_att")):
                if (t, c) in d and bk in bx:
                    cons[c].append((float(np.mean(d[(t, c)])), float(np.mean(bx[bk]))))
            # sum of the modeled players' DK points per world against the team's points
            idx = [i for i, p in enumerate(r["players"]) if p["team"] == t and not p.get("actual_only")]
            sp = np.asarray(m["pts"])[idx].sum(axis=0).astype(np.float64)
            sums.append({"g": r["key"], "t": t, "sim_sum": sp, "team_pts": x, "real_team": float(real), "idx": idx})
    pit = np.asarray(pit)
    out = {"n_team_games": int(len(pit)), "mean_sim_pts": float(np.mean(mean_sim)), "mean_real_pts": float(np.mean(mean_real)),
           "pts_coverage": {f"le_{int(p * 100)}": float((pit <= p).mean()) for p in (0.1, 0.25, 0.5, 0.75, 0.9)},
           "pit_hist": [round(float(h), 3) for h in np.histogram(pit, bins=10, range=(0, 1))[0] / max(1, len(pit))]}
    out["conservation"] = {c: {"dealt_mean": round(float(np.mean([a for a, _b in v])), 3), "team_box_mean": round(float(np.mean([b for _a, b in v])), 3),
                               "dealt_share": round(float(np.mean([a / b for a, b in v if b > 0])), 4)} for c, v in cons.items()}
    # the within-game relation of the modeled players' points to the team's points: slope of sum on team points,
    # across worlds (sim), averaged over team-games, against the same slope across the real team-games' deviations
    sl = []
    for s in sums:
        v = np.var(s["team_pts"])
        if v > 0:
            sl.append(float(np.cov(s["sim_sum"], s["team_pts"])[0, 1] / v))
    out["sim_slope_sum_on_team_pts"] = float(np.mean(sl)) if sl else None
    return out


def real_sum_relation(res, arm, rows, weeks):
    """Real team-games: modeled players' real DK points summed, against the team's real points; deviations from the
    engine's own means (so the regression is on surprise, not on level)."""
    by = collections.defaultdict(float)
    for r in rows:
        if r["week"] in weeks and r["played"]:
            by[(r["key"], r["team"])] += r["y"]
    xs, ys, ms, ps = [], [], [], []
    for r in res:
        if r["week"] not in weeks:
            continue
        m = r["models"].get(arm)
        if not m or not r.get("real_team_pts"):
            continue
        for t, real in zip((r["home"], r["away"]), r["real_team_pts"]):
            idx = [i for i, p in enumerate(r["players"]) if p["team"] == t and not p.get("actual_only")]
            sm = float(np.asarray(m["pts"])[idx].sum(axis=0).mean())
            tm = float(np.mean(m["team_box"][t]["pts"]))
            if (r["key"], t) in by:
                xs.append(real - tm); ys.append(by[(r["key"], t)] - sm); ms.append(sm); ps.append(by[(r["key"], t)])
    xs, ys = np.asarray(xs), np.asarray(ys)
    slope = float((xs * ys).sum() / (xs * xs).sum()) if len(xs) else None
    return {"n": int(len(xs)), "slope_real_surprise": slope, "corr_real_surprise": float(np.corrcoef(xs, ys)[0, 1]) if len(xs) > 2 else None,
            "mean_sim_sum": float(np.mean(ms)) if ms else None, "mean_real_sum": float(np.mean(ps)) if ps else None}


def mean_bias(rows, weeks, rng):
    """Engine mean minus real points (lineup-relevant, played), by role and by position, with a game-cluster
    bootstrap SE, and the engine's mean against Sleeper's projection (the engine is not pinned to it)."""
    out = {}
    for label, key in (("role", "role"), ("pos", "pos")):
        groups = collections.defaultdict(list)
        for r in rows:
            if r["week"] in weeks and r["played"] and r["proj"] >= REL_MIN and r[key]:
                groups[r[key]].append(r)
        for name, rr in sorted(groups.items()):
            if len(rr) < 15:
                continue
            d = np.asarray([float(r["x"].mean()) - r["y"] for r in rr])
            gs = np.asarray([r["g"] for r in rr])
            ug = np.unique(gs)
            per = {g: d[gs == g] for g in ug}
            boots = []
            for _ in range(BOOT):
                pick = rng.integers(0, len(ug), len(ug))
                boots.append(float(np.concatenate([per[ug[k]] for k in pick]).mean()))
            out[f"{label} {name}"] = {"n": len(rr), "sim_minus_real": float(d.mean()), "se": float(np.std(boots)),
                                       "sim_minus_sleeper": float(np.mean([float(r["x"].mean()) - r["proj"] for r in rr])),
                                       "real_minus_sleeper": float(np.mean([r["y"] - r["proj"] for r in rr]))}
    return out


def correlations(res, arm, weeks):
    sub = [r for r in res if r["week"] in weeks]
    sc = E.score(sub, [arm])
    keep = ("pair QB1/WR1", "pair QB1/WR2", "pair QB1/WR3", "pair QB1/TE1", "pair QB1/RB1", "pair QB1/RB2", "pair WR1/WR2",
            "pair WR1/TE1", "pair RB1/WR1", "pair QB1/opp QB1", "pair QB1/opp WR1", "pair QB1/opp RB1", "pair WR1/opp WR1",
            "pair RB1/opp RB1")
    rows = [r for r in sc["pairs"] if r["moment"] in keep or r["moment"].startswith("pair QB1/")]
    return {"n_games": sc.get("n_games"), "pairs": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()} for r in rows],
            "pair_rmse": sc["pair_rmse"], "opp_pair_rmse": sc["opp_pair_rmse"],
            "calibration_by_role": {m: {k: (v if not isinstance(v, float) else round(v, 4)) for k, v in
                                        {"crps_mean": (sc["calibration"][m] or {}).get("crps_mean"), "pit_ks": (sc["calibration"][m] or {}).get("pit_ks")}.items()}
                                    for m in sc["calibration"]},
            "means": sc.get("means")}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("replay")
    ap.add_argument("extra_table")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res, meta, arm, sample, obs, by_key = load(a.replay, a.extra_table)
    rng = np.random.default_rng(20261202)
    rows = table(sample, obs, rng)
    out = {"meta": {k: meta[k] for k in ("season", "fit_seasons", "k", "arm", "weeks", "seconds", "base_seed")}
           | {"games": len(res), "player_games": len(rows), "engine_sources_sha": meta["engine_sources_sha"]}}
    for name, wk in (("primary", PRIMARY), ("secondary", SECONDARY)):
        wk = [w for w in wk if any(r["week"] == w for r in res)]
        if not wk:
            continue
        out[name] = {"coverage": coverage_tables(rows, rng, set(wk)), "ceiling": ceiling(rows, sample, set(wk), rng),
                     "teams": teams(res, arm, rows, set(wk), rng), "real_sum_relation": real_sum_relation(res, arm, rows, set(wk)),
                     "correlations": correlations(res, arm, set(wk)), "mean_bias": mean_bias(rows, set(wk), rng)}
        print(f"[analyze] {name} done", flush=True)
    allw = set(w for w in range(2, 13) if any(r["week"] == w for r in res))
    out["all_weeks"] = {"coverage": coverage_tables(rows, rng, allw), "mean_bias": mean_bias(rows, allw, rng)}
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1, default=float)
    print("[analyze] wrote", a.out)


if __name__ == "__main__":
    main(sys.argv[1:])
