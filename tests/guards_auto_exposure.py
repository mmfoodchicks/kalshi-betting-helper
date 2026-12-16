"""Guards for the portfolio exposure diagnostics (handoff 8.2, 2026-12-16; section EX).

The owner, 2026-12-11: why did a portfolio hold Pollard in 75% of its entries when he was in 22.7% of the simulated
best lineups (Mendoza 35% against 14.4%)? Every NFL tournament portfolio now carries `exposure`: each player's
projection, salary, share of the simulated best lineups, the field's expected ownership, his exposure, the top-1%
coverage lost without every entry holding him, whether the owner's cap binds him, and reasons by fixed rules.

  EX1  dfs_tourney.leave_out is exact: its coverage is the cover's own last figure bit for bit, and each player's
       loss equals a brute force over the entries without him (dense and packed rows alike)
  EX2  the diagnostics move nothing: the cover with diag= picks the same entries in the same order with the same
       figures as without it, and keys its leave-out by every reported size
  EX3  the reasons follow their stated rules (forced, cap binding, carries, rides along, above his best-lineup share,
       leverage, chalk), and every row says in-sample
  EX4  the classic and showdown boards carry `exposure` on every portfolio: its exposure matches the concentration
       figures, its coverage the board's own top-1% coverage, every portfolio player has a leave-out loss

    python3 tests/guards_auto_exposure.py      # exits 1 on any failed check
"""
import json
import os
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _brute(D, groups, pl):
    keep = [i for i, g in enumerate(groups) if pl not in g]
    full = max(0.0, sum(max(D[i][w] for i in range(len(D))) for w in range(len(D[0]))) / len(D[0]))
    if not keep:
        return full
    wo = sum(max(D[i][w] for i in keep) for w in range(len(D[0]))) / len(D[0])
    return full - wo


def _node_render(cases):
    """dfsExposureHtml on each case, in node (None when node is not installed)."""
    import shutil
    import subprocess
    import tempfile
    node = shutil.which("node")
    if not node:
        return None
    d = tempfile.mkdtemp(prefix="ex_js_")
    h = os.path.join(d, "h.js")
    with open(h, "w") as fh:
        fh.write("const vm = require('vm'), fs = require('fs');\n"
                 "global.window = {};global.document = {getElementById: () => null, querySelectorAll: () => [], "
                 "querySelector: () => null, addEventListener: () => {}};\n"
                 f"vm.runInThisContext(fs.readFileSync({json.dumps(os.path.join(_ROOT, 'static', 'dfspick.js'))}, 'utf8'));\n"
                 f"const C = {json.dumps(cases)};\n"
                 "console.log(JSON.stringify({ex: dfsExposureHtml(C.ex, 2), none: dfsExposureHtml(C.none, 4), "
                 "evil: dfsExposureHtml(C.evil, 1)}));\n")
    r = subprocess.run([node, h], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return json.loads(r.stdout)


def run(ck):
    import numpy as np
    import dfs_tourney as T
    import dfs_portfolio as DP

    # ---- EX1: leave_out exact ----------------------------------------------------------------------------------
    rng = np.random.default_rng(5)
    P = rng.random((30, 400)) * (rng.random((30, 400)) < 0.15)            # sparse make-it rows, like the real ones
    chosen, p_any = T.greedy_cover(P, 6)
    groups_all = [tuple(sorted(rng.choice(12, size=4, replace=False).tolist())) for _ in range(30)]
    g_ch = [groups_all[j] for j in chosen]
    full_d, drops_d = T.leave_out(P, chosen, g_ch)
    full_p, drops_p = T.leave_out(T.PackedRows.from_dense(P), chosen, g_ch)
    _f_all, drops_all = T.leave_out(P, chosen, [g + (99,) for g in g_ch])     # player 99 is in every entry
    Dl = [[float(v) for v in P[j]] for j in chosen]
    worst = max(abs(drops_d[pl] - _brute(Dl, [set(g) for g in g_ch], pl)) for pl in drops_d)
    ck("EX1 leave_out: the portfolio's coverage is the cover's own last figure exactly (dense and packed rows), and "
       "each player's loss equals a brute force over the entries without him (all of them gone: the whole coverage)",
       full_d == p_any[-1] and full_p == p_any[-1] and drops_d == drops_p and worst < 1e-12
       and set(drops_d) == set().union(*map(set, g_ch)) and drops_all[99] == full_d,
       json.dumps({"full": [full_d, full_p, p_any[-1]], "worst": worst}))

    # ---- EX2: the cover is untouched -----------------------------------------------------------------------------
    import guards_picker as G
    import nfl_dfs as N
    csv_c, pool_c, gated_c = G._classic_slate()
    detail = {"id": 1, "name": "Guard Millionaire", "prize_pool": 2.0e6, "max_entries": 40000, "entry_fee": 20.0,
              "first_prize": 200000, "places_paid": 8000, "entered": 1000, "max_entries_per_user": 150,
              "payouts": [{"from": 1, "to": 1, "prize": 200000.0}, {"from": 2, "to": 10, "prize": 10000.0},
                          {"from": 11, "to": 8000, "prize": 40.0}]}
    slate = {"starts": "2026-11-01T18:00:00.0000000Z", "draft_group_id": 999,
             "contests": [{"id": 1, "prize_pool": 2.0e6, "entries": 1000}], "n_players": 104}
    seen = {}
    orig_pvf = T.portfolio_vs_field

    def spy(*a, **k):
        d = k.get("diag")
        plain = orig_pvf(*a, **{kk: vv for kk, vv in k.items() if kk != "diag"})
        got = orig_pvf(*a, **k)
        seen.setdefault("pairs", []).append((plain, got, d))
        return got
    T.portfolio_vs_field = spy
    try:
        with G._patched(*G._board_mocks(T, N, csv_c, pool_c, gated_c, slate, detail)):
            cb = T.build_nfl_classic(999, n_sims=1200, opt_worlds=500, field_n=6000, cand_n=4000, cal_n=2000, week=8,
                                     preseason=False, seed=7, workers=1, probes=[], model="legacy",
                                     log=lambda *a: None, top=15, k_port=4, candidates=200)
        csv_s, pool_s, gated_s = G._showdown_slate()
        detail_s = {"id": 2, "name": "Guard Showdown", "prize_pool": 1.0e6, "max_entries": 30000, "entry_fee": 10.0,
                    "first_prize": 100000, "places_paid": 6000, "entered": 500, "max_entries_per_user": 150,
                    "starts": "2026-11-03T01:15:00.0000000Z",
                    "payouts": [{"from": 1, "to": 1, "prize": 100000.0}, {"from": 2, "to": 10, "prize": 5000.0},
                                {"from": 11, "to": 6000, "prize": 20.0}]}
        slate_s = {"starts": "2026-11-03T01:15:00.0000000Z", "draft_group_id": 777,
                   "contests": [{"id": 2, "prize_pool": 1.0e6, "entries": 1000}], "n_players": 48}
        with G._patched(*G._board_mocks(T, N, csv_s, pool_s, gated_s, slate_s, detail_s)):
            sb = T.build_nfl_showdown(777, n_sims=800, week=9, preseason=False, seed=3, workers=1, model="legacy",
                                      log=lambda *a: None, top=15, portfolio_sizes=(2, 3))
    finally:
        T.portfolio_vs_field = orig_pvf
    pairs = seen.get("pairs") or []
    same = bool(pairs) and all(p == g for p, g, _d in pairs)
    sized = len(pairs) == 2 and sorted((pairs[1][2].get("out") or [{}])[0] or {}) == [2, 3] \
        and sorted((pairs[0][2].get("out") or [{}])[0] or {}) == [4]
    ck("EX2 the diagnostics move nothing: on a classic and a showdown board the cover run with diag= picks the same "
       "entries in the same order with the same coverage figures as the cover without it, and its leave-out is kept "
       "for every reported size (classic its 4 entries; showdown 2 and 3)",
       same and sized, json.dumps({"n": len(pairs), "same": same,
                                   "sizes": [sorted((d.get("out") or [{}])[0] or {}) for _p, _g, d in pairs]}))

    # ---- EX3: the reasons' rules ---------------------------------------------------------------------------------
    ents = [{"names": ["Pollard", "A", "B"]}, {"names": ["Pollard", "C", "D"]}, {"names": ["Pollard", "A", "E"]},
            {"names": ["F", "C", "G"]}]
    players = {"Pollard": {"proj": 15.2, "salary": 6200, "opt_pct": 22.7, "field_pct": 9.0},
               "A": {"proj": 20.0, "salary": 8000, "opt_pct": 40.0, "field_pct": 70.0},
               "C": {"proj": 11.0, "salary": 4000, "opt_pct": 30.0, "field_pct": 25.0}}
    out = DP.exposure_diagnostics(ents, players, coverage=0.20, drops={"Pollard": 0.08, "A": 0.01, "C": 0.03},
                                  caps={"C": 2}, forced=("F",))
    rows = {r["name"]: r for r in out["rows"]}
    why = {k: " | ".join(v["reasons"]) for k, v in rows.items()}
    ck("EX3 the reasons follow their rules: Pollard (75% of entries, 22.7% of best lineups, losing his entries costs "
       "40% of the coverage, the field at 9%) carries the portfolio, sits above his best-lineup share and is leverage; "
       "A rides along (50%, 5% of the coverage) and is chalk; C is at the owner's cap; F was forced; the basis says "
       "in-sample and the reasons say they are not evidence",
       rows["Pollard"]["exposure_pct"] == 75.0 and rows["Pollard"]["drop_pts"] == 8.0
       and rows["Pollard"]["drop_share"] == 0.4 and "carry the portfolio" in why["Pollard"]
       and "falls from 20.0% to 12.0%" in why["Pollard"] and "above his share of the simulated best lineups" in why["Pollard"]
       and "leverage" in why["Pollard"]
       and "rides along" in why["A"] and "chalk" in why["A"] and "carry" not in why["A"]
       and rows["C"]["at_cap"] and "cap binds" in why["C"] and "forced" in why["F"] and rows["F"]["forced"]
       and "in-sample" in out["basis"] and "not evidence" in out["rules"] and out["coverage_pct"] == 20.0
       and out["rows"][0]["name"] == "Pollard",
       json.dumps(why)[:600])
    none = DP.exposure_diagnostics(ents, players)
    ck("EX3b without a leave-out the loss reads None (never 0) and no coverage reason is given",
       all(r["drop_pts"] is None for r in none["rows"]) and none["coverage_pct"] is None
       and not any("carry" in x or "rides" in x for r in none["rows"] for x in r["reasons"]), "")

    # ---- EX5: the card draws it (node, where installed) ----------------------------------------------------------
    js = _node_render({"ex": out, "none": none, "evil": DP.exposure_diagnostics(
        [{"names": ["<img src=x onerror=alert(1)>"]}], {}, coverage=0.1, drops={"<img src=x onerror=alert(1)>": 0.1})})
    if js is None:
        src = open(os.path.join(_ROOT, "static", "dfspick.js"), encoding="utf-8").read()
        ck("EX5 (node not installed: static check only) the card's fold exists and is mounted under the portfolio",
           "function dfsExposureHtml(" in src and "dfsExposureHtml(" in open(os.path.join(_ROOT, "static", "app.js"),
                                                                       encoding="utf-8").read(), "")
    else:
        ck("EX5 the card draws the diagnostics as a fold under the portfolio: every row, its reasons, 'not computed' "
           "where there is no leave-out (never 0), the in-sample basis, a note when fewer entries are on screen, and "
           "names escaped",
           "Why these players?" in js["ex"] and "Pollard" in js["ex"] and "carry the portfolio" in js["ex"]
           and "8 pts" in js["ex"] and "in-sample" in js["ex"] and "not the 2 shown" in js["ex"]
           and "not computed" in js["none"] and " 0 pts" not in js["none"]
           and "<img" not in js["evil"] and "&lt;img" in js["evil"]
           and 'dfsExposureHtml(classic ? ((((d.results' in open(os.path.join(_ROOT, "static", "app.js"),
                                                                 encoding="utf-8").read(),
           json.dumps(js)[:600])

    # ---- EX4: on the boards ----------------------------------------------------------------------------------------
    def check_port(port, kind):
        ex = port.get("exposure") or {}
        conc = {p["name"]: p["pct"] for p in (port.get("concentration") or {}).get("players") or []}
        rows_ = ex.get("rows") or []
        ok = bool(rows_) and all(r["exposure_pct"] == conc.get(r["name"]) for r in rows_) \
            and len(rows_) == len(conc) and all(r["drop_pts"] is not None and r["opt_pct"] is not None
                                                 and r["field_pct"] is not None for r in rows_)
        cov = port.get("p_any_top1_pct")
        cov = cov[-1] if isinstance(cov, list) else cov
        return ok and ex.get("coverage_pct") is not None and abs(ex["coverage_pct"] - cov) <= 0.05, \
            {"kind": kind, "cov": [ex.get("coverage_pct"), cov], "rows": rows_[:2]}
    res_c = [check_port(r["portfolio"], "classic") for r in ((cb or {}).get("results") or {}).values()]
    res_s = [check_port(p, "showdown") for p in ((sb or {}).get("portfolio") or {}).values()]
    # the shares are the board's own player figures: classic its opt_pct / field_pct exactly; showdown the sum of the
    # captain and flex shares (a man holds one slot in a lineup), each rounded once, so within a rounding step
    pc = {p["name"]: p for p in (cb or {}).get("players") or []}
    ps = {p["name"]: p for p in (sb or {}).get("players") or []}
    sh_c = all(r["opt_pct"] == pc[r["name"]]["opt_pct"] and r["field_pct"] == pc[r["name"]]["field_pct"]
               and r["proj"] == pc[r["name"]]["proj"]
               for res in ((cb or {}).get("results") or {}).values()
               for r in (res["portfolio"].get("exposure") or {}).get("rows") or [])
    sh_s = all(abs(r["opt_pct"] - ps[r["name"]]["opt_cpt_pct"] - ps[r["name"]]["opt_flex_pct"]) <= 0.011
               and abs(r["field_pct"] - ps[r["name"]]["field_cpt_pct"] - ps[r["name"]]["field_flex_pct"]) <= 0.11
               for port in ((sb or {}).get("portfolio") or {}).values()
               for r in (port.get("exposure") or {}).get("rows") or [])
    res_c.append((sh_c, {"shares": "classic"}))
    res_s.append((sh_s, {"shares": "showdown"}))
    ck("EX4 the classic board (every contest) and the showdown board (every reported size) carry `exposure`: one row "
       "per portfolio player, his exposure the concentration's figure, his projection, best-lineup share, field "
       "ownership and leave-out loss present, the coverage the board's own top-1% coverage",
       len(res_c) == 2 and len(res_s) == 3 and all(o for o, _ in res_c + res_s),
       json.dumps([len(res_c), len(res_s)] + [d for o, d in res_c + res_s if not o], default=str)[:800])


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
