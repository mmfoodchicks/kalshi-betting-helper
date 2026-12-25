"""NBA DFS injury watch, recalculation and the owner's overrides (2026-12-02; the owner's priority 5;
research/reports/nba_lineup_sources.md section 3).

What the sources allow (that report, read 2026-12-02): ESPN's game summary carries the injury listing before the
tip ("Out", "Day-To-Day", each with its own date) and NO starters (measured 76 minutes out); teams submit their
starters 30 minutes before the tip; nba.com's terms bar gambling and fantasy use and its robots.txt disallows
/api/* -- nothing here reads nba.com; no lawful free automatic source of CONFIRMED starters exists. So:

  THE WATCH  From WINDOW_S (90 minutes) before the NIGHT's first tip (since 2026-12-05; was each game's own tip)
             until the game's own tip, its ESPN summary is read every
             READ_EVERY_S (5 minutes) -- one request a game, at most MAX_READS_PER_TICK a pass, PACE_S apart --
             by the server's background owner (start(); never in a web request). Each read is diffed against the
             last one for that game into the change log ("Brandin Podziemski: questionable -> active").
  RECALC     A changed listing (or a changed owner "out" / "starting", or a file the owner loaded since) re-runs
             the projection model for the night -- nba_dfs_proj.build(simulate=True) over every file the owner
             loaded that night (register_pool), its canonical records (nba_projection.for_pool) carrying the status
             the watch last read -- so teammates-out is applied ONCE, inside the model (rung 6 re-derived through
             claim_injury when the absence set is not the board's); nothing here multiplies a figure for an injury.
             One seed a date: a game whose inputs did not move draws the same worlds, so only real changes show.
             Since 2026-12-05 it runs ON THE PC ONLY, at 50,000 worlds (the owner: "I'd rather have everything run on
             the computer and not render"): the server's pass writes a REQUEST (the payload and its content
             signature, REQ_FILE), the PC's NBA lane (pc_worker.py --nba) fetches it through the token door, plays
             it on several processes and uploads the result and a small summary (RES_PREFIX); a later pass applies
             the summary. A change made while the PC works is a new signature, so the date stays owed and the next
             request carries it. With the PC off nothing is recalculated and the card says so (the reads, the change
             log and the gate still run here: a few small ESPN requests, no simulation). Only on a night the owner
             loaded a file. The result is diffed into the change log (the first one of a night against the same
             simulation on the board's own read, later ones against the last).
  OVERRIDES  The owner types, per player: "confirmed starting", "confirmed out", "minutes limit N". Each is stamped
             with its time, labelled OWNER-CONFIRMED (never "confirmed" from an automatic source), kept server-side
             in a small JSON, and expires at that game's tip. "out" is OUT in the gate and in the engine's
             teammates-out. "starting" is the owner's confirmation that he plays: it lifts a doubtful /
             questionable / unknown / stale listing to active -- unless ESPN lists him OUT in a read NEWER than the
             confirmation (the later, stricter word wins and the card says so). A minutes limit goes to the
             projection model as a cap at the next recalculation (nba_dfs_proj.build(minutes_caps=), a FORK of the
             minutes pass -- the registered engine is untouched): he never plays past it in any simulated game and
             his teammates take the minutes through the model's own fill, a redistribution that is NOT validated.
             Until the projection served carries that exact limit the card says NOT YET APPLIED.
  THE CARD   nba_dfs.load_projections serves the recalculation in place of the store's projection when it is
             newer and covers every player of the file; overlay() then lays each game's latest watch read on the
             statuses (a read that changed nothing still refreshes the read time the gate ages -- inside 30 minutes
             of the tip a read older than 10 minutes is stale, nba_availability.stale_limit) and the overrides.

Nothing here enters, edits or swaps a lineup: the card shows what changed since the owner's last build and offers a
one-tap rebuild; a lineup already built or entered is never changed automatically.
"""

import json
import os
import re
import tempfile
import threading
import time

import errlog
from nba_injury_report import NOT_READ as _NR_NOT_READ, OFFICIAL_URL as _NR_URL, REPORT_RULE as _NR_RULE

WINDOW_S = 5400            # from 90 minutes before the NIGHT's first tip (in_window; the research's T-90)
READ_EVERY_S = 300         # ... every 5 minutes until the tip
MAX_READS_PER_TICK = 12    # a pass reads at most this many games (a full NBA night is 15)
PACE_S = 1.0               # between two ESPN reads in one pass
TICK_S = 60
SCHEDULE_TTL_S = 1800      # the night's schedule (one ESPN scoreboard call a date) is re-read every 30 minutes
RECALC_MIN_S = 300         # the guards' synchronous path only: one recalculation a date per five minutes
# A projection change is logged at 0.5 points or 0.5 minutes: one seed a date leaves a game whose inputs did not
# move bit for bit the same, but the AFFECTED game redraws its opponents too (one random stream a game): a 2,000-world
# mean moved ~0.2-0.3 points by that alone (sd ~10 / sqrt(2,000), twice over); at 50,000 worlds ~0.06.
CHANGE_MIN = 0.5
CHANGES_KEPT = 400
POOL_MAX = 700             # players kept a date from the owner's loaded files (a 15-game night's file is ~450)
OWNER = "OWNER-CONFIRMED"
# "available" and "starting" both put him in play. Exactly five men of one club "starting" are that club's starting
# five for the newer minutes model (fives_in_force), as DraftKings' own marks are; the standard model's minutes are its
# own either way. "out" is out.
STATUS_KINDS = ("starting", "available", "out")
# Where the owner read it (the owner, 2026-12-16: "a streamlined manual confirmation system with source attribution
# and timestamps"). Vigil reads none of these itself: the NBA's report is nba.com's (its terms), the rest are people.
SOURCES = {"nba_report": "the NBA's official injury report", "team": "a team announcement",
           "reporter": "a reporter or news report", "dk": "DraftKings", "other": "another source"}
NOTE_MAX = 120
SOURCE_PAST_S = 2 * 86400  # a source's own time may be up to two days back (a report filed the day before) ...
SOURCE_SKEW_S = 120        # ... and never in the future beyond a clock's skew
LIVE_FILE, OVERRIDES_FILE, POOLS_FILE = "nbadfs_live", "nbadfs_overrides", "nbadfs_pools"
# ESPN clears a man by DROPPING him from its listing, and a man it never listed is missing from it too -- so absence
# alone says nothing and DraftKings' word stands against it (on 2026-12-21 four men were Out in DraftKings' file and
# nowhere on ESPN's). Only a removal the watch SAW counts: Questionable / Day-To-Day in one good read, gone from the
# next, the two at most CLEAR_GAP_S apart (reads are five minutes apart; across a longer gap the removal cannot be
# dated against DraftKings' file). See clears_dk_questionable.
CLEAR_GAP_S = 900
# ESPN's answer can lose a whole block: an empty listing, or one club's names all missing while the other club's stand.
# Taken as news it would clear every man in it, the ones just called Out included. EMPTY_MIN names or more vanishing
# together are believed only when GONE_READS answers in a row say so (ten minutes at the watch's pace). Until then an
# empty listing is a failed read, and a missing club keeps its last good names while the other club's news is taken
# (NBALIVE-empty). Never believing it was no answer either: a game whose only two listed men had really been cleared
# stayed held, and after an hour every player in it went stale (Fable's review, 2026-12-22).
EMPTY_MIN, GONE_READS = 2, 3
_DK_TEAM = {"GSW": "GS", "NOP": "NO", "NYK": "NY", "SAS": "SA", "UTA": "UTAH", "WAS": "WSH", "PHO": "PHX"}

_lock = threading.Lock()
_sched = {}                # ET date -> (read_ts, games)
_started = False


# ---- small JSON stores beside the boards (shared by every worker) -----------------------------------------------
def _path(name):
    import boardshare
    return boardshare._path(name, "json")


def _load(name):
    try:
        with open(_path(name)) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except OSError:
        return {}
    except Exception as e:
        errlog.note("NBALIVE-read", e, path=name)
        return {}


def _save(name, obj):
    import boardshare
    try:
        os.makedirs(boardshare._DIR, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=boardshare._DIR, suffix=".tmp")
        with os.fdopen(fd, "w") as fh:
            json.dump(obj, fh, separators=(",", ":"))
        os.replace(tmp, _path(name))
        return True
    except Exception as e:
        errlog.note("NBALIVE-write", e, path=name)
        return False


class _FileLock(object):
    """A lock across workers for the files web requests write (overrides, pools): fcntl where there is one."""

    def __init__(self, name):
        self.name = name
        self.fh = None

    def __enter__(self):
        _lock.acquire()
        try:
            import boardshare
            import fcntl
            os.makedirs(boardshare._DIR, exist_ok=True)
            self.fh = open(_path(self.name) + ".lock", "w")
            fcntl.flock(self.fh, fcntl.LOCK_EX)
        except ImportError:
            self.fh = None          # Windows (the PC): the process lock above is all there is
        except OSError as e:
            errlog.note("NBALIVE-lock", e, path=self.name)
            self.fh = None
        return self

    def __exit__(self, *a):
        try:
            if self.fh is not None:
                import fcntl
                fcntl.flock(self.fh, fcntl.LOCK_UN)
                self.fh.close()
        except OSError as e:
            errlog.note("NBALIVE-lock", e, path=self.name)
        finally:
            _lock.release()


# ---- identity -------------------------------------------------------------------------------------------------
def _norm(name):
    """Letters only, suffixes dropped (nba_projection's and the engine's own matching key)."""
    import nba_projection as NP
    return NP._norm(name)


def espn_team(team):
    t = str(team or "").upper()
    return _DK_TEAM.get(t, t)


def key_of(name, team):
    """A player across DraftKings' file, ESPN's listing and the engine: letters-only name and ESPN's club code."""
    return f"{_norm(name)}|{espn_team(team)}"


def et_date(ts):
    import datetime
    import clock
    return datetime.datetime.fromtimestamp(ts, clock.ET).date().isoformat()


def mt_clock(ts):
    """6:02 PM MT -- the owner's clock."""
    import datetime
    import clock
    return datetime.datetime.fromtimestamp(ts, clock.MT).strftime("%I:%M %p MT").lstrip("0")


# ---- the owner's overrides ------------------------------------------------------------------------------------
def active_overrides(now=None, raw=None):
    """{key: override} in force: typed and not past its game's tip."""
    now = time.time() if now is None else now
    d = _load(OVERRIDES_FILE) if raw is None else raw
    return {k: v for k, v in d.items() if isinstance(v, dict) and (v.get("tip_ts") or 0) > now}


def attribution(source=None, source_ts=None, note=None, now=None):
    """The owner's attribution for a word, checked: {"source", "source_label", "source_ts", "note"} (the keys he gave).
    ValueError for an unknown source, a source time more than two days back or in the future, or a long note."""
    now = time.time() if now is None else now
    out = {}
    if source not in (None, ""):
        if source not in SOURCES:
            raise ValueError("source must be one of " + ", ".join(SOURCES))
        out.update(source=source, source_label=SOURCES[source])
    if source_ts not in (None, ""):
        try:
            sts = float(source_ts)
        except (TypeError, ValueError):
            raise ValueError("the source's time is a time")
        if sts != sts or not (now - SOURCE_PAST_S <= sts <= now + SOURCE_SKEW_S):
            raise ValueError("the source's time must be within the last two days and not in the future")
        out["source_ts"] = round(sts)
    if note not in (None, ""):
        n = " ".join(str(note).split())
        if len(n) > NOTE_MAX:
            raise ValueError(f"a note is at most {NOTE_MAX} characters")
        out["note"] = n
    return out


def attribution_text(w):
    """'; source: the NBA's official injury report, as of 1:02 PM MT; note: ...' (empty without attribution)."""
    w = w or {}
    t = ""
    if w.get("source_label"):
        t += f"; source: {w['source_label']}"
        if isinstance(w.get("source_ts"), (int, float)):
            t += f", as of {mt_clock(w['source_ts'])}"
    elif isinstance(w.get("source_ts"), (int, float)):
        t += f"; as of {mt_clock(w['source_ts'])}"
    if w.get("note"):
        t += f"; note: {w['note']}"
    return t


def set_override(player, kind, minutes=None, now=None, source=None, source_ts=None, note=None):
    """Record the owner's word on one player of the file: kind "available" | "starting" | "out" | "minutes" (with
    `minutes`) | "clear" (all of his) | "clear_minutes", with where he read it (`source`, one of SOURCES), that
    source's own time (`source_ts`) and a short `note` -- each optional, each stamped. The same word typed again
    keeps its first time (nothing the model reads changed, so nothing is recalculated) and takes the new attribution,
    stamped `reconfirmed_ts`. `player` is the slate's player (name, team, start_ts, game). Returns his override (None
    after a clear). ValueError for a player with no tip time, a game already tipped, a bad kind, a bad limit or a bad
    attribution."""
    now = time.time() if now is None else now
    tip = player.get("start_ts")
    if not isinstance(tip, (int, float)):
        raise ValueError(f"{player.get('name')}: the file gives no tip time, and an override expires at the tip")
    if now >= tip:
        raise ValueError(f"{player.get('name')}'s game has tipped: an override is for before the tip")
    if kind not in STATUS_KINDS + ("minutes", "clear", "clear_minutes"):
        raise ValueError("kind must be available, starting, out, minutes, clear or clear_minutes")
    att = attribution(source, source_ts, note, now)
    lim = None
    if kind == "minutes":
        try:
            lim = float(minutes)
        except (TypeError, ValueError):
            raise ValueError("a minutes limit is a number of minutes")
        if not (0 < lim <= 48) or lim != lim:
            raise ValueError("a minutes limit is between 0 and 48")
        lim = round(lim, 1)
    k = key_of(player["name"], player["team"])
    with _FileLock(OVERRIDES_FILE):
        d = active_overrides(now, _load(OVERRIDES_FILE))
        cur = dict(d.get(k) or {"name": player["name"], "team": espn_team(player["team"]), "game": player.get("game"),
                                "tip_ts": tip, "label": OWNER, "status": None, "minutes": None})
        if kind in STATUS_KINDS:
            old = cur.get("status") or {}
            cur["status"] = (dict({"kind": kind, "ts": old["ts"], "reconfirmed_ts": now}, **att)
                             if old.get("kind") == kind else dict({"kind": kind, "ts": now}, **att))
        elif kind == "minutes":
            old = cur.get("minutes") or {}
            cur["minutes"] = (dict({"limit": lim, "ts": old["ts"], "reconfirmed_ts": now}, **att)
                              if old.get("limit") == lim else dict({"limit": lim, "ts": now}, **att))
        elif kind == "clear_minutes":
            cur["minutes"] = None
        else:
            cur["status"], cur["minutes"] = None, None
        if cur["status"] is None and cur["minutes"] is None:
            d.pop(k, None)
            out = None
        else:
            d[k] = cur
            out = cur
        _save(OVERRIDES_FILE, d)
    return out


def replace_five(players, now=None):
    """A club's five ticked at once (the card's "Ticked: the starting five", or five starting words sent together)
    replace the five he ticked before: any OTHER man of that club he had called starting loses that word -- his
    minutes limit stays, and whether he plays goes back to what the reads say, never to a word the owner did not
    give. Without it six men were starting, which is no five at all. Returns their names, sorted."""
    now = time.time() if now is None else now
    keep = {key_of(p["name"], p["team"]) for p in players}
    clubs = {k.rsplit("|", 1)[-1] for k in keep}
    if len(keep) != 5 or len(clubs) != 1:
        return []
    gone = []
    with _FileLock(OVERRIDES_FILE):
        d = active_overrides(now, _load(OVERRIDES_FILE))
        for k, v in list(d.items()):
            if k in keep or k.rsplit("|", 1)[-1] not in clubs or (v.get("status") or {}).get("kind") != "starting":
                continue
            gone.append(v.get("name") or k)
            if v.get("minutes") is None:
                d.pop(k)
            else:
                d[k] = dict(v, status=None)
        if gone:
            _save(OVERRIDES_FILE, d)
    return sorted(gone)


def merge_status(rec, ov, now=None):
    """The status a player is gated (and his teammates projected) on, given the automatic read `rec` (a status
    record or None) and the owner's override `ov` (None, or his entry from active_overrides):

      owner "out"       OUT, whatever any read says (the owner saw him ruled out)
      owner "available" / "starting"
                        active -- the owner's confirmation that he plays -- unless a read lists him OUT, of ANY age:
                        an OUT is never lifted by an override (nba_availability: out is "blocked -- never, no
                        override"; a mis-tap or a stale belief would otherwise put a ruled-out man into exported
                        lineups -- the review of 83481c2, 2026-12-03). The record keeps the OUT and says the owner's
                        word waits for a read that no longer lists him. Otherwise in force until the tip, stamped as
                        read now (an owner's confirmation is not an automatic read that ages)
      no status word    the read, untouched"""
    now = time.time() if now is None else now
    st = (ov or {}).get("status") or None
    if not st:
        return rec
    typed = mt_clock(st["ts"])
    att = attribution_text(st)
    if st["kind"] == "out":
        return {"value": "out", "level": "out", "espn": None, "read_ts": st["ts"], "owner": True, "owner_kind": "out",
                "source": f"{OWNER} out (you, typed {typed}{att}; until the tip)"}
    lv = str((rec or {}).get("level") or (rec or {}).get("value") or "").lower()
    rts = (rec or {}).get("read_ts")
    if lv == "out":
        when = mt_clock(rts) if isinstance(rts, (int, float)) else "time not recorded"
        return dict(rec, source=f"{rec.get('source') or 'ESPN'} lists him OUT (read {when}); your {OWNER} "
                                f"{st['kind']} ({typed}{att}) takes effect when a read no longer does -- an OUT is "
                                "never overridden",
                    owner_conflict=True, owner_pending=st["kind"])
    return {"value": "active", "level": "active", "espn": (rec or {}).get("espn"), "read_ts": now, "owner": True,
            "owner_kind": st["kind"],
            "source": f"{OWNER} {st['kind']} (you, typed {typed}{att}; until the tip)",
            "replaced": {k: (rec or {}).get(k) for k in ("level", "source", "read_ts")} if rec else None}


# ---- the owner's pools (the night's recalculation projects HIS files, cheap value plays included) ---------------
POOL_FIELDS = ("dk_id", "cpt_id", "name", "team", "opp", "positions", "salary", "status", "start_ts", "game",
               "status_ts", "status_dated", "starter")


def board_date(ts):
    """The projection's date for a tip at `ts`: the owner's Mountain-time date (nba_dfs_proj.build's game_date, the
    Matchups board's). An NBA tip (noon to 10:30 PM ET) never falls on a different ET date."""
    import clock
    return clock.mt_date(ts).isoformat()


def register_pool(date, players, now=None, file_ts=None, dated=True, marks=True):
    """Remember every player of a file the owner loaded for `date` (board_date of its first tip) as
    nba_dfs_proj.build takes him -- upload id(s), name, team, positions, salary, DraftKings' status word, tip --
    merged across his files by (name, team), bounded (POOL_MAX), kept two days. The recalculation projects this
    pool. Returns (count, changed).

    `file_ts`: when DraftKings' file was read. A man already held takes the word of a NEWER file (and its time,
    `status_ts`): until 2026-12-22 the night's FIRST file kept its words, so a man DraftKings ruled out after it
    still took his minutes in the recalculation, and one it cleared stayed out of it, however often the owner
    reloaded (his 2026-12-21 export: six men flagged for a DraftKings word his file no longer carried). An older
    file, or one whose time is not known, never changes a word. `dated` False: `file_ts` is only when the text was
    PASTED -- its words may be the morning's -- so it never replaces a dated file's word, and gives way to any.

    `starter` (2026-12-24): DraftKings' "In Starting Lineup" mark as the file gave it (True, False once his club's
    five are marked, None), replaced with the status word by a newer file and never by an older one. It is NOT part
    of the pool's signature: the standard recalculation does not read it, so a mark alone asks the PC for nothing
    there. Only the newer-minutes request carries it (five_sig). `marks` False: the file has no Starting column at
    all (the export DraftKings itself writes), so it says nothing about starters and leaves the marks as they were
    -- a newer one of those had blanked every five a slate load had brought (the review's r3)."""
    now = time.time() if now is None else now
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(date or "")):
        return 0, False
    fts = float(file_ts) if isinstance(file_ts, (int, float)) and not isinstance(file_ts, bool) else None
    rows = []
    for p in players or []:
        if not p.get("name"):
            continue
        rows.append({"dk_id": str(p.get("id") or p.get("dk_id") or "")[:20],
                     "cpt_id": (str(p["cpt_id"])[:20] if p.get("cpt_id") else None), "name": str(p["name"])[:60],
                     "team": str(p.get("team") or "")[:6], "opp": str(p.get("opp") or "")[:6] or None,
                     "positions": [str(x)[:3] for x in (p.get("positions") or [])][:5],
                     "salary": p.get("salary") if isinstance(p.get("salary"), int) else None,
                     "status": str(p.get("status") or "")[:12] or None,
                     "start_ts": p.get("start_ts") if isinstance(p.get("start_ts"), (int, float)) else None,
                     "game": str(p.get("game") or "")[:12] or None, "status_ts": fts, "status_dated": bool(dated),
                     "starter": next((v for v in (p.get("starter"), p.get("starting")) if isinstance(v, bool)), None)})
    if not rows:
        return 0, False
    with _FileLock(POOLS_FILE):
        d = _load(POOLS_FILE)
        cut = board_date(now - 2 * 86400)
        d = {k: v for k, v in d.items() if k >= cut and isinstance(v, dict)}
        cur = d.get(date) or {"players": []}
        by = {key_of(x["name"], x["team"]): x for x in cur.get("players") or []}
        grew = moved = touched = False
        for x in rows:
            k = key_of(x["name"], x["team"])
            old = by.get(k)
            if old is None:
                if len(cur["players"]) < POOL_MAX:
                    cur["players"].append(x)
                    by[k] = x
                    grew = True
            elif fts is not None and (bool(dated), fts) > (
                    (old.get("status_dated", True), old["status_ts"]) if old.get("status_ts") else (False, 0)):
                moved = moved or (x["status"] or "") != (old.get("status") or "")
                old.update(status=x["status"], status_ts=fts, status_dated=bool(dated))
                if marks:
                    old["starter"] = x["starter"]
                touched = True
        if grew or moved:
            # DraftKings' words are inputs of the recalculation (an Out gives his minutes away): a moved word is a
            # new pool. A pool with no word keeps the signature it always had.
            cur["sig"] = _sig(sorted(by) + sorted(f"{k}={str(x['status']).upper()}" for k, x in by.items()
                                                  if x.get("status")))
        if grew or touched:                      # the table reads itself again by itself: no write when nothing moved
            if fts is not None and dated and marks:      # a file with no Starting column says nothing about when
                _note_fives(cur, rows, fts)
            # each club's five as DraftKings' file marks it, and the read that first held THAT five: the owner's own
            # ticks stand against it by time (fives_in_force). A five that goes and comes back the same keeps its time:
            # it is the one he may already have overruled
            was = cur.get("fives") or {}
            cur["fives"] = dict(was, **{t: {"names": names, "ts": fts if fts is not None else now}
                                        for t, names in _marked_fives(cur["players"]).items()
                                        if (was.get(t) or {}).get("names") != names})
            fs = five_sig(cur["players"])
            if fs != (cur.get("five") or ""):
                # the night's starting fives as the newer-minutes simulation will read them, and when they last
                # changed here (five_wait: a look at a saved lineup gives the PC a moment to play them first)
                cur["five"], cur["five_ts"] = fs, now
            cur["ts"] = now
            d[date] = cur
            _save(POOLS_FILE, d)
    return len(cur["players"]), grew or moved


def _sig(items):
    import hashlib
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()[:16]


def _note_fives(cur, rows, fts):
    """How long before a tip DraftKings marks a club's five was NOT measured when this was built (one file, read
    after its games). So each dated file that is read keeps, per club with a tip still ahead, the newest read WITHOUT
    its five and the first read WITH it (`cur["fives_seen"]`), and the first sighting is ledgered once a club a night,
    `NBAFIVE-seen`: "DEN: five marked in the file read 27 min before its tip; not in the one read 41 min before". A
    bracket, not an instant -- it is only as fine as the reads there were (a load, a Reload, a saved lineup's looks)."""
    by = {}
    for x in rows:
        t = espn_team(x.get("team"))
        if t and isinstance(x.get("start_ts"), (int, float)):
            e = by.setdefault(t, {"tip": x["start_ts"], "n": 0})
            e["n"] += x.get("starter") is True
    seen, said = cur.setdefault("fives_seen", {}), []
    for t, e in sorted(by.items()):
        if fts >= e["tip"]:
            continue                                 # a file read after the tip says nothing about how early
        s = seen.setdefault(t, {})
        if e["n"] != 5:
            if not s.get("first_ts"):
                s["none_ts"] = max(fts, s.get("none_ts") or 0)
        elif not s.get("first_ts"):
            s["first_ts"], s["tip"], none = fts, e["tip"], s.get("none_ts")
            said.append(f"{t}: five marked in the file read {(e['tip'] - fts) / 60:.0f} min before its tip"
                        + (f"; not in the one read {(e['tip'] - none) / 60:.0f} min before" if none and none < fts
                           else "; no earlier file without it"))
    if said:
        errlog.note("NBAFIVE-seen", msg=" | ".join(said), detail="\n".join(said))      # a message is cut at 500 characters


# ---- the watch --------------------------------------------------------------------------------------------------
def _schedule(now):
    """Every NBA game of the ET dates `now` and `now + WINDOW_S` fall on (nba_matchup.fetch_games, one ESPN
    scoreboard call a date, kept SCHEDULE_TTL_S), each tagged with its board_date."""
    import nba_matchup as NM
    out = []
    for d in sorted({et_date(now), et_date(now + WINDOW_S)}):
        hit = _sched.get(d)
        if hit is None or now - hit[0] > SCHEDULE_TTL_S:
            try:
                hit = (now, [dict(g, date=board_date(g["start_ts"]) if g.get("start_ts") else d)
                             for g in NM.fetch_games(d)])
            except Exception as e:
                errlog.note("NBALIVE-schedule", e, path=d)
                hit = (now, (hit or (0, []))[1])
            _sched[d] = hit
        out.extend(hit[1])
    for d in list(_sched):
        if d < et_date(now - 86400):
            _sched.pop(d, None)
    return out


def in_window(g, now, first_tip=None):
    """True from WINDOW_S before the NIGHT's first tip (`first_tip`, the earliest tip of the game's date) until this
    game's own tip. A slate locks at its first game, so every game of it is read from then: until 2026-12-05 a game
    was read only from its OWN T-90, and on a 5:30 + 8:00 PM two-game slate the late game's players carried the
    Matchups board's hours-old read at the first lock -- every one held for the owner's confirmation, and the
    builder had only the early game (no legal lineup). The 10-minute near-tip rule still starts at a game's own
    T-90 (`watching`)."""
    tip = g.get("start_ts")
    if not isinstance(tip, (int, float)):
        return False
    start = min(tip, first_tip) if isinstance(first_tip, (int, float)) else tip
    return start - WINDOW_S <= now < tip


def first_tips(games):
    """{date: the earliest tip that date} over a schedule's games."""
    out = {}
    for g in games or []:
        tip = g.get("start_ts")
        if isinstance(tip, (int, float)):
            d = g.get("date")
            out[d] = min(tip, out.get(d, tip))
    return out


def _diff(old, new, read_ts, g):
    """Status changes between two reads of one game's listing ({espn id: record})."""
    out = []
    for pid in sorted(set(old) | set(new)):
        a, b = old.get(pid), new.get(pid)
        la = (a or {}).get("level") or (a or {}).get("value")
        lb = (b or {}).get("level") or (b or {}).get("value")
        if la == lb:
            continue
        who = b or a
        out.append({"kind": "status", "ts": read_ts, "date": g.get("date"), "game_id": str(g.get("game_id")),
                    "player_id": str(pid), "name": who.get("name"), "team": who.get("team"),
                    "key": key_of(who.get("name") or "", who.get("team") or ""),
                    "from": la or "active", "to": lb or "active",
                    "from_word": (a or {}).get("espn") or "not listed", "to_word": (b or {}).get("espn") or "not listed",
                    "source": "ESPN injury report (game summary)"})
    return out


def _gone_clubs(e, here):
    """The clubs whose names, EMPTY_MIN or more at the last good read, are ALL missing from an answer (`here`: its
    records for the game) -- every listed club when the answer is empty and the game had EMPTY_MIN names."""
    had = [espn_team(r.get("team") or "") for r in (e.get("listed") or {}).values()]
    if not here:
        return sorted(set(had)) if len(had) >= EMPTY_MIN else []
    still = {espn_team(r.get("team") or "") for r in here}
    return sorted(t for t in set(had) - still if had.count(t) >= EMPTY_MIN)


def _note_cleared(e, new, read_ts, gone=None):
    """The game's `cleared` record after a good read `new` (its listing, {espn id: record}): {player key: {"ts" (the
    read that no longer listed him), "listed_ts" (the last good read that did), "word" (ESPN's word then)}} for every
    man the watch SAW leave the listing from Questionable / Day-To-Day, the two reads at most CLEAR_GAP_S apart. A
    man listed again (or who left as Out, Doubtful, Probable) is not in it. `e`: the game's entry before the read;
    `gone`: {club: the FIRST answer without its names} for the clubs whose whole block is now believed gone."""
    here = {key_of(r.get("name") or "", r.get("team") or "") for r in new.values()}
    out = {k: v for k, v in (e.get("cleared") or {}).items() if k not in here}
    for pid, r in (e.get("listed") or {}).items():
        k = key_of(r.get("name") or "", r.get("team") or "")
        if pid in new or k in here:
            continue
        at, last = (gone or {}).get(espn_team(r.get("team") or ""), read_ts), r.get("read_ts") or e.get("read_ts")
        near = isinstance(at, (int, float)) and isinstance(last, (int, float)) and 0 < at - last <= CLEAR_GAP_S
        if near and (r.get("level") or r.get("value")) == "questionable":
            out[k] = {"ts": at, "listed_ts": last, "word": r.get("espn")}
        else:
            out.pop(k, None)
    return out


def clears_dk_questionable(cleared, file_ts):
    """True when a man's Questionable in a DraftKings file read at `file_ts` is OLDER than ESPN clearing him, as the
    watch saw it (`cleared`: _note_cleared's record for him). The one case where DraftKings' stricter word gives way
    -- never an Out, never a Doubtful, never a man ESPN simply does not list, never a file whose time is not known
    (the owner, 2026-12-22, Astra's rule)."""
    ts = cleared.get("ts") if isinstance(cleared, dict) else None
    return (isinstance(ts, (int, float)) and isinstance(file_ts, (int, float)) and not isinstance(file_ts, bool)
            and ts > file_ts)


def _cleared_of(entry, name, team):
    """_note_cleared's record for one man of a game's entry, or None."""
    return ((entry or {}).get("cleared") or {}).get(key_of(name or "", team or ""))


def tick(now=None, games=None, read=None, recalc=None, sleep=time.sleep, played=None):
    """One pass of the watch: read every in-window game that is due (bounded, paced), log what changed, and
    recalculate each date with a registered pool whose listing, owner status words or pool changed. Injectable for
    the guards: `games` (a list or a function of now), `read(game_ids) -> (statuses, reads)` (default
    nba_matchup.fetch_statuses_read), `recalc(date, payload) -> result` (the guards' synchronous stand-in; with
    none -- production -- the PC recalculates: _pc_step asks it and applies its answer)."""
    now = time.time() if now is None else now
    gl = games(now) if callable(games) else (games if games is not None else _schedule(now))
    if read is None:
        # +13.8 MB resident in the background owner's worker, once (measured 2026-12-03: 12.0 -> 25.8 MB on import);
        # one worker, never a request path -- pick6_nba copies its two functions instead because IT runs in every
        # web worker
        import nba_matchup as NM
        read = NM.fetch_statuses_read
    live = _load(LIVE_FILE)
    live.setdefault("games", {})
    live.setdefault("changes", [])
    live.setdefault("recalc", {})
    # which clubs played the ET day before each date (the league report's back-to-back rule, nba_injury_report): on
    # the production path, or when a guard injects the scoreboard read (`played`), never a network read in a guard
    pp_new = _played_prev(live, gl, now, played) if (games is None or played is not None) else False
    first = first_tips(gl)
    win = [g for g in gl if in_window(g, now, first.get(g.get("date")))]
    due = [g for g in win
           if now - max((live["games"].get(str(g["game_id"])) or {}).get("read_ts") or 0,
                        (live["games"].get(str(g["game_id"])) or {}).get("try_ts") or 0) >= READ_EVERY_S]
    due.sort(key=lambda g: g["start_ts"])
    did, dates = [], set()
    for i, g in enumerate(due[:MAX_READS_PER_TICK]):
        if i:
            sleep(PACE_S)
        gid = str(g["game_id"])
        e = live["games"].setdefault(gid, {"listed": None, "read_ts": None, "n_reads": 0})
        e.update(home=g.get("home"), away=g.get("away"), tip_ts=g.get("start_ts"), date=g.get("date"), try_ts=now)
        try:
            statuses, reads = read([gid])
        except Exception as ex:                       # fetch_statuses_read never raises; an injected one may
            errlog.note("NBALIVE-read-game", ex, path=gid)
            statuses, reads = {}, {}
        rd = reads.get(gid) or {"ok": False}
        here = {str(pid): r for pid, r in statuses.items() if str(r.get("game_id")) == gid} if rd.get("ok") else {}
        kept, left = {}, {}                           # a missing club's last good names, or when it was first missing
        if rd.get("ok"):
            gone, was = _gone_clubs(e, here.values()), e.pop("gone", None) or {}
            n, ts = (was["n"] + 1, was["ts"]) if gone and was.get("clubs") == gone else (1, rd.get("read_ts"))
            if gone and n < GONE_READS:
                e["gone"] = {"clubs": gone, "n": n, "ts": ts}
                errlog.note("NBALIVE-empty", msg=f"{gid}: every listed name of {', '.join(gone)} missing from ESPN's "
                                                 f"answer ({n} of {GONE_READS} in a row); the last good ones stand")
                kept = {pid: r for pid, r in e["listed"].items() if espn_team(r.get("team") or "") in gone}
                if not here:
                    rd = {"ok": False}
            elif gone:
                left = {t: ts for t in gone}
        if not rd.get("ok"):
            e["ok"] = False                           # the last good listing stays, aging toward stale
            did.append((gid, False))
            continue
        new = dict(kept, **{pid: dict({k: r.get(k) for k in ("value", "level", "espn", "source", "ts", "team", "name")},
                                      read_ts=rd.get("read_ts")) for pid, r in here.items()})
        if e.get("listed") is not None:
            ch = _diff(e["listed"], new, rd.get("read_ts"), g)
            if ch:
                live["changes"].extend(ch)
                dates.add(g.get("date"))
        else:
            dates.add(g.get("date"))                  # the first read of a window: recalculate on it
        e.update(cleared=_note_cleared(e, new, rd.get("read_ts"), left), listed=new, read_ts=rd.get("read_ts"), ok=True,
                 n_reads=(e.get("n_reads") or 0) + 1)
        did.append((gid, True))
    ovs = active_overrides(now)
    pools = _load(POOLS_FILE)
    for g in win:
        d = g.get("date")
        sig = _ov_sig(ovs, {espn_team(g.get("home")), espn_team(g.get("away"))})
        rc = live["recalc"].get(d) or {}
        if sig != (rc.get("ov_sigs") or {}).get(str(g["game_id"]), ""):
            dates.add(d)
        if (pools.get(d) or {}).get("sig") and (pools[d]["sig"] != rc.get("pool_sig")):
            dates.add(d)                              # a file loaded since the last recalculation
    # A date whose recalculation was refused ("busy": the heavy-build gate was held), failed, or could not be SAVED
    # stays pending and is asked again every pass until a recalculation lands or its last game tips. Before
    # (2026-12-03, an outside review of 698dd0a, reproduced): only a CHANGE in the listing, the owner's words or the
    # pool scheduled one, so a man read OUT while the child was busy stayed blocked while his teammates kept their
    # pre-injury projections through lock -- the next reads carried the same OUT and changed nothing.
    for d, rc in (live.get("recalc") or {}).items():
        if rc.get("pending") and any(g.get("date") == d and (g.get("start_ts") or 0) > now for g in gl):
            dates.add(d)
    # D1: a store that landed after the request on file reopens a night the watch is managing (a request was ever
    # asked for it), so the PC recalculates over it -- else the store, newer than the applied answer, is served
    # without the owner's limits and words
    reqs_on_file = _load(REQ_FILE)
    for g in win:
        d = g.get("date")
        on_file = reqs_on_file.get(d) or {}
        sm = _store_mtime(d)
        if on_file and sm and sm != (on_file.get("payload") or {}).get("store_mtime"):
            dates.add(d)
    if recalc is None:
        # an answer the PC uploaded is applied whenever it lands, due or not (never left sitting unapplied)
        for d in pools:
            if answer_waiting(d, live["recalc"].get(d)):
                dates.add(d)
    done = []
    for d in sorted(x for x in dates if x and (pools.get(x) or {}).get("players")):
        rc = live["recalc"].get(d) or {}
        if recalc is None:
            # production: the PC recalculates (50,000 worlds); the server only asks and applies (_pc_step)
            payload = _payload(d, live, gl, ovs, now, pools.get(d) or {})
            live["recalc"][d] = _pc_step(d, rc, payload, {
                str(g["game_id"]): _ov_sig(ovs, {espn_team(g.get("home")), espn_team(g.get("away"))})
                for g in gl if g.get("date") == d}, now, live, done)
            continue
        if now - (rc.get("try_ts") or 0) < RECALC_MIN_S and (rc.get("ts") or rc.get("pending_why") not in (None, "busy")):
            # a TRY (a child that ran) within 5 minutes; "busy" never ran one. The date is OWED, not dropped: a second
            # game's change one pass after the first's recalculation was skipped here and never asked again (the
            # review of the fix, a third path)
            if not rc.get("pending"):
                live["recalc"][d] = dict(rc, pending=True, pending_why="waiting: one recalculation a date per 5 minutes",
                                         pending_ts=now)
            continue
        payload = _payload(d, live, gl, ovs, now, pools.get(d) or {})
        try:
            res = recalc(d, payload)
        except Exception as ex:
            errlog.note("NBALIVE-recalc", ex, path=d)
            res = None
        if isinstance(res, dict) and res.get("players") is not None:
            rc = {k: v for k, v in rc.items() if k not in ("pending", "pending_why", "pending_ts")}
            rc.update(try_ts=now)
            rc.update(ts=res.get("ts") or now, players=res["players"], status_read_ts=res.get("status_read_ts"),
                      source=res.get("source"), n=len(res["players"]), pool_sig=payload["pool_sig"],
                      ov_sigs={str(g["game_id"]): _ov_sig(ovs, {espn_team(g.get("home")), espn_team(g.get("away"))})
                               for g in gl if g.get("date") == d})
            live["changes"].extend(res.get("changes") or [])
            done.append(d)
        elif res == "busy":
            # nothing ran, so it is not a try: the next pass asks again
            rc = dict(rc, busy_ts=now, pending=True, pending_why="busy", pending_ts=rc.get("pending_ts") or now)
        else:
            why = (res or {}).get("why") if isinstance(res, dict) else None
            rc = dict(rc, try_ts=now, pending=True, pending_why=why or "the recalculation failed (NBALIVE-recalc)",
                      pending_ts=rc.get("pending_ts") or now)
        live["recalc"][d] = rc
    if recalc is None:
        try:
            _alt_step(live, gl, ovs, pools, now)
        except Exception as ex:                       # the optional model never costs the watch its pass
            errlog.note("NBALIVE-alt", ex)
    live["changes"] = live["changes"][-CHANGES_KEPT:]
    cut = board_date(now - 2 * 86400)
    live["recalc"] = {k: v for k, v in live["recalc"].items() if k >= cut}
    live["games"] = {k: v for k, v in live["games"].items() if (v.get("tip_ts") or 0) > now - 86400}
    live["ts"] = now
    if did or done or dates or pp_new:
        _save(LIVE_FILE, live)
    # the pre-lock freeze (nba_prelock): from 30 minutes before each game's own tip, the newest projection made AND
    # landed before the tip is kept per player, write-once at the tip -- a recalculation or a store rebuilt after a
    # game began re-simulates it (2026-12-15: the Spurs' rows were made after their tip). Never raises
    # (PRELOCK-stage); no file read outside a game's last 30 minutes; off in a test process with no database path
    # and on the PC.
    import nba_prelock
    nba_prelock.stage(gl, now=now)
    return {"read": did, "recalc": done, "due": len(due), "window": len(win)}


def _played_prev(live, games, now, fetch=None):
    """live["played_prev"][ET date] = nba_injury_report.played_on(the ET day before) for each ET date a game of
    `games` tips on: one ESPN scoreboard read a date, kept PLAYED_OK_TTL_S, a failed read tried again after
    PLAYED_FAIL_TTL_S (2026-12-16: the owner saw Spurs players ticked before San Antonio filed for the second night
    of a back-to-back). True when anything was read."""
    import nba_injury_report as NR
    pp = live.setdefault("played_prev", {})
    changed = False
    for d in sorted({et_date(g["start_ts"]) for g in games or [] if isinstance(g.get("start_ts"), (int, float))}):
        hit = pp.get(d)
        # a stale answer (the seam's last good copy, no provider answering) is asked again as soon as a failure is
        ttl = NR.PLAYED_OK_TTL_S if ((hit or {}).get("ok") and not (hit or {}).get("stale")) else NR.PLAYED_FAIL_TTL_S
        if hit and now - (hit.get("read_ts") or 0) < ttl:
            continue
        pp[d] = NR.played_on(NR.prev_et_date(d), fetch=fetch, now=now)
        changed = True
    cut = et_date(now - 3 * 86400)
    for d in [k for k in pp if k < cut]:
        pp.pop(d, None)
        changed = True
    return changed


def team_reports(slate, live, now):
    """nba_injury_report.team_reports for the file's games: each club's league-report due time (the back-to-back rule
    off live["played_prev"]) and the injury watch's last read of its game's listing."""
    import nba_injury_report as NR
    pp = live.get("played_prev") or {}
    reads = {}
    for v in (live.get("games") or {}).values():
        reads[frozenset({espn_team(v.get("home")), espn_team(v.get("away"))})] = {
            "read_ts": v.get("read_ts"), "listed": len(v.get("listed") or {}), "ok": v.get("ok")}
    by_date = {}
    for g in (slate.get("games") or {}).values():
        tip = g.get("start_ts")
        if isinstance(tip, (int, float)):
            by_date.setdefault(et_date(tip), []).append(g)
    out = []
    for d, gs in by_date.items():
        out.extend(NR.team_reports(gs, pp.get(d), reads, now, code=espn_team))
    return NR.sort_reports(out)


def _ov_sig(ovs, teams):
    """The owner's words for one game's teams that the recalculation reads -- his status words (the engine's
    teammates-out) and his minutes limits (the model's caps) -- as a string: typing, changing or clearing either
    schedules a recalculation."""
    return ";".join((f"{k}={v['status']['kind']}@{int(v['status']['ts'])}" if v.get("status") else f"{k}=")
                    + (f"/min{float(v['minutes']['limit']):g}@{int(v['minutes']['ts'])}" if v.get("minutes") else "")
                    for k, v in sorted(ovs.items())
                    if (v.get("status") or v.get("minutes")) and k.split("|")[-1] in teams)


# The night's projection store (nba_dfs_proj.store_name: STORE_PREFIX + date, guard BA7 holds them equal; spelled here
# so the background owner never imports the projection engine).
def _store_name(date):
    return f"nbadfs_{date}"


def _store_mtime(date):
    """When the night's store last landed on this server (its file time; never unpickled -- 13-19 MB a night)."""
    import boardshare
    return boardshare.mtime(_store_name(date))


def _payload(date, live, games, ovs, now, pool):
    reads = {gid: e for gid, e in live["games"].items() if e.get("date") == date and e.get("read_ts")}
    prev = ((live.get("recalc") or {}).get(date) or {}).get("players") or {}
    return {"date": date, "now": now, "pool": pool.get("players") or [], "pool_sig": pool.get("sig"),
            "reads": reads, "overrides": ovs, "prev": prev, "store_mtime": _store_mtime(date),
            "games": [{k: g.get(k) for k in ("game_id", "home", "away", "start_ts")} for g in games
                      if g.get("date") == date]}


# ---- the recalculation ------------------------------------------------------------------------------------------
N_WORLDS = 50_000          # the projection store's own count (nba_dfs_proj.N_WORLDS_DEFAULT, guard NW1): one standard
REQ_FILE = "nbadfs_recalc_req"      # {date: {"sig", "req_ts", "payload", "pool_sig", "ov_sigs"}}: what the PC owes
RES_PREFIX = "nbadfs_recalc_res_"   # the PC's small answer a date (boardshare pickle): the tick reads only this
PC_WAIT_WHY = "waiting for the PC to recalculate (50,000 worlds; the PC's NBA lane, about a minute)"
PC_OFF_WHY = ("the PC is off: the injury watch still reads ESPN and gates the lineups, but nothing is recalculated "
              "until the PC is back (the projections never simulate on the server)")


def req_sig(payload):
    """What a recalculation's FIGURES depend on: the pool, each game's listing (not when it was read), the owner's
    words and the games -- never `now`, the read times or the last result (`prev`), which change every pass and
    would ask the PC again for the same answer."""
    import hashlib
    reads = {gid: sorted((str(k), (v or {}).get("value"), (v or {}).get("level"), (v or {}).get("espn"))
                         for k, v in ((e or {}).get("listed") or {}).items())
             for gid, e in (payload.get("reads") or {}).items()}
    # the night's store too (D1, Fable's audit 2026-12-16, reproduced): nba_dfs.with_recalc serves the STORE once it
    # is newer than the applied recalculation, and the store never carries the watch's reads, the owner's "out" or his
    # minutes limits -- a store rebuilt after the answer (the board's listing moved) silently dropped a typed limit
    # while the card promised "the next recalculation applies them" and nothing was owed. A new store is a new input:
    # the PC is asked again and its answer, newer than the store, is served.
    # the owner's words by what the model reads (his status word and when he typed it, his minutes limit and when,
    # the tip) -- never their attribution: typing the same word again with a source is no new input (Fable's review)
    ovs = {k: {"status": ({"kind": (v.get("status") or {}).get("kind"), "ts": (v.get("status") or {}).get("ts")}
                          if v.get("status") else None),
               "minutes": ({"limit": (v.get("minutes") or {}).get("limit"), "ts": (v.get("minutes") or {}).get("ts")}
                           if v.get("minutes") else None), "tip_ts": v.get("tip_ts")}
           for k, v in (payload.get("overrides") or {}).items() if isinstance(v, dict)}
    blob = json.dumps([payload.get("date"), payload.get("pool_sig"), reads, ovs,
                       payload.get("games") or [], payload.get("store_mtime")], sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:20]


def pc_result(date):
    """The PC's newest answer for `date` (its small summary), or None."""
    import boardshare
    res, _age = boardshare.get(RES_PREFIX + str(date), None)
    return res if isinstance(res, dict) else None


def pending_requests(now=None):
    """The requests the PC still owes (the token route /api/pc/nba/recalc): each date's newest request whose answer
    has not landed -- an answer counts only for the very request it answers (its signature AND its time: a request
    asked again after a failure, or to undo a superseded answer, is owed again) -- for a night with a game still
    ahead (an old date is never served to a restarted lane). Each payload's `prev` is the live record's last applied
    answer at the time of asking (not at the time of the request: two requests in flight would diff the second
    against the board and log the first's changes twice)."""
    now = time.time() if now is None else now
    live = _load(LIVE_FILE)
    out = []
    for d, r in sorted(_load(REQ_FILE).items()):
        if not isinstance(r, dict) or not r.get("sig") or not isinstance(r.get("payload"), dict):
            continue
        if not any(isinstance(g, dict) and (g.get("start_ts") or 0) > now for g in r["payload"].get("games") or []):
            continue
        res = pc_result(d)
        if res and res.get("sig") == r["sig"] and (res.get("req_ts") or 0) >= _first_ts(r):
            continue
        payload = dict(r["payload"])
        last = ((live.get("recalc") or {}).get(d) or {}).get("players")
        if last:
            payload["prev"] = last
        out.append({"date": d, "sig": r["sig"], "req_ts": r.get("req_ts"), "payload": payload,
                    "pool_sig": r.get("pool_sig"), "ov_sigs": r.get("ov_sigs")})
    return out


# A failed answer for the current inputs is asked again after this long: the PC answers "no Matchups NBA board" in the
# first minute after it starts (its boards pass has not built the board yet), and a book or a write can fail once.
# Before (Fable's review of this change, 2026-12-05) a failure stood for those inputs until a listing or a word changed
# -- possibly never that night.
FAIL_RETRY_S = 300
# A request the PC has not answered for this long is asked again (a new request time, so a restarted or skipped lane
# plays it) and the card says how long it has waited. Before (Fable's audit 2026-12-16, reproduced): with the
# heartbeat on and the lane not answering ("nba_recalc": false, a lost summary) the same request sat on file 80
# minutes while the card said "about a minute".
STALL_S = 600


def _first_ts(r):
    """The time these inputs were first asked for without a break (a stall's re-ask keeps it): an answer to any
    request since then is an answer to this one."""
    return (r or {}).get("first_req_ts") or (r or {}).get("req_ts") or 0


def _ask(d, payload, sig, ov_sigs, now, stall=False):
    """Write the request the PC reads for date `d` (a new request time: owed again even under the same signature).
    A stall's re-ask (`stall`) keeps the first request's time as the one an answer must reach, so an answer already
    being played still counts -- a slow PC is never made to play the same inputs twice -- while the new request time
    lets a lane that played it and lost the answer play it again."""
    reqs = _load(REQ_FILE)
    first = _first_ts(reqs.get(d)) if stall and (reqs.get(d) or {}).get("sig") == sig else now
    reqs[d] = {"sig": sig, "req_ts": now, "first_req_ts": first, "payload": payload,
               "pool_sig": payload.get("pool_sig"), "ov_sigs": ov_sigs}
    cut = board_date(now - 2 * 86400)
    _save(REQ_FILE, {k: v for k, v in reqs.items() if k >= cut})


def answer_waiting(d, rc):
    """True when the PC's answer for `d` is newer than the last one this record applied (or failed): the tick must
    look at the date even when nothing else makes it due, so an answer never sits unapplied."""
    res = pc_result(d)
    return bool(res) and (res.get("req_ts") or 0) > max((rc or {}).get("applied_req_ts") or 0,
                                                        (rc or {}).get("failed_req_ts") or 0)


def _pc_step(d, rc, payload, ov_sigs, now, live, done):
    """The PC path of one owed date (tick): apply an answer that landed, then make sure the PC is asked for the
    current inputs. Returns the date's new recalc entry.

    Converges whatever the order: the request on file is always for the CURRENT inputs. When the inputs go back to
    ones already applied (the owner types "out" and clears it; ESPN flips and flips back) while the PC still holds
    the newer request, the applied inputs are asked again -- else the PC played the superseded request, its file was
    served (with_recalc serves whatever was published) and nothing was owed (Fable's review). A failure for the
    current inputs is asked again after FAIL_RETRY_S."""
    import boardshare
    sig = req_sig(payload)
    res = pc_result(d)
    if res and (res.get("req_ts") or 0) > max(rc.get("applied_req_ts") or 0, rc.get("failed_req_ts") or 0):
        if isinstance(res.get("players"), dict):
            rc = {k: v for k, v in rc.items() if k not in ("pending", "pending_why", "pending_ts", "failed_req_ts",
                                                           "failed_sig", "failed_why", "failed_ts")}
            rc.update(try_ts=now, ts=res.get("ts") or now, players=res["players"],
                      status_read_ts=res.get("status_read_ts"), source=res.get("source"), n=len(res["players"]),
                      pool_sig=res.get("pool_sig"), ov_sigs=res.get("ov_sigs") or {}, applied_req_ts=res["req_ts"],
                      applied_sig=res.get("sig"), by="PC")
            live["changes"].extend(res.get("changes") or [])
            done.append(d)
        else:
            rc = dict(rc, failed_req_ts=res.get("req_ts"), failed_sig=res.get("sig"), failed_ts=now,
                      failed_why=res.get("why") or "the PC's recalculation failed")
    on_file = _load(REQ_FILE).get(d) or {}
    if rc.get("applied_sig") == sig and (rc.get("applied_req_ts") or 0) >= _first_ts(on_file):
        # the newest request on file IS the applied one: nothing owed
        return {k: v for k, v in rc.items() if k not in ("pending", "pending_why", "pending_ts")}
    on = boardshare.pc_status().get("state") in ("on", "behind")
    if rc.get("failed_sig") == sig and (rc.get("failed_req_ts") or 0) >= _first_ts(on_file):
        if now - (rc.get("failed_ts") or now) < FAIL_RETRY_S:
            return dict(rc, pending=True, pending_why=f"{rc.get('failed_why')} (asked again within 5 minutes)",
                        pending_ts=rc.get("pending_ts") or now)
        _ask(d, payload, sig, ov_sigs, now)
        return dict(rc, pending=True, pending_why=PC_WAIT_WHY if on else PC_OFF_WHY,
                    pending_ts=rc.get("pending_ts") or now, req_sig=sig)
    if on_file.get("sig") != sig:
        # new inputs -- or the inputs went back to the applied ones while a newer request was on file (the request on
        # file is not these inputs, so a new one is written ONCE; the next pass finds it on file and waits)
        _ask(d, payload, sig, ov_sigs, now)
    elif on and now - (on_file.get("req_ts") or now) >= STALL_S:
        waited = int((now - (rc.get("pending_ts") or _first_ts(on_file) or now)) // 60)
        _ask(d, payload, sig, ov_sigs, now, stall=True)
        return dict(rc, pending=True, pending_ts=rc.get("pending_ts") or now, req_sig=sig,
                    pending_why=f"the PC has not answered for {waited} minutes (its NBA lane may be off or busy); "
                                "asked again")
    return dict(rc, pending=True, pending_why=PC_WAIT_WHY if on else PC_OFF_WHY,
                pending_ts=rc.get("pending_ts") or now, req_sig=sig)


def _watch_status(rec_st, gid, name, team, live_reads):
    """A player's status: the newest of his record's own read and the watch's newest read of his game -- listed on
    that read -> its listing; read and not listed -> active at the read's time. No newer watch read -> his record."""
    lr = live_reads.get(str(gid)) if gid else None
    rts = (rec_st or {}).get("read_ts")
    if not lr or not isinstance(lr.get("read_ts"), (int, float)):
        return rec_st
    if isinstance(rts, (int, float)) and rts >= lr["read_ts"]:
        return rec_st
    k = key_of(name or "", team or "")
    for r in (lr.get("listed") or {}).values():
        if key_of(r.get("name") or "", r.get("team") or "") == k:
            return {"value": r.get("value"), "level": r.get("level"), "espn": r.get("espn"), "read_ts": lr["read_ts"],
                    "source": "ESPN injury report (the injury watch's read)"}
    return {"value": "active", "level": "active", "espn": None, "read_ts": lr["read_ts"],
            "source": "ESPN injury report (not listed; the injury watch's read)"}


def _figs(out):
    """{key: [mean fantasy points, mean minutes, status level]} for a projection's rows."""
    import nba_availability as AV
    res = {}
    for r in (out or {}).get("players") or []:
        if not isinstance(r, dict) or not r.get("name"):
            continue
        fp, mn = r.get("fp") or {}, r.get("minutes") or {}
        res[key_of(r["name"], r.get("team") or "")] = [
            round(fp["mean"], 2) if isinstance(fp.get("mean"), (int, float)) else None,
            round(mn["mean"], 1) if isinstance(mn.get("mean"), (int, float)) else None, AV.level_of(r.get("status"))]
    return res


def recalc(date, payload, state=None, boards=None, entries=None, workers=1, req=None):
    """The night recalculated with the newest status read, through the projection model itself:
    nba_dfs_proj.build(simulate=True) over the owner's registered pool, its canonical records
    (nba_projection.for_pool) carrying each player's status as the watch last read it (and the owner's "out" /
    "starting", merge_status) -- so teammates-out is applied ONCE, inside the model (the board's rung 6 kept when the
    absence set is the board's, re-derived through claim_injury when it is not); nothing here multiplies a figure.
    One seed a date, so a game whose inputs did not move draws the very same worlds and only real changes show.
    The first recalculation of a date is diffed against the same simulation on the board's own statuses (a paired
    baseline), later ones against the last. Writes the result where nba_dfs reads it (published) and returns the
    small part: {"players": {key: [mean, minutes, level]}, "changes", "status_read_ts", "ts", "source"}.
    Heavy (the season's book, a Monte Carlo): the PC (pc_worker.py --nba, `workers` processes), never the server.
    `req` (the PC's request: date, sig, req_ts, pool_sig, ov_sigs) is stamped on the small summary the server's
    tick applies (RES_PREFIX); the worlds are kept as quarter-point int16 arrays (meta worlds_scale)."""
    import nba_dfs_proj as X
    import nba_projection as NP
    now = payload.get("now") or time.time()
    if not payload.get("pool"):
        return _answer(date, req, {"players": None, "why": "no pool registered for this date"})
    state, players, recs, caps, rts, st_changes = _night(date, payload, state, boards, now)
    seed = _seed(date)
    kw = dict(now=now, n_worlds=N_WORLDS, seed=seed, simulate=True, state=state, boards=boards, entries=entries,
              workers=workers)
    after = X.build(players, date, records=recs, minutes_caps=caps or None, **kw)
    if (after.get("meta") or {}).get("error"):
        return _answer(date, req, {"players": None, "why": after["meta"]["error"]})
    prev = payload.get("prev") or {}
    if not prev:                                     # the paired baseline: the board's own statuses, the same seed
        fresh = NP.for_pool(date, [dict(p) for p in payload.get("pool") or []], now=now, engine_fill=True,
                            boards=boards, state=state)
        prev = _figs(X.build([dict(p) for p in payload.get("pool") or []], date, records=fresh, keep_worlds=False,
                             **kw))
        vs = "the board's own injury read (the same simulation)"
    else:
        vs = "the last recalculation"
    new = _figs(after)
    changes = list(st_changes)
    for p in players:
        k = key_of(p["name"], p["team"])
        a, b = prev.get(k), new.get(k)
        if not b:
            continue
        a = a or [None, None, None]
        dm = None if a[0] is None or b[0] is None else b[0] - a[0]
        dn = None if a[1] is None or b[1] is None else b[1] - a[1]
        if (a[0] is None) != (b[0] is None) or (dm is not None and abs(dm) >= CHANGE_MIN) or (
                dn is not None and abs(dn) >= CHANGE_MIN):
            changes.append({"kind": "projection", "ts": now, "date": date, "key": k, "name": p["name"],
                            "team": espn_team(p["team"]), "mean_from": a[0], "mean_to": b[0], "minutes_from": a[1],
                            "minutes_to": b[1], "level": b[2], "vs": vs,
                            "source": "nba_dfs_proj with the injury watch's status read (teammates out applied once)"})
    rec = _record(date, after, players, new, rts, seed, now)
    if not _save_pickle(RECALC_FILE + date, rec):
        # the card reads only what was saved: reporting success here recorded the new signatures, so nothing asked
        # again and the old projection stood (the review of 698dd0a)
        return _answer(date, req, {"players": None,
                                   "why": "the recalculated projections could not be saved (NBALIVE-write)"})
    return _answer(date, req, {"players": new, "changes": changes, "status_read_ts": rec["status_read_ts"], "ts": now,
                               "source": "nba_dfs_proj.build(simulate=True) with the injury watch's status read "
                                         "(nba_dfs_live, the PC, 50,000 worlds)"})


def _seed(date):
    import zlib
    return zlib.crc32(("nba_dfs_live|" + date).encode()) & 0x7FFFFFFF


def _night(date, payload, state, boards, now):
    """The night as the projection model takes it, from the server's payload: (the season's book, the pool, its
    records carrying each man's status -- the watch's newest read, the owner's word -- the owner's minutes limits
    {pool row: limit}, the statuses' read times, the status changes against the board's read when this is the night's
    first). Shared by the recalculation and the second minutes model, so the two never differ in who plays."""
    import nba_dfs_proj as X
    import nba_projection as NP
    players = [dict(p) for p in payload.get("pool") or []]
    if state is None:
        import nba_matchup as NM
        import nba_matchup_data as D
        state = NM.load_book(D.season_of(date))
    team_gid = {}
    for g in payload.get("games") or []:
        team_gid[espn_team(g.get("home"))] = team_gid[espn_team(g.get("away"))] = str(g.get("game_id"))
    live_reads = payload.get("reads") or {}
    ovs = payload.get("overrides") or {}
    import nba_availability as AV
    base = NP.for_pool(date, players, now=now, engine_fill=True, boards=boards, state=state)
    recs, rts, st_changes = [], [], []
    caps = {}                                        # {pool row: the owner's minutes limit}, for the model's fork
    first = not payload.get("prev")
    for j, p in enumerate(players):
        rec = base[j] if j < len(base) else None
        k = key_of(p["name"], p["team"])
        st = _watch_status((rec or {}).get("status"), team_gid.get(espn_team(p["team"])), p["name"], p["team"],
                           live_reads)
        st = merge_status(st, ovs.get(k), now)
        lim = ((ovs.get(k) or {}).get("minutes") or {}).get("limit")
        if isinstance(lim, (int, float)) and not isinstance(lim, bool):
            caps[j] = float(lim)
        if (st or {}).get("owner") and st.get("level") == "active":
            p["status"] = None                       # the owner's word is newer than DraftKings' file
        elif st and AV.level_of(st) == "active" and X.norm_status(p.get("status")) == "questionable" \
                and clears_dk_questionable(_cleared_of(live_reads.get(team_gid.get(espn_team(p["team"]))), p["name"],
                                                       p["team"]), p.get("status_ts")):
            p["status"] = None                       # ESPN was seen clearing him after that file (the gate's own rule)
        if isinstance((st or {}).get("read_ts"), (int, float)):
            rts.append(st["read_ts"])
        b_st = (rec or {}).get("status")
        if first and rec is not None and st and AV.level_of(b_st) != AV.level_of(st):
            # the first recalculation of a night: what the watch (or the owner) says against the board's read
            st_changes.append({"kind": "status", "ts": st.get("read_ts") or now, "date": date, "key": k,
                               "name": p["name"], "team": espn_team(p["team"]), "from": AV.level_of(b_st),
                               "to": AV.level_of(st), "from_word": (b_st or {}).get("espn") or "the board's read",
                               "to_word": (OWNER if st.get("owner") else (st.get("espn") or "not listed")),
                               "source": st.get("source")})
        recs.append(dict(rec, status=st) if rec is not None and st else rec)
    return state, players, recs, caps, rts, st_changes


def _record(date, after, players, figs, rts, seed, now):
    """The published file of one simulated night (published() reads it): the projection with its worlds packed, the
    players it covers and the minutes limits the model APPLIED, by player key (what overlay() holds the owner's
    limits against)."""
    import nba_dfs_proj as X
    served_caps = {key_of(players[int(j)]["name"], players[int(j)]["team"]): float(v)
                   for j, v in (((after.get("meta") or {}).get("minutes_caps") or {}).get("applied") or {}).items()}
    W = after.get("worlds")
    if W:
        # quarter points, int16: exact (every DraftKings NBA score is a multiple of 0.25) and half of float32 --
        # 100 KB a man at 50,000 worlds in the file the web workers read
        after["worlds"] = [X.pack_worlds_q(w) if w is not None else None for w in W]
        after["meta"] = dict(after.get("meta") or {}, worlds_scale=X.WORLDS_SCALE)
    after["meta"] = dict(after.get("meta") or {}, live_recalc=True)
    return {"ts": now, "date": date, "seed": seed, "status_read_ts": max(rts) if rts else None, "out": after,
            "keys": sorted(figs), "minutes_caps": served_caps}


def _answer(date, req, res):
    """The small summary the server's tick applies (RES_PREFIX + date), stamped with the request it answers; only
    for a PC request (`req`). Returns `res`."""
    if req:
        import boardshare
        boardshare.put(RES_PREFIX + str(date), dict(res, sig=req.get("sig"), req_ts=req.get("req_ts"),
                                                    pool_sig=req.get("pool_sig"), ov_sigs=req.get("ov_sigs") or {}))
    return res


RECALC_FILE = "nbadfs_recalc_"
_pub = {}


def _save_pickle(name, obj):
    import pickle
    import boardshare
    tmp = None
    try:
        os.makedirs(boardshare._DIR, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=boardshare._DIR, suffix=".tmp")
        with os.fdopen(fd, "wb") as fh:
            pickle.dump(obj, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, boardshare._path(name, "pkl"))
        return True
    except Exception as e:
        errlog.note("NBALIVE-write", e, path=name)
        if tmp:
            try:
                os.remove(tmp)
            except OSError as e2:
                errlog.note("NBALIVE-write-tmp", e2, path=name)
        return False


def _file_of(date, model=None):
    return (ALT_FILE if model == ALT else RECALC_FILE) + str(date)


def published(date, model=None):
    """The newest recalculation for `date` ({"ts", "status_read_ts", "out": nba_dfs_proj.build's shape, "keys"}),
    or None: a file this module's own child wrote, read once per version a process. `model` ALT: the second minutes
    model's simulation of the night instead (its own file; the standard one is never read for it, nor it for the
    standard)."""
    import pickle
    import boardshare
    p = boardshare._path(_file_of(date, model), "pkl")
    try:
        m = os.path.getmtime(p)
    except OSError:
        return None
    hit = _pub.get((date, model))
    if hit and hit[0] == m:
        return hit[1]
    try:
        with open(p, "rb") as fh:
            d = pickle.load(fh)
    except Exception as e:
        errlog.note("NBALIVE-read", e, path=str(date))
        return None
    _pub.clear()                                     # one night a process, whichever model it is on
    _pub[(date, model)] = (m, d)
    return d


def recalc_mtime(date, model=None):
    import boardshare
    try:
        return os.path.getmtime(boardshare._path(_file_of(date, model), "pkl"))
    except OSError:
        return None


# ---- the second minutes model (the owner's switch, 2026-12-22) --------------------------------------------------
# nba_dfs_proj's registered alternative to the proportional 240-minute fill, fill="headroom" (PRE-REGISTRATION 2 in
# research/reports/nba_dfs_proj.md: games of 2026-12-03 to 2027-01-31, read ONCE, not before 2027-02-03), as something
# the owner can look at and build on before its test: the card's switch (on since 2026-12-23, at his word), labelled
# unproven wherever it shows; a request that does not ask for it gets the standard model. Nothing the
# standard model feeds reads it -- the night's store, the injury watch's recalculation and change log, nba_prelock's
# frozen rows, the contest grade, the registered tournament capture (nba_gpp_capture) -- and the registered read
# simulates both fills itself, from its own rows, so nothing here can move it.
# It is played on the PC only, only for a night the switch is on, AFTER every recalculation the watch owes, in a child
# the lane stops when the watch asks for another -- once: the night's next try is then played to its end
# (pc_worker.NBA_ALT_HOLD_S), or news every few minutes kept it from ever landing (2026-12-25, the owner's word).
ALT = "headroom"
ALT_FILE = "nbadfs_alt_"             # + date: the night on this model (published(date, ALT))
ALT_RES = "nbadfs_altres_"           # + date: the PC's small answer {"sig", "req_ts", "ts" or "why"}
ALT_WANT = "nbadfs_altwant"          # {date: when the switch was turned on for it}
ALT_REQ = "nbadfs_altreq"            # {date: {"sig", "req_ts", "payload", "first_ts", "n", "told"}}: what the PC owes
ALT_SLOW_S = 600                     # a night waiting this long for the second model is ledgered, once (NBAALT-slow)


def want_alt(date, on=True, now=None):
    """The owner's switch for one night: True when `date` is wanted afterwards. Written only when it changes."""
    now = time.time() if now is None else now
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(date or "")):
        return False
    if bool(_load(ALT_WANT).get(date)) == bool(on):
        return bool(on)
    with _FileLock(ALT_WANT):
        cut = board_date(now - 2 * 86400)
        d = {k: v for k, v in _load(ALT_WANT).items() if k >= cut}
        if on:
            d[date] = now
        else:
            d.pop(date, None)
        _save(ALT_WANT, d)
    return bool(on)


def alt_result(date):
    """(the PC's newest answer for the second model's `date`, how long ago it arrived), or (None, None)."""
    import boardshare
    res, age = boardshare.get(ALT_RES + str(date), None)
    return (res, age) if isinstance(res, dict) else (None, None)


def _alt_answered(r, res):
    return bool(res) and res.get("sig") == r.get("sig") and (res.get("req_ts") or 0) >= (r.get("req_ts") or 0)


def _marked_fives(players):
    """{club: its five marked men, sorted} for every club whose rows mark exactly five."""
    by = {}
    for p in players or []:
        if isinstance(p, dict) and p.get("starter") is True and p.get("name"):
            by.setdefault(espn_team(p.get("team")), set()).add(_norm(p["name"]))
    return {t: sorted(v) for t, v in by.items() if len(v) == 5}


def five_sig(players):
    """The starting fives a file's rows hold, as the model reads them (nba_dfs_proj._apply_five): _marked_fives,
    hashed -- "" when no club has one, so a night with no marks keeps the request signature it always had. The
    newer-minutes request adds it to req_sig: a five that lands, or changes, is a new input of THAT simulation and of
    nothing else."""
    fives = _marked_fives(players)
    return _sig(sorted(fives.items())) if fives else ""


def ticked(ovs, date):
    """{club: {"names": the men he calls starting, sorted, "ts": his newest such word}} off the owner's words in
    force -- however many there are -- for the games of `date` alone: a word is kept by name and club, and the club may
    play the next night too (both files loaded, tonight's five moved tomorrow's minutes until tonight's tip). The same
    word typed again counts from the second time (`reconfirmed_ts`)."""
    out = {}
    for k, v in (ovs or {}).items():
        st = (v or {}).get("status") or {}
        if st.get("kind") != "starting" or "|" not in k or board_date(v.get("tip_ts") or 0) != date:
            continue
        name, team = k.rsplit("|", 1)
        e = out.setdefault(team, {"names": [], "ts": 0})
        e["names"] = sorted(e["names"] + [name])
        e["ts"] = max(e["ts"], st.get("ts") or 0, st.get("reconfirmed_ts") or 0)
    return out


def fives_in_force(cur, ovs, date):
    """Whose starting five the newer minutes model takes for each club of a night (`cur`, its loaded file; `ovs`, the
    owner's words in force; `date`): {club: {"names", "by": "you" | "DraftKings", "ts", "other": the other source's five when
    the two differ}}. The owner's (2026-12-24, "build the starting five ticks before Christmas") is exactly five men
    of the club he calls starting, all of them in the file; four or six are no five, as with DraftKings' marks. Where
    both have one and they differ the NEWER stands: his ticks while DraftKings still shows an older five (or none), and
    DraftKings' once it marks a different one after them -- he overrules that by ticking his again."""
    dk, at = _marked_fives(cur.get("players")), cur.get("fives") or {}
    out = {t: {"names": names, "by": "DraftKings", "ts": (at.get(t) or {}).get("ts") or 0, "other": None}
           for t, names in dk.items()}
    his = {t: e for t, e in ticked(ovs, date).items() if len(e["names"]) == 5}
    if his:
        have = {}
        for p in cur.get("players") or []:
            have.setdefault(espn_team(p.get("team")), set()).add(_norm(p.get("name") or ""))
        for t, e in his.items():
            if not set(e["names"]) <= have.get(t, set()) or e["names"] == dk.get(t):
                continue
            if t not in out or e["ts"] >= out[t]["ts"]:
                out[t] = {"names": e["names"], "by": "you", "ts": e["ts"], "other": dk.get(t)}
            else:
                out[t]["other"] = e["names"]
    return out


def with_fives(players, fives):
    """The file's rows as the newer minutes model takes them: a club standing on the owner's five carries his marks
    (every other man of it is not in the five), every other row is the file's own."""
    out = []
    for p in players or []:
        f = fives.get(espn_team(p.get("team")))
        out.append(dict(p, starter=_norm(p.get("name") or "") in f["names"]) if f and f["by"] == "you" else p)
    return out


def fives_said(date, ovs, teams=None, pools=None):
    """The card's words about his ticks for one night: {"notes": [a line for each club whose ticks need saying],
    "yours": {club: the five's names}}. Opens the loaded file only when he has called somebody starting."""
    his = {t: e for t, e in ticked(ovs, date).items() if teams is None or t in teams}
    if not his:
        return {"notes": [], "yours": {}}
    cur = (pools if pools is not None else _load(POOLS_FILE)).get(date) or {}
    fives, shown, code = fives_in_force(cur, ovs, date), {}, {}
    for p in cur.get("players") or []:
        shown[(espn_team(p.get("team")), _norm(p.get("name") or ""))] = p.get("name")
        code[espn_team(p.get("team"))] = p.get("team")          # the club as his file writes it (WAS, not ESPN's WSH)

    def only(t, a, b):
        return ", ".join(shown.get((t, n)) or n for n in a if n not in b)
    notes = []
    for t, e in sorted(his.items()):
        f, n, c = fives.get(t) or {}, len(e["names"]), code.get(t) or t
        going = "; going by DraftKings' five." if f else "."
        if n != 5:
            if n > 2:                                # one or two is a word on a man, not a try at a five
                notes.append(f"{c}: you ticked {n} as starting, and only exactly five make a starting five{going}")
        elif any((t, x) not in shown for x in e["names"]):
            notes.append(f"{c}: your five cannot be used: not all of them are in the file loaded for tonight{going}")
        elif f.get("by") == "you" and f["other"]:
            notes.append(f"{c}: going by your five. DraftKings' older one has {only(t, f['other'], f['names'])} "
                         f"instead of {only(t, f['names'], f['other'])}.")
        elif f.get("by") == "you":
            notes.append(f"{c}: going by your five.")
        elif f and f["other"]:
            notes.append(f"{c}: DraftKings marked its five after your ticks and it has {only(t, f['names'], f['other'])} "
                         f"instead of {only(t, f['other'], f['names'])}, so going by DraftKings'. Tick yours again to "
                         "overrule it.")
        else:
            notes.append(f"{c}: DraftKings marks the same five you ticked.")
    return {"notes": notes, "yours": {t: f["names"] for t, f in fives.items() if f["by"] == "you" and t in his}}


def _alt_step(live, gl, ovs, pools, now):
    """The background pass's part: for each night the switch is on with a game ahead and a file loaded, keep the PC's
    request on the inputs the standard recalculation would take NOW (req_sig: the listing, the owner's words, the
    pool, the night's store). A failed answer is asked again after FAIL_RETRY_S."""
    want = _load(ALT_WANT)
    if not want:
        return
    reqs, moved = _load(ALT_REQ), False
    for d in want:
        if not (pools.get(d) or {}).get("players") \
                or not any(g.get("date") == d and (g.get("start_ts") or 0) > now for g in gl):
            continue
        payload = dict(_payload(d, live, gl, ovs, now, pools[d]), prev={})
        # the owner's own five for a club stands in the rows as DraftKings' marks do: this request alone carries it
        fives = fives_in_force(pools[d], ovs, d)
        payload["pool"] = with_fives(payload["pool"], fives)
        payload["five_by"] = {t: f["by"] for t, f in fives.items()}
        fs = five_sig(payload["pool"])
        sig = req_sig(payload) + ("+" + fs if fs else "")
        on_file = reqs.get(d) or {}
        res, age = alt_result(d)
        answered = _alt_answered(on_file, res)
        failed = answered and res.get("why") and (age or 0) >= FAIL_RETRY_S
        # since when this night has waited for a simulation that worked, and over how many requests: an injury
        # recalculation or a new five stops the one being played, and the card said "pending since -" (Christmas 2026)
        waiting = bool(on_file) and not (answered and not res.get("why"))
        first = (on_file.get("first_ts") or on_file.get("req_ts") or now) if waiting else now
        n = int(on_file.get("n") or 1) if waiting else 0
        if waiting and res and not res.get("why") and first <= (res.get("req_ts") or 0) < on_file.get("req_ts", 0):
            # one that worked has landed since, on inputs an update old (the lane played it to its end): the wait is
            # the newer request's own
            first, n = on_file["req_ts"], 1
            on_file.update(first_ts=first, n=n, told=False)
            moved = True
        if on_file.get("sig") != sig or failed:
            reqs[d] = {"sig": sig, "req_ts": now, "payload": payload, "first_ts": first, "n": n + 1,
                       "told": bool(waiting and on_file.get("told"))}
            moved = True
        elif waiting and now - first >= ALT_SLOW_S and not on_file.get("told"):
            errlog.note("NBAALT-slow", path=str(d), msg=f"no newer-minutes simulation in {int((now - first) // 60)} min over "
                                                        f"{n} request(s)")
            on_file["told"] = moved = True
    if moved:
        cut = board_date(now - 2 * 86400)
        _save(ALT_REQ, {k: v for k, v in reqs.items() if k >= cut})


def alt_requests(now=None):
    """What the PC owes on the second model (beside pending_requests in /api/pc/nba/recalc): each wanted night's
    request with no answer yet and a game still ahead."""
    now = time.time() if now is None else now
    want = _load(ALT_WANT)
    out = []
    for d, r in sorted(_load(ALT_REQ).items()) if want else ():
        if d not in want or not isinstance(r, dict) or not r.get("sig") or not isinstance(r.get("payload"), dict) \
                or not any(isinstance(g, dict) and (g.get("start_ts") or 0) > now for g in r["payload"].get("games") or []):
            continue
        if not _alt_answered(r, alt_result(d)[0]):
            out.append({"date": d, "sig": r["sig"], "req_ts": r.get("req_ts"), "payload": r["payload"]})
    return out


# How long after a five's marks arrive a look may still be put off for the PC: under two of the PC's one-minute asks
# (pc_worker.SWAP_RETRY_S), so a look is answered within about two minutes whatever the PC does. A wait is never one of
# the PC's three tries (pc_worker.swap_step), only a PC that says it understands one is given one (app.api_pc_swaps),
# and the look itself is made first: an Out or a man in doubt is never put off (app._swap_look).
FIVE_WAIT_S = 100
# A change that must be made within this long is never put off: two waits and the PC's own eight-minute rule
# (pc_worker.SWAP_HURRY_S) would turn "there is a better lineup" into silence (the second review's r2c: a man starting
# in nine minutes, mailed at once on the standard model and never on the newer one).
FIVE_NEAR_S = 12 * 60


def five_wait(date, now=None, pools=None, teams=None, overrides=None):
    """Why a look at a saved lineup on the newer minutes model should be made again in a minute, or None: DraftKings'
    file has just marked a starting five (or changed one) for `date`, or the owner has just ticked one, the PC is on, and the simulation that reads it
    has not landed yet. Bounded by FIVE_WAIT_S from the moment the marks arrived here, so a slow or failed simulation
    never costs him the look: after that it is answered on the numbers at hand, and the next look has the new ones.
    Without it the 15-minute look mailed a change off the old minutes and the 5-minute look, on the new ones, could
    only take it back -- the first night's back-and-forth. `teams`: the lineup's slate; a night on which none of
    ITS clubs has a five marked is no reason to put this one off. What is asked is whether the NIGHT's fives changed
    under FIVE_WAIT_S ago and this slate has one -- not whether this slate's own five is the one that changed: with
    two slates loaded, another slate's five landing can put this one off once more (a minute, nothing urgent).
    Whether the simulation lands inside the bound (a pass of the watch, the PC's lane, 50,000 worlds, the upload) is
    NOT measured: when it does not, the look is answered on the old minutes, as before this existed."""
    now = time.time() if now is None else now
    if not date or not _load(ALT_WANT).get(date):
        return None
    cur = (pools if pools is not None else _load(POOLS_FILE)).get(date) or {}
    fives = fives_in_force(cur, active_overrides(now) if overrides is None else overrides, date)
    fs = five_sig(with_fives(cur.get("players"), fives))         # what the request on file carries (_alt_step)
    dk_ts = cur["five_ts"] if isinstance(cur.get("five_ts"), (int, float)) else 0
    his_ts = max((f["ts"] for f in fives.values() if f["by"] == "you"), default=0)
    if not fs or not 0 <= now - max(dk_ts, his_ts) < FIVE_WAIT_S:
        return None
    if teams is not None and not {espn_team(t) for t in teams} & set(fives):
        return None
    res, _age = alt_result(date)
    if res and not res.get("why") and str(res.get("sig") or "").endswith("+" + fs):
        return None                                  # the simulation that read these fives is the one being served
    import boardshare
    if boardshare.pc_status().get("state") not in ("on", "behind"):
        return None                                  # nobody will play it: answer on what there is
    return (("You just ticked a starting five" if his_ts > dk_ts else "DraftKings just marked the starters")
            + ": your PC is redoing the numbers with them, and this is looked at again in a minute")


def alt_state(date, now=None):
    """What the card says about the switch for one night: {"on", "ts" (the inputs' time of the simulation that landed
    last), "pending", "why" (why the newest is not here yet), "since" / "tries" (since when it is owed, over how many
    requests: the inputs moving asks again)}. Whose starting five the simulation SERVED knew is in
    that file (`five`, nba_dfs's minutes_model), never read off the newest answer: a newer run that failed says
    nothing about the one on the page."""
    want = bool(_load(ALT_WANT).get(date)) if date else False
    r = _load(ALT_REQ).get(date) or {}
    res, _age = alt_result(date)
    done = _alt_answered(r, res) if r else False
    pending = want and not (done and not res.get("why"))
    why = None
    if pending:
        import boardshare
        if boardshare.pc_status().get("state") not in ("on", "behind"):
            why = "your PC is off, and this simulation runs only there"
        elif done:
            why = f"the last try failed ({str(res.get('why'))[:160]}); asked again within 5 minutes"
        elif not r:
            why = "asked for; your PC starts it within about a minute"
        else:
            why = "your PC is playing it, after any injury recalculation"
    return {"on": want, "ts": (res or {}).get("ts"), "pending": pending, "why": why,
            "since": (r.get("first_ts") or r.get("req_ts")) if pending and r else None,
            "tries": int(r.get("n") or 1) if pending and r else None}


def recalc_alt(date, payload, state=None, boards=None, entries=None, workers=1, req=None):
    """The night on the second minutes model: the recalculation's own inputs (_night) and seed, one simulation with
    fill="headroom", no baseline and no change log. The PC only (pc_worker's NBA lane, in a child it can stop).

    It is also the ONE simulation that reads tonight's starting fives (starting_five=True: DraftKings' marks in the
    file's rows, or the owner's own ticks laid on them by _alt_step, nba_dfs_proj._apply_five) -- the owner's "Build starter fix", 2026-12-24. The standard recalculation
    above never does, so the store, the watch's change log, nba_prelock and the registered tests are as they were."""
    import nba_dfs_proj as X
    now, t0 = payload.get("now") or time.time(), time.time()
    if not payload.get("pool"):
        return _alt_answer(date, req, why="no file registered for this date")
    state, players, recs, caps, rts, _ch = _night(date, payload, state, boards, now)
    after = X.build(players, date, records=recs, minutes_caps=caps or None, now=now, n_worlds=N_WORLDS,
                    seed=_seed(date), simulate=True, state=state, boards=boards, entries=entries, workers=workers,
                    fill=ALT, starting_five=True)
    meta = after.get("meta") or {}
    if meta.get("error") or meta.get("fill") != ALT:
        return _alt_answer(date, req, why=meta.get("error") or "the model did not play the headroom fill")
    # whose five this simulation knew, kept IN the file the page is served from (and in the small answer)
    by = payload.get("five_by") or {}
    five = {str(t): {"applied": bool(v.get("applied")), "why": v.get("why"), "by": by.get(str(t))}
            for t, v in ((meta.get("starting_five") or {}).get("teams") or {}).items()}
    if not _save_pickle(ALT_FILE + date, dict(_record(date, after, players, _figs(after), rts, _seed(date), now),
                                              model=ALT, five=five)):
        return _alt_answer(date, req, why="the simulation could not be saved (NBALIVE-write)")
    return _alt_answer(date, req, ts=now, n=len(players), secs=round(time.time() - t0, 1), five=five)


def _alt_answer(date, req, **res):
    """The small summary the server reads (ALT_RES + date), stamped with the request it answers. Returns `res`."""
    if req:
        import boardshare
        boardshare.put(ALT_RES + str(date), dict(res, sig=req.get("sig"), req_ts=req.get("req_ts")))
    return res


def alt_child():
    """The PC lane's child (python -c "import nba_dfs_live; nba_dfs_live.alt_child()"): one request as a line of JSON
    on stdin, its files written to the boards directory, one JSON line on stdout. A process of its own so the lane can
    stop it in the middle of a game. The lane holds the pipe open while it wants the answer: when it closes -- the
    lane was stopped by an update, or its window was closed -- this process ends at once instead of finishing a
    simulation nobody will send."""
    import sys
    r = json.loads(sys.stdin.buffer.readline().decode("utf-8"))
    # The pipe is watched on a copy, and standard input becomes the null device: Windows gives this process's standard
    # input to every worker the simulation starts, lets one call at a time use such a pipe, and the watching thread's
    # read never returns -- so each worker stopped at its first look at it and the simulation never ran (2026-12-25:
    # 17 minutes with no answer; tests/win_nba_child.py runs it on Windows).
    fd = os.dup(sys.stdin.fileno())
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, sys.stdin.fileno())
    os.close(null)

    def _with_the_lane():
        # the raw descriptor: a thread waiting inside sys.stdin's own lock aborts the interpreter as it shuts down
        # (exit -6 after a perfectly good answer, which the lane then recorded as a failure -- guard MS5)
        try:
            while os.read(fd, 4096):
                pass
        finally:                                     # a pipe that errors is as gone as one that ends
            os._exit(3)
    threading.Thread(target=_with_the_lane, daemon=True).start()
    import nba_dfs_proj as X
    try:
        res = recalc_alt(r["date"], r["payload"], workers=X.pc_workers(), req=r)
    except Exception as e:
        errlog.note("NBALIVE-alt", e, path=str(r.get("date")))
        res = _alt_answer(r["date"], r, why=f"the simulation failed ({type(e).__name__})")
    print(json.dumps({"ok": not res.get("why"), "why": res.get("why")}))


# ---- the DFS card ---------------------------------------------------------------------------------------------
def _game_entry(live, team, tip):
    t = espn_team(team)
    for v in (live.get("games") or {}).values():
        if t in (espn_team(v.get("home")), espn_team(v.get("away"))) and abs((v.get("tip_ts") or 0) - (tip or 0)) < 6 * 3600:
            return v
    return None


def watching(entry, tip_ts):
    """True when the watch is READING this game: its last read succeeded and fell inside this game's window. Only then
    does the 10-minute near-tip stale rule apply to the game's players (nba_dfs._stale_of): with the watch off
    (VIGIL_NBA_LIVE=off) or ESPN refusing it, nothing refreshes a read that often, and a two-game slate at T-20 would
    answer "no player can be used" until the owner confirmed some forty men one by one (the review of 83481c2, S1);
    those games keep the hour, and the card says the watch is not reading them."""
    if not entry or entry.get("ok") is False or not isinstance(entry.get("read_ts"), (int, float)):
        return False
    return not isinstance(tip_ts, (int, float)) or entry["read_ts"] >= tip_ts - WINDOW_S


def _served_caps(slate, meta):
    """{player key: limit} the projection being served applied -- only when it IS a recalculation (its meta carries
    live_recalc_ts, nba_dfs.with_recalc) and the published file is that very one (the same ts): the limits its
    model applied, as recalc wrote them. Anything else (the store's projection, a newer file) applied none."""
    ts = meta.get("live_recalc_ts")
    if not isinstance(ts, (int, float)):
        return {}
    try:
        first = slate.get("first_start_ts")
        rc = published(board_date(first), ALT if meta.get("fill") == ALT else None) if first else None
    except Exception as e:
        errlog.note("NBALIVE-caps", e)
        return {}
    if not rc or rc.get("ts") != ts or not isinstance(rc.get("minutes_caps"), dict):
        return {}
    return {str(k): float(v) for k, v in rc["minutes_caps"].items() if isinstance(v, (int, float))}


CAPS_APPLIED_NOTE = "your minutes limit applied; how the minutes are redistributed is not validated"
CAPS_WAIT_NOTE = ("minutes limits are recorded but NOT YET APPLIED: the projection shown was made without them -- the "
                  "injury watch's next recalculation applies them (it recalculates from 90 minutes before the tip, "
                  "on a night you loaded a file)")


def overlay(slate, joined, now=None, live=None, overrides=None):
    """The card's projections with the watch laid on: a copy of `joined` (nba_dfs.join_projections' shape) whose
    status records are the newest of the projection's own and the watch's latest read of each game (a read that
    changed nothing still refreshes the read time the gate ages -- near the tip its limit is 10 minutes), with the
    owner's overrides merged (merge_status), and a `live` block: the recalculation used, the overrides in force, the
    minutes limits and, for each, whether the projection SERVED applied it -- true only when `joined` is a
    recalculation whose model applied that exact limit to him (_served_caps: the published file's own list);
    a limit typed, changed or cleared since reads NOT YET APPLIED / still held until the next recalculation."""
    import nba_availability as AV
    now = time.time() if now is None else now
    live = _load(LIVE_FILE) if live is None else live
    ovs = active_overrides(now) if overrides is None else overrides
    j = dict(joined or {})
    statuses = dict(j.get("statuses") or {})
    applied_ov, caps, refreshed = [], [], 0
    served = _served_caps(slate, j.get("meta") or {})
    seen = set()
    for p in slate["players"]:
        pid = p["pid"]
        e = _game_entry(live, p["team"], p.get("start_ts"))
        k0 = key_of(p["name"], p["team"])
        if str((statuses.get(pid) or {}).get("source") or "").startswith(OWNER) and (p.get("start_ts") or 0) > now \
                and not (ovs.get(k0) or {}).get("status"):
            # a word the owner has since cleared, carried in on the simulation's record: it was never a read of
            # anything, and he took it back
            statuses.pop(pid)
        # the LAST GOOD listing is laid on whatever the newest read's `ok` says (a failed read keeps it, tick's "the
        # last good listing stays"): skipping it when the next read failed admitted a man the watch had just read OUT,
        # on the board's older record and the hour rule (the review of 967575f, B2); `ok` decides only `watched`
        if e and e.get("listed") is not None:
            st = _watch_status(statuses.get(pid), e.get("game_id") or "g", p["name"], p["team"],
                               {(e.get("game_id") or "g"): e})
            if st is not statuses.get(pid):
                statuses[pid] = st
                refreshed += 1
            if watching(e, p.get("start_ts")) and isinstance(statuses.get(pid), dict):
                statuses[pid] = dict(statuses[pid], watched=True)
            c, rec = _cleared_of(e, p["name"], p["team"]), statuses.get(pid)
            if c and isinstance(rec, dict) and AV.level_of(rec) == "active" and (rec.get("read_ts") or 0) >= c["ts"]:
                # still off the listing at a read as new as the one that lost him: the gate may weigh it against an
                # older DraftKings Questionable (nba_dfs.status_record), and the card says when he came off
                statuses[pid] = dict(rec, cleared=dict(c))
        ov = ovs.get(key_of(p["name"], p["team"]))
        if ov:
            if ov.get("status"):
                statuses[pid] = merge_status(statuses.get(pid), ov, now)
            if ov.get("minutes"):
                k = key_of(p["name"], p["team"])
                seen.add(k)
                got = served.get(k)
                ok = isinstance(got, (int, float)) and abs(float(got) - float(ov["minutes"]["limit"])) < 1e-9
                caps.append({"name": p["name"], "id": p["id"], "limit": ov["minutes"]["limit"],
                             "ts": ov["minutes"]["ts"], "applied": bool(ok),
                             "note": CAPS_APPLIED_NOTE if ok else CAPS_WAIT_NOTE})
            applied_ov.append({"pid": pid, "id": p["id"], "name": p["name"], "label": OWNER,
                               "status": ov.get("status"), "minutes": ov.get("minutes"), "tip_ts": ov.get("tip_ts")})
    j["statuses"] = statuses
    m = j.get("meta") or {}
    # a limit the projection served still holds though the owner cleared or changed it (or it expired)
    names = {key_of(p["name"], p["team"]): p["name"] for p in slate["players"]}
    stale = [{"name": names[k], "limit": v} for k, v in sorted(served.items()) if k in names
             and (k not in seen or not next(c for c in caps if c["name"] == names[k])["applied"])]
    notes = []
    if any(c["applied"] for c in caps):
        notes.append(CAPS_APPLIED_NOTE)
    if any(not c["applied"] for c in caps):
        notes.append(CAPS_WAIT_NOTE)
    if stale:
        notes.append("the projection shown still holds " + ", ".join(f"{x['name']} at {x['limit']:g} minutes"
                                                                    for x in stale)
                     + " (a limit since cleared or changed): the next recalculation drops it")
    his = fives_said(board_date(slate["first_start_ts"]) if slate.get("first_start_ts") else None, ovs,
                     teams={espn_team(p["team"]) for p in slate["players"]})["yours"]
    j["live"] = {"starting": {p["pid"]: _norm(p["name"]) in his[espn_team(p["team"])]      # his five, not the file's
                              for p in slate["players"] if espn_team(p["team"]) in his},
                 "recalc_ts": m.get("live_recalc_ts"), "refreshed": refreshed, "overrides": applied_ov,
                 "minutes_caps": caps, "caps_applied": bool(caps) and all(c["applied"] for c in caps),
                 "caps_stale": stale, "caps_note": " · ".join(notes) or None}
    return j


def _slate_entry(live, g):
    """The watch's entry for one game of a file, or None: both clubs, and a tip within six hours."""
    return next((v for v in (live.get("games") or {}).values()
                 if {espn_team(v.get("home")), espn_team(v.get("away"))} == {espn_team(g["home"]), espn_team(g["away"])}
                 and abs((v.get("tip_ts") or 0) - (g.get("start_ts") or 0)) < 6 * 3600), None)


def table_sig(slate, now=None, live=None, overrides=None, minutes_model=None):
    """What the card's TABLE is made of, as a short string: two different answers mean the table on screen is out of
    date, and the page reads it again by itself (the owner, 2026-12-22: it showed the old statuses, and the CSV
    exported them, until he tapped Rebuild). For the file's night: the projection files (their arrival here, never
    opened) and the Matchups board's -- its read of ESPN is every status outside the watch's window -- each game's
    listing, tip and whether its read has gone stale, and the owner's words. The read TIMES are not in
    it: a read that changed nothing only moves the time beside each status, which the page takes from view()."""
    import hashlib
    import boardshare
    import nba_availability as AV
    now = time.time() if now is None else now
    live = _load(LIVE_FILE) if live is None else live
    ovs = active_overrides(now) if overrides is None else overrides
    first = slate.get("first_start_ts")
    date = board_date(first) if first else None
    files = []
    if date:
        board = boardshare.mtime(f"matchups_nba_{date}")      # matchups.index_name (guard ST8 holds them equal)
        files = [_store_mtime(date), recalc_mtime(date), recalc_mtime(date, ALT) if minutes_model == ALT else None,
                 board, bool(board and now - board > AV.STATUS_STALE_S)]
    games = []
    for gk, g in sorted(slate["games"].items()):
        tip, e = g.get("start_ts"), _slate_entry(live, g)
        rts = (e or {}).get("read_ts")
        lim = AV.stale_limit(tip, now) if watching(e, tip) else AV.STATUS_STALE_S
        games.append([gk, bool(tip and now >= tip), None if rts is None else now - rts > lim,
                      sorted((str(k), (v or {}).get("level"), (v or {}).get("espn"))
                             for k, v in ((e or {}).get("listed") or {}).items())])
    teams = {espn_team(t) for g in slate["games"].values() for t in (g["home"], g["away"])}
    blob = json.dumps([date, files, games, _ov_sig(ovs, teams)], default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def view(slate, now=None, since=None, live=None, overrides=None, minutes_model=None):
    """What the card shows about the watch for the file's games and players: each game's tip, whether its window
    is open, its last read and its age; the changes since `since` for the file's players; the overrides; `table_sig`
    (above). `minutes_model` ALT (the owner's switch): the recalculation it names, and what is pending, are the
    second model's (`alt`), since those are the projections on his screen."""
    now = time.time() if now is None else now
    live = _load(LIVE_FILE) if live is None else live
    ovs = active_overrides(now) if overrides is None else overrides
    keys = {key_of(p["name"], p["team"]) for p in slate["players"]}
    teams = {espn_team(p["team"]) for p in slate["players"]}
    games = []
    for gk, g in sorted(slate["games"].items(), key=lambda kv: kv[1].get("start_ts") or 0):
        tip = g.get("start_ts")
        e = _slate_entry(live, g)
        first = slate.get("first_start_ts")
        opens = (min(tip, first) if first else tip) - WINDOW_S if tip else None
        games.append({"game": gk, "tip_ts": tip, "window_open_ts": opens,
                      "in_window": bool(tip and opens <= now < tip), "tipped": bool(tip and now >= tip),
                      "read_ts": (e or {}).get("read_ts"), "ok": (e or {}).get("ok"),
                      "age_s": round(now - e["read_ts"]) if e and e.get("read_ts") else None,
                      "listed": len((e or {}).get("listed") or {}), "every_s": READ_EVERY_S,
                      "watching": watching(e, tip),
                      "near_tip_rule": ("10-minute reads (the watch is reading this game)" if watching(e, tip) else
                                        ("the hour rule: the watch reads this game every 5 minutes; its 10-minute "
                                         "rule starts 90 minutes before its own tip")
                                        if e and e.get("ok") is not False and e.get("read_ts") else
                                        "the hour rule: the injury watch is not reading this game")})
    ch = [c for c in live.get("changes") or [] if (c.get("key") in keys or (c.get("team") in teams and
                                                                              c.get("kind") == "status"))
          and (since is None or (c.get("ts") or 0) > since)]
    date = board_date(slate["first_start_ts"]) if slate.get("first_start_ts") else None
    rc = ((live.get("recalc") or {}).get(date) or {}) if date else {}
    alt = alt_state(date, now) if minutes_model == ALT else None
    if alt:
        rc = {"ts": alt["ts"], "pending": alt["pending"], "pending_why": alt["why"], "pending_ts": alt["since"]}
    return {"games": games, "changes": ch[-80:], "n_changes": len(ch), "alt": alt,
            "table_sig": table_sig(slate, now, live, ovs, minutes_model),
            "overrides": [dict(v, key=k) for k, v in ovs.items() if k in keys],
            "recalc_ts": rc.get("ts"), "recalc_busy_ts": rc.get("busy_ts"), "now": now,
            "recalc_pending": ({"why": rc.get("pending_why"), "since": rc.get("pending_ts")} if rc.get("pending")
                               else None),
            "window_s": WINDOW_S, "every_s": READ_EVERY_S, "label": OWNER,
            "team_reports": team_reports(slate, live, now), "report_rule": _NR_RULE, "not_read": _NR_NOT_READ,
            # the league's own report, for the owner to open and read himself (Vigil never fetches it: its terms)
            "official_url": _NR_URL, "sources": SOURCES,
            "fives": fives_said(date, ovs, teams)["notes"],
            "starters": "Who starts tonight: DraftKings' own mark in its player list, or the five you tick for a club "
                        "(Confirm a club, then \"Ticked: the starting five\"). Where both have a five, the newer one "
                        "counts. Only the newer minutes model uses it."}


# ---- the background owner -----------------------------------------------------------------------------------
def start():
    """The watch's loop, in the server's background owner only (app.py). VIGIL_NBA_LIVE=off stops it."""
    global _started
    if _started or (os.environ.get("VIGIL_NBA_LIVE") or "").lower() == "off" or os.environ.get("VIGIL_NO_BG"):
        return
    _started = True

    def _loop():
        while True:
            time.sleep(TICK_S)
            try:
                res = tick()
            except Exception as e:
                errlog.note("NBALIVE-tick", e)
                res = None
            if res and res.get("window"):
                # while a night's games are in the window (the slate's lock - 90 min to the last tip), remember the
                # lobby's classic slates so one the lobby drops at its first tip stays in the tab's picker for late
                # swap even if the owner never opened the tab before the lock (nba_dfs.late_swap_slates). One lobby
                # read per 15 minutes at most (dk.slates' cache).
                try:
                    import dk
                    import nba_dfs
                    nba_dfs.remember_slates(dk.slates("nba"))
                except Exception as e:
                    errlog.note("NBALIVE-slates", e)
    threading.Thread(target=_loop, daemon=True, name="nba-dfs-live").start()
