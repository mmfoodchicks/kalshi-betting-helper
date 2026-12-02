"""Guards for the Postgame view (2026-12-02; dk_postgame.py, research/dk_postgame_build.py, static/dfspost.js).
Runs in the suite's AUTO section; alone: python3 tests/guards_auto_postgame.py

Each check names the failure it would catch: a "best lineup" that is not the best (the search held to a brute
force), a captain scored at 1x, a lineup with an unknown player scored as if he had 0, a payout read off the wrong
row of DraftKings' table, an entrant's handle reaching a committed file, a web worker computing instead of reading.
"""
import itertools
import json
import os
import random
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")


def _brute(pool, points, cap=50000):
    """Every 1 CPT + 5 FLEX, the plain way: the best total in exact hundredths, or None."""
    best = None
    n = len(pool)
    for c in range(n):
        for combo in itertools.combinations([i for i in range(n) if i != c], 5):
            sal = pool[c]["cpt_salary"] + sum(pool[i]["salary"] for i in combo)
            if sal > cap or len({pool[c]["team"]} | {pool[i]["team"] for i in combo}) < 2:
                continue
            tot = 3 * round(points[pool[c]["name"].lower()] * 200) + 2 * sum(round(points[pool[i]["name"].lower()] * 200)
                                                                             for i in combo)
            if best is None or tot > best:
                best = tot
    return best


def _summary(kind="showdown"):
    own = [{"name": "Al Alpha", "pct": 80.0, "cpt_pct": 30.0, "fpts": 20.0, "team": "AAA", "salary": 10000},
           {"name": "Bo Bravo", "pct": 60.0, "cpt_pct": 10.0, "fpts": 10.0, "team": "BBB", "salary": 8000},
           {"name": "Cy Charlie", "pct": 40.0, "cpt_pct": 5.0, "fpts": 5.5, "team": "AAA", "salary": 6000},
           {"name": "Di Delta", "pct": 30.0, "cpt_pct": 2.0, "fpts": 3.0, "team": "BBB", "salary": 5000},
           {"name": "Ed Echo", "pct": 20.0, "cpt_pct": 1.0, "fpts": 8.0, "team": "AAA", "salary": 4000},
           {"name": "Flo Fox", "pct": 10.0, "cpt_pct": 0.5, "fpts": 1.0, "team": "BBB", "salary": 3000},
           {"name": "Gus Golf", "pct": 5.0, "cpt_pct": 0.1, "fpts": 0.0, "team": "BBB", "salary": 2000}]
    return {"contest_id": 777, "kind": kind, "entries": 1000, "with_lineup": 1000,
            "contest": {"name": "Test Showdown", "starts": "2026-11-30T01:20:00.0000000Z", "entry_fee": 25.0,
                        "places_paid": 200, "first_prize": 5000.0, "draft_group_id": 9},
            "points": {"first": 62.5, "cash_line": 40.0, "median": 30.0, "top_1pct": 55.0},
            "rank_points": [[1, 62.5], [10, 55.0], [100, 45.0], [200, 40.0], [1000, 5.0]],
            "ownership": own,
            "duplicates": {"distinct_lineups": 300, "max_copies": 50, "entries_in_duplicated_lineups_pct": 80.0,
                           "distinct_pair_collision": 0.004,
                           "most_copied": [{"lineup": ["Al Alpha", "Bo Bravo", "Cy Charlie", "Di Delta", "Ed Echo", "Flo Fox"],
                                            "copies": 50}]},
            "top_lineups": [{"rank": 1, "points": 62.5, "lineup": [["CPT", "Al Alpha"], ["FLEX", "Bo Bravo"],
                                                                     ["FLEX", "Cy Charlie"], ["FLEX", "Di Delta"],
                                                                     ["FLEX", "Ed Echo"], ["FLEX", "Flo Fox"]]}]}


def _row(cpt, flex, exp=None):
    return {"expected_copies": exp, "proj": 50.0,
            "lineup": [{"name": cpt, "slot": "CPT"}] + [{"name": n, "slot": "FLEX"} for n in flex]}


def _board():
    P = [{"name": o["name"], "team": o["team"], "salary": o["salary"], "cpt_salary": int(o["salary"] * 1.5), "pos": "WR",
          "field_cpt_pct": c, "field_flex_pct": f, "opt_cpt_pct": oc, "opt_flex_pct": of}
         for o, (c, f, oc, of) in zip(_summary()["ownership"],
                                      [(45, 40, 32, 48), (5, 55, 9, 50), (5, 30, 5, 36), (2, 40, 2, 30), (1, 10, 1, 18),
                                       (0.5, 9, 0.5, 9), (0.1, 5, 0.1, 5)])]
    a = _row("Al Alpha", ["Bo Bravo", "Cy Charlie", "Di Delta", "Ed Echo", "Flo Fox"], exp=12.5)
    b = _row("Bo Bravo", ["Al Alpha", "Cy Charlie", "Di Delta", "Ed Echo", "Gus Golf"], exp=1.0)
    c = _row("Ed Echo", ["Al Alpha", "Cy Charlie", "Di Delta", "Bo Bravo", "Nobody Known"], exp=0.2)
    return {"kind": "showdown", "draft_group_id": 9, "built_ts": 1795999631, "mins_before_lock": 33, "players": P,
            "requested_by": {"by": "Schedule"}, "top_money": [a, b, c], "top_win": [b],
            "portfolio": {"5": {"entries": [a]}, "20": {"entries": [a, b]}},
            "field_duplication": {"model_pair_collision": 0.001}}


def run(ck):
    import dk_postgame as PG

    # ---- PG1: the showdown search is exact --------------------------------------------------------------
    rng = random.Random(20261202)
    bad, cases, held_team, held_cap = [], 0, 0, 0
    for t in range(120):
        n = rng.randint(7, 11)
        pool = []
        for i in range(n):
            sal = rng.choice([2000, 3000, 4200, 5600, 7000, 8400, 9800, 11200])
            pool.append({"name": f"P{i}", "team": "AAA" if (i % 2 == 0 or (t % 7 == 0 and i < n - 1)) else "BBB",
                         "salary": sal, "cpt_salary": int(sal * 1.5)})
        # ties on purpose (the dominance cut breaks ties by order) and the 0.02 lattice
        pts = {f"p{i}": rng.choice([0.0, 0.0, 2.5, 7.3, 7.3, 12.0, 18.06, 25.5, 31.7]) for i in range(n)}
        got = PG.showdown_best(pool, pts)
        want = _brute(pool, pts)
        cases += 1
        if (got is None) != (want is None) or (got and abs(got["points"] - want / 400.0) > 1e-9):
            bad.append((t, got and got["points"], want))
        if got:
            names = [got["captain"]["name"]] + [p["name"] for p in got["flex"]]
            by = {p["name"]: p for p in pool}
            held_team += len({by[x]["team"] for x in names}) == 2
            held_cap += (by[names[0]]["cpt_salary"] + sum(by[x]["salary"] for x in names[1:]) == got["salary"]
                         and got["salary"] <= 50000 and len(set(names)) == 6)
    full = sum(1 for _ in range(1))
    ck("PG1 the best showdown lineup on the real points is EXACT: on 120 random pools of 7-11 players (ties, zeros, "
       "one-sided teams, the 0.02 lattice) the dominance-pruned search equals a brute force over every captain and "
       "every five, and every answer has six different players, both teams, the captain's 1.5x salary inside $50,000",
       not bad and cases == 120 and held_team == held_cap and held_cap >= 100 and full == 1, f"{bad[:3]} {held_team} {held_cap}")
    pool = [{"name": n, "team": t, "salary": s, "cpt_salary": int(s * 1.5)} for n, t, s in
            (("A", "X", 10000), ("B", "X", 9000), ("C", "X", 8000), ("D", "X", 7000), ("E", "X", 6000), ("F", "X", 5000),
             ("G", "Y", 2000), ("H", "Y", 12000))]
    pts = {"a": 30.0, "b": 20.0, "c": 15.0, "d": 12.0, "e": 10.0, "f": 9.0, "g": 0.0}       # H has no known points
    got = PG.showdown_best(pool, pts)
    ck("PG1b the rules are DraftKings': a lineup of one team is never the answer (the zero-point man of the other "
       "team is taken to make it legal), the captain is the 1.5x man worth most, and a pool player whose points "
       "are not known cannot be in the answer and is counted, never scored 0",
       got is not None and got["unknown"] == 1 and "G" in [p["name"] for p in got["flex"]]
       and "H" not in [p["name"] for p in got["flex"]] + [got["captain"]["name"]]
       and got["points"] == _brute([p for p in pool if p["name"] != "H"], pts) / 400.0
       and "exact search" in got["rules"], str(got))

    # ---- PG2: a score in the real field ------------------------------------------------------------------
    s = _summary()
    pay = [{"from": 1, "to": 1, "prize": 5000.0}, {"from": 2, "to": 10, "prize": 500.0}, {"from": 11, "to": 200, "prize": 40.0}]
    a, b, c, d = PG.place(62.5, s, pay), PG.place(50.0, s, pay), PG.place(39.99, s, pay), PG.place(99.0, s, pay)
    ck("PG2 a score's rank is read off the summary's rank knots, linear between knots; its paper payout is the row "
       "of DraftKings' own table holding that rank, 0 past the last paid place, and no table means no payout "
       "figure (never 0)",
       a["rank"] == 1 and a["prize"] == 5000.0 and b["rank"] == 55 and b["prize"] == 40.0 and b["cashed"] is True
       and c["cashed"] is False and c["prize"] == 0.0 and c["rank"] >= 200 and d["rank"] == 1
       and PG.place(50.0, s, None)["prize"] is None and PG.prize(10, pay) == 500.0 and PG.prize(11, pay) == 40.0,
       f"{a} {b} {c}")
    tie = dict(s, rank_points=[[1, 62.5], [2, 62.5], [5, 60.0], [10, 60.0], [20, 60.0], [100, 45.0], [200, 40.0], [1000, 5.0]])
    t5 = PG.place(60.0, tie, pay)
    ck("PG2b a score the summary's knots show at several ranks was a tie at least that wide (DAL @ GB: 117.06 from "
       "5th to past 200th, where paying it 5th place read $15,000 on paper): its paper payout is the prizes split "
       "over that proven span, the way DraftKings splits a tie, and the span is stamped on the row",
       t5["rank"] == 5 and t5["tied"] == {"from": 5, "to_at_least": 20}
       and t5["prize"] == round((6 * 500.0 + 10 * 40.0) / 16, 2) and "tied" not in PG.place(50.0, tie, pay)
       and PG.place(62.5, tie, pay)["prize"] == 2750.0, str(t5))

    # ---- PG3: board rows on the real points ----------------------------------------------------------------
    board = _board()
    pts = PG.points_from_summary(s)
    p1, _n = PG.lineup_points(board["top_money"][0], pts)
    p3, _n = PG.lineup_points(board["top_money"][2], pts)
    L = PG.score_lists(board, 777, pts, s, pay, 25.0)
    ck("PG3 a board lineup is scored with its captain at 1.5x; a lineup holding a player whose points are not "
       "known is NOT scored (counted, never 0 for him); each list reports best, median, cashed and fees against "
       "paid; the portfolio is the 20-entry one whichever shape the board kept it in",
       p1 == 30.0 + 10.0 + 5.5 + 3.0 + 8.0 + 1.0 and p3 is None
       and L["top_money"]["scored"] == 2 and L["top_money"]["not_scored"] == 1 and L["top_money"]["best"] == 57.5
       and L["top_money"]["fees"] == 50.0 and L["portfolio"]["n"] == 2 and "top_ev" not in L
       and L["top_money"]["entries"][0]["lineup"][0] == "Al Alpha (CPT)"
       and PG._portfolio({"portfolio": {"entries": [1, 2, 3], "concentration": {}}}) == [1, 2, 3]
       and PG._portfolio({}) == [], json.dumps(L)[:300])

    # ---- PG4: the export is read for its player table only ----------------------------------------------------
    text = ("Rank,EntryId,EntryName,TimeRemaining,Points,Lineup,,Player,Roster Position,%Drafted,FPTS\n"
            "1,111,secret_handle (1/150),0,62.5,CPT Al Alpha FLEX Bo Bravo,,Al Alpha,CPT,30.00%,30\n"
            "2,112,other_handle,0,60,CPT Bo Bravo FLEX Al Alpha,,Al Alpha,FLEX,50.00%,20\n"
            "3,113,third_handle,0,50,CPT Bo Bravo FLEX Al Alpha,,Only Captain,CPT,0.10%,9\n"
            "4,114,fourth,0,40,,,,,,\n")
    got = PG.points_from_export(text)
    ck("PG4 the export gives points for every player in its player table and nothing else: a showdown man's FLEX "
       "row is his base score (the CPT row is 1.5x), a man nobody played at FLEX reads CPT / 1.5, and no entrant "
       "handle or entry id is in what comes back",
       got == {"al alpha": 20.0, "only captain": 6.0} and "handle" not in json.dumps(got), str(got))

    # ---- PG5: one contest, end to end ----------------------------------------------------------------------------
    pg = PG.compute(s, board, detail={"payouts": pay, "entry_fee": 25.0}, pool=None, points=None)
    cap = pg["ownership"]["captain"]
    flex = pg["ownership"]["flex"]
    du = pg["duplication"]
    blob = json.dumps(pg)
    ck("PG5 the postgame of one contest: the winner and the cash line from the summary, the kickoff in Mountain "
       "time (01:20 UTC is 6:20 PM the evening before), the exact best lineup placed in the field, captain and "
       "flex ownership apart with the largest misses each way, the real most-copied build beside the board's "
       "expected copies where the board printed it, the share of entries holding a lineup nobody else held",
       pg["result"]["first"] == 62.5 and pg["result"]["winner"]["lineup"][0] == "Al Alpha (CPT)"
       and pg["starts_mt"] == "Sun Nov 29, 6:20 PM MT" and pg["best"]["points"] >= 57.5 and pg["best"]["finish"]["rank"] >= 1
       and cap["board_over"][0]["name"] == "Al Alpha" and cap["board_over"][0]["field"] == 45.0
       and cap["board_under"][0]["name"] == "Bo Bravo" and flex["board_under"][0]["name"] == "Al Alpha"
       and round(cap["field_mae"], 2) == round((15 + 5 + 0 + 0 + 0 + 0 + 0) / 7, 2)
       and du["most_copied"]["copies"] == 50 and du["unique_entries_pct"] == 20.0
       and du["on_board"] and du["on_board"][0]["expected_copies"] == 12.5 and du["on_board"][0]["copies"] == 50
       and "not added to the field" in pg["paper_note"] and "ties are not split" in pg["paper_note"]
       and '"user' not in blob and "EntryName" not in blob, blob[:400])
    nob = PG.compute(s, None, detail={})
    ck("PG5b a contest whose board is gone still gets its result, best lineup and duplication, and says why it has "
       "no lists; a board that did not price the contest (a classic board's other contest) gives no lists either",
       nob["board"] is None and "lists" not in nob and nob["why_no_board"] and nob["best"] is not None
       and nob["duplication"]["max_copies"] == 50
       and PG.score_lists({"kind": "classic", "results": {"1": {}}}, 777, pts, s) == {}, str(nob.get("why_no_board")))

    # ---- PG6: classic uses the sheet's optimizer and says so ---------------------------------------------------
    import inspect
    src = inspect.getsource(PG.classic_best)
    ck("PG6 the classic best lineup is the lineup sheet's own optimizer on the real points (dfs_hindsight's), "
       "labelled \"the sheet's rules\" -- never called DraftKings' optimum",
       "dfs_hindsight.best_lineup(players)" in src and "the sheet's rules" in src and "not necessarily DraftKings' true optimum" in src)

    # ---- PG7: the PC's pass computes once; the server only reads -------------------------------------------------
    import deep_cache
    import dk_standings
    tmp = tempfile.mkdtemp()
    saved = (deep_cache.CACHE_DIR, dk_standings.summary, PG.COMMITTED_DIR)
    try:
        deep_cache.CACHE_DIR = os.path.join(tmp, "deep")
        os.makedirs(deep_cache.CACHE_DIR, exist_ok=True)
        PG.COMMITTED_DIR = os.path.join(tmp, "none")
        drop = os.path.join(tmp, "drop")
        os.makedirs(drop)
        with open(os.path.join(drop, "contest-standings-777.csv"), "w") as fh:
            fh.write(text)
        with open(os.path.join(drop, "notes.txt"), "w") as fh:
            fh.write("x")
        dk_standings.summary = lambda cid: ((s, 1) if int(cid) == 777 else (None, 0))
        calls = []

        def board_fn(kind, dg):
            calls.append((kind, dg))
            return board
        w1 = PG.tick(drop, board_fn=board_fn, detail_fn=lambda cid: {"payouts": pay, "entry_fee": 25.0},
                     players_fn=lambda dg: None, log=lambda *_a: None)
        w2 = PG.tick(drop, board_fn=board_fn, detail_fn=lambda cid: {}, players_fn=lambda dg: None, log=lambda *_a: None)
        stored, _ts = PG.load(777)
    finally:
        deep_cache.CACHE_DIR, dk_standings.summary, PG.COMMITTED_DIR = saved
    wsrc = open(os.path.join(ROOT, "pc_worker.py")).read()
    asrc = open(os.path.join(ROOT, "app.py")).read()
    route = asrc[asrc.index('@app.route("/api/dfs/fields")'):asrc.index('@app.route("/api/dfs/lookback/seed"')]
    ck("PG7 the PC makes a postgame once per export, after the summaries (pc_worker's standings task), into the "
       "deep store, with the points from the export's player table; a second pass writes nothing; and the web "
       "route only LOADS the stored JSON beside the summary -- it never computes one",
       w1 == [777] and w2 == [] and calls == [("showdown", 9)] and stored and stored["contest_id"] == 777
       and "export's player table" in stored["points_source"] and '"user' not in json.dumps(stored)
       and "dk_standings.intake()" in wsrc and wsrc.index("dk_postgame.tick()") > wsrc.index("wrote = dk_standings.intake()")
       and "dk_postgame.load(int(cid))" in route and "compute(" not in route and '"postgame": pg' in route,
       f"{w1} {w2} {calls}")

    # ---- PG8: the committed postgames ------------------------------------------------------------------------------
    d = os.path.join(ROOT, "research", "data", "dk_postgame")
    idx = json.load(open(os.path.join(ROOT, "research", "data", "dk_fields", "index.json")))
    files = sorted(f for f in os.listdir(d)) if os.path.isdir(d) else []
    pgs = {f[9:-5]: json.load(open(os.path.join(d, f))) for f in files if f.startswith("postgame_") and f.endswith(".json")}
    raw = " ".join(open(os.path.join(d, f)).read() for f in files)
    lv = pgs.get("198214967") or {}
    ck("PG8 every committed contest has a committed postgame made against its served board, and nothing else is in "
       "the folder; none carries an entrant column; LV @ CLE reads as the hand-made look-back did -- first place "
       "101.61, the best lineup the rules allowed 101.61 (the winner found it), the portfolio 6 of 20 cashed and "
       "$500 -> $250, the money list 5 of 20 and $245, Watson a 28.6% captain on the board against 15.69% real",
       set(pgs) == set(idx) and len(files) == len(pgs)
       and all(p.get("version") == PG.VERSION and p.get("board") and p.get("lists") is not None for p in pgs.values())
       and '"user' not in raw and "EntryName" not in raw and "EntryId" not in raw
       and lv.get("result", {}).get("first") == 101.61 and lv.get("best", {}).get("points") == 101.61
       and lv["lists"]["portfolio"]["cashed"] == 6 and lv["lists"]["portfolio"]["paid"] == 250.0
       and lv["lists"]["portfolio"]["fees"] == 500.0 and lv["lists"]["top_money"]["cashed"] == 5
       and lv["lists"]["top_money"]["paid"] == 245.0
       and any(r["name"] == "Deshaun Watson" and r["field"] == 28.6 and r["real"] == 15.69
               for r in lv["ownership"]["captain"]["board_over"])
       and lv["duplication"]["most_copied"]["copies"] == 683 and lv["duplication"]["distinct_lineups"] == 9641
       and lv["starts_mt"] == "Sun Nov 29, 6:20 PM MT",
       f"{sorted(set(idx) - set(pgs))} {sorted(set(pgs) - set(idx))}")

    # ---- PG9: the fold on the Real fields card ---------------------------------------------------------------------
    js = open(os.path.join(ROOT, "static", "dfspost.js")).read()
    appjs = open(os.path.join(ROOT, "static", "app.js")).read()
    html = open(os.path.join(ROOT, "templates", "index.html")).read()
    ck("PG9 the Real fields card folds the postgame out under the contest (a details fold, drawn from the stored "
       "JSON), every server string escaped, no inline handler, the kickoff in Mountain time, the paper caveat and "
       "the experimental label on expected copies printed, and never a handle column",
       'typeof dfsPostgameHtml === "function" ? dfsPostgameHtml(d.postgame) : ""' in appjs
       and "/static/dfspost.js" in html and "function dfsPostgameHtml(pg)" in js and "<details" in js
       and "America/Denver" in js and "onclick" not in js and "fetch(" not in js and "_dpgEsc(" in js
       and "Paper only" in js and "Experimental" in js and "EntryName" not in js and "Hindsight only" in js)

    # ---- PG10: a showdown board prices ONE contest; a board built after lock says so ------------------------------
    other = dict(board, contest={"id": 778})
    same = dict(board, contest={"id": 777})
    cin = json.load(open(os.path.join(d, "postgame_198005475.json")))
    late = json.load(open(os.path.join(d, "postgame_196653900.json")))
    ck("PG10 a showdown board's lists are scored only against the contest it priced (the CIN @ WAS board priced the "
       "$444 Field General, 1,251 entries and 275 paid, and the first postgame placed its lists in the $1.2M Monday "
       "Night Showdown as if it had priced that one); a board with no contest stamped keeps the old reading; the "
       "card says a board built AFTER lock (the week-7 Millionaire's, 115 s after) is one nobody could enter from",
       PG.board_node(other, 777) is None and PG.board_node(same, 777) is same and PG.board_node(board, 777) is board
       and PG.score_lists(other, 777, pts, s) == {} and PG.compute(s, other, detail={})["board"]["priced_this_contest"] is False
       and cin["board"]["priced_this_contest"] is False and cin["lists"] == {}
       and late["board"]["mins_before_lock"] < 0 and "built AFTER lock" in js and "b.mins_before_lock < 0" in js,
       str(cin["board"]))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
