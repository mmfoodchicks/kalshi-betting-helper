"""Injury opportunities (2026-11-28). The owner: "find players that we can take advantage of if it knows a certain
wide receiver ... or a power forward is going to be out ... give a list of best players to take advantage of ...
then I'll go into the app, find their props ... and see if it's still worth it after looking at what their line is
set at."

A SCREEN, not a new model: each list reads what Vigil's models already apply, and says so.
  NBA: the Matchups engine's rung-6 "teammates out" term (shipped in every market by its pre-registered test; its
       measured gain is an UPPER BOUND -- research read the absences off the box, production reads ESPN's "Out"):
       each active player's published factor row -- what the term adds to his points, rebounds, assists and threes
       -- beside the teammates ESPN lists out.
  NFL: the work Sleeper's projection hands a player this week against his own recent share of his team's targets
       (last 6 games with this team) and carries (last 3) -- nfl_usage.trailing, the measured windows -- on a team
       with a regular out or in doubt (nfl_game_sim.availability). Sleeper is the source of the jump; Vigil's DFS
       worlds fold recent usage in at 30% (nfl_usage), so a jump here is Sleeper's call, checked against the box.
Opposing absences are listed as information with NO number. NBA: NOT MODELLED -- the engine has no opponent-absence
term (none was ever built or tested; its defense profile is the club's season, whoever plays), so "no measured
effect" was the wrong word for it (research/reports/nba_projection_audit.md section 3). NFL: no defensive term beat
Sleeper's line out of sample (research/reports/nfl_matchup_model.md).
DraftKings sets Pick6 lines after the news: this finds candidates for the quick picker; it proves no edge.

NBA rows name the build they read (2026-12-02): the board's build time, its data and when ESPN's report was read,
and which of the teammates listed out the teammates-out term COUNTED (a regular out three games or fewer) and which
it did not (a long absence is largely already in his teammates' recent minutes and rates; doubtful / questionable is priced
as playing) -- the 2026-12-01 Minnesota list named four players out beside a boost one of them made.
"""
import datetime
import time

import errlog

TTL_S = 900               # a list is rebuilt at most every 15 minutes a worker (injury news moves, slowly)
_MEM = {}                 # (sport, date) -> (ts, payload); the last few keys only
_MEM_KEEP = 4
_NBA_TEXT = {"pts": "points", "reb": "rebounds", "ast": "assists", "fg3m": "threes"}
NFL_MIN_SHARE_PTS = 3.0   # list a share jump of at least 3 points of the team's targets or carries
REG_TGT = 0.10            # a regular: 10% of his team's targets over his last 6 games with it ...
REG_CAR = 0.20            # ... or 20% of its carries over his last 3

CAVEAT = ("A screen, not an edge: DraftKings sets Pick6 lines after injury news, so check each player's line in the "
          "quick picker. Opposing absences are listed for information only (not modelled).")
OPP_NOTE = {"nba": ("not modelled: the NBA engine has no opponent-absence term (never built or tested; its defense "
                    "profile is the club's season, whoever plays)"),
            "nfl": "not modelled: no NFL defensive term beat Sleeper's line out of sample"}


def _cached(key, build, now):
    hit = _MEM.get(key)
    if hit and now - hit[0] < TTL_S:
        return hit[1]
    val = build()
    for k in list(_MEM)[:-(_MEM_KEEP - 1)] if len(_MEM) >= _MEM_KEEP else []:
        _MEM.pop(k, None)
    _MEM[key] = (now, val)
    return val


def board(sport, date, now=None):
    now = time.time() if now is None else now
    if sport == "nba":
        # keyed on the published index's file time too: a rebuilt board is re-read at once, so this list never
        # shows an older build than the Matchups tab beside it for up to 15 minutes (2026-12-01's two screens)
        import boardshare
        import matchups
        mt = boardshare.mtime(matchups.index_name("nba", date))
        return _cached(("nba", date, mt), lambda: nba(date, now), now)
    if sport == "nfl":
        return _cached(("nfl", date), lambda: nfl(date, now), now)
    return {"rows": [], "why": "injury opportunities cover NBA and NFL"}


def _status(p):
    st = p.get("status")
    return (st.get("value") if isinstance(st, dict) else st) or ""


def nba(date, now):
    """[{player, team, opp, pos, game, start_ts, boosts: [{stat, label, delta, mult, projected}], teammates_out,
    opp_out}] for the NBA board of `date` (Mountain time), games not started, ranked by the largest relative boost."""
    import boardshare
    import matchups
    idx, age = boardshare.get(matchups.index_name("nba", date), None)
    if not idx or not idx.get("players"):
        return {"rows": [], "why": f"no NBA matchup board for {date} (the Matchups tab builds today's and tomorrow's)"}
    import nba_availability as AV
    games = {str(g.get("game_id")): g for g in idx.get("games") or []}
    outs, cands, ctxs = {}, [], {}
    for gid, g in games.items():
        if matchups.game_started(g, now):
            continue
        piece, _pa = matchups.game("nba", date, gid)
        piece = piece or {}
        for team, c in (piece.get("injury_context") or {}).items():
            ctxs[team] = c
        for p in piece.get("players") or []:
            if _status(p) == "out":
                outs.setdefault(p.get("team"), []).append(p.get("name"))
                continue
            cands.append((g, p, piece))
    rows = []
    for g, p, piece in cands:
        adj = {m.get("stat"): m.get("adjusted_mean") for m in p.get("markets") or []}
        boosts = []
        for f in p.get("factors") or []:
            if (f.get("detail") or {}).get("feature") != "tm_out":
                continue
            eff = f.get("effect") or {}
            if eff.get("weight") != "shipped" or eff.get("stat") not in _NBA_TEXT:
                continue
            d, mult = eff.get("delta_mean"), eff.get("mult")
            if not isinstance(d, (int, float)) or d <= 0.05 or not isinstance(mult, (int, float)):
                continue
            boosts.append({"stat": eff["stat"], "label": _NBA_TEXT[eff["stat"]], "delta": round(d, 2),
                           "mult": round(mult, 3), "projected": adj.get(eff["stat"])})
        if not boosts or not outs.get(p.get("team")):
            continue
        boosts.sort(key=lambda b: -b["mult"])
        ctx = ctxs.get(p.get("team"))
        pm = piece.get("projection_meta") or {}
        rd = (pm.get("statuses") or {}).get(str(p.get("game_id"))) or {}
        av = AV.classify(p.get("status"), now=now)
        rows.append({"player": p.get("name"), "team": p.get("team"), "opp": p.get("opp"), "pos": p.get("pos"),
                     "game": g.get("label"), "start_ts": g.get("start_ts"), "boosts": boosts,
                     "teammates_out": sorted(outs.get(p.get("team")) or []),
                     # which of them the term READ (None: a board built before it said)
                     "teammates_counted": None if ctx is None else [c.get("name") for c in ctx.get("counted") or []],
                     "teammates_not_counted": None if ctx is None else [
                         {"name": c.get("name"), "status": c.get("status"), "why": c.get("why")}
                         for c in ctx.get("not_counted") or []],
                     "status": {"level": av["level"], "flag": av["flag"], "stale": av["stale"], "text": av["text"]},
                     "built_ts": piece.get("built_ts"), "data_through": pm.get("data_through"),
                     "status_read_ts": rd.get("read_ts"),
                     "opp_out": sorted(outs.get(p.get("opp")) or []), "score": boosts[0]["mult"] - 1.0})
    rows.sort(key=lambda r: -r["score"])
    pm = idx.get("projection_meta") or {}
    reads = [r.get("read_ts") for r in (pm.get("statuses") or {}).values()
             if isinstance(r, dict) and isinstance(r.get("read_ts"), (int, float))]
    return {"rows": rows[:40], "board_age_s": int(age or 0), "caveat": CAVEAT, "opp_note": OPP_NOTE["nba"],
            "board": {"built_ts": idx.get("built_ts"), "data_through": pm.get("data_through"),
                      "status_read_ts": min(reads) if reads else None,
                      "payload_version": pm.get("payload_version") or 1, "model": pm.get("model") or "nba_matchup"},
            "source": ("the Matchups NBA engine's teammates-out term, as applied: shipped in every market by its "
                       "pre-registered test, its measured gain an upper bound (ESPN's 'Out' list in production); "
                       "one multiplier for the whole team on each player's per-minute rate -- minutes do not move"),
            "why": None if rows else "no player on that board gains from a teammate ruled out (or every game has started)"}


def _sleeper_rows(season, week):
    import nfl_dfs_sim
    q = "&".join(f"position[]={p}" for p in nfl_dfs_sim._POS)
    return nfl_dfs_sim._get(f"{nfl_dfs_sim._PROJ.format(season=season, week=week)}?season_type=regular&{q}"
                            "&order_by=pts_ppr") or []


def nfl(date, now, rows=None, hist=None, doubt=None, sched=None):
    """[{player, team, opp, pos, game, start_ts, moves: [{what, proj, proj_share, recent_share, games, jump}],
    out: [{name, pos, why, recent tgt / carry share}], opp_out}] for the week holding `date`, games on that date not
    started, ranked by the largest share jump. `rows`, `hist`, `doubt` and `sched` are for tests."""
    import nfl_data
    import nfl_dfs_sim
    import nfl_game_sim
    import nfl_usage
    season = int(nfl_dfs_sim._season())
    week = nfl_game_sim.current_week(day=date)
    if week <= nfl_usage.MIN_G:
        return {"rows": [], "why": "too early in the season for a recent share"}
    try:
        rows = _sleeper_rows(season, week) if rows is None else rows
        hist = (nfl_usage.history(season, week) or {}) if hist is None else hist
        if doubt is None:
            doubt = nfl_game_sim.availability(season, week, hist=hist) or {}
    except Exception as e:
        errlog.note("OPP-nfl-read", e)
        return {"rows": [], "why": f"Sleeper's week could not be read ({type(e).__name__})"}
    if not rows or not hist:
        return {"rows": [], "why": f"no Sleeper projections or box history for week {week} yet"}
    if sched is None:
        import nfl_live
        try:
            sched = nfl_live.schedule(week, season) or []
        except Exception as e:
            errlog.note("OPP-nfl-sched", e)
            sched = []
    canon = nfl_data._canon
    kick = {}
    for g in sched:
        if g.get("home") and g.get("away"):
            kick[frozenset((canon(g["home"]), canon(g["away"])))] = g
    teams, who = {}, {}
    for r in rows:
        st = r.get("stats") or {}
        p = r.get("player") or {}
        pid = str(r.get("player_id") or "")
        who[pid] = (f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(), p.get("position"),
                    p.get("injury_status"))
        if not st.get("pts_ppr") or st["pts_ppr"] <= 0:
            continue
        teams.setdefault(r.get("team"), []).append({
            "pid": str(r.get("player_id") or ""), "name": f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
            "pos": p.get("position"), "opp": r.get("opponent"), "tag": p.get("injury_status"),
            "tgt": float(st.get("rec_tgt") or 0.0), "car": float(st.get("rush_att") or 0.0)})
    out_rows = []
    for team, members in teams.items():
        ct = canon(team)
        opp = members[0]["opp"]
        sg = kick.get(frozenset((ct, canon(opp or ""))))
        start_ts = None
        if sg:
            if nfl_game_sim._et_day(sg.get("date")) != date:
                continue
            try:
                start_ts = datetime.datetime.fromisoformat(str(sg["date"]).replace("Z", "+00:00")).timestamp()
            except (KeyError, ValueError):
                start_ts = None
            if (start_ts and now >= start_ts) or str(sg.get("state") or "") in ("in", "post"):
                continue
        # Who is gone: a regular of this team (REG_TGT of its targets over his last 6 games, or REG_CAR of its
        # carries over his last 3) with NO projection this week -- Sleeper drops a player ruled out, so the
        # availability check below never sees him -- plus the players Sleeper still projects whom that check
        # puts in doubt. A regular projected for another team was traded, not hurt: skipped.
        projected = {m["pid"] for ms in teams.values() for m in ms}
        mine = {m["pid"] for m in members}
        regulars = {pid for wk in hist.values() for pid, v in (wk.get("pl") or {}).items() if v[0] == team}
        out, gone_names = [], set()
        for pid in sorted(regulars - projected):
            ts = nfl_usage.trailing(pid, team, "rec_tgt", 6, hist)
            cs = nfl_usage.trailing(pid, team, "rush_att", 3, hist)
            if not ((ts or 0) >= REG_TGT or (cs or 0) >= REG_CAR):
                continue
            nm, pos, tag = who.get(pid, (None, None, None))
            if not nm:
                continue
            out.append({"name": nm, "pos": pos, "why": f"tagged {tag}" if tag else "not projected this week",
                        "recent_tgt_share": _pct(ts), "recent_car_share": _pct(cs)})
            gone_names.add(nm)
        for g in doubt.get(ct) or []:
            m = next((x for x in members if x["name"] == g["name"]), None)
            if g["name"] in gone_names or m is None:
                continue
            out.append({"name": g["name"], "pos": g.get("pos"), "why": g.get("why") or g.get("injury"),
                        "recent_tgt_share": _pct(nfl_usage.trailing(m["pid"], team, "rec_tgt", 6, hist)),
                        "recent_car_share": _pct(nfl_usage.trailing(m["pid"], team, "rush_att", 3, hist))})
            gone_names.add(g["name"])
        if not out:
            continue
        del mine
        tot_t = sum(m["tgt"] for m in members) or 0.0
        tot_c = sum(m["car"] for m in members) or 0.0
        for m in members:
            if m["name"] in gone_names or not m["pid"]:
                continue
            moves = []
            for what, key, n, tot in (("targets", "tgt", 6, tot_t), ("carries", "car", 3, tot_c)):
                if tot <= 0 or m[key] <= 0:
                    continue
                recent = nfl_usage.trailing(m["pid"], team, "rec_tgt" if key == "tgt" else "rush_att", n, hist)
                if recent is None:
                    continue
                proj_share = m[key] / tot
                jump = 100.0 * (proj_share - recent)
                if jump >= NFL_MIN_SHARE_PTS:
                    moves.append({"what": what, "proj": round(m[key], 1), "proj_share": round(100 * proj_share, 1),
                                  "recent_share": round(100 * recent, 1), "window": n, "jump": round(jump, 1),
                                  "extra": round(m[key] - recent * tot, 1)})
            if not moves:
                continue
            moves.sort(key=lambda x: -x["jump"])
            out_rows.append({"player": m["name"], "team": ct, "opp": canon(opp or ""), "pos": m["pos"],
                             "game": (f"{canon(sg['away'])} @ {canon(sg['home'])}" if sg else f"{ct} v {canon(opp or '')}"),
                             "start_ts": start_ts, "moves": moves, "out": out,
                             "opp_out": [g["name"] for g in doubt.get(canon(opp or "")) or []],
                             "score": moves[0]["jump"]})
    out_rows.sort(key=lambda r: -r["score"])
    return {"rows": out_rows[:40], "week": week, "caveat": CAVEAT, "opp_note": OPP_NOTE["nfl"],
            "source": ("Sleeper's projected targets and carries this week against his own share of his team's over "
                       "his last 6 games (targets) / 3 games (carries) with this team, on teams where a regular has no "
                       "projection this week (ruled out) or is in doubt (Vigil's availability check)"),
            "why": None if out_rows else f"no week-{week} player on {date} with a projected jump of {NFL_MIN_SHARE_PTS:g}+ points of share beside a teammate out"}


def _pct(x):
    return None if x is None else round(100.0 * x, 1)
