"""Guards for the tournament boards' lineup-level bands (2026-12-16; section BD; dfs_tourney.LineupBands).

The owner's handoff, 7.3: "Ensure every eligible tournament lineup has actual lineup-level prediction intervals, not
individual-player percentile sums. Missing values must read unavailable, not zero." And 7.6: "Display whether metrics
are in-sample or held-out." The NFL tournament boards' lineups were logged at lock with no band (dfslog.log_lineups
wrote no floor, median or ceiling), so the ledger's band coverage for them read "n/a" forever.

  BD1  LineupBands is each row's own score over the worlds, exactly: p10 / p50 / p90 / mean of (its weights) @ (the
       worlds' player scores), against a brute force on random data, in the worlds' own dtype; its basis says
       in-sample; a cached row comes back as a copy
  BD2  a showdown board (the guards' small slate) gives every listed and portfolio lineup a band over all of its
       worlds, ordered p10 <= p50 <= p90, the captain's 1.5x inside it (the band of a row equals its weights times the
       worlds the board scored); the GPU-validated scoring path's signature is untouched
  BD3  a classic board does the same over its evaluation worlds, for every contest's lists and portfolio
  BD5  an unseeded classic board stamps its generator's entropy and its settings, and replays from them exactly
  BD6  an NBA build is kept in the ledger, each lineup once, with its band and settings (not graded: no ESPN read)
  BD7  ungraded NBA (and LoL) builds never fill the grader's pass and starve the sports it grades
  BD4  the capture logs each lineup's band as its floor / median / ceiling; a board without bands logs none (graded
       with no bucket, "n/a", never 0%); the ledger's record says a tournament list's band is in-sample

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_bands.py      # exits 1 on any failed check
"""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _rows_of(board, portfolio_only=False):
    """Every listed lineup and every portfolio entry on a board: a classic board's `results[cid]["portfolio"]
    ["entries"]`, a showdown board's `portfolio[size]["entries"]` (this read `portfolios` / `lineups` until
    2026-12-16, keys no board has, so the portfolio half of BD2/BD3 checked nothing)."""
    lists = () if portfolio_only else ("top_win", "top_ev", "top_top1", "top_money")
    if board.get("kind") == "classic" or board.get("results"):
        out = []
        for r in (board.get("results") or {}).values():
            for k in lists:
                out += r.get(k) or []
            out += (r.get("portfolio") or {}).get("entries") or []
        return out
    out = []
    for k in lists:
        out += board.get(k) or []
    for p in (board.get("portfolio") or {}).values():
        out += (p.get("entries") or []) if isinstance(p, dict) else []
    return out


def _band_ok(b, worlds):
    return (isinstance(b, dict) and b.get("p10") is not None and b["p10"] <= b["p50"] <= b["p90"]
            and b.get("worlds") == worlds and "in-sample" in (b.get("basis") or ""))


def run(ck):
    import numpy as np
    import dfs_tourney as T

    # ---- BD1 ---------------------------------------------------------------------------------------------------
    rng = np.random.default_rng(11)
    W = (rng.random((40, 30)) < 0.2).astype(np.float32)
    W[:, 0] *= 1.5
    X = rng.gamma(2.0, 4.0, size=(30, 5000)).astype(np.float32)
    lb = T.LineupBands(W, X)
    worst = 0.0
    for i in (0, 7, 39):
        s = (W[i] @ X).astype(np.float64)
        q = np.quantile(s, T.BAND_QS)
        b = lb(i)
        worst = max(worst, abs(b["p10"] - round(float(q[0]), 1)), abs(b["p50"] - round(float(q[1]), 1)),
                    abs(b["p90"] - round(float(q[2]), 1)), abs(b["mean"] - round(float(s.mean()), 1)))
    c1 = lb(7)
    c1["p10"] = -999
    ck("BD1 a lineup's band is its OWN simulated score over the worlds (p10 / median / p90 / mean of its weights times "
       "the worlds' player scores), equal to a brute force, in the worlds' own dtype (no float64 copy of the matrix), "
       "labelled in-sample; a cached row is handed out as a copy",
       worst == 0.0 and lb(7)["p10"] != -999 and lb(0)["worlds"] == 5000 and "in-sample" in lb(0)["basis"]
       and lb.X.dtype == np.float32 and T.BAND_QS == (0.10, 0.50, 0.90),
       json.dumps({"worst": worst}))

    # ---- BD2 / BD3: real (small) boards through the guards' harness ----------------------------------------------
    import guards_picker as G
    import nfl_dfs as N
    seen = {}
    orig = T.LineupBands

    class _Spy(orig):
        def __init__(self, W, X):
            super().__init__(W, X)
            seen.setdefault("shapes", []).append((tuple(np.shape(W)), tuple(np.shape(X))))
            seen.setdefault("objs", []).append(self)
    sig0 = T.score_path_sig()
    csv_s, pool_s, gated_s = G._showdown_slate()
    detail_s = {"id": 2, "name": "Guard Showdown", "prize_pool": 1.0e6, "max_entries": 30000, "entry_fee": 10.0,
                "first_prize": 100000, "places_paid": 6000, "entered": 500, "max_entries_per_user": 150,
                "starts": "2026-11-03T01:15:00.0000000Z",
                "payouts": [{"from": 1, "to": 1, "prize": 100000.0}, {"from": 2, "to": 10, "prize": 5000.0},
                            {"from": 11, "to": 6000, "prize": 20.0}]}
    slate_s = {"starts": "2026-11-03T01:15:00.0000000Z", "draft_group_id": 777,
               "contests": [{"id": 2, "prize_pool": 1.0e6, "entries": 1000}], "n_players": 48}
    T.LineupBands = _Spy
    try:
        with G._patched(*G._board_mocks(T, N, csv_s, pool_s, gated_s, slate_s, detail_s)):
            sb = T.build_nfl_showdown(777, n_sims=800, week=9, preseason=False, seed=3, workers=1, model="legacy",
                                      log=lambda *a: None, top=15, portfolio_sizes=(3,))
        sd_spy = seen["objs"][-1] if seen.get("objs") else None
        csv_c, pool_c, gated_c = G._classic_slate()
        detail = {"id": 1, "name": "Guard Millionaire", "prize_pool": 2.0e6, "max_entries": 40000, "entry_fee": 20.0,
                  "first_prize": 200000, "places_paid": 8000, "entered": 1000, "max_entries_per_user": 150,
                  "payouts": [{"from": 1, "to": 1, "prize": 200000.0}, {"from": 2, "to": 10, "prize": 10000.0},
                              {"from": 11, "to": 8000, "prize": 40.0}]}
        slate = {"starts": "2026-11-01T18:00:00.0000000Z", "draft_group_id": 999,
                 "contests": [{"id": 1, "prize_pool": 2.0e6, "entries": 1000}], "n_players": 104}
        with G._patched(*G._board_mocks(T, N, csv_c, pool_c, gated_c, slate, detail)):
            cb = T.build_nfl_classic(999, n_sims=1200, opt_worlds=500, field_n=6000, cand_n=4000, cal_n=2000, week=8,
                                     preseason=False, seed=7, workers=1, probes=[], model="legacy",
                                     log=lambda *a: None, top=15, k_port=4, candidates=200)
        cl_spy = seen["objs"][-1] if len(seen.get("objs") or []) > 1 else None
    finally:
        T.LineupBands = orig
    sd_rows = _rows_of(sb or {})
    sd_worlds = sd_spy.X.shape[1] if sd_spy is not None else None
    # every band the board printed equals its weights row times the worlds it scored, recomputed here
    sd_exact = sd_spy is not None and all(
        abs(v["p50"] - round(float(np.quantile((np.asarray(sd_spy.W[i], dtype=sd_spy.X.dtype) @ sd_spy.X)
                                               .astype(np.float64), 0.5)), 1)) == 0.0
        for i, v in sd_spy.cache.items())
    ck("BD2 a showdown board gives every listed and portfolio lineup its own band over all its worlds (p10 <= median "
       "<= p90, labelled in-sample), each equal to its weights row (captain at 1.5x) times the worlds the board "
       "scored; the GPU-validated scoring path's signature is unchanged",
       bool(sd_rows) and bool(_rows_of(sb or {}, portfolio_only=True))
       and sd_worlds == 800 and all(_band_ok(r.get("band"), sd_worlds) for r in sd_rows) and sd_exact
       and T.score_path_sig() == sig0,
       json.dumps({"rows": len(sd_rows), "worlds": sd_worlds, "bad": [r.get("band") for r in sd_rows
                                                                      if not _band_ok(r.get("band"), sd_worlds)][:3]}))
    cl_rows = _rows_of(cb or {})
    cl_worlds = cl_spy.X.shape[1] if cl_spy is not None else None
    ck("BD3 a classic board gives every contest's listed and portfolio lineups a band over its EVALUATION worlds (the "
       "worlds it was scored and chosen on), labelled in-sample",
       bool(cl_rows) and bool(_rows_of(cb or {}, portfolio_only=True)) and cl_worlds and 0 < cl_worlds <= 1200
       and all(_band_ok(r.get("band"), cl_worlds) for r in cl_rows),
       json.dumps({"rows": len(cl_rows), "worlds": cl_worlds}))

    # ---- BD4 ---------------------------------------------------------------------------------------------------
    import store
    import dfslog
    import dfs_hindsight as H
    saved = store.DB_PATH
    store.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="bd_"), "t.db")
    try:
        d = tempfile.mkdtemp(prefix="bd_boards_")
        starts = "2026-11-03T01:15:00.0000000Z"
        lu = [{"slot": "CPT", "name": "A", "salary": 9000, "proj": 20.0, "pos": "QB", "team": "X"},
              {"slot": "FLEX", "name": "B", "salary": 8000, "proj": 12.0, "pos": "WR", "team": "X"}]
        banded = {"kind": "showdown", "sport": "nfl", "draft_group_id": 777, "built_ts": 1, "mins_before_lock": 30,
                  "slate": {"week": 9}, "contest": {"id": 2, "starts": starts, "max_entries": 30000, "entry_fee": 10},
                  "top_win": [{"lineup": lu, "salary": 17000, "proj": 42.0,
                               "band": {"p10": 20.5, "p50": 38.0, "p90": 61.2, "worlds": 800}}]}
        bare = json.loads(json.dumps(banded))
        bare["draft_group_id"] = 778
        bare["top_win"][0].pop("band")
        bare["top_win"][0]["lineup"][1]["name"] = "C"
        for fn in ("sd_tourney_nfl_777.pkl", "sd_tourney_nfl_778.pkl"):
            open(os.path.join(d, fn), "wb").close()
        boards = {"sd_tourney_nfl_777": banded, "sd_tourney_nfl_778": bare}
        n = H.capture_tourney(boards_dir=d, now=nfl_iso(starts) + 60,
                              get=lambda key, default=None: (boards.get(key), 0))
        with store._conn() as c:
            got = {r["draft_group_id"]: (r["floor"], r["median"], r["ceiling"]) for r in
                   c.execute("SELECT draft_group_id, floor, median, ceiling FROM dfs_builds")}
            ids = {r["draft_group_id"]: r["id"] for r in c.execute("SELECT draft_group_id, id FROM dfs_builds")}
            # graded by hand on the real grader's bucket rule: 45.0 sits between median and ceiling
            for dg, iid in ids.items():
                r = c.execute("SELECT floor, median, ceiling FROM dfs_builds WHERE id=?", (iid,)).fetchone()
                c.execute("UPDATE dfs_builds SET graded=1, actual=45.0, actual_players='[]', bucket=?, graded_ts=? "
                          "WHERE id=?", (dfslog._bucket(45.0, r[0], r[1], r[2]), int(time.time()), iid))
        rep = dfslog.report()
        tour = [x for x in rep.get("rows") or [] if str(x.get("objective", "")).startswith("tourney:")]
    finally:
        store.DB_PATH = saved
    ck("BD4 the capture logs each tournament lineup's band as its floor / median / ceiling; a board without bands logs "
       "none, which grades to no bucket and is left out of the rates (1 of 2 lineups banded, that one in band: 100%, never 50%); the record labels a tournament list's band in-sample",
       n == 2 and got.get(777) == (20.5, 38.0, 61.2) and got.get(778) == (None, None, None)
       and dfslog._bucket(45.0, None, None, None) is None
       and len(tour) == 1 and tour[0]["n_banded"] == 1 and tour[0]["in_band_pct"] == 100.0
       and "in-sample" in (tour[0].get("band_basis") or ""),
       json.dumps({"n": n, "got": {str(k): v for k, v in got.items()}, "tour": tour[:2]}, default=str)[:500])
    _settings_checks(ck)


def _settings_checks(ck):
    """BD5/BD6: the ledger's completeness items (handoff 7.1) -- seeds and settings on the board, NBA builds kept."""
    import dfs_tourney as T
    import nfl_dfs as N
    import guards_picker as G
    csv_c, pool_c, gated_c = G._classic_slate()
    detail = {"id": 1, "name": "Guard Millionaire", "prize_pool": 2.0e6, "max_entries": 40000, "entry_fee": 20.0,
              "first_prize": 200000, "places_paid": 8000, "entered": 1000, "max_entries_per_user": 150,
              "payouts": [{"from": 1, "to": 1, "prize": 200000.0}, {"from": 2, "to": 10, "prize": 10000.0},
                          {"from": 11, "to": 8000, "prize": 40.0}]}
    slate = {"starts": "2026-11-01T18:00:00.0000000Z", "draft_group_id": 999,
             "contests": [{"id": 1, "prize_pool": 2.0e6, "entries": 1000}], "n_players": 104}
    kw = dict(n_sims=1200, opt_worlds=500, field_n=6000, cand_n=4000, cal_n=2000, week=8, preseason=False,
              workers=1, probes=[], model="legacy", log=lambda *a: None, top=15, k_port=4, candidates=200)

    def tops(b):
        return [[r["names"] for r in (res.get("top_top1") or [])] for res in (b.get("results") or {}).values()]
    with G._patched(*G._board_mocks(T, N, csv_c, pool_c, gated_c, slate, detail)):
        b1 = T.build_nfl_classic(999, seed=None, **kw)
        ent = (b1 or {}).get("rng_entropy")
        b2 = T.build_nfl_classic(999, seed=int(ent), **kw) if ent else None
    ck("BD5 an unseeded classic board stamps the entropy its generator drew and the settings it ran under; built again "
       "with that entropy as its seed on the same worlds it draws the same field and candidates -- the same lists",
       b1 is not None and ent and b2 is not None and tops(b1) == tops(b2) and tops(b1) and tops(b1)[0]
       and (b1.get("settings") or {}).get("field_n") == 6000 and (b1.get("settings") or {}).get("k_port") == 4
       and b2.get("rng_entropy") is None and b2.get("seed") == int(ent),
       json.dumps({"ent": ent, "same": b1 is not None and b2 is not None and tops(b1) == tops(b2)}))

    import store
    import dfslog
    saved = store.DB_PATH
    store.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="bd_nba_"), "t.db")
    try:
        nslate = {"first_start_ts": 1797465600, "signature": "abc123", "mode": "classic"}   # 2026-12-17 00:00Z
        lu = {"lineup": [{"slot": "PG", "name": "Guard One", "team": "AAA", "salary": 9000, "mean": 44.1},
                         {"slot": "C", "name": "Big Two", "team": "BBB", "salary": 7000, "mean": 33.0}],
              "salary": 16000, "sum_mean": 77.1, "simulated": {"p10": 55.0, "p50": 76.5, "p90": 99.25}}
        res = {"objective": "mean", "lineups": [lu], "settings": {"objective": "mean", "max_salary": 50000}}
        n1 = dfslog.log_nba_build(nslate, res, "158376")
        n2 = dfslog.log_nba_build(nslate, res, "158376")          # the same build again: kept once
        n0 = dfslog.log_nba_build({"signature": "x"}, res)      # no first tip: nothing to key the night on
        with store._conn() as c:
            r = c.execute("SELECT * FROM dfs_builds WHERE sport='nba'").fetchone()
        dfslog.grade_due()
        with store._conn() as c:
            graded = c.execute("SELECT graded FROM dfs_builds WHERE sport='nba'").fetchone()[0]
    finally:
        store.DB_PATH = saved
    ck("BD6 an NBA build is kept in the DFS ledger, each lineup once: the night (Eastern) and the salary file's "
       "signature, its draft group, the objective, the players, its own simulated band as floor / median / ceiling "
       "and the settings it ran under; NBA is not graded here (no ESPN read is added for it)",
       n1 == 1 and n2 == 0 and n0 == 0 and r is not None and r["event_key"] == "nba:2026-12-16:abc123"
       and r["draft_group_id"] == 158376 and r["objective"] == "nba:mean"
       and (r["floor"], r["median"], r["ceiling"]) == (55.0, 76.5, 99.25)
       and '"max_salary": 50000' in (r["note"] or "") and "no ESPN read" in (r["note"] or "") and graded == 0
       and "nba" not in dfslog.GRADED_SPORTS,
       json.dumps({"n": [n1, n2, n0], "row": dict(r) if r is not None else None}, default=str)[:600])

    # ---- BD7 (Fable's review, 2026-12-16) ---------------------------------------------------------------------------
    store.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="bd_starve_"), "t.db")
    seen_sports = []
    saved_ready, saved_act = dfslog._ready, dfslog._actuals
    try:
        for k in range(70):          # 70 NBA builds, older than everything else and never graded here
            dfslog.log_nba_build({"first_start_ts": 1797465600, "signature": f"sig{k}", "mode": "classic"}, res)
        dfslog.log_lineups("nfl", "nfl:2026-12-14:999", "2026-12-14", 15, 999, {"id": 5}, "tourney:top_top1",
                           "classic", [([{"name": "QB One", "proj": 20.0}], 50000, 20.0)])
        with store._conn() as c:
            c.execute("UPDATE dfs_builds SET ts = 1000 + rowid WHERE sport = 'nba'")
            c.execute("UPDATE dfs_builds SET ts = 999999 WHERE sport = 'nfl'")
            c.commit()
        dfslog._ready = lambda sport, d, today: True
        dfslog._actuals = lambda sport, key: seen_sports.append(sport) or None
        dfslog.grade_due(limit=60)
    finally:
        dfslog._ready, dfslog._actuals = saved_ready, saved_act
        store.DB_PATH = saved
    ck("BD7 ungraded NBA builds never starve the grader: with 70 of them older than an NFL lineup, a 60-row pass "
       "still reaches the NFL lineup (the pass reads only sports it can grade; LoL's builds were the same latent case)",
       seen_sports == ["nfl"], json.dumps(seen_sports[:5]))


def nfl_iso(s):
    import nfl_dfs
    return nfl_dfs.iso_ts(s)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
