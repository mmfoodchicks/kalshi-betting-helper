"""Remote Arena control: the owner authorizes, pauses, resumes and cancels arena runs from the site; the PC runs them
(2026-12-09). The owner, at work: "implement remote Arena job initiation through the existing worker infrastructure so
I don't need to physically be at my computer ... authorize doctor, smoke, individual benchmarks, or entire Arena stages
remotely through Vigil", with owner-only authorization, live progress, checkpoint recovery after a restart, Vigil's own
jobs first, no model downloaded or deleted, no remote shell, results through the existing reporting.

Two halves in one module:
  - the SITE: one small locked JSON file beside the ledger (ai_queue's lock and atomic write), the owner's commands
    (app.py refuses the automation token on them) and the PC's door (the token only);
  - the PC's LANE (`pc_worker.py --arena-lane`, run by pc_loop): it claims a job through the token door and runs it with
    ai_arena.main -- the command line's own code, executor and resource coordination. A job is a committed suite's
    NAME, a command from COMMANDS, a stage of that suite or a run id of the PC's own shape; `argv` turns those into
    ai_arena.main's argument list and nothing else. No shell, no path, no model name and no option ever comes from the
    site.

A job's life (`state`):
  authorized   the owner authorized it; it waits for the PC (START_WINDOW_S, then "expired")
  running      the PC claimed it under a lease, renewed by a beat every BEAT_S; each beat carries progress back and the
               owner's control (run / pause / cancel) forward
  paused       stopped between attempts at the owner's request; "resume" authorizes the same run again
  finished     every attempt settled (a doctor: its checks passed)
  doctor_failed / refused / stopped / ollama_down / no_room / failed
               ended without finishing, saying why; "resume" carries on the run where there is one
  cancelled    the owner cancelled it (an attempt in flight is cancelled at once and recorded interrupted)
  expired      the PC never picked it up inside START_WINDOW_S
  stalled      the PC went silent mid-run for longer than RECOVER_S: it waits for the owner, never resumes on its own
A PC that restarts (a code update, a reboot, a closed window) leaves its job "running" under a lease nobody renews. Its
next lane takes the job back -- at once when no arena run is alive on the PC (pc_activity's markers are OS locks that die
with their process), else when the lease lapses -- and RESUMES the same run: settled attempts are skipped, the attempt
that was in flight runs again. Guards: tests/guards_auto_ai_arena_remote.py (AX1-AX9).
"""
import json
import os
import re
import threading
import time
import uuid

import ai_arena

COMMANDS = ("doctor", "smoke", "run", "resume")
START_WINDOW_S = 2 * 3600      # an authorized job the PC has not picked up by then expires (the PC is off)
LEASE_S = 20 * 60              # a running job's lease; renewed by every beat. Longer than a Render deploy swap (1-9 min
#                                measured 2026-09-05), so a site that is away for a deploy never costs the PC its job
BEAT_S = 10                    # the lane reports progress, and reads the owner's control, this often
RECOVER_S = 6 * 3600           # a job silent this long is "stalled": the owner resumes it, the PC never does on its own
LANE_SILENT_S = 120            # a lane unheard this long is shown as not running
KEEP_JOBS = 20                 # ended jobs kept for the page (the runs themselves live in ai_arena's store)
LOG_KEEP = 200                 # log lines kept per job
LINE_MAX = 600                 # a doctor line names a model, its memory, context and sampling: 300 cut most of them
ACTIVE = ("authorized", "running", "paused", "stalled")
RESUMABLE = ("paused", "stalled", "stopped", "ollama_down", "no_room", "failed", "doctor_failed", "refused")
_SUITE_NAME = re.compile(r"^[A-Za-z0-9_]{1,60}$")


# ---- the site's store ------------------------------------------------------------------------------------------------
def _path(base=None):
    import ai_queue
    return os.path.join(base or ai_queue._base(), "ai_arena_remote.json")


def _open(base=None):
    import ai_queue
    return ai_queue._Locked(_path(base))


def _state(L):
    st = L.jobs
    st.setdefault("jobs", {})
    st.setdefault("lane", {})
    return st


def _note(job, now, event):
    job.setdefault("history", []).append([round(now, 1), event])
    del job["history"][:-40]


def suites():
    """The committed suites the owner may run: each one's stages, how many attempts each plans and its worst case."""
    out = []
    try:
        names = sorted(f[:-5] for f in os.listdir(ai_arena.SUITE_DIR) if f.endswith(".json"))
    except OSError:
        names = []
    for n in names:
        if not _SUITE_NAME.match(n) or not ai_arena.approved_suite(n):
            continue
        try:
            s, _sha = ai_arena.load_suite(n)
        except ai_arena.SuiteError:
            continue
        stages = {}
        for st, spec in s["stages"].items():
            at = ai_arena.plan(s, st)
            stages[st] = {"attempts": len(at), "requires": spec.get("requires"),
                          "worst_case_s": round(ai_arena.worst_case_s(s, at))}
        out.append({"name": n, "suite": s.get("suite"), "models": list(s["models"]), "stages": stages,
                    "cap_s": s.get("cap_s", ai_arena.CAP_S)})
    return out


def validate(d):
    """({suite, cmd, stage, run}, None) or (None, why). Every field is checked against a fixed list or a fixed shape;
    anything else in the request is ignored."""
    if not isinstance(d, dict):
        return None, "send {suite, cmd, stage, run}"
    name, cmd = str(d.get("suite") or ""), str(d.get("cmd") or "")
    if not _SUITE_NAME.match(name) or not ai_arena.approved_suite(name):
        return None, "not one of the committed suites"
    if cmd not in COMMANDS:
        return None, "the command must be one of: " + ", ".join(COMMANDS)
    try:
        s, _sha = ai_arena.load_suite(name)
    except ai_arena.SuiteError as e:
        return None, f"the suite does not load: {e}"
    spec = {"suite": name, "cmd": cmd, "stage": None, "run": None}
    if cmd == "run":
        st = str(d.get("stage") or "")
        if st not in s["stages"]:
            return None, f"no stage {st!r} in {name} (stages: {', '.join(s['stages'])})"
        spec["stage"] = st
    elif cmd == "smoke":
        if "smoke" not in s["stages"]:
            return None, f"{name} has no smoke stage"
        spec["stage"] = "smoke"
    elif cmd == "resume":
        run = str(d.get("run") or "")
        if not ai_arena._ok_run(run):
            return None, "a run id is letters, digits, dots, dashes and underscores"
        spec["run"] = run
    return spec, None


def argv(job):
    """ai_arena.main's argument list for a job -- built only from validated fields."""
    a = [job["suite"], job["cmd"]]
    if job["cmd"] == "run":
        a.append(job["stage"])
    elif job["cmd"] == "resume":
        a.append(job["run"])
    return a


def plan_text(spec):
    """What the owner is about to authorize, in words: the attempts and the worst case (doctor: nothing loaded)."""
    if spec["cmd"] == "doctor":
        return "Doctor: cheap checks on the PC (Ollama, each model's exact name and digest, memory at its context, the " \
               "run folder, the site's door). Nothing is loaded and nothing is run."
    if spec["cmd"] == "resume":
        return f"Resume run {spec['run']}: the attempts not yet settled, after the doctor runs again. A run is tied to " \
               f"its suite's bytes; an edited suite is refused."
    s, _sha = ai_arena.load_suite(spec["suite"])
    at = ai_arena.plan(s, spec["stage"])
    models = sorted({a["model"] for a in at})
    worst = ai_arena.worst_case_s(s, at)
    req = s["stages"][spec["stage"]].get("requires")
    return (f"{spec['suite']} / {spec['stage']}: {len(at)} attempts over {len(models)} models, one at a time, each "
            f"capped at {s.get('cap_s', ai_arena.CAP_S)} s for the whole attempt; at most {worst / 3600:.1f} h if every "
            f"attempt hit the cap (typical runs are far shorter). The doctor runs first."
            + (f" Refused unless a {req!r} run of this suite finished with an answer." if req else "")
            + " Vigil's own jobs come first: an attempt they interrupt is recorded and run again.")


def _sweep(st, now):
    for j in st["jobs"].values():
        if j["state"] == "authorized" and now > j.get("expires", 0):
            j["state"] = "expired"
            j["ended"] = now
            _note(j, now, "expired: the PC did not pick it up in time (is it on, with the new code?)")
        elif j["state"] == "running" and now - j.get("beat", now) > RECOVER_S:
            j["state"] = "stalled"
            _note(j, now, f"stalled: no word from the PC for {RECOVER_S // 3600} h -- resume it when the PC is back")
    ended = sorted((j for j in st["jobs"].values() if j["state"] not in ACTIVE),
                   key=lambda j: j.get("created", 0), reverse=True)
    for j in ended[KEEP_JOBS:]:
        st["jobs"].pop(j["id"], None)


def _active(st):
    return next((j for j in st["jobs"].values() if j["state"] in ACTIVE), None)


def start(d, now=None, base=None):
    """The owner authorizes one job: (job, None) or (None, why). One active job at a time."""
    now = time.time() if now is None else now
    spec, why = validate(d)
    if not spec:
        return None, why
    with _open(base) as L:
        st = _state(L)
        _sweep(st, now)
        act = _active(st)
        if act:
            L.save()
            return None, f"a job is already {act['state']} ({' '.join(argv(act)[1:])}): cancel it or let it end first"
        jid = uuid.uuid4().hex[:12]
        job = dict(spec, id=jid, state="authorized", created=now, expires=now + START_WINDOW_S, control="run",
                   progress={}, log=[], recoveries=0)
        _note(job, now, "authorized by the owner")
        st["jobs"][jid] = job
        L.save()
        return dict(job), None


def control(jid, action, now=None, base=None):
    """The owner's pause / resume / cancel: (job, None) or (None, why)."""
    now = time.time() if now is None else now
    if action not in ("pause", "resume", "cancel"):
        return None, "the action must be pause, resume or cancel"
    with _open(base) as L:
        st = _state(L)
        _sweep(st, now)
        j = st["jobs"].get(str(jid))
        if not j:
            L.save()
            return None, "no such job"
        why = None
        if action == "cancel":
            if j["state"] == "running":
                j["control"] = "cancel"
                _note(j, now, "cancel asked by the owner: the attempt in flight stops at once")
            elif j["state"] in ACTIVE or j["state"] in RESUMABLE:
                j["state"], j["ended"] = "cancelled", now
                _note(j, now, "cancelled by the owner")
            else:
                why = f"the job is already {j['state']}"
        elif action == "pause":
            if j["state"] == "running":
                j["control"] = "pause"
                _note(j, now, "pause asked by the owner: it stops between attempts")
            else:
                why = "only a running job can be paused" + (" (cancel one still waiting for the PC)"
                                                             if j["state"] == "authorized" else "")
        else:
            if j["state"] not in RESUMABLE:
                why = f"a {j['state']} job cannot be resumed"
            else:
                act = _active(st)
                if act and act is not j:
                    why = f"another job is {act['state']}: cancel it or let it end first"
                else:
                    if j.get("run") and j["cmd"] in ("smoke", "run", "resume"):
                        j["cmd"], j["stage"] = "resume", None          # carry on the same run, never a new one
                    j.update(state="authorized", control="run", expires=now + START_WINDOW_S, ended=None,
                             result=None)
                    _note(j, now, "resumed by the owner")
        L.save()
        return (None, why) if why else (dict(j), None)


def listing(now=None, base=None):
    """The page's view: every kept job, newest first, and the PC lane's last word."""
    now = time.time() if now is None else now
    with _open(base) as L:
        st = _state(L)
        before = json.dumps(st, sort_keys=True)
        _sweep(st, now)
        if json.dumps(st, sort_keys=True) != before:
            L.save()
        jobs = sorted((dict(j) for j in st["jobs"].values()), key=lambda j: j.get("created", 0), reverse=True)
        lane = dict(st["lane"])
    lane["online"] = bool(lane.get("seen")) and now - lane["seen"] < LANE_SILENT_S
    for j in jobs:
        j.pop("lease", None)                      # a lease is the PC's alone (Fable's review 4, N1)
        j["argv"] = argv(j)
        if j["state"] == "running" and j.get("control") in ("pause", "cancel"):
            j["shown"] = {"pause": "pausing", "cancel": "cancelling"}[j["control"]]
    return {"jobs": jobs, "lane": lane, "now": now, "lease_s": LEASE_S, "beat_s": BEAT_S}


# ---- the PC's door ---------------------------------------------------------------------------------------------------
def claim(lane, commit=None, version=None, takeover=False, busy=None, want=True, now=None, base=None):
    """The PC's lane asks for work. Returns the job to run ({id, lease, argv, control, recovered}) or None. `takeover`:
    the PC says no arena run is alive on it, so a job still "running" under an unrenewed lease is its own restart's."""
    now = time.time() if now is None else now
    with _open(base) as L:
        st = _state(L)
        st["lane"] = {"lane": str(lane)[:60], "commit": str(commit or "")[:12], "version": version, "seen": now,
                      "busy": str(busy)[:120] if busy else None}
        _sweep(st, now)
        out = None
        for j in (sorted(st["jobs"].values(), key=lambda j: j.get("created", 0)) if want else []):
            if j["state"] == "authorized":
                j.update(state="running", lane=str(lane)[:60], lease=uuid.uuid4().hex, lease_until=now + LEASE_S,
                         beat=now, claimed=now, started=j.get("started") or now)
                _note(j, now, "picked up by the PC")
                out = j
                break
            # a lane claims only when it is idle, so a job still "running" under ITS OWN name is one whose last word
            # never reached the site (the site away past the finish's retries): it is taken back like any other
            # (Fable's review 4, S1: refusing its own name left the job "running" for 6 h)
            if j["state"] == "running" and (takeover or now > j.get("lease_until", 0)):
                if j.get("control") == "cancel":
                    j["state"], j["ended"] = "cancelled", now
                    _note(j, now, "cancelled (the PC restarted before it could say so)")
                    continue
                if j.get("control") == "pause":
                    j["state"], j["ended"] = "paused", now
                    _note(j, now, "paused (the PC restarted before it could say so)")
                    continue
                if j.get("run") and j["cmd"] in ("smoke", "run", "resume"):
                    j["cmd"], j["stage"] = "resume", None
                j.update(lane=str(lane)[:60], lease=uuid.uuid4().hex, lease_until=now + LEASE_S, beat=now,
                         recoveries=int(j.get("recoveries") or 0) + 1)
                _note(j, now, "taken back after the PC restarted: " + ("resuming run " + j["run"] if j.get("run")
                                                                       else "starting again"))
                out = j
                break
        L.save()
        if not out:
            return None
        return {"id": out["id"], "lease": out["lease"], "argv": argv(out), "control": out.get("control", "run"),
                "recovered": out.get("recoveries", 0), "suite": out["suite"], "cmd": out["cmd"],
                "stage": out.get("stage"), "run": out.get("run")}


_PROGRESS_KEYS = ("phase", "run", "stage", "planned", "settled", "outcomes", "current", "last", "waiting")


def _clean_progress(p):
    p = p if isinstance(p, dict) else {}
    out = {}
    for k in _PROGRESS_KEYS:
        if k in p:
            v = p[k]
            s = json.dumps(v, default=str)
            if len(s) <= 4000:
                out[k] = json.loads(s)
    if out.get("run") is not None and not ai_arena._ok_run(str(out["run"])):
        out.pop("run")
    return out


def beat(jid, lease, progress=None, lines=None, now=None, base=None):
    """The lane's report: (True, control) or (False, why) when the job is not held under that lease (409)."""
    now = time.time() if now is None else now
    with _open(base) as L:
        st = _state(L)
        j = st["jobs"].get(str(jid))
        if not j or j["state"] != "running" or j.get("lease") != lease:
            return False, "this job is not held under that lease"
        pg = _clean_progress(progress)
        if pg:
            j["progress"] = dict(j.get("progress") or {}, **pg)
            if pg.get("run"):
                j["run"] = pg["run"]
        for ln in (lines or [])[:LOG_KEEP]:
            j.setdefault("log", []).append(str(ln)[:LINE_MAX])
        del j["log"][:-LOG_KEEP]
        j["beat"], j["lease_until"] = now, now + LEASE_S
        st["lane"] = dict(st["lane"], seen=now, busy=f"remote job {j['id']}")   # a long run keeps the lane "online"
        L.save()
        return True, j.get("control", "run")


_END = {"finished", "doctor_failed", "refused", "stopped", "ollama_down", "no_room", "failed"}


def finish(jid, lease, result, now=None, base=None):
    """The lane's last word on a job: (True, state) or (False, why)."""
    now = time.time() if now is None else now
    r = result if isinstance(result, dict) else {}
    with _open(base) as L:
        st = _state(L)
        j = st["jobs"].get(str(jid))
        if not j or j["state"] != "running" or j.get("lease") != lease:
            return False, "this job is not held under that lease"
        why = str(r.get("why") or "failed")
        why = why if why in _END else "failed"
        if j.get("control") == "cancel":
            state = "cancelled"
        elif j.get("control") == "pause" and why == "stopped":
            state = "paused"
        else:
            state = why
        for ln in (r.get("lines") or [])[:LOG_KEEP]:
            j.setdefault("log", []).append(str(ln)[:LINE_MAX])
        del j["log"][:-LOG_KEEP]
        pg = _clean_progress(r.get("progress"))
        if pg:                                    # the last word: the beat before it may predate the last attempt
            j["progress"] = dict(j.get("progress") or {}, **pg)
        if r.get("run") and ai_arena._ok_run(str(r["run"])):
            j["run"] = str(r["run"])
        res = {"why": why, "code": r.get("code"), "error": str(r.get("error") or "")[:300] or None}
        summ = r.get("summary")
        if isinstance(summ, list):
            s = json.dumps(summ[:80], default=str)
            res["summary"] = json.loads(s) if len(s) <= 120_000 else None
        j.update(state=state, ended=now, result=res, lease=None, control="run" if state == "paused" else j["control"])
        _note(j, now, f"ended on the PC: {state}")
        L.save()
        return True, state


# ---- the PC's lane ---------------------------------------------------------------------------------------------------
class RemoteCancel(KeyboardInterrupt):
    """The owner cancelled from the site (or the PC lost the job's lease): handled exactly as Ctrl+C is -- the attempt in
    flight cancelled and recorded interrupted, the model unloaded, the run stopped."""


class _Control:
    """One job on the PC: its progress, its log, and the owner's pause / cancel arriving through the beat."""

    def __init__(self, job, api, root=None, clock=time.time, redact=(), out=print):
        self.job, self.api, self.root, self.clock, self.out = job, api, root, clock, out
        self.redact = [t for t in redact if t and len(t) >= 8]
        self.progress = {"phase": "doctor" if job.get("cmd") == "doctor" else "starting", "settled": 0,
                         "outcomes": {}}
        self.pending, self.lock = [], threading.Lock()
        self.abort, self.pause, self.stop_beat = threading.Event(), threading.Event(), threading.Event()
        self.lost, self.current, self.end_why, self.run = False, None, None, None
        self.thread = None

    def log(self, msg):
        msg = str(msg)
        self.out(msg)
        for t in self.redact:
            msg = msg.replace(t, "<redacted>")
        with self.lock:
            for ln in msg.splitlines() or [""]:
                self.pending.append(ln[:LINE_MAX])
            del self.pending[:-LOG_KEEP]

    def event(self, kind, **kw):
        with self.lock:
            p = self.progress
            if kind == "start":
                self.run = kw.get("run")
                p.update(phase="running", run=self.run, stage=kw.get("stage"), planned=kw.get("planned"),
                         settled=kw.get("settled") or 0, outcomes=self._outcomes_so_far())
            elif kind == "attempt":
                p.update(phase="attempt", current={k: kw.get(k) for k in ("key", "model", "budget", "prompt", "seed",
                                                                          "started")})
            elif kind == "settled":
                if kw.get("status") in ("done", "skipped"):
                    p["settled"] = int(p.get("settled") or 0) + 1
                o = str(kw.get("outcome") or "?")
                p.setdefault("outcomes", {})[o] = p["outcomes"].get(o, 0) + 1
                p.update(phase="between", current=None, last={k: kw.get(k) for k in ("key", "model", "outcome",
                                                                                     "seconds")})
            elif kind == "end":
                self.end_why = kw.get("why")
                p["phase"] = "ending"
        if kind == "start":
            if self.pause.is_set():
                self._stop_file()
            # the run id reaches the site NOW, not at the next beat: a PC killed in the first seconds would otherwise
            # leave a job that starts a second run on its recovery (Fable's review 4, N2)
            threading.Thread(target=self.beat_once, daemon=True).start()

    def _outcomes_so_far(self):
        """A resumed run's outcome counts so far, from its own records (Fable's review 4, N4: they restarted at 0)."""
        out = {}
        if not self.run:
            return out
        try:
            for r in ai_arena.RunStore(os.path.join(self.root or ai_arena.runs_root(), self.run)).records():
                if r.get("status") in ("done", "skipped"):
                    o = str(r.get("outcome") or "?")
                    out[o] = out.get(o, 0) + 1
        except Exception as e:
            import errlog
            errlog.note("ARENA-remote-count", e)
        return out

    def _stop_file(self):
        if not self.run:
            return
        try:
            d = os.path.join(self.root or ai_arena.runs_root(), self.run)
            if os.path.isdir(d):
                open(os.path.join(d, "STOP"), "w").close()
        except OSError as e:
            import errlog
            errlog.note("ARENA-remote-stop", e)

    def check(self):
        if self.abort.is_set():
            raise RemoteCancel("the job lost its lease: another lane holds it" if self.lost
                               else "cancelled remotely by the owner")

    def _apply(self, ctl):
        if ctl == "cancel" and not self.abort.is_set():
            self.log("[arena] the owner cancelled this job from the site: stopping now")
            self.abort.set()
            c = self.current
            if c is not None:
                c.set()
        elif ctl == "pause" and not self.pause.is_set():
            self.log("[arena] the owner paused this job from the site: it stops after the attempt in flight")
            self.pause.set()
            self._stop_file()

    def beat_once(self):
        with self.lock:
            lines, self.pending = self.pending, []
            prog = json.loads(json.dumps(self.progress, default=str))
        try:
            got = self.api("/api/pc/ai/arena/remote/beat", {"id": self.job["id"], "lease": self.job["lease"],
                                                           "progress": prog, "lines": lines})
        except Exception as e:
            if getattr(e, "code", None) == 409:   # another lane holds the job now: stop, never two runs at once
                self.lost = True
                self.abort.set()
                c = self.current
                if c is not None:
                    c.set()
                return
            with self.lock:                       # the site away (a deploy): keep the lines for the next beat
                self.pending = (lines + self.pending)[-LOG_KEEP:]
            return
        self._apply((got or {}).get("control"))

    def _loop(self):
        while not self.stop_beat.wait(BEAT_S):
            self.beat_once()

    def start(self):
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_beat.set()
        if self.thread is not None:
            self.thread.join(5)


def wrap(ex, ctl, clock=time.time):
    """The executor with the owner's cancel in it: a cancel before an attempt begins stops the run there; one during an
    attempt cancels its request at once (the stream's socket is shut) and the attempt is recorded interrupted; every
    wait the run makes (a Vigil job, memory, another model use) looks at the cancel every second."""
    inner_work, inner_sleep, inner_heavy = ex.work, ex.sleep, ex.heavy

    def heavy():
        # the run looks here first before every attempt, outside the attempt's own handling: a cancel seen here stops
        # the run with nothing recorded (the attempt never began)
        ctl.check()
        return inner_heavy()

    def work(model, fn):
        ctl.check()

        def fn2(cancel):
            ctl.current = cancel
            if cancel is not None and ctl.abort.is_set():
                cancel.set()
            try:
                return fn(cancel)
            finally:
                ctl.current = None
        out = inner_work(model, fn2)
        ctl.check()
        return out

    def sleep(s):
        end = clock() + float(s)
        while True:
            ctl.check()
            left = end - clock()
            if left <= 0:
                return
            inner_sleep(min(1.0, left))
    ex.work, ex.sleep, ex.heavy = work, sleep, heavy
    dio = getattr(ex, "doctor_io", None)
    if dio is not None:                           # a cancel during the doctor stops it before a run is created
        for name in ("heavy", "ping"):            # (Fable's review 4, N3); ping is the doctor's last look
            inner = getattr(dio, name, None)
            if callable(inner):
                setattr(dio, name, (lambda f: lambda *a, **kw: (ctl.check(), f(*a, **kw))[1])(inner))
    return ex


_CODE_WHY = {0: "finished", 1: "doctor_failed", 2: "refused", 3: "stopped"}


def run_job(job, api, make_ex, root=None, clock=time.time, redact=(), out=print):
    """Run one claimed job to its end with ai_arena.main and report it. Returns the state the site gave it, or the PC's
    own word when the last word could not be delivered (the site then recovers the job from its lease)."""
    # The PC checks the job itself and builds the argument list from the checked fields: a site that sent anything
    # else (a path, a command off the list, a "packet" with a file name) runs nothing (Fable's review 4, S2)
    spec, bad = validate({k: job.get(k) for k in ("suite", "cmd", "stage", "run")})
    ctl = _Control(job, api, root=root, clock=clock, redact=redact, out=out)
    if not spec:
        ctl.log(f"[arena] remote job {job.get('id')}: refused on the PC -- {bad}")
        return _deliver_finish(ctl, job, 2, "refused", f"refused on the PC: {bad}", root) or "refused"
    job = dict(job, argv=argv(spec))
    ctl.job = job
    import pcstamp                                # the banner names the CHECKED argv (review 5, N12: the site's, before)
    pcstamp.banner("arena", [f"remote job {job['id']}: " + " ".join(job["argv"]),
                             "authorized by the owner on the site; Vigil's own jobs come first"])
    ctl._apply(job.get("control"))
    ctl.log(f"[arena] remote job {job['id']}: " + " ".join(job["argv"])
            + (f" (taken back after a restart, #{job.get('recovered')})" if job.get("recovered") else ""))
    ctl.start()
    code, err, why = None, None, None
    try:
        code = ai_arena.main(list(job["argv"]), lambda suite: wrap(make_ex(suite), ctl, clock), log=ctl.log, root=root,
                             on_event=ctl.event)
        why = ctl.end_why if ctl.end_why else _CODE_WHY.get(code, "failed")
        if job["argv"][1] == "doctor":
            why = "finished" if code == 0 else "doctor_failed"
        elif code == 2:
            why = "refused"
        elif code == 1:
            why = "doctor_failed"
    except RemoteCancel as e:                     # a cancel that landed outside run_stage (the doctor, the plan)
        why, err = "stopped", str(e)
    except KeyboardInterrupt:                     # Ctrl+C in the PC's console: the job stops (resumable), the lane exits
        why, err = "stopped", "stopped at the PC (Ctrl+C)"
        raise
    except Exception as e:
        why, err = "failed", f"{type(e).__name__}: {e}"[:300]
        import errlog
        errlog.note("ARENA-remote-run", e)
    finally:
        ctl.stop()
        state = None if ctl.lost else _deliver_finish(ctl, job, code, why or "failed", err, root)
    return state or why                           # the site's word (paused, cancelled ...) where it was delivered


def _deliver_finish(ctl, job, code, why, err, root, tries=15, wait_s=10.0, sleep=time.sleep):
    summary = None
    if ctl.run:
        try:
            summary = ai_arena.summarize(ai_arena.RunStore(os.path.join(root or ai_arena.runs_root(),
                                                                        ctl.run)).records())
        except Exception as e:
            import errlog
            errlog.note("ARENA-remote-summary", e)
    with ctl.lock:
        lines, ctl.pending = ctl.pending, []
        prog = json.loads(json.dumps(dict(ctl.progress, phase="ended"), default=str))
    body = {"id": job["id"], "lease": job["lease"], "result": {"code": code, "why": why, "error": err, "run": ctl.run,
                                                              "summary": summary, "lines": lines, "progress": prog}}
    for i in range(tries):                        # the site may be mid-deploy: try for a couple of minutes
        try:
            return (ctl.api("/api/pc/ai/arena/remote/finish", body) or {}).get("state")
        except Exception as e:
            if getattr(e, "code", None) == 409:
                return None
            if i == tries - 1:
                import errlog
                errlog.note("ARENA-remote-finish", e)
                return None
            sleep(wait_s)


def lane_once(api, make_ex, lane, commit=None, takeover_ok=lambda: True, busy=lambda: None, root=None,
              clock=time.time, redact=(), out=print, hold=None):
    """One look: report the lane, claim a job if there is one and run it to its end. Returns the job's end or None.
    `hold()` is the PC's "arena" marker, held from the claim to the last word: another lane (a second pc_loop after a
    Ctrl+C in the console) sees it and neither claims nor takes the job over -- the run's own marker covers only the
    stage, so during the doctor the job was free to be taken (Fable's review 4, S3)."""
    other = busy()
    got = api("/api/pc/ai/arena/remote/claim", {"lane": lane, "commit": commit, "version": ai_arena.ARENA_VERSION,
                                               "takeover": bool(takeover_ok()) and not other, "busy": other,
                                               "want": not other})
    job = (got or {}).get("job")
    if not job:
        return None
    import contextlib
    with (hold() if hold else contextlib.nullcontext()):
        return run_job(job, api, make_ex, root=root, clock=clock, redact=redact, out=out)
