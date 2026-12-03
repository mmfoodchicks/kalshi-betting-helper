"""Guards for the owner's salary range and his defense / kicker preferences (2026-12-02; dfs_portfolio.py
`max_salary`, `parse_prefs`, `prefs_resolve`, the Limits / SheetCaps class caps; nfl_dfs.py pick_resolve, the
sheet's unrestricted comparison, `pref_shares`, `prefs_compare`; pc_worker's `_attach_pref_shares`;
static/dfspick.js). The owner's priorities: "a lineup spending $49,500 is not inherently worse than one spending
$50,000" (a MINIMUM and a MAXIMUM salary used, min <= max <= $50,000), and an offense-heavy build that leaves the
defenses out, caps their exposure, or allows one only where the model strongly supports it -- with the
UNRESTRICTED result shown beside the preferred one so the cost of the preference is visible.

What each group proves:
  * the shapes: the range's order and bounds, the preferences' modes and ranges, the round trip through the Build
    queue (pick_dump / pick_parse), a request that sets nothing parses to nothing;
  * the refusals, each naming its rule: min above max, no defense on a classic lineup, a kicker on a classic
    lineup, a share cap on a classic defense, a preference against a forced man, a ceiling that leaves no defense,
    "strongly supports" without the automatic board's shares, a maximum under the cheapest lineup;
  * the arithmetic: the masks equal the salary read lineup by lineup, the sheet's search under a maximum equals a
    brute force, the class caps hold at every size of the cover and on the sheet's multi-entry;
  * the builds: every produced lineup keeps the range and the preferences (sheet and boards, classic and
    showdown), the FIELD of a picked board is the automatic board's exactly, the unrestricted and the preferred
    result are both present, and an automatic build carries none of it;
  * the screen: the controls, the payload and the cost line, escaped.

Hermetic: DraftKings, Sleeper's pool and the depth gate are stubs (tests/guards_picker.py's), nothing is fetched.
numpy-free checks always run; the board checks say so when skipped.

    python3 tests/guards_auto_prefs.py       # exits 1 on any failed check
"""
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
os.environ.setdefault("VIGIL_POOL_CACHE_DIR", "")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _guarded(ck, label, fn, *a):
    try:
        fn(*a)
    except Exception as e:
        import traceback
        ck(label + " (the checks raised)", False, f"{type(e).__name__}: {e} " + traceback.format_exc()[-700:])


def _raises(fn, *a, **k):
    try:
        fn(*a, **k)
        return ""
    except ValueError as e:
        return str(e)


# ---- the shapes --------------------------------------------------------------------------------------------------
def _shape_checks(ck, N, D):
    ok = D.parse_rules({"min_salary": 45000, "max_salary": 49500, "team_max": 3})
    only_max = D.parse_rules({"max_salary": 48000})
    ck("the salary range: a maximum alone, or beside a minimum, parses to exactly what was set; the rules read in "
       "words in the order the masks use (stack, bring-back, team maximum, minimum, maximum); a maximum of exactly "
       "the minimum is a one-price range and is allowed",
       ok == {"team_max": 3, "min_salary": 45000, "max_salary": 49500} and only_max == {"max_salary": 48000}
       and D.parse_rules({"min_salary": 48000, "max_salary": 48000}) == {"min_salary": 48000, "max_salary": 48000}
       and D.rules_text(D.Rules(None, None, 3, 45000, 49500)) == [
           "at most 3 players from one team", "at least $45,000 of salary used", "at most $49,500 of salary used"],
       str((ok, only_max)))
    bad = {"min above max": _raises(D.parse_rules, {"min_salary": 49500, "max_salary": 45000}),
           "max over the cap": _raises(D.parse_rules, {"max_salary": 50100}),
           "max fraction": _raises(D.parse_rules, {"max_salary": 48000.5}),
           "max words": _raises(D.parse_rules, {"max_salary": "lots"})}
    ck("an impossible range is refused with the rule named: a minimum above the maximum says both figures and that "
       "no lineup can spend between them, a maximum past $50,000 or a fraction or words says its own range",
       "$49,500) is above rules.max_salary ($45,000)" in bad["min above max"] and "no lineup can spend" in bad["min above max"]
       and "rules.max_salary must be between" in bad["max over the cap"]
       and "rules.max_salary must be a whole number" in bad["max fraction"] and "whole number" in bad["max words"], json.dumps(bad))
    pf = D.parse_prefs({"dst": "exclude", "k": "model", "dst_max_pct": 25, "k_max_pct": 100, "dst_max_salary": 3000,
                        "model_min_pct": 15})
    ck("the preferences parse to what was set: modes, a share cap below 100, a defense ceiling, a threshold only when "
       "a mode reads it; 'allow' and 100% and an empty object set nothing (None, so the pick is today's)",
       pf == {"dst": "exclude", "k": "model", "dst_max_pct": 25, "dst_max_salary": 3000, "model_min_pct": 15}
       and D.parse_prefs({"dst": "allow", "k_max_pct": 100}) is None and D.parse_prefs({}) is None
       and D.parse_prefs(None) is None and D.parse_prefs({"model_min_pct": 30}) is None
       and D.parse_prefs({"dst": "model", "model_min_pct": 30}) == {"dst": "model", "model_min_pct": 30}
       and "dst must be allow, exclude or model" in _raises(D.parse_prefs, {"dst": "never"})
       and "between 0 and 100" in _raises(D.parse_prefs, {"dst_max_pct": 120})
       and "object" in _raises(D.parse_prefs, ["dst"]), str(pf))
    raw = {"force": [{"name": "A", "team": "T"}], "rules": {"min_salary": 46000, "max_salary": 49000},
           "prefs": {"dst": "model", "dst_max_salary": 3000, "model_min_pct": 12, "shares": {"X": 3.5}}}
    pp = N.pick_parse(raw)
    ck("the Build queue round trip: the range and the preferences survive pick_dump -> JSON -> pick_parse unchanged, a "
       "pick of preferences alone is a pick (not None), and an old pick has no `prefs` key at all",
       pp["rules"] == {"min_salary": 46000, "max_salary": 49000} and pp["prefs"]["dst"] == "model"
       and N.pick_parse(json.loads(json.dumps(N.pick_dump(pp)))) == pp
       and N.pick_parse({"prefs": {"k": "exclude"}}) is not None and "prefs" not in N.pick_parse({"force": [{"name": "A"}]}), str(pp))


# ---- the refusals and the resolution -----------------------------------------------------------------------------
def _resolve_checks(ck, N, D):
    import guards_picker as G
    import simulate
    rows_c = simulate.parse_dk_csv(G._classic_slate()[0])
    rows_s = simulate.parse_dk_csv(G._showdown_slate()[0])
    f = lambda nm, tm: {"name": nm, "team": tm}
    dst_c = sorted({r["name"] for r in rows_c if (r.get("pos") or "").upper() == "DST"})
    dst_s = sorted({r["name"] for r in rows_s if (r.get("pos") or "").upper() == "DST"})
    k_s = sorted({r["name"] for r in rows_s if (r.get("pos") or "").upper() == "K"})
    sal_c = {r["name"]: int(float(r["salary"])) for r in rows_c if (r.get("pos") or "").upper() == "DST"}

    def res(raw, mode="classic", rows=None, **kw):
        pk, why = N.pick_resolve(N.pick_parse(raw), rows or rows_c, mode, **kw)
        return pk, why or ""
    cases = {
        "classic none": res({"prefs": {"dst": "exclude"}})[1],
        "classic cap 0": res({"prefs": {"dst_max_pct": 0}})[1],
        "classic share": res({"prefs": {"dst_max_pct": 40}})[1],
        "classic kicker": res({"prefs": {"k": "exclude"}})[1],
        "ceiling": res({"prefs": {"dst_max_salary": 1000}})[1],
        "model no shares": res({"prefs": {"dst": "model"}}, board=True)[1],
        "sd forced": res({"force": [f(dst_s[0], "AAA" if "Hawk" in dst_s[0] else "BBB")], "prefs": {"dst": "exclude"}},
                         "showdown", rows_s)[1],
        "sd forced cap": res({"force": [f(dst_s[0], "AAA" if "Hawk" in dst_s[0] else "BBB")],
                              "prefs": {"dst_max_pct": 30}}, "showdown", rows_s)[1],
        "max under cheapest": res({"rules": {"max_salary": 20000}})[1],
        "sd max under cheapest": res({"rules": {"max_salary": 9000}}, "showdown", rows_s)[1],
    }
    ck("every refusal names its rule: no defense on a classic lineup (it holds exactly one: the model-support option "
       "and a salary ceiling are offered), a kicker preference on a classic lineup (no slot), a share cap on a classic "
       "defense, a ceiling that leaves no defense, 'strongly supports' with no automatic board to read, a forced man "
       "the preference leaves out or caps, a maximum salary under the cheapest lineup on a classic and a showdown slate",
       "exactly one defense" in cases["classic none"] and "exactly one defense" in cases["classic cap 0"]
       and "every classic lineup holds one defense" in cases["classic share"] and "no kicker slot" in cases["classic kicker"]
       and "leaves no defense on this slate" in cases["ceiling"] and "dearer than your ceiling" in cases["ceiling"]
       and "automatic board's best-lineup share" in cases["model no shares"]
       and "forced into every lineup, but your preference leaves out" in cases["sd forced"]
       and "forced into every lineup, so your cap of 30%" in cases["sd forced cap"]
       and "over your $20,000 maximum" in cases["max under cheapest"] and "over your $9,000 maximum" in cases["sd max under cheapest"],
       json.dumps(cases))
    # resolution
    top = max(dst_c, key=lambda n: sal_c[n])
    lo = sorted(dst_c, key=lambda n: sal_c[n])
    q_pk, q_why = res({"prefs": {"dst": "model", "model_min_pct": 20}}, board=True, queued=True)
    shares = {nm: (30.0 if nm == lo[0] else 2.0) for nm in dst_c}
    m_pk, m_why = res({"prefs": {"dst": "model", "model_min_pct": 20, "shares": shares}}, board=True)
    c_pk, c_why = res({"prefs": {"dst_max_salary": sal_c[lo[1]]}})
    ck("'only where the model strongly supports it': accepted when queued (the shares do not exist yet) and left out "
       "nothing then; read at the build, it leaves out every defense under the threshold and only those (here all but "
       "the one at 30% of worlds), and the stamp names the threshold, the names left out and the shares read; a "
       "defense ceiling leaves out exactly the defenses above it",
       q_pk is not None and not q_why and not q_pk.prefs["drop"] and q_pk.exclude == frozenset()
       and m_pk is not None and m_pk.prefs["drop"] == frozenset(dst_c) - {lo[0]} and m_pk.exclude == m_pk.prefs["drop"]
       and N.pick_stamp(m_pk)["prefs"]["model_min_pct"] == 20 and N.pick_stamp(m_pk)["prefs"]["shares"] == shares
       and N.pick_stamp(m_pk)["exclude"] == []
       and c_pk is not None and c_pk.prefs["drop"] == frozenset(n for n in dst_c if sal_c[n] > sal_c[lo[1]])
       and top in c_pk.exclude, str((q_why, m_why, c_why)))
    part = {nm: 30.0 for nm in dst_c[:-1]}                      # the board carries all but one defense
    a_pk, a_why = res({"prefs": {"dst": "model", "model_min_pct": 20, "shares": part}}, board=True)
    n_pk, n_why = res({"prefs": {"dst": "model", "model_min_pct": 20}}, board=True)
    ck("'strongly supports' with the board missing a defense DraftKings lists: the absent one is share 0 -- left out, "
       "listed on the stamp at 0 -- and the build goes on; only when NO share was read is it refused (naming the rule)",
       a_pk is not None and a_pk.prefs["drop"] == frozenset({dst_c[-1]}) and N.pick_stamp(a_pk)["prefs"]["shares"][dst_c[-1]] == 0.0
       and N.pick_stamp(a_pk)["prefs"]["left_out"] == [dst_c[-1]]
       and n_pk is None and "none were read" in n_why, str((a_why, n_why)))
    x_pk, x_why = res({"exclude": [{"name": dst_s[0], "team": "AAA" if "Hawk" in dst_s[0] else "BBB"}],
                       "prefs": {"dst": "exclude"}}, "showdown", rows_s)
    sx = N.pick_stamp(x_pk) if x_pk else {}
    ck("a defense the owner excluded by name AND the preference leaves out stays in his own exclude list, and is not "
       "listed as left out by the preference (one list each, no overlap)",
       x_pk is not None and dst_s[0] in sx["exclude"] and dst_s[0] not in sx["prefs"]["left_out"]
       and set(sx["prefs"]["left_out"]) == set(dst_s) - {dst_s[0]}, str((x_why, sx)))
    s_pk, s_why = res({"prefs": {"dst": "exclude", "k": "exclude"}}, "showdown", rows_s)
    p_pk, p_why = res({"prefs": {"dst_max_pct": 40, "k_max_pct": 0}, "portfolio": {"player_pct": 60}}, "showdown", rows_s)
    ck("on a showdown the preferences resolve into the pick's own exclusion (every defense and kicker: the builders read "
       "one set), a 0% share is the same as excluding, a share cap becomes the portfolio's class cap beside any "
       "portfolio caps the owner set (and leaves the rest of the portfolio as it was), and the cap rides the stamp",
       s_pk is not None and s_pk.exclude == frozenset(dst_s) | frozenset(k_s) and s_pk.port is None
       and p_pk is not None and p_pk.port.class_pct == {"DST": 40} and p_pk.port.player_pct == 60
       and p_pk.exclude == frozenset(k_s) and N.pick_stamp(p_pk)["portfolio"]["class_pct"] == {"DST": 40}
       and N.pick_stamp(p_pk)["prefs"]["class_pct"] == {"DST": 40}, str((s_why, p_why)))
    # The whole stamp, every key (the 2026-12-02 review): e89e0bc put a trailing comment on pick_stamp's return line
    # and silently dropped `force` and `captain`; this file never read them, so only the picker and portfolio guards
    # saw it. A pick with a forced man, a showdown captain and a preference must stamp all six with their values.
    w_pk, w_why = res({"force": [f("Cal Bear", "BBB")], "captain": f("Ace Hawk", "AAA"), "prefs": {"k": "exclude"}},
                      "showdown", rows_s)
    sw = N.pick_stamp(w_pk, waived=["one-TE rule"], notes=["note a"]) if w_pk else {}
    ck("the stamp carries EVERY key with its value when a preference is set -- exclude (the kickers the preference "
       "dropped are not his own), force, captain, waived, notes and prefs -- so a stamp that loses one (as e89e0bc's "
       "swallowed force/captain did) fails here, not only in the picker's guards",
       w_pk is not None and not w_why
       and {"exclude", "force", "captain", "waived", "notes", "prefs"} <= set(sw)
       and sw["force"] == ["Ace Hawk", "Cal Bear"] and sw["captain"] == "Ace Hawk"   # a captain is forced too
       and sw["waived"] == ["one-TE rule"] and sw["notes"] == ["note a"]
       and sw["exclude"] == [] and set(sw["prefs"]["left_out"]) == set(k_s), str((w_why, sw)))
    unp = N.pick_stamp(N.pick_resolve(N.pick_parse({"force": [f("Ace Hawk", "AAA")]}), rows_c, "classic")[0])
    ck("a pick without preferences stamps exactly what it did before: no `prefs` key, no `class_pct`",
       "prefs" not in unp and "portfolio" not in unp, str(unp))


# ---- the arithmetic ---------------------------------------------------------------------------------------------
def _brute_cap(N, players, objective, sm, bm, cap, rules):
    best = None
    bp = {}
    for p in players:
        bp.setdefault(p["pos"], []).append(p)
    for qb, dst, te in itertools.product(bp["QB"], bp["DST"], bp["TE"]):
        for nrb in (2, 3):
            for rbs in itertools.combinations(bp["RB"], nrb):
                for wrs in itertools.combinations(bp["WR"], 6 - nrb):
                    lu = [qb, dst, te, *rbs, *wrs]
                    if sum(p["salary"] for p in lu) > cap:
                        continue
                    if N._lineup_ok(lu, cap, sm, bm, None, rules):
                        v = sum(N._value(p, objective) for p in lu)
                        best = v if best is None else max(best, v)
    return best


def _search_checks(ck, N, D):
    import guards_picker as G
    pool = G._fixture_pool6()
    N._set_ownership(pool)
    g = random.Random(2)
    out, seen, binding = [], 0, 0
    for _ in range(14):
        obj, sm, bm = g.choice([("projection", 1, 0), ("ceiling", 2, 1), ("projection", 2, 0)])
        mx = g.choice([44000, 46500, 48000, 49500])
        mn = g.choice([None, 40000])
        rules = N.OptRules(3, mn, False)
        ex = _brute_cap(N, pool, obj, sm, bm, mx, rules)
        free = _brute_cap(N, pool, obj, sm, bm, 50000, rules)
        lu = N.optimize(pool, mx, obj, stack_min=sm, bring_min=bm, rules=rules)
        if ex is None:
            out.append(lu is None)
            continue
        seen += 1
        binding += 1 if free is not None and free > ex + 1e-9 else 0
        out.append(bool(lu) and abs(sum(N._value(p, obj) for p in lu) - ex) < 1e-6 and sum(p["salary"] for p in lu) <= mx)
    ck("the sheet's search under a maximum salary (it reads it as its cap) equals a brute force at that cap on the "
       "picker's four-team pool, over every objective's stack, with and without a minimum: exact every time, no "
       "lineup over the maximum, and the maximum really bound in some cases (the best lineup at $50,000 was better)",
       all(out) and seen >= 10 and binding >= 2, f"{out} seen={seen} binding={binding}")
    cap = N._pk_cap(N.Pick(frozenset(), frozenset(), None, D.Rules(None, None, None, None, 47000), None))
    ck("the searches' effective cap is the lower of DraftKings' $50,000 and the owner's maximum, and nothing without one",
       cap == 47000 and N._pk_cap(None) == 50000 and N._pk_cap(N.Pick(frozenset(), frozenset(), None)) == 50000, str(cap))


def _mask_checks(ck, np, N, D):
    g = random.Random(4)
    players = [{"name": f"P{i}", "team": "AB"[i % 2], "opp": "BA"[i % 2], "pos": "WR", "salary": g.choice(range(3000, 9000, 100))}
               for i in range(40)]
    for p in players:
        p["cpt_salary"] = int(round(p["salary"] * 1.5))
    idx = np.asarray([g.sample(range(40), 9) for _ in range(3000)])
    rules = D.Rules(None, None, None, 44000, 47500)
    masks = dict(D.classic_rules_mask(idx, players, rules))
    want_lo = np.asarray([sum(players[j]["salary"] for j in r) >= 44000 for r in idx.tolist()])
    want_hi = np.asarray([sum(players[j]["salary"] for j in r) <= 47500 for r in idx.tolist()])
    sidx = np.asarray([g.sample(range(40), 6) for _ in range(2000)])
    sm = dict(D.showdown_rules_mask(sidx, players, D.Rules(None, None, None, 40000, 46000)))
    tot = lambda r: players[r[0]]["cpt_salary"] + sum(players[j]["salary"] for j in r[1:])
    ok_s = (np.array_equal(sm["at least $40,000 of salary used"], np.asarray([tot(r) >= 40000 for r in sidx.tolist()]))
            and np.array_equal(sm["at most $46,000 of salary used"], np.asarray([tot(r) <= 46000 for r in sidx.tolist()])))
    ck("the boards' masks equal the salary read lineup by lineup: on 3,000 classic rows the minimum and the maximum, "
       "on 2,000 showdown rows the same with the captain at his price; each mask under its own words, and both bind "
       "(neither is all-true)",
       np.array_equal(masks["at least $44,000 of salary used"], want_lo) and np.array_equal(masks["at most $47,500 of salary used"], want_hi)
       and not want_lo.all() and not want_hi.all() and ok_s, "")


def _cover_checks(ck, np, T, D):
    rng = np.random.default_rng(20261202)
    K, N_, k = 120, 80, 10
    P = rng.random((K, N_)).astype(np.float32)
    mem = rng.integers(0, 40, size=(K, 6))
    chas = np.stack([rng.random(K) < 0.5, rng.random(K) < 0.3], axis=1)
    P[chas[:, 0]] += 0.6                                       # the defense candidates are the best: the cap must bind
    free_pick = T.greedy_cover(P, k)[0]
    L = D.Limits(mem, rng.integers(0, 4, size=K), [-1] * 40, [-1] * 4, None, (5, k), ccap=[30, 20], chas=chas)
    chosen, _p = T.greedy_cover(P, k, limits=L)
    cnt = lambda n, c: int(chas[chosen[:n], c].sum())
    held = all(cnt(5, c) <= D.cap_count(pct, 5) and cnt(k, c) <= D.cap_count(pct, k) for c, pct in ((0, 30), (1, 20)))
    wanted = int(chas[free_pick, 0].sum())
    ck("the class caps of the cover: with 30% on one class and 20% on another, the cover holds at both reported "
       "sizes (3 of 10 and 1 of 5, 2 of 10 and 1 of 5), takes the full ten, and the cap really bound -- the uncapped "
       "cover held more of the class than the cap allows",
       held and len(chosen) == k and wanted > D.cap_count(30, k) and not L.reports[-1]["short"], str((chosen, wanted)))
    only = np.ones((K, 1), dtype=bool)
    L3 = D.Limits(mem, rng.integers(0, 4, size=K), [-1] * 40, [-1] * 4, None, (k,), ccap=[10], chas=only)
    ch3, _ = T.greedy_cover(P, k, limits=L3)
    ck("a class cap the shortlist cannot meet stops the cover short and says which cap did it: every candidate holds a "
       "defense and the cap is 1 entry of 10, so the cover takes one and stops, naming the class cap",
       len(ch3) == 1 and L3.reports[-1]["short"] and "class" in L3.reports[-1]["stopped_by"], str(L3.reports[-1]))


def _sheetcaps_checks(ck, D):
    port = D.Port(None, {}, None, None, {"DST": 50, "K": 25})
    caps = D.SheetCaps(port, 4, (), (), pos_of={"d1": "DST", "d2": "DST", "k1": "K", "w": "WR"})
    pool = [{"name": n, "pos": p, "team": "A"} for n, p in (("d1", "DST"), ("d2", "DST"), ("k1", "K"), ("w", "WR"))]
    first = caps.out(pool)
    caps.take(["d1", "w"], "A")
    caps.take(["d2", "k1"], "A")
    full = caps.out(pool)
    ck("the sheet's multi-entry class caps: before any entry nothing is out; after two entries holding a defense "
       "(50% of four = two) every defense is out, after one holding a kicker (25% of four = one) every kicker is "
       "out, and a skill player never is; a finished candidate that would add a defense fails `fits`",
       first == set() and full == {"d1", "d2", "k1"} and not caps.fits(["d2", "w"], "A")
       and caps.fits(["w"], "A"), str((first, full)))


# ---- the sheet, end to end ----------------------------------------------------------------------------------------
def _sheet_checks(ck, N, D):
    import dfslog
    import guards_picker as G
    import nfl_dfs_sim
    csv_c, pool_c, gated_c = G._classic_slate()
    csv_s, pool_s, gated_s = G._showdown_slate()
    arrs_c, arrs_s = G._fake_pool(pool_c, 1000), G._fake_pool(pool_s, 600)
    both = dict(arrs_c, **arrs_s)
    gated = dict(gated_c, **gated_s)

    def adjust(sport, players):
        return len(players)
    with G._patched((nfl_dfs_sim, "player_pool", lambda week, n=3000, preseason=False, **kw: both),
                    (N, "_apply_depth", G._fake_depth(gated)), (dfslog, "adjust", adjust)):
        kw = dict(week=8, objective="projection", contest=None, n_lineups=4, uniq=2)
        base = G._safe(N.build, csv_c, **kw)
        rng_ = G._safe(N.build, csv_c, pick={"rules": {"min_salary": 45000, "max_salary": 47000}}, **kw)
        dst_sal = {nm: int(float(r["salary"])) for nm, r in ((r["name"], r) for r in __import__("simulate").parse_dk_csv(csv_c))
                   if (r.get("pos") or "").upper() == "DST"}
        ceil = sorted(dst_sal.values())[len(dst_sal) // 2]
        ceiling = G._safe(N.build, csv_c, pick={"prefs": {"dst_max_salary": ceil}}, **kw)
        model = G._safe(N.build, csv_c, pick={"prefs": {"dst": "model"}}, **kw)
        none = G._safe(N.build, csv_c, pick={"prefs": {"dst": "exclude"}}, **kw)
        sbase = G._safe(N.build, csv_s, mode="showdown", **dict(kw, n_lineups=4))
        sd_ex = G._safe(N.build, csv_s, mode="showdown", pick={"prefs": {"dst": "exclude", "k": "exclude"}}, **dict(kw, n_lineups=4))
        sd_cap = G._safe(N.build, csv_s, mode="showdown", pick={"prefs": {"dst_max_pct": 25, "k_max_pct": 25}},
                         **dict(kw, n_lineups=4))
        sd_rng = G._safe(N.build, csv_s, mode="showdown", pick={"rules": {"max_salary": 46000, "min_salary": 42000}},
                         **dict(kw, n_lineups=4))
        sd_model = G._safe(N.build, csv_s, mode="showdown", pick={"prefs": {"dst": "model", "k": "model"}}, **dict(kw, n_lineups=3))
    lus = lambda b: [lu["lineup"] for lu in (b.get("entries") or b.get("lineups") or [{"lineup": b.get("lineup") or []}])]
    sal = lambda rows: sum(r["salary"] for r in rows)
    ck("a classic sheet under a salary range: every lineup spends between the minimum and the maximum, the stamp says "
       "the rules in words, and the automatic build's lineup is not the range's (the range really moved it) -- the "
       "unpicked build carries no preference report",
       not rng_.get("error") and all(45000 <= sal(rows) <= 47000 for rows in lus(rng_)) and len(lus(rng_)) >= 2
       and rng_["pick"]["rules_text"] == ["at least $45,000 of salary used", "at most $47,000 of salary used"]
       and sal(base["lineup"]) > 47000 and "prefs_report" not in base and "pick" not in base,
       str((rng_.get("error"), [sal(r) for r in lus(rng_)], sal(base["lineup"]))))
    dst_of = lambda rows: [r for r in rows if r["pos"] == "DST"]
    ck("a classic sheet with a defense ceiling: every lineup's defense is at or under it, and the result carries BOTH "
       "the unrestricted lineup (the same pool and picks with the ceiling lifted) and the preferred one, with the "
       "projection cost (never negative here: the preferred pool is a subset and the search is the same)",
       not ceiling.get("error") and all(len(dst_of(rows)) == 1 and dst_of(rows)[0]["salary"] <= ceil for rows in lus(ceiling))
       and ceiling["prefs_report"]["unrestricted"]["proj"] == base["proj"]
       and ceiling["prefs_report"]["preferred"]["proj"] == ceiling["proj"]
       and ceiling["prefs_report"]["cost_proj"] >= -1e-9
       and ceiling["prefs_report"]["cost_proj"] == round(base["proj"] - ceiling["proj"], 1),
       str((ceiling.get("error"), ceiling.get("prefs_report"), base.get("proj"))))
    held = base["prefs_report"] if "prefs_report" in base else None
    ck("'only where the model strongly supports it' on the sheet (which has no worlds) keeps only the defense the "
       "UNRESTRICTED best lineup holds: every lineup of the build uses that one defense, the report names it as the "
       "unrestricted lineup's, and the preferred lineup IS the unrestricted one (cost 0)",
       held is None and not model.get("error") and all(
           [d["name"] for d in dst_of(rows)] == model["prefs_report"]["unrestricted"]["defense_kicker"] for rows in lus(model))
       and model["prefs_report"]["cost_proj"] == 0 and model["proj"] == base["proj"], str((model.get("error"), model.get("prefs_report"))))
    ck("the sheet's model mode: the stamp's left_out and the report's left_out are one list (the names the mode dropped "
       "included)",
       model["pick"]["prefs"]["left_out"] == model["prefs_report"]["left_out"] and model["prefs_report"]["left_out"]
       and sd_model["pick"]["prefs"]["left_out"] == sd_model["prefs_report"]["left_out"],
       str((model["pick"]["prefs"], model["prefs_report"]["left_out"])))
    ck("no defense on a classic sheet is refused naming the rule (a classic lineup holds exactly one), as a build "
       "error the tab shows, never a lineup without one",
       none.get("pick_refused") and "exactly one defense" in none.get("error", ""), str(none))
    kinds = lambda b: [{r["pos"] for r in rows} & {"DST", "K"} for rows in lus(b)]
    ck("a showdown sheet with every defense and kicker excluded: no entry holds either, the unrestricted lineup is "
       "reported beside the preferred one with its cost, and the unpicked showdown build is untouched",
       not sd_ex.get("error") and all(not k for k in kinds(sd_ex)) and sd_ex["prefs_report"]["unrestricted"]
       and sd_ex["prefs_report"]["preferred"]["defense_kicker"] == []
       and sd_ex["prefs_report"]["cost_proj"] >= -1e-9 and "prefs_report" not in sbase,
       str((sd_ex.get("error"), sd_ex.get("prefs_report"))))
    n_d = sum(1 for rows in lus(sd_cap) if any(r["pos"] == "DST" for r in rows))
    n_k = sum(1 for rows in lus(sd_cap) if any(r["pos"] == "K" for r in rows))
    ck("a showdown sheet's exposure caps: at 25% of four entries (one entry) at most one entry holds a defense and at "
       "most one a kicker; the entries are still four; the unrestricted lineup is reported beside",
       not sd_cap.get("error") and n_d <= 1 and n_k <= 1 and len(lus(sd_cap)) == 4
       and sd_cap["pick"]["portfolio"]["class_pct"] == {"DST": 25, "K": 25} and "unrestricted" in sd_cap["prefs_report"],
       str((sd_cap.get("error"), n_d, n_k, len(lus(sd_cap)))))
    ck("a showdown sheet under a salary range: every entry spends between the minimum and the maximum",
       not sd_rng.get("error") and all(42000 <= sal(rows) <= 46000 for rows in lus(sd_rng)) and len(lus(sd_rng)) >= 2
       and sd_rng["salary"] <= 46000, str((sd_rng.get("error"), [sal(r) for r in lus(sd_rng)])))
    tops = sd_model["prefs_report"]["unrestricted"]["defense_kicker"] if not sd_model.get("error") else None
    ck("'only where the model strongly supports it' on a showdown sheet: the defenses and kickers any entry holds are "
       "among the unrestricted best lineup's",
       tops is not None and all({r["name"] for r in rows if r["pos"] in ("DST", "K")} <= set(tops) for rows in lus(sd_model)),
       str((sd_model.get("error"), tops)))


# ---- the boards ----------------------------------------------------------------------------------------------------
def _board_checks(ck, np, T, N, W):
    import guards_picker as G
    csv_c, pool_c, gated_c = G._classic_slate()
    pool_c["Lou Bear"]["proj"] = 0.6
    detail = {"id": 1, "name": "Guard Millionaire", "prize_pool": 2.0e6, "max_entries": 40000, "entry_fee": 20.0,
              "first_prize": 200000, "places_paid": 8000, "entered": 1000, "max_entries_per_user": 150,
              "payouts": [{"from": 1, "to": 1, "prize": 200000.0}, {"from": 2, "to": 10, "prize": 10000.0},
                          {"from": 11, "to": 8000, "prize": 40.0}]}
    slate = {"starts": "2026-11-01T18:00:00.0000000Z", "draft_group_id": 999,
             "contests": [{"id": 1, "prize_pool": 2.0e6, "entries": 1000}], "n_players": 104}
    kw = dict(n_sims=1200, opt_worlds=500, field_n=6000, cand_n=4000, cal_n=2000, week=8, preseason=False, seed=7,
              workers=1, probes=[], model="legacy", log=lambda *a: None, top=15, k_port=4, candidates=200)
    with G._patched(*G._board_mocks(T, N, csv_c, pool_c, gated_c, slate, detail)):
        base = T.build_nfl_classic(999, **kw)
        dst_pct = {p["name"]: p["opt_pct"] for p in base["players"] if p["pos"] == "DST"}
        sh = N.pref_shares(base)
        med = sorted(dst_pct.values())[len(dst_pct) // 2]
        ceil = sorted(p["salary"] for p in base["players"] if p["pos"] == "DST" and not p["field_only"])[2]
        rng_ = G._safe(T.build_nfl_classic, 999, pick=N.pick_parse({"rules": {"min_salary": 48000, "max_salary": 49500}}), **kw)
        pk_ceil = G._safe(T.build_nfl_classic, 999, pick=N.pick_parse({"prefs": {"dst_max_salary": ceil}}), **kw)
        raw_model = {"prefs": {"dst": "model", "model_min_pct": max(1, int(med))}}
        pick_m = W._attach_pref_shares(N.pick_parse(raw_model), base)
        pk_model = G._safe(T.build_nfl_classic, 999, pick=pick_m, **kw)
        no_shares = T.build_nfl_classic(999, pick=N.pick_parse(raw_model), **kw)
        no_shares_why = T.last_refusal()
        none = T.build_nfl_classic(999, pick=N.pick_parse({"prefs": {"dst": "exclude"}}), **kw)
        none_why = T.last_refusal()

    def rows_of(b):
        for rs in b["results"].values():
            for k in ("top_win", "top_ev", "top_top1", "top_top01", "top_money"):
                yield from rs[k]
            yield from rs["portfolio"]["entries"]
    same_field = lambda b: sorted((p["name"], p["field_pct"], p["opt_pct"], p.get("casual_pct")) for p in b["players"]) \
        == sorted((p["name"], p["field_pct"], p["opt_pct"], p.get("casual_pct")) for p in base["players"]) \
        and b["field_model"] == base["field_model"] and b["opt_worlds"] == base["opt_worlds"]
    in_rng = lambda b: isinstance(b, dict) and "results" in b and any(True for _ in rows_of(b)) and all(
        48000 <= r["salary"] <= 49500 for r in rows_of(b))
    ck("a picked classic board under a salary range: every listed and portfolio lineup spends inside it (the board's own "
       "figures read $49,700-$50,000), the FIELD and the first solve are the automatic board's exactly, and the "
       "automatic board carries no pick",
       in_rng(rng_) and same_field(rng_) and "pick" not in base
       and rng_["pick"]["rules_text"] == ["at least $48,000 of salary used", "at most $49,500 of salary used"],
       str(((rng_ or {}).get("error"), T.last_refusal(), [r["salary"] for r in rows_of(base)][:10])))
    dst_row = lambda r: next(p for p in r["lineup"] if p["slot"] == "DST")
    ck("a picked classic board with a defense ceiling: every listed lineup's defense is at or under it, the field is "
       "the automatic board's, and the board stamps the preference",
       isinstance(pk_ceil, dict) and "results" in pk_ceil and all(dst_row(r)["salary"] <= ceil for r in rows_of(pk_ceil))
       and same_field(pk_ceil) and pk_ceil["pick"]["prefs"]["text"] == [f"no defense dearer than ${ceil:,}"],
       str((pk_ceil if not isinstance(pk_ceil, dict) else pk_ceil.get("pick"), T.last_refusal())))
    allowed = {n for n, v in sh.items() if v >= max(1, int(med))}
    ck("'only where the model strongly supports it' on the classic board reads the AUTOMATIC board's best-lineup shares: "
       "attached by the PC (the request's own shares are replaced), every listed lineup's defense has at least the "
       "threshold's share on that board, the field is the automatic board's, the stamp carries the shares; without an "
       "automatic board the build is refused naming the rule, and no defense at all is refused naming the one-defense "
       "rule",
       isinstance(pk_model, dict) and "results" in pk_model and all(dst_row(r)["name"] in allowed for r in rows_of(pk_model))
       and same_field(pk_model) and pk_model["pick"]["prefs"]["shares"] == {k: v for k, v in sorted(sh.items())}
       and pick_m["prefs"]["shares"] == sh
       and W._attach_pref_shares(N.pick_parse({"prefs": {"dst": "model", "shares": {"x": 99}}}), base)["prefs"]["shares"] == sh
       and W._attach_pref_shares(N.pick_parse({"prefs": {"dst": "model", "shares": {"x": 99}}}), None)["prefs"].get("shares") is None
       and no_shares is None and "best-lineup share" in (no_shares_why or "")
       and none is None and "exactly one defense" in (none_why or ""),
       str((no_shares_why, none_why, allowed, [type(pk_model), (pk_model or {}).get("pick", {}).get("prefs") if isinstance(pk_model, dict) else None,
                                               sorted(sh.items())])))
    cmp_ = N.prefs_compare(pk_ceil, base)
    cid = next(iter(cmp_["contests"]))
    top1 = cmp_["contests"][cid]["top_top1"]
    ck("the cost of the preference on a board: the picked board's best rows beside the automatic board's (`prefs_compare`) "
       "-- both present, the delta equal to the difference of the two rows' figures, the portfolio's defense counts "
       "both ways, the basis said (two separate builds; all of the owner's picks), and a missing automatic board is "
       "said rather than left blank",
       cmp_["available"] and top1["unrestricted"]["proj"] == base["results"][cid]["top_top1"][0]["proj"]
       and top1["preferred"]["proj"] == pk_ceil["results"][cid]["top_top1"][0]["proj"]
       and abs(top1["delta"]["proj"] - (top1["preferred"]["proj"] - top1["unrestricted"]["proj"])) < 1e-3
       and cmp_["contests"][cid]["portfolio"]["preferred"]["entries"] == cmp_["contests"][cid]["portfolio"]["unrestricted"]["entries"]
       and "ALL your picks" in cmp_["basis"] and not N.prefs_compare(pk_ceil, None)["available"]
       and "next picked build" in N.prefs_compare(pk_ceil, None)["why"], str(cmp_)[:400])

    csv_s, pool_s, gated_s = G._showdown_slate()
    detail_s = {"id": 2, "name": "Guard Showdown", "prize_pool": 1.0e6, "max_entries": 30000, "entry_fee": 10.0,
                "first_prize": 100000, "places_paid": 6000, "entered": 500, "max_entries_per_user": 150,
                "starts": "2026-11-03T01:15:00.0000000Z",
                "payouts": [{"from": 1, "to": 1, "prize": 100000.0}, {"from": 2, "to": 10, "prize": 5000.0},
                            {"from": 11, "to": 6000, "prize": 20.0}]}
    slate_s = {"starts": "2026-11-03T01:15:00.0000000Z", "draft_group_id": 777,
               "contests": [{"id": 2, "prize_pool": 1.0e6, "entries": 1000}], "n_players": 48}
    kws = dict(n_sims=800, week=9, preseason=False, seed=3, workers=1, model="legacy", log=lambda *a: None, top=15,
               portfolio_sizes=(3,))
    with G._patched(*G._board_mocks(T, N, csv_s, pool_s, gated_s, slate_s, detail_s)):
        sbase = T.build_nfl_showdown(777, **kws)
        sd_ex = G._safe(T.build_nfl_showdown, 777, pick=N.pick_parse({"prefs": {"dst": "exclude", "k": "exclude"}}), **kws)
        sd_cap = G._safe(T.build_nfl_showdown, 777, pick=N.pick_parse({"prefs": {"dst_max_pct": 34, "k_max_pct": 34}}), **kws)
        sd_rng = G._safe(T.build_nfl_showdown, 777, pick=N.pick_parse({"rules": {"min_salary": 46000, "max_salary": 49000}}), **kws)
        sh_s = N.pref_shares(sbase)
        pick_s = W._attach_pref_shares(N.pick_parse({"prefs": {"dst": "model", "k": "model", "model_min_pct": 5}}), sbase)
        sd_model = G._safe(T.build_nfl_showdown, 777, pick=pick_s, **kws)

    def srows(b):
        for k in ("top_win", "top_ev", "top_top1", "top_money"):
            yield from b[k]
        for port in (b.get("portfolio") or {}).values():
            yield from port.get("entries") or []
    ok = lambda b: isinstance(b, dict) and "players" in b and any(True for _ in srows(b))
    own = lambda b: sorted((p["name"], p["field_cpt_pct"], p["field_flex_pct"], p["opt_cpt_pct"], p["opt_flex_pct"]) for p in b["players"])
    dk_in = lambda r: {p["name"] for p in r["lineup"] if p["pos"] in ("DST", "K")}
    ck("a picked showdown board with every defense and kicker excluded: no listed or portfolio entry holds one; the "
       "field (every player's captain and flex share, in the field and in the best lineups) is the automatic board's "
       "exactly -- the preference binds OUR entries only",
       ok(sd_ex) and all(not dk_in(r) for r in srows(sd_ex)) and own(sd_ex) == own(sbase)
       and sd_ex["pick"]["prefs"]["text"] == ["no defense in any lineup", "no kicker in any lineup"], str((sd_ex or {}).get("error")))
    ports = sd_cap["portfolio"] if ok(sd_cap) else {}
    import dfs_portfolio as D
    held_ok = ok(sd_cap) and bool(ports) and all(
        sum(1 for r in p["entries"] if any(q["pos"] == "DST" for q in r["lineup"])) <= D.cap_count(34, int(size))
        and sum(1 for r in p["entries"] if any(q["pos"] == "K" for q in r["lineup"])) <= D.cap_count(34, int(size))
        for size, p in ports.items())
    ck("a picked showdown board's exposure caps hold at every reported size of the portfolio (34% of 3 entries is one "
       "entry): at most one entry holds a defense and at most one a kicker; the field is the automatic board's",
       held_ok and own(sd_cap) == own(sbase) and sd_cap["pick"]["portfolio"]["class_pct"] == {"DST": 34, "K": 34},
       str(((sd_cap or {}).get("error"), {k: len(v["entries"]) for k, v in ports.items()})))
    ck("a picked showdown board under a salary range: every listed and portfolio entry spends inside it, the field is the "
       "automatic board's",
       ok(sd_rng) and all(46000 <= r["salary"] <= 49000 for r in srows(sd_rng)) and own(sd_rng) == own(sbase), str((sd_rng or {}).get("error")))
    shown = {n for n, v in sh_s.items() if v >= 5}
    ck("'only where the model strongly supports it' on a showdown board reads captain share + flex share of the automatic "
       "board: every listed entry's defenses and kickers are among those at or over the threshold",
       ok(sd_model) and all(dk_in(r) <= shown for r in srows(sd_model)) and own(sd_model) == own(sbase)
       and set(sh_s) == {p["name"] for p in sbase["players"] if p["pos"] in ("DST", "K")},
       str(((sd_model or {}).get("error"), shown)))


# ---- the PC ---------------------------------------------------------------------------------------------------------
def _pc_checks(ck, N):
    import pc_worker as W
    kept = W._pick_mode({"prefs": {"dst": "exclude"}, "mode": "adaptive"})
    gone = W._pick_mode({"mode": "adaptive"})
    shares = N.pref_shares({"players": [{"name": "A DST", "pos": "DST", "opt_pct": 12.5}, {"name": "W", "pos": "WR", "opt_pct": 9},
                                        {"name": "B K", "pos": "K", "opt_cpt_pct": 1.25, "opt_flex_pct": 3.0}]})
    ck("the PC keeps a preferences-only pick as a pick (a request whose only content is the eligibility mode is the plain "
       "build), reads a classic board's best-lineup share off `opt_pct` and a showdown's off captain + flex, and "
       "reads shares for defenses and kickers only",
       kept == ("adaptive", {"prefs": {"dst": "exclude"}}) and gone == ("adaptive", None)
       and shares == {"A DST": 12.5, "B K": 4.25}, str((kept, gone, shares)))
    import inspect
    src = inspect.getsource(W._picked_builds)
    ck("the preference reads and costs are on the picked path only: _picked_builds attaches the shares and stamps the "
       "comparison, and neither the classic nor the showdown schedule's build call mentions a preference",
       "_attach_pref_shares" in src and "_stamp_prefs_compare" in src
       and "prefs" not in inspect.getsource(W._task_classic_tourney) and "prefs" not in inspect.getsource(W._task_showdown_tourney))


# ---- the screen ---------------------------------------------------------------------------------------------------
def _screen_checks(ck):
    js_path = os.path.join(_ROOT, "static", "dfspick.js")
    js = open(js_path, encoding="utf-8").read()
    inline = [h for h in ("onclick=", "onchange=", "oninput=") if h in js]
    ck("the preference controls are in the picker: Max salary, Defense, Kicker, the share caps, the ceiling and the "
       "threshold, all under the one delegated change listener (no inline handlers), and the cost line has a renderer",
       not inline and 'lab("Max salary $"' in js and 'sel("prefs", "dst"' in js and 'sel("prefs", "k"' in js
       and "dfsPrefsCostHtml" in js and 'num("prefs", "model_min_pct"' in js, str(inline))
    if not shutil.which("node"):
        ck("(skipped for a stated reason: node is not on this machine's path; CI's runner has it) the controls under node", True)
        return
    evil = "<img src=x onerror=alert(1)>"
    head = "Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame,Status\\n"
    csv_c = head + "QB,Al Ace (1),Al Ace,1,QB,7000,AAA@BBB,AAA,20,ACTIVE\\nDST,Hawks (2),Hawks,2,DST,3000,AAA@BBB,AAA,8,ACTIVE"
    csv_s = head + ("QB,Al Ace (1),Al Ace,1,CPT,9000,AAA@BBB,AAA,20,ACTIVE\\nQB,Al Ace (2),Al Ace,2,FLEX,6000,AAA@BBB,AAA,20,ACTIVE\\n"
                    "K,Ki Ck (3),Ki Ck,3,CPT,6000,AAA@BBB,AAA,8,ACTIVE\\nK,Ki Ck (4),Ki Ck,4,FLEX,4000,AAA@BBB,AAA,8,ACTIVE")
    harness = """
const vm = require('vm'); const fs = require('fs');
const els = {}; const L = {};
const mk = (id) => (els[id] = els[id] || {id, innerHTML: '', value: '', focus() {}, setSelectionRange() {}, getAttribute: () => null});
const doc = {getElementById: mk, querySelector: () => null, addEventListener: (t, fn) => { (L[t] = L[t] || []).push(fn); }};
const store = {};
const ctx = {document: doc, localStorage: {getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; }},
  console, fetch: async () => ({json: async () => ({})}), Map, Set, JSON, Math, String, Object, Array, Number, parseInt};
vm.createContext(ctx); vm.runInContext(fs.readFileSync(JS_PATH, 'utf8'), ctx);
mk('dfsSport').value = 'nfl'; mk('dfsPickSheet'); mk('dfsCsv').value = "CSV_C";
const ev = (attrs, value) => ({target: {value, getAttribute: (k) => (k in attrs ? attrs[k] : null)}});
const fire = (t, e) => (L[t] || []).forEach((fn) => fn(e));
const set = (k, v) => fire('change', ev({'data-pk-set': k, 'data-pk-ctx': 'sheet'}, v));
const out = {};
vm.runInContext('dfsPickLoadSheet()', ctx);
set('rules.min_salary', '46000'); set('rules.max_salary', '49500');
set('prefs.dst', 'model'); set('prefs.dst_max_salary', '3200'); set('prefs.model_min_pct', '15');
set('prefs.k', 'exclude'); set('prefs.dst_max_pct', '20');
out.cl = vm.runInContext('JSON.stringify(dfsPickPayload("sheet"))', ctx);
out.clHtml = els.dfsPickSheet.innerHTML;
els.dfsCsv.value = "CSV_S";
(L.input || []).forEach((fn) => fn({target: els.dfsCsv}));
set('prefs.dst', 'exclude'); set('prefs.k', 'exclude'); set('prefs.dst_max_pct', '25'); set('prefs.k_max_pct', '0');
out.sd = vm.runInContext('JSON.stringify(dfsPickPayload("sheet"))', ctx);
out.sdHtml = els.dfsPickSheet.innerHTML;
set('prefs.dst', ''); set('prefs.k', ''); set('prefs.dst_max_pct', ''); set('prefs.k_max_pct', ''); set('prefs.dst_max_salary', '');
set('rules.min_salary', ''); set('rules.max_salary', '');
out.none = vm.runInContext('JSON.stringify(dfsPickPayload("sheet"))', ctx);
out.cost = vm.runInContext("dfsPrefsCostHtml({prefs_report: {text: ['EVIL'], unrestricted: {proj: 130.4, salary: 49800, defense_kicker: ['EVIL']}, preferred: {proj: 128.1, salary: 49500, defense_kicker: []}, cost_proj: 2.3}, prefs_compare: {available: false, why: 'EVIL'}})".replace(/EVIL/g, EVILS), ctx);
out.neg = vm.runInContext("dfsPrefsCostHtml({prefs_report: {text: ['t'], unrestricted: {proj: 120, salary: 49000, defense_kicker: []}, preferred: {proj: 121.5, salary: 49000, defense_kicker: []}, cost_proj: -1.5}})", ctx);
out.cmp = vm.runInContext("dfsPrefsCostHtml({prefs_compare: {available: true, basis: 'EVIL', contests: {c1: {top_top1: {unrestricted: {proj: 130, top1_pct: 7.1, ev: 12, defense_kicker: ['EVIL']}, preferred: {proj: 128, top1_pct: 6.5, ev: 11, defense_kicker: []}}}}}})".replace(/EVIL/g, EVILS), ctx);
console.log(JSON.stringify(out));
"""
    for k, v in (("JS_PATH", json.dumps(js_path)), ("CSV_C", csv_c), ("CSV_S", csv_s), ("EVILS", json.dumps(evil.replace("'", "")))):
        harness = harness.replace(k, v)
    try:
        r = subprocess.run(["node", "-e", harness], capture_output=True, text=True, timeout=60)
        o = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception as e:
        ck("the controls run under node", False, f"{type(e).__name__}: {e} {getattr(r, 'stderr', '')[-400:]}")
        return
    cl, sd, none = json.loads(o["cl"]), json.loads(o["sd"]), json.loads(o["none"] or "null")
    ck("the payload: a classic pick carries the range and only the preferences a classic lineup can hold (the defense "
       "mode and ceiling and the threshold it reads -- never a kicker or a share cap); a showdown pick carries all of "
       "them; clearing every control sends nothing",
       cl == {"exclude": [], "force": [], "captain": None, "rules": {"min_salary": 46000, "max_salary": 49500},
              "prefs": {"dst": "model", "dst_max_salary": 3200, "model_min_pct": 15}}
       and sd["prefs"] == {"dst": "exclude", "k": "exclude", "dst_max_pct": 25, "k_max_pct": 0}
       and none is None, json.dumps((cl, sd, none)))
    ck("the controls differ by format: a classic picker offers 'only where the model strongly supports' and a ceiling "
       "for the defense and no kicker or share cap; a showdown picker offers the kicker, the share caps and 'none'",
       "Kicker" not in o["clHtml"] and "Defense in at most" not in o["clHtml"] and "only where the model strongly supports" in o["clHtml"]
       and "Kicker" in o["sdHtml"] and "Defense in at most" in o["sdHtml"] and re.search(r'value="exclude"[^>]*>none<', o["sdHtml"]) is not None
       and re.search(r'value="exclude"[^>]*>none<', o["clHtml"]) is None,
       json.dumps({k: (k in o["clHtml"]) for k in ("Kicker", "Defense in at most", "only where the model strongly supports")}) + json.dumps({k: (k in o["sdHtml"]) for k in ("Kicker", "Defense in at most", "<option value=\"exclude\">none</option>")}))
    ck("the cost line shows the unrestricted lineup beside the preferred one and what it costs (here -2.3 projected "
       "points), says so when there is no automatic board to compare, shows a board's two best rows, and escapes every name",
       "unrestricted 130.4 points" in o["cost"] and "yours 128.1 points" in o["cost"] and "-2.3 projected points" in o["cost"]
       and "<img" not in o["cost"] and "&lt;img" in o["cost"] and "Unrestricted beside yours" in o["cmp"]
       and "<img" not in o["cmp"] and "+1.5 projected points" in o["neg"] and "130 pts" in o["cmp"] and "128 pts" in o["cmp"], o["cost"][:300] + o["cmp"][:300])


def run(ck):
    import dfs_portfolio as D
    import nfl_dfs as N
    _guarded(ck, "the shapes", _shape_checks, ck, N, D)
    _guarded(ck, "the refusals", _resolve_checks, ck, N, D)
    _guarded(ck, "the search", _search_checks, ck, N, D)
    _guarded(ck, "the sheet's class caps", _sheetcaps_checks, ck, D)
    _guarded(ck, "the sheet", _sheet_checks, ck, N, D)
    _guarded(ck, "the PC", _pc_checks, ck, N)
    _guarded(ck, "the screen", _screen_checks, ck)
    try:
        import numpy as np
    except ImportError:
        np = None
    import dfs_tourney as T
    if np is None or not T.available():
        ck("(skipped for a stated reason: numpy is not installed here; the boards are the PC's) the masks, the capped "
           "cover and the boards", True)
        return
    import pc_worker as W
    _guarded(ck, "the masks", _mask_checks, ck, np, N, D)
    _guarded(ck, "the capped cover", _cover_checks, ck, np, T, D)
    _guarded(ck, "the boards", _board_checks, ck, np, T, N, W)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name[:140] + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
