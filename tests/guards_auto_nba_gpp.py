"""Guards for the NBA tournament method and its registered test (2026-12-17; section NG; research/reports/nba_gpp.md).

NG1  nba_gpp.solve_world is the best lineup DraftKings allows (an independent brute force on small pools, random
     values), and real_optimum is the same search on real points.
NG2  gpp_portfolio, recomputed in plain Python from the same worlds: candidates are the solve worlds' best lineups
     plus the mean lineup, targets TOP_FRAC x each evaluation world's best, the first entry the candidate at the
     target most often, the second the most worlds added with at most OVERLAP_MAX shared players; the solve and
     evaluation worlds disjoint; the same store gives the same answer; showdown, small slates and too few worlds
     refused.
NG2c the fixture and the method answer the same in two fresh processes under different string-hash seeds (the
     fixture once drew its worlds in set order: green here, red on CI).
NG3  the capture never records after the lock (refused at or after it; a computation ending after it is written
     refused); an arm with fewer than two lineups is a RETRY, never written; the GPP arm's deadline is the lock; the
     window picks the main classic slate (most games); the lobby is not read outside its Eastern hours; off the PC,
     tick does nothing; a record the server has not received is posted again each pass.
NG4  grading off the season book, never a new fetch: a record waits until EVERY game is in the book (and is written
     ungradable after GIVE_UP_S); players matched by team and name (a unique last name within the team second), a
     player the box holds but who did not play scores 0, one it does not hold is UNMATCHED (never 0) and makes his
     lineups incomplete; the grade carries every matched player's points.
NG5  the server keeps one file a night, its FIRST arrival: a later post adds a grade (or ungradable) once and cannot
     change the arms; stamped with the server's clock against the lock; token only, JSON only, a size cap read off
     the body itself; the list and the night by key.
NG6  the read: every figure recomputed from the record (lineups and the optimum from the per-player points, never the
     grade's summary); refused, ungradable, after-lock, poorly matched and incomplete records out, one a date;
     --counts-only says nothing of an outcome; the schedule refuses an early read; the paired arithmetic.
NG8  the records stay off the public data branch (the owner, 2026-12-17): ?key= and ?all=1 refuse the automation
     token, the list holds six fields a night, ?all=1 is the read's file, no workflow fetches a record.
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
import tempfile
import time
import zlib

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_POS = (("PG", "PG/G/UTIL"), ("SG", "SG/G/UTIL"), ("SF", "SF/F/UTIL"), ("PF", "PF/F/UTIL"), ("C", "C/UTIL"),
        ("PG/SG", "PG/SG/G/UTIL"), ("SF/PF", "SF/PF/F/UTIL"), ("PF/C", "PF/C/F/UTIL"))


def _future_day():
    """Two days ahead of the real clock, Eastern. The capture stamps `done_ts` off the REAL clock and refuses a
    record finished after the lock (pinned nba_gpp_capture.py, correctly), so a fixture slate fixed at 12/17/2026
    7 PM ET turned NG3 and NG4 red the moment that evening passed (CI on e87757a, 2026-12-18)."""
    import datetime
    et = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)
    return (et + datetime.timedelta(days=2)).strftime("%m/%d/%Y")


def _csv(n_games, per_team, seed, day=None):
    import nba_dfs as ND
    day = day or _future_day()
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
    # the games in a FIXED order: iterating the set handed the draws out in string-hash order, so every process
    # (PYTHONHASHSEED) built different worlds -- CI on 25c26eb drew a fixture whose hard case did not discriminate
    gsh = {g: [rng.gauss(0, 1) for _ in range(n)] for g in sorted({p["game"] for p in slate["players"]})}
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
            g = GP.solve_world(slate, rows, GP.world_values(rows, W, w), time_s=120)
            cand[g[1]] = cand.get(g[1], 0) + 1
        mb = GP.solve_world(slate, rows, [pj["players"][r.pid]["fp"]["mean"] for r in rows], time_s=120)
        cand.setdefault(mb[1], 0)
        tg = [top_frac * GP.solve_world(slate, rows, GP.world_values(rows, W, w), time_s=120)[0] for w in ew]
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
        # every search given 120 s: the check is the method's arithmetic, never a time limit under a loaded box
        out = GP.gpp_portfolio(slate, pj, n_solve=150, n_eval=300, top_frac=top_frac, overlap_max=overlap,
                               time_s=120)
        out2 = GP.gpp_portfolio(slate, pj, n_solve=150, n_eval=300, top_frac=top_frac, overlap_max=overlap,
                                time_s=120)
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

    # ================= NG2c =================
    import subprocess
    code = ("import sys, json, hashlib; sys.path[:0] = [%r, %r]; import guards_auto_nba_gpp as G, nba_gpp as GP; "
            "slate, pj = G._fixture(); "
            "d = hashlib.sha256(b''.join(bytes(pj['worlds'][k]) for k in sorted(pj['worlds']))).hexdigest(); "
            "o = GP.gpp_portfolio(slate, pj, n_solve=150, n_eval=300, top_frac=0.95, overlap_max=2, time_s=120); "
            "print(json.dumps([d, o['lineups'], o['candidates'], o['mean_lineup']['pids']]))"
            % (_ROOT, os.path.dirname(os.path.abspath(__file__))))
    outs = []
    for hs in ("1", "2"):
        env = dict(os.environ, PYTHONHASHSEED=hs, VIGIL_NO_BG="1")
        try:
            pr = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=600)
            outs.append(pr.stdout.strip().splitlines()[-1] if pr.returncode == 0 and pr.stdout.strip()
                        else "rc %s: %s" % (pr.returncode, pr.stderr[-300:]))
        except Exception as e:                            # a timeout is a failed check, never a pass
            outs.append(repr(e))
    ck("NG2c the fixture's worlds and the method's two lineups are the same in two processes under different "
       "string-hash seeds", len(outs) == 2 and outs[0] == outs[1] and outs[0].startswith("["), str(outs)[:400])

    # ================= NG3 =================
    lock = min(p["start_ts"] for p in slate["players"])
    csvtext = _csv(4, 6, 7)
    calls, gpp_kw = [], []

    def fetch(dg):
        return {"csv": csvtext}

    def loader(s):
        return pj

    def builder(s, p, settings=None, now=None):
        calls.append(settings)
        return {"lineups": [{"lineup": [{"pid": x} for x in out["lineups"][0]]},
                            {"lineup": [{"pid": x} for x in out["lineups"][1]]}]}

    def gpp(s, p, now=None, deadline=None):
        gpp_kw.append(deadline)
        return {"lineups": out["lineups"]}

    def gpp_one(s, p, now=None, deadline=None):
        return {"lineups": out["lineups"][:1]}
    min_w = CAP.MIN_WORLDS
    CAP.MIN_WORLDS = 1000                    # the fixture's store holds 1,200 worlds (production needs 6,000)
    real_time = time.time
    try:
        late = CAP.capture(1, now=lock, fetch=fetch, loader=loader, builder=builder, gpp=gpp)
        early = CAP.capture(1, now=lock - 600, fetch=fetch, loader=loader, builder=builder, gpp=gpp)
        few = CAP.capture(1, now=lock - 600, fetch=fetch, loader=lambda s: dict(pj, n_worlds=999), builder=builder,
                          gpp=gpp)
        one = CAP.capture(1, now=lock - 600, fetch=fetch, loader=loader, builder=builder, gpp=gpp_one)
        time.time = lambda: lock + 1          # the computation "finishes" after the lock
        slow = CAP.capture(1, now=lock - 600, fetch=fetch, loader=loader, builder=builder, gpp=gpp)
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
    # the lobby read's hours, and the re-post of a record the server has not received
    import dk
    import pc_worker
    tmpd = tempfile.mkdtemp(prefix="ng_cap_")
    saved_env = {k: os.environ.get(k) for k in ("VIGIL_PC_WORKER", "VIGIL_SIM_CACHE_DIR")}
    saved_slates, saved_api = dk.slates, pc_worker._api
    lobby, posts = [], []
    try:
        os.environ["VIGIL_PC_WORKER"], os.environ["VIGIL_SIM_CACHE_DIR"] = "1", tmpd
        dk.slates = lambda sport: lobby.append(sport) or []
        night = ND._lobby_ts("2026-12-17T03:00:00.0000000")         # 3 AM ET
        evening = ND._lobby_ts("2026-12-17T18:00:00.0000000")       # 6 PM ET
        CAP.tick(now=night, state_of=lambda season: {})
        n_night = len(lobby)
        CAP.tick(now=evening, state_of=lambda season: {})
        n_evening = len(lobby)
        rec0 = dict(early, posted=False)
        CAP._write(rec0)

        def api_fail(*a, **k):
            raise OSError("server away")
        pc_worker._api = api_fail
        CAP.tick("u", "t", now=night, state_of=lambda season: {})
        still = CAP._load(CAP._path(rec0["date"], rec0["dg"])).get("posted")
        pc_worker._api = lambda url, tok, path, data=None, headers=None, timeout=90: posts.append(path) or {}
        CAP.tick("u", "t", now=night, state_of=lambda season: {})
        sent = CAP._load(CAP._path(rec0["date"], rec0["dg"])).get("posted")
        # a retry (an arm short of two lineups) is never written; a complete record is
        saved_cap = CAP.capture
        try:
            CAP.capture = lambda dg, now=None: dict(early, dg=12, date=CAP._et_date(t_lock),
                                                    retry="an arm holds fewer than two lineups")
            CAP.tick(now=t_lock - 600, slates=sl, state_of=lambda season: {})
            retry_written = os.path.exists(CAP._path(CAP._et_date(t_lock), 12))
            CAP.capture = lambda dg, now=None: dict(early, dg=12, date=CAP._et_date(t_lock))   # its slate's date
            CAP.tick(now=t_lock - 600, slates=sl, state_of=lambda season: {})
            good_written = os.path.exists(CAP._path(CAP._et_date(t_lock), 12))
        finally:
            CAP.capture = saved_cap
    finally:
        dk.slates, pc_worker._api = saved_slates, saved_api
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    ck("NG3 never a record at or after the lock; an arm short of two lineups is a retry; the GPP deadline is the lock; "
       "the window picks the most-games classic slate 25 to 4 minutes out; the lobby is read only in its Eastern "
       "hours; nothing off the PC; an unreceived record is posted again",
       "refused" in late and not late.get("arms") and not early.get("refused") and not early.get("retry")
       and calls[0] == {"objective": "mean", "n": 2} and gpp_kw[0] == lock
       and slow.get("refused", "").startswith("the computation") and one.get("retry")
       and picks == [None, (12, t_lock), (12, t_lock), None] and off == {"skipped": "not the PC"}
       and few.get("refused", "").startswith("the projection holds 999 worlds") and not few.get("arms")
       and n_night == 0 and n_evening == 1 and still is False and sent is True
       and retry_written is False and good_written is True
       and posts == ["/api/pc/nba/gpp_capture"],
       json.dumps({"late": late.get("refused"), "slow": slow.get("refused"), "one": one.get("retry"),
                   "picks": picks, "lobby": [n_night, n_evening], "posted": [still, sent], "posts": posts,
                   "written": [retry_written, good_written]})[:500])

    # ================= NG4 =================
    import nba_matchup_data as D
    rec = dict(early)
    pool = rec["pool"]
    rng = random.Random(5)
    games = sorted({p["game"] for p in pool})

    def row(pid, side, played, pts):
        r = [0] * len(D.PF)
        r[D.PI["pid"]], r[D.PI["side"]], r[D.PI["played"]] = pid, side, played
        for k, v in pts.items():
            r[D.PI[k]] = v
        return tuple(r)
    entries, real, ids, renamed = [], {}, 0, None
    for gi, g in enumerate(games):
        away, _, home = g.partition("@")
        e = {"id": str(gi), "date": "2026-12-18T00:30Z", "home": CAP._espn(home), "away": CAP._espn(away),
             "players": {}, "names": {}}
        for p in pool:
            if p["game"] != g:
                continue
            ids += 1
            side = 0 if p["team"] == home else 1
            st = {"pts": rng.randrange(0, 30), "oreb": 1, "dreb": rng.randrange(0, 8), "ast": rng.randrange(0, 8),
                  "tpm": 1, "stl": 1, "blk": 0, "tov": 2}
            played = 0 if ids % 9 == 0 else 1
            nm = p["name"]
            if ids == 5:
                nm = "Zed " + p["name"].split(" ")[-1]        # another first name: the team's unique last name
                renamed = p["name"]
            if ids == 7:
                continue                                       # not in the box at all: unmatched
            e["players"][ids] = row(ids, side, played, st)
            e["names"][ids] = nm
            line = {"pts": st["pts"], "reb": st["oreb"] + st["dreb"], "ast": st["ast"], "tpm": 1, "stl": 1,
                    "blk": 0, "tov": 2}
            import nba_dfs_proj as X
            real[p["pid"]] = round(X.dk_score({k: float(v) for k, v in line.items()}), 2) if played else 0.0
        entries.append(e)
    rec["date"] = "2026-12-17"
    gr = CAP.grade(rec, entries)
    # Fable's case: a pool player absent from the box whose last name a matched teammate carries stays unmatched
    p0 = pool[0]
    twin = dict(p0, pid=99999, name="Keon " + p0["name"].split(" ")[-1])
    gr_twin = CAP.grade(dict(rec, pool=pool + [twin]), entries)
    missing = [p["name"] for p in pool if p["pid"] not in real]
    pts_ok = {int(k): v for k, v in gr["points"].items()} == real
    # grade_due: waits for every game, then grades; ungradable after GIVE_UP_S
    tmpd2 = tempfile.mkdtemp(prefix="ng_grade_")
    saved_dir = os.environ.get("VIGIL_SIM_CACHE_DIR")
    os.environ["VIGIL_SIM_CACHE_DIR"] = tmpd2
    try:
        r1 = dict(rec, lock_ts=1797552000.0)
        CAP._write(r1)
        part = {e["id"]: e for e in entries[:-1]}
        w1 = CAP.grade_due(now=r1["lock_ts"] + 7200, state_of=lambda season: {"games": part})
        w2 = CAP.grade_due(now=r1["lock_ts"] + CAP.GIVE_UP_S + 60, state_of=lambda season: {"games": part})
        r2 = dict(rec, lock_ts=1797552000.0, dg=2)
        CAP._write(r2)
        full = {e["id"]: e for e in entries}
        w3 = CAP.grade_due(now=r2["lock_ts"] + 7200, state_of=lambda season: {"games": full})
    finally:
        if saved_dir is None:
            os.environ.pop("VIGIL_SIM_CACHE_DIR", None)
        else:
            os.environ["VIGIL_SIM_CACHE_DIR"] = saved_dir
    graded = [r for r in w3 if r.get("dg") == 2]
    ck("NG4 graded off the season book: waits for every game, ungradable after the give-up; team and name match (a "
       "unique last name second), 0 only for a listed player who did not play, an unlisted one UNMATCHED and his "
       "lineups incomplete; the grade carries each matched player's points",
       pts_ok and gr["unmatched"] == missing and len(missing) == 1 and gr["how"]["last_name"] == 1
       and renamed not in gr["unmatched"] and gr["matched"] == len(pool) - 1
       and w1 == [] and [r.get("ungradable") is not None for r in w2] == [True]
       and graded and graded[0]["graded"]["points"] == gr["points"]
       and all(a["complete"] == all(x is not None for x in a["points"]) for a in gr["arms"].values())
       and "99999" not in gr_twin["points"] and twin["name"] in gr_twin["unmatched"],
       json.dumps({"unmatched": gr["unmatched"], "missing": missing, "how": gr["how"], "w1": len(w1),
                   "w2": [r.get("ungradable") for r in w2], "w3": len(graded)})[:500])

    # ================= NG5 =================
    import app as A
    import boardshare
    saved = (A._SIM_TOKEN, A._pc_note_seen, boardshare._DIR)
    A._SIM_TOKEN, A._pc_note_seen = "ng-tok", (lambda *a, **k: None)
    boardshare._DIR = tempfile.mkdtemp(prefix="ng_srv_")
    try:
        c = A.app.test_client()
        H = {"X-Sim-Token": "ng-tok"}
        first = {"dg": 5, "date": "2026-12-17", "lock_ts": time.time() + 600, "arms": {"gpp": {"lineups": [[1, 2]]}}}
        r1 = c.post("/api/pc/nba/gpp_capture", json=first, headers=H)
        tamper = dict(first, arms={"gpp": {"lineups": [[9, 9]]}}, graded={"points": {"1": 30}})
        r2 = c.post("/api/pc/nba/gpp_capture", json=tamper, headers=H)
        regrade = dict(first, graded={"points": {"1": 99}})
        c.post("/api/pc/nba/gpp_capture", json=regrade, headers=H)
        late_rec = {"dg": 6, "date": "2026-12-17", "lock_ts": time.time() - 5}
        c.post("/api/pc/nba/gpp_capture", json=late_rec, headers=H)
        lst = (c.get("/api/nba/gpp/captures", headers=H).get_json() or {}).get("captures") or []
        one = c.get("/api/nba/gpp/captures?key=2026-12-17_5").get_json() or {}      # the owner (no token)
        miss = c.get("/api/nba/gpp/captures?key=../x").status_code
        noauth = c.post("/api/pc/nba/gpp_capture", json=first).status_code
        notjson = c.post("/api/pc/nba/gpp_capture", data="dg=5", headers=dict(H, **{"Content-Type": "text/plain"})
                         ).status_code
        big = c.post("/api/pc/nba/gpp_capture", data=json.dumps(dict(first, pad="x" * 500_000)),
                     headers=dict(H, **{"Content-Type": "application/json"})).status_code
        by = {x["key"]: x for x in lst}
        ck("NG5 one file a night, its FIRST arrival (a later post adds the grade once, never new arms), the server's "
           "clock against the lock; token only, JSON only, a size cap; the list and the night by key",
           r1.get_json().get("first") is True and r2.get_json().get("first") is False
           and one.get("arms") == first["arms"] and one.get("graded") == tamper["graded"]
           and one.get("server_pre_lock") is True and by["2026-12-17_6"]["server_pre_lock"] is False
           and by["2026-12-17_5"]["graded"] is True and miss == 404
           and noauth == 403 and notjson == 415 and big == 413, json.dumps({"one": one, "list": lst})[:400])

        # ================= NG8 =================
        # the owner, 2026-12-17: the records (Vigil's two default lineups a night) stay off the public data branch
        tok_key = c.get("/api/nba/gpp/captures?key=2026-12-17_5", headers=H).status_code
        tok_all = c.get("/api/nba/gpp/captures?all=1", headers=H).status_code
        tok_list = c.get("/api/nba/gpp/captures", headers=H)
        six = {"key", "server_ts", "server_pre_lock", "graded", "ungradable", "stamp"}
        list_ok = tok_list.status_code == 200 and all(set(x) == six for x in
                                                       (tok_list.get_json() or {}).get("captures") or [None])
        with open(boardshare._path("nbagpp_2026-12-18_7", "json"), "w") as fh:
            fh.write('{"dg": 7, "arms": ')                        # a damaged night: left out, never a broken file
        with open(boardshare._path("nbagpp_2026-12-19_8", "json"), "w") as fh:
            fh.write("null")                                   # valid JSON that is no record: left out too
        whole = c.get("/api/nba/gpp/captures?all=1")
        tmpf = os.path.join(boardshare._DIR, "bundle.json")
        with open(tmpf, "wb") as fh:
            fh.write(whole.data)
        sys.path.insert(0, os.path.join(_ROOT, "research"))
        import nba_gpp_read as R8
        try:
            loaded = R8.load(tmpf)
        except ValueError:
            loaded = None
        each = [c.get("/api/nba/gpp/captures?key=" + k).get_json() for k in ("2026-12-17_5", "2026-12-17_6")]
        wf_dir = os.path.join(_ROOT, ".github", "workflows")
        wfs = {f: open(os.path.join(wf_dir, f), encoding="utf-8").read() for f in sorted(os.listdir(wf_dir))
               if f.endswith((".yml", ".yaml"))}
        leaks = [f for f, t in wfs.items() if "gpp/captures?" in t or "errors/nba-gpp/" in t]
        reg = [e for e in json.load(open(os.path.join(_ROOT, "research", "data", "research_registry.json")))
               if isinstance(e, dict) and e.get("id") == "nba_gpp_v1"]
        rjs = open(os.path.join(_ROOT, "static", "research.js"), encoding="utf-8").read()
        ck("NG8 the nightly records stay off the public data branch: a night (?key=) and the whole set (?all=1) refuse the automation token, which reads only the list -- six fields a night, no lineup; the owner's ?all=1 is a download the read script loads as it is (every night the server holds, a damaged one left out); no workflow fetches a record or writes errors/nba-gpp/; the Research tab links the download",
           tok_key == 403 and tok_all == 403 and list_ok and whole.status_code == 200
           and "attachment" in (whole.headers.get("Content-Disposition") or "")
           and loaded == each and len(each) == 2 and not leaks
           and "nba-gpp-list-latest.json" in wfs.get("error-log.yml", "")
           and bool(reg) and reg[0].get("data_url") == "/api/nba/gpp/captures?all=1"
           and "e.data_url" in rjs and "^\\/api\\/" in rjs,
           str((tok_key, tok_all, list_ok, whole.status_code, loaded == each, leaks, bool(reg)))[:400])
    finally:
        A._SIM_TOKEN, A._pc_note_seen, boardshare._DIR = saved

    # ================= NG6 =================
    sys.path.insert(0, os.path.join(_ROOT, "research"))
    import nba_gpp_read as R
    base_pool = rec["pool"]
    lus = rec["arms"]

    def mk(date, shift, **kw):
        rr = random.Random(zlib.crc32(date.encode()) % 1000)   # never hash(): a string's hash is per process
        ptsd = {str(p["pid"]): round(rr.uniform(0, 50), 2) for p in base_pool}
        for pid in lus["gpp"]["lineups"][0]:
            ptsd[str(pid)] = round(ptsd[str(pid)] + shift, 2)
        r = {"date": date, "dg": 1, "games": games, "server_pre_lock": True, "pool": base_pool,
             # the mean arm a different pair (the capture fixture's two arms hold the same lineups)
             "arms": {"mean": {"lineups": [lus["gpp"]["lineups"][1], lus["gpp"]["lineups"][1]]},
                      "gpp": {"lineups": lus["gpp"]["lineups"]}},
             "graded": {"pool": len(base_pool), "points": ptsd,
                        "arms": {"gpp": {"share_of_optimum": 9.9}}}}       # a forged summary the read must ignore
        r.update(kw)
        return r
    recs = [mk(f"2027-01-{d:02d}", 3.0) for d in range(1, 31)]
    recs += [mk("2027-02-01", 3.0, refused="x"), mk("2027-02-02", 3.0, server_pre_lock=False),
             mk("2027-02-03", 3.0, ungradable="y"), mk("2027-01-05", 3.0, games=games[:1])]
    inc = mk("2027-02-04", 3.0)
    inc["graded"]["points"].pop(str(lus["gpp"]["lineups"][1][0]))
    recs.append(inc)
    cnt = R.read(recs, counts_only=True)
    early_read = R.read(recs, today="2027-01-10")
    full = R.read(recs, today="2027-01-25")
    el, _o = R.eligible(recs)
    d = [b["gpp"] / opt - b["mean"] / opt for _r, b, opt in el]
    mu = sum(d) / len(d)
    sd = (sum((x - mu) ** 2 for x in d) / (len(d) - 1)) ** 0.5
    ck("NG6 the read recomputes from the record (a forged summary is ignored); refused, ungradable, after-lock, "
       "incomplete and duplicate-date records out; counts-only names no outcome; an early read refused; the paired z",
       cnt["eligible"] == 30 and cnt["excluded"] == 4 and set(cnt) == {"eligible", "excluded", "excluded_why"}
       and "primary" not in early_read and early_read["verdict"].startswith("not read")
       and abs(full["primary"]["z"] - round(mu / (sd / len(d) ** 0.5), 3)) < 1e-9
       and full["primary"]["gpp_share"] < 1.0,
       json.dumps({"cnt": cnt["eligible"], "excl": cnt["excluded_why"], "z": full.get("primary"),
                   "early": early_read.get("verdict")})[:500])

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
