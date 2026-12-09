"""The remote arena (ai_arena_remote, `pc_worker.py --arena-lane`), section AX. 2026-12-09.

The owner, at work: "implement remote Arena job initiation through the existing worker infrastructure so I don't need
to physically be at my computer ... Owner-only authorization. Remote start, pause, resume and cancellation. Live
progress, current model, elapsed time and completed attempts. Checkpoint recovery if my PC restarts. Existing resource
coordination so Vigil's regular jobs take priority. No automatic model downloads or deletion. No arbitrary remote shell
execution. Automatic result uploads through the existing reporting infrastructure."

  AX1  a job is a committed suite's name, a command from a fixed list, and a stage of that suite or a run id of the
       PC's own shape -- anything else is refused (a path, a file name, an unknown suite, command, stage or run id) and
       extra fields are ignored; the argument list is built from those fields alone; the module runs no shell
  AX2  the life of a job: authorized -> running (a lease) -> paused / finished / cancelled; one active job at a time;
       the beat renews the lease and carries the owner's control; a wrong lease is refused; an authorized job the PC
       never picks up expires; ended jobs are capped
  AX3  recovery: a job whose PC restarted (no arena run alive there, or its lease lapsed) is taken back by the next
       lane and RESUMES its run; the old lease is refused from then on; a job silent past RECOVER_S is "stalled" and
       waits for the owner; a job the owner cancelled or paused meanwhile is not run again; a lane that says it is busy
       is given nothing
  AX4  the routes: starting, controlling and planning refuse the automation token on its presence, and the writes take
       JSON only; the PC's three doors take the token only; the job list may be read by both
  AX5  the PC's lane end to end with real attempts: the job runs with ai_arena.main (doctor first), its progress (run
       id, attempts settled of planned, the current model) and its log reach the site while it runs, the run's records
       are uploaded through the executor's own upload, and the job ends "finished" with its summary
  AX6  a remote cancel mid-attempt stops the attempt at once (recorded interrupted, "cancelled remotely"), unloads the
       model, and the job ends "cancelled"; one already in before an attempt begins stops the run with nothing recorded
  AX7  a remote pause stops between attempts (the attempt in flight finishes) and the job is "paused"; resuming carries on
       the SAME run, every attempt once
  AX8  a restart mid-run: the next lane takes the job back and resumes its run (the settled attempt is not run again)
  AX9  wiring: pc_loop keeps the lane running and stops it on an update; `"arena_remote": false` stops it; it never
       claims while another arena run is alive on the PC; nothing in Vigil AI's code calls Ollama's pull, delete, create,
       copy or push; the page asks for confirmation before it authorizes or cancels and is mounted on the Vigil AI page
  AX10 review 4 (Fable): a lane takes back its OWN job whose last word never reached the site (S1); the PC checks a job
       itself and runs nothing from a field off the list (S2); the "arena" marker is held from the claim to the last
       word (S3); a stage refuses to start beside another arena run, and a packet takes only the suite's prompt ids
       (S4); the job list carries no lease (N1); the run id reaches the site when the run starts (N2); a cancel during
       the doctor stops it (N3); a resumed run's outcome counts carry over (N4); only a rooted path escapes the scrub (N6)
  AX11 review 5 (Fable): a run that sees another arena run appear while its doctor ran stops, never waits on it, and
       leaves no empty run folder (N9); a relative path naming a file is kept by the scrub (N11); a job without an
       argument list is refused on the PC, never a crash that re-claims it every 20 s (N12)
"""
import contextlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import types

_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("VIGIL_NO_BG", "1")
SUITE = "phaseA_transition_v1"


def run(ck):
    _validate(ck)
    _life(ck)
    _recovery(ck)
    _routes(ck)
    _lane(ck)
    _wiring(ck)
    _review4(ck)
    _review5(ck)


def _validate(ck):
    import inspect
    import ai_arena_remote as R
    ok = {k: R.validate(d) for k, d in {
        "doctor": {"suite": SUITE, "cmd": "doctor", "shell": "calc.exe", "argv": ["--x"]},
        "smoke": {"suite": SUITE, "cmd": "smoke"}, "run": {"suite": SUITE, "cmd": "run", "stage": "phaseA"},
        "resume": {"suite": SUITE, "cmd": "resume", "run": "20261209-150000-phaseA-transition-v1-smoke"}}.items()}
    bad = [R.validate(d)[0] for d in (
        {"suite": "../research/data/ai_arena/suites/phaseA_transition_v1", "cmd": "doctor"},
        {"suite": SUITE + ".json", "cmd": "doctor"}, {"suite": "nope", "cmd": "doctor"},
        {"suite": SUITE, "cmd": "rm -rf /"}, {"suite": SUITE, "cmd": "packet"}, {"suite": SUITE, "cmd": "dry-run"},
        {"suite": SUITE, "cmd": "run", "stage": "phaseA; calc"}, {"suite": SUITE, "cmd": "run"},
        {"suite": SUITE, "cmd": "resume", "run": "../x"}, {"suite": SUITE, "cmd": "resume", "run": ".."},
        {"suite": SUITE, "cmd": "resume"}, "not a dict")]
    argvs = {k: R.argv(v[0]) for k, v in ok.items()}
    src = inspect.getsource(R)
    shell = [w for w in ("subprocess", "os.system", "Popen", "eval(", "exec(", "shell=") if w in src]
    ck("AX1 a job is a committed suite's name, a fixed command, a stage of the suite or a run id of the PC's shape: a "
       "path, a file name, an unknown suite, command or stage, and a bad run id are refused; extra fields are ignored; "
       "the argument list is built from the validated fields alone; the module runs no shell",
       argvs == {"doctor": [SUITE, "doctor"], "smoke": [SUITE, "smoke"], "run": [SUITE, "run", "phaseA"],
                 "resume": [SUITE, "resume", "20261209-150000-phaseA-transition-v1-smoke"]}
       and all(b is None for b in bad) and not shell,
       str((argvs, bad, shell)))


def _life(ck):
    import ai_arena_remote as R
    tmp = tempfile.mkdtemp(prefix="axlife_")
    try:
        t = 1_000_000.0
        j, why = R.start({"suite": SUITE, "cmd": "smoke"}, now=t, base=tmp)
        j2, why2 = R.start({"suite": SUITE, "cmd": "doctor"}, now=t + 1, base=tmp)
        pause_early = R.control(j["id"], "pause", now=t + 2, base=tmp)[1]
        c = R.claim("lane-A", now=t + 5, base=tmp)
        wrong = R.beat(j["id"], "nope", {"run": "r-1"}, now=t + 6, base=tmp)
        b1 = R.beat(j["id"], c["lease"], {"run": "r-1", "planned": 5, "settled": 1}, ["line one"], now=t + 10, base=tmp)
        R.control(j["id"], "pause", now=t + 11, base=tmp)
        b2 = R.beat(j["id"], c["lease"], {"settled": 2}, now=t + 20, base=tmp)
        f1 = R.finish(j["id"], c["lease"], {"why": "stopped", "code": 3, "run": "r-1"}, now=t + 30, base=tmp)
        st_p = R.listing(now=t + 31, base=tmp)["jobs"][0]
        rs = R.control(j["id"], "resume", now=t + 40, base=tmp)[0]
        c2 = R.claim("lane-A", now=t + 41, base=tmp)
        R.control(j["id"], "cancel", now=t + 50, base=tmp)
        b3 = R.beat(j["id"], c2["lease"], {}, now=t + 51, base=tmp)
        f2 = R.finish(j["id"], c2["lease"], {"why": "stopped", "code": 3}, now=t + 60, base=tmp)
        old_lease = R.finish(j["id"], c["lease"], {"why": "finished"}, now=t + 61, base=tmp)
        j3, _ = R.start({"suite": SUITE, "cmd": "doctor"}, now=t + 100, base=tmp)
        expired = R.listing(now=t + 100 + R.START_WINDOW_S + 1, base=tmp)["jobs"][0]
        for i in range(R.KEEP_JOBS + 5):
            jj, _ = R.start({"suite": SUITE, "cmd": "doctor"}, now=t + 10_000 + i, base=tmp)
            R.control(jj["id"], "cancel", now=t + 10_000 + i, base=tmp)
        kept = len(R.listing(now=t + 20_000, base=tmp)["jobs"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AX2 a job's life: authorized, then running under a lease the beat renews; pause stops it between attempts "
       "(paused); resume carries on the SAME run; cancel ends it; one active job at a time; a wrong or old lease is "
       "refused; an authorized job the PC never picks up expires; ended jobs are capped",
       j["state"] == "authorized" and j2 is None and "already" in why2 and pause_early is not None
       and c["argv"] == [SUITE, "smoke"] and wrong[0] is False and b1 == (True, "run") and b2 == (True, "pause")
       and f1 == (True, "paused") and st_p["run"] == "r-1" and st_p["progress"]["settled"] == 2
       and st_p["log"] == ["line one"] and rs["state"] == "authorized" and rs["cmd"] == "resume"
       and c2["argv"] == [SUITE, "resume", "r-1"] and b3 == (True, "cancel") and f2 == (True, "cancelled")
       and old_lease[0] is False and j3 and expired["state"] == "expired" and kept == R.KEEP_JOBS,
       str((j["state"], why2, pause_early, c and c["argv"], wrong, b1, b2, f1, st_p.get("run"), rs and rs.get("cmd"),
            c2 and c2["argv"], b3, f2, old_lease, expired["state"], kept)))


def _recovery(ck):
    import ai_arena_remote as R
    tmp = tempfile.mkdtemp(prefix="axrec_")
    try:
        t = 2_000_000.0
        j, _ = R.start({"suite": SUITE, "cmd": "run", "stage": "phaseA"}, now=t, base=tmp)
        a = R.claim("lane-A", now=t + 1, base=tmp)
        R.beat(j["id"], a["lease"], {"run": "r-9"}, now=t + 5, base=tmp)
        held = R.claim("lane-B", takeover=False, now=t + 60, base=tmp)
        took = R.claim("lane-B", takeover=True, now=t + 61, base=tmp)
        stale = R.beat(j["id"], a["lease"], {}, now=t + 62, base=tmp)
        lapsed_c = R.claim("lane-C", takeover=False, now=t + 61 + R.LEASE_S + 1, base=tmp)
        stalled = R.listing(now=t + 61 + R.LEASE_S + 1 + R.RECOVER_S + 10, base=tmp)["jobs"][0]
        nothing = R.claim("lane-D", takeover=True, now=t + 61 + R.LEASE_S + 1 + R.RECOVER_S + 11, base=tmp)
        back = R.control(j["id"], "resume", now=t + 99_999, base=tmp)[0]
        busy = R.claim("lane-E", takeover=True, busy="an arena run from the command line", want=False,
                       now=t + 100_000, base=tmp)
        lane = R.listing(now=t + 100_001, base=tmp)["lane"]
        # a job cancelled while its PC was down is never run again
        tmp2 = os.path.join(tmp, "b")
        os.makedirs(tmp2)
        k, _ = R.start({"suite": SUITE, "cmd": "smoke"}, now=t, base=tmp2)
        kc = R.claim("lane-A", now=t + 1, base=tmp2)
        R.control(k["id"], "cancel", now=t + 2, base=tmp2)
        after = R.claim("lane-B", takeover=True, now=t + 3, base=tmp2)
        kst = R.listing(now=t + 4, base=tmp2)["jobs"][0]["state"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AX3 recovery: a job whose PC restarted is taken back by the next lane -- at once when the PC says no arena run "
       "is alive, else when its lease lapses -- and RESUMES its run; the old lease is refused; a job silent past "
       "RECOVER_S is stalled and waits for the owner; a job cancelled meanwhile is not run again; a busy lane gets nothing",
       held is None and took and took["argv"] == [SUITE, "resume", "r-9"] and took["recovered"] == 1
       and stale[0] is False and lapsed_c and lapsed_c["recovered"] == 2 and stalled["state"] == "stalled"
       and nothing is None and back["state"] == "authorized" and busy is None and lane.get("busy")
       and kc and after is None and kst == "cancelled",
       str((held, took, stale, lapsed_c, stalled["state"], nothing, back and back["state"], busy, lane, after, kst)))


def _routes(ck):
    import app as AP
    tmp = tempfile.mkdtemp(prefix="axroutes_")
    saved_dir = os.environ.get("VIGIL_AI_QUEUE_DIR")
    saved = (AP._SIM_TOKEN, AP._pc_note_seen)
    os.environ["VIGIL_AI_QUEUE_DIR"] = tmp
    AP._SIM_TOKEN, AP._pc_note_seen = "guard-token", (lambda *a, **k: None)
    try:
        c = AP.app.test_client()
        tok = {"X-Sim-Token": "guard-token"}
        start_tok = c.post("/api/ai/arena/remote/start", json={"suite": SUITE, "cmd": "doctor"}, headers=tok)
        start_form = c.post("/api/ai/arena/remote/start", data='{"suite": "%s", "cmd": "doctor"}' % SUITE,
                            content_type="text/plain")
        plan_tok = c.get(f"/api/ai/arena/remote/plan?suite={SUITE}&cmd=smoke", headers=tok)
        plan = c.get(f"/api/ai/arena/remote/plan?suite={SUITE}&cmd=run&stage=phaseA").get_json() or {}
        bad = c.post("/api/ai/arena/remote/start", json={"suite": "../x", "cmd": "doctor"})
        start = c.post("/api/ai/arena/remote/start", json={"suite": SUITE, "cmd": "doctor"})
        jid = ((start.get_json() or {}).get("job") or {}).get("id")
        again = c.post("/api/ai/arena/remote/start", json={"suite": SUITE, "cmd": "smoke"})
        ctl_tok = c.post("/api/ai/arena/remote/control", json={"id": jid, "action": "cancel"}, headers=tok)
        claim_none = c.post("/api/pc/ai/arena/remote/claim", json={"lane": "x"})
        claim = (c.post("/api/pc/ai/arena/remote/claim", json={"lane": "x", "commit": "abc"}, headers=tok).get_json()
                 or {}).get("job") or {}
        beat_bad = c.post("/api/pc/ai/arena/remote/beat", json={"id": jid, "lease": "nope"}, headers=tok)
        beat = c.post("/api/pc/ai/arena/remote/beat", json={"id": jid, "lease": claim.get("lease"),
                                                            "progress": {"phase": "doctor"}, "lines": ["ok"]},
                      headers=tok)
        fin = c.post("/api/pc/ai/arena/remote/finish", json={"id": jid, "lease": claim.get("lease"),
                                                             "result": {"why": "finished", "code": 0}}, headers=tok)
        read_tok = c.get("/api/ai/arena/remote", headers=tok)
        read = c.get("/api/ai/arena/remote?suites=1").get_json() or {}
    finally:
        AP._SIM_TOKEN, AP._pc_note_seen = saved
        if saved_dir is None:
            os.environ.pop("VIGIL_AI_QUEUE_DIR", None)
        else:
            os.environ["VIGIL_AI_QUEUE_DIR"] = saved_dir
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AX4 the routes: starting, controlling and planning refuse the automation token on its presence and the writes "
       "take JSON only; the plan says what would run; a bad suite is refused; one active job; the PC's doors take the "
       "token only and a wrong lease is 409; the job list may be read by both",
       start_tok.status_code == 403 and start_form.status_code == 415 and plan_tok.status_code == 403
       and "45 attempts" in (plan.get("plan") or "") and bad.status_code == 400 and start.status_code == 200
       and again.status_code == 409 and ctl_tok.status_code == 403 and claim_none.status_code == 403
       and claim.get("argv") == [SUITE, "doctor"] and beat_bad.status_code == 409 and beat.status_code == 200
       and (beat.get_json() or {}).get("control") == "run" and fin.status_code == 200
       and read_tok.status_code == 200 and (read.get("jobs") or [{}])[0].get("state") == "finished"
       and any(s["name"] == SUITE for s in read.get("suites") or []) and read.get("lane", {}).get("commit") == "abc",
       str((start_tok.status_code, start_form.status_code, plan_tok.status_code, plan.get("plan"), bad.status_code,
            start.status_code, again.status_code, ctl_tok.status_code, claim_none.status_code, claim,
            beat_bad.status_code, beat.status_code, fin.status_code, read_tok.status_code, read.get("lane"))))


# ---- the lane, end to end ---------------------------------------------------------------------------------------------
def _mini_suite(d):
    s = {"suite": "ax-mini", "cap_s": 300,
         "models": {"a:1": {"num_ctx": 16384}},
         "prompts": [{"id": "q", "text": "In 400 predictions, 236 came true. Significant against 60%?",
                      "check": "quick_q"}],
         "stages": {"smoke": {"prompts": ["q"], "budgets": [1024], "seeds": [11]},
                    "two": {"prompts": ["q"], "budgets": [1024], "seeds": [11, 23]}}}
    with open(os.path.join(d, "ax_mini.json"), "w") as fh:
        json.dump(s, fh)


class _PCEx:
    """The PC's executor with a stand-in model: real attempts (ai_arena.run_attempt), a model call that answers, waits,
    or blocks until it is cancelled."""

    def __init__(self, tmp, mode="ok"):
        import guards_auto_ai_arena as G
        self.mode, self.works, self.unloads, self.uploads, self.inflight = mode, [], [], [], threading.Event()
        self.io = types.SimpleNamespace(answer=self._answer, stream_post=None, clock=time.time, ram=lambda: None,
                                        vram=lambda: None, gpu=lambda: None, ps=lambda: [])
        self.doctor_io = G._dio(("a:1",), tmp)
        self.doctor_io.root = tmp

    def _answer(self, q, fetch, cancel=None, **kw):
        self.inflight.set()
        if self.mode == "block":
            t0 = time.time()
            while not (cancel is not None and cancel.is_set()) and time.time() - t0 < 10:
                time.sleep(0.01)
            return {"text": "", "error": "cancelled", "removed": [], "audit": [], "turns": 0}
        if self.mode == "slow":
            time.sleep(0.4)
        return {"text": "Not significant: 59% against 60%.", "removed": [], "audit": [], "turns": 1, "error": None}

    def installed(self):
        return {"a:1": {"digest": "xyz", "size_gb": 6.0}}

    def work(self, model, fn):
        import ai_provider as P
        self.works.append(model)
        return "done", fn(P.Cancel())

    def unload(self, m):
        self.unloads.append(m)

    def heavy(self):
        return []

    def others(self):
        return []

    def sleep(self, s):
        time.sleep(min(float(s), 0.01))

    def clock(self):
        return time.time()

    def upload(self, kind, payload):
        self.uploads.append((kind, payload.get("key") or payload.get("run")))
        return True

    def run_marker(self, label):
        return contextlib.nullcontext()


class _E409(Exception):
    code = 409


def _api_for(srv):
    import ai_arena_remote as R

    def api(path, body):
        if path.endswith("/claim"):
            return {"job": R.claim(body.get("lane"), commit=body.get("commit"), version=body.get("version"),
                                   takeover=body.get("takeover"), busy=body.get("busy"),
                                   want=body.get("want", True) is not False, base=srv)}
        if path.endswith("/beat"):
            ok, v = R.beat(body["id"], body["lease"], body.get("progress"), body.get("lines"), base=srv)
            if not ok:
                raise _E409()
            return {"control": v}
        if path.endswith("/finish"):
            ok, v = R.finish(body["id"], body["lease"], body.get("result"), base=srv)
            if not ok:
                raise _E409()
            return {"state": v}
        raise AssertionError(path)
    return api


def _lane(ck):
    import ai_arena as A
    import ai_arena_remote as R
    tmp = tempfile.mkdtemp(prefix="axlane_")
    saved = (A.SUITE_DIR, R.BEAT_S)
    suites, runs, srv = (os.path.join(tmp, x) for x in ("suites", "runs", "srv"))
    for d in (suites, runs, srv):
        os.makedirs(d)
    _mini_suite(suites)
    A.SUITE_DIR, R.BEAT_S = suites, 0.05
    quiet = {"out": lambda m: None}
    try:
        api = _api_for(srv)
        # AX5: a smoke job end to end
        j, why = R.start({"suite": "ax_mini", "cmd": "smoke"}, base=srv)
        exs = []

        def make_ex(mode):
            def mk(suite):
                exs.append(_PCEx(runs, mode))
                return exs[-1]
            return mk
        seen = []
        real_beat = R.beat

        def spy_beat(*a, **kw):
            out = real_beat(*a, **kw)
            seen.append(json.loads(json.dumps(R.listing(base=srv)["jobs"][0]["progress"])))
            return out
        R.beat = spy_beat
        try:
            end5 = R.lane_once(api, make_ex("slow"), "lane-A", root=runs, **quiet)
        finally:
            R.beat = real_beat
        job5 = R.listing(base=srv)["jobs"][0]
        ex5 = exs[-1]
        run5 = job5.get("run")
        recs5 = A.RunStore(os.path.join(runs, run5)).records() if run5 else []
        mid = [p for p in seen if (p.get("current") or {}).get("model") == "a:1"]
        # AX6: a remote cancel mid-attempt
        j6, _ = R.start({"suite": "ax_mini", "cmd": "smoke"}, base=srv)
        box = {}

        def cancel_soon():
            for _ in range(500):
                if exs and exs[-1].mode == "block" and exs[-1].inflight.is_set():
                    break
                time.sleep(0.01)
            box["t"] = time.time()
            R.control(j6["id"], "cancel", base=srv)
        th = threading.Thread(target=cancel_soon, daemon=True)
        th.start()
        end6 = R.lane_once(api, make_ex("block"), "lane-A", root=runs, **quiet)
        took6 = time.time() - box.get("t", time.time())
        job6 = next(x for x in R.listing(base=srv)["jobs"] if x["id"] == j6["id"])
        recs6 = A.RunStore(os.path.join(runs, job6["run"])).records() if job6.get("run") else []
        ex6 = exs[-1]
        # AX6, before an attempt begins: a cancel that is already in is seen at the run's first look, and nothing is
        # recorded (the attempt never began)
        s6, sha6 = A.load_suite("ax_mini")
        st6b = A.RunStore.create(s6, sha6, "two", root=runs)
        ctl6 = R._Control({"id": "x", "lease": "y", "cmd": "run"}, lambda p, b: {}, root=runs, out=lambda m: None)
        ctl6.abort.set()
        why6b, _ = A.run_stage(s6, sha6, "two", st6b, R.wrap(_PCEx(runs, "ok"), ctl6), log=lambda m: None)
        pre6 = st6b.records()
        # AX7: a remote pause between attempts, then resume the same run
        j7, _ = R.start({"suite": "ax_mini", "cmd": "run", "stage": "two"}, base=srv)

        def pause_soon():
            for _ in range(500):
                if exs and exs[-1].inflight.is_set() and exs[-1].mode == "slow":
                    break
                time.sleep(0.01)
            R.control(j7["id"], "pause", base=srv)
        n_before = len(exs)
        th = threading.Thread(target=pause_soon, daemon=True)
        th.start()
        while len(exs) > n_before:
            exs.pop()
        end7a = R.lane_once(api, make_ex("slow"), "lane-A", root=runs, **quiet)
        job7a = next(x for x in R.listing(base=srv)["jobs"] if x["id"] == j7["id"])
        n7a = len(A.RunStore(os.path.join(runs, job7a["run"])).records()) if job7a.get("run") else -1
        R.control(j7["id"], "resume", base=srv)
        end7b = R.lane_once(api, make_ex("ok"), "lane-A", root=runs, **quiet)
        job7b = next(x for x in R.listing(base=srv)["jobs"] if x["id"] == j7["id"])
        recs7 = A.RunStore(os.path.join(runs, job7b["run"])).records() if job7b.get("run") else []
        # AX8: the PC restarts mid-run; the next lane takes the job back and resumes its run
        j8, _ = R.start({"suite": "ax_mini", "cmd": "run", "stage": "two"}, base=srv)
        dead = R.claim("lane-dead", base=srv)
        s8, sha8 = A.load_suite("ax_mini")
        st8 = A.RunStore.create(s8, sha8, "two", root=runs)
        first = A.plan(s8, "two")[0]
        st8.append(dict(first, status="done", outcome="self", seconds=1.0, run=os.path.basename(st8.dir)))
        R.beat(j8["id"], dead["lease"], {"run": os.path.basename(st8.dir)}, base=srv)
        end8 = R.lane_once(api, make_ex("ok"), "lane-B", root=runs, takeover_ok=lambda: True, **quiet)
        job8 = next(x for x in R.listing(base=srv)["jobs"] if x["id"] == j8["id"])
        keys8 = [r["key"] for r in st8.records()]
    finally:
        A.SUITE_DIR, R.BEAT_S = saved
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AX5 the lane runs an authorized job with ai_arena.main (doctor first): its progress (run id, the current model, "
       "attempts settled of planned) and its log reach the site while it runs, the attempts go up through the "
       "executor's own upload, and it ends finished with its summary",
       end5 == "finished" and job5["state"] == "finished" and run5 and len(recs5) == 1
       and recs5[0]["status"] == "done" and mid and job5["progress"].get("planned") == 1
       and job5["progress"].get("settled") == 1 and any("info: worker" in ln for ln in job5["log"])
       and (job5.get("result") or {}).get("summary") and ("attempt", recs5[0]["key"]) in ex5.uploads
       and ("manifest", run5) in ex5.uploads,
       str((end5, job5["state"], run5, [r.get("outcome") for r in recs5], mid[:1], job5["progress"], job5["log"][-3:],
            ex5.uploads)))
    ck("AX6 a remote cancel mid-attempt stops the attempt at once (recorded interrupted, 'cancelled remotely'), unloads "
       "the model and ends the job cancelled",
       job6["state"] == "cancelled" and len(recs6) == 1 and recs6[0]["status"] == "interrupted"
       and "cancelled remotely" in recs6[0].get("why", "") and "a:1" in ex6.unloads and took6 < 3.0
       and why6b == "stopped" and pre6 == [],
       str((end6, job6["state"], [(r["status"], r.get("why")) for r in recs6], ex6.unloads, round(took6, 2), why6b,
            pre6)))
    ck("AX7 a remote pause stops between attempts (the one in flight finishes) and the job is paused; resume carries on "
       "the SAME run and every attempt runs once",
       end7a == "paused" and job7a["state"] == "paused" and n7a == 1 and end7b == "finished"
       and job7b["state"] == "finished" and job7b["run"] == job7a["run"] and len(recs7) == 2
       and len({r["key"] for r in recs7}) == 2 and all(r["status"] == "done" for r in recs7),
       str((end7a, job7a["state"], n7a, end7b, job7b["state"], job7a.get("run"), job7b.get("run"),
            [(r["key"], r["status"]) for r in recs7])))
    ck("AX8 a PC restart mid-run: the next lane takes the job back and resumes its run -- the settled attempt is not "
       "run again",
       end8 == "finished" and job8["state"] == "finished" and job8.get("recoveries") == 1 and len(keys8) == 2
       and len(set(keys8)) == 2,
       str((end8, job8["state"], job8.get("recoveries"), keys8)))


def _wiring(ck):
    import glob
    import inspect
    import pc_loop as L
    import pc_worker as W
    loop_src = inspect.getsource(L)
    main_src = inspect.getsource(L.main)
    calls = []
    saved = (W._cfg_value, W._config)
    try:
        W._cfg_value = lambda k, d=None: False if k == "arena_remote" else d
        W._config = lambda: calls.append("config") or ("http://site", "tok")
        off = W.arena_lane_main(once=True)
    finally:
        W._cfg_value, W._config = saved
    # the lane says it is busy (want False) while another arena run is alive on the PC
    import ai_arena_remote as R
    sent = []
    R.lane_once(lambda path, body: sent.append(body) or {"job": None}, None, "lane-x",
                busy=lambda: "an arena run from the command line: arena t / smoke", takeover_ok=lambda: False)
    pulls = []
    for f in glob.glob(os.path.join(_ROOT, "ai_*.py")) + [os.path.join(_ROOT, "pc_worker.py")]:
        src = open(f, encoding="utf-8").read()
        pulls += [(os.path.basename(f), e) for e in ("/api/pull", "/api/delete", "/api/create", "/api/copy",
                                                      "/api/push") if e in src]
    js = open(os.path.join(_ROOT, "static", "arenaremote.js"), encoding="utf-8").read()
    html = open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8").read()
    app_js = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    tab = html[html.index('id="tab-ai"'):html.index("<!-- /tab-ai -->")]
    ck("AX9 wiring: pc_loop keeps the lane running and stops it on an update; 'arena_remote': false stops it before it "
       "reads anything; it never claims while another arena run is alive; nothing in Vigil AI's code calls Ollama's "
       "pull, delete, create, copy or push; the page confirms before it authorizes or cancels, posts JSON, and is "
       "mounted on the Vigil AI page",
       "threading.Thread(target=_arena_lane" in main_src and "_stop_arena()" in main_src
       and '"--arena-lane"' in loop_src and off == 0 and not calls
       and sent and sent[0]["want"] is False and sent[0]["takeover"] is False and not pulls
       and js.count("window.confirm(") >= 2 and '"Content-Type": "application/json"' in js
       and 'id="arCard"' in tab and "arenaremote.js" in html and "initArenaRemote" in app_js,
       str((off, calls, sent, pulls)))

def _review4(ck):
    import ai_arena as A
    import ai_arena_remote as R
    tmp = tempfile.mkdtemp(prefix="axr4_")
    saved = (A.SUITE_DIR, R.BEAT_S, R.beat)
    suites, runs, srv = (os.path.join(tmp, x) for x in ("suites", "runs", "srv"))
    for d in (suites, runs, srv):
        os.makedirs(d)
    _mini_suite(suites)
    A.SUITE_DIR = suites
    quiet = {"out": lambda m: None}
    try:
        api = _api_for(srv)
        # S1: the same lane takes back its own job after a last word the site never got
        j1, _ = R.start({"suite": "ax_mini", "cmd": "smoke"}, base=srv)
        c1 = R.claim("lane-A", base=srv)
        R.beat(j1["id"], c1["lease"], {"run": "r-1"}, base=srv)
        again = R.claim("lane-A", takeover=True, base=srv)
        R.control(j1["id"], "cancel", base=srv)
        after_cancel = R.claim("lane-A", takeover=True, base=srv)
        st1 = R.listing(base=srv)["jobs"][0]
        # N1
        leases = [("lease" in j) for j in R.listing(base=srv)["jobs"]]
        # S2: a job whose fields were changed on the way runs nothing on the PC (each scenario its own site store, so
        # one mutation's leftover active job never blocks the next scenario's start)
        srv2 = os.path.join(tmp, "srv2")
        os.makedirs(srv2)
        api2 = _api_for(srv2)
        j2, _ = R.start({"suite": "ax_mini", "cmd": "doctor"}, base=srv2)
        c2 = R.claim("lane-A", base=srv2) or {}
        made = []
        bad = dict(c2, suite="../../etc/x", argv=["../../etc/x", "doctor"])
        end2 = R.run_job(bad, api2, lambda suite: made.append(1), root=runs, **quiet) if c2 else None
        j2s = next((x for x in R.listing(base=srv2)["jobs"] if x["id"] == j2["id"]), {})
        bad_cmd = R.validate({"suite": "ax_mini", "cmd": "packet"})[0]
        # S3 + N2: the marker is held from the claim to the last word; the run id is beaten at the run's start
        srv3 = os.path.join(tmp, "srv3")
        os.makedirs(srv3)
        api = _api_for(srv3)
        j3, _ = R.start({"suite": "ax_mini", "cmd": "smoke"}, base=srv3)
        events, beats = [], []
        R.BEAT_S = 999                            # no periodic beat: only the start's own can carry the run id

        def spy(*a, **kw):
            beats.append((a[2] or {}).get("run") if len(a) > 2 else None)
            return saved[2](*a, **kw)
        R.beat = spy

        @contextlib.contextmanager
        def hold():
            events.append("hold")
            yield
            events.append("release")

        def mk(suite):
            events.append("run")
            return _PCEx(runs, "ok")
        end3 = R.lane_once(api, mk, "lane-A", root=runs, hold=hold, **quiet)
        R.beat = saved[2]
        # S4: a stage beside another arena run refuses; a packet takes only the suite's prompt ids
        ex4 = _PCEx(runs, "ok")
        ex4.arena_others = lambda: [{"kind": "arena", "label": "arena t / smoke", "pid": 1}]
        logs4 = []
        rc4 = A.main(["ax_mini", "smoke"], lambda suite: ex4, log=logs4.append, root=runs)
        s4, sha4 = A.load_suite("ax_mini")
        st4 = A.RunStore.create(s4, sha4, "two", root=runs)
        for a, o in zip(A.plan(s4, "two"), ("self", "forced")):
            st4.append(dict(a, status="done", outcome=o))
        rid4 = os.path.basename(st4.dir)
        pk = A.main(["ax_mini", "packet", rid4, "../../outside"], lambda suite: _PCEx(runs, "ok"), log=lambda m: None,
                    root=runs)
        pk_files = sorted(os.listdir(st4.dir))
        # N3: a cancel already in stops the doctor
        ctl = R._Control({"id": "x", "lease": "y", "cmd": "doctor"}, lambda p, b: {}, root=runs, out=lambda m: None)
        ctl.abort.set()
        exd = R.wrap(_PCEx(runs, "ok"), ctl)
        try:
            A.doctor(A.load_suite("ax_mini")[0], exd.doctor_io, log=lambda m: None)
            doc_stopped = False
        except R.RemoteCancel:
            doc_stopped = True
        # N4: a resumed run's counts come from its own records, through the run's own start event
        ctl4 = R._Control({"id": "x", "lease": "y", "cmd": "resume"}, lambda p, b: {}, root=runs, out=lambda m: None)
        ctl4.event("start", run=rid4, stage="two", planned=2, settled=2)
        counts = ctl4.progress.get("outcomes")
    finally:
        A.SUITE_DIR, R.BEAT_S, R.beat = saved
        shutil.rmtree(tmp, ignore_errors=True)
    keyish = A.scrub_record(["/tmp/axlane_abc/runs/20261209-160413-ax-mini-smoke", "Ab3/xY9/kL2/qR8/zz11aa22bb33cc44dd55ee66"])
    ck("AX10 review 4: a lane takes back its own job whose last word was lost (S1); the PC re-checks a job and runs "
       "nothing from a field off the list (S2); the marker is held from claim to last word (S3); a stage beside another "
       "arena run refuses and a packet takes only the suite's prompts (S4); no lease in the list (N1); the run id is "
       "beaten at the start (N2); a cancel stops the doctor (N3); counts carry over a resume (N4); only rooted paths "
       "escape the scrub (N6)",
       again and again["recovered"] == 1 and after_cancel is None and st1["state"] == "cancelled"
       and not any(leases) and end2 == "refused" and not made and j2s["state"] == "refused" and bad_cmd is None
       and events[0] == "hold" and events[-1] == "release" and "run" in events and end3 == "finished"
       and any(b for b in beats) and rc4 == 2 and any("another arena run" in m for m in logs4) and pk == 2
       and not any(f.startswith("packet") for f in pk_files)
       and doc_stopped and counts == {"self": 1, "forced": 1}
       and keyish[0].startswith("/tmp/") and keyish[1] == "<redacted>",
       str((again, after_cancel, st1["state"], leases, end2, made, j2s["state"], events, end3, beats, rc4, logs4[-1:],
            pk, doc_stopped, counts, keyish)))

def _review5(ck):
    import ai_arena as A
    import ai_arena_remote as R
    tmp = tempfile.mkdtemp(prefix="axr5_")
    saved = A.SUITE_DIR
    suites, runs, srv = (os.path.join(tmp, x) for x in ("suites", "runs", "srv"))
    for d in (suites, runs, srv):
        os.makedirs(d)
    _mini_suite(suites)
    A.SUITE_DIR = suites
    try:
        # N9: no other run at the first look, one by the time this run's marker is held
        ex = _PCEx(runs, "ok")
        looks = iter([[], [{"kind": "arena", "label": "a remote job", "pid": 1}]])
        ex.arena_others = lambda: next(looks, [])
        logs = []
        rc = A.main(["ax_mini", "smoke"], lambda suite: ex, log=logs.append, root=runs)
        left = os.listdir(runs)
        # N12: a job with no argument list (and a command off the list) is refused on the PC
        api = _api_for(srv)
        R.start({"suite": "ax_mini", "cmd": "doctor"}, base=srv)
        orig = R.claim

        def claim_no_argv(*a, **kw):
            out = orig(*a, **kw)
            if out:
                out.pop("argv", None)
                out["cmd"] = "packet"
            return out
        R.claim = claim_no_argv
        try:
            end = R.lane_once(api, lambda suite: _PCEx(runs, "ok"), "lane-A", root=runs, out=lambda m: None)
            crashed = None
        except Exception as e:
            end, crashed = None, repr(e)
        finally:
            R.claim = orig
        st = R.listing(base=srv)["jobs"][0]["state"]
    finally:
        A.SUITE_DIR = saved
        shutil.rmtree(tmp, ignore_errors=True)
    kept = A.scrub_record("see research/data/ai_arena/suites/phaseA_transition_v1.json here")
    ck("AX11 review 5: a run that finds another arena run once its own marker is held stops (both may stop; neither "
       "waits) and leaves no empty run folder (N9); a relative file path is kept by the scrub (N11); a job with no "
       "argument list and a command off the list is refused on the PC, not a crash (N12)",
       rc == 2 and any("started on this PC meanwhile" in m for m in logs) and left == [] and not ex.works
       and kept.endswith("phaseA_transition_v1.json here") and crashed is None and end == "refused"
       and st == "refused",
       str((rc, logs[-1:], left, ex.works, kept, crashed, end, st)))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
