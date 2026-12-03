"""UFC deep dive, step 4: the fight simulator against what happened.

Method, round and DraftKings points have never been scored against results
(ufc_331_receipt.md section 5). This replays every modelled bout in
bouts.json through PRODUCTION's ufc_sim.simulate_bout (point-in-time ratings,
career rolled back for durability AND finish rate, bio as of the bout) and
compares with ESPN's realised result and box score. Deterministic: the seed of
each bout is crc32 of its ids and date; n = 4,000 fights a bout.

DEFINITIONS

  method           ufc_data._method of ESPN's result name: "sub" if it contains
                   "sub", "ko" if it contains "ko"/"tko"/"knockout", else "dec"
                   (so a DQ, a technical decision and a doctor stoppage named
                   without "tko" all read "dec" -- counted in `result_names`).
  finish           method in (ko, sub). The sim's P(finish) is method.ko + method.sub.
  ends before N    the Kalshi KXUFCROUNDS rung as ufc_combo reads it: sample end
                   round < N, a decision coded as the scheduled last round.
                   Realised: a finish in round r is YES for every N > r.
  base rate        the constant forecast = the previous calendar year's realised
                   rate for the same scheduled length (3 or 5 rounds). The
                   "skill" column is base log loss minus sim log loss (positive
                   = the sim beats a constant), SE clustered by card.
  DK points        dk_scoring.UFC as the sim scores it: 0.2 x every strike
                   landed + 0.2 more x significant strikes + 5 x takedowns
                   + 10 x knockdowns + 0.03 x control seconds + 5 x reversals
                   + the win bonus (round of the finish, or 30 for a decision)
                   + 25 for a win inside 60 s of round 1. Realised from ESPN's
                   box (TSL, SSL, TDL, KD, TIC, RV). Until 2026-12-03 both
                   sides scored significant strikes alone (0.2 each) -- the
                   total-strike term was missing from DraftKings' table as the
                   repo held it (section H of the report).
  non-sig rate     a fighter's non-significant strikes a minute (TSL - SSL),
                   POINT-IN-TIME: his last 8 bouts in this table strictly
                   before the bout, shrunk by ufc_data._K toward ufc_data's
                   measured league 1.59 (production reads his last 8 ESPN
                   bouts, pre-2024 included; this table starts in 2024, so an
                   early-2024 fighter here is shrunk harder than live).
  coverage         share of realised DK points under the sim's 10th percentile
                   (`floor`), inside 10-90, and over the 90th (`ceil`); a
                   calibrated simulator gives 10 / 80 / 10.
  components       the sim's mean per fighter-bout of each scored event, from a
                   line-for-line copy of simulate_bout's loop that this script
                   first checks against production draw for draw (same seed ->
                   identical DK arrays), beside the realised mean.
"""
import math
import random
import zlib

import ufc_dd_common as C
import ufc_dd_backtest as BT

racing, ufc_data, ufc_backtest, ufc_sim = C.install()
N = 4000


def components(a, b, rounds, n, seed):
    """simulate_bout's loop, copied, returning per-fighter event means as well.
    Pinned to production by `check_copy` (identical DK samples on one seed)."""
    S = ufc_sim
    rng = random.Random(seed)
    rng_ns = random.Random(None if seed is None else f"{seed}:ns")
    rng_rv = random.Random(None if seed is None else f"{seed}:rv")
    pa = S.win_prob(a, b)
    ft_a = (a["finish_rate"] + a["kd_p15"] * 0.4) * (1.3 - b["durability"])
    ft_b = (b["finish_rate"] + b["kd_p15"] * 0.4) * (1.3 - a["durability"])
    p_finish = max(0.15, min(0.8, (ft_a + ft_b) * 0.7))
    dk = {a["id"]: [], b["id"]: []}
    comp = {a["id"]: [0.0] * 7, b["id"]: [0.0] * 7}      # ss td kd ctrl adv bonus ns
    # the LOSER's points by how the simulated fight ended (an outside review, 2026-12-03): fights, then sums of
    # points, significant strikes, other strikes, takedowns, control seconds, knockdowns
    by_end = {}
    mins = 0.0
    for _ in range(n):
        lose_row = None
        win = a if rng.random() < pa else b
        finish = rng.random() < p_finish
        if finish:
            ft_w = ft_a if win is a else ft_b
            lam = max(0.45, 0.90 - 0.55 * min(1.2, ft_w))
            rd = 1 + S._pois(lam, rng)
        else:
            rd = rounds
        if finish and rd > rounds:
            finish = False
        if finish:
            ko_share = win["kd_p15"] * 4 + win["ss_pm"] * 0.05
            sub_share = win["td_p15"] * 0.6 + 0.3
            method = "ko" if rng.random() < ko_share / (ko_share + sub_share) else "sub"
            end_min = (rd - 1) * 5 + rng.uniform(0.5, 5.0)
        else:
            method = "dec"
            rd = rounds
            end_min = rounds * 5.0
        mins += end_min
        for f, o in ((a, b), (b, a)):
            ss = S._pois(S._landed_pm(f, o) * end_min, rng)
            td = S._pois(S._td_pm(f, o) * end_min, rng)
            if finish and f is win and method == "ko":
                kd = 1 + S._pois(0.3, rng)
            else:
                kd = S._pois(f["kd_p15"] / 15.0 * end_min, rng)
            ctrl = sum(rng.uniform(30, 110) for _ in range(td))
            ctrl = min(ctrl, end_min * 60 * 0.7)
            S._pois(0.6 * td, rng)                 # production draws and discards the old advances
            adv = S._pois(S._RV_PM * end_min, rng_rv)
            ns = S._pois(S._ns_pm(f) * end_min, rng_ns)
            pts = (S._SS_PTS * ss + S._NS_PTS * ns + S._TD_PTS * td + S._KD_PTS * kd + S._CTRL_PTS * ctrl
                   + S._ADV_PTS * adv)
            bonus = 0.0
            if f is win:
                bonus = S._WIN_PTS[rd] if (finish and method != "dec") else S._DEC_PTS
                if finish and end_min <= 1.0:
                    bonus += S._QUICK_PTS
            pts += bonus
            dk[f["id"]].append(pts)
            if f is not win:
                lose_row = (pts, ss, ns, td, ctrl, kd)
            c = comp[f["id"]]
            for i, v in enumerate((ss, td, kd, ctrl, adv, bonus, ns)):
                c[i] += v
        end = ending(finish and method != "dec", rd, rounds)
        t = by_end.setdefault(end, [0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        t[0] += 1
        for i, v in enumerate(lose_row):
            t[1 + i] += v
    components.last_by_end = by_end
    return dk, {k: [x / n for x in v] for k, v in comp.items()}, mins / n


def ending(finished, rd, rounds):
    """The review's three rows (and the rest): a first-round finish, a three- or five-round decision, a later finish."""
    if finished:
        return "r1_finish" if int(rd) == 1 else "later_finish"
    return f"dec_{int(rounds)}rd"


def check_copy():
    a = dict(ufc_data._default("A", "A", 5), ss_pm=5.1, kd_p15=0.5, td_p15=2.2, finish_rate=0.6, durability=0.7,
             record_w=3, record_l=2)
    b = dict(ufc_data._default("B", "B", 5), ss_pm=3.2, str_def=0.6, td_def=0.5, record_w=2, record_l=3)
    orig = ufc_data.career_profile
    ufc_data.career_profile = lambda fid: None
    try:
        res = ufc_sim.simulate_bout(a, b, rounds=5, n=2000, seed=7)
    finally:
        ufc_data.career_profile = orig
    dk, _c, _m = components(a, b, 5, 2000, 7)
    mine = round(sum(dk["A"]) / 2000, 1), round(sum(dk["B"]) / 2000, 1)
    assert mine == (res["a"]["proj"], res["b"]["proj"]), (mine, res["a"]["proj"], res["b"]["proj"])
    assert [round(dk["A"][i], 1) for i in range(0, 2000, 2)] == res["a"]["dk_arr"]
    return True


def real_dk(box, cols, won, method, period, clock, rounds):
    v = dict(zip(cols, box))
    # DraftKings: 0.2 every strike landed (TSL counts the significant ones too) + 0.2 more a significant one
    pts = 0.2 * v["TSL"] + 0.2 * v["SSL"] + 5 * v["TDL"] + 10 * v["KD"] + 0.03 * v["TIC"] + 5 * v["RV"]
    bonus = 0.0
    if won:
        if method in ("ko", "sub"):
            bonus = ufc_sim._WIN_PTS.get(int(period or rounds), 40)
            try:
                m, s = str(clock).split(":")
                if int(period or 0) == 1 and int(m) * 60 + int(s) <= 60:
                    bonus += ufc_sim._QUICK_PTS
            except ValueError:
                pass
        else:
            bonus = ufc_sim._DEC_PTS
    return pts + bonus, bonus


def ll(p, y):
    p = min(0.999, max(0.001, p))
    return -math.log(p if y else 1 - p)


def main():
    assert check_copy()
    d = C.load("bouts.json")
    cols = d["box_cols"]
    table, bios = d["bouts"], d["bios"]
    at = BT.career_asof(table)
    # each fighter's non-significant strikes a minute from his bouts BEFORE this one (see `non-sig rate`)
    ns_hist, ns_asof = {}, {}
    for r in sorted(table, key=lambda r: (r["date"], r.get("comp") or "")):
        if not (r.get("box_a") and r.get("box_b")):
            continue
        mins = ufc_data._minutes(r.get("period"), r.get("clock"), int(r.get("rounds") or 3))
        for tag, fid in (("a", r["a"]), ("b", r["b"])):
            h = [x for x in ns_hist.get(fid, []) if x[0] < r["date"]][-8:]
            if h and sum(m for _d, _n, m in h) > 0:
                obs = sum(n_ for _d, n_, _m in h) / sum(m for _d, _n, m in h)
                ns_asof[(r["comp"], fid)] = round(ufc_data._shrink(obs, ufc_data._LG["ns_pm"], len(h)), 2)
            else:
                ns_asof[(r["comp"], fid)] = ufc_data._LG["ns_pm"]
        for tag, fid in (("a", r["a"]), ("b", r["b"])):
            v = dict(zip(cols, r["box_" + tag]))
            if mins and mins > 0:
                ns_hist.setdefault(fid, []).append((r["date"], max(0, v["TSL"] - v["SSL"]), mins))
    orig = ufc_data.career_profile
    ufc_data.career_profile = lambda fid: None            # offline: simulate_bout's fighter_out reads f["career"] only
    recs, names = [], {}
    for r in table:
        if r.get("p_prod") is None or not r.get("box_a") or not r.get("box_b") or r.get("method") is None:
            continue
        names[r.get("result")] = names.get(r.get("result"), 0) + 1
        pit = []
        for fid, rt in ((r["a"], r["ra"]), (r["b"], r["rb"])):
            x = dict(rt, id=fid, name=fid)
            car = rt.get("career")
            c = at(fid, r["date"], car)
            if c is not None:
                n = c[0] + c[1]
                x["durability"] = round(ufc_data._shrink((1 - c[2] / n) if n else 0.75, 0.75, n), 3)
                # the finish rate is career-based too (today's KO + submission wins over
                # today's fights), so the bout being simulated is inside it: rolled back
                x["finish_rate"] = round(ufc_data._shrink((c[3] / n) if n else 0.45, 0.45, n), 3)
            x["career"] = None
            x["ns_pm"] = ns_asof.get((r["comp"], fid), ufc_data._LG["ns_pm"])
            pit.append(x)
        BT.apply_bio_asof(pit[0], pit[1], bios, r["date"])
        rounds = int(r.get("rounds") or 3)
        seed = zlib.crc32(f"{r['a']}|{r['b']}|{r['date']}".encode())
        res = ufc_sim.simulate_bout(pit[0], pit[1], rounds=rounds, n=N, seed=seed)
        dk, comp, mean_min = components(pit[0], pit[1], rounds, N, seed)
        sim_end = components.last_by_end
        end_rd = res["samples"]["end_rd"]
        ns = len(end_rd)
        fin = r["method"] in ("ko", "sub")
        per = int(r.get("period") or rounds)
        rec = {"date": r["date"], "year": int(r["date"][:4]), "rounds": rounds,
               "p_fin": (res["method"]["ko"] + res["method"]["sub"]) / 100.0, "fin": 1 if fin else 0,
               "p_ko": res["method"]["ko"] / 100.0, "ko": 1 if r["method"] == "ko" else 0,
               "p_sub": res["method"]["sub"] / 100.0, "sub": 1 if r["method"] == "sub" else 0,
               "rungs": {N_: (sum(1 for v in end_rd if v < N_) / ns, 1 if (fin and per < N_) else 0)
                         for N_ in range(2, rounds + 1)},
               "r1": 1 if (fin and per == 1) else 0, "mean_min": mean_min,
               "real_min": ufc_data._minutes(r.get("period"), r.get("clock"), rounds), "f": [],
               "sim_end": sim_end, "real_end": ending(fin, per, rounds)}
        for tag, f, won in (("a", pit[0], r["y"] == 1), ("b", pit[1], r["y"] == 0)):
            real, bonus = real_dk(r["box_" + tag], cols, won, r["method"], r.get("period"), r.get("clock"), rounds)
            o = res[tag]
            wn = [v for v, w_ in zip(o["dk_arr"], o["won_arr"]) if w_]
            ls = [v for v, w_ in zip(o["dk_arr"], o["won_arr"]) if not w_]
            pm = None
            if r.get("mkt_a") is not None and wn and ls:
                pm = r["mkt_a"] if tag == "a" else 1 - r["mkt_a"]
            v = dict(zip(cols, r["box_" + tag]))
            rec["f"].append({"real": real, "proj": o["proj"], "floor": o["floor"], "ceil": o["ceil"],
                             "median": o["median"], "won": 1 if won else 0, "p_win": o["win_pct"] / 100.0,
                             "sim": comp[f["id"]], "box": [v["SSL"], v["TDL"], v["KD"], v["TIC"], v["RV"], bonus,
                                                           max(0, v["TSL"] - v["SSL"])],
                             "tsl": v["TSL"], "adv": v["AD"], "fights": f.get("fights", 0),
                             "win_mean": sum(wn) / len(wn) if wn else None, "loss_mean": sum(ls) / len(ls) if ls else None,
                             "p_mkt": pm,
                             "proj_mkt": (pm * sum(wn) / len(wn) + (1 - pm) * sum(ls) / len(ls)) if pm is not None else None})
        recs.append(rec)
    ufc_data.career_profile = orig

    out = {"n_bouts": len(recs), "sims_per_bout": N, "result_names": dict(sorted(names.items(), key=lambda kv: -kv[1]))}
    years = sorted({x["year"] for x in recs})
    # realised base rates per year and scheduled length
    base = {}
    for y in years:
        for rd in (3, 5):
            S = [x for x in recs if x["year"] == y and x["rounds"] == rd]
            if S:
                base[(y, rd)] = {"n": len(S), "fin": sum(x["fin"] for x in S) / len(S),
                                 "ko": sum(x["ko"] for x in S) / len(S), "sub": sum(x["sub"] for x in S) / len(S),
                                 "r1": sum(x["r1"] for x in S) / len(S),
                                 **{f"lt{N_}": sum(x["rungs"][N_][1] for x in S) / len(S) for N_ in range(2, rd + 1)}}
    out["realised_rates"] = {f"{y}:{rd}rd": {k: (round(v, 3) if k != "n" else v) for k, v in b.items()}
                             for (y, rd), b in base.items()}
    def summarise(S, tag):
        o = {"n": len(S)}
        for key, yk, bk in (("p_fin", "fin", "fin"), ("p_ko", "ko", "ko"), ("p_sub", "sub", "sub")):
            rows, mp, my = [], 0.0, 0.0
            for x in S:
                b = base.get((x["year"] - 1, x["rounds"]))
                mp += x[key]
                my += x[yk]
                if b:
                    rows.append((x["date"], ll(b[bk], x[yk]) - ll(x[key], x[yk])))
            m, se, n, G = BT.cluster_se(rows)
            o[yk] = {"sim_mean": round(mp / len(S), 3), "real": round(my / len(S), 3),
                     "skill_vs_base": round(m, 4) if m is not None else None,
                     "se": round(se, 4) if se else None, "n_scored": n,
                     "slope": BT.slope([{"p": x[key], "y": x[yk]} for x in S], "p")}
        for N_ in (2, 3, 4, 5):
            R = [x for x in S if N_ in x["rungs"]]
            if len(R) < 20:
                continue
            rows = []
            for x in R:
                b = base.get((x["year"] - 1, x["rounds"]))
                if b:
                    rows.append((x["date"], ll(b[f"lt{N_}"], x["rungs"][N_][1]) - ll(x["rungs"][N_][0], x["rungs"][N_][1])))
            m, se, n, G = BT.cluster_se(rows)
            o[f"ends_before_{N_}"] = {"n": len(R), "sim_mean": round(sum(x["rungs"][N_][0] for x in R) / len(R), 3),
                                      "real": round(sum(x["rungs"][N_][1] for x in R) / len(R), 3),
                                      "skill_vs_base": round(m, 4) if m is not None else None,
                                      "se": round(se, 4) if se else None, "n_scored": n}
        o["minutes"] = {"sim": round(sum(x["mean_min"] for x in S) / len(S), 2),
                        "real": round(sum(x["real_min"] for x in S) / len(S), 2)}
        F = [(x["date"], f) for x in S for f in x["f"]]
        nf = len(F)
        lab = ("sig_strikes", "takedowns", "knockdowns", "control_s", "reversals", "win_bonus", "nonsig_strikes")
        o["dk"] = {"n_fighters": nf,
                   "proj_mean": round(sum(f["proj"] for _d, f in F) / nf, 2),
                   "real_mean": round(sum(f["real"] for _d, f in F) / nf, 2),
                   "mae_proj": round(sum(abs(f["real"] - f["proj"]) for _d, f in F) / nf, 2),
                   "mae_median": round(sum(abs(f["real"] - f["median"]) for _d, f in F) / nf, 2),
                   "under_floor": round(sum(1 for _d, f in F if f["real"] < f["floor"]) / nf, 3),
                   "inside": round(sum(1 for _d, f in F if f["floor"] <= f["real"] <= f["ceil"]) / nf, 3),
                   "over_ceil": round(sum(1 for _d, f in F if f["real"] > f["ceil"]) / nf, 3),
                   "components_sim_vs_real": {l: [round(sum(f["sim"][i] for _d, f in F) / nf, 2),
                                                  round(sum(f["box"][i] for _d, f in F) / nf, 2)]
                                              for i, l in enumerate(lab)},
                   "sim_advances_vs_real_advances": [round(sum(f["sim"][4] for _d, f in F) / nf, 2),
                                                     round(sum(f["adv"] for _d, f in F) / nf, 2)],
                   "total_strikes_real_mean": round(sum(f["tsl"] for _d, f in F) / nf, 2)}
        m, se, n, G = BT.cluster_se([(d_, f["real"] - f["proj"]) for d_, f in F])
        o["dk"]["bias_real_minus_proj"] = [round(m, 2), round(se, 2)]
        for name, sel in (("winners", lambda f: f["won"]), ("losers", lambda f: not f["won"])):
            G_ = [f for _d, f in F if sel(f)]
            o["dk"][name] = {"n": len(G_), "real_mean": round(sum(f["real"] for f in G_) / len(G_), 2),
                             "real_p10": sorted(f["real"] for f in G_)[len(G_) // 10],
                             "real_p90": sorted(f["real"] for f in G_)[9 * len(G_) // 10]}
        # correlation of projection with result, and of a market-only baseline (P(win) alone)
        def corr(xs, ys):
            n_ = len(xs); mx = sum(xs) / n_; my_ = sum(ys) / n_
            sxy = sum((a - mx) * (b - my_) for a, b in zip(xs, ys))
            return sxy / math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my_) ** 2 for b in ys))
        o["dk"]["corr_proj_real"] = round(corr([f["proj"] for _d, f in F], [f["real"] for _d, f in F]), 3)
        o["dk"]["corr_pwin_real"] = round(corr([f["p_win"] for _d, f in F], [f["real"] for _d, f in F]), 3)
        W = [f for _d, f in F if f["won"] and f["win_mean"] is not None]
        L = [f for _d, f in F if not f["won"] and f["loss_mean"] is not None]
        o["dk"]["given_win_sim_vs_real"] = [round(sum(f["win_mean"] for f in W) / len(W), 2), round(sum(f["real"] for f in W) / len(W), 2)]
        o["dk"]["given_loss_sim_vs_real"] = [round(sum(f["loss_mean"] for f in L) / len(L), 2), round(sum(f["real"] for f in L) / len(L), 2)]
        # the losing fighter by how the fight ENDED, real against simulated (the review's three rows): how often
        # each ending happens, and the loser's points and their parts inside it -- the first says whether the
        # sim's durations are right, the second whether its stat lines are
        lbe = {}
        for end in ("r1_finish", "later_finish", "dec_3rd", "dec_5rd"):
            R_ = [x for x in S if x["real_end"] == end]
            losers = [f for x in R_ for f in x["f"] if not f["won"]]
            sim_n = sum(x["sim_end"].get(end, [0])[0] for x in S)
            sim_tot = sum(sum(t[0] for t in x["sim_end"].values()) for x in S)
            sums = [sum(x["sim_end"].get(end, [0] * 7)[i] for x in S) for i in range(7)]
            sched = [x for x in S if (end != "dec_5rd" or x["rounds"] == 5) and (end != "dec_3rd" or x["rounds"] == 3)]
            sim_sched = sum(x["sim_end"].get(end, [0])[0] for x in sched)
            sim_sched_tot = sum(sum(t[0] for t in x["sim_end"].values()) for x in sched)
            lbe[end] = {
                "real_fights": len(R_),
                "real_share_of_eligible": round(len(R_) / len(sched), 3) if sched else None,
                "sim_share_of_eligible": round(sim_sched / sim_sched_tot, 3) if sim_sched_tot else None,
                "real_loser_mean": round(sum(f["real"] for f in losers) / len(losers), 2) if losers else None,
                "sim_loser_mean": round(sums[1] / sim_n, 2) if sim_n else None,
                "real_loser_parts": ({"sig_strikes": round(sum(f["box"][0] for f in losers) / len(losers), 1),
                                      "other_strikes": round(sum(f["tsl"] - f["box"][0] for f in losers) / len(losers), 1),
                                      "takedowns": round(sum(f["box"][1] for f in losers) / len(losers), 2),
                                      "control_s": round(sum(f["box"][3] for f in losers) / len(losers), 1),
                                      "knockdowns": round(sum(f["box"][2] for f in losers) / len(losers), 2)}
                                     if losers else None),
                "sim_loser_parts": ({"sig_strikes": round(sums[2] / sim_n, 1), "other_strikes": round(sums[3] / sim_n, 1),
                                     "takedowns": round(sums[4] / sim_n, 2), "control_s": round(sums[5] / sim_n, 1),
                                     "knockdowns": round(sums[6] / sim_n, 2)} if sim_n else None),
                "sim_fights": sim_n, "sim_total": sim_tot}
        o["dk"]["loser_by_ending"] = lbe
        P = [f for _d, f in F if f["proj_mkt"] is not None]
        if len(P) > 50:
            # the sim's two branches reweighted to the BOOK's win probability: what the DFS
            # builder's reblend does at a model weight near 0
            o["dk"]["priced"] = {"n": len(P),
                                 "corr_raw_proj": round(corr([f["proj"] for f in P], [f["real"] for f in P]), 3),
                                 "corr_book_reweighted": round(corr([f["proj_mkt"] for f in P], [f["real"] for f in P]), 3),
                                 "corr_book_p_alone": round(corr([f["p_mkt"] for f in P], [f["real"] for f in P]), 3),
                                 "mae_raw_proj": round(sum(abs(f["real"] - f["proj"]) for f in P) / len(P), 2),
                                 "mae_book_reweighted": round(sum(abs(f["real"] - f["proj_mkt"]) for f in P) / len(P), 2),
                                 "bias_book_reweighted": round(sum(f["real"] - f["proj_mkt"] for f in P) / len(P), 2)}
        return o
    for y in years + ["all"]:
        S = [x for x in recs if y == "all" or x["year"] == y]
        out[str(y)] = summarise(S, y)
    C.save("simcheck.json", out)
    import json
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
