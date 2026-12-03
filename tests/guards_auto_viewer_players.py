"""Guards for the game viewer's player figures (2026-12-02; nfl_viewer.PlayerDeal, the Players tab in
static/nflview.js; research/reports/nfl_viewer.md section 11). The owner, researching DraftKings Best Ball
rosters: each player's own figures over all the viewer's simulated games, without re-running random sims, with
the typical game, a random sim, the median team outcome and each player's own median and mean kept apart.

What is pinned, section VP:
  VP1  DraftKings classic scoring of hand-worked lines, every bonus edge, and dk_scoring.NFL_OFF's categories
       each scored or named as dealt to nobody; equal to nfl_dfs_engine's own scorers game by game.
  VP2  points scored PER GAME then summarised (never points of a mean line), the medians textbook medians,
       the quantiles the DFS boards' rule, the chances counts -- against a brute force from the game logs.
  VP3  conservation: every game's team box is its named players' sum; a missing role is reported, not lost.
  VP4  the shown games are draws from the distributions, credit for credit; a mismatch refuses the build;
       the deal never moves a game; two builds are identical.
  VP5  the size bounds; a block over PD_MAX is dropped with a ledger note, the games kept.
  VP6  the screen's words (four things kept apart, the engine named, modelled, the caveat) and its render
       under node: no raw server string, no NaN, the old-piece message.
  VP7  who gained the yards (the gain tilt, nfl_viewer._tilted): the engine's league gain density, the fitted
       share and scale, only the names move, and -- the check that would have caught the first version -- each
       receiver's catches, yards and yards a catch against his Sleeper share; the first version fails it.
  VP8  the header names which run made each score: the board's deep run, and the viewer's own games beside it
       when the two differ at the shown decimal (an outside review, KC @ LAR 2026-12-03).
Hermetic: boardshare points at a temporary directory; Sleeper rows are stubs or the committed fixture.

    python3 tests/guards_auto_viewer_players.py      # exits 1 on any failed check
"""
import json
import os
import pickle
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _score(line):
    """An independent DraftKings classic scorer, in floats straight off dk_scoring's table."""
    import dk_scoring
    O = dk_scoring.NFL_OFF
    g = line.get
    pts = (g("py", 0) * O["pass_yd"] + g("ptd", 0) * O["pass_td"] + g("pi", 0) * O["int"]
           + g("ry", 0) * O["rush_yd"] + g("rtd", 0) * O["rush_td"] + g("rc", 0) * O["rec"]
           + g("rcy", 0) * O["rec_yd"] + g("rctd", 0) * O["rec_td"] + g("fl", 0) * O["fumble_lost"]
           + g("ktd", 0) * O["return_td"])
    pts += O["pass_300"] * (g("py", 0) >= 300) + O["rush_100"] * (g("ry", 0) >= 100) + O["rec_100"] * (g("rcy", 0) >= 100)
    K = dk_scoring.NFL_K
    pts += K["fg_0_39"] * g("fg39", 0) + K["fg_40_49"] * g("fg49", 0) + K["fg_50p"] * g("fg50", 0) + K["xp"] * g("xpm", 0)
    return round(pts, 6)


def _brute(V, E, T, hp, ap, players, roles, teams, n, season, week):
    """Every game replayed from its seed and named by tell, each player's line folded HERE (not by
    nfl_viewer.fold), scored by _score: {pi: [points per game]}, {pi: {stat: [per game]}}, the boxes,
    and each game's logged lost fumbles per side."""
    fp, st, boxes, logged_fum = {}, {}, [], []
    keep = [i for i, p in enumerate(players) if p["p"] in V.PD_POS]
    for i in range(n):
        lg = []
        seed = V.game_seed(season, week, teams[0], teams[1], i)
        g = E.play_game(hp, ap, random.Random(seed), T, log=lg)
        ev = V.tell(lg, players, roles, teams, seed, {})
        lines = {}
        for e in ev:
            for pi, s, v in e.get("cr", []):
                lines.setdefault(pi, {})
                lines[pi][s] = lines[pi].get(s, 0) + v
            if e["k"] == "kneel" and roles[e["o"]].get("qb") is not None:
                q = lines.setdefault(roles[e["o"]]["qb"], {})
                q["ra"] = q.get("ra", 0) + 1
                q["ry"] = q.get("ry", 0) + e["yd"]
                q["kn"] = q.get("kn", 0) + 1
        for side, b in ((0, g["h"]), (1, g["a"])):
            kk = roles[side].get("k")
            if kk is not None:
                k = lines.setdefault(kk, {})
                k["fg39"], k["fg49"], k["fg50"] = b["fg_0_39"], b["fg_40_49"], b["fg_50p"]
        for pi in keep:
            ln = lines.get(pi, {})
            fp.setdefault(pi, []).append(_score(ln))
            for s in V.PD_STATS:
                st.setdefault(pi, {}).setdefault(s, []).append(ln.get(s, 0))
        boxes.append((g["h"], g["a"], lines))
        logged_fum.append([sum(1 for e in lg if e.get("to") == "fum" and e.get("o") == s) for s in (0, 1)])
    return fp, st, boxes, logged_fum


def _gain_rows(V):
    """Sleeper-shaped rows WITH yardage for GB and CAR (the development check's mid-range offence)."""
    sys.path.insert(0, os.path.join(_ROOT, "research"))
    import nfl_viewer_players_check as C
    rh, ra = C.rows("GB", 100), C.rows("CAR", 200)
    return C, ([r for r in rh + ra if r["player"]["position"] != "K"], [],
               [r for r in rh + ra if r["player"]["position"] == "K"])


def _vp7(ck, V, E, T):
    teams = ("GB", "CAR")
    # ---- the density: the engine's own league gains, the same in every process
    meas = {"cmp": [], "run": []}
    h, a = E.league_profile(T, "XH"), E.league_profile(T, "XA")
    for i in range(150):
        lg = []
        E.play_game(h, a, random.Random(777000 + i), T, log=lg)
        for e in lg:
            if e["k"] in meas and not e.get("td"):
                meas[e["k"]].append(e["yd"])
    dens_ok, means = True, {}
    for kind in ("cmp", "run"):
        d = V.gain_density(kind)
        m = sum(x * (j + V._GAIN_LO) for j, x in enumerate(d))
        means[kind] = (round(m, 2), round(sum(meas[kind]) / len(meas[kind]), 2))
        dens_ok &= abs(sum(d) - 1.0) < 1e-12 and min(d) > 0 and abs(m - statistics.fmean(meas[kind])) < 0.35
    code = ("import nfl_viewer as V; d = V.gain_density('cmp') + V.gain_density('run'); "
            "print(repr(sum(x * (j + 1) for j, x in enumerate(d))))")
    other = subprocess.run([sys.executable, "-c", code], cwd=_ROOT, capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, VIGIL_NO_BG="1")).stdout.strip()
    here = repr(sum(x * (j + 1) for j, x in enumerate(V.gain_density("cmp") + V.gain_density("run"))))
    ck("VP7 the gain density is the engine's own: every non-touchdown completion (run) of league-average games on "
       "the shipped tables, smoothed, positive at every yard, summing to 1, its mean within 0.35 yards of the "
       f"engine's measured on other seeds ({means}), and the same to the last bit in a fresh process",
       dens_ok and other == here, str((means, other, here)))

    # ---- the fit: under g the draw returns each man's share and his own yards a catch
    shares, targets = [5.6, 4.2, 3.9, 3.1, 2.9, 1.4], [1.186, 1.104, 0.932, 0.737, 1.047, 0.734]
    fit = V.fit_scales(shares, targets, "cmp")
    dens = V.gain_density("cmp")
    ys = [j + V._GAIN_LO for j in range(len(dens))]
    m_g = sum(x * y for x, y in zip(dens, ys))
    tot = sum(shares)
    got_share, got_mean = [0.0] * 6, [0.0] * 6
    for x, y in zip(dens, ys):
        lik = [a_ * (w / tot) * V._gain_f(dens, y / s_) / s_ for (a_, s_), w in zip(fit, shares)]
        z = sum(lik)
        for k, lk in enumerate(lik):
            got_share[k] += x * lk / z
            got_mean[k] += x * lk / z * y
    err_s = max(abs(gs - w / tot) for gs, w in zip(got_share, shares))
    err_m = max(abs(gm / gs / m_g - t_) for gm, gs, t_ in zip(got_mean, got_share, targets))
    hold = sum(w / tot * s_ for w, (_a, s_) in zip(shares, fit))
    old_it = V._FIT_ITERS
    try:
        V._FIT_ITERS = 4 * old_it
        longer = V.fit_scales(shares, targets, "cmp")
    finally:
        V._FIT_ITERS = old_it
    settled = max(abs(x - y) for f1, f2 in zip(fit, longer) for x, y in zip(f1, f2))
    ck("VP7 each man's two parameters are FITTED to his projections: with the team's gains distributed as the "
       "engine's own, the draw a x share x g(y / s) / s hands each of six receivers his share of the catches "
       f"(worst error {err_s:.1e}) and his own yards a catch relative to the team's within 1.5% (worst {err_m:.1e}), "
       f"the team's mean scale held at 1 ({hold:.12f}) so the answer is unique -- four times the steps move nothing "
       f"({settled:.1e}); targets all 1 give no tilt",
       err_s < 1e-9 and err_m < 0.015 and abs(hold - 1) < 1e-9 and settled < 1e-9
       and V.fit_scales([3, 2, 1], [1.0, 1.0, 1.0], "cmp") == [(1.0, 1.0)] * 3,
       str((fit, err_s, err_m, hold, settled)))

    # ---- only the names move
    C, rows = _gain_rows(V)
    pl1, ro1 = V.rosters(rows, teams)
    pl0, ro0 = V.rosters(rows, teams, gains=False)
    hp, ap = E.league_profile(T, "GB"), E.league_profile(T, "CAR")
    moved, only_names, n_moved = [], True, 0
    for i in range(150):
        lg = []
        seed = V.game_seed(2026, 9, "GB", "CAR", i)
        g = E.play_game(hp, ap, random.Random(seed), T, log=lg)
        e1 = V.tell(lg, pl1, ro1, teams, seed, {})
        e0 = V.tell(lg, pl0, ro0, teams, seed, {})
        for a_, b_ in zip(e1, e0):
            strip = lambda e: {k: v for k, v in e.items() if k not in ("ca", "cr", "txt")}   # noqa: E731
            if strip(a_) != strip(b_) or a_.get("df") != b_.get("df"):
                only_names = False
            if a_.get("ca") != b_.get("ca"):
                n_moved += 1
                if a_["k"] not in ("run", "cmp") or a_.get("b") == "td":
                    moved.append((a_["k"], a_.get("b")))
        for ev in (e1, e0):
            tot = [{}, {}]
            for e in ev:
                for pi, st, v in e.get("cr", []):
                    tot[pl1[pi]["t"]][st] = tot[pl1[pi]["t"]].get(st, 0) + v
            for side, b in enumerate((g["h"], g["a"])):
                if (tot[side].get("rcy", 0), tot[side].get("ry", 0), tot[side].get("rc", 0)) != \
                        (b["pass_yds"], b["rush_yds"], b["comp"]):
                    only_names = False
    ck("VP7 the tilt changes only WHO is named for a gain: on 150 games told both ways every event's kind, spots, "
       "yards, banners and every defender's name are identical (one draw per play either way, so the generator's "
       f"sequence never shifts), the team's yards and catches are the engine's both ways, and the {n_moved} names "
       "that moved are all non-touchdown runs and catches",
       only_names and not moved and n_moved > 100 and pl1 == pl0, str((moved[:4], n_moved)))
    # a team whose rows carry no yardage is the first version's draw, exactly
    from guards_viewer import _stub_rows
    pls, ros = V.rosters(_stub_rows(), teams)
    pls0, ros0 = V.rosters(_stub_rows(), teams, gains=False)
    same = all(V.tell(lg_, pls, ros, teams, 99 + j, {}) == V.tell(lg_, pls0, ros0, teams, 99 + j, {})
               for j, lg_ in enumerate(_logged(E, hp, ap, T, 5 + j) for j in range(20)))
    ck("VP7 rows with no yardage projection tilt nothing: the draw is the first version's, event for event",
       same and not any(k in r for r in ros for k in ("rec_s", "car_s")))

    # ---- the check that would have caught the first version
    n = 1200
    arms = {}
    for name, (pl, ro) in (("tilt", (pl1, ro1)), ("first", (pl0, ro0))):
        arms[name] = (pl, ro, V.PlayerDeal(pl, ro, teams, {}, 2026, 9, n))
    comp = [0, 0]
    pyds = [0, 0]
    for i in range(n):
        lg = []
        g = E.play_game(hp, ap, random.Random(V.game_seed(2026, 9, "GB", "CAR", i)), T, log=lg)
        for _pl, _ro, dl in arms.values():
            dl.add(i, lg, g)
        for side, b in enumerate((g["h"], g["a"])):
            comp[side] += b["comp"]
            pyds[side] += b["pass_yds"]
    sl_cat = sum(ln.get("rec", 0) for ln in C.LINES.values())
    sl_yd = sum(ln.get("rec_yd", 0) for ln in C.LINES.values())
    fails = {}
    for name, (pl, ro, dl) in arms.items():
        bad = []
        for pi, p in enumerate(pl):
            role = p["f"].split(" ")[0]
            ln = C.LINES.get(role)
            if not ln or not ln.get("rec") or ln["rec"] < 1:
                continue
            side = p["t"]
            rc = sum(dl.st[pi].get("rc") or [0]) / n
            rcy = sum(dl.st[pi].get("rcy") or [0]) / n
            exp_rc = ln["rec"] / sl_cat * comp[side] / n
            exp_y = ln["rec_yd"] / sl_yd * pyds[side] / n
            ratio = (rcy / rc) / (pyds[side] / comp[side])
            want = V.gain_scales([(x.get("rec"), x.get("rec_yd")) for x in C.LINES.values() if x.get("rec")],
                                 V._GAIN_K_REC)[[r for r, x in C.LINES.items() if x.get("rec")].index(role)]
            if abs(rc - exp_rc) > 0.25:          # ~4 SE at 1,200 games; the 5,000-game check reads <= 0.05
                bad.append((p["f"], "catches", round(rc, 2), round(exp_rc, 2)))
            if abs(rcy - exp_y) > max(2.5, 0.08 * exp_y):
                bad.append((p["f"], "rec yds", round(rcy, 1), round(exp_y, 1)))
            if abs(ratio / want - 1) > 0.08:
                bad.append((p["f"], "yds a catch ratio", round(ratio, 3), round(want, 3)))
        fails[name] = bad
    first_caught = any("RB1" in f[0] and f[1] == "rec yds" for f in fails["first"]) and \
        any("WR1" in f[0] and f[1] == "rec yds" for f in fails["first"])
    ck(f"VP7 every receiver's mean is his Sleeper share ({n} games, both teams): catches within 0.25 a game of his share "
       "of the team's, receiving yards within 2.5 yards or 8% of his share of the team's, yards a catch within 8% of his "
       "own (shrunk) ratio to the team's -- and the first version (every catch the team's average gain) FAILS it on "
       "the lead back and the lead receiver, so this check would have caught it",
       not fails["tilt"] and first_caught, str({k: v[:4] for k, v in fails.items()}))


def _logged(E, hp, ap, T, seed):
    lg = []
    E.play_game(hp, ap, random.Random(seed), T, log=lg)
    return lg


def run(ck):
    import dk_scoring
    import errlog
    import nfl_deep_sim as E
    import nfl_viewer as V
    from guards_viewer import _patched, _profiles, _sandbox, _stub_rows
    T = E.tables()
    mats = _profiles(E, T)

    # ==== VP1: scoring ===================================================================================
    qb = {"py": 312, "ptd": 3, "pi": 1, "ra": 6, "ry": 104, "rtd": 1, "fl": 1}
    wr = {"rc": 9, "rcy": 100, "rctd": 2, "ktd": 1, "tg": 12}
    edge = {"py": 299, "ry": 99, "rcy": 99}
    kick = {"fg39": 2, "fg49": 1, "fg50": 1, "xpm": 3, "fga": 5, "fgm": 4, "xpa": 3}
    # by hand: 312 x 0.04 = 12.48, 3 x 4, -1, 104 x 0.1 = 10.4, 6, -1, +3 (300), +3 (100 rushing) = 44.88
    #          9 + 100 x 0.1 + 2 x 6 + 6 (return TD) + 3 (100 receiving) = 40.00
    #          299 x 0.04 + 99 x 0.1 x 2 = 11.96 + 19.8 = 31.76, no bonus at 299 / 99
    #          2 x 3 + 4 + 5 + 3 = 18
    scored = {"pass_yd", "pass_td", "pass_300", "int", "rush_yd", "rush_td", "rush_100", "rec", "rec_yd", "rec_td",
              "rec_100", "return_td", "fumble_lost"}
    refused = False
    try:
        V._cents({"x": 0.045})
    except ValueError:
        refused = True
    ck("VP1 DraftKings classic per line in integer hundredths, by hand: 312 passing yards, 3 TD, an interception, "
       "104 rushing yards and a TD, a lost fumble = 44.88 (both bonuses); 9 catches for exactly 100 yards, 2 TD and a "
       "return TD = 40.00 (100 pays); 299 / 99 / 99 yards pay no bonus (31.76); a kicker's 2 short, one 40-49, one 50+ "
       "and 3 tries = 18; every NFL_OFF category is scored or named as dealt to nobody (2-pt, fumble-recovery TD); a "
       "table value that is not a whole number of hundredths is refused",
       V.dk_off_c(qb) == 4488 and V.dk_off_c(wr) == 4000 and V.dk_off_c(edge) == 3176 and V.dk_kick_c(kick) == 1800
       and V.dk_off_c({}) == 0 and set(dk_scoring.NFL_OFF) == scored | {"two_point", "fum_rec_td"} and refused,
       str((V.dk_off_c(qb), V.dk_off_c(wr), V.dk_off_c(edge), V.dk_kick_c(kick))))

    # the same scorers as the DFS boards', game by game (numpy on the dev box and the PC)
    try:
        import numpy as np
        import nfl_dfs_engine as NE
    except ImportError:
        np = None
    if np is not None:
        rng = random.Random(7)
        lines = [{"py": rng.randint(-5, 460), "ptd": rng.randint(0, 5), "pi": rng.randint(0, 3), "ry": rng.randint(-9, 190),
                  "rtd": rng.randint(0, 3), "rc": rng.randint(0, 14), "rcy": rng.randint(-4, 210),
                  "rctd": rng.randint(0, 3), "fl": rng.randint(0, 2)} for _ in range(3000)]
        lines += [{"py": 300}, {"py": 299}, {"ry": 100}, {"rcy": 100}, {"rcy": 99}]
        mp = {"py": "pass_yd", "ptd": "pass_td", "pi": "int", "ry": "rush_yd", "rtd": "rush_td", "rc": "rec",
              "rcy": "rec_yd", "rctd": "rec_td", "fl": "fum"}
        comp = {mp[k]: np.asarray([ln.get(k, 0) for ln in lines], dtype=np.int64) for k in mp}
        ref = NE.dk_offense(comp, len(lines))
        off_ok = all(abs(V.dk_off_c(ln) / 100 - float(r)) < 1e-9 for ln, r in zip(lines, ref))
        games = [E.play_game(mats[i % 3][0], mats[i % 3][1], random.Random(9000 + i), T) for i in range(1500)]
        bx = {s: {k: np.asarray([g[s][k] for g in games], dtype=np.int64)
                  for k in ("pts", "td_def", "sacks", "int", "fum_lost", "td_ret", "blk", "fg_0_39", "fg_40_49", "fg_50p",
                            "xp_made")} for s in ("h", "a")}
        for s in ("h", "a"):
            bx[s]["safety_conceded"] = np.asarray([g[s]["ends"]["safety"] for g in games], dtype=np.int64)
        d_ref = NE.dk_dst(bx["h"], bx["a"])
        pa_ref = NE.off_points(bx["a"], bx["h"])
        k_ref = NE.dk_kicker(bx["h"])
        dst_ok = all(V.dst_points(g["h"], g["a"]) == (int(d), int(p)) for g, d, p in zip(games, d_ref, pa_ref))
        kk_ok = all(V.dk_kick_c({"fg39": g["h"]["fg_0_39"], "fg49": g["h"]["fg_40_49"], "fg50": g["h"]["fg_50p"],
                                 "xpm": g["h"]["xp_made"]}) == round(100 * float(k)) for g, k in zip(games, k_ref))
        varied = len({int(d) for d in d_ref}) > 8 and any(g["a"]["td_ret"] for g in games)
        ck("VP1 the same points as the DFS boards' own scorers: 3,005 random lines (bonus edges included) equal "
           "nfl_dfs_engine.dk_offense exactly; on 1,500 engine games the D/ST (points allowed by the owner's "
           "2026-11-26 rule, sacks, takeaways, return TDs, safeties, blocks) equals dk_dst / off_points and the kicker "
           "equals dk_kicker, game by game",
           off_ok and dst_ok and kk_ok and varied, str((off_ok, dst_ok, kk_ok, varied)))
    else:
        ck("VP1 (skipped for a stated reason: numpy is not installed here, so nfl_dfs_engine's scorers cannot run; "
           "the dev box and CI have it) the same points as the DFS boards' own scorers", True)

    # ==== VP2: per game, then summarised -- the definition on a hand-made deal ===========================
    players = [{"n": "Q.B", "f": "Q B", "p": "QB", "t": 0}]
    roles = [{"qb": 0, "k": None}, {"qb": None, "k": None}]
    d = V.PlayerDeal(players, roles, ("GB", "CAR"), {}, 2026, 9, 4)
    for i, py in enumerate((280, 280, 320, 320)):
        d.st[0]["py"] = d.st[0].get("py") or d._z()
        d.st[0]["py"][i] = py
        d.fp[0][i] = V.dk_off_c({"py": py})
    d.seen = 4
    sm = d.summary(0)
    rec = sm["players"][0]
    # games: 11.20, 11.20, 15.80 (12.80 + 3), 15.80 -> mean 13.50, median 13.50; FP of the mean line (300 yards)
    # would be 15.00 -- the bonus is paid in the games that reach 300, never on a mean
    ck("VP2 points are scored game by game, then summarised: a passer at 280 / 280 / 320 / 320 yards averages 13.50 "
       "(the 300-yard bonus in half the games), never 15.00 (points of his 300-yard mean line); the median is the "
       "textbook one (halfway between the two middle games), the 10th / 90th the DFS boards' order statistic, the "
       "chance of 15+ a count",
       rec["fp"][:2] == [13.5, 13.5] and V.dk_off_c({"py": 300}) == 1500 and rec["fp"][2] == 11.2 and rec["fp"][5] == 15.8
       and rec["ge"][1] == 50.0 and rec["s"]["py"] == [300.0, 300.0], json.dumps(rec))

    # ==== the piece, against a brute force from the logs ==================================================
    teams = ("GB", "CAR")
    hp, ap = mats[1]
    n = 300
    with _sandbox():
        with _patched((V, "flavor", lambda season: ({}, 0))):
            rows = _stub_rows()
            ko = time.time() + 86400
            piece = V.build_game(2026, 9, "GB", "CAR", ko, "Packers", "Panthers", by="test",
                                 rows=rows, profs={"GB": hp, "CAR": ap}, T=T, n=n)
            piece2 = V.build_game(2026, 9, "GB", "CAR", ko, "Packers", "Panthers", by="test",
                                  rows=rows, profs={"GB": hp, "CAR": ap}, T=T, n=n)
    pl, ro = V.rosters(rows, teams)
    fp, st, boxes, logged_fum = _brute(V, E, T, hp, ap, pl, ro, teams, n, 2026, 9)
    pd = piece["pdist"]
    bad = []
    for r in pd["players"]:
        vals = fp[r["i"]]
        srt = sorted(vals)
        want = [round(sum(vals) / n, 2), statistics.median(vals)] + [srt[min(n - 1, int(f * n))] for f in V.PD_PCTS]
        if any(abs(a - b) > 1e-9 for a, b in zip(r["fp"], want)):
            bad.append((r["i"], "fp", r["fp"], want))
        ge = [round(100.0 * sum(1 for v in vals if v >= t - 1e-9) / n, 1) for t in V.FP_THRESHOLDS]
        if r["ge"] != ge:
            bad.append((r["i"], "ge", r["ge"], ge))
        for s, mm in r["s"].items():
            col = st[r["i"]][s]
            if mm != [round(sum(col) / n, 2), statistics.median(col)]:
                bad.append((r["i"], s, mm))
        for s, col in st[r["i"]].items():
            if any(col) and s not in r["s"]:
                bad.append((r["i"], s, "missing"))
    kept = {r["i"] for r in pd["players"]}
    never = [pi for pi in fp if pi not in kept and (any(fp[pi]) or any(any(c) for c in st[pi].values()))]
    ck(f"VP2 every kept player's points mean, median, 10th-95th and chance of 10-30, and every stat's mean and median, "
       f"equal a brute force over all {n} games -- each replayed from its seed, named by tell, folded and scored here, "
       "independently of the build's own fold and scorer; nobody ever credited is left out",
       not bad and not never and len(pd["players"]) >= 10, str((bad[:4], never)))

    # ==== VP3: conservation ===============================================================================
    cons_bad, fum_quirk = [], [0, 0]
    for i, (h, a, lines) in enumerate(boxes):
        for side, b in ((0, h), (1, a)):
            tot = {}
            for pi, ln in lines.items():
                if pl[pi]["t"] == side:
                    for s, v in ln.items():
                        tot[s] = tot.get(s, 0) + v
            want = {"pa": b["pass_att"], "pc": b["comp"], "py": b["pass_yds"], "ptd": b["td_pass"], "pi": b["int"],
                    "tg": b["pass_att"], "rc": b["comp"], "rcy": b["pass_yds"], "rctd": b["td_pass"],
                    "ra": b["rush_att"] + b["kneels"], "ry": b["rush_yds"] - b["kneels"], "rtd": b["td_rush"],
                    "fgm": b["fg_made"], "fga": b["fg_att"], "xpm": b["xp_made"]}
            for s, v in want.items():
                if tot.get(s, 0) != v:
                    cons_bad.append((i, side, s, tot.get(s, 0), v))
            if tot.get("ktd", 0) + tot.get("dtd", 0) != b["td_ret"]:
                cons_bad.append((i, side, "ret"))
            fum_quirk[side] += b["fum_lost"] - logged_fum[i][side]
            if tot.get("fl", 0) != logged_fum[i][side]:
                cons_bad.append((i, side, "fl vs logged"))
    un = pd["check"]["unassigned"]
    quirk_ok = all(un[s].get("fl", 0) == fum_quirk[s] and set(un[s]) <= {"fl"} for s in (0, 1))
    # a club with no ball carrier: the units are reported, never lost
    rows_nocar = ([dict(r, stats={k: v for k, v in (r.get("stats") or {}).items() if k != "rush_att"})
                   if r["team"] == "CAR" else r for r in rows[0]], rows[1], rows[2])
    with _sandbox():
        with _patched((V, "flavor", lambda season: ({}, 0))):
            p_nocar = V.build_game(2026, 9, "GB", "CAR", time.time() + 86400, rows=rows_nocar,
                                   profs={"GB": hp, "CAR": ap}, T=T, n=120)
    un2 = p_nocar["pdist"]["check"]["unassigned"][1]
    ck(f"VP3 conservation in every game ({n}): each side's passing, targets, catches, receiving yards and TDs, carries "
       "and rushing yards with the kneel-downs in, rushing TDs, kicking and return TDs are exactly its named players' "
       "sum; lost fumbles equal the logged ones, and the build's unassigned count is exactly the engine's fumbles "
       "counted on a play logged as a safety; a club with no ball carrier reports its carries as unassigned",
       not cons_bad and quirk_ok and pd["check"]["games"] == n and un2.get("ra", 0) > 0 and un2.get("ry", 0) != 0,
       str((cons_bad[:4], un, fum_quirk, un2)))
    # the team rows: offence points are the sum of the side's offensive players, every game
    tm_bad = []
    for side in (0, 1):
        offs = [sum(fp[pi][i] for pi in fp if pl[pi]["t"] == side and pl[pi]["p"] != "K") for i in range(n)]
        ks = [sum(fp[pi][i] for pi in fp if pl[pi]["t"] == side and pl[pi]["p"] == "K") for i in range(n)]
        t = pd["team"][side]
        if abs(t["off_fp"][0] - round(sum(offs) / n, 2)) > 1e-9 or abs(t["off_fp"][1] - statistics.median(offs)) > 1e-6:
            tm_bad.append(("off", side, t["off_fp"], round(sum(offs) / n, 2)))
        if abs(t["k_fp"][0] - round(sum(ks) / n, 2)) > 1e-9:
            tm_bad.append(("k", side))
        pts = [b[side]["pts"] for b in boxes]
        dst = [V.dst_points(b[side], b[1 - side])[0] for b in boxes]
        if t["pts"][:2] != [round(sum(pts) / n, 2), statistics.median(pts)] or \
                t["dst_fp"][:2] != [round(sum(dst) / n, 2), statistics.median(dst)]:
            tm_bad.append(("pts/dst", side))
        if t["pts"][2] != boxes[piece["sims"][0]["i"]][side]["pts"]:
            tm_bad.append(("typical", side))
    ck("VP3 the median team outcome is the team's own: points, D/ST and kicker points over every game, the offence's "
       "points the sum of its players' in each game, the typical game's value its own box's",
       not tm_bad, str(tm_bad[:3]))

    # ==== VP4: the shown games are draws from the distributions =========================================
    shown_bad = []
    for k_, sim in enumerate(piece["sims"]):
        gm = json.loads(piece["games"][k_])
        i = sim["i"]
        for spi, v in gm["pl"].items():
            pi = int(spi)
            want_s = {s: c[i] for s, c in st[pi].items() if c[i]}
            srt = sorted(fp[pi])
            lo = sum(1 for x in srt if x < fp[pi][i] - 1e-9)
            eq = sum(1 for x in srt if abs(x - fp[pi][i]) <= 1e-9)
            if abs(v["fp"] - fp[pi][i]) > 1e-9 or v["s"] != want_s or v["r"] != round(100.0 * (lo + 0.5 * eq) / n, 1):
                shown_bad.append((k_, pi, v, fp[pi][i], want_s))
        if gm["tm"][0]["pts"] != boxes[i][0]["pts"] or gm["tm"][1]["dst_fp"] != V.dst_points(boxes[i][1], boxes[i][0])[0]:
            shown_bad.append((k_, "tm"))
    far = [r for r in pd["players"] if abs(json.loads(piece["games"][0])["pl"][str(r["i"])]["r"] - 50) >= 15]
    raised = False
    with _sandbox():
        with _patched((V, "flavor", lambda season: ({}, 0)),
                      (V.PlayerDeal, "line", lambda self, pi, i: {"py": -1})):
            try:
                V.build_game(2026, 9, "GB", "CAR", time.time() + 86400, rows=rows, profs={"GB": hp, "CAR": ap}, T=T, n=60)
            except RuntimeError:
                raised = True
    strip = lambda p: {k: v for k, v in p.items() if k not in ("built_ts", "sim_s")}   # noqa: E731
    ck("VP4 every shown game is game i of the distributions: each player's points, line and percentile in it equal the "
       "brute force at that index (the typical game's too, whose players sit away from their own medians -- "
       f"{len(far)} of {len(pd['players'])} 15+ points of percentile off the 50th here); a build whose shown line "
       "differs from the deal's is refused; two builds are identical",
       not shown_bad and raised and strip(piece) == strip(piece2) and len(far) >= 1,
       str((shown_bad[:3], raised, [k_ for k_ in piece if piece[k_] != piece2.get(k_)])))
    sums0, downs0, *_ = V.simulate_matchup(hp, ap, 2026, 9, T, n=150, k_random=1)
    dd = V.PlayerDeal(pl, ro, teams, {}, 2026, 9, 150)
    sums1, downs1, *_ = V.simulate_matchup(hp, ap, 2026, 9, T, n=150, k_random=1, deal=dd)
    ck("VP4 the deal never moves a game: the 150 games' coordinates and the per-down table are identical with and "
       "without it (it reads each finished log and box, on its own generator)",
       sums0 == sums1 and downs0.table(150) == downs1.table(150) and dd.seen == 150)

    # ==== VP5: size ======================================================================================
    fx = json.load(open(os.path.join(_ROOT, "research", "data", "fixtures", "sleeper_w8_gb_car.json")))
    real = (fx["offence"], fx["idp"], fx["k"])
    notes = []
    with _sandbox():
        with _patched((V, "flavor", lambda season: ({}, 0))):
            p_real = V.build_game(2026, 9, "GB", "CAR", time.time() + 86400, rows=real, profs={"GB": hp, "CAR": ap},
                                  T=T, n=600)
            with _patched((V, "PD_MAX", 500), (errlog, "note", lambda code, *a, **k: notes.append((code, k.get("msg"))))):
                p_small = V.build_game(2026, 9, "GB", "CAR", time.time() + 86400, rows=real,
                                       profs={"GB": hp, "CAR": ap}, T=T, n=60)
    js_real = len(json.dumps(p_real["pdist"], separators=(",", ":")))
    per = js_real / max(1, len(p_real["pdist"]["players"]))
    size_p = len(pickle.dumps(p_real, protocol=pickle.HIGHEST_PROTOCOL))
    ck(f"VP5 the size bounds: on Sleeper's real week-8 GB / CAR cut the head's player block is {js_real:,} bytes "
       f"({per:.0f} a player, {len(p_real['pdist']['players'])} players) under PD_MAX {V.PD_MAX:,} with room for 40+ "
       f"players, the whole piece {size_p:,} under PIECE_MAX; a block over the bound is dropped with a reason and "
       "ledgered NFLV-pdsize, the games kept",
       js_real <= V.PD_MAX and per * 40 <= V.PD_MAX and size_p <= V.PIECE_MAX
       and "error" in p_small["pdist"] and "players" not in p_small["pdist"] and len(p_small["games"]) == V.K_RANDOM + 1
       and any(c == "NFLV-pdsize" for c, _m in notes), str((js_real, per, size_p, p_small["pdist"], notes[:2])))

    # ==== VP7: who gained the yards ======================================================================
    _vp7(ck, V, E, T)

    # ==== VP6: the screen ================================================================================
    js_path = os.path.join(_ROOT, "static", "nflview.js")
    js = open(js_path, encoding="utf-8").read()
    words = ("It is not each player's median", "Median team outcome", "Player median and mean",
             "another sim", "The typical game", "Not a calibrated real-world rate",
             "The deep engine as the viewer plays it", "Not tested against real games",
             "research/reports/nfl_dfs_engine.md", "research/reports/nfl_viewer.md section 11",
             "his own projected yards a catch", "within about 2 yards a game of his Sleeper share",
             "Medians do not add up", '["players", "Players"]')
    missing = [w for w in words if w not in js]
    report = open(os.path.join(_ROOT, "research", "reports", "nfl_viewer.md"), encoding="utf-8").read()
    ck("VP6 the Players tab keeps four things apart in words -- this game (the typical one or another sim), the typical "
       "game (nearest the TEAM medians, NOT each player's median), the median team outcome, each player's own median "
       "and mean -- names the engine (the deep engine as the viewer plays it), says modelled and untested, cites the "
       "DFS boards' tested deal and the development check, whose section exists",
       not missing and "## 11." in report and "nfl_viewer_players_check.py" in report, str(missing))
    node_ok, node_out = None, ""
    if shutil.which("node"):
        evil = "<img src=x onerror=alert(1)>"
        head = json.loads(json.dumps({k_: v_ for k_, v_ in p_real.items() if k_ != "games"}))
        head.update(k=0, home="GB", away="CAR")
        bad_head = json.loads(json.dumps(head))
        bad_head["players"] = [dict(p, n=evil, p=p["p"]) for p in bad_head["players"]]
        bad_head["home"], bad_head["away"] = evil, evil
        bad_head["pdist"]["check"]["unassigned"] = [{"ra": evil}, {}]
        game = json.loads(p_real["games"][0])
        game2 = json.loads(p_real["games"][2])
        tmpd = tempfile.mkdtemp()
        dp = os.path.join(tmpd, "d.json")
        with open(dp, "w") as fh:
            json.dump({"head": head, "bad": bad_head, "game": game, "game2": game2,
                       "old": dict(head, pdist=None), "err": dict(head, pdist={"v": 1, "error": evil})}, fh)
        harness = (
            "const vm = require('vm'); const fs = require('fs');"
            f"const src = fs.readFileSync({json.dumps(js_path)}, 'utf8');"
            f"const D = JSON.parse(fs.readFileSync({json.dumps(dp)}, 'utf8'));"
            "const noop = () => {};"
            "const ctx = {document: {addEventListener: noop, getElementById: () => null, body: {classList: {add: noop,"
            " remove: noop}}}, performance: {now: () => 0}, requestAnimationFrame: noop, cancelAnimationFrame: noop,"
            " setTimeout: noop, clearTimeout: noop, console, __D: D};"
            "vm.createContext(ctx);"
            "vm.runInContext(src + `;\nconst out = {};"
            " const set = (h, g) => { _NV.head = h; _NV.gpl = g.pl; _NV.gtm = g.tm; _NV.gdr = g.dst_r; };"
            " set(__D.head, __D.game); _NV.pexp = new Set(Object.keys(__D.game.pl).concat(['d0', 'd1']));"
            " out.typ = _nvPlayers();"
            " for (const key of ['name', 'mean', 'med', 'p10', 'p90', 'ge', 'game', 'rcy', 'py']) {"
            "   _NV.psort = {key, dir: -1}; _NV.pteam = '1'; out['s_' + key] = _nvPlayers(); }"
            " _NV.psort = {key: 'mean', dir: -1}; _NV.pteam = 'both';"
            " const h2 = Object.assign({}, __D.head, {k: 2}); set(h2, __D.game2); out.rand = _nvPlayers();"
            " set(__D.bad, __D.game); out.bad = _nvPlayers();"
            " set(__D.old, __D.game); out.old = _nvPlayers(); set(__D.err, __D.game); out.err = _nvPlayers();"
            " set(__D.head, __D.game); const rs = _nvPRows();"
            " const qb = rs.find((x) => x.pos === 'QB'), ds = rs.find((x) => x.pos === 'DST');"
            " globalThis.__brk = [_nvPBreak(qb, {pos: 'QB'}, 'Typical game'), _nvPBreak(ds, {pos: 'DST'}, 'Typical game')];"
            " globalThis.__out = out;`, ctx);"
            "const o = ctx.__out; const all = Object.values(o).join('');"
            "console.log(JSON.stringify({raw: /<img/i.test(o.bad + o.err), nan: /NaN|undefined|Infinity/.test(all),"
            " typ: o.typ.includes('Typical game') && o.typ.includes('percentile') && o.typ.includes('D/ST'),"
            " rand: o.rand.includes('This sim') && o.rand.includes('another sim (2)'),"
            " old: o.old.includes('next build'), err: o.err.includes('missing from this build'),"
            " sorted: o.s_name !== o.s_mean, rows: (o.typ.match(/nv-prow/g) || []).length,"
            " labels: ctx.__brk[0].includes('Pass att') && ctx.__brk[0].includes('Sacked') && !/Points allowed|Takeaways/"
            ".test(ctx.__brk[0]) && (ctx.__brk[1].match(/Points allowed/g) || []).length === 1"
            " && !ctx.__brk[1].includes('Pass att')}));")
        try:
            r = subprocess.run(["node", "-e", harness], capture_output=True, text=True, timeout=60)
            node_out = (r.stdout + r.stderr)[-700:]
            res = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
            node_ok = bool(res) and not res["raw"] and not res["nan"] and res["typ"] and res["rand"] and res["old"] \
                and res["err"] and res["sorted"] and res["rows"] == len(p_real["pdist"]["players"]) + 2 \
                and res["labels"]
        except Exception as e:          # node present but the harness broke: a failure, not a skip
            node_ok, node_out = False, repr(e)
        finally:
            shutil.rmtree(tmpd, ignore_errors=True)
    no_node = "" if shutil.which("node") else \
        "(skipped for a stated reason: node is not on this machine's path; CI's runner has it) "
    ck(no_node + "VP6 under node the real Players render, every row expanded and every sort key and team filter "
       "tried, writes no NaN or undefined, one row a kept player plus both D/STs, says 'Typical game' with each "
       "player's percentile or 'This sim' on another sim, writes no raw name, team or reason, and an old piece "
       "without the block (or a dropped one) says why; a quarterback's breakdown reads pass attempts and times sacked, "
       "a D/ST's points allowed, sacks and takeaways (the same keys, labelled by the row: the first build read a "
       "quarterback's attempts as 'Points allowed'),",
       node_ok is not False, node_out)
    _vp8(ck)


def _vp8(ck):
    """VP8: the header names which run made each score (an outside review, KC @ LAR 2026-12-03: the header read
    KC 24.3 - 20.6 LAR from the board's deep run and the Players tab 24.4 - 21.0 from the viewer's own games,
    unlabelled). With the two runs' means apart the header shows both and says they are separate runs; with them
    equal to the shown decimal it adds nothing. Run on the real render under node, no piece built."""
    js_path = os.path.join(_ROOT, "static", "nflview.js")
    if not shutil.which("node"):
        ck("(skipped for a stated reason: node is not on this machine's path; CI's runner has it) VP8 the header "
           "names the board's run and the viewer's own games", True)
        return
    out, err = None, ""
    tmpd = tempfile.mkdtemp()
    try:
        cases = []
        for vh, va in ((21.04, 24.41), (20.62, 24.29)):          # apart (tonight's); equal to one decimal
            head = {"home": "LAR", "away": "KC", "home_name": "Rams", "away_name": "Chiefs", "n_sims": 5000,
                    "k": 0, "sims": [{"kind": "typical", "summary": [-3]}], "built_ts": 1796300000,
                    "pdist": {"team": [{"pts": [vh, 21, 20]}, {"pts": [va, 24, 27]}]}}
            cases.append({"head": head, "card": {"p_home_deep": 0.387, "exp_home_deep": 20.6,
                                                 "exp_away_deep": 24.3, "deep_n_sims": 5000}})
        dp = os.path.join(tmpd, "d.json")
        with open(dp, "w") as fh:
            json.dump(cases, fh)
        harness = (
            "const vm = require('vm'); const fs = require('fs');"
            f"const src = fs.readFileSync({json.dumps(js_path)}, 'utf8');"
            f"const cases = JSON.parse(fs.readFileSync({json.dumps(dp)}, 'utf8'));"
            "const noop = () => {}; const res = [];"
            "for (const c of cases) {"
            " const ctx = {document: {addEventListener: noop, getElementById: () => null,"
            "  body: {classList: {add: noop, remove: noop}}}, performance: {now: () => 0},"
            "  requestAnimationFrame: noop, cancelAnimationFrame: noop, setTimeout: noop, clearTimeout: noop,"
            "  console, __c: c};"
            " vm.createContext(ctx);"
            " vm.runInContext(src + `;\\n_NV.el = {innerHTML: '', querySelector: () => null, querySelectorAll: () => [],"
            "  classList: {add() {}, remove() {}, contains() { return false; }}};"
            "  _NV.g = __c.card; _NV.head = __c.head; _NV.ev = []; _NV.i = 0; _NV.box = null;"
            "  try { _nvRender(); } catch (e) {} globalThis.__h = _NV.el.innerHTML;`, ctx);"
            " const h = String(ctx.__h || ''); const i = h.indexOf('nv-sub\">The board'); res.push(h.slice(i, i + 900)); }"
            "console.log(JSON.stringify(res));")
        r = subprocess.run(["node", "-e", harness], capture_output=True, text=True, timeout=60)
        err = (r.stdout + r.stderr)[-600:]
        out = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
    except Exception as e:
        err = repr(e)
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
    ok = bool(out) and len(out) == 2
    if ok:
        apart, same = out
        ok = ("the board's own run" in apart and "KC 24.3 – 20.6 LAR" in apart
              and "this viewer's own 5,000 games average KC 24.4 – 21.0 LAR" in apart
              and "separate run" in apart and "neither the card's headline" in apart
              and "the board's own run" in same and "this viewer's own" not in same)
    ck("VP8 the header names which run made each score: the board's deep run (its own run) and, when its expected "
       "score differs from the viewer's own games at the shown decimal, the viewer's own average beside it as a "
       "separate run of the same engine (KC @ LAR read 24.3 - 20.6 against 24.4 - 21.0, unlabelled); equal to the "
       "decimal, nothing is added; the line says it is neither the card's headline nor the DFS boards' level",
       ok, f"{err} {out}")



if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
