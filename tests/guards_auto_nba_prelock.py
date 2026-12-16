"""Guards for the NBA pre-lock freeze (2026-12-16; nba_prelock.py, section PL).

The defect these hold (an audit of the injury watch, reproduced before the fix): a recalculation made for a LATER
game after an EARLIER game had tipped re-simulated the started game and overwrote its players' rows in the one file
a date -- the owner's minutes limit and "out" word expired at the tip, and a post-tip listing entered. The card, the
optimizer and late swap read the result as his projection.

Every check runs the production path on the projection audit's synthetic league (two games: DDD @ AAA tipping at
now + 7,200 s, CCC @ BBB at now + 9,000 s): nba_dfs_live.tick asks, the PC lane's recalc answers
(pending_requests -> recalc(req=)), nba_prelock.stage runs where the tick will call it, nba_dfs.load_projections
serves. Three stand-ins, each only a clock or a calendar: nba_dfs's clock (the request's `now`), the fixture file's
2024 tips mapped onto the fixture night (nba_prelock._tip_of / _date_of), and nba_dfs_live.board_date (the module's
two-day prune would drop a 2024 night against today's clock).

  PL1  the pre-lock rows SURVIVE a post-tip recalculation: the started game's players are served their frozen rows
       (the 14-minute limit, the owner's OUT), flagged, without the other simulation's worlds; the game not yet
       started is served live; the optimizer and late swap read the frozen figures and late swap stays legal
  PL2  write-once after the tip: nothing staged later changes a closed game, and the database itself refuses
  PL3  a projection made (or arriving) after the tip is never staged; one that landed in the last minute before it is
  PL4  an older source never replaces a newer one
  PL5  a started game with nothing kept: a served projection made before the tip stands and says so; one made after
       is UNPROJECTED with the reason
  PL6  the store is outside boardshare's sweep and survives it
  PL7  the background stage reads no file and opens no database outside a game's window, and unpickles a file once
       per version
  PL8  the module is off in a test process that names no path, and on the PC; the card labels a frozen row

    python3 tests/guards_auto_nba_prelock.py      # exits 1 on any failed check
"""
import copy
import os
import shutil
import sqlite3
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


class _Clock(object):
    """nba_dfs's `time`, with time() set by the guard (the request's clock)."""

    def __init__(self):
        self.t = time.time()

    def time(self):
        return self.t

    def __getattr__(self, k):
        return getattr(time, k)


class _Env(object):
    def __enter__(self):
        import boardshare
        import nba_dfs as N
        import nba_dfs_live as L
        import nba_matchup as NM
        import nba_prelock as PL
        import guards_auto_nba_projection as G
        self.saved = (boardshare._DIR, NM._PARAMS, L.N_WORLDS, boardshare.pc_status, L.board_date, N.time,
                      PL.DB_PATH, PL._tip_of, PL._date_of, os.environ.pop("VIGIL_PC_WORKER", None))
        self.dir = tempfile.mkdtemp(prefix="prelock_guard_")
        boardshare._DIR = os.path.join(self.dir, "boards")
        self.P = G._params()
        NM._PARAMS = self.P
        L.N_WORLDS = 400                               # the guard's count (production: 50,000, guard NW1)
        boardshare.pc_status = lambda: {"state": "on"}
        self.now = n0 = time.time()
        bd = L.board_date
        L.board_date = lambda ts: (G.DATE if ts > n0 - 86400 else "2024-11-14" if ts > n0 - 4 * 86400 else bd(ts))
        self.clock = N.time = _Clock()
        PL.DB_PATH = os.path.join(self.dir, "data", "nba_prelock.db")
        PL._closed.clear()
        PL._seen.clear()
        self.state, self.entries = G._state(self.P), G._league()
        self.games = G._games(n0)                      # 900: DDD @ AAA, tip n0 + 7,200; 901: CCC @ BBB, n0 + 9,000
        self.gl = [dict(g, date=G.DATE) for g in self.games]
        tips = {}
        for g in self.games:
            tips[g["home"]] = tips[g["away"]] = g["start_ts"]
        self.tips = tips
        PL._tip_of = lambda p: tips.get(L.espn_team(p.get("team")))
        PL._date_of = lambda tip: G.DATE
        return self

    def board(self, st):
        import matchups
        import nba_matchup as NM
        import guards_auto_nba_projection as G
        matchups.publish("nba", G.DATE, NM.board(G.DATE, games=self.games, statuses=st, state=self.state,
                                                 with_market=False, min_minutes=18.0))

    def store(self, t):
        """The PC's simulation store, built and arrived at `t`."""
        import boardshare
        import nba_dfs_proj as X
        import guards_auto_nba_projection as G
        X.precompute(G.DATE, n_worlds=300, state=self.state, entries=self.entries, now=t)
        st, _a = boardshare.get(X.store_name(G.DATE), None)
        boardshare.put(X.store_name(G.DATE), dict(st, built_ts=t))
        os.utime(boardshare._path(X.store_name(G.DATE), "pkl"), (t, t))

    def slate(self):
        import nba_dfs as N
        import nba_dfs_live as L
        import guards_auto_nba_projection as G
        import guards_auto_nba_dfs as T
        s = N.parse_csv(T._proj_fixture_csv(N, G))
        L.register_pool(N.slate_date(s), s["players"], now=self.now)
        return s

    def watch(self, t, read):
        """One pass of the watch and the PC lane's answer to it, the recalculation arriving at `t`."""
        import boardshare
        import nba_dfs_live as L
        import guards_auto_nba_projection as G
        L.tick(now=t, games=self.gl, read=read, sleep=lambda s: None)
        n = 0
        for r in L.pending_requests(now=t):
            L.recalc(r["date"], r["payload"], state=self.state, entries=self.entries, req=r)
            os.utime(boardshare._path(L.RECALC_FILE + G.DATE, "pkl"), (t, t))
            n += 1
        L.tick(now=t + 30, games=self.gl, read=read, sleep=lambda s: None)
        return n

    def load(self, slate, t):
        import nba_dfs as N
        self.clock.t = t
        N._PROJ_CACHE.clear()
        return N.load_projections(slate)

    def __exit__(self, *a):
        import boardshare
        import nba_dfs as N
        import nba_dfs_live as L
        import nba_matchup as NM
        import nba_prelock as PL
        (boardshare._DIR, NM._PARAMS, L.N_WORLDS, boardshare.pc_status, L.board_date, N.time, PL.DB_PATH, PL._tip_of,
         PL._date_of, pcw) = self.saved
        if pcw is not None:
            os.environ["VIGIL_PC_WORKER"] = pcw
        PL._closed.clear()
        PL._seen.clear()
        N._PROJ_CACHE.clear()
        shutil.rmtree(self.dir, ignore_errors=True)


def _reader(listing, rows900, rows901=()):
    def read(t):
        def f(gids):
            if gids == ["900"]:
                return listing(list(rows900), "900", t)
            if gids == ["901"]:
                return listing(list(rows901), "901", t)
            return {}, {}
        return f
    return read


def _fig(r):
    return ((r.get("fp") or {}).get("mean"), (r.get("minutes") or {}).get("mean"))


def _scenario(ck):
    import boardshare
    import nba_dfs as N
    import nba_dfs_live as L
    import nba_prelock as PL
    import guards_auto_nba_projection as G
    from guards_auto_nba_dfs_live import _listing
    with _Env() as E:
        now = E.now
        st = {1000: G._st("out", "Out", "AAA", now - 60)}
        E.board(st)
        E.store(now)
        slate = E.slate()
        byname = {p["name"]: p for p in slate["players"]}
        capped, outed = byname[G._nm(1001)], byname[G._nm(1005)]
        aaa = [byname[G._nm(i)] for i in (1001, 1002, 1003, 1004, 1005)]
        bbb = [p for p in slate["players"] if p["team"] == "BBB"]
        L.set_override(dict(capped, start_ts=now + 7200), "minutes", minutes=14, now=now + 1900)
        L.set_override(dict(outed, start_ts=now + 7200), "out", now=now + 1900)
        read = _reader(_listing, [("AAA", G._nm(1000), "Out")])
        # ---- before any window: the watch recalculates (T-87 min), the stage does nothing -----------------------
        t1 = now + 2000
        E.watch(t1, read(t1))
        s_early = PL.stage(E.gl, now=t1 + 60)
        db_early = os.path.exists(PL.DB_PATH)
        pre = {r["name"]: _fig(r) for r in L.published(G.DATE)["out"]["players"]}
        # ---- game 900's window (from its tip - 30 min) ------------------------------------------------------------
        t2 = now + 5500
        s_in = PL.stage(E.gl, now=t2)
        s_again = PL.stage(E.gl, now=t2 + 60)
        fz_pre = PL.frozen(G.DATE)
        # an OLDER source offered again (the store, and a made-up older recalculation) never replaces the newer row
        PL._seen.clear()
        s_old = PL.stage(E.gl, now=t2 + 120, loader=lambda source, d: {
            "ts": t1 - 500, "sig": "old", "rows": [({"name": capped["name"], "team": "AAA", "fp": {"mean": 1.0},
                                                     "minutes": {"mean": 1.0}}, None)]})
        fz_old = PL.frozen(G.DATE)
        # ---- game 900 tips; a man of game 901 is read doubtful: the PC replays the whole night --------------------
        tb = now + 7500
        ch = [("BBB", G._nm(1013), "Doubtful")]
        read2 = _reader(_listing, [("AAA", G._nm(1000), "Out")], ch)
        n_played = E.watch(tb, read2(tb))
        post = {r["name"]: (_fig(r), "after_lock" in (r.get("flags") or []))
                for r in L.published(G.DATE)["out"]["players"]}
        PL.stage(E.gl, now=tb + 60)
        g_close = PL.games(G.DATE)
        fz_post = PL.frozen(G.DATE)
        J = E.load(slate, tb + 70)
        J_hit = N.load_projections(slate)                 # the cached projection: the freeze is laid on it too
        pj = N.live_overlay(slate, J, now=tb + 70)
        view = {r["pid"]: r for r in N.pool_view(slate, pj)}
        conf = {"confirmed": [p["id"] for p in slate["players"]], "q_max": 8}
        built = N.build(slate, pj, dict(conf, locks=[capped["id"]]), n=1, now=tb + 70)
        lu = (built.get("lineups") or [{}])[0]
        me = next((x for x in lu.get("lineup") or [] if x["name"] == capped["name"]), {})
        # late swap on that lineup, the file's tips set to the night's (the fixture file's own are 2024)
        slate2 = copy.deepcopy(slate)
        for p in slate2["players"]:
            p["start_ts"] = E.tips[L.espn_team(p["team"])]
        for g in slate2["games"].values():
            g["start_ts"] = E.tips[L.espn_team(g["home"])]
        ids = [x["id"] for x in lu.get("lineup") or []]
        sw = N.late_swap(slate2, pj, ids, conf, now=tb + 70) if ids else {"error": "no lineup built"}
        # ---- PL2: after the close --------------------------------------------------------------------------------
        PL._seen.clear()
        PL._closed.clear()                                 # a restarted process: the database must say it is closed
        for src in PL.SOURCES:
            os.utime(PL._source_path(src, G.DATE), (now + 7000, now + 7000))
        s_late = PL.stage(E.gl[:1], now=tb + 200, loader=lambda source, d: {
            "ts": now + 7100, "sig": "late", "rows": [({"name": capped["name"], "team": "AAA", "fp": {"mean": 99.0},
                                                        "minutes": {"mean": 40.0}}, None)]})
        fz_late = PL.frozen(G.DATE)
        con = sqlite3.connect(PL.DB_PATH)
        refused = []
        for sql in ("UPDATE pl_rows SET row = '{}' WHERE game = 'DDD@AAA'", "DELETE FROM pl_rows WHERE game = 'DDD@AAA'",
                    "UPDATE pl_games SET closed_ts = NULL WHERE game = 'DDD@AAA'", "DELETE FROM pl_games WHERE game = 'DDD@AAA'"):
            try:
                con.execute(sql)
                refused.append(False)
            except sqlite3.DatabaseError:
                refused.append(True)
        n_before = con.execute("SELECT COUNT(*) FROM pl_rows WHERE game = 'DDD@AAA'").fetchone()[0]
        con.execute("INSERT OR REPLACE INTO pl_rows (date, game, pkey, row) VALUES (?, 'DDD@AAA', 'new man|AAA', '{}')",
                    (G.DATE,))
        con.commit()
        n_after = con.execute("SELECT COUNT(*) FROM pl_rows WHERE game = 'DDD@AAA'").fetchone()[0]
        con.close()
        # ---- PL6: boardshare's sweep, two days on ----------------------------------------------------------------
        old = time.time() - 2 * 86400
        for f in os.listdir(boardshare._DIR):
            os.utime(os.path.join(boardshare._DIR, f), (old, old))
        os.utime(PL.DB_PATH, (old, old))
        boardshare.put("any_other_board", {"x": 1})
        swept = sorted(os.listdir(boardshare._DIR))
        fz_swept = PL.frozen(G.DATE)
        db_dir, boards_dir = os.path.dirname(PL.DB_PATH), boardshare._DIR
    k_cap, k_out = L.key_of(capped["name"], "AAA"), L.key_of(outed["name"], "AAA")
    fr = (fz_pre.get(k_cap) or {})
    row = fr.get("row") or {}
    moved = [p["name"] for p in aaa if post[p["name"]][0] != pre[p["name"]]]
    jc = J["players"].get(capped["pid"]) or {}
    same_rows = {k: v["row"] for k, v in fz_pre.items() if v["game"] == "DDD@AAA"} == \
                {k: v["row"] for k, v in fz_post.items() if v["game"] == "DDD@AAA"}
    live_901 = all((J["players"].get(p["pid"]) or {}).get("fp", {}).get("mean") == post[p["name"]][0][0]
                   and PL.FLAG_FROZEN not in (J["players"].get(p["pid"]) or {}).get("flags", [])
                   and (p["pid"] in (J.get("worlds") or {})) == (p["pid"] in J["players"]) for p in bbb)
    ck("PL1 the pre-lock rows survive a post-tip recalculation. Before: the watch recalculates at T-87 min with the "
       "owner's 14-minute limit and his OUT word; the stage keeps game 900's rows from its tip - 30 min (the newer "
       "source, the recalculation, with the limit it applied). Then game 900 tips, a man of game 901 is read doubtful "
       "and the PC replays the night: the FILE's rows for game 900 move (the limit and the OUT expired at the tip) and "
       "carry after_lock -- and the card serves the frozen rows instead: the limited man at 14 minutes with his "
       "pre-lock points, flagged frozen_at_lock with the staged and source times, never after_lock, without the "
       "other simulation's worlds; the man the owner ruled out stays unprojected (ruled out at lock); game 901, not "
       "started, is served live with its worlds; the optimizer's lineup holds the frozen mean; late swap keeps "
       "every started player locked and returns a legal lineup",
       n_played == 1 and len(moved) >= 4 and post[capped["name"]][1] and post[capped["name"]][0][1] > 40
       and pre[capped["name"]][1] <= 14.0 + 1e-9
       and fr.get("source") == "recalc" and abs(fr.get("source_ts") - t1) < 1e-6 and row.get("minutes_cap") == 14.0
       and _fig(row) == pre[capped["name"]] and fz_pre.get(k_out, {}).get("row", {}).get("fp") is None
       and same_rows and (g_close.get("DDD@AAA") or {}).get("closed_ts") and (g_close["DDD@AAA"]["n_rows"] or 0) >= 5
       and g_close.get("CCC@BBB") and g_close["CCC@BBB"]["closed_ts"] is None
       and _fig(jc) == pre[capped["name"]] and jc.get("flags", [None])[0] == PL.FLAG_FROZEN
       and "after_lock" not in jc.get("flags", []) and abs(jc["frozen"]["source_ts"] - t1) < 1e-6
       and jc["frozen"]["staged_ts"] == t2 and jc["frozen"]["minutes_cap"] == 14.0
       and capped["pid"] not in (J.get("worlds") or {})
       and _fig(J_hit["players"].get(capped["pid"]) or {}) == _fig(jc) and J_hit.get("prelock") == J.get("prelock")
       and outed["pid"] not in J["players"] and J["prelock"]["unprojected"].get(outed["pid"]) == PL.OUT_REASON
       and view[outed["pid"]]["no_projection_reason"] == PL.OUT_REASON and view[capped["pid"]]["frozen"]
       and view[capped["pid"]]["mean"] == pre[capped["name"]][0]
       and all(PL.FLAG_FROZEN in (J["players"].get(p["pid"]) or {"flags": [PL.FLAG_FROZEN]})["flags"] for p in aaa)
       and live_901 and me.get("mean") == round(pre[capped["name"]][0], 2)
       and not sw.get("error") and {x["name"] for x in sw.get("locked") or []}
       == {x["name"] for x in lu["lineup"] if E.tips[L.espn_team(x["team"])] <= tb + 70}
       and any(x["name"] == capped["name"] for x in sw.get("locked") or []),
       str((n_played, moved, pre[capped["name"]], post[capped["name"]], fr.get("source"), _fig(jc), jc.get("flags"),
            J.get("prelock", {}).get("unprojected"), live_901, me.get("mean"), sw.get("error"),
            [x["name"] for x in sw.get("locked") or []]))[:900])
    ck("PL2 write-once after the tip: a restarted process offered a newer pre-tip source for the closed game stages "
       "nothing and unpickles nothing (the database says the game is closed), and the database itself refuses -- an "
       "UPDATE or DELETE of a closed game's rows or of its closed mark aborts, an INSERT (OR REPLACE) is ignored",
       s_late == {"staged": 0, "closed": [], "loaded": []} and fz_late == fz_post and all(refused) and len(refused) == 4
       and n_before == n_after and n_before >= 5,
       str((s_late, fz_late == fz_post, refused, n_before, n_after)))
    ck("PL4 an older source never replaces a newer one: the store and an older recalculation offered again leave the "
       "newer recalculation's rows (source, time and figures) as they were",
       s_old["loaded"] and s_old["staged"] == 0 and fz_old == fz_pre,
       str((s_old, (fz_old.get(k_cap) or {}).get("row", {}).get("fp"))))
    ck("PL6 the store is outside boardshare's directory and survives its sweep: two days on, one unrelated "
       "boardshare.put deletes the night's simulation store and the frozen rows are all still read",
       "any_other_board.pkl" in swept and not any(f.endswith(".pkl") and f.startswith("nbadfs_2") for f in swept)
       and fz_swept == fz_late and len(fz_swept) >= 10 and os.path.abspath(db_dir) != os.path.abspath(boards_dir)
       and not os.path.abspath(db_dir).startswith(os.path.abspath(boards_dir) + os.sep),
       str((swept, len(fz_swept))))
    ck("PL7 the background stage is bounded: 87 minutes before the tip (no game inside its last 30 minutes) it reads no "
       "file and does not even create the database; in the window it unpickles each of the two files once, and a "
       "second pass on unchanged files unpickles nothing",
       s_early == {"staged": 0, "closed": [], "loaded": []} and not db_early
       and sorted(s_in["loaded"]) == [("2024-11-16", "recalc"), ("2024-11-16", "store")] and s_in["staged"] > 0
       and s_again["loaded"] == [] and s_again["staged"] == 0,
       str((s_early, db_early, s_in, s_again)))


def _source_time_checks(ck):
    """PL3 on a made-up night: files that only carry an arrival time, a loader that only carries a claimed time."""
    import boardshare
    import nba_prelock as PL
    saved = (boardshare._DIR, PL.DB_PATH)
    tmp = tempfile.mkdtemp(prefix="prelock_guard_")
    res = {}
    try:
        boardshare._DIR = os.path.join(tmp, "boards")
        os.makedirs(boardshare._DIR)
        T = 2000000000.0
        row = ({"name": "Some One", "team": "GS", "fp": {"mean": 30.0}, "minutes": {"mean": 30.0}}, None)
        for tag, mtime, claimed in (("claimed_after", T - 100, T + 5), ("arrived_after", T + 10, T - 50),
                                    ("last_minute", T - 10, T - 20)):
            PL.DB_PATH = os.path.join(tmp, tag + ".db")
            PL._closed.clear()
            PL._seen.clear()
            d = "2033-05-18"
            for src in PL.SOURCES:
                with open(PL._source_path(src, d), "wb") as fh:
                    fh.write(b"x")
                os.utime(PL._source_path(src, d), (mtime, mtime))
            g = [{"game_id": "7", "home": "GS", "away": "UTAH", "start_ts": T, "date": d}]
            out = PL.stage(g, now=T + 30, loader=lambda source, dd, c=claimed: {"ts": c, "sig": None, "rows": [row]})
            res[tag] = (out["staged"], len(out["loaded"]), out["closed"], sorted(PL.frozen(d)))
    finally:
        boardshare._DIR, PL.DB_PATH = saved
        PL._closed.clear()
        PL._seen.clear()
        shutil.rmtree(tmp, ignore_errors=True)
    closed = [("2033-05-18", "UTAH@GS")]
    ck("PL3 a projection made or arriving after the tip is never staged, at the first pass after the tip: a file that "
       "arrived before the tip but whose own time is after it stages nothing; a file that ARRIVED after the tip is "
       "not even unpickled, whatever time it claims; a recalculation that landed in the last minute before the tip "
       "(made and arrived before it, the pass came after) IS kept -- and each game is then closed",
       res.get("claimed_after") == (0, 2, closed, []) and res.get("arrived_after") == (0, 0, closed, [])
       and res.get("last_minute") == (1, 2, closed, ["some one|GS"]), str(res))


def _no_row_checks(ck):
    import boardshare
    import nba_dfs as N
    import nba_dfs_live as L
    import nba_dfs_proj as X
    import nba_prelock as PL
    import guards_auto_nba_projection as G
    from guards_auto_nba_dfs_live import _listing
    with _Env() as E:
        now = E.now
        E.board({1000: G._st("out", "Out", "AAA", now - 60)})
        E.store(now)
        slate = E.slate()
        aaa = [p for p in slate["players"] if p["team"] == "AAA" and p["name"] != G._nm(1000)
               and p["name"] != "Nobody Atall"]
        # the stage never ran (the server was down through the window); the store served was built before the tip
        J_kept = E.load(slate, now + 7300)
        # the store is rebuilt AFTER the tip, and the watch's recalculation for game 901 is made after it too
        tb = now + 7500
        E.store(tb - 60)
        read = _reader(_listing, [("AAA", G._nm(1000), "Out")], [("BBB", G._nm(1013), "Doubtful")])
        E.watch(tb, read(tb))
        PL.stage(E.gl, now=tb + 60)
        n_900 = sum(1 for v in PL.frozen(G.DATE).values() if v["game"] == "DDD@AAA")
        g_none = PL.games(G.DATE)
        J_none = E.load(slate, tb + 70)
        raw = {r["name"]: r for r in L.published(G.DATE)["out"]["players"]}
        view = {r["pid"]: r for r in N.pool_view(slate, N.live_overlay(slate, J_none, now=tb + 70))}
        built_ts = (boardshare.get(X.store_name(G.DATE), None)[0] or {}).get("built_ts")
    kept = all(PL.FLAG_KEPT in (J_kept["players"].get(p["pid"]) or {}).get("flags", []) for p in aaa)
    gone = all(p["pid"] not in J_none["players"] and p["pid"] not in (J_none.get("worlds") or {})
               and J_none["prelock"]["unprojected"].get(p["pid"]) == PL.NO_ROW_REASON
               and view[p["pid"]]["projected"] is False and view[p["pid"]]["no_projection_reason"] == PL.NO_ROW_REASON
               for p in aaa)
    ck("PL5 a started game with nothing kept. The stage never ran and the projection served was built BEFORE the tip: "
       "it stands, flagged pre_lock_not_frozen. Then the store is rebuilt and the night recalculated AFTER the tip: "
       "the game closes with no row, and its players -- whom the file projects, flagged after_lock -- are served "
       "UNPROJECTED with 'game started before any pre-lock projection was kept' (the card's row says so); the "
       "counts follow",
       kept and len(aaa) >= 4 and J_kept["prelock"]["kept"] and not J_kept["prelock"]["unprojected"]
       and n_900 == 0 and (g_none.get("DDD@AAA") or {}).get("closed_ts") and g_none["DDD@AAA"]["n_rows"] == 0
       and built_ts > now + 7200
       and all((raw[p["name"]].get("fp") or {}).get("mean") and "after_lock" in raw[p["name"]]["flags"] for p in aaa)
       and gone and J_none["counts"]["projected"] == len(J_none["players"]),
       str((kept, J_kept.get("prelock"), g_none, gone, J_none.get("prelock", {}).get("unprojected")))[:700])


def _off_checks(ck):
    import nba_prelock as PL
    saved = (PL.DB_PATH, os.environ.get("VIGIL_PRELOCK_DB"), os.environ.get("VIGIL_NO_BG"),
             os.environ.get("VIGIL_PC_WORKER"), os.environ.get("PREDLOG_DB"))
    try:
        PL.DB_PATH = None
        os.environ.pop("VIGIL_PRELOCK_DB", None)
        os.environ["VIGIL_NO_BG"] = "1"
        off_test = (PL._db_path(), PL.stage([{"home": "A", "away": "B", "start_ts": 1.0, "date": "d"}], now=5.0),
                    PL.apply_frozen({"players": [{"pid": 0, "start_ts": 1.0, "name": "x", "team": "A"}]}, {"players": {0: 1}}))
        os.environ.pop("VIGIL_NO_BG")
        os.environ["VIGIL_PC_WORKER"] = "1"
        off_pc = PL._db_path()
        os.environ.pop("VIGIL_PC_WORKER")
        os.environ["PREDLOG_DB"] = "/data/predlog.db"
        prod = PL._db_path()
    finally:
        PL.DB_PATH = saved[0]
        for k, v in zip(("VIGIL_PRELOCK_DB", "VIGIL_NO_BG", "VIGIL_PC_WORKER", "PREDLOG_DB"), saved[1:]):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    js = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    src = open(os.path.join(_ROOT, "nba_dfs.py"), encoding="utf-8").read()
    ck("PL8 the module is OFF where it must be -- a test process that names no path (the other guard files' 2024 "
       "fixture tips would read as started, and no database may land in the checkout) and the PC -- returning its "
       "input untouched; in production it sits beside predlog.db; nba_dfs lays it on after the cache on both "
       "returns; the card labels a frozen row and a started player's reason",
       off_test == (None, {}, {"players": {0: 1}}) and off_pc is None and prod == "/data/nba_prelock.db"
       and src.count("_prelock(slate, ") == 3 and "return _prelock(slate, hit[1], now)" in src
       and "frozen_at_lock:" in js and "p.no_projection_reason" in js and "Frozen at lock ${_ndMT(p.frozen.staged_ts)}" in js,
       str((off_test, off_pc, prod, src.count("_prelock(slate, "))))


def run(ck):
    for fn in (_scenario, _source_time_checks, _no_row_checks, _off_checks):
        try:
            fn(ck)
        except Exception as e:
            import traceback
            ck(f"PL {fn.__name__} (the checks raised)", False, f"{type(e).__name__}: {e} " + traceback.format_exc()[-1200:])


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
