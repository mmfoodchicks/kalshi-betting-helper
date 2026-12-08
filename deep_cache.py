"""Persistent cache + nightly scheduler for the heavy season simulations.

The deep MLB run, the F1 / NASCAR, NFL / CFB and pro-league season sims and
the model-trust refit are expensive, so each is computed ONCE, persisted to
disk, and served to every user as the same artifact (the jobs register from
app.py).
A background scheduler re-runs each job once per day (shortly after local
midnight) so every morning reflects the latest rosters, standings and IL moves;
the result also survives process restarts by reloading from disk on boot. A
manual rerun (owner-triggered) forces a fresh run on demand.

Hosting: CACHE_DIR sits on the persistent data disk, and the owner's PC
(pc_worker) uploads its own nightly run through the artifact door, so the
server usually ADOPTS a finished run instead of rebuilding -- the scheduler
reads "already ran today" off the file's timestamp either way. The GitHub
workflows pull the history out afterwards.
"""

import os
import pickle
import threading
import time
import errlog

CACHE_DIR = os.environ.get("DEEP_CACHE_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "deep")
WEEK = 7 * 86400
DAY = 86400

_lock = threading.Lock()

# ONE heavy out-of-process build at a time, across the whole app.
#
# The expensive builds -- the MLB slate and the tennis Elo pools -- each isolate
# themselves in a child so their allocation dies with it. That is the right shape
# on its own and the wrong shape in parallel: three callers hitting the slate at
# once produced six concurrent child builds and 547 MB, which is how a 512 MB
# instance dies while every individual piece looks affordable. Callers that
# cannot get the gate wait for the one in flight rather than starting another.
class _HeavyGate(threading.Semaphore):
    """The heavy-build gate: the semaphore it always was, and on the PC (pc_activity.enabled) each holder also holds a
    heavy-job marker, so Vigil AI unloads its model and stands aside for the build (2026-12-08, the owner's resource
    coordination). The markers are housekeeping: a marker that cannot be written never stops a build."""

    def __init__(self, value=1):
        super().__init__(value)
        self._marks = []
        self._mlock = threading.Lock()

    def acquire(self, blocking=True, timeout=None):
        got = super().acquire(blocking, timeout)
        if got:
            self._mark()
        return got

    __enter__ = acquire

    def release(self, n=1):
        self._unmark()
        super().release(n)

    def _mark(self):
        try:
            import pc_activity
            if pc_activity.enabled():
                b = pc_activity.busy("heavy", "a heavy build (deep_cache.HEAVY_BUILD)")
                b.__enter__()
                with self._mlock:
                    self._marks.append(b)
        except Exception as e:
            errlog.note("ACT-heavy", e)

    def _unmark(self):
        with self._mlock:
            b = self._marks.pop() if self._marks else None
        if b is not None:
            b.__exit__(None, None, None)


HEAVY_BUILD = _HeavyGate(max(1, int(os.environ.get("VIGIL_HEAVY_BUILDS") or 1)))


def _last_midnight_epoch():
    """Epoch of the most recent LOCAL midnight — the boundary a nightly job must
    have run after to count as fresh for today."""
    import clock
    return clock.midnight_et_epoch()


def _path(key):
    os.makedirs(CACHE_DIR, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in str(key))
    return os.path.join(CACHE_DIR, f"{safe}.pkl")


def save(key, payload):
    """Persist a result with the wall-clock time it was generated."""
    rec = {"generated_at": time.time(), "payload": payload}
    tmp = _path(key) + ".tmp"
    with _lock:
        with open(tmp, "wb") as f:
            pickle.dump(rec, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, _path(key))
    return rec["generated_at"]


def load(key, max_age=None):
    """Return (payload, generated_at) or (None, None). If max_age (seconds) is set
    and the cache is older, still returns it — staleness is decided by callers."""
    p = _path(key)
    if not os.path.exists(p):
        return None, None
    try:
        with _lock, open(p, "rb") as f:
            rec = pickle.load(f)
        if max_age is not None and time.time() - rec["generated_at"] > max_age:
            return rec["payload"], rec["generated_at"]   # stale but usable
        return rec["payload"], rec["generated_at"]
    except Exception:
        return None, None


def age(key):
    """Seconds since this key was generated, or None if absent.

    Reads the file's mtime rather than unpickling the record: save() renames the
    finished pickle into place, so mtime IS generation time to within a second --
    and the MLB payload is several MB, which status polls were unpickling every
    few seconds just to subtract a timestamp."""
    try:
        return time.time() - os.stat(_path(key)).st_mtime
    except OSError:
        return None


def is_stale(key, max_age=WEEK):
    a = age(key)
    return a is None or a > max_age


_gen_memo = {}              # key -> (file mtime, generated_at)


def generated_at(key):
    """When `key` was generated (the record's own stamp, which is the PC's time
    for an uploaded run), unpickling the file once per version: the scheduler
    asks it of every daily job each pass and every deep status poll asks it of
    six, and the payloads run to several MB (Fable's server-memory review,
    2026-10-29). None if absent or unreadable."""
    try:
        mt = os.stat(_path(key)).st_mtime
    except OSError:
        return None
    hit = _gen_memo.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    _, ts = load(key)
    _gen_memo[key] = (mt, ts)
    return ts


def is_stale_daily(key):
    """True if this job hasn't run since the most recent local midnight (or ever)."""
    ts = generated_at(key)
    return ts is None or ts < _last_midnight_epoch()


def run_child(module, func, *args, timeout=3600, **kwargs):
    """`module.func(*args, **kwargs)` in a niced child; its return value comes back
    pickled. The server's failsafe for the nightly sims (app._register_deep_sims):
    they ran INSIDE the background web worker's scheduler thread -- a 4,000-season
    Monte Carlo in pure Python, its allocations left in the worker -- whenever the
    PC had not delivered first. A child's memory dies with it. Raises on failure,
    so the scheduler records the run as an error."""
    import pickle
    # The child keeps the real stdout for the pickle alone: fd 1 and sys.stdout
    # point at stderr before the job runs, so a stray print in a job (or in
    # anything it imports) cannot corrupt the result (Fable's review r2).
    import subprocess
    import sys
    mark = None
    try:                                  # on the PC the child is heavy work: Vigil AI stands aside (pc_activity)
        import pc_activity
        if pc_activity.enabled():
            mark = pc_activity.busy("child", f"{module}.{func}")
            mark.__enter__()
    except Exception as e:
        errlog.note("ACT-child", e)
        mark = None
    try:
        out = subprocess.run(
            [sys.executable, "-c", "import os\ntry:\n    os.nice(10)\nexcept (AttributeError, OSError):\n    pass\n"
             "import sys, pickle, importlib\n_out = os.fdopen(os.dup(1), 'wb')\nos.dup2(2, 1)\nsys.stdout = sys.stderr\n"
             "a, kw = pickle.loads(sys.stdin.buffer.read())\n"
             f"_out.write(pickle.dumps(getattr(importlib.import_module({module!r}), {func!r})(*a, **kw)))\n_out.flush()"],
            input=pickle.dumps((args, kwargs)), cwd=os.path.dirname(os.path.abspath(__file__)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    finally:
        if mark is not None:
            mark.__exit__(None, None, None)
    if out.returncode != 0 or not out.stdout:
        raise RuntimeError(f"{module}.{func}: child rc={out.returncode}: "
                           + (out.stderr or b"").decode(errors="replace")[-300:])
    return pickle.loads(out.stdout)


# ---- Nightly scheduler -----------------------------------------------------
# Each registered job: key -> {"run": callable(), "cadence": "daily"|"age",
#                              "max_age": seconds, "running": bool}
_jobs = {}
_sched_started = False

# Cross-worker plumbing. The scheduler runs in exactly ONE worker (the
# background owner), but the rerun button and the status poll land on whichever
# worker gunicorn picks. Held in memory, that meant a rerun click no-opped
# 2-in-workers of the time and a running sim was invisible to most polls. A
# request FILE any worker can write and the owner picks up, plus a run-state
# FILE the owner writes and any worker can read, close both. /tmp deliberately:
# shared by the workers, wiped with the instance, immune to the data disk.
_RUN_DIR = os.environ.get("VIGIL_RUN_DIR") or "/tmp"
_RERUN_REQ = os.path.join(_RUN_DIR, "vigil-deep-rerun.json")
_RUN_STATE = os.path.join(_RUN_DIR, "vigil-deep-runstate.json")
# A run-state stuck on "running" longer than this is a dead worker's leftover,
# not a live sim (the longest real run is well under an hour).
_RUN_STATE_MAX = 3 * 3600

# A job may hand its work to the owner's PC instead of running here: it
# returns DEFERRED and the run-state records phase "deferred" -- distinct from
# "empty" (ran, declined to publish) and "error", because the page has to say
# "your PC is on it" rather than "kept the previous board (partial rosters)".
DEFERRED = object()

# The PC request marker: {key: epoch} on the deep store (the data disk, so a
# restart -- which is exactly what a server-side deep run just caused -- does
# not lose the request). The PC reads it through /api/art/have?kind=deep and
# treats a request newer than the server's copy as "due now"; the upload that
# answers it makes the artifact newer than the request, which is what
# satisfies it. Not a .pkl, so artifacts.ages() never lists it.
_PC_REQ = os.path.join(CACHE_DIR, "pc-requests.json")


def request_pc(key):
    """Ask the PC for a fresh run of `key`. Re-stamping a request that is
    already pending is a no-op, so a scheduler pass every half hour never
    pushes the deadline back."""
    d = _json_read(_PC_REQ)
    if pc_pending(key) is None:
        os.makedirs(CACHE_DIR, exist_ok=True)
        d[str(key)] = time.time()
        _json_write(_PC_REQ, d)
    return d.get(str(key))


def pc_requests():
    """{key: requested_epoch} -- the raw marker, for the PC's inventory call."""
    return _json_read(_PC_REQ)


def pc_pending(key, max_age=None):
    """Epoch of an unanswered request for `key`, else None. A request is
    answered once the artifact is newer than it; with `max_age` set, a request
    older than that is treated as abandoned (the PC never delivered) so the
    caller can run the job itself."""
    ts = _json_read(_PC_REQ).get(str(key))
    if not ts:
        return None
    a = age(key)
    if a is not None and (time.time() - a) >= ts:
        return None                         # the artifact answered it
    if max_age is not None and time.time() - ts > max_age:
        return None                         # abandoned
    return ts


def _json_read(path):
    try:
        import json
        with open(path, encoding="utf-8") as fh:
            return json.load(fh) or {}
    except Exception:
        return {}


def _json_write(path, data):
    try:
        import json
        import tempfile
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".",
                                   suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    except Exception as _e:
        errlog.note("DC-json_write", _e)


def request_rerun(key):
    """Queue a forced rerun for the scheduler-owning worker to pick up (within
    seconds while it idles; after the startup grace on a fresh boot). Any worker
    may call this -- that is the point."""
    d = _json_read(_RERUN_REQ)
    d[str(key)] = time.time()
    _json_write(_RERUN_REQ, d)
    return True


# Serializes read-modify-write on the run-state file. Only threads of the
# scheduler-owning worker write it (jobs run nowhere else), so an in-process
# lock is sufficient -- without it two jobs finishing close together lose one
# another's outcome (caught by the unit test: a job stuck on "running" forever).
_state_lock = threading.Lock()


def _note_run(key, **kw):
    with _state_lock:
        d = _json_read(_RUN_STATE)
        st = d.get(str(key)) or {}
        st.update(kw)
        d[str(key)] = st
        _json_write(_RUN_STATE, d)


def run_state(key):
    """The last recorded run outcome for this key, from ANY worker:
    {"phase": "running"|"done"|"empty"|"error"|"deferred", "started", "ended",
    "err"}."""
    return _json_read(_RUN_STATE).get(str(key)) or {}


def running_anywhere(key):
    """True while a worker somewhere is running this job. Falls back to the
    run-state file so the answer doesn't depend on which worker you asked, and
    ignores a 'running' record old enough to be a dead worker's leftover."""
    job = _jobs.get(key)
    if job and job.get("running"):
        return True
    st = run_state(key)
    return (st.get("phase") == "running"
            and time.time() - (st.get("started") or 0) < _RUN_STATE_MAX)


def register(key, run, max_age=DAY, cadence="daily"):
    """Register a schedulable job. cadence="daily" reruns once per day just after
    local midnight; cadence="age" reruns when older than max_age seconds."""
    _jobs[key] = {"run": run, "max_age": max_age, "cadence": cadence, "running": False}


def _job_stale(key, job):
    if job.get("cadence") == "daily":
        return is_stale_daily(key)
    return is_stale(key, job["max_age"])


def run_job(key, force=False):
    """Run one registered job in a background thread if it's stale (or forced).
    Returns True if a run was started."""
    job = _jobs.get(key)
    if not job or job["running"]:
        return False
    if not enabled() and not force:
        return False
    if not force and not _job_stale(key, job):
        return False

    # Flagged BEFORE the thread starts, not inside it: set from the thread, a
    # second run_job (or a wait_for) arriving in the gap saw running=False --
    # one path double-starts the sim, the other returns before it began.
    job["running"] = True
    _note_run(key, phase="running", started=time.time(), ended=None, err=None)
    # A starting run satisfies every queued rerun request for this key: two
    # clicks that landed on different workers both wanted ONE fresh run, not a
    # run and then an identical encore.
    reqs = _json_read(_RERUN_REQ)
    if str(key) in reqs:
        reqs.pop(str(key), None)
        _json_write(_RERUN_REQ, reqs)

    def _worker():
        try:
            payload = job["run"]()
            if payload is DEFERRED:
                # Handed to the PC: nothing saved, the request marker carries
                # the work, and the calendar says why it has not moved yet.
                _note_run(key, phase="deferred", ended=time.time())
            elif payload is not None:
                save(key, payload)
                _note_run(key, phase="done", ended=time.time())
            else:
                # The job declined to publish -- out-of-season leagues do this
                # by design, and the MLB run does it when roster hydration came
                # back partial. Either way the calendar not moving now has a
                # recorded reason instead of a silence.
                _note_run(key, phase="empty", ended=time.time())
        except Exception as e:
            # The old bare `pass` is how a nightly that failed every attempt
            # was indistinguishable from one that never started.
            _note_run(key, phase="error", ended=time.time(),
                      err=f"{type(e).__name__}: {e}"[:300])
            errlog.note(f"DEEP-{key}", e)
        finally:
            job["running"] = False
    threading.Thread(target=_worker, daemon=True).start()
    return True


def run_sync(key):
    """Run a registered job inline (for cheap sims) and persist it. Returns
    (payload, generated_at)."""
    job = _jobs.get(key)
    if not job:
        return None, None
    payload = job["run"]()
    ts = save(key, payload) if payload is not None else None
    return payload, ts


def status(key):
    job = _jobs.get(key) or {}
    a = age(key)
    cadence = job.get("cadence", "daily")
    return {"age_sec": a, "running": running_anywhere(key),
            "max_age": job.get("max_age", DAY), "cadence": cadence,
            # How the last attempt ended, so "the calendar hasn't moved" has a
            # visible reason: done / empty (declined to publish) / error+why.
            "last": run_state(key),
            # True once the cache predates today's midnight -> the scheduler will
            # rerun it on its next pass; the UI uses this to know a refresh is due.
            "stale": (is_stale_daily(key) if cadence == "daily"
                      else is_stale(key, job.get("max_age", DAY)))}


def enabled():
    """Heavy sims can be switched off entirely without a code change -- the kill
    switch you want when an instance is thrashing and you need it serving."""
    return (os.environ.get("VIGIL_SIMS", "on") or "on").lower() not in (
        "0", "off", "false", "no")


# Seconds of quiet after boot before ANY heavy job starts. A fresh instance has an
# empty cache, so every registered job is stale at once; starting them while the
# platform is still deciding whether the app is healthy is how a deploy ends up in
# a restart loop.
STARTUP_GRACE = int(os.environ.get("VIGIL_SIM_STARTUP_GRACE") or 300)


def wait_for(key, timeout=None):
    """Block until a running job finishes. Returns True if it is idle."""
    job = _jobs.get(key)
    if not job:
        return True
    start = time.time()
    while job.get("running"):
        if timeout and (time.time() - start) > timeout:
            return False
        time.sleep(5)
    return True


def start_scheduler(check_every=1800):
    """Background loop: after a startup grace period, and every `check_every`
    seconds (default 30 min, so the nightly rerun fires within half an hour of
    local midnight), run any stale registered job -- ONE AT A TIME.

    Sequential is the whole point. run_job() only SPAWNS a thread, so the old
    30-second "stagger" waited for a job to start, not to finish: on a fresh
    instance every job is stale, and within a few minutes ten 4,000-iteration
    sims were running at once, each forking its own process pool. That is
    survivable on a workstation and fatal on a small container -- the health
    check times out, the platform restarts the instance, the cache is empty
    again, and it repeats forever. Waiting for each job keeps peak load to one
    sim no matter how many are registered."""
    global _sched_started
    if _sched_started:
        return
    _sched_started = True

    def _drain_requests():
        """Run every queued manual rerun, forced, one at a time."""
        reqs = _json_read(_RERUN_REQ)
        if not reqs:
            return
        _json_write(_RERUN_REQ, {})
        for key in reqs:
            if key in _jobs and run_job(key, force=True):
                wait_for(key)

    def _loop():
        time.sleep(STARTUP_GRACE)              # let the app get healthy first
        while True:
            _drain_requests()                  # a human asked; queue-jump
            for key in list(_jobs):
                if not enabled():
                    break
                if run_job(key):
                    wait_for(key)              # finish this one before the next
                time.sleep(2)
            # Sleep in short slices so a rerun clicked from ANY worker starts
            # within seconds, not at the next half-hour boundary.
            deadline = time.time() + check_every
            while time.time() < deadline:
                if _json_read(_RERUN_REQ):
                    break
                time.sleep(10)
    threading.Thread(target=_loop, daemon=True).start()
