"""Guards for the UFC contest payout fix (handoff 9.1, 2026-12-16; section UP).

The tab sends DraftKings' own payout table for the contest picked (dk.contest_detail's tiers) with every build. The
NFL route used it; the UFC / racing route and the LoL route dropped it, so their cards printed the modelled curve's
paid count (mlb_dfs._gpp_curve: 20% of the field) and an ROI priced off it. A 26,525-entry contest reads 5,305 paid
on that curve whatever DraftKings pays -- the shape of the 5,305 vs 4,706 the owner saw on 12-12.

UP1  simulate._dk_payout_table is nfl_dfs.payout_table line for line (body) and answer for answer.
UP2  the UFC contest sim prices DraftKings' table when it has one: 4,706 paid, its first prize and pool, stamped
     "draftkings"; without one the modelled 20% curve (5,305 paid), stamped "model". A table that cannot be trusted
     (overlapping tiers, more places than entries) falls back to the model and says so.
UP3  the routes pass the table through (UFC / racing and LoL), and every answer carries the readability flags and
     the "not validated" statement the card prints.
UP4  the LoL contest sim prices the same table the same way.

    python3 tests/guards_auto_ufc_payouts.py      # exits 1 on any failed check
"""
import ast
import inspect
import json
import os
import random
import sys
import textwrap

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

def _body(fn):
    """The function's statements without its docstring, as an AST dump (formatting and comments ignored)."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    f = tree.body[0]
    body = f.body[1:] if (f.body and isinstance(f.body[0], ast.Expr)
                          and isinstance(getattr(f.body[0], "value", None), ast.Constant)) else f.body
    return [ast.dump(b) for b in body]


def _ladder(C=26525, paid=4706, fee=20.0, rake=0.15, seed=5):
    """A DraftKings-shaped ladder: single places at the top, widening tiers below, paying exactly `paid` places,
    the min cash 1.5x the fee, summing near (1 - rake) x fee x C."""
    rng = random.Random(seed)
    tiers, r = [], 1
    widths = [1] * 10 + [5] * 4 + [10] * 5 + [25] * 4 + [50] * 6 + [100] * 6 + [250] * 4
    prize = 10000.0
    for w in widths:
        hi = min(paid, r + w - 1)
        tiers.append({"from": r, "to": hi, "prize": round(prize, 2)})
        r = hi + 1
        prize = max(1.5 * fee, prize * (0.62 + 0.1 * rng.random()))
        if r > paid:
            break
    if r <= paid:
        tiers.append({"from": r, "to": paid, "prize": 1.5 * fee})
    return tiers


def run(ck):
    import nfl_dfs
    import simulate
    import lol_dfs

    # ================= UP1: the copy is nfl_dfs.payout_table =================
    same_body = _body(simulate._dk_payout_table) == _body(nfl_dfs.payout_table)
    rng = random.Random(11)
    cases = [None, [], [{"from": 1, "to": 1}], [{"from": "x", "to": 2, "prize": 5}],
             [{"from": 0, "to": 2, "prize": 5}], [{"from": 3, "to": 2, "prize": 5}],
             [{"from": 1, "to": 5, "prize": 10}, {"from": 4, "to": 9, "prize": 5}],     # overlapping
             [{"from": 1, "to": 1, "prize": 0}], _ladder(), _ladder(C=900, paid=200, fee=3.0)]
    for _ in range(60):
        n, r, t = rng.randint(1, 12), 1, []
        for _k in range(n):
            w = rng.choice([1, 1, 2, 5, 10, 40])
            gap = rng.choice([0, 0, 0, 1])                                 # an occasional hole in the table
            r += gap
            t.append({"from": r, "to": r + w - 1, "prize": rng.choice([0, 1.5, 3, 25, 400])})
            r += w
        rng.shuffle(t)
        cases.append(t)
    agree, n_checked = True, 0
    for t in cases:
        for C in (None, 50, 26525):
            a, b = simulate._dk_payout_table(t, C), nfl_dfs.payout_table(t, C)
            if (a is None) != (b is None):
                agree = False
                continue
            if a is None:
                continue
            ranks = list(range(0, min(a[1], 400) + 3)) + [a[1], a[1] + 1, 10 ** 6]
            if a[1:] != b[1:] or any(a[0](x) != b[0](x) for x in ranks):
                agree = False
            n_checked += 1
    ck("UP1 simulate._dk_payout_table is nfl_dfs.payout_table: the same statements (docstring aside) and the same "
       "answer on %d tables x three contest sizes (malformed, overlapping, holed, zero-prize, the two ladders)"
       % len(cases), same_body and agree and n_checked > 50, str((same_body, agree, n_checked)))

    # ================= UP2: the UFC contest sim prices DraftKings' table =================
    sys.path.insert(0, os.path.join(_ROOT, "tests"))
    import guards_auto_ufc_dfs as U
    pool = U._pool()
    grp = (lambda p: p.get("game"))
    simulate._set_values(pool, "projection", 0.6)
    la = simulate.dfs_optimize(pool, 6, 50000, key="proj", exclusive_group=grp)
    ref = sum(p["proj"] for p in simulate.dfs_optimize(pool, 6, 50000, key="proj"))
    C = 26525
    tiers = _ladder(C=C, paid=4706)
    tab = nfl_dfs.payout_table(tiers, C)
    kw = dict(contest="gpp", entry_fee=20.0, contest_size=C, exclusive_group=grp, n_iter=60, field_n=200,
              ref_total=ref, field_dk_rules=True, prize_pool=450000.0, first_prize=50000.0)
    dk = simulate._contest_sim([la], pool, 6, 50000, 0.6, payouts=tiers, **kw)
    mod = simulate._contest_sim([la], pool, 6, 50000, 0.6, **kw)
    bad = simulate._contest_sim([la], pool, 6, 50000, 0.6,
                                payouts=[{"from": 1, "to": 5, "prize": 10}, {"from": 4, "to": 9, "prize": 5}], **kw)
    big = simulate._contest_sim([la], pool, 6, 50000, 0.6, payouts=_ladder(C=C, paid=4706),
                                **dict(kw, contest_size=4000))
    ck("UP2a with DraftKings' table the UFC contest sim pays DraftKings' places (4,706 of 26,525), its first prize and "
       "its pool, stamped payouts_from 'draftkings'",
       dk and dk["places_paid"] == 4706 and dk["payouts_from"] == "draftkings"
       and dk["first_prize"] == round(tab[2]) and dk["prize_pool"] == round(tab[3]), json.dumps(dk)[:300])
    ck("UP2b without it, the modelled curve: 20% of 26,525 is 5,305 paid (the 12-12 figure's shape), its pool and "
       "first prize the typed ones, stamped payouts_from 'model'",
       mod and mod["places_paid"] == 5305 == int(round(0.20 * C)) and mod["payouts_from"] == "model"
       and mod["prize_pool"] == 450000 and mod["first_prize"] == 50000, json.dumps(mod)[:300])
    ck("UP2c a table that cannot be trusted (overlapping tiers; more paid places than entries) is never priced: the "
       "model curve, stamped 'model'",
       bad and bad["payouts_from"] == "model" and bad["places_paid"] == 5305
       and big and big["payouts_from"] == "model" and big["places_paid"] == int(round(0.20 * 4000)),
       str((bad and bad["places_paid"], big and big["places_paid"])))
    same_field = dk and mod and dk["field_hash"] == mod["field_hash"]
    ck("UP2d the table moves only the prices: the same sampled field (hash equal), the same cash line's meaning "
       "(the places it pays), and the ROI priced off DraftKings' prizes differs from the curve's",
       same_field and dk["lineups"][0]["roi_pct"] != mod["lineups"][0]["roi_pct"],
       str((same_field, dk and dk["lineups"], mod and mod["lineups"])))
    du_tiers = [{"from": 1, "to": 2000, "prize": 36.0}]
    du = simulate._contest_sim([la], pool, 6, 50000, 0.6, payouts=du_tiers,
                               **dict(kw, contest="double_up", contest_size=4500, prize_pool=None, first_prize=None))
    ck("UP2e a double-up's own (flat) table is priced through the tiers: its places and its prize, not the 45% rule",
       du and du["places_paid"] == 2000 and du["first_prize"] == 36 and du["payouts_from"] == "draftkings"
       and du["prize_pool"] == 72000, json.dumps(du)[:300])

    # ================= UP3: routes pass it, answers say what they can read =================
    src_build = inspect.getsource(simulate.dfs_build)
    import app as _app
    src_route = inspect.getsource(_app.api_simulate_dfs)
    ck("UP3a the builder and both routes pass the table through: dfs_build(payouts=) to the contest sim, the UFC / "
       "racing call and the LoL call each read the request's list (the NFL call always did)",
       "payouts=None" in src_build.split(")")[0] + src_build[:400]
       and "payouts=payouts)" in src_build
       and src_route.count('payouts=(d.get("payouts") if isinstance(d.get("payouts"), list) else None)') == 3,
       str(src_route.count('payouts=(d.get("payouts")')))
    r = dk.get("resolved") or {}
    ck("UP3b every answer carries the readability flags (nfl_dfs.resolution's rule: a 200-lineup field against "
       "26,525 entries reads down to rank 1,327 -- first place and the ROI unreadable) and the 'not validated' "
       "statement",
       r.get("best_rank_read") == 1327 and r.get("win") is False and r.get("roi") is False and r.get("note")
       and r == nfl_dfs.resolution(200, C, 4706, tab[0], tab[3]) | {"note": r.get("note")}
       and dk.get("validation") == simulate.CONTEST_VALIDATION and "not validated" in simulate.CONTEST_VALIDATION
       and mod.get("validation") == simulate.CONTEST_VALIDATION, json.dumps(r))
    js = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    ufc_block = js[js.index("function renderDfs(") if "function renderDfs(" in js else 0:]
    ck("UP3c the UFC / racing and LoL cards name the payout source, print 'not readable' for a line the field "
       "cannot read and the validation statement (dfsCsSource / dfsCsUnread / dfsCsTrust)",
       "function dfsCsSource(" in js and "function dfsCsTrust(" in js
       and js.count("dfsCsSource(cs)") >= 2 and js.count("dfsCsTrust(cs)") >= 2
       and js.count('dfsCsUnread(cs, "roi")') >= 2 and js.count('dfsCsUnread(cs, "win")') >= 2
       and len(ufc_block) > 0, "")

    # ================= UP4: LoL prices the same table =================
    cpt, by_slot, base = [], {sl: [] for sl in lol_dfs.POS_SLOTS}, {}
    for t, g in (("AAA", "AAA@BBB"), ("BBB", "AAA@BBB"), ("CCC", "CCC@DDD"), ("DDD", "CCC@DDD")):
        for j, role in enumerate(lol_dfs.POS_SLOTS):
            e = {"name": f"{t}-{role}", "role": role, "salary": 4000 + 300 * j, "proj": 12.0 + 3 * j + (t == "AAA"),
                 "team": t, "game": g, "is_team": role == "TEAM"}
            by_slot[role].append(e)
            base[e["name"]] = e["proj"]
            if role != "TEAM":
                cpt.append(dict(e, salary=int(e["salary"] * 1.5)))
    ents = cpt + [e for v in by_slot.values() for e in v]
    random.seed(3)
    arrays = lol_dfs._arrays(base, ents, n=600)
    lol_dfs._ownership(cpt, by_slot)
    lineup, _sal = lol_dfs.optimize(cpt, by_slot, arrays, "projection", restarts=200)
    lt = [{"from": 1, "to": 1, "prize": 1000.0}, {"from": 2, "to": 120, "prize": 8.0}]
    try:
        l_dk = lol_dfs.contest_sim(lineup, cpt, by_slot, arrays, contest="gpp", entry_fee=5.0, contest_size=800,
                                   sample_size=60, n_iter=30, payouts=lt)
        l_mod = lol_dfs.contest_sim(lineup, cpt, by_slot, arrays, contest="gpp", entry_fee=5.0, contest_size=800,
                                    sample_size=60, n_iter=30)
    except Exception as e:                       # the guard reports the failure rather than hiding it
        l_dk = l_mod = {"error": repr(e)}
    ck("UP4 the LoL contest sim prices DraftKings' table (120 paid, $1,000 first) and says so; without one the curve "
       "(20% of 800 = 160 paid)",
       isinstance(l_dk, dict) and l_dk.get("places_paid") == 120 and l_dk.get("first_prize") == 1000
       and l_dk.get("payouts_from") == "draftkings" and l_dk.get("validation") == simulate.CONTEST_VALIDATION
       and isinstance(l_mod, dict) and l_mod.get("places_paid") == 160 and l_mod.get("payouts_from") == "model",
       str((l_dk, l_mod))[:400])



if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {str(detail)[:400]}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
