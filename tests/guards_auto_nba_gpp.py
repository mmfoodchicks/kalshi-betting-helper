"""Guards for the NBA tournament method and its registered test (2026-12-17; section NG; research/reports/nba_gpp.md).

NG1  nba_gpp.solve_world is the best lineup DraftKings allows (an independent brute force on small pools, random
     values), and real_optimum is the same search on real points.
NG2  gpp_portfolio, recomputed in plain Python from the same worlds: candidates are the solve worlds' best lineups
     plus the mean lineup, targets TOP_FRAC x each evaluation world's best, the first entry the candidate at the
     target most often, the second the most worlds added with at most OVERLAP_MAX shared players; the solve and
     evaluation worlds disjoint; the same store gives the same answer; showdown, small slates and too few worlds
     refused.
NG3  the capture never records after the lock: refused at or after it, and a computation that ends after it is
     marked refused; the window picks the main classic slate (most games) and nothing outside it; off the PC, tick
     does nothing.
NG4  grading: real points off the box by name (a player no final game's box holds scored 0, two box rows of one name
     are listed, never guessed), each arm's best-of-two and its share of the real optimum.
NG5  the server's record is its FIRST arrival: a later post adds a grade and cannot change the arms; it is stamped
     with the server's clock against the lock; the door takes the token only, JSON only, a size cap.
NG6  the read: eligibility (refused, after-lock, unproven optimum, poor matching, missing arms are out; one a date),
     --counts-only says nothing of an outcome, the decision's arithmetic.
NG7  the registration pins: nba_gpp.py, nba_gpp_capture.py and the read script are the bytes prereg.json names (never
     edited before the read), and the mean optimizer is untouched (objectives, default "mean").

    python3 tests/guards_auto_nba_gpp.py      # exits 1 on any failed check
"""
import array
import hashlib
import itertools
import json
import os
import random
import sys
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_POS = (("PG", "PG/G/UTIL"), ("SG", "SG/G/UTIL"), ("SF", "SF/F/UTIL"), ("PF", "PF/F/UTIL"), ("C", "C/UTIL"),
        ("PG/SG", "PG/SG/G/UTIL"), ("SF/PF", "SF/PF/F/UTIL"), ("PF/C", "PF/C/F/UTIL"))


def _csv(n_games, per_team, seed, day="12/17/2026"):
    import nba_dfs as ND
    rng = random.Random(seed)
    rows = [ND.HEADER]
    k = 0
    for g in range(n_games):
        home, away = f"H{g}", f"A{g}"
        info = f"{away}@{home} {day} 0{7 + (g % 2)}:00PM ET"
        for team in (home, away):
            for i in range(per_team):
                pos, rp = _POS[(i + g) % len(_POS)]
                sal = 3000 + 100 * rng.randrange(0, 80)
                k += 1
                nm = f"Player {chr(65 + k % 26)}{chr(97 + k // 26 % 26)}{chr(97 + k // 676)}"   # letters: a name key
                rows.append([pos, f"{nm} ({1000 + k})", nm, str(1000 + k), rp, sal, info, team,
                             f"{10 + rng.random() * 35:.1f}", "", ""])
    import csv
    import io
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


def _fixture(n_games=4, per_team=6, n=1200, seed=7):
    import nba_dfs as ND
    slate = ND.parse_csv(_csv(n_games, per_team, seed))
    rng = random.Random(seed + 1)
    now = time.time()
    gsh = {g: [rng.gauss(0, 1) for _ in range(n)] for g in {p["game"] for p in slate["players"]}}
    players, worlds, statuses = {}, {}, {}
    for p in slate["players"]:
        m = 12 + 30 * rng.random()
        sd = 0.3 * m + 3
        worlds[p["pid"]] = array.array("h", [max(0, int(round(4 * (m + sd * (0.4 * gsh[p["game"]][i]
                                                                               + 0.9 * rng.gauss(0, 1))))))
                                             for i in range(n)])
        players[p["pid"]] = {"fp": {"mean": m, "median": m, "p10": m - sd, "p25": m - sd / 2, "p75": m + sd / 2,
                                    "p90": m + sd, "p95": m + 1.5 * sd, "sd": sd}}
        statuses[p["pid"]] = {"value": "active", "level": "active", "read_ts": now, "source": "guard"}
    return slate, {"available": True, "players": players, "worlds": worlds, "n_worlds": n, "statuses": statuses,
                   "meta": {}}


def _assignable(players):
    """Independent check: can these eight players fill PG SG SF PF C G F UTIL (each slot once)?"""
    slots = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]

    def go(i, used):
        if i == len(players):
            return True
        for s in players[i]["slots"]:
            if s in slots and s not in used:
                if go(i + 1, used | {s}):
                    return True
        return False
    return go(0, frozenset())


def _brute(slate, vals):
    best = None
    pl = [p for p in slate["players"] if p["pid"] in vals]
    for combo in itertools.combinations(pl, 8):
        if sum(p["salary"] for p in combo) > 50000 or len({p["game"] for p in combo}) < 2 \
                or len({p["team"] for p in combo}) < 2 or not _assignable(list(combo)):
            continue
        v = sum(vals[p["pid"]] for p in combo)
        if best is None or v > best[0] + 1e-9:
            best = (v, frozenset(p["pid"] for p in combo))
    return best


def run(ck):
    import nba_dfs as ND
    import nba_gpp as GP
    import nba_gpp_capture as CAP

    # ================= NG1 =================
    bad = []
    for t in range(6):
        slate = ND.parse_csv(_csv(2, 6, 100 + t))
        rng = random.Random(200 + t)
        vals = {p["pid"]: rng.uniform(0, 60) for p in slate["players"]}
        rows = [ND._Row(i, p["pid"], p["slots"], p["salary"], vals[p["pid"]], p["team"], p["game"], False, False,
                        p["start_ts"], "classic", p["pid"]) for i, p in enumerate(slate["players"])]
        got = GP.solve_world(slate, rows, [r.val for r in rows])
        bf = _brute(slate, vals)
        ro = GP.real_optimum(slate, vals)
        if not (got and bf and abs(got[0] - bf[0]) < 1e-6 and ro and abs(ro["points"] - round(bf[0], 2)) < 1e-6):
            bad.append((t, got and got[0], bf and bf[0], ro))
    ck("NG1 the world search and the real optimum are the best legal lineup (brute force, 6 random pools)", not bad,
       str(bad)[:300])

    # ================= NG2 =================
    slate, pj = _fixture()
    W = pj["worlds"]
    rows, _c = GP._base_rows(slate, pj)

    def plain(top_frac, overlap):
        """The method recomputed in plain Python: (first, second, keys, H, ew, mean lineup, mean-best index)."""
        sw, ew = GP.split_worlds(pj["n_worlds"], 150, 300)
        cand = {}
        for w in sw:
            g = GP.solve_world(slate, rows, GP.world_values(rows, W, w))
            cand[g[1]] = cand.get(g[1], 0) + 1
        mb = GP.solve_world(slate, rows, [pj["players"][r.pid]["fp"]["mean"] for r in rows])
        cand.setdefault(mb[1], 0)
        tg = [top_frac * GP.solve_world(slate, rows, GP.world_values(rows, W, w))[0] for w in ew]
        keys = sorted(cand, key=lambda k: (-cand[k], sorted(k)))
        tot = [[sum(W[p][w] * 0.25 for p in k) for w in ew] for k in keys]
        H = [[x >= t for x, t in zip(row, tg)] for row in tot]
        hs = [sum(h) for h in H]
        f = max(range(len(keys)), key=lambda i: (hs[i], -i))
        gain = [(-1 if (i == f or len(keys[i] & keys[f]) > overlap) else
                 sum(1 for a, b in zip(H[i], H[f]) if a and not b)) for i in range(len(keys))]
        s2 = max(range(len(keys)), key=lambda i: (gain[i], -i))
        top_mean = max(range(len(keys)), key=lambda i: (sum(tot[i]), -i))
        return f, s2, keys, H, ew, mb, sw, top_mean
    res = []
    for top_frac, overlap in ((GP.TOP_FRAC, GP.OVERLAP_MAX), (0.95, 2)):
        out = GP.gpp_portfolio(slate, pj, n_solve=150, n_eval=300, top_frac=top_frac, overlap_max=overlap)
        out2 = GP.gpp_portfolio(slate, pj, n_solve=150, n_eval=300, top_frac=top_frac, overlap_max=overlap)
        f, s2, keys, H, ew, mb, sw, top_mean = plain(top_frac, overlap)
        res.append({"same": out == out2, "disjoint": not (set(sw) & set(ew)),
                    "first": out["lineups"][0] == sorted(keys[f]), "second": out["lineups"][1] == sorted(keys[s2]),
                    "n": out["candidates"] == len(keys),
                    "overlap": len(set(out["lineups"][0]) & set(out["lineups"][1])) <= overlap,
                    "mean": out["mean_lineup"]["pids"] == sorted(mb[1]),
                    "pair": abs(out["pair_hit_share"] - sum(1 for a, b in zip(H[f], H[s2]) if a or b) / len(ew))
                    < 5.1e-5,
                    # the hard case must discriminate: its first entry is NOT the best-mean candidate, and its
                    # unconstrained second would share more than `overlap` players
                    "hard": (top_frac == GP.TOP_FRAC) or (f != top_mean and len(keys[f] & keys[max(
                        (i for i in range(len(keys)) if i != f),
                        key=lambda i: (sum(1 for a, b in zip(H[i], H[f]) if a and not b), -i))]) > overlap)})
        if top_frac == GP.TOP_FRAC:
            out_main = out
    ck("NG2 the two entries are the plain recomputation's (candidates, targets, first by hits, second by added worlds "
       "under the overlap cap), deterministic, on disjoint worlds -- at the registered settings and at a case where "
       "hits and the mean disagree and the cap binds", all(all(r.values()) for r in res), json.dumps(res)[:500])
    out = out_main
    ref = []
    for args in ((dict(slate, mode="showdown"), pj), (ND.parse_csv(_csv(3, 6, 9)), pj),
                 (slate, dict(pj, n_worlds=100))):
        try:
            GP.gpp_portfolio(*args, n_solve=150, n_eval=300)
            ref.append(False)
        except GP.GppRefused:
            ref.append(True)
    ck("NG2b showdown, a 3-game slate and too few worlds are refused, never answered", all(ref), str(ref))

    # ================= NG3 =================
    lock = min(p["start_ts"] for p in slate["players"])
    csvtext = _csv(4, 6, 7)
    calls = []

    def fetch(dg):
        return {"csv": csvtext}

    def loader(s):
        return pj

    def builder(s, p, settings=None, now=None):
        calls.append(settings)
        return {"lineups": [{"lineup": [{"pid": x} for x in out["lineups"][0]]},
                            {"lineup": [{"pid": x} for x in out["lineups"][1]]}]}

    def gpp(s, p, now=None):
        return {"lineups": out["lineups"]}
    min_w = CAP.MIN_WORLDS
    CAP.MIN_WORLDS = 1000                    # the fixture's store holds 1,200 worlds (production needs 6,000)
    try:
        late = CAP.capture(1, now=lock, fetch=fetch, loader=loader, builder=builder, gpp=gpp)
        early = CAP.capture(1, now=lock - 600, fetch=fetch, loader=loader, builder=builder, gpp=gpp)
        few = CAP.capture(1, now=lock - 600, fetch=fetch, loader=lambda s: dict(pj, n_worlds=999), builder=builder,
                          gpp=gpp)
    finally:
        CAP.MIN_WORLDS = min_w

    def slow_gpp(s, p, now=None):
        early_done = {"lineups": out["lineups"]}
        return early_done
    real_time = time.time
    CAP.MIN_WORLDS = 1000
    try:
        time.time = lambda: lock + 1          # the computation "finishes" after the lock
        slow = CAP.capture(1, now=lock - 600, fetch=fetch, loader=loader, builder=builder, gpp=slow_gpp)
    finally:
        time.time = real_time
        CAP.MIN_WORLDS = min_w
    sl = [{"draft_group_id": 11, "contest_type": 70, "games": 5, "starts": "2026-12-17T19:00:00.0000000"},
          {"draft_group_id": 12, "contest_type": 70, "games": 9, "starts": "2026-12-17T19:00:00.0000000"},
          {"draft_group_id": 13, "contest_type": 81, "games": 1, "starts": "2026-12-17T19:00:00.0000000"},
          {"draft_group_id": 14, "contest_type": 70, "games": 3, "starts": "2026-12-17T19:00:00.0000000"}]
    t_lock = ND._lobby_ts(sl[0]["starts"])
    picks = [CAP.pick_slate(sl, t_lock - x) for x in (30 * 60, 20 * 60, 5 * 60, 3 * 60)]
    env = os.environ.pop("VIGIL_PC_WORKER", None)
    try:
        off = CAP.tick(now=t_lock - 600, slates=sl)
    finally:
        if env is not None:
            os.environ["VIGIL_PC_WORKER"] = env
    ck("NG3 never a record at or after the lock (refused at it; a computation ending after it is refused), the "
       "window picks the most-games classic slate 25 to 4 minutes out, nothing off the PC",
       "refused" in late and not late.get("arms") and not early.get("refused") and early["arms"]["mean"]["lineups"]
       and calls[0] == {"objective": "mean", "n": 2} and slow.get("refused", "").startswith("the computation")
       and picks == [None, (12, t_lock), (12, t_lock), None] and off == {"skipped": "not the PC"}
       and few.get("refused", "").startswith("the projection holds 999 worlds") and not few.get("arms"),
       json.dumps({"late": late.get("refused"), "early": early.get("refused"), "slow": slow.get("refused"),
                   "picks": picks})[:400])

    # ================= NG4 =================
    import pick6_ledger as PL
    rec = dict(early)
    pool = rec["pool"]
    rng = random.Random(5)
    box = {}
    real = {}
    for p in pool[:-3]:
        st = {"pts": rng.randrange(0, 30), "reb": rng.randrange(0, 10), "ast": rng.randrange(0, 8), "tpm": 1,
              "stl": 1, "blk": 0, "tov": 2}
        box[PL._norm(p["name"])] = [{"stats": {"": st}}]
    two = pool[-3]
    box[PL._norm(two["name"])] = [{"stats": {"": {}}}, {"stats": {"": {}}}]
    gr = CAP.grade(rec, box)
    import nba_dfs_proj as X
    for p in pool[:-3]:
        st = box[PL._norm(p["name"])][0]["stats"][""]
        real[p["pid"]] = round(X.dk_score({k: float(st.get(k) or 0) for k in X.STATS}), 2)
    for p in pool[-2:]:
        real[p["pid"]] = 0.0
    sl_g = {"mode": "classic", "slots": list(ND.CLASSIC_SLOTS),
            "players": [{"pid": p["pid"], "slots": frozenset(p["slots"]), "salary": p["salary"], "team": p["team"],
                         "game": p["game"]} for p in pool]}
    want_best = max(sum(real[x] for x in lu) for lu in rec["arms"]["mean"]["lineups"])
    ck("NG4 graded off the box: by name, 0 for a player no final box holds, an ambiguous name listed; each arm's "
       "best of two and its share of the real optimum",
       gr["ambiguous"] == [two["name"]] and gr["matched"] == len(pool) - 1
       and gr["arms"]["mean"]["best"] == round(want_best, 2)
       and abs(gr["arms"]["mean"]["share_of_optimum"] - round(want_best / gr["real_optimum"]["points"], 4)) < 1e-9
       and gr["real_optimum"]["points"] == GP.real_optimum(sl_g, {k: v for k, v in real.items()
                                                                  if k != two["pid"]})["points"],
       json.dumps({k: gr[k] for k in ("matched", "ambiguous")})[:300])

    # ================= NG5 =================
    import app as A
    saved = (A._SIM_TOKEN, A._pc_note_seen, A._tourney_json, A._tourney_json_save)
    store = {}
    A._SIM_TOKEN, A._pc_note_seen = "ng-tok", (lambda *a, **k: None)
    A._tourney_json = lambda name: json.loads(json.dumps(store.get(name, {})))
    A._tourney_json_save = lambda name, obj: store.__setitem__(name, json.loads(json.dumps(obj))) or True
    try:
        c = A.app.test_client()
        H = {"X-Sim-Token": "ng-tok"}
        first = {"dg": 5, "date": "2026-12-17", "lock_ts": time.time() + 600, "arms": {"gpp": {"lineups": [[1, 2]]}}}
        r1 = c.post("/api/pc/nba/gpp_capture", json=first, headers=H)
        tamper = dict(first, arms={"gpp": {"lineups": [[9, 9]]}}, graded={"arms": {"gpp": {"best": 300}}})
        r2 = c.post("/api/pc/nba/gpp_capture", json=tamper, headers=H)
        late_rec = {"dg": 6, "date": "2026-12-17", "lock_ts": time.time() - 5}
        c.post("/api/pc/nba/gpp_capture", json=late_rec, headers=H)
        caps = (c.get("/api/nba/gpp/captures", headers=H).get_json() or {}).get("captures") or []
        noauth = c.post("/api/pc/nba/gpp_capture", json=first).status_code
        notjson = c.post("/api/pc/nba/gpp_capture", data="dg=5", headers=dict(H, **{"Content-Type": "text/plain"})
                         ).status_code
        big = c.post("/api/pc/nba/gpp_capture", data=json.dumps(dict(first, pad="x" * 500_000)),
                     headers=dict(H, **{"Content-Type": "application/json"})).status_code
        by = {x["dg"]: x for x in caps}
        ck("NG5 the first arrival is the record (a later post adds its grade, never new arms), stamped with the "
           "server's clock against the lock; token only, JSON only, a size cap",
           r1.get_json().get("first") is True and r2.get_json().get("first") is False
           and by[5]["arms"] == first["arms"] and by[5]["graded"] == tamper["graded"]
           and by[5]["server_pre_lock"] is True and by[6]["server_pre_lock"] is False
           and noauth == 403 and notjson == 415 and big == 413, json.dumps(by)[:300])
    finally:
        A._SIM_TOKEN, A._pc_note_seen, A._tourney_json, A._tourney_json_save = saved

    # ================= NG6 =================
    sys.path.insert(0, os.path.join(_ROOT, "research"))
    import nba_gpp_read as R

    def mk(date, m, g, opt=300.0, **kw):
        r = {"date": date, "dg": 1, "games": ["a"] * 6, "server_pre_lock": True,
             "arms": {"mean": {"lineups": [[1], [2]]}, "gpp": {"lineups": [[3], [4]]}},
             "graded": {"pool": 100, "matched": 100, "real_optimum": {"points": opt, "proven": True},
                        "arms": {"mean": {"best": m, "share_of_optimum": m / opt},
                                 "gpp": {"best": g, "share_of_optimum": g / opt}}}}
        r.update(kw)
        return r
    rng = random.Random(3)
    recs = [mk(f"2027-01-{d:02d}", 240 + rng.uniform(-10, 10), 250 + rng.uniform(-10, 10)) for d in range(1, 31)]
    recs += [mk("2027-02-01", 240, 250, refused="x"), mk("2027-02-02", 240, 250, server_pre_lock=False),
             mk("2027-01-05", 1, 1, games=["a"])]
    cnt = R.read(recs, counts_only=True)
    full = R.read(recs)
    d = [r["graded"]["arms"]["gpp"]["share_of_optimum"] - r["graded"]["arms"]["mean"]["share_of_optimum"]
         for r in recs[:30]]
    mu = sum(d) / 30
    sd = (sum((x - mu) ** 2 for x in d) / 29) ** 0.5
    ck("NG6 the read: refused, after-lock and duplicate-date records out (the larger slate kept); counts-only names "
       "no outcome; the paired z is the plain one",
       cnt["eligible"] == 30 and cnt["excluded"] == 2 and set(cnt) == {"eligible", "excluded", "excluded_why"}
       and abs(full["primary"]["z"] - round(mu / (sd / 30 ** 0.5), 3)) < 1e-9 and full["verdict"].startswith("PASS"),
       json.dumps({"cnt": cnt["eligible"], "z": full.get("primary")})[:300])

    # ================= NG7 =================
    reg = json.load(open(os.path.join(_ROOT, "research", "data", "nba_gpp", "prereg.json")))

    def sha(p):
        return hashlib.sha256(open(os.path.join(_ROOT, p), "rb").read()).hexdigest()
    pins = reg.get("pinned_files") or {}
    ck("NG7 the registered files are the bytes prereg.json pins (never edited before the read) and the mean "
       "optimizer is untouched",
       pins and all(sha(p) == h for p, h in pins.items())
       and set(pins) == {"nba_gpp.py", "nba_gpp_capture.py", "research/nba_gpp_read.py"}
       and ND.OBJECTIVES == ("mean", "median", "floor", "ceiling", "value")
       and ND._settings({}, {"slots": ND.CLASSIC_SLOTS})["objective"] == "mean"
       and reg.get("top_frac") == GP.TOP_FRAC == R.TOP_FRAC,
       json.dumps({p: (sha(p)[:12], h[:12]) for p, h in pins.items()}))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {str(detail)[:600]}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
