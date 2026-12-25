"""Vigil -- the Flask backend: every route, and the background jobs ONE worker owns.

A multi-sport betting workbench: MLB (slate, sims, combo maker, locked
presets, DFS), NFL (drive engine, parlays, DFS, season futures), NBA/NHL/CFB
season engines, golf, tennis, UFC, racing, LoL, soccer, climate/weather
markets, cross-sport Best Bets and futures -- each priced against Kalshi and
graded into its own ledger. (It started as a Kalshi crypto helper; every
crypto feature was removed on 2026-10-29; a read-only paper terminal,
crypto_terminal.py, came back on 2026-11-27 under the memory rules that
removal taught.)

Layout: request plumbing (auth, the error-ledger hooks, tiers), the background
owner (one gunicorn worker claims the recorders, the warmer and the deep
scheduler through a file lock -- _own_background_jobs), then the routes grouped
by sport. Heavy builds never run inside a request: they run as claimed jobs
(baseball.job_claim / _run_job) or land in the shared board store (boardshare),
and the client polls. /healthz and /robots.txt are the only anonymous routes.

This is a decision-support tool. The odds are model estimates, not guarantees.
"""

import os
import clock
import datetime
import hmac
import hashlib
import json
import re
import time
import threading

from flask import Flask, g, jsonify, request, render_template, Response
from werkzeug.middleware.proxy_fix import ProxyFix

import store
import baseball
import tiers
import errlog
import sport_pause

app = Flask(__name__)
# Respect the X-Forwarded-* headers from the hosting platform's reverse proxy so
# request.is_secure / scheme are correct (needed for HSTS + secure cookies).
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
# Bound request bodies BEFORE they buffer: without this Flask reads any POST
# fully into memory before a handler can size-check it. The artifact door's own
# cap is 64 MB after decompression; this is the transport-level backstop.
app.config["MAX_CONTENT_LENGTH"] = 96_000_000
# Used by Flask for signing if we add sessions later; pulled from the env in prod.
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(32)
# Changes every server start so the browser re-fetches CSS/JS after an update.
_ASSET_VERSION = str(int(time.time()))
_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def _asset_version():
    """Cache-busting token = the newest mtime of the front-end files. Changes the
    moment app.js/style.css change on disk (e.g. after `git pull`), so a plain
    page reload fetches the new UI without needing a server restart."""
    try:
        latest = max(os.path.getmtime(os.path.join(_STATIC_DIR, f))
                     for f in ("app.js", "matchups.js", "nflview.js", "nflproj.js", "dfspick.js", "pick6log.js", "pick6quick.js",
                               "moneylabel.js", "budget.js", "mlbreview.js", "style.css",
                               "sw.js"))
        return str(int(latest))
    except OSError:
        return _ASSET_VERSION
# Don't sort JSON keys: it's wasted work and crashes on any dict with mixed
# key types (e.g. integer prop lines alongside string keys).
app.json.sort_keys = False
store.init_db()


# ---- central error capture --------------------------------------------------
# The guarded failure points all note() themselves with stable IDs; these two
# hooks catch what nothing guarded. Together: nothing fails silently anymore.
@app.errorhandler(Exception)
def _unhandled(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e                          # 404s and friends are not failures
    code = f"HTTP-{request.endpoint or request.path}"
    errlog.note(code, e, path=request.path)
    # The exception text (paths, upstream URLs, internals) lives in the
    # ledger under that ID; the browser gets the ID to look it up by.
    return jsonify({"error": "Something went wrong.", "error_id": code}), 500


def _thread_hook(args):
    """Uncaught exception in ANY background thread -- the recorders, the
    warmer, the scheduler, a build worker. These died in total silence."""
    try:
        name = getattr(args.thread, "name", None) or "unnamed"
        errlog.note(f"THREAD-{name}", args.exc_value)
    except Exception as e:
        # Meta-errors can't go to the ledger (that's what just failed), but
        # they must not vanish either -- stdout reaches the platform's logs.
        print(f"[errlog] thread hook could not record: {e!r}", flush=True)
    _orig_thread_hook(args)


_orig_thread_hook = threading.excepthook
if getattr(_orig_thread_hook, "_vigil_hook", False):
    # This module was RELOADED (tests do; a future dev server might): the
    # current hook is our own previous incarnation. Chaining to it recurses
    # forever, so fall back to the interpreter's pristine hook instead.
    _orig_thread_hook = threading.__excepthook__
_thread_hook._vigil_hook = True
threading.excepthook = _thread_hook


# ---- one worker owns the background work -----------------------------------
# The server ran a SINGLE gunicorn worker specifically so the recorders would
# start once. That is what made the platform's health check fail: /healthz is a
# static 200, but a static 200 still needs a thread, and Python's GIL means any
# CPU-bound work anywhere in the process -- a DFS optimize at 2,500 restarts, a
# contest sim, a combo build -- starves every other thread in it. The probe
# times out at five seconds, the platform calls the instance dead and restarts
# it. Nothing was actually broken; the box was just busy doing what you asked.
#
# The fix is more than one worker PROCESS, so a health check lands on a worker
# that isn't holding a GIL. That reintroduces the original problem -- N workers
# would each start the recorders and each grade the prediction log -- so the
# background jobs are claimed by exactly one of them via an exclusive file lock.
# Whoever wins holds the descriptor for the life of the process; the rest serve
# requests only. If the owner dies, the kernel drops the lock and the next
# worker to boot takes it over.
_BG_LOCK_FD = None


def _own_background_jobs():
    """True in exactly one worker process. Falls back to True where flock is
    unavailable (a single-process dev run has nothing to contend with).

    VIGIL_NO_BG opts a process out entirely. The guard suite imports this app,
    and importing used to START the production loops inside the test process:
    predlog's harvester logged live Kalshi predictions into a predlog.db in
    the CHECKOUT, graded them for real, and one night the accumulated rows
    crossed a calibration earn-floor and flipped a guard's expected behaviour.
    Tests exercise functions; they must never run the plant."""
    if os.environ.get("VIGIL_NO_BG"):
        return False
    global _BG_LOCK_FD
    if _BG_LOCK_FD is not None:
        return True
    try:
        import fcntl
        path = os.path.join(os.environ.get("VIGIL_RUN_DIR") or "/tmp",
                            "vigil-background.lock")
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False              # another worker already owns them
        os.write(fd, str(os.getpid()).encode())
        _BG_LOCK_FD = fd              # held for the process lifetime, never closed
        return True
    except Exception:
        return True

# Optional: auto-pull the branch + restart when new commits land, so a push goes
# live with no manual step (set VIGIL_SELFUPDATE=1). No-ops on Render / anywhere
# without a git checkout — that path uses the platform's own autoDeploy.
# These two run at import time, which means once per WORKER -- so both are
# claimed by the background owner. A second self-updater would race the first
# into a git reset, and a second grader would double-write the prediction log.
_BG_OWNER = _own_background_jobs()

try:
    import selfupdate
    if _BG_OWNER:
        selfupdate.start()
except Exception as _e:
    errlog.note("APP-mod", _e)

# Prediction logger: capture each sim's Kalshi predictions and grade them when the
# market settles, so tennis/UFC (and more as they're wired) accrue the graded
# history the calibrator needs. Background, cheap (boards are cached).
try:
    import predlog
    if _BG_OWNER:
        predlog.start()
except Exception as _e:
    errlog.note("APP-mod-2", _e)
# The Matchups record (mx_record): harvest the published boards, grade them off
# Kalshi's settlement, and refit the shared calibration file (calibrate
# .write_params, in a niced child) when it is due. The owner only.
try:
    import mx_record
    if _BG_OWNER:
        mx_record.start()
except Exception as _e:
    errlog.note("APP-mod-mx", _e)
# The NBA DFS injury watch (nba_dfs_live): ESPN's listing every 5 minutes from 90 minutes before each tip, the
# night's projections recalculated in a niced child when it moves. The owner only; VIGIL_NBA_LIVE=off stops it.
try:
    import nba_dfs_live
    if _BG_OWNER:
        nba_dfs_live.start()
except Exception as _e:
    errlog.note("APP-mod-nbalive", _e)


@app.after_request
def _security_headers(resp):
    """Baseline hardening headers for a public deployment."""
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    # Every answer, the login challenge included, asks search engines not to index, follow or cache it. robots.txt
    # alone only asks crawlers not to FETCH; a page linked from elsewhere could still be listed by its address. Not a
    # substitute for the login (2026-12-16).
    resp.headers.setdefault("X-Robots-Tag", "noindex, nofollow, noarchive")
    # Only assert HSTS once we're actually being served over HTTPS.
    if request.is_secure:
        resp.headers.setdefault("Strict-Transport-Security",
                                "max-age=31536000; includeSubDomains")
    return resp


# ---- slow-request log ------------------------------------------------------
# When the arbiter kills a worker for outliving --timeout, NOTHING says which
# request did it: the platform reports a failed health check and the app's own
# logs are silent, so the instance looks like it crashed at random. Time every
# request, name the slow ones, and keep the worst few in memory for /api/diag/slow.
# A request nearing the worker timeout is logged as the danger it is -- that is
# the one that takes the health check down with it.
# Background combo builds, keyed by the progress token the client already mints.
# A build is minutes of simulation and a request must never be, so the two are
# decoupled: the request starts a job and returns 202, the client polls.
_combo_jobs = {}
_combo_lock = threading.Lock()

# When this worker process started. A health-check alert has two very different
# causes that look identical from outside: the instance was RESTARTED (a deploy,
# a platform move) or it was genuinely STALLED. Uptime separates them -- if the
# worker answering is only seconds old, the probe that failed was aimed at a
# process that was being replaced, and nothing was wrong with the app.
_PROC_START = time.time()

_KILL_TIMEOUT = float(os.environ.get("VIGIL_WORKER_TIMEOUT") or 120)
_SLOW_LOG_S = float(os.environ.get("VIGIL_SLOW_LOG_S") or 10)
_slow_recent = []
_slow_lock = threading.Lock()


@app.before_request
def _slow_start():
    g._t0 = time.time()


@app.after_request
def _slow_finish(resp):
    t0 = getattr(g, "_t0", None)
    if t0 is None or request.path in _PROBE_PATHS:
        return resp
    dt = time.time() - t0
    if dt >= _SLOW_LOG_S:
        risky = dt >= _KILL_TIMEOUT * 0.5
        print(f"[slow] {dt:7.1f}s  {request.method} {request.full_path}"
              + ("   <-- over half the worker timeout; this is what kills a worker "
                 "and fails the health check" if risky else ""), flush=True)
        with _slow_lock:
            _slow_recent.append({"path": request.full_path, "seconds": round(dt, 1),
                                 "at": int(time.time()), "risky": risky})
            _slow_recent.sort(key=lambda r: -r["seconds"])
            del _slow_recent[12:]
    return resp


@app.route("/api/warm")
def _api_warm():
    """Is the app ready to build instantly, or is it still simulating?

    The answer used to be invisible: you opened the app, pressed Build, and
    only then discovered the board was cold. This reports the same counts the
    warmer is working through, so the page can say so up front."""
    date = request.args.get("date") or clock.today_et().isoformat()
    season = request.args.get("season") or date[:4]
    if baseball.MLB_SIMS_PAUSED:
        # The season switch: the bar hides (ready, nothing to warm) and the
        # payload says why, with every field the other two branches carry.
        return jsonify({"ready": True, "slate_ready": True, "total": 0, "warm": 0,
                        "at": None, "phase": "paused", "always_warm": bool(_WARM_ALWAYS),
                        "stalled": False, "warm_err": None, "beat_s": None,
                        "pc": _pc_status(), "paused": True,
                        "note": baseball.MLB_SIMS_PAUSED_MSG})
    # The date being POLLED is the date being LOOKED AT -- tell the warmer, so
    # a user parked on tomorrow's slate gets tomorrow warmed, not today's.
    try:
        _note_slate_use(date, season)
    except Exception as _e:
        errlog.note("APP-api_warm", _e)
    try:
        games = baseball.analyze_slate(date, season, cached_only=True)
    except Exception:
        games = None
    slate_fresh = games is not None
    if games is None:
        # The board's 5-minute cache expiring is ROUTINE, but this endpoint
        # treated it like a cold start: the counts crashed to 0/0 mid-refresh
        # while seconds earlier they read 4/13, and the sims those counts
        # measure were still sitting on disk the whole time. The stale board
        # names the same games, and sims are keyed by game_pk -- so count from
        # it and say "refreshing", not "nothing exists".
        try:
            games, _stale_age = baseball.stale_slate(date, season,
                                                     max_age=6 * 3600)
        except Exception:
            games = None

    # What the warmer says it is doing, readable from EVERY worker. `at` only
    # counts when the warmer is on this same date; a heartbeat is only "alive"
    # while it is younger than the longest legitimately silent stretch (a board
    # build can hold the thread ~600s), and a recent error is worth showing.
    st = _warm_json_read(_WARM_STATUS)
    now = time.time()
    beat_s = round(now - st["ts"], 1) if st.get("ts") else None
    same_date = st.get("date") == date
    # `at` is only a live claim while the warmer is IN the sim phase: a worker
    # recycled mid-sim freezes the file with a matchup name inside, and showing
    # that beside a "building the board" note put two contradictory truths on
    # one bar.
    phase = st.get("phase") if same_date else None
    at = st.get("at") if (same_date and phase == "sim") else None
    err = (st.get("err")
           if st.get("err") and now - (st.get("err_ts") or 0) < 1800 else None)
    # No status file at all is normal for a young instance (the warmer's first
    # tick is a minute out) -- only call it stalled once this process is old
    # enough that a working warmer would certainly have written something.
    alive = (beat_s < 900 if beat_s is not None
             else now - _PROC_START < 900)

    if games is None:
        # Same shape as the ready branch -- a cold start must not answer with
        # fewer fields than a warm one, or the client special-cases it.
        return jsonify({"ready": False, "slate_ready": False, "total": 0,
                        "warm": 0, "at": at, "phase": phase,
                        "always_warm": bool(_WARM_ALWAYS),
                        "stalled": not alive, "warm_err": err,
                        "beat_s": beat_s, "pc": _pc_status(),
                        "note": "building today's board…"})
    # PRE-GAME games only -- the same set a Build actually simulates. Counting
    # live games here (13) while the maker's bar counted pregame ones (9) put
    # two different denominators for the same work on one screen. A game under
    # way is priced by the live-resume path, not this cache; it neither needs
    # warming nor belongs in the count.
    todo = [g for g in games
            if (g.get("live") or {}).get("state") not in ("Final", "Live")]
    warm = sum(1 for g in todo if baseball._game_sim_cached(g))
    ready = bool(todo) and warm >= len(todo)
    return jsonify({"ready": ready,
                    "slate_ready": slate_fresh, "total": len(todo), "warm": warm,
                    "at": at, "phase": phase, "pc": _pc_status(),
                    "always_warm": bool(_WARM_ALWAYS),
                    # Cold with no live warmer is the state that used to be
                    # invisible: the count sat at 0/N and nothing said why.
                    "stalled": (not ready and bool(todo) and not alive),
                    "warm_err": err, "beat_s": beat_s,
                    "note": ("ready" if ready
                             else "no games today" if not todo
                             else f"simulating {warm}/{len(todo)} games"
                             if slate_fresh
                             else "refreshing today's board…")})


@app.route("/api/progress")
def _api_progress():
    """How far a long build has actually got. The combo maker is one request, so
    the browser cannot observe it directly; the builder counts games as it
    finishes simulating each one and this reports that count."""
    tok = (request.args.get("token") or "")[:64]
    p = baseball.progress_get(tok) if tok else None
    if not p:
        return jsonify({"known": False})
    return jsonify({"known": True, "done": p["done"], "at": p.get("at", 0),
                    "total": p["total"], "cached": p["cached"], "phase": p["phase"],
                    "pass": p.get("pass", 1), "passes": p.get("passes", 1),
                    # Present only when served from the shared job file: how
                    # stale the builder's heartbeat is. The bar uses it to say
                    # "the server restarted mid-build" instead of replaying a
                    # dead build's frozen counts until the takeover revives it.
                    "beat_age_s": p.get("beat_age_s"),
                    "elapsed_s": round(time.time() - p["started"], 1)})


# A background build must be able to DIE without freezing its bar forever.
# Job files live on the persistent disk, so a build killed mid-flight (deploy
# swap, --max-requests worker recycle, OOM) left status='running' there for
# good: every poll answered 202 'building', the claim was unwinnable (O_EXCL,
# first winner forever), and the owner watched 'simulated 1/5' sit frozen for
# 20 minutes. The builder now BEATS its job file from a side thread; a poll
# that finds a running job untouched for _JOB_DEAD_S takes it over and
# rebuilds -- riding the disk-cached sims the dead build already paid for.
_JOB_DEAD_S = 90                # beat is 20s; ~4 missed beats means dead


def _run_job(ptok, core, errcode):
    """Run a build in a daemon thread under its job token, heartbeating the
    job file so a killed worker is detectable instead of eternal."""
    def _bg():
        stop = threading.Event()

        def _beat():
            while not stop.wait(20):
                baseball.job_heartbeat(ptok)
        threading.Thread(target=_beat, daemon=True).start()
        try:
            import jobs
            with jobs.timed(f"combo:{errcode}"):
                res = core()
            baseball.job_finish(ptok, "done", result=res)
        except Exception as e:
            print(f"[job] build failed ({ptok}): {e!r}", flush=True)
            errlog.note(errcode, e, path=ptok)
            baseball.job_finish(ptok, "error", error=str(e))
        finally:
            stop.set()
    threading.Thread(target=_bg, daemon=True).start()


@app.route("/api/dfs/scoring")
def _api_dfs_scoring():
    """The DraftKings scoring card for a sport, rendered from the SAME constants
    the simulator scores with -- so what the card says and what the projection
    was built from cannot disagree."""
    import dk_scoring
    sport = (request.args.get("sport") or "ufc").lower()
    return jsonify({"sport": sport, "groups": dk_scoring.card(sport)})


@app.route("/api/diag/jobs")
def _api_diag_jobs():
    """The heavy-job timeline (jobs.py): what was burning the shared core and
    when. The error-log export carries it so a health-probe restart -- which
    leaves the error ledger empty -- can be laid against the jobs in flight."""
    import jobs
    return jsonify({"now": time.time(), "jobs": jobs.recent(150)})


@app.route("/api/diag/slow")
def _api_diag_slow():
    """The slowest requests this worker has served, worst first."""
    with _slow_lock:
        rows = list(_slow_recent)
    up = time.time() - _PROC_START
    # The state of the sim cache and its disk, because "warming stuck at 0/N"
    # has looked exactly like "the data disk is full" -- sims completing and
    # landing nowhere. One screenshot of this answers which it is.
    disk = {}
    try:
        import shutil
        d = getattr(baseball, "_SIM_DISK", None)
        if d and os.path.isdir(d):
            u = shutil.disk_usage(d)
            names = os.listdir(d)
            newest = max((os.stat(os.path.join(d, n)).st_mtime
                          for n in names), default=None)
            disk = {"sim_cache_dir": d,
                    "disk_free_mb": round(u.free / 1e6, 1),
                    "disk_total_mb": round(u.total / 1e6, 1),
                    "sim_files": len(names),
                    "newest_sim_age_s": (round(time.time() - newest, 1)
                                         if newest else None)}
        elif d:
            disk = {"sim_cache_dir": d, "note": "not created yet"}
    except Exception as e:
        disk = {"error": f"{type(e).__name__}: {e}"}
    return jsonify({"worker_timeout_s": _KILL_TIMEOUT, "logged_over_s": _SLOW_LOG_S,
                    "pid": os.getpid(), "owns_background": bool(_BG_OWNER),
                    # The top of the error ledger, so this one screenshot also
                    # answers "did anything actually break".
                    "errors_24h": errlog.summary(hours=24)[:8],
                    "warm_status": _warm_json_read(_WARM_STATUS),
                    "sim_disk": disk,
                    "sim_disk_err": getattr(baseball, "sim_disk_health",
                                            lambda: None)(),
                    "uptime_s": round(up, 1),
                    "uptime_human": (f"{up/3600:.1f}h" if up >= 3600
                                     else f"{up/60:.1f}m" if up >= 60 else f"{up:.0f}s"),
                    # The question every health-check alert raises. A worker only
                    # minutes old means the probe hit an instance being replaced
                    # (a deploy), not an app that hung.
                    "recently_restarted": up < 300,
                    "slowest": rows})


# ---- Fanfare: the owner's teams' latest finals ------------------------------
@app.route("/api/fanfare")
def api_fanfare():
    """The freshest FINAL result for the owner's teams (Angels + Steelers),
    so the app can throw a few seconds of emojis on the first open after a
    game ends. Only finals from the last ~36h count -- an old result must
    never trigger. The client remembers which game ids it has already
    celebrated (localStorage), so each final fires exactly once per device."""
    def build():
        out = {}
        try:
            today = clock.today_et()
            d = baseball._get(
                f"{baseball.STATS_BASE}/schedule?sportId=1&teamId=108"
                f"&startDate={(today - datetime.timedelta(days=1)).isoformat()}"
                f"&endDate={today.isoformat()}")
            fin = [g for day in d.get("dates", []) for g in day.get("games", [])
                   if g.get("status", {}).get("abstractGameState") == "Final"]
            if fin:
                g = fin[-1]
                home, away = g["teams"]["home"], g["teams"]["away"]
                us, them = (home, away) if home["team"]["id"] == 108 else (away, home)
                if us.get("isWinner") is not None:
                    out["angels"] = {
                        "id": g["gamePk"], "won": bool(us.get("isWinner")),
                        "score": f'{us.get("score")}-{them.get("score")}',
                        "opp": them["team"].get("name"),
                        "label": "ANGELS"}
        except Exception as e:
            errlog.note("FAN-laa", e)
        try:
            import racing
            sb = racing._get_json(
                "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
                timeout=12)
            for ev in sb.get("events") or []:
                comp = (ev.get("competitions") or [{}])[0]
                if (comp.get("status") or {}).get("type", {}).get("state") != "post":
                    continue
                try:
                    age = time.time() - datetime.datetime.fromisoformat(
                        ev["date"].replace("Z", "+00:00")).timestamp()
                except (KeyError, ValueError):
                    age = 0
                if age > 36 * 3600:
                    continue
                cs = comp.get("competitors") or []
                pit = next((c for c in cs
                            if (c.get("team") or {}).get("abbreviation") == "PIT"), None)
                if not pit:
                    continue
                them = next((c for c in cs if c is not pit), {})
                out["steelers"] = {
                    "id": ev.get("id"), "won": bool(pit.get("winner")),
                    "score": f'{pit.get("score")}-{them.get("score")}',
                    "opp": (them.get("team") or {}).get("displayName"),
                    "label": "STEELERS"}
                break
        except Exception as e:
            errlog.note("FAN-pit", e)
        return out
    import racing
    return jsonify(racing._cached(("fanfare",), 300, build) or {})


# ---- PC compute worker: adopt externally-computed sims ----------------------
# The user's desktop runs pc_worker.py on a loop: it simulates the slate with
# the SAME baseball._game_sim the warm loop uses (~32s a game there vs 200s+
# on this shared CPU) and uploads each finished pickle here. Everything
# downstream -- the combo maker, the warm loop, the boards -- adopts whatever
# is freshest on the sim disk, so the PC can only ever make things faster; if
# it is off or stale, this server computes for itself exactly as before.
# The PC's last check-in, on the SHARED disk so every worker (and the next
# deploy) reads one truth. The server cannot reach out to the PC -- the PC
# only ever calls in -- so "is the PC up" is by definition "how recently did
# it call", and this file is that fact.
_PC_STATUS_PATH = os.path.join(os.environ.get("VIGIL_SIM_CACHE_DIR")
                               or os.environ.get("DEEP_CACHE_DIR") or "/tmp",
                               "pc-status.json")
_pc_seen_last = [0.0]           # per-worker write throttle; mtime is the truth


def _pc_note_seen(commit, task=None, pull=None, disk=None, fails=None, email=None):
    """Stamp the PC's check-in. `task` (what the worker is building) and
    `pull` (the loop's last pull error) come only on the loop's ping; None
    keeps what the file has, so a worker upload between pings cannot wipe
    them, and an empty string from the ping clears them. `disk` and `fails`
    (2026-12-17, handoff 10.3) ride the ping too, as pc_loop._diag_headers
    writes them, and are parsed by boardshare.pc_diag (a malformed one is
    dropped, never stored as text). `email` (2026-12-23) is notify.state's one
    word, whether an email from the PC would arrive; any other is dropped."""
    if (time.time() - _pc_seen_last[0] < 30 and task is None and pull is None
            and disk is None and fails is None and email is None):
        return
    try:
        import tempfile
        d = os.path.dirname(_PC_STATUS_PATH)
        os.makedirs(d, exist_ok=True)
        prev = {}
        try:
            with open(_PC_STATUS_PATH) as fh:
                prev = json.load(fh) or {}
        except (OSError, ValueError):
            prev = {}
        rec = {"ts": time.time(), "commit": (commit or "")[:40],
               "task": prev.get("task") if task is None else (task or None),
               "pull": prev.get("pull") if pull is None else (pull or None)}
        import boardshare
        rec["email"] = email if email in boardshare.PC_EMAIL else prev.get("email")
        rec["swap_ts"] = rec["ts"] if email in boardshare.PC_EMAIL else prev.get("swap_ts")
        dg = boardshare.pc_diag(disk, fails)
        for k in ("disk", "fails"):
            rec[k] = dg[k] if k in dg else prev.get(k)
        if "disk" in dg or "fails" in dg:
            rec["diag_ts"] = rec["ts"]
        else:
            rec["diag_ts"] = prev.get("diag_ts")
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w") as fh:
            json.dump(rec, fh)
        os.replace(tmp, _PC_STATUS_PATH)
        _pc_seen_last[0] = time.time()
    except Exception as e:
        errlog.note("APP-pc-seen", e)


def _pc_status():
    """green / yellow / red for the header light. 'on' needs a heartbeat in
    the last 5 minutes (pc_loop pings every 60s -- five misses is a verdict,
    one slow deep-sim cycle is not); 'behind' means alive but running older
    code than this server -- finishing the build it is on before it updates
    (`task`), or unable to pull (`pull_error`); 'off' is everything else."""
    import boardshare
    # One reader (the preset builder asks too); the path stays this module's
    # so the note-seen writer and the reader can never disagree.
    return boardshare.pc_status(_PC_STATUS_PATH)


def _pc_auth_ok():
    """The upload door REQUIRES the shared secret even when the app has no
    password set -- writes must never be open."""
    tok = request.headers.get("X-Sim-Token") or ""
    ok = bool(_SIM_TOKEN and tok and _same_secret(tok, _SIM_TOKEN))
    if ok:
        # Every authenticated PC call refreshes the light; only the PC's
        # endpoints use this door, so a workflow can never impersonate it.
        _pc_note_seen(request.headers.get("X-PC-Commit"),
                      request.headers.get("X-PC-Task"), request.headers.get("X-PC-Pull"),
                      request.headers.get("X-PC-Disk"), request.headers.get("X-PC-Fails"),
                      request.headers.get("X-PC-Email"))
    return ok


@app.route("/api/pc/ping")
def api_pc_ping():
    """pc_loop's 60-second heartbeat. The worker's uploads also count (they
    ride the same door), but a long deep-sim cycle can go quiet for an hour
    -- the loop's ping is what keeps the light honest in between."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    return jsonify({"ok": True,
                    "commit": os.environ.get("RENDER_GIT_COMMIT", "")[:12]})


@app.route("/api/art/have")
def api_art_have():
    """{name: age_s} for one artifact store (gamesim | boards | deep), plus the
    contract schema — the PC worker's inventory question, generalized."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import artifacts
    kind = request.args.get("kind") or ""
    if artifacts.dir_for(kind) is None:
        return jsonify({"error": "bad kind"}), 400
    out = {"have": artifacts.ages(kind), "schema": artifacts.SCHEMA}
    if kind == "deep":
        # {key: epoch} of runs this server has handed to the PC; a request
        # newer than the PC's copy of the server's file is "due now".
        import deep_cache
        out["requested"] = deep_cache.pc_requests()
    return jsonify(out)


@app.route("/api/art/upload", methods=["POST"])
def api_art_upload():
    """Adopt one externally-computed artifact into any of the three stores.
    Same trust model and gates as the game-sim door (see api_sim_upload):
    token required even with no app password, schema-versioned so a stale
    checkout is ignored, flat sanitized filenames only, size-capped."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import artifacts
    kind = request.args.get("kind") or ""
    name = request.args.get("name") or ""
    try:
        schema = int(request.args.get("schema") or 0)
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    if schema != artifacts.SCHEMA:
        errlog.note("PCUP-art-schema",
                    msg=f"{kind}/{name}: schema {schema} vs {artifacts.SCHEMA}")
        return jsonify({"error": "schema mismatch", "adopted": False,
                        "want": artifacts.SCHEMA}), 409
    if artifacts.dir_for(kind) is None or not artifacts.valid_name(name):
        return jsonify({"error": "bad kind/name"}), 400
    data = request.get_data(cache=False)
    if request.headers.get("Content-Encoding") == "gzip":
        import gzip as _gz
        try:
            data = _gz.decompress(data)
        except OSError:
            return jsonify({"error": "bad gzip"}), 400
    if not data or len(data) > 64_000_000:
        return jsonify({"error": "bad size"}), 400
    try:
        artifacts.write_raw(kind, name, data)
    except Exception as e:
        errlog.note("PCUP-art-write", e)
        return jsonify({"error": f"write failed: {type(e).__name__}",
                        "adopted": False}), 500
    if kind == "boards":
        # The learning record's evidence that a tournament board was on the SERVER before lock: the server's own
        # time these exact bytes first arrived (its built_ts is the PC's clock; dfs_learn.server_seen).
        try:
            import dfs_learn
            dfs_learn.note_arrival(name, data)
        except Exception as e:
            errlog.note("LEARN-arrival", e, path=name)
        # A board keeps the age it had on the PC (X-Art-Age), not the upload's
        # moment: boardshare's PC grace serves a copy by its age, and an upload
        # stamped "now" made a PC board up to a cycle old -- or a placeholder the
        # PC published backdated to expire in minutes -- read as brand new.
        try:
            a = float(request.headers.get("X-Art-Age") or 0)
        except ValueError:
            a = 0.0
        if a > 0:
            a = min(a, 8 * 86400.0)
            t = time.time() - a
            try:
                os.utime(os.path.join(artifacts.dir_for(kind), name), (t, t))
            except OSError as e:
                errlog.note("PCUP-art-age", e)
    return jsonify({"ok": True, "adopted": True, "kind": kind, "name": name,
                    "bytes": len(data)})


@app.route("/api/sim/have")
def api_sim_have():
    """{pk: age_s} of fresh sims on this server, plus the schema and commit it
    expects -- the PC worker's 'what do you still need' question."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    # The date the warmer is currently on (it follows whatever slate a user
    # is viewing), so the PC can sim THAT day too instead of idling on a
    # today whose games have all gone live.
    return jsonify({"have": baseball.sim_disk_ages(),
                    "schema": baseball.GAME_SIM_SCHEMA,
                    "warm_date": (_warm_json_read(_WARM_STATUS) or {}).get("date"),
                    "commit": os.environ.get("RENDER_GIT_COMMIT", "")[:12]})


@app.route("/api/sim/upload", methods=["POST"])
def api_sim_upload():
    """Adopt one game sim computed on the PC. Gated three ways: the shared
    token, the schema version (a stale checkout gets rejected, never adopted),
    and a numeric game_pk (no path games). The body is the pickled sim, gzip
    optional. NOTE the trust model, stated plainly: a pickle is code-execution-
    equivalent when loaded, so this door is only as safe as SIM_TOKEN -- which
    is the app owner's own secret on the app owner's own machine, the same
    trust as the server trusting its own disk. Single-user by design."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    try:
        schema = int(request.args.get("schema") or 0)
        pk = int(request.args.get("pk") or 0)
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    if schema != baseball.GAME_SIM_SCHEMA:
        errlog.note("PCUP-schema", msg=f"pk={pk}: schema {schema} vs "
                                       f"{baseball.GAME_SIM_SCHEMA} - PC checkout stale?")
        return jsonify({"error": "schema mismatch", "adopted": False,
                        "want": baseball.GAME_SIM_SCHEMA}), 409
    if pk <= 0:
        return jsonify({"error": "bad pk"}), 400
    data = request.get_data(cache=False)
    if request.headers.get("Content-Encoding") == "gzip":
        import gzip as _gz
        try:
            data = _gz.decompress(data)
        except OSError:
            return jsonify({"error": "bad gzip"}), 400
    if not data or len(data) > 16_000_000:
        return jsonify({"error": "bad size"}), 400
    try:
        baseball.sim_disk_write_raw(pk, data)
    except Exception as e:
        errlog.note("PCUP-write", e)
        return jsonify({"error": f"write failed: {type(e).__name__}", "adopted": False}), 500
    return jsonify({"ok": True, "adopted": True, "pk": pk,
                    "bytes": len(data)})


def _cgroup_mem():
    """(used_bytes, limit_bytes) from the container's cgroup, (None, None)
    where unavailable. v2 first, v1 fallback; a v1 'unlimited' sentinel
    (huge number) reads as no limit."""
    def _read(path):
        with open(path) as f:
            return f.read().strip()
    used = limit = None
    for u_path, l_path in (("/sys/fs/cgroup/memory.current",
                            "/sys/fs/cgroup/memory.max"),
                           ("/sys/fs/cgroup/memory/memory.usage_in_bytes",
                            "/sys/fs/cgroup/memory/memory.limit_in_bytes")):
        try:
            used = int(_read(u_path))
            raw = _read(l_path)
            limit = None if raw == "max" else int(raw)
            if limit is not None and limit > 1 << 48:
                limit = None                     # v1 "unlimited" sentinel
            break
        except (OSError, ValueError):
            used = limit = None
    return used, limit


def _cgroup_cpu_raw():
    """The container's CPU quota as the kernel states it ("max 100000" is
    unlimited; "50000 100000" is half a core), or None where unavailable."""
    for pth in ("/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/cpu/cpu.cfs_quota_us"):
        try:
            with open(pth) as f:
                return f.read().strip()
        except OSError:
            continue
    return None


def _proc_tree_mb(top=None):
    """Per-process RSS for EVERYTHING in this container, fattest first --
    workers, sim children, the slate builder. An instance-level 'exceeded
    memory' kill is about their SUM, which no single worker's own RSS can
    answer."""
    procs = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            rss = 0
            with open(f"/proc/{pid}/status") as f:
                for ln in f:
                    if ln.startswith("VmRSS"):
                        rss = int(ln.split()[1])
                        break
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            procs.append({"pid": int(pid), "rss_mb": round(rss / 1024, 1),
                          "cmd": cmd[:120] or "?"})
        except OSError:
            continue                     # raced a process that just exited
    procs.sort(key=lambda p: p["rss_mb"], reverse=True)
    return procs[:top] if top else procs


@app.route("/api/diag/mem")
def _api_diag_mem():
    """The INSTANCE's memory picture: every process's RSS plus the cgroup
    total against its limit, and the entry count of each in-process cache big
    enough to matter (those are per-worker -- refresh a few times, gunicorn
    rotates workers across requests). Built after an instance-level 'exceeded
    memory' kill: the first question is which process and which cache."""
    caches = {"baseball": len(getattr(baseball, "_cache", {}) or {})}
    import importlib
    for mod, attr, label in (("racing", "_form_cache", "racing_form"),
                             ("savant", "_cache", "savant"),
                             ("value", "_cache", "value"),
                             ("weather", "_cache", "weather"),
                             ("kalshi", "_move_cache", "kalshi_moves")):
        try:
            caches[label] = len(getattr(importlib.import_module(mod), attr))
        except Exception as e:
            caches[label] = f"err {type(e).__name__}"
    try:
        procs = _proc_tree_mb(top=12)
    except Exception as e:
        procs = f"err {type(e).__name__}"      # diag must still answer
    used, limit = (None, None)
    try:
        used, limit = _cgroup_mem()
    except Exception as _e:
        errlog.note("APP-diag-cgroup", _e)
    # What a deep run on this host would fork. The pool is sized from the
    # cgroup CPU quota, which this snapshot is the only way to read from
    # outside; a host that exposes no quota sizes the pool from the HOST's
    # core count, which is the kill mechanism the cap in _deep_workers bounds.
    try:
        import deep_season
        sizing = {"deep_workers": _deep_workers(),
                  "auto_workers": deep_season.default_workers(),
                  "host_cpus": os.cpu_count(),
                  "cgroup_cpu": _cgroup_cpu_raw()}
    except Exception as _e:
        sizing = {"err": f"{type(_e).__name__}: {_e}"[:120]}
    return jsonify({"pid": os.getpid(),
                    "uptime_s": round(time.time() - _PROC_START, 1),
                    "cgroup_used_mb": round(used / 1048576, 1) if used else None,
                    "cgroup_limit_mb": round(limit / 1048576, 1) if limit else None,
                    "procs": procs,
                    "sim_sizing": sizing,
                    # Whether the PC was delivering sims at the time: a build
                    # that had to simulate games itself is the whole story of
                    # the 2026-09-05 11:26 ET restart.
                    "pc_state": _pc_status().get("state"),
                    "cache_entries": caches})


# The watchdog turns the NEXT kill from guesswork into data: sampled minutes
# before a death, the ledger (on the persistent disk) holds which processes
# were fat. Render's own email says only "exceeded memory".
_MEM_WARN_FRAC = float(os.environ.get("VIGIL_MEM_WARN_FRAC") or 0.80)
# Two cgroup reads a sample; the 2026-09-05 08:56 ET death happened between
# two 60-second samples and left nothing, so the window is now 20s.
_MEM_WATCH_S = 20


def _start_mem_watchdog():
    def _loop():
        last = 0.0
        while True:
            time.sleep(_MEM_WATCH_S)
            try:
                used, limit = _cgroup_mem()
                if not used or not limit or used / limit < _MEM_WARN_FRAC:
                    continue
                if time.time() - last < 600:
                    continue                   # one note per surge, not sixty
                last = time.time()
                top = "; ".join(f"{p['rss_mb']}MB pid{p['pid']} {p['cmd'][:48]}"
                                for p in _proc_tree_mb(top=6))
                errlog.note("MEM-high",
                            msg=f"{used >> 20}/{limit >> 20}MB: {top}")
            except Exception as _e:
                errlog.note("APP-memwatch", _e)
    threading.Thread(target=_loop, daemon=True).start()


# The instance watchdog names the fat PROCESS; it cannot say what that process
# was doing. Every worker now watches its own size and, past _WORKER_WARN_MB,
# ledgers what it holds at that moment: the requests in flight (path, seconds)
# and every thread's innermost frames. The Sep-Oct 2026 worker peaks (1.0 to
# 1.77 GB) took a day of reconstruction from the job timeline and a synthetic
# replay to pin on one route (/api/recorder/backtest, every app open); the next
# one is a single ledger row. Workers sit at 65-360 MB in the 6-hourly snapshots.
#
# It reads the PEAK since its last look (VmHWM, reset each look through
# /proc/self/clear_refs), not the size at that instant: the backtest's 1.5 GB
# lasted ~18 s and was handed back before the request ended (both reviews
# measured RSS back near 30-50 MB after the call), so a 20-second sampler of
# VmRSS could miss it whole. And it names the requests that FINISHED in the
# window as well as those still in flight -- the culprit is usually gone by
# the time the alarm reads.
_WORKER_WARN_MB = float(os.environ.get("VIGIL_WORKER_WARN_MB") or 600)
_inflight_req = {}             # thread ident -> (path, start), this worker's requests now
_recent_req = []               # (path, start, end) of the last _RECENT_KEEP finished requests
_RECENT_KEEP = 40
_worker_watch_on = [False]
_hwm_reset_ok = [True]         # False once clear_refs is refused: fall back to VmRSS


@app.before_request
def _inflight_start():
    _inflight_req[threading.get_ident()] = (request.path, time.time())


@app.teardown_request
def _inflight_end(_exc=None):
    got = _inflight_req.pop(threading.get_ident(), None)
    if got:
        _recent_req.append((got[0], got[1], time.time()))
        del _recent_req[:-_RECENT_KEEP]


def _self_mem_mb():
    """(rss, peak) of this process in MB; the peak is VmHWM, since the last reset."""
    rss = peak = 0.0
    with open("/proc/self/status") as f:
        for ln in f:
            if ln.startswith("VmRSS"):
                rss = int(ln.split()[1]) / 1024
            elif ln.startswith("VmHWM"):
                peak = int(ln.split()[1]) / 1024
    return rss, max(rss, peak)


def _reset_peak():
    """Start a fresh peak window (VmHWM := current RSS). Refused -> peak tracking off."""
    try:
        with open("/proc/self/clear_refs", "w") as fh:
            fh.write("5")
    except OSError:
        _hwm_reset_ok[0] = False


def _thread_tops(depth=3):
    """One line a thread: its name and innermost `depth` frames, innermost first."""
    import sys
    import traceback
    names = {t.ident: t.name for t in threading.enumerate()}
    out = []
    for ident, frame in sys._current_frames().items():
        fs = traceback.extract_stack(frame)[-depth:]
        out.append(f"[{names.get(ident, ident)}] " + " < ".join(
            f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in reversed(fs)))
    return out


def _worker_mem_line(mb, now=None, rss=None, since=None):
    """(msg, detail) of a MEM-worker note: the peak (and the size now), pid,
    uptime, the requests in flight and the ones that finished since `since` in
    the message; every thread's frames in the detail."""
    now = time.time() if now is None else now
    reqs = "; ".join(f"{p} {now - t0:.0f}s" for p, t0 in list(_inflight_req.values())[:8]) or "none"
    since = now - _MEM_WATCH_S - 5 if since is None else since
    done = "; ".join(f"{p} {t1 - t0:.0f}s" for p, t0, t1 in list(_recent_req)[::-1] if t1 >= since)[:300] or "none"
    msg = (f"{mb:.0f}MB peak{'' if rss is None else f' ({rss:.0f}MB now)'} pid{os.getpid()} "
           f"up {now - _PROC_START:.0f}s owner={int(bool(_BG_OWNER))}; in flight: {reqs}; finished: {done}")
    return msg, "\n".join(_thread_tops())


def _start_worker_watch():
    """This worker's RSS every _MEM_WATCH_S; one MEM-worker note per surge past
    _WORKER_WARN_MB. Never in a VIGIL_NO_BG process (the tests)."""
    if _worker_watch_on[0] or os.environ.get("VIGIL_NO_BG"):
        return
    _worker_watch_on[0] = True

    def _loop():
        last = 0.0
        _reset_peak()
        while True:
            t_window = time.time()
            time.sleep(_MEM_WATCH_S)
            try:
                rss, peak = _self_mem_mb()
                mb = peak if _hwm_reset_ok[0] else rss
                if _hwm_reset_ok[0]:
                    _reset_peak()
                if mb < _WORKER_WARN_MB or time.time() - last < 600:
                    continue
                last = time.time()
                msg, detail = _worker_mem_line(mb, rss=rss, since=t_window)
                errlog.note("MEM-worker", msg=msg, detail=detail)
            except Exception as _e:
                errlog.note("APP-workerwatch", _e)
    threading.Thread(target=_loop, daemon=True, name="worker-mem-watch").start()


@app.route("/api/errors")
def _api_errors():
    """The error ledger, readable from the phone: per-code rollup plus the
    newest raw entries. ?hours=24 ?code=SLATE-build ?limit=50 filter it."""
    hours = request.args.get("hours", type=float) or 24
    return jsonify({"summary": errlog.summary(hours=hours),
                    "recent": errlog.recent(
                        limit=request.args.get("limit", type=int) or 50,
                        code=request.args.get("code"), hours=hours)})


@app.route("/api/errors/export")
def _api_errors_export():
    """The whole recent ledger as JSON, for the scheduled GitHub Action to
    commit under errors/ on the sim-history branch. Same PULL direction as the
    history snapshot: the app holds no GitHub credentials."""
    try:
        return jsonify(errlog.export_bundle(days=7))
    except Exception as e:
        return jsonify({"error": f"export failed: {e}"}), 502


# Browser-side errors were completely invisible: a JS exception broke a page
# feature and the server never heard about it. The front end reports its own
# uncaught errors here (rate-limited client-side, deduped server-side).
_CLIENT_ERR_MAX = 2000


@app.route("/api/errors/client", methods=["POST"])
def _api_errors_client():
    try:
        d = request.get_json(silent=True) or {}
        code = str(d.get("code") or "JS-error")[:40]
        if not code.startswith("JS-"):
            code = "JS-" + code
        msg = str(d.get("msg") or "")[:_CLIENT_ERR_MAX]
        src = str(d.get("src") or "")[:300]
        errlog.note(code, msg=f"{msg} @ {src}" if src else msg,
                    path=str(d.get("page") or "")[:200])
    except Exception as e:
        errlog.note("APP-client-err-intake", e)
    return jsonify({"ok": True})


@app.route("/healthz")
def _healthz():
    return Response("ok", mimetype="text/plain")


# The engine and contract versions the running code carries, read from each module's SOURCE (a constant's literal
# right side) so this route imports nothing heavy: the owner's handoff (2026-12-16, 10.6) asks the site to say which
# code is actually running on Render and on the PC -- a push is not proof that either runs it.
_ENGINE_CONSTS = (("nba_dfs_proj.py", "VERSION", "NBA DFS projections"),
                  ("nba_projection.py", "CONTRACT", "NBA projection contract"),
                  ("nfl_deep_sim.py", "ENGINE_VERSION", "NFL deep engine"),
                  ("nfl_dfs_engine.py", "SIM_MODEL_VERSION", "NFL DFS worlds"),
                  ("dfs_tourney.py", "ENGINE", "classic tournament board"),
                  ("dfs_tourney.py", "SD_ENGINE", "showdown tournament board"),
                  ("artifacts.py", "SCHEMA", "artifact schema (server and PC must agree)"))
_engine_cache = {}


def _engine_versions():
    import ast
    out = []
    for fname, name, label in _ENGINE_CONSTS:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), fname)
        try:
            mt = os.path.getmtime(path)
        except OSError:
            out.append({"name": f"{fname[:-3]}.{name}", "label": label, "value": None})
            continue
        hit = _engine_cache.get((path, name))
        if hit is None or hit[0] != mt:
            val = None
            try:
                with open(path, encoding="utf-8") as fh:
                    for line in fh:
                        m = re.match(rf"{name}\s*=\s*([^#\n]+?)\s*(#.*)?$", line)
                        if m:
                            try:
                                val = ast.literal_eval(m.group(1))
                            except (ValueError, SyntaxError):
                                val = m.group(1)
                            break
            except OSError as e:
                errlog.note("VERSION-read", e, path=fname)
            hit = (mt, val)
            _engine_cache[(path, name)] = hit
        out.append({"name": f"{fname[:-3]}.{name}", "label": label, "value": hit[1]})
    return out


@app.route("/api/version/full")
def _api_version_full():
    """Which code is running: this server's commit (Render's RENDER_GIT_COMMIT) and when its front-end files were
    written (the build token, an epoch), the PC worker's commit from its last heartbeat and whether the two agree,
    and the engine versions this server's code carries. Read once a page load (the footer), never polled."""
    v = _asset_version()
    st = _pc_status()
    srv = os.environ.get("RENDER_GIT_COMMIT", "")[:12] or None
    pc = st.get("commit")
    return jsonify({"v": v, "build_ts": int(v) if str(v).isdigit() else None, "server_commit": srv,
                    "process_started_ts": round(_PROC_START), "pc": {k: st.get(k) for k in (
                        "state", "commit", "seen_s", "behind", "task", "pull_error", "disk", "failing",
                        "diag_s", "email")},
                    "same_code": (None if not (srv and pc) else bool(srv.startswith(pc) or pc.startswith(srv))),
                    "engines": _engine_versions(), "proxy": _proxy_shape(),
                    # yes/no a workflow may publish: nothing here says how strong a secret is (the owner's
                    # /api/security/status does, and refuses the token)
                    # (not whether SECRET_KEY is set -- Fable: a published "no" says a stolen cookie is worth
                    # cracking for the password)
                    "security": {"production": _production(), "login_configured": bool(APP_PASSWORD),
                                 "trusted_ips_honoured": bool((os.environ.get("VIGIL_TRUSTED_IPS") or "").strip())
                                 and not _production()}})


def _proxy_shape():
    """How the platform's proxies present the client, as counts and yes/no only (never an address: this answer is
    pulled to a branch). Login limiting keys on ProxyFix's remote_addr; this says whether that is the client's own
    address (Cloudflare's CF-Connecting-IP agrees with it) or a proxy's (2026-12-16)."""
    xff = [x.strip() for x in (request.headers.get("X-Forwarded-For") or "").split(",") if x.strip()]
    cf = (request.headers.get("CF-Connecting-IP") or "").strip()
    ra = request.remote_addr or ""
    return {"xff_entries": len(xff), "cf_connecting_ip": bool(cf),
            "remote_is_client": (None if not cf else cf == ra),
            "xff_first_is_client": (None if not (cf and xff) else xff[0] == cf)}


@app.route("/api/version")
def _api_version():
    """Current build token so an open page can detect a deploy and offer a
    one-tap refresh. Changes whenever the front-end files change on disk (after a
    pull/redeploy)."""
    return jsonify({"v": _asset_version()})


@app.route("/robots.txt")
def _robots():
    # Keep the app out of search indexes while it's pre-launch / private.
    return Response("User-agent: *\nDisallow: /\n", mimetype="text/plain")

# Optional password protection (recommended when exposing it over a tunnel).
# Set APP_PASSWORD (and optionally APP_USER) in the environment to turn it on.
APP_USER = os.environ.get("APP_USER", "kalshi")


def _configured_password(v):
    """A blank or whitespace-only APP_PASSWORD is NO password -- closed on a production host, never "any password
    matches" (2026-12-16). Anything else is the password exactly as set (spaces inside or around it are kept)."""
    return v if (v is not None and v.strip()) else None


APP_PASSWORD = _configured_password(os.environ.get("APP_PASSWORD"))


# ---- staying logged in ------------------------------------------------------
# Basic auth alone means the phone re-prompts constantly: browsers drop the
# cached credentials whenever the tab is evicted, which on a phone is every time
# you switch apps for a while. So a successful login also mints a signed cookie
# and that carries you afterwards.
#
# The cookie is an HMAC over its own expiry, keyed by the server secret -- there
# is nothing in it to forge and nothing to steal a password from. HttpOnly keeps
# script away from it, Secure keeps it off plaintext, SameSite=Lax keeps it off
# cross-site requests. Rotating SECRET_KEY invalidates every outstanding cookie,
# which is the revoke button if a device is ever lost.
_REMEMBER_COOKIE = "vigil_auth"
_REMEMBER_DAYS = int(os.environ.get("VIGIL_REMEMBER_DAYS") or 90)


def _auth_key():
    """Signing key EVERY WORKER agrees on.

    app.secret_key falls back to os.urandom when SECRET_KEY is unset, and with
    three workers that is three different keys -- a cookie minted by one would
    be rejected by the other two and the login would appear to 'not stick'.
    Deriving from the password instead keeps every worker in agreement."""
    k = os.environ.get("SECRET_KEY")
    if k:
        return k.encode()
    return hashlib.sha256(("vigil-remember:" + (APP_PASSWORD or "")).encode()).digest()


def _mint_remember(days=None):
    exp = int(time.time() + (days or _REMEMBER_DAYS) * 86400)
    sig = hmac.new(_auth_key(), str(exp).encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def _remember_ok(tok):
    try:
        exp_s, sig = (tok or "").split(".", 1)
        exp = int(exp_s)
    except (ValueError, AttributeError):
        return False
    if exp < time.time():
        return False
    want = hmac.new(_auth_key(), str(exp).encode(), hashlib.sha256).hexdigest()
    return _same_secret(sig, want)


def _trusted_ip(addr):
    """True for an address inside VIGIL_TRUSTED_IPS (comma-separated IPs or
    CIDRs, e.g. "203.0.113.4,192.168.1.0/24").

    Sensible for a home connection with a stable address. NOT sensible for a
    phone: carrier IPs rotate constantly and sit behind carrier-grade NAT, so
    the allowlist would both break often and hand access to everyone sharing
    that pool. Off unless explicitly set.

    SECURITY: remote_addr comes through ProxyFix, which trusts ONE
    X-Forwarded-For hop. Behind Render or Caddy that header is set by the
    proxy and this is sound. Exposed DIRECTLY to the internet (no proxy),
    any client can send X-Forwarded-For: <your-ip> and walk straight in --
    so only enable this behind a real proxy. The cookie path does not have
    this problem."""
    nets = (os.environ.get("VIGIL_TRUSTED_IPS") or "").strip()
    if not nets or not addr:
        return False
    import ipaddress
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    for part in nets.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if ip in ipaddress.ip_network(part, strict=False):
                return True
        except ValueError:
            continue
    return False


# Shared secret for the GitHub Actions workflows (history snapshot, error-log
# snapshot, sim trigger). The nightly workflow has SENT an X-Sim-Token header
# since it was written -- but nothing ever CHECKED it, so once APP_PASSWORD was
# set every workflow fetch got a silent 401 and the snapshots quietly stopped.
# Set the same value as a Render env var (SIM_TOKEN) and a GitHub Actions
# secret (SIM_TOKEN) and the automation authenticates itself.
_SIM_TOKEN = os.environ.get("SIM_TOKEN") or ""


_CLOSED_MSG = ("Login is not configured and this is a production host: refusing to serve "
               "openly. Configure the login (APP_PASSWORD, see .env.example). VIGIL_ALLOW_OPEN "
               "no longer opens a production host (2026-12-16); it never needed to on a dev box.")

# Only these answer without credentials (the platform's probes). Kept tiny on purpose: /healthz says "ok" and
# nothing else, robots.txt asks every crawler to stay out (guards SEC1, SEC6).
_PUBLIC_PATHS = ("/healthz", "/robots.txt")


def _production():
    """A production host: Render (it sets RENDER on every service) or a host that says so with VIGIL_PRODUCTION.
    On one, the login can never be switched off and no address is trusted without a login (2026-12-16)."""
    return bool(os.environ.get("RENDER") or os.environ.get("VIGIL_PRODUCTION"))


def _open_ok():
    """No login configured: open on a dev box, CLOSED on a production host -- always. Forgetting an environment
    variable must fail closed, not publicly open (the 2026-09-10 audit); since 2026-12-16 VIGIL_ALLOW_OPEN does not
    open a production host either (the owner: "Ensure production fails closed if authentication is missing or
    misconfigured")."""
    return not (os.environ.get("RENDER") or os.environ.get("VIGIL_PRODUCTION"))


# ---- cross-site requests (2026-12-16) -----------------------------------------------------------------------------
# A browser that holds Vigil's login (the remember cookie, or Basic credentials it has cached) attaches it to a
# request ANOTHER site makes it send -- and many routes read their body with get_json(force=True), so a plain HTML
# form on any page could POST to them as the owner. The browser itself says where a request came from: Sec-Fetch-Site
# (every current browser) or, older, Origin. A request another site started is refused unless it is a top-level
# navigation the owner made (a link he tapped). The workflows and the PC carry X-Sim-Token, which no other site can
# add without a CORS preflight this server never answers, so they are exempt. A request with neither header (curl,
# the PC, the test client) is not from a browser page and is judged by its credentials alone.
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def _cross_site_refusal():
    site = (request.headers.get("Sec-Fetch-Site") or "").strip().lower()
    if site:
        if site in ("same-origin", "none"):
            return None
        # onrender.com is a public suffix, so another *.onrender.com service is "same-site" to the browser: refused.
        if (request.method in ("GET", "HEAD") and _page_path(request.path)
                and (request.headers.get("Sec-Fetch-Mode") or "").lower() == "navigate"
                and (request.headers.get("Sec-Fetch-Dest") or "document").lower() == "document"):
            return None                       # the owner tapped a link to a Vigil PAGE from somewhere else
        return _refuse_cross_site()
    if request.method in _SAFE_METHODS:
        return None
    origin = request.headers.get("Origin")
    if origin is None:
        return None
    from urllib.parse import urlsplit
    o = origin.strip().lower()
    u = urlsplit(o) if o != "null" else None
    allowed = {h.strip().lower() for h in (os.environ.get("VIGIL_ALLOWED_ORIGINS") or "").split(",") if h.strip()}
    if u is not None and u.netloc and not u.username and u.path in ("", "/"):
        if (u.scheme == request.scheme and u.netloc == (request.host or "").lower()) or u.netloc in allowed:
            return None                       # the site's own origin, scheme and host both (Fable: http != https)
    return _refuse_cross_site()


def _page_path(path):
    """A page the owner may open from a link elsewhere: never the API (some of its GETs start work or file a slip)
    and never /logout (a hostile page could sign him out) -- Fable's review of 23c73bd."""
    return not (path.startswith("/api/") or path == "/api" or path == "/logout")


def _refuse_cross_site():
    return Response("Cross-site request refused: open Vigil itself to do this.", 403, {"Cache-Control": "no-store"})


# ---- failed logins (2026-12-16) -----------------------------------------------------------------------------------
# A password tried and refused is counted per client; LOGIN_MAX_FAILS inside LOGIN_WINDOW_S blocks that client's
# password attempts for LOGIN_BLOCK_S, doubling with each block to LOGIN_BLOCK_MAX_S (an hour quiet starts the doubling
# over), the right password included (a block that let the right one through would tell a guesser when he had it).
# LOGIN_GLOBAL_FAILS across every client blocks all password attempts for LOGIN_GLOBAL_BLOCK_S (many addresses
# guessing at once); VIGIL_LOGIN_GLOBAL_FAILS=0 switches that tier off -- it is also the one an attacker can hold to
# keep a NEW device from signing in, which is the trade: the remember cookie and the token never pass through here, so
# a device already signed in is never locked out (the recovery: use it, or wait). A request with no credentials (the
# browser's first visit) is not a failure. The token is not limited (a long random token is not guessable, and a block
# would stop the PC); a wrong one is ledgered.
#
# The counts live in SQLite beside the ledger, shared by every worker and kept across restarts (Fable's review of
# 23c73bd: counted in process memory, an attacker's own requests recycled the workers -- gunicorn --max-requests 600 --
# and every recycle wiped the blocks, about 60 guesses per 600 requests whatever the clock said; and three workers
# counted apart). If the file cannot be used the counts fall back to this process's memory, ledgered SEC-limit-db.
#
# The client is Cloudflare's CF-Connecting-IP where it is present (Render's edge is Cloudflare, which sets that header
# itself on every request), else ProxyFix's remote_addr -- which is the last proxy's word and can be a shared edge
# address (/api/version/full's proxy block says which). Keying on a shared address would let ten failures by anyone
# block everyone; the global tier backstops a forged key either way.
def _env_int(name, default):
    try:
        v = os.environ.get(name)
        return int(v) if v not in (None, "") else default
    except ValueError:
        return default


LOGIN_MAX_FAILS = 10
LOGIN_WINDOW_S = 600
LOGIN_BLOCK_S = 60
LOGIN_BLOCK_MAX_S = 3600
LOGIN_GLOBAL_FAILS = _env_int("VIGIL_LOGIN_GLOBAL_FAILS", 60)
LOGIN_GLOBAL_BLOCK_S = 300
LOGIN_KEYS_MAX = 4096
LOGIN_FAIL_ROWS_MAX = 20000
_LOGIN_GLOBAL_KEY = "*"
_LOGIN_DB = os.environ.get("VIGIL_LOGIN_DB") or os.path.join(os.path.dirname(os.path.abspath(errlog._DB)),
                                                               "login_limit.db")
_login_state = {}                 # the fallback: client -> {"fails": [ts...], "until": ts, "strikes": n, "seen": ts}
_login_global = {"fails": [], "until": 0.0}
_login_lock = threading.Lock()
_login_db_ready = [None]          # the path whose tables exist


def _login_client():
    cf = (request.headers.get("CF-Connecting-IP") or "").strip()
    if cf:
        import ipaddress
        try:
            return str(ipaddress.ip_address(cf))
        except ValueError:
            pass                   # not an address: never a key someone can fill with text
    return request.remote_addr or ""


def _login_db():
    import sqlite3
    path = _LOGIN_DB
    con = sqlite3.connect(path, timeout=2, isolation_level=None)   # a stuck writer costs a login 2 s, then memory
    if _login_db_ready[0] != path:
        con.execute("CREATE TABLE IF NOT EXISTS login_fail (k TEXT NOT NULL, ts REAL NOT NULL)")
        con.execute("CREATE INDEX IF NOT EXISTS login_fail_k ON login_fail (k, ts)")
        con.execute("CREATE TABLE IF NOT EXISTS login_block (k TEXT PRIMARY KEY, until REAL NOT NULL, "
                    "strikes INTEGER NOT NULL, seen REAL NOT NULL)")
        _login_db_ready[0] = path
    return con


def _login_blocked(addr, now=None):
    """Seconds this client (or every client) must still wait before a password is tried; 0 = go ahead."""
    now = time.time() if now is None else now
    try:
        con = _login_db()
        try:
            row = con.execute("SELECT MAX(until) FROM login_block WHERE k IN (?, ?)", (addr, _LOGIN_GLOBAL_KEY)).fetchone()
        finally:
            con.close()
        wait = (row[0] or 0.0) - now
    except Exception as e:
        errlog.note("SEC-limit-db", e)
        with _login_lock:
            st = _login_state.get(addr)
            wait = max((st["until"] - now) if st else 0.0, _login_global["until"] - now)
    return max(0, int(wait + 0.999))


def _login_attempt(addr, now=None):
    """One password attempt, checked and counted in ONE step: the seconds to wait if this client (or everyone) is
    blocked -- then nothing is counted -- else 0, the attempt already counted as a failure. A success takes it back
    (_login_succeeded). Checking first and counting after the compare let a burst of simultaneous wrong passwords past
    the limit (Fable: 49 of 120 answered 401 against a limit of 10); one transaction serializes them."""
    now = time.time() if now is None else now
    try:
        wait, notes = _login_attempt_db(addr, now)
    except Exception as e:
        errlog.note("SEC-limit-db", e)
        wait, notes = _login_attempt_mem(addr, now)
    for code, msg in notes:
        errlog.note(code, msg=msg)              # never the client: the ledger is copied to a public branch
    return max(0, int(wait + 0.999)) if wait > 0 else 0


def _login_failed(addr, now=None):
    """Count one failure (the attempt path, its wait ignored): the guards drive the clock through this."""
    _login_attempt(addr, now)


def _login_attempt_db(addr, now):
    out = []
    con = _login_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        held = con.execute("SELECT MAX(until) FROM login_block WHERE k IN (?, ?)", (addr, _LOGIN_GLOBAL_KEY)).fetchone()
        if (held[0] or 0.0) > now:
            con.execute("COMMIT")
            return held[0] - now, out
        con.execute("DELETE FROM login_fail WHERE ts < ?", (now - LOGIN_WINDOW_S,))
        row = con.execute("SELECT until, strikes, seen FROM login_block WHERE k = ?", (addr,)).fetchone()
        until, strikes, seen = row if row else (0.0, 0, now)
        if until <= now and now - seen > LOGIN_BLOCK_MAX_S:
            strikes = 0                          # an hour quiet: the doubling starts over
        con.execute("INSERT INTO login_fail (k, ts) VALUES (?, ?)", (addr, now))
        n = con.execute("SELECT COUNT(*) FROM login_fail WHERE k = ?", (addr,)).fetchone()[0]
        if n >= LOGIN_MAX_FAILS:
            strikes += 1
            secs = min(LOGIN_BLOCK_S * (2 ** (strikes - 1)), LOGIN_BLOCK_MAX_S)
            until = now + secs
            con.execute("DELETE FROM login_fail WHERE k = ?", (addr,))
            out.append(("SEC-login-block", f"password attempts from one client blocked {secs} s after "
                                           f"{LOGIN_MAX_FAILS} attempts that did not succeed (block {strikes})"))
        con.execute("INSERT OR REPLACE INTO login_block (k, until, strikes, seen) VALUES (?, ?, ?, ?)",
                    (addr, until, strikes, now))
        if LOGIN_GLOBAL_FAILS > 0:
            con.execute("INSERT INTO login_fail (k, ts) VALUES (?, ?)", (_LOGIN_GLOBAL_KEY, now))
            g_n = con.execute("SELECT COUNT(*) FROM login_fail WHERE k = ?", (_LOGIN_GLOBAL_KEY,)).fetchone()[0]
            if g_n >= LOGIN_GLOBAL_FAILS:
                con.execute("DELETE FROM login_fail WHERE k = ?", (_LOGIN_GLOBAL_KEY,))
                con.execute("INSERT OR REPLACE INTO login_block (k, until, strikes, seen) VALUES (?, ?, 0, ?)",
                            (_LOGIN_GLOBAL_KEY, now + LOGIN_GLOBAL_BLOCK_S, now))
                out.append(("SEC-login-global", f"password attempts from every client blocked {LOGIN_GLOBAL_BLOCK_S} s "
                                                f"after {LOGIN_GLOBAL_FAILS} failures in {LOGIN_WINDOW_S} s"))
        # bounded: clients whose block is over and who have been quiet an hour go first, then the least recently seen
        if con.execute("SELECT COUNT(*) FROM login_block").fetchone()[0] > LOGIN_KEYS_MAX:
            con.execute("DELETE FROM login_block WHERE until <= ? AND seen < ? AND k != ?",
                        (now, now - LOGIN_BLOCK_MAX_S, _LOGIN_GLOBAL_KEY))
            con.execute("DELETE FROM login_block WHERE k IN (SELECT k FROM login_block WHERE k != ? AND until <= ? "
                        "ORDER BY seen LIMIT MAX(0, (SELECT COUNT(*) FROM login_block) - ?))",
                        (_LOGIN_GLOBAL_KEY, now, LOGIN_KEYS_MAX))
        if con.execute("SELECT COUNT(*) FROM login_fail").fetchone()[0] > LOGIN_FAIL_ROWS_MAX:
            con.execute("DELETE FROM login_fail WHERE rowid IN (SELECT rowid FROM login_fail ORDER BY ts LIMIT "
                        "(SELECT COUNT(*) FROM login_fail) - ?)", (LOGIN_FAIL_ROWS_MAX,))
        con.execute("COMMIT")
    except Exception:
        try:
            con.execute("ROLLBACK")
        except Exception as e2:
            errlog.note("SEC-limit-db-rollback", e2)
        raise
    finally:
        con.close()
    return 0.0, out


def _login_attempt_mem(addr, now):
    out = []
    with _login_lock:
        st0 = _login_state.get(addr)
        held = max((st0["until"] - now) if st0 else 0.0, _login_global["until"] - now)
        if held > 0:
            return held, out
        if len(_login_state) >= LOGIN_KEYS_MAX and addr not in _login_state:
            _login_prune(now)
        st = _login_state.setdefault(addr, {"fails": [], "until": 0.0, "strikes": 0, "seen": now})
        if st["until"] <= now and now - st["seen"] > LOGIN_BLOCK_MAX_S:
            st["strikes"] = 0
        st["seen"] = now
        st["fails"] = [t for t in st["fails"] if now - t < LOGIN_WINDOW_S] + [now]
        if len(st["fails"]) >= LOGIN_MAX_FAILS:
            st["strikes"] += 1
            secs = min(LOGIN_BLOCK_S * (2 ** (st["strikes"] - 1)), LOGIN_BLOCK_MAX_S)
            st["until"], st["fails"] = now + secs, []
            out.append(("SEC-login-block", f"password attempts from one client blocked {secs} s after "
                                           f"{LOGIN_MAX_FAILS} failures (block {st['strikes']}; this worker's memory)"))
        if LOGIN_GLOBAL_FAILS > 0:
            gf = _login_global["fails"] = [t for t in _login_global["fails"] if now - t < LOGIN_WINDOW_S] + [now]
            if len(gf) >= LOGIN_GLOBAL_FAILS:
                _login_global["until"], _login_global["fails"] = now + LOGIN_GLOBAL_BLOCK_S, []
                out.append(("SEC-login-global", f"password attempts from every client blocked {LOGIN_GLOBAL_BLOCK_S} s "
                                                f"after {LOGIN_GLOBAL_FAILS} failures (this worker's memory)"))
    return 0.0, out


def _login_succeeded(addr):
    """The right password: this client's count and any block its own last attempt set are taken back (that attempt
    passed the check before it was counted). The every-client tier keeps it: one success in 60 cannot matter."""
    with _login_lock:
        _login_state.pop(addr, None)
    try:
        con = _login_db()
        try:
            con.execute("DELETE FROM login_fail WHERE k = ?", (addr,))
            con.execute("DELETE FROM login_block WHERE k = ?", (addr,))
        finally:
            con.close()
    except Exception as e:
        errlog.note("SEC-limit-db", e)


def _login_counts(now=None):
    """(clients tracked, clients blocked, everyone blocked) -- counts only, for the owner's status page."""
    now = time.time() if now is None else now
    try:
        con = _login_db()
        try:
            tracked = con.execute("SELECT COUNT(*) FROM login_block WHERE k != ?", (_LOGIN_GLOBAL_KEY,)).fetchone()[0]
            blocked = con.execute("SELECT COUNT(*) FROM login_block WHERE k != ? AND until > ?",
                                  (_LOGIN_GLOBAL_KEY, now)).fetchone()[0]
            glob = con.execute("SELECT COUNT(*) FROM login_block WHERE k = ? AND until > ?",
                               (_LOGIN_GLOBAL_KEY, now)).fetchone()[0] > 0
        finally:
            con.close()
        return tracked, blocked, glob
    except Exception as e:
        errlog.note("SEC-limit-db", e)
        with _login_lock:
            return (len(_login_state), sum(1 for st in _login_state.values() if st["until"] > now),
                    _login_global["until"] > now)


def _login_store():
    """Where the counts are kept right now: the file every worker shares, or (it failing) this worker's memory."""
    try:
        _login_db().close()
        return "shared file"
    except Exception as e:
        errlog.note("SEC-limit-db", e)
        return "this worker's memory"


def _login_reset():
    """Every count and block, in the file and in memory (the guards; the owner's recovery from a Python shell)."""
    with _login_lock:
        _login_state.clear()
        _login_global["fails"], _login_global["until"] = [], 0.0
    try:
        con = _login_db()
        try:
            con.execute("DELETE FROM login_fail")
            con.execute("DELETE FROM login_block")
        finally:
            con.close()
    except Exception as e:
        errlog.note("SEC-limit-db", e)


def _login_prune(now):
    """The memory fallback, bounded: drop clients whose block is over and who have been quiet, then the least recent."""
    for a in [a for a, st in _login_state.items()
              if st["until"] <= now and not [t for t in st["fails"] if now - t < LOGIN_WINDOW_S]
              and now - st["seen"] > LOGIN_BLOCK_MAX_S]:
        _login_state.pop(a, None)
    while len(_login_state) >= LOGIN_KEYS_MAX:
        _login_state.pop(min(_login_state, key=lambda a: _login_state[a]["seen"]), None)


def _same_secret(given, want):
    """Constant-time compare of two strings as UTF-8 bytes: compare_digest raises on a non-ASCII str (a 500 that wrote
    the ledger for anyone who sent one, Fable's review), and bytes of different lengths compare False in constant time
    for the shorter's length, which is all hmac promises."""
    return hmac.compare_digest(str(given or "").encode("utf-8", "surrogatepass"),
                               str(want or "").encode("utf-8", "surrogatepass"))


def _too_many(wait):
    return Response(f"Too many failed logins. Try again in {wait} seconds.", 429,
                    {"Retry-After": str(wait), "Cache-Control": "no-store"})


def _login_challenge():
    return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="Vigil"', "Cache-Control": "no-store"})


@app.before_request
def _auth():
    if request.path in ("/healthz", "/robots.txt"):   # platform probes, no creds (= _PUBLIC_PATHS; SEC1 and
        return                                        # the Pick 6 ledger's P11 both pin this line)
    if not APP_PASSWORD:
        if not _open_ok():
            return Response(_CLOSED_MSG, 503)
        return _cross_site_refusal()                  # a dev box is open, but never to another site's page
    tok = request.headers.get("X-Sim-Token") or ""
    if tok:
        if _SIM_TOKEN and _same_secret(tok, _SIM_TOKEN):
            return                                    # the workflows' door (no browser can send this header)
        # the route's own name, never the path: the path is the sender's text and the ledger is published (Fable)
        errlog.note("SEC-bad-token", msg="a request carried a wrong X-Sim-Token", path=request.endpoint or "-")
    refused = _cross_site_refusal()
    if refused is not None:
        return refused
    if not _production() and _trusted_ip(request.remote_addr or ""):
        return                                        # never on a production host: the address is a proxy's word
    if _remember_ok(request.cookies.get(_REMEMBER_COOKIE)):
        return
    a = request.authorization
    if a is None:
        return _login_challenge()                     # no credentials offered: a first visit, not a failure
    addr = _login_client()
    wait = _login_attempt(addr)                       # checked and counted together: no burst gets past the limit
    if wait:
        return _too_many(wait)
    # Constant-time compares, BOTH always made, so neither the name nor the password can be teased out by timing.
    user_ok = _same_secret(a.username, APP_USER)
    pass_ok = _same_secret(a.password, APP_PASSWORD)
    if not (user_ok and pass_ok and (a.type or "").lower() == "basic"):
        return _login_challenge()                     # already counted
    _login_succeeded(addr)
    g._mint_remember = True        # logged in properly -> remember this device


@app.after_request
def _set_remember(resp):
    if getattr(g, "_mint_remember", False):
        resp.set_cookie(_REMEMBER_COOKIE, _mint_remember(),
                        max_age=_REMEMBER_DAYS * 86400, httponly=True,
                        secure=bool(request.is_secure) or _production(), samesite="Lax")
    return resp


@app.route("/api/security/status")
def _api_security_status():
    """The owner's view of the login's configuration, as yes/no and counts -- never a secret, never its length, never
    an address. Owner only: the automation token is refused on its presence (the workflows publish what they pull)."""
    if request.headers.get("X-Sim-Token"):
        return jsonify({"error": "owner only"}), 403
    tracked, blocked, glob = _login_counts()
    trusted = bool((os.environ.get("VIGIL_TRUSTED_IPS") or "").strip())
    return jsonify({
        "production": _production(), "login_configured": bool(APP_PASSWORD),
        "password_at_least_12": bool(APP_PASSWORD and len(APP_PASSWORD) >= 12),
        "secret_key_set": bool(os.environ.get("SECRET_KEY")),
        "token_configured": bool(_SIM_TOKEN), "token_at_least_32": len(_SIM_TOKEN) >= 32,
        "token_differs_from_password": bool(_SIM_TOKEN) and _SIM_TOKEN != (APP_PASSWORD or ""),
        "trusted_ips_set": trusted, "trusted_ips_honoured": trusted and not _production(),
        "open_override_set": bool(os.environ.get("VIGIL_ALLOW_OPEN")), "open_override_honoured": False,
        "remember_days": _REMEMBER_DAYS, "secure_cookie": bool(request.is_secure) or _production(),
        "login_limit": {"max_fails": LOGIN_MAX_FAILS, "window_s": LOGIN_WINDOW_S, "block_s": LOGIN_BLOCK_S,
                        "block_max_s": LOGIN_BLOCK_MAX_S, "global_fails": LOGIN_GLOBAL_FAILS,
                        "global_block_s": LOGIN_GLOBAL_BLOCK_S, "clients_tracked": tracked,
                        "clients_blocked": blocked, "everyone_blocked": glob},
        "limiter_store": _login_store(), "proxy": _proxy_shape(),
        "notes": [n for n, on in (
            ("SECRET_KEY is not set: the remember cookie is keyed by the password", not os.environ.get("SECRET_KEY")),
            ("the password is shorter than 12 characters", bool(APP_PASSWORD) and len(APP_PASSWORD) < 12),
            ("the automation token is shorter than 32 characters", bool(_SIM_TOKEN) and len(_SIM_TOKEN) < 32),
            ("VIGIL_TRUSTED_IPS is set and ignored on this production host", trusted and _production()),
            ("VIGIL_ALLOW_OPEN is set and ignored", bool(os.environ.get("VIGIL_ALLOW_OPEN")) and _production()),
        ) if on]})


@app.route("/logout")
def _logout():
    """Forget this device. The password still works; this just drops the cookie."""
    resp = Response("Signed out of this device.", mimetype="text/plain")
    resp.delete_cookie(_REMEMBER_COOKIE)
    return resp


def _tier():
    """The subscription tier for this request. Gating is OFF by default, so this
    returns the unlimited 'owner' tier until TIERS_ENFORCED is set."""
    return tiers.resolve(request.cookies.get("tier"), request.cookies.get("owner_key"))


def _locked(feature):
    """If the current tier can't use `feature`, return a 402 JSON response to
    return from the endpoint; otherwise None."""
    tier = _tier()
    if tiers.has_feature(tier, feature):
        return None
    need = tiers.feature_tier(feature)
    return jsonify({"error": "upgrade_required", "feature": feature,
                    "required_tier": need, "current_tier": tier,
                    "message": f"{feature.replace('_', ' ').title()} needs the "
                               f"{tiers.TIERS[need]['label']} tier."}), 402


@app.route("/api/tiers")
def api_tiers():
    return jsonify(tiers.public(_tier()))

# Start the background Kalshi recorder exactly once, on the first request. This
# works the same under the dev server, gunicorn, or any host (the __main__ block
# is not run by gunicorn, so we can't rely on it).
_rec_lock = threading.Lock()
_rec_started = False


def _ensure_recorder():
    global _rec_started
    if _rec_started:
        return
    with _rec_lock:
        if _rec_started:
            return
        _rec_started = True
        try:
            # EVERY worker registers the deep jobs and loads the deep board --
            # the rerun button, the status poll and the board itself land on
            # whichever worker gunicorn picks. Only the RUNNING stays singular.
            _register_deep_sims()
        except Exception as _e:
            errlog.note("APP-ensure_recorder", _e)
        try:
            _start_worker_watch()               # every worker, not just the owner
        except Exception as _e:
            errlog.note("APP-ensure_recorder-7", _e)
        if not _BG_OWNER:
            return          # a sibling worker owns the recorders and the sims
        # The removed crypto features' tables, dropped once off the request
        # path (store.drop_crypto_tables): the first drop frees ~1M rows.
        threading.Thread(target=_drop_crypto_tables, daemon=True,
                         name="drop-crypto-tables").start()
        try:
            import mlb_recorder
            mlb_recorder.start_background()
        except Exception as _e:
            errlog.note("APP-ensure_recorder-3", _e)
        # The crypto terminal's paper record (2026-11-27): a few rows per Kalshi
        # crypto market at fixed looks before the close, graded off Kalshi's
        # settlement value, read only through SQL sums. VIGIL_CRYPTO=off stops it.
        try:
            import crypto_terminal
            crypto_terminal.start_background()
        except Exception as _e:
            errlog.note("APP-ensure_recorder-crypto", _e)
        try:
            _init_deep_sims()
        except Exception as _e:
            errlog.note("APP-ensure_recorder-4", _e)
        try:
            _start_slate_warmer()
        except Exception as _e:
            errlog.note("APP-ensure_recorder-5", _e)
        try:
            _start_mem_watchdog()
        except Exception as _e:
            errlog.note("APP-ensure_recorder-6", _e)


def _drop_crypto_tables():
    """store.drop_crypto_tables, once per background owner, noted in the ledger
    the one time it drops anything (STORE-crypto-drop), so the drop on the
    server can be read off the error-log snapshot."""
    try:
        gone = store.drop_crypto_tables()
        if gone:
            info = store.LAST_CRYPTO_DROP
            rows = ", ".join(f"{t} {n:,} rows" for t, n in (info.get("rows") or {}).items())
            errlog.note("STORE-crypto-drop", msg=f"dropped the removed crypto features' tables ({rows}); "
                                                 f"markets.db {info.get('mb_before')} -> {info.get('mb_after')} MB")
    except Exception as _e:
        errlog.note("STORE-crypto-drop-fail", _e)


# An instance that sees only health probes must STILL run its nightlies. The
# bootstrap above fires on the first real request precisely so probes never pay
# for it -- but gunicorn recycles workers every few hundred requests, probes
# included, so overnight the background owner was replaced by a fresh worker
# that then waited for a human. Nobody browses at midnight; the scheduler was
# simply not running when the nightly came due, and the deep board quietly aged
# 32 hours. A delayed thread bootstraps each worker shortly after it starts:
# probes still never pay, and the heavy jobs keep their own startup grace.
def _bootstrap_unprompted():
    time.sleep(90)                 # well past boot and the first health probes
    try:
        _ensure_recorder()
    except Exception as _e:
        errlog.note("APP-bootstrap_unprompted", _e)


# Only in a real SERVER process. Anything that merely imports app -- the test
# suites, a one-off script, a REPL -- must not sprout recorders and schedulers
# ninety seconds in (the guard suite caught exactly that: background threads
# churning the caches mid-assertion). gunicorn's arbiter stamps SERVER_SOFTWARE
# into the workers' environment; the dev server still bootstraps on its first
# real request like always.
if ("gunicorn" in (os.environ.get("SERVER_SOFTWARE") or "")
        and (os.environ.get("VIGIL_AUTOBOOT") or "1") != "0"):
    threading.Thread(target=_bootstrap_unprompted, daemon=True).start()


# ---- keeping the board warm while you're actually using it -----------------
# The instance never sleeps (Render Starter is always-on), but the SLATE does:
# its cache lives 300s, which is shorter than a trip to the exchange. So the
# process stayed hot and the data still went cold, and every return paid for a
# rebuild. Stale-while-revalidate hides that; this removes it.
#
# Warming only while the app is IN USE is the whole point. Rebuilding every five
# minutes around the clock would spawn a ~175 MB child forever on a 512 MB box
# for nobody's benefit; a 30-minute window means an evening of place-a-bet /
# come-back stays instant and the box idles overnight. The build takes
# deep_cache.HEAVY_BUILD, so it can never race the nightly season sim -- it
# waits its turn instead of pushing the instance into an OOM.
_WARM_WINDOW = int(os.environ.get("VIGIL_WARM_WINDOW") or 1800)   # 0 disables
# KEEP IT WARM ALL THE TIME, not just for half an hour after someone looks.
# The activity window meant that picking the phone up after a break landed on a
# completely cold cache and a wait measured in minutes -- the warmer had stopped
# long before. The instance is always-on and paid for by the month either way;
# the only real cost is CPU it would otherwise spend idling, and games that have
# finished are skipped, so an empty overnight slate costs nothing.
_WARM_ALWAYS = (os.environ.get("VIGIL_WARM_ALWAYS") or "1") != "0"

# EVERYTHING THE WARMER REPORTS LIVES ON DISK, like everything else that has to
# cross workers. The status used to sit in each worker's memory, so the worker
# doing the warming knew which game it was on and whether anything had failed --
# and the worker answering /api/warm knew none of it. The bar showed a count
# (disk-derived, honest) and nothing else, and when warming stalled the count
# just sat there with no way to tell "still simulating game one" from "the
# warmer died an hour ago". Same fix as the sims, the board and the jobs:
# publish it where every worker can read it. /tmp deliberately -- it is shared
# by the workers, wiped with the instance, and immune to the data disk filling.
_WARM_STATUS = os.path.join(os.environ.get("VIGIL_RUN_DIR") or "/tmp",
                            "vigil-warm-status.json")
_WARM_VIEWED = os.path.join(os.environ.get("VIGIL_RUN_DIR") or "/tmp",
                            "vigil-warm-viewed.json")


def _warm_json_read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh) or {}
    except Exception:
        return {}


def _warm_json_write(path, data):
    try:
        import tempfile
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".",
                                   suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    except Exception as _e:
        errlog.note("APP-warm_json_write", _e)


def _warm_status(**kw):
    """Merge-update the shared warm status. Every write refreshes the heartbeat,
    so 'how stale is ts' answers 'is the warmer alive'."""
    st = _warm_json_read(_WARM_STATUS)
    st.update(kw)
    st["ts"] = time.time()
    st["pid"] = os.getpid()
    _warm_json_write(_WARM_STATUS, st)


def _note_slate_use(date, season):
    """Record which board is being LOOKED AT, for the warmer to follow.

    On disk, not in memory: the request lands on whichever worker gunicorn
    picks, and the warmer runs in exactly one. Kept in memory this only ever
    reached the warmer on a ~1-in-workers coincidence -- a user watching
    tomorrow's slate was warming today's."""
    v = _warm_json_read(_WARM_VIEWED)
    if v.get("date") == date and time.time() - (v.get("ts") or 0) < 120:
        return                      # polled every 5s; don't rewrite a fresh note
    _warm_json_write(_WARM_VIEWED, {"date": date, "season": str(season),
                                    "ts": time.time()})


def _warm_pick_key():
    """(date, season) the warmer should work on, or None to idle.

    The board someone is viewing wins while the note is fresh; always-warm
    falls back to today so the first visitor finds it ready. Only today or the
    near future is honoured -- a stale picker left on last week warms nothing
    (every game is Final) but would still pay to build that dead board."""
    v = _warm_json_read(_WARM_VIEWED)
    today = clock.today_et().isoformat()
    horizon = (clock.today_et() + datetime.timedelta(days=7)).isoformat()
    fresh = v and time.time() - (v.get("ts") or 0) <= max(_WARM_WINDOW, 1800)
    if fresh and today <= (v.get("date") or "") <= horizon:
        return v["date"], (v.get("season") or v["date"][:4])
    if _WARM_ALWAYS:
        return today, today[:4]
    if fresh:                       # window mode: recent look at today
        return today, today[:4]
    return None                     # window mode, nobody's looking


def _warm_game_sims(date, season):
    """Pre-run the per-game simulations the COMBO MAKER needs.

    The slate board and the combo maker use different engines: the board's
    per-game work is a few seconds, the maker's is a full 4,000-run
    correlated simulation. Measured, that is ~32s a game on a fast desktop and
    over 200s on a single shared cloud CPU -- so the first Build after opening
    the app paid minutes of simulation while the user watched a progress bar,
    even on a one-game slate.

    Nothing about that work depends on the user's settings: the floors, the leg
    count and the payout target all filter candidates the simulation has already
    produced. So it does not belong on the click. Warming it here moves the wait
    off the button entirely -- by the time anyone presses Build the sims are
    cached and the answer is about a second.

    Deliberately serial and unhurried: one game at a time, checking between each
    that somebody is still using the app. Returns True when a board existed to
    warm from, so the caller knows a build would help."""
    try:
        games = baseball.analyze_slate(date, season, cached_only=True)
    except Exception:
        games = None
    if games is None:
        return False
    # Pre-game only: a game under way is priced by the live-resume path, so
    # warming its pregame sim buys nothing and costs ~200s of the shared CPU
    # in the evening window that can least afford it.
    todo = [g for g in games
            if (g.get("live") or {}).get("state") not in ("Final", "Live")]
    warm = sum(1 for g in todo if baseball._game_sim_cached(g))
    _warm_status(phase="sim", date=date, total=len(todo), warm=warm, at=None)
    for gm in todo:
        if not _WARM_ALWAYS and _warm_pick_key() is None:
            _warm_status(phase="idle", at=None)
            return True                 # nobody's looking any more
        try:
            if baseball._game_sim_cached(gm):
                continue
            _warm_status(phase="sim", at=gm.get("matchup") or gm.get("game_pk"))
            baseball._game_sim(gm)       # the expensive bit, done off the click
            warm = sum(1 for x in todo if baseball._game_sim_cached(x))
            _warm_status(phase="sim", warm=warm, at=None)
        except Exception as e:
            # The old bare `continue` is how a warmer that failed every game
            # looked exactly like one that was working: 0/9 forever with the
            # errors thrown away. Still continue -- one broken game must not
            # strand the other eight -- but the LAST error travels to the bar.
            _warm_status(err=f"{gm.get('matchup') or gm.get('game_pk')}: "
                             f"{type(e).__name__}: {e}"[:300],
                         err_ts=time.time())
            errlog.note("WARM-game-sim", e,
                        path=str(gm.get("matchup") or gm.get("game_pk")))
            continue
    # Sim writes that failed (a full data disk, most likely) surface the same
    # way; without this the sims complete, land nowhere, and the count reads 0.
    dh = getattr(baseball, "sim_disk_health", lambda: None)()
    if dh:
        _warm_status(err=f"sim cache write failed: {dh}"[:300],
                     err_ts=time.time())
    _warm_status(phase="idle", at=None)
    return True


def _warm_tick():
    """One pass of the warmer: sims first, board freshness second.

    The old order rebuilt the slate before warming, in the same thread -- so
    whenever the board build ran long (it waits on the one-heavy-build gate,
    which the nightly season sim can hold for the better part of an hour) the
    expensive game sims silently queued behind it and the bar froze at 0/N
    with no explanation. Sims need only SOME board naming today's games, not a
    fresh one, so they go first; the rebuild still happens, labelled, after."""
    key = _warm_pick_key()
    if key is None:
        return                        # window mode and nobody's looking
    date, season = key
    warmed = _warm_game_sims(date, season)
    _, age = baseball.stale_slate(date, season, max_age=None)
    # Rebuild just BEFORE it expires, so a user who returns at any moment
    # finds a board that is fresh rather than one that is merely recent.
    if age is None or age >= baseball._SLATE_TTL - 90:
        _warm_status(phase="board", date=date, at=None)
        kicked = False
        with _slate_lock:
            if key not in _slate_inflight:
                _slate_inflight.add(key)
                kicked = True
        if kicked:
            try:
                baseball.analyze_slate(date, season)
            except Exception as e:
                _warm_status(err=f"board build: {type(e).__name__}: {e}"[:300],
                             err_ts=time.time())
                errlog.note("WARM-board-build", e)
            finally:
                with _slate_lock:
                    _slate_inflight.discard(key)
        if not warmed:                # cold boot: board just arrived, use it
            _warm_game_sims(date, season)
    _warm_status(phase="idle", at=None)


def _start_slate_warmer():
    if baseball.MLB_SIMS_PAUSED:
        # The season switch: no warmer thread at all, and the status file says
        # so, so /api/warm reads "paused" rather than "stalled" on every poll.
        _warm_status(phase="paused", at=None, err=None)
        return
    if _WARM_WINDOW <= 0:
        return

    def _loop():
        while True:
            time.sleep(60)
            try:
                _warm_tick()
            except Exception as e:
                # A warmer must never take the app down -- but a warmer that
                # dies every tick must not be indistinguishable from one that
                # is working. Record, then keep going.
                try:
                    _warm_status(err=f"tick: {type(e).__name__}: {e}"[:300],
                                 err_ts=time.time())
                except Exception as _e:
                    errlog.note("APP-loop", _e)

    threading.Thread(target=_loop, daemon=True).start()


# A healthy build sits near 0.96 career coverage. Below this the roster
# hydration came back partial and the projection is tracking record, not talent.
_MIN_CAREER_FRAC = float(os.environ.get("VIGIL_MIN_CAREER_FRAC") or 0.70)

# The deep run ON THIS BOX. Measured 2026-09-05 08:56 ET: the "run deep sim"
# button started the season sim while the warmer's slate child was mid-build,
# and the instance was gone inside a minute -- the last job row is that
# slate's start with no end, the next is a fresh boot 67s later; no ledger
# entry, because a kill leaves none. Two things let it happen. The run never
# took HEAVY_BUILD, so the comment claiming it "can never race" the slate
# was wrong. And Render's cgroup quota is exactly one core (read back from
# the snapshot at 09:57 ET: host_cpus 16, cgroup_cpu "100000 100000",
# auto_workers 1), so the pool sized itself to ONE worker and took the
# inline path: 4,000 seasons of pure Python inside the web worker that also
# owns every background job, niced 10 by the sim's own initializer, on the
# same core as the slate child. run_deep now isolates even a one-worker run
# in a child. The cap below is for a bigger box: DEPLOY.md measures 336 MB
# PSS at one worker and 613 MB at two, beside ~330 MB of web workers, so two
# is the most a 2 GB plan carries. VIGIL_SIM_WORKERS still overrides.
_DEEP_SERVER_WORKERS = 2
# The deep NFL season on the server, measured on ONE worker the way it runs
# here (workers=1, a niced child): 225 ms a season with 192 games left plus the
# bracket (2026-10-16, review_opus/r7_season_cost.py), ~320 ms with a full
# schedule left -- so 1,000 seasons is ~4-5 minutes of the one-core quota on
# that box and more on Render's. (The first version said 2,000 seasons was
# "three minutes on one worker", reading a four-core wall time as per-core; it
# was ~7.5-11 minutes.) 1,000 seasons puts a Super Bowl share's Monte Carlo SE
# under 1.4 points; the PC, which takes the job whenever it is on, runs 4,000.
_NFL_DEEP_SERVER_SEASONS = 1000
# How long the PC gets to answer a deep request before the server runs the
# job itself (gated and capped). pc_loop cycles every 10 min and the desktop
# run is minutes, so 45 min means "not delivering", not "slow".
_DEEP_PC_WAIT_S = 45 * 60


def _deep_workers():
    import deep_season
    n = deep_season.default_workers()
    if os.environ.get("VIGIL_SIM_WORKERS"):
        return n                            # an explicit override is trusted
    return max(1, min(n, _DEEP_SERVER_WORKERS))


def _deep_pc_first(key="mlb_deep"):
    """Should this run be handed to the PC? True stamps the request marker
    (once -- re-stamping is a no-op while it is pending) and means: do not
    run here. The PC can only add speed: with it off, or a request it has not
    answered inside _DEEP_PC_WAIT_S, the server runs the job itself."""
    import deep_cache
    if _pc_status().get("state") not in ("on", "behind"):
        return False
    pending = deep_cache.pc_pending(key)
    if pending is not None and time.time() - pending > _DEEP_PC_WAIT_S:
        return False                        # asked, not delivered: our turn
    deep_cache.request_pc(key)
    return True


def _register_deep_sims():
    """Register the heavy season sims and load the persisted MLB result.

    Runs in EVERY worker, not just the background owner. Registration only
    fills a dict with closures -- the expensive part is running them, and that
    stays with the owner's scheduler. What registration buys the other workers
    is correctness: the rerun button, the status poll and the deep board all
    land on whichever worker gunicorn picks, and a worker with an empty job
    table answered them with "started: false", "running: false" and a 409 --
    which is how "I hit rerun now and nothing happens" happened 2 clicks in 3."""
    import deep_cache
    if "mlb_deep" in deep_cache._jobs:      # already registered in this worker;
        return                              # re-registering would blank a live job's running flag

    def run_mlb():
        import deep_season
        import jobs
        season = str(clock.today_et().year)
        # The PC builds the same payload with the same function on cores the
        # health probe does not live on. Nightly or button, ask it first.
        if _deep_pc_first("mlb_deep"):
            return deep_cache.DEFERRED
        # Capture the profiles this run actually used, so the day's history is
        # diffed against the same rosters the numbers came from rather than a
        # second fetch that may have moved underneath us.
        profs = {}
        workers = _deep_workers()
        # One heavy build at a time -- the slate child holds this same gate,
        # so the two can no longer overlap -- and a timeline row that names
        # the pool size, so the next restart is attributable from the ledger.
        with deep_cache.HEAVY_BUILD, jobs.timed(f"deep:mlb:w{workers}"):
            agg = deep_season.run_deep(season, n_seasons=4000, workers=workers,
                                       ret_profiles=profs)
        # Refuse to publish a run built on incomplete data. The roster call
        # hydrates season AND career stats together; career is what regresses a
        # player toward true talent. When that hydration comes back partial --
        # observed live, where the same code produced a materially different
        # board on the deployed host than on a workstation -- every rate is taken
        # at face value and the projection tracks each team's RECORD instead of
        # its talent. The board still renders, fully confident and wrong, which is
        # the worst way for this to fail. Returning None leaves the previous good
        # run in the cache rather than overwriting it with this one.
        q = agg.get("quality") or {}
        if q.get("career_frac", 0) < _MIN_CAREER_FRAC:
            app.logger.warning(
                "deep run REJECTED: career coverage %.0f%% (need %.0f%%), "
                "%d/%d teams ok - keeping the previous board",
                100 * q.get("career_frac", 0), 100 * _MIN_CAREER_FRAC,
                q.get("teams_ok", 0), q.get("teams", 0))
            return None
        _deep["agg"] = agg
        _deep["season"] = season
        # Snapshot + attribution. Best-effort by design: the deep run is the
        # product, and a history failure must never cost the night's numbers.
        try:
            import deep_history
            deep_history.build_day(agg, season, profs)
        except Exception as _e:
            errlog.note("APP-run_mlb", _e)
        # Futures snapshot + market-coherence flags: write down what the model
        # AND both venues said tonight, so October grades against a record
        # instead of a memory. Same best-effort rule.
        try:
            import coherence
            coherence.snapshot(season)
        except Exception as _e:
            errlog.note("APP-run_mlb-2", _e)
        # Refresh the umpire zone table off the season's finished games. Same
        # best-effort rule; a stale table is a slightly old tendency, a failed
        # deep run is the night's numbers.
        try:
            import ump_build
            t = ump_build.build()
            if t:
                ump_build.save(t)
        except Exception as _e:
            errlog.note("APP-run_mlb-3", _e)
        return {"agg": agg, "season": season}

    # The nightlies below ran INLINE in the background owner's scheduler
    # thread -- a web worker -- with no hand-off to the PC, and the PC re-runs
    # a key only once the server's copy is 19 h old, so the server's
    # midnight-ET pass ran most of them itself every night (Fable's
    # server-memory review, 2026-10-29). Now: the PC first (the request marker
    # makes them due on its next cycle), and with the PC off -- or 45 minutes
    # without a delivery -- one niced child under the heavy-build gate, the
    # way the pro seasons and the matchup jobs already run.
    def _pc_or_child(key, module, func, *args, **kwargs):
        if _deep_pc_first(key):
            return deep_cache.DEFERRED
        import jobs
        with deep_cache.HEAVY_BUILD, jobs.timed(f"deep:{key}"):
            return deep_cache.run_child(module, func, *args, **kwargs)

    def run_f1():
        return _pc_or_child("f1", "racing_sim", "sim_f1", 3000)

    def run_nascar():
        return _pc_or_child("nascar", "racing_sim", "sim_nascar", 3000)

    def run_pro(league):
        def run():
            return _pc_or_child(league, "pro_sim", "project", league, 4000)
        return run

    def run_nfl_season():
        return _pc_or_child("nfl_season", "nfl_season", "run_season", n=4000)

    def run_cfb():
        return _pc_or_child("cfb", "cfb", "run_season", n=4000)

    def run_nfl_deep():
        """The play-by-play NFL season (nfl_deep_season): the PC first, one
        heavy build at a time, the quality gate before anything is published.
        None outside the season window, before any fetch."""
        import pro_sim
        if not pro_sim.in_season("nfl"):
            return None
        import jobs
        import nfl_deep_season
        import nfl_season as _ns
        season = _ns._season()
        if _deep_pc_first("nfl_deep"):
            return deep_cache.DEFERRED
        workers = _deep_workers()
        with deep_cache.HEAVY_BUILD, jobs.timed(f"deep:nfl:w{workers}"):
            agg = nfl_deep_season.run_deep(season, n_seasons=_NFL_DEEP_SERVER_SEASONS,
                                           workers=workers)
        # A run built on a play-by-play store missing finished games, or on
        # profiles with neither games nor a prior season, keeps the previous
        # board rather than publishing a confident wrong one.
        if not nfl_deep_season.publishable(agg):
            app.logger.warning("nfl deep run REJECTED by the quality gate: %s", agg.get("quality"))
            return None
        return agg

    def run_nhl_deep():
        """The NHL deep engine's season state (nhl_deep_data.update): the
        schedule merged, each newly finished game fetched once, cut into team
        units and added to the running counts, the profiles rebuilt. Light --
        a night's dozen games, the raw events dropped -- so it runs here as
        well as on the PC. None outside the season window, before any fetch."""
        import pro_sim
        if not pro_sim.in_season("nhl"):
            return None
        import nhl_deep_data
        return _pc_or_child("nhl_deep", "nhl_deep_data", "update",
                            nhl_deep_data.season_of(clock.today_et().isoformat()))

    def run_nba_deep():
        """The NBA deep engine's season state (nba_deep_data.update): the
        scoreboard for the days since the last run, each newly finished
        franchise game fetched once, checked against its final score, cut into
        team units and added to the running counts, the profiles rebuilt.
        Light -- a night's dozen games, the plays dropped -- so it runs here as
        well as on the PC. None outside the season window."""
        import pro_sim
        if not pro_sim.in_season("nba"):
            return None
        import nba_deep_data
        return _pc_or_child("nba_deep", "nba_deep_data", "update",
                            nba_deep_data.season_of(clock.today_et().isoformat()))

    def run_pro_season(league):
        """The NBA / NHL season through the real formats (pro_season_job):
        the PC first, then one niced child under the heavy-build gate -- the
        pair pricing is minutes of CPU, and nothing CPU-bound runs in a
        gunicorn worker. A run whose schedule or ratings fail the quality
        gate keeps the previous board. None outside the season window."""
        def run():
            import pro_sim
            if not pro_sim.in_season(league):
                return None
            import jobs
            import pro_season_job
            key = f"{league}_season"
            if _deep_pc_first(key):
                return deep_cache.DEFERRED
            with deep_cache.HEAVY_BUILD, jobs.timed(f"season:{league}"):
                payload = pro_season_job.run_isolated(league)
            if not pro_season_job.publishable(payload):
                app.logger.warning("%s season run REJECTED: %s", league, (payload or {}).get("quality"))
                return None
            return payload
        return run

    def run_nba_matchup():
        """The NBA matchup engine's season state (nba_matchup.run_job): last
        night's ESPN summaries cut into player-games, then the as-of book
        replayed with the committed fit (research/reports/nba_matchup.md) --
        what the Matchups tab's NBA board reads. The PC first; on the server
        one niced child under the heavy-build gate (~250 MB at its peak,
        measured; the first run backfills last season, ~12 minutes of
        fetches). None outside the season window."""
        import pro_sim
        if not pro_sim.in_season("nba"):
            return None
        if _deep_pc_first("nba_matchup"):
            return deep_cache.DEFERRED
        import nba_matchup
        with deep_cache.HEAVY_BUILD:
            return nba_matchup.run_job_isolated()

    def run_nba_dfs_proj():
        """The NBA DFS projections' simulation store for the owner's MT today (nba_dfs_proj.precompute: every man
        of the Matchups board's games, 50,000 seeded worlds). The DFS tab's web route only READS it
        (nba_dfs_proj.build). Rebuilt only when the board's inputs change (nba_dfs_proj.due). ONLY the PC builds
        it (its boards pass, nba_dfs_proj.pc_build; the owner 2026-12-05: everything on the PC, and 50,000 worlds
        are ~1.2 GB and minutes of CPU on a nine-game night): here a look, never a build (run_job simulates
        nothing)."""
        import pro_sim
        if not pro_sim.in_season("nba"):
            return None
        import nba_dfs_proj
        return nba_dfs_proj.run_job()

    def run_nfl_br():
        """The NFL Battle Royale draft table (nfl_br.build_table): the week's QB / RB / WR / TE DraftKings-points
        distributions and 2,000 joint worlds, read by the DFS tab's draft board. The PC builds it off the
        tournament engine's worlds (nfl_br.pc_build in its boards pass); here, with the PC off, one niced child
        under the heavy-build gate runs the WEAKER legacy simulator and the table says so. Every 6 h at
        most, and never over an ENGINE table younger than 36 h (nfl_br.server_due: the PC holds its rebuild
        through every slate build window)."""
        import pro_sim
        if not pro_sim.in_season("nfl"):
            return None
        import nfl_br
        if not nfl_br.server_due():
            return {"fresh": True, "built": time.time()}
        if _deep_pc_first("nfl_br"):
            return deep_cache.DEFERRED
        with deep_cache.HEAVY_BUILD:
            return nfl_br.run_job()

    def run_nfl_matchup():
        """The NFL matchup data (matchups.nfl_data_job -> nfl_matchup_data.refresh):
        nflverse's play-by-play, participation and FTN charting for the current
        season (and the previous one until October), re-downloaded only when
        upstream's Last-Modified moved, cut into the compact per-season store
        the matchup profiles read, the two seasons before backfilled once. The
        PC first; on the server one niced child under the heavy-build gate.
        None outside the season window."""
        import pro_sim
        if not pro_sim.in_season("nfl"):
            return None
        if _deep_pc_first("nfl_matchup"):
            return deep_cache.DEFERRED
        import matchups
        with deep_cache.HEAVY_BUILD:
            return matchups.job_isolated("matchups", "nfl_data_job")

    def run_model_trust():
        """Re-measure how far each sport's model may depart from the market, by
        replaying point-in-time history. Stores the fitted blend weights."""
        import model_trust
        if _pc_or_child("model_trust", "model_trust", "refresh") is deep_cache.DEFERRED:
            return deep_cache.DEFERRED        # the PC runs the full fit (pc_worker._mt)
        return model_trust.load()

    if not baseball.MLB_SIMS_PAUSED:
        # The season switch (baseball.MLB_SIMS_PAUSED, owner 2026-10-16): the
        # MLB nightlies are not registered at all, so the scheduler, the rerun
        # button and the PC request marker have nothing to run. Every other
        # sport's job registers exactly as before.
        deep_cache.register("mlb_deep", run_mlb)

    def run_nightly_extras():
        """The light nightly work that must run on the SERVER even when the PC
        worker delivered the heavy deep run (a fresh uploaded mlb_deep.pkl
        makes the daily scheduler skip run_mlb entirely): the futures
        coherence snapshot and the umpire table write into the repo directory
        and the GitHub history flow, which the PC's artifact sync doesn't
        carry. Cheap (fetch + write), idempotent per date, so running it on a
        night run_mlb ALSO ran costs nothing."""
        season = str(clock.today_et().year)
        try:
            import coherence
            coherence.snapshot(season)
        except Exception as _e:
            errlog.note("APP-extras-coherence", _e)
        try:
            import ump_build
            t = ump_build.build()
            if t:
                ump_build.save(t)
        except Exception as _e:
            errlog.note("APP-extras-ump", _e)
        return {"at": time.time()}
    if not baseball.MLB_SIMS_PAUSED:
        deep_cache.register("mlb_nightly_extras", run_nightly_extras)
    deep_cache.register("f1", run_f1)
    deep_cache.register("nascar", run_nascar)
    deep_cache.register("nfl_season", run_nfl_season)
    deep_cache.register("nfl_deep", run_nfl_deep)
    deep_cache.register("nhl_deep", run_nhl_deep)
    deep_cache.register("nba_deep", run_nba_deep)
    # Every six hours, not once a night: the replay never takes in games on the
    # owner's Mountain-time today (nba_matchup._entries -- a board for a date the
    # book holds is refused), and the nightly slot fires just after ET midnight,
    # 22:00 MT, while it is still today in MT. Run once a night, Friday's games
    # would enter the book only on Saturday night and Saturday's board would
    # read a book a day behind. The rebuild is ~4 s of CPU (measured 3.9 s, two
    # seasons), so four runs a day cost little and the book is current by 6 am MT.
    deep_cache.register("nba_matchup", run_nba_matchup, max_age=6 * 3600, cadence="age")
    # Every ten minutes a look, a build only when the board's inputs moved (nba_dfs_proj.due).
    deep_cache.register("nba_dfs_proj", run_nba_dfs_proj, max_age=10 * 60, cadence="age")
    deep_cache.register("nfl_br", run_nfl_br, max_age=30 * 60, cadence="age")
    deep_cache.register("nfl_matchup", run_nfl_matchup)
    deep_cache.register("nba_season", run_pro_season("nba"))
    deep_cache.register("nhl_season", run_pro_season("nhl"))
    deep_cache.register("cfb", run_cfb)
    deep_cache.register("model_trust", run_model_trust)
    # The NFL's roster-aware projection (pro_sim) still runs for /api/pro/nfl;
    # it returns None outside its season window before fetching anything. The
    # NBA and NHL are played through their real formats by nba_season /
    # nhl_season above (pro_sim's 8-seed bracket had no play-in, no wildcards
    # and its futures were matched to series Kalshi does not list).
    deep_cache.register("nfl", run_pro("nfl"))
    # The MLB deep run is read from disk on first use: every reader calls
    # _deep_refresh() before it reads _deep. Loading it here put a several-MB
    # copy in every worker at boot, MLB paused or not (Fable's review, 2026-10-29).


def _deep_refresh():
    """Adopt a newer on-disk deep run into this worker's memory.

    The nightly saves in whichever worker ran it; every other worker's copy
    would serve yesterday's board forever without this. One os.stat when
    nothing changed; the multi-MB unpickle only when the file really moved."""
    import deep_cache
    try:
        m = os.stat(deep_cache._path("mlb_deep")).st_mtime
    except OSError:
        return
    if _deep.get("mtime") == m and _deep.get("agg"):
        return
    payload, _ts = deep_cache.load("mlb_deep")
    if payload:
        _deep["agg"] = payload.get("agg")
        _deep["season"] = payload.get("season")
        _deep["mtime"] = m


def _init_deep_sims():
    """Owner-only: restore the run history and start the nightly scheduler.
    (Job registration happens in every worker via _register_deep_sims.)"""
    import deep_cache
    _register_deep_sims()
    # This host has no persistent disk, so the deep cache starts empty after every
    # restart and redeploy. Pull the repo's copy of the run history back before
    # the scheduler starts, so a restart doesn't silently empty the calendar.
    # Best-effort: a failure here leaves the app exactly as it was.
    def _restore_history():
        try:
            import deep_history
            deep_history.restore_from_github()
        except Exception as _e:
            errlog.note("APP-restore_history", _e)
    threading.Thread(target=_restore_history, daemon=True).start()
    # The scheduler alone decides when heavy work runs, and it runs it one job at
    # a time after a startup grace period. There used to be an eager warm-up loop
    # here that fired four uncached season sims immediately -- on a fresh instance
    # every job is stale, so it raced the scheduler and stacked sims on top of a
    # container that was still being health-checked. The scheduler already picks
    # these up; it just does it without taking the instance down.
    deep_cache.start_scheduler()


_PROBE_PATHS = ("/healthz", "/robots.txt")


@app.before_request
def _bootstrap_recorder():
    # Platform probes must NOT trigger the bootstrap. The health check is the
    # first request a fresh instance ever sees, so hanging the recorders and the
    # sim scheduler off it means the probe pays for all of it -- and if that
    # exceeds the platform's timeout the instance is killed and restarted before
    # it can finish, forever. Probes stay a static 200; the first REAL request
    # starts the background work.
    if request.path in _PROBE_PATHS:
        return
    _ensure_recorder()


@app.route("/")
def index():
    # Cache-bust static assets by their on-disk mtime, so a `git pull` alone
    # busts the cache (no server restart needed), and tell the browser not to
    # cache the page itself, so a reload always pulls the latest UI.
    resp = Response(render_template("index.html", v=_asset_version()))
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return resp


@app.route("/sw.js")
def service_worker():
    # Served from root so the service worker's scope covers the whole app. Never
    # cache the SW script itself, so a new version is picked up on next load.
    resp = app.send_static_file("sw.js")
    resp.headers["Content-Type"] = "application/javascript"
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return resp


@app.route("/api/simulate/price")
def api_simulate_price():
    """Monte Carlo a commodity forward; return the outcome distribution."""
    import simulate
    import commodities
    kind = "commodity"
    key = request.args.get("key") or next(iter(commodities.COMMODITIES))
    try:
        horizon = float(request.args.get("horizon", 60))
        th = request.args.get("threshold")
        threshold = float(th) if th not in (None, "", "null") else None
        direction = request.args.get("direction", "above")
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    try:
        spot = commodities.get_spot(key)
        candles = commodities.get_candles(key)  # daily -> horizon in days
    except Exception as e:
        return jsonify({"error": f"feed failed: {e}"}), 502
    n = tiers.cap_sims(_tier(), request.args.get("sims", 20000))
    res = simulate.price_sim(spot, candles, horizon, n=n,
                             threshold=threshold, direction=direction)
    res["kind"] = kind
    res["key"] = key
    return jsonify(res)


@app.route("/api/simulate/game")
def api_simulate_game():
    """Simulate a baseball game many times -> win %, totals, blowout/shutout."""
    import simulate
    date = request.args.get("date") or clock.today_et().isoformat()
    try:
        game_pk = int(request.args["game_pk"])
    except (KeyError, ValueError):
        return jsonify({"error": "game_pk required"}), 400
    try:
        games = baseball.analyze_slate(date, date[:4])
    except Exception as e:
        return jsonify({"error": str(e)}), 502
    g = next((x for x in games if x["game_pk"] == game_pk), None)
    if not g:
        return jsonify({"error": "game not found"}), 404
    n = tiers.cap_sims(_tier(), request.args.get("sims", 20000))
    res = simulate.game_sim(g["exp_runs_home"], g["exp_runs_away"], n=n)
    res.update(matchup=g["matchup"], home=g["home_name"], away=g["away_name"])
    # When lineups are posted, also run the full player-level base-running sim
    # (per-batter hits/HR/SB/DK points, speed + steals) and attach it.
    if (g.get("props") or {}).get("batters_home") or (g.get("props") or {}).get("batters_away"):
        try:
            import mlb_sim
            res["player_sim"] = mlb_sim.summary(mlb_sim.simulate(g, min(8000, n)), g=g)
        except Exception as _e:
            errlog.note("APP-api_simulate_game", _e)
    return jsonify(res)


@app.route("/api/simulate/weather")
def api_simulate_weather():
    import simulate, weather_markets
    city = request.args.get("city", "nyc")
    want_date = request.args.get("date")
    try:
        data = weather_markets.get_city(city)
    except Exception as e:
        return jsonify({"error": str(e)}), 502
    evs = data.get("events") or []
    ev = next((e for e in evs if e.get("date") == want_date), None) if want_date else None
    if ev is None:
        ev = evs[0] if evs else None
    if not ev or not ev.get("model"):
        return jsonify({"error": "no forecast available"}), 404
    m = ev["model"]
    th = request.args.get("threshold")
    threshold = float(th) if th not in (None, "", "null") else None
    n = tiers.cap_sims(_tier(), request.args.get("sims", 20000))
    res = simulate.temp_sim(m["mean"], m["sigma"], n=n, threshold=threshold,
                            direction=request.args.get("direction", "above"))
    res.update(city=data["city"], date=ev["date"], forecast_high=m["forecast_high"])
    return jsonify(res)


@app.route("/api/dfs/slate")
def api_dfs_slate():
    """Tonight's DraftKings slate for a sport, straight from DK's public lobby —
    salaries, roster slots and the game/bout key, plus the posted contests (entry
    fee, field size, prize pool) so the contest sim's parameters match the contest
    you're entering. Removes the hand-pasted CSV step entirely.

    ?sport=ufc|mlb|nfl|nba|nhl|golf|nascar|f1|soccer|lol
    ?dg=<draft_group_id>   pick a specific slate (default: the soonest, biggest)
    ?exclude=Dulatov vs Turman,...  drop a postponed game/bout DK hasn't pulled"""
    import dk
    sport = (request.args.get("sport") or "ufc").lower()
    if sport not in dk.SPORTS:
        return jsonify({"error": f"unknown sport (have: {', '.join(sorted(dk.SPORTS))})"}), 400
    dg = request.args.get("dg")
    excl = [s.strip() for s in (request.args.get("exclude") or "").split(",") if s.strip()]
    try:
        s = dk.slate_for(sport, draft_group_id=(int(dg) if dg else None), exclude_games=excl)
    except Exception as e:
        return jsonify({"error": f"dk slate failed: {e}"}), 502
    if not s:
        import dk_relay
        if dk_relay.refused_recently():
            # "no slate posted" over a slate DraftKings was showing the owner was the old answer to a refusal
            # (2026-11-28): say what happened, and that the PC relays the pool (dk_relay): its watcher asks every 15 s
            # (pc_worker.watch_main, 2026-12-04; the 5-minute boards pass before that)
            pc = _pc_status()
            return jsonify({"error": "DraftKings refused this server's request for the player pool. "
                                     + ("Your PC fetches it for the server within about a minute; try again then."
                                        if (pc or {}).get("state") not in (None, "off") else
                                        "Your PC relays it when it is on; until then paste DraftKings' salary CSV.")}), 503
        # a timeout or a 5xx is no refusal (it records nothing for the PC since 2026-12-04, dk.read_failure_kind)
        # and no "nothing posted" either: DraftKings said nothing
        last = dk.last_failure(dk._DRAFTABLES.format(dg=int(dg))) if dg else None
        if (last or {}).get("kind") == "unanswered":
            return jsonify({"error": f"DraftKings did not answer this server's request for the player pool "
                                     f"({last['why']}); try again in a minute.", "unanswered": True}), 502
        return jsonify({"error": f"no DraftKings slate posted for {sport} right now"}), 404
    return jsonify(s)


@app.route("/api/pc/nba/recalc")
def api_pc_nba_recalc():
    """The NBA injury watch's recalculations the PC owes (nba_dfs_live.pending_requests: each date's newest request,
    its payload and signature). The PC's NBA lane plays them at 50,000 worlds and uploads the result and a small
    summary through /api/art/upload; the server never simulates them (2026-12-05). `alt`: the owner's second minutes
    model for the nights he switched it on (nba_dfs_live.alt_requests), played only after every one of those. Token
    door only."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import nba_dfs_live
    try:
        alt = nba_dfs_live.alt_requests()
    except Exception as e:                       # the optional model never costs the PC an injury recalculation
        errlog.note("NBALIVE-alt", e)
        alt = []
    return jsonify({"requests": nba_dfs_live.pending_requests(), "alt": alt})


@app.route("/api/dk/relay/wanted")
def api_dk_relay_wanted():
    """The PC's boards pass asks which DraftKings reads this server was refused (dk_relay). Token door only."""
    import dk_relay
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    return jsonify({"wanted": dk_relay.wanted(), "refresh_s": dk_relay.REFRESH_S})


@app.route("/api/dk/relay", methods=["POST"])
def api_dk_relay_put():
    """The PC's copy of one refused DraftKings read: gzipped JSON, its url in X-Relay-Url (checked against
    dk_relay's patterns, the size before and after inflating, an object). Token door only."""
    import dk_relay
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    if (request.content_length or 0) > dk_relay.MAX_BODY:
        return jsonify({"error": "too large"}), 413
    try:
        ok, why = dk_relay.put(request.headers.get("X-Relay-Url") or "", request.get_data(cache=False))
    except OSError as e:
        errlog.note("DK-relay-put", e)
        return jsonify({"error": f"store failed: {type(e).__name__}"}), 502
    return jsonify({"ok": True}) if ok else (jsonify({"error": why}), 400)


@app.route("/api/dfs/slates")
def api_dfs_slates():
    """Every DraftKings slate posted for a sport, soonest first, with how many
    contests each carries: the contest picker's first step (sport -> slate ->
    contest), so the builder is fed from the contest you are entering."""
    import dk
    sport = (request.args.get("sport") or "ufc").lower()
    if sport not in dk.SPORTS:
        return jsonify({"error": f"unknown sport (have: {', '.join(sorted(dk.SPORTS))})"}), 400
    try:
        sl = dk.slates(sport)
        counts, top, top_name = {}, {}, {}
        for c in dk.contests(sport):
            k = str(c.get("draft_group_id"))
            counts[k] = counts.get(k, 0) + 1
            pool = float(c.get("prize_pool") or 0)
            if pool > top.get(k, -1.0):
                top[k], top_name[k] = pool, c.get("name") or ""
    except Exception as e:
        return jsonify({"error": f"dk lobby failed: {e}"}), 502
    # top_pool / top_name: the richest contest, so the tab's Build list can say
    # which classic slates the PC will build ($1M+ only) and name the
    # Millionaire; auto: what the PC builds on its own (_tourney_auto)
    rows = [dict(x, n_contests=counts.get(str(x["draft_group_id"]), 0),
                 top_pool=top.get(str(x["draft_group_id"]), 0.0),
                 top_name=top_name.get(str(x["draft_group_id"]), ""))
            for x in sl]
    auto = _tourney_auto(rows) if sport == "nfl" else {}
    for r in rows:
        r["auto"] = auto.get(r["draft_group_id"])
    if sport == "nba":
        # the lobby drops a classic slate at its first tip; the NBA tab's picker (late=1) keeps it, in progress, until
        # its last game starts so late swap stays reachable (nba_dfs.late_swap_slates, 2026-12-05). Every NBA read
        # remembers the lobby's classic slates; only the NBA tab asks for the kept ones (the DFS card's contest picker
        # has nothing to enter on a started slate).
        try:
            import nba_dfs
            if request.args.get("late"):
                rows = nba_dfs.late_swap_slates(rows) + rows
            else:
                nba_dfs.remember_slates(rows)
        except Exception as e:
            errlog.note("NBADFS-seen", e)
    return jsonify({"sport": sport, "slates": rows})


@app.route("/api/dfs/contests")
def api_dfs_contests():
    """Every contest on one slate, richest first, plus the slate's shape
    (Showdown or Classic, pool size): the picker's second step."""
    import dk
    sport = (request.args.get("sport") or "ufc").lower()
    if sport not in dk.SPORTS:
        return jsonify({"error": "unknown sport"}), 400
    try:
        dg = int(request.args.get("dg") or 0)
    except ValueError:
        dg = 0
    if not dg:
        return jsonify({"error": "dg (draft group) required"}), 400
    try:
        rows = dk.contests(sport, draft_group_id=dg)
        shape = dk.slate_shape(dg, sport=sport)
    except Exception as e:
        return jsonify({"error": f"dk lobby failed: {e}"}), 502
    return jsonify({"sport": sport, "draft_group_id": dg, "contests": rows,
                    "shape": shape or {}})


@app.route("/api/dfs/contest")
def api_dfs_contest():
    """One contest's payout table and field cap from DK's contest endpoint:
    what fills entries / entry $ / 1st $ / pool $ and the GPP-or-double-up
    switch in the builder."""
    import dk
    try:
        cid = int(request.args.get("id") or 0)
    except ValueError:
        cid = 0
    if not cid:
        return jsonify({"error": "id (contest) required"}), 400
    try:
        c = dk.contest_detail(cid)
    except Exception as e:
        return jsonify({"error": f"dk contest failed: {e}"}), 502
    if not c:
        import dk_relay
        url = dk._CONTEST.format(cid=cid)
        # Three different failures, three answers (2026-12-04: every failure was a "refusal", so a contest
        # DraftKings had closed read as refused). DraftKings' own 4xx is the newest word on this url and wins over
        # an older standing refusal; only a 403/429 is a refusal (dk.read_failure_kind); no answer is said so.
        last = dk.last_failure(url) or {}
        if last.get("kind") != "answered" and dk_relay.refused(url):
            # a refused read is not a closed contest (2026-12-04: the UFC picker told the owner an open $300K
            # Throwdown did not exist); say what happened, and that the PC relays it, as the slate route does
            pc = _pc_status()
            return jsonify({"error": "DraftKings refused this server's request for the contest (it did not say the "
                                     "contest is closed). "
                                     + ("Your PC fetches it for the server within about a minute; pick the contest "
                                        "again then." if (pc or {}).get("state") not in (None, "off") else
                                        "Your PC relays it when it is on; until then type the entries, fee and "
                                        "prizes in."),
                            "refused": True}), 503
        if last.get("kind") == "unanswered":
            return jsonify({"error": f"DraftKings did not answer this server's request for the contest "
                                     f"({last['why']}); pick the contest again in a minute.",
                            "unanswered": True}), 502
        return jsonify({"error": "DraftKings has no such contest (or it has closed)"}), 404
    return jsonify(c)


_TOURNEY_REQ = "tourney_requests"      # the tab's Build queue, a json beside the boards
_TOURNEY_CL_MIN_POOL = 1_000_000       # pc_worker._CL_MIN_POOL: classic boards only for $1M+ contests
_TOURNEY_SD_MIN_POOL = 500_000         # pc_worker._SD_MIN_POOL: the showdowns it builds on its own


def _tourney_auto(slates, now=None):
    """{dg: "main" | "showdown"} for the slates the PC builds on its own, by
    pc_worker's own rules (importing pc_worker would point this server's
    stores at the PC's folders): the Sunday main slate (dk.main_slate, the
    one rule both read: the untagged classic of eight-plus games, the NEAREST
    week's, with a $1M+ contest to build against -- the most games across
    weeks named next Sunday's slate "main" from 2026-10-24, and the owner's
    Build went to it) and every showdown whose richest contest clears
    _TOURNEY_SD_MIN_POOL. The tab lists these first. Rows carry top_pool
    (api_dfs_slates); `now` is the clock (epoch), for the guards."""
    import dk
    out = {}
    m = dk.main_slate(slates, now=now)
    if m and (m.get("top_pool") or 0) >= _TOURNEY_CL_MIN_POOL:
        out[m["draft_group_id"]] = "main"
    for s in slates:
        if s.get("games") == 1 and s.get("contest_type") == 96 and (s.get("top_pool") or 0) >= _TOURNEY_SD_MIN_POOL:
            out[s["draft_group_id"]] = "showdown"
    return out


_TOURNEY_ATTEMPTS = "tourney_attempts"  # the PC's last failed try at a slate, beside the queue
_TOURNEY_REQ_TTL_S = 3 * 86400          # a request whose slate's start is unknown lives three days
_TOURNEY_REQ_MAX_S = 8 * 86400          # ... and none outlives the boards it asks for (boardshare._KEEP_LONG_S)
_TOURNEY_LOCK_GRACE_S = 30 * 60         # the PC builds nothing half an hour past a slate's start


def _tourney_req_live(r, now):
    """Is a Build request still owed? Until its slate's start (recorded when
    it was queued) plus half an hour -- a Monday Build for Sunday used to
    vanish on Thursday, unbuilt and unexplained (the Fable review,
    2026-10-28) -- or three days where the start is unknown; never past
    eight."""
    ts = r.get("ts") or 0
    if ts < now - _TOURNEY_REQ_MAX_S:
        return False
    st = r.get("starts_ts")
    if st:
        return now <= float(st) + _TOURNEY_LOCK_GRACE_S
    return ts >= now - _TOURNEY_REQ_TTL_S


def _tourney_json(name):
    """One of the Build queue's json files ({} when absent or unreadable)."""
    import boardshare
    try:
        with open(boardshare._path(name, "json")) as fh:
            return json.load(fh) or {}
    except OSError:
        return {}
    except Exception as e:
        errlog.note("TOURN-req-read", e, path=name)
        return {}


def _tourney_json_save(name, obj):
    """Write one of the Build queue's json files atomically; False on failure."""
    import boardshare
    import tempfile
    try:
        os.makedirs(boardshare._DIR, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=boardshare._DIR, suffix=".tmp")
        with os.fdopen(fd, "w") as fh:
            json.dump(obj, fh)
        os.replace(tmp, boardshare._path(name, "json"))
        return True
    except Exception as e:
        errlog.note("TOURN-req-write", e, path=name)
        return False


def _tourney_requests():
    """{dg: {sport, kind, ts, label}} the owner has asked the PC to build."""
    return _tourney_json(_TOURNEY_REQ)


def _tourney_pending():
    """Requests no board has answered yet: no board for that slate, or the
    board is older than the ask, and still owed (_tourney_req_live). The PC
    builds these first; the tab shows 'queued' until the board lands, and
    the PC's last failed try at THIS request (`attempt`: when, and why it
    could not build) beside it -- a request the PC could not build used to
    read 'queued' with nothing more, for days (week 8's main slate, queued
    2026-10-24 while week 7 was still the calendar's week)."""
    out = []
    now = time.time()
    tries = _tourney_json(_TOURNEY_ATTEMPTS)
    for dg, r in sorted(_tourney_requests().items(), key=lambda kv: kv[1].get("ts") or 0):
        if not _tourney_req_live(r, now):
            continue
        if (_tourney_built_ts(r.get("sport") or "nfl", dg, pick=bool(r.get("pick"))) or 0) >= (r.get("ts") or 0):
            continue
        try:
            row = dict(r, dg=int(dg))
        except (TypeError, ValueError):
            continue
        a = tries.get(str(dg))
        if isinstance(a, dict) and a.get("req_ts") == r.get("ts"):
            row["attempt"] = {"ts": a.get("ts"), "why": a.get("why")}
        out.append(row)
    return out


_TOURNEY_KINDS = ("cl", "sd")           # classic board first, then showdown


def _tourney_slate_start(sport, dg):
    """The slate's first kickoff (epoch) from DraftKings' lobby, or None."""
    import dk
    import nfl_dfs
    try:
        for sl in dk.slates(sport) or []:
            if int(sl.get("draft_group_id") or 0) == int(dg):
                return nfl_dfs.iso_ts(sl.get("starts"))
    except Exception as e:
        errlog.note("TOURN-req-start", e)
    return None


def _tourney_last_attempt(dg, payload, queued):
    """The PC's latest failed try at this slate, for its card: within three
    days, newer than the board on show (or with none), and not the queued
    request's own (that one rides `queued_attempt`); else None."""
    a = _tourney_json(_TOURNEY_ATTEMPTS).get(str(dg))
    if not isinstance(a, dict) or (a.get("ts") or 0) < time.time() - _TOURNEY_REQ_TTL_S:
        return None
    if payload and (payload.get("built_ts") or 0) >= (a.get("ts") or 0):
        return None
    if queued and a.get("req_ts") == queued[0].get("ts"):
        return None
    return {"ts": a.get("ts"), "why": a.get("why"), "scheduled": not a.get("req_ts")}


_tourney_built = {}          # board file -> (mtime, built_ts), this worker's


def _tourney_built_ts(sport, dg, pick=False):
    """The built_ts of a slate's tournament board (either kind), or None, reading
    each board file once per version: the queue asks it of every live request on
    every poll of the tab, and a board is 0.5-1.2 MB of pickle (Fable's review).
    `pick`: the player picker's board of that slate (`..._pick`), which alone
    answers a picked request."""
    import boardshare
    for k in _TOURNEY_KINDS:
        name = f"{k}_tourney_{sport}_{dg}" + ("_pick" if pick else "")
        mt = boardshare.mtime(name)
        if mt is None:
            continue
        hit = _tourney_built.get(name)
        if hit and hit[0] == mt:
            return hit[1]
        payload, _age = boardshare.get(name, None)
        if payload:
            _tourney_built[name] = (mt, payload.get("built_ts"))
            return payload.get("built_ts")
    return None


def _classic_label(games, starts):
    """A classic board's name in the tab's lists: "Sunday main (11 games)" for the Sunday slate the PC builds on its own
    (dk.main_slate's size), else what the Build dropdown calls it, "3-game classic (Fri)". Every classic board said
    "Sunday main": Thanksgiving's three games, Saturday's two and Christmas's three all read as Sunday's Millionaire,
    and the owner took a build that had failed for one the name was blocking (2026-12-25)."""
    import datetime
    import clock
    import dk
    import nfl_dfs
    if not games:
        return "classic"
    ts = nfl_dfs.iso_ts(starts)
    day = datetime.datetime.fromtimestamp(ts, clock.ET).strftime("%a") if ts else None
    if day == "Sun" and games >= dk._MAIN_MIN_GAMES:
        return f"Sunday main ({games} games)"
    return f"{games}-game classic" + (f" ({day})" if day else "")


def _tourney_board(sport, dg, pick=False):
    """(payload, age) for a slate's tournament board of either kind (`pick`:
    the player picker's board of the slate)."""
    import boardshare
    for k in _TOURNEY_KINDS:
        payload, age = boardshare.get(f"{k}_tourney_{sport}_{dg}" + ("_pick" if pick else ""), None)
        if payload:
            return payload, age
    return None, None


def _json_finite(x):
    """The payload with every non-finite float (NaN, inf) as None. Flask
    writes a NaN as a bare `NaN`, which is not JSON: the browser's parse
    throws and the tab used to say "could not reach the server" (the Fable
    review of the Matchups tab, B5, 2026-10-23)."""
    if isinstance(x, float):
        import math
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _json_finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json_finite(v) for v in x]
    return x


@app.route("/api/matchups")
def api_matchups():
    """The offense-vs-defense matchup board the Matchups tab renders
    (static/matchups.js; the payload contract is the engines' shared shape --
    players, their profiles, the factors the model applied, every line with
    its probability band, Kalshi's quote and the fee-adjusted value).

    ?sport=nfl|nba&date=YYYY-MM-DD (the owner's Mountain-time day) -> the
    slate INDEX (every player's lines, no matrix); add &game=<id> for that
    game's full players. The engine never runs in this process: a stale or
    missing board for today or tomorrow is rebuilt in a niced child
    (matchups.board), and a past date serves what was published at the time."""
    import datetime
    import matchups
    sport = (request.args.get("sport") or "nfl").lower()
    if sport not in matchups.SPORTS:
        return jsonify({"status": "none", "why": f"matchups cover {', '.join(matchups.SPORTS)}"}), 400
    key = (request.args.get("date") or "").strip() or matchups.today_mt()
    try:
        key = datetime.date.fromisoformat(key).isoformat()
    except ValueError:
        return jsonify({"status": "none", "why": "date must be YYYY-MM-DD"}), 400
    gid = (request.args.get("game") or "").strip()
    if gid:
        if not (gid.isascii() and gid.isdigit() and len(gid) <= 20):
            return jsonify({"status": "none", "why": "game must be a game id"}), 400
        payload, age = matchups.game(sport, key, gid)
        if not payload:
            return jsonify({"status": "none", "sport": sport, "date": key, "game": gid,
                            "why": "That game's detail is not published yet - reload the slate."})
        if matchups.buildable(key) and matchups.started_piece(payload):
            return jsonify({"status": "none", "sport": sport, "date": key, "game": gid,
                            "why": "That game is under way or over: its players are off the list until their next "
                                   "game (in-game prices are not pre-game prices)."})
        out = _json_finite(dict(payload))
        out.update(status="ok", sport=sport, date=key, age_s=int(age or 0))
        if sport == "nfl":
            import nfl_projection
            out = nfl_projection.attach(out, nfl_projection.safe(nfl_projection.matchups, out))
        return jsonify(out)
    # Today's and tomorrow's boards (MT) drop the players of any game already under way
    # (its quotes are in-game); the next day's board takes over at midnight MT. A past
    # date serves its LAST publish as it is -- which can be a rebuild made during play,
    # so its quotes are not a pre-game record.
    payload, age, building = matchups.board(sport, key)
    if payload and matchups.buildable(key):
        payload, _gone = matchups.drop_started(payload)
    elif payload and key < matchups.today_mt():
        payload = dict(payload, notes=list(payload.get("notes") or []) + [
            "A past date shows its last publish, which can be a rebuild made during play: its quotes and EV are "
            "not a pre-game record."])
    if not payload:
        why = (f"Building the {sport.upper()} matchup board for {key} - usually under a minute, longer when "
               "another heavy build holds the server; this page checks again."
               if building else f"No {sport.upper()} matchup board was published for {key}.")
        return jsonify({"status": "none", "sport": sport, "date": key, "building": building, "why": why})
    out = _json_finite(dict(payload))
    out.update(status="ok", sport=sport, date=key, age_s=int(age or 0), building=building)
    if sport == "nfl":
        import nfl_projection
        out = nfl_projection.attach(out, nfl_projection.safe(nfl_projection.matchups, out))
    return jsonify(out)


@app.route("/api/dfs/tourney")
def api_dfs_tourney():
    """The DFS tournament board for one DraftKings showdown draft group
    (dfs_tourney): every legal lineup scored in every simulated world against
    the modelled field, ranked by how often it wins. Built ONLY on the
    owner's PC (numpy, gigabytes, minutes) and adopted here as a board named
    sd_tourney_<sport>_<dg> -- this route reads that pickle or says why there
    is none. It never computes: a one-core web worker must not be able to
    start a 200,000 x 60,000 matrix job.

    ?sport=nfl&dg=<draft_group_id>[&pick=1 -- the player picker's board]"""
    sport = (request.args.get("sport") or "nfl").lower()
    try:
        dg = int(request.args.get("dg") or 0)
    except ValueError:
        dg = 0
    picked = (request.args.get("pick") or "") in ("1", "true")
    pc = _pc_status()               # the light: "PC off" is the honest reason for no board
    if sport != "nfl":
        return jsonify({"status": "none", "sport": sport, "pc": pc,
                        "why": "the tournament runs for NFL slates so far"})
    if not dg:
        return jsonify({"status": "none", "pc": pc, "why": "dg (draft group) required"})
    queued = [r for r in _tourney_pending() if r["dg"] == dg and bool(r.get("pick")) == picked]
    queued_ts = queued[0].get("ts") if queued else None
    queued_attempt = queued[0].get("attempt") if queued else None
    payload, age = _tourney_board(sport, dg, pick=picked)
    last_attempt = _tourney_last_attempt(dg, payload, queued)
    picked_ts = None if picked else _tourney_built_ts(sport, dg, pick=True)
    if not payload:
        return jsonify({"status": "none", "sport": sport, "draft_group_id": dg, "pc": pc, "picked": picked,
                        "picked_built_ts": picked_ts,
                        "queued_ts": queued_ts, "queued_attempt": queued_attempt, "last_attempt": last_attempt,
                        "why": ("no build with your picks yet - pick players under Build on the PC and press "
                                "Build; the PC builds it first in its next cycle (the schedule never builds "
                                "one)" if picked else
                                "not built yet - on its own the PC builds the Sunday main slate "
                                "Saturday night and after Sunday's inactives, and the big showdowns "
                                "on game day (about four hours before kickoff, again in the last "
                                "hour); Build on the PC queues any slate")})
    out = dict(payload)
    out["status"] = "ok"
    out["age_s"] = int(age or 0)
    out["pc"] = pc
    out["queued_ts"] = queued_ts
    out["queued_attempt"] = queued_attempt
    out["last_attempt"] = last_attempt
    out["picked"] = picked
    out["picked_built_ts"] = picked_ts
    if out.get("kind") == "showdown" and isinstance(out.get("rules"), list):
        # the rules as they bound on this slate, the captain floor included (the stamp never named it); `rules` stays
        # the board's own stamp
        try:
            import nfl_dfs
            out["rules_display"] = list(out["rules"]) + nfl_dfs.sd_captain_floor_note(out.get("players"),
                                                                                      out.get("pick"))
        except Exception as e:
            errlog.note("APP-sd-floor", e, path=str(dg))
    import nfl_projection
    out = nfl_projection.attach(out, nfl_projection.safe(nfl_projection.tourney, out))
    return jsonify(out)


def _tourney_press(dg, kind, what):
    """One ledger row for every press of Build (or cancel) and what became of it, `TOURN-press`: on 2026-12-20 the owner
    sat for hours beside a classic slate his PC never picked up while a showdown went straight through, and nothing on
    the site could say whether that press had been queued, refused or taken back. Never whose names a pick holds (the
    ledger is pulled to a public branch)."""
    errlog.note("TOURN-press", msg=f"dg {dg} {kind}: {what}", path=str(dg))


_TOURNEY_SEEN = {}          # {dg: the newest request this worker handed the PC}: its ledger row is written once


@app.route("/api/dfs/tourney/request", methods=["POST"])
def api_dfs_tourney_request():
    """The tab's Build button: queue one slate for the PC. The PC reads the
    queue every cycle (10 minutes) and builds requests before anything else;
    a request is answered once a board newer than it arrives. The owner's
    ask, 2026-09-10: "let me have a button that will run it if I want."

    JSON body: {sport, dg, kind: showdown|classic, label, pick}, or {dg,
    cancel: true} to take a request back (the PC finishes a build it has
    started). `pick` (the player picker, nfl_dfs.pick_parse) is checked here
    against DraftKings' pool by arithmetic only -- names, DK's status, the
    roster shape, the salary -- and the PC checks Sleeper's side (projection,
    depth chart) when it builds; its refusal is the final word. One request
    per slate: the latest press, picked or not, replaces the one queued.

    A classic slate with no contest of _TOURNEY_CL_MIN_POOL is refused: the
    PC builds classic boards only against seven-figure contests
    (pc_worker._CL_MIN_POOL), so such a request answered "nothing to build"
    every cycle and sat in the queue for three days -- the 14-game Thu-Mon
    slate queued 2026-10-22 when the owner meant the Thursday showdown."""
    body = request.get_json(silent=True) or {}
    sport = (body.get("sport") or "nfl").lower()
    try:
        dg = int(body.get("dg") or 0)
    except (TypeError, ValueError):
        dg = 0
    if sport != "nfl" or not dg:
        return jsonify({"error": "sport nfl and dg (draft group) required"}), 400
    kind = "showdown" if (body.get("kind") or "") == "showdown" else "classic"
    reqs = _tourney_requests()
    now = int(time.time())
    pick, pick_names = None, None
    if not body.get("cancel") and body.get("pick"):
        import dk
        import nfl_dfs
        import simulate
        try:
            pp = nfl_dfs.pick_parse(body.get("pick"))
        except ValueError as e:
            _tourney_press(dg, kind, "refused - the player picks could not be read")
            return jsonify({"error": f"player picker: {e}", "pick_refused": True}), 400
        if pp:
            try:
                sl = dk.slate_for(sport, draft_group_id=dg)
            except Exception as e:
                errlog.note("TOURN-req-pick", e)
                sl = None
            if not sl:
                _tourney_press(dg, kind, "refused - DraftKings' pool for the player picks did not load")
                return jsonify({"error": "player picker: DraftKings' pool for this slate did not load; try again",
                                "pick_refused": True}), 502
            pk, why = nfl_dfs.pick_resolve(pp, simulate.parse_dk_csv(sl["csv"]), kind, board=True, queued=True)
            if why:
                _tourney_press(dg, kind, "refused - the player picks do not fit this slate")
                return jsonify({"error": f"player picker: {why}", "pick_refused": True}), 400
            # the request keeps the whole pick -- the names, and the owner's roster rules and portfolio caps
            # (2026-11-26) -- in its JSON shape; the PC parses it again (pc_worker._picked_builds)
            pick = nfl_dfs.pick_dump(pp)
            pick_names = nfl_dfs.pick_stamp(pk)
    replaced = bool(reqs.get(str(dg))) and _tourney_req_live(reqs[str(dg)], now)
    if body.get("cancel"):
        reqs.pop(str(dg), None)
    else:
        if kind == "classic":
            import dk
            try:
                # no contest on ANY slate is a lobby that did not answer (dk.contests swallows its own failure), never a
                # $0 slate: one timed-out read refused a classic Build ("the biggest is $0") while a showdown pressed in
                # the same minute was queued (reproduced 2026-12-25). A lobby that answered without this slate has
                # locked or pulled it: queued, it would be owed and refused every cycle for days
                pools = [float(c.get("prize_pool") or 0) for c in dk.contests(sport, draft_group_id=dg)]
                top = max(pools, default=None)
                if not pools and dk.contests(sport):
                    _tourney_press(dg, kind, "refused - DraftKings no longer lists this slate")
                    return jsonify({"error": "DraftKings no longer lists this slate (it has locked, or was pulled)"}), 400
            except Exception as e:
                errlog.note("TOURN-req-pool", e)
                top = None                     # the lobby blinked: let the PC decide
            if top is not None and top < _TOURNEY_CL_MIN_POOL:
                _tourney_press(dg, kind, f"refused - its biggest contest is ${top:,.0f}")
                return jsonify({"error": f"no contest on this slate has a ${_TOURNEY_CL_MIN_POOL:,.0f}+ prize pool "
                                         f"(the biggest is ${top:,.0f}); the PC builds classic boards only for those",
                                "min_pool": _TOURNEY_CL_MIN_POOL}), 400
        reqs[str(dg)] = {"sport": sport, "kind": kind, "ts": now,
                         "label": str(body.get("label") or "")[:120],
                         "starts_ts": _tourney_slate_start(sport, dg),
                         **({"pick": pick, "pick_names": pick_names} if pick else {})}
    reqs = {k: v for k, v in reqs.items() if _tourney_req_live(v, now)}
    if not _tourney_json_save(_TOURNEY_REQ, reqs):
        _tourney_press(dg, kind, "refused - the queue could not be saved")
        return jsonify({"error": "could not queue the request"}), 500
    _tourney_press(dg, kind, "cancelled" if body.get("cancel") else "queued" + (" with player picks" if pick else "")
                   + (", replacing the one queued" if replaced else ""))
    if body.get("cancel"):
        return jsonify({"cancelled": True, "dg": dg, "pending": len(_tourney_pending())})
    return jsonify({"queued": True, "dg": dg, "kind": kind, "ts": now, "replaced": replaced,
                    "pending": len(_tourney_pending()),
                    **({"pick": pick_names,
                        "checked": "against DraftKings' pool: the names, their status, the roster shape and the "
                                   "salary; Sleeper's projection and depth chart are checked when the PC builds"}
                       if pick else {})})


@app.route("/api/dfs/tourney/requests")
def api_dfs_tourney_requests():
    """The PC's view of the Build queue (its door only): the requests no
    board has answered yet."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    rows, new = _tourney_pending(), []
    for r in rows:
        if _TOURNEY_SEEN.get(r["dg"]) != r.get("ts"):          # this worker's memory: at most one row a worker a press
            _TOURNEY_SEEN[r["dg"]] = r.get("ts")
            new.append(f"dg {r['dg']} {r.get('kind')} {max(0, int(time.time()) - int(r.get('ts') or 0))} s after its press")
    if new:                                                    # one row for all: the ledger keeps one a code every 2 s
        errlog.note("TOURN-handed", msg="handed to the PC: " + "; ".join(new))
    return jsonify({"requests": rows})


# ---- The lineup evaluator (2026-11-26, dfs_evaluate; research/reports/dfs_cache_evaluator.md) ----
# The tab queues a lineup; the PC's evaluator lane (pc_worker --eval, every
# 15 s) scores it on the slate's final worlds and posts the result back. The
# server only holds small JSON: the queue and the answers. Nothing large and
# nothing CPU-bound runs here.
_DFSEVAL_REQ = "dfseval_requests"
_DFSEVAL_TTL = 6 * 3600


def _dfseval_live(reqs, now=None):
    now = time.time() if now is None else now
    return {k: v for k, v in (reqs or {}).items() if isinstance(v, dict) and now - (v.get("ts") or 0) < _DFSEVAL_TTL}


def _dfseval_clean(lineups):
    """Up to six lineups of up to nine names; anything else is refused."""
    out = []
    if not isinstance(lineups, list) or not 1 <= len(lineups) <= 6:
        return None
    for lu in lineups:
        if not isinstance(lu, dict):
            return None
        names = lu.get("names")
        if not isinstance(names, list) or not 1 <= len(names) <= 9 or not all(isinstance(n, str) and 0 < len(n) <= 80 for n in names):
            return None
        cap = lu.get("captain")
        if cap is not None and (not isinstance(cap, str) or cap not in names):
            return None
        out.append({"label": str(lu.get("label") or "custom lineup")[:60], "names": names, "captain": cap,
                    "source": "custom"})        # the tab can only ask for a hand-built lineup
    return out


@app.route("/api/dfs/eval", methods=["POST"])
def api_dfs_eval_request():
    d = request.get_json(force=True, silent=True) or {}
    try:
        dg = int(d.get("dg"))
    except (TypeError, ValueError):
        return jsonify({"error": "bad draft group"}), 400
    lineups = _dfseval_clean(d.get("lineups"))
    if lineups is None:
        return jsonify({"error": "send 1-6 lineups of up to nine player names (and a captain among them)"}), 400
    import uuid
    rid = uuid.uuid4().hex[:12]
    reqs = _dfseval_live(_tourney_json(_DFSEVAL_REQ))
    reqs[rid] = {"id": rid, "dg": dg, "picked": bool(d.get("picked")), "lineups": lineups, "ts": time.time()}
    if not _tourney_json_save(_DFSEVAL_REQ, reqs):
        return jsonify({"error": "could not queue the request"}), 502
    light = _pc_status()                # the tab says when the PC is off (the request waits for it)
    return jsonify({"id": rid, "status": "queued", "pc": light})


@app.route("/api/dfs/eval")
def api_dfs_eval_status():
    rid = "".join(ch for ch in str(request.args.get("id") or "") if ch.isalnum())[:12]
    if not rid:
        return jsonify({"error": "no id"}), 400
    res = _tourney_json(f"dfseval_res_{rid}")
    if res:
        return jsonify(dict(res, status="error" if res.get("error") else "done"))
    req = _dfseval_live(_tourney_json(_DFSEVAL_REQ)).get(rid)
    if req:
        light = _pc_status()
        return jsonify({"id": rid, "status": "queued", "age_s": round(time.time() - req["ts"]), "pc": light})
    return jsonify({"id": rid, "status": "unknown", "why": "no such request (expired after six hours, or never queued)"})


# The PC's GPU benchmark reports (2026-11-26; pc_worker._task_gpu_bench): the owner, away for Thanksgiving,
# asked for "benchmark results back to the server, including actual data source, runtime, memory consumption
# and numerical agreement". The PC posts through its own token door; reading is behind the site's auth like
# every other route, and the error-log workflow copies it to the data branch (errors/pc-bench-latest.json).
# The last 20 runs, a report capped at 200 KB: a record, never an instruction -- nothing here tells the PC
# what to run.
_PC_BENCH = "pcbench_log"
_PC_BENCH_KEEP = 20


@app.route("/api/research/registry")
def api_research_registry():
    """Every registered test, its read date and where it stands (research_registry; the Research tab)."""
    import research_registry
    return jsonify(research_registry.listing())


@app.route("/api/pc/bench", methods=["GET", "POST"])
def api_pc_bench():
    if request.method == "POST":
        if not _pc_auth_ok():
            return jsonify({"error": "auth"}), 403
        d = request.get_json(force=True, silent=True)
        if not isinstance(d, dict) or not isinstance(d.get("results"), list):
            return jsonify({"error": "a report is {results: [...], ...}"}), 400
        if len(json.dumps(d)) > 200_000:
            return jsonify({"error": "report too large"}), 413
        d["received_ts"] = time.time()
        runs = (_tourney_json(_PC_BENCH).get("runs") or [])[-(_PC_BENCH_KEEP - 1):] + [d]
        _tourney_json_save(_PC_BENCH, {"runs": runs})
        return jsonify({"ok": True, "kept": len(runs)})
    return jsonify({"runs": _tourney_json(_PC_BENCH).get("runs") or []})


_PC_CAPTURES = "pccapture_log"
_PC_CAPTURES_KEEP = 80


@app.route("/api/pc/captures", methods=["GET", "POST"])
def api_pc_captures():
    """The PC's showdown snapshots (sd_capture): a short row each -- the slate, the look (lead / close), captured /
    refused / failed, whether the replay came back exact, the manifest's sha256 -- never the snapshot itself, which
    stays on the PC's disk. POST through the token door; the error-log workflow pulls the list to sim-history."""
    if request.method == "POST":
        if not _pc_auth_ok():
            return jsonify({"error": "auth"}), 403
        d = request.get_json(force=True, silent=True)
        if not isinstance(d, dict) or not isinstance(d.get("captures"), list):
            return jsonify({"error": "a report is {captures: [...]}"}), 400
        if len(json.dumps(d)) > 100_000:
            return jsonify({"error": "report too large"}), 413
        now = time.time()
        rows = [dict(r, received_ts=now) for r in d["captures"] if isinstance(r, dict)]
        kept = ((_tourney_json(_PC_CAPTURES).get("captures") or []) + rows)[-_PC_CAPTURES_KEEP:]
        _tourney_json_save(_PC_CAPTURES, {"captures": kept})
        return jsonify({"ok": True, "kept": len(kept)})
    return jsonify({"captures": _tourney_json(_PC_CAPTURES).get("captures") or []})


_NBA_GPP_PREFIX = "nbagpp_"         # one boardshare json a night: nbagpp_<date>_<dg> (boardshare._KEEP_ALWAYS)
_NBA_GPP_KEEP = 400                 # nights kept on the server (one main classic slate a night)
_NBA_GPP_MAX_BYTES = 400_000        # one record: a 12-game pool's ~250 projected men, both arms, the grade


def _date_ok(v):
    return isinstance(v, str) and len(v) == 10 and v[4] == "-" and v[7] == "-" and v.replace("-", "").isdigit()


def _nba_gpp_keys():
    import boardshare
    try:
        names = os.listdir(boardshare._DIR)
    except OSError:
        return []
    return sorted(n[len(_NBA_GPP_PREFIX):-5] for n in names
                  if n.startswith(_NBA_GPP_PREFIX) and n.endswith(".json"))


@app.route("/api/pc/nba/gpp_capture", methods=["POST"])
def api_pc_nba_gpp_capture():
    """The PC's frozen NBA tournament record (nba_gpp_capture): taken before the night's lock, graded after it. The
    FIRST arrival is the record -- its arms, pool and projection are kept as they came, stamped with this server's own
    clock (`server_ts`, `server_pre_lock`: the registered read counts only records that reached the server before
    the lock); a later post adds its grade (or "ungradable") and nothing else (research/data/nba_gpp/prereg.json).
    One small file a night, so a post never rewrites the others."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    if not request.is_json:
        return jsonify({"error": "JSON only"}), 415
    raw = request.get_data(cache=True)
    if len(raw) > _NBA_GPP_MAX_BYTES:
        return jsonify({"error": "record too large"}), 413
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or not isinstance(d.get("dg"), int) or not _date_ok(d.get("date")) \
            or not isinstance(d.get("lock_ts"), (int, float)):
        return jsonify({"error": "a record is {dg, date, lock_ts, ...}"}), 400
    now = time.time()
    key = f"{d['date']}_{d['dg']}"
    prev = _tourney_json(_NBA_GPP_PREFIX + key)
    if not prev:
        rec = dict(d, server_ts=now, server_pre_lock=bool(now < float(d["lock_ts"])))
    else:
        rec = dict(prev)
        for k in ("graded", "ungradable"):
            if d.get(k) and not prev.get(k):
                rec[k] = d[k]
                rec[k + "_received_ts"] = now
    _tourney_json_save(_NBA_GPP_PREFIX + key, rec)
    keys = _nba_gpp_keys()
    if len(keys) > _NBA_GPP_KEEP:
        import boardshare
        for k in keys[:-_NBA_GPP_KEEP]:
            try:
                os.remove(boardshare._path(_NBA_GPP_PREFIX + k, "json"))
            except OSError as e:
                errlog.note("NBAGPP-prune", e, path=k)
    return jsonify({"ok": True, "first": not prev})


@app.route("/api/nba/gpp/captures")
def api_nba_gpp_captures():
    """The NBA tournament test's records (research data: player names, salaries, Vigil's projections and lineups,
    never an entrant). Without `key`: one line a night ({key, server_ts, server_pre_lock, graded, ungradable,
    stamp}: dates and flags, no lineup and no pool) -- the error-log workflow pulls this list, the counts the read's
    schedule needs. With `key=<date>_<dg>`: that night's whole record; with `all=1`: every night as one download,
    {"captures": [...]}, the shape research/nba_gpp_read.py loads. Both are OWNER ONLY (the owner, 2026-12-17: the
    records hold Vigil's two default lineups a night and stay off the public data branch): the automation token is
    refused on its presence (guard NG8), and at the read the owner downloads the bundle and sends it."""
    key = request.args.get("key") or ""
    whole = request.args.get("all") or ""
    if (key or whole) and request.headers.get("X-Sim-Token"):
        return jsonify({"error": "the nightly records are the owner's: the automation token may read the list "
                                 "only"}), 403
    if key:
        if key not in _nba_gpp_keys():
            return jsonify({"error": "no such record"}), 404
        return jsonify(_tourney_json(_NBA_GPP_PREFIX + key))
    if whole:
        import boardshare
        keys = _nba_gpp_keys()

        def bundle():
            # streamed file by file: a season's records (up to _NBA_GPP_KEEP nights) never sit whole in a web worker
            yield '{"captures": ['
            first = True
            for k in keys:
                try:
                    with open(boardshare._path(_NBA_GPP_PREFIX + k, "json")) as fh:
                        body = fh.read().strip()
                    if not isinstance(json.loads(body), dict):   # a damaged night is left out, never a broken
                        raise ValueError("not a record")         # file (an empty one fails json.loads)
                except (OSError, ValueError) as e:
                    errlog.note("NBAGPP-bundle", e, path=k)
                    continue
                yield ("" if first else ", ") + body
                first = False
            yield '], "exported_ts": %d}' % int(time.time())
        name = "vigil-nba-gpp-%s.json" % time.strftime("%Y%m%d", time.gmtime())
        return app.response_class(bundle(), mimetype="application/json",
                                  headers={"Content-Disposition": 'attachment; filename="%s"' % name})
    rows = []
    for k in _nba_gpp_keys():
        r = _tourney_json(_NBA_GPP_PREFIX + k)
        rows.append({"key": k, "server_ts": r.get("server_ts"), "server_pre_lock": r.get("server_pre_lock"),
                     "graded": bool(r.get("graded")), "ungradable": bool(r.get("ungradable")),
                     "stamp": max(r.get("server_ts") or 0, r.get("graded_received_ts") or 0,
                                  r.get("ungradable_received_ts") or 0)})
    return jsonify({"captures": rows})


@app.route("/api/dfs/eval/requests")
def api_dfs_eval_requests():
    """The PC's door: the evaluation requests not yet answered, oldest first."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    reqs = _dfseval_live(_tourney_json(_DFSEVAL_REQ))
    return jsonify({"requests": sorted(reqs.values(), key=lambda r: r.get("ts") or 0)})


@app.route("/api/dfs/eval/result", methods=["POST"])
def api_dfs_eval_result():
    """The PC's answer to one request: kept beside the queue (small JSON), the
    request removed."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    d = request.get_json(force=True, silent=True) or {}
    rid = "".join(ch for ch in str(d.get("id") or "") if ch.isalnum())[:12]
    if not rid:
        return jsonify({"error": "no id"}), 400
    out = {"id": rid, "ts": time.time()}
    if d.get("error"):
        out["error"] = str(d["error"])[:400]
    else:
        out["result"] = d.get("result")
    _tourney_json_save(f"dfseval_res_{rid}", out)
    reqs = _dfseval_live(_tourney_json(_DFSEVAL_REQ))
    reqs.pop(rid, None)
    _tourney_json_save(_DFSEVAL_REQ, reqs)
    return jsonify({"ok": True})


@app.route("/api/dfs/tourney/attempt", methods=["POST"])
def api_dfs_tourney_attempt():
    """The PC's report on a slate it owed a build and could not build (its
    door only): {dg, req_ts, why}, req_ts the queued request it was made
    against, or 0 for a build the PC's own schedule owed. Kept beside the
    queue, the latest one per slate: shown with the request it was made
    against (a fresh Build starts clean), and on the slate's card while it
    is newer than the board shown. Also ledgered (TOURN-attempt), so a
    Saturday-night Millionaire that did not build is on the error-log
    snapshot, not only on the PC's console. The PC retries every cycle."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    body = request.get_json(silent=True) or {}
    try:
        dg, req_ts = int(body.get("dg") or 0), int(body.get("req_ts") or 0)
    except (TypeError, ValueError):
        dg, req_ts = 0, -1
    if dg <= 0 or req_ts < 0:
        return jsonify({"error": "dg and req_ts (0 for a scheduled build) required"}), 400
    now = int(time.time())
    why = str(body.get("why") or "")[:240]
    tries = {k: v for k, v in _tourney_json(_TOURNEY_ATTEMPTS).items()
             if isinstance(v, dict) and (v.get("ts") or 0) >= now - _TOURNEY_REQ_TTL_S}
    prev = tries.get(str(dg)) or {}
    mine = {"req_ts": req_ts, "ts": now, "why": why}
    asked = _tourney_requests().get(str(dg)) or {}
    if not req_ts and prev.get("req_ts") and prev["req_ts"] == asked.get("ts") and _tourney_req_live(asked, now):
        # the schedule's own failure beside a queued Build the PC has already tried: the Build keeps its attempt. Replaced,
        # it read as untried again and held the PC's snapshots and benchmarks back (pc_worker._press_waiting)
        tries[str(dg)], prev = dict(prev, sched=mine), prev.get("sched") or {}
    else:
        tries[str(dg)] = mine
    # One ledger note an hour for the same failure: a showdown in its eight-day window before
    # Sleeper projects its week is owed (and refused) every ten-minute cycle. The showdowns under
    # their own code: the ledger writes one note per code per two seconds, and a showdown's must
    # never hide the Millionaire's.
    if not (prev.get("req_ts") == req_ts and prev.get("why") == why and (prev.get("ts") or 0) >= now - 3600):
        errlog.note("TOURN-attempt-sd" if body.get("kind") == "showdown" else "TOURN-attempt",
                    msg=f"dg {dg} ({'Build from the tab' if req_ts else 'schedule'}): {why}", path=str(dg))
    return jsonify({"recorded": _tourney_json_save(_TOURNEY_ATTEMPTS, tries)})


# A board is "after the game" this long past its contest's start (the slate's lock): one game runs kickoff to
# final, overtime included, inside 4 h; the Sunday main slate's late window kicks off ~3.5 h after its first game
# and is final ~7.75 h after it, so 8 h. Nothing stores a slate's last kickoff, so the start is the clock. The tab
# files a board past it under "Past boards" (the owner, 2026-11-06: "update the boards on file to disappear after
# the game ... put them in a tabbed folder like the game day weather or real fields").
_TOURNEY_DONE_S = {"showdown": 4 * 3600, "classic": 8 * 3600}


def _tourney_ends(kind, starts):
    """Epoch seconds the board's games are over, or None when its start does not parse."""
    import nfl_dfs
    ts = nfl_dfs.iso_ts(starts)
    return int(ts + _TOURNEY_DONE_S[kind]) if ts else None


_tourney_rows = {}          # board file -> (mtime, list row), this worker's


@app.route("/api/dfs/tourney/list")
def api_dfs_tourney_list():
    """Every tournament board on file for a sport, newest first, plus the
    pending queue: the tab lists these so a board stays reachable after
    DraftKings drops its slate from the lobby at lock."""
    import boardshare
    sport = (request.args.get("sport") or "nfl").lower()
    prefixes = tuple(f"{k}_tourney_{sport}_" for k in _TOURNEY_KINDS)
    rows = []

    def _picked(payload, label):
        pk = payload.get("pick")
        if not pk:
            return {"pick": False, "label": label}
        bits = ([f"{', '.join(pk.get('force') or [])} forced"] if pk.get("force") else []) + \
               ([f"{', '.join(pk.get('exclude') or [])} out"] if pk.get("exclude") else []) + \
               (["your roster rules"] if pk.get("rules") else []) + (["your portfolio caps"] if pk.get("portfolio") else []) + \
               (["your defense and kicker preferences"] if pk.get("prefs") else [])
        return {"pick": True, "label": f"Your build: {label}" + (f" -- {'; '.join(bits)}" if bits else "")}
    try:
        names = [fn for fn in os.listdir(boardshare._DIR) if fn.startswith(prefixes) and fn.endswith(".pkl")]
    except OSError:
        names = []

    def _mtime(fn):
        try:
            return os.stat(os.path.join(boardshare._DIR, fn)).st_mtime
        except OSError:
            return 0.0
    # The newest twelve files only (the list shows twelve): the boards are
    # kept eight days now (boardshare._KEEP_LONG), and each one read here is
    # unpickled in a web worker -- once per file version now (_tourney_rows:
    # the list needs a dozen fields of a ~0.5-1.2 MB board; Fable's review).
    newest = sorted(names, key=_mtime, reverse=True)[:12]
    for fn in [k for k in _tourney_rows if k not in newest]:
        _tourney_rows.pop(fn, None)
    for fn in newest:
        mt = _mtime(fn)
        hit = _tourney_rows.get(fn)
        if hit and hit[0] == mt:
            rows.append(dict(hit[1], age_s=int(time.time() - mt)))
            continue
        payload, age = boardshare.get(fn[:-4], None)
        if not payload:
            continue
        sl = payload.get("slate") or {}
        if payload.get("kind") == "classic":
            cs = payload.get("contests") or []
            c = cs[0] if cs else {}
            rows.append({"dg": payload.get("draft_group_id"), "kind": "classic",
                         "contest": c.get("name"), "entries": c.get("max_entries"),
                         "entry_fee": c.get("entry_fee"), "teams": None,
                         **_picked(payload, _classic_label(sl.get("games"), c.get("starts"))),
                         "n_contests": len(cs), "starts": c.get("starts"),
                         "ends_ts": _tourney_ends("classic", c.get("starts")),
                         "worlds": payload.get("worlds"), "built_ts": payload.get("built_ts"),
                         "age_s": int(age or 0)})
            _tourney_rows[fn] = (mt, rows[-1])
            continue
        c = payload.get("contest") or {}
        rows.append({"dg": payload.get("draft_group_id"), "kind": "showdown",
                     "contest": c.get("name"), "entries": c.get("max_entries"),
                     "entry_fee": c.get("entry_fee"), "teams": sl.get("teams"),
                     **_picked(payload, " vs ".join(sl.get("teams") or []) or str(payload.get("draft_group_id"))),
                     "starts": c.get("starts"), "ends_ts": _tourney_ends("showdown", c.get("starts")),
                     "worlds": payload.get("worlds"), "built_ts": payload.get("built_ts"), "age_s": int(age or 0)})
        _tourney_rows[fn] = (mt, rows[-1])
    rows.sort(key=lambda r: -(r.get("built_ts") or 0))
    return jsonify({"sport": sport, "boards": rows[:12], "pending": _tourney_pending()})


def _dfs_log(sport, req, res, auto_slate, csv_text):
    """Log a big-event build for the look-back; never in the request's way."""
    try:
        import dfslog
        dfslog.log_build(sport, req, res, auto_slate, csv_text)
    except Exception as _e:
        errlog.note("DFSLB-log", _e, path=str(sport))


@app.route("/api/dfs/lookback")
def api_dfs_lookback():
    """The builder's graded record per sport and objective, the pending
    events, and the corrections in force (dfslog)."""
    try:
        import dfslog
        return jsonify(dfslog.report())
    except Exception as e:
        return jsonify({"error": f"lookback failed: {e}"}), 502


@app.route("/api/nfl/weather")
def api_nfl_weather():
    """This week's NFL kickoff forecasts as the recorder logged them
    (nfl_props_log via nfl_weather): information on the DFS tab, read by no
    projection (research/reports/nfl_weather.md). Reads the deep store; never
    fetches a forecast inside a request."""
    try:
        import nfl_weather
        return jsonify(nfl_weather.board())
    except Exception as e:
        return jsonify({"error": f"weather failed: {e}", "games": []}), 502


@app.route("/api/nfl/props_log")
def api_nfl_props_log():
    """One week of the NFL prop log (nfl_props_log.export; ?back=1 for the
    week before the latest) for the error-log workflow to commit to
    sim-history. Reads the deep store only."""
    try:
        import nfl_props_log
        back = max(0, min(3, int(request.args.get("back") or 0)))
        return jsonify(nfl_props_log.export(back) or {"key": None})
    except Exception as e:
        return jsonify({"error": f"props log export failed: {e}"}), 502


@app.route("/api/nba/fields")
def api_nba_fields():
    """The NBA real fields (dk_standings_nba): every NBA standings export summarized on the PC or committed, and
    ?cid= one summary with its postgame (dk_postgame_nba). Reads summaries only -- an export never reaches the
    server, and nothing here computes."""
    try:
        import dk_standings_nba
        cid = request.args.get("cid")
        if cid:
            s, ts = dk_standings_nba.summary(int(cid))
            if not s:
                return jsonify({"summary": None, "why": "no NBA summary for that contest"})
            import dk_postgame_nba
            pg, _pts = dk_postgame_nba.load(int(cid))
            return jsonify({"summary": s, "ts": ts, "postgame": pg})
        return jsonify(dk_standings_nba.listing())
    except Exception as e:
        return jsonify({"error": f"NBA fields failed: {e}", "contests": []}), 502


def _nba_contest_owner_only():
    """The contest center holds the owner's own lineups (the site is private; the snapshot names no other entrant):
    the automation token may not read it, on its presence -- a workflow that pulled it would publish his entries on
    the public data branch (guard CC9)."""
    if request.headers.get("X-Sim-Token"):
        return jsonify({"error": "the contest center is the owner's: the automation token may not read it"}), 403
    return None


@app.route("/api/nba/contest", methods=["GET", "POST"])
def api_nba_contest():
    """The NBA live contest center (nba_contest): the standings snapshots the PC made from the owner's DraftKings
    exports -- no handle, no entry id -- read from the deep store. GET lists the contests; ?cid= answers one: the
    newest snapshot rescored and ranked, his entries' standing and gaps, who is ahead and within range behind, the
    history, and the final grade when it is final. POST {cid, box, source, source_ts, original} lays the owner's
    PASTED box score over the export's figures for that one answer (parsed in the request, stored nowhere; 200 KB at
    most). Each of his players carries the projection FROZEN before his tip (3.6), never one made after it; the
    live finishing projection is not modelled. Reads only: an export never reaches the server and nothing here
    fetches a score."""
    refused = _nba_contest_owner_only() or _locked("dfs")
    if refused:
        return refused
    import nba_contest
    try:
        d = (request.get_json(force=True, silent=True) or {}) if request.method == "POST" else {}
        cid = d.get("cid") if request.method == "POST" else request.args.get("cid")
        if not cid:
            return jsonify(nba_contest.listing())
        box = d.get("box")
        if box is not None and (not isinstance(box, str) or len(box) > 200_000):
            return jsonify({"error": "box: the pasted box score as text, 200 KB at most"}), 400
        orig = d.get("original") if isinstance(d.get("original"), dict) else None
        # the FROZEN pre-lock projections of the contest's own night (nba_prelock; matched by name only where the
        # name is unique -- the export carries no team). A failure there never costs the standings: it is ledgered
        # and every player reads "no frozen projection".
        try:
            pre = nba_contest.prelock_projections(int(cid))
        except Exception as e:
            errlog.note("NBACON-prelock", e, path=str(cid))
            pre = {"on": False, "by_name": {}, "ambiguous": [], "note": "the pre-lock store could not be read"}
        return jsonify(_json_finite(nba_contest.view(int(cid), box_text=box, source=str(d.get("source") or "")[:40] or None,
                                                     source_ts=str(d.get("source_ts") or "")[:40] or None,
                                                     original=orig, projections=pre,
                                                     ranges=nba_contest.CARD_RANGES)))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        errlog.note("NBACON-route", e)
        return jsonify({"error": f"the contest center failed: {type(e).__name__}"}), 502


@app.route("/api/data/sources")
def api_data_sources():
    """Where Vigil's data comes from (data_sources.status): every provider with its terms status as last read and its
    attribution, each data kind's configured order, what is switched off, and this process's last success or
    failure per provider. Reads configuration only; nothing is fetched here."""
    import data_sources
    st = data_sources.status()
    if request.headers.get("X-Sim-Token"):
        # the owner's entries (his sources and notes) are his: a token read gets the table without them
        st["manual"], st["manual_note"] = [], "your entries are not shown to the automation token"
    return jsonify(st)


@app.route("/api/data/import", methods=["POST"])
def api_data_import():
    """The owner's manual entry for a data kind (data_sources.import_manual): validated by the kind's schema as a
    provider's answer is, kept with HIS source, its time and a note; the "owner" provider answers from it, named
    "Your entry (<source>)". {"delete": id} removes one. The owner's alone: the automation token is refused on its
    presence (a workflow must never write data the site then serves as his), and only JSON is taken (a cross-site
    form posts text/plain)."""
    if request.headers.get("X-Sim-Token"):
        return jsonify({"error": "manual entries are the owner's: the automation token may not write them"}), 403
    if not request.is_json:
        return jsonify({"error": "send JSON"}), 415
    if (request.content_length or 0) > 96_000 or len(request.get_data(cache=True) or b"") > 96_000:
        return jsonify({"error": "96 KB at most"}), 413          # a chunked body carries no length: measured too
    import data_sources
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return jsonify({"error": "send a JSON object"}), 400
    try:
        if d.get("delete"):
            return jsonify({"ok": data_sources.delete_manual(str(d["delete"])[:40])})
        e = data_sources.import_manual(d.get("kind"), d.get("data"), d.get("source"), params=d.get("params"),
                                       source_ts=d.get("source_ts"), note=d.get("note") or "")
        return jsonify({"ok": True, "entry": e})
    except ValueError as e:
        return jsonify({"error": str(e)[:300]}), 400
    except Exception as e:
        errlog.note("SOURCES-import", e)
        return jsonify({"error": f"the entry could not be kept: {type(e).__name__}"}), 502


@app.route("/api/dfs/fields")
def api_dfs_fields():
    """The real fields: every DraftKings standings export the owner dropped on
    the PC, summarized there (dk_standings) and shipped through the deep
    store. ?cid=<contest> returns one summary and its postgame when one is
    stored. Reads the deep store only -- the exports themselves never reach
    the server."""
    try:
        import dk_standings
        cid = request.args.get("cid")
        if cid:
            s, ts = dk_standings.summary(int(cid))
            if not s:
                return jsonify({"summary": None, "why": "no summary for that contest"})
            import dk_postgame        # computed on the PC or committed: a web worker only reads the JSON
            pg, _pts = dk_postgame.load(int(cid))
            return jsonify({"summary": s, "ts": ts, "postgame": pg})
        return jsonify(dk_standings.listing())
    except Exception as e:
        return jsonify({"error": f"fields failed: {e}", "contests": []}), 502


@app.route("/api/dfs/learn")
def api_dfs_learn():
    """The learning record (dfs_learn): every recommendation a tournament board showed before lock against what
    happened -- calibration by claim, EV against paper payouts, expected against real copies, each graded contest's
    lists. HYPOTHETICAL (paper) results only. Reads the stored record (the server's background builds it; the
    committed one until then) -- never computes."""
    try:
        import dfs_learn
        rec, ts = dfs_learn.load_record()
        return jsonify(_json_finite({"record": rec, "ts": ts}))
    except Exception as e:
        return jsonify({"error": f"learn failed: {e}", "record": None}), 502


@app.route("/api/dfs/learn/mine")
def api_dfs_learn_mine():
    """The owner's REAL DraftKings entries (read on the PC by the username in vigil-pc.cfg; dfs_learn.tick_pc) with
    real fees and winnings, apart from every hypothetical figure. Private: the deep store only, behind the site's
    login, and pulled by no workflow (tests/guards_auto_learn.py holds that). Reads only."""
    try:
        import dfs_learn
        view, ts = dfs_learn.load_mine()
        return jsonify(_json_finite({"mine": view, "ts": ts}))
    except Exception as e:
        return jsonify({"error": f"mine failed: {e}", "mine": None}), 502


@app.route("/api/nfl/br/table")
def api_nfl_br_table():
    """The NFL Battle Royale draft table (nfl_br; research/reports/dk_battle_royale_build.md): every QB / RB / WR /
    TE of the week with his DraftKings-points distribution and his points in 2,000 JOINT simulated worlds, for the
    DFS tab's draft board to compute every pick in the browser. READS the stored table only (built by the PC's
    boards pass or the nfl_br job in a niced child); never builds, never touches DraftKings -- the owner types every
    pick of his pod. ?week=N (default the NFL tab's week)."""
    import nfl_br
    try:
        week = request.args.get("week")
        return jsonify(nfl_br.read_table(week=int(week) if week and week.isdigit() and int(week) > 0 else None))
    except Exception as e:
        errlog.note("NFLBR-route", e, path="/api/nfl/br/table")
        return jsonify({"status": "none", "why": f"the table could not be read: {e}"}), 502


def _budget_owner_only():
    """The budget is the owner's page alone: a caller on the automation token (the workflows, the PC) is refused,
    so no workflow can pull the real-money summary and nothing automated can set the owner's limit. Refused on the
    header's PRESENCE, valid or not (the owner's browser never sends one)."""
    if request.headers.get("X-Sim-Token"):
        return jsonify({"error": "the budget is the owner's page only"}), 403
    return None


# ---- Vigil AI (AI-C/AI-E of research/reports/vigil_ai_plan.md, 2026-12-08) -----------------------------------------
# The model runs on the owner's PC (Ollama at 127.0.0.1 there) and Render cannot reach it, so the page QUEUES a
# question (ai_queue: one small locked JSON file beside the ledger, which every gunicorn worker reads), the PC's --ai
# lane claims it through the token door, answers it with the local model -- whose tools read this site's own GET
# routes with the PC's token, never shown to the model -- and posts the grounded answer back. The lane reports its
# state every few seconds (models, memory, what Vigil is running) with each claim; the page reads it. Asking, reading,
# cancelling and the status are the owner's alone: a caller on the automation token is refused on the header's
# PRESENCE, as the budget's routes are (a workflow must never spend the owner's GPU or read his questions).
def _ai_owner_only():
    if request.headers.get("X-Sim-Token"):
        return jsonify({"error": "Vigil AI answers the owner's page only"}), 403
    return None


def _ai_json_only():
    """The page's two writes take JSON only: a cross-site form can post text/plain with the owner's saved login
    (Basic auth rides along), but it cannot send application/json without a preflight this app never answers."""
    if not request.is_json:
        return jsonify({"error": "send JSON"}), 415
    return None


def _ai_id(raw):
    return "".join(ch for ch in str(raw or "") if ch.isalnum())[:16]


@app.route("/api/ai/ask", methods=["POST"])
def api_ai_ask():
    """{question, context, model} -> {id, status "queued", pc}. A model must be one the PC last reported as offered
    (approved in vigil-pc.cfg, installed, through its JSON check); its time limit is the PC's figure for it. No model:
    the PC's default. Nothing is ever swapped for another model."""
    refused = _ai_owner_only() or _ai_json_only()
    if refused:
        return refused
    import ai_queue
    d = request.get_json(silent=True) or {}
    model = d.get("model")
    timeout_s = None
    try:
        if model is not None:
            row = ai_queue.model_entry(str(model)[:80])
            if not row:
                return jsonify({"error": f"{str(model)[:80]} is not on the PC's approved list"}), 400
            if not row.get("eligible"):
                return jsonify({"error": f"{row.get('name')} is not available: {row.get('why') or 'not offered'}"}), 400
            model, timeout_s = row["name"], row.get("timeout_s")
        if model is None:                     # the PC's default: its own time limit, as the PC last reported it
            st = ai_queue.get_status().get("status") or {}
            row = ai_queue.model_entry(str(st.get("default") or ""))
            timeout_s = row.get("timeout_s") if row else None
        jid, why = ai_queue.ask(d.get("question"), d.get("context"), model=model, timeout_s=timeout_s)
    except Exception as e:
        errlog.note("AI-queue", e, path="ask")
        return jsonify({"error": "the question could not be queued"}), 502
    if not jid:
        return jsonify({"error": why}), 400
    light = _pc_status()                # the page says when the PC is off (the question waits for it)
    return jsonify({"id": jid, "status": "queued", "model": model, "pc": light})


@app.route("/api/ai/job")
def api_ai_job():
    """One question as the page shows it: queued / running (phase: waiting for memory, answering) / done / failed /
    expired / cancelled, the answer when it landed (text, how many sentences were removed -- never their words -- the
    tool audit, the model, turns, time), `poll_until`; never the PC's lease."""
    refused = _ai_owner_only()
    if refused:
        return refused
    import ai_queue
    jid = _ai_id(request.args.get("id"))
    if not jid:
        return jsonify({"error": "no id"}), 400
    try:
        j = ai_queue.get(jid)
    except Exception as e:
        errlog.note("AI-queue", e, path="job")
        return jsonify({"error": "the question could not be read"}), 502
    if not j:
        return jsonify({"id": jid, "status": "unknown",
                        "why": "no such question (answers are kept six hours)"})
    if j.get("status") in ("queued", "running"):
        j["pc"] = _pc_status()          # the page says when the PC is off (the question waits for it)
    res = j.get("result")
    if isinstance(res, dict) and "removed" in res:
        # the owner: "block or remove them" -- the removed sentences are the invented figures, so the page gets
        # their COUNT, never their words (they stay in the PC's answer only)
        rm = res.get("removed")
        j["result"] = dict({k: v for k, v in res.items() if k != "removed"},
                           removed_n=len(rm) if isinstance(rm, list) else 0)
    return jsonify(_json_finite(j))


@app.route("/api/ai/cancel", methods=["POST"])
def api_ai_cancel():
    refused = _ai_owner_only() or _ai_json_only()
    if refused:
        return refused
    import ai_queue
    jid = _ai_id((request.get_json(silent=True) or {}).get("id"))
    try:
        ok = ai_queue.cancel(jid) if jid else False
    except Exception as e:
        errlog.note("AI-queue", e, path="cancel")
        return jsonify({"error": "the question could not be cancelled"}), 502
    return jsonify({"ok": ok} if ok else {"ok": False, "why": "nothing waiting or running under that id"})


@app.route("/api/ai/status")
def api_ai_status():
    """The AI page's resource indicator: the PC lane's last report (state: idle / answering / simulations /
    waiting_resources / checking / benchmarking; the models offered and why others are not; free RAM and VRAM; the
    Vigil jobs running), how long ago it was heard, the queue's counts and the PC's light."""
    refused = _ai_owner_only()
    if refused:
        return refused
    import ai_queue
    try:
        st = ai_queue.get_status()
        out = {"lane": st.get("status"), "heard_s": st.get("heard_s"), "fresh": st.get("fresh"),
               "queue": ai_queue.counts()}
    except Exception as e:
        errlog.note("AI-queue", e, path="status")
        return jsonify({"error": "the status could not be read"}), 502
    light = _pc_status()
    out["pc"] = light
    return jsonify(_json_finite(out))


_AI_BENCH = "ai_bench_log"
_AI_BENCH_KEEP = 20


@app.route("/api/ai/bench")
def api_ai_bench():
    """The PC's Vigil AI benchmark runs (ai_bench.py), newest last: the owner's page reads them."""
    refused = _ai_owner_only()
    if refused:
        return refused
    return jsonify({"runs": _tourney_json(_AI_BENCH).get("runs") or []})


@app.route("/api/pc/ai/bench", methods=["POST"])
def api_pc_ai_bench():
    """The PC's door: one benchmark run (the last 20 kept, 200 KB each at most)."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    d = request.get_json(force=True, silent=True)
    if not isinstance(d, dict) or not isinstance(d.get("model"), str) or not isinstance(d.get("metrics"), dict):
        return jsonify({"error": "a run is {model, metrics, ...}"}), 400
    if len(json.dumps(d)) > 200_000:
        return jsonify({"error": "run too large"}), 413
    d["received_ts"] = time.time()
    runs = (_tourney_json(_AI_BENCH).get("runs") or [])[-(_AI_BENCH_KEEP - 1):] + [d]
    _tourney_json_save(_AI_BENCH, {"runs": runs})
    return jsonify({"ok": True, "kept": len(runs)})


# ---- the arena runner's results (ai_arena, AI-G 2026-12-09) ---------------------------------------------------------
# The PC runs frozen benchmark suites (`pc_worker.py --arena`) and sends each attempt and the run's manifest here; the
# error-log workflow pulls them to sim-history, so a run is read without anyone pasting prompts or transcripts. This is
# BENCHMARK data -- frozen prompts on frozen fixtures, never the owner's questions -- so the automation token may read
# it (the workflow does); writing is the PC's door only.
@app.route("/api/pc/ai/arena", methods=["POST"])
def api_pc_ai_arena():
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import ai_arena
    d = request.get_json(force=True, silent=True)
    if not isinstance(d, dict):
        return jsonify({"error": "send {run, kind, data}"}), 400
    try:
        ok, why = ai_arena.server_put(d.get("run"), d.get("kind"), d.get("data"))
    except Exception as e:
        errlog.note("AI-arena-put", e)
        return jsonify({"error": "not stored"}), 502
    return (jsonify({"ok": True}), 200) if ok else (jsonify({"error": why}), 400)


@app.route("/api/ai/arena")
def api_ai_arena():
    """The arena's runs: the index (each run's suite, stage, status and summary table); ?run=<id> one run whole (its
    manifest and every attempt); ?latest=1 the newest run whole."""
    import ai_arena
    try:
        if request.args.get("run") or request.args.get("latest"):
            rid = request.args.get("run")
            if not rid:
                idx = ai_arena.server_index()
                rid = idx[-1]["run"] if idx else None
            gen = ai_arena.server_stream(rid) if rid else None
            if gen is None:
                return jsonify({"error": "no such run"}), 404
            # streamed from disk line by line (a run is up to 8 MB; parsing it whole cost a web worker ~3x that)
            return Response(gen(), mimetype="application/json")
        return jsonify({"runs": _json_finite(ai_arena.server_index())})
    except Exception as e:
        errlog.note("AI-arena-read", e)
        return jsonify({"error": "the arena's runs could not be read"}), 502


# ---- the remote arena (ai_arena_remote, 2026-12-09) -------------------------------------------------------------------
# The owner authorizes, pauses, resumes and cancels arena runs here; the PC's --arena-lane claims them through its token
# door and runs them with the command line's own code. Starting and controlling are the owner's alone (the automation
# token is refused on its presence; JSON only, as the Ask page's writes); the job list is benchmark data and may be read
# with the token (the error-log workflow pulls it). A job is a committed suite's name, a command from a fixed list and a
# stage or run id of a fixed shape -- nothing from the site reaches a shell.
@app.route("/api/ai/arena/remote")
def api_ai_arena_remote():
    import ai_arena_remote as R
    try:
        out = R.listing()
        out["commands"] = list(R.COMMANDS)
        if request.args.get("suites"):
            out["suites"] = R.suites()
        return jsonify(_json_finite(out))
    except Exception as e:
        errlog.note("AI-remote-read", e)
        return jsonify({"error": "the remote arena could not be read"}), 502


@app.route("/api/ai/arena/remote/plan")
def api_ai_arena_remote_plan():
    refused = _ai_owner_only()
    if refused:
        return refused
    import ai_arena_remote as R
    spec, why = R.validate({k: request.args.get(k) for k in ("suite", "cmd", "stage", "run")})
    if not spec:
        return jsonify({"error": why}), 400
    try:
        return jsonify({"spec": spec, "argv": R.argv(spec), "plan": R.plan_text(spec)})
    except Exception as e:
        errlog.note("AI-remote-plan", e)
        return jsonify({"error": "the plan could not be read"}), 502


@app.route("/api/ai/arena/remote/start", methods=["POST"])
def api_ai_arena_remote_start():
    """{suite, cmd, stage?, run?} -> {job, plan}: the owner authorizes ONE job; the PC picks it up within a minute."""
    refused = _ai_owner_only() or _ai_json_only()
    if refused:
        return refused
    import ai_arena_remote as R
    d = request.get_json(silent=True) or {}
    try:
        job, why = R.start(d)
        if not job:
            return jsonify({"error": why}), 409 if why and why.startswith("a job is already") else 400
        return jsonify({"job": job, "plan": R.plan_text(job)})
    except Exception as e:
        errlog.note("AI-remote-start", e)
        return jsonify({"error": "the job could not be stored"}), 502


@app.route("/api/ai/arena/remote/control", methods=["POST"])
def api_ai_arena_remote_control():
    """{id, action: pause | resume | cancel} -> {job}."""
    refused = _ai_owner_only() or _ai_json_only()
    if refused:
        return refused
    import ai_arena_remote as R
    d = request.get_json(silent=True) or {}
    try:
        job, why = R.control(_ai_id(d.get("id")), str(d.get("action") or ""))
        return (jsonify({"job": job}), 200) if job else (jsonify({"error": why}), 400)
    except Exception as e:
        errlog.note("AI-remote-control", e)
        return jsonify({"error": "the job could not be changed"}), 502


@app.route("/api/pc/ai/arena/remote/claim", methods=["POST"])
def api_pc_ai_arena_remote_claim():
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import ai_arena_remote as R
    d = request.get_json(force=True, silent=True) or {}
    try:
        job = R.claim(str(d.get("lane") or "?")[:60], commit=d.get("commit"), version=d.get("version"),
                      takeover=bool(d.get("takeover")), busy=d.get("busy"), want=d.get("want", True) is not False)
        return jsonify({"job": job})
    except Exception as e:
        errlog.note("AI-remote-claim", e)
        return jsonify({"error": "not claimed"}), 502


@app.route("/api/pc/ai/arena/remote/beat", methods=["POST"])
def api_pc_ai_arena_remote_beat():
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import ai_arena_remote as R
    d = request.get_json(force=True, silent=True) or {}
    try:
        ok, val = R.beat(_ai_id(d.get("id")), str(d.get("lease") or ""), d.get("progress"), d.get("lines"))
        return (jsonify({"control": val}), 200) if ok else (jsonify({"error": val}), 409)
    except Exception as e:
        errlog.note("AI-remote-beat", e)
        return jsonify({"error": "not stored"}), 502


@app.route("/api/pc/ai/arena/remote/finish", methods=["POST"])
def api_pc_ai_arena_remote_finish():
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import ai_arena_remote as R
    d = request.get_json(force=True, silent=True) or {}
    try:
        ok, val = R.finish(_ai_id(d.get("id")), str(d.get("lease") or ""), d.get("result"))
        return (jsonify({"state": val}), 200) if ok else (jsonify({"error": val}), 409)
    except Exception as e:
        errlog.note("AI-remote-finish", e)
        return jsonify({"error": "not stored"}), 502


@app.route("/api/pc/ai/claim", methods=["POST"])
def api_pc_ai_claim():
    """The PC's door, every few seconds: {status, want} -> {job}. The lane's status is stored for the page; a question
    is claimed only when the lane says it can take one (`want`: no Vigil job running), the oldest first."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import ai_queue
    d = request.get_json(force=True, silent=True) or {}
    try:
        if isinstance(d.get("status"), dict):
            ai_queue.set_status(d["status"])
        worker = str(d.get("worker") or "pc")[:40]
        return jsonify({"job": ai_queue.claim(worker) if d.get("want", True) else None})
    except Exception as e:
        errlog.note("AI-queue", e, path="claim")
        return jsonify({"error": "the queue could not be read"}), 502


@app.route("/api/pc/ai/progress", methods=["POST"])
def api_pc_ai_progress():
    """The PC on the question it holds: {id, lease, phase, detail} -> 200, or 409 when it must stop (cancelled on the
    page, expired, lapsed)."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import ai_queue
    d = request.get_json(force=True, silent=True) or {}
    try:
        if isinstance(d.get("status"), dict):        # the lane's heartbeat rides along while it holds a question
            ai_queue.set_status(d["status"])
        ok, why = ai_queue.progress(_ai_id(d.get("id")), str(d.get("lease") or ""), d.get("phase"), d.get("detail"))
    except Exception as e:
        errlog.note("AI-queue", e, path="progress")
        return jsonify({"error": "the queue could not be read"}), 502
    return (jsonify({"ok": True}), 200) if ok else (jsonify({"ok": False, "why": why}), 409)


@app.route("/api/pc/ai/requeue", methods=["POST"])
def api_pc_ai_requeue():
    """A Vigil job took the PC mid-answer: {id, lease, why} puts the question back in the queue, saying why."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import ai_queue
    d = request.get_json(force=True, silent=True) or {}
    try:
        ok, why = ai_queue.requeue(_ai_id(d.get("id")), str(d.get("lease") or ""), d.get("why"))
    except Exception as e:
        errlog.note("AI-queue", e, path="requeue")
        return jsonify({"error": "the queue could not be read"}), 502
    return (jsonify({"ok": True}), 200) if ok else (jsonify({"ok": False, "why": why}), 409)


@app.route("/api/pc/ai/result", methods=["POST"])
def api_pc_ai_result():
    """The PC's answer to the question it holds the lease for: accepted once, within its cap (ai_queue.finish)."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import ai_queue
    d = request.get_json(force=True, silent=True) or {}
    try:
        ok, why = ai_queue.finish(_ai_id(d.get("id")), str(d.get("lease") or ""), d.get("result"))
    except Exception as e:
        errlog.note("AI-queue", e, path="result")
        return jsonify({"error": "the answer could not be stored"}), 502
    return (jsonify({"ok": True}), 200) if ok else (jsonify({"ok": False, "why": why}), 409)


@app.route("/api/budget", methods=["GET"])
def api_budget():
    """The owner's weekly and per-slate budget (budget.py) with this week's REAL money the app has a record of (the
    bet log and his DraftKings exports, Mountain-time week) and PAPER apart. Displayed, never enforced: Vigil places
    nothing. SQL sums only."""
    refused = _budget_owner_only()
    if refused:
        return refused
    try:
        import budget
        return jsonify(_json_finite(budget.summary()))
    except Exception as e:
        errlog.note("BUDGET-route", e)
        return jsonify({"error": f"budget failed: {type(e).__name__}"}), 502


@app.route("/api/budget", methods=["POST"])
def api_budget_set():
    """Set both limits ({"weekly": dollars or null, "per_slate": dollars or null}); answers with the summary."""
    refused = _budget_owner_only()
    if refused:
        return refused
    d = request.get_json(force=True, silent=True) or {}
    import budget
    try:
        budget.save_settings(d.get("weekly"), d.get("per_slate"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except OSError as e:
        errlog.note("BUDGET-write", e)
        return jsonify({"error": "the budget could not be saved on the server"}), 502
    return jsonify(_json_finite(budget.summary()))


@app.route("/api/dfs/lookback/seed", methods=["POST"])
def api_dfs_lookback_seed():
    """The PC's door for backtested events (dfs_backtest rows): inserted as
    graded, flagged rows of the look-back. X-Sim-Token only."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    d = request.get_json(force=True, silent=True) or {}
    try:
        import dfslog
        n = dfslog.seed_rows(d.get("rows") or [], source=str(d.get("source") or "pc"))
        return jsonify({"inserted": n})
    except Exception as e:
        return jsonify({"error": f"seed failed: {e}"}), 502


@app.route("/api/dfs/lookback/grade", methods=["POST"])
def api_dfs_lookback_grade():
    """Grade every logged lineup whose event is over, now."""
    try:
        import dfslog
        n = dfslog.grade_due()
        return jsonify({"graded": n})
    except Exception as e:
        return jsonify({"error": f"grade failed: {e}"}), 502


@app.route("/api/simulate/dfs", methods=["POST"])
def api_simulate_dfs():
    """Optimize + simulate a DraftKings DFS lineup from a pasted DKSalaries.csv."""
    import simulate
    locked = _locked("dfs")
    if locked:
        return locked
    d = request.get_json(force=True, silent=True) or {}
    if (d.get("sport") or "ufc") == "ufc" and sport_pause.paused("ufc"):
        return jsonify({"paused": True, "error": sport_pause.message("ufc")}), 409
    text = d.get("csv", "")
    # No CSV pasted? Pull the live slate from DK's public lobby instead, so the
    # builder works straight from the sport (and auto-drops anyone DK has marked
    # unavailable — a scratched player or a postponed fight).
    auto_slate = None
    if not text.strip():
        try:
            import dk
            sp = (d.get("sport") or "ufc").lower()
            if sp in dk.SPORTS:
                excl = d.get("exclude") or []
                if isinstance(excl, str):
                    excl = [x.strip() for x in excl.split(",") if x.strip()]
                got = dk.slate_for(sp, draft_group_id=d.get("draft_group_id"),
                                   exclude_games=excl)
                if got:
                    text = got["csv"]
                    auto_slate = {k: got[k] for k in
                                  ("draft_group_id", "n_players", "n_dropped", "dropped")}
                    auto_slate["starts"] = got.get("starts")
        except Exception as _e:
            # the owner sees "paste your CSV"; the ledger says the lobby failed
            errlog.note("DFS-autoslate", _e, path=str(d.get("sport")))
            auto_slate = None
    if not text.strip():
        return jsonify({"error": "paste your DraftKings salaries CSV "
                                 "(or pass a sport to auto-load tonight's slate)"}), 400
    try:
        roster = int(d.get("roster", 6))
        cap = int(d.get("cap", 50000))
    except (ValueError, TypeError):
        return jsonify({"error": "bad roster/cap"}), 400
    n = tiers.cap_sims(_tier(), d.get("sims", 20000))
    if d.get("sport") == "lol":
        # LoL Classic DFS: captain + role optimizer with team-correlated ceiling.
        import lol_dfs

        def _li(key, default, cast=float):
            try:
                return cast(d.get(key, default))
            except (ValueError, TypeError):
                return default
        obj = d.get("objective")
        obj = obj if obj in ("projection", "ceiling", "leverage") else "projection"
        contest = d.get("contest") if d.get("contest") in ("gpp", "double_up") else None
        try:
            res = lol_dfs.build(
                text, objective=obj, contest=contest,
                contest_size=(int(_li("contest_size", 0, int)) or None),
                entry_fee=max(0.01, _li("entry_fee", 1.0)),
                prize_pool=(_li("prize_pool", 0.0) or None),
                first_prize=(_li("first_prize", 0.0) or None),
                payouts=(d.get("payouts") if isinstance(d.get("payouts"), list) else None))
            if auto_slate and isinstance(res, dict):
                res["dk_slate"] = auto_slate
            _dfs_log("lol", d, res, auto_slate, text)
            return jsonify(res)
        except Exception as e:
            return jsonify({"error": f"lol dfs failed: {e}"}), 502
    if d.get("sport") == "nfl":
        # NFL Classic DFS: positional optimizer + Sleeper-seeded correlated contest sim.
        import nfl_dfs

        def _ni(key, default, cast=float):
            try:
                return cast(d.get(key, default))
            except (ValueError, TypeError):
                return default
        obj = d.get("objective")
        obj = obj if obj in ("projection", "ceiling", "leverage") else "projection"
        contest = d.get("contest") if d.get("contest") in ("gpp", "double_up") else None
        try:
            # the player picker rides its own key: `exclude` above is GAMES
            pick = nfl_dfs.pick_parse(d.get("pick"))
        except ValueError as e:
            return jsonify({"error": f"player picker: {e}", "pick_refused": True}), 400
        if pick and pick.get("mode"):
            # the eligibility modes are a tournament-board experiment (Build on the PC); the sheet stays conservative
            return jsonify({"error": "player picker: an eligibility mode is for Build on the PC; the lineup sheet "
                                     "uses the conservative gate", "pick_refused": True}), 400
        try:
            # 0 / absent is "the slate's own week" (its dates, else its
            # kickoff, else this week); the picker defaulted to Week 1 and an
            # auto-loaded week-6 slate was built on week-1 projections.
            _wk = int(_ni("week", 0, int) or 0)
            res = nfl_dfs.build(
                text, week=(max(1, min(18, _wk)) if _wk else None), objective=obj,
                starts=(auto_slate or {}).get("starts"),
                stack=d.get("stack", True) is not False, contest=contest,
                contest_size=(int(_ni("contest_size", 0, int)) or None),
                entry_fee=max(0.01, _ni("entry_fee", 1.0)),
                prize_pool=(_ni("prize_pool", 0.0) or None),
                first_prize=(_ni("first_prize", 0.0) or None),
                preseason=_nfl_pre_flag(d),
                field_size=int(_ni("field_size", 0, int)) or None,
                n_lineups=max(1, min(20, int(_ni("lineups", 1, int)))),
                uniq=max(1, min(6, int(_ni("uniq", 0, int) or _ni("min_uniq", 2, int)))),
                # auto reads it off the CSV (a showdown export carries CPT rows);
                # the explicit values are the override for when DK posts a
                # one-game CLASSIC slate, which auto cannot tell apart by size.
                # `nfl_mode`, not `mode` -- the DFS payload already carries a
                # `mode` for the racing/UFC builders and reusing it would let a
                # NASCAR setting decide an NFL roster.
                mode=(d.get("nfl_mode") if d.get("nfl_mode") in ("showdown", "classic")
                      else "auto"),
                # DraftKings' own payout table for the contest picked in the tab
                # (dk.contest_detail's tiers); nfl_dfs.payout_table validates it
                # and the sims fall back to the fitted curve without it
                payouts=(d.get("payouts") if isinstance(d.get("payouts"), list) else None),
                pick=pick)
            if auto_slate and isinstance(res, dict):
                res["dk_slate"] = auto_slate
            _dfs_log("nfl", d, res, auto_slate, text)
            if isinstance(res, dict) and not res.get("error"):
                import nfl_projection
                res = nfl_projection.attach(res, nfl_projection.safe(
                    nfl_projection.dfs_sheet, res, res.get("week"), _nfl_pre_flag(d)))
            return jsonify(res)
        except Exception as e:
            return jsonify({"error": f"nfl dfs failed: {e}"}), 502
    if d.get("sport") == "mlb":
        # Baseball DFS is driven by the game simulator (correlated hitter ceilings
        # for stacking) -- a different path from the projection-based racing/UFC.
        import mlb_dfs
        date = d.get("date") or clock.today_et().isoformat()
        objective = "ceiling" if d.get("objective") == "ceiling" else "median"

        def _i(key, default, lo, hi):
            try:
                return max(lo, min(hi, int(d.get(key, default))))
            except (ValueError, TypeError):
                return default

        def _f(key, default, lo, hi):
            try:
                return max(lo, min(hi, float(d.get(key, default))))
            except (ValueError, TypeError):
                return default

        n_lineups = _i("lineups", 1, 1, 150)
        contest = d.get("contest") if d.get("contest") in ("gpp", "double_up") else None
        res = mlb_dfs.build(
            date, text, cap=cap, objective=objective, n_sims=min(6000, n),
            n_lineups=n_lineups, max_exposure=_f("max_exposure", 60, 5, 100),
            min_uniq=_i("min_uniq", 2, 1, 6), stack_min=_i("stack_min", 4, 0, 5),
            contest=contest, field_size=_i("field_size", 600, 100, 1200),
            contest_iters=_i("contest_iters", 500, 50, 800),
            entry_fee=_f("entry_fee", 1.0, 0.01, 100000),
            contest_size=_i("contest_size", 0, 0, 5000000) or None,
            prize_pool=(_f("prize_pool", 0, 0, 1e9) or None),
            first_prize=(_f("first_prize", 0, 0, 1e9) or None),
            include_unconfirmed=bool(d.get("include_unconfirmed")),
            # DK's opener/bulk pitcher badges ride the auto-loaded slate (the
            # CSV format can't carry them) so the card can flag a "PO" trap.
            roles=(auto_slate or {}).get("roles"))
        if auto_slate and isinstance(res, dict):
            res["dk_slate"] = auto_slate
        _dfs_log("mlb", d, res, auto_slate, text)
        return jsonify(res)
    # UFC / F1 / NASCAR: single or multi-lineup portfolio + large-field contest sim.
    def _num(key, default, cast=float):
        try:
            return cast(d.get(key, default))
        except (ValueError, TypeError):
            return default
    contest = d.get("contest") if d.get("contest") in ("gpp", "double_up") else None
    built = simulate.dfs_build(
        text, roster=roster, cap=cap, sport=d.get("sport", "ufc"),
        mode=d.get("mode", "classic"), objective=d.get("objective", "projection"),
        date=d.get("date") or clock.today_et().isoformat(), sims=n,
        n_lineups=max(1, min(150, _num("lineups", 1, int))),
        max_exposure=max(5.0, min(100.0, _num("max_exposure", 60.0))),
        min_uniq=max(1, min(6, _num("min_uniq", 1, int))),
        contest=contest,
        contest_size=(int(_num("contest_size", 0, int)) or None),
        entry_fee=max(0.01, _num("entry_fee", 1.0)),
        prize_pool=(_num("prize_pool", 0.0) or None),
        first_prize=(_num("first_prize", 0.0) or None),
        grid_text=(d.get("grid") or None),
        # DraftKings' own payout table for the contest picked in the tab: the
        # tab always sent it, and this route dropped it, so a UFC card's paid
        # count and ROI were the 20%-paid model curve's (handoff 9.1)
        payouts=(d.get("payouts") if isinstance(d.get("payouts"), list) else None),
        field_size=int(_num("field_size", 0, int)) or None)
    if auto_slate and isinstance(built, dict):
        built["dk_slate"] = auto_slate          # what was auto-loaded, and who DK dropped
    _dfs_log(d.get("sport", "ufc"), d, built, auto_slate, text)
    return jsonify(built)


def _prop_types():
    """Optional prop-type filter from ?types=ML,Total,Hit,... (None = all types)."""
    raw = request.args.get("types")
    if not raw:
        return None
    got = {t.strip() for t in raw.split(",") if t.strip()}
    return got or None


@app.route("/api/calibration/params")
def api_calibration_params():
    """The shared calibration file (calibrate.write_params: every registered
    calibration, the combo maker's blend weights, the Matchups tuning and its
    verdicts), fitted once on the server. The PC fetches it before it builds
    (pc_worker._fetch_params), so a PC-built board is calibrated exactly as a
    server-built one. 404 until the first fit lands."""
    import calibrate
    data = calibrate.file_params()
    if not data:
        return jsonify({"error": "no calibration fitted yet"}), 404
    return jsonify(data)


@app.route("/api/matchups/record")
def api_matchups_record():
    """The Matchups tab's own record for one sport (mx_record.record): graded
    lines, the engine against Kalshi on the same lines, the tab's +EV and
    high-probability picks, calibration, and the tuning each stat has earned.
    SQL sums over per-row scores -- nothing reads the table into memory."""
    import mx_record
    sport = request.args.get("sport", "nba")
    if sport not in mx_record.SPORTS:
        return jsonify({"error": "sport must be nba or nfl"}), 400
    try:
        return jsonify(mx_record.record(sport))
    except Exception as e:
        errlog.note("APP-mx-record", e)
        return jsonify({"error": f"record failed: {type(e).__name__}"}), 502


@app.route("/api/calibration")
def api_calibration():
    """Site-wide calibration audit: per-model temperature, sample size, and
    direction (reined in / sharpened / well-calibrated / accruing / no data)."""
    import calibrate
    try:
        return jsonify(calibrate.report())
    except Exception as e:
        return jsonify({"error": f"calibration report failed: {e}"}), 502


@app.route("/api/predlog/paired")
def api_predlog_paired():
    """Per-ticker rows of one owning bucket beside its shadow buckets
    (predlog.paired_rows) -- the registered NFL deep-weight read is paired per
    game and clustered by week, which the aggregates cannot do. The error-log
    workflow pulls `owner=nfl&shadow=nfl_deep,nfl_book` to the data branch.
    Behind the same auth as every other route."""
    import predlog
    owner = request.args.get("owner", "nfl")
    shadows = [m.strip() for m in (request.args.get("shadow") or "").split(",") if m.strip()]
    if not owner or not shadows:
        return jsonify({"error": "owner and shadow (comma-separated) are required"}), 400
    try:
        predlog.init_db()
        rows = predlog.paired_rows(owner, shadows)
        return jsonify({"owner": owner, "shadows": shadows[:4], "n": len(rows), "rows": rows})
    except Exception as e:
        errlog.note("APP-predlog-paired", e)
        return jsonify({"error": f"paired export failed: {type(e).__name__}"}), 502


@app.route("/api/predlog/cross")
def api_predlog_cross():
    """The comparable record (handoff 9.4; predlog.cross_sport): every bucket's model against the market on the SAME
    graded rows, the edge's SE clustered by event day, each side's calibration, rows with no price counted and
    labelled. Never a ranking of sports (the answer says so). SQL sums only; the error-log workflow pulls it."""
    import predlog
    try:
        predlog.init_db()
        return jsonify(predlog.cross_sport())
    except Exception as e:
        errlog.note("APP-predlog-cross", e)
        return jsonify({"error": f"comparable record failed: {type(e).__name__}"}), 502


@app.route("/api/predlog/rows")
def api_predlog_rows():
    """One bucket's graded rows for research (predlog.research_rows): ticker, Eastern day, the model's figure, the
    market's (null where none was logged), the outcome, own or shadow -- newest first, at most 20,000. A bucket
    sealed for a registered read is refused."""
    import predlog
    model = (request.args.get("model") or "").strip()
    if not model:
        return jsonify({"error": "model is required"}), 400
    try:
        predlog.init_db()
        rows = predlog.research_rows(model)
        if rows is None:
            return jsonify({"error": f"{model} is sealed for a registered read: counts only",
                            "sealed": predlog.SEALED.get(model)}), 403
        return jsonify({"model": model, "n": len(rows), "max": predlog.ROWS_EXPORT_MAX,
                        "columns": ["ticker", "day_et", "prob", "mkt", "outcome", "kind"], "rows": rows})
    except Exception as e:
        errlog.note("APP-predlog-rows", e)
        return jsonify({"error": f"rows export failed: {type(e).__name__}"}), 502


@app.route("/api/sharp")
def api_sharp():
    """Where the models are ACTUALLY sharp, in one table: per predlog bucket,
    the graded record vs the price it was logged beside (vs_market), the
    closing-line movement verdict (close_report -- accrues in days, not
    weeks), and the measured blend weight each sport has earned
    (model_trust). The app already KNEW all of this; it was just buried in
    three modules' internals while picks got chosen by feel."""
    import predlog
    import model_trust
    try:
        predlog.init_db()
        models = {}
        for m, counts in sorted((predlog.status() or {}).items()):
            if m in predlog.SEALED:
                # a registered read's bucket: counts only, no running score
                models[m] = {**counts, "sealed": predlog.SEALED[m]}
                continue
            models[m] = {**counts,
                         "vs_market": predlog.vs_market(m),
                         "close": predlog.close_report(m)}
            if m in predlog.NOTES:
                models[m]["note"] = predlog.NOTES[m]
            if m in ("tennis", "tennis_model"):
                # six tours in one bucket; one can lose while the bucket wins
                models[m]["by_series"] = predlog.by_series(m)
        # the corrections the summaries above already leave out, and every row that LOOKS misfiled (its ticker's
        # date and its logged start more than a day apart) -- candidates for a correction, never applied by code
        corr = [{k: v for k, v in c.items()} for c in predlog.CORRECTIONS]
        return jsonify({"models": models, "trust": model_trust.report(), "corrections": corr,
                        "date_mismatches": predlog.date_mismatches()})
    except Exception as e:
        return jsonify({"error": f"sharp report failed: {e}"}), 502


# The MLB slate is the heaviest board in the app: a cold build simulates every
# game and takes ~54s on four fast cores, which on a half-core instance is several
# MINUTES. Blocking a request for that long does not merely feel slow -- gunicorn
# kills the worker at its timeout, the browser gets a 502 instead of JSON, and the
# page shows "Failed to load slate" with nothing in the app's own logs to explain
# it. Every other heavy board here (NBA, NHL, tennis) already answers 202 and
# builds in the background; this one was the exception.
_slate_inflight = set()
_slate_lock = threading.Lock()


def _slate_ready(date, season):
    """The slate if it is already built and cached, else None. Never blocks."""
    try:
        return baseball.analyze_slate(date, season, cached_only=True)
    except TypeError:
        # Older signature without the flag: fall back to the cache directly so a
        # partial deploy degrades to "slow" rather than "broken".
        hit = baseball._cache.get(("slate", date, season))
        return hit[1] if hit else None
    except Exception:
        return None


@app.route("/api/baseball/today")
def api_baseball_today():
    """Model predictions for a day's MLB slate plus parlay combo suggestions.

    Non-blocking: 202 while the board builds, the frontend polls."""
    date = request.args.get("date") or clock.today_et().isoformat()
    season = request.args.get("season") or date[:4]
    key = (date, season)
    _note_slate_use(date, season)   # keep this board warm while it's in use
    games = _slate_ready(date, season)
    if games is None and baseball.MLB_SIMS_PAUSED:
        # The season switch: say so once, with 200, instead of a 202 the client
        # would poll every six seconds without ever being told why. A board
        # still cached within its TTL is served above as before.
        return jsonify({"date": date, "games": [], "combos": {}, "paused": True,
                        "message": baseball.MLB_SIMS_PAUSED_MSG})
    if games is None:
        with _slate_lock:
            starting = key not in _slate_inflight
            if starting:
                _slate_inflight.add(key)

        if starting:
            def _bg():
                try:
                    baseball.analyze_slate(date, season)
                except Exception as _e:
                    errlog.note("APP-bg", _e)
                finally:
                    with _slate_lock:
                        _slate_inflight.discard(key)
            threading.Thread(target=_bg, daemon=True).start()
        # Stale-while-revalidate: if we have a recent-but-expired board, answer
        # with it NOW rather than making the user watch a rebuild. The five
        # minute TTL is shorter than a trip to the exchange, so "come back to
        # the app" and "the cache just expired" are the same event; 202 turned
        # every return into a one-minute wait for numbers we already had.
        stale, age = baseball.stale_slate(date, season)
        if stale:
            try:
                combos = baseball.combo_context(stale, allow_live=_allow_live())
            except Exception:
                combos = {}
            return jsonify({"date": date, "games": stale, "combos": combos,
                            "stale": True, "stale_age_s": int(age or 0),
                            "refreshing": True})
        return jsonify({"status": "computing", "date": date,
                        "message": "simulating every game on the slate…"}), 202
    try:
        games = baseball.analyze_slate(date, season)
    except Exception as e:
        return jsonify({"error": f"baseball data failed: {e}"}), 502
    # Record the model's PRE-GAME picks so we can grade the real track record.
    # Preview only -- "not Final" also let games in progress through, and a
    # live game poisons the ledger twice over: a first-seen-live game records
    # an in-game price as its "entry", and every board poll during play
    # refreshed close_price with the score's opinion, which turned the CLV
    # stat into a mirror of the win rate (+14.8c of pure hindsight).
    for gm in games:
        if (gm.get("live") or {}).get("state") in (None, "", "Preview"):
            side = "home" if gm["pick_is_home"] else "away"
            store.record_mlb_pick(gm["game_pk"], date, side,
                                  gm["pick"], gm["pick_prob"], gm.get("pick_price_cents"),
                                  pred_total=gm.get("exp_total"),
                                  p_home_model=gm.get("p_home_model"),
                                  p_home_deep=gm.get("p_home_deep"),
                                  prob_raw=gm.get("pick_prob_raw"))
            # Track the latest pre-game price of our side for closing-line
            # value -- same-side only, so a pick that flips across 50% between
            # builds freezes at its last honest close instead of adopting the
            # other team's price.
            store.update_mlb_close(gm["game_pk"], gm.get("pick_price_cents"),
                                   pick_side=side)
    # The auto-built suggestion slips (safest / best value / mixed / live) are no
    # longer produced on every slate load: they cost ~26 MB and seconds of work
    # per request whether or not anyone looked at them, on an instance with no
    # memory to spare. The interactive combo MAKER is untouched and still builds
    # on demand via /api/baseball/parlay; it only needs these two cheap facts.
    combos = baseball.combo_context(games, allow_live=_allow_live())
    # What the factor/deep blend is running on, so a changed weight is visible on
    # the board rather than silently re-shaping every number (the deep engine
    # once sat at 0% for weeks and nothing said so).
    try:
        blend = baseball.deep_blend_info()
    except Exception:
        blend = None
    return jsonify({"date": date, "games": games, "combos": combos,
                    "deep_blend": blend})


# ---- The crypto terminal (2026-11-27, crypto_terminal.py) ------------------------
# Read-only and PAPER ONLY: Kalshi's crypto contracts priced off their own
# settlement rule, the exchange data behind them, and the record. GET routes
# only; nothing here places an order (guards CX-PAPER). The board is a few
# cached HTTP reads and closed-form arithmetic; the record is SQL sums.
@app.route("/api/crypto/board")
def api_crypto_board():
    import crypto_terminal
    coin = (request.args.get("coin") or "BTC").upper()
    if coin not in crypto_terminal.COINS:
        return jsonify({"error": "unknown coin"}), 400
    try:
        tab = request.args.get("tab")
        return jsonify(crypto_terminal.board(coin, tab if tab in ("m15", "hourly", "daily") else None))
    except Exception as e:
        errlog.note("CRYPTO-board", e, path=coin)
        return jsonify({"error": f"crypto board failed: {type(e).__name__}"}), 502


@app.route("/api/crypto/candles")
def api_crypto_candles():
    import crypto_terminal
    coin = (request.args.get("coin") or "BTC").upper()
    try:
        gran = int(request.args.get("gran") or 60)
    except ValueError:
        return jsonify({"error": "bad granularity"}), 400
    if coin not in crypto_terminal.COINS or gran not in crypto_terminal._GRANS:
        return jsonify({"error": "bad params"}), 400
    if not crypto_terminal.ENABLED:
        return jsonify({"coin": coin, "gran": gran, "off": True, "candles": []})
    start, end = request.args.get("start"), request.args.get("end")
    try:
        if start and end:
            # one market window (the chart's span); the models never read this
            return jsonify({"coin": coin, "gran": gran, "source": "Coinbase Exchange public candles",
                            "candles": crypto_terminal.window_candles(coin, gran, int(float(start)), int(float(end)))})
        return jsonify({"coin": coin, "gran": gran, "source": "Coinbase Exchange public candles",
                        "candles": crypto_terminal.candles(coin, gran)})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        errlog.note("CRYPTO-candles", e, path=f"{coin}:{gran}")
        return jsonify({"error": f"candles failed: {type(e).__name__}"}), 502


@app.route("/api/crypto/record")
def api_crypto_record():
    import crypto_terminal
    coin = (request.args.get("coin") or "").upper() or None
    kind = request.args.get("kind") or None
    look = request.args.get("look") or None
    if (coin and coin not in crypto_terminal.COINS) or (kind and kind not in crypto_terminal.CHECKPOINTS) \
            or (look and not look.isdigit()):
        return jsonify({"error": "bad params"}), 400
    try:
        # the background owner's summary file (no scan on a request); a filtered
        # read is one cached computation on a bounded key
        s = crypto_terminal.summary()
        rec = crypto_terminal.record_cached(coin, kind, int(look) if look else None) if (coin or kind or look) else s.get("record")
        return jsonify({"record": rec, "by": s.get("by"), "extra": s.get("extra"), "preds": s.get("preds"), "scen": s.get("scen"), "book": s.get("book"), "lean": s.get("lean"), "as_of": s.get("ts"), "paper_only": True,
                        "decide": {"markets": crypto_terminal.DECIDE_MIN, "days": crypto_terminal.DECIDE_DAYS}})
    except Exception as e:
        errlog.note("CRYPTO-record-api", e)
        return jsonify({"error": f"record failed: {type(e).__name__}"}), 502


# v2 (2026-11-27): the research verdicts the panels print, Kalshi's own price history for one open
# market, and the owner's PAPER positions. The two POST routes write one row to the terminal's own
# SQLite file; nothing is sent to Kalshi but GET reads (guards CX-PAPER).
@app.route("/api/crypto/research")
def api_crypto_research():
    import crypto_terminal
    return jsonify(crypto_terminal.research())


@app.route("/api/crypto/contract")
def api_crypto_contract():
    import crypto_terminal
    coin = (request.args.get("coin") or "").upper()
    ticker = request.args.get("ticker") or ""
    if coin not in crypto_terminal.COINS or not crypto_terminal._series_ok(ticker, coin):
        return jsonify({"error": "bad params"}), 400
    try:
        return jsonify(crypto_terminal.contract_history(coin, ticker))
    except crypto_terminal.Paced:
        # a read crypto chose not to send (its Kalshi budget, or a cooldown after a 429): not an error, and the
        # page keeps the history it has
        return jsonify({"error": "Kalshi reads are paused for a moment", "paced": True})
    except Exception as e:
        errlog.note("CRYPTO-contract", e, path=ticker[:40])
        return jsonify({"error": f"contract history failed: {type(e).__name__}"}), 502


@app.route("/api/crypto/paper")
def api_crypto_paper():
    import crypto_terminal
    try:
        return jsonify(crypto_terminal.paper_positions())
    except Exception as e:
        errlog.note("CRYPTO-paper", e)
        return jsonify({"error": f"paper positions failed: {type(e).__name__}"}), 502


@app.route("/api/crypto/paper/open", methods=["POST"])
def api_crypto_paper_open():
    import crypto_terminal
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(crypto_terminal.paper_open(str(d.get("ticker") or ""), d.get("coin"), d.get("side"),
                                                  qty=d.get("qty"), dollars=d.get("dollars")))
    except (ValueError, TypeError) as e:
        return jsonify({"error": str(e)}), 400
    except crypto_terminal.Paced:
        return jsonify({"error": "Kalshi answered \"too many requests\"; try again in a few seconds"}), 503
    except Exception as e:
        errlog.note("CRYPTO-paper-open", e)
        return jsonify({"error": f"paper open failed: {type(e).__name__}"}), 502


@app.route("/api/crypto/book", methods=["POST"])
def api_crypto_book():
    """The PC's book recorder uploads its snapshots here (pc_worker.py --book): the token door only, a body of
    at most 512 KB and BOOK_UPLOAD_MAX_ROWS rows, every row checked by crypto_terminal.book_ingest."""
    import crypto_terminal
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    if (request.content_length or 0) > 512_000:
        return jsonify({"error": "too large"}), 413
    d = request.get_json(silent=True) or {}
    rows = d.get("rows")
    if not isinstance(rows, list):
        return jsonify({"error": "rows"}), 400
    if len(rows) > crypto_terminal.BOOK_UPLOAD_MAX_ROWS:
        return jsonify({"error": "too many rows"}), 413
    try:
        ins, dropped = crypto_terminal.book_ingest(rows)
        return jsonify({"ok": True, "inserted": ins, "dropped": dropped})
    except Exception as e:
        errlog.note("CRYPTO-book-ingest", e)
        return jsonify({"error": f"ingest failed: {type(e).__name__}"}), 502


@app.route("/api/crypto/paper/close", methods=["POST"])
def api_crypto_paper_close():
    import crypto_terminal
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(crypto_terminal.paper_close(int(d.get("id"))))
    except (ValueError, TypeError) as e:
        return jsonify({"error": str(e)}), 400
    except crypto_terminal.Paced:
        return jsonify({"error": "Kalshi answered \"too many requests\"; try again in a few seconds"}), 503
    except Exception as e:
        errlog.note("CRYPTO-paper-close", e)
        return jsonify({"error": f"paper close failed: {type(e).__name__}"}), 502


@app.route("/api/bets", methods=["GET"])
def api_list_bets():
    return jsonify(store.list_bets())


@app.route("/api/bets", methods=["POST"])
def api_add_bet():
    d = request.get_json(force=True, silent=True) or {}
    try:
        stake = float(d["stake"])
        price = float(d["price_cents"]) if d.get("price_cents") not in (None, "", "null") else None
    except (KeyError, ValueError, TypeError) as e:
        return jsonify({"error": f"bad params: {e}"}), 400
    # The server is the integrity boundary, not the input box: a negative
    # stake turned a lost bet into profit, a price over 100 turned a win into
    # a loss, and float() happily parses "nan" (the 2026-09-10 audit).
    import math
    if not math.isfinite(stake) or stake <= 0:
        return jsonify({"error": "stake must be a positive dollar amount"}), 400
    if price is not None and not (math.isfinite(price) and 0 < price < 100):
        return jsonify({"error": "price_cents must be between 0 and 100, exclusive"}), 400
    kind = d.get("kind", "other")
    bid = store.add_bet(kind, d.get("description", ""), d.get("side"),
                        stake, price, d.get("notes"))
    return jsonify({"id": bid}), 201


@app.route("/api/bets/<int:bet_id>/settle", methods=["POST"])
def api_settle_bet(bet_id):
    d = request.get_json(force=True, silent=True) or {}
    m = store.settle_bet(bet_id, d.get("status", ""))
    if m is None:
        return jsonify({"error": "bad status or bet not found"}), 400
    return jsonify(m)


@app.route("/api/bets/<int:bet_id>", methods=["DELETE"])
def api_delete_bet(bet_id):
    store.delete_bet(bet_id)
    return jsonify({"ok": True})


@app.route("/api/sports/meta")
def api_sports_meta():
    import sports
    return jsonify({k: v["label"] for k, v in sports.SPORTS.items()})


@app.route("/api/sports/<sport_key>")
def api_sports(sport_key):
    import sports
    try:
        events = sports.get_events(sport_key)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": f"kalshi fetch failed: {e}"}), 502
    grid = None
    # Racing: overlay an independent grid-based win model to surface real edge
    # (Pro+). Falls back silently to the de-vig favorite for free users.
    if sport_key in ("nascar", "f1") and tiers.has_feature(_tier(), "racing_picks"):
        try:
            import racing
            events, grid = racing.race_board(sport_key, events,
                                             date=clock.today_et().isoformat())
        except Exception:
            grid = None
    return jsonify({"sport": sport_key, "events": events, "grid": grid,
                    "racing_locked": (sport_key in ("nascar", "f1")
                                      and not tiers.has_feature(_tier(), "racing_picks"))})


@app.route("/api/racing/dfs")
def api_racing_dfs():
    """Scenario-coherent DK lineups for the next F1/NASCAR race: correlated
    finish-order sims -> real DK scoring -> per-scenario optimal builds, with
    duplication estimates (small pools duplicate; uniqueness is equity)."""
    kind = (request.args.get("kind") or "f1").lower()
    if kind not in ("f1", "nascar"):
        return jsonify({"error": "kind must be f1 or nascar"}), 400
    try:
        import racing_dfs
        data = racing_dfs.board(kind)
    except Exception as e:
        return jsonify({"error": f"racing dfs failed: {e}"}), 502
    if data is None:
        return jsonify({"error": "simulating the race in the background - retry shortly"}), 502
    return jsonify(data)


_live_cache = {"ts": 0.0, "data": None}


@app.route("/api/sports/live")
def api_sports_live():
    """Every game we track that's being played RIGHT NOW, confirmed from each
    league's live scoreboard (not market-timing guesses). MLB carries its richer
    inning/base-out feed; the other tracked leagues come from ESPN scoreboards and
    surface the moment a game flips to in-progress."""
    import time as _t
    now = _t.time()
    if _live_cache["data"] and now - _live_cache["ts"] < 30:
        return jsonify(_live_cache["data"])
    out = []
    # MLB: richer dedicated feed (inning + score).
    try:
        today = clock.today_et().isoformat()
        for gm in baseball._schedule(today, today[:4]):
            lv = gm.get("live") or {}
            if lv.get("state") == "Live":
                out.append({
                    "sport": "⚾ MLB", "confirmed": True,
                    "title": f"{gm['away_name']} @ {gm['home_name']}",
                    "detail": f"{lv.get('inning_state', '')} {lv.get('inning', '')}".strip(),
                    "score": f"{lv.get('away_runs', 0)}–{lv.get('home_runs', 0)}",
                    "nav": {"tab": "baseball", "pk": gm["game_pk"]},
                })
    except Exception as _e:
        errlog.note("APP-api_sports_live", _e)
    # Every other tracked team sport, confirmed live from its ESPN scoreboard.
    try:
        import live as _live
        out.extend(_live.confirmed_live())
    except Exception as _e:
        errlog.note("APP-api_sports_live-2", _e)
    data = {"games": out, "confirmed_count": sum(1 for g in out if g["confirmed"])}
    _live_cache.update(ts=now, data=data)
    return jsonify(data)


@app.route("/api/weather/meta")
def api_weather_meta():
    import weather_markets
    return jsonify({k: v["label"] for k, v in weather_markets.CITIES.items()})


@app.route("/api/weather/<city>")
def api_weather_city(city):
    import weather_markets
    try:
        return jsonify(weather_markets.get_city(city))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": f"fetch failed: {e}"}), 502


def _allow_live():
    """Whether the caller opted in to betting games already under way. Off unless
    explicitly ticked -- a live board is priced from a snapshot that is seconds
    old, so it must never be the silent default."""
    v = (request.args.get("live") or "").strip().lower()
    return v in ("1", "true", "yes", "on")


@app.route("/api/futures/modeled")
def api_futures_modeled():
    """Long-dated markets our season simulators actually model, ranked by
    expected return to settlement.

    Unlike /api/futures (market-only, no edge claim), these rows carry a model
    number, so expected return can be genuinely positive. It is blended with the
    market at the weight that sport's model has EARNED on graded results."""
    import mfutures as _mf
    def num(name, default=None, lo=None, hi=None):
        v = request.args.get(name)
        if v in (None, ""):
            return default
        try:
            x = float(v)
        except ValueError:
            return default
        if lo is not None:
            x = max(lo, x)
        if hi is not None:
            x = min(hi, x)
        return x
    def flag(name, default=False):
        v = request.args.get(name)
        if v in (None, ""):
            return default
        return v.strip().lower() in ("1", "true", "yes", "on")
    try:
        data = _mf.board(
            q=request.args.get("q", ""),
            sort=request.args.get("sort", "best"),
            sports=[x for x in (request.args.get("sports", "") or "").split(",") if x],
            markets=[x for x in (request.args.get("markets", "") or "").split(",") if x],
            min_prob=num("min_prob", 0, 0, 100),
            max_days=num("max_days", None, 1, 40000),
            limit=int(num("limit", 60, 1, 400)),
            include_suspect=flag("include_suspect", False),
            positive_only=flag("positive_only", True),
            in_season_only=flag("in_season", False),
        )
        if data.get("building"):
            return jsonify({"building": True,
                            "error": "running the season simulations - retry shortly"}), 202
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": f"modeled futures failed: {e}"}), 502


@app.route("/api/futures")
def api_futures():
    """Long-dated Kalshi contracts, ranked by what they pay per year.

    Deliberately market-only: no model, no edge claim. The board answers "given
    how likely this is and how long my money is tied up, what does it pay?" and
    shows the loss chance next to every yield."""
    import futures as _fut
    q = request.args.get("q", "")
    sort = request.args.get("sort", "best")

    def num(name, default=None, lo=None, hi=None):
        v = request.args.get(name)
        if v in (None, ""):
            return default
        try:
            x = float(v)
        except ValueError:
            return default
        if lo is not None:
            x = max(lo, x)
        if hi is not None:
            x = min(hi, x)
        return x
    try:
        data = _fut.board(
            q=q, sort=sort,
            min_prob=num("min_prob", _fut.DEFAULT_MIN_PROB, 1, 100),
            max_days=num("max_days", None, 1, 40000),
            min_days=num("min_days", _fut.MIN_DAYS, 1, 40000),
            min_volume=num("min_volume", None, 0, 1e9),
            limit=int(num("limit", 60, 1, 500)),
        )
        if data.get("building"):
            # First hit after a cold start: the sweep is ~40 pages and runs on a
            # background thread rather than holding the request open.
            return jsonify({"building": True,
                            "error": "scanning Kalshi's long-dated markets - retry shortly"}), 202
        data["summary"] = _fut.summary()
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": f"futures load failed: {e}"}), 502


@app.route("/api/combine/meta")
def api_combine_meta():
    import combine
    return jsonify({"categories": combine.open_categories(), "types": combine.CATEGORY_TYPES})


@app.route("/api/combine")
def api_combine():
    """Cross-category parlay (MLB, NFL, NBA, NHL, UFC, tennis, golf),
    tuned to a target per-leg confidence."""
    import combine
    date = request.args.get("date") or clock.today_et().isoformat()
    season = date[:4]
    cats = [c for c in (request.args.get("cats", "") or "").split(",") if c]
    if not cats:
        cats = list(combine.open_categories())
    try:
        legs = tiers.cap_legs(_tier(), request.args.get("legs", 3))
        target = float(request.args.get("target", 65))
        payout = request.args.get("payout")
        payout = float(payout) if payout not in (None, "", "0") else None
    except ValueError:
        return jsonify({"error": "bad legs/target"}), 400
    # Each target (legs / payout) is "require" (hard) / "prefer" (recommend) /
    # "off", combined by conn ('and'/'or') -- same controls as the baseball maker.
    modes = ("require", "prefer", "off")
    legs_mode = request.args.get("legs_mode", "prefer")
    payout_mode = request.args.get("payout_mode")
    conn = "and" if request.args.get("conn") == "and" else "or"
    if legs_mode not in modes:
        legs_mode = "prefer"
    if payout_mode is not None and payout_mode not in modes:
        payout_mode = None
    # Per-sport leg-type filter (the maker's type chips). Present-but-empty means
    # every catalogued type is turned off; absent means no filtering.
    types = ([t for t in request.args.get("types", "").split(",") if t]
             if "types" in request.args else None)
    # Per-sport leg budget: "mlb:0,tennis:2" -> {mlb: 0 (all), tennis: 2}. When
    # present, the combo is built from these counts per sport instead of one floor.
    per_cat = {}
    for pair in (request.args.get("per_cat", "") or "").split(","):
        if ":" in pair:
            k, _, v = pair.partition(":")
            try:
                if k.strip():
                    per_cat[k.strip()] = max(0, min(40, int(v)))
            except ValueError:
                continue
    try:
        return jsonify(combine.build(cats, legs, target, date, season, target_payout=payout,
                                     max_legs=tiers.cap_legs(_tier(), 30),
                                     legs_mode=legs_mode, payout_mode=payout_mode, conn=conn,
                                     types=types, per_cat=(per_cat or None),
                                     allow_live=_allow_live()))
    except Exception as e:
        return jsonify({"error": str(e)}), 502


@app.route("/api/combine/recommended")
def api_combine_recommended():
    """Auto-built safest / best-value / best parlays from the checked sports."""
    import combine
    date = request.args.get("date") or clock.today_et().isoformat()
    season = date[:4]
    cats = [c for c in (request.args.get("cats", "") or "").split(",") if c]
    if not cats:
        return jsonify({"error": "no_cats", "counts": {}})
    types = ([t for t in request.args.get("types", "").split(",") if t]
             if "types" in request.args else None)
    try:
        return jsonify(combine.recommended(cats, date, season,
                                           max_legs=tiers.cap_legs(_tier(), 30),
                                           types=types, allow_live=_allow_live()))
    except Exception as e:
        return jsonify({"error": str(e)}), 502


@app.route("/api/baseball/parlay")
def api_baseball_parlay():
    """Build an N-leg parlay tuned to a target per-leg confidence, picking the
    optimal line (hits 1+/2+, run total, moneyline/spread) for each leg."""
    date = request.args.get("date") or clock.today_et().isoformat()
    season = request.args.get("season") or date[:4]
    try:
        legs = tiers.cap_legs(_tier(), request.args.get("legs", 3))
        target = float(request.args.get("target", 65))
        payout = request.args.get("payout")
        payout = float(payout) if payout not in (None, "", "0") else None
    except ValueError:
        return jsonify({"error": "bad legs/target"}), 400
    try:
        games = baseball.analyze_slate(date, season)
    except Exception as e:
        return jsonify({"error": f"baseball data failed: {e}"}), 502
    combo = baseball.build_target_parlay(games, legs, target, target_payout=payout,
                                         max_legs=tiers.cap_legs(_tier(), 30), types=_prop_types(),
                                         allow_live=_allow_live())
    return jsonify({"combo": combo})


@app.route("/api/baseball/rotations")
def api_baseball_rotations():
    """Projected starting pitchers for the coming days, per team: announced
    probables where MLB has named them (89% at D+1, zero at D+5), rest-cadence
    order-cycling where it hasn't. Point-in-time backtested: the pure projection
    beats a naive repeat-the-order baseline at every horizon, and live use only
    improves on that because announcements anchor the front."""
    import rotation
    try:
        horizon = max(2, min(14, int(request.args.get("days", 8))))
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    try:
        proj = rotation.project(horizon=horizon)
    except Exception as e:
        return jsonify({"error": f"rotation projection failed: {e}"}), 502
    abbr = {}
    try:
        abbr = baseball._abbr_map(str(clock.today_et().year))
    except Exception as _e:
        errlog.note("APP-api_baseball_rotations", _e)
    return jsonify({"days": horizon,
                    "teams": {str(tid): {"abbr": abbr.get(tid), "starts": rows}
                              for tid, rows in proj.items()}})


@app.route("/api/baseball/season")
def api_baseball_season():
    """Our season Monte Carlo (division/playoff/pennant/WS odds + win totals) and
    the resulting edges vs Kalshi futures markets."""
    import season_sim
    season = request.args.get("season") or str(clock.today_et().year)
    try:
        sims = tiers.cap_sims(_tier(), request.args.get("sims", 4000))
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    try:
        sim = season_sim.cached(season, n=sims)
        fut = season_sim.futures_edges(season, sim=sim)
    except Exception as e:
        return jsonify({"error": f"season sim failed: {e}"}), 502
    teams = [{k: v for k, v in t.items() if k != "_wins_sample"} for t in sim["teams"]]
    return jsonify({"season": season, "n_sims": sim["n_sims"],
                    "n_games_left": sim["n_games_left"], "teams": teams,
                    "futures": fut["edges"], "futures_summary": fut["summary"],
                    "n_liquid": fut.get("n_liquid")})


@app.route("/api/baseball/futures")
def api_baseball_futures():
    """Futures board: pick a market (World Series / pennant / division / playoffs /
    win-total line) and get the full ranked team list — how many of the N sims
    each team won it, our model %, Kalshi and Polymarket. Built for the dropdown +
    search UI."""
    import season_sim
    season = request.args.get("season") or str(clock.today_et().year)
    try:
        sims = tiers.cap_sims(_tier(), request.args.get("sims", 4000))
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    # The deep 4,000-season pitch-by-pitch run is the headline: serve it by
    # default whenever a completed run is cached. Only ?engine=fast forces the
    # instant Pythagorean board (the cold-start fallback before the first deep run).
    if request.args.get("engine") != "fast":
        _deep_refresh()             # adopt a run a sibling worker finished
        agg = _deep.get("agg")
        if agg and _deep.get("season") == season:
            try:
                import deep_cache
                board = season_sim.deep_board(agg, season)
                board["age_sec"] = deep_cache.age("mlb_deep")
                return jsonify(board)
            except Exception as e:
                return jsonify({"error": f"deep board failed: {e}"}), 502
    try:
        board = season_sim.board_cached(season, n=sims)
    except Exception as e:
        return jsonify({"error": f"season sim failed: {e}"}), 502
    return jsonify(board)


@app.route("/api/racing/<sport>")
def api_racing_season(sport):
    """Deep full-season motorsport sim -> championship odds. F1 simulates
    qualifying + race (+ sprints) over the remaining calendar; NASCAR runs the
    playoff bracket. Best-effort Polymarket champion prices attached."""
    import deep_cache
    import time as _t
    sport = (sport or "").lower()
    if sport not in ("f1", "nascar"):
        return jsonify({"error": "unknown sport"}), 404
    # Served from the weekly disk cache (shared by everyone); computed inline on a
    # cold miss since the racing sims are cheap. The scheduler refreshes weekly.
    try:
        data, ts = deep_cache.load(sport)
        if data is None:
            data, ts = deep_cache.run_sync(sport)
    except Exception as e:
        return jsonify({"error": f"sim failed: {e}"}), 502
    if not data:
        return jsonify({"error": "no season data available"}), 502
    data = dict(data)
    data["generated_at"] = ts
    data["age_sec"] = (_t.time() - ts) if ts else None
    # Live Kalshi prices on the championship + upcoming-race markets (model stays
    # weekly-cached; prices fetched fresh per request).
    try:
        import racing_prices
        racing_prices.attach(data)
    except Exception as _e:
        errlog.note("APP-api_racing_season", _e)
    return jsonify(data)


# The latest NBA / NHL season runs, kept in-process behind the file's mtime
# (the nightly saves in one worker or the PC uploads; every worker adopts it on
# its next read), and the priced board for a minute.
_pro_season = {}


def _pro_season_payload(league):
    import deep_cache
    key = f"{league}_season"
    try:
        m = os.stat(deep_cache._path(key)).st_mtime
    except OSError:
        return None
    hit = _pro_season.get(league)
    if not hit or hit["mtime"] != m:
        payload, _ts = deep_cache.load(key)
        hit = {"mtime": m, "payload": payload if isinstance(payload, dict) and payload.get("n") else None,
               "board": None, "board_at": 0}
        _pro_season[league] = hit
    return hit


@app.route("/api/pro/season/<league>")
def api_pro_season(league):
    """NBA / NHL futures board (Featured tab): the season through the real
    format, every Kalshi season market the run can price, YES and NO edges
    net of the taker fee."""
    import deep_cache
    import pro_season_job
    league = (league or "").lower()
    if league not in ("nba", "nhl"):
        return jsonify({"error": "unknown league"}), 404
    hit = _pro_season_payload(league)
    if not hit or not hit["payload"]:
        st = deep_cache.status(f"{league}_season")
        return jsonify({"error": f"The {league.upper()} season run has not finished yet - it runs nightly "
                                 "(about ten minutes; the PC takes it when it is on).",
                        "running": st.get("running")}), 202
    if not hit["board"] or time.time() - hit["board_at"] > 60:
        try:
            hit["board"] = pro_season_job.futures_board(league, hit["payload"])
            hit["board_at"] = time.time()
        except Exception as e:
            errlog.note("APP-pro-season-board", e)
            return jsonify({"error": f"board failed: {e}"}), 502
    b = dict(hit["board"])
    b["age_sec"] = deep_cache.age(f"{league}_season")
    return jsonify(b)


@app.route("/api/pro/season/<league>/team")
def api_pro_season_team(league):
    import pro_season_job
    league = (league or "").lower()
    hit = _pro_season_payload(league) if league in ("nba", "nhl") else None
    d = pro_season_job.team_detail(league, (hit or {}).get("payload"), request.args.get("abbr") or "")
    return jsonify(d) if d else (jsonify({"error": "no simulated season for that team yet"}), 404)


@app.route("/api/pro/season/<league>/status")
def api_pro_season_status(league):
    import deep_cache
    league = (league or "").lower()
    if league not in ("nba", "nhl"):
        return jsonify({"error": "unknown league"}), 404
    key = f"{league}_season"
    st = deep_cache.status(key)
    hit = _pro_season_payload(league)
    _pp = deep_cache.pc_pending(key, max_age=_DEEP_PC_WAIT_S)
    return jsonify({"running": st.get("running"), "ready": bool(hit and hit["payload"]),
                    "age_sec": deep_cache.age(key), "last": deep_cache.run_state(key),
                    "queued": key in deep_cache._json_read(deep_cache._RERUN_REQ),
                    "pc_pending_s": round(time.time() - _pp) if _pp else None})


@app.route("/api/pro/<league>")
def api_pro_league(league):
    """Roster-aware preseason futures projection for the NFL. The NBA and NHL
    answer with their season board (/api/pro/season/<league>): the old
    projection's cache would otherwise be served stale forever, and a cold
    miss ran its 4,000 seasons inside a web worker."""
    import deep_cache
    import time as _t
    league = (league or "").lower()
    if league in ("nba", "nhl"):
        return api_pro_season(league)
    if league != "nfl":
        return jsonify({"error": "unknown league"}), 404
    data, ts = deep_cache.load(league)
    if data is None:
        started = deep_cache.run_job(league, force=True)
        st = deep_cache.status(league)
        return jsonify({"status": "computing" if (started or st["running"]) else "unavailable",
                        "league": league, "running": st["running"]}), 202
    data = dict(data)
    data["generated_at"] = ts
    data["age_sec"] = (_t.time() - ts) if ts else None
    try:
        import pro_prices
        pro_prices.attach(league, data)
    except Exception as _e:
        errlog.note("APP-api_pro_league", _e)
    return jsonify(data)


# The latest deep NFL run, kept in-process behind the file's mtime: the
# nightly saves in one worker (or the PC uploads), every worker adopts it on
# its next read. {mtime, agg}.
_nfl_deep = {"mtime": None, "agg": None}


def _nfl_deep_agg(season=None):
    """The deep NFL aggregate for `season` (default: the current NFL season),
    or None when no completed run is on disk."""
    import deep_cache
    import nfl_season
    season = int(season or nfl_season._season())
    try:
        m = os.stat(deep_cache._path("nfl_deep")).st_mtime
    except OSError:
        return None
    if _nfl_deep.get("mtime") != m or not _nfl_deep.get("agg"):
        payload, _ts = deep_cache.load("nfl_deep")
        _nfl_deep["agg"] = payload if isinstance(payload, dict) and payload.get("n") else None
        _nfl_deep["mtime"] = m
    agg = _nfl_deep.get("agg")
    if agg and int(agg.get("season") or 0) == season:
        return agg
    return None


def _nfl_futures_records(b):
    """The futures rows' W-L-T from ESPN's CURRENT standings (nfl_live's cache,
    never a fetch on this path). The deep run's own record is whatever its
    schedule held when it ran -- nightly, so up to a day behind the last whistle
    -- and the drive sim's counted a tie as a loss. The sim's figures stay the
    run's; `sim_behind` names the clubs whose record the standings have moved
    past, and `records_asof` is when the standings were read."""
    try:
        import nfl_live
        recs, ts = nfl_live.records_snapshot(int(b.get("season") or nfl_live._season()))
        if not recs:
            return b
        behind = set()
        for m in (b.get("markets") or {}).values():
            for r in m.get("teams") or []:
                x = recs.get(r.get("abbr"))
                if not x:
                    continue
                if (r.get("wins"), r.get("losses"), r.get("ties") or 0) != (x["w"], x["l"], x["t"]):
                    behind.add(r.get("abbr"))
                r["wins"], r["losses"], r["ties"] = x["w"], x["l"], x["t"]
        b["records_asof"] = ts
        b["sim_behind"] = sorted(behind)
    except Exception as _e:
        errlog.note("APP-nfl-futures-records", _e)
    return b


@app.route("/api/nfl/futures")
def api_nfl_futures():
    """NFL futures board (Featured tab): Super Bowl / conference / division /
    No. 1 seed / playoffs / win-total lines, priced vs the live Kalshi futures
    series. The play-by-play deep run (nfl_deep_season) is the headline
    whenever a completed run is on disk; ?engine=fast forces the ratings
    season sim, which is also the cold-start fallback before the first run.
    Mirrors /api/baseball/futures."""
    if request.args.get("engine") != "fast":
        agg = _nfl_deep_agg()
        if agg:
            try:
                import deep_cache
                import nfl_deep_season
                b = nfl_deep_season.futures_board(agg)
                b["age_sec"] = deep_cache.age("nfl_deep")
                return jsonify(_nfl_futures_records(b))
            except Exception as e:
                errlog.note("APP-nfl-deep-board", e)
    try:
        import nfl_season
        b = nfl_season.futures_board(n=tiers.cap_sims(_tier(), request.args.get("sims", 4000)))
    except Exception as e:
        return jsonify({"error": f"nfl season sim failed: {e}"}), 502
    if not b:
        return jsonify({"error": "NFL schedule not available yet"}), 502
    return jsonify(_nfl_futures_records(b))


@app.route("/api/nfl/deep/status")
def api_nfl_deep_status():
    """Progress and freshness of the deep NFL run -- the poll behind the
    Featured tab's loading bar, read from the shared progress file because
    the run happens in ONE worker and this lands on any of them."""
    import deep_cache
    import nfl_deep_season
    p = nfl_deep_season.progress_read()
    if p.get("running") and p.get("started"):
        done, total = p.get("done", 0), p.get("total", 1) or 1
        elapsed = time.time() - p["started"]
        p["pct"] = round(100 * done / total, 1)
        p["eta_sec"] = round(elapsed / done * (total - done)) if done else None
    p["ready"] = _nfl_deep_agg() is not None
    p["age_sec"] = deep_cache.age("nfl_deep")
    p["queued"] = "nfl_deep" in deep_cache._json_read(deep_cache._RERUN_REQ)
    p["last"] = deep_cache.run_state("nfl_deep")
    _pp = deep_cache.pc_pending("nfl_deep", max_age=_DEEP_PC_WAIT_S)
    p["pc_pending_s"] = round(time.time() - _pp) if _pp else None
    return jsonify(p)


@app.route("/api/cfb/futures")
def api_cfb_futures():
    """College Football Playoff board: national-championship + make-the-Playoff
    odds from a 4,000-season drive-engine Monte Carlo with the 12-team CFP,
    priced vs Kalshi's college futures. Served from the nightly deep-season
    cache; a cold hit computes a smaller run in-line."""
    try:
        import cfb
        b = cfb.futures_board()
    except Exception as e:
        return jsonify({"error": f"cfb season sim failed: {e}"}), 502
    if not b:
        return jsonify({"error": "CFB schedule not available yet"}), 502
    return jsonify(b)


@app.route("/api/nfl/team")
def api_nfl_team():
    """Per-player projected season stat lines for one NFL team — Sleeper's
    projections preseason, blending in real weekly stats once games are played.
    Needs ?abbr=KC."""
    abbr = (request.args.get("abbr") or "").upper()
    if not abbr:
        return jsonify({"error": "abbr required"}), 400
    # The deep run's view first (record, projected wins, seeds, every remaining
    # game with BOTH sides' probabilities, the unit profile; the player lines
    # ride inside it); the Sleeper-only view when no run is on disk.
    agg = _nfl_deep_agg() if request.args.get("engine") != "fast" else None
    if agg:
        try:
            import nfl_deep_season
            d = nfl_deep_season.team_detail(agg, abbr)
            if d:
                return jsonify(d)
        except Exception as e:
            errlog.note("APP-nfl-deep-team", e)
    try:
        import nfl_season
        return jsonify(nfl_season.team_detail(abbr))
    except Exception as e:
        return jsonify({"error": f"team detail failed: {e}"}), 502


# /api/nfl/teams lived here: it persisted the best-ball drafter's saved teams.
# The Draft tab was removed, and the removal took _TEAMS_PATH with it while
# leaving the endpoint behind, so every call raised NameError -- silently on GET
# (the bare `except` returned an empty team list) and as a 500 on POST. Nothing in
# the frontend referenced it. Deleted rather than repaired: there is no drafter
# left to save teams for.


@app.route("/api/ufc")
def api_ufc():
    """UFC card simulator: per-bout win odds, method/round and each fighter's DK
    projection, with live Kalshi prices + edges. The board (model) is cached; a
    cold start computes in the background and returns 202 until ready."""
    if sport_pause.paused("ufc"):
        return jsonify({"paused": True, "error": sport_pause.message("ufc")})
    try:
        import ufc_sim
        board = ufc_sim.board()
    except Exception as e:
        return jsonify({"error": f"ufc sim failed: {e}"}), 502
    if not board:
        return jsonify({"status": "computing",
                        "message": "rating every fighter from their fight history…"}), 202
    try:
        import ufc_prices
        ufc_prices.attach(board)
    except Exception as _e:
        errlog.note("APP-api_ufc", _e)
    return jsonify(board)


@app.route("/api/lol")
def api_lol():
    """League of Legends esports board: the pro slate with each team's roster,
    per-player projections (from Leaguepedia per-map history), and a DK Pick 6
    board of More/Less kill/assist/CS picks. Cold build is slow (paced, rate-
    limited wiki API); cached 15 min."""
    try:
        import lol
        data = lol.board(max_matches=6)
    except Exception as e:
        return jsonify({"error": f"lol data failed: {e}"}), 502
    if not data:
        return jsonify({"error": "no LoL data available yet (loading / rate-limited - retry shortly)"}), 502
    return jsonify(data)


@app.route("/api/lol/futures")
def api_lol_futures():
    """Championship odds (who wins the split / MSI) for one tournament, from an
    Elo + bracket Monte Carlo. ?page=<OverviewPage>."""
    page = request.args.get("page")
    if not page:
        return jsonify({"error": "missing tournament page"}), 400
    try:
        import lol
        data = lol.sim_tournament(page)
    except Exception as e:
        return jsonify({"error": f"lol futures failed: {e}"}), 502
    if not data:
        return jsonify({"error": "no data for that tournament yet (loading / rate-limited)"}), 502
    return jsonify(data)


@app.route("/api/nfl/week")
def api_nfl_week():
    """NFL week board: modeled score, win%, yards/TDs + key players per game.
    Non-blocking (heavy ESPN fan-out) -- returns 502 while the board builds; the
    frontend polls. ?week=1 (regular season; preseason is skipped)."""
    try:
        week = int(request.args.get("week", 1))
    except ValueError:
        week = 1
    week = max(1, min(18, week))
    try:
        import nfl_live
        data = nfl_live.board(week=week)
    except Exception as e:
        return jsonify({"error": f"nfl data failed: {e}"}), 502
    if not data:
        return jsonify({"error": "no NFL data yet (building in the background - retry shortly)"}), 502
    try:
        data = nfl_live.overlay(dict(data, asof={"board": data.get("built_at")}))
    except Exception as _e:
        errlog.note("APP-nfl-week-overlay", _e)
    import nfl_projection
    return jsonify(nfl_projection.attach(data, nfl_projection.safe(nfl_projection.week_ratings, data)))


@app.route("/api/nba/slate")
def api_nba_slate():
    """NBA daily slate (possession engine; lights up when the season tips off)."""
    date = request.args.get("date") or None
    try:
        import basket
        data = basket.board("nba", date)
    except Exception as e:
        return jsonify({"error": f"nba slate failed: {e}"}), 502
    if not data:
        return jsonify({"error": "simulating the slate in the background - retry shortly"}), 502
    return jsonify(data)


# ---- NBA DFS (nba_dfs.py): the owner's DraftKings salary file or DraftKings' pool, the rules, the exact optimizer,
# late swap and the upload file. Stateless: the tab holds the file's text and posts it with each request; every
# request re-reads it, so an export is always checked against the file the lineups were built from.
_NBA_DFS_CSV_MAX = 400_000          # a nine-game DraftKings NBA file is 35 KB


def _nba_dfs_input(d):
    """(slate, csv text) from a request body: the owner's file (`csv`) or DraftKings' pool for a draft group
    (`dg`, read through dk's relay-aware fetch). nba_dfs.SlateError says what is wrong. The slate carries `file_ts`,
    when DraftKings' words in it were read (`csv_ts`: the pool's own read time, or the uploaded file's; None when the
    request does not say): only a file OLDER than ESPN clearing a man gives way to it (nba_dfs.status_record).
    `file_dated` False (`csv_undated`): that time is only when text was pasted, the LATEST its words can be from --
    enough for that rule, not to call them newer than a dated file's (nba_dfs_live.register_pool)."""
    import nba_dfs
    text = d.get("csv") if isinstance(d.get("csv"), str) else ""
    fts = d.get("csv_ts")
    if isinstance(fts, bool) or not isinstance(fts, (int, float)) or not (0 < fts <= time.time() + 120):
        fts = None                               # unknown, or a clock ahead of ours: no man is let in on it
    dated = d.get("csv_undated") is not True
    if not text.strip() and d.get("dg"):
        got = nba_dfs.fetch_pool(d.get("dg"))
        if not got:
            raise nba_dfs.SlateError("DraftKings did not return that slate's players (try again, or load the "
                                     "salary file you downloaded)")
        if got.get("error"):
            raise nba_dfs.SlateError(got["error"])
        text = got["csv"]
        fts, dated = got["fetched_ts"] - (got.get("age_s") or 0) if got.get("fetched_ts") else None, True
    if not text.strip():
        raise nba_dfs.SlateError("load DraftKings' NBA salary file (or pick a DraftKings slate)")
    if len(text) > _NBA_DFS_CSV_MAX:
        raise nba_dfs.SlateError("that file is far larger than a DraftKings NBA salary file")
    return dict(nba_dfs.parse_csv(text), file_ts=fts, file_dated=dated), text


def _nba_minutes_model(d):
    """The second minutes model when the request's switch is on (nba_dfs_live.ALT), else None: the standard one."""
    import nba_dfs_live
    return nba_dfs_live.ALT if d.get("minutes_model") == nba_dfs_live.ALT else None


def _nba_dfs_proj(slate, minutes_model=None):
    """The file's projections (nba_dfs.load_projections: read only here) with the injury watch's newest reads and
    the owner's overrides laid on (nba_dfs.live_overlay, per request). `minutes_model`: the owner's switch."""
    import nba_dfs
    try:
        pj = nba_dfs.load_projections(slate, minutes_model=minutes_model)
    except Exception as e:                     # the projection model is another workstream's: say so, build nothing
        errlog.note("NBADFS-proj-route", e, path=slate.get("signature"))
        pj = {"available": False, "players": {}, "worlds": None, "n_worlds": 0, "meta": {}, "counts": {},
              "why": f"projections failed to load ({type(e).__name__}); nothing is built"}
    return nba_dfs.live_overlay(slate, pj)


@app.route("/api/nba/dfs/pool")
def api_nba_dfs_pool():
    """DraftKings' player pool for one NBA draft group as DraftKings' own salary-file text (nba_dfs.
    csv_from_draftables: the same ids, slots, salaries and Eastern Game Info as the file DraftKings exports)."""
    import nba_dfs
    locked = _locked("dfs")
    if locked:
        return locked
    try:
        dg = int(request.args.get("dg") or 0)
    except ValueError:
        dg = 0
    if not dg:
        return jsonify({"error": "dg (draft group) required"}), 400
    got = nba_dfs.fetch_pool(dg)
    if not got:
        import dk
        import dk_relay
        # a timeout or a 5xx is no refusal since 2026-12-04 (dk.read_failure_kind): say DraftKings did not answer
        last = dk.last_failure(dk._DRAFTABLES.format(dg=dg)) or {}
        msg = ("DraftKings refused this server's request for the player pool; your PC relays it within about a "
               "minute when it is on -- or load the salary file you downloaded" if dk_relay.refused_recently()
               else f"DraftKings did not answer this server's request for the player pool ({last['why']}); try "
                    f"again in a minute" if last.get("kind") == "unanswered"
               else "DraftKings returned no players for that slate")
        return jsonify({"error": msg}), 503
    if got.get("error"):
        return jsonify({"error": got["error"]}), 502
    return jsonify(got)


@app.route("/api/nba/dfs/slate", methods=["POST"])
def api_nba_dfs_slate():
    """The pool table: every player in the file with the projection's figures where there is one (never
    DraftKings' historical average in its place), each player's availability gate (nba_availability, no
    confirmations: the tab holds the owner's), the games, the projection status and the rules."""
    import nba_dfs
    locked = _locked("dfs")
    if locked:
        return locked
    d = request.get_json(force=True, silent=True) or {}
    try:
        slate, _text = _nba_dfs_input(d)
    except nba_dfs.SlateError as e:
        return jsonify({"error": str(e)}), 400
    mm = _nba_minutes_model(d)
    # the night's recalculation projects every file the owner loads; on every request, but cheap: a lock and a small
    # JSON read, a write only when the pool grew or a newer file moved a word (nba_dfs_live.register_pool). The owner's
    # minutes switch rides on the same request: on, the PC is asked for the night on the second model too.
    sig, alt = None, None
    try:
        import nba_dfs_live
        date = nba_dfs.slate_date(slate)
        nba_dfs_live.register_pool(date, slate["players"], file_ts=slate.get("file_ts"), dated=slate["file_dated"],
                                   marks=slate.get("starting_col") is True)
        if mm or d.get("minutes_switch") == "off":
            nba_dfs_live.want_alt(date, on=bool(mm))
        alt = nba_dfs_live.alt_state(date) if mm else None
        # taken BEFORE the projections are read: something landing in between makes the next poll read once more,
        # never leaves the table old
        sig = nba_dfs_live.table_sig(slate, minutes_model=mm)
    except Exception as e:
        errlog.note("NBADFS-live-pool", e, path=slate.get("signature"))
    pj = _nba_dfs_proj(slate, mm)
    return jsonify({"mode": slate["mode"], "signature": slate["signature"], "games": slate["games"],
                    "table_sig": sig, "file_ts": slate.get("file_ts"), "alt": alt,
                    "first_start_ts": slate["first_start_ts"], "notes": slate["notes"],
                    "players": nba_dfs.pool_view(slate, pj),
                    "projections": {"available": pj.get("available"), "why": pj.get("why"),
                                    "counts": pj.get("counts"), "meta": pj.get("meta"),
                                    "n_worlds": pj.get("n_worlds"), "outside_file": pj.get("outside_file"),
                                    "live": pj.get("live"), "minutes_model": pj.get("minutes_model")},
                    "rules": {"slots": slate["slots"], "cap": nba_dfs.CAP, "game_type_id": slate["game_type_id"],
                              "min_teams": nba_dfs.MIN_TEAMS,
                              "min_games": nba_dfs.CLASSIC_MIN_GAMES if slate["mode"] == "classic" else None,
                              "late_swap": nba_dfs.LATE_SWAP[slate["mode"]],
                              "captain_mult": nba_dfs.CPT_MULT if slate["mode"] == "showdown" else None},
                    "max_lineups": nba_dfs.MAX_SERVER_LINEUPS, "ownership": "not modelled yet",
                    "read_ts": time.time()})


@app.route("/api/nba/dfs/build", methods=["POST"])
def api_nba_dfs_build():
    """Lineups from the exact optimizer (nba_dfs.build): one, or a portfolio built in order under the owner's
    rules. Pure Python in this worker, so the count is capped (nba_dfs.MAX_SERVER_LINEUPS) and every search has a
    time limit; a lineup the limit stopped says it is not proven optimal."""
    import nba_dfs
    locked = _locked("dfs")
    if locked:
        return locked
    d = request.get_json(force=True, silent=True) or {}
    try:
        slate, _text = _nba_dfs_input(d)
    except nba_dfs.SlateError as e:
        return jsonify({"error": str(e)}), 400
    settings = d.get("settings") if isinstance(d.get("settings"), dict) else {}
    try:
        n = int(settings.get("n") or 1)
    except (TypeError, ValueError):
        return jsonify({"error": "n must be a whole number"}), 400
    if n > nba_dfs.MAX_SERVER_LINEUPS and not os.environ.get("VIGIL_PC_WORKER"):
        return jsonify({"error": f"this server builds up to {nba_dfs.MAX_SERVER_LINEUPS} lineups at a time (pure "
                                 "Python on one core)"}), 400
    pj = _nba_dfs_proj(slate, _nba_minutes_model(d))
    if not pj.get("available"):
        return jsonify({"error": pj.get("why") or "projections are unavailable", "lineups": []}), 409
    if d.get("compare") is True:
        # the handoff's 5.6: one lineup per objective, all scored on the same simulated worlds (display only)
        try:
            return jsonify(_json_finite(nba_dfs.compare_objectives(slate, pj, settings)))
        except nba_dfs.Busy as e:
            return jsonify({"error": f"busy, try again: {e}", "busy": True}), 429
    try:
        res = nba_dfs.build(slate, pj, settings)
    except nba_dfs.Busy as e:              # one search a process at a time (nba_dfs._SEARCH): never queued
        return jsonify({"error": f"busy, try again: {e}", "busy": True}), 429
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    res["signature"] = slate["signature"]
    res["export_ids"] = [nba_dfs.lineup_ids(lu) for lu in res.get("lineups") or []]
    # which minutes model these lineups were built on: on the card, and in the ledger's settings
    res["minutes_model"] = (pj.get("minutes_model") or {}).get("served") or "standard"
    if isinstance(res.get("settings"), dict):
        res["settings"]["minutes_model"] = res["minutes_model"]
    try:
        import dfslog                      # the DFS ledger keeps every build, each lineup once (handoff 7.1)
        dfslog.log_nba_build(slate, res, d.get("dg") or d.get("draft_group_id"))
    except Exception as e:
        errlog.note("NBADFS-ledger", e)
    return jsonify(res)


@app.route("/api/nba/dfs/validate", methods=["POST"])
def api_nba_dfs_validate():
    """Check lineups (upload ids in DraftKings' slot order) against the ORIGINAL file and, when every one passes,
    return the upload CSV (nba_dfs.export_csv re-parses the file itself). A lineup the owner edited goes through
    here before it can be exported. `signature`, when sent, must be the file the lineups were built from;
    `confirmed` the upload ids the owner confirmed (nba_availability: doubtful / questionable / unknown / stale
    players pass only so; OUT never)."""
    import nba_dfs
    locked = _locked("dfs")
    if locked:
        return locked
    d = request.get_json(force=True, silent=True) or {}
    try:
        slate, text = _nba_dfs_input(d)
    except nba_dfs.SlateError as e:
        return jsonify({"error": str(e)}), 400
    if d.get("signature") and str(d.get("signature")) != slate["signature"]:
        return jsonify({"error": "the salary file changed since these lineups were built; build them again"}), 409
    lineups = d.get("lineups")
    if not isinstance(lineups, list) or not lineups:
        return jsonify({"error": "lineups: a list of lineups, each the upload ids in DraftKings' slot order"}), 400
    if len(lineups) > nba_dfs.MAX_UPLOAD_ROWS:
        return jsonify({"error": f"DraftKings takes at most {nba_dfs.MAX_UPLOAD_ROWS} lineups a file"}), 400
    if not all(isinstance(x, list) for x in lineups):
        return jsonify({"error": "each lineup is a list of upload ids"}), 400
    confirmed = d.get("confirmed") or []
    if not isinstance(confirmed, list) or len(confirmed) > 400:
        return jsonify({"error": "confirmed: a list of upload ids (the players you confirmed)"}), 400
    # nba_availability.check_lineup on every player who can still be changed, off the projections' status reads
    # (none: every player needs the owner's confirmation)
    pj = _nba_dfs_proj(slate, _nba_minutes_model(d))
    try:
        out = nba_dfs.export_csv(text, lineups, proj_joined=pj, confirmed=confirmed, file_ts=slate.get("file_ts"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    out["slots"] = slate["slots"]
    # a lineup typed or edited by hand is scored on the same simulated worlds as a built one (7.4); display only
    try:
        for r, sim in zip(out.get("results") or [], nba_dfs.score_lineups(slate, pj, lineups)):
            r["simulated"] = sim
    except Exception as e:
        errlog.note("NBADFS-score", e)
    return jsonify(out), (200 if out.get("ok") else 422)


@app.route("/api/nba/dfs/lateswap", methods=["POST"])
def api_nba_dfs_lateswap():
    """Late swap on a classic lineup (nba_dfs.late_swap): players whose games have started stay in their slots;
    the open slots are re-optimized from players whose games have not."""
    import nba_dfs
    locked = _locked("dfs")
    if locked:
        return locked
    d = request.get_json(force=True, silent=True) or {}
    try:
        slate, _text = _nba_dfs_input(d)
    except nba_dfs.SlateError as e:
        return jsonify({"error": str(e)}), 400
    lineup = d.get("lineup")
    if not isinstance(lineup, list):
        return jsonify({"error": "lineup: the eight upload ids in DraftKings' slot order"}), 400
    pj = _nba_dfs_proj(slate, _nba_minutes_model(d))
    try:
        res = nba_dfs.late_swap(slate, pj, lineup, d.get("settings") if isinstance(d.get("settings"), dict) else {},
                                changed_ts=d["changed_ts"] if isinstance(d.get("changed_ts"), (int, float)) else None)
    except nba_dfs.Busy as e:
        return jsonify({"error": f"busy, try again: {e}", "busy": True}), 429
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    res["signature"] = slate["signature"]
    return jsonify(res), (200 if not res.get("error") else 422)


def _saved_owner_only():
    """The saved lineups are the owner's own: the automation token may not read or write them, on its presence (a
    workflow that pulled them would publish his lineups on the public data branch)."""
    if request.headers.get("X-Sim-Token"):
        return jsonify({"error": "the saved lineups are the owner's: the automation token may not read them"}), 403
    return None


@app.route("/api/nba/dfs/saved", methods=["GET", "POST"])
def api_nba_dfs_saved():
    """The owner's saved NBA lineups (saved_lineups). GET lists them, newest first; ?id= answers the text of the file
    one was built from, when it was not a DraftKings slate. POST {action: "save", lineup, confirmed, dg, source,
    replace} with the file, as every other request sends it, keeps one; {action: "delete", id} forgets one. Both answer
    the list."""
    return _saved_answer("nba")


@app.route("/api/nfl/dfs/saved", methods=["GET", "POST"])
def api_nfl_dfs_saved():
    """The owner's saved NFL Classic lineups: GET lists them; POST {action: "save", dg, lineup: [{slot, id or name,
    team}], replace} checks the nine against DraftKings' pool for that slate and keeps them; {action: "delete", id}
    forgets one. Both answer the list."""
    return _saved_answer("nfl")


def _saved_answer(sport):
    refused = _saved_owner_only() or _locked("dfs")
    if refused:
        return refused
    import nba_dfs
    import saved_lineups
    try:
        if request.method == "GET":
            ident = request.args.get("id")
            if not ident:
                return jsonify(_saved_list(sport))
            got = saved_lineups.file_of(ident)
            return jsonify(got) if got else (jsonify({"error": "that lineup's file is no longer kept"}), 404)
        d = request.get_json(force=True, silent=True) or {}
        out, lineup, replace = {}, d.get("lineup"), d.get("replace") or None
        if d.get("action") == "delete":
            saved_lineups.delete(str(d.get("id") or ""))
        elif d.get("action") != "save":
            return jsonify({"error": "action: save or delete"}), 400
        elif not isinstance(lineup, list) or len(lineup) > 20:
            return jsonify({"error": "lineup: its players in DraftKings' slot order"}), 400
        elif sport == "nfl":
            import nfl_lateswap
            dg = _nfl_dg(d)
            rows, read = nfl_lateswap.pool(dg)
            out["id"] = saved_lineups.save_nfl(nfl_lateswap.resolve(lineup, rows), read, dg, replace=replace)
        else:
            conf = d.get("confirmed") or []
            if not isinstance(conf, list) or len(conf) > 400:
                return jsonify({"error": "confirmed: a list of upload ids"}), 400
            slate, text = _nba_dfs_input(d)
            out["id"] = saved_lineups.save(slate, text, lineup, confirmed=conf, dg=d.get("dg"),
                                           source=d.get("source") or "", replace=replace, settings=d.get("settings"),
                                           model=d.get("minutes_model"))
        return jsonify(dict(out, **_saved_list(sport)))
    except (nba_dfs.SlateError, ValueError) as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        errlog.note("SAVED-route", e, path=sport)
        return jsonify({"error": f"the saved lineups could not be reached ({type(e).__name__})"}), 502


def _saved_list(sport):
    """The sport's saved lineups, when Vigil next runs Late swap on them by itself, whether the PC is asking for the looks
    right now (every 30 s while it is) and whether it can mail him."""
    import saved_lineups
    now, st = time.time(), _pc_status()
    ahead = [x for x in saved_lineups.looks(now, sport) if x["due_ts"] > now]
    asking = st.get("swap_s") is not None and st["swap_s"] < _SWAP_ASKING_S
    return {"lineups": saved_lineups.listing(now, sport), "watch": {
        "next_ts": ahead[0]["due_ts"] if ahead else None, "asking": asking, "email": st.get("email") if asking else None}}


_SWAP_ASKING_S = 240            # the PC asks every 30 s, and a look or two can keep it for a minute or more


@app.route("/api/pc/swaps", methods=["GET", "POST"])
def api_pc_swaps():
    """Late swap on the owner's saved lineups, for the email his own PC sends him (2026-12-23). GET: the looks owed
    (saved_lineups.looks), times and the lineups' ids only. POST {id}: runs the page's own late swap on that lineup now
    and answers whether it is worth telling him (swap_watch): the ONE automation answer that holds his players, so it
    is a POST and no workflow may name this route (SV3). {gone: true}: he deleted it."""
    if not _pc_auth_ok():
        return jsonify({"error": "auth"}), 403
    import saved_lineups
    try:
        if request.method == "GET":
            return jsonify({"now": time.time(), "looks": saved_lineups.looks()})
        body = request.get_json(force=True, silent=True) or {}
        ident = str(body.get("id") or "")
        rec = saved_lineups.get(ident)
        if rec is None:
            return jsonify({"gone": True})
        # only a PC that says it understands "again in a minute" (pc_worker.swap_step: such an answer is not one of
        # its three tries, and it stops saying so after SWAP_WAITS of them) may be asked to come back
        more = body.get("wait_ok") is True
        v = _swap_look(rec, may_wait=True) if more else _swap_look(rec)
        # a look put off is not a look that could not be made: his page keeps what the last finished one found
        if v.get("wait") is not True and not saved_lineups.note_look(ident, v["act"], v["error"], of=rec["ts"]):
            v = {"act": False, "error": "the lineup was changed while it was being checked"}       # the PC asks again
        return jsonify(_json_finite(dict(v, id=ident, sport=rec["sport"], saved_ts=rec["ts"],
                                         next_ts=min(saved_lineups.starts_ahead(rec), default=None))))
    except Exception as e:
        errlog.note("SWAP-look", e)
        return jsonify({"error": f"the look failed ({type(e).__name__})"}), 502


def _swap_look(rec, may_wait=False):
    """swap_watch's verdict on one saved lineup, off the pool, statuses and projections the page itself would read.
    `may_wait`: the caller understands "again in a minute" (a PC that says so), so a classic look on the newer minutes
    model with NOTHING urgent in it may be put off while the PC plays a starting five that has just been marked
    (nba_dfs_live.five_wait). The look is always made first: a man who is out, or in doubt, is told at once -- the
    first version answered the wait before it looked, and an Out went unsaid for two minutes (the review's r1, r2)."""
    import nba_dfs
    import swap_watch
    try:
        if rec["sport"] == "nfl":
            return swap_watch.nfl(rec, time.time())
        f = rec["file"] or {}
        slate, _text = _nba_dfs_input({"dg": rec["dg"]} if rec["dg"] else {
            "csv": f.get("csv"), "csv_ts": f.get("csv_ts"), "csv_undated": f.get("undated")})
        mm = _nba_minutes_model({"minutes_model": rec.get("model")})
        date = None
        if rec["dg"]:
            # DraftKings' file as this look just read it is the newest there is: remember it as a load of the page
            # does, so the starters it marks (and a status word it moved) reach the PC's simulations between his
            # visits -- the fives come out half an hour before a tip, when he is usually not looking. No new read.
            try:
                import nba_dfs_live
                date = nba_dfs.slate_date(slate)
                nba_dfs_live.register_pool(date, slate["players"], file_ts=slate.get("file_ts"),
                                           dated=slate["file_dated"], marks=slate.get("starting_col") is True)
            except Exception as e:
                errlog.note("SWAP-five", e, path=str(rec.get("dg"))[:12])
                date = None
        pj = _nba_dfs_proj(slate, mm)
        v = swap_watch.nba(slate, pj, rec, time.time())
        if may_wait and mm and date and slate["mode"] == "classic" and not (v.get("error") or v.get("out") or v.get("doubt")):
            # nothing in this answer cannot wait a minute (a better lineup, or none): if one of this slate's clubs has
            # a five marked, the night's fives have just changed and the PC has not played them yet, the answer on
            # those minutes is the one to send. A change that must be made within FIVE_NEAR_S is sent NOW: put off,
            # it would land inside the PC's eight-minute rule and never be mailed.
            try:
                by = v.get("by_ts")
                soon = bool(v.get("act")) and not (isinstance(by, (int, float)) and by - time.time() >= nba_dfs_live.FIVE_NEAR_S)
                wait = None if soon else nba_dfs_live.five_wait(date, teams={p["team"] for p in slate["players"]})
            except Exception as e:
                errlog.note("SWAP-five", e, path=str(rec.get("dg"))[:12])
                wait = None
            if wait:
                # `held`: the answer it has now, for a PC the site then stops answering (pc_worker.swap_step)
                return swap_watch.none(error=wait, wait=True, held=v)
        return v
    except (nba_dfs.Busy, nba_dfs.SlateError, ValueError) as e:              # nfl_lateswap.Refused is a ValueError
        return swap_watch.none(error=str(e))


def _nfl_dg(d):
    dg = str(d.get("dg") or "")
    if not dg.isdigit() or len(dg) > 12:
        raise ValueError("pick the DraftKings slate this lineup is for")
    return int(dg)


@app.route("/api/nfl/dfs/lateswap", methods=["POST"])
def api_nfl_dfs_lateswap():
    """Late swap on an NFL Classic lineup (nfl_lateswap.answer): {dg, lineup: [{slot, id or name, team}]} -> each
    player's status, kickoff and projection now, the replacement for anyone who is out, the best projection the open
    slots could hold, and the replacements for each. Reads only; nothing is saved."""
    import nfl_lateswap
    locked = _locked("dfs")
    if locked:
        return locked
    d = request.get_json(force=True, silent=True) or {}
    try:
        lineup = d.get("lineup")
        if not isinstance(lineup, list) or len(lineup) > 20:
            return jsonify({"error": "lineup: its nine players"}), 400
        return jsonify(_json_finite(nfl_lateswap.answer(_nfl_dg(d), lineup)))
    except ValueError as e:                    # nfl_lateswap.Refused among them
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        errlog.note("NFLSWAP-route", e, path=str(d.get("dg"))[:12])
        return jsonify({"error": f"late swap failed ({type(e).__name__})"}), 502


@app.route("/api/nba/dfs/override", methods=["POST"])
def api_nba_dfs_override():
    """The owner's word on one player of the file (nba_dfs_live.set_override): kind "available" | "starting" | "out" |
    "minutes" (with `minutes`) | "clear" | "clear_minutes", or one status word for several (`ids`, at most 40), each
    with where he read it (`source`), that source's time (`source_ts`) and a `note`. Stamped with its time, labelled
    OWNER-CONFIRMED, kept server-side (a small JSON beside the boards) and expiring at his game's tip. Nothing is
    rebuilt here."""
    import nba_dfs
    import nba_dfs_live
    locked = _locked("dfs")
    if locked:
        return locked
    d = request.get_json(force=True, silent=True) or {}
    try:
        slate, _text = _nba_dfs_input(d)
    except nba_dfs.SlateError as e:
        return jsonify({"error": str(e)}), 400
    kind = str(d.get("kind") or "")
    att = {"source": d.get("source"), "source_ts": d.get("source_ts"), "note": d.get("note")}
    if isinstance(d.get("ids"), list):
        # one word for several players at once (the card's "confirm a club" form): available / starting / out only,
        # each player recorded on his own; one that cannot be (tipped, not in the file) is named, never guessed
        if kind not in nba_dfs_live.STATUS_KINDS:
            return jsonify({"error": "kind: several players take available, starting or out"}), 400
        if len(d["ids"]) > 40:
            return jsonify({"error": "ids: at most 40 players at once"}), 400
        ids = [str(x) for x in d["ids"]]
        try:
            nba_dfs_live.attribution(now=None, **att)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        done, skipped = [], []
        for x in ids:
            pid = nba_dfs._pid_of(slate, x)
            if pid is None:
                skipped.append({"id": x, "why": "not in this file"})
                continue
            p = slate["players"][pid]
            try:
                nba_dfs_live.set_override(p, kind, **att)
                done.append(p["name"])
            except ValueError as e:
                skipped.append({"id": x, "name": p.get("name"), "why": str(e)})
        # five starters of one club, all recorded: they ARE its five, so an earlier tick's sixth man is not
        five = [slate["players"][nba_dfs._pid_of(slate, x)] for x in ids] if kind == "starting" and not skipped else []
        replaced = nba_dfs_live.replace_five(five)
        out = {"set": done, "skipped": skipped, "replaced": replaced, "live": nba_dfs_live.view(slate)}
        if len({p["pid"] for p in five}) == 5 and len({p["team"] for p in five}) == 1:
            club = nba_dfs_live.espn_team(five[0]["team"])      # whether HIS five is the one that now counts, and why not
            said = nba_dfs_live.fives_said(nba_dfs.slate_date(slate), nba_dfs_live.active_overrides(), teams={club})
            out["five"] = {"used": club in said["yours"], "note": next(iter(said["notes"]), None)}
        return jsonify(out)
    pid = nba_dfs._pid_of(slate, d.get("id") or "")
    if pid is None:
        return jsonify({"error": "id: that player is not in this file"}), 400
    try:
        ov = nba_dfs_live.set_override(slate["players"][pid], kind, d.get("minutes"), **att)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"override": ov, "live": nba_dfs_live.view(slate)})


@app.route("/api/nba/dfs/live", methods=["POST"])
def api_nba_dfs_live():
    """The injury watch for the file (nba_dfs_live.view): each game's window and last read, the changes since
    `since` (the owner's last build), the overrides in force and when the projections were last recalculated.
    Reads two small files; nothing is fetched or computed here."""
    import nba_dfs
    import nba_dfs_live
    locked = _locked("dfs")
    if locked:
        return locked
    d = request.get_json(force=True, silent=True) or {}
    try:
        slate, _text = _nba_dfs_input(d)
    except nba_dfs.SlateError as e:
        return jsonify({"error": str(e)}), 400
    since = d.get("since")
    since = float(since) if isinstance(since, (int, float)) and not isinstance(since, bool) else None
    return jsonify(nba_dfs_live.view(slate, since=since, minutes_model=_nba_minutes_model(d)))


@app.route("/api/nhl/slate")
def api_nhl_slate():
    """NHL daily slate (shot-event engine; lights up when the season starts)."""
    date = request.args.get("date") or None
    try:
        import hockey
        data = hockey.board(date)
    except Exception as e:
        return jsonify({"error": f"nhl slate failed: {e}"}), 502
    if not data:
        return jsonify({"error": "simulating the slate in the background - retry shortly"}), 502
    return jsonify(data)


@app.route("/api/soccer/board")
def api_soccer_board():
    """Every Kalshi soccer match priced by the goals model (soccer.board):
    built in a background thread and shared on disk, like the NBA and NHL
    slates; 502 while the first build runs."""
    if sport_pause.paused("soccer"):
        return jsonify({"paused": True, "error": sport_pause.message("soccer")})
    try:
        import soccer
        data = soccer.board()
    except Exception as e:
        return jsonify({"error": f"soccer board failed: {e}"}), 502
    if not data:
        return jsonify({"error": "pricing every Kalshi soccer match in the background - retry shortly"}), 502
    return jsonify(data)


@app.route("/api/soccer/combo")
def api_soccer_combo():
    """The quick pick: `n` legs for one Kalshi combo off the soccer board
    already built (soccer.quick_combo) -- the surest legs first by the tier
    rule (combo_engine.quick_tier), one per match, combo-eligible markets
    only, the owner's today in Mountain time first. `day` (ISO) pins the
    window; `btts=0` leaves both-teams-to-score out."""
    locked = _locked("mixed_parlay")
    if locked:
        return locked
    if sport_pause.paused("soccer"):
        return jsonify({"paused": True, "error": sport_pause.message("soccer")}), 409
    n = tiers.cap_legs(_tier(), request.args.get("n", 4))
    day = request.args.get("day") or None
    if day:
        try:
            day = datetime.date.fromisoformat(day).isoformat()
        except ValueError:
            return jsonify({"error": "bad day"}), 400
    try:
        import soccer
        data = soccer.board()
        if not data:
            return jsonify({"error": "pricing every Kalshi soccer match in the background - retry shortly"}), 502
        return jsonify(soccer.quick_combo(data, n, day=day,
                                          use_btts=request.args.get("btts", "1") != "0"))
    except Exception as e:
        errlog.note("SOC-combo", e)
        return jsonify({"error": f"soccer quick pick failed: {e}"}), 502


@app.route("/api/nfl/slate")
def api_nfl_slate():
    """Drive-engine NFL slate: per-game win probs vs live Kalshi moneylines
    (edges), score/total/spread distributions, correlated player props and a
    default same-game parlay per game. Non-blocking; the frontend polls.
    week=0 (or absent) means AUTO: the first week with games still to play."""
    try:
        week = int(request.args.get("week", 0))
    except ValueError:
        week = 0
    pre = _nfl_preseason()
    try:
        import nfl_game_sim
        if week < 1:
            week = nfl_game_sim.current_week(pre)
        week = max(1, min(18, week))
        data = nfl_game_sim.board(week=week, preseason=pre)
    except Exception as e:
        return jsonify({"error": f"nfl slate failed: {e}"}), 502
    if not data:
        return jsonify({"error": "simulating the slate in the background - retry shortly"}), 502
    # A week that genuinely has no games is an ANSWER, not something to retry
    # forever. Preseason week 1 has a single Hall of Fame game that is played and
    # gone by mid-August, which is exactly when someone opens the tab.
    if data.get("empty"):
        return jsonify({"error": data.get("note") or "No games for this week.",
                        "week": week, "preseason": bool(pre), "games": []})
    # Record pre-game picks + same-side closes for the NFL track record --
    # exactly the MLB flow, with the same pre-game-only gate.
    try:
        import nfl_track
        nfl_track.record_from_board(data)
    except Exception as _e:
        errlog.note("APP-nfl-slate-record", _e)
    # Live state/score and CURRENT records from nfl_live's caches (never a fetch
    # here), and when each was read: the board itself is up to half an hour old.
    try:
        import nfl_live
        built = (nfl_game_sim._cache.get(("nfl_slate", nfl_game_sim._season(), week, bool(pre))) or (None,))[0]
        data = nfl_live.overlay(dict(data, asof={"board": built}))
    except Exception as _e:
        errlog.note("APP-nfl-slate-overlay", _e)
    import nfl_projection
    return jsonify(nfl_projection.attach(data, nfl_projection.safe(nfl_projection.slate, data, week=week, preseason=pre)))


@app.route("/api/nfl/viewer")
def api_nfl_viewer():
    """One simulated game of a matchup, play by play (nfl_viewer): ?week=&home=
    &away= and k (0 the typical game of 5,000, 1-10 others). Reads a published
    piece and sends one game; a missing piece of an upcoming game is built in a
    niced child (202 meanwhile), never in this worker."""
    try:
        import nfl_viewer
        body, code = nfl_viewer.serve(request.args.get("week"), request.args.get("home"),
                                      request.args.get("away"), request.args.get("k") or 0)
    except Exception as e:
        errlog.note("APP-nfl-viewer", e)
        return jsonify({"error": f"viewer failed: {type(e).__name__}"}), 502
    return Response(body, code, mimetype="application/json")


@app.route("/api/nfl/record")
def api_nfl_record():
    """The NFL model's graded track record (regular + preseason buckets)."""
    try:
        import nfl_track
        nfl_track.grade_due()
    except Exception as _e:
        errlog.note("APP-api_nfl_record", _e)
    out = store.nfl_record()
    try:
        # the market's own record on the same games (store.market_benchmark)
        out["regular"]["market"] = store.market_benchmark("nfl")
    except Exception as _e:
        errlog.note("APP-nfl-benchmark", _e)
    return jsonify(out)


def _nfl_pre_flag(payload):
    """Preseason flag from a POSTed DFS body -- same rule as the query-string
    version, so the lineup builder and the boards agree."""
    v = (payload or {}).get("preseason")
    if v is None:
        try:
            import nfl_preseason
            return nfl_preseason.is_preseason()
        except Exception:
            return False
    return v is True or str(v).lower() in ("1", "true", "yes")


def _nfl_preseason():
    """Whether this request wants exhibitions. `?preseason=1|0` is explicit;
    with no parameter the calendar decides, so the tab is right in August without
    the user having to know which season type ESPN files a game under."""
    raw = request.args.get("preseason")
    if raw in ("1", "true", "yes"):
        return True
    if raw in ("0", "false", "no"):
        return False
    try:
        import nfl_preseason
        return nfl_preseason.is_preseason()
    except Exception:
        return False


@app.route("/api/cfb/slate")
def api_cfb_slate():
    """Drive-engine college slate (cfb_board): per-game win probs from the
    in-season Massey ratings vs live Kalshi college moneylines, expected
    scores, spread and total ladders, the pick'em confidence rank and the
    ATS pick at Kalshi's line. Non-blocking; the frontend polls. week=0 (or
    absent) means AUTO: the first week with games still to play."""
    try:
        week = int(request.args.get("week", 0))
    except ValueError:
        week = 0
    try:
        import cfb_board
        if week < 1:
            week = cfb_board.current_week()
        week = max(1, min(cfb_board._LAST_WEEK, week))
        data = cfb_board.board(week=week)
    except Exception as e:
        return jsonify({"error": f"college slate failed: {e}"}), 502
    if not data:
        return jsonify({"error": "simulating the slate in the background - retry shortly"}), 502
    if data.get("empty"):
        return jsonify({"error": data.get("note") or "No games for this week.",
                        "week": week, "games": []})
    try:
        import cfb_track
        cfb_track.record_from_board(data)
    except Exception as _e:
        errlog.note("APP-cfb-slate-record", _e)
    return jsonify(data)


@app.route("/api/cfb/record")
def api_cfb_record():
    """The college model's graded track record: straight up (league cfb of
    the football ledger), against the spread and totals at Kalshi's booked
    line (leagues cfb_ats / cfb_tot, Kalshi-settled), and the moneyline
    model against the price. `div` (fbs / fcs / cross) narrows it to one
    college division; the default pools them and breaks them out."""
    import cfb_track
    try:
        cfb_track.grade_due()
    except Exception as _e:
        errlog.note("APP-api_cfb_record", _e)
    div = request.args.get("div")
    return jsonify(cfb_track.record(div if div in cfb_track.DIVISIONS else None))


def _cfb_div():
    """Which college division's tab a request came from: "fbs" or "fcs"."""
    return "fcs" if request.args.get("div") == "fcs" else "fbs"


def _cfb_slip_sport():
    """Which college slip ledger a build files under, off the tab's `div`."""
    return "cfb_fcs" if _cfb_div() == "fcs" else "cfb"


@app.route("/api/cfb/parlay")
def api_cfb_parlay():
    """One college parlay across the week's games, priced against Kalshi --
    /api/nfl/parlay on the college slate (cfb_board.build_parlay), same knobs,
    same background job pattern under `ptok`, slips filed under sport cfb."""
    locked = _locked("mixed_parlay")
    if locked:
        return locked
    try:
        week = max(1, min(16, int(request.args.get("week", 1))))
        legs = tiers.cap_legs(_tier(), request.args.get("legs", 3))
        target = float(request.args.get("target", 55))
        payout = request.args.get("payout")
        payout = float(payout) if payout not in (None, "", "0") else 0
        max_total = tiers.cap_legs(_tier(), 30)
    except ValueError:
        return jsonify({"error": "bad week/legs/payout"}), 400
    cap = request.args.get("cap")
    try:
        cap = float(cap) if cap not in (None, "") else None
    except ValueError:
        cap = None
    if cap is not None and not (0 < cap <= 100):
        cap = None
    same_game = request.args.get("same_game", "1") != "0"
    modes = ("require", "prefer", "off")
    legs_mode = request.args.get("legs_mode", "prefer")
    payout_mode = request.args.get("payout_mode", "off")
    if legs_mode not in modes:
        legs_mode = "prefer"
    if payout_mode not in modes:
        payout_mode = "off"
    conn = "and" if request.args.get("conn") == "and" else "or"
    import combo_engine
    objective = request.args.get("objective", "balanced")
    if objective not in combo_engine.OBJECTIVES:
        objective = "balanced"
    sel = {t.strip() for t in (request.args.get("sel") or "").split(",") if t.strip()}
    max_bet = request.args.get("max_bet") == "1"
    optimal = request.args.get("optimal") == "1"
    # the quick pick: exactly `legs` legs, one per game, combo-eligible
    # markets only, the next game day in Mountain time (cfb_board.quick_window)
    quick = request.args.get("quick") == "1" and not (max_bet or optimal)
    if optimal and not (payout and payout > 1):
        return jsonify({"error": "optimal mode needs a payout target above 1x"}), 400
    ptok = (request.args.get("ptok") or "")[:64] or None
    prop_types = _prop_types()
    if quick:
        # moneylines only (the owner: "not extra other random props"), and no
        # leg ceiling for the owner -- the games left on the tab are the limit
        legs_mode, same_game, sel, prop_types = "require", False, set(), {"ML"}
        if tiers.normalize(_tier()) == "owner":
            import cfb_board
            try:
                legs = max(2, min(cfb_board.QUICK_MAX_LEGS, int(request.args.get("legs", 3))))
            except ValueError:
                legs = 3
    # Read off the request HERE: with a ptok, _build and _log run in a job
    # thread (_run_job), where Flask has no request -- reading the tab's
    # division inside them failed every college Build from the page with
    # "Working outside of request context" (the owner, 2026-10-17).
    div, slip_sport = _cfb_div(), _cfb_slip_sport()
    try:
        import cfb_board

        def _build(target_pct, _mb=False, _opt=False):
            return cfb_board.build_parlay(
                week=week, n_legs=legs, target_pct=target_pct,
                cap_pct=None if (_mb or _opt) else cap,
                target_payout=0 if _mb else payout,
                max_legs_per_game=max_total if same_game else 1,
                max_total_legs=max_total,
                legs_mode="off" if _opt else legs_mode,
                payout_mode="require" if _opt else payout_mode,
                conn=conn, objective="balanced" if _opt else objective,
                payout_basis="market" if _opt else "fair",
                types=prop_types, game_sel=sel or None, max_bet=_mb,
                div=div, quick=quick,
                abort_cb=(None if not ptok else
                          (lambda: baseball.combo_slot_holder()
                           not in (None, ptok))))

        def _log(item):
            if not item:
                return
            try:
                import sliplog
                # each division's slips live in its own tab, so they are
                # their own book: a 30-point FCS favourite is not the same
                # correlation claim as an FBS conference game
                sliplog.log_from_item(item, sport=slip_sport)
            except Exception as _e:
                errlog.note("CFB-SLIP-log", _e)

        def _core():
            if optimal:
                tgt = min(payout, combo_engine.MAX_PAYOUT_X)
                item = combo_engine.best_target(lambda f: _build(f, _opt=True))
                if item:
                    item["objective"] = "optimal"
                    item["target_payout_x"] = tgt
                    item["target_capped"] = payout > combo_engine.MAX_PAYOUT_X
                    _log(item)
                    return {"parlay": item}
                return {"parlay": None, "hint": "optimal_unbuildable",
                        "target_payout_x": tgt}
            if max_bet:
                item = combo_engine.best_max_bet(lambda f: _build(f, _mb=True))
                if not item:
                    return {"parlay": None, "hint": "max_bet_unreachable",
                            "cap_x": combo_engine.MAX_PAYOUT_X}
            else:
                item = _build(target)
            if isinstance(item, dict) and item.get("error_hint"):
                return {"parlay": None, "hint": item["error_hint"],
                        "n_games_available": item.get("n_games_available"),
                        "n_started": item.get("n_started"),
                        # the quick pick's window and the legs its rule refused
                        "quick": item.get("quick")}
            _log(item)
            return {"parlay": item}

        if ptok:
            job = baseball.job_read(ptok)
            if job and job.get("status") == "done":
                return jsonify(job.get("result") or {})
            if job and job.get("status") == "error":
                return jsonify({"error": job.get("error") or "build failed"}), 502
            if (job and job.get("status") == "running"
                    and baseball.job_takeover(ptok, _JOB_DEAD_S)):
                errlog.note("CFB-COMBO-dead-job",
                            RuntimeError("build heartbeat stopped; rebuilding"),
                            path=ptok)
            if not baseball.job_claim(ptok):
                return jsonify({"status": "building", "token": ptok}), 202
            baseball.combo_slot_take(ptok)
            _run_job(ptok, _core, "CFB-COMBO-build")
            return jsonify({"status": "building", "token": ptok}), 202
        return jsonify(_core())
    except Exception as e:
        return jsonify({"error": f"college parlay failed: {e}"}), 502


@app.route("/api/nfl/parlay")
def api_nfl_parlay():
    """One NFL parlay across the week's games, priced against Kalshi — the
    football twin of /api/baseball/mixed, on the same combo engine.

    `cap` turns the confidence floor into a BAND and the builder walks the spread,
    total and player ladders to the lines that land inside it."""
    locked = _locked("mixed_parlay")
    if locked:
        return locked
    try:
        week = max(1, min(18, int(request.args.get("week", 1))))
        legs = tiers.cap_legs(_tier(), request.args.get("legs", 4))
        target = float(request.args.get("target", 55))
        payout = request.args.get("payout")
        payout = float(payout) if payout not in (None, "", "0") else 0
        sims = tiers.cap_sims(_tier(), request.args.get("sims", 3000))
        max_total = tiers.cap_legs(_tier(), 30)
    except ValueError:
        return jsonify({"error": "bad week/legs/payout"}), 400
    cap = request.args.get("cap")
    try:
        cap = float(cap) if cap not in (None, "") else None
    except ValueError:
        cap = None
    if cap is not None and not (0 < cap <= 100):
        cap = None
    same_game = request.args.get("same_game", "1") != "0"
    modes = ("require", "prefer", "off")
    legs_mode = request.args.get("legs_mode", "prefer")
    payout_mode = request.args.get("payout_mode", "off")
    if legs_mode not in modes:
        legs_mode = "prefer"
    if payout_mode not in modes:
        payout_mode = "off"
    conn = "and" if request.args.get("conn") == "and" else "or"
    import combo_engine
    objective = request.args.get("objective", "balanced")
    if objective not in combo_engine.OBJECTIVES:
        objective = "balanced"
    sel = {t.strip() for t in (request.args.get("sel") or "").split(",") if t.strip()}
    max_bet = request.args.get("max_bet") == "1"
    # Optimal mode, exactly as baseball has it: ONE input (the payout target).
    # The leg count, the per-leg confidence and the game mix are all outputs --
    # legs_mode off, payout required, balanced objective, per-leg floor swept.
    optimal = request.args.get("optimal") == "1"
    if optimal and not (payout and payout > 1):
        return jsonify({"error": "optimal mode needs a payout target above 1x"}), 400
    # The build may run in a background thread where `request` does not exist,
    # so EVERY request-dependent value is read here, on the request thread --
    # baseball learned this the hard way (_prop_types reads the request).
    ptok = (request.args.get("ptok") or "")[:64] or None
    pre_flag = _nfl_preseason()
    prop_types = _prop_types()
    try:
        import nfl_game_sim

        def _build(target_pct, _mb=False, _opt=False):
            return nfl_game_sim.build_parlay(
                week=week, preseason=pre_flag, n_legs=legs,
                target_pct=target_pct,
                cap_pct=None if (_mb or _opt) else cap,
                target_payout=0 if _mb else payout,
                n_sims=sims,
                max_legs_per_game=max_total if same_game else 1,
                max_total_legs=max_total,
                legs_mode="off" if _opt else legs_mode,
                payout_mode="require" if _opt else payout_mode,
                conn=conn,
                objective="balanced" if _opt else objective,
                # Optimal reaches for what KALSHI pays (see presets' rungs).
                payout_basis="market" if _opt else "fair",
                types=prop_types, game_sel=sel or None, max_bet=_mb,
                # One combo slot across BOTH sports: the newest click owns
                # the CPU whichever tab it came from.
                abort_cb=(None if not ptok else
                          (lambda: baseball.combo_slot_holder()
                           not in (None, ptok))))

        def _log(item):
            """File the slip in the ledger -- the same book baseball's slips
            are graded in, sport-tagged. Best-effort: a build never fails
            because a log write did not work."""
            if not item:
                return
            try:
                import sliplog
                sliplog.log_from_item(item, sport="nfl")
            except Exception as _e:
                errlog.note("NFL-SLIP-log", _e)

        def _core():
            """The whole build as a plain dict, runnable off-request -- the
            phone only WATCHES a build, it never carries one."""
            if optimal:
                tgt = min(payout, combo_engine.MAX_PAYOUT_X)
                capped = payout > combo_engine.MAX_PAYOUT_X
                item = combo_engine.best_target(lambda f: _build(f, _opt=True))
                if item:
                    item["objective"] = "optimal"
                    item["target_payout_x"] = tgt
                    item["target_capped"] = capped
                    _log(item)
                    return {"parlay": item}
                return {"parlay": None, "hint": "optimal_unbuildable",
                        "target_payout_x": tgt}
            if max_bet:
                # A max bet has to be free to go deep and to use unlikely legs --
                # that is what the MARKET payout cap costs. Holding it to the
                # maker's band would guarantee the answer "can't be done", so the
                # ceiling and the payout target are dropped and the floor swept.
                item = combo_engine.best_max_bet(lambda f: _build(f, _mb=True))
                if not item:
                    return {"parlay": None, "hint": "max_bet_unreachable",
                            "cap_x": combo_engine.MAX_PAYOUT_X}
            else:
                item = _build(target)
            if isinstance(item, dict) and item.get("error_hint"):
                return {"parlay": None, "hint": item["error_hint"],
                        "n_games_available": item.get("n_games_available"),
                        "n_started": item.get("n_started")}
            _log(item)
            return {"parlay": item}

        _core_plain = _core

        def _core():
            # the legs are the slate's: say which model, adjustments and validation they come from
            import nfl_projection
            r = _core_plain()
            return nfl_projection.attach(r, nfl_projection.safe(nfl_projection.combo, None, week)) if isinstance(r, dict) else r

        if ptok:
            # Baseball's job pattern, verbatim: the result is stored under the
            # click's token and served idempotently, so a phone that suspends
            # the tab mid-build collects the finished slip whenever it returns.
            job = baseball.job_read(ptok)
            if job and job.get("status") == "done":
                return jsonify(job.get("result") or {})
            if job and job.get("status") == "error":
                return jsonify({"error": job.get("error") or "build failed"}), 502
            if (job and job.get("status") == "running"
                    and baseball.job_takeover(ptok, _JOB_DEAD_S)):
                errlog.note("NFL-COMBO-dead-job",
                            RuntimeError("build heartbeat stopped; rebuilding"),
                            path=ptok)
            if not baseball.job_claim(ptok):
                return jsonify({"status": "building", "token": ptok}), 202
            baseball.combo_slot_take(ptok)
            _run_job(ptok, _core, "NFL-COMBO-build")
            return jsonify({"status": "building", "token": ptok}), 202
        return jsonify(_core())
    except Exception as e:
        return jsonify({"error": f"nfl parlay failed: {e}"}), 502


@app.route("/api/ufc/parlay")
def api_ufc_parlay():
    """One UFC parlay across the card, priced against Kalshi -- the fight
    twin of /api/baseball/mixed on the same combo engine (ufc_combo). YES
    legs only: fight winners and "ends before round N" rungs. Same knobs
    (legs/target/cap/payout/modes/conn/objective/types/sel/min_edge/max_bet/
    optimal) and the same background job pattern under `ptok`; every built
    slip is filed in the slip ledger (sport "ufc") and graded off Kalshi
    settlement."""
    locked = _locked("mixed_parlay")
    if locked:
        return locked
    if sport_pause.paused("ufc"):
        return jsonify({"paused": True, "error": sport_pause.message("ufc")}), 409
    try:
        legs = tiers.cap_legs(_tier(), request.args.get("legs", 3))
        target = float(request.args.get("target", 55))
        payout = request.args.get("payout")
        payout = float(payout) if payout not in (None, "", "0") else 0
        max_total = tiers.cap_legs(_tier(), 30)
    except ValueError:
        return jsonify({"error": "bad legs/payout"}), 400
    cap = request.args.get("cap")
    try:
        cap = float(cap) if cap not in (None, "") else None
    except ValueError:
        cap = None
    if cap is not None and not (0 < cap <= 100):
        cap = None
    same_bout = request.args.get("same_game", "1") != "0"
    modes = ("require", "prefer", "off")
    legs_mode = request.args.get("legs_mode", "prefer")
    payout_mode = request.args.get("payout_mode", "off")
    if legs_mode not in modes:
        legs_mode = "prefer"
    if payout_mode not in modes:
        payout_mode = "off"
    conn = "and" if request.args.get("conn") == "and" else "or"
    import combo_engine
    objective = request.args.get("objective", "balanced")
    if objective not in combo_engine.OBJECTIVES:
        objective = "balanced"
    sel = {t.strip() for t in (request.args.get("sel") or "").split(",") if t.strip()}
    types = {t.strip() for t in (request.args.get("types") or "").split(",") if t.strip()}
    min_edge = request.args.get("min_edge")
    try:
        min_edge = float(min_edge) if min_edge not in (None, "") else None
    except ValueError:
        min_edge = None
    if min_edge is not None:
        min_edge = max(-20.0, min(30.0, min_edge))
    max_bet = request.args.get("max_bet") == "1"
    optimal = request.args.get("optimal") == "1"
    if optimal and not (payout and payout > 1):
        return jsonify({"error": "optimal mode needs a payout target above 1x"}), 400
    ptok = (request.args.get("ptok") or "")[:64] or None
    try:
        import ufc_combo

        def _build(target_pct, _mb=False, _opt=False):
            return ufc_combo.build_parlay(
                n_legs=legs, target_pct=target_pct,
                cap_pct=None if (_mb or _opt) else cap,
                target_payout=0 if _mb else payout,
                max_legs_per_bout=max_total if same_bout else 1,
                max_total_legs=max_total,
                legs_mode="off" if _opt else legs_mode,
                payout_mode="require" if _opt else payout_mode,
                # "safe", not "balanced": on a market-blended card the EV
                # gate collapses every payout target to the one same-fight
                # stack with correlation credit (see ufc_presets' rungs).
                conn=conn, objective="safe" if _opt else objective,
                payout_basis="market" if _opt else "fair",
                types=types or None, bout_sel=sel or None, max_bet=_mb,
                min_edge_c=min_edge,
                # One combo slot across every sport: the newest click owns
                # the CPU whichever tab it came from.
                abort_cb=(None if not ptok else
                          (lambda: baseball.combo_slot_holder()
                           not in (None, ptok))))

        def _log(item):
            if not item:
                return
            try:
                import sliplog
                # a slip is filed only while every bout on it is still ahead:
                # mark_live stamps a started bout's legs `live`, and sliplog
                # refuses a slip that holds one (bout_cands already offers
                # none, so this is the gate for a build that straddled a bell)
                if ufc_combo.mark_live(item):
                    item["not_logged"] = "a bout on this slip has already started"
                    return
                # the custom maker may still build on a book that is not a price yet (the owner can see it), but
                # a slip at those asks (94-97c on a bid-3 / ask-96 ladder, deep dive C.2) is not a record of
                # anything the market offered, so it is not filed
                if any(not leg.get("believable") for grp in item.get("groups") or [] for leg in grp.get("legs") or []):
                    item["not_logged"] = "a leg sits on a Kalshi book that is not a real price yet"
                    return
                sliplog.log_from_item(item, sport="ufc")
            except Exception as _e:
                errlog.note("UFC-SLIP-log", _e)

        def _core():
            if optimal:
                tgt = min(payout, combo_engine.MAX_PAYOUT_X)
                item = combo_engine.best_target(lambda f: _build(f, _opt=True))
                if item:
                    item["objective"] = "optimal"
                    item["target_payout_x"] = tgt
                    item["target_capped"] = payout > combo_engine.MAX_PAYOUT_X
                    _log(item)
                    return {"parlay": item}
                return {"parlay": None, "hint": "optimal_unbuildable",
                        "target_payout_x": tgt}
            if max_bet:
                item = combo_engine.best_max_bet(lambda f: _build(f, _mb=True))
                if not item:
                    return {"parlay": None, "hint": "max_bet_unreachable",
                            "cap_x": combo_engine.MAX_PAYOUT_X}
            else:
                item = _build(target)
            if isinstance(item, dict) and item.get("error_hint"):
                return {"parlay": None, "hint": item["error_hint"],
                        "n_bouts_available": item.get("n_bouts_available")}
            if not item and min_edge is not None:
                return {"parlay": None, "hint": "edge_empty",
                        "min_edge_c": min_edge, "target_pct": target}
            _log(item)
            return {"parlay": item}

        if ptok:
            job = baseball.job_read(ptok)
            if job and job.get("status") == "done":
                return jsonify(job.get("result") or {})
            if job and job.get("status") == "error":
                return jsonify({"error": job.get("error") or "build failed"}), 502
            if (job and job.get("status") == "running"
                    and baseball.job_takeover(ptok, _JOB_DEAD_S)):
                errlog.note("UFC-COMBO-dead-job",
                            RuntimeError("build heartbeat stopped; rebuilding"),
                            path=ptok)
            if not baseball.job_claim(ptok):
                return jsonify({"status": "building", "token": ptok}), 202
            baseball.combo_slot_take(ptok)
            _run_job(ptok, _core, "UFC-COMBO-build")
            return jsonify({"status": "building", "token": ptok}), 202
        return jsonify(_core())
    except Exception as e:
        return jsonify({"error": f"ufc parlay failed: {e}"}), 502


def _preset_quoting(payload):
    """Per recipe, whether a maker is quoting the slip's events right now
    (combo_engine.quote_status) -- read at request time off the cached
    collection feed, because quoters come and go with the clock and the
    build may be an hour old."""
    import combo_engine
    out = {}
    for pid, p in ((payload or {}).get("presets") or {}).items():
        it = p.get("item")
        if not it:
            continue
        try:
            q = combo_engine.quote_status(it)
        except Exception as _e:
            errlog.note("APP-presets-quoting", _e, path=pid)
            q = None
        if q:
            out[pid] = q
    return out


@app.route("/api/ufc/presets")
def api_ufc_presets():
    """The locked UFC slips (ufc_presets.py): each recipe's current build,
    its ledger record and biggest win, and the day's crown. No parameters
    on purpose -- the knobs are constants server-side."""
    import boardshare
    import ufc_presets
    payload, age = boardshare.get(ufc_presets.NAME, None)
    try:
        records = ufc_presets.records()
    except Exception as _e:
        errlog.note("APP-ufc-presets-records", _e)
        records = {}
    try:
        best_wins = ufc_presets.best_wins()
    except Exception as _e:
        errlog.note("APP-ufc-presets-wins", _e)
        best_wins = {}
    if sport_pause.paused("ufc"):
        return jsonify({"paused": True, "error": sport_pause.message("ufc"), "records": records, "best_wins": best_wins})
    if not payload:
        # First call before the recorder's first tick (fresh deploy, or the
        # board is still simulating): build once in a claimed background
        # thread; the client polls. While the PC is on, its first payload is
        # given _PC_WAIT_S before this worker builds one (ufc_presets._pc_covers).
        if not ufc_presets._pc_covers(None, False) and boardshare.claim(ufc_presets.NAME + "_kick"):
            def _bg():
                try:
                    ufc_presets.tick(force=True)
                except Exception as e:
                    errlog.note("UFCP-kick", e)
                finally:
                    boardshare.release(ufc_presets.NAME + "_kick")
            threading.Thread(target=_bg, daemon=True).start()
        return jsonify({"status": "building", "records": records,
                        "best_wins": best_wins}), 202
    # frozen from the card's first bell (ufc_presets.tick): what shows is the
    # last PRE-FIGHT build, and the tab says so instead of "rebuilds every
    # half hour"
    fs = payload.get("first_start")
    return jsonify({**payload, "age_s": round(age), "records": records,
                    "best_wins": best_wins, "quoting": _preset_quoting(payload),
                    "card_started": bool(fs) and time.time() >= fs,
                    "best": ufc_presets.best_today(payload, records)})


@app.route("/api/ufc/dfs/compare")
def api_ufc_dfs_compare():
    """The UFC classic builders frozen side by side before the last card locked (ufc_dfs_cmp): every version on
    one set of inputs, with its fresh-half figures. Reads only."""
    import boardshare
    import ufc_dfs_cmp
    names = sorted(boardshare.names(ufc_dfs_cmp.NAME + "_"), key=lambda t: -(t[1] or 0))
    if not names:
        return jsonify({"capture": None, "note": "no card captured yet: the capture runs 45-10 minutes before a "
                                                  "card's first bell"})
    payload, age = boardshare.get(names[0][0], None)
    return jsonify({"capture": payload, "age_s": round(age or 0)})


@app.route("/api/ufc/distance")
def api_ufc_distance():
    """Kalshi's goes-the-distance quotes kept before each fight (ufc_distance_log), the last ten days, one row per
    market per half hour. Reads only; the error-log workflow pulls it to sim-history."""
    try:
        import ufc_distance_log
        rows = ufc_distance_log.recent()
        return jsonify({"rows": rows, "n": len(rows)})
    except Exception as e:
        errlog.note("APP-ufc-distance", e)
        return jsonify({"error": f"distance log failed: {type(e).__name__}"}), 502


@app.route("/api/nfl/presets")
def api_nfl_presets():
    """The locked NFL slips (nfl_presets.py): each recipe's current build,
    its ledger record and biggest win, and the week's crown. No parameters
    on purpose -- the knobs are constants server-side. Built for the
    recorder's week (nfl_track's cached current week), whatever week the
    board's dropdown shows."""
    import boardshare
    import nfl_presets
    payload, age = boardshare.get(nfl_presets.NAME, None)
    try:
        records = nfl_presets.records()
    except Exception as _e:
        errlog.note("APP-nfl-presets-records", _e)
        records = {}
    try:
        best_wins = nfl_presets.best_wins()
    except Exception as _e:
        errlog.note("APP-nfl-presets-wins", _e)
        best_wins = {}
    import sliplog
    firsts = {}
    for pid, p in ((payload or {}).get("presets") or {}).items():
        starts = []
        for grp in ((p.get("item") or {}).get("groups") or []):
            for l in grp.get("legs") or []:
                try:
                    st = sliplog._start_of(l)
                except Exception as _e:
                    errlog.note("APP-nfl-presets-start", _e, path=pid)
                    st = None
                if st:
                    starts.append(st)
        if starts:
            firsts[pid] = min(starts)
    # The recorder only rebuilds off sims somebody already paid for (the
    # PC's upload or a Build click); a tab open on a missing or half-hour-
    # stale payload kicks a forced build in a claimed background thread --
    # a Build click's cost, when a person is looking -- and the client polls.
    # Not while the week is over, though: once every slip's first kickoff
    # has passed and the recorder still says the same week, a rebuild would
    # simulate sixteen finished games to conclude there is nothing to build,
    # once per half hour for as long as the tab stays open.
    #
    # While the PC is on its payload is the one to wait for (nfl_presets.
    # _pc_covers): the PC rebuilds at _STALE_S and uploads at the end of its
    # boards pass, so the copy here routinely reads 30-35 minutes old, and a
    # kick at _STALE_S built in this web worker exactly what the PC was about
    # to deliver (Fable's review r2, MAJOR 2). The PC's limit is _PC_STALE_S,
    # and a missing payload waits _PC_WAIT_S for the PC's first one.
    import nfl_track
    pc_on = _pc_status().get("state") in ("on", "behind")
    if payload:
        _now = time.time()
        _wk = nfl_track._state.get("week")
        limit = nfl_presets._PC_STALE_S if pc_on else nfl_presets._STALE_S
        stale = (_now - (payload.get("built_ts") or 0) > limit
                 and (any(f > _now for f in firsts.values())
                      or _wk is None or _wk != payload.get("week")))
    else:
        stale = not nfl_presets._pc_covers(None, False)
    if stale:
        if boardshare.claim(nfl_presets.NAME + "_kick"):
            def _bg():
                try:
                    nfl_presets.tick(force=True)
                except Exception as e:
                    errlog.note("NFLP-kick", e)
                finally:
                    boardshare.release(nfl_presets.NAME + "_kick")
            threading.Thread(target=_bg, daemon=True).start()
    if not payload:
        return jsonify({"status": "building", "records": records,
                        "best_wins": best_wins}), 202
    import nfl_projection
    return jsonify({**payload, "age_s": round(age), "records": records,
                    "projection_meta": nfl_projection.safe(nfl_projection.combo, payload),
                    "best_wins": best_wins, "built_ts": int(time.time() - age),
                    "first_starts": firsts, "quoting": _preset_quoting(payload),
                    "best": nfl_presets.best_today(payload, records)})


def _nfl_props_started(data, now=None):
    """The week board as served, each prop marked `started` (True / False; None where ESPN's schedule cannot
    say) by its team's kickoff -- the Pick 6 list hides a game once it has kicked off (the owner, 2026-11-29:
    "remove the ones that have already played"). A COPY: the cached board is every request's and never changes.
    The schedule is ESPN's, cached an hour, so the kickoff time decides, not a state an hour old."""
    import nfl_dfs_sim
    import nfl_live
    props = data.get("props") or []
    if not props:
        return data
    now = time.time() if now is None else now
    try:
        sched = nfl_live.schedule(int(data.get("week") or 1), int(data.get("season") or nfl_dfs_sim._season()),
                                  seasontype=1 if data.get("preseason") else 2) or []
    except Exception as e:
        errlog.note("NFLSIM-sched", e)
        sched = []
    by_team = {}
    kick = {}           # each team's kickoff (epoch s): the page re-hides a game at kickoff on a list it fetched earlier
    for game in sched:
        try:
            ts = datetime.datetime.fromisoformat(str(game.get("date") or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            ts = None
        started = str(game.get("state") or "") in ("in", "post") or (ts is not None and now >= ts)
        for t in (game.get("home"), game.get("away")):
            if t:
                by_team[nfl_dfs_sim.espn_abbr(t)] = started
                kick[nfl_dfs_sim.espn_abbr(t)] = int(ts) if ts is not None else None
    # his record on the prop's side of its line this season (the owner's "proven" stat; pick6_ledger, read from the
    # stored weekly boxes, never fetched here) -- regular season only
    recs = [None] * len(props)
    if not data.get("preseason"):
        try:
            import pick6_ledger
            recs = pick6_ledger.nfl_list_records(props, int(data.get("season") or nfl_dfs_sim._season()),
                                                 int(data.get("week") or 1), now)
        except Exception as e:
            errlog.note("NFLSIM-rec", e)
    # the share of the week board's calls like each one that hit in its 257-game test (pick6_ledger.tested_rate:
    # display only, beside the figure, which never moves)
    tested = [None] * len(props)
    try:
        import pick6_ledger
        tested = [pick6_ledger.tested_rate(p.get("stat"), p.get("side"), p.get("prob")) for p in props]
    except Exception as e:
        errlog.note("NFLSIM-tested", e)
    # the deep engine's own figures at each row's line (the game viewer's 5,000 pre-game games of the matchup,
    # nfl_viewer.p6_rows: filed distributions, read only) -- shown beside the row, never in its figure (the owner,
    # 2026-12-07: "Show me what the simulator says")
    deep = [None] * len(props)
    if not data.get("preseason"):
        try:
            import nfl_viewer
            deep = nfl_viewer.p6_rows(props, int(data.get("season") or nfl_dfs_sim._season()),
                                      int(data.get("week") or 1))
        except Exception as e:
            errlog.note("NFLSIM-deep", e)
    out = dict(data)
    out["props"] = [dict(p, started=by_team.get(nfl_dfs_sim.espn_abbr(p.get("team") or "")),
                         kickoff=kick.get(nfl_dfs_sim.espn_abbr(p.get("team") or "")), rec=r, tested=t, deep=dp)
                    for p, r, t, dp in zip(props, recs, tested, deep)]
    return out


@app.route("/api/nfl/sim")
def api_nfl_sim():
    """Correlated per-game Monte Carlo seeded by Sleeper weekly projections:
    per-player floor/median/ceiling/boom (sim + best-ball), QB->WR stacks, and
    same-game-correlated prop over/unders (Pick 6). Non-blocking; polls.
    week=0 (or absent) means AUTO, as /api/nfl/slate: the first week with games still to play (the page's
    default until the owner picks a week; it opened on week 1, every game long played, 2026-11-29)."""
    try:
        week = int(request.args.get("week", 0))
    except ValueError:
        week = 0
    try:
        import nfl_dfs_sim
        if week < 1:
            import nfl_game_sim
            week = nfl_game_sim.current_week(_nfl_preseason())
        week = max(1, min(18, week))
        data = nfl_dfs_sim.board(week=week, preseason=_nfl_preseason())
    except Exception as e:
        return jsonify({"error": f"nfl sim failed: {e}"}), 502
    if not data:
        return jsonify({"error": "simulating the week in the background - retry shortly"}), 502
    import nfl_projection
    return jsonify(nfl_projection.attach(_nfl_props_started(data), nfl_projection.safe(
        nfl_projection.week_board, data, week, _nfl_preseason())))


@app.route("/api/tennis")
def api_tennis():
    """Tennis match board: per-match model win% vs the de-vig Kalshi price (with a
    confidence blend), the coherent derived markets (total games / sets / aces),
    and plain-English angles. Non-blocking: 202 while the first board computes."""
    if sport_pause.paused("tennis"):
        return jsonify({"paused": True, "error": sport_pause.message("tennis")})
    try:
        import tennis_prices
        board = tennis_prices.board()
    except Exception as e:
        return jsonify({"error": f"tennis sim failed: {e}"}), 502
    if not board:
        return jsonify({"status": "computing",
                        "message": "rating players from their charted matches…"}), 202
    # Live merge happens per-request (60s ESPN snapshot), NOT inside the 20-min
    # board cache: scores move fast and the upset radar is only useful live.
    try:
        import tennis_live
        board = tennis_live.attach(board)
    except Exception as _e:
        errlog.note("APP-api_tennis", _e)
    # ESPN covers atp and wta only, and ITF is over 90% of this board. The trade
    # tape fills that in -- see tennis_tape -- so an in-progress ITF match is
    # marked live everywhere instead of nowhere.
    try:
        import tennis_tape
        board = tennis_tape.attach(board)
    except Exception as _e:
        errlog.note("APP-api_tennis-2", _e)
    # Alarms and dips run LAST, after both live sources, so a match the tape
    # found is judged the same way as one ESPN found.
    try:
        board = tennis_live.mark_price_upsets(board)
        board = tennis_live.mark_dips(board)
    except Exception as _e:
        errlog.note("APP-api_tennis-3", _e)
    return jsonify(board)


@app.route("/api/tennis/parlay")
def api_tennis_parlay():
    """A tennis-only parlay, on the same builder the cross-sport combine uses.

    Tennis has no bitmask sim to stack correlated legs the way baseball and
    football do -- two matches are genuinely independent -- so this runs through
    combine's assembler with the category pinned to tennis rather than through
    mlb_sim's same-game machinery. Everything the user sees is the same: a per-leg
    confidence band, legs/payout targets, and Kalshi pricing.

    Which matches are eligible is Kalshi's call, per match, read off its
    multivariate event collections (kalshi.combo_events) -- ITF very much
    included."""
    if sport_pause.paused("tennis"):
        return jsonify({"paused": True, "error": sport_pause.message("tennis")}), 409
    import combine
    date = request.args.get("date") or clock.today_et().isoformat()
    try:
        legs = tiers.cap_legs(_tier(), request.args.get("legs", 3))
        target = float(request.args.get("target", 60))
        payout = request.args.get("payout")
        payout = float(payout) if payout not in (None, "", "0") else None
    except ValueError:
        return jsonify({"error": "bad legs/target"}), 400
    modes = ("require", "prefer", "off")
    legs_mode = request.args.get("legs_mode", "prefer")
    payout_mode = request.args.get("payout_mode")
    conn = "and" if request.args.get("conn") == "and" else "or"
    if legs_mode not in modes:
        legs_mode = "prefer"
    if payout_mode is not None and payout_mode not in modes:
        payout_mode = None
    types = ([t for t in request.args.get("types", "").split(",") if t]
             if "types" in request.args else None)
    cap = request.args.get("cap")
    try:
        cap = float(cap) if cap not in (None, "") else None
    except ValueError:
        cap = None
    if cap is not None and not (0 < cap <= 100):
        cap = None
    # Start-time window. "today" is enforceable for every match (the day is in
    # the Kalshi event ticker); the tighter ones need a published start time and
    # so can only ever admit ATP/WTA.
    window = request.args.get("window")
    if window not in ("today", "3h", "1h"):
        window = None
    max_bet = request.args.get("max_bet") == "1"
    try:
        import combo_engine

        def _build(target_pct, _mb=False):
            return combine.build(
                ["tennis"], legs, target_pct, date, date[:4],
                target_payout=None if _mb else payout,
                cap_pct=None if _mb else cap,
                tennis_window=window,
                max_legs=tiers.cap_legs(_tier(), 30),
                legs_mode=legs_mode, payout_mode=payout_mode,
                conn=conn, types=None if _mb else types,
                allow_live=_allow_live(), max_bet=_mb)

        if max_bet:
            # combine.build returns {combo, counts}; the sweep compares slips, so
            # it is handed the combo and the wrapper is rebuilt around the winner.
            last = {}

            def _combo(f):
                last.clear()
                last.update(_build(f, _mb=True) or {})
                return last.get("combo")

            best = combo_engine.best_max_bet(_combo)
            out = dict(last)
            out["combo"] = best
            if not best:
                out["hint"] = out.get("hint") or "max_bet_unreachable"
                out["cap_x"] = combo_engine.MAX_PAYOUT_X
        else:
            out = _build(target)
    except Exception as e:
        return jsonify({"error": f"tennis parlay failed: {e}"}), 502
    # How many matches could have contributed, so an empty build can say whether
    # the slate was thin or the targets were.
    try:
        import tennis_prices
        b = tennis_prices.board() or {}
        out["n_combo_matches"] = b.get("n_combo")
        out["window"] = window
        out["window_counts"] = combine.window_counts(allow_live=_allow_live())
    except Exception as _e:
        errlog.note("APP-api_tennis_parlay", _e)
    return jsonify(out)


@app.route("/api/golf")
def api_golf():
    """Golf tournament simulator: win / top-5/10/20 / make-the-cut and every
    head-to-head from a strokes model (season scoring average + course length +
    wind/temp/altitude), simulating the remaining rounds through the cut and
    priced vs Kalshi (make-cut, H2H). Non-blocking: 202 while the board warms."""
    try:
        import golf
        b = golf.board(request.args.get("tour", "pga"))
    except Exception as e:
        return jsonify({"error": f"golf sim failed: {e}"}), 502
    if not b:
        return jsonify({"status": "computing",
                        "message": "simulating the field through the cut…"}), 202
    return jsonify(b)


@app.route("/api/model-trust")
def api_model_trust():
    """How far each sport's model is allowed to depart from the market price, and
    why — the blend weight fitted on point-in-time backtests, the sample behind
    it, and our model's log-loss against the market's. Sports with no measurement
    show the cautious default."""
    try:
        import model_trust
        return jsonify(model_trust.report())
    except Exception as e:
        return jsonify({"error": f"model trust unavailable: {e}"}), 502


@app.route("/api/sim/status")
def api_sim_status():
    """Freshness + run state of each cached season sim."""
    import deep_cache
    return jsonify({k: deep_cache.status(k) for k in ("mlb_deep", "f1", "nascar", "nfl_deep",
                                                      "nba_season", "nhl_season")})


@app.route("/api/sim/rerun", methods=["POST"])
def api_sim_rerun():
    """Force a fresh run of one cached season sim (manual weekly-style refresh).

    The run itself belongs to the scheduler-owning worker, but THIS request
    lands on whichever worker gunicorn picks -- so anything but the owner
    queues the request through the shared file and the owner starts it within
    seconds. run_job directly on a non-owner returned {"started": false}: the
    literal "I hit rerun now and nothing happens"."""
    import deep_cache
    key = {"mlb": "mlb_deep", "f1": "f1", "nascar": "nascar",
           "nfl": "nfl", "nba": "nba_season", "nhl": "nhl_season", "nfl_deep": "nfl_deep",
           "nba_season": "nba_season", "nhl_season": "nhl_season"}.get(
        (request.args.get("sport") or "").lower())
    if not key:
        return jsonify({"error": "unknown sport"}), 400
    if key == "mlb_deep" and baseball.MLB_SIMS_PAUSED:
        # The season switch: refused, never queued (a queued request would
        # read "started" to the caller and then run nowhere).
        return jsonify({"started": False, "paused": True,
                        "error": baseball.MLB_SIMS_PAUSED_MSG}), 409
    if deep_cache.running_anywhere(key):
        return jsonify({"started": False, "already_running": True,
                        "status": deep_cache.status(key)})
    started = bool(_BG_OWNER and key in deep_cache._jobs
                   and deep_cache.run_job(key, force=True))
    queued = False if started else deep_cache.request_rerun(key)
    return jsonify({"started": started or queued, "queued": queued,
                    "status": deep_cache.status(key)})


# Latest completed deep-season run, kept in-process. {agg, season}.
_deep = {"agg": None, "season": None}


@app.route("/api/baseball/futures/deep", methods=["POST"])
def api_baseball_deep_start():
    """Kick off a fresh deep season run. With the PC on, the run is handed to
    it (request marker, picked up within a pc_loop cycle); otherwise it runs
    here in the background, gated and capped (see _deep_workers). Poll
    /api/baseball/futures/deep/status; when ready, GET /api/baseball/futures
    with engine=deep for the deep board (that route reads the parameter, not
    this one)."""
    import deep_season
    import deep_cache
    if baseball.MLB_SIMS_PAUSED:
        return jsonify({"started": False, "paused": True,
                        "error": baseball.MLB_SIMS_PAUSED_MSG}), 409   # the season switch
    if (deep_season.progress_read().get("running")
            or deep_cache.running_anywhere("mlb_deep")):
        return jsonify({"started": False, "already_running": True,
                        "progress": deep_season.progress_read()})
    # Force a fresh run; result is persisted to disk and reused for everyone.
    # Same worker-lottery rule as /api/sim/rerun: the owner starts it directly,
    # anyone else queues it for the owner to pick up within seconds.
    started = bool(_BG_OWNER and "mlb_deep" in deep_cache._jobs
                   and deep_cache.run_job("mlb_deep", force=True))
    queued = False if started else deep_cache.request_rerun("mlb_deep")
    return jsonify({"started": started or queued, "queued": queued,
                    "season": str(clock.today_et().year)})


@app.route("/api/baseball/live/<int:game_pk>")
def api_baseball_live(game_pk):
    """Live-game feedback: pitcher pitch counts + lines, per-hitter AB results, and
    our model's hit odds (incl. conditional 2nd-hit + live remaining-AB odds)."""
    try:
        return jsonify(baseball.live_game_feedback(game_pk))
    except Exception as e:
        return jsonify({"error": f"live feed failed: {e}"}), 502


@app.route("/api/baseball/team")
def api_baseball_team():
    """Per-player simulated season stat lines for one team from the latest deep
    run (hits/HR/BB/K/R for bats, IP/K/BB/ERA for arms). Needs ?abbr=NYY."""
    import deep_season
    season = request.args.get("season") or str(clock.today_et().year)
    abbr = (request.args.get("abbr") or "").upper()
    _deep_refresh()                 # adopt a run a sibling worker finished
    agg = _deep.get("agg")
    if not agg or _deep.get("season") != season:
        return jsonify({"error": "Run the deep simulation first to get player lines."}), 409
    try:
        amap = baseball._abbr_map(season)            # tid -> abbr
        tid = next((t for t, a in amap.items() if a == abbr), None)
        if tid is None:
            return jsonify({"error": f"unknown team {abbr}"}), 404
        return jsonify(deep_season.team_detail(agg, season, tid))
    except Exception as e:
        return jsonify({"error": f"team detail failed: {e}"}), 502


@app.route("/api/baseball/futures/deep/status")
def api_baseball_deep_status():
    import deep_season
    season = request.args.get("season") or str(clock.today_et().year)
    # progress_read, not PROGRESS: the run happens in ONE worker and this poll
    # lands on any of them -- read from memory, two of three polls denied a run
    # was in flight and the loading bar flickered or never appeared.
    p = deep_season.progress_read()
    if p.get("running") and p.get("started"):
        import time as _t
        done, total = p.get("done", 0), p.get("total", 1) or 1
        elapsed = _t.time() - p["started"]
        p["pct"] = round(100 * done / total, 1)
        p["eta_sec"] = round(elapsed / done * (total - done)) if done else None
    import deep_cache
    _deep_refresh()
    p["ready"] = bool(_deep.get("agg") and _deep.get("season") == season)
    p["age_sec"] = deep_cache.age("mlb_deep")
    # Queued-but-not-started (a rerun clicked during the startup grace, or in
    # the seconds before the owner picks it up) and how the LAST attempt ended
    # (done / empty / error+why) -- so "nothing happens" and "it ran and was
    # rejected" and "it crashed" finally look different from the phone.
    p["queued"] = "mlb_deep" in deep_cache._json_read(deep_cache._RERUN_REQ)
    p["last"] = deep_cache.run_state("mlb_deep")
    # A request the PC has not answered yet: the page says "your PC is on it"
    # rather than nothing -- or, worse, offering the button again.
    _pp = deep_cache.pc_pending("mlb_deep", max_age=_DEEP_PC_WAIT_S)
    p["pc_pending_s"] = round(time.time() - _pp) if _pp else None
    import deep_history
    p["history_dates"] = deep_history.dates()[:60]
    return jsonify(p)


@app.route("/api/baseball/coherence")
def api_baseball_coherence():
    """Is Kalshi's futures book coherent with ITSELF? Model-free checks:
    P(win WS | win pennant) per team, the league split of WS probability, and
    parent/child price ordering. A flag says two of the venue's own prices
    cannot both be right — no model required. ?date=YYYY-MM-DD serves a stored
    nightly snapshot instead of a live check."""
    import coherence
    date = request.args.get("date")
    if date:
        rec = coherence.load_day(date)
        if not rec:
            return jsonify({"error": f"no snapshot for {date}",
                            "dates": coherence.history_dates()[-30:]}), 404
        return jsonify(rec)
    try:
        out = coherence.check()
    except Exception as e:
        return jsonify({"error": f"coherence check failed: {e}"}), 502
    out["dates"] = coherence.history_dates()[-30:]
    return jsonify(out)


@app.route("/api/baseball/futures/deep/history")
def api_baseball_deep_history():
    """What changed between two nightly deep runs, and what each change was worth.

    ?date=YYYY-MM-DD picks a day (default: the newest run). Every day describes
    the move from the PREVIOUS stored run to itself, so the current day is
    answerable as soon as its run lands."""
    import deep_history
    date = request.args.get("date") or None
    # A range collapses every run in the window into ONE box. Reading a week as
    # seven separate boxes is how a +3 on Monday and a -4 on Thursday get read as
    # two moves instead of a -1 week.
    d_from = request.args.get("from") or None
    d_to = request.args.get("to") or None
    try:
        if d_from or d_to:
            rep = deep_history.report_range(d_from, d_to or date)
        else:
            rep = deep_history.report(date)
    except Exception as e:
        return jsonify({"error": f"history failed: {e}"}), 502
    if not rep:
        return jsonify({"empty": True, "dates": deep_history.dates(),
                        "message": "No deep-run history yet. It starts building "
                                   "from the next nightly run."})
    return jsonify(rep)


@app.route("/api/baseball/futures/deep/history/export")
def api_baseball_deep_history_export():
    """The whole stored history as plain JSON, for the nightly Action to commit
    to the repo.

    This is a PULL: the app holds no GitHub credentials and never writes there.
    The scheduled workflow fetches this, writes it under history/, and commits
    with its own token -- the same direction the weekly sim-rerun workflow
    already runs in."""
    import deep_history
    try:
        return jsonify(deep_history.export_bundle())
    except Exception as e:
        return jsonify({"error": f"export failed: {e}"}), 502


@app.route("/api/baseball/futures/deep/history/restore", methods=["POST"])
def api_baseball_deep_history_restore():
    """Pull the repo copy back into this host's cache. Runs automatically on boot;
    this endpoint is for forcing it after a manual snapshot."""
    import deep_history
    try:
        return jsonify(deep_history.restore_from_github(
            overwrite=request.args.get("overwrite") in ("1", "true", "yes")))
    except Exception as e:
        return jsonify({"error": f"restore failed: {e}"}), 502


@app.route("/api/commodities/meta")
def api_commodities_meta():
    """Commodity list for the SIMULATOR tab's price sim (the Commodities
    scanner tab is gone; this fills the sim's dropdown)."""
    import commodities
    return jsonify({k: v["label"] for k, v in commodities.COMMODITIES.items()})


@app.route("/api/bestbets")
def api_bestbets():
    """Cross-sport Best Bets: every positive net-of-fee edge across all our
    models (MLB slate/props, season futures, UFC, tennis, arbitrage),
    ranked by the edge you'd actually bank. Sources degrade independently."""
    import bestbets
    date = request.args.get("date") or clock.today_et().isoformat()
    try:
        sims = tiers.cap_sims(_tier(), request.args.get("sims", 2500))
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    try:
        return jsonify(bestbets.board(date, date[:4], sims=sims))
    except Exception as e:
        return jsonify({"error": f"best bets failed: {e}"}), 502


@app.route("/api/baseball/edges")
def api_baseball_edges():
    """Rank the biggest model/sim-vs-Kalshi disparities across the day's slate.
    For each leg we can price live, edge = our simulated probability minus
    Kalshi's implied price. A disagreement finder, flagged by confidence."""
    date = request.args.get("date") or clock.today_et().isoformat()
    season = request.args.get("season") or date[:4]
    try:
        min_edge = float(request.args.get("min_edge", 4))
        sims = tiers.cap_sims(_tier(), request.args.get("sims", 4000))
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    try:
        games = baseball.analyze_slate(date, season)
    except Exception as e:
        return jsonify({"error": f"baseball data failed: {e}"}), 502
    res = baseball.find_edges(games, n_sims=sims, min_edge=min_edge, types=_prop_types())
    res["date"] = date
    return jsonify(res)


@app.route("/api/baseball/pick6")
def api_baseball_pick6():
    """DraftKings Pick 6 board: our player-prop projections framed as More/Less at
    DK-style lines, from the same shared game sim the combos use."""
    date = request.args.get("date") or clock.today_et().isoformat()
    season = request.args.get("season") or date[:4]
    try:
        games = baseball.analyze_slate(date, season)
    except Exception as e:
        return jsonify({"error": f"baseball data failed: {e}"}), 502
    return jsonify(baseball.pick6_board(games))


@app.route("/api/baseball/pick6/sheet")
def api_baseball_pick6_sheet():
    """Pick 6 game browser: one game's full per-player simulated stat sheet
    (avg + More% at every line) plus the slate's game list. ?date=&pk=."""
    date = request.args.get("date") or clock.today_et().isoformat()
    season = request.args.get("season") or date[:4]
    try:
        pk = int(request.args.get("pk", 0)) or None
    except ValueError:
        pk = None
    try:
        games = baseball.analyze_slate(date, season)
    except Exception as e:
        return jsonify({"error": f"baseball data failed: {e}"}), 502
    return jsonify(baseball.pick6_game_sheet(games, pk))


@app.route("/api/baseball/pick6/eval", methods=["POST"])
def api_baseball_pick6_eval():
    """Exact joint odds for a hand-built same-game Pick 6 slip (masks ANDed on
    the shared sim, not an independence product)."""
    d = request.get_json(force=True, silent=True) or {}
    date = d.get("date") or clock.today_et().isoformat()
    legs = d.get("legs") or []
    try:
        pk = int(d.get("pk", 0))
    except (ValueError, TypeError):
        return jsonify({"error": "bad pk"}), 400
    if not (1 <= len(legs) <= 6):
        return jsonify({"error": "1-6 legs"}), 400
    try:
        games = baseball.analyze_slate(date, date[:4])
    except Exception as e:
        return jsonify({"error": f"baseball data failed: {e}"}), 502
    return jsonify(baseball.pick6_eval(games, pk, legs))


# The Pick6 PAPER ledger (pick6_ledger.py; the owner's backlog item 7). Every
# route sits behind the app's basic auth like the rest; the writes are the
# owner's typed entries, so a malformed one is a 400 naming the field, and the
# reads are a page of entries plus SQL sums (never the whole table).
@app.route("/api/pick6/ledger", methods=["GET"])
def api_pick6_ledger():
    import pick6_ledger
    try:
        limit = int(request.args.get("limit", 30))
        offset = int(request.args.get("offset", 0))
    except ValueError:
        return jsonify({"error": "bad limit/offset"}), 400
    try:
        return jsonify({"entries": pick6_ledger.listing(limit=limit, offset=offset),
                        "record": pick6_ledger.record(), **pick6_ledger.meta()})
    except Exception as e:
        errlog.note("P6L-read", e)
        return jsonify({"error": f"ledger read failed: {e}"}), 502


@app.route("/api/pick6/ledger", methods=["POST"])
def api_pick6_ledger_add():
    import pick6_ledger
    d = request.get_json(force=True, silent=True)
    try:
        return jsonify(pick6_ledger.add_entry(d)), 201
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/pick6/ledger/<int:entry_id>/schedule", methods=["POST"])
def api_pick6_ledger_schedule(entry_id):
    import pick6_ledger
    d = request.get_json(force=True, silent=True) or {}
    try:
        e = pick6_ledger.add_schedule_rows(entry_id, d.get("text"))
    except ValueError as ex:
        return jsonify({"error": str(ex)}), 400
    return (jsonify(e), 200) if e else (jsonify({"error": "no such entry"}), 404)


@app.route("/api/pick6/ledger/pick/<int:pick_id>", methods=["POST"])
def api_pick6_ledger_pick(pick_id):
    import pick6_ledger
    d = request.get_json(force=True, silent=True) or {}
    try:
        e = pick6_ledger.set_pick(pick_id, actual=d.get("actual"), void=bool(d.get("void")),
                                  reset=bool(d.get("reset")),
                                  decision=(str(d["decision"]) if d.get("decision") else None))
    except ValueError as ex:
        return jsonify({"error": str(ex)}), 400
    return (jsonify(e), 200) if e else (jsonify({"error": "no such pick"}), 404)


@app.route("/api/pick6/ledger/grade", methods=["POST"])
def api_pick6_ledger_grade():
    """One grading pass now (the background owner runs one an hour). The box
    reads are network calls, capped per pass (pick6_ledger._MAX_FETCH); a pass
    already running answers busy instead of starting a second."""
    import pick6_ledger
    try:
        n = pick6_ledger.grade_now()
    except Exception as e:
        errlog.note("P6L-grade", e)
        return jsonify({"error": f"grading failed: {e}"}), 502
    return jsonify({"graded": n, "busy": n is None})


@app.route("/api/pick6/players")
def api_pick6_players():
    """The quick picker's selector: who plays on a date (Mountain time) with a Vigil figure, games not started.
    Reads published boards only."""
    import pick6_ledger
    sport = (request.args.get("sport") or "").lower()
    date = request.args.get("date") or clock.mt_date(time.time()).isoformat()
    try:
        return jsonify(pick6_ledger.quick_players(sport, date))
    except Exception as e:
        errlog.note("P6Q-players", e, path=f"{sport} {date}")
        return jsonify({"players": [], "why": f"the player list could not be read ({type(e).__name__})"})


@app.route("/api/pick6/leans")
def api_pick6_leans():
    """The NBA Pick 6 list (pick6_nba.leans): each player's even-split line, the likelier side and Vigil's
    modeled chance, highest first, games not started -- the NFL tab's list for the NBA board. Reads the
    published board only (a ten-game night 0.11 s measured, cached 10 minutes a worker)."""
    import pick6_nba
    sport = (request.args.get("sport") or "").lower()
    if sport != "nba":
        return jsonify({"rows": [], "why": "the leans list here is NBA's (the NFL list is the week board's)"}), 400
    date = request.args.get("date") or clock.mt_date(time.time()).isoformat()
    try:
        return jsonify(pick6_nba.leans(date, time.time()))
    except Exception as e:
        errlog.note("P6Q-leans", e, path=date)
        return jsonify({"rows": [], "why": f"the list could not be built ({type(e).__name__})"})


@app.route("/api/opportunity")
def api_opportunity():
    """The injury-opportunity screen (opportunity.py): who gains from a teammate ruled out, by what the models
    already apply. Reads published boards and Sleeper's week (cached 15 minutes a worker)."""
    import opportunity
    sport = (request.args.get("sport") or "").lower()
    date = request.args.get("date") or clock.mt_date(time.time()).isoformat()
    try:
        res = opportunity.board(sport, date)
        if sport == "nfl":
            import nfl_projection
            res = nfl_projection.attach(res, nfl_projection.safe(nfl_projection.opportunity))
        return jsonify(res)
    except Exception as e:
        errlog.note("OPP-route", e, path=f"{sport} {date}")
        return jsonify({"rows": [], "why": f"the list could not be built ({type(e).__name__})"})


@app.route("/api/pick6/quote", methods=["POST"])
def api_pick6_quote():
    """Vigil's modeled chance for each side DraftKings offers at the owner's line, and the call. Saves nothing."""
    import pick6_ledger
    try:
        body = request.get_json(force=True, silent=True)
        res = pick6_ledger.quote(body)
        if isinstance(body, dict) and str(body.get("sport") or "").lower() == "nfl":
            import nfl_projection
            try:
                wk = int(body.get("week")) if body.get("week") not in (None, "") else None
            except (TypeError, ValueError):
                wk = None
            res = nfl_projection.attach(res, nfl_projection.safe(nfl_projection.pick6, wk))
            # the deep engine's own figures at the owner's line, beside Vigil's (2026-12-07, the owner: the searchable
            # box showed no deep sim); pre-game dates only, read from the viewer's filed distributions, never built here
            res["deep"], res["deep_why"] = None, None
            if not res.get("historical"):
                try:
                    import nfl_dfs_sim
                    import nfl_game_sim
                    import nfl_viewer
                    res["deep"], res["deep_why"] = nfl_viewer.p6_quote(
                        nfl_dfs_sim._season(), nfl_game_sim.current_week(day=res.get("game_date")),
                        res.get("player"), res.get("stat"), res.get("line"), day=res.get("game_date"))
                except Exception as e:
                    errlog.note("P6Q-deep", e)
                    res["deep_why"] = "the deep sim could not be read"
        return jsonify(res)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/pick6/single", methods=["POST"])
def api_pick6_single():
    """Save one quick pick to the owner's daily list (graded off the box score like an entry's picks)."""
    import pick6_ledger
    try:
        return jsonify(pick6_ledger.add_single(request.get_json(force=True, silent=True))), 201
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/pick6/singles")
def api_pick6_singles():
    import pick6_ledger
    sport = (request.args.get("sport") or "").lower() or None
    try:
        days = int(request.args.get("days", 14))
    except ValueError:
        return jsonify({"error": "bad days"}), 400
    try:
        return jsonify(pick6_ledger.singles(sport=sport, days=days))
    except Exception as e:
        errlog.note("P6Q-list", e)
        return jsonify({"error": f"the list could not be read: {e}"}), 502


@app.route("/api/pick6/ledger/<int:entry_id>", methods=["DELETE"])
def api_pick6_ledger_delete(entry_id):
    import pick6_ledger
    return jsonify({"ok": pick6_ledger.delete_entry(entry_id)})


@app.route("/api/baseball/sgp")
def api_baseball_sgp():
    """Same-game parlays with correlation-aware (simulated) joint odds. Legs from
    one game are correlated, so these are read off a full game simulation rather
    than multiplying independent marginals."""
    locked = _locked("same_game_parlay")
    if locked:
        return locked
    date = request.args.get("date") or clock.today_et().isoformat()
    season = request.args.get("season") or date[:4]
    try:
        legs = tiers.cap_legs(_tier(), request.args.get("legs", 3))
        target = float(request.args.get("target", 55))
        payout = request.args.get("payout")
        payout = float(payout) if payout not in (None, "", "0") else 0
        sims = tiers.cap_sims(_tier(), request.args.get("sims", 5000))
    except ValueError:
        return jsonify({"error": "bad legs/target"}), 400
    try:
        games = baseball.analyze_slate(date, season)
    except Exception as e:
        return jsonify({"error": f"baseball data failed: {e}"}), 502
    res = baseball.build_same_game_parlays(games, n_legs=legs, target_pct=target, types=_prop_types(),
                                           target_payout=payout, n_sims=sims,
                                           max_legs=tiers.cap_legs(_tier(), 30),
                                           allow_live=_allow_live())
    return jsonify(res)


@app.route("/api/baseball/mixed")
def api_baseball_mixed():
    """One parlay across multiple games that may stack correlated legs in a game
    and add single legs from others. Within a game -> simulated joint odds;
    across games -> independent product (measured: see combo_engine).

    `objective` picks which point on the price/probability frontier to return —
    safe (likeliest), value (best EV), or balanced (likeliest that isn't -EV)."""
    locked = _locked("mixed_parlay")
    if locked:
        return locked
    date = request.args.get("date") or clock.today_et().isoformat()
    season = request.args.get("season") or date[:4]
    try:
        legs = tiers.cap_legs(_tier(), request.args.get("legs", 4))
        target = float(request.args.get("target", 55))
        payout = request.args.get("payout")
        payout = float(payout) if payout not in (None, "", "0") else 0
        sims = tiers.cap_sims(_tier(), request.args.get("sims", 5000))
        max_total = tiers.cap_legs(_tier(), 30)   # tier ceiling is the only cap
    except ValueError:
        return jsonify({"error": "bad legs/payout"}), 400
    # same_game off -> one leg per game (a plain cross-game combo, still simulated
    # so every leg shows model vs sim); on -> may stack correlated legs in a game.
    same_game = request.args.get("same_game", "1") != "0"
    # The leg-count and payout targets are each "require" (hard) / "prefer"
    # (recommendation) / "off", combined by conn ('and'/'or').
    modes = ("require", "prefer", "off")
    legs_mode = request.args.get("legs_mode", "prefer")
    payout_mode = request.args.get("payout_mode", "off")
    conn = "and" if request.args.get("conn") == "and" else "or"
    if legs_mode not in modes:
        legs_mode = "prefer"
    if payout_mode not in modes:
        payout_mode = "off"
    include_live = request.args.get("include_live") == "1"
    import combo_engine
    objective = request.args.get("objective", "balanced")
    if objective not in combo_engine.OBJECTIVES:
        objective = "balanced"
    # Optional game grid: "sel" = comma list of "pk" (whole game) or "pk:Team"
    # (only that team's legs). Empty -> all games.
    sel = {}
    for tok in (request.args.get("sel") or "").split(","):
        tok = tok.strip()
        if not tok:
            continue
        pk, _, team = tok.partition(":")
        try:
            sel[int(pk)] = team or True
        except ValueError:
            pass
    # Optional confidence CEILING -> the floor becomes a band and the builder
    # walks each ladder to the line that lands inside it.
    cap = request.args.get("cap")
    try:
        cap = float(cap) if cap not in (None, "") else None
    except ValueError:
        cap = None
    if cap is not None and not (0 < cap <= 100):
        cap = None
    max_bet = request.args.get("max_bet") == "1"
    # Optimal mode: ONE input (the payout target). The leg count, the per-leg
    # confidence and the game mix are all outputs -- legs_mode off, payout
    # required, "balanced" objective (likeliest slip that isn't -EV and is
    # actually fillable), per-leg floor swept. See combo_engine.best_target.
    optimal = request.args.get("optimal") == "1"
    if optimal and not (payout and payout > 1):
        return jsonify({"error": "optimal mode needs a payout target above 1x"}), 400
    # Real progress: the client mints a token, we count games as they finish
    # simulating, and /api/progress reports it. One build = one HTTP request, so
    # this is the only way the browser can see inside it.
    ptok = (request.args.get("ptok") or "")[:64] or None

    # EVERY request-dependent value has to be read here, on the request thread.
    # The build runs in a background thread where `request` does not exist, and
    # _prop_types() reads it -- called from in there it raises "Working outside
    # of request context" and the build dies instantly instead of running.
    prop_types = _prop_types()
    # YES-only / NO-only. A confidence target picks a PROBABILITY, not a
    # direction, so it cannot express "I want the home runs to happen": a home
    # run is a ~12% event, and a maker asked for the likeliest slip will always
    # answer with three fades. This is the control that says which side.
    sides_pref = (request.args.get("sides") or "both").lower()
    sides = ({"yes"} if sides_pref == "yes"
             else {"no"} if sides_pref == "no" else None)
    # EDGE MODE: only legs whose pre-blend model number beats the ask by at
    # least this many cents. Blank = off; 0 is a real floor ("any non-negative
    # model edge"). Bounded to the range that can exist at all.
    min_edge = request.args.get("min_edge")
    try:
        min_edge = float(min_edge) if min_edge not in (None, "") else None
    except ValueError:
        min_edge = None
    if min_edge is not None:
        min_edge = max(-20.0, min(30.0, min_edge))

    def _slip_log_safe(item):
        """File the built slip in the slip ledger (best-effort bookkeeping --
        a build must never fail because a log write did not work). Live builds
        are a different joint quantity and are never logged."""
        if not item or include_live:
            return
        try:
            import sliplog
            sliplog.log_from_item(item, sport="mlb", date=date)
        except Exception as _e:
            errlog.note("SLIP-log", _e)

    def _core():
        """The build itself, as a plain dict. Split out so it can run in the
        background instead of holding an HTTP request open."""
        nonlocal payout
        # The board fetch runs IN the job, not on the request thread: an
        # expired slate cache used to block the HTTP request for the whole
        # board rebuild while the bar read a blind time estimate. The job
        # phase names the wait instead.
        if ptok:
            baseball.job_update(ptok, phase="building today's board…")
        try:
            games = baseball.analyze_slate(date, season)
        except Exception as e:
            return {"error": f"baseball data failed: {e}"}

        def _build(target_pct, _mb=False, _opt=False):
            return baseball.build_mixed_parlay(
                games, n_legs=legs, target_pct=target_pct, sides=sides,
                cap_pct=None if (_mb or _opt) else cap,
                target_payout=0 if _mb else payout, n_sims=sims,
                max_legs_per_game=max_total if same_game else 1,
                max_total_legs=max_total,
                legs_mode="off" if _opt else legs_mode,
                payout_mode="require" if _opt else payout_mode,
                conn=conn, game_sel=sel or None,
                include_live=include_live, types=prop_types,
                objective="balanced" if _opt else objective, max_bet=_mb,
                # Optimal reaches for what KALSHI pays, every leg quoted --
                # the number the user typed is a payout, not the sim's odds.
                payout_basis="market" if _opt else "fair",
                progress_token=ptok, min_edge_c=min_edge,
                # The newest Build click owns the combo slot; a build that
                # lost it aborts at its next game boundary instead of racing
                # the new one for the CPU the health probe also needs.
                abort_cb=(None if not ptok else
                          (lambda: baseball.combo_slot_holder()
                           not in (None, ptok))))

        # ONE Kalshi book for the whole build (see kalshi_mlb.pinned): every
        # pass prices against the same snapshot, and the index can never
        # expire mid-build and charge the user a full refetch per pass.
        import kalshi_mlb
        with kalshi_mlb.pinned():
            if optimal:
                # A target past the exchange ceiling is not reachable in real money;
                # clamp and say so rather than optimizing toward a payout Kalshi caps.
                capped = payout > combo_engine.MAX_PAYOUT_X
                payout = min(payout, combo_engine.MAX_PAYOUT_X)
                # The floor sweep is N builds on ONE token: declare N up front so
                # the bar divides by it instead of growing its total mid-flight.
                baseball.progress_declare(ptok, len(combo_engine.OPTIMAL_FLOORS))
                item = combo_engine.best_target(lambda f: _build(f, _opt=True))
                if item:
                    item["objective"] = "optimal"
                    item["target_payout_x"] = payout
                    item["target_capped"] = capped
                    _slip_log_safe(item)
                    return {"parlay": item}
                pre = [g for g in games if (g.get("live") or {}).get("state") == "Preview"]
                if pre and not any(g.get("pick_price_cents") for g in pre):
                    return {"parlay": None, "hint": "kalshi_unpriced",
                            "n_pregame": len(pre)}
                return {"parlay": None, "hint": "optimal_unbuildable",
                        "target_payout_x": payout}
            if max_bet:
                # The band and the payout target are dropped and the per-leg floor is
                # swept: reaching the MARKET payout cap needs room the maker's own
                # settings would not give it. See combo_engine.MAX_BET_FLOORS.
                baseball.progress_declare(ptok, len(combo_engine.MAX_BET_FLOORS))
                item = combo_engine.best_max_bet(lambda f: _build(f, _mb=True))
                if not item:
                    return {"parlay": None, "hint": "max_bet_unreachable",
                            "cap_x": combo_engine.MAX_PAYOUT_X}
            else:
                item = _build(target)
            if not item:
                # Say WHY nothing built. "No eligible games for that selection" sends
                # the user to loosen filters that were never the problem: the common
                # cause is that the slate carries no Kalshi prices yet (lines post
                # near game time, or the exchange is unreachable), and the maker only
                # builds legs you can actually place.
                pre = [g for g in games if (g.get("live") or {}).get("state") == "Preview"]
                if pre and not any(g.get("pick_price_cents") for g in pre):
                    return {"parlay": None, "hint": "kalshi_unpriced",
                            "n_pregame": len(pre)}
                # A one-sided pool and a confidence floor fight each other: YES legs
                # for rare events (home runs, steals) live at 5-20%, so a 55% floor
                # empties the pool completely. Name that instead of blaming the
                # game selection.
                if min_edge is not None:
                    return {"parlay": None, "hint": "edge_empty",
                            "min_edge_c": min_edge, "target_pct": target}
                if sides is not None:
                    return {"parlay": None, "hint": "sides_empty",
                            "sides": sides_pref, "target_pct": target}
            _slip_log_safe(item)
            return {"parlay": item}

    # ---- run it in the BACKGROUND when the client gave us a token ----------
    # A full slate is 14 games and one game's 4,000-run simulation costs ~32s on
    # a fast desktop and well over 100s on a single shared cloud CPU. That is
    # minutes of work, against a 120s gunicorn worker timeout -- so the request
    # was killed every time, and killing a worker is exactly what fails the
    # platform's 5-second health probe. The build could not have completed and
    # took the instance down trying.
    #
    # So the build no longer runs inside the request. The token the progress bar
    # already mints keys a background job; the request returns immediately and
    # the client polls /api/progress, which it was doing anyway.
    if ptok:
        # The job lives on SHARED STORAGE, not in this worker's memory. With
        # three workers the browser's poll round-robins, so a poll landing on a
        # worker that had never seen the token used to start a SECOND build --
        # the progress bar climbed to "game 10 of 11" and then dropped back to
        # "game 1 of 11" because it was reading a different worker's duplicate,
        # and three simulations of the same slate fought over one CPU.
        job = baseball.job_read(ptok)
        # Serving a finished result must be IDEMPOTENT. It used to job_drop
        # before the response was known to have reached the phone; if that one
        # response was lost (a backgrounded tab, a dropped socket -- the normal
        # weather of mobile), the next poll found no job, WON a fresh claim,
        # and silently started the whole build over. From the phone that looks
        # like the bar finishing and then snapping back to "building" -- and
        # the service worker's transparent retry could trigger it all by
        # itself. Tokens are unique per click and job files are swept after an
        # hour, so the stored result can safely be served as many times as it
        # is asked for.
        if job and job.get("status") == "done":
            return jsonify(job.get("result") or {})
        if job and job.get("status") == "error":
            return jsonify({"error": job.get("error") or "build failed"}), 502
        # A running job whose heartbeat stopped is DEAD, not busy -- rebuild.
        if (job and job.get("status") == "running"
                and baseball.job_takeover(ptok, _JOB_DEAD_S)):
            errlog.note("COMBO-dead-job",
                        RuntimeError("build heartbeat stopped; rebuilding"),
                        path=ptok)
        # Exactly one worker wins the claim; everyone else just reports 202.
        if not baseball.job_claim(ptok):
            return jsonify({"status": "building", "token": ptok}), 202
        # The newest build takes the slot unconditionally -- it IS the user's
        # current intent; whatever was running yields at its next boundary.
        baseball.combo_slot_take(ptok)
        _run_job(ptok, _core, "COMBO-build")
        return jsonify({"status": "building", "token": ptok}), 202
    return jsonify(_core())


@app.route("/api/baseball/value")
def api_baseball_value():
    """Kalshi player-prop prices vs each batter's recent game-log rate -> value plays."""
    locked = _locked("racing_picks")   # gated with the other edge-finder tools (Pro)
    if locked:
        return locked
    import value
    season = request.args.get("season") or clock.today_et().isoformat()[:4]
    try:
        n = max(5, min(40, int(request.args.get("games", 15))))
        edge = max(3.0, float(request.args.get("edge", 10)))
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    try:
        return jsonify(value.find_value(season=season, n_games=n, min_edge=edge))
    except Exception as e:
        return jsonify({"error": f"value scan failed: {e}"}), 502


@app.route("/api/baseball/record")
def api_baseball_record():
    try:
        baseball.grade_picks()
    except Exception as _e:
        errlog.note("APP-api_baseball_record", _e)
    return jsonify(store.mlb_record())


@app.route("/api/mlb/review")
def api_mlb_review():
    """The finished 2026 season against the deep simulator's nightly projections: one committed file,
    read only (mlb_review). Nothing here simulates, builds or grades."""
    import mlb_review
    return jsonify(mlb_review.payload(baseball.MLB_SIMS_PAUSED, baseball.MLB_SIMS_PAUSED_MSG))


@app.route("/api/baseball/proplog")
def api_baseball_proplog():
    """Aggregate accuracy of the prop model, recent form, and Kalshi's own price,
    from the background recorder's logged + graded batter props."""
    import mlb_recorder
    try:
        edge = max(3.0, float(request.args.get("edge", 8)))
    except ValueError:
        return jsonify({"error": "bad params"}), 400
    try:
        mlb_recorder.grade_due()   # grade any games that just went final
    except Exception as _e:
        errlog.note("APP-api_baseball_proplog", _e)
    report = store.prop_report(min_edge=edge)
    report["recorder"] = mlb_recorder.status()
    return jsonify(report)


@app.route("/api/baseball/sliplog")
def api_baseball_sliplog():
    """Slip-level calibration: claimed joint probability vs realized wins over
    every parlay the maker built -- the correlation premium's track record."""
    try:
        import sliplog
        sliplog.grade_due()
    except Exception as _e:
        errlog.note("APP-api_baseball_sliplog", _e)
    return jsonify(store.slip_report(sport=request.args.get("sport") or None))


@app.route("/api/baseball/presets")
def api_baseball_presets():
    """The locked daily slips (presets.py): current build of each recipe plus
    its running ledger record. The recipes' knobs are constants server-side —
    this endpoint takes no parameters on purpose."""
    import boardshare
    import presets
    payload, age = boardshare.get(presets.NAME, None)
    try:
        records = store.preset_records()
    except Exception as _e:
        errlog.note("APP-presets-records", _e)
        records = {}
    try:
        best_wins = store.preset_best_wins()
    except Exception as _e:
        errlog.note("APP-presets-wins", _e)
        best_wins = {}
    if not payload:
        # First call before the recorder's first tick (fresh deploy): build
        # once in a claimed background thread; the client polls.
        if boardshare.claim(presets.NAME + "_kick"):
            def _bg():
                try:
                    presets.tick(force=True)
                except Exception as e:
                    errlog.note("PRESET-kick", e)
                finally:
                    boardshare.release(presets.NAME + "_kick")
            threading.Thread(target=_bg, daemon=True).start()
        return jsonify({"status": "building", "records": records,
                        "best_wins": best_wins}), 202
    # When this build happened, and when each recipe's slip actually starts --
    # the same first-leg start the ledger measures its lead time against
    # (sliplog._start_of), so the "built Nh before first pitch" on the card and
    # the timing buckets in the slip ledger are the same quantity. Computed
    # into a side map rather than onto the payload, which is the shared
    # boardshare object every worker serves.
    import sliplog
    firsts = {}
    for pid, p in (payload.get("presets") or {}).items():
        starts = []
        for grp in ((p.get("item") or {}).get("groups") or []):
            for l in grp.get("legs") or []:
                try:
                    st = sliplog._start_of(l)
                except Exception as _e:
                    errlog.note("APP-presets-start", _e, path=pid)
                    st = None
                if st:
                    starts.append(st)
        if starts:
            firsts[pid] = min(starts)
    return jsonify({**payload, "age_s": round(age), "records": records,
                    "best_wins": best_wins, "built_ts": int(time.time() - age),
                    "first_starts": firsts, "quoting": _preset_quoting(payload),
                    "best": presets.best_today(payload, records)})


if __name__ == "__main__":
    import os
    import argparse
    # Works the same in any shell:  python app.py --debug --port 8080
    parser = argparse.ArgumentParser(description="Vigil server")
    parser.add_argument("--debug", action="store_true",
                        help="auto-reload on file changes (no manual restart needed)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 5000)))
    args = parser.parse_args()
    # --debug flag OR DEBUG=1 env var both enable auto-reload.
    debug = args.debug or os.environ.get("DEBUG") == "1"
    # Start the recorder now (skip in the reloader's watcher parent to avoid two).
    if not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        _ensure_recorder()
    app.run(host="0.0.0.0", port=args.port, debug=debug, use_reloader=debug)
