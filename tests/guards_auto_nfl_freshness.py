"""Guards for the NFL data-freshness audit (2026-12-02, research/reports/nfl_data_freshness.md). The owner saw stale
Dallas and Seattle records and doubted the date conversions. What each check pins:

  NF1  standings: the call names the regular season, a payload of another season type is refused, ties are kept
  NF2  schedule cache lifetime is read off the games (a minute in play, twelve hours once final), a failed fetch is
       never cached, the hour that left a finished game "pre" is gone
  NF3  the live overlay: a stale slate's state, score and records are replaced from the caches with NO fetch on the
       request path, and says when each was read
  NF4  the fallback week board prints THIS season's record (it printed last season's: SEA 14-3 beside a 6-5 team)
  NF5  the season sim's week cache: a failed fetch is neither cached nor allowed to empty a week, a tie is a tie, and
       a team's played weeks are its own finished games
  NF6  dates: a Sunday 6:20 PM MT kickoff is Sunday and Thursday's 8:15 PM ET is 6:15 PM MT, in the page's own code
  NF7  the NFL season is not the calendar year in January and February
  NF8  the futures board's record column is the standings', ties included, with the sim's staleness named

    python3 tests/guards_auto_nfl_freshness.py      # exits 1 on any failed check
"""
import os
import re
import shutil
import subprocess
import sys
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _standings(season_type, rows):
    """An ESPN standings payload: rows = [(abbr, w, l, t, pf, pa)]."""
    entries = [{"team": {"abbreviation": a, "displayName": a + " team", "id": str(i)},
                "stats": [{"name": "wins", "value": w}, {"name": "losses", "value": l}, {"name": "ties", "value": t},
                          {"name": "pointsFor", "value": pf}, {"name": "pointsAgainst", "value": pa}]}
               for i, (a, w, l, t, pf, pa) in enumerate(rows)]
    return {"children": [{"standings": {"seasonType": season_type, "entries": entries}}]}


def _g(home, away, date, state, hs=None, as_=None, detail=None):
    return {"home": home, "away": away, "date": date, "state": state, "home_score": hs, "away_score": as_,
            "detail": detail, "home_name": home, "away_name": away, "home_id": "1", "away_id": "2"}


def _node_eval(src_funcs, expr):
    """Run page functions under node with the host zone UTC (so a hidden device-zone dependency shows)."""
    node = shutil.which("node")
    if not node:
        return None
    js = src_funcs + "\nconsole.log(JSON.stringify(" + expr + "));"
    r = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30, env=dict(os.environ, TZ="UTC"))
    return r.stdout.strip() if r.returncode == 0 else "ERR " + r.stderr[-300:]


def _js_func(src, name):
    m = re.search(r"^function " + name + r"\(.*?^}\n", src, re.S | re.M)
    return m.group(0) if m else ""


def run(ck):
    import inspect
    import nfl_live as L
    import nfl_season as S
    _KS = L._kalshi_schedule

    # ---- NF1 standings --------------------------------------------------------------------------------------------
    urls = []
    real_get = L._get
    L._cache.clear(); L._attempts.clear()
    try:
        def fake(url):
            urls.append(url)
            return _standings(2, [("DAL", 7, 9, 1, 471, 511), ("SEA", 14, 3, 0, 483, 292)])
        L._get = fake
        r = L.team_ratings(2025)
        pre_urls = list(urls)
        L._cache.clear(); L._attempts.clear()
        L._get = lambda url: _standings(1, [("DAL", 3, 0, 0, 60, 30)])      # the exhibition table
        refused = L.team_ratings(2026)
    finally:
        L._get = real_get
        L._cache.clear(); L._attempts.clear()
    ck("NF1 the standings call names seasontype=2, a table of another type is refused, and a tie stays in the "
       "record (Dallas 2025 was 7-9-1; the old string said 7-9)",
       "seasontype=2" in pre_urls[0] and r["DAL"]["rec"] == "7-9-1" and r["DAL"]["t"] == 1 and r["SEA"]["rec"] == "14-3"
       and r["DAL"]["g"] == 17 and refused is None and L.record_str(5, 7) == "5-7" and L.record_str(5, 5, 1) == "5-5-1",
       str((pre_urls, r, refused)))
    ck("NF1 the ratings cache is half an hour in season (it was six hours all year)",
       "ttl_fn=_ratings_ttl" in inspect.getsource(L.team_ratings) and L._ratings_ttl.__defaults__ is not None)

    # ---- NF2 cache lifetimes --------------------------------------------------------------------------------------
    now = 1_800_000_000.0
    iso = lambda dt: time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(now + dt))
    live = [_g("A", "B", iso(-3600), "in"), _g("C", "D", iso(7200), "pre")]
    fin = [_g("A", "B", iso(-86400), "post"), _g("C", "D", iso(-80000), "post")]
    soon = [_g("A", "B", iso(5400), "pre")]
    lagging = [_g("A", "B", iso(-300), "pre")]             # the feed still says pre after the whistle
    mixed = [_g("A", "B", iso(-86400), "post"), _g("C", "D", iso(86400), "pre")]
    quiet = [_g("A", "B", iso(5 * 86400), "pre")]
    approx = [dict(_g("A", "B", iso(86400), "pre"), date_approx=True)]
    ttl = lambda gs: L.sched_ttl(gs, now)
    ck("NF2 a schedule is good for what its games say: 60 s in play or after an unanswered kickoff, 2 min inside two "
       "hours of one, 10 min while results land, 12 h once every game is final, an hour on a quiet day, 10 min for "
       "the Kalshi-derived fallback",
       (ttl(live), ttl(lagging), ttl(soon), ttl(mixed), ttl(fin), ttl(quiet), ttl(approx), ttl([])) == (60, 60, 120, 600, 43200, 3600, 600, 600),
       str([ttl(x) for x in (live, lagging, soon, mixed, fin, quiet, approx, [])]))
    calls = []
    L._cache.clear(); L._attempts.clear()
    gs = [_g("A", "B", iso(-600), "in")]
    fetch = lambda: (calls.append(1), gs)[1]
    L._cache[("k",)] = (time.time() - 90, gs)
    a = L._cached(("k",), 3600, fetch, ttl_fn=lambda v: 60)
    L._cache[("k2",)] = (time.time() - 90, gs)
    b = L._cached(("k2",), 3600, fetch)
    L._cache.clear(); L._attempts.clear()
    ck("NF2 _cached asks the value for its lifetime: 90 s old and 'in play' refetches, the flat hour does not",
       len(calls) == 1 and a is gs and b is gs, str(calls))
    ck("NF2 schedule() reads its lifetime off the games it fetched",
       "ttl_fn=sched_ttl" in inspect.getsource(L.schedule))

    # ---- NF3 the overlay ------------------------------------------------------------------------------------------
    L._cache.clear(); L._attempts.clear()
    season, week = 2026, 13
    L._cache[("nfl_sched", week, season, 2)] = (time.time() - 5, [
        _g("LAR", "KC", "2026-12-04T01:15Z", "post", 24, 27, "Final"),
        _g("SEA", "DAL", "2026-12-08T01:15Z", "pre")])
    L._cache[("nfl_bye", week, season, 2)] = (time.time(), ["IND", "LV", "NYJ", "BAL"])
    L._cache[("nfl_rtg", season)] = (time.time() - 30, {
        "DAL": {"w": 5, "l": 7, "t": 0, "rec": "5-7"}, "SEA": {"w": 6, "l": 5, "t": 0, "rec": "6-5"},
        "KC": {"w": 8, "l": 3, "t": 0, "rec": "8-3"}, "LAR": {"w": 7, "l": 4, "t": 0, "rec": "7-4"}})
    board = {"season": season, "week": week, "preseason": False, "games": [
        {"home": "LAR", "away": "KC", "date": "2026-12-04T01:15Z", "state": "pre", "p_home": 0.5, "away_rec": "stale"},
        {"home": "SEA", "away": "DAL", "date": "2026-12-08T01:15Z", "state": "pre", "p_home": 0.6}]}
    fetched, spawned = [], []
    real_ra = L._refresh_async
    L._get = lambda url: fetched.append(url)
    L._refresh_async = lambda tag, fn: spawned.append(tag)
    try:
        ov = L.overlay(dict(board, asof={"board": 123.0}))
    finally:
        L._get = real_get
        L._refresh_async = real_ra
    g0, g1 = ov["games"]
    ck("NF3 the overlay replaces a stale slate's state, score and records from the caches, never fetching on the "
       "request path, and does not touch the cached board it was handed",
       g0["state"] == "post" and g0["status_detail"] == "Final" and (g0["away_score"], g0["home_score"]) == (27, 24)
       and g0["away_rec"] == "8-3" and g0["home_rec"] == "7-4"
       and g1["state"] == "pre" and g1["away_rec"] == "5-7" and g1["home_rec"] == "6-5"
       and board["games"][0]["state"] == "pre" and board["games"][0]["away_rec"] == "stale" and not fetched,
       str((g0, g1, fetched)))
    ck("NF3 ...and names the bye teams and when the board, schedule and records were each read",
       ov["byes"] == ["IND", "LV", "NYJ", "BAL"] and ov["asof"]["board"] == 123.0
       and ov["asof"]["schedule"] and ov["asof"]["records"] and not spawned,
       str(ov.get("asof")))
    L._cache[("nfl_rtg", season)] = (time.time() - 7200, L._cache[("nfl_rtg", season)][1])     # past its TTL
    spawned.clear()
    L._refresh_async = lambda tag, fn: spawned.append(tag)
    try:
        L.overlay(dict(board))
    finally:
        L._refresh_async = real_ra
        L._cache.clear(); L._attempts.clear()
    ck("NF3 a stale standings cache is refreshed in the background, not on the request",
       any(t[0] == "rtg" for t in spawned), str(spawned))
    mt = L.mt_label(1796607000.0)       # 2026-12-07 01:30:00 UTC = Sunday 6:30 PM MST
    ck("NF3 the server's own stamp is Mountain time", mt == "Sun 6:30 PM MT", str(mt))

    # ---- NF4 the fallback week board ------------------------------------------------------------------------------
    saved = {k: getattr(L, k) for k in ("team_ratings", "schedule", "team_offense", "team_leaders")}
    rt25 = {ab: {"name": ab, "id": str(i), "w": 14 if ab == "SEA" else 7, "l": 3 if ab == "SEA" else 9, "t": 0 if ab == "SEA" else 1,
                 "g": 17, "rec": "14-3" if ab == "SEA" else "7-9-1", "pf_pg": 24.0, "pa_pg": 21.0}
            for i, ab in enumerate(("SEA", "DAL"))}
    rt26 = {"SEA": dict(rt25["SEA"], rec="6-5", w=6, l=5), "DAL": dict(rt25["DAL"], rec="5-7", w=5, l=7, t=0)}
    try:
        L.team_ratings = lambda s: rt25 if s == 2025 else rt26
        L.schedule = lambda wk, s, st=2: [_g("SEA", "DAL", "2026-12-08T01:15Z", "pre")]
        L.team_offense = lambda s, t: None
        L.team_leaders = lambda s, t, g: []
        b = L._build_board(13, 2026)
    finally:
        for k, v in saved.items():
            setattr(L, k, v)
    gm = b["games"][0]
    ck("NF4 the fallback board's cards carry THIS season's records (SEA 6-5, DAL 5-7), last season's beside them "
       "labelled, and its own build time",
       (gm["home_rec"], gm["away_rec"]) == ("6-5", "5-7") and (gm["home_rec_prev"], gm["away_rec_prev"]) == ("14-3", "7-9-1")
       and b["rec_season"] == 2026 and b["ratings_season"] == 2025 and b["built_at"] > 0, str(gm))

    # ---- NF5 the season sim's week cache --------------------------------------------------------------------------
    S._WK_CACHE.clear()
    real_fetch = S._fetch_week
    seq = [[{"week": 4, "home": "DAL", "away": "SEA", "final": True, "home_won": False, "tie": True,
             "state": "post", "date": "2026-10-04T17:00Z"}], None, None]
    S._fetch_week = lambda season, wk: seq.pop(0)
    try:
        first = S._week_games("2026", 4)
        # a final week sits in the cache twelve hours -- age it past that to force the refetch that FAILS
        S._WK_CACHE[("2026", 4)] = (time.time() - 13 * 3600, S._WK_CACHE[("2026", 4)][1])
        again = S._week_games("2026", 4)
        cold = S._week_games("2026", 9)
    finally:
        S._fetch_week = real_fetch
    ck("NF5 a failed week fetch is never cached and never empties a week: the last good copy is served, and a "
       "week never fetched is empty rather than raising",
       first and again == first and cold == [] and ("2026", 9) not in S._WK_CACHE, str((again, cold)))
    S._WK_CACHE.clear()
    S._WK_CACHE[("2026", 5)] = (time.time() - 120, [{"week": 5, "home": "A", "away": "B", "final": False, "state": "in",
                                                      "date": "2026-10-11T17:00Z"}])
    got = []
    S._fetch_week = lambda season, wk: (got.append(wk), [])[1]
    try:
        S._week_games("2026", 5)
    finally:
        S._fetch_week = real_fetch
        S._WK_CACHE.clear()
    ck("NF5 a week with a game in play is refetched after two minutes (the flat six hours it replaces)", got == [5], str(got))
    sched = [{"week": 4, "home": "DAL", "away": "SEA", "final": True, "home_won": False, "tie": True},
             {"week": 5, "home": "DAL", "away": "NE", "final": True, "home_won": True},
             {"week": 6, "home": "SEA", "away": "NE", "final": False}]
    real_fs = S.full_schedule
    S.full_schedule = lambda season: sched
    try:
        banked = S._banked("2026")
    finally:
        S.full_schedule = real_fs
    ck("NF5 a tie banks a tie for each side (it was scored a road win and a home loss)",
       banked["DAL"] == (1, 0, 1, 0) and banked["SEA"] == (0, 0, 1, 1), str(banked))
    # team_detail: Thursday's final must not make the week 'played' for a team whose game is Sunday
    sched2 = [{"week": 13, "home": "LAR", "away": "KC", "final": True, "home_won": True},
              {"week": 13, "home": "SEA", "away": "DAL", "final": False}]
    seen = []
    real_sw, real_names = S._sleeper_week, dict(S._NAMES)
    S.full_schedule = lambda season: sched2
    S._sleeper_week = lambda kind, season, wk: (seen.append((kind, wk)), [])[1]
    S._NAMES.update({"SEA": "Seahawks"})
    try:
        S.team_detail("SEA", 2026)
    finally:
        S.full_schedule, S._sleeper_week = real_fs, real_sw
        S._NAMES.clear()
        S._NAMES.update(real_names)
    ck("NF5 team_detail counts a week as played for THIS team only: Seattle's week 13 is still projected while Kansas "
       "City's Thursday final is in the books",
       ("projections", 13) in seen and ("stats", 13) not in seen, str(sorted(set(seen))[:6]))

    # ---- NF6 dates, in the page's own code ------------------------------------------------------------------------
    js = open(os.path.join(_ROOT, "static", "app.js")).read()
    funcs = "\n".join(_js_func(js, n) for n in ("fmtStartTime", "mtDayLabel", "mtWhen", "mtStamp", "nflGameWhen", "nflRec"))
    out = _node_eval(funcs, '[mtWhen("2026-12-07T01:20Z"), mtWhen("2026-12-04T01:15Z"), mtWhen("2026-12-08T01:15Z"), '
                            'mtWhen("2026-12-06T18:00Z"), mtStamp(1796607000), '
                            'nflGameWhen({date:"2026-12-07T23:00Z",date_approx:true}), nflRec({wins:7,losses:9,ties:1}), nflRec({wins:5,losses:7})]')
    want = ('["Sun, Dec 6, 6:20 PM MT","Thu, Dec 3, 6:15 PM MT","Mon, Dec 7, 6:15 PM MT","Sun, Dec 6, 11:00 AM MT",'
            '"Sun 6:30 PM MT","Mon, Dec 7 (day only)","7-9-1","5-7"]')
    ck("NF6 ESPN's UTC stamps read in Mountain time on a UTC host: Sunday night's 01:20Z is Sunday 6:20 PM MT, "
       "Thursday's 8:15 PM ET is Thursday 6:15 PM MT, Monday night's is Monday; a Kalshi-derived date says it is a day only",
       out is None or out == want, f"{out} != {want}")
    bad = re.findall(r'\(g\.date \|\| ""\)\.slice\((?:0, 10|11, 16)\)', js)
    ck("NF6 no card prints a slice of the UTC stamp as its date or time (the NFL, college, NBA and NHL cards did)",
       not bad and 'toLocaleString([], { weekday: "short", hour: "numeric"' not in js, str(bad))
    ck("NF6 the NFL cards show kickoff day, status (final / live), records and updated stamps from the payload",
       js.count("nflGameWhen(g)") >= 2 and js.count("nflStatusChip(g)") >= 2 and "nflAsofLine(d.asof)" in js and "nflRecsNote(d)" in js,
       "")

    # ---- NF7 the season in January ---------------------------------------------------------------------------------
    import clock
    import datetime as _dt
    import nfl_schedule
    import nfl_deep_season
    real_today = clock.today_et
    keys = []
    real_cached = nfl_schedule._racing._cached
    nfl_schedule._racing._cached = lambda key, ttl, fn: (keys.append(key), {})[1]
    clock.today_et = lambda: _dt.date(2027, 1, 20)
    try:
        nfl_schedule.schedule()
    finally:
        clock.today_et = real_today
        nfl_schedule._racing._cached = real_cached
    ck("NF7 in January the schedule asks for the season that began last September (2026), not the calendar year",
       keys == [("nfl_schedule", 2026)] and "_t.month >= 3" in inspect.getsource(nfl_deep_season.run_deep), str(keys))

    # ---- NF9 outages: keep the good copy, hold the retries ----------------------------------------------------------
    L._cache.clear(); L._attempts.clear()
    good = [_g("A", "B", iso(-600), "in", 7, 3, "Q2 3:00")]
    key = ("nfl_sched", 13, 2026, 2)
    L._cache[key] = (time.time() - 300, good)               # stale for an in-play week (60 s)
    n_get = []
    L._get = lambda url: (n_get.append(url), None)[1]       # ESPN dark
    L._kalshi_schedule = lambda: [dict(_g("A", "B", "2026-12-06T23:00Z", "pre"), date_approx=True)]
    try:
        r1 = L.schedule(13, 2026)
        k1 = len(n_get)
        r2 = L.schedule(13, 2026)
        k2 = len(n_get)
        r3 = L.team_ratings("2026")
        L._cache[("nfl_rtg", 2026)] = (time.time() - 7200, {"DAL": {"w": 5, "l": 7, "t": 0, "g": 12}})
        L._attempts.clear()
        r4 = L.team_ratings(2026)
        L._cache.clear(); L._attempts.clear()
        r5 = L.schedule(13, 2026)                           # nothing held: the placeholder is the last resort
    finally:
        L._get = real_get
        L._kalshi_schedule = _KS
        L._cache.clear(); L._attempts.clear()
    ck("NF9 a failed refetch of a held schedule returns the held copy (state 'in' stays 'in'), never None or the "
       "Kalshi placeholder, and the next request inside the hold fetches nothing",
       r1 is good and r2 is good and k2 == k1 and r1[0]["state"] == "in", str((r1, len(n_get), k1)))
    ck("NF9 the same for standings (and a string season is the same key as an int)",
       r4 == {"DAL": {"w": 5, "l": 7, "t": 0, "g": 12}} and r3 is None, str((r3, r4)))
    ck("NF9 with nothing held, the Kalshi-derived week is still the last resort (flagged date_approx)",
       r5 and r5[0].get("date_approx") is True, str(r5))
    L._cache[("nfl_sched", 13, 2026, 2)] = (time.time(), [dict(_g("A", "B", "2026-12-06T23:00Z", "pre"), date_approx=True)])
    L._cache[("nfl_rtg", 2026)] = (time.time(), {})
    ov2 = L.overlay({"season": 2026, "week": 13, "games": [_g("A", "B", iso(-600), "in")]})
    L._cache.clear(); L._attempts.clear()
    ck("NF9 the overlay never swaps in a Kalshi-derived week",
       ov2["games"][0]["state"] == "in" and ov2["games"][0]["date"] == iso(-600), str(ov2["games"]))
    L._cache[("nfl_sched", 13, 2026, 2)] = (time.time(), [_g("C", "D", iso(3600), "pre")])
    ov3 = L.overlay({"season": 2026, "week": 13, "games": [_g("C", "D", iso(3600), "post")]})
    L._cache.clear(); L._attempts.clear()
    ck("NF9 ...and in/post is not downgraded to pre by an older schedule copy", ov3["games"][0]["state"] == "post", str(ov3))
    S._WK_CACHE.clear(); S._WK_TRIED.clear()
    cnt = []
    S._fetch_week = lambda season, wk: (cnt.append(wk), None)[1]
    try:
        for _ in range(3):
            S.full_schedule("2026")
    finally:
        S._fetch_week = real_fetch
        S._WK_CACHE.clear(); S._WK_TRIED.clear()
    ck("NF9 a dead ESPN costs one fetch a week per hold, not one per full_schedule call (54 fetches measured)",
       len(cnt) == 18, str(len(cnt)))
    ev = lambda hs, as_, name: {"events": [{"date": "2026-10-04T17:00Z", "competitions": [{"status": {"type": {"state": "post", "name": name}},
         "competitors": [{"homeAway": "home", "score": str(hs), "team": {"abbreviation": "DAL"}},
                         {"homeAway": "away", "score": str(as_), "team": {"abbreviation": "SEA"}}]}]}]}
    real_gj = S.racing._get_json
    try:
        S.racing._get_json = lambda url, timeout=15: ev(0, 0, "STATUS_FINAL")
        voided = S._fetch_week("2026", 4)
        S.racing._get_json = lambda url, timeout=15: ev(20, 20, "STATUS_FINAL")
        tied = S._fetch_week("2026", 4)
        S.racing._get_json = lambda url, timeout=15: ev(20, 17, "STATUS_POSTPONED")
        odd = S._fetch_week("2026", 4)
    finally:
        S.racing._get_json = real_gj
    ck("NF9 a scoreless 'post' or a non-final status is not a result; 20-20 final is a tie",
       not voided[0]["final"] and tied[0]["final"] and tied[0]["tie"] and not odd[0]["final"], str((voided, tied, odd)))
    import mp_season
    sched3 = [{"week": 1, "home": "DAL", "away": "SEA", "final": True, "home_won": False, "tie": True},
              {"week": 2, "home": "DAL", "away": "NE", "final": False}]
    real_fs, real_rt, real_mp = S.full_schedule, S._ratings, mp_season.run
    S.full_schedule = lambda season: sched3
    S._ratings = lambda season: {ab: 8.5 for ab in S._DIV_OF}
    mp_season.run = lambda *a, **k: None
    try:
        sim = S.run_season("2026", n=4, seed=1)
    finally:
        S.full_schedule, S._ratings, mp_season.run = real_fs, real_rt, real_mp
    tm = {t["abbr"]: t for t in sim["teams"]}
    ck("NF9 run_season banks a tie as a tie (DAL 0-0-1, SEA 0-0-1) and not as a road win",
       (tm["DAL"]["wins"], tm["DAL"]["losses"], tm["DAL"]["ties"]) == (0, 0, 1)
       and (tm["SEA"]["wins"], tm["SEA"]["losses"], tm["SEA"]["ties"]) == (0, 0, 1), str((tm["DAL"], tm["SEA"])))
    ck("NF9 the fallback board carries date_approx",
       '"date_approx": bool(g.get("date_approx"))' in inspect.getsource(L._build_board), "")

    # ---- NF10 a caller beside a slow SUCCESSFUL cold fetch must get games, not the hold ---------------------------------
    import threading
    L._cache.clear(); L._attempts.clear()
    S._WK_CACHE.clear(); S._WK_TRIED.clear()
    games_ok = [_g("A", "B", iso(86400), "pre")]
    wk_ok = [{"week": 3, "home": "A", "away": "B", "final": False, "state": "pre", "date": iso(86400)}]

    def slow_get(url):
        time.sleep(0.4)
        return {"events": []}
    _pe = L._parse_events
    L._parse_events = lambda ev: games_ok
    L._get = slow_get
    S._fetch_week = lambda season, wk: (time.sleep(0.4), wk_ok)[1]
    res = {}
    try:
        def go(tag):
            res[tag] = (L.schedule(14, 2026), S._week_games("2026", 3))
        ta = threading.Thread(target=go, args=("a",))
        ta.start()
        time.sleep(0.1)
        go("b")
        ta.join()
    finally:
        L._parse_events = _pe
        L._get = real_get
        S._fetch_week = real_fetch
        L._cache.clear(); L._attempts.clear()
        S._WK_CACHE.clear(); S._WK_TRIED.clear()
    ck("NF10 a second caller arriving while a cold key's first fetch is in flight gets the games, in both modules "
       "(the hold used to start before the fetch: None / [] after every deploy's cold start)",
       all(res[t][0] == games_ok and res[t][1] == wk_ok for t in ("a", "b")), str(res))
    ck("NF10 the hold starts at a failure and is cleared by a success",
       "_attempts.pop(key" in inspect.getsource(L._cached) and "_WK_TRIED.pop(key" in inspect.getsource(S._week_games), "")

    # ---- NF8 the futures board's records ----------------------------------------------------------------------------
    import app as A
    real_snap = L.records_snapshot
    L.records_snapshot = lambda season: ({"DAL": {"w": 5, "l": 7, "t": 0}, "SEA": {"w": 6, "l": 5, "t": 0},
                                          "CHI": {"w": 8, "l": 3, "t": 1}}, 1796607000.0)
    try:
        b = {"season": 2026, "markets": {"division": {"teams": [
            {"abbr": "DAL", "wins": 4, "losses": 7, "ties": 0}, {"abbr": "SEA", "wins": 6, "losses": 5, "ties": 0},
            {"abbr": "CHI", "wins": 8, "losses": 4, "ties": 0}]}}}
        out = A._nfl_futures_records(b)
    finally:
        L.records_snapshot = real_snap
    rows = {r["abbr"]: r for r in out["markets"]["division"]["teams"]}
    ck("NF8 the futures rows carry the standings' record with ties (DAL 5-7, CHI 8-3-1), name the clubs the "
       "simulation predates, and say when the standings were read",
       (rows["DAL"]["wins"], rows["DAL"]["losses"]) == (5, 7) and rows["CHI"]["ties"] == 1
       and out["sim_behind"] == ["CHI", "DAL"] and out["records_asof"] == 1796607000.0, str(out))
    src = inspect.getsource(A.api_nfl_slate) + inspect.getsource(A.api_nfl_week)
    ck("NF8 the slate and week routes overlay the caches (and the slate's own build time rides in)",
       "nfl_live.overlay" in src and "nfl_game_sim._cache.get" in src, "")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
