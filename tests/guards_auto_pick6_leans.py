"""Guards for the Pick 6 lists (2026-11-29). The owner: the NFL Pick 6 list "sorted from highest to lowest", the
players whose game has already been played removed ("All PHI, DET, DEN, etc players have already played"), and the
list changing to NBA players when the quick picker switches to NBA. pick6_nba.leans is the NBA list (each player's
even-split line, the likelier side, Vigil's chance, games not started); /api/nfl/sim marks each week-board prop
`started` off ESPN's schedule and the page hides those and sorts the rest.

    python3 tests/guards_auto_pick6_leans.py      # exits 1 on any failed check
"""
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _market(N, P, m, rate, m_hat):
    """One market as nba_matchup publishes it: params rounded its way, its rungs at its own figures."""
    key = "min_dist6" if N._shipped(P)[1] == "m6" else "min_dist"
    nodes = N.min_nodes(m_hat, P, key)
    phi, kappa = P["disp"][m][0], P["disp"][m][1]
    sf = N.mixture_sf(N._sig(rate), N._round(m_hat, 1), nodes, phi, kappa, max(N.LINES[m]) + 1)
    return {"stat": N.STAT_NAME[m], "adjusted_mean": round(rate * m_hat, 2),
            "dist": {"family": "negbin_minutes_mixture",
                     "params": {"phi": phi, "kappa": kappa, "minutes": N._round(m_hat, 1), "rate_adj": N._sig(rate),
                                "minutes_nodes": len(nodes)}},
            "lines": [{"k": k, "p": N._round(sf[k], 4)} for k in N.LINES[m]]}


def _old_market_sf(Q, mk, kmax_min, P):
    """The three-way rebuild exactly as price() ran it before 2026-11-29 (every minutes variant rebuilt, even two
    that share their nodes) -- frozen here so the de-duplicated helper is held to it."""
    prm = ((mk or {}).get("dist") or {}).get("params") or {}
    rate, mins, phi, kappa = prm.get("rate_adj"), prm.get("minutes"), prm.get("phi"), prm.get("kappa")
    rungs = [ln for ln in mk.get("lines") or [] if isinstance(ln.get("p"), (int, float))]
    if not rungs:
        return None, "no rungs"
    kmax = max(int(kmax_min), max(int(ln["k"]) for ln in rungs) + 1)
    best = None
    for mm in sorted({float(mins), float(mins) - 0.05, float(mins) + 0.0499}):
        nodes = Q.nodes_for(mm, P)
        if prm.get("minutes_nodes") and len(nodes) != int(prm["minutes_nodes"]):
            continue
        sf_c = Q.mixture_sf(float(rate), float(mins), nodes, float(phi), float(kappa), kmax)
        err = max(abs(sf_c[int(ln["k"])] - float(ln["p"])) for ln in rungs)
        if best is None or err < best[0]:
            best = (err, sf_c)
    if best is None:
        return None, "nodes"
    if best[0] > Q.REPRO_TOL:
        return None, "repro"
    return best[1], None


def run(ck):
    import boardshare
    import nba_matchup as N
    import pick6_ledger as L
    import pick6_nba as Q
    P = N.params()
    rng = random.Random(29)

    # ---- P6L1: the shared rebuild, de-duplicated, is the old three-way loop exactly -------------------------------
    bins = [b["lo"] for b in P["min_dist6" if N._shipped(P)[1] == "m6" else "min_dist"]][1:]
    same, refused_same, n = True, True, 0
    for i in range(160):
        m = rng.choice(["pts", "reb", "ast", "tpm", "pra"])
        # a third of the minutes within 0.05 of a bin edge: where the variants' nodes differ
        mins = (rng.choice(bins) + rng.uniform(-0.05, 0.05)) if i % 3 == 0 else rng.uniform(6, 40)
        mk = _market(N, P, m, rng.uniform(0.03, 0.9), max(1.0, mins))
        if i % 11 == 0:
            mk["dist"]["params"]["rate_adj"] *= 1.3            # tampered: both must refuse
        for kmin in (2, 30):
            a, b = Q._market_sf(mk, kmin, P), _old_market_sf(Q, mk, kmin, P)
            n += 1
            same &= (a[0] == b[0])
            refused_same &= ((a[0] is None) == (b[0] is None))
    ck("P6L1 the quick picker's rebuild now rebuilds each distinct minutes-node set once (two of the three variants "
       "usually share a bin) and returns the old three-way loop's survival function EXACTLY, and refuses exactly "
       "where it refused (160 random markets, a third within 0.05 minutes of a bin edge, some tampered)",
       same and refused_same, f"{n} comparisons")

    # ---- P6L2: the NBA leans list -------------------------------------------------------------------------------
    now = time.time()
    g1 = {"game_id": "601", "start_ts": now + 3600, "label": "BOS @ NYK"}
    g2 = {"game_id": "602", "start_ts": now - 120, "label": "LAL @ GSW"}           # under way: never listed
    players = []
    for gid, team, opp in (("601", "NYK", "BOS"), ("601", "BOS", "NYK"), ("602", "GSW", "LAL")):
        for j in range(5):
            mins = rng.uniform(16, 37)
            rates = {"pts": rng.uniform(0.35, 0.85), "reb": rng.uniform(0.1, 0.35), "ast": rng.uniform(0.05, 0.3),
                     "tpm": rng.uniform(0.02, 0.11)}
            mks = [_market(N, P, m, r, mins) for m, r in rates.items()]
            mks.append(_market(N, P, "pra", rates["pts"] + rates["reb"] + rates["ast"], mins))
            players.append({"name": f"{team} Player {'ABCDE'[j]}", "team": team, "opp": opp, "pos": "G",
                            "game_id": gid, "status": {"value": "questionable" if j == 1 else "active"},
                            "markets": mks})
    players.append({"name": "Ruled Out", "team": "NYK", "opp": "BOS", "pos": "C", "game_id": "601",
                    "status": {"value": "out"}, "markets": []})
    bench = _market(N, P, "pts", 0.3, 9.0)                         # a 2.7-point bench line: under the floor
    players.append({"name": "Bench Guy", "team": "BOS", "opp": "NYK", "pos": "G", "game_id": "601",
                    "status": {"value": "active"}, "markets": [bench]})
    idx = {"players": [dict({k: v for k, v in p.items() if k != "markets"}, markets=[
        {"stat": m["stat"], "adjusted_mean": m["adjusted_mean"], "lines": []} for m in p["markets"]]) for p in players],
           "games": [g1, g2]}
    store = {"matchups_nba_2026-11-29": (idx, 300.0),
             "matchups_nba_2026-11-29_g601": ({"players": [p for p in players if p["game_id"] == "601"]}, 300.0),
             "matchups_nba_2026-11-29_g602": ({"players": [p for p in players if p["game_id"] == "602"]}, 300.0)}
    reads = []

    def get(name, max_age=None):
        reads.append(name)
        return store.get(name, (None, None))
    saved_get = boardshare.get
    boardshare.get = get
    Q._LEANS.clear()
    try:
        d = Q.leans("2026-11-29", now)
        piece_reads = sum(1 for r in reads if "_g6" in r)
        d_again = Q.leans("2026-11-29", now + 5)
        piece_reads_again = sum(1 for r in reads if "_g6" in r) - piece_reads
        rows = d["rows"]
        agree, even = True, True
        for r in rows:
            pq = Q.price("2026-11-29", {"player": r["player"], "stat": r["stat"], "stat_label": r["stat"],
                                        "line": r["line"], "side": r["side"], "kind": "full"}, now, L._norm)
            agree &= pq[0] is not None and abs(round(100 * pq[0], 1) - r["prob"]) < 1e-9
            mk = next(m for p in players if p["name"] == r["player"] for m in p["markets"]
                      if m["stat"] == Q.STAT_MARKET[r["stat"]])
            sf = Q._market_sf(mk, int(2 * mk["adjusted_mean"]) + 4, P)[0]
            k_best = min(range(len(sf) - 1), key=lambda j: (abs(sf[j + 1] - 0.5), j))
            even &= r["line"] == k_best + 0.5
        later = Q.leans("2026-11-29", now + 7200)                  # g1 has tipped off since the build
        none = Q.leans("2026-11-30", now)
    finally:
        boardshare.get = saved_get
        Q._LEANS.clear()
    probs = [r["prob"] for r in rows]
    ck("P6L2 the NBA list: highest modeled chance first; each player's line is the half point where the engine's "
       "split is nearest even, its figure the quick picker's own at that line and side (Check agrees to the digit); "
       "points, rebounds, assists, threes and PRA only, inside the NFL list's 52-90% band; a started game, a player "
       "ruled out and a line under its projection floor are left off; a questionable player keeps his tag; the "
       "second read inside ten minutes reads no game piece; a game that tips off after the build drops at the next "
       "read; a date with no board says so",
       rows and probs == sorted(probs, reverse=True) and agree and even
       and all(r["game_id"] == "601" for r in rows) and {r["stat"] for r in rows} <= {s for s, _f in Q.LEAN_STATS}
       and all(52.0 <= r["prob"] <= 90.0 for r in rows)
       and not any(r["player"] in ("Ruled Out", "Bench Guy") for r in rows)
       and any(r["status"] == "questionable" for r in rows) and d["started_games"] == 1 and d["games"] == 2
       and piece_reads == 1 and piece_reads_again == 0 and d_again["rows"] == rows
       and later["rows"] == [] and "started" in later["why"] and "no NBA matchup board" in none["why"],
       str([probs[:6], agree, even, piece_reads, piece_reads_again, later.get("why"), none.get("why")]))

    # ---- P6L3: the NFL week board as served marks each prop started -------------------------------------------
    import app as A
    import nfl_dfs_sim
    import nfl_game_sim
    import nfl_live
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(t))   # noqa: E731
    sched = [{"home": "DAL", "away": "DET", "date": iso(now - 3 * 86400), "state": "post"},
             {"home": "BUF", "away": "KC", "date": iso(now + 3 * 3600), "state": "pre"},
             {"home": "WSH", "away": "NYG", "date": iso(now + 3600), "state": "pre"},      # ESPN writes WSH
             {"home": "CIN", "away": "NO", "date": iso(now - 600), "state": "pre"}]       # kicked off; state stale
    props = [{"player": p, "team": t, "stat": "rec yds", "line": 50.5, "side": "More", "prob": pr, "proj": 55.0,
              "matchup": "x"} for p, t, pr in (("A", "DET", 70.0), ("B", "BUF", 55.0), ("C", "WAS", 60.0),
                                               ("D", "CIN", 65.0), ("E", "SEA", 58.0))]
    board = {"season": 2026, "week": 12, "games": [{"label": "x", "players": []}], "props": props, "preseason": False}
    calls = []
    saved = (nfl_dfs_sim.board, nfl_live.schedule, nfl_game_sim.current_week, A._SIM_TOKEN)

    def fake_board(week=1, preseason=False):
        calls.append(week)
        return board
    nfl_dfs_sim.board = fake_board
    nfl_live.schedule = lambda wk, ssn, seasontype=2: sched
    nfl_game_sim.current_week = lambda preseason=False, day=None: 12
    A._SIM_TOKEN = "guard-token"
    try:
        c = A.app.test_client()
        r = c.get("/api/nfl/sim?week=12", headers={"X-Sim-Token": "guard-token"})
        r_auto = c.get("/api/nfl/sim", headers={"X-Sim-Token": "guard-token"})
        r_nl = c.get("/api/pick6/leans?sport=nfl", headers={"X-Sim-Token": "guard-token"})
    finally:
        nfl_dfs_sim.board, nfl_live.schedule, nfl_game_sim.current_week, A._SIM_TOKEN = saved
    st = {p["player"]: p.get("started") for p in (r.get_json() or {}).get("props") or []}
    src = open(os.path.join(_ROOT, "nfl_dfs_sim.py")).read()
    ck("P6L3 /api/nfl/sim marks each week-board prop started by its team's kickoff in ESPN's schedule (a finished "
       "game, and one past its kickoff whose cached state still says pre, are started; Sleeper's WAS matches ESPN's "
       "WSH; a team not on the schedule is unknown, never hidden), on a COPY -- the cached board is never changed; "
       "week 0 / no week is the first week with games still to play; the board keeps PROPS_KEPT (400) leans, not 80; "
       "the leans route is NBA's",
       st == {"A": True, "B": False, "C": False, "D": True, "E": None} and "started" not in props[0]
       and calls == [12, 12] and r_auto.status_code == 200 and nfl_dfs_sim.PROPS_KEPT == 400
       and '"props": props[:PROPS_KEPT]' in src and r_nl.status_code == 400, str([st, calls]))
    import calendar
    k_of = lambda g: calendar.timegm(time.strptime(g["date"], "%Y-%m-%dT%H:%MZ"))   # noqa: E731
    ko = {p["player"]: p.get("kickoff") for p in (r.get_json() or {}).get("props") or []}
    ck("P6L3b each served prop carries its team's kickoff (epoch seconds, ESPN's schedule; None where the schedule "
       "cannot say) so the page re-hides a game at kickoff on a list it fetched earlier (2026-12-07: a list loaded "
       "before Sunday's games kept them all day); on the copy only",
       ko == {"A": k_of(sched[0]), "B": k_of(sched[1]), "C": k_of(sched[2]), "D": k_of(sched[3]), "E": None}
       and "kickoff" not in props[0], str(ko))

    # ---- P6L4: the page --------------------------------------------------------------------------------------
    js = open(os.path.join(_ROOT, "static", "app.js")).read()
    qjs = open(os.path.join(_ROOT, "static", "pick6quick.js")).read()
    css = open(os.path.join(_ROOT, "static", "style.css")).read()
    out = _run_render(js)
    ck("P6L4 the NFL Pick 6 list, RUN in node off app.js's own renderNFLPick6: the started props are gone and "
       "counted, the rest highest modeled chance first, 50 shown, every board string escaped, and the stat filter "
       "narrows it; the Sim view asks for week 0 until the owner picks a week",
       out.get("ok") is True or out.get("skipped") is True, str(out))
    g6 = out.get("p6games") or {}
    ck("P6L9 the NFL list's games checklist (2026-12-07, the owner: just tonight's game while next Sunday's fill the "
       "list), RUN in node off renderNFLPick6: every game still to kick off listed and ticked; unticking one leaves its "
       "props out (counted, the box reads 1 of 2), kept per season and week in storage and read back on a new visit, "
       "another week starts all ticked and returning keeps the stored week's ticks; None shows nothing and says so; "
       "All brings the 50 back; a list fetched before a kickoff hides that game by the page's own clock (its `kickoff`), "
       "from the rows and the checklist alike; the chosen stat survives None and a tick (applied while a ticked game "
       "carries it)",
       out.get("skipped") is True or (
           g6.get("gamesListed") == ["KC @ BUF", "x"]
           and g6.get("unticked", {}).get("games") == ["x"] and g6["unticked"].get("n") == 2
           and g6["unticked"].get("note") is True and g6["unticked"].get("box") is True
           and json.loads(g6["unticked"].get("stored") or "{}") == {"key": "2026-13", "off": ["KC @ BUF"]}
           and g6.get("reread") == ["x"] and g6.get("nextWeek") == 50 and g6.get("backTo13") == ["x"]
           and g6.get("none") == {"n": 0, "msg": True, "box": True} and g6.get("allBack") == 50
           and g6.get("byClock") == {"rows": ["NEW @ GAME"], "note": True, "listed": ["NEW @ GAME"]}
           and g6.get("statKept") == {"chosen": "rec yds", "stats": ["rec yds"]}), str(g6))
    lean_pick = _run_lean_rows(qjs)
    ck("P6L7 one pick a player on both lists (Pick6 takes one; the owner, 2026-11-29): the NFL list keeps a player's "
       "best prop only (P6L4's harness: DUP's 89.85% receiving yards shown once, his 89.8% receptions not), and the "
       "NBA rows, run in node off pick6quick.js's own _p6qLeanRows, keep each player's first (best) row, per stat "
       "when the filter picks one",
       lean_pick.get("ok") is True or lean_pick.get("skipped") is True, str(lean_pick))
    html = open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8").read()
    nfl_q = re.search(r'<div id="p6QuickNFL"[^>]*>', html).group(0)
    ck("P6L5 each sport's Pick 6 is on its own page (2026-12-03): the NBA picker shows the NBA list in its card "
       "(/api/pick6/leans) on the NBA page's Pick 6 view, the NFL picker is NFL only (no switch to NBA, so no NBA "
       "list under the NFL heading); a lean's Check fills the player, the prop and Vigil's line and prices it; the "
       "rows keep their Higher/Lower tag clear of the name on a phone",
       "/api/pick6/leans?sport=nba" in qjs and "function _p6qSwap(id)" in qjs and "function p6qSportOf(id)" in qjs
       and 'data-p6qact="leancheck"' in qjs and "await _p6qCheck(id)" in qjs
       and 'data-sport="nfl"' in nfl_q and "data-switch" not in nfl_q
       and 'if (typeof p6qShow === "function") p6qShow($("p6QuickNBA"));' in js
       and 'p6qSportOf("p6QuickNFL")' not in js and "sel.dataset.userSet" in js
       and "#nflSimBox.p6q-nba #nflSimResults" in css and ".p6row.p6row-nfl { grid-template-columns: 70px 1fr auto; }" in css
       and not re.search(r"\son[a-z]+=", qjs))
    load = re.search(r"async function loadNFLSim\(attempt, quiet\) \{[\s\S]*?\n\}\n", js)
    load = load.group(0) if load else ""
    ck("P6L10 the list refreshes itself without losing a newer choice (2026-12-07): only the latest request lands "
       "(a generation stamp checked after the fetch and in the catch), a retry timer from an older request never "
       "fires, a quiet refresh that misses keeps the list on screen, a view opened again past 15 minutes refreshes "
       "behind the old list, and the tab coming back redraws the list by the clock",
       "const gen = ++_nflSimGen;" in load and load.count("if (gen !== _nflSimGen") == 2
       and load.count("setTimeout(() => { if (gen === _nflSimGen) loadNFLSim(attempt + 1); }, 6000)") == 2
       and "setTimeout(() => loadNFLSim(" not in load and "if (quiet && _nflSimData) return;" in load
       and "if (!attempt && !quiet) box.innerHTML" in load and "_nflSimAt = Date.now();" in load
       and "if (Date.now() - _nflSimAt > 15 * 60e3) loadNFLSim(0, true);" in js
       and "if (_nflSimData && nsr && nsr.offsetParent !== null) initNFLSim();" in js, load[:200])
    _rec_checks(ck)
    _tested_checks(ck)


def _tested_checks(ck):
    """P6L8: the tested hit rate beside each NFL list row -- the week board's own calls like it, scored on 257 real
    games -- read off the test's own table, its definition pinned beside the number."""
    import pick6_ledger as L
    ev = json.load(open(L.TESTED_EVAL))
    src = open(os.path.join(_ROOT, "research", "nfl_discrete_alloc_eval.py")).read()
    rel = {st: ev["lines"]["legacy"][st]["reliability"] for st in ("rec", "rec_yd", "rush_yd", "pass_yd")}
    at_bins = all(abs(L.tested_rate(lab, "More", 100 * b["mean_p"]) - 100 * b["hit"]) < 0.051
                  for lab, st in L.LIST_STAT.items() for b in rel[st] if b["n"])
    sides = all(abs(L.tested_rate(lab, "Less", 100 * (1 - b["mean_p"])) - 100 * (1 - b["hit"])) < 0.051
                for lab, st in L.LIST_STAT.items() for b in rel[st] if b["n"])
    b6, b7 = rel["rec_yd"][6], rel["rec_yd"][7]
    mid = (b6["mean_p"] + b7["mean_p"]) / 2
    interp = abs(L.tested_rate("rec yds", "More", 100 * mid) - 100 * (b6["hit"] + b7["hit"]) / 2) < 0.051
    flat = L.tested_rate("receptions", "More", 99.9) == round(100 * rel["rec"][-1]["hit"], 1)
    import app as A
    import nfl_live
    saved = nfl_live.schedule
    nfl_live.schedule = lambda wk, ssn, seasontype=2: []
    try:
        served = A._nfl_props_started({"season": 2026, "week": 4, "preseason": True, "props": [
            {"player": "X", "team": "BUF", "stat": "rec yds", "line": 54.5, "side": "More", "prob": 75.0}]})
    finally:
        nfl_live.schedule = saved
    ck("P6L8 the tested hit rate (the owner, 2026-11-29: shown the week board's figures run too extreme, \"is there "
       "anything we can do about it now\" -- \"sure\"): each NFL list row carries the share of the week board's calls "
       "like it that hit in the 257-game test, read off that test's own table (lines.legacy.<stat>.reliability: the "
       "board's P(stat > L) on a grid of half lines around the projection, against whether it went over) -- exactly "
       "the table at every bin, its complement for Less, linear between bins, flat past the ends, None for a stat the "
       "test did not score; the route attaches it beside the figure, which never moves",
       ev["meta"]["games"] == 257 and "prob[p][s].add(float((c[s] > L).mean()), 1 if act[s] > L else 0)" in src
       and "def _lines(stat, mean):" in src and at_bins and sides and interp and flat
       and L.tested_rate("fantasy pts", "More", 60) is None
       and served["props"][0]["tested"] == L.tested_rate("rec yds", "More", 75.0) and served["props"][0]["prob"] == 75.0,
       str([at_bins, sides, interp, flat, served["props"][0].get("tested")]))


def _rec_checks(ck):
    """P6L6: his record on each list row's side of its line (the owner: "the number of games he's gotten under 4
    receptions if it's a point 5 number round up")."""
    import deep_cache
    import pick6_ledger as L
    import pick6_nba as Q
    logs = {1: {"greg dulcich": ["MIA", {"rec": 2.0, "rec_yd": 18.0}]},
            2: {"greg dulcich": ["MIA", {"rec": 5.0, "rec_yd": 61.0}], "chris olave": ["NO", {"rec": 6.0}]},
            3: {"greg dulcich": ["MIA", {"rec": 3.0, "rec_yd": 30.0}]}}
    saved_load = deep_cache.load
    deep_cache.load = lambda key, max_age=None: next(
        ((v, 1.0) for w, v in logs.items() if key == L.NFL_LOG_KEY.format(season=2026, week=w)), (None, None))
    L._LIST_REC.clear()
    try:
        props = [{"player": "Greg Dulcich", "stat": "receptions", "line": 3.5, "side": "Less"},
                 {"player": "Greg Dulcich", "stat": "receptions", "line": 3.5, "side": "More"},
                 {"player": "Greg Dulcich", "stat": "rec yds", "line": 34.5, "side": "Less"},
                 {"player": "Nobody Here", "stat": "receptions", "line": 3.5, "side": "Less"},
                 {"player": "Greg Dulcich", "stat": "fantasy pts", "line": 3.5, "side": "Less"}]
        recs = L.nfl_list_records(props, 2026, 4)
        import app as A
        import nfl_live
        saved_sched = nfl_live.schedule
        nfl_live.schedule = lambda wk, ssn, seasontype=2: []
        try:
            served = A._nfl_props_started({"season": 2026, "week": 4, "props": [dict(props[0], team="MIA")]})
            pre = A._nfl_props_started({"season": 2026, "week": 4, "preseason": True,
                                        "props": [dict(props[0], team="MIA")]})
        finally:
            nfl_live.schedule = saved_sched
    finally:
        deep_cache.load = saved_load
        L._LIST_REC.clear()
    # the NBA rows: the count off the market's own season values, the quick picker's side_count
    import nba_matchup as N
    P = N.params()
    now = time.time()
    mk = _market(N, P, "tpm", 0.035, 33.0)              # a 1.2-a-game shooter: threes lean past the 52% band
    mk["season_values"] = [0.0, 2.0, 1.0, 3.0, 1.0, 0.0, 2.0]
    pl = {"name": "Record Guy", "team": "NYK", "opp": "BOS", "pos": "G", "game_id": "701",
          "status": {"value": "active"}, "markets": [mk]}
    import boardshare
    st = {"matchups_nba_2026-11-29": ({"players": [dict(pl, markets=[])], "games": [
        {"game_id": "701", "start_ts": now + 3600, "label": "BOS @ NYK"}]}, 60.0),
          "matchups_nba_2026-11-29_g701": ({"players": [pl]}, 60.0)}
    saved_get = boardshare.get
    boardshare.get = lambda name, max_age=None: st.get(name, (None, None))
    Q._LEANS.clear()
    try:
        rows = Q.leans("2026-11-29", now)["rows"]
    finally:
        boardshare.get = saved_get
        Q._LEANS.clear()
    nba_ok = bool(rows) and all(r["rec"] == L.side_count(mk["season_values"], r["line"], r["side"]) for r in rows)
    # the words: a .5 line reads as the whole number past it
    words = {}
    node = shutil.which("node")
    if node:
        qsrc = open(os.path.join(_ROOT, "static", "pick6quick.js")).read()
        fn = re.search(r"function p6qRecText\(side, line, rec\) \{[\s\S]*?\n\}\n", qsrc).group(0)
        cases = [["Less", 3.5, {"n": 10, "hit": 7}], ["More", 3.5, {"n": 10, "hit": 3}],
                 ["Less", 54.5, {"n": 9, "hit": 5}], ["More", 4, {"n": 8, "hit": 2}], ["Less", 3.5, {"n": 0, "hit": 0}]]
        res = subprocess.run([node, "-e", fn + "console.log(JSON.stringify(" + json.dumps(cases)
                              + ".map((c) => p6qRecText(c[0], c[1], c[2]))));"], capture_output=True, text=True, timeout=30)
        words = {"out": json.loads(res.stdout.strip() or "null")}
    else:
        words = {"skipped": True}
    ck("P6L6 each list row carries his record this season on its own side of its line: Greg Dulcich's 2, 5, 3 "
       "receptions are under 4 in 2 of 3 and 4+ in 1 of 3 (a .5 line read as the whole number past it), his "
       "receiving yards counted the same way, a player with no stored game and a stat the list does not carry get "
       "nothing; /api/nfl/sim attaches it (regular season only); the NBA rows count the board's own season values "
       "exactly as the quick picker does",
       recs == [{"n": 3, "hit": 2}, {"n": 3, "hit": 1}, {"n": 3, "hit": 2}, None, None]
       and served["props"][0]["rec"] == {"n": 3, "hit": 2} and pre["props"][0]["rec"] is None and nba_ok
       and (words.get("skipped") or words.get("out") == ["under 4 in 7 of 10 games", "4+ in 3 of 10 games",
                                                         "under 55 in 5 of 9 games", "over 4 in 2 of 8 games", ""]),
       str([recs, served["props"][0].get("rec"), pre["props"][0].get("rec"), nba_ok, words]))


_HARNESS = r"""
const src = require('fs').readFileSync(process.argv[process.argv.length - 1], 'utf8');
const pick = (re) => { const m = src.match(re); if (!m) throw new Error('missing ' + re); return m[0]; };
const code = [
  pick(/function escapeHtml\(x\) \{[\s\S]*?\n\}\n/),
  pick(/const NFL_WEEK_PROP_CAVEAT = [^\n]*\n/),
  pick(/function _nflWeekCaveat\(text\) \{[\s\S]*?\n\}\n/),
  pick(/let _nflP6Stat = "";\n/),
  pick(/let _nflP6Sort = "vigil";\n/),
  pick(/const _NFL_P6_TESTED_NOTE = [^\n]*\n/),
  pick(/const _NFL_P6_DEEP_NOTE = [^\n]*\n/),
  pick(/function _nflP6Deep\(p\) \{[\s\S]*?\n\}\n/),
  pick(/let _nflP6Off = null;[^\n]*\n/),
  pick(/let _nflP6GamesOpen = true;\n/),
  pick(/function _nflP6OffFor\(d\) \{[\s\S]*?\n\}\n/),
  pick(/function _nflP6OffSave\(\) \{[\s\S]*?\n\}\n/),
  pick(/function renderNFLPick6\(d\) \{[\s\S]*?\n\}\n/),
].join('\n');
const els = {};
const $ = (id) => (els[id] = els[id] || { innerHTML: '', on: {}, addEventListener(t, f) { this.on[t] = f; } });
const store = {}; const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const props = [];
for (let i = 0; i < 70; i++) props.push({ player: 'P' + i, team: 'BUF', tested: 40 + i * 0.5, stat: i % 2 ? 'rec yds' : 'receptions', line: 4.5,
  side: i % 3 ? 'More' : 'Less', prob: Math.round((52 + ((i * 37) % 380) / 10) * 10) / 10, proj: 4, matchup: 'KC @ BUF', started: false });
for (let i = 0; i < 6; i++) props.push({ player: 'GONE' + i, team: 'DET', stat: 'rec yds', line: 50.5, side: 'More', prob: 89.9,
  proj: 60, matchup: 'DET @ DAL', started: true });
props.push({ player: '<img src=x>', team: 'SEA', stat: 'receptions', line: 2.5, side: 'Less', prob: 52.1, proj: 2, matchup: 'x', started: null });
props.push({ player: 'DUP', team: 'NE', stat: 'receptions', line: 4.5, side: 'Less', prob: 89.8, proj: 4, matchup: 'x', started: false });
props.push({ player: 'DUP', team: 'NE', stat: 'rec yds', line: 40.5, side: 'Less', prob: 89.85, proj: 38, matchup: 'x', started: false });
new Function('$', 'props', 'localStorage', 'store', code + '\nrenderNFLPick6({ props });\n' +
  'const html = $("nflSimResults").innerHTML;\n' +
  'const probs = [...html.matchAll(/<b>([0-9.]+)%<\\/b>/g)].map((m) => parseFloat(m[1]));\n' +
  'const sorted = probs.every((p, i) => i === 0 || probs[i - 1] >= p);\n' +
  'const recOnly = (() => { _nflP6Stat = "rec yds"; renderNFLPick6({ props }); const h = $("nflSimResults").innerHTML; _nflP6Stat = ""; return [...h.matchAll(/p6stat">([^<·]+) ·/g)].map((m) => m[1].trim()); })();\n' +
  'const byTested = (() => { _nflP6Sort = "tested"; renderNFLPick6({ props }); const h = $("nflSimResults").innerHTML; _nflP6Sort = "vigil"; return [...h.matchAll(/tested ([0-9]+)%/g)].map((m) => parseInt(m[1], 10)); })();\n' +
  // P6L9: the games checklist -- untick a game (its props leave), None (nothing shown, the list says so), All, kept
  // per season and week in storage (a new visit reads it back), a different week starts every game ticked
  'const rowsOf = (h) => [...h.matchAll(/p6game">([^<]*)</g)].map((m) => m[1]);\n' +
  'const gamesListed = [...$("nflSimResults").innerHTML.matchAll(/data-p6game="([^"]*)"/g)].map((m) => m[1]);\n' +
  'const W = { props, season: "2026", week: 13 };\n' +
  'renderNFLPick6(W); $("nflP6Games").on.change({ target: { dataset: { p6game: "KC @ BUF" }, checked: false } });\n' +
  'const h1 = $("nflSimResults").innerHTML; const unticked = { games: [...new Set(rowsOf(h1))], n: rowsOf(h1).length, note: /70 props on unticked games left out/.test(h1), box: /\\(1 of 2 ticked\\)/.test(h1), stored: store["vigil.nflP6Off"] };\n' +
  '_nflP6Off = null; renderNFLPick6(W); const reread = [...new Set(rowsOf($("nflSimResults").innerHTML))];\n' +
  'renderNFLPick6({ props, season: "2026", week: 14 }); const nextWeek = rowsOf($("nflSimResults").innerHTML).length;\n' +
  'renderNFLPick6(W); const backTo13 = [...new Set(rowsOf($("nflSimResults").innerHTML))];\n' +
  'renderNFLPick6(W); let ev = { target: { dataset: { p6games: "none" } }, preventDefault() {} }; $("nflP6Games").on.click(ev);\n' +
  'const h2 = $("nflSimResults").innerHTML; const none = { n: rowsOf(h2).length, msg: /No game ticked: tick one above/.test(h2), box: /\\(0 of 2 ticked\\)/.test(h2) };\n' +
  '_nflP6Stat = "rec yds"; renderNFLPick6(W); $("nflP6Games").on.change({ target: { dataset: { p6game: "KC @ BUF" }, checked: true } });\n' +
  'const statKept = { chosen: _nflP6Stat, stats: [...new Set([...$("nflSimResults").innerHTML.matchAll(/p6stat">([^<·]+) ·/g)].map((m) => m[1].trim()))] }; _nflP6Stat = "";\n' +
  '$("nflP6Games").on.click({ target: { dataset: { p6games: "all" } }, preventDefault() {} }); const allBack = rowsOf($("nflSimResults").innerHTML).length;\n' +
  'const kp = [{ player: "KICKED", team: "AAA", stat: "receptions", line: 2.5, side: "More", prob: 70, proj: 3, matchup: "OLD @ GAME", started: false, kickoff: 1000 },\n' +
  '  { player: "LATER", team: "BBB", stat: "receptions", line: 2.5, side: "More", prob: 60, proj: 3, matchup: "NEW @ GAME", started: false, kickoff: Math.floor(Date.now() / 1000) + 3600 }];\n' +
  'renderNFLPick6({ props: kp, season: "2026", week: 13 }); const hk = $("nflSimResults").innerHTML;\n' +
  'const byClock = { rows: rowsOf(hk), note: /1 props on games already kicked off are hidden/.test(hk), listed: [...hk.matchAll(/data-p6game="([^"]*)"/g)].map((m) => m[1]) };\n' +
  'const p6games = { gamesListed, unticked, reread, nextWeek, backTo13, none, statKept, allBack, byClock };\n' +
  'console.log(JSON.stringify({ p6games, byTested, n: probs.length, sorted, top: probs[0], gone: /GONE/.test(html), hiddenNote: /6 props on games already kicked off are hidden/.test(html), escaped: !/<img src=x>/.test(html), recOnly: [...new Set(recOnly)], dup: (html.match(/>DUP </g) || []).length, dupBest: /DUP <span class="p6stat">rec yds/.test(html) }));'
)($, props, localStorage, store);
"""


def _run_lean_rows(qjs):
    node = shutil.which("node")
    if not node:
        return {"skipped": True}
    fn = re.search(r"function _p6qLeanRows\(s\) \{[\s\S]*?\n\}\n", qjs).group(0)
    rows = [{"player": "A", "team": "X", "stat": "tpm", "prob": 70}, {"player": "B", "team": "Y", "stat": "reb", "prob": 65},
            {"player": "A", "team": "X", "stat": "ast", "prob": 60}, {"player": "A", "team": "Z", "stat": "pts", "prob": 58},
            {"player": "B", "team": "Y", "stat": "ast", "prob": 55}]
    code = ("const _P6Q_LEAN_SHOW = 50;" + fn + "const L = " + json.dumps({"rows": rows}) + ";"
            "console.log(JSON.stringify([_p6qLeanRows({ leans: L, leanStat: '' }).map((r) => r.player + r.stat),"
            "_p6qLeanRows({ leans: L, leanStat: 'ast' }).map((r) => r.player + r.stat)]));")
    try:
        out = json.loads(subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=30).stdout.strip())
    except Exception as e:
        return {"error": repr(e)}
    return {"ok": out == [["Atpm", "Breb", "Apts"], ["Aast", "Bast"]], "out": out}


def _run_render(js_src):
    node = shutil.which("node")
    if not node:
        return {"skipped": True, "why": "no node on this machine"}
    js = os.path.join(_ROOT, "static", "app.js")
    try:
        res = subprocess.run([node, "-e", _HARNESS, "--", js], capture_output=True, text=True, timeout=60)
        got = json.loads(res.stdout.strip().splitlines()[-1])
    except Exception as e:
        return {"error": repr(e)}
    ok = (got["n"] == 50 and got["sorted"] and not got["gone"] and got["hiddenNote"] and got["escaped"]
          and got["recOnly"] == ["rec yds"] and got["dup"] == 1 and got["dupBest"] and math.isclose(got["top"], 89.85)
          and len(got["byTested"]) == 50 and got["byTested"] == sorted(got["byTested"], reverse=True)
          and got["byTested"][0] == 75)                 # P69's 74.5, shown whole
    week0 = "const wk = userPicked ? sel.value : 0;" in js_src and "if (d.week && sel && !userPicked) sel.value = d.week;" in js_src
    return dict(got, ok=ok and week0, week0=week0)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
