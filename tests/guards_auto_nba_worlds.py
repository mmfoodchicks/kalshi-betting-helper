"""Guards for the NBA DFS world count and where it runs (2026-12-05; section NW).

The owner: "I like the 50,000 worlds just make that the standard I don't want it customizable", and the same hour,
"I'd rather have everything run on the computer and not render if that's possible". Measured on the guards' two-game
league: 2,000 worlds 1.9 s and +10 MB, 50,000 worlds 34 s and +122 MB on one core -- a nine-game night ~1.2 GB, past
what the server's one core and 2 GB carry. So:

  NW1  one count, 50,000, for the store and the injury watch's recalculation; no production caller or route passes
       another and the tab offers no control for it
  NW2  the server never simulates the store (its job only looks)
  NW3  the injury watch's recalculation is ASKED of the PC and APPLIED when the PC answers: a request a change, the
       same inputs never asked twice, an answer for older inputs applied and the newer ones still owed, a failure
       for these inputs not asked again, "the PC is off" said when it is
  NW4  the PC plays the games on several processes and gets the one-process answer, row for row and world for world
       (real spawned processes); a pool that fails runs as one, ledgered
  NW5  the worlds stay int16 quarter points from the store to the lineup (exact), kept whole and uncopied on the
       server, and the lineup's simulated spread is the float computation's to the bit
  NW6  the PC's NBA lane: each new request played once, its answer uploaded result-then-summary, a failed upload
       sent again without replaying, a failed replay answered as a failure; pc_loop runs and stops the lane

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_nba_worlds.py      # exits 1 on any failed check
"""
import inspect
import os
import re
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(_ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class _Tmp(object):
    def __enter__(self):
        import boardshare
        self.saved = boardshare._DIR
        self.dir = tempfile.mkdtemp(prefix="nbaworlds_guard_")
        boardshare._DIR = os.path.join(self.dir, "boards")
        return self

    def __exit__(self, *a):
        import shutil
        import boardshare
        boardshare._DIR = self.saved
        shutil.rmtree(self.dir, ignore_errors=True)


def _count_checks(ck):
    import nba_dfs_live as L
    import nba_dfs_proj as X
    app = _read("app.py")
    proj = _read("nba_dfs_proj.py")
    live = _read("nba_dfs_live.py")
    pw = _read("pc_worker.py")
    js = _read("static", "nbadfs.js")
    # every production call that simulates or stores worlds takes the module's own count
    calls = re.findall(r"(?<!def )precompute_isolated\(([^)]*)\)", proj + app + pw)
    routes = "".join(app[m.start():app.find("\n@app.route", m.start() + 1)]
                     for m in re.finditer(r"\ndef api_nba_dfs_\w+\(", app))
    ck("NW1 one world count, 50,000 (the owner, 2026-12-05: 'just make that the standard I don't want it "
       "customizable'): the store's and the injury watch's recalculation are the same constant, every production "
       "call takes it (precompute_isolated with no count, the recalculation at N_WORLDS), no NBA DFS route reads a "
       "count from a request, and the tab has no control for it",
       X.N_WORLDS_DEFAULT == 50_000 == L.N_WORLDS
       and all("n_worlds" not in c for c in calls) and len(calls) >= 1
       and "n_worlds=N_WORLDS" in live and not re.search(
           r"""(request\.(args|form|values)|\bd|\bbody|\bdata|\bpayload|\bj)\.get\(\s*["'](n_)?worlds""", routes)
       and not re.search(r"<(input|select)[^>]*world", js, re.I) and not re.search(r"n_worlds\s*:", js),
       str((X.N_WORLDS_DEFAULT, L.N_WORLDS, calls)))


def _server_checks(ck):
    import nba_dfs_proj as X
    app = _read("app.py")
    i = app.index("    def run_nba_dfs_proj():")
    body = app[i:app.index("\n    def ", i + 10)]
    saved = (X.due, X.precompute_isolated, X.precompute)
    hits = []

    def _no(*a, **k):
        hits.append(1)
        raise AssertionError("the server simulated the store")
    try:
        X.due = lambda *a, **k: {"date": "2026-12-05", "why": "no store for the date", "sig": "x"}
        X.precompute_isolated, X.precompute = _no, _no
        r = X.run_job()
        X.due = lambda *a, **k: None
        r2 = X.run_job()
    finally:
        X.due, X.precompute_isolated, X.precompute = saved
    ck("NW2 the server never simulates the store: its nba_dfs_proj job only looks (run_job: a store due says the PC "
       "builds it, nothing is played or held under the heavy-build gate); only the PC's boards pass builds it "
       "(pc_build), at 50,000 worlds over its processes",
       not hits and r.get("fresh") is False and "the PC builds" in (r.get("skipped") or "") and r2.get("fresh") is True
       and "nba_dfs_proj.run_job()" in body and "HEAVY_BUILD" not in body and "_deep_pc_first" not in body
       and "precompute_isolated(d[\"date\"])" in inspect.getsource(X.pc_build)
       and "pc_workers()" in inspect.getsource(X.precompute),
       str((r, r2, hits)))


def _due_checks(ck):
    """A store at another count is due (2026-12-05: the night's 2,000-world store matched its board's inputs, so the
    PC never rebuilt it at 50,000 and the tab kept reading "2,000 simulated worlds")."""
    import nba_dfs_proj as X
    import nba_projection as NP
    idx = {"players": [{"name": "x"}], "games": [{"game_id": "1", "home": "AAA", "away": "BBB"}],
           "projection_meta": {"data_through": "2026-12-04", "fit_id": "f"}}
    sig = X._inputs_sig(idx)
    saved = (NP._board, X.load_store)
    out = {}
    try:
        NP._board = lambda d, boards=None: (idx, 10, None)
        for n in (2000, 50_000):
            X.load_store = (lambda n: lambda d, boards=None: ({"inputs_sig": sig, "n_worlds": n, "version": 1}, 5))(n)
            out[n] = X.due("2026-12-05")
    finally:
        NP._board, X.load_store = saved
    ck("NW2b a store played at another count than 50,000 is due for the PC's rebuild, its inputs current or not (the "
       "night's 2,000-world store was 'current' and the tab kept 2,000 worlds after the change shipped); a 50,000 "
       "store on current inputs is not",
       out.get(2000) and "50,000" in out[2000]["why"] and out.get(50_000) is None, str(out))


def _handshake_checks(ck):
    import boardshare
    import nba_dfs_live as L
    import nba_dfs_proj as X
    from guards_auto_nba_dfs_live import _listing
    t0 = 2000000000.0
    date = L.board_date(t0 + 3000)
    g = [{"game_id": "7", "home": "GS", "away": "UTAH", "start_ts": t0 + 3000, "date": date}]
    pool = [{"id": str(80000 + k), "name": n, "team": "GS", "salary": 5000, "start_ts": t0 + 3000,
             "positions": ["PG"]} for k, n in enumerate(("Some One", "Mate Two", "Mate Three"))]

    def read(word, ts):
        return lambda gids: _listing([("GS", "Some One", word)], "7", ts)
    saved = (X.build, boardshare.pc_status)
    built = []

    def _no(*a, **k):
        built.append(1)
        raise AssertionError("the server simulated")
    state = {"pc": "off"}
    out = {}
    with _Tmp():
        try:
            X.build = _no
            boardshare.pc_status = lambda: {"state": state["pc"]}
            L.register_pool(date, pool, now=t0)
            # 1. a first read: asked of the PC, which is off
            L.tick(now=t0, games=g, read=read("Day-To-Day", t0), sleep=lambda s: None)
            rc1 = dict(L._load(L.LIVE_FILE)["recalc"][date])
            req1 = L.pending_requests()
            # 2. the same listing read again later: the same inputs, never asked twice
            state["pc"] = "on"
            L.tick(now=t0 + 300, games=g, read=read("Day-To-Day", t0 + 300), sleep=lambda s: None)
            rc2 = dict(L._load(L.LIVE_FILE)["recalc"][date])
            req2 = L.pending_requests()
            # 3. the PC answers request 1; meanwhile he is read OUT (a new signature)
            r = req1[0]
            L._answer(date, r, {"players": {"some one|GS": [30.0, 32.0, "questionable"]},
                                "changes": [{"kind": "projection", "name": "Mate Two", "ts": t0 + 400}],
                                "status_read_ts": t0, "ts": t0 + 400, "source": "the PC"})
            L.tick(now=t0 + 600, games=g, read=read("Out", t0 + 600), sleep=lambda s: None)
            live3 = L._load(L.LIVE_FILE)
            rc3 = dict(live3["recalc"][date])
            req3 = L.pending_requests()
            # 4. the PC answers the OUT request: applied, nothing owed
            L._answer(date, req3[0], {"players": {"some one|GS": [None, 0.0, "out"]}, "changes": [],
                                      "status_read_ts": t0 + 600, "ts": t0 + 700, "source": "the PC"})
            L.tick(now=t0 + 900, games=g, read=read("Out", t0 + 900), sleep=lambda s: None)
            rc4 = dict(L._load(L.LIVE_FILE)["recalc"][date])
            req4 = L.pending_requests()
            # 5. a new listing the PC answers with a FAILURE: said, and not asked again for those inputs
            L.tick(now=t0 + 1200, games=g, read=read("Questionable", t0 + 1200), sleep=lambda s: None)
            req5 = L.pending_requests()
            L._answer(date, req5[0], {"players": None, "why": "no matchup book on the PC"})
            L.tick(now=t0 + 1500, games=g, read=read("Questionable", t0 + 1500), sleep=lambda s: None)
            rc5 = dict(L._load(L.LIVE_FILE)["recalc"][date])
            req5b = L.pending_requests()
            out = {"rc1": rc1, "rc2": rc2, "rc3": rc3, "rc4": rc4, "rc5": rc5}
        finally:
            X.build, boardshare.pc_status = saved
    ok1 = (rc1.get("pending") and rc1.get("pending_why") == L.PC_OFF_WHY and len(req1) == 1
           and req1[0]["date"] == date and req1[0]["sig"] == rc1.get("req_sig") and req1[0]["payload"]["pool"])
    ok2 = (len(req2) == 1 and req2[0]["sig"] == req1[0]["sig"] and req2[0]["req_ts"] == req1[0]["req_ts"]
           and rc2.get("pending_why") == L.PC_WAIT_WHY)
    ok3 = (rc3.get("applied_sig") == req1[0]["sig"] and rc3.get("players") == {"some one|GS": [30.0, 32.0, "questionable"]}
           and rc3.get("by") == "PC" and rc3.get("pending") and len(req3) == 1 and req3[0]["sig"] != req1[0]["sig"]
           and any(c.get("name") == "Mate Two" for c in live3["changes"]))
    ok4 = (rc4.get("applied_sig") == req3[0]["sig"] and not rc4.get("pending") and req4 == []
           and rc4.get("players") == {"some one|GS": [None, 0.0, "out"]})
    ok5 = (len(req5) == 1 and req5[0]["sig"] not in (req1[0]["sig"], req3[0]["sig"]) and req5b == []
           and rc5.get("pending") and "no matchup book on the PC" in (rc5.get("pending_why") or "")
           and rc5.get("applied_sig") == req3[0]["sig"])
    ck("NW3 the injury watch ASKS the PC and applies its answer (the server never simulates: nothing built in five "
       "passes): a first read writes a request ('the PC is off' said while it is); the same listing read again is "
       "the same request, never asked twice; the PC's answer for older inputs is applied (its figures and change "
       "log) while the newer read (OUT) is a new request still owed; that answer lands and nothing is owed; an "
       "answer that FAILED says why and is not asked again for the same inputs inside FAIL_RETRY_S (NW3d)",
       not built and ok1 and ok2 and ok3 and ok4 and ok5,
       str((built, ok1, ok2, ok3, ok4, ok5, {k: {kk: v.get(kk) for kk in ("pending", "pending_why", "applied_sig",
                                                                         "req_sig")} for k, v in out.items()}))[:900])
    sig_a = L.req_sig({"date": "d", "pool_sig": "p", "reads": {"7": {"listed": {"1": {"value": "out"}},
                                                                     "read_ts": 1}}, "now": 1, "prev": {"x": 1}})
    sig_b = L.req_sig({"date": "d", "pool_sig": "p", "reads": {"7": {"listed": {"1": {"value": "out"}},
                                                                     "read_ts": 2}}, "now": 9, "prev": {"y": 2}})
    sig_c = L.req_sig({"date": "d", "pool_sig": "p", "reads": {"7": {"listed": {"1": {"value": "active"}},
                                                                     "read_ts": 2}}, "now": 9})
    ck("NW3b the request's signature is what the FIGURES depend on (the pool, each listing, the owner's words, the "
       "games) and never the read times, the pass's clock or the last answer -- else every pass would ask the PC for "
       "the same answer again",
       sig_a == sig_b and sig_a != sig_c, str((sig_a, sig_b, sig_c)))


def _review_sequences(ck):
    """Fable's review of the first version (2026-12-05): a superseded request was played and served with nothing
    owed; one failure stood for the night; an answer could sit unapplied; an old date was served to every lane."""
    import boardshare
    import nba_dfs_live as L
    import nba_dfs_proj as X
    from guards_auto_nba_dfs_live import _listing
    t0 = 2000000000.0
    date = L.board_date(t0 + 3000)
    g = [{"game_id": "7", "home": "GS", "away": "UTAH", "start_ts": t0 + 3000, "date": date}]
    pool = [{"id": str(80000 + k), "name": n, "team": "GS", "salary": 5000, "start_ts": t0 + 3000,
             "positions": ["PG"]} for k, n in enumerate(("Some One", "Mate Two"))]

    def tick(ts, word):
        L.tick(now=ts, games=g, read=lambda gids: _listing([("GS", "Some One", word)], "7", ts),
               sleep=lambda s: None)
        return dict((L._load(L.LIVE_FILE).get("recalc") or {}).get(date) or {})

    def ok(tag):
        return {"players": {"some one|GS": [float(len(tag)), 1.0, tag]}, "changes": [], "ts": t0, "source": tag}
    saved = (X.build, boardshare.pc_status, L.READ_EVERY_S)
    res = {}
    try:
        X.build = lambda *a, **k: (_ for _ in ()).throw(AssertionError("the server simulated"))
        boardshare.pc_status = lambda: {"state": "on"}
        L.READ_EVERY_S = 0                                # a read every pass, to step the listing at will
        with _Tmp():                                      # (c) the inputs go back while a newer request is on file
            L.register_pool(date, pool, now=t0)
            tick(t0, "Out")
            a = L.pending_requests(now=t0)[0]
            L._answer(date, a, ok("out"))
            r_a = tick(t0 + 60, "Out")                    # A applied, nothing owed
            tick(t0 + 120, "Questionable")
            b = L.pending_requests(now=t0 + 120)[0]       # B on file
            r_back = tick(t0 + 180, "Out")                # back to A's inputs: A asked again
            again = L.pending_requests(now=t0 + 180)
            tick(t0 + 200, "Out")
            again2 = L.pending_requests(now=t0 + 200)     # asked ONCE, not every pass
            L._answer(date, b, ok("questionable"))        # the PC was mid-B: B lands first
            r_b = tick(t0 + 240, "Out")
            L._answer(date, again[0], ok("out"))
            r_end = tick(t0 + 300, "Out")
            res["c"] = (not r_a.get("pending") and b["sig"] != a["sig"] and r_back.get("pending")
                        and len(again) == 1 and again[0]["sig"] == a["sig"] and again[0]["req_ts"] > a["req_ts"]
                        and again2 == again
                        and r_b.get("players") == ok("questionable")["players"] and r_b.get("pending")
                        and r_end.get("players") == ok("out")["players"] and not r_end.get("pending")
                        and L.pending_requests(now=t0 + 300) == [])
        with _Tmp():                                      # (d) a failure is asked again after FAIL_RETRY_S
            L.register_pool(date, pool, now=t0)
            tick(t0, "Out")
            a = L.pending_requests(now=t0)[0]
            L._answer(date, a, {"players": None, "why": "no Matchups NBA board published"})
            r_f = tick(t0 + 30, "Out")
            none_owed = L.pending_requests(now=t0 + 30)
            r_wait = tick(t0 + 30 + L.FAIL_RETRY_S - 60, "Out")
            r_retry = tick(t0 + 30 + L.FAIL_RETRY_S + 1, "Out")
            owed = L.pending_requests(now=t0 + 30 + L.FAIL_RETRY_S + 1)
            L._answer(date, owed[0], ok("out"))
            r_ok = tick(t0 + 30 + L.FAIL_RETRY_S + 60, "Out")
            res["d"] = (r_f.get("pending") and "no Matchups NBA board" in (r_f.get("pending_why") or "")
                        and none_owed == [] and r_wait.get("pending") and r_retry.get("pending")
                        and len(owed) == 1 and owed[0]["sig"] == a["sig"] and owed[0]["req_ts"] > a["req_ts"]
                        and r_ok.get("players") == ok("out")["players"] and not r_ok.get("pending"))
        with _Tmp():                                      # (e) an answer after the tip is applied; an old date is not served
            L.register_pool(date, pool, now=t0)
            tick(t0, "Out")
            a = L.pending_requests(now=t0)[0]
            L._answer(date, a, ok("out"))
            late = tick(t0 + 3100, "Out")                 # the game tipped: nothing else makes the date due
            L._answer(date, dict(a, req_ts=a["req_ts"] + 1), ok("late"))
            old = L.pending_requests(now=t0 + 3100)
            res["e"] = late.get("players") == ok("out")["players"] and not late.get("pending") and old == []
            with_prev = None
            tick(t0 + 10, "Questionable")
            nxt = L.pending_requests(now=t0 + 20)
            with_prev = (nxt[0]["payload"].get("prev") if nxt else None)
            # the next request's prev is the last answer APPLIED (the late one, applied on that pass)
            res["e"] = res["e"] and with_prev == ok("late")["players"]
    finally:
        X.build, boardshare.pc_status, L.READ_EVERY_S = saved
    ck("NW3c the inputs going back to the applied ones while a newer request is on file (the owner types 'out' and "
       "clears it; ESPN flips back) asks for the applied inputs again -- ONCE, not every pass -- so the superseded "
       "answer, if the PC was already playing it, is applied and then replaced; it converges with nothing owed "
       "(Fable's review: the superseded file was served and nothing was owed)", bool(res.get("c")), str(res))
    ck("NW3d a failure for the current inputs (the PC answers in its first minute, before its boards pass has built "
       "the Matchups board) is asked again after FAIL_RETRY_S with a new request time -- before, it stood for the night "
       "-- and the retry's answer lands", bool(res.get("d")), str(res))
    ck("NW3e an answer that lands after the tip is applied all the same (the tick looks at a date whose answer is "
       "waiting, due or not); a night whose games have all tipped is never served to the PC again; a request carries "
       "the live record's last applied answer as `prev` (two requests in flight logged the first's changes twice)",
       bool(res.get("e")), str(res))


def _parallel_probe():
    """NW4's work, run in a CLEAN `python -c` child (_parallel_checks): spawned processes re-import their parent's
    __main__, and the guard suite's main file runs its checks at module level -- spawning from inside the suite re-ran
    the whole suite in every child (measured 2026-12-05: 25,835 lines, a killed run). Production spawns from a
    `python -c` child (precompute_isolated) or pc_worker.py (main-guarded) -- the same shape as this probe."""
    import errlog
    import matchups
    import nba_dfs_proj as X
    import nba_matchup as NM
    import guards_auto_nba_projection as G
    import guards_auto_nba_dfs_proj as GD
    saved = (NM._PARAMS, os.environ.pop("VIGIL_PC_WORKER", None))
    with _Tmp():
        try:
            P = G._params()
            NM._PARAMS = P
            now = time.time()
            state, entries = G._state(P), G._league()
            st = {1003: G._st("questionable", "Questionable", "AAA", now - 60)}
            matchups.publish("nba", G.DATE, NM.board(G.DATE, games=G._games(now), statuses=st, state=state,
                                                     with_market=False, min_minutes=18.0))
            base = GD._pool(G)
            # a man with no game tonight and the same man twice (a showdown file beside the classic one)
            pool = GD._pool(G, extra=[{"dk_id": "dk_none", "name": "Nobody Here", "team": "ZZZ", "positions": ["C"],
                                       "salary": 3000}, dict(base[8], dk_id="dk_cpt_dup")])
            # limits in BOTH processes (row 3 plays in the first, row 8 -- BBB -- in the second) and one on the
            # no-game man (not applied)
            kw = dict(now=now, n_worlds=300, seed=7, simulate=True, state=state, entries=entries,
                      minutes_caps={3: 20.0, 8: 18.0, 25: 10.0})
            one = X.build(pool, G.DATE, **kw)
            many = X.build(pool, G.DATE, workers=2, **kw)          # two REAL spawned processes
            notes, saved_note = [], errlog.note
            errlog.note = lambda code, exc=None, msg="", path=None, detail=None: notes.append(code)
            try:
                def broken(fn, tasks, workers):
                    raise OSError("the pool would not start")
                fell = X._build_parallel(pool, G.DATE, now, 300, 7, state, "play", True, entries, None, None,
                                         time.time(), "proportional", {3: 20.0, 8: 18.0, 25: 10.0}, 2,
                                         runner=broken)
            finally:
                errlog.note = saved_note
            only_none = dict(kw, minutes_caps={25: 10.0})
            one_n, many_n = X.build(pool, G.DATE, **only_none), X.build(pool, G.DATE, workers=2, **only_none)
            caps_same = (one_n["meta"].get("minutes_caps") == many_n["meta"].get("minutes_caps")
                         and one_n["players"] == many_n["players"])
            no_seed = X._build_parallel(pool, G.DATE, now, 300, None, state, "play", True, entries, None, None,
                                        time.time(), "proportional", None, 2,
                                        runner=lambda *a: (_ for _ in ()).throw(AssertionError("split")))
        finally:
            NM._PARAMS = saved[0]
            if saved[1] is not None:
                os.environ["VIGIL_PC_WORKER"] = saved[1]
    skip = ("timing_s", "built_ts", "parallel", "board")
    m1 = {k: v for k, v in one["meta"].items() if k not in skip}
    m2 = {k: v for k, v in many["meta"].items() if k not in skip}
    return {"rows": one["players"] == many["players"], "worlds": one["worlds"] == many["worlds"],
            "meta": m1 == m2, "meta_diff": [k for k in set(m1) | set(m2) if m1.get(k) != m2.get(k)],
            "processes": (many["meta"].get("parallel") or {}).get("processes"),
            "applied": sorted((one["meta"].get("minutes_caps") or {}).get("applied") or {}),
            "not_applied_25": "25" in ((one["meta"].get("minutes_caps") or {}).get("not_applied") or {}),
            "caps_same": caps_same, "fell": fell["players"] == one["players"] and fell["worlds"] == one["worlds"],
            "pool_noted": "NBADFS-procs" in notes, "no_seed_whole": "parallel" not in no_seed["meta"],
            "one_process_off_pc": X.pc_workers() == 1}


def _parallel_checks(ck):
    import json
    import subprocess
    code = ("import json, sys; sys.path[:0] = [%r, %r]; import guards_auto_nba_worlds as M; "
            "sys.stdout.write('NW4JSON' + json.dumps(M._parallel_probe()))"
            % (_ROOT, os.path.dirname(os.path.abspath(__file__))))
    env = dict(os.environ, VIGIL_NO_BG="1")
    env.pop("VIGIL_PC_WORKER", None)
    try:
        out = subprocess.run([sys.executable, "-c", code], cwd=_ROOT, env=env, capture_output=True, text=True,
                             timeout=600)
        got = json.loads(out.stdout.split("NW4JSON", 1)[1]) if "NW4JSON" in out.stdout else {
            "error": (out.stderr or "")[-600:]}
    except Exception as e:
        got = {"error": f"{type(e).__name__}: {e}"}
    ck("NW4 the PC plays the night's games on several processes and gets the one-process answer: every row and every "
       "world equal (two real spawned processes, from a clean `python -c` child as production spawns them; minutes "
       "limits in both processes and on a man with no game, a questionable man, a man with no game and a man listed "
       "twice in the pool -- each game draws on its own seed and the records are read once over the whole pool), the "
       "meta the same but for its clock (a limit only on a man with no game too); a pool that will not start plays as "
       "one (NBADFS-procs; NBADFS-pool is the DraftKings pool read) with the same answer; a build with no fixed seed is never split",
       all(got.get(k) for k in ("rows", "worlds", "meta", "not_applied_25", "caps_same", "fell", "pool_noted",
                                "no_seed_whole", "one_process_off_pc"))
       and got.get("processes") == 2 and got.get("applied") == ["3", "8"], str(got)[:900])


def _compact_checks(ck):
    import random
    import nba_dfs as N
    import nba_dfs_proj as X
    rng = random.Random(5)
    w = [0.25 * rng.randint(-20, 400) for _ in range(5000)]
    q = X.pack_worlds_q(w)
    b = X.pack_worlds(w)
    exact = (q.typecode == "h" and [x * X.WORLDS_SCALE for x in q] == w and X.unpack_worlds_q(b) == q
             and X.unpack_worlds(b) == w)

    class _R(object):
        def __init__(self, pid):
            self.pid = pid
    placed = [("CPT", _R(0))] + [("UTIL", _R(i)) for i in range(1, 6)]
    floats = {i: [0.25 * rng.randint(0, 300) for _ in range(5000)] for i in range(6)}
    quarters = {i: X.pack_worlds_q(v) for i, v in floats.items()}
    same = N._lineup_sims(placed, floats, 5000) == N._lineup_sims(placed, quarters, 5000)
    # the join keeps quarter arrays whole and uncopied on the server; float lists stay float32 copies under the cap
    slate = {"players": [{"pid": i, "id": str(500 + i), "cpt_id": None, "name": f"P{i}", "team": "AAA",
                          "salary": 5000} for i in range(6)]}
    out = {"players": [{"dk_id": str(500 + i), "name": f"P{i}", "team": "AAA", "salary": 5000,
                        "fp": {"mean": 20.0 + i}} for i in range(6)],
           "worlds": [quarters[i] for i in range(6)], "meta": {"worlds_scale": 0.25}}
    saved_pc = os.environ.pop("VIGIL_PC_WORKER", None)
    try:
        J = N.join_projections(slate, out)
    finally:
        if saved_pc is not None:
            os.environ["VIGIL_PC_WORKER"] = saved_pc
    kept = J["n_worlds"] == 5000 and all(J["worlds"][i] is quarters[i] for i in range(6))
    src = inspect.getsource(X._web_build)
    ck("NW5 the worlds stay int16 QUARTER points from the store to the lineup: packing is exact (every DraftKings NBA "
       "score is a multiple of 0.25), the web path unpacks with one memory copy (no Python floats: 1.6 MB a man at "
       "50,000 where int16 is 100 KB), the server's join keeps them whole and uncopied whatever the float cap, and "
       "the lineup's simulated spread (captain at 1.5x) is the float computation's to the bit",
       exact and same and kept and "unpack_worlds_q(" in src and "unpack_worlds(" not in src.replace(
           "unpack_worlds_q(", "") and 'meta["worlds_scale"] = WORLDS_SCALE' in src and N._PROJ_KEEP == 1,
       str((exact, same, kept, J.get("n_worlds"))))


def _lane_checks(ck):
    import nba_dfs_live as L
    import pc_loop
    import pc_worker as W
    import pcstamp
    reqs = [{"date": "2026-12-05", "sig": "s1", "req_ts": 1.0, "payload": {"pool": [{"name": "A"}]}}]
    runs, ups = [], []
    fail_up = {"n": 1}

    def api(path):
        return {"requests": list(reqs)}

    def run(d, r):
        runs.append((d, r["sig"]))
        return {"players": {"a|GS": [1.0, 2.0, "active"]}}

    def upload(url, tok, d):
        ups.append(d)
        if fail_up["n"]:
            fail_up["n"] -= 1
            raise OSError("the server did not answer")
    import io
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        done, unsent = {}, set()
        a = W.nba_step("u", "t", done, unsent, api=api, run=run, upload=upload)      # played; upload fails
        b = W.nba_step("u", "t", done, unsent, api=api, run=run, upload=upload)      # resent, NOT replayed
        reqs[0] = dict(reqs[0], sig="s2", req_ts=2.0)
        c = W.nba_step("u", "t", done, unsent, api=api, run=run, upload=upload)      # new inputs: played
        reqs[0] = dict(reqs[0], req_ts=5.0)
        c2 = W.nba_step("u", "t", done, unsent, api=api, run=run, upload=upload)     # same inputs ASKED AGAIN: played
    with _Tmp(), contextlib.redirect_stdout(io.StringIO()):
        def boom(d, r):
            raise RuntimeError("no book")
        W.nba_step("u", "t", {}, set(), api=lambda p: {"requests": [dict(reqs[0], sig="s3", req_ts=3.0)]},
                   run=boom, upload=lambda *x: None)
        failed = L.pc_result("2026-12-05")
        # _answer writes a summary only for the PC's request
        L._answer("2026-12-06", None, {"players": {}})
        none_written = L.pc_result("2026-12-06") is None
    # a file the server refuses for good (400: its 64 MB cap) is said and ledgered, never sent every 20 s
    import urllib.error
    import errlog
    with _Tmp(), contextlib.redirect_stdout(io.StringIO()):
        import boardshare
        boardshare.put(L.RECALC_FILE + "2026-12-07", {"x": 1})
        boardshare.put(L.RES_PREFIX + "2026-12-07", {"players": {"a|GS": [1.0, 2.0, "active"]}, "sig": "s9",
                                                    "req_ts": 9.0})
        saved_api, saved_note, noted, sent = W._api, errlog.note, [], []

        def api400(url, tok, path, **k):
            if L.RES_PREFIX not in path:          # the result is refused (too large); the summary goes through
                raise urllib.error.HTTPError("u", 400, "bad size", {}, None)
            sent.append(path)
            return {"adopted": True}
        try:
            W._api = api400
            errlog.note = lambda code, *a, **k: noted.append(code)
            W._upload_nba("u", "t", "2026-12-07")
            summ = L.pc_result("2026-12-07") or {}
            refused_ok = (noted == ["PCNBA-size"] and len(sent) == 1 and summ.get("players") is None
                          and "too large" in (summ.get("why") or "") and summ.get("sig") == "s9")
        except Exception:
            refused_ok = False
        finally:
            W._api, errlog.note = saved_api, saved_note
    up_src = inspect.getsource(W._upload_nba)
    loop_src = inspect.getsource(pc_loop)
    ck("NW6 the PC's NBA lane: a request is played once for its inputs (a failed upload is sent again on the next look "
       "WITHOUT replaying; new inputs are played; the same inputs asked again are played again), the result is uploaded "
       "before its summary (the summary is what the watch applies), a replay that raises answers as a failure with the "
       "reason so the server stops waiting, and a result the server refuses for good (400) is ledgered, never resent, "
       "and its summary goes up as a failure saying why (never 'waiting for the PC' all night); "
       "pc_loop keeps the lane running and stops it on an update; 'nba_recalc': false switches it off; the console "
       "banner says 'NBA recalculation'",
       a == ["2026-12-05"] and b == [] and c == ["2026-12-05"] and c2 == ["2026-12-05"]
       and runs == [("2026-12-05", "s1"), ("2026-12-05", "s2"), ("2026-12-05", "s2")]
       and ups == ["2026-12-05"] * 4 and not unsent and refused_ok
       and (failed or {}).get("players") is None and "failed" in ((failed or {}).get("why") or "")
       and (failed or {}).get("sig") == "s3" and none_written
       and up_src.index("RECALC_FILE + date") < up_src.index("RES_PREFIX + date")
       and "threading.Thread(target=_nba_lane" in loop_src and "_stop_nba()" in loop_src
       and '"--nba"' in loop_src and 'if "--nba" in sys.argv[1:]:' in _read("pc_worker.py")
       and '_cfg_value("nba_recalc") is False' in inspect.getsource(W.nba_main)
       and pcstamp.KINDS.get("nba") == "NBA recalculation",
       str((a, b, c, runs, ups, unsent, failed)))


def run(ck):
    _count_checks(ck)
    _server_checks(ck)
    _due_checks(ck)
    _handshake_checks(ck)
    _review_sequences(ck)
    _parallel_checks(ck)
    _compact_checks(ck)
    _lane_checks(ck)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    t = time.time()
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed ({time.time() - t:.0f} s)")
    sys.exit(1 if FAIL else 0)
