"""Guards for the UFC DFS review of 2026-12-03 (section UD; research/reports/ufc_deep_dive.md section I).

UD1  DraftKings' MMA table off ESPN's box (dk_scoring.ufc_points) reproduces the review's UFC 331 figures exactly.
UD2  reversals at the measured rate: the old "advances" draw (not a DraftKings category) is drawn and discarded.
UD3  one field per contest: its floor reads the slate's projection optimum, never the lineup being judged, and it
     is drawn under DraftKings' rules (a house rule binds our entries only).
UD4  simulate.ufc_compare: the builders on one set of inputs, deterministic, chosen on half the fights.
UD5  the look-back grades UFC lineups off ESPN's box (dfslog.actuals_ufc), never a card still in progress.
UD6  ufc_dfs_cmp: frozen once inside the pre-lock window, every version logged for grading.

Hermetic: ESPN, DraftKings, boardshare and the look-back's table are stand-ins.

    python3 tests/guards_auto_ufc_dfs.py      # exits 1 on any failed check
"""
import inspect
import json
import os
import random
import sys
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


class _patched:
    def __init__(self, *triples):
        self.triples, self.old = triples, []

    def __enter__(self):
        for obj, name, val in self.triples:
            self.old.append((obj, name, getattr(obj, name)))
            setattr(obj, name, val)

    def __exit__(self, *a):
        for obj, name, val in reversed(self.old):
            setattr(obj, name, val)


def _pool(n_bouts=6, seed=3):
    """A synthetic DraftKings pool: each bout simulated by production's simulate_bout, both fighters carrying the
    bout's index-aligned simulated points, a Game Info key per bout, salaries by win chance."""
    import ufc_data
    import ufc_sim
    rng = random.Random(seed)
    out = []
    with _patched((ufc_data, "career_profile", lambda fid: None)):
        for i in range(n_bouts):
            a = dict(ufc_data._default(f"a{i}", f"Alpha{i} Fighter{i}", 6), record_w=6, record_l=2,
                     ss_pm=3.5 + rng.random() * 2.5, td_p15=rng.random() * 3, kd_p15=0.1 + rng.random() * 0.6)
            b = dict(ufc_data._default(f"b{i}", f"Bravo{i} Boxer{i}", 6), record_w=4, record_l=4,
                     ss_pm=3.5 + rng.random() * 2.5, td_p15=rng.random() * 3, kd_p15=0.1 + rng.random() * 0.6)
            r = ufc_sim.simulate_bout(a, b, rounds=5 if i == 0 else 3, n=4000, seed=100 + i)
            for side in ("a", "b"):
                f = r[side]
                arr = f["dk_arr"]
                out.append({"name": f["name"], "salary": int(round((6200 + 36 * f["win_pct"]) / 100.0)) * 100,
                            "proj": sum(arr) / len(arr), "ceil_proj": sorted(arr)[int(0.9 * len(arr))],
                            "arr": arr, "game": f"G{i}", "own": 10.0 + f["win_pct"] / 5.0})
    return out


def run(ck):
    import boardshare
    import dfslog
    import dk_scoring
    import racing
    import simulate
    import ufc_data
    import ufc_dfs_cmp
    import ufc_prices
    import ufc_sim
    now = time.time()

    # ================= UD1: the scorer, on the review's UFC 331 =================
    d = json.load(open(os.path.join(_ROOT, "research", "data", "ufc_dd", "bouts.json")))
    card = json.load(open(os.path.join(_ROOT, "research", "data", "ufc", "20260919T210108Z", "card.json")))
    nm = {}
    for b in card["bouts"]:
        nm[b["a_id"]], nm[b["b_id"]] = b["a_name"], b["b_name"]
    real = {}
    for r in d["bouts"]:
        if r["date"] in ("2026-09-19", "2026-09-20"):
            for tag, fid, won in (("a", r["a"], r["y"] == 1), ("b", r["b"], r["y"] == 0)):
                real[nm.get(fid, fid)] = dk_scoring.ufc_points(dict(zip(d["box_cols"], r["box_" + tag])), won,
                                                               r["method"], r.get("period"), r.get("clock"),
                                                               int(r.get("rounds") or 3))
    house = ["Gable Steveson", "Ryan Gandra", "Giga Chikadze", "Mauricio Ruffy", "Iwo Baraniewski", "Alexandre Pantoja"]
    legal = ["Ryan Gandra", "Iwo Baraniewski", "Edmen Shahbazyan", "Joshua Van", "Alexandre Pantoja", "Mauricio Ruffy"]
    rep = json.load(open(os.path.join(_ROOT, "research", "data", "ufc_dd", "dfs_cmp_331.json")))
    ck("UD1a DraftKings' MMA table off ESPN's box reproduces the review's UFC 331 figures to the cent: Van 136.99, "
       "Pantoja 102.73, the house-rule max-projection lineup 262.97, the DraftKings-legal one 467.07 (and the "
       "committed replay says the same)",
       real["Joshua Van"] == 136.99 and real["Alexandre Pantoja"] == 102.73
       and round(sum(real[n] for n in house), 2) == 262.97 and round(sum(real[n] for n in legal), 2) == 467.07
       and (rep["van"], rep["pantoja"], rep["receipt_house_440_1"], rep["receipt_dk_459_1"]) == (136.99, 102.73, 262.97, 467.07),
       str((real.get("Joshua Van"), real.get("Alexandre Pantoja"))))
    box = {"SSL": 10, "TSL": 14, "TDL": 1, "KD": 1, "TIC": 30, "RV": 1}
    ck("UD1b the table's terms: 0.2 every strike landed + 0.2 more a significant one, 5 a takedown, 10 a knockdown, "
       "0.03 a control second, 5 a reversal; a round-1 finish inside 60 s pays 90 + 25; a decision 30; a loss nothing",
       dk_scoring.ufc_points(box, False, "ko", 1, "0:45") == round(0.2 * 14 + 0.2 * 10 + 5 + 10 + 0.9 + 5, 2)
       and dk_scoring.ufc_points(box, True, "ko", 1, "0:45") == round(0.2 * 14 + 0.2 * 10 + 5 + 10 + 0.9 + 5 + 115, 2)
       and dk_scoring.ufc_points(box, True, "dec", 3, "5:00") == round(0.2 * 14 + 0.2 * 10 + 5 + 10 + 0.9 + 5 + 30, 2)
       and dk_scoring.ufc_points(box, True, "sub", 2, "1:00") == round(0.2 * 14 + 0.2 * 10 + 5 + 10 + 0.9 + 5 + 70, 2))

    # ================= UD2: reversals at the measured rate =================
    import ufc_sim as S
    src = inspect.getsource(S.simulate_bout)
    a6 = dict(ufc_data._default("A", "A", 5), ss_pm=5.1, td_p15=3.5, record_w=3, record_l=2)
    b6 = dict(ufc_data._default("B", "B", 5), ss_pm=3.2, td_p15=0.5, record_w=2, record_l=3)
    with _patched((ufc_data, "career_profile", lambda fid: None)):
        r1 = S.simulate_bout(dict(a6), dict(b6), rounds=3, n=4000, seed=9)
        with _patched((S, "_RV_PM", 0.0)):
            r0 = S.simulate_bout(dict(a6), dict(b6), rounds=3, n=4000, seed=9)
    diff = [x - y for x, y in zip(r1["a"]["dk_arr"], r0["a"]["dk_arr"])]
    ck("UD2a reversals are drawn at the measured 0.0117 a fighter-minute from their own stream (switching them off "
       "moves only points, in whole reversals, and never the winner, method or round); the old 0.6-a-takedown "
       "'advances' are drawn and thrown away, not paid",
       S._RV_PM == 0.0117 and "_pois(0.6 * td, rng)\n" in src and "adv = _pois(_RV_PM * end_min, rng_rv)" in src
       and r1["a"]["won_arr"] == r0["a"]["won_arr"] and r1["samples"] == r0["samples"]
       and all(x > -1e-9 and abs(round(x / 5.0) * 5.0 - x) < 0.051 for x in diff)
       and 0 < sum(diff) / len(diff) < 5 * 0.0117 * 15 * 1.5, str(sum(diff) / len(diff)))

    # ================= UD3: one field per contest, under DraftKings' rules =================
    pool = _pool()
    grp = (lambda p: p.get("game"))
    simulate._set_values(pool, "projection", 0.6)
    la = simulate.dfs_optimize(pool, 6, 50000, key="proj", exclusive_group=grp)
    lb = simulate.dfs_optimize(pool, 6, 50000, key="ceil_proj", exclusive_group=grp)
    opt = simulate.dfs_optimize(pool, 6, 50000, key="proj")
    ref = sum(p["proj"] for p in opt)
    kw = dict(contest="gpp", entry_fee=20.0, contest_size=5000, exclusive_group=grp, n_iter=60, field_n=200)
    cheap = sorted(pool, key=lambda p: p["salary"])[:6]              # a lineup far under the optimum
    old_a = simulate._contest_sim([la], pool, 6, 50000, 0.6, **kw)
    old_b = simulate._contest_sim([cheap], pool, 6, 50000, 0.6, **kw)
    new_a = simulate._contest_sim([la], pool, 6, 50000, 0.6, ref_total=ref, field_dk_rules=True, **kw)
    new_b = simulate._contest_sim([cheap], pool, 6, 50000, 0.6, ref_total=ref, field_dk_rules=True, **kw)
    new_h = simulate._contest_sim([la], pool, 6, 50000, 0.6, ref_total=ref, field_dk_rules=False, **kw)
    del lb
    ck("UD3a the field no longer depends on the lineup being judged: two lineups meet the SAME field once its floor "
       "reads the slate's optimum (control: under the old floor, 84% of YOUR lineup, a cheaper lineup drew another)",
       new_a and new_b and new_a["field_hash"] == new_b["field_hash"]
       and old_a and old_b and old_a["field_hash"] != old_b["field_hash"],
       str((new_a and new_a["field_hash"], new_b and new_b["field_hash"], old_a and old_a["field_hash"], old_b and old_b["field_hash"])))
    rng = random.Random(1)
    fl_dk = [simulate._field_lineup(pool, 6, 50000, rng, None) for _ in range(300)]
    rng = random.Random(1)
    fl_house = [simulate._field_lineup(pool, 6, 50000, rng, grp) for _ in range(300)]

    def pairs(ln):
        g = [p["game"] for p in ln or []]
        return sum(1 for x in set(g) if g.count(x) > 1)
    src_b = inspect.getsource(simulate.dfs_build)
    ck("UD3b the field is drawn under DraftKings' rules (the public can roster both fighters of a bout; our house "
       "rule binds only our entries), and the builder's contest sim and sample probe both pass the slate optimum",
       any(pairs(x) for x in fl_dk) and not any(pairs(x) for x in fl_house)
       and new_h and new_h["field_hash"] != new_a["field_hash"]
       and src_b.count("ref_total=ref_total, field_dk_rules=field_dk") == 2
       and '_opt = dfs_optimize(players, roster, cap, key="proj")' in src_b)

    # ================= UD4: the builders side by side =================
    c1 = simulate.ufc_compare(pool)
    c2 = simulate.ufc_compare(pool)
    v = (c1 or {}).get("versions") or {}
    ck("UD4a ufc_compare freezes four versions on one set of inputs -- the builder as it is (no bout twice), the same "
       "under DraftKings' rules, and the six chosen together for the cash line and the top 1% -- every one a legal "
       "six under $50,000, deterministic on its seed, and the pool's values untouched",
       c1 == c2 and set(v) == {"house_proj", "dk_proj", "joint_cash", "joint_top1"}
       and v["house_proj"]["same_bout_pairs"] == 0 and all(len(x["names"]) == 6 and x["salary"] <= 50000 for x in v.values())
       and all(0 <= x["fresh"]["cash_pct"] <= 100 and 0 <= x["fresh"]["top1_pct"] <= 100 for x in v.values())
       and not any("_cmp_v" in p for p in pool) and c1["field_n"] >= 50 and c1["worlds"] == 1000,
       str({k: (x["names"], x["fresh"]) for k, x in v.items()}))
    src_c = inspect.getsource(simulate.ufc_compare)
    ck("UD4b the joint picks are chosen on the EVEN simulated fights and every version is read on the ODD ones; the "
       "field is DraftKings'-rules lineups at 84% of the projection optimum, drawn once for all four",
       "sel, fresh = range(0, L, 2), range(1, L, 2)" in src_c and "rate(t[1], cash_line, sel)" in src_c
       and "rate(sc, cash_line, fresh)" in src_c and "_field_lineup(players, roster, cap, rng, None)" in src_c
       and "floor_q = 0.84 * sum(p[\"proj\"] for p in b)" in src_c)
    ck("UD4c with no simulated fights there is nothing to compare (None, never a guess)",
       simulate.ufc_compare([dict(p, arr=None) for p in pool]) is None)

    # ================= UD5: the look-back grades UFC off ESPN's box =================
    ev_ref = "http://x/events/600099?lang=en"
    state = {"st": "STATUS_FINAL"}

    def comp(cid, a, b, aw, result, period, clock):
        return {"id": cid, "format": {"regulation": {"periods": 3}}, "status": {"$ref": f"u/status/{cid}"},
                "competitors": [{"winner": aw, "athlete": {"$ref": f"u/ath/{a}"}, "statistics": {"$ref": f"u/st/{a}"}},
                                {"winner": not aw, "athlete": {"$ref": f"u/ath/{b}"}, "statistics": {"$ref": f"u/st/{b}"}}],
                "_res": (result, period, clock)}
    comps = [comp("c1", "11", "12", True, "ko", 1, "0:45"), comp("c2", "13", "14", False, "decision---unanimous", 3, "5:00")]
    names = {"11": "Michael Aswell", "12": "Dan Santos", "13": "Eve Ortiz", "14": "Gabriel Santos"}
    stats = {"11": (30, 44, 1, 1, 40, 0), "12": (5, 9, 0, 0, 0, 0), "13": (60, 81, 2, 0, 200, 1), "14": (70, 90, 0, 0, 30, 0)}

    def fake_get(u):
        if "/events?limit=1000&dates=" in u:
            return {"items": [{"$ref": ev_ref}]}
        if u == ev_ref:
            return {"date": "2026-12-06T01:00Z", "competitions": comps}
        if "u/status/" in u:
            c = next(x for x in comps if x["id"] == u.rsplit("/", 1)[1])
            res, per, clk = c["_res"]
            st_ = state["st"] if c["id"] == "c2" else "STATUS_FINAL"
            return {"type": {"name": st_}, "result": {"name": res}, "period": per, "displayClock": clk}
        if "u/ath/" in u:
            return {"displayName": names[u.rsplit("/", 1)[1]]}
        if "u/st/" in u:
            s_ = stats[u.rsplit("/", 1)[1]]
            keys = ("SSL", "TSL", "TDL", "KD", "TIC", "RV")
            return {"splits": {"categories": [{"stats": [{"abbreviation": k, "value": v_} for k, v_ in zip(keys, s_)]}]}}
        raise AssertionError(u)
    saved = dict(racing._form_cache)
    try:
        racing._form_cache.clear()
        with _patched((ufc_data, "_get", fake_get)):
            got = dfslog.actuals_ufc("ufc:2026-12-05:999")
            racing._form_cache.clear()
            state["st"] = "STATUS_IN_PROGRESS"            # the main event still going, the prelim final
            pend = dfslog.actuals_ufc("ufc:2026-12-05:999")
            racing._form_cache.clear()
            state["st"] = "STATUS_FINAL"
            far = dfslog.actuals_ufc("ufc:2026-11-20:999")          # the card is 16 days later: not this key's
    finally:
        racing._form_cache.clear()
        racing._form_cache.update(saved)
    want_aswell = dk_scoring.ufc_points({"SSL": 30, "TSL": 44, "TDL": 1, "KD": 1, "TIC": 40, "RV": 0}, True, "ko", 1, "0:45")
    ck("UD5a a card graded off ESPN's box: every fighter at DraftKings' table (a 45-second KO with the quick-win "
       "bonus, a decision win), keyed by the fight board's own name key, a surname only where one fighter carries it",
       got and got["michael aswell"] == want_aswell and got["gabriel santos"] == dk_scoring.ufc_points(
           {"SSL": 70, "TSL": 90, "TDL": 0, "KD": 0, "TIC": 30, "RV": 0}, True, "dec", 3, "5:00")
       and got.get("last:aswell") == want_aswell and "last:santos" not in got, str(got))
    ck("UD5b a card with a bout still to finish is not graded (None: the grader retries), nor a key whose card is "
       "more than a week away; a DraftKings 'Jr.' finds ESPN's name; UFC is a graded sport, ready the day after",
       pend is None and far is None
       and dfslog._lookup("ufc", got, {"name": "Michael Aswell Jr."}) == want_aswell
       and dfslog._lookup("ufc", got, {"name": "Dan Santos"}) == got["dan santos"]
       and "ufc" in dfslog.GRADED_SPORTS and "ufc" not in dfslog.NOT_GRADED
       and dfslog._ready("ufc", "2026-12-05", "2026-12-06") and not dfslog._ready("ufc", "2026-12-05", "2026-12-05"))

    # ================= UD6: the frozen comparison before lock =================
    store, logged, slate_calls = {}, [], []
    board_in = {"event": "UFC Test", "bouts": [{"start_ts": now + 30 * 60}, {"start_ts": now + 90 * 60}]}

    def run_capture(board, t=None):
        with _patched((__import__("ufc_combo"), "_board", lambda: board),
                      (__import__("dk"), "slate_for", lambda sport, **k: slate_calls.append(sport) or {
                          "csv": "x", "draft_group_id": 4242, "starts": "2026-12-05T18:00:00"}),
                      (simulate, "parse_dk_csv", lambda text: [dict(p) for p in pool]),
                      (simulate, "apply_ufc", lambda players: {"matched": len(players)}),
                      (dfslog, "adjust", lambda sport, players: None),
                      (boardshare, "get", lambda name, default=None: (store.get(name), 0)),
                      (boardshare, "put", lambda name, payload: store.__setitem__(name, payload)),
                      (dfslog, "log_lineups", lambda *a, **k: logged.append((a, k)) or 1)):
            return ufc_dfs_cmp.capture(now=t)
    p1 = run_capture(board_in)
    n1 = len(logged)
    p2 = run_capture(board_in)
    early = dict(board_in, bouts=[{"start_ts": now + 3 * 3600}])
    calls_before = len(slate_calls)
    p3 = run_capture(early)
    objs = sorted(a[6] for a, _k in logged)
    ck("UD6a inside the window (45 to 10 minutes before the first bell) the four versions are frozen once, kept as "
       "ufc_dfs_cmp_<draft group> and each logged into the look-back as cmp:<version>; a second look changes "
       "nothing; three hours out nothing is read at all",
       p1 and "ufc_dfs_cmp_4242" in store and n1 == 4 and len(logged) == 4 and p2 == p1
       and objs == ["cmp:dk_proj", "cmp:house_proj", "cmp:joint_cash", "cmp:joint_top1"]
       and p3 is None and len(slate_calls) == calls_before
       and ufc_dfs_cmp.in_window(now + 11 * 60, now) and not ufc_dfs_cmp.in_window(now + 9 * 60, now)
       and not ufc_dfs_cmp.in_window(now + 46 * 60, now), str((objs, n1, len(store))))
    rec = inspect.getsource(__import__("mlb_recorder")._loop)
    import app
    ck("UD6b the recorder runs it every pass, the capture is kept a week, the route reads it, and nothing builds a "
       "fight simulation or enters a contest",
       "ufc_dfs_cmp.tick()" in rec and "ufc_dfs_cmp_" in boardshare._KEEP_LONG
       and hasattr(app, "api_ufc_dfs_compare") and "simulate_bout" not in inspect.getsource(ufc_dfs_cmp)
       and "draftkings.com" not in inspect.getsource(ufc_dfs_cmp))
    del ufc_prices, ufc_sim


def main():
    fails = []

    def ck(name, ok, detail=""):
        print(("  ok   " if ok else "  FAIL ") + name + ("" if ok or not detail else f"\n         {detail}"))
        if not ok:
            fails.append(name)
    run(ck)
    print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAILED'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
