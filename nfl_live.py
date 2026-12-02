"""NFL week board: modeled scores, yards, TDs + key-player projections.

Mirrors the MLB "today" slate (a card per game with a modeled score, a win-
probability bar and per-team detail), but for football. Ratings come from the
last COMPLETED season's standings ALL year (board() sets rt_season = season - 1;
nothing here blends the current season in), and the schedule comes from the
current season, skipping preseason (ESPN seasontype=2). The in-season,
matchup-adjusted numbers live on the drive-engine slate (nfl_game_sim off
Sleeper's weekly projections), not on this board.

Data is ESPN's public API (same source as the live scoreboard + racing feeds):
  - standings                -> points for/against per team (the score model)
  - teams/{id}/statistics    -> pass / rush yards + TDs per game (yard model)
  - teams/{id}/leaders       -> each team's passing/rushing/receiving leader
                                (resolved to a name for the key-player props)

ESPN rate-limits a big fan-out, so the board is assembled in a NON-BLOCKING
background thread (like the LoL board) and the frontend polls until it lands.
"""

import math as _math
import clock
import threading as _threading
import time as _time
import concurrent.futures as _cf

import racing                       # reuse racing._get_json (ESPN-friendly getter)
import errlog
import predlog

_CORE = "http://sports.core.api.espn.com/v2/sports/football/leagues/nfl"
_SITE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"

_cache = {}                         # key -> (epoch, value)


def _cached(key, ttl, fn, ttl_fn=None):
    """`ttl_fn(value)` (optional) decides the lifetime from what was fetched:
    a schedule is good for an hour on a quiet Wednesday and for a minute while
    a game is in progress (2026-12-02 audit: a flat hour left a finished game
    reading "pre" -- and its Watch button live -- for up to an hour and a half)."""
    hit = _cache.get(key)
    now = _time.time()
    if hit and now - hit[0] < (ttl_fn(hit[1]) if ttl_fn else ttl):
        return hit[1]
    # An outage must not be retried on every request (measured: 30 fetch rounds
    # in 1.3 s with ESPN dead): after an attempt, hold RETRY_HOLD_S and serve
    # what is held (the last good copy, or None).
    if now - _attempts.get(key, 0.0) < RETRY_HOLD_S:
        return hit[1] if hit else None
    val = fn()
    if val is not None:              # never cache a failed fetch
        _cache[key] = (_time.time(), val)
        _attempts.pop(key, None)
        return val
    _attempts[key] = _time.time()    # the hold starts at a FAILURE, never at a fetch in flight
    # A failed refetch keeps the last good copy: returning None here put an
    # in-play game back to "pre" through the Kalshi fallback.
    return hit[1] if hit else None


RETRY_HOLD_S = 60
_attempts = {}                      # key -> epoch of the last fetch attempt


def asof(key):
    """Epoch the cached value under `key` was fetched, or None."""
    hit = _cache.get(key)
    return hit[0] if hit else None


def _get(url):
    try:
        return racing._get_json(url, timeout=15)
    except Exception as _e:
        errlog.note("NFL-espn-fetch", _e, path=url.split("?")[0][-120:])
        return None


# ---- Model constants --------------------------------------------------------
_HFA = 1.3                          # home-field points edge per side (~2.6 spread)
_MARGIN_SD = 13.2                   # SD of an NFL game's final margin
_DEF_DAMP = 0.5                     # how hard opponent defense swings a yardage line
_TD_POINTS = 6.95                   # avg points per "touchdown-equivalent" drive


def _norm_cdf(z):
    return 0.5 * (1.0 + _math.erf(z / _math.sqrt(2)))


def _season():
    """Upcoming NFL season year (a new season is 'current' from March on)."""
    t = clock.today_et()
    return t.year if t.month >= 3 else t.year - 1


# ---- Team ratings (scoring) -------------------------------------------------
def record_str(w, l, t=0):
    """'5-7' or '7-9-1' (the tie only when there is one, as ESPN writes it)."""
    w, l, t = int(w or 0), int(l or 0), int(t or 0)
    return f"{w}-{l}-{t}" if t else f"{w}-{l}"


def _in_season_now():
    """Regular season and its January tail: standings move weekly, so the
    ratings cache must not sit for hours between Sunday and Tuesday."""
    return clock.today_et().month in (9, 10, 11, 12, 1)


def _ratings_ttl(_val=None):
    return 1800 if _in_season_now() else 6 * 3600


def team_ratings(season):
    """{abbr: {name, id, w, l, t, g, rec, pf_pg, pa_pg}} from one standings call.

    Cached 30 minutes in season, 6 h otherwise (it was 6 h all year: Monday
    night's result reached Tuesday's screens up to six hours late). The call
    names `seasontype=2` and refuses a payload whose own seasonType is not the
    regular season: a bare /standings has served the PRESEASON (all 0-0) until
    opening night on the NBA and NHL boards, and ESPN answers `seasontype=1`
    with the exhibition table (its own seasonType 1).
    Ties are kept -- the old record string dropped them, so Dallas's 2025
    read 7-9 for a 7-9-1 season."""
    season = int(season)
    def build():
        d = _get(f"https://site.api.espn.com/apis/v2/sports/football/nfl/standings?season={season}&seasontype=2")
        if not d:
            return None
        out = {}
        for grp in d.get("children", []):
            sdg = grp.get("standings", {})
            if sdg.get("seasonType") not in (None, 2):
                errlog.note("NFL-standings-type",
                            msg=f"season {season}: standings came back seasonType {sdg.get('seasonType')}")
                return None
            for e in sdg.get("entries", []):
                st = {s["name"]: s.get("value") for s in e.get("stats", [])}
                w, l, t = st.get("wins") or 0, st.get("losses") or 0, st.get("ties") or 0
                g = (w + l + t) or 1
                out[e["team"]["abbreviation"]] = {
                    "name": e["team"].get("displayName"), "id": e["team"].get("id"),
                    "w": int(w), "l": int(l), "t": int(t), "g": int(g),
                    "rec": record_str(w, l, t),
                    "pf_pg": round((st.get("pointsFor") or 0) / g, 2),
                    "pa_pg": round((st.get("pointsAgainst") or 0) / g, 2)}
        return out or None
    return _cached(("nfl_rtg", season), 6 * 3600, build, ttl_fn=_ratings_ttl)


# ---- Team offense (yards / TDs) ---------------------------------------------
def team_offense(season, tid):
    """{pass_ypg, rush_ypg, pass_td_g, rush_td_g, tot_td_g} for a team. Cached 24h."""
    def build():
        d = _get(f"{_CORE}/seasons/{season}/types/2/teams/{tid}/statistics")
        if not d:
            return None
        cats = {c["name"]: {s["name"]: s.get("value") for s in c["stats"]}
                for c in d.get("splits", {}).get("categories", [])}
        pas, rus = cats.get("passing", {}), cats.get("rushing", {})
        g = (pas.get("gamesPlayed") or 17) or 17
        return {"pass_ypg": round(pas.get("passingYardsPerGame") or 0, 1),
                "rush_ypg": round(rus.get("rushingYardsPerGame") or 0, 1),
                "pass_td_g": round((pas.get("passingTouchdowns") or 0) / g, 2),
                "rush_td_g": round((rus.get("rushingTouchdowns") or 0) / g, 2),
                "tot_td_g": round((pas.get("totalTouchdowns") or 0) / g, 2)}
    return _cached(("nfl_off", season, tid), 24 * 3600, build)


# ---- Key players (leaders) --------------------------------------------------
_LEAD_CATS = [("passingLeader", "QB", "pass"), ("rushingLeader", "RB", "rush"),
              ("receivingLeader", "WR", "rec")]


def team_leaders(season, tid, games):
    """[{role, name, pos, ypg, kind}] -- the passing/rushing/receiving leaders.
    Two hops (team leaders -> athlete name), so it's cached 24h."""
    def build():
        d = _get(f"{_CORE}/seasons/{season}/types/2/teams/{tid}/leaders")
        if not d:
            return None
        by = {c["name"]: c for c in d.get("categories", [])}
        out = []
        for cat, role, kind in _LEAD_CATS:
            lst = (by.get(cat) or {}).get("leaders") or []
            if not lst:
                continue
            top = lst[0]
            ref = (top.get("athlete") or {}).get("$ref")
            name = None
            if ref:
                a = _get(ref)
                name = (a or {}).get("displayName")
            out.append({"role": role, "kind": kind, "name": name or role,
                        "ypg": round((top.get("value") or 0) / (games or 17), 1)})
        return out
    return _cached(("nfl_lead", season, tid), 24 * 3600, build) or []


# ---- Schedule ---------------------------------------------------------------
def _score(c):
    try:
        return int(float(c.get("score")))
    except (TypeError, ValueError):
        return None


def _parse_events(events):
    out = []
    for e in events or []:
        comp = (e.get("competitions") or [{}])[0]
        cs = comp.get("competitors", [])
        home = next((c for c in cs if c.get("homeAway") == "home"), None)
        away = next((c for c in cs if c.get("homeAway") == "away"), None)
        if not home or not away:
            continue
        stype = comp.get("status", {}).get("type", {})
        out.append({
            "date": e.get("date"),
            "state": stype.get("state"),
            # "Final", "Final/OT", "Q3 4:12", "Halftime": what the card prints
            # beside a game that is not a pre-game one
            "detail": stype.get("shortDetail") or stype.get("detail"),
            "home_score": _score(home), "away_score": _score(away),
            "home": home["team"]["abbreviation"], "away": away["team"]["abbreviation"],
            "home_id": home["team"].get("id"), "away_id": away["team"].get("id"),
            "home_name": home["team"].get("shortDisplayName"),
            "away_name": away["team"].get("shortDisplayName"),
            # London, Munich, Mexico City, Sao Paulo: the "home" side has no
            # crowd, and the DFS game engine plays these with home field off
            "neutral": bool(comp.get("neutralSite")),
            # DraftKings' pre-game moneyline, de-vigged (shadow bucket nfl_book)
            "book": predlog.book_probs(comp)})
    return out


# For the Kalshi-derived fallback: suffix team codes -> display names.
_TEAM_NAME = {
    "ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills",
    "CAR": "Panthers", "CHI": "Bears", "CIN": "Bengals", "CLE": "Browns",
    "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers",
    "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars", "KC": "Chiefs",
    "LAC": "Chargers", "LAR": "Rams", "LV": "Raiders", "MIA": "Dolphins",
    "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants",
    "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SEA": "Seahawks",
    "SF": "49ers", "TB": "Buccaneers", "TEN": "Titans", "WSH": "Commanders",
    # Kalshi-native spellings that differ from the app's canon.
    "WAS": "Commanders", "JAC": "Jaguars", "LA": "Rams",
}
_MON = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
        "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}


def _kalshi_schedule():
    """The exchange's own game list as a schedule of last resort.

    Kalshi's event suffix carries everything a slate needs -- 26AUG21LVHOU is
    a date and an away/home pair -- and the exchange listing 48 games is not
    affected by ESPN's WAF deciding it dislikes this host. Weeks are unknown
    here, so this returns the upcoming window and every requested week gets
    the same real games: a degraded mode that shows tonight's slate beats an
    honest empty tab."""
    import re as _re
    import kalshi_nfl
    try:
        idx = kalshi_nfl.index() or {}
    except Exception:
        return []
    today = clock.today_et()
    lo = (today - __import__("datetime").timedelta(days=1)).isoformat()
    hi = (today + __import__("datetime").timedelta(days=6)).isoformat()
    out = []
    for suffix in idx:
        m = _re.match(r"^(\d{2})([A-Z]{3})(\d{2})([A-Z]+)$", suffix or "")
        if not m or m.group(2) not in _MON:
            continue
        date = f"20{m.group(1)}-{_MON[m.group(2)]:02d}-{int(m.group(3)):02d}"
        if not (lo <= date <= hi):
            continue
        pair = m.group(4)
        split = None
        for i in range(2, min(4, len(pair) - 1) + 1):
            aw, hm = pair[:i], pair[i:]
            if aw in _TEAM_NAME and hm in _TEAM_NAME:
                split = (aw, hm)
                break
        if not split:
            continue
        aw, hm = split
        # The suffix carries a DATE, not a kickoff: 23:00Z is a placeholder, so
        # the card must show the day only (date_approx) -- 23:00Z is 4 pm MT,
        # and a night game would be filed under a time it never kicks off at.
        out.append({"date": date + "T23:00Z", "date_approx": True, "state": "pre",
                    "home": hm, "away": aw, "home_id": None, "away_id": None,
                    "home_name": _TEAM_NAME[hm], "away_name": _TEAM_NAME[aw]})
    out.sort(key=lambda g: g["date"])
    return out


def _kick_ts(g):
    import datetime as _dt
    try:
        return _dt.datetime.fromisoformat((g.get("date") or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def sched_ttl(games, now=None):
    """How long a fetched week stays good, read off its own games.

    60 s while a game is in progress or ESPN still says "pre" after the
    kickoff (the feed lags the whistle); 2 min inside two hours of a kickoff;
    10 min once some of the week has finished and the rest has not (results
    are landing); 12 h when every game is final (a final is immutable); an
    hour otherwise. The flat hour it replaces read a game that had ended as
    "pre" for up to 90 minutes with the board's own half-hour rebuild on top."""
    now = now or _time.time()
    states = [(g.get("state") or "").lower() for g in games or []]
    if not states:
        return 600
    if any(g.get("date_approx") for g in games):
        return 600
    if "in" in states:
        return 60
    for g, st in zip(games, states):
        k = _kick_ts(g)
        if st == "pre" and k is not None:
            if k <= now:
                return 60
            if k - now <= 7200:
                return 120
    if all(st == "post" for st in states):
        return 12 * 3600
    if "post" in states:
        return 600
    return 3600


def schedule(week, season, seasontype=2):
    """Week `week` of `season`. `seasontype` 2 = regular season, 1 = PRESEASON.

    Preseason used to be unreachable here, which made the whole NFL board look
    dead through August -- the Hall of Fame game and three weeks of exhibitions
    are real games that Kalshi books moneylines, spreads and totals on. Cached 1h,
    keyed on the season type so the two do not collide.

    THREE SOURCES, in order. ESPN's site API is the normal one. Its cdn mirror
    (same events schema inside content.sbData) answers when the site API's WAF
    refuses this host -- which it did for a whole evening, 403 on every fetch,
    emptying the NFL tab. And when ESPN is dark entirely, the slate is derived
    from Kalshi's own listings: real games, unknown weeks."""
    def build():
        d = _get(f"{_SITE}/scoreboard?seasontype={seasontype}&week={week}&dates={season}")
        out = _parse_events((d or {}).get("events"))
        if out:
            # ESPN names the clubs idle this week on the scoreboard itself
            # (week 13, 2026: IND, LV, NYJ, BAL). Kept beside the schedule so a
            # bye is shown as a bye, never as a missing game.
            byes = [t.get("abbreviation") for t in ((d or {}).get("week") or {}).get("teamsOnBye") or []
                    if t.get("abbreviation")]
            _cache[("nfl_bye", week, season, seasontype)] = (_time.time(), byes)
        if not out:
            d2 = _get(f"https://cdn.espn.com/core/nfl/scoreboard?xhr=1"
                      f"&year={season}&seasontype={seasontype}&week={week}")
            sb = ((d2 or {}).get("content") or {}).get("sbData") or {}
            out = _parse_events(sb.get("events"))
        prior = _cache.get(("nfl_sched", week, season, seasontype))
        if not out and prior and not any(g.get("date_approx") for g in prior[1]):
            return None             # ESPN dark but we hold its copy: never swap in placeholders
        if not out:
            out = _kalshi_schedule()
            if out:
                errlog.note("NFL-sched-kalshi-fallback",
                            msg=f"ESPN dark; serving {len(out)} Kalshi-derived "
                                f"games for wk{week} st{seasontype}")
        return out or None
    return _cached(("nfl_sched", week, season, seasontype), 3600, build, ttl_fn=sched_ttl)


# ---- Freshness overlay --------------------------------------------------------
# The slate (nfl_game_sim) is a simulation board built at most every half hour,
# and a PC-built copy is served up to its grace past that: its per-game `state`
# and the team records beside it are whatever they were at build time. This
# overlays the CURRENT schedule state, scores and standings from this module's
# own caches -- never a fetch on the request path -- and names when each read
# was made, so a card can say "updated 6:12 PM MT" and a stale one can be seen.
_refreshing = set()


def _refresh_async(tag, fn):
    """Single-flight daemon refresh of a cache the request path only peeks."""
    if tag in _refreshing:
        return
    _refreshing.add(tag)

    def _bg():
        try:
            fn()
        except Exception as _e:
            errlog.note("NFL-refresh-bg", _e, path=str(tag)[:80])
        finally:
            _refreshing.discard(tag)
    _threading.Thread(target=_bg, daemon=True).start()


def records_snapshot(season):
    """({abbr: {w, l, t, rec}}, epoch) from the cached standings, refreshing in
    the background when past its TTL; ({}, None) before the first fetch."""
    key = ("nfl_rtg", season)
    hit = _cache.get(key)
    if not hit or _time.time() - hit[0] >= _ratings_ttl():
        _refresh_async(("rtg", season), lambda: team_ratings(season))
    if not hit:
        return {}, None
    return {ab: {"w": r.get("w", 0), "l": r.get("l", 0), "t": r.get("t", 0),
                 "rec": r.get("rec") or record_str(r.get("w"), r.get("l"), r.get("t"))}
            for ab, r in hit[1].items()}, hit[0]


def overlay(payload):
    """A copy of a slate payload with each game's live state, status detail,
    score and both teams' CURRENT-season record from the caches, plus
    `asof` = {board, schedule, records} epochs (None where unknown)."""
    if not isinstance(payload, dict) or not payload.get("games"):
        return payload
    season = int(payload.get("season") or _season())
    week = int(payload.get("week") or 1)
    pre = bool(payload.get("preseason"))
    st_type = 1 if pre else 2
    skey = ("nfl_sched", week, season, st_type)
    hit = _cache.get(skey)
    if not hit or _time.time() - hit[0] >= sched_ttl(hit[1]):
        _refresh_async(("sched", week, season, st_type), lambda: schedule(week, season, st_type))
    by = {}
    for g in (hit[1] if hit else []) or []:
        by[(g["home"], g["away"])] = g
    recs, recs_ts = ({}, None) if pre else records_snapshot(season)
    out = dict(payload)
    games = []
    for g in payload["games"]:
        g = dict(g)
        live = by.get((g.get("home"), g.get("away")))
        if live and not live.get("date_approx"):
            # A Kalshi-derived week (every game "pre", a placeholder date) is a
            # last resort, never evidence; and state only moves forward.
            _rank = {"pre": 0, "in": 1, "post": 2}
            new = (live.get("state") or "").lower()
            if _rank.get(new, -1) >= _rank.get((g.get("state") or "").lower(), 0):
                g["state"] = new
                g["status_detail"] = live.get("detail")
                g["home_score"], g["away_score"] = live.get("home_score"), live.get("away_score")
            if live.get("date"):
                g["date"] = live["date"]
        for side in ("home", "away"):
            r = recs.get(g.get(side))
            if r:
                g[side + "_rec"] = r["rec"]
        games.append(g)
    out["games"] = games
    bye = _cache.get(("nfl_bye", week, season, st_type))
    if bye is not None and not pre:
        out["byes"] = list(bye[1])
    asof_d = dict(out.get("asof") or {})
    asof_d["schedule"] = hit[0] if hit else None
    asof_d["records"] = recs_ts
    out["asof"] = asof_d
    return out


def mt_label(ts):
    """'Sun 6:12 PM MT' for an epoch -- the owner's clock, whatever the host's."""
    if not ts:
        return None
    import datetime as _dt
    d = _dt.datetime.fromtimestamp(ts, clock.MT)
    h = d.hour % 12 or 12
    return f"{d.strftime('%a')} {h}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'} MT"


# ---- Model ------------------------------------------------------------------
def _def_adj(pa_pg_opp, lg_pa_pg):
    """Yardage multiplier from an opponent's scoring defense (weak D -> more yards)."""
    if lg_pa_pg <= 0:
        return 1.0
    return min(1.22, max(0.82, (pa_pg_opp / lg_pa_pg) ** _DEF_DAMP))


def _team_view(rt, off, leaders, def_adj, exp_pts):
    """Per-team modeled line: matchup-adjusted yards, TDs, and key players."""
    scale = exp_pts / off["tot_td_g"] / _TD_POINTS if off and off["tot_td_g"] else 1.0
    pass_y = round((off["pass_ypg"] if off else 220) * def_adj)
    rush_y = round((off["rush_ypg"] if off else 110) * def_adj)
    tds = round(exp_pts / _TD_POINTS, 1)
    players = []
    for p in (leaders or []):
        adj = def_adj if p["kind"] in ("pass", "rec") else def_adj  # all scale on opp D
        players.append({"role": p["role"], "name": p["name"],
                        "proj_yds": round(p["ypg"] * adj)})
    return {"pass_yds": pass_y, "rush_yds": rush_y, "tds": tds,
            "pass_td": round((off["pass_td_g"] if off else 1.4) * (scale if scale else 1), 1),
            "rush_td": round((off["rush_td_g"] if off else 0.9) * (scale if scale else 1), 1),
            "players": players}


_board_inflight = set()


def board(week=1):
    """Non-blocking: return the cached week board if fresh, else kick a background
    build and return None (frontend polls). Heavy ESPN fan-out -> background."""
    season = _season()
    key = ("nfl_board", week, season)
    hit = _cache.get(key)
    if hit and _time.time() - hit[0] < 1800:
        return hit[1]
    if week not in _board_inflight:
        _board_inflight.add(week)

        def _bg():
            try:
                val = _build_board(week, season)
                if val is not None:
                    _cache[key] = (_time.time(), val)
            finally:
                _board_inflight.discard(week)
        _threading.Thread(target=_bg, daemon=True).start()
    return hit[1] if hit else None


def _build_board(week, season):
    rt_season = season - 1                       # last completed season for ratings
    rtg = team_ratings(rt_season)
    sched = schedule(week, season)
    if not rtg or not sched:
        return None
    lg_pa = sum(r["pa_pg"] for r in rtg.values()) / len(rtg)
    # THIS season's records for the cards. They used to print the RATINGS
    # season's (rtg is last season's table by design): in December 2026 the
    # fallback board showed Seattle 14-3 and Dallas 7-9 -- 2025's -- beside a
    # 6-5 and a 5-7 team. A preseason or unplayed season is 0-0, shown as such.
    cur = team_ratings(season) or {}

    # Pre-fetch offense + leaders for every team on the slate, concurrently.
    tids = {}
    for g in sched:
        for side in ("home", "away"):
            ab = g[side]
            if ab in rtg:
                tids[ab] = rtg[ab]["id"]
    with _cf.ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(lambda ab: team_offense(rt_season, tids[ab]), tids))
        list(ex.map(lambda ab: team_leaders(rt_season, tids[ab], rtg[ab]["g"]), tids))

    games = []
    for g in sched:
        h, a = g["home"], g["away"]
        rh, ra = rtg.get(h), rtg.get(a)
        if not rh or not ra:
            continue
        # Expected points: average of a team's offense and its opponent's defense.
        exp_h = 0.5 * (rh["pf_pg"] + ra["pa_pg"]) + _HFA
        exp_a = 0.5 * (ra["pf_pg"] + rh["pa_pg"]) - _HFA
        margin = exp_h - exp_a
        p_home = _norm_cdf(margin / _MARGIN_SD)
        offh, offa = team_offense(rt_season, rh["id"]), team_offense(rt_season, ra["id"])
        ldh = team_leaders(rt_season, rh["id"], rh["g"])
        lda = team_leaders(rt_season, ra["id"], ra["g"])
        games.append({
            "date": g["date"], "state": g["state"], "date_approx": bool(g.get("date_approx")),
            "home": h, "away": a, "home_name": rh["name"], "away_name": ra["name"],
            "home_rec": (cur.get(h) or {}).get("rec", "0-0"), "away_rec": (cur.get(a) or {}).get("rec", "0-0"),
            "home_rec_prev": rh["rec"], "away_rec_prev": ra["rec"],
            "exp_home": round(exp_h, 1), "exp_away": round(exp_a, 1),
            "exp_total": round(exp_h + exp_a, 1),
            "score_home": max(0, round(exp_h)), "score_away": max(0, round(exp_a)),
            "p_home": round(p_home * 100, 1), "p_away": round((1 - p_home) * 100, 1),
            "fav": h if margin >= 0 else a, "spread": round(abs(margin), 1),
            "home_view": _team_view(rh, offh, ldh, _def_adj(ra["pa_pg"], lg_pa), exp_h),
            "away_view": _team_view(ra, offa, lda, _def_adj(rh["pa_pg"], lg_pa), exp_a),
        })
    if not games:
        return None
    games.sort(key=lambda x: x["date"] or "")
    return {"week": week, "season": season, "ratings_season": rt_season, "rec_season": season,
            "built_at": _time.time(),
            "games": games, "n": len(games),
            "note": "Modeled from %d team ratings; scores are expected points, not "
                    "predictions of the exact final. Yards/TDs adjust for opponent "
                    "defense." % rt_season}
