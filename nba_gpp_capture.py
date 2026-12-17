"""The NBA tournament test's data: before each night's lock, FREEZE what Vigil would enter -- the mean optimizer's two
lineups and nba_gpp's two -- with the pool and the projection they were built on; after the games, grade them on the
real points (research/reports/nba_gpp.md; registration research/data/nba_gpp/prereg.json). PC only.

WHY. Vigil kept no NBA pre-lock history: the night's 50,000-world store (nba_dfs_proj) is swept a day after it is
written, the pre-lock freeze (nba_prelock) keeps per-player summaries without the joint worlds, and DraftKings'
archived pools carry no injury status. No GPP objective could be backtested on strictly pre-lock data, so this
module starts the record the registered test reads, one night at a time, from 2026-12-17.

WHAT, WHEN. The PC's boards pass (pc_worker._task_nba_gpp_capture, every 5 minutes) calls tick(). In the window
from WINDOW_FROM_S to WINDOW_TO_S before the night's main classic slate locks (its first tip, read off the pool's
own start times), once a draft group:
  - the pool (nba_dfs.fetch_pool);
  - the projection exactly as the PC's builder reads it (nba_dfs.load_projections: the night's store and the
    injury watch's recalculation; NOT the tab's live overlay or the owner's confirmations, which live on the server
    -- the two arms read the same projection through the same availability gate, so the pairing is fair);
  - the MEAN arm: nba_dfs.build, objective mean, two entries, every other setting the default;
  - the GPP arm: nba_gpp.gpp_portfolio, its deadline the lock (a hard slate never holds the pass past it).
Written once to pc-simcache/nba-gpp-captures/<date>_<dg>.json only when BOTH arms hold two lineups (an empty arm --
every player held for a confirmation when the board's read is stale -- is retried at the next pass inside the
window); nothing at or after the lock; a computation that ends after it is written refused. The main slate is the
classic draft group with the most games starting in the window (ties: the earlier). The lobby is read only from
LOBBY_FROM_ET to LOBBY_TO_ET (Eastern hours), never all night.

GRADING (grade_due, at most every GRADE_EVERY_S). NO new ESPN read: the real points come from the season book the
Matchups engine's nightly job already keeps (nba_matchup_data.load_state: every finished game's box, fetched once by
that job). A record is graded only when EVERY one of its games is in the book; until GIVE_UP_S after its lock it
waits, then it is written "ungradable" with the reason. Each pool player is matched by TEAM and name (pick6_ledger's
key; a unique last name within the team when the full name differs); a player the box holds scores his DraftKings
points (0 when he did not play); a player it does not hold is UNMATCHED, never 0 -- a lineup holding one cannot be
scored and the slate leaves the test. The grade carries every matched player's points, so the read recomputes both
arms and the real optimum from the FIRST-ARRIVAL record itself.

Both the capture and its grade are posted to the server (/api/pc/nba/gpp_capture, the PC's token door; re-posted
each pass until the server has it) and pulled by the error-log workflow (errors/nba-gpp/<date>_<dg>.json). Nothing
here names an entrant.
"""
import json
import os
import time

import errlog

VERSION = 2
WINDOW_FROM_S = 25 * 60        # the earliest a capture is taken before the lock
WINDOW_TO_S = 4 * 60           # the latest (a pass that starts later waits for tomorrow)
MIN_WORLDS = 6000              # nba_gpp's 2,000 + 4,000 worlds
CLASSIC_TYPE = 70              # DraftKings' NBA classic contest type (nba_dfs.GAME_TYPES)
KEEP_FILES = 400
LOBBY_FROM_ET, LOBBY_TO_ET = 11, 23    # Eastern hours the lobby is read (NBA classic locks run noon to 10:30 PM ET)
GRADE_EVERY_S = 1800
GIVE_UP_S = 72 * 3600          # the book's nightly job runs every 6 h; three days covers a missed run or two


def _dir():
    base = os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                 "pc-simcache")
    return os.path.join(base, "nba-gpp-captures")


def _path(date, dg):
    return os.path.join(_dir(), f"{date}_{int(dg)}.json")


def _write(rec):
    os.makedirs(_dir(), exist_ok=True)
    p = _path(rec["date"], rec["dg"])
    tmp = p + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(rec, fh, separators=(",", ":"))
    os.replace(tmp, p)
    return p


def _load(p):
    try:
        with open(p) as fh:
            return json.load(fh)
    except (OSError, ValueError) as e:
        errlog.note("NBAGPP-read", e, path=os.path.basename(p))
        return None


def _et(ts):
    import datetime
    from zoneinfo import ZoneInfo
    return datetime.datetime.fromtimestamp(ts, ZoneInfo("America/New_York"))


def _et_date(ts):
    return _et(ts).date().isoformat()


def pick_slate(slates, now):
    """(dg, lobby lock ts) of the night's main classic slate when its lock is inside the window, else None."""
    import nba_dfs as ND
    import nba_gpp as GP
    best = None
    for s in slates or []:
        if s.get("contest_type") != CLASSIC_TYPE or (s.get("games") or 0) < GP.MIN_GAMES:
            continue
        ts = ND._lobby_ts(s.get("starts"))
        if ts is None or not (now + WINDOW_TO_S <= ts <= now + WINDOW_FROM_S):
            continue
        key = (-(s.get("games") or 0), ts, s["draft_group_id"])
        if best is None or key < best[0]:
            best = (key, s["draft_group_id"], ts)
    return None if best is None else (best[1], best[2])


def _commit():
    try:
        import subprocess
        return subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=os.path.dirname(os.path.abspath(__file__)),
                              capture_output=True, text=True, timeout=10).stdout.strip() or None
    except (OSError, ValueError) as e:
        errlog.note("NBAGPP-commit", e)
        return None


def capture(dg, now=None, fetch=None, loader=None, builder=None, gpp=None):
    """One draft group's frozen record (module docstring), or {"refused": why, ...}. The callables are for the guards
    (stand-ins for nba_dfs.fetch_pool / load_projections / build and nba_gpp.gpp_portfolio)."""
    import nba_dfs as ND
    import nba_gpp as GP
    now = time.time() if now is None else now
    fetch = fetch or ND.fetch_pool
    loader = loader or ND.load_projections
    builder = builder or ND.build
    gpp = gpp or GP.gpp_portfolio
    got = fetch(dg)
    if not got or not got.get("csv"):
        return {"refused": "the pool could not be read", "dg": dg}
    slate = ND.parse_csv(got["csv"])
    starts = [p["start_ts"] for p in slate["players"] if p.get("start_ts")]
    if not starts:
        return {"refused": "the pool carries no start times", "dg": dg}
    lock = min(starts)
    if now >= lock:
        return {"refused": "the slate has locked: a capture is never taken after it", "dg": dg}
    pj = loader(slate)
    rec = {"version": VERSION, "gpp_version": GP.GPP_VERSION, "dg": int(dg), "date": _et_date(lock),
           "lock_ts": lock, "captured_ts": now, "commit": _commit(), "mode": slate.get("mode"),
           "games": sorted({p["game"] for p in slate["players"]}),
           "store": (pj or {}).get("store"), "n_worlds": (pj or {}).get("n_worlds")}
    if not pj or not pj.get("available"):
        rec["refused"] = (pj or {}).get("why") or "projections are unavailable"
        return rec
    if (pj.get("n_worlds") or 0) < MIN_WORLDS:
        rec["refused"] = f"the projection holds {pj.get('n_worlds')} worlds (the method needs {MIN_WORLDS})"
        return rec
    proj = pj["players"]
    worlds = pj.get("worlds") or {}
    rec["pool"] = [{"pid": p["pid"], "id": p["id"], "name": p["name"], "team": p["team"], "game": p["game"],
                    "salary": p["salary"], "slots": sorted(p["slots"]),
                    "mean": (proj.get(p["pid"]) or {}).get("fp", {}).get("mean"),
                    "p90": (proj.get(p["pid"]) or {}).get("fp", {}).get("p90"),
                    "worlds": p["pid"] in worlds}
                   for p in slate["players"] if proj.get(p["pid"])]
    arms = {}
    try:
        b = builder(slate, pj, settings={"objective": "mean", "n": 2}, now=now)
        arms["mean"] = {"lineups": [sorted(x["pid"] for x in lu["lineup"]) for lu in b.get("lineups") or []],
                        "sim_mean": [(lu.get("simulated") or {}).get("mean") for lu in b.get("lineups") or []]}
        if b.get("error"):
            arms["mean"]["error"] = str(b["error"])[:200]
    except Exception as e:
        errlog.note("NBAGPP-mean", e, path=str(dg))
        arms["mean"] = {"lineups": [], "error": f"{type(e).__name__}: {e}"[:200]}
    try:
        arms["gpp"] = gpp(slate, pj, now=now, deadline=lock)
    except GP.GppRefused as e:
        arms["gpp"] = {"lineups": [], "refused": str(e)}
    except Exception as e:
        errlog.note("NBAGPP-gpp", e, path=str(dg))
        arms["gpp"] = {"lineups": [], "error": f"{type(e).__name__}: {e}"[:200]}
    rec["arms"] = arms
    rec["done_ts"] = time.time()
    if rec["done_ts"] >= lock:
        rec["refused"] = "the computation finished after the lock: not a pre-lock record"
    elif any(len(arms[a].get("lineups") or []) < 2 for a in ("mean", "gpp")):
        rec["retry"] = "an arm holds fewer than two lineups: " + "; ".join(
            f"{a}: {arms[a].get('refused') or arms[a].get('error') or len(arms[a].get('lineups') or [])}"
            for a in ("mean", "gpp"))
    return rec


# ---- grading off the season book ---------------------------------------------------------------------------------
def _dk_pts(row, PI):
    import nba_dfs_proj as X
    line = {"pts": row[PI["pts"]], "reb": row[PI["oreb"]] + row[PI["dreb"]], "ast": row[PI["ast"]],
            "tpm": row[PI["tpm"]], "stl": row[PI["stl"]], "blk": row[PI["blk"]], "tov": row[PI["tov"]]}
    return round(X.dk_score({k: float(v or 0) for k, v in line.items()}), 2)


def _espn(code):
    import nba_pbp
    import nba_projection as NP
    c = str(code or "").upper()
    return nba_pbp.canon(NP._DK_TEAM.get(c, c))


def book_games(rec, games):
    """{(away, home) in ESPN codes: book game entry} for the record's games found in the book on its ET date."""
    want = {}
    for g in rec.get("games") or []:
        a, _, h = g.partition("@")
        want[(_espn(a), _espn(h))] = g
    out = {}
    for e in games.values() if isinstance(games, dict) else games:
        try:
            day = _et_date(_iso_ts(e.get("date")))
        except (TypeError, ValueError):
            continue
        key = (e.get("away"), e.get("home"))
        if day == rec["date"] and key in want:
            out[key] = e
    return want, out


def _iso_ts(s):
    import datetime
    s = str(s).replace("Z", "+00:00")
    return datetime.datetime.fromisoformat(s).timestamp()


def grade(rec, book_entries):
    """The record's grade off the book's game entries for its games (all present: grade_due checks). Returns
    {"points": {pid: pts}, "unmatched": [names], "real_optimum", "arms": {arm: {points, best, share, complete}}}."""
    import nba_dfs as ND
    import nba_gpp as GP
    import nba_matchup_data as D
    import pick6_ledger as PL
    PI = D.PI
    by_team = {}
    for e in book_entries:
        for side, team in ((0, e.get("home")), (1, e.get("away"))):
            for pid, row in (e.get("players") or {}).items():
                if row[PI["side"]] == side:
                    by_team.setdefault(team, []).append((PL._norm((e.get("names") or {}).get(pid)), row))
    pts, unmatched, how = {}, [], {"name": 0, "last_name": 0}
    pool = rec.get("pool") or []
    exact, claimed = {}, set()
    for p in pool:                       # the exact pass FIRST: a row it claims is never anyone's fallback
        hit = [(i, r) for i, (nm, r) in enumerate(by_team.get(_espn(p["team"])) or []) if nm == PL._norm(p["name"])]
        if len(hit) == 1:
            exact[p["pid"]] = hit[0]
            claimed.add((_espn(p["team"]), hit[0][0]))
    for p in pool:
        team = _espn(p["team"])
        got = exact.get(p["pid"])
        if got is not None:
            how["name"] += 1
        else:
            # Fable's review: "Keon Johnson" (absent from the box) must never take "Cam Johnson"'s line
            key = PL._norm(p["name"])
            last = key.split(" ")[-1] if key else ""
            free = [(i, r) for i, (nm, r) in enumerate(by_team.get(team) or [])
                    if (team, i) not in claimed and nm and last and nm.split(" ")[-1] == last]
            got = free[0] if len(free) == 1 else None
            if got is not None:
                how["last_name"] += 1
        if got is not None:
            row = got[1]
            pts[p["pid"]] = _dk_pts(row, PI) if row[PI["played"]] else 0.0
        else:
            unmatched.append(p["name"])
    slate = {"mode": "classic", "slots": list(ND.CLASSIC_SLOTS),
             "players": [{"pid": p["pid"], "slots": frozenset(p["slots"]), "salary": p["salary"], "team": p["team"],
                          "game": p["game"]} for p in rec.get("pool") or []]}
    opt = GP.real_optimum(slate, pts)
    out = {"graded_ts": time.time(), "source": "the season book (nba_matchup_data.load_state)",
           "points": {str(k): v for k, v in pts.items()}, "matched": len(pts), "pool": len(rec.get("pool") or []),
           "unmatched": unmatched, "how": how, "real_optimum": opt, "arms": {}}
    for arm, a in (rec.get("arms") or {}).items():
        reals = [GP.lineup_real(lu, pts) for lu in a.get("lineups") or []]
        complete = bool(reals) and all(x is not None for x in reals)
        best = max(reals) if complete else None
        out["arms"][arm] = {"points": reals, "best": best, "complete": complete,
                            "share_of_optimum": (round(best / opt["points"], 4) if complete and opt
                                                 and opt["points"] else None)}
    return out


def captures():
    """Every local capture record, oldest first."""
    d = _dir()
    if not os.path.isdir(d):
        return []
    out = []
    for f in sorted(os.listdir(d)):
        if f.endswith(".json"):
            r = _load(os.path.join(d, f))
            if r:
                out.append(r)
    return out


def _post(url, tok, rec):
    import pc_worker
    body = {k: v for k, v in rec.items() if k not in ("posted", "graded_posted")}
    pc_worker._api(url, tok, "/api/pc/nba/gpp_capture", data=json.dumps(body).encode(),
                   headers={"Content-Type": "application/json"}, timeout=60)


def _mark(name, now):
    p = os.path.join(_dir(), name)
    try:
        with open(p) as fh:
            last = float(fh.read().strip() or 0)
    except (OSError, ValueError):
        last = 0.0
    if now - last < GRADE_EVERY_S:
        return False
    os.makedirs(_dir(), exist_ok=True)
    with open(p, "w") as fh:
        fh.write(str(now))
    return True


def grade_due(now=None, state_of=None):
    """Grade every local, ungraded, unrefused capture whose games are all in the season book (module docstring).
    Returns the records it changed. `state_of(season)` is for the guards (nba_matchup_data.load_state)."""
    import nba_matchup_data as D
    now = time.time() if now is None else now
    state_of = state_of or D.load_state
    changed, states = [], {}
    for rec in captures():
        if rec.get("graded") or rec.get("refused") or rec.get("ungradable") or now < rec.get("lock_ts", now) + 3600:
            continue
        season = D.season_of(rec["date"])
        if season not in states:
            states[season] = (state_of(season) or {}).get("games") or {}
        want, have = book_games(rec, states[season])
        if len(have) < len(want):
            if now - rec["lock_ts"] > GIVE_UP_S:
                rec["ungradable"] = (f"{len(want) - len(have)} of the slate's {len(want)} games never reached the "
                                     f"book in {GIVE_UP_S // 3600} h")
                _write(rec)
                changed.append(rec)
            continue
        rec["graded"] = grade(rec, list(have.values()))
        _write(rec)
        changed.append(rec)
    return changed


def _post_pending(url, tok):
    for rec in captures():
        try:
            if not rec.get("posted"):
                _post(url, tok, rec)
                rec["posted"] = True
                if rec.get("graded") or rec.get("ungradable"):
                    rec["graded_posted"] = True
                _write(rec)
            elif (rec.get("graded") or rec.get("ungradable")) and not rec.get("graded_posted"):
                _post(url, tok, rec)
                rec["graded_posted"] = True
                _write(rec)
        except Exception as e:                      # the server away: the next pass posts again
            errlog.note("NBAGPP-post", e, path=f"{rec.get('date')}_{rec.get('dg')}")
            return


def tick(url=None, tok=None, now=None, slates=None, state_of=None):
    """The boards pass's call: one capture when the night's main slate is inside its window, the grading due, and
    every record the server has not yet received. On the PC only (VIGIL_PC_WORKER); a no-op elsewhere."""
    if not os.environ.get("VIGIL_PC_WORKER"):
        return {"skipped": "not the PC"}
    now = time.time() if now is None else now
    out = {}
    try:
        if slates is None and LOBBY_FROM_ET <= _et(now).hour <= LOBBY_TO_ET:
            import dk
            slates = dk.slates("nba")
        pick = pick_slate(slates or [], now)
        if pick is not None and not os.path.exists(_path(_et_date(pick[1]), pick[0])):
            rec = capture(pick[0], now=now)
            if rec.get("retry") or (rec.get("refused") and not rec.get("arms")):
                out["capture"] = {k: rec.get(k) for k in ("dg", "date", "refused", "retry")}
            else:
                rec["posted"] = False
                _write(rec)
                out["capture"] = {k: rec.get(k) for k in ("dg", "date", "refused")}
    except Exception as e:
        errlog.note("NBAGPP-capture", e)
        out["capture_error"] = f"{type(e).__name__}: {e}"[:200]
    try:
        if _mark(".grade_ts", now):
            for rec in grade_due(now=now, state_of=state_of):
                rec["graded_posted"] = False
                _write(rec)
    except Exception as e:
        errlog.note("NBAGPP-grade", e)
    if url and tok:
        _post_pending(url, tok)
    _prune()
    return out


def _prune():
    d = _dir()
    if not os.path.isdir(d):
        return
    fs = sorted(f for f in os.listdir(d) if f.endswith(".json"))
    for f in fs[:-KEEP_FILES] if len(fs) > KEEP_FILES else []:
        try:
            os.remove(os.path.join(d, f))
        except OSError as e:
            errlog.note("NBAGPP-prune", e, path=f)
