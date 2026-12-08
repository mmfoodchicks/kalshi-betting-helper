"""Vigil AI: the question queue between the site and the PC (AI-C of research/reports/vigil_ai_plan.md, 2026-12-08).

Render cannot reach the model on the owner's PC, so the site QUEUES a question and the PC's `--ai` lane claims it,
answers it with the local model and posts the result back -- the evaluator lane's pattern. One small JSON file
(beside the ledger database, as the budget's file is -- on Render's disk with it, gitignored -- under a file lock,
written atomically) holds every job; Render runs several gunicorn workers and each request may land in a different
one. The PC asks every five seconds, so a look that changes nothing never rewrites the file.

Rules held by guards (tests/guards_auto_ai.py AI8):
  - At most MAX_QUEUED questions waiting and ONE answered at a time; a question waits QUEUE_TTL_S at most (the PC
    off reads "offline", never a silent paid fallback).
  - A claim is a lease: a job the PC claimed and did not finish within LEASE_S is FAILED, never answered twice.
  - A result is accepted only for the job and lease it was claimed under, once, and only within its size cap.
  - Cancel works until the result lands. Finished jobs are kept KEEP_S for the page, then dropped.
"""
import json
import os
import time
import uuid

MAX_QUEUED = 5
QUEUE_TTL_S = 600          # a question nobody claimed in ten minutes: the PC is off or busy -- say so
LEASE_S = 600              # the answer's own deadline (ai_provider.DEADLINE_S, 300 s) plus a tool read and the
                           # post, with room: a lease no longer than the answer failed every slow one (an Opus review)
KEEP_S = 6 * 3600          # finished jobs stay readable this long
MAX_QUESTION = 2000
MAX_RESULT_BYTES = 200_000


def _path():
    base = os.environ.get("VIGIL_AI_QUEUE_DIR")
    if not base:
        import store
        base = os.path.dirname(os.path.abspath(store.DB_PATH))
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "ai_jobs.json")


class _Locked:
    """The jobs file under an exclusive lock (flock on Linux, where Render runs; msvcrt on Windows)."""

    def __enter__(self):
        self.fh = open(_path() + ".lock", "a+")
        try:
            import fcntl
            fcntl.flock(self.fh, fcntl.LOCK_EX)
        except ImportError:                  # Windows: the PC never runs the server, but a dev run might
            import msvcrt
            self.fh.seek(0)
            msvcrt.locking(self.fh.fileno(), msvcrt.LK_LOCK, 1)
            self._win = msvcrt
        try:
            with open(_path()) as fh:
                self.jobs = json.load(fh)
            if not isinstance(self.jobs, dict):
                self.jobs = {}
        except (OSError, ValueError):
            self.jobs = {}
        return self

    def save(self):
        tmp = _path() + f".tmp{os.getpid()}"
        with open(tmp, "w") as fh:
            json.dump(self.jobs, fh)
        os.replace(tmp, _path())

    def __exit__(self, *exc):
        win = getattr(self, "_win", None)
        if win is not None:                  # msvcrt wants the region unlocked explicitly
            try:
                self.fh.seek(0)
                win.locking(self.fh.fileno(), win.LK_UNLCK, 1)
            except OSError:
                pass                         # closing below releases it anyway
        self.fh.close()                      # closing releases flock's lock
        return False


def _sweep(jobs, now):
    """Expire stale questions, fail lapsed leases, drop old finished jobs (in place). True when anything changed."""
    changed = False
    for jid in list(jobs):
        j = jobs[jid]
        if j["status"] == "queued" and now - j["created"] > QUEUE_TTL_S:
            j.update(status="expired", finished=now,
                     error="the PC did not pick this up (it may be off, or building a board, which comes first)")
            changed = True
        elif j["status"] == "running" and now - j["claimed_at"] > LEASE_S:
            j.update(status="failed", finished=now, error="the PC did not answer in time")
            changed = True
        elif j["status"] in ("done", "failed", "expired", "cancelled") and now - j.get("finished", now) > KEEP_S:
            del jobs[jid]
            changed = True
    return changed


def ask(question, context=None, now=None):
    """(job id, None) or (None, why). The question and the page context are stored as data."""
    now = time.time() if now is None else now
    q = str(question or "").strip()
    if not q:
        return None, "ask a question"
    if len(q) > MAX_QUESTION:
        return None, f"a question is at most {MAX_QUESTION:,} characters"
    ctx = context if isinstance(context, dict) else {}
    if len(json.dumps(ctx)) > 4000:
        ctx = {}
    with _Locked() as L:
        _sweep(L.jobs, now)
        if sum(j["status"] == "queued" for j in L.jobs.values()) >= MAX_QUEUED:
            return None, f"{MAX_QUEUED} questions are already waiting"
        jid = uuid.uuid4().hex[:16]
        L.jobs[jid] = {"id": jid, "question": q, "context": ctx, "status": "queued", "created": now}
        L.save()
    return jid, None


def claim(worker, now=None):
    """The oldest waiting question for the PC, leased to it: {"id", "lease", "question", "context"} or None. Nothing
    while another is running (one at a time: the GPU is shared)."""
    now = time.time() if now is None else now
    with _Locked() as L:
        swept = _sweep(L.jobs, now)
        waiting = sorted((j for j in L.jobs.values() if j["status"] == "queued"), key=lambda j: j["created"])
        if not waiting or any(j["status"] == "running" for j in L.jobs.values()):
            if swept:
                L.save()
            return None
        j = waiting[0]
        j.update(status="running", claimed_at=now, worker=str(worker)[:40], lease=uuid.uuid4().hex)
        L.save()
        return {"id": j["id"], "lease": j["lease"], "question": j["question"], "context": j["context"]}


def finish(jid, lease, result, now=None):
    """Store the PC's answer: (True, None) or (False, why). Only the running job's own lease, once, within the cap."""
    now = time.time() if now is None else now
    if not isinstance(result, dict):
        return False, "the result must be an object"
    if len(json.dumps(result, default=str)) > MAX_RESULT_BYTES:
        return False, "the result is over its size cap"
    with _Locked() as L:
        swept = _sweep(L.jobs, now)
        j = L.jobs.get(str(jid))
        if not j or j["status"] != "running" or j.get("lease") != lease:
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


def get(jid, now=None):
    """The job as the page shows it (never the lease), or None."""
    now = time.time() if now is None else now
    with _Locked() as L:
        if _sweep(L.jobs, now):
            L.save()
        j = L.jobs.get(str(jid))
        return {k: v for k, v in j.items() if k not in ("lease", "worker")} if j else None
