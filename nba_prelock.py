"""The NBA pre-lock freeze (2026-12-16; an audit of the injury watch, research handoff item 1.7).

WHAT WAS WRONG (reproduced on the guards' league, tests/guards_auto_nba_prelock.py PL1): a recalculation or a store
rebuild made after an EARLIER game had tipped re-simulated that game too and overwrote its players' rows in the
one file a date -- with the owner's minutes limit and "out" word expired at the tip (a 14-minute man came back at
47.9 minutes, 15.1 -> 53.1 points) and with whatever ESPN listed after the tip. The row carried the flag
`after_lock` and nothing else; the pre-lock figure was gone, and a day later boardshare's sweep had deleted the
files too. On 2026-12-15 the card showed Spurs projections made after their game began.

WHAT THIS KEEPS. One SQLite file beside predlog.db (never inside boardshare's directory, whose sweep deletes
anything a day old), one row per (date, game, player): the SUMMARY of the projection that was being served for him
-- fantasy points (mean, median, p10 / p25 / p75 / p90 / p95, sd), minutes, stat means, double- and triple-double
chances, his status record as read, the owner's minutes limit the model applied, flags -- with the projection's own
time (the store's built_ts or the recalculation's ts), the store's inputs signature, the game's tip and when it was
staged. No worlds (100 KB a man).

  STAGE   (nba_dfs_live's background pass, once a minute; `stage`). For each game from LEAD_S before its own tip
          until the tip, the rows of the two files a projection is served from (the date's simulation store and
          the injury watch's recalculation) are written, each player keeping the row of the NEWER source. A source
          counts only when its own time AND its file's arrival on this server are both before the tip (the store's
          time is the PC's clock; the arrival is ours). A file is unpickled only when it changed since the last
          stage and only while a game is in that window: the background owner is one web worker on a one-core,
          memory-limited box, and these files carry every player's worlds.
  CLOSE   At the first pass after a game's tip its rows are looked at one last time (a recalculation that landed in
          the last minute before the tip is pre-lock and would otherwise be lost to the pass interval), then the
          game is CLOSED. A closed game's rows are write-once in the database itself: triggers ignore any insert
          and abort any update or delete.
  SERVE   (`apply_frozen`, called by nba_dfs.load_projections on every request, never cached). For each player
          whose game has started: his frozen row replaces whatever is being served (flag `frozen_at_lock`, with the
          staged time and the source's time; his worlds are kept only when the served projection IS that source);
          with no frozen row, a served projection that was itself made before his tip stands (flag
          `pre_lock_not_frozen`); otherwise he is shown UNPROJECTED with the reason NO_ROW_REASON -- a simulation
          made after the tip is never passed off as a projection.

WHY LEAD_S IS 30 MINUTES: teams file their starters 30 minutes before the tip, so the listing moves most then; a
deploy's swap was measured landing up to 9 minutes after a push (CLAUDE.md), so 20 minutes would leave room for
one restart and 30 leaves room for a restart and a failed read. Earlier than that the work buys nothing a later
stage does not replace.

LIMITS, stated: players are matched by name and team (nba_dfs_live.key_of); a store row whose ESPN spelling differs
from DraftKings' is not found (the recalculation's rows carry DraftKings' names, so on a night the watch
recalculated this does not arise). A game ESPN moves AFTER it was closed keeps its closed tip. With no database
path (the guards' other files, the PC) the module does nothing and every caller gets its input back.
"""

import json
import os
import pickle
import sqlite3
import time

import errlog

LEAD_S = 1800                  # a game's rows are staged from 30 minutes before its own tip (module docstring)
CLOSE_GIVE_UP_S = 600          # a game whose files cannot be read is closed anyway this long after its tip
SOURCES = ("store", "recalc")
FLAG_FROZEN = "frozen_at_lock"
FLAG_KEPT = "pre_lock_not_frozen"
NO_ROW_REASON = "game started before any pre-lock projection was kept"
OUT_REASON = "ruled out in the projection frozen at lock"
_FP = ("mean", "median", "p10", "p25", "p75", "p90", "p95", "sd")
_MIN = ("mean", "p10", "p50", "p90", "p_play")
_STATUS = ("value", "level", "espn", "source", "read_ts", "date", "owner")

_closed = set()                # (date, game) known closed: no query for them again in this process
_seen = {}                     # (date, source) -> (file mtime, games already staged from that version)
DB_PATH = None                 # the guards set this; production reads the environment (_db_path)


# ---- the database ---------------------------------------------------------------------------------------------
def _db_path():
    """Where the store lives: VIGIL_PRELOCK_DB, else beside predlog.db (PREDLOG_DB's directory: the persistent disk
    in production), else the repo directory. None -- the module is OFF -- on the PC (it serves nothing) and in a
    test process (VIGIL_NO_BG) that did not name a path: the other guard files must never write a database into the
    checkout, and their fixture files' 2024 tips would read as 'started' against today's clock."""
    if DB_PATH:
        return DB_PATH
    p = os.environ.get("VIGIL_PRELOCK_DB")
    if p:
        return p
    if os.environ.get("VIGIL_NO_BG") or os.environ.get("VIGIL_PC_WORKER"):
        return None
    base = os.environ.get("PREDLOG_DB")
    return os.path.join(os.path.dirname(base) if base else os.path.dirname(os.path.abspath(__file__)),
                        "nba_prelock.db")


def enabled():
    return _db_path() is not None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS pl_games (
    date TEXT NOT NULL, game TEXT NOT NULL, tip_ts REAL, first_ts REAL, closed_ts REAL, n_rows INTEGER,
    PRIMARY KEY (date, game));
CREATE TABLE IF NOT EXISTS pl_rows (
    date TEXT NOT NULL, game TEXT NOT NULL, pkey TEXT NOT NULL, tip_ts REAL, source TEXT, source_ts REAL,
    inputs_sig TEXT, staged_ts REAL, row TEXT NOT NULL,
    PRIMARY KEY (date, game, pkey));
CREATE TRIGGER IF NOT EXISTS pl_rows_closed_ins BEFORE INSERT ON pl_rows
    WHEN EXISTS (SELECT 1 FROM pl_games g WHERE g.date = NEW.date AND g.game = NEW.game AND g.closed_ts IS NOT NULL)
    BEGIN SELECT RAISE(IGNORE); END;
CREATE TRIGGER IF NOT EXISTS pl_rows_closed_upd BEFORE UPDATE ON pl_rows
    WHEN EXISTS (SELECT 1 FROM pl_games g WHERE g.date = OLD.date AND g.game = OLD.game AND g.closed_ts IS NOT NULL)
    BEGIN SELECT RAISE(ABORT, 'nba_prelock: a closed game is write-once'); END;
CREATE TRIGGER IF NOT EXISTS pl_rows_closed_del BEFORE DELETE ON pl_rows
    WHEN EXISTS (SELECT 1 FROM pl_games g WHERE g.date = OLD.date AND g.game = OLD.game AND g.closed_ts IS NOT NULL)
    BEGIN SELECT RAISE(ABORT, 'nba_prelock: a closed game is write-once'); END;
CREATE TRIGGER IF NOT EXISTS pl_games_closed_upd BEFORE UPDATE ON pl_games WHEN OLD.closed_ts IS NOT NULL
    BEGIN SELECT RAISE(ABORT, 'nba_prelock: a closed game is write-once'); END;
CREATE TRIGGER IF NOT EXISTS pl_games_closed_del BEFORE DELETE ON pl_games WHEN OLD.closed_ts IS NOT NULL
    BEGIN SELECT RAISE(ABORT, 'nba_prelock: a closed game is write-once'); END;
"""


def _connect():
    path = _db_path()
    if not path:
        return None
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = sqlite3.connect(path, timeout=5)
    con.executescript(_SCHEMA)
    return con


# ---- identity -------------------------------------------------------------------------------------------------
def _team(code):
    import nba_dfs_live as L
    return L.espn_team(code)


def _pkey(name, team):
    import nba_dfs_live as L
    return L.key_of(name or "", team or "")


def game_key(g):
    """AWAY@HOME in ESPN's codes: the same for the watch's schedule row and a DraftKings file's game."""
    return f"{_team(g.get('away'))}@{_team(g.get('home'))}"


def _tip_of(p):
    """A slate player's tip (the guards map their fixture file's 2024 tips onto the fixture night here)."""
    return p.get("start_ts")


def _date_of(tip):
    import nba_dfs_live as L
    return L.board_date(tip)


# ---- what is kept of a row ------------------------------------------------------------------------------------
def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def summary(row, cap=None):
    """The part of a projection row (nba_dfs_proj's shape) that is frozen: figures and the status as read; nothing
    that grows with the world count."""
    fp = row.get("fp") if isinstance(row.get("fp"), dict) else {}
    f = {k: _num(fp.get(k)) for k in _FP}
    if f["median"] is None:
        f["median"] = _num(fp.get("p50"))
    mn = row.get("minutes") if isinstance(row.get("minutes"), dict) else {}
    st = row.get("status")
    st = {k: st.get(k) for k in _STATUS if st.get(k) is not None} if isinstance(st, dict) else (
        {"value": str(st)} if st else None)
    if st and isinstance(st.get("source"), str):
        st["source"] = st["source"][:160]
    mc = row.get("minutes_cap") if isinstance(row.get("minutes_cap"), dict) else {}
    lim = _num(mc.get("limit")) if mc else None
    return {"name": row.get("name"), "team": row.get("team"),
            "player_id": str(row["player_id"]) if row.get("player_id") is not None else None,
            "fp": f if f["mean"] is not None else None, "minutes": {k: _num(mn.get(k)) for k in _MIN},
            "stats": {str(k)[:8]: _num(v) for k, v in list((row.get("stats") or {}).items())[:8]},
            "dd_prob": _num(row.get("dd_prob")), "td_prob": _num(row.get("td_prob")),
            "fp_per_min": _num(row.get("fp_per_min")), "starter": row.get("starter"), "status": st,
            "flags": [str(x)[:40] for x in (row.get("flags") or [])][:16],
            "minutes_cap": lim if lim is not None else _num(cap),
            "reason": (str(row["reason"])[:160] if row.get("reason") else None)}


# ---- the two files a projection is served from ------------------------------------------------------------------
def _source_path(source, date):
    import boardshare
    import nba_dfs_live as L
    # the watch's own spelling of the store's name (guard BA7 holds it to nba_dfs_proj.store_name): the background
    # owner never imports the projection engine for a file name
    return boardshare._path(L._store_name(date) if source == "store" else L.RECALC_FILE + str(date), "pkl")


def _load_source(source, date):
    """{"ts", "sig", "rows": [(row, minutes cap or None)]} from one file, or None. The file is unpickled HERE and
    let go -- never through nba_dfs_live.published or boardshare's readers, which would keep a night's worlds
    resident in the background owner."""
    with open(_source_path(source, date), "rb") as fh:
        d = pickle.load(fh)
    if not isinstance(d, dict):
        return None
    if source == "store":
        rows = [(r, None) for r in (d.get("rows") or {}).values() if isinstance(r, dict)]
        return {"ts": d.get("built_ts"), "sig": d.get("inputs_sig"), "rows": rows}
    caps = d.get("minutes_caps") if isinstance(d.get("minutes_caps"), dict) else {}
    rows = [(r, caps.get(_pkey(r.get("name"), r.get("team"))))
            for r in ((d.get("out") or {}).get("players") or []) if isinstance(r, dict)]
    return {"ts": d.get("ts"), "sig": None, "rows": rows}


# ---- STAGE and CLOSE ------------------------------------------------------------------------------------------
def stage(games, now=None, loader=None):
    """One background pass (module docstring: STAGE, CLOSE). `games`: the watch's schedule rows ({home, away,
    start_ts, date}). Returns {"staged": rows written, "closed": [(date, game)], "loaded": [(date, source)]} -- or
    {} when the module is off. Never raises (ledgered PRELOCK-stage). `loader(source, date)` is for the guards."""
    try:
        return _stage(games, time.time() if now is None else now, loader or _load_source)
    except Exception as e:
        errlog.note("PRELOCK-stage", e)
        return {"staged": 0, "closed": [], "loaded": [], "error": type(e).__name__}


def _stage(games, now, loader):
    out = {"staged": 0, "closed": [], "loaded": []}
    if not enabled():
        return {}
    todo = {}                                         # date -> {game key: (tip, tipped)}
    for g in games or []:
        tip, d = g.get("start_ts"), g.get("date")
        if not isinstance(tip, (int, float)) or not d or now < tip - LEAD_S:
            continue
        gk = game_key(g)
        if (d, gk) in _closed:
            continue
        todo.setdefault(d, {})[gk] = (tip, now >= tip)
    if not todo:
        return out                                    # no game in a window and none to close: no file, no database
    con = _connect()
    try:
        for d, gs in sorted(todo.items()):
            for gk, ct in con.execute("SELECT game, closed_ts FROM pl_games WHERE date = ?", (d,)).fetchall():
                if ct is not None and gk in gs:
                    _closed.add((d, gk))
                    gs.pop(gk)
            if not gs:
                continue
            team_game = {}
            for gk in gs:
                a, h = gk.split("@")
                team_game[a] = team_game[h] = gk
            for gk, (tip, _t) in gs.items():
                con.execute("INSERT INTO pl_games (date, game, tip_ts, first_ts) VALUES (?, ?, ?, ?) "
                            "ON CONFLICT (date, game) DO UPDATE SET tip_ts = excluded.tip_ts", (d, gk, tip, now))
            failed = False
            for source in SOURCES:
                try:
                    mtime = os.path.getmtime(_source_path(source, d))
                except OSError:
                    continue                          # no such file tonight
                hit = _seen.get((d, source))
                done = hit[1] if hit and hit[0] == mtime else set()
                want = {gk: tip for gk, (tip, _t) in gs.items() if gk not in done and mtime < tip}
                # a version of the file is unpickled once for the games it can still serve; an arrival at or after a
                # game's tip is post-lock for that game whatever time the file claims
                if want:
                    try:
                        src = loader(source, d)
                    except Exception as e:
                        errlog.note("PRELOCK-load", e, path=f"{source}:{d}")
                        failed = True
                        continue
                    out["loaded"].append((d, source))
                    ts = (src or {}).get("ts")
                    if src and isinstance(ts, (int, float)):
                        for row, cap in src["rows"]:
                            gk = team_game.get(_team(row.get("team")))
                            if gk not in want or not row.get("name") or not ts < want[gk]:
                                continue              # the source's own time must be before the tip too
                            cur = con.execute(
                                "INSERT INTO pl_rows (date, game, pkey, tip_ts, source, source_ts, inputs_sig, "
                                "staged_ts, row) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                                "ON CONFLICT (date, game, pkey) DO UPDATE SET tip_ts = excluded.tip_ts, "
                                "source = excluded.source, source_ts = excluded.source_ts, "
                                "inputs_sig = excluded.inputs_sig, staged_ts = excluded.staged_ts, row = excluded.row "
                                # an OLDER source never replaces a newer one (the store rebuilt before a recalculation)
                                "WHERE excluded.source_ts > pl_rows.source_ts",
                                (d, gk, _pkey(row.get("name"), row.get("team")), want[gk], source, ts, src.get("sig"),
                                 now, json.dumps(summary(row, cap), separators=(",", ":"))))
                            out["staged"] += max(0, cur.rowcount)
                    del src
                _seen[(d, source)] = (mtime, done | set(want))
            for gk, (tip, tipped) in gs.items():
                # closed at the first pass after the tip -- unless a file could not be read this pass, which gets
                # until CLOSE_GIVE_UP_S (a game must not stay open, and so mutable, for the night)
                if tipped and (not failed or now >= tip + CLOSE_GIVE_UP_S):
                    n = con.execute("SELECT COUNT(*) FROM pl_rows WHERE date = ? AND game = ?", (d, gk)).fetchone()[0]
                    con.execute("UPDATE pl_games SET closed_ts = ?, n_rows = ? WHERE date = ? AND game = ? "
                                "AND closed_ts IS NULL", (now, n, d, gk))
                    _closed.add((d, gk))
                    out["closed"].append((d, gk))
        con.commit()
    finally:
        con.close()
    for k in [k for k in _seen if k[0] not in todo]:
        _seen.pop(k, None)                            # bounded: only the dates in hand
    return out


# ---- reading ----------------------------------------------------------------------------------------------------
def frozen(date, pkeys=None):
    """{player key: {"row", "source", "source_ts", "inputs_sig", "staged_ts", "tip_ts", "game", "closed_ts"}} kept
    for a date (the players in `pkeys` when given). {} when the module is off or nothing was kept."""
    con = _connect()
    if con is None:
        return {}
    try:
        got = con.execute(
            "SELECT r.pkey, r.game, r.tip_ts, r.source, r.source_ts, r.inputs_sig, r.staged_ts, r.row, g.closed_ts "
            "FROM pl_rows r LEFT JOIN pl_games g ON g.date = r.date AND g.game = r.game WHERE r.date = ?",
            (date,)).fetchall()
    finally:
        con.close()
    keep = set(pkeys) if pkeys is not None else None
    out = {}
    for pk, game, tip, source, sts, sig, staged, row, closed in got:
        if keep is None or pk in keep:
            out[pk] = {"row": json.loads(row), "game": game, "tip_ts": tip, "source": source, "source_ts": sts,
                       "inputs_sig": sig, "staged_ts": staged, "closed_ts": closed}
    return out


def games(date):
    """{game key: {"tip_ts", "first_ts", "closed_ts", "n_rows"}} the stage has seen for a date ({} when off)."""
    con = _connect()
    if con is None:
        return {}
    try:
        got = con.execute("SELECT game, tip_ts, first_ts, closed_ts, n_rows FROM pl_games WHERE date = ?",
                          (date,)).fetchall()
    finally:
        con.close()
    return {g: {"tip_ts": t, "first_ts": f, "closed_ts": c, "n_rows": n} for g, t, f, c, n in got}


def served_ts(joined):
    """The served projection's own time: the recalculation's, else its store's build; None when it has neither
    (rows off the canonical record alone are made at the request, so they are never pre-lock for a started game)."""
    m = (joined or {}).get("meta") or {}
    for v in (m.get("live_recalc_ts"), (m.get("store") or {}).get("built_ts") if isinstance(m.get("store"), dict)
              else None):
        if isinstance(v, (int, float)):
            return v
    return None


# ---- SERVE ------------------------------------------------------------------------------------------------------
FLAG_STANDARD = "standard_minutes"     # a frozen STANDARD row shown in the second minutes model's table


def apply_frozen(slate, joined, now=None, clean=None, own_ts=None):
    """`joined` (nba_dfs.join_projections' shape) with every STARTED player's projection replaced by his frozen row
    (module docstring: SERVE); a copy -- the cached projection is never changed. Adds joined["prelock"]: {"frozen":
    {pid: {staged_ts, source_ts, source, tip_ts}}, "kept": [pid], "unprojected": {pid: reason}}. `clean` is
    nba_dfs._clean_proj (passed by the caller: this module must not import nba_dfs). Never raises: on a failure the
    started players are shown unprojected (fail closed) and the block says why.

    `own_ts` (the owner's second minutes model only, nba_dfs._second_minutes): the time by which `joined` was both made
    and landed. The rows kept here are the STANDARD model's, so a started player's own row stands (flag
    pre_lock_not_frozen) when his tip came after it; otherwise his frozen standard row is served, flagged
    `standard_minutes`, never a simulation that landed after his tip."""
    if not enabled() or not isinstance(joined, dict):
        return joined
    now = time.time() if now is None else now
    started = [p for p in slate.get("players") or [] if isinstance(_tip_of(p), (int, float)) and _tip_of(p) <= now]
    if not started:
        return joined
    j = dict(joined)
    players, worlds = dict(j.get("players") or {}), (dict(j["worlds"]) if isinstance(j.get("worlds"), dict) else None)
    statuses = dict(j.get("statuses") or {})
    block = {"frozen": {}, "kept": [], "unprojected": {}}
    try:
        by_date = {}
        for p in started:
            by_date.setdefault(_date_of(_tip_of(p)), []).append(p)
        got = {}
        for d, ps in by_date.items():
            fz = frozen(d, {_pkey(p["name"], p["team"]) for p in ps})
            for p in ps:
                got[p["pid"]] = fz.get(_pkey(p["name"], p["team"]))
        err = None
    except Exception as e:
        errlog.note("PRELOCK-read", e, path=str(slate.get("signature")))
        got, err = {}, f"the pre-lock store could not be read ({type(e).__name__})"
    sts = served_ts(j)
    for p in started:
        pid, tip = p["pid"], _tip_of(p)
        fz = got.get(pid)
        if own_ts is not None and own_ts < tip and pid in players:
            c = dict(players[pid])
            c["flags"] = [FLAG_KEPT] + [f for f in (c.get("flags") or []) if f not in ("after_lock", FLAG_KEPT)]
            players[pid] = c
            block["kept"].append(pid)
            continue
        if fz is not None:
            row = fz["row"]
            block["frozen"][pid] = {k: fz.get(k) for k in ("staged_ts", "source_ts", "source", "tip_ts", "closed_ts")}
            if isinstance(row.get("status"), dict):
                statuses[pid] = row["status"]
            if not row.get("fp"):
                # ruled out (or not projected) when it was frozen: no figure, whatever a later simulation gave him
                players.pop(pid, None)
                if worlds is not None:
                    worlds.pop(pid, None)
                block["unprojected"][pid] = (OUT_REASON if str((row.get("status") or {}).get("level")
                                                               or (row.get("status") or {}).get("value")).lower()
                                             == "out" else (row.get("reason") or NO_ROW_REASON))
                continue
            same = sts is not None and abs(sts - (fz.get("source_ts") or 0)) < 1e-6 and pid in players
            if same:
                c = dict(players[pid])                # the served projection IS the frozen source: figures and worlds stand
            else:
                c = clean(dict(row, salary=p.get("salary"))) if clean else dict(row)
                if worlds is not None:
                    worlds.pop(pid, None)             # the worlds on hand belong to another simulation
            c["flags"] = ([FLAG_FROZEN] + ([FLAG_STANDARD] if own_ts is not None else [])
                          + [f for f in (c.get("flags") or []) if f not in ("after_lock", FLAG_FROZEN)])
            c["frozen"] = dict(block["frozen"][pid], minutes_cap=row.get("minutes_cap"))
            players[pid] = c
        elif err is None and own_ts is None and sts is not None and sts < tip and pid in players:
            # nothing was staged (the server was down through his window) but the projection served was itself made
            # before his tip: it is a pre-lock figure, and says it was not frozen
            c = dict(players[pid])
            c["flags"] = [FLAG_KEPT] + [f for f in (c.get("flags") or []) if f != FLAG_KEPT]
            players[pid] = c
            block["kept"].append(pid)
        else:
            had = pid in players
            players.pop(pid, None)
            if worlds is not None:
                worlds.pop(pid, None)
            if had or err:
                block["unprojected"][pid] = err or NO_ROW_REASON
    j["players"], j["statuses"], j["prelock"] = players, statuses, block
    if worlds is not None:
        j["worlds"] = worlds
    if players and not j.get("available"):
        j["available"], j["why"] = True, None
    if isinstance(j.get("counts"), dict):
        n_pool = len(slate.get("players") or [])
        j["counts"] = dict(j["counts"], projected=len(players), no_projection=n_pool - len(players),
                           with_worlds=len(worlds or {}))
    return j
