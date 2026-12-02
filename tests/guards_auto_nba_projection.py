"""Guards for the NBA projection audit (2026-12-02; research/reports/nba_projection_audit.md). The owner, 2026-12-01:
the Matchups and Injury screens showed different points for the same players (Deni Avdija 24.0 vs 21.23), the
Injury screen gave Minnesota +3.25 points over seven teammates for four players out, opposing absences read "no
measured effect", and players ESPN listed OUT kept big projections on the Matchups screen.

Each check pins a DEFINITION the audit rests on, on a synthetic league (tests/guards_nba_matchup.py's fixture) built
through the production code -- nba_matchup.board, matchups.publish, the readers:

  NP1  ESPN's word -> a status level; a suspension / out-for-season is OUT (it read "unknown" and was priced)
  NP2  a game whose injury report was NOT read leaves its players "unknown", never "active"
  NP3  the published injury_context IS what rung 6 applied: counted = the rotation's absences, a long absence and a
       doubtful player not counted (with why), one multiplier for the whole team, equal to every factor row's
  NP4  the audit's discriminator: a STATUS change moves every teammate's mean by the same factor (minutes unmoved);
       a BOOK change moves teammates by different factors
  NP5  every NBA screen reads one figure: the index, the piece, the injury list, the Pick 6 players list, the leans
       and the canonical records agree for the same build, and each names that build
  NP6  the canonical record: its metadata, OUT players without a projection, rung 6 removable exactly
       (without_teammates_out equals the board built with nobody out) and never applied twice
  NP7  the lineup gate: OUT never enters a new lineup, doubtful / questionable / unknown / stale only when confirmed
  NP8  for_pool: a pool player under the board's minutes floor is projected with the BOARD's status read and agrees
       with the board on a player it holds; an OUT player is blocked
  NP9  the Pick 6 quote says OUT for a player ruled out, and names a doubtful player's status on his figure
  NP10 the screens draw it: status flags, the projection source, the build line, "not modelled"
  NP11 a tuned stat is still priced on Pick 6, at the tab's tuned figure (review F3)
  NP12 an NFL Doubtful flags DOUBTFUL with its pricing unchanged (review F4)
  (review F1 is in NP6 -- the distribution loses rung 6 too; F2 in NP7 -- no read time is no trust)

    python3 tests/guards_auto_nba_projection.py      # exits 1 on any failed check
"""
import math
import os
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATE = "2024-11-16"


def _nm(pid):
    """A synthetic player's name in LETTERS: the engine matches names letters-only (kalshi_nfl._norm), so the
    fixture's "Player 1002" and "Player 1003" are one key -- every name here is distinct after normalization."""
    return "Player " + "".join("abcdefghij"[int(c)] for c in str(pid))


def _league(drop_after="2024-11-06", extra_day=False):
    """The synthetic league with player 1001 (AAA) gone after `drop_after` -- a long absence -- and, with
    extra_day, one more AAA game on 2024-11-15 (a book that holds one game more)."""
    import guards_nba_matchup as G
    entries = G.synthetic_league()
    for e in entries:
        e["names"] = {pid: _nm(pid) for pid in e["players"]}
        if drop_after and e["day"] > drop_after:
            e["players"].pop(1001, None)
    if extra_day:
        last = [e for e in entries if "AAA" in (e["home"], e["away"])][-1]
        import copy
        e2 = copy.deepcopy(last)
        # the same lines again, one game later: every player's EWMAs move by his OWN line
        e2["id"], e2["day"], e2["date"] = "999", "2024-11-15", "2024-11-15T01:00Z"
        entries.append(e2)
    return entries


def _params():
    import guards_nba_matchup as G
    import nba_matchup as NM
    P = G.synthetic_params()
    for m in NM.MARKETS:
        P["coefs"][m]["tm_out"] = 0.2186       # the shipped points coefficient's size, every market
    P["shipped"] = dict({m: {"rungs": [1, 2, 4, 6]} for m in NM.MARKETS}, minutes="m1", dk_fp_replaces_avg=True)
    P["fit_id"] = "guard-fit"
    return P


def _state(P, **kw):
    import nba_matchup as NM
    book, logs = NM.replay(_league(**kw), P)
    return {"book": book, "logs": logs, "through": "2024-11-15" if kw.get("extra_day") else "2024-11-14",
            "built": 1.0, "ts": 2.0}


def _games(now):
    return [{"game_id": "900", "home": "AAA", "away": "DDD", "start_ts": now + 7200},
            {"game_id": "901", "home": "BBB", "away": "CCC", "start_ts": now + 9000}]


def _st(level, espn, team, read_ts):
    import nba_matchup as NM
    return {"value": NM.status_of(espn), "level": level, "espn": espn, "team": team, "read_ts": read_ts,
            "source": "ESPN injury report (game summary)", "ts": read_ts - 3600, "game_id": "900"}


def _pts(pl):
    return next((m["adjusted_mean"] for m in pl.get("markets") or [] if m["stat"] == "pts"), None)


def run(ck):
    import nba_matchup as NM
    import nba_availability as AV
    import nba_projection as NP
    import boardshare
    import matchups
    import opportunity
    import pick6_nba
    import racing

    # ---- NP1: ESPN's word -> a level ------------------------------------------------------------------------------
    cases = [("Out", None, "out", "out"), ("Suspension", None, "out", "out"), ("Out For Season", None, "out", "out"),
             ("", "INJURY_STATUS_OUT", "out", "out"), ("", "INJURY_STATUS_SUSPENSION", "out", "out"),
             ("Doubtful", None, "doubtful", "questionable"), ("Day-To-Day", "INJURY_STATUS_DAYTODAY", "questionable",
                                                              "questionable"),
             ("Questionable", None, "questionable", "questionable"),
             ("Game Time Decision", None, "questionable", "questionable"),
             ("Probable", None, "probable", "questionable"), ("Healthy", None, "unknown", "unknown"),
             (None, None, "unknown", "unknown")]
    bad = [c for c in cases if (NM.status_level(c[0], c[1]), NM.status_of(c[0], c[1])) != (c[2], c[3])]
    ck("NP1 ESPN's injury word becomes a level every screen flags (out / doubtful / questionable / probable / "
       "unknown) and `value` keeps its three-way meaning; a suspension, an out-for-season listing or an OUT type is "
       "out (before 2026-12-02 only the literal 'Out' was: a suspended regular read 'unknown', was priced as "
       "playing and was never counted for his teammates)", not bad, str(bad))

    saved = (NM._PARAMS, boardshare._DIR, dict(pick6_nba._P), racing._get_json, dict(opportunity._MEM))
    tmp = tempfile.mkdtemp(prefix="np_guard_")
    try:
        P = _params()
        NM._PARAMS = P
        boardshare._DIR = os.path.join(tmp, "boards")
        now = time.time()
        games = _games(now)
        state = _state(P)

        # ---- NP2: a report not read is "unknown" ------------------------------------------------------------------
        def fake_get(url, timeout=12, headers=None):
            if "event=900" in url:
                return {"injuries": [{"team": {"abbreviation": "AAA"}, "injuries": [
                    {"athlete": {"id": "1000", "displayName": _nm(1000)}, "status": "Out",
                     "type": {"name": "INJURY_STATUS_OUT"}, "date": "2024-11-15T18:00Z"},
                    {"athlete": {"id": "1003", "displayName": _nm(1003)}, "status": "Doubtful",
                     "type": {"name": "INJURY_STATUS_DOUBTFUL"}, "date": "2024-11-15T18:00Z"}]}]}
            raise OSError("ESPN did not answer")
        racing._get_json = fake_get
        b2 = NM.board(DATE, games=games, statuses=None, state=state, with_market=False, min_minutes=0.0)
        racing._get_json = saved[3]
        by = {p["player_id"]: p for p in b2["players"]}
        rd = b2["projection_meta"]["statuses"]
        unk = [p for p in b2["players"] if p["team"] in ("BBB", "CCC")]
        ck("NP2 a game whose injury report could not be read leaves every one of its players 'unknown' (the report "
           "NOT read, said so), never 'active'; a read game's unlisted players are 'active' with the read's time; "
           "the per-game ledger says which games were read (before 2026-12-02 a failed game read 'not listed' "
           "whenever another game's report answered, so its OUT players were priced as active)",
           rd["900"]["ok"] and not rd["901"]["ok"] and unk and all(p["status"]["value"] == "unknown"
                                                                   and "NOT read" in p["status"]["source"] for p in unk)
           and by["1002"]["status"]["value"] == "active" and isinstance(by["1002"]["status"]["read_ts"], float)
           and by["1000"]["status"]["value"] == "out" and by["1003"]["status"]["level"] == "doubtful"
           and "1000" in b2["projection_meta"]["listed"],
           str([(p["name"], p["status"]) for p in unk[:2]]))

        # ---- NP3: injury_context is what rung 6 applied ----------------------------------------------------------
        st = {1000: _st("out", "Out", "AAA", now - 60), 1001: _st("out", "Out", "AAA", now - 60),
              1003: _st("doubtful", "Doubtful", "AAA", now - 60), 1032: _st("out", "Out", "DDD", now - 60)}
        b = NM.board(DATE, games=games[:1], statuses=st, state=state, with_market=False, min_minutes=0.0)
        ic = b["injury_context"]["AAA"]
        aaa = [p for p in b["players"] if p["team"] == "AAA" and p["markets"]]
        tm = []
        for p in aaa:
            for f in p["factors"]:
                if (f.get("detail") or {}).get("feature") == "tm_out" and f["effect"]["stat"] == "pts":
                    tm.append(f["effect"]["mult"])
        nc = {c["player_id"]: c for c in ic["not_counted"]}
        x = math.log1p(NM.team_context(state["book"], "AAA", DATE, lambda pid: pid == 1000, P,
                                       state["book"].team("AAA"))["use"])
        ck("NP3 the published injury_context is exactly what the teammates-out term applied: counted = the listed-out "
           "regular (1000), NOT the long absence (1001, 'has missed AAA's last N games', already in his teammates' "
           "minutes and rates) nor the doubtful player (1003, 'only Out counts'); its points multiplier exp(0.2186 x "
           "ln(1 + usage share out)) is ONE figure for the whole team and equals every AAA factor row's",
           [c["player_id"] for c in ic["counted"]] == ["1000"] and "has missed AAA's last" in nc["1001"]["why"]
           and "only 'Out' counts" in nc["1003"]["why"] and len(tm) == len(aaa) >= 4
           and all(abs(m / ic["mult"]["pts"] - 1) < 1e-5 for m in tm)
           and abs(ic["mult"]["pts"] - math.exp(0.2186 * x)) < 1e-5
           and "NOT counted" in next(p for p in b["players"] if p["player_id"] == "1001")["notes"][0],
           str([ic, tm]))

        # ---- NP4: status change = one factor; book change = many -----------------------------------------------
        st0 = {k: v for k, v in st.items() if k != 1000}
        b0 = NM.board(DATE, games=games[:1], statuses=st0, state=state, with_market=False, min_minutes=0.0)
        p0 = {p["player_id"]: p for p in b0["players"] if p["markets"]}
        r_status = [_pts(p) / _pts(p0[p["player_id"]]) for p in aaa if p["player_id"] in p0]
        mins_same = all(p["minutes"]["projected"] == p0[p["player_id"]]["minutes"]["projected"] for p in aaa)
        ddd_same = all(_pts(p) == _pts(p0[p["player_id"]]) for p in b["players"]
                       if p["team"] == "DDD" and p["markets"])
        state_x = _state(P, extra_day=True)
        bx = NM.board(DATE, games=games[:1], statuses=st, state=state_x, with_market=False, min_minutes=0.0)
        px = {p["player_id"]: p for p in bx["players"] if p["markets"]}
        r_book = [_pts(px[p["player_id"]]) / _pts(p) for p in aaa if p["player_id"] in px]
        ck("NP4 the audit's discriminator: ruling ONE teammate out moves every AAA player's points mean by the same "
           "factor (the team's rung-6 multiplier, within the 2-decimal rounding), moves nobody's minutes and nobody "
           "on the other team; one more game in the BOOK moves AAA's players by different factors -- so two figures "
           "for teammates that moved by unequal ratios (Utah 1.07 / 1.12 / 1.09 on 2026-12-01) came from different "
           "books, not from a status change",
           max(r_status) - min(r_status) < 2e-3 and abs(sum(r_status) / len(r_status) - ic["mult"]["pts"]) < 2e-3
           and mins_same and ddd_same and max(r_book) - min(r_book) > 5e-3,
           f"status {r_status} book {r_book} mins {mins_same} ddd {ddd_same}")

        # ---- NP5: every screen reads one figure, and names its build ---------------------------------------------
        matchups.publish("nba", DATE, b)
        idx, _a = boardshare.get(matchups.index_name("nba", DATE), None)
        piece, _pa = matchups.game("nba", DATE, "900")
        opportunity._MEM.clear()
        opp = opportunity.board("nba", DATE, now=now)
        pick6_nba._P.clear()
        pick6_nba._P.update(P)
        pl_rows, _why = pick6_nba.players(DATE, lambda s: (s or "").lower(), now)
        leans = pick6_nba.leans(DATE, now)
        recs = {r["player_id"]: r for r in NP.load(DATE, now=now)["records"]}
        want = {p["name"]: _pts(p) for p in piece["players"] if p["markets"]}
        idx_pts = {p["name"]: next((m["adjusted_mean"] for m in p["markets"] if m["stat"] == "pts"), None)
                   for p in idx["players"] if p["markets"]}
        opp_pts = {r["player"]: next((x["projected"] for x in r["boosts"] if x["stat"] == "pts"), None)
                   for r in opp["rows"]}
        p6_pts = {r["name"]: r["stats"].get("pts") for r in pl_rows}
        # the leans list whatever stats fall in its band: each row's projection is that stat's piece mean, one decimal
        means = {(p["name"], m["stat"]): m["adjusted_mean"] for p in piece["players"] for m in p["markets"]}
        lean_pts = {(r["player"], r["stat"]): (r["proj"], means.get((r["player"], pick6_nba.STAT_MARKET[r["stat"]])))
                    for r in leans["rows"]}
        rec_pts = {r["name"]: (r["projection"] or {}).get("stats", {}).get("pts", {}).get("mean")
                   for r in recs.values() if r["projection"]}
        same = (idx_pts == want and all(opp_pts[k] == want[k] for k in opp_pts) and p6_pts == want
                and all(v[1] is not None and abs(v[0] - round(v[1], 1)) < 1e-9 for v in lean_pts.values())
                and rec_pts == want)
        hart = next((r for r in opp["rows"] if r["team"] == "AAA"), {})
        ck("NP5 every NBA screen reads ONE figure -- the published piece's adjusted_mean -- so for the same build the "
           "index, the game piece, the injury list, the Pick 6 players list, the leans (to one decimal) and the "
           "canonical records agree; every one names the build: the index and piece carry projection_meta "
           "(payload v2, the build time, games through, each game's injury-report read) and injury_context, and the "
           "injury list says which teammates the boost counted and which it did not, and that opposing absences "
           "are NOT MODELLED (it said 'no measured effect')",
           same and opp_pts and lean_pts and idx["projection_meta"]["payload_version"] == 2
           and piece["projection_meta"]["projection_ts"] == b["built_ts"] == idx["built_ts"]
           and idx["injury_context"]["AAA"]["counted"][0]["name"] == _nm(1000)
           and hart.get("teammates_counted") == [_nm(1000)]
           and {c["name"] for c in hart.get("teammates_not_counted") or []} == {_nm(1001), _nm(1003)}
           and opp["board"]["payload_version"] == 2 and opp["board"]["built_ts"] == b["built_ts"]
           and "not modelled" in opp["opp_note"] and "no measured effect" not in opportunity.CAVEAT
           and hart.get("status", {}).get("level") in ("active", "doubtful"),
           str([want, opp_pts, p6_pts, lean_pts, rec_pts])[:600])

        # ---- NP6: the canonical record ---------------------------------------------------------------------------
        r2 = recs.get("1002") or {}
        r1000 = recs.get("1000") or {}
        meta = r2.get("meta") or {}
        stp = ((r2.get("projection") or {}).get("stats") or {}).get("pts") or {}
        adj = stp.get("adjustments") or {}
        prod = adj.get("intercept", 0) * adj.get("pace_home", 0) * adj.get("defense", 0) * adj.get("teammates_out", 0)
        dist = stp.get("dist") or {}
        un = NP.without_teammates_out(r2)
        un_pts = un["projection"]["stats"]["pts"]["mean"]
        base_pts = _pts(p0["1002"])
        # the review's F1: the distribution loses rung 6 too -- a consumer simulating from dist must not carry it
        un_dist = un["projection"]["stats"]["pts"].get("dist") or {}
        base_rate = next(m for m in p0["1002"]["markets"] if m["stat"] == "pts")["dist"]["params"]["rate_adj"]
        dist_ok = (isinstance(un_dist.get("rate_adj"), float) and abs(un_dist["rate_adj"] / base_rate - 1) < 1e-4
                   and abs(un_dist["rate_adj"] * adj["teammates_out"] / dist["rate_adj"] - 1) < 1e-9
                   and un_dist.get("teammates_out_removed") is True and dist.get("teammates_out_removed") is None
                   and un_dist.get("rate_raw") == dist.get("rate_raw"))
        import copy as _copy
        blind = _copy.deepcopy(r2)
        blind["projection"]["stats"]["pts"]["adjustments"]["teammates_out"] = None
        dist_dropped = "dist" not in NP.without_teammates_out(blind)["projection"]["stats"]["pts"]
        twice = False
        try:
            NP.claim_injury(dict(r2), "a DFS redistribution")
        except NP.InjuryAppliedTwice:
            twice = True
        once = NP.claim_injury(un, "a DFS redistribution")
        again = False
        try:
            NP.claim_injury(once, "a second redistribution")
        except NP.InjuryAppliedTwice:
            again = True
        ck("NP6 the canonical record (CONTRACT nba-proj-1) carries its build (model, payload version, fit, projection "
           "time, games through, the injury report's read for his game, board age), his status and its flag, the "
           "minutes it assumes (and that they do not react to teammates out), each stat's mean with its baseline and "
           "the shipped factors grouped (as-of rate x intercept x pace/home x defense x teammates-out = the adjusted "
           "rate), and rung 6 marked APPLIED with the teammates it counted; an OUT player has no projection and says "
           "why; without_teammates_out divides rung 6 back out EXACTLY -- the mean AND the distribution's adjusted "
           "rate, each equal to the board built with nobody out (the review's F1: the first version left dist's "
           "rate_adj with rung 6 inside, so a consumer simulating from it and claiming its own adjustment counted "
           "twice), and a multiplier it cannot read drops dist from the copy; claim_injury refuses a record already "
           "adjusted -- no injury adjustment can be applied twice",
           meta.get("contract") == NP.CONTRACT and meta.get("payload_version") == 2 and meta.get("fit_id") == "guard-fit"
           and meta.get("projection_ts") == b["built_ts"] and meta.get("data_through") == "2024-11-14"
           and isinstance(meta.get("status_read_ts"), float)
           and r2["projection"]["minutes"]["reacts_to_teammates_out"] is False
           and abs(prod * dist["rate_raw"] / dist["rate_adj"] - 1) < 1e-4
           and r2["injury"]["applied"] and r2["injury"]["counted"] == [_nm(1000)]
           and r1000.get("projection") is None and "ruled out" in r1000.get("why", "")
           and r1000["gate"]["decision"] == "blocked"
           and abs(un_pts - base_pts) <= 0.011 and twice and once["injury"]["applied"] and again
           and dist_ok and dist_dropped,
           f"{meta} prod={prod} un={un_pts} base={base_pts} twice={twice} again={again} dist={un_dist} "
           f"base_rate={base_rate} dropped={dist_dropped}")

        # ---- NP7: the lineup gate --------------------------------------------------------------------------------
        t0 = 1_000_000.0

        def s(level, age=60):
            return {"value": "out" if level == "out" else level, "level": level, "read_ts": t0 - age,
                    "source": "ESPN injury report (game summary)", "espn": level.title()}
        g = {lv: AV.gate(s(lv), now=t0) for lv in AV.LEVELS}
        gc = {lv: AV.gate(s(lv), now=t0, confirmed=True, accept_stale=True) for lv in AV.LEVELS}
        stale = AV.gate(s("active", age=AV.STATUS_STALE_S + 60), now=t0)
        stale_ok = AV.gate(s("active", age=AV.STATUS_STALE_S + 60), now=t0, accept_stale=True)
        pool = [{"player_id": "1", "name": "A", "status": s("active")}, {"player_id": "2", "name": "Q", "status": s("questionable")},
                {"player_id": "3", "name": "O", "status": s("out")}, {"player_id": "4", "name": "OLD",
                                                                      "status": {"value": "questionable"}}]
        ok_ids = [p["player_id"] for p in AV.filter_pool(pool, now=t0)[0]]
        ok_conf = [p["player_id"] for p in AV.filter_pool(pool, now=t0, confirmed=["2", "3"])[0]]
        raised = []
        for lineup, conf in ((pool[:1] + pool[2:3], ["3"]), (pool[:2], []), (pool[:2], ["2"])):
            try:
                AV.check_lineup(lineup, now=t0, confirmed=conf)
                raised.append(False)
            except AV.LineupBlocked:
                raised.append(True)
        # the review's F2: an ok-level status with NO read time (a version-1 piece, statuses handed in) has an
        # unknown age -- confirm, never ok; and OUT wins when either field says out
        no_ts = {"value": "active", "level": "active", "source": "ESPN injury report (not listed)"}
        g_nots, g_nots_acc = AV.gate(no_ts, now=t0), AV.gate(no_ts, now=t0, accept_stale=True)
        g_prob = AV.gate({"value": "questionable", "level": "probable", "source": "x"}, now=t0)
        split = (AV.level_of({"level": "questionable", "value": "out"}) == "out"
                 and AV.level_of({"level": "active", "value": "out"}) == "out"
                 and AV.gate({"level": "active", "value": "out", "read_ts": t0}, now=t0, confirmed=True,
                             accept_stale=True)["decision"] == "blocked")
        f2_ok = (g_nots["decision"] == "confirm" and not g_nots["allowed"] and g_nots_acc["allowed"]
                 and g_prob["decision"] == "confirm" and split)
        ck("NP7 the lineup gate the DFS engine applies to a NEW lineup: OUT is blocked even when 'confirmed' with stale "
           "reads accepted; doubtful, questionable and unknown need the owner's confirmation by id (never silently "
           "available); probable and active pass; an active status read over an hour ago needs confirmation unless "
           "the caller accepts stale reads; an active or probable status with NO read time (age unknown) needs "
           "confirmation too, and OUT wins when either its level or its value says out (the review's F2: both let "
           "a since-ruled-out player in unconfirmed); a record from before levels (value only) is read as "
           "questionable; a lineup holding an OUT or unconfirmed questionable player raises; the stale limit is the "
           "engine's",
           [g[lv]["decision"] for lv in AV.LEVELS] == ["blocked", "confirm", "confirm", "ok", "ok", "confirm"]
           and not gc["out"]["allowed"] and all(gc[lv]["allowed"] for lv in AV.LEVELS if lv != "out")
           and stale["decision"] == "confirm" and not stale["allowed"] and stale_ok["allowed"]
           and ok_ids == ["1"] and ok_conf == ["1", "2"] and raised == [True, True, False]
           and AV.level_of({"value": "questionable"}) == "questionable" and AV.STATUS_STALE_S == NM.STATUS_STALE_S
           and AV.classify(s("doubtful"), now=t0)["flag"] == "DOUBTFUL" and f2_ok,
           str([g, stale, ok_ids, ok_conf, raised, g_nots, g_nots_acc, g_prob, split]))

        # ---- NP8: for_pool -----------------------------------------------------------------------------------------
        b18 = NM.board(DATE, games=games[:1], statuses=st, state=state, with_market=False, min_minutes=18.0)
        matchups.publish("nba", DATE, b18)
        on_board = {p["name"] for p in b18["players"] if p["markets"]}
        bench = next(n for n in (_nm(1005), _nm(1035)) if n not in on_board)
        team_of = {_nm(1005): "AAA", _nm(1035): "DDD"}
        pool = [{"name": _nm(1002), "team": "AAA"}, {"name": bench, "team": team_of[bench]},
                {"name": _nm(1000), "team": "AAA"}, {"name": "Nobody", "team": "AAA"}]
        res = NP.for_pool(DATE, pool, now=now, engine_fill=True, state=state)
        ref = NM.dfs_projections(DATE, [pool[0], pool[1]], state=state,
                                 statuses={int(k): v for k, v in b18["projection_meta"]["listed"].items()},
                                 games=games[:1])
        board_dk = next(m["adjusted_mean"] for p in b18["players"] if p["name"] == _nm(1002)
                        for m in p["markets"] if m["stat"] == "dk_fp")
        fill = res[1] or {}
        ck("NP8 for_pool: a pool player on the board gets the board's record (its DK mean is the board's dk_fp, and the "
           "engine run on the board's own status read and book gives the same figure: one snapshot); a player under "
           "the board's 18-minute floor is projected by the engine with the BOARD's status read, his record saying so "
           "and that its book is the board's; an OUT player has no projection and is blocked; an unknown name is None",
           res[0] and res[0]["projection"]["stats"]["dk_fp"]["mean"] == board_dk
           and abs(ref[0]["proj"] - board_dk) < 0.011
           and fill.get("projection") and abs(fill["projection"]["stats"]["dk_fp"]["mean"] - ref[1]["proj"]) < 1e-9
           and "board's status read" in fill["meta"]["source"] and fill["meta"]["snapshot_matches_board"] is True
           and res[2] and res[2]["projection"] is None and res[2]["gate"]["decision"] == "blocked" and res[3] is None,
           str([res[0] and res[0]["projection"]["stats"]["dk_fp"], board_dk, ref, fill.get("meta")])[:600])

        # ---- NP9: the Pick 6 quote's status ------------------------------------------------------------------------
        matchups.publish("nba", DATE, b)
        norm = (lambda s_: (s_ or "").lower())
        pick = {"stat": "pts", "stat_label": "Points", "line": 14.5, "side": "More"}
        q_out = pick6_nba.price(DATE, dict(pick, player=_nm(1000)), now, norm)
        q_dbt = pick6_nba.price(DATE, dict(pick, player=_nm(1003)), now, norm)
        q_ok = pick6_nba.price(DATE, dict(pick, player=_nm(1002)), now, norm)
        ck("NP9 the Pick 6 quote for a player ESPN lists OUT says so (no figure, a void on Pick6), never 'no "
           "distribution'; a doubtful player's figure names DOUBTFUL and that it assumes he plays; an active "
           "player's figure carries no flag",
           q_out[0] is None and "OUT" in q_out[1].upper() and "void" in q_out[1]
           and q_dbt[0] is not None and "DOUBTFUL" in q_dbt[1] and "assumes he plays" in q_dbt[1]
           and q_dbt[2]["status"]["level"] == "doubtful" and q_ok[0] is not None and "assumes he plays" not in q_ok[1],
           str([q_out, q_dbt[1], q_ok[1]]))

        # ---- NP11: a tuned stat (the review's F3) -----------------------------------------------------------------
        import copy as _copy
        import random
        import mx_record
        tb = _copy.deepcopy(b)
        tun = {"pts": {"family": "platt", "a": 0.15, "b": 0.85, "fitted_ts": 1234.0, "n_eff": 500, "days": 12,
                       "gain": 0.002, "se": 0.0005}}
        n_tuned = mx_record.apply_tuning(tb, "nba", tun=tun, now=now)
        matchups.publish("nba", DATE, tb)
        pick6_nba._LEANS.clear()
        q_t = pick6_nba.price(DATE, dict(pick, player=_nm(1002)), now, norm)          # More 14.5 = P(15+)
        mk_t = next(m for p in tb["players"] if p["name"] == _nm(1002) for m in p["markets"] if m["stat"] == "pts")
        ln15 = next(ln for ln in mk_t["lines"] if ln["k"] == 15)
        # the first version checked the rebuild against `p`, which the tuning overwrote: the same market without
        # p_raw is what it saw -- refused
        old_view = dict(mk_t, lines=[{k: v for k, v in ln.items() if k != "p_raw"} for ln in mk_t["lines"]])
        old_refused = pick6_nba._market_sf(old_view, 16, P)[0] is None
        raw_sf = pick6_nba._market_sf(mk_t, 16, P)[0]
        no_params = pick6_nba._tuned_sf(raw_sf, mk_t, {})
        lt = pick6_nba.leans(DATE, now)
        rng = random.Random(5)
        same_fn = all(abs(pick6_nba._sigm(z) - mx_record._sig(z)) < 1e-15 and abs(pick6_nba._lgt(p_) - mx_record._lg(p_))
                      < 1e-12 for z, p_ in ((rng.uniform(-30, 30), rng.random()) for _ in range(500)))
        ck("NP11 a stat the Matchups record TUNED (mx_record.apply_tuning: `p` the tuned figure, `p_raw` the engine's) "
           "is still priced on Pick 6: the rebuild is checked against the engine's own figure, then the stat's "
           "adopted tuning is applied exactly as the tab applies it, so a Pick 6 quote equals the tab's tuned figure "
           "at that line and says it is tuned (with the raw figure beside it); the leans price it too; a tuned market "
           "whose tuning is not on the board is refused with the reason; the first version (checked against `p`) "
           "refused every quote and lean of a tuned stat; the logit and sigmoid are mx_record's",
           n_tuned > 0 and old_refused and raw_sf is not None and q_t[0] is not None
           and abs(q_t[0] - ln15["p"]) <= 1e-3 and abs(q_t[0] - ln15["p_raw"]) > 2e-3
           and q_t[2]["tuned"] == "platt:1234.0" and "tuned to its graded record" in q_t[1]
           and no_params[0] is None and "not priced" in no_params[2]
           and lt["skipped"] == 0 and all(r["tuned"] == "platt:1234.0" for r in lt["rows"] if r["stat"] == "pts")
           and all(r["tuned"] is None for r in lt["rows"] if r["stat"] != "pts") and same_fn,
           str([n_tuned, old_refused, q_t, ln15, no_params[2], lt.get("skipped")])[:700])
    finally:
        NM._PARAMS = saved[0]
        boardshare._DIR = saved[1]
        pick6_nba._P.clear()
        pick6_nba._P.update(saved[2])
        racing._get_json = saved[3]
        opportunity._MEM.clear()
        opportunity._MEM.update(saved[4])
        pick6_nba._LEANS.clear()          # rows cached off this guard's synthetic board never outlive it

    # ---- NP12: an NFL Doubtful flags DOUBTFUL (the review's F4) -----------------------------------------------------
    import nfl_matchup
    nsrc = open(os.path.join(_ROOT, "nfl_matchup.py"), encoding="utf-8").read()
    mjs = open(os.path.join(_ROOT, "static", "matchups.js"), encoding="utf-8").read()
    ck("NP12 an NFL player Sleeper tags Doubtful keeps `value` 'questionable' -- every NFL figure, filter and price "
       "unchanged -- and gains `level` 'doubtful' and his raw tag, so the Matchups chip reads DOUBTFUL (it read "
       "QUESTIONABLE) and the tooltip and banner show Sleeper's own word",
       nfl_matchup.STATUS["Doubtful"] == "questionable" and nfl_matchup.STATUS["Questionable"] == "questionable"
       and 'level = "doubtful" if pl.get("injury_status") == "Doubtful" else status' in nsrc
       and '"status": {"value": status, "level": level, "raw": pl.get("injury_status") or None,' in nsrc
       and "const word = st.espn || st.raw;" in mjs and "st.espn || st.raw" in mjs
       and "doubtful: [\"DOUBTFUL\"" in mjs)

    # ---- NP10: the screens draw it ---------------------------------------------------------------------------------
    js = open(os.path.join(_ROOT, "static", "matchups.js"), encoding="utf-8").read()
    pj = open(os.path.join(_ROOT, "static", "pick6quick.js"), encoding="utf-8").read()
    op = open(os.path.join(_ROOT, "opportunity.py"), encoding="utf-8").read()
    ck("NP10 the screens draw it: the Matchups scanner and Proven rows and the player card flag each player's status "
       "(OUT / DOUBTFUL / QUESTIONABLE / PROBABLE / STATUS UNKNOWN, stale past the board's limit, source and read "
       "time in the tooltip); the card opens on what a flag means and names the projection's source (build, data, "
       "injury read, minutes, baseline, teammates counted and not, opponent absences not modelled, validation); the "
       "status line names the injury report's read and any game not read; the injury list names its build and "
       "flags; the leans flag; 'no measured effect' is gone; the DK team map is the engine's",
       js.count("${_mxStatusChip(r.p.status)}") == 2 and "_mxStatusChip(st)" in js and "_mxProvenance(p, piece)" in js
       and "_mxStatusBanner(p)" in js and "injury report read" in js and "not read</b>" in js
       and "Not modelled: the engine has no opponent-absence term" in js
       and "_p6qBoardLine(o)" in pj and "counted in this boost" in pj and "not modelled" in pj
       and "_p6qFlag(r.status_flag, r.status_stale, r.status_text)" in pj and "_p6qFlag(st.flag, st.stale, st.text)" in pj
       and "no measured effect" not in pj and "(no measured effect)" not in op
       and NP._DK_TEAM == NM._DK_TEAM)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
