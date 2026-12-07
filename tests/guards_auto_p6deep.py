"""Guards for the deep sim on the NFL Pick 6 list (2026-12-07, section PD). The owner, shown the game viewer's Darnold
median of ~254 passing yards beside the list's "Less 244.5": "Show me what the simulator says. I want to see what this
mega deep Sim says over sleeper sometimes."

Each viewer build files every player's count of each Pick 6 stat over its 5,000 pre-game games (nfl_viewer
PlayerDeal.p6, published beside the piece by publish()); /api/nfl/sim reads them (nfl_viewer.p6_rows) and each row
carries the deep engine's median, mean and chance of the row's own side at the row's own line. Display only: the row's
figure never moves.

  PD1  the filed distribution is the deal's own games: every count list sums to n and decodes to the very values the
       deal holds; a stat never credited is absent; teams by side
  PD2  p6_figures at any line is the brute-force count over the games (strictly above / strictly below; a whole line's
       exact value is neither), its median statistics.median's and its mean the games' mean
  PD3  the distributions are filed APART from the piece (the route sends a piece's head on every tap), from the same
       build, with its kickoff and build time; build_week pops them before the size check; a rebuild that names
       nobody still replaces the last file
  PD4  p6_rows reads them by game and player: the row's side and line, a team alias (WAS for WSH), a player, team or
       stat it cannot place is None, a refiled distribution is read again (mtime), no file is None
  PD5  the route attaches them beside each row, the figure unchanged; the list renders "Deep sim: <side> N% · median ·
       mean · sim built <MT>" (amber when the SHOWN figure is under 50) with a note that its numbers are untested

    python3 tests/guards_auto_p6deep.py      # exits 1 on any failed check
"""
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _deal(V, n=7, teams=("SEA", "DAL")):
    players = [{"n": "S.Darnold", "f": "Sam Darnold", "p": "QB", "t": 0},
               {"n": "C.Lamb", "f": "CeeDee Lamb", "p": "WR", "t": 1},
               {"n": "K.Icker", "f": "Kay Icker", "p": "K", "t": 0},
               {"n": "N.Body", "f": "No Body", "p": "RB", "t": 1}]
    d = V.PlayerDeal(players, [{}, {}], tuple(teams), {}, 2026, 14, n)
    import array
    d.st[0]["py"] = array.array("i", [253, 201, 300, 253, 188, 244, 260][:n])
    d.st[0]["ry"] = array.array("i", [-2, 0, 5, 12, -3, 0, 7][:n])
    d.st[1]["rc"] = array.array("i", [7, 8, 5, 0, 9, 7, 6][:n])
    d.st[1]["rcy"] = array.array("i", [74, 90, 51, 0, 120, 66, 80][:n])
    d.st[2]["fgm"] = array.array("i", [2, 1, 0, 3, 1, 2, 1][:n])      # a kicker: no Pick 6 stat
    return d


def _decode(dist):
    lo, counts = dist[0], dist[1:]
    return sorted(v for j, c in enumerate(counts) for v in [lo + j] * c)


def run(ck):
    import boardshare
    import nfl_viewer as V

    # ---- PD1 ------------------------------------------------------------------------------------------------------
    d = _deal(V)
    p6 = d.p6()
    by = {p["f"]: p for p in p6["players"]}
    dec_ok = all(sorted(d.st[i][k]) == _decode(by[d.players[i]["f"]]["s"][k])
                 for i, k in ((0, "py"), (0, "ry"), (1, "rc"), (1, "rcy")))
    sums_ok = all(sum(v[1:]) == d.n for p in p6["players"] for v in p["s"].values())
    ck("PD1 the filed distribution is the deal's own games: each count list sums to n and decodes to the very values "
       "the deal holds (negative rushing yards included); a stat never credited is absent and a player with no Pick 6 "
       "stat (the kicker, the uncredited back) is not filed; each player's team is the deal's by side",
       p6["v"] == V.P6_VERSION and p6["n"] == 7 and dec_ok and sums_ok
       and set(by) == {"Sam Darnold", "CeeDee Lamb"} and set(by["Sam Darnold"]["s"]) == {"py", "ry"}
       and by["Sam Darnold"]["t"] == "SEA" and by["CeeDee Lamb"]["t"] == "DAL"
       and set(V.P6_STATS) == {"pass yds", "rush yds", "rec yds", "receptions"}
       and set(V.P6_STATS.values()) <= set(V.PD_STATS),
       str((p6["players"], dec_ok, sums_ok)))

    # ---- PD2 ------------------------------------------------------------------------------------------------------
    rng = random.Random(7)
    bad = []
    for trial in range(300):
        n = rng.choice([1, 2, 5, 40, 501])
        vals = [rng.randint(-8, 60) for _ in range(n)]
        lo = min(vals)
        counts = [0] * (max(vals) - lo + 1)
        for v in vals:
            counts[v - lo] += 1
        line = rng.choice([rng.randint(-5, 60) + 0.5, rng.randint(-5, 60)])
        f = V.p6_figures([lo] + counts, line)
        want = (round(sum(vals) / n, 1), statistics.median(vals), round(100.0 * sum(v > line for v in vals) / n, 1),
                round(100.0 * sum(v < line for v in vals) / n, 1))
        if (f["mean"], f["median"], f["p_more"], f["p_less"]) != want or f["n"] != n:
            bad.append((vals[:6], line, f, want))
    ck("PD2 at any line the figures are the brute-force count over the games: strictly above and strictly below (a "
       "whole-number line's exact value is neither), the median statistics.median's, the mean the games' mean -- 300 "
       "random draws, half and whole lines, negative values",
       not bad and V.p6_figures([0, 0], 1.5) is None, str(bad[:2]))

    tmp = tempfile.mkdtemp(prefix="p6deep_guard_")
    saved_dir = boardshare._DIR
    boardshare._DIR = os.path.join(tmp, "boards")
    os.makedirs(boardshare._DIR, exist_ok=True)
    saved_sched = V.week_schedule
    try:
        # ---- PD3 --------------------------------------------------------------------------------------------------
        piece = {"schema": V.SCHEMA, "kickoff_ts": 1796606100, "built_ts": 1796500000.5, "games": ["{}"],
                 "p6": p6}
        bw = open(os.path.join(_ROOT, "nfl_viewer.py")).read()
        bw = bw[bw.index("def build_week("):bw.index("def build_isolated(")]
        p6_pop = piece.pop("p6")
        V.publish(2026, 14, "SEA", "DAL", piece, p6_pop)
        main, _a = boardshare.get(V.piece_name(2026, 14, "SEA", "DAL"), None)
        side, _a = boardshare.get(V.p6_name(2026, 14, "SEA", "DAL"), None)
        # a rebuild that names nobody still REPLACES the last file (an Opus review); no distributions at all, no file
        V.publish(2026, 13, "SEA", "DAL", dict(piece), {"v": V.P6_VERSION, "n": 7, "players": []})
        V.publish(2026, 13, "SEA", "DAL", dict(piece), p6_pop)
        V.publish(2026, 13, "SEA", "DAL", dict(piece), {"v": V.P6_VERSION, "n": 7, "players": []})
        emptied, _a = boardshare.get(V.p6_name(2026, 13, "SEA", "DAL"), None)
        V.publish(2026, 12, "SEA", "DAL", dict(piece), None)
        none_filed = boardshare.mtime(V.p6_name(2026, 12, "SEA", "DAL")) is None
        src = open(os.path.join(_ROOT, "nfl_viewer.py")).read()
        ck("PD3 the distributions are filed APART from the piece (the route sends a piece's head on every tap), from "
           "the same build with its kickoff and build time; build_week pops them before the size check and publishes "
           "both through publish(); build_game's piece carries them for that; the file sits under the viewer's "
           "8-day keep; a rebuild that names nobody replaces the last build's file (an older roster's figures never "
           "sit beside a newer piece), and a build with no distributions files none",
           emptied["players"] == [] and none_filed
           and "p6" not in main and side["players"] == p6["players"] and side["kickoff_ts"] == 1796606100
           and side["built_ts"] == 1796500000.5 and side["home"] == "SEA" and side["away"] == "DAL"
           and bw.index('p6 = piece.pop("p6", None)') < bw.index("size = len(pickle.dumps(piece")
           and "publish(season, week, home, away, piece, p6)" in bw and "boardshare.put(" not in bw
           and '"p6": deal.p6(),' in src and V.p6_name(2026, 14, "SEA", "DAL").startswith(boardshare._KEEP_LONG)
           and V.p6_name(2026, 14, "SEA", "DAL") != V.piece_name(2026, 14, "SEA", "DAL"),
           str((sorted(main), sorted(side))))

        # ---- PD4 --------------------------------------------------------------------------------------------------
        V.week_schedule = lambda season, week: [("SEA", "DAL", 1796606100, "pre", "Seahawks", "Cowboys"),
                                                ("PIT", "HOU", 1796520000, "pre", "Steelers", "Texans"),
                                                ("WSH", "PHI", 1796520000, "pre", "Commanders", "Eagles")]
        # an alias: the week board may say WAS where the viewer's codes say WSH (nfl_data._canon, both sides)
        V.publish(2026, 14, "WSH", "PHI", dict(piece), _deal(V, teams=("WSH", "PHI")).p6())
        V._P6_CACHE.clear()
        props = [{"player": "Sam Darnold", "team": "SEA", "stat": "pass yds", "line": 244.5, "side": "Less"},
                 {"player": "Sam Darnold", "team": "SEA", "stat": "pass yds", "line": 244.5, "side": "More"},
                 {"player": "CeeDee Lamb", "team": "DAL", "stat": "receptions", "line": 6.5, "side": "More"},
                 {"player": "CeeDee Lamb", "team": "DAL", "stat": "rec yds", "line": 70.5, "side": "Less"},
                 {"player": "Sam Darnold", "team": "SEA", "stat": "pass tds", "line": 1.5, "side": "More"},
                 {"player": "Nobody Here", "team": "SEA", "stat": "pass yds", "line": 244.5, "side": "Less"},
                 {"player": "Sam Darnold", "team": "DAL", "stat": "pass yds", "line": 244.5, "side": "Less"},
                 {"player": "Dalton Schultz", "team": "HOU", "stat": "receptions", "line": 3.5, "side": "More"},
                 {"player": "Sam Darnold", "team": "WAS", "stat": "pass yds", "line": 244.5, "side": "Less"}]
        rows = V.p6_rows(props, 2026, 14)
        py = sorted(d.st[0]["py"])
        r0_ok = (rows[0]["p_side"] == rows[0]["p_less"] == round(100 * sum(v < 244.5 for v in py) / 7, 1)
                 and rows[1]["p_side"] == rows[1]["p_more"] == round(100 * sum(v > 244.5 for v in py) / 7, 1)
                 and rows[0]["median"] == statistics.median(py) and rows[0]["n"] == 7
                 and rows[0]["built_ts"] == 1796500000.5)
        rc = list(d.st[1]["rc"])
        r2_ok = rows[2]["p_side"] == round(100 * sum(v > 6.5 for v in rc) / 7, 1)
        nones = rows[4:8] == [None, None, None, None]
        alias_ok = rows[8] is not None and rows[8]["p_side"] == rows[0]["p_side"]
        # a refiled distribution is read again (the cache is keyed on the file's time)
        d2 = _deal(V)
        import array
        d2.st[0]["py"] = array.array("i", [400] * 7)
        V.publish(2026, 14, "SEA", "DAL", piece, d2.p6())
        pth = os.path.join(boardshare._DIR, V.p6_name(2026, 14, "SEA", "DAL") + ".pkl")
        st = os.stat(pth)
        os.utime(pth, (st.st_atime, st.st_mtime + 5))
        again = V.p6_rows(props[:1], 2026, 14)
        os.remove(pth)
        V._P6_CACHE.clear()
        gone = V.p6_rows(props[:1], 2026, 14)
        ck("PD4 p6_rows reads each row at its own line and side off the game's filed distributions (Less the share "
           "under, More the share over, the median and n the deal's); a stat the list does not carry, a player the "
           "deal never filed, a player under the other team, a game with no file are None; a refiled distribution is "
           "read again; no file, nothing",
           r0_ok and r2_ok and rows[3] is not None and nones and alias_ok and again[0]["median"] == 400 and gone == [None]
           and V.p6_rows([], 2026, 14) == [],
           str((rows, again, gone)))

        # ---- PD6: the quick picker's box (no team sent: the name must be ONE player across the week's files) -------
        T0 = 1796500000            # before every fixture kickoff (SEA/DAL 2026-12-06 ET, WSH/PHI and PIT/HOU 12-05)
        only, why1 = V.p6_quote(2026, 14, "Sam Darnold", "pass_yd", 244.5, now=T0)   # the WSH/PHI file alone is left
        V.publish(2026, 14, "SEA", "DAL", piece, _deal(V).p6())
        V._P6_CACHE.clear()
        twice, why2 = V.p6_quote(2026, 14, "Sam Darnold", "pass_yd", 244.5, now=T0)
        # the picker's date picks the game: the same name on another day is not his
        on_day, _w = V.p6_quote(2026, 14, "SAM  DARNOLD Jr.", "pass_yd", 244.5, day="2026-12-06", now=T0)
        lamb, _w = V.p6_quote(2026, 14, "CeeDee Lamb", "rec", 7, day="2026-12-06", now=T0)          # an AWAY player
        lamb_py, why6 = V.p6_quote(2026, 14, "CeeDee Lamb", "pass_yd", 244.5, day="2026-12-06", now=T0)
        kicked, why7 = V.p6_quote(2026, 14, "Sam Darnold", "pass_yd", 244.5, day="2026-12-06", now=1796606100 + 60)
        V.week_schedule = lambda season, week: [("SEA", "DAL", 1796606100, "in", "Seahawks", "Cowboys")]
        in_play, why8 = V.p6_quote(2026, 14, "Sam Darnold", "pass_yd", 244.5, now=T0)   # ESPN says in play: refused
        V.week_schedule = lambda season, week: []
        no_sched, why9 = V.p6_quote(2026, 14, "Sam Darnold", "pass_yd", 244.5, now=T0)
        V.week_schedule = lambda season, week: [("SEA", "DAL", 1796606100, "pre", "Seahawks", "Cowboys"),
                                                ("WSH", "PHI", 1796520000, "pre", "Commanders", "Eagles")]
        td, why3 = V.p6_quote(2026, 14, "Sam Darnold", "pass_td", 1.5, now=T0)
        nob, why4 = V.p6_quote(2026, 14, "Nobody Here", "pass_yd", 244.5, now=T0)
        for nm in (V.p6_name(2026, 14, "SEA", "DAL"), V.p6_name(2026, 14, "WSH", "PHI")):
            os.remove(os.path.join(boardshare._DIR, nm + ".pkl"))
        V._P6_CACHE.clear()
        none_filed, why5 = V.p6_quote(2026, 14, "Sam Darnold", "pass_yd", 244.5, now=T0)
        import pick6_ledger
        ck("PD6 the quick picker's box reads the deep sim at the owner's own line (the owner, 2026-12-07: the "
           "searchable box showed no deep sim): Higher the share strictly over, Lower strictly under, exactly-on "
           "apart, the median and n the deal's, the game named; with no team sent a name in two simulated games is "
           "no answer (never a guess) unless the picker's date picks one (names normalised as the ledger does, an "
           "away player found); PRE-GAME only (past the kickoff, or in play by ESPN, refused); a combined or "
           "uncounted stat, a player with none of it, a player in no file, no file and no schedule each say why",
           only is not None and why1 is None and only["p_less"] == round(100 * 3 / 7, 1)
           and only["p_more"] == round(100 * 4 / 7, 1) and only["median"] == 253 and only["n"] == 7
           and only["game"] == "PHI @ WSH" and only["built_ts"] == 1796500000.5 and only["p_at"] == 0.0
           and twice is None and "more than one" in why2
           and on_day is not None and on_day["game"] == "DAL @ SEA" and on_day["p_less"] == round(100 * 3 / 7, 1)
           and lamb is not None and (lamb["p_more"], lamb["p_less"], lamb["p_at"]) == (round(100 * 2 / 7, 1),
                                                                                     round(100 * 3 / 7, 1),
                                                                                     round(100 * 2 / 7, 1))
           and lamb_py is None and "credited him with none" in why6
           and kicked is None and "has started" in why7 and in_play is None and "has started" in why8
           and no_sched is None and "schedule could not be read" in why9
           and td is None and "counts passing" in why3
           and nob is None and "not in it" in why4 and none_filed is None and "the PC builds them" in why5
           and all(k in pick6_ledger._NFL for k in V.P6_QUOTE_KEYS)
           and set(V.P6_QUOTE_KEYS.values()) == set(V.P6_STATS.values()),
           str((only, why1, why2, on_day, lamb, why6, why7, why8, why9, why3, why4, why5)))
    finally:
        V.week_schedule = saved_sched
        boardshare._DIR = saved_dir
        V._P6_CACHE.clear()
        shutil.rmtree(tmp, ignore_errors=True)

    # ---- PD5 ------------------------------------------------------------------------------------------------------
    import app as A
    import nfl_live
    saved = (nfl_live.schedule, V.p6_rows)
    nfl_live.schedule = lambda wk, ssn, seasontype=2: []
    marker = {"median": 253, "mean": 254.3, "p_side": 41.2, "p_more": 58.8, "p_less": 41.2, "n": 5000}
    V.p6_rows = lambda props, season, week: [dict(marker) for _ in props]
    try:
        served = A._nfl_props_started({"season": 2026, "week": 14, "props": [
            {"player": "Sam Darnold", "team": "SEA", "stat": "pass yds", "line": 244.5, "side": "Less", "prob": 54.4}]})
        pre = A._nfl_props_started({"season": 2026, "week": 1, "preseason": True, "props": [
            {"player": "Sam Darnold", "team": "SEA", "stat": "pass yds", "line": 244.5, "side": "Less", "prob": 54.4}]})

        def boom(*a, **k):
            raise RuntimeError("no store")
        V.p6_rows = boom
        broken = A._nfl_props_started({"season": 2026, "week": 14, "props": [
            {"player": "Sam Darnold", "team": "SEA", "stat": "pass yds", "line": 244.5, "side": "Less", "prob": 54.4}]})
    finally:
        nfl_live.schedule, V.p6_rows = saved
    js = open(os.path.join(_ROOT, "static", "app.js")).read()
    fn = js[js.index("function _nflP6Deep(p)"):js.index("function renderNFLPick6(d)")]
    ck("PD5 the route attaches the deep figures beside each row and the row's own figure is unchanged (none in the "
       "preseason, none when the read fails -- ledgered, the list still served); the list renders \"Deep sim: <side> "
       "N% · median · mean\", amber with \"leans the other side\" under 50%, and a note that its player numbers are "
       "untested and a second opinion",
       served["props"][0]["deep"] == marker and served["props"][0]["prob"] == 54.4
       and pre["props"][0]["deep"] is None and broken["props"][0]["deep"] is None
       and "Deep sim: ${escapeHtml(p.side)} ${pct}%" in fn and "median ${escapeHtml(dp.median)}" in fn
       and "mean ${escapeHtml(dp.mean)}" in fn and "const pct = Math.round(Number(dp.p_side));" in fn
       and "const against = pct < 50;" in fn and "leans the other side" in fn
       and "sim built ${escapeHtml(built)}" in fn and "mtStamp(dp.built_ts)" in fn
       and "${_nflP6Deep(p)}" in js and "never been tested against real games" in js and "A second opinion" in js,
       str((served["props"][0].get("deep"), pre["props"][0].get("deep"), broken["props"][0].get("deep"))))
    _route_checks(ck)


def _route_checks(ck):
    """PD7: the quote route attaches the deep figures (NFL, a pre-game date), says why when there are none, ledgers a
    failed read, and the box renders both sides, the median and mean, the game and an untested label."""
    import app as A
    import nfl_game_sim
    import nfl_viewer as V
    import pick6_ledger
    stub = {"sport": "nfl", "game_date": "2026-12-07", "player": "Dak Prescott", "stat": "pass_yd", "line": 251.5,
            "historical": False, "sides": {}, "verdict": {}}
    marker = {"p_more": 41.0, "p_less": 59.0, "median": 238, "mean": 240.2, "n": 5000, "built_ts": None,
              "game": "DAL @ SEA"}
    seen = []
    saved = (pick6_ledger.quote, V.p6_quote, nfl_game_sim.current_week, A._SIM_TOKEN)
    pick6_ledger.quote = lambda body, **k: dict(stub, historical=bool(body.get("past")))
    nfl_game_sim.current_week = lambda preseason=False, day=None: seen.append(day) or 13
    A._SIM_TOKEN = "guard-token"
    try:
        c = A.app.test_client()
        h = {"X-Sim-Token": "guard-token"}
        V.p6_quote = lambda season, week, player, stat, line, day=None: (
            seen.append((week, player, stat, line, day)) or (dict(marker), None))
        r = c.post("/api/pick6/quote", json={"sport": "nfl"}, headers=h).get_json()
        past = c.post("/api/pick6/quote", json={"sport": "nfl", "past": 1}, headers=h).get_json()

        def boom(*a, **k):
            raise RuntimeError("no store")
        V.p6_quote = boom
        import errlog
        noted, saved_note = [], errlog.note
        errlog.note = lambda code, *a, **k: noted.append(code)
        try:
            broken = c.post("/api/pick6/quote", json={"sport": "nfl"}, headers=h).get_json()
        finally:
            errlog.note = saved_note
    finally:
        pick6_ledger.quote, V.p6_quote, nfl_game_sim.current_week, A._SIM_TOKEN = saved
    rendered = {"skipped": True}
    node = shutil.which("node")
    if node:
        js = open(os.path.join(_ROOT, "static", "pick6quick.js")).read()
        fn = js[js.index("function _p6qEsc("):]
        fn = fn[:fn.index("\n}\n") + 3]
        deep = js[js.index("function _p6qDeep(q) {"):js.index("// His own record at this line this season")]
        code = (fn + deep + "const q = " + json.dumps(dict(stub, deep=marker)) + ";"
                "const n = " + json.dumps(dict(stub, deep=None, deep_why="no deep simulation of his game on file yet")) + ";"
                "const w = " + json.dumps(dict(stub, line=7, deep=dict(marker, p_more=40.0, p_less=42.0, p_at=18.0))) + ";"
                "console.log(JSON.stringify([_p6qDeep(q), _p6qDeep(n), _p6qDeep(Object.assign({}, q, {sport: 'nba'})),"
                " _p6qDeep(w)]));")
        try:
            out = json.loads(subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=30).stdout.strip())
            rendered = {"out": out}
        except Exception as e:
            rendered = {"error": repr(e)}
    ro = rendered.get("out") or ["", "", "x", ""]
    ck("PD7 the quick picker's quote route attaches the deep figures at the owner's line for an NFL pre-game date "
       "(the week and the day from the game's own date), none for a past date, and a failed read is said and "
       "ledgered P6Q-deep, never an error; the box shows both sides (the likelier bold), the share exactly on a "
       "whole-number line (a void), the median, the mean, the game and an untested label, says why when there is "
       "none, and shows nothing on NBA",
       r.get("deep") == marker and r.get("deep_why") is None
       and (13, "Dak Prescott", "pass_yd", 251.5, "2026-12-07") in seen and noted == ["P6Q-deep"]
       and "2026-12-07" in seen and past.get("deep") is None and past.get("deep_why") is None
       and broken.get("deep") is None and broken.get("deep_why") == "the deep sim could not be read"
       and (rendered.get("skipped") or (
           "<b>Lower 59.0%</b>" in ro[0] and "Higher 41.0%" in ro[0] and "<b>Higher" not in ro[0]
           and "median 238" in ro[0] and "mean 240.2" in ro[0] and "5,000 games of DAL @ SEA" in ro[0]
           and "untested second opinion" in ro[0] and "no deep simulation of his game on file yet" in ro[1]
           and ro[2] == "" and "exactly 251.5" not in ro[0] and "exactly 7: 18.0% (a void)" in ro[3])),
       str((r.get("deep"), r.get("deep_why"), past.get("deep"), broken.get("deep_why"), seen, rendered)))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
