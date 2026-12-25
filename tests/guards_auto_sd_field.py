"""Guards for the registered showdown field test (2026-12-02; research/sd_field.py,
research/data/sd_field/prereg.json, research/reports/sd_field_protocol.md).
Runs in the suite's AUTO section; alone: python3 tests/guards_auto_sd_field.py

Each check names the drift it would catch: a candidate constant or a criterion changed after the registration,
the protocol edited, a candidate that is no longer a field (or no longer the field the protocol describes), a
measure whose definition moved under its name, a development contest read as a test, a contest read twice, a
board built after its lock.
"""
import hashlib
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")


def _sha(rel):
    with open(os.path.join(ROOT, rel), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _players():
    rows = [("Qa", "AAA", 11000, 21.0, 30, 55), ("Ra", "AAA", 9000, 15.0, 15, 50), ("Wa", "AAA", 7600, 12.0, 9, 42),
            ("Ta", "AAA", 4800, 7.5, 3, 30), ("Ka", "AAA", 4400, 8.0, 1, 38), ("Qb", "BBB", 10400, 19.0, 20, 52),
            ("Rb", "BBB", 8400, 13.5, 11, 46), ("Wb", "BBB", 6800, 10.5, 8, 40), ("Tb", "BBB", 3600, 5.0, 2, 22),
            ("Kb", "BBB", 4200, 7.8, 1, 35), ("Zb", "BBB", 1200, 1.5, 0, 10), ("Za", "AAA", 1000, 1.2, 0, 10),
            ("Db", "BBB", 3400, 6.5, 0, 35), ("Da", "AAA", 3800, 7.0, 0, 35)]
    return [{"name": n, "team": t, "salary": s, "cpt_salary": int(s * 1.5), "proj": p, "opt_cpt_pct": float(oc),
             "opt_flex_pct": float(of)} for n, t, s, p, oc, of in rows]


def run(ck):
    import numpy as np
    import dfs_tourney as T
    import research.sd_field as SF
    reg = json.load(open(SF.PREREG))

    # ---- SF1: the registration is what the code runs ---------------------------------------------------
    src = open(os.path.join(ROOT, "research", "sd_field.py")).read()
    ck("SF1 the registered showdown field test is frozen: the candidates' constants and the criteria in the module "
       "equal the registration's, the protocol and the module are the files the registration pinned by sha256, "
       "the primary is S1, eight contests with six needed, and the nine development contests are the nine "
       "showdowns read before it",
       reg["frozen"] == SF.FROZEN and reg["criteria"] == SF.CRITERIA and reg["primary"] == SF.PRIMARY == "S1"
       and reg["pinned"]["research/reports/sd_field_protocol.md"] == _sha("research/reports/sd_field_protocol.md")
       and reg["pinned"]["research/sd_field.py"] == _sha("research/sd_field.py")
       and SF.CRITERIA["contests"] == 8 and SF.CRITERIA["need"] == 6
       and sorted(reg["development"]) == sorted(SF.DEVELOPMENT) and len(SF.DEVELOPMENT) == 9
       and hashlib.sha256(json.dumps({k: reg[k] for k in ("frozen", "criteria", "primary", "development", "pinned")},
                                     sort_keys=True).encode()).hexdigest() == reg["block"],
       f"{reg.get('block')}")
    ck("SF1b the test's module reads summaries, never a standings export or an entrant, and no production module "
       "imports it (nothing here can change a board)",
       "contest-standings" not in src and "EntryName" not in src and "user_entries" not in src
       and not any(pat in open(os.path.join(ROOT, f)).read() for f in os.listdir(ROOT) if f.endswith(".py")
                   for pat in ("import research.sd_field", "from research import sd_field", "from research.sd_field")))

    # ---- SF2: the fields ------------------------------------------------------------------------------------
    P = _players()
    board = {"players": P}
    Pu, idx = SF.universe(board)
    # best-lineup shares a field can actually have (made-up shares need not be reachable under the cap): the
    # ownership of a much hotter softmax on the same universe
    hot, _bh = T.field_weights(P, idx, cpt_mult=1.5, top_share=0.02)
    hc, hf = T.field_ownership(P, idx, hot)
    for i, p in enumerate(P):
        p["opt_cpt_pct"], p["opt_flex_pct"] = float(hc[i]), float(hf[i])
    f0, b0 = SF.served(Pu, idx)
    fp, bp = T.field_weights(P, idx, cpt_mult=1.5)
    s1, _b1 = SF.candidate(P, idx, "S1", f0=f0)
    s1b, _b = SF.candidate(P, idx, "S1")
    s2, b2 = SF.candidate(P, idx, "S2")
    tc, tf = SF.targets(P, idx, f0, SF.FROZEN["steer"], SF.FROZEN["own_floor_pct"])
    oc, of = SF.ownership(P, idx, s1)
    # the steering itself, with the cluster small enough that the remainder can reach every target
    s1r, _b = SF.candidate(P, idx, "S1", f0=f0, k={"mix": 0.2})
    ocr, ofr = SF.ownership(P, idx, s1r)
    oc0, of0 = SF.ownership(P, idx, f0)
    mu, left = SF.lineup_terms(P, idx)
    ck("SF2 F0 is production's own field (dfs_tourney.field_weights, bit for bit); S1 and S2 are probabilities over "
       "the same universe, deterministic; S2's most popular lineup holds its frozen share and S2 spends more of "
       "the cap than F0; S1's captain ownership sits nearer its target than F0's, and with a small cluster (mix 0.2) "
       "the steered remainder brings captain AND flex ownership nearer the targets than F0",
       np.array_equal(f0, fp) and b0 == bp and abs(s1.sum() - 1) < 1e-9 and abs(s2.sum() - 1) < 1e-9
       and (s1 >= 0).all() and np.array_equal(s1, s1b) and len(s1) == len(idx)
       and abs(float(s2.max()) - SF.FROZEN["top_share"]) < 1e-6
       and float((s2 * left).sum()) < float((f0 * left).sum())
       and np.abs(oc - tc).mean() < np.abs(oc0 - tc).mean()
       and np.abs(ocr - tc).mean() < np.abs(oc0 - tc).mean() and np.abs(ofr - tf).mean() < np.abs(of0 - tf).mean()
       and abs(tc.sum() - 100) < 1e-9 and abs(tf.sum() - 500) < 1e-9,
       f"{float(s2.max())} {np.abs(oc - tc).mean():.3f} {np.abs(oc0 - tc).mean():.3f} {np.abs(ocr - tc).mean():.3f} {np.abs(ofr - tf).mean():.3f} {np.abs(of0 - tf).mean():.3f}")
    # the fact the mixture rests on: a single pulled field is fixed by its ownership targets alone
    a1, _u, _v = SF._pulled(P, idx, 0.2 * mu - 0.3 * left, tc, tf, 400)
    a2, _u, _v = SF._pulled(P, idx, 0.9 * mu - 1.5 * left, tc, tf, 400)
    a3, _u, _v = SF._pulled(P, idx, 0.2 * mu - 0.3 * left * left, tc, tf, 400)
    ck("SF2b why S1 is a mixture: projection and salary are sums over a lineup's players, so one pulled field is "
       "fixed by its ownership targets alone -- two very different knobs steered onto the same ownership are the "
       "SAME field (and so have the same collision); only a term that is not such a sum (the squared salary left) "
       "survives the steering",
       float(np.abs(a1 - a2).sum()) < 1e-6 and float(np.abs(a1 - a3).sum()) > 1e-3
       and abs(float((a1 ** 2).sum()) / float((a2 ** 2).sum()) - 1) < 1e-6,
       f"{float(np.abs(a1 - a2).sum()):.2e} {float(np.abs(a1 - a3).sum()):.2e}")

    # ---- SF3: the measures mean what the protocol says -----------------------------------------------------------
    order = np.argsort(-f0, kind="stable")
    top = [int(order[0]), int(order[5]), int(order[400])]
    names = [p["name"] for p in P]

    def build(i, copies):
        return {"lineup": [names[idx[i, 0]]] + sorted(names[j] for j in idx[i, 1:]), "copies": copies}
    N = 20000
    summ = {"with_lineup": N, "duplicates": {"distinct_pair_collision": 2.0 * float((f0 ** 2).sum()), "max_copies": 99,
                                             "most_copied": [build(top[0], 99), build(top[1], 40), build(top[2], 10),
                                                             {"lineup": ["Nobody", "Qa", "Ra", "Wa", "Ta", "Ka"], "copies": 9}]},
            "ownership": [{"name": p["name"], "pct": float(oc0[i] + of0[i]), "cpt_pct": float(oc0[i])}
                          for i, p in enumerate(P)] + [{"name": "Nobody", "pct": 8.0, "cpt_pct": 2.0}],
            "shape": {"salary_mean": 48000.0}}
    real = SF.real_side(summ)
    m = SF.measures(P, idx, f0, real)
    rows = m["builds"]["rows"]
    ck("SF3 the measures are the protocol's: the collision ratio is sum f^2 over the universe against the real "
       "pair collision; ownership MAE runs over the UNION of board and summary players, so a real player the "
       "universe cannot hold costs his whole share; a real build is 'covered' when it is among the field's 200 "
       "most probable lineups, one the universe cannot hold is a miss with 0 expected copies, and expected copies "
       "are entries x the lineup's field weight",
       abs(m["collision_ratio"] - 0.5) < 1e-9 and m["own_players"] == len(P) + 1
       and abs(m["cpt_mae"] - 2.0 / (len(P) + 1)) < 1e-3 and abs(m["flex_mae"] - 6.0 / (len(P) + 1)) < 1e-3
       and m["builds"]["in_top_k"] == 2 and m["builds"]["not_in_universe"] == 1
       and rows[0]["rank"] == 1 and rows[1]["rank"] == 6 and rows[2]["rank"] == 401 and rows[3]["rank"] is None
       and abs(rows[0]["expected"] - N * float(f0[top[0]])) < 0.01 and rows[3]["expected"] == 0.0, json.dumps(m)[:400])
    cmp_ = {"fields": {"F0": {"collision_ratio": 0.2, "cpt_mae": 1.0, "flex_mae": 3.0,
                              "builds": {"in_top_k": 12, "median_copies_ratio": 0.1}},
                       "S1": {"collision_ratio": 0.5, "cpt_mae": 1.0 - SF.CRITERIA["cpt_gain"], "flex_mae": 3.0 - SF.CRITERIA["flex_gain"],
                              "builds": {"in_top_k": 10, "median_copies_ratio": 2.0}},
                       "S2": {"collision_ratio": 2.01, "cpt_mae": 0.99, "flex_mae": 1.0,
                              "builds": {"in_top_k": 9, "median_copies_ratio": 1.0}}}}
    v0, v1, v2 = SF.verdict(cmp_, "F0"), SF.verdict(cmp_, "S1"), SF.verdict(cmp_, "S2")
    reads = [{"verdicts": {"S1": {"P1": True, "P2": i < 5, "P3": i < 6}, "S2": {"P1": i < 6, "P2": False, "P3": False}}}
             for i in range(8)]
    tv = SF.test_verdict(reads)
    ck("SF3b the pass rules: P1 the collision within a factor 2 of real (inclusive), P2 ten of the real twenty "
       "among the field's top 200 AND their median expected/real copies in [0.5, 2], P3 captain AND flex MAE below "
       "F0's by the registered margins; a criterion passes the test on six of eight contests, 'calibrated' needs "
       "all three for the primary, and seven reads are never a verdict",
       v0 == {"P1": False, "P2": False, "P3": False} and v1 == {"P1": True, "P2": True, "P3": True}
       and v2 == {"P1": False, "P2": False, "P3": False}
       and tv["S1"]["passes"] == {"P1": True, "P2": False, "P3": True} and tv["showdown_field_calibrated"] is False
       and tv["concentration_and_ownership_improved"] is True and tv["complete"] is True
       and SF.test_verdict(reads[:7])["complete"] is False
       and SF.test_verdict(reads[:7])["concentration_and_ownership_improved"] is False, f"{v0} {v1} {v2} {tv}")

    # ---- SF4: a read ---------------------------------------------------------------------------------------------
    tmp = tempfile.mkdtemp()
    saved = (SF.DATA, SF.FIELDS, SF._registered)
    out = {}
    try:
        SF.DATA, SF.FIELDS = os.path.join(tmp, "out"), os.path.join(tmp, "fields")
        os.makedirs(SF.DATA)
        os.makedirs(SF.FIELDS)
        SF._registered = lambda: ({"block": "test"}, [])
        s_ok = dict(summ, kind="showdown", contest_id=555, contest={"name": "T", "starts": "2026-12-07T01:20:00.0000000Z"})
        json.dump({"555": {"draft_group_id": 9, "final": True, "starts": "2026-12-07T01:20:00.0000000Z"},
                   "556": {"draft_group_id": 9, "final": False, "starts": "2026-12-07T01:20:00.0000000Z"}},
                  open(os.path.join(SF.FIELDS, "index.json"), "w"))
        for c in (555, 556):
            json.dump(s_ok, open(os.path.join(SF.FIELDS, f"dk_field_{c}.json"), "w"))
        import nfl_dfs
        lock = nfl_dfs.iso_ts("2026-12-07T01:20:00.0000000Z")
        good = dict(board, draft_group_id=9, built_ts=int(lock) - 1800, lineups_legal=len(idx),
                    contest={"id": 555, "prize_pool": 1000000.0})
        paths = {}
        for nm, b in (("good", good), ("late", dict(good, built_ts=int(lock) + 60)), ("picked", dict(good, picked=True)),
                      ("other", dict(good, draft_group_id=10)), ("small", dict(good, contest={"id": 555, "prize_pool": 800000.0}))):
            paths[nm] = os.path.join(tmp, nm + ".json")
            json.dump(b, open(paths[nm], "w"))

        def attempt(cid, nm):
            try:
                SF.read(cid, paths[nm], log=lambda *_a: None)
                return "ran"
            except SystemExit as e:
                return str(e)
        out["dev"] = attempt(SF.DEVELOPMENT[0], "good")
        out["late"] = attempt(555, "late")
        out["picked"] = attempt(555, "picked")
        out["other"] = attempt(555, "other")
        out["notfinal"] = attempt(556, "good")
        out["small"] = attempt(555, "small")
        SF._registered = lambda: ({"block": "test", "registered_utc": "2026-12-08T00:00:00Z"}, [])
        out["early"] = attempt(555, "good")
        SF._registered = lambda: ({"block": "test", "registered_utc": "2026-12-02T00:00:00Z"}, [])
        out["first"] = attempt(555, "good")
        out["again"] = attempt(555, "good")
        res = json.load(open(os.path.join(SF.DATA, "read_555.json")))
        SF._registered = lambda: ({"block": "test"}, ["research/sd_field.py differs from the registration"])
        out["drift"] = attempt(556, "good")
    finally:
        SF.DATA, SF.FIELDS, SF._registered = saved
    ck("SF4 a read is refused for a development contest, a board built at or after the contest's start, a player "
       "picker's board, another slate's board, a contest under $1M or one that locked before the registration, a "
       "summary that is not a FINAL export's, a second read of the same "
       "contest, and a tree whose pinned files differ from the registration; the one read that runs stamps the "
       "board's and the summary's sha256 and every field's verdict",
       "development contest" in out["dev"] and "not built before" in out["late"] and "automatic board" in out["picked"]
       and "automatic board" in out["other"] and "not a FINAL" in out["notfinal"] and out["first"] == "ran"
       and "$1M+" in out["small"] and "before the registration" in out["early"]
       and "read once" in out["again"] and "refused" in out["drift"]
       and len(res["board_sha256"]) == 64 and len(res["summary_sha256"]) == 64
       and set(res["verdicts"]) == {"F0", "S1", "S2"} and res["registration_block"] == "test", str(out))

    # ---- SF5: on the research dashboard, with the development table it was chosen from ------------------------------
    regy = {e["id"]: e for e in json.load(open(os.path.join(ROOT, "research", "data", "research_registry.json")))}
    e = regy.get("sd_field") or {}
    dev = json.load(open(os.path.join(ROOT, "research", "data", "sd_field", "dev.json")))
    ck("SF5 the test is on the research dashboard (its registration, protocol and read script named, no result "
       "yet), and the development table committed beside it was made with the frozen constants over all nine "
       "development contests",
       e.get("registration") == "research/data/sd_field/prereg.json" and e.get("script") == "research/sd_field.py"
       and e.get("report") == "research/reports/sd_field_protocol.md" and e.get("kind") == "registered"
       and e.get("result") == "research/data/sd_field/verdict.json"
       and not os.path.exists(os.path.join(ROOT, "research", "data", "sd_field", "verdict.json"))
       and dev["frozen"] == SF.FROZEN and sorted(int(c) for c in dev["contests"]) == sorted(SF.DEVELOPMENT)
       and reg["development_table_sha256"] == _sha("research/data/sd_field/dev.json"), str(e)[:200])

    # ---- SF6: the reads on file are the test's own, and still say what their summaries say (2026-12-22) ------------
    ddir, fdir = os.path.join(ROOT, "research", "data", "sd_field"), os.path.join(ROOT, "research", "data", "dk_fields")
    reads = [json.load(open(os.path.join(ddir, f))) for f in sorted(os.listdir(ddir)) if f.startswith("read_")]
    idx_f = json.load(open(os.path.join(fdir, "index.json")))
    import nfl_dfs as _nd6
    skipped = {198502028, 198502097, 198629234, 198946261, 198946367}
    off = []
    for r in reads:
        c = str(r["contest_id"])
        lock6 = _nd6.iso_ts(r["starts"])
        if (r["contest_id"] in SF.DEVELOPMENT or r["contest_id"] in skipped or not (idx_f.get(c) or {}).get("final")
                or r["registration_block"] != reg["block"] or r["summary_sha256"] != _sha(f"research/data/dk_fields/dk_field_{c}.json")
                or not _nd6.iso_ts(reg["registered_utc"]) < lock6 or not int(r["board_built_ts"]) < lock6
                or r["verdicts"] != {n: SF.verdict(r, n) for n in ("F0", "S1", "S2")}):
            off.append(c)
    rep6 = open(os.path.join(ROOT, "research", "reports", "sd_field.md")).read().split("## 6. Reads")[1]
    held = SF.test_verdict(reads)["S1"]["held_on"]
    ck("SF6 every committed read is a test contest's (locked after the registration, its board built before lock, not a "
       "development or a skipped contest), carries the registration's block and its summary's own sha256, and its "
       "verdicts are what its figures give; the report's section 6 counts them, names every skip with its reason, and "
       "claims no verdict before the eighth",
       len(reads) >= 4 and not off and f"**{len(reads)} of 8" in rep6 and all(str(c) in rep6 for c in skipped)
       and f"| **S1 (primary)** | {held['P1']} of {len(reads)} | {held['P2']} of {len(reads)} | {held['P3']} of {len(reads)} |" in rep6
       and SF.test_verdict(reads)["complete"] is (len(reads) >= 8) and ("No verdict until all eight" in rep6 or len(reads) >= 8),
       f"{off} {len(reads)} {held}")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
