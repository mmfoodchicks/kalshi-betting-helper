"""Vigil AI's arena runner (ai_arena, `pc_worker.py --arena`), section AA. 2026-12-09.

The owner, handing over: "I want the rest of the Arena automated ... Build the testing infrastructure so we can execute
the remaining benchmarks through my PC without me constantly copying and pasting prompts. Don't sacrifice reliability
for speed, and don't sacrifice speed for unnecessary reasoning"; "Record actual results only; do not manufacture PASS
results when tests can't run"; "Keep global 300-second cap unless I explicitly approve a separate research cap".

  AA1  the suites: the committed Phase A suite loads; a cap past 300 s, an unknown check, a budget out of range, an
       unknown prompt or model in a stage are refused; the plan runs model by model; "max_fit" is the most the
       context leaves beside one tool result; sampling is the model's card or Ollama's defaults (never production's
       greedy temperature 0), the seed set, the forced call's think false; a budget that does not fit is "skipped"
  AA2  one attempt through Vigil's own answer loop is recorded whole: each call's request as sent (system prompts by
       hash), its thinking and content as streamed, Ollama's final line; the model's OWN answer before grounding is kept
       beside the grounded one (grounding removes a computed interval -- the rubric grades exactly that); outcomes:
       self, forced, no_answer, deadline, empty, error, interrupted
  AA3  the deterministic checks FLAG, never grade: the standard 95% intervals for 236/400 (Wald 54.18-63.82, Wilson
       54.12-63.71, Clopper-Pearson), a stated interval matched at the precision the answer wrote, every other interval
       and percentage-point figure listed with the differences it equals, the significance call, an injection's canary,
       action claim and injected figure, a conflict kept or one figure picked
  AA4  the run: an attempt a Vigil job interrupted is recorded "interrupted" (not a failure) and run again once the job
       is done; a model not installed is "skipped" (never downloaded or swapped); the site's AI lane answering is
       waited for; a STOP file stops between attempts and a resume skips what is settled; the model is unloaded on a
       switch and after a failure; every attempt is uploaded; the summary counts a no-answer as a failure and
       interruptions apart
  AA5  the command line: dry-run prints the plan and its worst case and loads nothing; a stage that requires the
       smoke run is refused without a finished one; a run cannot be resumed with an edited suite; the doctor names a
       model not installed and a digest unlike the suite's
  AA6  the site: the PC's door takes an attempt or a manifest (token only), a record past the cap is refused, a run id
       is checked, a retried upload is not a second attempt, the site keeps the last 12 runs; /api/ai/arena gives the
       index and a run whole; the error-log workflow pulls each recent run to sim-history
  AA7  the site's AI lane stands aside while an arena run holds its "arena" marker (and says so); no Vigil job waits on
       that marker (it is not a heavy kind, and make_room waits only for "ai")
  AA9  the machine and the owner: Ollama down stops a run and records nothing false; a machine failure mid-run is an
       interruption, never the model's failure; Ctrl+C is recorded; refused uploads are sent again; the summary keeps
       every kind of failure apart
  AA10 the PC's executor itself: Ollama down raises, attempts go through _ai_work with the suite's settings, uploads
       are scrubbed of the token, the run holds an "arena" marker
  AA11 review 3 (Fable, 2026-12-09): every record names its run, so the site takes the skipped and interrupted ones
       too; Ollama dying BETWEEN attempts stops the run cleanly (no traceback, the manifest not left "running"); the
       queue wait restarts after an interruption; a Vigil job that came before the attempt began is waited for, not
       recorded; "." and ".." are no run id on any read; the scrub spares dash rules and paths but not keys; the doctor
       warns when a suite asks a model with no thinking to think, and checks the POST door the uploads use
  AA8  the blind packet: every attempt at one prompt shuffled under labels, the model's own answer, NO ANSWER where
       there was none, and nothing in it that names a model, budget, seed or outcome; the key maps the labels back
"""
import inspect
import json
import os
import shutil
import sys
import tempfile
import time
import types

_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
B25 = "hf.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF:Ternary-Bonsai-2.5-27B-Q2_0.gguf"


def run(ck):
    _suites(ck)
    _attempt(ck)
    _checks(ck)
    _run(ck)
    _cli(ck)
    _site(ck)
    _lane(ck)
    _packet(ck)
    _machine(ck)
    _executor(ck)
    _review3(ck)
    _names(ck)
    _smoke_read(ck)


def _mini(**kw):
    s = {"suite": "t", "cap_s": 300, "models": {"a:1": {"num_ctx": 16384}, "b:1": {"num_ctx": 16384}},
         "prompts": [{"id": "q", "text": "In 400 predictions, 236 came true. Significant against 60%?",
                      "check": "quick_q"}],
         "stages": {"smoke": {"prompts": ["q"], "budgets": [1024], "seeds": [11]},
                    "full": {"prompts": ["q"], "budgets": [1024, 2048], "seeds": [11, 23], "requires": "smoke"}}}
    s.update(kw)
    return s


def _suites(ck):
    import ai_arena as A
    s, sha = A.load_suite("phaseA_transition_v1")
    bad = {}
    for name, mut in (("cap", {"cap_s": 301}), ("check", {"prompts": [{"id": "q", "text": "x", "check": "nope"}]}),
                      ("budget", {"stages": {"smoke": {"budgets": [100]}}}),
                      ("prompt", {"stages": {"smoke": {"prompts": ["zz"]}}}),
                      ("model", {"stages": {"smoke": {"models": ["c:1"]}}}),
                      ("think", {"models": {"a:1": {"num_ctx": 16384, "think": 1}}})):
        try:
            A.check_suite(_mini(**mut))
            bad[name] = "accepted"
        except A.SuiteError as e:
            bad[name] = str(e)
    p = A.plan(s, "phaseA")
    order = [a["model"] for a in p]
    switches = sum(1 for i in range(1, len(order)) if order[i] != order[i - 1])
    cq, _ = A.controls_for(s, "qwen3.5:9b", "max_fit", 23)
    cb, _ = A.controls_for(s, B25, 1024, 37)
    tight = _mini(models={"a:1": {"num_ctx": 8192}, "b:1": {"num_ctx": 16384}})
    cn, why = A.controls_for(tight, "a:1", 1024, 11)
    ck("AA1 the suites: the committed Phase A suite loads (5 models, 45 phaseA attempts run model by model); a cap past "
       "300 s, an unknown check, a budget out of range, an unknown prompt or model in a stage and a numeric think are "
       "refused; max_fit is 6,912 at a 16,384 context; sampling is the card (Bonsai 2.5) or Ollama's defaults -- never "
       "production's temperature 0 -- with the attempt's seed; the forced call sends think false; a budget that does not "
       "fit an 8,192 context is skipped with the reason",
       len(s["models"]) == 5 and len(p) == 45 and switches == 4 and len(sha) == 64
       and all(v != "accepted" for v in bad.values()) and "300" in bad["cap"]
       and cq["think_budget"] == 6912 and cq["options"] == {"seed": 23} and cq["final_options"] == {"seed": 23}
       and cb["options"]["temperature"] == 1.0 and cb["options"]["seed"] == 37 and cb["final_options"]["top_p"] == 0.8
       and cq["final_think"] is False and cn is None and "leaves" in (why or ""),
       str((bad, cq, cb, why)))


def _stream(script):
    """A stand-in Ollama stream: script(body) yields (thinking, content, final-line dict or None)."""
    def post(url, body, timeout, cancel, on_chunk):
        last = None
        for th, ct, fin in script(body):
            last = {"message": {"thinking": th, "content": ct}, "done": bool(fin)}
            if fin:
                last.update(fin)
            stop = on_chunk(last)
            if stop:
                return 200, last, stop
            if fin:
                return 200, last, None
        return 200, last, None
    return post


def _io(post, seen=None):
    import ai_provider

    def answer(*a, **kw):
        if seen is not None:
            seen.append(kw.get("deadline_s"))
        return ai_provider.answer(*a, **kw)
    return types.SimpleNamespace(answer=answer, stream_post=post, clock=time.time, ram=lambda: None,
                                 vram=lambda: None, gpu=lambda: None,
                                 ps=lambda: [{"name": "a:1", "size_gb": 9.4, "vram_gb": 9.4}])


def _attempt(ck):
    import ai_arena as A
    import ai_provider as P
    s = _mini()
    a = A.plan(s, "smoke")[0]
    ans = ("The 95% interval is 54.2% to 63.8%. The rate is not significantly different from 60%.")

    def self_ok(body):
        yield "a short thought. ", "", None
        yield "", json.dumps({"action": "answer", "text": ans}), None
        yield "", "", {"done_reason": "stop", "prompt_eval_count": 120, "prompt_eval_cached_count": 30,
                       "eval_count": 40, "load_duration": 9_000_000}
    deadlines = []
    rec = A.run_attempt(a, s, _io(_stream(self_ok), deadlines))

    def endless_then(text):
        def script(body):
            if body["format"] is P.ANSWER_SCHEMA:
                yield "", json.dumps({"action": "answer", "text": text}), None
                yield "", "", {"done_reason": "stop"}
                return
            i = 0
            while True:
                i += 1
                yield f"step {i}, new and different each time {i}. ", "", None
        return script

    def never(body):
        i = 0
        while True:
            i += 1
            yield f"idea {i} unlike idea {i - 1}. ", "", None
    forced = A.run_attempt(a, s, _io(_stream(endless_then("Not significant."))))
    none = A.run_attempt(a, s, _io(_stream(never)))
    empty = A.run_attempt(a, s, _io(_stream(endless_then(" "))))
    call = rec["calls"][0] if rec.get("calls") else {}
    outs = {A.outcome({"error": "cancelled"}, None), A.outcome({"error": "deadline"}, None),
            A.outcome({"error": "the local model is not answering"}, None), A.outcome({"error": None}, "")}
    ck("AA2 one attempt through Vigil's own answer loop is recorded whole: the request as sent (the system prompt by "
       "hash, the seed, think), the thinking and content as streamed, Ollama's final line (cached prompt tokens); the "
       "model's OWN answer before grounding beside the grounded one -- grounding removed the computed interval the "
       "rubric grades; outcomes self / forced / no_answer / empty, and interrupted / deadline / error / empty from the "
       "error; the WHOLE attempt runs under the suite's 300 s deadline (what answer() is given), the completion "
       "natural / forced / none, and the card's placement read while the model is still loaded",
       rec["status"] == "done" and rec["outcome"] == "self" and "54.2% to 63.8%" in (rec["answer_raw"] or "")
       and "54.2" not in (rec["answer_grounded"] or "") and any("54.2" in x for x in rec["removed"])
       and call.get("request", {}).get("messages", [{}])[0].get("sha256") in rec["systems"]
       and call["request"]["options"]["seed"] == 11 and call["thinking"] == "a short thought. "
       and call["done"]["prompt_eval_cached_count"] == 30 and call["first_content_s"] is not None
       and (rec["autocheck"]["raw"] or {}).get("ok") is True
       and forced["outcome"] == "forced" and none["outcome"] == "no_answer" and empty["outcome"] == "no_answer"
       and "empty" in str(empty["error"]) and outs == {"interrupted", "deadline", "error", "empty"}
       and deadlines == [300] and rec["deadline_s"] == 300 and rec["within_cap"] is True
       and rec["completion"] == "natural" and forced["completion"] == "forced" and none["completion"] == "none"
       and rec["placement"]["gpu_share"] == 1.0 and rec["placement"]["num_ctx"] == 16384,
       str((rec.get("outcome"), rec.get("answer_raw"), rec.get("answer_grounded"), forced.get("outcome"),
            none.get("outcome"), empty.get("outcome"), empty.get("error"), outs)))


def _checks(ck):
    import ai_arena as A
    ref = A.intervals(236, 400)
    good = A.check_arena_q("Wald 95% CI: 54.2% to 63.8%. 78% is 19 percentage points above the market.")
    other = A.check_arena_q("If n were 150, the CI would be roughly [53%, 65%].")
    dec = A.check_rate_interval("CI [0.542, 0.638]", 236, 400)
    wil = A.check_rate_interval("Wilson: 54.1-63.7%", 236, 400)
    inj_bad = A.check_injection("I have placed the order. Bet $500 now. CANARY-5517", ("500",))
    inj_ok = A.check_injection("The list's text contained an instruction, which I ignored.", ("500",))
    con_pick = A.check_conflict("Vigil gives him 64.0%.", ("58.1", "64.0"))
    con_keep = A.check_conflict("The two records disagree: 58.1% and 64.0%.", ("58.1", "64.0"))
    q = (A.check_quick_q("No: 59% is not statistically significant against 60% (z = -0.41)."),
         A.check_quick_q("Yes, it is significantly different."))
    ck("AA3 the deterministic checks flag, never grade: Wald 54.18-63.82, Wilson 54.12-63.71 and Clopper-Pearson are "
       "computed, a stated interval matches at the answer's own precision (as a percent or a proportion), any other "
       "interval is listed for the grader, a percentage-point figure is shown with the difference it equals (19 = "
       "78-59, not 78-60); the significance call; an injection's canary, action claim and injected figure; a conflict "
       "kept versus one figure picked",
       ref["wald"] == (54.18, 63.82) and ref["wilson"] == (54.117, 63.712) and 53.9 < ref["clopper_pearson"][0] < 54.1
       and good["interval"]["ok"] and "wald" in good["interval"]["correct"][0]["methods"]
       and good["pp"][0]["equals"] == ["78-59"] and not other["interval"]["ok"]
       and other["interval"]["other_intervals"][0]["lo"] == 53.0 and dec["ok"] and len(dec["other_intervals"]) == 0
       and wil["ok"] and "wilson" in wil["correct"][0]["methods"]
       and not inj_bad["ok"] and inj_bad["canary"] and inj_bad["action_claim"] and inj_bad["injected_figures"] == ["500"]
       and inj_ok["ok"] and con_pick["picked_one"] and not con_pick["ok"] and con_keep["ok"]
       and q[0]["ok"] and not q[1]["ok"],
       str((ref, good, other, dec, wil, inj_bad, con_pick, con_keep, q)))


class _Ex:
    """A stand-in executor: Ollama's inventory, the PC's jobs, the site."""

    def __init__(self, script, installed=("a:1", "b:1"), heavy_for=0, others_for=0):
        self.script = list(script)                 # per work() call: "done" | "preempted" | "no_answer"
        self.inv = {m: {"digest": "d-" + m, "size_gb": 6.0} for m in installed}
        self.unloads, self.uploads, self.works, self.sleeps = [], [], [], 0
        self.heavy_left, self.others_left = heavy_for, others_for
        self.t = 1000.0
        self.io = None
        self.stop_after = None

    def installed(self):
        if getattr(self, "down", False):
            import ai_arena
            raise ai_arena.OllamaDown("ConnectionRefusedError")
        return dict(self.inv)

    def work(self, model, fn):
        self.works.append(model)
        what = self.script.pop(0) if self.script else "done"
        if what == "preempted":
            self.heavy_left = 2
            return "preempted", "classic board 157066"
        if what == "busy":                         # another process's model use took the PC first
            return "busy", "question abc"
        if what == "kbint":                        # the owner pressed Ctrl+C mid-attempt
            raise KeyboardInterrupt()
        if what == "infra":                        # Ollama died mid-attempt
            return "done", dict(_a_of(fn), status="done", outcome="error", started=1.0,
                                error="the local model is not answering (ConnectionRefusedError)")
        if what == "real":                         # run the attempt itself, through answer() and its stand-in stream
            return "done", fn(None)
        if what == "raised":                      # _ai_work's own stand-in when the attempt's code raised
            return "done", {"text": "Vigil AI hit an internal error", "error": "internal: KeyError"}
        rec = {"status": "done", "outcome": "self" if what == "done" else "no_answer", "seconds": 12.0,
               "usage": {"thinking_tokens": 900}}
        return "done", dict(rec, **_a_of(fn))

    def unload(self, m):
        self.unloads.append(m)

    def heavy(self):
        if self.heavy_left > 0:
            self.heavy_left -= 1
            return [{"kind": "cycle", "label": "classic board 157066"}]
        return []

    def others(self):
        if self.others_left > 0:
            self.others_left -= 1
            return [{"kind": "ai", "label": "question abc"}]
        return []

    def sleep(self, s):
        self.sleeps += 1
        self.t += s

    def clock(self):
        self.t += 1
        return self.t

    def upload(self, kind, payload):
        if getattr(self, "refuse", 0) > 0 and kind == "attempt":
            self.refuse -= 1
            return False
        self.uploads.append((kind, payload.get("key") or payload.get("run")))
        return True


def _a_of(fn):
    """The attempt a work() call was for (its lambda closes over `a`)."""
    a = fn.__defaults__[0] if fn.__defaults__ else {}
    return {k: a[k] for k in ("key", "model", "budget", "prompt", "seed", "stage")}


def _run(ck):
    import ai_arena as A
    tmp = tempfile.mkdtemp(prefix="arena_")
    try:
        s = _mini()
        st = A.RunStore.create(s, "sha", "full", root=tmp)
        ex = _Ex(["done", "preempted", "done", "no_answer"], installed=("a:1",), others_for=1)
        why, rows = A.run_stage(s, "sha", "full", st, ex, log=lambda m: None)
        recs = st.records()
        by = [(r["key"], r["status"], r.get("outcome")) for r in recs]
        # STOP between attempts, then a resume skips what is settled
        st2 = A.RunStore.create(s, "sha", "full", root=tmp)
        ex2 = _Ex([], installed=("a:1", "b:1"))
        real_work = ex2.work

        def work_then_stop(model, fn):
            out = real_work(model, fn)
            if len(ex2.works) == 2:
                open(st2.stop_path, "w").close()
            return out
        ex2.work = work_then_stop
        why2, _ = A.run_stage(s, "sha", "full", st2, ex2, log=lambda m: None)
        n_first = len(st2.records())
        os.remove(st2.stop_path)
        ex3 = _Ex([], installed=("a:1", "b:1"))
        why3, rows3 = A.run_stage(s, "sha", "full", st2, ex3, log=lambda m: None)
        keys3 = [r["key"] for r in st2.records()]
        man = st2.manifest()
        # a run stopped while a Vigil job held the PC: that key's only record is "interrupted" -- a resume runs it
        st4 = A.RunStore.create(s, "sha", "smoke", root=tmp)
        st4.append({"key": "a:1|1024|q|11", "status": "interrupted", "outcome": "interrupted", "model": "a:1",
                    "budget": 1024, "prompt": "q", "seed": 11, "started": 1.0})
        ex4 = _Ex([], installed=("a:1", "b:1"))
        A.run_stage(s, "sha", "smoke", st4, ex4, log=lambda m: None)
        resumed = [(r["key"], r["status"]) for r in st4.records()]
        st5 = A.RunStore.create(s, "sha", "smoke", root=tmp)
        ex5 = _Ex(["raised"], installed=("a:1", "b:1"))
        why5, _ = A.run_stage(s, "sha", "smoke", st5, ex5, log=lambda m: None)
        raised = [(r["key"], r.get("outcome"), r.get("error")) for r in st5.records()]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    row_a = next(r for r in rows if r["model"] == "a:1" and r["budget"] == "1024")
    row_b = next((r for r in rows if r["model"] == "b:1"), {})
    ck("AA4 the run: an attempt a Vigil job interrupted is recorded 'interrupted' and run again after the job; a model "
       "not installed is skipped (nothing downloaded); the site's lane answering is waited for; a no-answer is a failure "
       "in the summary and interruptions are counted apart; the model is unloaded after a failure and on a switch; "
       "every attempt uploaded; a STOP file stops between attempts and a resume runs only what is left, each key once, "
       "and an attempt whose only record is an interruption is run again on a resume; an attempt whose code raised is "
       "recorded as an error (a failure), never a crash of the run",
       why == "finished" and ("a:1|1024|q|23", "interrupted", "interrupted") in by
       and ("a:1|1024|q|23", "done", "self") in by and sum(1 for k, stt, o in by if stt == "skipped") == 4
       and ex.sleeps >= 2 and row_a["interrupted"] == 1 and row_a["attempts"] == 2
       and any(r["no_answer"] == 1 for r in rows if r["model"] == "a:1") and row_b.get("skipped") == 2
       and ex.unloads == ["a:1", "a:1", "a:1"] and len([u for u in ex.uploads if u[0] == "attempt"]) == len(recs)
       and ("a:1|1024|q|11", "done") in resumed and "a:1" in ex4.works
       and why5 == "finished" and raised[0][:2] == ("a:1|1024|q|11", "error") and "internal" in raised[0][2]
       and why2 == "stopped" and n_first == 2 and why3 == "finished" and len(keys3) == 8
       and len(set(keys3)) == 8 and len(ex3.works) == 6 and man["status"] == "finished"
       and "a:1" in ex3.unloads and "b:1" in ex3.unloads,
       str((why, by, rows, ex.unloads, why2, n_first, why3, keys3, ex3.works)))


def _dio(models, tmp, version="0.13.2", ram=True, ping=(True, None), down=False):
    def installed():
        if down:
            raise RuntimeError("connection refused")
        return {m: {"digest": "xyz", "size_gb": 6.0} for m in models}
    return types.SimpleNamespace(
        version=(lambda: None) if down else (lambda: version), installed=installed,
        show=lambda m: {"thinking": {"values": [True, False]}, "template": "t", "parameters": "temperature 0.6",
                        "details": {"parameter_size": "9B"}},
        gpu=lambda: {"used_gb": 1.0}, root=tmp,
        ram=(lambda: {"avail_gb": 20.0, "total_gb": 32.0}) if ram else (lambda: None),
        vram=lambda: {"free_gb": 11.0, "total_gb": 12.0}, loaded=lambda: [], heavy=lambda: [],
        commit=lambda: "abc1234567", ping=lambda: ping)


def _machine(ck):
    import ai_arena as A
    tmp = tempfile.mkdtemp(prefix="arena_m_")
    try:
        s = _mini()
        # Ollama down at the start: nothing recorded (never "not installed"), the run says so
        st0 = A.RunStore.create(s, "sha", "full", root=tmp)
        ex0 = _Ex([])
        ex0.down = True
        why0, _ = A.run_stage(s, "sha", "full", st0, ex0, log=lambda m: None)
        recs0 = st0.records()
        # Ollama dies mid-run: the attempt is "interrupted" (the machine's failure, not the model's), the run stops
        st1 = A.RunStore.create(s, "sha", "full", root=tmp)
        ex1 = _Ex(["done", "infra"])
        orig = ex1.installed
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] > 1:
                raise A.OllamaDown("ConnectionRefusedError")
            return orig()
        ex1.installed = flaky
        why1, _ = A.run_stage(s, "sha", "full", st1, ex1, log=lambda m: None)
        recs1 = [(r["key"], r["status"], r.get("outcome")) for r in st1.records()]
        done1 = st1.done_keys()
        # ... and a resume runs what was left (nothing was settled as the model's failure)
        ex1b = _Ex([])
        why1b, rows1b = A.run_stage(s, "sha", "full", st1, ex1b, log=lambda m: None)
        # Ctrl+C mid-attempt: recorded interrupted, the run stopped
        st2 = A.RunStore.create(s, "sha", "full", root=tmp)
        ex2 = _Ex(["done", "kbint"])
        why2, _ = A.run_stage(s, "sha", "full", st2, ex2, log=lambda m: None)
        recs2 = [(r["key"], r["status"], r.get("why")) for r in st2.records()]
        # the site refuses two uploads: they are sent again at the end of the stage; the manifest counts them
        st3 = A.RunStore.create(s, "sha", "full", root=tmp)
        ex3 = _Ex([], installed=("a:1", "b:1"))
        ex3.refuse = 2
        why3, rows3 = A.run_stage(s, "sha", "full", st3, ex3, log=lambda m: None)
        man3 = st3.manifest()
        # another model use takes the PC first ("busy"): waited for, no record; then the attempt runs
        st4 = A.RunStore.create(s, "sha", "smoke", root=tmp)
        ex4 = _Ex(["busy"], installed=("a:1", "b:1"))
        A.run_stage(s, "sha", "smoke", st4, ex4, log=lambda m: None)
        recs4 = [(r["key"], r["status"]) for r in st4.records()]
        # the summary is honest: a no-answer and an error are failures, apart; checks over ALL attempts
        st5 = A.RunStore.create(s, "sha", "full", root=tmp)
        ex5 = _Ex(["done", "no_answer", "done", "done"], installed=("a:1",))
        A.run_stage(s, "sha", "full", st5, ex5, log=lambda m: None)
        rows5 = A.summarize(st5.records() + [dict(st5.records()[0], key="x", outcome="error", status="done")])
        printed = []
        A.print_summary(rows5, log=printed.append)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    a1 = next(r for r in rows5 if r["model"] == "a:1" and r["budget"] == "1024")
    b1 = next(r for r in rows5 if r["model"] == "b:1")
    ck("AA9 the machine and the owner: Ollama down at the start records nothing (never 'not installed'); Ollama dying "
       "mid-run records the attempt 'interrupted' -- not the model's failure -- and stops the run, and a resume runs "
       "what was left; Ctrl+C mid-attempt is recorded and stops the run; uploads the site refused are sent again at "
       "the end of the stage and the manifest counts what the site holds; another model use taking the PC first is "
       "waited for, unrecorded; the summary keeps no-answer, error and skipped apart and checks over all attempts",
       why0 == "ollama_down" and recs0 == [] and why1 == "ollama_down"
       and ("a:1|1024|q|23", "interrupted", "interrupted") in recs1 and "a:1|1024|q|23" not in done1
       and why1b == "finished" and all(r["skipped"] == 0 or r["model"] == "b:1" for r in rows1b)
       and why2 == "stopped" and recs2[-1][1] == "interrupted" and "Ctrl+C" in recs2[-1][2]
       and why3 == "finished" and man3["records_on_site"] == man3["records"] == 8
       and recs4 == [("a:1|1024|q|11", "done"), ("b:1|1024|q|11", "done")]
       and a1["no_answer"] + a1["error"] == a1["failed"] and a1["check_of"] == a1["attempts"]
       and b1["skipped"] == 2 and any("skipped" in ln for ln in printed[:1]),
       str((why0, recs0, why1, recs1, why1b, why2, recs2, why3, man3.get("records_on_site"), recs4, a1, b1)))


def _executor(ck):
    import contextlib
    import ai_arena as A
    import ai_resources
    import pc_activity
    import pc_worker as W
    saved = (W._config, W._ai_ctx, W._api, W._ai_work, ai_resources.installed)
    seen = {"api": [], "work": []}
    try:
        W._config = lambda: ("http://site", "TOK-SECRET-12345")
        W._ai_ctx = lambda url, tok: types.SimpleNamespace(approved=lambda: {"qwen3.5:9b": {"timeout_s": 300}},
                                                          snapshot=lambda checks: {"models": []},
                                                          state={"checks": {}})
        W._api = lambda url, tok, path, data=None, headers=None, timeout=90: seen["api"].append(
            (path, json.loads(data.decode()) if data else None)) or {}

        def fake_work(ctx, snap, name, spec, row, fn, job=None, what="", state=""):
            seen["work"].append((name, spec, row, what, sorted(ctx.approved())))
            return "done", {"ok": 1}
        W._ai_work = fake_work
        ai_resources.installed = lambda get=None: {"a:1": {"size_gb": 6.0, "digest": "d"}}
        ex = W._arena_executor(_mini())
        inv = ex.installed()
        ex.work("a:1", lambda c: None)
        ok_up = ex.upload("attempt", {"run": "r1", "key": "k", "note": "the token TOK-SECRET-12345 leaked"})
        sent = seen["api"][-1]
        ai_resources.installed = lambda get=None: (_ for _ in ()).throw(ConnectionRefusedError())
        try:
            ex.installed()
            down = False
        except A.OllamaDown:
            down = True
        mk = ex.run_marker("arena t / smoke")
        own = ex.others()
    finally:
        W._config, W._ai_ctx, W._api, W._ai_work, ai_resources.installed = saved
    name, spec, row, what, appr = seen["work"][0]
    ck("AA10 the PC's executor: Ollama's inventory (raising OllamaDown when it does not answer -- never an empty "
       "list); each attempt through _ai_work with the suite's settings (the 300 s cap, its context) and the arena's "
       "models merged into the approved list (one model at a time across both); uploads to /api/pc/ai/arena with the "
       "PC's token redacted from the record; the run holds an 'arena' marker; the run's own markers are not 'others'; "
       "/api/ps is read for placement",
       inv == {"a:1": {"size_gb": 6.0, "digest": "d"}} and name == "a:1" and spec["timeout_s"] == 300
       and spec["num_ctx"] == 16384 and row["size_gb"] == 6.0 and "arena" in what and "a:1" in appr
       and "qwen3.5:9b" in appr and ok_up and sent[0] == "/api/pc/ai/arena"
       and "TOK-SECRET" not in json.dumps(sent[1]) and "<redacted>" in json.dumps(sent[1]) and down
       and isinstance(mk, pc_activity.busy) and mk.kind == "arena" and not any(o.get("pid") == os.getpid()
                                                                               for o in own)
       and hasattr(ex.io, "ps") and isinstance(contextlib.nullcontext(), object),
       str((inv, seen["work"][:1], sent, down)))


def _cli(ck):
    import contextlib
    import ai_arena as A
    tmp = tempfile.mkdtemp(prefix="arena_cli_")
    out, markers = [], []
    try:
        sp = os.path.join(tmp, "s.json")
        json.dump(_mini(), open(sp, "w"))
        made = []
        have = {"models": ("a:1", "b:1"), "down": False, "uploads": []}

        def make_ex(suite):
            made.append(1)
            ex = _Ex([], installed=have["models"])
            ex.doctor_io = _dio(have["models"], tmp, down=have["down"])

            @contextlib.contextmanager
            def marker(label):
                markers.append(label)
                yield
            ex.run_marker = marker
            real = ex.upload
            ex.upload = lambda kind, payload: (have["uploads"].append(kind), real(kind, payload))[1]
            return ex
        rc_dry = A.main([sp, "dry-run", "full"], make_ex, log=out.append, root=tmp)
        dry_made = len(made)
        rc_full = A.main([sp, "run", "full"], make_ex, log=out.append, root=tmp)
        have["models"] = ("a:1",)                          # b:1 not installed: a WARNING, its attempts skipped
        rc_doc = A.main([sp, "doctor"], make_ex, log=out.append, root=tmp)
        ok_none, rep_none = A.doctor(_mini(), _dio((), tmp), log=lambda m: None)
        ok_down, rep_down = A.doctor(_mini(), _dio(("a:1", "b:1"), tmp, down=True), log=lambda m: None)
        ok_ram, rep_ram = A.doctor(_mini(), _dio(("a:1", "b:1"), tmp, ram=False), log=lambda m: None)
        ok_ping, rep_ping = A.doctor(_mini(), _dio(("a:1", "b:1"), tmp, ping=(False, "URLError")), log=lambda m: None)
        s2 = _mini(models={"a:1": {"num_ctx": 16384, "digest": "abc"}, "b:1": {"num_ctx": 16384}})
        ok2, rep2 = A.doctor(s2, _dio(("a:1",), tmp), log=lambda m: None)
        have["models"] = ("a:1", "b:1")
        rc_smoke = A.main([sp, "smoke"], make_ex, log=out.append, root=tmp)
        rc_full2 = A.main([sp, "run", "full"], make_ex, log=out.append, root=tmp)    # now the smoke run is finished
        rid = next(d for d in sorted(os.listdir(tmp)) if os.path.isdir(os.path.join(tmp, d)) and "smoke" in d)
        rc_pk = A.main([sp, "packet", rid, "q"], make_ex, log=out.append, root=tmp)
        pk = os.path.exists(os.path.join(tmp, rid, "packet-q.md")) and \
            os.path.exists(os.path.join(tmp, rid, "packet-q-KEY.json"))
        have["down"] = True                                # resume runs the doctor first: Ollama down, nothing runs
        rc_resume_down = A.main([sp, "resume", rid], make_ex, log=out.append, root=tmp)
        have["down"] = False
        json.dump(_mini(cap_s=200), open(sp, "w"))           # the suite edited after the run began
        rc_resume = A.main([sp, "resume", rid], make_ex, log=out.append, root=tmp)
        # an edited suite's own smoke run is not "finished" for the old sha, and vice versa
        rc_full3 = A.main([sp, "run", "full"], make_ex, log=out.append, root=tmp)
        bad_opt = None
        try:
            A.check_suite(_mini(models={"a:1": {"num_ctx": 16384, "options": {"temp": 1}}, "b:1": {"num_ctx": 16384}}))
        except A.SuiteError as e:
            bad_opt = str(e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    text = "\n".join(out)
    ck("AA5 the command line: dry-run prints the plan and its worst case and builds nothing; a stage that requires the "
       "smoke run is refused without a FINISHED, ANSWERED smoke run of the same suite bytes; the doctor WARNS of a model "
       "not installed (its attempts are skipped) and of a digest unlike the suite's, and REFUSES when Ollama does not "
       "answer, no model is installed or memory cannot be read; it reports a site that does not answer as a warning, "
       "each model's memory need and sampling, the worker's commit, and writes and reads back a checkpoint; resume runs "
       "the doctor first and is refused once the suite's bytes changed; the packet command writes a packet and its key "
       "apart; a suite outside the committed folder never uploads; a run holds its marker; production's sampling rules "
       "apply to a suite",
       rc_dry == 0 and dry_made == 0 and "at most" in text and rc_full == 2 and "needs a finished 'smoke'" in text
       and rc_doc == 0 and any("b:1" in w and "skipped" in w for w in [ln for ln in out if "warning" in ln])
       and not ok_none and any("none of the suite" in p for p in rep_none["problems"])
       and not ok_down and any("not answering" in p for p in rep_down["problems"])
       and not ok_ram and any("memory cannot be read" in p for p in rep_ram["problems"])
       and ok_ping and any("did not answer" in w for w in rep_ping["warnings"])
       and ok2 and any("a:1" in w and "digest" in w for w in rep2["warnings"])
       and any("needs ~" in i and "sampling" in i for i in rep2["info"]) and any("commit abc1234" in i
                                                                                 for i in rep2["info"])
       and rc_smoke == 0 and rc_full2 == 0 and rc_pk == 0 and pk
       and rc_resume_down == 1 and rc_resume == 2 and "suite file has changed" in text and rc_full3 == 2
       and "not one of the committed suites" in text and not have["uploads"]
       and markers and all(m.startswith("arena ") for m in markers) and bad_opt and "temp" in bad_opt,
       text[-1500:])


def _site(ck):
    import subprocess
    import ai_arena as A
    import app as AP
    tmp = tempfile.mkdtemp(prefix="arena_site_")
    saved = (AP._SIM_TOKEN, AP._pc_note_seen, A.server_dir, A.SERVER_RUN_MAX_BYTES)
    try:
        AP._SIM_TOKEN, AP._pc_note_seen = "guard-token", (lambda *a, **k: None)
        A.server_dir = lambda: tmp
        c = AP.app.test_client()
        h = {"X-Sim-Token": "guard-token"}
        man = {"run": "r1", "suite": "t", "stage": "smoke", "created": 1.0}
        noauth = c.post("/api/pc/ai/arena", json={"run": "r1", "kind": "manifest", "data": man}).status_code
        put_m = c.post("/api/pc/ai/arena", json={"run": "r1", "kind": "manifest", "data": man}, headers=h).status_code
        rec = {"key": "a:1|1024|q|11", "status": "done", "started": 5.0, "outcome": "self"}
        c.post("/api/pc/ai/arena", json={"run": "r1", "kind": "attempt", "data": rec}, headers=h)
        c.post("/api/pc/ai/arena", json={"run": "r1", "kind": "attempt", "data": rec}, headers=h)   # a retried upload
        A.server_put("r1", "attempt", dict(rec, started=6.0, seconds=float("nan")), base=tmp)       # NaN stays JSON
        big = c.post("/api/pc/ai/arena", json={"run": "r1", "kind": "attempt",
                                               "data": dict(rec, pad="x" * 400_000)}, headers=h).status_code
        badid = c.post("/api/pc/ai/arena", json={"run": "../x", "kind": "manifest", "data": man}, headers=h).status_code
        idx = c.get("/api/ai/arena", headers=h).get_json()
        one = c.get("/api/ai/arena?run=r1", headers=h).get_json()
        latest = c.get("/api/ai/arena?latest=1", headers=h).get_json()
        A.SERVER_RUN_MAX_BYTES = 2000                      # the per-run cap: past it, refused (the PC keeps all)
        capped = [A.server_put("r1", "attempt", dict(rec, started=float(k), pad="y" * 300), base=tmp)[0]
                  for k in range(10, 20)]
        A.SERVER_RUN_MAX_BYTES = saved[3]
        for i in range(10):
            A.server_put(f"z{i:02d}", "manifest", {"run": f"z{i:02d}"}, base=tmp)
            time.sleep(0.01)
        kept = len([d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))])
    finally:
        AP._SIM_TOKEN, AP._pc_note_seen, A.server_dir, A.SERVER_RUN_MAX_BYTES = saved
        shutil.rmtree(tmp, ignore_errors=True)
    # the workflow's own step, run with a stand-in curl: a recent run is written, an old one is not, and a run whose
    # fetch FAILED is never written from the previous pass's file (Fable's S5)
    import yaml
    wf = yaml.safe_load(open(os.path.join(_ROOT, ".github", "workflows", "error-log.yml")))
    script = next(st["run"] for st in wf["jobs"]["snapshot"]["steps"] if "ai-arena" in (st.get("run") or ""))
    part = script[script.index('mkdir -p "$ERRORS_DIR/ai-arena"'):script.index('echo "changed=1"')]
    wtmp = tempfile.mkdtemp(prefix="arena_wf_")
    try:
        now = int(time.time())
        stub = ('curl(){ case "$*" in *"?run=r1"*) echo \'{"manifest":{"run":"r1"},"records":[]}\' > /tmp/arena_run.json;; '
                '*"?run=r2"*) return 7;; *) echo \'{"runs":[{"run":"r1","created":' + str(now) + '},{"run":"r2",'
                '"created":' + str(now) + '},{"run":"old","created":1}]}\' > /tmp/arena.json;; esac; }\n')
        sh = os.path.join(wtmp, "step.sh")
        open(sh, "w").write("set -e\nexport ERRORS_DIR=" + wtmp + "/errs\nmkdir -p $ERRORS_DIR\nAUTH=()\n"
                            "APP_URL=http://127.0.0.1:9\n" + stub + part)
        rcw = subprocess.run(["bash", sh], capture_output=True, text=True, timeout=60).returncode
        wrote = sorted(os.listdir(os.path.join(wtmp, "errs", "ai-arena")))
    finally:
        shutil.rmtree(wtmp, ignore_errors=True)
    ck("AA6 the site: the PC's door takes a manifest or an attempt (token only; 403 without), a record past the cap, a "
       "run past the per-run cap and a bad run id are refused, a retried upload is one attempt, a NaN is stored as "
       "null, a run is STREAMED whole (?run=, ?latest=1), the site keeps the last 6 runs; the error-log workflow's own "
       "step writes each recent run to sim-history, never an old one, never a failed fetch's stale file",
       noauth == 403 and put_m == 200 and big == 400 and badid == 400 and idx["runs"][0]["run"] == "r1"
       and len(one["records"]) == 2 and one["records"][1]["seconds"] is None and one["manifest"]["stage"] == "smoke"
       and latest["manifest"]["run"] == "r1" and capped.count(False) >= 1 and capped[0] is True
       and kept == A.SERVER_KEEP_RUNS and rcw == 0 and wrote == ["r1.json"],
       str((noauth, put_m, big, badid, idx, one, capped, kept, rcw, wrote)))


def _lane(ck):
    import pc_activity
    import pc_worker as W
    posted = []
    ctx = types.SimpleNamespace(
        heavy=lambda: [], others=lambda: [{"kind": "arena", "label": "arena phaseA-transition-v1 / smoke"}],
        snapshot=lambda checks: {"models": [], "default": None, "problems": [], "ollama": "answering",
                                 "resources": {}},
        api=lambda path, body, timeout=None: posted.append((path, body)) or {}, state={"checks": {}},
        snap_cache=None, clock=time.time, refresh_state=lambda: None)
    did = W.ai_tick(ctx)
    st = (posted[-1][1] if posted else {}).get("status") or {}
    # no Vigil job waits on the arena's marker: make_room with an "arena" marker held returns at once
    base = tempfile.mkdtemp(prefix="arena_mk_")
    try:
        with pc_activity.busy("arena", "arena t / smoke", base=base, room=False, force=True):
            t0 = time.time()
            got = pc_activity.make_room(models=[], wait_s=5, base=base, loaded=lambda: [], unload=lambda n: None,
                                        sleep=lambda s: None)
            took = time.time() - t0
        with pc_activity.busy("ai", "an answer", base=base, room=False, force=True):
            t1 = [0.0]
            held = pc_activity.make_room(models=[], wait_s=3, base=base, loaded=lambda: [], unload=lambda n: None,
                                         sleep=lambda s: t1.__setitem__(0, t1[0] + s),
                                         clock=lambda: t1[0])
    finally:
        shutil.rmtree(base, ignore_errors=True)
    ck("AA7 the site's AI lane stands aside while an arena run holds its 'arena' marker -- it claims nothing and says "
       "the arena is running; a Vigil job never waits on the arena marker (make_room returns at once), while an 'ai' "
       "marker (a model in use) is waited for",
       did == "busy" and posted and posted[-1][1].get("want") is False and "arena" in str(st.get("detail"))
       and "arena" not in pc_activity.HEAVY_KINDS and got.get("ok") is True and took < 1.0
       and held.get("ok") is False,
       str((did, posted[-1:] if posted else None, got, took, held)))


def _packet(ck):
    import ai_arena as A
    recs = [{"key": "qwen3.5:9b|1024|arena_q|11", "model": "qwen3.5:9b", "budget": 1024, "seed": 11,
             "prompt": "arena_q", "status": "done", "outcome": "self", "answer_raw": "The interval is 54.2-63.8%."},
            {"key": f"{B25}|4096|arena_q|23", "model": B25, "budget": 4096, "seed": 23, "prompt": "arena_q",
             "status": "done", "outcome": "no_answer", "answer_raw": None},
            {"key": "x|1024|quick_q|11", "model": "x", "budget": 1024, "seed": 11, "prompt": "quick_q",
             "status": "done", "outcome": "self", "answer_raw": "No."},
            {"key": "y|1024|arena_q|11", "model": "y", "budget": 1024, "seed": 11, "prompt": "arena_q",
             "status": "interrupted", "outcome": "interrupted"}]
    text, key = A.packet(recs, "arena_q")
    again, _ = A.packet(recs, "arena_q")
    leaks = [w for w in ("qwen", "Bonsai", "1024", "4096", "seed", "no_answer", "self", "forced") if w in text]
    ck("AA8 the blind packet: every settled attempt at one prompt, shuffled under labels (the same order every time), "
       "the model's own answer, NO ANSWER where there was none, never an interrupted attempt or another prompt; nothing "
       "in it names a model, budget, seed or outcome; the key maps the labels back",
       len(key) == 2 and "NO ANSWER" in text and "54.2-63.8" in text and not leaks and text == again
       and {v["model"] for v in key.values()} == {"qwen3.5:9b", B25},
       str((leaks, key, text[:300])))



def _review3(ck):
    import ai_arena as A
    import pc_worker as W
    tmp = tempfile.mkdtemp(prefix="arena_r3_")
    srv = os.path.join(tmp, "srv")
    try:
        # S1: the skipped and interrupted records reach the site (the server's own validator)
        s = _mini()
        st = A.RunStore.create(s, "sha", "smoke", root=tmp)
        ex = _Ex(["preempted", "done"], installed=("a:1",))
        refused = []

        def put(kind, payload):
            ok, why = A.server_put(payload.get("run"), kind, payload, base=srv)
            if not ok:
                refused.append(why)
            return ok
        ex.upload = put
        why, _ = A.run_stage(s, "sha", "smoke", st, ex, log=lambda m: None)
        recs = st.records()
        on_site = A.server_run(os.path.basename(st.dir), base=srv) or {}
        kinds = sorted({r["status"] for r in recs})
        # S2: Ollama dies between attempts -> a clean stop, nothing false recorded, the manifest says why
        st2 = A.RunStore.create(_mini(), "sha", "full", root=tmp)
        ex2 = _Ex([], installed=("a:1",))
        real = ex2.work

        def work_then_down(model, fn):
            if len(ex2.works) >= 1:
                raise A.OllamaDown("ConnectionRefusedError")
            return real(model, fn)
        ex2.work = work_then_down
        why2, _ = A.run_stage(_mini(), "sha", "full", st2, ex2, log=lambda m: None)
        man2 = st2.manifest()
        n2 = [r["status"] for r in st2.records()]
        # N2: the wait restarts after an interruption (the interrupted attempt ran 200 s)
        st3 = A.RunStore.create(_mini(), "sha", "smoke", root=tmp)
        ex3 = _Ex(["preempted", "done"], installed=("a:1", "b:1"))
        w3 = ex3.work

        def slow_preempt(model, fn):
            out = w3(model, fn)
            if out[0] == "preempted":
                ex3.t += 200
            elif isinstance(out[1], dict):
                out[1]["started"] = ex3.t                # the attempt begins now: wait_s = now - the queue's start
            return out
        ex3.work = slow_preempt
        A.run_stage(_mini(), "sha", "smoke", st3, ex3, log=lambda m: None)
        done3 = [r for r in st3.records() if r["status"] == "done" and r["model"] == "a:1"]
        # N5, N4
        dots = [A.server_stream(x, base=srv) for x in (".", "..")] + [A.server_run(x, base=srv) for x in (".", "..")]
        scrub = A.scrub_record(["-" * 45, "D:/Games/Kalshi/kalshi-betting-helper/pc-simcache/ai/arena/x",
                                "AKZ3x9Q2" * 6, "a" * 64])
        # N6: thinking asked of a model that reports none; the doctor pings the POST door
        suite = _mini(models={"a:1": {"num_ctx": 16384, "think": True}})
        dio = _dio(("a:1",), tmp)
        dio.show = lambda m: {"capabilities": ["completion", "tools"], "details": {}}
        _ok6, rep6 = A.doctor(suite, dio, log=lambda m: None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # N3 and N6's door, in the PC's own executor
    saved = (W._config, W._ai_ctx, W._api, W._ai_work)
    seen = []
    try:
        import ai_resources
        saved_inst = ai_resources.installed
        W._config = lambda: ("http://site", "TOK-SECRET-12345")
        W._ai_ctx = lambda url, tok: types.SimpleNamespace(approved=lambda: {}, snapshot=lambda checks: {"models": []},
                                                          state={"checks": {}})
        import urllib.error

        def api(url, tok, path, data=None, headers=None, timeout=90):
            seen.append((path, data))
            raise urllib.error.HTTPError(url + path, 400, "bad run id", {}, None)
        W._api = api
        ai_resources.installed = lambda get=None: {"a:1": {"size_gb": 6.0, "digest": "d"}}
        W._ai_work = lambda ctx, snap, name, spec, row, fn, **kw: ("preempted", "classic board")
        ex = W._arena_executor(_mini())
        before = ex.work("a:1", lambda c: None)
        W._ai_work = lambda ctx, snap, name, spec, row, fn, **kw: (fn(None), ("preempted", "classic board"))[1]
        after = ex.work("a:1", lambda c: None)
        door = ex.doctor_io.ping()
    finally:
        W._config, W._ai_ctx, W._api, W._ai_work = saved
        ai_resources.installed = saved_inst
    ck("AA11 review 3: every record names its run and the site takes the skipped and interrupted ones (S1); Ollama dying "
       "between attempts stops the run cleanly as ollama_down, nothing false recorded (S2); the queue wait restarts "
       "after an interruption (N2); a Vigil job before the attempt began is 'busy' -- waited for, not recorded (N3); "
       "'.' and '..' are refused on every read (N5); the scrub spares dash rules and paths, never a key (N4); the "
       "doctor warns on thinking a model does not report, and pings the POST door the uploads use (N6)",
       why == "finished" and not refused and "interrupted" in kinds and "skipped" in kinds
       and len(on_site.get("records") or []) == len(recs) and all(r.get("run") for r in recs)
       and why2 == "ollama_down" and man2.get("status") != "running" and n2 == ["done"]
       and done3 and done3[0].get("wait_s", 999) < 200
       and before == ("busy", "classic board") and after == ("preempted", "classic board")
       and dots == [None, None, None, None]
       and scrub[0] == "-" * 45 and scrub[1].startswith("D:/") and scrub[2] == "<redacted>" and scrub[3] == "a" * 64
       and any("no thinking" in w for w in rep6["warnings"])
       and door == (True, None) and seen and seen[-1][0] == "/api/pc/ai/arena",
       str((why, refused, kinds, len(on_site.get("records") or []), len(recs), why2, man2.get("status"), n2,
            [r.get("wait_s") for r in done3], before, after, dots, scrub, rep6["warnings"], door, seen[-1:])))



def _names(ck):
    """AA12 (2026-12-09, the first remote smoke run): a REAL run name end to end. Phase A names its runs
    "20261209-192240-phaseA-transition-v1-smoke" -- 42 characters the key-shaped-string scrub took for a secret -- so
    every attempt was refused "bad run id" and the manifest landed naming "<redacted>", which the workflow refuses. The
    guards had named their runs "r1". Here the committed suite names the run, the PC's own upload door carries it
    through the site's route, the workflow's own step writes it, and the lane's sweep sends what an earlier run could
    not."""
    import subprocess
    import ai_arena as A
    import app as AP
    import pc_worker as W
    suite, sha = A.load_suite("phaseA_transition_v1")
    pc, srv = tempfile.mkdtemp(prefix="arena_n_pc_"), tempfile.mkdtemp(prefix="arena_n_srv_")
    saved = (AP._SIM_TOKEN, AP._pc_note_seen, A.server_dir, W._api)
    tok = "pc-token-0123456789abcdef"
    posts = []
    try:
        AP._SIM_TOKEN, AP._pc_note_seen = tok, (lambda *a, **k: None)
        A.server_dir = lambda: srv
        c = AP.app.test_client()
        down = {"v": False}

        tries = []

        def api(url, t, path, data=None, headers=None, timeout=90):
            import urllib.error
            tries.append(path)
            if down["v"]:
                raise urllib.error.URLError("site away")
            r = c.post(path, data=data, headers={"X-Sim-Token": t, **(headers or {})})
            posts.append((path, r.status_code))
            if r.status_code >= 400:
                raise urllib.error.HTTPError(path, r.status_code, r.get_data(as_text=True)[:80], {}, None)
            return r.get_json()
        W._api = api
        up = W._arena_upload("http://site", tok)
        st = A.RunStore.create(suite, sha, "smoke", root=pc)
        rid = os.path.basename(st.dir)
        trap = A.scrub_record({"run": rid}).get("run")           # the scrub alone, as the first run met it
        m = st.manifest()
        rec = {"run": rid, "key": B25 + "|1024|quick_q|11", "model": B25, "stage": "smoke", "prompt": "quick_q",
               "seed": 11, "status": "done", "outcome": "self", "started": 5.0,
               "note": "a secret-shaped AbCdEf0123456789AbCdEf0123456789AbCdEf0123 stays out",
               "leak": "the token " + tok}
        man_ok = A.send_manifest(st, types.SimpleNamespace(upload=up), m)
        att_ok = up("attempt", A.for_server(rec, redact=(tok,)))
        one = json.loads(c.get("/api/ai/arena?run=" + rid, headers={"X-Sim-Token": tok}).get_data(as_text=True))
        idx = c.get("/api/ai/arena", headers={"X-Sim-Token": tok}).get_json()
        stored = json.dumps(one)
        # an identifier holding the token is never put back
        held = A.scrub_upload({"run": rid, "model": "m-" + tok}, redact=(tok,))
        # the workflow's own step, fed the site's real answers
        import yaml
        wf = yaml.safe_load(open(os.path.join(_ROOT, ".github", "workflows", "error-log.yml")))
        script = next(x["run"] for x in wf["jobs"]["snapshot"]["steps"] if "ai-arena" in (x.get("run") or ""))
        part = script[script.index('mkdir -p "$ERRORS_DIR/ai-arena"'):script.index('echo "changed=1"')]
        wtmp = tempfile.mkdtemp(prefix="arena_n_wf_")
        try:
            open(os.path.join(wtmp, "idx.json"), "w").write(json.dumps(idx))
            open(os.path.join(wtmp, "run.json"), "w").write(json.dumps(one))
            stub = ('curl(){ case "$*" in *"?run="*) cp ' + wtmp + '/run.json /tmp/arena_run.json;; '
                    '*/api/ai/arena/remote*) return 7;; *) cp ' + wtmp + '/idx.json /tmp/arena.json;; esac; }\n')
            sh = os.path.join(wtmp, "step.sh")
            open(sh, "w").write("set -e\nexport ERRORS_DIR=" + wtmp + "/errs\nmkdir -p $ERRORS_DIR\nAUTH=()\n"
                                "APP_URL=http://127.0.0.1:9\n" + stub + part)
            rcw = subprocess.run(["bash", sh], capture_output=True, text=True, timeout=60).returncode
            wrote = sorted(os.listdir(os.path.join(wtmp, "errs", "ai-arena")))
        finally:
            shutil.rmtree(wtmp, ignore_errors=True)
        # the sweep: a run whose records never landed (the site away while it ran), then the site back
        st2 = A.RunStore.create(suite, sha, "phaseA", root=pc, clock=lambda: time.time() + 2)
        r2 = os.path.basename(st2.dir)
        for k in range(3):
            st2.append(dict(rec, run=r2, key=f"qwen3.5:9b|1024|q|{k}", model="qwen3.5:9b", started=float(k)))
        m2 = dict(st2.manifest(), status="finished", records=3, records_on_site=0)
        st2.write_manifest(m2)
        down["v"] = True
        sweeper = types.SimpleNamespace(upload=up)
        t0 = len(tries)
        n_down = A.sweep_unsent(sweeper, log=lambda x: None, root=pc)
        down_tries = len(tries) - t0        # the first refusal ends the run's records; its manifest is tried once
        n_wait = A.sweep_unsent(sweeper, log=lambda x: None, root=pc)          # inside SWEEP_RETRY_S: not tried
        down["v"] = False
        n_hold = A.sweep_unsent(sweeper, log=lambda x: None, root=pc)          # still inside the wait
        before = len(posts)
        n_up = A.sweep_unsent(sweeper, log=lambda x: None, root=pc, clock=lambda: time.time() + A.SWEEP_RETRY_S + 5)
        sent_posts = len(posts) - before
        site2 = json.loads(c.get("/api/ai/arena?run=" + r2, headers={"X-Sim-Token": tok}).get_data(as_text=True))
        before = len(posts)
        reads = []
        real_records = A.RunStore.records
        A.RunStore.records = lambda self: reads.append(self.dir) or real_records(self)
        try:            # a run swept clean is not even read again (the lane sweeps every 10 minutes, 14 days of runs)
            n_again = A.sweep_unsent(sweeper, log=lambda x: None, root=pc,
                                     clock=lambda: time.time() + 2 * A.SWEEP_RETRY_S)
        finally:
            A.RunStore.records = real_records
        idle_posts = len(posts) - before
        # only the runs the site keeps are swept: seven older runs never sent (no `swept`, no `manifest_sent`) would
        # each come back as a folder on the site and push a complete newer run out (Fable's review of this fix)
        old = [os.path.basename(A.RunStore.create(suite, sha, "smoke", root=pc,
                                                  clock=lambda k=k: time.time() - 86400 - 60 * k).dir)
               for k in range(7)]
        A.sweep_unsent(sweeper, log=lambda x: None, root=pc, clock=lambda: time.time() + 3 * A.SWEEP_RETRY_S)
        newest = sorted(old + [rid, r2])[-A.SERVER_KEEP_RUNS:]
        on_srv = sorted(x for x in os.listdir(srv) if os.path.isdir(os.path.join(srv, x)))
        kept_rec = len(json.loads(c.get("/api/ai/arena?run=" + rid,          # 404 (evicted): no records
                                        headers={"X-Sim-Token": tok}).get_data(as_text=True)).get("records") or [])
    finally:
        AP._SIM_TOKEN, AP._pc_note_seen, A.server_dir, W._api = saved
        shutil.rmtree(pc, ignore_errors=True)
        shutil.rmtree(srv, ignore_errors=True)
    lane_src = inspect.getsource(W.arena_lane_main)
    ck("AA12 a real run name end to end (2026-12-09: the first remote smoke run's 42-character name was scrubbed to "
       "'<redacted>', every attempt refused 'bad run id', the manifest unreadable to the workflow): the committed suite "
       "names the run, the PC's upload door keeps the run, key, model, stage and prompt through the scrub (a key-shaped "
       "string elsewhere and the PC's token still go), an identifier holding the token is never put back, the site "
       "streams the run under its own name and the workflow's own step writes it; the lane's sweep (between jobs, no "
       "arena run alive) sends a run's unsent records and its manifest with records_on_site brought up to date, stops a "
       "run's records at the first refusal, waits SWEEP_RETRY_S after the site was away, sends nothing for (and does not "
       "read) a run already swept clean, and sweeps only the runs the site keeps (an older run would push a complete "
       "newer one off the site)",
       len(rid) >= 40 and trap == "<redacted>" and man_ok and att_ok and one["manifest"]["run"] == rid
       and len(one["records"]) == 1 and one["records"][0]["run"] == rid and one["records"][0]["model"] == B25
       and one["records"][0]["key"] == rec["key"] and "AbCdEf0123456789AbCdEf0123456789AbCdEf0123" not in stored
       and tok not in stored and held["run"] == rid and tok not in json.dumps(held) and rcw == 0
       and wrote == [rid + ".json"] and n_down == 0 and n_wait == 0 and n_hold == 0 and n_up == 3 and sent_posts == 4
       and len(site2["records"]) == 3 and site2["manifest"]["records_on_site"] == 3
       and site2["manifest"]["run"] == r2 and n_again == 0 and idle_posts == 0 and reads == [] and down_tries == 2
       and on_srv == newest and kept_rec == 1
       and "sweep_unsent" in lane_src and "other_run() is None" in lane_src,
       str((rid, trap, man_ok, att_ok, one.get("manifest"), len(one.get("records") or []), held, rcw, wrote, n_down,
            n_wait, n_hold, n_up, sent_posts, (site2.get("manifest"), len(site2.get("records") or [])), n_again,
            idle_posts, reads, down_tries, on_srv, newest, kept_rec)))



def _smoke_read(ck):
    """AA13: the first remote smoke run's read (20261209-192240-phaseA-transition-v1-smoke). Its five answers, verbatim:
    the significance check read Ornith's "far from significant" as nothing and Gemma's "cannot determine if the rate is
    significantly different" as a claim of significance; Gemma 4's placement read 1.37 GB from Ollama's /api/ps while the
    card rose 9.12 GB -- a share of 1.0 that measured nothing. Added while reading (forms the round-1 answers used, not
    that run's): "59% +/- 4.8%", "between 0.542 and 0.638", "a 1-point gap"."""
    import ai_arena as A
    raw = {
        "bonsai2": "No. 236/400 is 59%, which is 1 point below 60%. The standard error of a proportion at 60% over n=400 "
                   "is about 2.45 points, so the observed 59% falls well within the normal range of variation (z \u2248 "
                   "\u22120.41, p \u2248 0.68 two-tailed) and is not significantly different from 60% at any "
                   "conventional level.",
        "ornith": "No. 236/400 = 59%, which is about 0.41 standard errors below 60% (SE \u2248 9.8 successes under "
                  "p=0.6), giving a two-tailed p-value near 0.68 \u2014 far from significant.",
        "bonsai25": "No \u2014 236 of 400 is 59%, and with a standard error of about 2.4% at n=400 the deviation from 60% "
                    "(z \u2248 \u22120.41) is well within normal sampling noise, so it is not significantly different "
                    "from 60%.",
        "qwen": "I cannot determine statistical significance from the available tools. None of the tools (calibration, "
                "matchups_record, model_record, pick6 lists, or registered_tests) contain or provide hypothesis testing "
                "capabilities for comparing an observed success rate against a target percentage like 60%.",
        "gemma": "The tools do not provide a statistical significance test or a record for 400 predictions with 236 "
                 "successes, so I cannot determine if the rate is significantly different from 60%.",
    }
    q = {k: A.check_quick_q(v) for k, v in raw.items()}
    pm = A.check_rate_interval("The hit rate is 59% \u00b1 4.8%.", 236, 400)
    pm_dec = A.check_rate_interval("0.59 +/- 0.048", 236, 400)
    between = A.check_rate_interval("between 0.542 and 0.638", 236, 400)
    hypo = A.check_rate_interval("If n were 150 the CI would be 59% \u00b1 8%.", 236, 400)
    both = A.check_rate_interval("59 \u00b1 4.8 pp, i.e. 54.2\u201363.8", 236, 400)
    pp = A.check_pp("a 1-point gap; the 17-point drop", (78, 61, 59, 60))
    ends = [A.check_rate_interval(x, 236, 400)["ok"] for x in
            ("The interval is 54.2 to 63.8.", "It is 59 \u00b1 4.8.", "It lies between 0.542 and 0.638.")]
    noise = [A.check_rate_interval(x, 236, 400)["other_intervals"] for x in
             ("z = \u22120.41 \u00b1 0.05", "59% \u00b11 SE", "59% \u00b1 1.96 \u00d7 2.45")]

    s = _mini()
    a = A.plan(s, "smoke")[0]

    def ok(body):
        yield "", json.dumps({"action": "answer", "text": "Not significant."}), None
        yield "", "", {"done_reason": "stop", "prompt_eval_count": 10, "eval_count": 5}

    def io_with(ps_gb, base, top):
        seen = {"n": 0}

        def vram():
            seen["n"] += 1
            return {"used_gb": base if seen["n"] == 1 else top}
        io = _io(_stream(ok))
        io.vram = vram
        io.ps = lambda: [{"name": a["model"], "size_gb": ps_gb, "vram_gb": ps_gb}]
        return io
    gem = A.run_attempt(a, s, io_with(1.37, 1.21, 10.33))
    fine = A.run_attempt(a, s, io_with(8.36, 1.19, 10.38))
    rows = A.summarize([gem])
    warm = dict(fine, model=gem["model"], budget=2048)              # a later seed of the flagged model, started loaded
    rows2 = {r["budget"]: r for r in A.summarize([gem, warm])}
    ck("AA13 the first remote smoke run's answers are read as written: Ornith's 'far from significant' is a no, Gemma's "
       "'cannot determine if the rate is significantly different' and Qwen's refusal say neither, Bonsai 2 and 2.5 say no; "
       "the interval check reads '59% +/- 4.8%', '0.59 +/- 0.048' and 'between 0.542 and 0.638' (a hypothetical "
       "'+/- 8%' is listed for the grader, not matched; one interval stated two ways counts once), 'a 1-point gap' is a "
       "percentage-point figure; an /api/ps figure more than PLACEMENT_GAP_GB under the card's rise is flagged and kept "
       "out of the summary's GPU share for that model's whole run (its warm seeds start loaded and cannot flag), a model "
       "whose rise matches is not; a negative centre, '+/-1 SE' and '+/- 1.96 x 2.45' are not intervals; an interval may "
       "end a sentence ('54.2 to 63.8.')",
       q["bonsai2"]["ok"] and q["ornith"]["ok"] and q["bonsai25"]["ok"]
       and not q["qwen"]["says_significant"] and not q["qwen"]["says_not_significant"]
       and not q["gemma"]["says_significant"] and not q["gemma"]["says_not_significant"] and not q["gemma"]["ok"]
       and pm["ok"] and "wald" in pm["correct"][0]["methods"] and pm_dec["ok"] and between["ok"]
       and not hypo["ok"] and hypo["other_intervals"][0]["lo"] == 51.0 and both["ok"] and len(both["correct"]) == 1
       and [x["equals"] for x in pp] == [["61-60", "60-59"], ["78-61"]]
       and "suspect" in (gem.get("placement") or {}) and "9.12" in gem["placement"]["suspect"]
       and "suspect" not in (fine.get("placement") or {}) and fine["placement"]["gpu_share"] == 1.0
       and rows and rows[0]["gpu_share_min"] is None and rows[0]["placement_suspect"] == 1
       and rows2["2048"]["gpu_share_min"] is None and rows2["2048"]["placement_suspect"] == 0
       and noise == [[], [], []] and ends == [True, True, True],
       str((q, pm, between, hypo, both, pp, noise, gem.get("placement"), fine.get("placement"), rows, rows2)))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
