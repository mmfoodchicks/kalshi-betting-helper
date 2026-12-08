"""Vigil AI: the question queue between the site and the PC (AI-C/AI-E of research/reports/vigil_ai_plan.md, 2026-12-08).

Render cannot reach the model on the owner's PC, so the site QUEUES a question and the PC's `--ai` lane claims it,
answers it with the local model and posts the result back -- the evaluator lane's pattern. One small JSON file (beside
the ledger database, as the budget's file is -- on Render's disk with it, gitignored -- under a file lock, written
atomically) holds every job; Render runs several gunicorn workers and each request may land in a different one. A look
that changes nothing never rewrites the file.

A question's life (guards tests/guards_auto_ai.py AI8 / AI11):
  - queued: it waits while the PC is heard from (its lane reports every few seconds, `set_status`), however long
    Vigil's own simulations hold the PC -- the owner: never "sacrifice Vigil's existing analytical jobs to answer a
    chatbot request" -- up to MAX_WAIT_S in all; a PC silent PC_SILENT_S is off, and the question expires saying so.
  - running: the PC claimed it under a lease. While it waits for memory to free up ("waiting_resources") each report
    renews the lease by PROGRESS_LEASE_S; once it answers, the lease is the MODEL'S OWN time limit (timeout_s, from the
    PC's approved list) plus LEASE_MARGIN_S, never renewed. A lapsed lease fails the job; it is never answered twice.
  - a Vigil job that starts while it answers sends it BACK to the queue (`requeue`, "paused"), at most MAX_REQUEUES.
  - a result is accepted only for the job and lease it was claimed under, once, within its size cap. Cancel works
    until the result lands. Finished jobs are kept KEEP_S for the page, then dropped.
The page polls a job until `poll_until` (the latest moment the server could still be waiting on it).
"""
import json
import os
import time
import uuid

MAX_QUEUED = 5
PC_SILENT_S = 600          # a PC unheard this long is off: a question waiting on it expires
MAX_WAIT_S = 3 * 3600      # the longest a question waits for the PC (simulations, memory) before it expires, said so
PROGRESS_LEASE_S = 120     # a claimed question not yet answering is held while the PC reports at least this often
LEASE_MARGIN_S = 180       # past the model's own time limit: a tool read, the post, and slack
DEFAULT_TIMEOUT_S = 300
MAX_REQUEUES = 6
KEEP_S = 6 * 3600          # finished jobs stay readable this long
MAX_QUESTION = 2000
MAX_RESULT_BYTES = 200_000
MAX_STATUS_BYTES = 24_000
STATUS_WRITE_S = 60        # the PC's status is rewritten when it changes, else at most this often (it asks every 5 s)
TERMINAL = ("done", "failed", "expired", "cancelled")


def _base():
    base = os.environ.get("VIGIL_AI_QUEUE_DIR")
    if not base:
        import store
        base = os.path.dirname(os.path.abspath(store.DB_PATH))
    os.makedirs(base, exist_ok=True)
    return base


def _path():
    return os.path.join(_base(), "ai_jobs.json")


def _status_path():
    return os.path.join(_base(), "ai_status.json")


class _Locked:
    """A JSON file under an exclusive lock (flock on Linux, where Render runs; msvcrt on Windows)."""

    def __init__(self, path=None):
        self.path = path or _path()

    def __enter__(self):
        self.fh = open(self.path + ".lock", "a+")
        self._win = None
        try:
            import fcntl
            fcntl.flock(self.fh, fcntl.LOCK_EX)
        except ImportError:                  # Windows: the PC never runs the server, but a dev run might
            import msvcrt
            self.fh.seek(0)
            msvcrt.locking(self.fh.fileno(), msvcrt.LK_LOCK, 1)
            self._win = msvcrt
        try:
            with open(self.path) as fh:
                self.jobs = json.load(fh)
            if not isinstance(self.jobs, dict):
                self.jobs = {}
        except (OSError, ValueError):
            self.jobs = {}
        return self

    def save(self):
        tmp = self.path + f".tmp{os.getpid()}"
        with open(tmp, "w") as fh:
            json.dump(self.jobs, fh)
        os.replace(tmp, self.path)

    def __exit__(self, *exc):
        if self._win is not None:            # msvcrt wants the region unlocked explicitly
            try:
                self.fh.seek(0)
                self._win.locking(self.fh.fileno(), self._win.LK_UNLCK, 1)
            except OSError:
                pass                         # closing below releases it anyway
        self.fh.close()                      # closing releases flock's lock
        return False


# ---- the PC's status (its lane's heartbeat) ----------------------------------------------------------------------
def _clean_status(st):
    if not isinstance(st, dict):
        return None
    try:
        if len(json.dumps(st, default=str)) > MAX_STATUS_BYTES:
            return None
    except (TypeError, ValueError):
        return None
    return st


def set_status(status, now=None):
    """The PC's lane reports its state (idle / answering / simulations / waiting_resources / checking / benchmarking),
    its models and resources. Written when it changes, or every STATUS_WRITE_S; `heard` is kept either way within that
    granularity. Returns True when stored."""
    now = time.time() if now is None else now
    st = _clean_status(status)
    if st is None:
        return False
    with _Locked(_status_path()) as L:
        cur = L.jobs
        old = cur.get("status") or {}
        same = (old.get("state"), old.get("detail"), old.get("models")) == (st.get("state"), st.get("detail"),
                                                                            st.get("models"))
        if same and now - float(cur.get("written") or 0) < STATUS_WRITE_S:
            return True
        L.jobs = {"status": st, "heard": now, "written": now}
        L.save()
    return True


def get_status(now=None):
    """{status, heard, heard_s, fresh}: the PC's last report and how old it is (fresh = heard within PC_SILENT_S /
    a few polls: the page reads `heard_s`)."""
    now = time.time() if now is None else now
    try:
        with open(_status_path()) as fh:
            cur = json.load(fh)
    except (OSError, ValueError):
        cur = {}
    heard = cur.get("heard")
    heard_s = round(now - float(heard)) if isinstance(heard, (int, float)) else None
    return {"status": cur.get("status") if isinstance(cur.get("status"), dict) else None, "heard": heard,
            "heard_s": heard_s, "fresh": heard_s is not None and heard_s <= STATUS_WRITE_S + 90}


def model_entry(name, now=None):
    """The PC's last reported row for `name` ({eligible, timeout_s, ...}) or None."""
    st = get_status(now).get("status") or {}
    for m in st.get("models") or []:
        if isinstance(m, dict) and m.get("name") == name:
            return m
    return None


# ---- the queue ---------------------------------------------------------------------------------------------------
def _sweep(jobs, now, heard=None):
    """Expire, fail and drop (in place). True when anything changed."""
    changed = False
    for jid in list(jobs):
        j = jobs[jid]
        st = j["status"]
        if st == "queued":
            since = max(j["created"], float(j.get("requeued_at") or 0))
            silent = heard is None or now - heard > PC_SILENT_S
            if now - j["created"] > MAX_WAIT_S:
                j.update(status="expired", finished=now, error=f"it waited {MAX_WAIT_S // 3600} hours for the PC "
                         "(Vigil's own simulations and memory come first) and was not answered")
                changed = True
            elif silent and now - since > PC_SILENT_S:
                j.update(status="expired", finished=now, error="the PC did not pick this up (it is off or not "
                                                               "running Vigil)")
                changed = True
        elif st == "running" and now > float(j.get("lease_until") or 0):
            j.update(status="failed", finished=now, error=(
                "the PC stopped reporting while it waited for memory" if j.get("phase") == "waiting_resources"
                else "the PC did not answer in time"))
            changed = True
        elif st in TERMINAL and now - j.get("finished", now) > KEEP_S:
            del jobs[jid]
            changed = True
    return changed


def _heard(now):
    return get_status(now).get("heard")


def ask(question, context=None, model=None, timeout_s=None, now=None):
    """(job id, None) or (None, why). The question and the page context are stored as data; `model` is the owner's
    pick (None: the PC's default) with its time limit as the PC reported it."""
    now = time.time() if now is None else now
    q = str(question or "").strip()
    if not q:
        return None, "ask a question"
    if len(q) > MAX_QUESTION:
        return None, f"a question is at most {MAX_QUESTION:,} characters"
    ctx = context if isinstance(context, dict) else {}
    if len(json.dumps(ctx)) > 4000:
        ctx = {}
    try:
        t = int(timeout_s) if timeout_s is not None else DEFAULT_TIMEOUT_S
    except (TypeError, ValueError):
        t = DEFAULT_TIMEOUT_S
    t = min(max(t, 60), 3600)
    heard = _heard(now)
    with _Locked() as L:
        _sweep(L.jobs, now, heard)
        if sum(j["status"] == "queued" for j in L.jobs.values()) >= MAX_QUEUED:
            return None, f"{MAX_QUEUED} questions are already waiting"
        jid = uuid.uuid4().hex[:16]
        L.jobs[jid] = {"id": jid, "question": q, "context": ctx, "model": model, "timeout_s": t,
                       "status": "queued", "created": now}
        L.save()
    return jid, None


def claim(worker, now=None):
    """The oldest waiting question for the PC, leased to it: {"id", "lease", "question", "context", "model",
    "timeout_s"} or None. Nothing while another is running (one at a time: the GPU is shared)."""
    now = time.time() if now is None else now
    heard = _heard(now)
    with _Locked() as L:
        swept = _sweep(L.jobs, now, heard)
        # a lane that restarted (an update stops it mid-answer) asks under a new name: the question its old self held
        # goes back to the queue at once, instead of blocking every claim until its lease lapses (up to an hour)
        w = str(worker)[:40]                  # as stored below: a long name compared whole would requeue its own
        for j in L.jobs.values():
            if (j["status"] == "running" and w.startswith("lane-")
                    and str(j.get("worker") or "").startswith("lane-") and j.get("worker") != w):
                n = int(j.get("requeues") or 0) + 1
                if n > MAX_REQUEUES:              # two lanes taking it from each other would bounce it forever
                    j.update(status="failed", finished=now, error=f"the PC's AI lane restarted more than {MAX_REQUEUES} times "
                             "while answering this; ask again")
                else:
                    j.update(status="queued", requeues=n, requeued_at=now, note="the PC's AI lane restarted; asked "
                             "again", lease=None, lease_until=None, phase=None, detail=None, answering_at=None)
                swept = True
        waiting = sorted((j for j in L.jobs.values() if j["status"] == "queued"), key=lambda j: j["created"])
        if not waiting or any(j["status"] == "running" for j in L.jobs.values()):
            if swept:
                L.save()
            return None
        j = waiting[0]
        j.update(status="running", claimed_at=now, worker=str(worker)[:40], lease=uuid.uuid4().hex,
                 lease_until=now + PROGRESS_LEASE_S, phase="starting", detail=None, answering_at=None)
        L.save()
        return {"id": j["id"], "lease": j["lease"], "question": j["question"], "context": j["context"],
                "model": j.get("model"), "timeout_s": j.get("timeout_s") or DEFAULT_TIMEOUT_S}


def _held(L, jid, lease):
    j = L.jobs.get(str(jid))
    return j if j and j["status"] == "running" and j.get("lease") == lease else None


def progress(jid, lease, phase, detail=None, now=None):
    """The PC on a claimed question: (True, None) or (False, why) -- False means stop (cancelled, expired, lapsed).
    "waiting_resources" renews the lease by PROGRESS_LEASE_S (within MAX_WAIT_S of the ask); "answering" starts the
    model's own clock once: lease = then + timeout_s + LEASE_MARGIN_S, never renewed after."""
    now = time.time() if now is None else now
    if phase not in ("waiting_resources", "answering"):
        return False, "unknown phase"
    with _Locked() as L:
        swept = _sweep(L.jobs, now, now)
        j = _held(L, jid, lease)
        if not j:
            if swept:
                L.save()
            return False, "no running job holds that lease (cancelled, expired or already answered)"
        d = str(detail or "")[:300] or None
        if phase == "waiting_resources":
            if now - j["created"] > MAX_WAIT_S:
                j.update(status="failed", finished=now, error=f"memory on the PC did not free up within "
                                                              f"{MAX_WAIT_S // 3600} hours")
                L.save()
                return False, j["error"]
            j.update(phase=phase, detail=d, lease_until=now + PROGRESS_LEASE_S)
        else:
            if j.get("answering_at") is None:
                j.update(answering_at=now, lease_until=now + int(j.get("timeout_s") or DEFAULT_TIMEOUT_S)
                         + LEASE_MARGIN_S)
            j.update(phase=phase, detail=d)
        L.save()
    return True, None


def requeue(jid, lease, why, now=None):
    """A Vigil job took the PC mid-answer: the question goes back to the queue (oldest first, so it is next), saying
    why. After MAX_REQUEUES it fails instead of bouncing forever. (True, None) or (False, why)."""
    now = time.time() if now is None else now
    with _Locked() as L:
        j = _held(L, jid, lease)
        if not j:
            return False, "no running job holds that lease"
        n = int(j.get("requeues") or 0) + 1
        if n > MAX_REQUEUES:
            j.update(status="failed", finished=now, error=f"paused {MAX_REQUEUES} times for Vigil's simulations; "
                                                          "ask again when the PC is quieter")
        else:
            j.update(status="queued", requeues=n, requeued_at=now, note=str(why or "")[:200], lease=None,
                     lease_until=None, phase=None, detail=None, answering_at=None)
        L.save()
    return True, None


def finish(jid, lease, result, now=None):
    """Store the PC's answer: (True, None) or (False, why). Only the running job's own lease, once, within the cap."""
    now = time.time() if now is None else now
    if not isinstance(result, dict):
        return False, "the result must be an object"
    if len(json.dumps(result, default=str)) > MAX_RESULT_BYTES:
        return False, "the result is over its size cap"
    with _Locked() as L:
        swept = _sweep(L.jobs, now, now)
        j = _held(L, jid, lease)
        if not j:
            if swept:
                L.save()
            return False, "no running job holds that lease (cancelled, expired or already answered)"
        j.update(status="failed" if result.get("error") else "done", finished=now, result=result)
        L.save()
    return True, None


def cancel(jid, now=None):
    now = time.time() if now is None else now
    with _Locked() as L:
        j = L.jobs.get(str(jid))
        if not j or j["status"] not in ("queued", "running"):
            return False
        j.update(status="cancelled", finished=now)
        L.save()
    return True


def _poll_until(j):
    return round(j["created"] + MAX_WAIT_S + int(j.get("timeout_s") or DEFAULT_TIMEOUT_S) + LEASE_MARGIN_S)


def get(jid, now=None):
    """The job as the page shows it (never the lease or the worker), with `poll_until`, or None."""
    now = time.time() if now is None else now
    heard = _heard(now)
    with _Locked() as L:
        if _sweep(L.jobs, now, heard):
            L.save()
        j = L.jobs.get(str(jid))
        if not j:
            return None
        out = {k: v for k, v in j.items() if k not in ("lease", "worker")}
        out["poll_until"] = _poll_until(j)
        return out


def counts(now=None):
    """{"queued": n, "running": n} for the status indicator."""
    now = time.time() if now is None else now
    try:
        with open(_path()) as fh:
            jobs = json.load(fh)
    except (OSError, ValueError):
        jobs = {}
    jobs = jobs if isinstance(jobs, dict) else {}
    return {"queued": sum(j.get("status") == "queued" for j in jobs.values()),
            "running": sum(j.get("status") == "running" for j in jobs.values())}
