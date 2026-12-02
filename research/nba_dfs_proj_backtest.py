"""The NBA DFS projection engine's fit and walk-forward backtest (RESEARCH ONLY;
research/reports/nba_dfs_proj.md).

  python3 research/nba_dfs_proj_backtest.py rows <store dir> <work dir> <season>   # 2024, 2025, 2026
  python3 research/nba_dfs_proj_backtest.py fit  <work dir>                          # 2024-25 rows only
  python3 research/nba_dfs_proj_backtest.py eval <work dir> <season> [n_worlds]      # refuses an unregistered rule
  python3 research/nba_dfs_proj_backtest.py report <work dir>

<store dir> holds the cut seasons (nba_matchup_<season>.pkl, research/nba_matchup_build.py).

ROWS. A chronological walk through the SAME nba_matchup_profiles.Book production replays (the season
before and the target season; the engine's expected stats fill the defenses' observed-over-expected,
exactly nba_matchup.replay), each date's games projected BEFORE they enter the book. For every game
side: the box's listed men (dressed: played or a coach's DNP) less those a pre-game report would have
announced (nba_dfs_proj.known_out: injury, illness, rest, not with team, suspension, G League,
personal) are the men who can play; the engine's inputs for each (nba_dfs_proj.engine_inputs, the
production function) with rung 6's context read off who is missing -- an UPPER BOUND, as the engine's
own research rows were (a regular inactive with no report is counted out). Debuts (no snapshot) take
minutes from the debut prior. The baselines are kept beside them, as of the same moment: the
season-to-date DraftKings average (this season's games played, else last season's -- the
reconstruction of DraftKings' AvgPointsPerGame; DraftKings' own figure was never recorded for the NBA),
the last-10 average, last-5 minutes x season FP per minute, the engine's minutes x season FP per
minute, and the engine's own dk_fp (nba_matchup._dk_sf, what nba_matchup.dfs_projections serves).

FIT (2024-25 rows only, chosen before any 2025-26 or 2026-27 row is scored): the play model, the
debut prior, overtime, the threes / rest correlation and the copula (randomized-PIT residuals under the
engine's distribution given ACTUAL minutes; correlations within a player, between teammates and between
opponents, corrected for the discreteness attenuation measured by simulation).

EVAL. The production simulation (nba_dfs_proj.simulate) on each game's recorded inputs, seeded by the
game id, scored against the real box under the pre-registered rule in the report (its hash recorded
below; `eval` refuses another text).
"""
import gzip
import hashlib
import json
import math
import os
import pickle
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")

import nba_dfs_proj as X                  # noqa: E402
import nba_matchup as NM                  # noqa: E402
import nba_matchup_data as D              # noqa: E402
import nba_matchup_profiles as M          # noqa: E402
from research import nba_matchup_walk as W   # noqa: E402

REPORT = os.path.join(ROOT, "research", "reports", "nba_dfs_proj.md")
OUT_DIR = os.path.join(ROOT, "research", "data", "nba_dfs_proj")
FIT_SEASON = 2024
Z_KEEP = 3.0            # a measured correlation enters the copula only at |z| >= 3 (game-clustered SE), else 0
TEST_SEASONS = (2025, 2026)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def _line(r):
    return {"pts": r[D.PI["pts"]], "reb": r[D.PI["oreb"]] + r[D.PI["dreb"]], "ast": r[D.PI["ast"]],
            "tpm": r[D.PI["tpm"]], "stl": r[D.PI["stl"]], "blk": r[D.PI["blk"]], "tov": r[D.PI["tov"]]}


# ---- rows -------------------------------------------------------------------------------------
def rows(store, work, season):
    """Walk the season before and `season`; record every game of `season`."""
    season = int(season)
    P = NM.params()
    entries = W.load_entries(store, (season - 1, season))
    book = M.Book()
    logs = {}
    app = {}            # pid -> last 10 listings (played 0/1), known-outs left out (nba_dfs_proj.appearances)
    fph = {}            # pid -> [(season, day, minutes, fp)] for games played
    recs = []
    t0 = time.time()
    n_dates = 0
    for day, games in W.by_day(entries):
        book.roll(games[0]["season"])
        if games[0]["season"] == season:
            for g in games:
                recs.append(_project_game(book, P, g, day, logs, app, fph, season))
        # the replay's own bookkeeping (nba_matchup.replay.flush), then the date enters the book
        ex = {}
        dn = M._day(day)
        tsn = {}
        chan_cache = {}
        for g in games:
            for s, ab in ((0, g["home"]), (1, g["away"])):
                tsn[(g["id"], s)] = book.team(ab)
        for g in games:
            ex_g = {}
            for pid, r in g["players"].items():
                if not r[D.PI["played"]]:
                    continue
                sn = book.player(pid, day)
                if sn is None:
                    continue
                side = r[D.PI["side"]]
                ex_g[pid] = NM.expected_for(r, sn, P)
                key = (g["id"], side)
                if key not in chan_cache:
                    chan_cache[key] = NM.channel_ratios(tsn[(g["id"], side)], tsn[(g["id"], 1 - side)], P)
                st = {k: (r[D.PI["oreb"]] + r[D.PI["dreb"]] if k == "reb" else r[D.PI[k]]) for k in NM._LOG_STATS}
                logs.setdefault(pid, []).append(
                    (dn, (g["home"], g["away"])[1 - side], r[D.PI["min"]], st, {m: ex_g[pid][m] for m in NM.MARKETS},
                     {m: NM.comp_vector(chan_cache[key], m, P) for m in NM.MARKETS}, g["id"]))
            ex[g["id"]] = ex_g
        book.add_date([dict(g, date=day) for g in games], expected=ex)
        for g in games:
            dnp = g.get("dnp") or {}
            for pid, r in g["players"].items():
                played = r[D.PI["played"]]
                if not played and X.known_out(dnp.get(pid)):
                    continue
                h = app.setdefault(pid, [])
                h.append(1 if played else 0)
                if len(h) > 10:
                    del h[0]
                if played:
                    fph.setdefault(pid, []).append((g["season"], day, r[D.PI["min"]], X.dk_score(_line(r))))
        n_dates += 1
        if n_dates % 50 == 0:
            log(f"[rows {season}] {day}: {len(recs)} games recorded, {time.time() - t0:.0f}s")
    path = os.path.join(work, f"rows_{season}.pkl.gz")
    with gzip.open(path, "wb") as fh:
        pickle.dump(recs, fh, protocol=pickle.HIGHEST_PROTOCOL)
    log(f"[rows {season}] {len(recs)} games, {sum(len(s['men']) for g in recs for s in g['sides'])} men -> {path}")


def _baselines(fph_p, season):
    """The as-of baselines from his earlier games played."""
    cur = [x for x in fph_p if x[0] == season]
    prev = [x for x in fph_p if x[0] == season - 1]
    src = cur or prev
    out = {"avg": None, "last10": None, "fpm": None, "min5": None, "g_cur": len(cur)}
    if src:
        out["avg"] = sum(x[3] for x in src) / len(src)
        mins = sum(x[2] for x in src)
        out["fpm"] = sum(x[3] for x in src) / mins if mins > 0 else None
    if fph_p:
        last = fph_p[-10:]
        out["last10"] = sum(x[3] for x in last) / len(last)
        last5 = fph_p[-5:]
        out["min5"] = sum(x[2] for x in last5) / len(last5)
    return out


def _project_game(book, P, g, day, logs, app, fph, season):
    sides = []
    for s, team in ((0, g["home"]), (1, g["away"])):
        opp = (g["home"], g["away"])[1 - s]
        dnp = g.get("dnp") or {}
        listed = {pid: r for pid, r in g["players"].items() if r[D.PI["side"]] == s}
        avail = {pid for pid, r in listed.items() if r[D.PI["played"]] or not X.known_out(dnp.get(pid))}
        ctx = NM.team_context(book, team, day, lambda pid, a=avail: pid not in a, P, book.team(team))
        men = []
        for pid in sorted(avail, key=str):
            r = listed[pid]
            sn = book.player(pid, day)
            act = {"played": r[D.PI["played"]], "min": r[D.PI["min"]], "line": _line(r),
                   "starter": r[D.PI["starter"]]}
            act["fp"] = X.dk_score(act["line"]) if act["played"] else 0.0
            if sn is None:
                men.append({"pid": pid, "proj": False, "act": act})
                continue
            inp = X.engine_inputs(P, book, sn, team, opp, s == 0, ctx, logs.get(pid) or [], day)
            feats = X.play_features(app.get(pid), inp["m_hat"], inp["days"], inp["st_e"], inp["missed_last"])
            sf, dk_mean = NM._dk_sf(inp["rate"], inp["m_hat"], inp["nodes"], P, 120)
            q = NM._quantiles(sf, (0.1, 0.25, 0.5, 0.75, 0.9))
            men.append({"pid": pid, "proj": True, "act": act, "feats": feats, "m_hat": inp["m_hat"],
                        "nodes": inp["nodes"], "rate": inp["rate"], "se": inp["se"], "disp": inp["disp"],
                        "st_e": inp["st_e"], "g_hist": inp["g_hist"], "pos": inp["pos"],
                        "engine_dk": {"mean": dk_mean, "q": q}, "base": _baselines(fph.get(pid) or [], season)})
        sides.append({"team": team, "men": men, "n_out_ctx": len(ctx.get("who") or [])})
    return {"gid": g["id"], "day": day, "season": season, "periods": g.get("periods") or 4, "sides": sides}


def load_rows(work, season):
    with gzip.open(os.path.join(work, f"rows_{season}.pkl.gz"), "rb") as fh:
        return pickle.load(fh)


# ---- fit (2024-25 only) ------------------------------------------------------------------------
def _nb_cdf_at(mu, var, y):
    """(P(Y <= y - 1), P(Y <= y)) of the count distribution nba_dfs_proj samples."""
    c = X.count_cdf(mu, var, cap=max(400, int(y) + 2))
    lo = c[y - 1] if y >= 1 and y - 1 < len(c) else (0.0 if y < 1 else 1.0)
    hi = c[y] if y < len(c) else 1.0
    return lo, hi


def _sim_moments(man, m, r_to):
    """(mu, var) of each SIM component at minutes m for one recorded man."""
    rate, disp = man["rate"], man["disp"]
    out = []
    for s in X.SIM:
        if s == "oth":
            mu_o = max(0.05 * rate["pts"], rate["pts"] - 3.0 * rate["tpm"]) * m
            out.append((mu_o, X.oth_var(rate["pts"] * m, rate["tpm"] * m, disp["pts"], disp["tpm"], r_to)))
        else:
            mu = rate[s] * m
            out.append((mu, disp[s][0] * mu + disp[s][1] * mu * mu))
    return out


def _y_sim(line):
    return [line["tpm"], line["pts"] - 3 * line["tpm"], line["reb"], line["ast"], line["stl"], line["blk"], line["tov"]]


def fit(work):
    import numpy as np
    from statistics import NormalDist
    nd = NormalDist()
    recs = load_rows(work, FIT_SEASON)
    log(f"[fit] {len(recs)} games of {FIT_SEASON}")
    # 1. the play model: dressed men with a snapshot, not announced out -> did he enter?
    Xs, ys = [], []
    deb_n = deb_p = 0
    deb_min = []
    for g in recs:
        for sd in g["sides"]:
            for man in sd["men"]:
                if man["proj"]:
                    Xs.append(man["feats"])
                    ys.append(man["act"]["played"])
                else:
                    deb_n += 1
                    deb_p += man["act"]["played"]
                    if man["act"]["played"]:
                        deb_min.append(man["act"]["min"])
    Xa, ya = np.array(Xs, float), np.array(ys, float)
    beta = np.zeros(Xa.shape[1])
    for _ in range(50):
        z = Xa @ beta
        p = 1.0 / (1.0 + np.exp(-z))
        w = p * (1 - p)
        H = Xa.T @ (Xa * w[:, None]) + 1e-6 * np.eye(len(beta))
        step = np.linalg.solve(H, Xa.T @ (ya - p))
        beta += step
        if np.max(np.abs(step)) < 1e-9:
            break
    p = 1.0 / (1.0 + np.exp(-(Xa @ beta)))
    ll = -np.mean(ya * np.log(p) + (1 - ya) * np.log(1 - p))
    base = ya.mean()
    ll0 = -(base * math.log(base) + (1 - base) * math.log(1 - base))
    log(f"[fit] play model: {len(ya)} rows, played {base:.3f}, log loss {ll:.4f} vs constant {ll0:.4f}; beta {beta.round(3)}")
    play = {"beta": [round(float(b), 6) for b in beta], "features": ["const", "recent_play_rate (Laplace)",
            "listings/10", "m_hat/36 (cap 40)", "log1p(days since his last game, cap 60)", "starter EWMA",
            "missed his team's last game"], "n": int(len(ya)), "played_rate": round(float(base), 4),
            "log_loss": round(float(ll), 5), "log_loss_constant": round(float(ll0), 5)}
    debut = {"p_play": round(deb_p / deb_n, 4) if deb_n else 0.4,
             "minutes_if_plays": round(sum(deb_min) / len(deb_min), 2) if deb_min else 8.0, "n": deb_n}
    log(f"[fit] debut prior {debut}")
    # 2. overtime
    per = [g["periods"] for g in recs]
    n_ot = sum(1 for x in per if x >= 5)
    n_ot2 = sum(1 for x in per if x >= 6)
    overtime = {"p_ot": round(n_ot / len(per), 5), "p_more": round(n_ot2 / n_ot, 5) if n_ot else 0.0,
                "games": len(per)}
    log(f"[fit] overtime {overtime}")
    # 3. the threes / rest count correlation (iterated: the rest's variance depends on it)
    played = [(g, s, man) for g in recs for s, sd in enumerate(g["sides"]) for man in sd["men"]
              if man["proj"] and man["act"]["played"] and man["act"]["min"] > 0]
    r_to = 0.0
    for it in range(4):
        a, b = [], []
        for g, s, man in played:
            mo = _sim_moments(man, man["act"]["min"], r_to)
            y = _y_sim(man["act"]["line"])
            a.append((y[0] - mo[0][0]) / math.sqrt(max(mo[0][1], 1e-9)))
            b.append((y[1] - mo[1][0]) / math.sqrt(max(mo[1][1], 1e-9)))
        r_to = float(np.corrcoef(a, b)[0, 1])
        log(f"[fit] r(threes, rest) iteration {it}: {r_to:.4f}")
    # 4. randomized PIT normal scores given actual minutes
    rng = random.Random(20261202)
    Z = {}
    for g, s, man in played:
        mo = _sim_moments(man, man["act"]["min"], r_to)
        y = _y_sim(man["act"]["line"])
        z = []
        for k in range(len(X.SIM)):
            lo, hi = _nb_cdf_at(mo[k][0], mo[k][1], y[k])
            u = lo + rng.random() * (hi - lo)
            z.append(nd.inv_cdf(min(1 - 1e-9, max(1e-9, u))))
        Z[(g["gid"], s, man["pid"])] = z
    allz = np.array(list(Z.values()))
    log(f"[fit] PIT scores: {len(allz)} player-games; mean {allz.mean(0).round(3)}, sd {allz.std(0).round(3)}")
    K = len(X.SIM)
    C_self = np.corrcoef(allz.T)
    # pair correlations as ratio estimators over GAMES (each game's sum of products over its count), with
    # a game-clustered SE; an entry is kept only where it is clearly measured (|z| >= Z_KEEP), the rest 0
    mu, sdv = allz.mean(0), allz.std(0)
    acc = {k: ([], []) for k in ("self", "tm", "op")}
    n_play = []
    for g in recs:
        zs = [np.array([(np.array(Z[(g["gid"], s, man["pid"])]) - mu) / sdv for man in sd["men"]
                        if (g["gid"], s, man["pid"]) in Z]).reshape(-1, K) for s, sd in enumerate(g["sides"])]
        S_self, S_tm, S_op = np.zeros((K, K)), np.zeros((K, K)), np.zeros((K, K))
        N_self = N_tm = N_op = 0
        for s in (0, 1):
            A = zs[s]
            n_play.append(len(A))
            sq = A.T @ A
            tot = A.sum(0)
            S_self += sq
            N_self += len(A)
            S_tm += np.outer(tot, tot) - sq
            N_tm += len(A) * (len(A) - 1)
        t0_, t1_ = zs[0].sum(0), zs[1].sum(0)
        S_op += np.outer(t0_, t1_) + np.outer(t1_, t0_)
        N_op += 2 * len(zs[0]) * len(zs[1])
        for k, S, N in (("self", S_self, N_self), ("tm", S_tm, N_tm), ("op", S_op, N_op)):
            if N:
                acc[k][0].append(S)
                acc[k][1].append(N)
    est = {}
    for k, (Ss, Ns) in acc.items():
        Ss, Ns = np.array(Ss), np.array(Ns, float)
        r = Ss.sum(0) / Ns.sum()
        r = (r + r.T) / 2
        se = np.sqrt(((Ss - r[None] * Ns[:, None, None]) ** 2).sum(0)) / Ns.sum()
        se = (se + se.T) / 2
        est[k] = (r, se)
    C_self, se_self = est["self"]
    C_tm, se_tm = est["tm"]
    C_op, se_op = est["op"]
    np.fill_diagonal(C_self, 1.0)
    nbar = float(np.mean(n_play))
    log(f"[fit] mean projected men entering a team-game {nbar:.2f}; {len(acc['tm'][1])} games")
    keep = {}
    for name, C, se in (("self", C_self, se_self), ("tm", C_tm, se_tm), ("op", C_op, se_op)):
        z = np.where(se > 0, C / np.where(se > 0, se, 1), 0)
        mask = np.abs(z) >= Z_KEEP
        if name == "self":
            np.fill_diagonal(mask, True)
        keep[name] = mask
        log(f"[fit] {name}: kept {int(mask.sum())} of {mask.size} entries (|z| >= {Z_KEEP})")
    C_self_k = np.where(keep["self"], C_self, 0.0)
    C_tm_k = np.where(keep["tm"], C_tm, 0.0)
    C_op_k = np.where(keep["op"], C_op, 0.0)
    # 5. the discreteness attenuation of each margin: corr(latent z, randomized-PIT z) by simulation
    att = np.zeros(K)
    sample = rng.sample(played, min(6000, len(played)))
    for k in range(K):
        zl, zp = [], []
        for g, s, man in sample:
            mo = _sim_moments(man, man["act"]["min"], r_to)[k]
            c = X.count_cdf(mo[0], mo[1])
            for _ in range(3):
                z0 = rng.gauss(0, 1)
                u = X._phi(z0)
                import bisect
                y = bisect.bisect_left(c, u)
                lo = c[y - 1] if y >= 1 else 0.0
                hi = c[y]
                u2 = lo + rng.random() * (hi - lo)
                zl.append(z0)
                zp.append(nd.inv_cdf(min(1 - 1e-9, max(1e-9, u2))))
        att[k] = float(np.corrcoef(zl, zp)[0, 1])
    log(f"[fit] attenuation per margin {dict(zip(X.SIM, att.round(3)))}")
    A2 = np.outer(att, att)
    L_self = C_self_k / A2
    np.fill_diagonal(L_self, 1.0)
    L_tm = C_tm_k / A2
    L_op = C_op_k / A2
    # 6. the copula: a team block T (own = the part teammates share, cross = opponents), a sum-to-zero
    # competition term U per stat, a player block P. Teammates' same-stat latent correlation is
    # own_kk - sigma_U_k^2 / (n - 1): the team block's diagonal may be raised (to make the 14 x 14 block
    # positive semidefinite) only with the competition term raised by (n - 1) x the same amount, so the
    # measured teammate correlation is reproduced exactly at the mean team size.
    own = L_tm.copy()
    base_diag = np.diag(L_tm).copy()
    for k in range(K):
        own[k, k] = max(0.0, own[k, k])
    team_cov = np.block([[own, L_op], [L_op.T, own]])
    for it in range(200):
        w, V = np.linalg.eigh(team_cov)
        if w.min() > 1e-4:
            break
        v = V[:, int(np.argmin(w))]
        add = (v[:K] ** 2 + v[K:] ** 2) * (abs(w.min()) + 1e-4) * 1.05
        for k in range(K):
            team_cov[k, k] += add[k]
            team_cov[K + k, K + k] += add[k]
    own_fix = team_cov[:K, :K]
    sigU2 = np.maximum(0.0, (np.diag(own_fix) - base_diag) * (nbar - 1.0))
    log(f"[fit] team block diagonal {np.diag(own_fix).round(4)}; competition sigma_U^2 {sigU2.round(4)}")
    player_cov = L_self - own_fix
    for k in range(K):
        player_cov[k, k] = 1.0 - own_fix[k, k] - sigU2[k]
    if np.min(player_cov.diagonal()) <= 0.05:
        log(f"[fit] WARNING: player diagonal small {player_cov.diagonal().round(3)}")
    player_cov = _psd(player_cov, keep_diag=True)
    copula = {"team_cov": [[round(float(v), 6) for v in row] for row in team_cov],
              "player_cov": [[round(float(v), 6) for v in row] for row in player_cov],
              "sigma_u": [round(math.sqrt(max(0.0, float(v))), 6) for v in sigU2],
              "r_tpm_oth": round(r_to, 5), "order": list(X.SIM), "attenuation": [round(float(a), 4) for a in att],
              "z_keep": Z_KEEP,
              "measured": {"self_pit": _r(C_self), "self_se": _r(se_self), "teammates_pit": _r(C_tm),
                           "teammates_se": _r(se_tm), "opponents_pit": _r(C_op), "opponents_se": _r(se_op),
                           "teammates_n_mean": round(nbar, 3), "player_games": int(len(allz)),
                           "games": len(acc["tm"][1])}}
    script = _fit_script(recs, play, debut)
    out = {"fit": {"season": FIT_SEASON, "games": len(recs), "script": "research/nba_dfs_proj_backtest.py fit",
                   "built": time.time()},
           "play": play, "debut": debut, "overtime": overtime, "copula": copula, "script": script}
    out["conserve"] = _fit_conserve(recs, out)
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "params.json"), "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    log("[fit] wrote research/data/nba_dfs_proj/params.json")
    for name, C in (("self", C_self_k), ("teammates", C_tm_k), ("opponents", C_op_k)):
        log(f"[fit] PIT correlation kept, {name}:\n{np.array2string(C, precision=3, suppress_small=True)}")


def _r(C):
    return [[round(float(v), 4) for v in row] for row in C]


ETA_GRID = (0.0, 0.25, 0.5, 0.75, 1.0)


def _fp_cov_by_pair(res_rows):
    """Teammates' fantasy-point covariance per pair, by kind (two starters, starter and bench, two bench
    men): simulated (the worlds') and real (the product of real deviations from the simulated mean),
    plus the team total's real-over-simulated variance. res_rows: [(gid, side, starter?, worlds, actual)]."""
    by = {}
    for r in res_rows:
        by.setdefault((r[0], r[1]), []).append(r)
    acc = {}
    tr = ts = 0.0
    for rs in by.values():
        st = []
        for r in rs:
            w = r[3]
            m = sum(w) / len(w)
            st.append(("s" if r[2] else "b", [x - m for x in w], r[4] - m))
        for i in range(len(st)):
            for j in range(i + 1, len(st)):
                k = "".join(sorted(st[i][0] + st[j][0]))
                t = acc.setdefault(k, [0.0, 0.0, 0])
                nw = len(st[i][1])
                t[0] += sum(st[i][1][q] * st[j][1][q] for q in range(nw)) / nw
                t[1] += st[i][2] * st[j][2]
                t[2] += 1
        nw = len(st[0][1])
        tw = [sum(x[1][q] for x in st) for q in range(nw)]
        ts += sum(x * x for x in tw) / nw
        tr += sum(x[2] for x in st) ** 2
    return {k: (v[0] / v[2], v[1] / v[2], v[2]) for k, v in acc.items()}, tr / ts


def _fit_conserve(recs, out_so_far):
    """The usage-conservation exponent eta (nba_dfs_proj.simulate): the grid value whose simulated
    teammate fantasy-point covariances (by pair kind) sit nearest the real ones, pair-count weighted,
    on 150 of the fit season's games at 300 worlds each."""
    sample = recs[::max(1, len(recs) // 150)][:150]
    best, table = None, []
    for eta in ETA_GRID:
        Xd = X._prepare(dict(out_so_far, conserve={"eta": eta}))
        rr = []
        for g in sample:
            parts, keys = _parts(g, Xd)
            res = X.simulate({"parts": parts}, Xd, 300, random.Random(X._game_seed(11, g["gid"])))
            for s in (0, 1):
                for i, man in enumerate(keys[s]):
                    if man is not None:
                        rr.append((g["gid"], s, man["st_e"] >= 0.5, res[(s, i)]["fp"], man["act"]["fp"]))
        c, ratio = _fp_cov_by_pair(rr)
        loss = sum(v[2] * (v[0] - v[1]) ** 2 for v in c.values()) / sum(v[2] for v in c.values())
        table.append({"eta": eta, "loss": round(loss, 4), "team_total_var_real_over_sim": round(ratio, 4),
                      **{k: [round(v[0], 3), round(v[1], 3), v[2]] for k, v in c.items()}})
        log(f"[fit] conserve eta={eta}: loss {loss:.3f}, team total real/sim {ratio:.3f}, "
            + ", ".join(f"{k} sim {v[0]:+.2f} real {v[1]:+.2f}" for k, v in c.items()))
        if best is None or loss < best[1]:
            best = (eta, loss)
    return {"eta": best[0], "grid": table, "games": len(sample),
            "rule": "the grid value nearest the real teammate FP covariances by pair kind (pair-count weighted)"}


FILL_GRID = tuple((H, gm) for H in (28.0, 30.0, 33.0, 36.0, 40.0, 44.0, 48.0) for gm in (1.0, 2.0, 3.0))
FILL_BINS = ((0.0, 0.95), (0.95, 1.05), (1.05, 1.15), (1.15, 1.30), (1.30, 9.0))


def _fill_scale(men, Xd):
    """240 / the team's expected raw minutes (each man's P(play) x his engine mean minutes, debuts at their
    prior): how far the fill must stretch or squeeze this team."""
    raw = 0.0
    for man in men:
        if man["proj"]:
            raw += X.p_play(Xd, man["feats"]) * man["m_hat"] * sum(man["nodes"]) / len(man["nodes"])
        else:
            raw += Xd["debut"]["p_play"] * Xd["debut"]["minutes_if_plays"]
    return 240.0 / raw if raw > 0 else 1.0


def fill_table(recs, Xd, n=200, games=None):
    """Minutes-only worlds of each game under Xd's fill: (overall minutes MAE, {(scale bin, rank): [n, bias,
    MAE]}) of each man's mean simulated minutes (DNP = 0) against his real minutes; rank top / next2 / rest by
    the engine's minutes projection within the team."""
    sample = recs if games is None else recs[::max(1, len(recs) // games)][:games]
    sc = Xd.get("script") or {}
    tot = cnt = 0.0
    tab = {}
    for g in sample:
        ws = _minutes_worlds(g, Xd, sc.get("a", 0.0), n, X._game_seed(13, g["gid"]), sc.get("a_team", 0.0))
        for s in (0, 1):
            men = g["sides"][s]["men"]
            scale = _fill_scale(men, Xd)
            b = next(i for i, (lo, hi) in enumerate(FILL_BINS) if lo <= scale < hi)
            side = sorted([(man, w) for s2, man, w in ws if s2 == s], key=lambda t: -t[0]["m_hat"])
            for k, (man, w) in enumerate(side):
                act = man["act"]["min"] if man["act"]["played"] else 0.0
                e = sum(w) / len(w) - act
                tot += abs(e)
                cnt += 1
                t = tab.setdefault((b, "top" if k == 0 else "next2" if k < 3 else "rest"), [0, 0.0, 0.0])
                t[0] += 1
                t[1] += e
                t[2] += abs(e)
    return tot / cnt, {k: [v[0], v[1] / v[0], v[2] / v[0]] for k, v in tab.items()}


def fitfill(work):
    """The headroom fill's H and gamma (nba_dfs_proj.headroom_fill), chosen on 2024-25 ONLY by the minutes MAE
    of minutes-only worlds against the real box (every man, DNP = 0), with the proportional fill scored beside
    it on the same worlds; written to research/data/nba_dfs_proj/fill_headroom.json -- the registered
    params.json is not touched."""
    recs = load_rows(work, FIT_SEASON)
    with open(os.path.join(OUT_DIR, "params.json")) as fh:
        base = json.load(fh)
    Xd0 = {"play": base["play"], "debut": base["debut"], "script": base["script"]}
    sample = recs[::max(1, len(recs) // 400)][:400]
    mae0, tab0 = fill_table(sample, Xd0)
    log(f"[fitfill] proportional: minutes MAE {mae0:.4f}")
    grid = [{"mode": "proportional", "mae": round(mae0, 4)}]
    best = None
    for H, gm in FILL_GRID:
        Xd = dict(Xd0, fill={"mode": "headroom", "H": H, "gamma": gm})
        mae, _tab = fill_table(sample, Xd)
        grid.append({"mode": "headroom", "H": H, "gamma": gm, "mae": round(mae, 4)})
        log(f"[fitfill] headroom H={H} gamma={gm}: minutes MAE {mae:.4f}")
        if best is None or mae < best[2]:
            best = (H, gm, mae)
    Xb = dict(Xd0, fill={"mode": "headroom", "H": best[0], "gamma": best[1]})
    _m, tab1 = fill_table(sample, Xb)
    out = {"mode": "headroom", "H": best[0], "gamma": best[1], "fit_season": FIT_SEASON, "games": len(sample),
           "rule": "the grid value with the lowest minutes MAE of minutes-only worlds (every man, DNP = 0)",
           "grid": grid, "built": time.time(),
           "bins": [list(b) for b in FILL_BINS],
           "by_bin": {"proportional": {f"{b}:{r}": [round(x, 3) for x in v] for (b, r), v in tab0.items()},
                      "headroom": {f"{b}:{r}": [round(x, 3) for x in v] for (b, r), v in tab1.items()}},
           "status": "unproven: chosen on 2024-25; its registered prospective test is in research/reports/nba_dfs_proj.md"}
    with open(os.path.join(OUT_DIR, "fill_headroom.json"), "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    log(f"[fitfill] chose H={best[0]} gamma={best[1]} (MAE {best[2]:.4f} vs proportional {mae0:.4f})")
    for (b, r) in sorted(tab0):
        p, h = tab0[(b, r)], tab1.get((b, r), [0, 0, 0])
        log(f"[fitfill] scale {FILL_BINS[b]} {r:5}: n {p[0]}, bias {p[1]:+.2f} -> {h[1]:+.2f}, MAE {p[2]:.2f} -> {h[2]:.2f}")


SCRIPT_GRID = tuple((ag, at) for ag in (0.0, 0.3, 0.4, 0.5, 0.6) for at in (0.0, 0.2, 0.3, 0.4, 0.5))


def _minutes_worlds(g, Xd, a, n, seed, at=0.0):
    """Minutes only (no stats): every man's n draws, both teams sharing the game's script draw."""
    parts = [[], []]
    men = [[], []]
    for s, sd in enumerate(g["sides"]):
        for man in sd["men"]:
            if man["proj"]:
                parts[s].append(X.Part(("p", man["pid"]), s, man["m_hat"], man["nodes"], X.p_play(Xd, man["feats"]),
                                       rate=man["rate"], disp=man["disp"], out=True, st_e=man["st_e"]))
                men[s].append(man)
            else:
                parts[s].append(X._ghost_part(Xd, ("g", man["pid"]), s))
                men[s].append(None)
    rng = random.Random(seed)
    W = {(s, i): [0.0] * n for s in (0, 1) for i in range(len(parts[s]))}
    for w in range(n):
        B = rng.gauss(0.0, 1.0)
        for s in (0, 1):
            for i, m in X._team_minutes(parts[s], rng, Xd, B, a, rng.gauss(0.0, 1.0), at).items():
                W[(s, i)][w] = m
    return [(s, men[s][i], W[(s, i)]) for s in (0, 1) for i in range(len(parts[s])) if men[s][i] is not None]


def _minute_corrs(sample, Xd, a, n=300, at=0.0):
    """Pairwise minutes correlations by kind (two starters, starter and bench, two bench men, two
    starters on opposite teams): simulated (mean over pairs of the worlds' correlation) and real
    (mean over pairs of the product of standardized real residuals, against the simulated mean / SD)."""
    acc = {k: [0.0, 0.0, 0] for k in ("ss", "sb", "bb", "ss_opp")}
    for g in sample:
        rows_ = []
        for s, man, w in _minutes_worlds(g, Xd, a, n, X._game_seed(7, g["gid"]), at):
            m = sum(w) / n
            sd = math.sqrt(sum((x - m) ** 2 for x in w) / (n - 1)) or 1.0
            act = man["act"]["min"] if man["act"]["played"] else 0.0
            rows_.append((s, man["st_e"] >= 0.5, [(x - m) / sd for x in w], (act - m) / sd))
        for i in range(len(rows_)):
            for j in range(i + 1, len(rows_)):
                a_, b_ = rows_[i], rows_[j]
                if a_[0] != b_[0]:
                    if not (a_[1] and b_[1]):
                        continue
                    k = "ss_opp"
                else:
                    k = "ss" if a_[1] and b_[1] else ("bb" if not a_[1] and not b_[1] else "sb")
                acc[k][0] += sum(x * y for x, y in zip(a_[2], b_[2])) / n
                acc[k][1] += a_[3] * b_[3]
                acc[k][2] += 1
    return {k: (v[0] / v[2], v[1] / v[2], v[2]) for k, v in acc.items() if v[2]}


def _fit_script(recs, play, debut):
    """The game-script loading a (nba_dfs_proj.script_loading): the grid value whose simulated
    minutes correlations (two starters, starter-bench, two bench men, starters across the floor) sit
    nearest the real ones, pair-count weighted, on 300 of the fit season's games."""
    Xd = {"play": play, "debut": debut}
    sample = recs[::max(1, len(recs) // 300)][:300]
    best, table = None, []
    for a, at in SCRIPT_GRID:
        c = _minute_corrs(sample, Xd, a, at=at)
        loss = sum(v[2] * (v[0] - v[1]) ** 2 for v in c.values()) / sum(v[2] for v in c.values())
        table.append({"a": a, "a_team": at, "loss": round(loss, 6),
                      **{k: [round(v[0], 4), round(v[1], 4), v[2]] for k, v in c.items()}})
        log(f"[fit] script a={a} a_team={at}: loss {loss:.5f} " + ", ".join(f"{k} sim {v[0]:+.3f} real {v[1]:+.3f}"
                                                                        for k, v in c.items()))
        if best is None or loss < best[2]:
            best = (a, at, loss)
    return {"a": best[0], "a_team": best[1], "grid": table, "games": len(sample),
            "rule": "the grid value nearest the real minutes correlations (pair-count weighted squared error)"}


def _psd(A, keep_diag=False, floor=1e-4):
    """The nearest (eigenvalue-clipped) positive semidefinite matrix; with
    keep_diag the off-diagonal is shrunk instead until the clip is not needed."""
    import numpy as np
    A = (A + A.T) / 2
    if keep_diag:
        d = np.diag(np.diag(A))
        off = A - d
        for lam in np.linspace(1.0, 0.0, 101):
            B = d + lam * off
            if np.linalg.eigvalsh(B).min() > floor:
                if lam < 1.0:
                    log(f"[fit] player block off-diagonal shrunk x{lam:.2f} to stay positive definite")
                return B
        return d
    w, V = np.linalg.eigh(A)
    if w.min() > floor:
        return A
    log(f"[fit] team block eigenvalues clipped (min {w.min():.4f})")
    w = np.maximum(w, floor)
    return (V * w) @ V.T


# ---- eval --------------------------------------------------------------------------------------
PREREG_BEGIN, PREREG_END = "<!-- PREREG BEGIN -->", "<!-- PREREG END -->"
PREREG_SHA256 = "dfe7b099957e0a94049487334e8b59cb8d4f928f2ab259be981ab60ea1ab3bc5"   # frozen 2026-12-02 (eval refuses any other text)


def prereg_hash():
    txt = open(REPORT).read()
    a, b = txt.index(PREREG_BEGIN), txt.index(PREREG_END)
    return hashlib.sha256(txt[a:b + len(PREREG_END)].encode()).hexdigest()


def _parts(g, Xp=None):
    Xp = Xp or X.params()
    parts = [[], []]
    keys = [[], []]
    for s, sd in enumerate(g["sides"]):
        for man in sd["men"]:
            if man["proj"]:
                pp = X.p_play(Xp, man["feats"])
                parts[s].append(X.Part(("p", man["pid"]), s, man["m_hat"], man["nodes"], pp, rate=man["rate"],
                                       disp={k: tuple(v) for k, v in man["disp"].items()}, out=True,
                                       st_e=man["st_e"]))
                keys[s].append(man)
            else:
                parts[s].append(X._ghost_part(Xp, ("g", man["pid"]), s))
                keys[s].append(None)
    return parts, keys


def _eval_game(args):
    g, n = args
    parts, keys = _parts(g)
    rng = random.Random(X._game_seed(20261202, g["gid"]))
    res = X.simulate({"parts": parts}, X.params(), n, rng)
    out = []
    for s in (0, 1):
        for i, man in enumerate(keys[s]):
            if man is None:
                continue
            r = res[(s, i)]
            sm = X.summarize(r, n)
            # correlation check material: a few worlds' fantasy points per man
            out.append({"gid": g["gid"], "side": s, "pid": man["pid"], "act": man["act"], "base": man["base"],
                        "engine_dk": man["engine_dk"], "m_hat": man["m_hat"], "g_hist": man["g_hist"],
                        "sim": sm, "fp_if": (sm["fp"]["mean"], r["sums"]["fp_played"] / r["sums"]["played"]
                                             if r["sums"]["played"] else None),
                        "w": r["fp"][:200], "wmin": r["min"][:200], "starter_e": man["st_e"]})
    return out


def eval_(work, season, n=1000):
    if PREREG_SHA256 is None or prereg_hash() != PREREG_SHA256:
        raise SystemExit("eval refuses: the pre-registered rule is not frozen, or its text changed "
                         f"(hash {prereg_hash()} vs recorded {PREREG_SHA256})")
    import multiprocessing as mp
    recs = load_rows(work, int(season))
    t0 = time.time()
    with mp.Pool(int(os.environ.get("NBADFS_WORKERS", "3"))) as pool:
        res = []
        for i, o in enumerate(pool.imap(_eval_game, [(g, n) for g in recs], chunksize=4)):
            res.extend(o)
            if (i + 1) % 100 == 0:
                log(f"[eval {season}] {i + 1}/{len(recs)} games, {time.time() - t0:.0f}s")
    with gzip.open(os.path.join(work, f"eval_{season}.pkl.gz"), "wb") as fh:
        pickle.dump(res, fh, protocol=pickle.HIGHEST_PROTOCOL)
    log(f"[eval {season}] {len(res)} rows in {time.time() - t0:.0f}s")


def devcheck(work, n=500, max_games=400):
    """The fit season's own games (IN SAMPLE, development only): the
    production simulation on 2024-25, so the structure can be looked at before
    the rule is frozen. Never reads 2025-26 or 2026-27."""
    import multiprocessing as mp
    recs = load_rows(work, FIT_SEASON)
    recs = recs[::max(1, len(recs) // max_games)][:max_games]
    t0 = time.time()
    with mp.Pool(int(os.environ.get("NBADFS_WORKERS", "3"))) as pool:
        res = [o for out in pool.imap(_eval_game, [(g, n) for g in recs], chunksize=4) for o in out]
    log(f"[devcheck] {len(recs)} games of {FIT_SEASON}, {len(res)} rows, {time.time() - t0:.0f}s")
    with gzip.open(os.path.join(work, f"eval_{FIT_SEASON}_dev.pkl.gz"), "wb") as fh:
        pickle.dump(res, fh, protocol=pickle.HIGHEST_PROTOCOL)
    print(json.dumps(metrics(res), indent=1))


# ---- the metrics ---------------------------------------------------------------------------------
def _pool(r):
    """The DFS population: dressed and not announced out, 5+ games in two seasons, the engine's minutes
    projection 10+, a season-to-date average available (the engine's own dk_fp population, here
    including the men who then sat: a coach's DNP is 0 DraftKings points)."""
    return r["g_hist"] >= 5 and r["m_hat"] >= 10.0 and r["base"]["avg"] is not None


def _paired(rows_, a, b, gid):
    """Mean of a - b and its SE clustered by game."""
    by = {}
    for r, x, y in zip(rows_, a, b):
        t = by.setdefault(gid(r), [0.0, 0])
        t[0] += x - y
        t[1] += 1
    tot = sum(t[0] for t in by.values())
    n = sum(t[1] for t in by.values())
    d = tot / n
    se = math.sqrt(sum((t[0] - d * t[1]) ** 2 for t in by.values())) / n
    return d, se


def _below(y, q):
    return 1.0 if y < q else (0.5 if y == q else 0.0)


def _pinball(y, qs, levels):
    return sum((lv - (1.0 if y < q else 0.0)) * (y - q) for q, lv in zip(qs, levels)) / len(levels)


def model_means(r):
    """{model: mean projection} for one row (None where the model has no figure)."""
    b = r["base"]
    out = {"nba_dfs_proj": r["sim"]["fp"]["mean"],
           "season_avg (DK FPPG reconstruction)": b["avg"],
           "last10_avg": b["last10"],
           "last5_min x season_fpm": (b["min5"] * b["fpm"]) if b["min5"] is not None and b["fpm"] is not None else None,
           "engine_min x season_fpm": (r["m_hat"] * b["fpm"]) if b["fpm"] is not None else None,
           "engine_dk_fp (nba_matchup)": r["engine_dk"]["mean"]}
    return out


LEVELS = (0.1, 0.25, 0.5, 0.75, 0.9)


def _quants(r, model):
    if model == "nba_dfs_proj":
        f = r["sim"]["fp"]
        return [f["p10"], f["p25"], f["median"], f["p75"], f["p90"]]
    if model == "engine_dk_fp (nba_matchup)":
        q = r["engine_dk"]["q"]
        return [q["10"], q["25"], q["50"], q["75"], q["90"]]
    if model == "season_avg (DK FPPG reconstruction)":
        # the DFS builder's old arm: Normal, sd 0.55 x mean (research/reports/nba_matchup.md)
        m = r["base"]["avg"]
        z = (-1.2815515655446004, -0.6744897501960817, 0.0, 0.6744897501960817, 1.2815515655446004)
        return [max(0.0, m + zz * 0.55 * m) for zz in z]
    return None


def metrics(res):
    pool = [r for r in res if _pool(r)]
    entered = [r for r in pool if r["act"]["played"]]
    out = {"rows": len(res), "pool": len(pool), "entered": len(entered),
           "games": len({r["gid"] for r in pool}), "dnp_share_pool": round(1 - len(entered) / max(1, len(pool)), 4)}
    for name, pop in (("pool", pool), ("entered", entered)):
        tab = {}
        y = [r["act"]["fp"] for r in pop]
        means = [model_means(r) for r in pop]
        if name == "entered":
            for mm, r in zip(means, pop):
                mm["nba_dfs_proj | plays"] = r["fp_if"][1]
        models = list(means[0]) if means else []
        ref = "nba_dfs_proj" if name == "pool" else "nba_dfs_proj | plays"
        for m in models:
            ok = [i for i, mm in enumerate(means) if mm[m] is not None and means[i][ref] is not None]
            e = [y[i] - means[i][m] for i in ok]
            row = {"n": len(ok), "mae": sum(abs(x) for x in e) / len(e), "rmse": math.sqrt(sum(x * x for x in e) / len(e)),
                   "bias": sum(e) / len(e)}
            if m != ref:
                sub = [pop[i] for i in ok]
                se_m = [(y[i] - means[i][m]) ** 2 for i in ok]
                se_r = [(y[i] - means[i][ref]) ** 2 for i in ok]
                ae_m = [abs(y[i] - means[i][m]) for i in ok]
                ae_r = [abs(y[i] - means[i][ref]) for i in ok]
                d, s = _paired(sub, se_m, se_r, lambda r: r["gid"])
                row["sq_err_minus_ref"] = (round(d, 3), round(s, 3), round(d / s, 2) if s > 0 else None)
                d, s = _paired(sub, ae_m, ae_r, lambda r: r["gid"])
                row["abs_err_minus_ref"] = (round(d, 4), round(s, 4), round(d / s, 2) if s > 0 else None)
            q = _quants(pop[0], m) if pop else None
            if q is not None and m in ("nba_dfs_proj", "engine_dk_fp (nba_matchup)", "season_avg (DK FPPG reconstruction)"):
                qs = [_quants(r, m) for r in pop]
                row["median_mae"] = sum(abs(yy - qq[2]) for yy, qq in zip(y, qs)) / len(pop)
                row["below_median"] = sum(_below(yy, qq[2]) for yy, qq in zip(y, qs)) / len(pop)
                row["below_p10"] = sum(_below(yy, qq[0]) for yy, qq in zip(y, qs)) / len(pop)
                row["above_p90"] = sum(1.0 - _below(yy, qq[4]) - (0.5 if yy == qq[4] else 0.0) for yy, qq in zip(y, qs)) / len(pop)
                row["inside_p10_p90"] = 1.0 - row["below_p10"] - row["above_p90"]
                row["pinball"] = sum(_pinball(yy, qq, LEVELS) for yy, qq in zip(y, qs)) / len(pop)
            tab[m] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}
        out[f"fp_{name}"] = tab
    # minutes
    mins = {}
    for name, pop in (("pool", pool), ("entered", entered)):
        y = [r["act"]["min"] if r["act"]["played"] else 0.0 for r in pop]
        cand = {"nba_dfs_proj (mean)": [r["sim"]["minutes"]["mean"] for r in pop],
                "nba_dfs_proj (if plays)": [r["sim"]["minutes"]["mean_if_plays"] or 0.0 for r in pop],
                "engine m_hat": [r["m_hat"] for r in pop],
                "last5_min": [r["base"]["min5"] or 0.0 for r in pop]}
        mins[name] = {k: round(sum(abs(a - b) for a, b in zip(y, v)) / len(y), 3) for k, v in cand.items()}
    out["minutes_mae"] = mins
    # double-doubles: forecast vs observed by decile
    bins = [[0, 0.0, 0] for _ in range(10)]
    for r in pool:
        p = r["sim"]["dd_prob"]
        a = r["act"]["line"]
        tens = sum(1 for k in ("pts", "reb", "ast", "stl", "blk") if a[k] >= 10) if r["act"]["played"] else 0
        b = min(9, int(p * 10))
        bins[b][0] += 1
        bins[b][1] += p
        bins[b][2] += tens >= 2
    out["dd_reliability"] = [(i / 10, n, round(s / n, 3), round(o / n, 3)) for i, (n, s, o) in enumerate(bins) if n]
    out["correlation"] = _corr_check(res)
    return out


def _corr_check(res):
    """Simulated against real: fantasy points of teammates and of opponents, minutes of two projected
    starters, and the team total's spread -- each real figure from standardized residuals against the
    projection's own mean and SD, each simulated figure from the same men's worlds."""
    by = {}
    for r in res:
        by.setdefault(r["gid"], []).append(r)
    acc = {"tm_fp": [0.0, 0.0, 0], "op_fp": [0.0, 0.0, 0], "st_min": [0.0, 0.0, 0]}
    tot_real, tot_sim = [], []
    for gid, rs in by.items():
        st = []
        for r in rs:
            w = r["w"]
            m = sum(w) / len(w)
            sd = math.sqrt(sum((x - m) ** 2 for x in w) / max(1, len(w) - 1)) or 1.0
            wm = r["wmin"]
            mm = sum(wm) / len(wm)
            sdm = math.sqrt(sum((x - mm) ** 2 for x in wm) / max(1, len(wm) - 1)) or 1.0
            st.append((r, [(x - m) / sd for x in w], (r["act"]["fp"] - m) / sd, [(x - mm) / sdm for x in wm],
                       ((r["act"]["min"] if r["act"]["played"] else 0.0) - mm) / sdm))
        for i in range(len(st)):
            for j in range(i + 1, len(st)):
                a, b = st[i], st[j]
                key = "tm_fp" if a[0]["side"] == b[0]["side"] else "op_fp"
                nw = min(len(a[1]), len(b[1]))
                acc[key][0] += sum(a[1][k] * b[1][k] for k in range(nw)) / nw
                acc[key][1] += a[2] * b[2]
                acc[key][2] += 1
                if a[0]["side"] == b[0]["side"] and a[0]["starter_e"] >= 0.7 and b[0]["starter_e"] >= 0.7:
                    acc["st_min"][0] += sum(a[3][k] * b[3][k] for k in range(nw)) / nw
                    acc["st_min"][1] += a[4] * b[4]
                    acc["st_min"][2] += 1
        for s in (0, 1):
            side = [r for r in rs if r["side"] == s]
            if len(side) < 5:
                continue
            nw = min(len(r["w"]) for r in side)
            tw = [sum(r["w"][k] for r in side) for k in range(nw)]
            mt = sum(tw) / nw
            tot_sim.append(sum((x - mt) ** 2 for x in tw) / max(1, nw - 1))
            tot_real.append((sum(r["act"]["fp"] for r in side) - mt) ** 2)
    out = {k: {"sim": round(v[0] / v[2], 4), "real": round(v[1] / v[2], 4), "pairs": v[2]} for k, v in acc.items() if v[2]}
    out["team_total_var_real_over_sim"] = round(sum(tot_real) / sum(tot_sim), 4) if tot_sim else None
    return out


# ---- the headroom fill's registered prospective read ----------------------------------------------------------
FILL_PREREG_BEGIN, FILL_PREREG_END = "<!-- PREREG2 BEGIN -->", "<!-- PREREG2 END -->"
FILL_PREREG_SHA256 = "cee518a9d03eab056285ace6deb6d9bae4fb0048202b4e399b26f6a729d79fb5"   # frozen 2026-12-02
FILL_WINDOW = ("2026-12-03", "2027-01-31")
FILL_READ_NOT_BEFORE = "2027-02-03"


def fill_prereg_hash():
    txt = open(REPORT).read()
    a, b = txt.index(FILL_PREREG_BEGIN), txt.index(FILL_PREREG_END)
    return hashlib.sha256(txt[a:b + len(FILL_PREREG_END)].encode()).hexdigest()


def _eval_fill_game(args):
    """Both fills on one game, the same seed: per pool man (proportional, headroom) mean minutes and FP
    summaries."""
    g, n, hf = args
    Xa = X.params()
    Xb = dict(Xa, fill={"mode": "headroom", "H": hf["H"], "gamma": hf["gamma"]})
    out = {}
    for arm, Xp in (("proportional", Xa), ("headroom", Xb)):
        parts, keys = _parts(g, Xp)
        res = X.simulate({"parts": parts}, Xp, n, random.Random(X._game_seed(20270203, g["gid"])))
        for s in (0, 1):
            for i, man in enumerate(keys[s]):
                if man is None:
                    continue
                sm = X.summarize(res[(s, i)], n)
                o = out.setdefault((s, man["pid"]), {"gid": g["gid"], "man": man})
                o[arm] = {"min": sm["minutes"]["mean"], "fp": sm["fp"]}
    return list(out.values())


def readfill(work, n=1000, today=None):
    """The registered prospective read of fill='headroom' (research/reports/nba_dfs_proj.md, PREREG2): refuses
    before FILL_READ_NOT_BEFORE, on any other rule text, and when the window's games are not all in the rows."""
    import datetime
    import multiprocessing as mp
    today = today or datetime.datetime.utcnow().date().isoformat()
    if today < FILL_READ_NOT_BEFORE:
        raise SystemExit(f"readfill refuses: the registered read is not before {FILL_READ_NOT_BEFORE} UTC")
    if FILL_PREREG_SHA256 is None or fill_prereg_hash() != FILL_PREREG_SHA256:
        raise SystemExit("readfill refuses: the second rule is not frozen, or its text changed")
    with open(os.path.join(OUT_DIR, "fill_headroom.json")) as fh:
        hf = json.load(fh)
    recs = [g for g in load_rows(work, 2026) if FILL_WINDOW[0] <= g["day"] <= FILL_WINDOW[1]]
    if not recs or max(g["day"] for g in recs) < FILL_WINDOW[1]:
        raise SystemExit("readfill refuses: the rows do not reach the window's end (rebuild `rows` for 2026)")
    with mp.Pool(int(os.environ.get("NBADFS_WORKERS", "3"))) as pool:
        res = [o for out in pool.imap(_eval_fill_game, [(g, n, hf) for g in recs], chunksize=4) for o in out]
    pool_rows = [r for r in res if r["man"]["g_hist"] >= 5 and r["man"]["m_hat"] >= 10.0
                 and r["man"]["base"]["avg"] is not None]
    act_min = [r["man"]["act"]["min"] if r["man"]["act"]["played"] else 0.0 for r in pool_rows]
    act_fp = [r["man"]["act"]["fp"] for r in pool_rows]
    gid = (lambda r: r["gid"])
    dA, seA = _paired(pool_rows, [abs(r["proportional"]["min"] - a) for r, a in zip(pool_rows, act_min)],
                      [abs(r["headroom"]["min"] - a) for r, a in zip(pool_rows, act_min)], gid)
    dB, seB = _paired(pool_rows, [(r["headroom"]["fp"]["mean"] - y) ** 2 for r, y in zip(pool_rows, act_fp)],
                      [(r["proportional"]["fp"]["mean"] - y) ** 2 for r, y in zip(pool_rows, act_fp)], gid)
    below = sum(_below(y, r["headroom"]["fp"]["p10"]) for r, y in zip(pool_rows, act_fp)) / len(pool_rows)
    above = sum(1.0 - _below(y, r["headroom"]["fp"]["p90"]) - (0.5 if y == r["headroom"]["fp"]["p90"] else 0.0)
                for r, y in zip(pool_rows, act_fp)) / len(pool_rows)
    A = seA > 0 and dA / seA >= 2.0
    B = seB <= 0 or dB / seB <= 1.0
    C = 0.07 <= below <= 0.13 and 0.07 <= above <= 0.13
    out = {"rule_sha256": FILL_PREREG_SHA256, "window": FILL_WINDOW, "games": len(recs), "rows": len(pool_rows),
           "minutes_mae_proportional_minus_headroom": [dA, seA], "fp_mse_headroom_minus_proportional": [dB, seB],
           "headroom_below_p10": below, "headroom_above_p90": above, "A": A, "B": B, "C": C,
           "verdict": "adopt headroom as the default" if A and B and C else "keep the proportional fill",
           "built": time.time()}
    with open(os.path.join(OUT_DIR, "fill_read.json"), "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    log(f"[readfill] {out['verdict']}: {out}")


BASELINES = ("season_avg (DK FPPG reconstruction)", "last10_avg", "last5_min x season_fpm", "engine_min x season_fpm",
             "engine_dk_fp (nba_matchup)")


def decide(m):
    """The registered rule on one season's metrics: (primary pass, interval pass, detail)."""
    tab = m["fp_pool"]
    prim = {}
    for b in BASELINES:
        d, se, z = tab[b]["sq_err_minus_ref"]
        prim[b] = {"mse_baseline_minus_proj": d, "se": se, "z": z, "pass": d > 0 and z is not None and z >= 2.0}
    me = tab["nba_dfs_proj"]
    interval = {"below_p10": me["below_p10"], "above_p90": me["above_p90"],
                "pass": 0.07 <= me["below_p10"] <= 0.13 and 0.07 <= me["above_p90"] <= 0.13}
    return all(v["pass"] for v in prim.values()), interval["pass"], {"primary": prim, "interval": interval}


# The read's inputs are NOT committed (the rows are ESPN-derived and ~2-7 MB a season, the per-season eval files
# 16-62 MB), so the table cannot be rebuilt from committed files alone; validation.json records each file's sha256
# and UTC build time so a rebuild can be checked against the files the read used (review of the read, 2026-12-02).
REPRO_NOTE = ("Not reproducible from committed files alone: the rows (rows_<season>.pkl.gz) and the per-season "
              "eval files (eval_<season>.pkl.gz) are not committed; guard DF10 re-applies the rule to the metrics "
              "stored here, not to the rows. `inputs` pins each file the read used by sha256.")


def input_files(work):
    """{file: {sha256, bytes, built_utc}} for the rows and eval files in `work` (what the read used)."""
    out = {}
    for name in sorted(os.listdir(work)):
        if not (name.startswith(("rows_", "eval_")) and name.endswith(".pkl.gz")):
            continue
        path = os.path.join(work, name)
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        out[name] = {"sha256": h.hexdigest(), "bytes": os.path.getsize(path),
                     "built_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(os.path.getmtime(path)))}
    return out


def report(work):
    """Score the held-out seasons, apply the registered rule ONCE, write validation.json."""
    if PREREG_SHA256 is None or prereg_hash() != PREREG_SHA256:
        raise SystemExit("report refuses: the pre-registered rule text changed")
    out = {"rule_sha256": PREREG_SHA256, "seasons": {}, "built": time.time(), "inputs": input_files(work),
           "reproducible": REPRO_NOTE}
    verdicts = []
    for season in TEST_SEASONS:
        with gzip.open(os.path.join(work, f"eval_{season}.pkl.gz"), "rb") as fh:
            res = pickle.load(fh)
        m = metrics(res)
        p, i, det = decide(m)
        verdicts.append((p, i))
        out["seasons"][str(season)] = {"metrics": m, "primary_pass": p, "interval_pass": i, "decision": det}
        log(f"[report {season}] primary {'PASS' if p else 'FAIL'}, interval {'PASS' if i else 'FAIL'}")
    if all(p and i for p, i in verdicts):
        label = "validated"
    elif all(p for p, _i in verdicts):
        label = "validated_mean"
    else:
        label = "unproven"
    out["label"] = label
    out["summary"] = ("pre-registered walk-forward test (research/reports/nba_dfs_proj.md): "
                      + "; ".join(f"{s}: mean {'beats' if v[0] else 'does not beat'} every baseline at z >= 2, "
                                  f"p10/p90 tails {'inside' if v[1] else 'outside'} [0.07, 0.13]"
                                  for s, v in zip(TEST_SEASONS, verdicts)))
    with open(os.path.join(OUT_DIR, "validation.json"), "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    log(f"[report] label {label} -> research/data/nba_dfs_proj/validation.json")
    print(json.dumps({s: {"primary": v["decision"]["primary"], "interval": v["decision"]["interval"]}
                      for s, v in out["seasons"].items()}, indent=1))


def main(argv):
    cmd = argv[0]
    if cmd == "rows":
        rows(argv[1], argv[2], argv[3])
    elif cmd == "fit":
        fit(argv[1])
    elif cmd == "devcheck":
        devcheck(argv[1], int(argv[2]) if len(argv) > 2 else 500)
    elif cmd == "eval":
        eval_(argv[1], argv[2], int(argv[3]) if len(argv) > 3 else 1000)
    elif cmd == "readfill":
        readfill(argv[1])
    elif cmd == "prereg2":
        print(fill_prereg_hash())
    elif cmd == "fitfill":
        fitfill(argv[1])
    elif cmd == "report":
        report(argv[1])
    elif cmd == "prereg":
        print(prereg_hash())
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
