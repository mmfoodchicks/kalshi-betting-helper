"""The NBA tournament test's data: before each night's lock, FREEZE what Vigil would enter -- the mean optimizer's two
lineups and nba_gpp's two -- with the pool and the projection they were built on; after the games, grade them on the
real points (research/reports/nba_gpp.md; registration research/data/nba_gpp/prereg.json). PC only.

WHY. Vigil kept no NBA pre-lock history: the night's 50,000-world store (nba_dfs_proj) is swept a day after it is
written, the pre-lock freeze (nba_prelock) keeps per-player summaries without the joint worlds, and DraftKings'
archived pools carry no injury status. No GPP objective could be backtested on strictly pre-lock data, so this
module starts the record the registered test reads, one night at a time, from 2026-12-17.

WHAT, WHEN. The PC's boards pass (pc_worker._task_boards, every 5 minutes) calls tick(). In the window from
WINDOW_FROM_S to WINDOW_TO_S before the night's main classic slate locks (its first tip, read off the pool's own
start times), once a draft group: the pool (nba_dfs.fetch_pool), the projection exactly as the builder reads it
(nba_dfs.load_projections: the store and the injury watch's recalculation), the mean arm (nba_dfs.build, objective
mean, two entries, every other setting the default -- what the owner's default two-entry build gives) and the GPP
arm (nba_gpp.gpp_portfolio). Written once to pc-simcache/nba-gpp-captures/<date>_<dg>.json; a capture taken at or
after the lock is never written. The main slate is the classic draft group with the most games starting in the
window (ties: the earlier).

GRADING (grade_due, the same pass): a capture whose games are over is graded once off ESPN's box (the Pick 6
grader's own fetch, pick6_ledger._fetch_box): every pool player's real DraftKings points (dk_score; a player in no
box of the slate's games scored 0), the best lineup DraftKings allowed on them (nba_gpp.real_optimum) and each arm's
two lineups. Players matched by name (pick6_ledger._norm); the unmatched are listed, never guessed.

Both the capture and its grade are posted to the server (/api/pc/nba/gpp_capture, the PC's token door) and pulled
by the error-log workflow (errors/nba-gpp-captures-latest.json). Nothing here names an entrant.
"""
import json
import os
import time

import errlog

VERSION = 1
WINDOW_FROM_S = 25 * 60        # the earliest a capture is taken before the lock
WINDOW_TO_S = 4 * 60           # the latest (a pass that starts later waits for tomorrow)
MIN_WORLDS = 6000              # nba_gpp's 2,000 + 4,000 worlds
CLASSIC_TYPE = 70              # DraftKings' NBA classic contest type (nba_dfs.GAME_TYPES)
KEEP_FILES = 400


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


def _et_date(ts):
    import datetime
    from zoneinfo import ZoneInfo
    return datetime.datetime.fromtimestamp(ts, ZoneInfo("America/New_York")).date().isoformat()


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
    rec["pool"] = [{"pid": p["pid"], "id": p["id"], "name": p["name"], "team": p["team"], "game": p["game"],
                    "salary": p["salary"], "slots": sorted(p["slots"]),
                    "mean": (proj.get(p["pid"]) or {}).get("fp", {}).get("mean"),
                    "p90": (proj.get(p["pid"]) or {}).get("fp", {}).get("p90")}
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
        arms["gpp"] = gpp(slate, pj, now=now)
    except GP.GppRefused as e:
        arms["gpp"] = {"lineups": [], "refused": str(e)}
    except Exception as e:
        errlog.note("NBAGPP-gpp", e, path=str(dg))
        arms["gpp"] = {"lineups": [], "error": f"{type(e).__name__}: {e}"[:200]}
    rec["arms"] = arms
    rec["done_ts"] = time.time()
    if rec["done_ts"] >= lock:
        rec["refused"] = "the computation finished after the lock: not a pre-lock record"
    return rec


def _points_from_box(pool, box, games_final):
    """{pid: real DraftKings points} for the pool off a parsed box ({norm name: [{stats: {"": {...}}}]}), and the
    names no box held whose game is final (0 points: he did not play) / whose name two box rows share (unmatched)."""
    import nba_dfs_proj as X
    import pick6_ledger as PL
    pts, ambiguous = {}, []
    for p in pool:
        rows = box.get(PL._norm(p["name"])) or []
        if len(rows) > 1:
            ambiguous.append(p["name"])
            continue
        if rows:
            st = (rows[0].get("stats") or {}).get("") or {}
            pts[p["pid"]] = round(X.dk_score({k: float(st.get(k) or 0) for k in X.STATS}), 2)
        elif p["game"] in games_final:
            pts[p["pid"]] = 0.0
    return pts, ambiguous


def grade(rec, box, games_final=None):
    """The record's grade off a parsed box (module docstring). Mutates nothing; returns the grade dict."""
    import nba_dfs as ND
    import nba_gpp as GP
    games_final = set(rec.get("games") or []) if games_final is None else set(games_final)
    pts, ambiguous = _points_from_box(rec.get("pool") or [], box, games_final)
    slate = {"mode": "classic", "slots": list(ND.CLASSIC_SLOTS),
             "players": [{"pid": p["pid"], "slots": frozenset(p["slots"]), "salary": p["salary"], "team": p["team"],
                          "game": p["game"], "start_ts": None} for p in rec.get("pool") or []]}
    opt = GP.real_optimum(slate, pts)
    out = {"graded_ts": time.time(), "source": "ESPN box (pick6_ledger._fetch_box)", "matched": len(pts),
           "pool": len(rec.get("pool") or []), "ambiguous": ambiguous, "real_optimum": opt, "arms": {}}
    for arm, a in (rec.get("arms") or {}).items():
        reals = [GP.lineup_real(lu, pts) for lu in a.get("lineups") or []]
        best = max((x for x in reals if x is not None), default=None)
        out["arms"][arm] = {"points": reals, "best": best,
                            "share_of_optimum": (round(best / opt["points"], 4) if best is not None and opt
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
    pc_worker._api(url, tok, "/api/pc/nba/gpp_capture", data=json.dumps(rec).encode(),
                   headers={"Content-Type": "application/json"}, timeout=60)


def grade_due(url=None, tok=None, now=None, fetch_box=None):
    """Grade every local capture whose games' ET date is before today's (once), and post it."""
    import pick6_ledger as PL
    now = time.time() if now is None else now
    fetch_box = fetch_box or (lambda date: PL._fetch_box("nba", date, [40]))
    today = _et_date(now)
    for rec in captures():
        if rec.get("graded") or rec.get("refused") or rec.get("date", "9999") >= today:
            continue
        box = fetch_box(rec["date"])
        if not box or box.get("_why"):
            continue                                   # not final yet, or out of calls: the next pass tries again
        rec["graded"] = grade(rec, box)
        _write(rec)
        if url and tok:
            try:
                _post(url, tok, rec)
            except Exception as e:
                errlog.note("NBAGPP-post", e, path=f"{rec['date']}_{rec['dg']}")


def tick(url=None, tok=None, now=None, slates=None):
    """The boards pass's call: one capture when the night's main slate is inside its window, then any grading due.
    On the PC only (VIGIL_PC_WORKER); a no-op elsewhere."""
    if not os.environ.get("VIGIL_PC_WORKER"):
        return {"skipped": "not the PC"}
    import dk
    now = time.time() if now is None else now
    out = {}
    try:
        pick = pick_slate(dk.slates("nba") if slates is None else slates, now)
        if pick is not None and not os.path.exists(_path(_et_date(pick[1]), pick[0])):
            rec = capture(pick[0], now=now)
            if rec.get("refused") and not rec.get("arms"):
                out["capture"] = rec
            else:
                _write(rec)
                out["capture"] = {k: rec.get(k) for k in ("dg", "date", "refused")}
                if url and tok:
                    _post(url, tok, rec)
    except Exception as e:
        errlog.note("NBAGPP-capture", e)
        out["capture_error"] = f"{type(e).__name__}: {e}"[:200]
    try:
        grade_due(url, tok, now=now)
    except Exception as e:
        errlog.note("NBAGPP-grade", e)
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
