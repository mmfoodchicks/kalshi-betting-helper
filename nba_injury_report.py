"""The league's injury report, as Vigil can and cannot know it (2026-12-16).

The owner (2026-12-16): the NBA DFS card showed San Antonio's players with a check mark before the Spurs had filed
their report for the second night of a back-to-back -- a previous day's word read as today's confirmation.

What Vigil reads is ESPN's injury listing (nba_matchup.fetch_statuses_read: the players ESPN lists, with ESPN's word
and its own date on each entry). A player ESPN does not list is NOT LISTED -- never "officially available". The one
source that says a team has filed is the league's participation report (nba.com: a timestamped PDF every 15 minutes,
NOT YET SUBMITTED for a team that has not filed). Vigil never reads it: nba.com's terms bar using NBA Statistics with
fantasy or gambling (the owner, 2026-12-16: "Do not violate NBA.com's terms of use"; research/reports/
nba_lineup_sources.md). The card LINKS it (OFFICIAL_URL) for the owner to read himself. So this module says what CAN be
said from what Vigil reads:
  - when each team's LAST scheduled report is due under the league's rule, in its own time zone and in Mountain time,
    and whether that moment is still ahead (since December 2025 every club resubmits on game day, 11 a.m.-1 p.m. local
    -- 8-10 a.m. for a tip at 5 p.m. or earlier -- so the 5 p.m. designation the day before is not the last word; the
    first version of this module, earlier on 2026-12-16, read it as final);
  - whether the team is on the SECOND night of a back-to-back (it played the previous ET day: one ESPN scoreboard
    call, `played_on`), whose only report is due by 1 p.m. local on game day;
  - when ESPN's listing for its game was last read, and how many players it listed.
The card turns that into words (static/nbadfs.js): "not listed" is muted, and amber while the team's report is
still due. Nothing here changes a gate, a projection or a lineup. Pure standard library apart from `played_on`'s
one network read (injected in the guards).
"""
import datetime
import time

# The rule as the league's own page states it for 2025-26 and as the AP reported the December 2025 change; Vigil has not
# read this season's page itself (its terms), so the text says so.
REPORT_RULE = ("The league's rule (its 2025-26 page and the AP, December 2025): a club designates a status by 5 p.m. "
               "local time the day before a game and resubmits on game day between 11 a.m. and 1 p.m. local time "
               "(8-10 a.m. for a tip at 5 p.m. or earlier); for the second night of a back-to-back, by 1 p.m. local "
               "time on game day. Reports are updated until the tip; a club that has not filed reads NOT YET "
               "SUBMITTED on the league's report. Vigil has not checked this season's page itself (nba.com's terms).")
OFFICIAL_URL = "https://www.nba.com/players/injury-report"
NOT_READ = ("Vigil does not read the league's report (nba.com's terms bar fantasy and gambling use of its data). Every "
            "status here is ESPN's listing, your own word, or neither: a player ESPN does not list is 'no injury "
            "designation on ESPN' -- never confirmed available. Open the league's report to check a player yourself, "
            "then confirm him here with its time.")

# each club's home time zone (ESPN's codes, nba_pbp.FRANCHISES): the rule's "local time", as Vigil reads it, is the
# club's own. Phoenix keeps no daylight time; Indianapolis and Toronto keep Eastern's.
TEAM_TZ = {
    "ATL": "America/New_York", "BKN": "America/New_York", "BOS": "America/New_York", "CHA": "America/New_York",
    "CHI": "America/Chicago", "CLE": "America/New_York", "DAL": "America/Chicago", "DEN": "America/Denver",
    "DET": "America/Detroit", "GS": "America/Los_Angeles", "HOU": "America/Chicago",
    "IND": "America/Indiana/Indianapolis", "LAC": "America/Los_Angeles", "LAL": "America/Los_Angeles",
    "MEM": "America/Chicago", "MIA": "America/New_York", "MIL": "America/Chicago", "MIN": "America/Chicago",
    "NO": "America/Chicago", "NY": "America/New_York", "OKC": "America/Chicago", "ORL": "America/New_York",
    "PHI": "America/New_York", "PHX": "America/Phoenix", "POR": "America/Los_Angeles", "SA": "America/Chicago",
    "SAC": "America/Los_Angeles", "TOR": "America/Toronto", "UTAH": "America/Denver", "WSH": "America/New_York",
}
DUE_HOUR_B2B = 13           # the second night of a back-to-back: by 1 p.m. local on game day
DUE_HOUR_DAY_BEFORE = 17    # every other game: a first designation by 5 p.m. local the day before ...
GAMEDAY_CLOSE_HOUR = 13     # ... and a game-day resubmission that closes at 1 p.m. local,
EARLY_TIP_HOUR = 17         # or at 10 a.m. local for a tip at 5 p.m. local or earlier
EARLY_CLOSE_HOUR = 10
PLAYED_OK_TTL_S = 6 * 3600  # a read of yesterday's scoreboard is kept; a failed one is tried again after
PLAYED_FAIL_TTL_S = 600


def _tz(name):
    from zoneinfo import ZoneInfo
    return ZoneInfo(name)


def prev_et_date(date_iso):
    """The ET date before `date_iso` (YYYY-MM-DD)."""
    d = datetime.date.fromisoformat(str(date_iso)[:10])
    return (d - datetime.timedelta(days=1)).isoformat()


def played_on(date_iso, fetch=None, now=None):
    """{"date", "teams": [ESPN club codes that played that ET date], "ok", "read_ts"} -- one ESPN scoreboard read
    (nba_matchup.fetch_games, franchise games only). A failed read is ok=False with no teams: a back-to-back is then
    UNKNOWN, never "no"."""
    now = time.time() if now is None else now
    source = None
    try:
        if fetch is None:
            # through the provider seam (data_sources "nba.scores": ESPN first by default, BALLDONTLIE's free games
            # endpoint when configured): the answer names its source
            import data_sources
            res = data_sources.fetch("nba.scores", empty_ok=True, date=str(date_iso)[:10])
            games, source = res["data"], res["source"]
            if res.get("stale"):
                # no provider answered; the seam served its LAST GOOD answer for this date, explicitly stale -- a past
                # night's games do not change, and the card says how old the read is
                return {"date": str(date_iso)[:10], "ok": True, "read_ts": res["ts"], "source": source,
                        "stale": True, "age_s": res.get("age_s"),
                        "teams": sorted({str(t) for g in games for t in (g.get("home"), g.get("away")) if t})}
        else:
            games = fetch(str(date_iso)[:10]) or []
    except Exception as e:  # ledgered, and the answer says the back-to-back is unknown
        import errlog
        errlog.note("NBAREP-played", e, path=str(date_iso))
        return {"date": str(date_iso)[:10], "teams": [], "ok": False, "read_ts": now, "source": None}
    teams = sorted({str(t) for g in games for t in (g.get("home"), g.get("away")) if t})
    return {"date": str(date_iso)[:10], "teams": teams, "ok": True, "read_ts": now, "source": source}


def _early(tip_ts, z):
    t = datetime.datetime.fromtimestamp(tip_ts, z)
    return (t.hour, t.minute) <= (EARLY_TIP_HOUR, 0)


def due_ts(team, tip_ts, b2b):
    """The epoch the club's LAST scheduled report for this game is due, in its own time zone: 1 p.m. on game day (a
    back-to-back's only report, or every other club's game-day resubmission), 10 a.m. for a club NOT on a back-to-back
    whose tip is at 5 p.m. local or earlier. With the back-to-back unknown (b2b None) the later of the two -- never a
    report called passed before it can have been. None when the club or the tip is unknown."""
    tz = TEAM_TZ.get(str(team or ""))
    if tz is None or isinstance(tip_ts, bool) or not isinstance(tip_ts, (int, float)):
        return None
    z = _tz(tz)
    day = datetime.datetime.fromtimestamp(tip_ts, z).date()
    hour = EARLY_CLOSE_HOUR if (b2b is False and _early(tip_ts, z)) else GAMEDAY_CLOSE_HOUR
    return datetime.datetime.combine(day, datetime.time(hour, 0), z).timestamp()


def first_ts(team, tip_ts, b2b):
    """A club not on a back-to-back designates first by 5 p.m. local the day before; None for a back-to-back (it has
    no such report) or when unknown."""
    tz = TEAM_TZ.get(str(team or ""))
    if tz is None or b2b is not False or isinstance(tip_ts, bool) or not isinstance(tip_ts, (int, float)):
        return None
    z = _tz(tz)
    day = datetime.datetime.fromtimestamp(tip_ts, z).date()
    return datetime.datetime.combine(day - datetime.timedelta(days=1), datetime.time(DUE_HOUR_DAY_BEFORE, 0),
                                     z).timestamp()


def _clock(ts, tz_name, label=None):
    z = _tz(tz_name)
    t = datetime.datetime.fromtimestamp(ts, z)
    hh = t.strftime("%I:%M %p").lstrip("0")
    return f"{hh} {label or t.strftime('%Z')}"


def mt_clock(ts):
    return _clock(ts, "America/Denver", "MT")


def team_report(team, tip_ts, b2b, espn_read_ts=None, listed=None, read_ok=None, now=None, label=None, source=None,
                source_age_s=None):
    """What the card says about one club's report for one game (see the module's docstring). `team`: ESPN's code;
    `label`: the code the text names it by (the DFS file's own). `b2b`: True / False / None (unknown).
    `espn_read_ts` / `listed` / `read_ok`: the injury watch's last read of the game's listing."""
    now = time.time() if now is None else now
    espn = str(team or "")
    team = str(label or espn)
    due = due_ts(espn, tip_ts, b2b)
    first = first_ts(espn, tip_ts, b2b)
    tz = TEAM_TZ.get(espn)
    ahead = None if due is None else now < due
    if due is None:
        state = "unknown"
        text = f"{team}: when its report is due is unknown (no time zone for the club, or no tip time)."
    else:
        when = f"{_clock(due, tz)} ({mt_clock(due)}) on game day"
        if b2b:
            lead = f"{team}: second night of a back-to-back -- its report"
        elif b2b is None:
            lead = (f"{team}: whether this is the second night of a back-to-back is unknown (yesterday's schedule was "
                    "not read); its last scheduled report, at the latest,")
        else:
            lead = f"{team}: its game-day report"
            if first is not None:
                lead = (f"{team}: first designation due {_clock(first, tz)} ({mt_clock(first)}) the day before"
                        f"{'' if now >= first else ' (still ahead)'}; its game-day report")
        if ahead:
            state = "due_ahead"
            text = (lead + f" is due by {when}; until then ESPN's listing can still be a previous report.")
        else:
            state = "due_passed"
            text = lead + f" was due by {when}; clubs update it until the tip."
    if source:
        import data_sources
        stale = (f", its last good read, {int(source_age_s // 60)} min old (no provider answered since)"
                 if isinstance(source_age_s, (int, float)) else "")
        text += f" (Back-to-back read off the previous night's games: {data_sources.attribution(source)}{stale}.)"
    if read_ok is False:
        text += " The last read of ESPN's listing failed."
    elif isinstance(espn_read_ts, (int, float)):
        n = listed if isinstance(listed, int) else 0
        text += f" ESPN's listing read {mt_clock(espn_read_ts)}: {n} listed."
    else:
        text += " ESPN's listing for this game has not been read by the injury watch yet."
    return {"team": team, "espn": espn, "tip_ts": tip_ts, "b2b": b2b, "due_ts": due, "first_ts": first,
            "b2b_source": source,
            "due_ahead": ahead, "state": state, "espn_read_ts": espn_read_ts, "listed": listed, "text": text}


def team_reports(games, played_prev, reads=None, now=None, code=None):
    """[team_report] for every club of `games` ({..., "home", "away", "start_ts"}), back-to-backs whose report is
    still due first. `played_prev`: played_on's answer for the ET day before the games' date (None or not ok -> every
    b2b unknown). `reads`: {frozenset({home, away}) (ESPN codes): {"read_ts", "listed", "ok"}}. `code`: a club code
    -> ESPN's (the DFS file's DraftKings codes, nba_dfs_live.espn_team); each report keeps the file's own code in
    `team` and ESPN's in `espn`."""
    now = time.time() if now is None else now
    code = code or (lambda t: str(t or ""))
    known = bool(played_prev and played_prev.get("ok"))
    prev = set(played_prev.get("teams") or []) if known else set()
    out = []
    for g in games or []:
        pair = frozenset({code(g.get("home")), code(g.get("away"))})
        rd = (reads or {}).get(pair) or {}
        for side in ("away", "home"):
            t = g.get(side)
            e = code(t)
            b2b = (e in prev) if known else None
            r = team_report(e, g.get("start_ts"), b2b, rd.get("read_ts"), rd.get("listed"), rd.get("ok"), now,
                            label=str(t or ""), source=(played_prev or {}).get("source") if known else None,
                            # the age at THIS drawing, from the original read (Opus's review: a fixed age went
                            # stale itself)
                            source_age_s=max(0.0, now - float((played_prev or {}).get("read_ts") or now))
                            if known and (played_prev or {}).get("stale") else None)
            r["espn"] = e
            out.append(r)
    return sort_reports(out)


def sort_reports(reps):
    """Clubs whose report is still due first, then unknown, then the rest; back-to-backs first within each."""
    rank = {"due_ahead": 0, "unknown": 1, "due_passed": 2}
    return sorted(reps, key=lambda r: (rank.get(r["state"], 3), not r["b2b"], r.get("tip_ts") or 0, r["team"]))
