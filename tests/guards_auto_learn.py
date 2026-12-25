"""Guards for the learning record (2026-12-02; dfs_learn.py, research/dfs_learn_build.py, static/dfslearn.js).
Runs in the suite's AUTO section; alone: python3 tests/guards_auto_learn.py

Each check names the failure it would catch: a frozen recommendation rewritten after lock (by UPDATE, DELETE or
INSERT OR REPLACE), a post-lock board taken as a pre-lock figure, a claim lost or re-read in the snapshot, a rank or
a tie or a split prize read wrong, a non-final or mismatched export graded, the owner's handle or entries reaching
a kit, a committed file or a workflow, his own entries counted as the public's copies, a record whose numbers are
not what its files say, the board's 6.4 expected copies not what production computes, a web route computing.
"""
import json
import math
import os
import pickle
import random
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")

LOCK_ISO = "2026-12-07T01:20:00.0000000Z"
P8 = [("Al Alpha", "AAA", 10000, 20.0), ("Bo Bravo", "BBB", 9000, 18.0), ("Cy Charlie", "AAA", 8000, 15.0),
      ("Di Delta", "BBB", 7000, 12.0), ("Ed Echo", "AAA", 6000, 10.0), ("Flo Fox", "BBB", 5000, 8.0),
      ("Gus Golf", "AAA", 4000, 6.0), ("Hal Hotel", "BBB", 3000, 4.0)]


def _row(cpt, flex, i=0):
    by = {n: (t, s, p) for n, t, s, p in P8}
    lu = [{"slot": "CPT", "name": cpt, "team": by[cpt][0], "salary": int(by[cpt][1] * 1.5), "proj": by[cpt][2] * 1.5,
           "own": 10.0 + i}]
    lu += [{"slot": "FLEX", "name": n, "team": by[n][0], "salary": by[n][1], "proj": by[n][2], "own": 30.0} for n in flex]
    return {"captain": cpt, "flex": list(flex), "lineup": lu, "proj": 70.0 - i, "salary": 50000, "cash_pct": 40.0 - i,
            "money_pct": 40.0 - i, "top1_pct": 3.0, "win_pct": 0.01, "win_any_pct": 0.02, "ev": 30.0 + i,
            "ev_notie": 40.0, "roi_pct": 20.0, "expected_copies": 5.5 + i, "opt_pct": 0.1,
            "rare": {"top01": {"of_worlds": 60000, "worlds_worth": 120.0}, "win": {"of_worlds": 60000, "pct": 0.01}}}


def _board(cid=555, built_ts=None, lock=None, contest_id=None):
    a = _row("Al Alpha", ["Bo Bravo", "Cy Charlie", "Di Delta", "Ed Echo", "Flo Fox"], 0)
    b = _row("Bo Bravo", ["Al Alpha", "Cy Charlie", "Di Delta", "Ed Echo", "Gus Golf"], 1)
    c = _row("Cy Charlie", ["Al Alpha", "Bo Bravo", "Di Delta", "Ed Echo", "Hal Hotel"], 2)
    return {"kind": "showdown", "sport": "nfl", "draft_group_id": 9, "built_ts": built_ts or (lock - 1800),
            "version": 3, "engine": 7, "model": "engine", "sims": 60000, "worlds": 60000,
            "simulator": {"version": 2, "model": "engine", "deep_weight": 0.3},
            "field_model": {"kind": "softmax over projected points", "beta": 0.44, "top_share_pct": 0.2,
                            "chalk": dict(a, rank_by="chalk")},
            "field_duplication": {"model_pair_collision": 1e-4}, "requested_by": {"by": "Schedule"},
            "money_places": 200,
            "contest": {"id": contest_id or cid, "name": "Test Showdown", "entry_fee": 25.0, "max_entries": 1000,
                        "places_paid": 200, "prize_pool": 20000.0, "first_prize": 5000.0, "starts": LOCK_ISO},
            "players": [{"name": n, "team": t, "salary": s, "cpt_salary": int(s * 1.5), "proj": p} for n, t, s, p in P8],
            "top_money": [a, b, c], "top_top1": [b, a], "top_win": [c], "top_ev": [c, b],
            "portfolio": {"5": {"entries": [a, b]}, "20": {"entries": [a, b, c]}}}


def _summary(cid=555, entries=8):
    return {"contest_id": cid, "kind": "showdown", "entries": entries, "with_lineup": entries, "sha256": "x",
            "contest": {"name": "Test Showdown", "starts": LOCK_ISO, "draft_group_id": 9, "places_paid": 200,
                        "entry_fee": 25.0},
            "points": {"first": 99.0, "cash_line": 50.0, "top_1pct": 99.0, "top_0_1pct": 99.0, "median": 40.0},
            "rank_points": [[1, 99.0], [2, 80.0], [5, 50.0], [8, 10.0]],
            "ownership": [{"name": n, "fpts": p} for n, p in (("Al Alpha", 20.0), ("Bo Bravo", 10.0))],
            "duplicates": {"most_copied": [{"lineup": ["Al Alpha", "Bo Bravo", "Cy Charlie", "Di Delta", "Ed Echo",
                                                       "Flo Fox"], "copies": 3}]}}


PTS = {"Al Alpha": 20.0, "Bo Bravo": 10.0, "Cy Charlie": 5.5, "Di Delta": 3.0, "Ed Echo": 8.0, "Flo Fox": 1.0,
       "Gus Golf": 0.0, "Hal Hotel": 2.24}
HEAD = "Rank,EntryId,EntryName,TimeRemaining,Points,Lineup,,Player,Roster Position,%Drafted,FPTS\n"


def kit_for_seen():
    """A minimal exact kit for the seen-flag checks (points of the eight players, one entry each score)."""
    import dfs_learn as L
    return {"points": {L._norm(k): v for k, v in PTS.items()}, "score_hist": [[9900, 1], [100, 7]], "exact": True,
            "payouts": None, "entries": 8, "copies": {}, "sha256": "k"}


def _export(time_left="0", owner="zz_owner_test"):
    """A synthetic showdown export of 8 entries: the owner has two (one the board's lineup a), every handle fake."""
    L = {"a": "CPT Al Alpha FLEX Bo Bravo FLEX Cy Charlie FLEX Di Delta FLEX Ed Echo FLEX Flo Fox",
         "b": "CPT Bo Bravo FLEX Al Alpha FLEX Cy Charlie FLEX Di Delta FLEX Ed Echo FLEX Gus Golf",
         "x": "CPT Hal Hotel FLEX Al Alpha FLEX Bo Bravo FLEX Cy Charlie FLEX Di Delta FLEX Ed Echo"}
    pa = round(20.0 * 1.5 + 10 + 5.5 + 3 + 8 + 1, 2)          # 57.5
    pb = round(10.0 * 1.5 + 20 + 5.5 + 3 + 8 + 0, 2)          # 51.5
    px = round(2.24 * 1.5 + 20 + 10 + 5.5 + 3 + 8, 2)         # 49.86
    ents = [(1, "top_dog (1/2)", 99.0, ""), (2, owner + " (1/2)", pa, L["a"]), (2, "other_a (1/3)", pa, L["a"]),
            (2, "other_b", pa, L["a"]), (5, owner + " (2/2)", pb, L["b"]), (6, "other_c", px, L["x"]),
            (7, "other_d", px, L["x"]), (8, "late_e", 10.0, "")]
    table = [(n, "FLEX", "50%", p) for n, p in PTS.items()]
    lines = []
    for i, (rk, user, pts, lu) in enumerate(ents):
        pl = table[i] if i < len(table) else ("", "", "", "")
        lines.append(f"{rk},{1000 + i},{user},{time_left},{pts},{lu},,{pl[0]},{pl[1]},{pl[2]},{pl[3]}")
    return HEAD + "\n".join(lines) + "\n"


PAY = [{"from": 1, "to": 1, "prize": 5000.0}, {"from": 2, "to": 3, "prize": 300.0}, {"from": 4, "to": 200, "prize": 40.0}]


class _Env:
    """A temporary SQLite store, deep store and committed folder, restored on exit."""

    def __enter__(self):
        import deep_cache
        import dfs_learn
        import store
        self.tmp = tempfile.mkdtemp()
        self.saved = (store.DB_PATH, deep_cache.CACHE_DIR, dfs_learn.COMMITTED_DIR)
        store.DB_PATH = os.path.join(self.tmp, "t.db")
        deep_cache.CACHE_DIR = os.path.join(self.tmp, "deep")
        os.makedirs(deep_cache.CACHE_DIR)
        dfs_learn.COMMITTED_DIR = os.path.join(self.tmp, "committed")
        dfs_learn._seen.clear()
        dfs_learn._done.clear()
        return self

    def __exit__(self, *a):
        import deep_cache
        import dfs_learn
        import store
        store.DB_PATH, deep_cache.CACHE_DIR, dfs_learn.COMMITTED_DIR = self.saved
        return False


def _ldb():
    import dfs_learn
    return sqlite3.connect(dfs_learn.db_path())


def _seen_snap(snap, before=True):
    out = json.loads(json.dumps(snap))
    out["server_seen"] = {"ts": 0, "before_lock": before, "how": "test"}
    return out


def run(ck):
    import dfs_learn as L
    import nfl_dfs
    lock = nfl_dfs.iso_ts(LOCK_ISO)

    # ---- LN1: the snapshot holds every recommendation as it was claimed ----------------------------------------
    b = _board(lock=lock)
    s, why = L.snapshot_from_board(b, 555, "board", "lock", lock)
    ka = L.lineup_key([("CPT", "Al Alpha")] + [("FLEX", n) for n in ("Bo Bravo", "Cy Charlie", "Di Delta", "Ed Echo",
                                                                      "Flo Fox")], "showdown")
    ca = s["lineups"][ka]["claims"]
    late, why_late = L.snapshot_from_board(_board(lock=lock, built_ts=lock + 115), 555, "board", "lock", lock)
    other, why_other = L.snapshot_from_board(_board(lock=lock, contest_id=556), 555, "board", "lock", lock)
    s2, _w = L.snapshot_from_board(json.loads(json.dumps(b)), 555, "board", "lock", lock)
    ck("LN1 a snapshot freezes every list, every portfolio size and the chalk, each distinct lineup once with what "
       "the board claimed for it (projection, cash, top 1%, top 0.1% from the showdown's rare worlds' worth, win, "
       "first-or-share, EV, expected copies, each player's field ownership), the build time, minutes before lock and "
       "the model versions; its sha256 is stable; a board built AFTER lock or for another contest is refused",
       s and not why and set(s["lists"]) == {"top_money", "top_top1", "top_win", "top_ev", "portfolio_5",
                                             "portfolio_20", "chalk"}
       and len(s["lineups"]) == 3 and s["lists"]["top_top1"] == [s["lists"]["top_money"][1], ka]
       and ca["cash_pct"] == 40.0 and ca["top1_pct"] == 3.0 and ca["top01_pct"] == 0.2 and ca["win_pct"] == 0.01
       and ca["win_any_pct"] == 0.02 and ca["ev"] == 30.0 and ca["expected_copies"] == 5.5 and ca["proj"] == 70.0
       and "rare" in ca["top01_from"] and s["lineups"][ka]["lineup"][0][:2] == ["CPT", "Al Alpha"]
       and s["lineups"][ka]["lineup"][0][5] == 10.0 and s["built_ts"] == lock - 1800 and s["mins_before_lock"] == 30.0
       and s["model"]["engine"] == 7 and s["model"]["simulator_version"] == 2 and s["model"]["field_model"]["beta"] == 0.44
       and s["money_places"] == 200 and s["contest"]["max_entries"] == 1000
       and late is None and "after lock" in why_late and other is None and "did not price" in why_other
       and s2["sha256"] == s["sha256"] and len(s["sha256"]) == 64, f"{why} {why_late} {why_other}")

    # ---- LN2: write-once in the database itself -----------------------------------------------------------------
    import store
    with _Env():
        r1 = L.freeze(s, now=lock + 60)
        r2 = L.freeze(s, now=lock + 120)
        changed = json.loads(json.dumps(s))
        changed["lineups"][ka]["claims"]["cash_pct"] = 99.0
        changed["sha256"] = "f" * 64
        r3 = L.freeze(changed, now=lock + 180)
        errs = []
        for sql, args in (("UPDATE dfs_snapshots SET payload='{}' WHERE contest_id=?", (555,)),
                          ("DELETE FROM dfs_snapshots WHERE contest_id=?", (555,)),
                          ("UPDATE dfs_snapshots SET frozen_ts=0", ())):
            try:
                with _ldb() as c:
                    c.execute(sql, args)
            except sqlite3.DatabaseError as e:
                errs.append("write-once" in str(e))
        with _ldb() as c:
            c.execute("INSERT OR REPLACE INTO dfs_snapshots (contest_id, source, sha256, payload) VALUES (555, 'board', "
                      "'0', '{}')")
            c.execute("INSERT INTO dfs_snapshots (contest_id, source, sha256, payload) VALUES (555, 'board', '0', '{}')")
            n_rows = c.execute("SELECT COUNT(*) FROM dfs_snapshots").fetchone()[0]
        got, fts = L.frozen(555, "board")
    ck("LN2 a frozen snapshot can never be rewritten: the same content again is 'exists', a different snapshot for "
       "the same contest is 'differs' and dropped (the first stands, cash 40% not 99%), and the DATABASE refuses an "
       "UPDATE or DELETE (trigger abort) and silently drops a second INSERT -- INSERT OR REPLACE included, whose "
       "implicit delete fires no delete trigger",
       r1 == "frozen" and r2 == "exists" and r3 == "differs" and errs == [True, True, True] and n_rows == 1
       and got["sha256"] == s["sha256"] and got["lineups"][ka]["claims"]["cash_pct"] == 40.0 and fts == lock + 60,
       f"{r1} {r2} {r3} {errs} {n_rows}")

    # ---- LN3: captured at lock; a post-lock rebuild never replaces the pre-lock board ----------------------------
    with _Env() as env:
        bdir = os.path.join(env.tmp, "boards")
        os.makedirs(bdir)

        def put(name, payload):
            with open(os.path.join(bdir, name + ".pkl"), "wb") as fh:
                pickle.dump(payload, fh)

        def get(name, _age):
            try:
                with open(os.path.join(bdir, name + ".pkl"), "rb") as fh:
                    return pickle.load(fh), 0
            except OSError:
                return None, None
        import dfslog
        dfslog._ensure()
        with store._conn() as c:
            for ts, obj in ((lock - 3600, "projection"), (lock + 300, "ceiling")):
                c.execute("INSERT INTO dfs_builds (ts, sport, draft_group_id, objective, players, total_proj, floor, "
                          "median, ceiling, key, backtest) VALUES (?,?,?,?,?,?,?,?,?,?,0)",
                          (ts, "nfl", 9, obj, json.dumps([{"name": "Al Alpha", "captain": True}] +
                                                         [{"name": n} for n in ("Bo Bravo", "Cy Charlie", "Di Delta",
                                                                                "Ed Echo", "Flo Fox")]),
                           70.0, 40.0, 60.0, 90.0, f"k{ts}"))
        put("sd_tourney_nfl_9", _board(lock=lock, built_ts=lock - 1800))
        put("cl_tourney_nfl_9_other", {"kind": "classic"})          # not a board name: never read
        a1 = L.capture(now=lock - 900, boards_dir=bdir, get=get)
        a1b = L.capture(now=lock - 600, boards_dir=bdir, get=get)   # same build: not staged again
        pre_frozen = L.frozen(555, "board")[0]
        put("sd_tourney_nfl_9", _board(lock=lock, built_ts=lock + 600))   # rebuilt after lock
        a2 = L.capture(now=lock + 900, boards_dir=bdir, get=get)
        fz, _f = L.frozen(555, "board")
        sh, _f2 = L.frozen(555, "sheet")
        a3 = L.capture(now=lock + 2700, boards_dir=bdir, get=get)
        put("sd_tourney_nfl_9_pick", _board(lock=lock, built_ts=lock + 60))   # a picked board built after lock, never staged
        a4 = L.capture(now=lock + 3000, boards_dir=bdir, get=get)
        pk, _f3 = L.frozen(555, "board_pick")
    ck("LN3 the server stages each board before lock (once per build) and freezes at the first pass after lock; a "
       "board rebuilt AFTER lock never becomes the pre-lock figure -- the staged pre-lock build is frozen instead, "
       "and a post-lock board with nothing staged is not frozen at all; the lineup sheet's builds are frozen beside "
       "it, only those logged before lock; a frozen draft group is not read again",
       a1 == {"staged": 1, "frozen": 0} and a1b == {"staged": 0, "frozen": 0} and pre_frozen is None
       and a2 == {"staged": 0, "frozen": 2} and fz and fz["built_ts"] == lock - 1800 and "staged before lock" in fz["capture"]
       and fz["server_seen"]["before_lock"] is True and "staged" in fz["server_seen"]["how"]
       and sh["server_seen"]["before_lock"] is True
       and sh and list(sh["lists"]) == ["sheet:projection"] and sh["lineups"][ka]["claims"]["ceiling"] == 90.0
       and a3 == {"staged": 0, "frozen": 0} and a4 == {"staged": 0, "frozen": 0} and pk is None,
       f"{a1} {a1b} {a2} {a3} {a4} {fz and fz.get('capture')}")

    # ---- LN3b: the server's clock decides "before lock"; every contest of a draft group is frozen on its own ------
    import errlog
    with _Env() as env:
        bdir = os.path.join(env.tmp, "boards")
        os.makedirs(bdir)

        def put2(name, payload, age=0):
            path = os.path.join(bdir, name + ".pkl")
            with open(path, "wb") as fh:
                pickle.dump(payload, fh)
            if age:
                os.utime(path, (time.time() - age, time.time() - age))
            return open(path, "rb").read()

        def get2(name, _age):
            try:
                with open(os.path.join(bdir, name + ".pkl"), "rb") as fh:
                    return pickle.load(fh), 0
            except OSError:
                return None, None
        # B: the PC stamped it 30 min before lock, but the server first sees it after lock (no upload log, never staged)
        put2("sd_tourney_nfl_10", dict(_board(cid=701, lock=lock, built_ts=lock - 1800), draft_group_id=10))
        # C: the same, but its exact bytes arrived through the upload 5 min before lock (the server's clock)
        raw_c = put2("sd_tourney_nfl_11", dict(_board(cid=702, lock=lock, built_ts=lock - 1800), draft_group_id=11))
        arrived = L.note_arrival("sd_tourney_nfl_11.pkl", raw_c, now=lock - 300)
        ignored = L.note_arrival("not_a_board.pkl", raw_c, now=lock - 300)
        # D: one draft group, two contests; the second one's freeze fails once
        node_a, node_b = _board(cid=801, lock=lock), _board(cid=802, lock=lock)
        put2("cl_tourney_nfl_12", {"kind": "classic", "sport": "nfl", "draft_group_id": 12, "built_ts": lock - 1800,
                                   "version": 3, "results": {"801": node_a, "802": node_b}})
        # E: an old board this server never staged or froze
        put2("sd_tourney_nfl_13", dict(_board(cid=901, lock=lock - 4 * 86400, built_ts=lock - 4 * 86400 - 600),
                                       draft_group_id=13), age=3 * 86400)
        real_snap, calls, noted = L.snapshot_from_board, [], []
        real_note = errlog.note

        def flaky(board, cid, *a, **k):
            if str(cid) == "802" and not calls:
                calls.append(cid)
                raise RuntimeError("one bad pass")
            return real_snap(board, cid, *a, **k)
        try:
            L.snapshot_from_board = flaky
            errlog.note = lambda code, *a, **k: noted.append(code)
            b1 = L.capture(now=lock + 600, boards_dir=bdir, get=get2)
            L.snapshot_from_board = real_snap
            got_801 = L.frozen(801, "board")[0] is not None
            pre_802 = L.frozen(802, "board")[0] is None
            b2 = L.capture(now=lock + 1200, boards_dir=bdir, get=get2)
            L._done.clear()
            L._seen.clear()
            b3 = L.capture(now=lock + 1500, boards_dir=bdir, get=get2)
        finally:
            L.snapshot_from_board = real_snap
            errlog.note = real_note
        sb, sc = L.frozen(701, "board")[0], L.frozen(702, "board")[0]
        f802, f901 = L.frozen(802, "board")[0], L.frozen(901, "board")[0]
        with _ldb() as c:
            seen_col = dict(c.execute("SELECT contest_id, seen FROM dfs_snapshots").fetchall())
            notes = [r[0] for r in c.execute("SELECT key FROM dfs_learn_notes")]
        rb = L.rows_from(sb, L.grade(sb, kit_for_seen(), _summary(701)))
        rc = L.rows_from(sc, L.grade(sc, kit_for_seen(), _summary(702)))
    ck("LN3b \"before lock\" is the SERVER's clock, never the PC's alone: a board the PC stamped 30 min before lock but "
       "the server first saw after lock is frozen labelled 'not seen by the server before lock' and never pooled; the "
       "same board whose exact bytes arrived through the upload 5 min before lock is seen (only tournament boards are "
       "logged); a draft group's second contest whose freeze failed once is frozen on the next pass (per contest, "
       "never skipped because a sibling froze); an old board this server never staged is ledgered ONCE (LEARN-unseen)",
       sb and sb["server_seen"]["before_lock"] is False and "not seen by the server before lock" in sb["capture"]
       and sc and sc["server_seen"]["before_lock"] is True and "upload arrived" in sc["server_seen"]["how"]
       and sc["server_seen"]["ts"] == lock - 300 and arrived is True and ignored is False
       and seen_col.get(701) == 0 and seen_col.get(702) == 1
       and not any(r["seen"] for r in rb) and all(r["seen"] for r in rc) and any(r["in_pool"] for r in rb)
       and got_801 and pre_802 and f802 is not None and b2["frozen"] >= 1
       and [str(x) for x in calls] == ["802"] and "LEARN-capture" in noted
       and noted.count("LEARN-unseen") == 1 and sum(1 for k in notes if k.startswith("old:")) == 1
       and f901 is None and b3 == {"staged": 0, "frozen": 0},
       f"{b1} {b2} {b3} {seen_col} {noted} {notes}")

    # ---- LN4: exact grading off the score histogram ------------------------------------------------------------
    text = _export()
    summ = _summary()
    kit, mine = L.kit_from_export(text, summ, {"payouts": PAY, "entry_fee": 25.0, "places_paid": 200,
                                               "max_entries": 1000}, L.want_keys([_board(lock=lock)], 555),
                                  username="ZZ_Owner_Test")
    g = L.grade(s, kit, summ)
    kb = L.lineup_key([("CPT", "Bo Bravo")] + [("FLEX", n) for n in ("Al Alpha", "Cy Charlie", "Di Delta", "Ed Echo",
                                                                      "Gus Golf")], "showdown")
    kc = [k for k in s["lineups"] if k not in (ka, kb)][0]
    ga, gb, gc = g["lineups"][ka], g["lineups"][kb], g["lineups"][kc]
    f = L._Field(kit["score_hist"])
    small = {"lineups": {"x": {"lineup": [["CPT", "Al Alpha"], ["FLEX", "Nobody"]], "claims": {}}},
             "lists": {"top_money": ["x"]}, "kind": "showdown", "contest": {"max_entries": 1000, "places_paid": 2},
             "sha256": "s", "contest_id": 1, "source": "board"}
    gs = L.grade(small, kit, summ)
    ck("LN4 grading is exact on the export's score histogram: a lineup's real points with its captain at 1.5x, its "
       "rank as entries strictly above plus one, its tie group, its paper payout with our entry added and the tied "
       "positions' prizes SPLIT ((300+300+40+40)/4 for a three-way tie at 2nd), a score level with the cash line "
       "cashed, top 1% by the board's own int(1% x maximum entries) (rank 2 of 1,000 is inside 10; the top 0.1% "
       "is rank 1 alone), first place shared vs outright, the exact real "
       "copies; a lineup with a player of unknown points is not scored (never 0) and never pooled",
       ga["points"] == 57.5 and ga["rank"] == 2 and ga["level"] == 3 and ga["payout"] == round((300 + 300 + 40 + 40) / 4, 4)
       and ga["hit"] == {"cash": True, "money": True, "top1": True, "top01": False, "win_any": False, "win": False}
       and ga["copies"] == 3 and ga["copies_src"] == "export"
       and gb["points"] == 51.5 and gb["rank"] == 5 and gb["level"] == 1 and gb["payout"] == 40.0 and gb["copies"] == 1
       and gc["copies"] == 0 and f.at(L._h(99.0)) == (0, 1) and f.at(L._h(120.0)) == (0, 0) and f.at(L._h(0.5)) == (8, 0)
       and g["lines"]["top1_rank"] == 10 and g["lines"]["top01_rank"] == 1
       and gs["lineups"]["x"]["points"] is None and gs["lineups"]["x"]["unknown"] == ["Nobody"]
       and gs["lists"]["top_money"]["scored"] == 0
       and not any(r["in_pool"] for r in L.rows_from(small, gs))
       and g["lists"]["top_money"]["fees"] == 75.0 and g["lists"]["portfolio_5"]["cashed"] == 2,
       json.dumps({k: g["lineups"][k] for k in (ka, kb)})[:400])
    at5 = L.grade(dict(s, contest=dict(s["contest"], places_paid=5)), kit, summ)["lineups"][kb]["hit"]["cash"]
    at4 = L.grade(dict(s, contest=dict(s["contest"], places_paid=4)), kit, summ)["lineups"][kb]["hit"]["cash"]
    one = {"lineups": {k: {"lineup": [["FLEX", k]], "claims": {}} for k in ("Edge Even", "Edge Under", "Edge Top")},
           "lists": {"x": ["Edge Even", "Edge Under", "Edge Top"]}, "kind": "showdown", "sha256": "s",
           "contest": {"max_entries": 8, "places_paid": 5}, "contest_id": 555, "source": "board"}
    sk = L.summary_kit(summ, {"payouts": PAY}, {"Edge Even": 50.0, "Edge Under": 49.99, "Edge Top": 99.0}, "test")
    gsk = L.grade(one, sk, summ)["lineups"]
    ck("LN4c the cash line both ways: exactly at the places paid (rank 5 of 5 paid) cashes, one place past does not; "
       "graded off the SUMMARY (no export at hand), a score level with its cash line cashes and a hundredth under "
       "does not, a score level with the winning score is first place shared and not outright, and every such row "
       "says it is the summary tier",
       at5 is True and at4 is False and gsk["Edge Even"]["hit"]["cash"] is True and gsk["Edge Under"]["hit"]["cash"] is False
       and gsk["Edge Top"]["hit"]["win_any"] is True and gsk["Edge Top"]["hit"]["win"] is False
       and gsk["Edge Even"]["tier"] == "summary" and "cash and first place exact" in gsk["Edge Even"]["approx"]
       and sk["exact"] is False and sk["score_hist"] is None,
       f"{at5} {at4} {json.dumps(gsk)[:300]}")
    top = dict(s, lineups={"t": {"lineup": [["CPT", "Al Alpha"]] + [["FLEX", n] for n in ("Bo Bravo", "Cy Charlie",
                                                                                         "Di Delta", "Ed Echo", "Hal Hotel")],
                                 "claims": {}}}, lists={"x": ["t"]})
    gt = L.grade(top, kit, summ)["lineups"]["t"]
    level = L.grade(top, dict(kit, score_hist=[[L._h(58.74), 1], [L._h(10.0), 5]]), summ)["lineups"]["t"]
    alone = L.grade(top, dict(kit, score_hist=[[L._h(10.0), 5]]), summ)["lineups"]["t"]
    ck("LN4b at the very top: a score level with the real winner is first place SHARED (win_any, not win) and is "
       "paid the first two places' prizes split; a score no entry reached is outright first and paid first place; "
       "one entry above is rank 2",
       gt["points"] == 58.74 and gt["rank"] == 2 and gt["level"] == 0 and gt["hit"]["win_any"] is False
       and level["hit"]["win_any"] is True and level["hit"]["win"] is False and level["payout"] == (5000 + 300) / 2
       and alone["hit"]["win"] is True and alone["rank"] == 1 and alone["payout"] == 5000.0, f"{gt} {level} {alone}")

    # ---- LN5: the export is read for grading, and the owner's entries only for him --------------------------------
    blob = json.dumps(kit)
    refusals = []
    for bad, sm in ((_export(time_left="12"), summ), (text, _summary(entries=9)),
                    (text.replace(",Al Alpha,FLEX,50%,20.0", ",Al Alpha,FLEX,50%,21.0"), summ)):
        try:
            L.kit_from_export(bad, sm, {}, ())
            refusals.append(False)
        except ValueError as e:
            refusals.append(str(e)[:20])
    _k2, mine_none = L.kit_from_export(text, summ, {}, ())
    kit_a, mine_a = L.kit_from_export(text, summ, {}, {ka}, username="zz_owner_test")
    m = L.mine_from(kit, mine, 25.0)
    mblob = json.dumps(m)
    ck("LN5 a kit holds no entrant: every handle in the export (the owner's included) is absent from it, and the "
       "owner's entries come back only for the username asked (case-insensitive), never another's and never the "
       "username itself; a kit never holds a lineup of his the boards did not print (its copies go on his row only); "
       "with no username nothing of his is read; a non-final export (time remaining), one whose "
       "row count or listed points differ from the summary's are all refused; his entries are placed exactly -- "
       "rank, tie group, DraftKings' split prize -- and his fees and winnings summed",
       not any(h in blob for h in ("zz_owner", "other_a", "other_b", "top_dog", "late_e", "EntryName", "(1/2)"))
       and kit["entries"] == 8 and kit["exact"] and kit["points"]["al alpha"] == 20.0 and len(kit["score_hist"]) == 5
       and len(mine) == 2 and mine_none == [] and all(r is not False for r in refusals)
       and set(kit_a["copies"]) == {ka} and sorted(x["copies"] for x in mine_a) == [1, 3]
       and "zz_owner" not in mblob and "Owner_Test" not in mblob
       and m["n"] == 2 and m["fees"] == 50.0 and m["entries"][0]["rank"] == 2 and m["entries"][0]["tied_with"] == 2
       and m["entries"][0]["payout"] == round((300 + 300 + 40) / 3, 4) and m["entries"][1]["payout"] == 40.0
       and m["won"] == round(round((300 + 300 + 40) / 3, 4) + 40.0, 2) and m["entries"][0]["copies"] == 3,
       f"{refusals} {m.get('won')} {[e.get('payout') for e in m['entries']]}")

    # ---- LN6: the PC's pass ----------------------------------------------------------------------------------------
    import deep_cache
    import dk_standings
    with _Env() as env:
        drop = os.path.join(env.tmp, "drop")
        os.makedirs(drop)
        with open(os.path.join(drop, "contest-standings-555.csv"), "w") as fh:
            fh.write(text)
        saved_sum = dk_standings.summary
        try:
            dk_standings.summary = lambda cid: ((summ, 1) if int(cid) == 555 else (None, 0))
            kw = dict(detail_fn=lambda cid: {"payouts": PAY, "entry_fee": 25.0, "places_paid": 200, "max_entries": 1000},
                      board_fn=lambda kind, dg, pick: None if pick else _board(lock=lock), log=lambda *_a: None)
            w1 = L.tick_pc(drop, username=None, **kw)
            k1, _t = deep_cache.load(L.KIT_KEY.format(cid=555))
            m1, _t = deep_cache.load(L.MINE_KEY)
            w2 = L.tick_pc(drop, username=None, **kw)
            w3 = L.tick_pc(drop, username="zz_owner_test", **kw)
            m3, _t = deep_cache.load(L.MINE_KEY)
            w4 = L.tick_pc(drop, username="zz_owner_test", **kw)
        finally:
            dk_standings.summary = saved_sum
        dblob = " ".join(open(os.path.join(deep_cache.CACHE_DIR, f), "rb").read().decode("latin-1")
                         for f in os.listdir(deep_cache.CACHE_DIR) if f.startswith("dfs_kit"))
    ck("LN6 the PC makes a contest's kit once from the export in the drop folder (the board's lineups' copies "
       "counted); with no dk_username nothing of the owner's is stored; once one is configured his entries of an "
       "already-kitted contest are read once into the private record; a pass with nothing new writes nothing; no "
       "handle in any kit file",
       w1 == [555] and k1 and k1["copies"].get(ka) == 3 and m1 is None and w2 == [] and w3 == [555]
       and m3 and m3["contests"]["555"]["n"] == 2 and w4 == [] and "zz_owner" not in dblob and "other_a" not in dblob,
       f"{w1} {w2} {w3} {w4}")

    # ---- LN7: the server grades, pools and shows the owner's view --------------------------------------------------
    with _Env():
        L.freeze(_seen_snap(s), now=lock + 60)
        deep_cache.save(L.KIT_KEY.format(cid=555), kit)
        saved_sum = dk_standings.summary
        try:
            dk_standings.summary = lambda cid: ((summ, 1) if int(cid) == 555 else (None, 0))
            n1 = L.grade_due()
            n1b = L.grade_due()
            with _ldb() as c:
                inc = c.execute("SELECT real_copies, copies_incl_ours FROM dfs_learn_rows WHERE key=?", (ka,)).fetchone()
            deep_cache.save(L.MINE_KEY, {"contests": {"555": dict(L.mine_from(kit, mine, 25.0), name="Test Showdown",
                                                                  starts=LOCK_ISO, kind="showdown")}})
            n2 = L.grade_due()                     # his entries arrived: regraded once, his copies taken out
            with _ldb() as c:
                exc = c.execute("SELECT real_copies, copies_incl_ours FROM dfs_learn_rows WHERE key=?", (ka,)).fetchone()
                pooled = c.execute("SELECT COUNT(*) FROM dfs_learn_rows WHERE in_pool=1").fetchone()[0]
            rec = L.rebuild_record()
            got_rec, _ts = L.load_record()
            view = L.rebuild_mine_view()
            got_view, _ts2 = L.load_mine()
        finally:
            dk_standings.summary = saved_sum
    va = [e for c in view["contests"] for e in c["entries"] if e["key"] == ka][0]
    ck("LN7 the server grades a frozen snapshot once its kit arrives (once; again only when the kit or the owner's "
       "entries change), takes his own entries out of the public's real copies (3 -> 2 for the lineup he played), "
       "pools the automatic board's lineups into the record the route reads, and builds his REAL view with the "
       "board's claim beside the lineup it printed (5.5 copies expected) and real fees and winnings apart",
       n1 == 1 and n1b == 0 and n2 == 1 and tuple(inc) == (3, 1) and tuple(exc) == (2, 0) and pooled == 3
       and rec["contests"] == 1 and got_rec["claims"]["cash"]["rows"] == 3 and got_rec["contest_cards"]
       and view["entries"] == 2 and view["fees"] == 50.0 and va["board"]["expected_copies"] == 5.5
       and va["board"]["source"] == "board" and got_view["won"] == view["won"],
       f"{n1} {n1b} {n2} {inc} {exc} {pooled}")

    # ---- LN7b: a pass that finds nothing writes nothing; the route then serves the committed record -------------
    import boardshare
    with _Env() as env:
        saved_dir = boardshare._DIR
        try:
            boardshare._DIR = os.path.join(env.tmp, "no-boards")
            os.makedirs(boardshare._DIR)
            t0 = L.tick(now=lock + 600)
            wrote = deep_cache.age(L.RECORD_KEY)
            L.COMMITTED_DIR = os.path.join(ROOT, "research", "data", "dfs_learn")
            served, _ts = L.load_record()
        finally:
            boardshare._DIR = saved_dir
    ck("LN7b the recorder's pass with no board and no grade writes no record into the deep store (the suite runs "
       "this pass), and the route then serves the committed record as committed (with the notes the board's "
       "columns print, written off those same numbers)",
       t0 == 0 and wrote is None and served
       and {k: v for k, v in served.items() if k != "notes"}
       == json.load(open(os.path.join(ROOT, "research", "data", "dfs_learn", "record.json")))
       and served["notes"] == L.claim_notes({k: v for k, v in served.items() if k != "notes"}),
       f"{t0} {wrote}")

    # ---- LN8: the record's arithmetic --------------------------------------------------------------------------
    lo, hi = L.wilson(0, 10)
    lo5, hi5 = L.wilson(5, 10)
    r, se = L.clustered_ratio([(2, 4.0), (1, 2.0), (6, 3.0)])
    want_r = 9 / 9.0
    want_se = math.sqrt(3 / 2 * ((2 - 4) ** 2 + (1 - 2) ** 2 + (6 - 3) ** 2) / 81.0)
    rng = random.Random(7)
    rows = []
    for cid in range(6):
        for i in range(40):
            p = rng.choice([0.05, 0.2, 0.35, 0.5])
            rows.append({"contest_id": cid, "kind": "showdown", "entries": 40000, "tier": "exact",
                         "claim_cash": p, "hit_cash": int(rng.random() < p * 0.7), "claim_top1": 0.02,
                         "hit_top1": int(rng.random() < 0.01), "claim_ev": 30.0, "payout": 10.0, "fee": 25.0,
                         "claim_copies": 4.0, "real_copies": 9})
    rec = L.record_from_rows(iter(rows))
    c = rec["claims"]["cash"]
    ys = [x["hit_cash"] for x in rows]
    ps = [x["claim_cash"] for x in rows]
    m_ = sum(ps) / len(ps)
    ck("LN8 the record's arithmetic: Wilson 95% (0 of 10 -> 0 to 0.278; 5 of 10 -> 0.237 to 0.763), observed over "
       "claimed with its standard error clustered by contest, the Brier score and the flat-forecast Brier against a "
       "brute force, the judgement rule (top 1% at 0.02 x 240 lineups = 4.8 claimed hits cannot be judged), paper "
       "EV and copies by slate type; the record is built from an iterator it consumes once",
       lo == 0.0 and abs(hi - 0.27754) < 1e-4 and abs(lo5 - 0.23659) < 1e-4 and abs(hi5 - 0.76341) < 1e-4
       and abs(r - want_r) < 1e-12 and abs(se - want_se) < 1e-12 and L.clustered_ratio([(1, 1.0)])[1] is None
       and c["rows"] == 240 and c["contests"] == 6 and c["hits"] == sum(ys)
       and abs(c["brier"] - sum((p - y) ** 2 for p, y in zip(ps, ys)) / 240) < 1e-6
       and abs(c["brier_flat"] - sum((m_ - y) ** 2 for y in ys) / 240) < 1e-6
       and c["judged"] and not rec["claims"]["top1"]["judged"] and "top1" in rec["cannot_judge_yet"]
       and sum(b["n"] for b in c["bins"]) == 240 and rec["ev"]["paid_over_claimed"] == round(10 / 30, 4)
       and rec["copies"]["groups"][0]["ratio"] == 2.25 and rec["copies"]["groups"][0]["log_ratio"] == round(math.log(2.25), 3)
       and "honest sample size" in rec["small_sample"], json.dumps(c)[:300])

    # ---- LN9: the regression case, LV @ CLE ---------------------------------------------------------------------
    D = os.path.join(ROOT, "research", "data", "dfs_learn")
    reg = json.load(open(os.path.join(D, "regression_198214967.json")))
    I = reg["inputs"]
    rebuilt = I["C"] * I["top_share"] * math.exp(-I["beta"] * (I["mu_top"] - I["mu_lineup"]))
    kit_lv = json.load(open(os.path.join(D, "kit_198214967.json")))
    reg_ok = None
    try:
        import numpy as np
        import dfs_tourney as T
        P = reg["players"]
        idx, _W, _ok = T.enumerate_showdown(P, 50000, cpt_mult=1.5)
        fw, beta = T.field_weights(P, idx, cpt_mult=1.5)
        names = [p["name"] for p in P]
        ci = names.index(reg["lineup"]["captain"])
        fl = sorted(names.index(n) for n in reg["lineup"]["flex"])
        hit = [int(i) for i in np.where(idx[:, 0] == ci)[0] if sorted(idx[i, 1:].tolist()) == fl]
        reg_ok = (len(hit) == 1 and abs(float(fw[hit[0]]) - reg["f"]) < 1e-15 and abs(beta - I["beta"]) < 1e-12
                  and len(idx) == I["lineups_legal_stamped"] == 791938)
    except ImportError:
        reg_ok = "numpy absent"
    ck("LN9 a lineup the LV @ CLE board printed (the top-1% list's #2): its printed 6.4 expected copies is production's "
       "own arithmetic, C x softmax share = 47,058 x 0.2% x exp(-beta x 6.00 points under the top lineup) = 6.41 "
       "(rebuilt here by dfs_tourney.field_weights on the served board's 24 players, exact), against 67 real copies "
       "in the export, 83.36 points tied with 75 others at 5,539th -- 10.45x",
       reg["board_printed_expected_copies"] == 6.4 and abs(rebuilt - 6.4109) < 1e-3 and abs(reg["c_times_f"] - rebuilt) < 1e-9
       and round(reg["c_times_f"], 1) == 6.4 and I["C"] == 47058 and abs(I["mu_top"] - I["mu_lineup"] - 6.0) < 1e-9
       and reg["real"]["copies"] == 67 == kit_lv["copies"][reg["lineup"]["key"]]
       and reg["real"]["points"] == 83.36 and reg["real"]["rank"] == 5539 and reg["real"]["tied_entries"] == 76
       and reg["ratio"] == round(67 / reg["c_times_f"], 3) and reg_ok in (True, "numpy absent")
       and "the arithmetic is production's" in reg["reading"].lower() and "the miss is the field" in reg["reading"].lower(),
       f"{rebuilt} {reg_ok}")

    # ---- LN10: the committed record is what its files say -------------------------------------------------------
    idx_f = json.load(open(os.path.join(ROOT, "research", "data", "dk_fields", "index.json")))
    files = sorted(os.listdir(D))
    docs = {f[7:-5]: json.load(open(os.path.join(D, f))) for f in files if f.startswith("graded_")}
    pool, sha_ok, regrade_ok, n_graded = [], True, True, 0
    for cid, doc in docs.items():
        kit_c = json.load(open(os.path.join(D, f"kit_{cid}.json")))
        summ_c = json.load(open(os.path.join(ROOT, "research", "data", "dk_fields", f"dk_field_{cid}.json")))
        for gdoc in doc["graded"]:
            sn = gdoc["snapshot"]
            body = {k: v for k, v in sn.items() if k not in ("sha256", "capture", "server_seen")}
            sha_ok &= L._sha(body) == sn["sha256"] and sn["built_ts"] <= sn["lock_ts"]
            again = L.grade(sn, kit_c, summ_c)
            regrade_ok &= json.loads(json.dumps(again)) == gdoc["grade"]
            n_graded += 1
            pool.extend(r for r in L.rows_from(sn, gdoc["grade"]) if r["in_pool"])
    rec_c = json.load(open(os.path.join(D, "record.json")))
    again = json.loads(json.dumps(L.record_from_rows(r for r in pool if r["seen"])))
    again_pc = json.loads(json.dumps(L.record_from_rows(r for r in pool if not r["seen"])))
    seen_ids = {int(c) for c, d in docs.items() for g in d["graded"] if g["snapshot"]["server_seen"]["before_lock"]}
    seen_how = all("error-log workflow" in g["snapshot"]["server_seen"]["how"] or
                   g["snapshot"]["server_seen"]["how"] == "no server-clock evidence"
                   for d in docs.values() for g in d["graded"])
    seen_true = all(g["snapshot"]["server_seen"]["ts"] < g["snapshot"]["lock_ts"]
                    for d in docs.values() for g in d["graded"] if g["snapshot"]["server_seen"]["before_lock"])
    raw = " ".join(open(os.path.join(D, f)).read() for f in files)
    excl = {e["contest_id"]: e["excluded"] for d in docs.values() for e in d.get("excluded") or []}
    pc_c = rec_c["pc_clock_only"]
    ck("LN10 the committed record (research/data/dfs_learn) is exactly what its files say: every committed contest "
       "has a graded file and a kit, every retro snapshot's sha256 recomputes and was built BEFORE its lock (the PC's "
       "stamp), every grade re-grades identically from its committed kit and summary; the VERIFIED record pools only "
       "snapshots the data branch's workflow pulled from the server before lock (Thanksgiving's, and KC @ LAR's of 2026-12-03: its 00:28 UTC board first pulled at 00:41, 34 minutes before lock, and the 12-19 Saturday Special's) and the rest "
       "re-pool, apart, as the PC-clock tier (the 12-06 Millionaire's there: its 17:45 UTC board was first pulled at "
       "20:28, after the 18:00 lock) -- claims, EV and copies equal to the files'; the week-7 Millionaire "
       "(built 115 s after lock) and CIN @ WAS (the board priced another contest) are excluded with their reasons; "
       "first place cannot be judged in either; no entrant column anywhere",
       set(docs) == set(idx_f) and all(f"kit_{c}.json" in files for c in idx_f) and sha_ok and regrade_ok
       and n_graded >= 12 and again["claims"] == rec_c["claims"] and again["ev"] == rec_c["ev"]
       and again["copies"] == rec_c["copies"] and rec_c["contests"] == again["contests"] == len(seen_ids) == 3
       and seen_ids == {197897298, 198416490, 198814546} and seen_how and seen_true
       and again_pc["claims"] == pc_c["claims"] and again_pc["ev"] == pc_c["ev"] and again_pc["copies"] == pc_c["copies"]
       and again["portfolio_top1"] == rec_c["portfolio_top1"] and again_pc["portfolio_top1"] == pc_c["portfolio_top1"]
       and pc_c["portfolio_top1"]["by_kind"]["showdown"]["contests"] == 12
       and pc_c["contests"] == 17 and "PC's own clock" in pc_c["what"]
       and "after lock" in excl.get(196653900, "") and "did not price" in excl.get(198005475, "")
       and not rec_c["claims"]["cash"]["judged"] and pc_c["claims"]["cash"]["judged"] and pc_c["claims"]["top1"]["judged"]
       and {"win", "win_any"} <= set(rec_c["cannot_judge_yet"]) and {"win", "win_any"} <= set(pc_c["cannot_judge_yet"])
       and "honest sample size" in rec_c["small_sample"]
       and not any(h in raw for h in ('"user', "EntryName", "EntryId", "dk_username", '"mine"')),
       f"{sorted(set(idx_f) - set(docs))} sha={sha_ok} regrade={regrade_ok} n={n_graded}")

    # ---- LN10b: no committed file says which lineup anyone entered (review R1) ------------------------------------
    import re as _re
    # Attribution vocabulary: a lineup tied to an entrant -- ours included -- by any of these words. Machine data
    # (the two committed data folders) carries none of them at all; the report and the card carry none of them in
    # any paragraph that names the regression contest or its lineup's players.
    attrib = _re.compile(r"(?i)\bowner(?:'s)?\b|\byours\b|\bhis (?:own )?(?:entry|entries|lineup)|\b(?:my|your) "
                         r"(?:entry|entries|lineup)|\bentered (?:it|this)\b|\bowner's account")
    dpg = os.path.join(ROOT, "research", "data", "dk_postgame")
    data_hits = [f for d_ in (D, dpg) for f in os.listdir(d_)
                 if attrib.search(open(os.path.join(d_, f)).read())]
    rep_md = open(os.path.join(ROOT, "research", "reports", "dfs_learn.md")).read()
    card = open(os.path.join(ROOT, "static", "dfslearn.js")).read()
    names_re = _re.compile(r"LV @ CLE|198214967|Jeanty|Mendoza|Concepcion|Matt Gay")
    para_hits = [para[:80] for text in (rep_md, card) for para in _re.split(r"\n\s*\n|\n(?=\S)", text)
                 if names_re.search(para) and _re.search(r"(?i)\bowner|\bhis\b|\byours?\b|\bmy\b", para)]
    own_src = open(os.path.abspath(__file__)).read()
    ln9 = own_src[own_src.index('ck("LN9'):own_src.index("# ---- LN10:")]
    ck("LN10b no committed file says which lineup anyone entered: neither data folder (research/data/dfs_learn, "
       "research/data/dk_postgame) holds any attribution word at all, and no paragraph of the report or the card "
       "that names the regression contest or its lineup's players says owner, his, your or my -- the regression "
       "case is 'a lineup the board printed'; the from-away build writes no such phrase either",
       not data_hits and not para_hits and not attrib.search(ln9)
       and not attrib.search(open(os.path.join(ROOT, "research", "dfs_learn_build.py")).read().split('if __name__')[0]
                             .replace("dk_username", "")),
       f"{data_hits[:3]} {para_hits[:3]}")

    # ---- LN10c: the snapshots' own file, packed; the rule's wording (review R5, R4) --------------------------------
    with _Env():
        L.freeze(s, now=lock + 60)
        main_tables = {r[0] for r in sqlite3.connect(store.DB_PATH).execute("SELECT name FROM sqlite_master")}
        with _ldb() as c:
            blob = c.execute("SELECT payload FROM dfs_snapshots WHERE contest_id=555").fetchone()[0]
        same_dir = os.path.dirname(L.db_path()) == os.path.dirname(os.path.abspath(store.DB_PATH))
    import zlib
    src = open(os.path.join(ROOT, "dfs_learn.py")).read()
    ck("LN10c the write-once snapshots live in their own SQLite file beside the main store (they can never be "
       "pruned) and are stored zlib-packed -- a frozen board is 110-255 KB of JSON, 8-18 KB packed, the report "
       "carries the per-season estimate; the judgement rule is described as set in the same commit as the first "
       "record, never as stated before any number",
       "dfs_snapshots" not in main_tables and same_dir and isinstance(blob, bytes)
       and json.loads(zlib.decompress(blob))["sha256"] == s["sha256"] and len(blob) < len(json.dumps(s)) / 3
       and "110-255 KB" in rep_md and "8-18 KB" in rep_md and "a season" in rep_md
       and "stated before any number" not in src and "stated before any number" not in rep_md
       and "same commit as the first record" in src and "same commit as the first record" in rep_md)

    # ---- LN11: wiring and privacy ------------------------------------------------------------------------------------
    import inspect
    hs = inspect.getsource(__import__("dfs_hindsight").tick)
    wsrc = open(os.path.join(ROOT, "pc_worker.py")).read()
    task = wsrc[wsrc.index("def _task_standings"):wsrc.index("def _ship_boards")]
    asrc = open(os.path.join(ROOT, "app.py")).read()
    r1 = asrc[asrc.index('@app.route("/api/dfs/learn")'):asrc.index('@app.route("/api/dfs/lookback/seed"')]
    wf = " ".join(open(os.path.join(ROOT, ".github", "workflows", f)).read()
                  for f in os.listdir(os.path.join(ROOT, ".github", "workflows")))
    gi = open(os.path.join(ROOT, ".gitignore")).read()
    bsrc = open(os.path.join(ROOT, "research", "dfs_learn_build.py")).read()
    ck("LN11 the server's recorder hook captures and grades (dfs_hindsight.tick, its own ledger code); the PC's "
       "standings task makes the kits after the postgame with the username read from vigil-pc.cfg (gitignored); "
       "both routes only LOAD stored JSON (no capture, grade or rebuild); the upload route logs each board's arrival "
       "on the server's clock in its own code; no workflow fetches /api/dfs/learn, so the "
       "owner's entries never reach the data branch; the from-away script never reads a username",
       "dfs_learn.tick()" in hs and hs.index("capture_tourney()") < hs.index("dfs_learn.tick()")
       and 'dfs_learn.tick_pc(username=_cfg_value("dk_username") or OWNER_DK_USERNAME)' in task
       and task.index("dk_postgame.tick()") < task.index("dfs_learn.tick_pc(")
       and "dfs_learn.load_record()" in r1 and "dfs_learn.load_mine()" in r1
       and "dfs_learn.note_arrival(name, data)" in asrc[asrc.index('def api_art_upload'):asrc.index('def api_sim_have')]
       and 'errlog.note("LEARN-arrival", e, path=name)' in asrc
       and not any(x in r1 for x in ("capture(", "grade_due(", "rebuild_", "tick(", "kit_from_export("))
       and "/api/dfs/learn" not in wf and "vigil-pc.cfg" in gi
       and "username=None" in bsrc and "MINE_KEY" not in bsrc and "assert not mine" in bsrc)

    # ---- LN12: the card ------------------------------------------------------------------------------------------------
    js = open(os.path.join(ROOT, "static", "dfslearn.js")).read()
    appjs = open(os.path.join(ROOT, "static", "app.js")).read()
    html = open(os.path.join(ROOT, "templates", "index.html")).read()
    ck("LN12 the DFS tab draws the record under the Real fields card from the stored JSON: every server string "
       "escaped, no inline handler, Mountain time, the hypothetical label, the small-sample warning with the claims "
       "that cannot be judged yet, and the owner's money in its own REAL section, summed apart",
       'if (typeof loadDfsLearn === "function") loadDfsLearn();' in appjs and '<div id="dfsLearnBox"></div>' in html
       and '<script src="/static/dfslearn.js?v={{ v }}"></script>' in html and "onclick" not in js
       and "_dlEsc(" in js and "America/Denver" in js and "hypothetical" in js.lower() and "Cannot be judged yet" in js
       and "REAL entries" in js and "summed apart" in js and "/api/dfs/learn/mine" in js and "EntryName" not in js)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
