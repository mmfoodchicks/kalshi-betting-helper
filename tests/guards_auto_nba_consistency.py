"""Guards for the NBA projection engine's internal consistency (2026-12-16; section NC; the owner's handoff, Phase
2.7: "Regulation minutes sum to 240 ... Overtime adds the appropriate minutes ... Double-double and triple-double
bonuses are applied correctly ... Discrete statistics remain physically plausible ... Fantasy scoring and team totals
must be generated consistently").

What the audit found (2026-12-16, read-only, reproduced): minutes, scoring, bonuses and the quarter-point packing
hold exactly (DF1, DF2, DF4, DF14 and the NW pack check already pin most of it); the engine has NO team score, no
made field goals and no game outcome, so "player points sum to team points", "assists <= eligible field goals" and
"one shared result" have nothing to hold -- only rates of impossible worlds to watch; and ONE defect: overtime adds
its 25 team-minutes a period but no production, because the usage-conservation factor (expected volume / this
world's volume) ^ eta, eta = 1, scales an overtime world's 10% larger volume straight back (both teams' fantasy
points -0.2% in a one-period world where the minutes are +10.4%; a player's p95 about half a point low, a stack's
p95-p99 1-4 points). `simulate` is frozen by the fill registrations (DF14 pins its source), so the fix is a
registered change -- NC1 pins today's behaviour as a KNOWN LIMIT so it cannot move silently.

The engine keeps only each man's fantasy points a world, so these checks read an IN-MEMORY instrumented copy of
simulate / simulate_capped's own source (two inserted lines that record each world's box line and overtime count;
nba_dfs_proj.py is never edited), first held equal to the engine draw for draw. Rosters: two 10-man teams at
league-typical rates on the committed fits (nba_matchup.params()'s dispersions and minutes nodes, nba_dfs_proj
.params()'s copula, scripts, conservation and overtime). Seeded, so every figure is the same on every run.

  NC0  the instrumented copy IS the engine (fantasy points and minutes, draw for draw, both functions)
  NC1  overtime production, a KNOWN LIMIT: one-period worlds score within 2% of regulation worlds under the
       committed eta, and 8%+ more with the conservation term off -- a registered fix flips the first half
  NC2  the scoring identity on the lines the engine drew: stored fantasy points == dk_score(line), a man with no
       line scores 0.0, points never under 3 x threes, every score a multiple of 0.25
  NC3  the quarter-point packing at the int16 / int32 boundary (both packers), and a lineup's simulated total with
       a captain equal from int32 quarter points and from floats
  NC4  a plausibility tripwire on the largest lines (a broken count table, not a calibration test)
  NC5  cross-team accounting as measured ceilings: team-worlds with more steals than the opponent's turnovers, and
       with more assists than the most field goals the team's points allow
  NC6  NC2 and the packing again under a minutes limit, the limit and 240 held in every world

    python3 tests/guards_auto_nba_consistency.py      # exits 1 on any failed check
"""
import array
import inspect
import os
import random
import sys
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# (minutes, starter, then per 36 minutes: pts, reb, ast, 3pm, stl, blk, tov) -- a typical rotation: a team of about
# 111 points, 46 rebounds, 25 assists a game
ROSTER = [(36, 1, 27.0, 6.0, 8.5, 2.8, 1.3, 0.4, 3.4), (34, 1, 21.0, 5.0, 4.5, 2.6, 1.1, 0.5, 2.2),
          (32, 1, 15.0, 6.5, 3.0, 1.9, 1.0, 0.6, 1.5), (30, 1, 13.0, 9.0, 2.2, 0.9, 0.8, 1.2, 1.5),
          (28, 1, 12.5, 11.5, 2.0, 0.1, 0.7, 1.9, 1.8), (22, 0, 16.0, 4.5, 4.5, 2.3, 1.1, 0.3, 2.0),
          (20, 0, 13.0, 5.5, 2.5, 2.0, 0.9, 0.5, 1.4), (16, 0, 12.0, 8.5, 1.8, 0.6, 0.7, 1.3, 1.5),
          (12, 0, 12.0, 4.5, 3.5, 1.8, 1.0, 0.3, 1.6), (10, 0, 11.0, 6.0, 2.0, 1.2, 0.8, 0.6, 1.3)]
NP_ = len(ROSTER)
N_MAIN, N_OT, N_CAP, N_SAME = 2500, 1500, 1200, 250
# NC4's marks: past every line the audit's 12,000 worlds drew (74 points, 30 rebounds, 25 assists, 16 threes -- the
# NBA record is 14 -- 9 steals, 11 blocks) and far short of what a broken table gives
MARKS = {"pts": 100, "reb": 40, "ast": 30, "tpm": 18, "stl": 12, "blk": 14, "tov": 18}
# NC5's ceilings: measured 0.42-0.50% (steals) and 0.00-0.07% (assists) of team-worlds over 12,000 worlds
STEAL_CEIL, AST_CEIL = 0.02, 0.005
# ... and the link that keeps them rare: a team's steals move with the opponent's turnovers through the copula's
# cross-floor block (measured +0.60 to +0.63; with the block lost it is ~0 and the ceilings alone do not see it)
STEAL_TOV_CORR_MIN = 0.35


def _instrument(X, fn):
    """`fn` (simulate or simulate_capped) rebuilt from its own source with each world's line and overtime count
    recorded: res[(side, i)]["lines"][w] = (3pm, other points, reb, ast, stl, blk, tov), res["_ot"][w]."""
    src = inspect.getsource(fn)
    a = "                fp, dd, td = _score7(*y)\n"
    b = "        worlds.append(ms)\n"
    if src.count(a) != 1 or src.count(b) != 1:
        raise AssertionError(f"{fn.__name__}'s source no longer has the two lines the recorder hangs on")
    src = src.replace(a, a + "                r.setdefault('lines', {})[w] = tuple(y)\n")
    src = src.replace(b, b + "        res.setdefault('_ot', []).append(k_ot)\n")
    ns = dict(X.__dict__)
    exec(compile(src, f"<instrumented {fn.__name__}>", "exec"), ns)
    return ns[fn.__name__]


def _teams(X, NM, P):
    disp = {s: tuple(P["disp"][s][:2]) for s in X.STATS}
    _ship, mm = NM._shipped(P)
    out = []
    for side in (0, 1):
        t = []
        for i, row in enumerate(ROSTER):
            m, st = row[0], row[1]
            rate = {k: v / 36.0 for k, v in zip(("pts", "reb", "ast", "tpm", "stl", "blk", "tov"), row[2:])}
            nodes = list(NM.min_nodes(float(m), P, "min_dist6" if mm == "m6" else "min_dist"))
            t.append(X.Part(("p", side * 100 + i), side, float(m), nodes, 0.93 if st else 0.85, rate=rate, disp=disp,
                            out=True, st_e=float(st)))
        out.append(t)
    return out


def _line(y):
    return {"pts": 3 * y[0] + y[1], "tpm": y[0], "reb": y[2], "ast": y[3], "stl": y[4], "blk": y[5], "tov": y[6]}


def _identity(X, res, n):
    """(lines read, bad): a stored score that is not dk_score of its line, a man with no line not at 0.0, points
    under 3 x threes, a score off the quarter lattice, or a pack that does not give the scores back."""
    bad, lines = [], 0
    for s in (0, 1):
        for i in range(NP_):
            r = res[(s, i)]
            got = r.get("lines") or {}
            for w, y in got.items():
                lines += 1
                ln = _line(y)
                if X.dk_score(ln) != r["fp"][w] or ln["pts"] < 3 * ln["tpm"] or min(y) < 0:
                    bad.append(("line", s, i, w, y, r["fp"][w]))
            if any(r["fp"][w] != 0.0 for w in range(n) if w not in got):
                bad.append(("dnp", s, i))
            if any(x * 4 != int(x * 4) for x in r["fp"]):
                bad.append(("lattice", s, i))
            q = X.pack_worlds_q(r["fp"])
            if q.typecode != "h" or [v * X.WORLDS_SCALE for v in q] != r["fp"] or X.unpack_worlds(
                    X.pack_worlds(r["fp"])) != r["fp"]:
                bad.append(("pack", s, i))
    return lines, bad


def _ot_ratio(res, n):
    """Both teams' mean fantasy points in one-overtime worlds over regulation worlds, and the counts."""
    ot = res["_ot"]
    tot = {0: [0, 0.0], 1: [0, 0.0]}
    for w in range(n):
        if ot[w] in tot:
            tot[ot[w]][0] += 1
            tot[ot[w]][1] += sum(res[(s, i)]["fp"][w] for s in (0, 1) for i in range(NP_))
    if not tot[0][0] or not tot[1][0]:
        return None, tot[0][0], tot[1][0]
    return (tot[1][1] / tot[1][0]) / (tot[0][1] / tot[0][0]), tot[0][0], tot[1][0]


def run(ck):
    try:
        _run(ck)
    except Exception as e:
        import traceback
        ck("NC (the checks raised)", False, f"{type(e).__name__}: {e} " + traceback.format_exc()[-900:])


def _run(ck):
    import nba_dfs as N
    import nba_dfs_proj as X
    import nba_matchup as NM
    P, Xp = NM.params(), X.params()
    sim_i, cap_i = _instrument(X, X.simulate), _instrument(X, X.simulate_capped)
    T = lambda: _teams(X, NM, P)                        # fresh Parts a run: their count tables are per object
    times = {}

    # ---- NC0 the instrumented copy is the engine ---------------------------------------------------------------
    t0 = time.time()
    caps = {(0, 0): 24.0, (0, 5): 12.0}
    a = X.simulate({"parts": T()}, Xp, N_SAME, random.Random(5))
    b = sim_i({"parts": T()}, Xp, N_SAME, random.Random(5))
    c = X.simulate_capped({"parts": T()}, Xp, N_SAME, random.Random(5), caps)
    d = cap_i({"parts": T()}, Xp, N_SAME, random.Random(5), caps)
    keys = [(s, i) for s in (0, 1) for i in range(NP_)]
    same = all(a[k]["fp"] == b[k]["fp"] and a[k]["min"] == b[k]["min"] and c[k]["fp"] == d[k]["fp"]
               and c[k]["min"] == d[k]["min"] and a[k]["sums"] == b[k]["sums"] for k in keys)
    times["NC0"] = time.time() - t0
    ck("NC0 the instrumented copy of simulate and of simulate_capped (their own source, two recording lines added in "
       "memory) returns the engine's fantasy points, minutes and sums draw for draw -- what NC1-NC6 read IS the engine",
       same and len(b["_ot"]) == N_SAME and len(d["_ot"]) == N_SAME, str(same))

    # ---- NC1 overtime production: a KNOWN LIMIT ----------------------------------------------------------------
    # Overtime forced to 30% of worlds for a sample. Under the committed fit the conservation factor (expected volume
    # / this world's) ^ eta, eta = 1, cancels the extra 10.4% of minutes: an overtime world scores what a regulation
    # world does. With the term off the points follow the minutes. A REGISTERED fix (the factor measured on regulation
    # minutes; simulate is frozen by the fill registrations, DF14) FLIPS the first half: this check must then be
    # rewritten to expect about +10%, together with the engine's version and its report.
    t0 = time.time()
    Xot = dict(Xp, overtime={"p_ot": 0.30, "p_more": 0.0})
    r_on = sim_i({"parts": T()}, Xot, N_OT, random.Random(11))
    r_off = sim_i({"parts": T()}, dict(Xot, conserve=dict(Xp.get("conserve") or {}, eta=0.0)), N_OT, random.Random(11))
    on, n0, n1 = _ot_ratio(r_on, N_OT)
    off, _m0, _m1 = _ot_ratio(r_off, N_OT)
    mins_up = sum(r_on[k]["min"][w] for k in keys for w in range(N_OT) if r_on["_ot"][w] == 1) / max(1, n1) / 480.0
    times["NC1"] = time.time() - t0
    ck("NC1 overtime production, a KNOWN LIMIT (pinned so it cannot move silently): a one-period world holds 10.4% "
       "more minutes (25 a team), and under the committed conservation exponent (1.0) both teams score within 2% of a "
       "regulation world -- overtime adds minutes, not production; with the conservation term off the same worlds "
       "score 8%+ more. A registered fix flips the first half",
       (Xp.get("conserve") or {}).get("eta") == 1.0 and on is not None and off is not None and n1 >= 300
       and abs(mins_up - 530.0 / 480.0) < 1e-6 and 0.98 <= on <= 1.02 and off > 1.08,
       str(((Xp.get("conserve") or {}).get("eta"), on, off, n0, n1, mins_up)))

    # ---- NC2 / NC4 / NC5 on the committed fit ------------------------------------------------------------------
    t0 = time.time()
    res = sim_i({"parts": T()}, Xp, N_MAIN, random.Random(7))
    lines, bad = _identity(X, res, N_MAIN)
    times["NC2"] = time.time() - t0
    ck("NC2 the scoring identity on the lines the engine drew: every stored fantasy score is dk_score of its own box "
       "line (bonuses included), a man who did not play scores exactly 0.0, points are never under three times the "
       "threes, no count is negative, every score sits on DraftKings' 0.25 lattice and packs to int16 quarter points "
       "and back exactly",
       lines > 15 * N_MAIN and not bad, str((lines, bad[:4])))

    t0 = time.time()
    mx = {k: 0 for k in MARKS}
    st_bad = ast_bad = 0
    stl0, tov1 = [], []
    for w in range(N_MAIN):
        tm = []
        for s in (0, 1):
            ys = [res[(s, i)]["lines"][w] for i in range(NP_) if w in (res[(s, i)].get("lines") or {})]
            for y in ys:
                for k, v in _line(y).items():
                    if v > mx[k]:
                        mx[k] = v
            # the MOST field goals the team's points allow: every point that is not a three counted as a two
            tm.append({"stl": sum(y[4] for y in ys), "tov": sum(y[6] for y in ys), "ast": sum(y[3] for y in ys),
                       "fg": sum(y[0] + y[1] // 2 for y in ys)})
        stl0.append(tm[0]["stl"])
        tov1.append(tm[1]["tov"])
        for s in (0, 1):
            st_bad += tm[s]["stl"] > tm[1 - s]["tov"]
            ast_bad += tm[s]["ast"] > tm[s]["fg"]
    ma, mb = sum(stl0) / N_MAIN, sum(tov1) / N_MAIN
    va = sum((x - ma) ** 2 for x in stl0)
    vb = sum((y - mb) ** 2 for y in tov1)
    corr = (sum((x - ma) * (y - mb) for x, y in zip(stl0, tov1)) / (va * vb) ** 0.5) if va > 0 and vb > 0 else 0.0
    times["NC4-5"] = time.time() - t0
    ck("NC4 a plausibility tripwire (a broken count table, never a calibration test): over the run no line passes "
       + ", ".join(f"{v} {k}" for k, v in MARKS.items()) + " -- and the run is not degenerate (someone scores 45+, "
       "takes 15+ rebounds, hands out 12+ assists)",
       all(mx[k] <= MARKS[k] for k in MARKS) and mx["pts"] >= 45 and mx["reb"] >= 15 and mx["ast"] >= 12, str(mx))
    ck("NC5 cross-team accounting, measured ceilings (the engine has no team score, no made field goals and no "
       "possession: a steal is only CORRELATED with the opponent's turnover): team-worlds with more steals than the "
       f"opponent's turnovers stay under {STEAL_CEIL:.0%} (measured 0.4-0.5%), and team-worlds with more assists than "
       f"the most field goals the team's points allow under {AST_CEIL:.1%} (measured 0.0-0.1%); the link itself holds -- "
       f"a team's steals correlate {STEAL_TOV_CORR_MIN:+.2f} or more with the opponent's turnovers (measured +0.6)",
       st_bad / (2.0 * N_MAIN) < STEAL_CEIL and ast_bad / (2.0 * N_MAIN) < AST_CEIL and corr >= STEAL_TOV_CORR_MIN,
       str((st_bad, ast_bad, 2 * N_MAIN, round(corr, 3))))

    # ---- NC3 the packing's range, and a captain's lineup -------------------------------------------------------
    t0 = time.time()
    edge = [8191.75, -8192.0, 0.0, 61.25]
    over = [8192.0, -8192.25, 123.5]
    q_e, q_o = X.pack_worlds_q(edge), X.pack_worlds_q(over)
    b_e, b_o = X.pack_worlds(edge), X.pack_worlds(over)
    pack_ok = (q_e.typecode == "h" and [v * X.WORLDS_SCALE for v in q_e] == edge
               and q_o.typecode == "i" and [v * X.WORLDS_SCALE for v in q_o] == over
               and b_e[:1] == b"h" and X.unpack_worlds(b_e) == edge and list(X.unpack_worlds_q(b_e)) == list(q_e)
               and b_o[:1] == b"i" and X.unpack_worlds(b_o) == over and list(X.unpack_worlds_q(b_o)) == list(q_o))

    class _R(object):
        def __init__(self, pid):
            self.pid = pid
    fl = {0: [61.25, 10.5, 0.0, 123.5], 1: [20.0, -1.5, 33.25, 8.75]}
    placed = [("CPT", _R(0)), ("UTIL", _R(1))]
    s_f = N._lineup_sims(placed, {k: array.array("f", v) for k, v in fl.items()}, 4)
    s_i = N._lineup_sims(placed, {k: array.array("i", [int(x * 4) for x in v]) for k, v in fl.items()}, 4)
    s_h = N._lineup_sims(placed, {k: array.array("h", [int(x * 4) for x in v]) for k, v in fl.items()}, 4)
    want = sorted(1.5 * x + y for x, y in zip(fl[0], fl[1]))
    times["NC3"] = time.time() - t0
    ck("NC3 the quarter-point packing cannot clip: +/-8,191.75 points pack to int16 and back exactly, one quarter "
       "past either end packs to int32 and back exactly (both packers, and the web path's unpack agrees); a lineup's "
       "simulated total with a captain (1.5x, applied after unpacking, so it never lands off the lattice) is the same "
       "from int32 quarter points, from int16 and from floats",
       pack_ok and s_f == s_i == s_h and s_f is not None and s_f["mean"] == round(sum(want) / 4, 2)
       and s_f["p95"] == round(want[3], 2),
       str((pack_ok, s_f, s_i, s_h, want)))

    # ---- NC6 under a minutes limit -----------------------------------------------------------------------------
    t0 = time.time()
    rc = cap_i({"parts": T()}, Xp, N_CAP, random.Random(9), caps)
    lines_c, bad_c = _identity(X, rc, N_CAP)
    over_cap = worst = 0.0
    for w in range(N_CAP):
        k = rc["_ot"][w]
        for s in (0, 1):
            worst = max(worst, abs(sum(rc[(s, i)]["min"][w] for i in range(NP_)) - 240.0 - 25.0 * k))
        over_cap = max(over_cap, rc[(0, 0)]["min"][w] - 24.0, rc[(0, 5)]["min"][w] - 12.0)
    lim = rc[(0, 0)]
    times["NC6"] = time.time() - t0
    ck("NC6 a minutes limit breaks none of it: with the 36-minute man limited to 24 and the sixth man to 12, every "
       "stored score is still dk_score of its line (DNP 0.0, points >= 3 x threes, the lattice, the int16 pack), no "
       "limited man passes his limit in any world (overtime included), every team plays 240 + 25 a period, and the "
       "limited man's line is drawn at his limited minutes (his points fall with them)",
       lines_c > 15 * N_CAP and not bad_c and over_cap <= 1e-9 and worst < 1e-9
       and sum(lim["min"]) / N_CAP < 24.0 and lim["sums"]["pts"] / N_CAP < 0.8 * res[(0, 0)]["sums"]["pts"] / N_MAIN,
       str((lines_c, bad_c[:4], over_cap, worst, sum(lim["min"]) / N_CAP)))
    run.times = times


if __name__ == "__main__":
    PASS, FAIL = [], []
    T0 = time.time()

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print("seconds: " + ", ".join(f"{k} {v:.1f}" for k, v in (getattr(run, "times", None) or {}).items()))
    print(f"{len(PASS)} passed, {len(FAIL)} failed ({time.time() - T0:.0f} s)")
    sys.exit(1 if FAIL else 0)
