"""Guards for the NBA portfolio report (2026-12-16; the handoff's Batch D items 1 and 3, sections 5.1 and 5.5;
nba_dfs.portfolio_report, static/nbadfs.js _ndPortfolio). Display only: no lineup moves.

  PR1  a lineup's simulated distribution is unchanged: _lineup_sims, now built on _world_totals, gives the old
       function's figures exactly (a frozen copy below), on float and quarter-point worlds, captain at 1.5x
  PR2  the report is exact against a brute force on random lineups and worlds:
       - each pair's shared players and the share of EACH lineup's projected mean they carry;
       - team and game exposure;
       - the pairwise correlation over the world stride;
       - the best-of-portfolio quantiles and each lineup's share of worlds as the best (a tie goes to the earlier
         lineup);
       - the warnings
  PR3  build() carries the report: world totals kept for the first REPORT_WORLD_LINEUPS lineups only (memory), no
       worlds means pairs without a correlation and no outcomes, and a report that raises costs no lineup (ledgered)
  PR4  the card draws it: the portfolio panel, its "not a contest" label, the pair table in a box that scrolls
       sideways, and the changes since the last build
  PR5  every build setting is reported (5.4): off at its off value; a per-lineup limit that costs lineup 1 says so
       with the objective it would have had (re-solved without it), one that does not says that; a portfolio limit
       says whether it BOUND (the closest pair at the minimum, the players at their cap); a dependent setting (stack
       size, game size) is inactive while its parent is off; every setting on the form has a help line, and game
       size's says it does NOT set how many teams or games a lineup uses
  PR6  the card explains the settings, greys out a dependent setting while its parent is off, and lists "Your
       settings" with each one's effect after a build
  PR8  compare objectives (5.6): one lineup per objective under the owner's other settings, each scored on the SAME
       worlds (its simulated spread is _lineup_sims' on those worlds), how many players each shares with the mean
       lineup, and the note that the worlds are not held out and no objective is shown to make more money; the card
       draws it from a "Compare objectives" button and exports nothing
  PR9  a lineup typed or edited by hand is scored on the same worlds (7.4): score_lineups on a built lineup's upload
       ids gives exactly its build-time spread; an id not in the file or no worlds gives none; Check carries it
  PR7  find a player by NAME in an edit or late swap (4.2, the 12-15 Strawther case): the arrangement search
       (_ndArrange, run in node) finds a legal arrangement whenever one exists, with the fewest moves (a brute force
       over every assignment agrees), never moves a started player, never puts a man in a slot he cannot take, and
       says none when none exists; the find box shows eligible slots, refuses OUT / started / over-cap with the reason

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_nba_portfolio_report.py      # exits 1 on any failed check
"""
import array
import math
import os
import random
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _old_lineup_sims(N, placed, worlds, n):
    """nba_dfs._lineup_sims as it stood before 2026-12-16 (frozen here; PR1 holds the new one to it)."""
    tot = [0.0] * n
    for slot, r in placed:
        w = worlds.get(r.pid)
        if w is None or len(w) != n:
            return None
        m = (N.CPT_MULT if slot == "CPT" else 1.0) * (N.QUARTER if N._quarter(w) else 1.0)
        tot = [a + m * b for a, b in zip(tot, w)]
    tot.sort()

    def q(x):
        return round(tot[min(n - 1, max(0, int(round(x * (n - 1)))))], 2)
    return {"n_worlds": n, "mean": round(sum(tot) / n, 2), "p10": q(0.10), "p25": q(0.25), "p50": q(0.50),
            "p75": q(0.75), "p90": q(0.90), "p95": q(0.95), "label": "simulated"}


class _R(object):
    def __init__(self, pid):
        self.pid = pid


def run(ck):
    import nba_dfs as N
    rng = random.Random(41)
    n = 3000
    pids = [f"p{i}" for i in range(14)]
    fl = {p: array.array("f", [rng.uniform(0, 60) for _ in range(n)]) for p in pids}
    qu = {p: array.array("h", [rng.randrange(0, 240) for _ in range(n)]) for p in pids}
    placed = [("CPT", _R("p0"))] + [("UTIL", _R(p)) for p in pids[1:6]]
    same = (N._lineup_sims(placed, fl, n) == _old_lineup_sims(N, placed, fl, n)
            and N._lineup_sims(placed, qu, n) == _old_lineup_sims(N, placed, qu, n)
            and N._lineup_sims(placed + [("UTIL", _R("nobody"))], fl, n) is None)
    kept = []
    N._lineup_sims(placed, qu, n, keep=kept)
    ck("PR1 a lineup's simulated spread is the old function's exactly (float and quarter-point worlds, a captain at "
       "1.5x; a man without worlds gives none); `keep` receives the world totals in world order",
       same and len(kept) == 1 and len(kept[0]) == n
       and abs(kept[0][7] - (1.5 * 0.25 * qu["p0"][7] + sum(0.25 * qu[p][7] for p in pids[1:6]))) < 1e-9)

    # PR2: brute force on random lineups
    teams = ["AAA", "BBB", "CCC", "DDD"]
    info = {p: {"name": f"Name {p}", "team": teams[i % 4], "game": "AAA@BBB" if i % 4 < 2 else "CCC@DDD",
                "mean": round(rng.uniform(10, 50), 2)} for i, p in enumerate(pids)}
    lineups = []
    for _ in range(5):
        pick = rng.sample(pids, 8)
        lineups.append({"lineup": [dict(info[p], pid=p, slot="UTIL") for p in pick]})
    lineups.append({"lineup": [dict(x) for x in lineups[0]["lineup"]]})          # a duplicate of lineup 1
    for lu in lineups[1:3]:          # a captain carries 1.5x his mean, so a shared man weighs differently in each lineup
        lu["lineup"][0] = dict(lu["lineup"][0], slot="CPT", mean=round(lu["lineup"][0]["mean"] * 1.5, 2))
    tots = [N._world_totals([("UTIL", _R(x["pid"])) for x in lu["lineup"]], fl, n) for lu in lineups]
    rep = N.portfolio_report(lineups, tots)
    ok_pairs = True
    for pr in rep["pairs"]:
        a, b = lineups[pr["a"] - 1]["lineup"], lineups[pr["b"] - 1]["lineup"]
        sa, sb = {x["pid"] for x in a}, {x["pid"] for x in b}
        sh = sa & sb
        pa = 100 * sum(x["mean"] for x in a if x["pid"] in sh) / sum(x["mean"] for x in a)
        pb = 100 * sum(x["mean"] for x in b if x["pid"] in sh) / sum(x["mean"] for x in b)
        ta, tb = tots[pr["a"] - 1], tots[pr["b"] - 1]
        step = max(1, n // N.REPORT_CORR_WORLDS)
        xa, xb = list(ta[::step]), list(tb[::step])
        ma, mb = sum(xa) / len(xa), sum(xb) / len(xb)
        cov = sum((u - ma) * (v - mb) for u, v in zip(xa, xb)) / len(xa)
        r_ = cov / math.sqrt(sum((u - ma) ** 2 for u in xa) / len(xa) * sum((v - mb) ** 2 for v in xb) / len(xb))
        ok_pairs &= (pr["shared_n"] == len(sh) and pr["shared"] == sorted(info[p]["name"] for p in sh)
                     and pr["shared_pct_a"] == round(pa, 1) and pr["shared_pct_b"] == round(pb, 1)
                     and abs(pr["corr"] - round(r_, 3)) <= 0.001)
    dup = next(p for p in rep["pairs"] if p["a"] == 1 and p["b"] == 6)
    best = [max(t[w] for t in tots) for w in range(n)]
    first = [next(i for i in range(len(tots)) if tots[i][w] == best[w]) for w in range(n)]
    srt = sorted(best)
    o = rep["outcomes"]
    team_ok = all(t["entries"] == sum(any(x["team"] == t["team"] for x in lu["lineup"]) for lu in lineups)
                  for t in rep["teams"])
    game_ok = all(g["entries"] == sum(any(x["game"] == g["game"] for x in lu["lineup"]) for lu in lineups)
                  for g in rep["games"])
    ck("PR2 the report against a brute force: every pair's shared players and the share of EACH lineup's projected "
       "mean they carry, their correlation over the world stride; team and game exposure; the best-of-portfolio "
       "quantiles and each lineup's share of worlds as the best (a tie goes to the earlier lineup, so an exact "
       "duplicate of lineup 1 is never 'best'); a pair sharing 75%+ is warned",
       ok_pairs and rep["pairs_total"] == 15 and rep["pairs_every"] and dup["shared_n"] == 8
       and dup["corr"] == 1.0 and team_ok and game_ok
       and o["mean"] == round(sum(best) / n, 2) and o["p90"] == N._q(srt, 0.90) and o["p99"] == N._q(srt, 0.99)
       and o["best_share"] == [round(100.0 * first.count(i) / n, 1) for i in range(6)]
       and o["best_share"][5] == 0.0 and any("lineups 1 and 6 share 8 players" in w for w in rep["warnings"]),
       str([ok_pairs, dup, o["best_share"], rep["warnings"][:2]]))

    # PR3: build carries it; memory; no worlds; a failing report
    import guards_auto_nba_dfs as T
    import errlog
    slate = N.parse_csv(T._read(T._FIX, "DKSalaries_157582.csv"))
    proj = T._synth(slate, 11)
    wr = random.Random(5)
    nw = 400
    proj["worlds"] = [array.array("h", [max(0, int(4 * wr.gauss(x["fp"]["mean"], x["fp"]["sd"])))
                                        for _ in range(nw)]) for x in proj["players"]]
    J = N.join_projections(slate, proj)
    saved_cap = N.REPORT_WORLD_LINEUPS
    try:
        N.REPORT_WORLD_LINEUPS = 3
        r5 = N.build(slate, J, {"n": 5, "min_unique": 2})
    finally:
        N.REPORT_WORLD_LINEUPS = saved_cap
    p5 = r5.get("portfolio") or {}
    J0 = N.join_projections(slate, T._synth(slate, 11))
    r0 = N.build(slate, J0, {"n": 3, "min_unique": 2})
    p0 = r0.get("portfolio") or {}
    saved = N.portfolio_report
    seen = []
    saved_note = errlog.note
    try:
        N.portfolio_report = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        errlog.note = lambda code, *a, **k: seen.append(code)
        rb = N.build(slate, J0, {"n": 2, "min_unique": 2})
    finally:
        N.portfolio_report = saved
        errlog.note = saved_note
    ck("PR3 build() carries the report: world totals for the first REPORT_WORLD_LINEUPS lineups only (correlations "
       "and outcomes over those), every pair's overlap for all of them; with no worlds, pairs without a correlation "
       "and no outcomes; a report that raises costs no lineup (ledgered NBADFS-report)",
       len(r5["lineups"]) == 5 and p5.get("entries") == 5 and p5["summary"]["corr_lineups"] == 3
       and p5["outcomes"]["lineups"] == 3 and p5["pairs_total"] == 10
       and sum(p["corr"] is not None for p in p5["pairs"]) == 3
       and p0.get("entries") == 3 and p0["outcomes"] is None and all(p["corr"] is None for p in p0["pairs"])
       and len(rb["lineups"]) == 2 and rb.get("portfolio") is None and "NBADFS-report" in seen,
       str([p5.get("summary"), p0.get("summary"), seen]))

    js = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    css = open(os.path.join(_ROOT, "static", "style.css"), encoding="utf-8").read()
    i = js.index("function _ndPortfolio(r)")
    fn = js[i:js.index("\n}\n", i)]
    ck("PR4 the card draws the portfolio: the panel under the lineups, the 'model's worlds, not a contest' label "
       "from the report, the pair table inside a box that scrolls sideways, and what changed since the last build",
       "_ndPortfolio(r)" in js and "o.label" in fn and '<div class="nd-scroll"><table' in fn
       and "Since the last build" in fn and "_ND.prevExpo = " in js)

    import re
    rA = N.build(slate, J0, {"n": 5, "min_unique": 3, "max_exposure": 60, "salary_min": 30000,
                                        "game_stack": 3})
    rB = N.build(slate, J0, {"n": 3, "salary_max": 45000, "game_exposure": 50, "game_stack": 3})
    ra = {x["key"]: x for x in rA["restrictions"]["rows"]}
    rb = {x["key"]: x for x in rB["restrictions"]["rows"]}
    sets = [{x["pid"] for x in lu["lineup"]} for lu in rA["lineups"]]
    least = min(8 - len(sets[i] & sets[j]) for i in range(5) for j in range(i + 1, 5))
    capped = sorted(slate["players"][pid]["name"] for pid in {p for st in sets for p in st}
                    if sum(pid in st for st in sets) >= 3)
    form_keys = set(re.findall(r'num\("([a-z_]+)"', js))
    ck("PR5 every setting is reported: off at its off value; salary max $45,000 CHANGED lineup 1 (re-solved without "
       "it, a higher objective) while salary min $30,000 did not; unique 3 bound exactly when the closest pair differs "
       "by 3; max exposure 60% of 5 names the players in 3 lineups; game size is inactive while game exp% is off and "
       "used by it when on; every form setting has a help line, game size's saying it does NOT set teams or games",
       ra["salary_max"]["effect"] == "off" and ra["game_max"]["effect"] == "off"
       and rb["salary_max"]["effect"] == "changed lineup 1" and rb["salary_max"]["without"] > rb["salary_max"]["with"]
       and ra["salary_min"]["effect"] == "did not change lineup 1"
       and ra["min_unique"]["effect"] == ("bound" if least == 3 else "not binding")
       and (ra["max_exposure"]["effect"] == "bound") == bool(capped)
       and all(nm in ra["max_exposure"].get("detail", "") for nm in capped[:12])
       and ra["game_stack"]["effect"].startswith("inactive") and rb["game_stack"]["effect"] == "used by game exposure"
       and ra["game_stack"]["active"] is False and rb["game_stack"]["active"] is True
       and form_keys - {"n"} <= set(N.SETTING_HELP) and "does NOT set how many teams" in N.SETTING_HELP["game_stack"],
       str([ra.get("min_unique"), least, ra.get("max_exposure"), capped, rb.get("salary_max"),
            sorted(form_keys - set(N.SETTING_HELP))]))
    ck("PR6 the card explains every setting (game size 'does NOT set how many teams or games'), disables stack size "
       "and game size while their parent is off, and shows 'Your settings' with each effect after a build",
       "Game size does NOT set how many teams or games a lineup uses" in js and "parentOff(k)" in js
       and 'd.disabled = String(t.value).trim() === ""' in js and "h += _ndRestrictions(r) + _ndPortfolio(r)" in js
       and '<span class="nd-dep">set ${needs[k]} first</span>' in js and "input:disabled + .nd-dep" in css
       and "${_ND_SETTINGS_HELP}" in js)

    import itertools
    import json as _json
    import shutil
    import subprocess
    node = shutil.which("node")
    i0 = js.index("function _ndArrange(")
    arr_src = js[i0:js.index("\nfunction _ndFind(", i0)]
    SL = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    pos_sets = [["PG", "G", "UTIL"], ["SG", "G", "UTIL"], ["SF", "F", "UTIL"], ["PF", "F", "UTIL"], ["C", "UTIL"],
                ["PG", "SG", "G", "UTIL"], ["SF", "PF", "F", "UTIL"], ["PF", "C", "F", "UTIL"]]
    rr = random.Random(9)
    cases = []
    for _ in range(60):
        # a legal lineup (each man eligible where he sits), then one man replaced by a random candidate
        men = [{"id": f"m{k}", "slots": list(rr.choice([ps for ps in pos_sets if SL[k] in ps])), "cur": k,
                "start": rr.randrange(1, 5)} for k in range(8)]
        kk = rr.randrange(8)
        men[kk] = dict(men[kk], cur=-1, slots=list(rr.choice(pos_sets)))
        fixed = {str(k): k for k in range(8) if k != kk and rr.random() < 0.25}
        cases.append({"men": men, "fixed": fixed})
    want = []
    for c in cases:
        best = None
        for perm in itertools.permutations(range(8)):
            if any(SL[si] not in c["men"][mi]["slots"] for si, mi in enumerate(perm)):
                continue
            if any(perm[si] != int(mi) for mi, si in c["fixed"].items()):
                continue
            moves = sum(c["men"][mi]["cur"] != si for si, mi in enumerate(perm))
            best = moves if best is None else min(best, moves)
        want.append(best)
    got, why = None, ""
    if node:
        prog = (arr_src + "\nconst cases = " + _json.dumps(cases) + ";\nconst SL = " + _json.dumps(SL) +
                ";\nconsole.log(JSON.stringify(cases.map((c) => { const f = {}; for (const k in c.fixed) "
                "f[Number(k)] = c.fixed[k]; const a = _ndArrange(SL, c.men, f); return a ? [a.filter((mi, si) => "
                "c.men[mi].cur !== si).length, a.every((mi, si) => c.men[mi].slots.includes(SL[si])), "
                "Object.keys(f).every((k) => a[f[k]] === Number(k))] : null; })));")
        try:
            r = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=120)
            got = _json.loads(r.stdout.strip() or "null")
            why = r.stderr[-300:]
        except Exception as e:
            why = f"{type(e).__name__}: {e}"
    i1 = js.index("function _ndFind(")
    find_src = js[i1:js.index("\n}\n", i1)]
    agree = (got is not None and len(got) == len(want)
             and all((w is None and g is None) or (w is not None and g is not None and g[0] == w and g[1] and g[2])
                     for g, w in zip(got, want)))
    ck("PR7 find any player by name in an edit or late swap (4.2): the arrangement search agrees with a brute force "
       "over every assignment on 60 random lineups -- a legal arrangement whenever one exists, the fewest moves, "
       "started players never moved, nobody in a slot he cannot take, none when none exists; the find box shows "
       "eligible slots and refuses OUT, started and over-cap players with the reason",
       (agree or node is None) and sum(w is None for w in want) >= 1 and sum(w == 1 for w in want) >= 1
       and sum((w or 0) >= 2 for w in want) >= 1     # (the new man counts as one move: 1 = straight in)
       and "eligible ${_ndEsc(elig)}" in find_src and "OUT: never enters a lineup" in find_src
       and "his game has started" in find_src and "over the cap" in find_src and 'data-nd="arrange"' in find_src
       and 'act === "arrange"' in js, str([node is not None, got and got[:6], want[:6], why]))

    cmp_ = N.compare_objectives(slate, J, {"team_max": 3})
    rows8 = {r["objective"]: r for r in cmp_["rows"]}
    same_sim = True
    for obj, r in rows8.items():
        if r.get("simulated"):
            lu = N.build(slate, J, {"objective": obj, "n": 1, "team_max": 3}, n=1, diagnostics=False)["lineups"][0]
            same_sim &= lu["simulated"] == r["simulated"] and [x["name"] for x in lu["lineup"]] == r["players"]
    ck("PR8 compare objectives: every objective answered once on the same worlds (each lineup's simulated spread "
       "is that lineup's own over those worlds), shares with the mean lineup counted, the note says the worlds are "
       "not held out and no objective is shown to make more money; the card's button draws it and exports nothing",
       set(rows8) == set(N.OBJECTIVES) and all(r.get("simulated", {}).get("n_worlds") == J["n_worlds"]
                                                for r in rows8.values() if not r.get("error"))
       and rows8["mean"].get("shared_with_mean") == 8 and same_sim and "not held out" in cmp_["note"]
       and "no objective here is shown to make more money" in cmp_["note"]
       and 'data-nd="compare"' in js and "compare: true" in js and "_ndCompare()" in js,
       str([(k, r.get("shared_with_mean"), (r.get("simulated") or {}).get("p90"), r.get("error"))
            for k, r in rows8.items()]))

    b1 = N.build(slate, J, {"n": 2, "min_unique": 2})
    ids = [N.lineup_ids(lu) for lu in b1["lineups"]]
    sc = N.score_lineups(slate, J, ids + [["999999999"] * len(ids[0])])
    none_w = N.score_lineups(slate, J0, ids[:1])
    vsrc = open(os.path.join(_ROOT, "app.py"), encoding="utf-8").read()
    vsrc = vsrc[vsrc.index("def api_nba_dfs_validate"):vsrc.index("def api_nba_dfs_lateswap")]
    ck("PR9 a lineup typed or edited by hand is scored on the same worlds as a built one: score_lineups on a built "
       "lineup's upload ids gives exactly its build-time spread, an id not in the file gives none, no worlds give "
       "none; the Check route attaches it and the card shows it as 'your lineup as checked'",
       sc[0] == b1["lineups"][0]["simulated"] and sc[1] == b1["lineups"][1]["simulated"] and sc[2] is None
       and none_w == [None] and "nba_dfs.score_lineups(slate, pj, lineups)" in vsrc
       and N.score_lineups(slate, J, ids * 2) == [None] * 4     # an Export of more than SCORE_MAX_LINEUPS: unscored
       and "(ck && ck.simulated)" in js and "your lineup as checked" in js, str([sc[0], b1["lineups"][0].get("simulated")]))

    # PR10: the Opus review's findings -- a 0% cap binds lineup 1; forced "in every entry" warnings stay quiet;
    # find-by-name works on a lineup started by hand (blank slots)
    r0 = N.build(slate, J0, {"n": 3})
    top = r0["lineups"][0]["lineup"][0]
    ident = next(p["id"] for p in slate["players"] if p["pid"] == top["pid"])
    rz = N.build(slate, J0, {"n": 3, "exposure": {ident: {"min": 0, "max": 0}}})
    inz = sum(any(x["pid"] == top["pid"] for x in lu["lineup"]) for lu in rz["lineups"])
    rt = N.build(slate, J0, {"n": 3, "team_exposure": 0, "team_stack": 2})
    import collections as _c
    stack_max = max(max(_c.Counter(x["team"] for x in lu["lineup"]).values()) for lu in rt["lineups"])
    fake = [{"lineup": [{"pid": f"p{k}", "name": f"P{k}", "team": "AAA" if k % 2 else "BBB", "game": "AAA@BBB",
                         "mean": 10.0} for k in range(6)]} for _ in range(3)]
    sd_rep = N.portfolio_report(fake, [], mode="showdown", n_games=1)
    cl2 = N.portfolio_report(fake, [], mode="classic", n_games=2)
    blank = None
    if node:
        prog = (arr_src + "\nconst SL = " + _json.dumps(SL) + ";\n"
                "const men = [null, null, null, null, {id:'x', slots:['SF','F','UTIL'], cur:-1, start:5}, null, null, "
                "null];\nconst a = _ndArrange(SL, men, {});\nconsole.log(JSON.stringify(a));")
        try:
            blank = _json.loads(subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=60).stdout)
        except Exception:
            blank = "error"
    ck("PR10 a 0% player cap keeps him out of lineup 1 and the report says the cap bound; a 0% team-stack exposure "
       "allows no stack from lineup 1 on; a showdown or two-game slate does not warn that its forced teams and games "
       "are in every entry; find-by-name on a lineup started by hand (blank slots) places the man where he is "
       "eligible instead of 'cannot fit'",
       inz == 0 and any(x["key"] == "max_exposure" and x["effect"] == "bound" for x in rz["restrictions"]["rows"])
       and stack_max < 2 and not any("every entry" in w for w in sd_rep["warnings"])
       and not any("@" in w and "every entry" in w for w in cl2["warnings"])
       and (node is None or (isinstance(blank, list) and SL[blank.index(4)] in ("SF", "F", "UTIL"))),
       str([inz, stack_max, sd_rep["warnings"], cl2["warnings"], blank]))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
