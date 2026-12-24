"""Guards for the UFC DFS review of 2026-12-03 (section UD; research/reports/ufc_deep_dive.md section I).

UD1  DraftKings' MMA table off ESPN's box (dk_scoring.ufc_points) reproduces the review's UFC 331 figures exactly.
UD2  reversals at the measured rate: the old "advances" draw (not a DraftKings category) is drawn and discarded.
UD3  one field per contest: its floor reads the slate's projection optimum, never the lineup being judged, and it
     is drawn under DraftKings' rules (a house rule binds our entries only).
UD4  simulate.ufc_compare: the builders on one set of inputs, deterministic, chosen on half the fights.
UD5  the look-back grades UFC lineups off ESPN's box (dfslog.actuals_ufc), never a card still in progress.
UD9  the builder's four dropdown buttons are frozen beside the comparison, each exactly as its button builds it.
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
os.environ["VIGIL_UFC"] = os.environ["VIGIL_TENNIS"] = "on"      # paused in production (sport_pause): its code is still guarded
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
       c1 == c2 and {"house_proj", "dk_proj", "joint_cash", "joint_top1"} <= set(v)
       and v["house_proj"]["same_bout_pairs"] == 0 and all(len(x["names"]) == 6 and x["salary"] <= 50000 for x in v.values())
       and all(0 <= x["fresh"]["cash_pct"] <= 100 and 0 <= x["fresh"]["top1_pct"] <= 100 for x in v.values())
       and not any("_cmp_v" in p for p in pool) and c1["field_n"] >= 50 and c1["worlds"] == 1000,
       str({k: (x["names"], x["fresh"]) for k, x in v.items()}))
    src_c = inspect.getsource(simulate.ufc_compare)
    ck("UD4b the joint picks are chosen on one half of the simulated fights and every version is read on the other, "
       "the same evaluation fights for all four; the field is DraftKings'-rules lineups at 84% of the projection "
       "optimum, drawn once for all four",
       "rate(t[1], cash_sel)" in src_c and "sc = scores(V_eval, names)" in src_c and "rate(sc, cash_ev)" in src_c
       and "_field_lineup(players, roster, cap, rng, None)" in src_c
       and "floor_q = 0.84 * sum(p[\"proj\"] for p in b)" in src_c and "V_sel, V_eval = _cmp_worlds(players, seed)" in src_c)
    # the resampling: each bout's ORIGINAL fights split in two first, each half resampled to the market alone.
    # Raw points that ARE the fight's index make every draw traceable.
    rp = []
    for i in range(6):
        won = [1 if (k * 7 + i) % 10 < 6 else 0 for k in range(1000)]
        for side, w_ in (("a", won), ("b", [1 - x for x in won])):
            rp.append({"name": f"F{i}{side}", "salary": 8000, "proj": 50.0, "game": f"G{i}",
                       "_ufc_raw": {"bout": i, "dk": [float(k) for k in range(1000)], "won": w_,
                                    "target": 72.0 if side == "a" else 28.0}})
    W0, W1 = simulate._cmp_worlds(rp, 1234)
    rp_f = [dict(p, lookback_factor=1.1) if p["name"] == "F0a" else p for p in rp]
    W0f, _W1f = simulate._cmp_worlds(rp_f, 1234)
    scaled = all(abs(x - 1.1 * y) < 1e-9 for x, y in zip(W0f["F0a"], W0["F0a"])) and W0f["F0b"] == W0["F0b"]
    disjoint = all(not (set(W0[f"F{i}a"]) & set(W1[f"F{i}a"])) for i in range(6))
    paired = all(W0[f"F{i}a"] == W0[f"F{i}b"] for i in range(6))
    share = [sum(1 for k in W0[f"F{i}a"] if rp[2 * i]["_ufc_raw"]["won"][int(k)]) / len(W0[f"F{i}a"]) for i in range(6)]
    blend = []
    for i in range(6):                                   # the board's own resample, split afterwards: the defect
        fa = {"won_arr": rp[2 * i]["_ufc_raw"]["won"], "dk_arr": [float(k) for k in range(1000)], "fair_win": 72.0,
              "kalshi_cents": 70}
        fb = {"won_arr": rp[2 * i + 1]["_ufc_raw"]["won"], "dk_arr": [float(k) for k in range(1000)]}
        simulate._reblend_bout(fa, fb, seed=i)
        blend.append(len(set(fa["blend_arr"][1::2]) & set(fa["blend_arr"][0::2])))
    ck("UD4d (the outside review's check) the half that chooses and the half that scores never share a simulated "
       "fight: each bout's fights are split BEFORE resampling to the market (both fighters on the same draws, each "
       "half at the market's 72%) -- where splitting the board's resampled array afterwards shares hundreds",
       disjoint and paired and all(abs(x - 0.72) < 0.005 for x in share) and min(blend) > 100 and scaled,
       str((disjoint, paired, share, blend)))
    ck("UD4c with no simulated fights there is nothing to compare (None, never a guess)",
       simulate.ufc_compare([dict(p, arr=None) for p in pool]) is None)

    # ================= UD9: the builder's four buttons, frozen beside the comparison =================
    # (an outside review, 2026-12-04: the comparison held only Cash of the owner's four dropdown choices). A card of
    # its own where the four buttons MUST disagree -- the Cash six carry low ceilings and a market that fades them,
    # the Ceiling six are the field's chalk -- so a button built down the wrong path cannot pass by coincidence.
    pool9 = [dict(p, value=-7.0, fair_win=55.0) for p in pool]
    cash6 = {p["name"] for p in simulate.dfs_optimize([dict(p) for p in pool9], 6, 50000, key="proj",
                                                       exclusive_group=grp)}
    for p in pool9:
        p["ceil_proj"] = p["proj"] * (1.05 if p["name"] in cash6 else 1.9)
        p["fades_market"] = p["name"] in cash6
    ceil6 = {p["name"] for p in simulate.dfs_optimize([dict(p) for p in pool9], 6, 50000, key="ceil_proj",
                                                       exclusive_group=grp)}
    for p in pool9:
        p["own"] = 70.0 if p["name"] in ceil6 else 1.0
    st0 = random.getstate()
    c3 = simulate.ufc_compare(pool9)
    global_untouched = random.getstate() == st0      # leverage drew on its own seeded generator, never the module's
    v3 = (c3 or {}).get("versions") or {}

    def button(obj, seed):
        pc = [dict(p) for p in pool9]
        if obj == "leverage":
            lu = simulate._leverage_lineup(pc, 6, 50000, 0.6, grp, rng=random.Random(seed))
        else:
            simulate._set_values(pc, obj, 0.6)
            lu = simulate.dfs_optimize(pc, 6, 50000, exclusive_group=grp)
        return sorted(p["name"] for p in lu)
    want = {f"btn_{k}": button(obj, (c3 or {}).get("button_leverage_seed")) for k, obj in
            (("cash", "projection"), ("ceiling", "ceiling"), ("leverage", "leverage"), ("confident", "confidence"))}
    distinct = len({tuple(w) for w in want.values()}) == 4
    src_b = inspect.getsource(simulate.dfs_build)
    ck("UD9a the comparison also freezes the builder's four dropdown buttons -- Cash, GPP (max ceiling), GPP leverage, "
       "Most confident -- each exactly the six that button's own path builds on the same players (dfs_build: "
       "_set_values then the one-fighter-a-bout optimizer; leverage's jittered restarts), on a card where the four "
       "disagree, every one read on the same evaluation fights, legal under $50,000 with no bout twice",
       distinct and all(v3.get(k, {}).get("names") == w for k, w in want.items())
       and all(len(v3[k]["names"]) == 6 and v3[k]["salary"] <= 50000 and v3[k]["same_bout_pairs"] == 0
               and 0 <= v3[k]["fresh"]["top1_pct"] <= 100 for k in want)
       and "_set_values(players, objective, cv)" in src_b
       and "lu = dfs_optimize(players, roster, cap, exclusive_group=exclusive)" in src_b
       and "lu = _leverage_lineup(players, roster, cap, cv, exclusive)" in src_b
       and '"ufc": 0.6' in src_b and simulate.UFC_CMP_CV == 0.6
       and 'exclusive = (lambda p: p.get("game")) if sport == "ufc" else None' in src_b,
       str((distinct, {k: (v3.get(k, {}).get("names"), w) for k, w in want.items()})))
    ck("UD9b leverage is rebuilt exactly from its saved seed (its restarts draw on that seeded generator and never the "
       "module's, two captures agree, the seed is stamped), the button "
       "itself still draws on the module's generator (its call passes no rng), and building the buttons writes "
       "nothing into the players passed in (every value still the sentinel), so the first four versions see the "
       "pool exactly as before",
       c3 is not None and global_untouched and c3 == simulate.ufc_compare(pool9)
       and c3["button_leverage_seed"] == c3["seed"] + 2 and all(p["value"] == -7.0 for p in pool9),
       str(((c3 or {}).get("button_leverage_seed"), sorted({p["value"] for p in pool9}))))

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
    # the grader's own clock pinned to the card's next day: actuals_ufc calls a bout still open two ET days after its
    # card off (stale), and with the real clock this check flipped at midnight ET 2026-12-07 -- the fixture's card
    # (2026-12-06T01:00Z, ET 12-05) turned two days old and its in-progress main event read as called off
    import clock as _clock_ud5
    import datetime as _dt_ud5
    try:
        racing._form_cache.clear()
        with _patched((ufc_data, "_get", fake_get), (_clock_ud5, "today_et", lambda: _dt_ud5.date(2026, 12, 6))):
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

    import clock

    def et_str(ts):          # DraftKings' lobby writes Eastern time with no zone (nfl_dfs.iso_ts)
        import datetime as _dt
        return _dt.datetime.fromtimestamp(ts, clock.ET).strftime("%Y-%m-%dT%H:%M:%S")
    dk_start = {"ts": now + 30 * 60}

    def run_capture(board, t=None, log_fn=None):
        with _patched((__import__("ufc_combo"), "_board", lambda: board),
                      (__import__("dk"), "slate_for", lambda sport, **k: slate_calls.append(sport) or {
                          "csv": "x", "draft_group_id": 4242, "starts": et_str(dk_start["ts"])}),
                      (simulate, "parse_dk_csv", lambda text: [dict(p) for p in pool]),
                      (simulate, "apply_ufc", lambda players: {"matched": len(players)}),
                      (dfslog, "adjust", lambda sport, players: None),
                      (boardshare, "get", lambda name, default=None: (store.get(name), 0)),
                      (boardshare, "put", lambda name, payload: store.__setitem__(name, payload)),
                      (dfslog, "log_lineups", log_fn or (lambda *a, **k: logged.append((a, k)) or 1))):
            return ufc_dfs_cmp.capture(now=t)
    p1 = run_capture(board_in)
    n1 = len(logged)
    p2 = run_capture(board_in)
    early = dict(board_in, bouts=[{"start_ts": now + 3 * 3600}])
    calls_before = len(slate_calls)
    p3 = run_capture(early)
    NV = len((p1 or {}).get("versions") or {})                # the comparison's four and the builder's four buttons
    objs = sorted(a[6] for a, _k in logged[:NV])
    ck("UD6a inside the window (45 to 10 minutes before the first bell) the eight versions (the comparison's four, the builder's four buttons) are frozen once, kept as "
       "ufc_dfs_cmp_<draft group> and each logged into the look-back as cmp:<version>; a second look changes "
       "nothing (it re-offers the SAME four rows, which the look-back's INSERT OR IGNORE keeps once); three hours "
       "out nothing is read at all",
       p1 and "ufc_dfs_cmp_4242" in store and NV == 8 and n1 == NV and len(logged) == 2 * NV
       and logged[:NV] == logged[NV:] and p2 == p1
       and objs == ["cmp:btn_cash", "cmp:btn_ceiling", "cmp:btn_confident", "cmp:btn_leverage", "cmp:dk_proj",
                    "cmp:house_proj", "cmp:joint_cash", "cmp:joint_top1"]
       and p3 is None and len(slate_calls) == calls_before
       and ufc_dfs_cmp.in_window(now + 11 * 60, now) and not ufc_dfs_cmp.in_window(now + 9 * 60, now)
       and not ufc_dfs_cmp.in_window(now + 46 * 60, now), str((objs, n1, len(store))))
    # a capture whose logging failed is logged on the next look (the payload carries its rows; INSERT OR IGNORE)
    store.clear()
    logged.clear()

    def boom(*a, **k):
        raise RuntimeError("database is locked")
    try:
        run_capture(board_in, log_fn=boom)
    except RuntimeError:
        pass
    n_after_fail = len(logged)
    p5 = run_capture(board_in)
    ck("UD6c a capture stored but not logged (the look-back write failed) is logged on the next look, from the "
       "stored payload's own rows -- the write-once board never strands the four versions",
       "ufc_dfs_cmp_4242" in store and n_after_fail == 0 and len(logged) == NV and p5 == store["ufc_dfs_cmp_4242"],
       str((n_after_fail, len(logged))))
    store.clear()
    logged.clear()
    dk_start["ts"] = now - 60                      # DraftKings' slate already under way: ESPN's bell still ahead
    notes = []
    with _patched((__import__("errlog"), "note", lambda code, exc=None, msg="", path=None, detail=None: notes.append(code))):
        p6 = run_capture(board_in)
    dk_start["ts"] = now + 30 * 60
    ck("UD6d a DraftKings slate that has already started is never frozen as 'before lock' (ledgered UFCCMP-locked), "
       "whatever ESPN's first bell says",
       p6 is None and not store and not logged and "UFCCMP-locked" in notes, str(notes))
    store.clear()
    logged.clear()
    late_espn = dict(board_in, bouts=[{"start_ts": now + 90 * 60}])  # ESPN's bell 90 min out: outside its own window
    dk_start["ts"] = now + 30 * 60                                   # ...but DraftKings locks in 30
    p7 = run_capture(late_espn)
    ck("UD6e a DraftKings slate that locks well before ESPN's first bell is still captured: inside 150 minutes of "
       "ESPN's bell the slate is read and the window runs off the EARLIER lock",
       p7 and "ufc_dfs_cmp_4242" in store and len(logged) == NV, str((bool(p7), len(logged))))
    rec = inspect.getsource(__import__("mlb_recorder")._loop)
    import app
    ck("UD6b the recorder runs it every pass, the capture is kept a week, the route reads it, and nothing builds a "
       "fight simulation or enters a contest",
       "ufc_dfs_cmp.tick()" in rec and "ufc_dfs_cmp_" in boardshare._KEEP_LONG
       and hasattr(app, "api_ufc_dfs_compare") and "simulate_bout" not in inspect.getsource(ufc_dfs_cmp)
       and "draftkings.com" not in inspect.getsource(ufc_dfs_cmp))

    # ================= UD7: Fable's review (2026-12-03) =================
    import sqlite3
    import tempfile
    import store as _store
    tmp = tempfile.mkdtemp(prefix="ud7_")
    keep_db = _store.DB_PATH
    _store.DB_PATH = os.path.join(tmp, "markets.db")
    try:
        dfslog._ensure()
        rows_ = [("ufc:2026-11-20:111", None, "Old Guy"),          # logged before the scoring change: NULL
                 ("ufc:2026-12-04:222", 2, "New Guy"),             # the same card built on two days ...
                 ("ufc:2026-12-05:222", 2, "Newer Guy")]           # ... is one event
        with sqlite3.connect(_store.DB_PATH) as c:
            for i, (ek, sc, who) in enumerate(rows_):
                c.execute("INSERT INTO dfs_builds (ts, sport, event_key, event_date, objective, players, graded, "
                          "actual_players, key, scoring) VALUES (?,?,?,?,?,?,1,?,?,?)",
                          (int(now), "ufc", ek, ek.split(":")[1], "projection",
                           json.dumps([{"name": who, "pos": "F"}]), json.dumps([[who, 50.0, 70.0]]), f"k{i}", sc))
        pairs_ = dfslog._graded_pairs("ufc")
        ck("UD7a (blocking in Fable's review) the look-back's correction fits only UFC rows projected under the "
           "current scoring: a row logged before DraftKings' strike term (scoring NULL) is graded and shown but never "
           "fitted -- its actual/projected would read ~1.1-1.15 and scale every new projection up -- and one card "
           "built on two days is ONE event",
           sorted(p_[0] for p_ in pairs_) == ["ufc:dg:222", "ufc:dg:222"] and len(pairs_) == 2
           and dfslog.SCORING["ufc"] == 2 and "SCORING.get(sport, 1)))" in inspect.getsource(dfslog.log_build)
           and "SCORING.get(sport, 1)))" in inspect.getsource(dfslog.log_lineups), str(pairs_))
        # the negative cache: a card not over is not re-read for every row of it
        calls = []
        with _patched((dfslog, "actuals_ufc", lambda k: calls.append(k) or None)):
            dfslog._pending.clear()
            a1 = dfslog._actuals("ufc", "ufc:2026-12-05:222")
            a2 = dfslog._actuals("ufc", "ufc:2026-12-05:222")
            dfslog._pending[("ufc", "ufc:2026-12-05:222")] -= dfslog._PENDING_S + 1
            a3 = dfslog._actuals("ufc", "ufc:2026-12-05:222")
        ck("UD7b a card that is not over is asked once per ten minutes, not once per ungraded lineup",
           a1 is None and a2 is None and a3 is None and len(calls) == 2, str(calls))
    finally:
        _store.DB_PATH = keep_db
        dfslog._pending.clear()
    # the card's Eastern date: a Sunday build never matches last night's card
    saved = dict(racing._form_cache)
    try:
        racing._form_cache.clear()
        state["st"] = "STATUS_FINAL"
        with _patched((ufc_data, "_get", fake_get)):
            sat = dfslog.actuals_ufc("ufc:2026-12-05:999")
            racing._form_cache.clear()
            sun = dfslog.actuals_ufc("ufc:2026-12-06:999")         # ESPN's stamp is 2026-12-06T01:00Z = Sat 20:00 ET
            racing._form_cache.clear()
            state["st"] = "STATUS_SCHEDULED"                       # never marked final, never marked off
            import clock as _clock
            import datetime as _dt
            with _patched((_clock, "today_et", lambda: _dt.date(2026, 12, 6))):
                fresh_ = dfslog.actuals_ufc("ufc:2026-12-05:999")
            racing._form_cache.clear()
            with _patched((_clock, "today_et", lambda: _dt.date(2026, 12, 8))):
                late_ = dfslog.actuals_ufc("ufc:2026-12-05:999")
    finally:
        racing._form_cache.clear()
        racing._form_cache.update(saved)
        state["st"] = "STATUS_FINAL"
    ck("UD7c a UFC card is matched on its EASTERN date (a Saturday-evening card is Sunday in UTC; a Sunday build for "
       "next week's card never takes last night's), and a bout ESPN never closes is called off two days on, not "
       "pending forever",
       sat and not sun and fresh_ is None and late_ and "michael aswell" in late_ and "gabriel santos" not in late_,
       str((bool(sat), sun, fresh_, sorted(late_ or {}))))
    keep_streak = ufc_sim._degraded_streak[0]
    ttls = []
    for k in (1, 2, 3, 4, 12):
        ufc_sim._degraded_streak[0] = k
        ttls.append(ufc_sim._degraded_ttl())
    ufc_sim._degraded_streak[0] = keep_streak
    # ================= UD8: Kalshi's goes-the-distance price, kept before every fight =================
    import ufc_distance_log as UDL
    import predlog as _pl
    tk_day = time.strftime("%y%b%d", time.gmtime(now + 3 * 86400)).upper()
    dboard = {"bouts": [
        {"a": {"name": "A One", "ticker": f"KXUFCFIGHT-{tk_day}AAABBB-AAA"}, "b": {"name": "B Two"},
         "start_ts": now + 3 * 86400, "method": {"dec": 61.5}},
        {"a": {"name": "C Three", "ticker": f"KXUFCFIGHT-{tk_day}CCCDDD-CCC"}, "b": {"name": "D Four"},
         "start_ts": now - 60, "method": {"dec": 40.0}},                       # under way: never logged
        {"a": {"name": "E Five"}, "b": {"name": "F Six"}, "start_ts": None, "method": {"dec": 50.0}}]}
    mkts = [{"ticker": f"KXUFCDISTANCE-{tk_day}AAABBB", "event_ticker": f"KXUFCDISTANCE-{tk_day}AAABBB",
             "yes_ask_dollars": "0.58", "yes_bid_dollars": "0.55", "volume_fp": "900", "open_interest_fp": "300",
             "close_time": "2027-01-01T00:00:00Z"},
            {"ticker": f"KXUFCDISTANCE-{tk_day}CCCDDD", "event_ticker": f"KXUFCDISTANCE-{tk_day}CCCDDD",
             "yes_ask_dollars": "0.40", "yes_bid_dollars": "0.38", "volume_fp": "900", "open_interest_fp": "300",
             "close_time": "2027-01-01T00:00:00Z"}]
    tmp8 = tempfile.mkdtemp(prefix="ud8_")
    keep8 = _store.DB_PATH
    _store.DB_PATH = os.path.join(tmp8, "markets.db")
    logged8 = []
    try:
        with _patched((__import__("ufc_combo"), "_board", lambda: dboard),
                      (__import__("ufc_combo"), "_series", lambda name: mkts if name == "KXUFCDISTANCE" else []),
                      (_pl, "log_many", lambda model, rows: logged8.append((model, list(rows))) or len(rows)),
                      (UDL, "_due", lambda board, t: True)):      # storage alone here; the pacing is UD10
            n8 = UDL.tick(now=now)
            n8b = UDL.tick(now=now + 600)                         # unchanged ten minutes on: not stored again
            n8c = UDL.tick(now=now + 600 + UDL.HEARTBEAT_S)      # an hour on: the heartbeat
            mkts[0]["yes_bid_dollars"] = "0.56"
            n8d = UDL.tick(now=now + 1200 + UDL.HEARTBEAT_S)     # the bid moved: stored
            mkts[0]["yes_bid_dollars"] = "0.55"
            import store as _st8
            with _st8._conn() as c8:
                c8.execute(f"INSERT INTO {UDL.TABLE} (ticker, ts) VALUES ('OLD', ?)", (int(now - 70 * 86400),))
            UDL.tick(now=now + 1800 + UDL.HEARTBEAT_S)
            with _st8._conn() as c8:
                n_old = c8.execute(f"SELECT COUNT(*) FROM {UDL.TABLE} WHERE ticker='OLD'").fetchone()[0]
                n_all = c8.execute(f"SELECT COUNT(*) FROM {UDL.TABLE}").fetchone()[0]
        rec8 = UDL.recent(days=30)
    finally:
        _store.DB_PATH = keep8
    ck("UD8 each pass keeps, for every bout provably ahead, Kalshi's goes-the-distance bid / ask / mid and depth beside "
       "the simulator's P(decision), timestamped (a bout under way or with no known start never) -- stored when the "
       "book moved or an hour on, pruned past 60 days, so the table cannot grow every ten minutes forever; its first "
       "sighting goes to the record as bucket ufc_dist with Kalshi's mid beside it; the read is SQL, thinned",
       n8 == 1 and n8b == 0 and n8c == 1 and n8d == 1 and n_old == 0 and n_all == 4
       and [r["fight"] for r in rec8] == ["A One vs B Two"] * len(rec8) and 1 <= len(rec8) <= 4
       and rec8[0]["bid"] == 55 and rec8[0]["ask"] == 58 and rec8[0]["sim_dec"] == 61.5
       and logged8 and logged8[0][0] == "ufc_dist" and logged8[0][1][0][1] == 0.615
       and abs(logged8[0][1][0][3] - 0.565) < 1e-9
       and "ufc_distance_log.tick()" in inspect.getsource(__import__("mlb_recorder")._loop),
       str((n8, n8b, n8c, n8d, n_old, n_all, rec8[:1], logged8[:1])))
    # ================= UD10: the distance series is read at a pace Kalshi's budget allows =================
    reads10, keep10 = [], dict(UDL._PACE)
    far = {"bouts": [{"start_ts": now + 3 * 86400}]}
    near = {"bouts": [{"start_ts": now + 2 * 3600}, {"start_ts": now - 600}]}

    class _E429(Exception):
        code = 429
    fail = [False]

    def _series10(name):
        reads10.append(name)
        if fail[0]:
            raise _E429("Too Many Requests")
        return []
    try:
        UDL._PACE.update(read=0.0, cool_until=0.0)
        with _patched((__import__("ufc_combo"), "_series", _series10)):
            for k, (b10, dt) in enumerate([(far, 0), (far, 600), (far, 1800), (near, 1900), (near, 2500)]):
                with _patched((__import__("ufc_combo"), "_board", lambda b10=b10: b10)):
                    UDL.tick(now=now + dt)
            n_before = len(reads10)
            fail[0] = True
            with _patched((__import__("ufc_combo"), "_board", lambda: near)):
                UDL.tick(now=now + 3000)                              # refused: cool down
                fail[0] = False
                UDL.tick(now=now + 3600)                              # inside the cooldown: not read
                UDL.tick(now=now + 3000 + UDL.COOL_S + 1)             # after it: read
    finally:
        UDL._PACE.clear()
        UDL._PACE.update(keep10)
    ck("UD10 Kalshi's distance series (a LIST read, 50 of the IP's 600 tokens) is read every pass only within six hours "
       "of the card's next first bell, at most every 30 minutes before that, and not at all for 30 minutes after a 429 "
       "(its first day: 14 refusals of its own and 8 of the UFC page's market map beside it)",
       n_before == 4 and len(reads10) == 6 and UDL.NEAR_S == 6 * 3600 and UDL.FAR_EVERY_S == 1800
       and UDL.COOL_S == 1800, str((n_before, len(reads10))))
    wf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".github", "workflows",
                           "error-log.yml")).read()
    ck("UD11 the error-log workflow pulls the newest UFC pre-lock comparison (/api/ufc/dfs/compare) to sim-history: the "
       "capture's quiet paths (no board, no first bell, outside the window) log nothing, so an empty ledger never "
       "proved a card was captured (2026-12-05)",
       '"ufc-dfs-compare:/api/ufc/dfs/compare"' in wf and '@app.route("/api/ufc/dfs/compare")' in open(
           os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app.py")).read(), "")
    ck("UD7d a board that keeps coming back degraded is rebuilt on a doubling clock (10, 20, 40, 80 minutes ... never "
       "past the clean board's six hours), not a full card simulation every ten minutes",
       ttls == [600, 1200, 2400, 4800, 6 * 3600] and "_degraded_ttl()" in inspect.getsource(ufc_sim.board), str(ttls))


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
