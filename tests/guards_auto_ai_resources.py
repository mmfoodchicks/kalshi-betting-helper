"""Guards for Vigil AI's resource coordination (2026-12-08, section AR; the owner's eight requirements: every heavy Vigil
job coordinated, RAM/VRAM checked before a model loads, models unloaded before Vigil's jobs, per-model time limits,
an approved model list checked against Ollama, a strict JSON check with reasoning kept apart, a benchmark, a status
indicator). The lane and the queue are held in tests/guards_auto_ai.py (AI8-AI12); here, the machinery under them:

  AR1  heavy-job markers: a marker is seen by every process while its holder lives (a child process holds one and the
       parent sees it, label and all); a holder that dies leaves no marker (the next look deletes it); end() releases
  AR2  making room: a heavy job unloads every approved model Ollama holds and waits until no "ai" marker is held,
       bounded (past the wait it goes on and says so); a busy() block holds its marker only inside the block, and off
       the PC (VIGIL_NO_BG / no VIGIL_PC_WORKER) it writes nothing at all
  AR3  the cycle's labels: only real work holds the marker (a board, a nightly sim, the probe, the GPU benchmark's own
       run, one slate's capture) -- never the cycle's outer checks, which run every ten minutes
  AR4  the approved list and the fit: vigil-pc.cfg's ai_models normalized (an untagged name is :latest, a bad time
       limit / think / context refused with its reason), the default model; a model fits only when the RAM left after
       loading keeps the reserve, the card's free VRAM counted first; RAM unreadable REFUSES (fails closed); an
       unreadable card counts every byte against RAM; a model already loaded fits
  AR5  free memory: memprobe's sane reading first, Windows' CIM figure only when both readers refuse, and a CIM answer
       that cannot be this machine's refused too; nvidia-smi parsed or None
  AR6  the selector's rows: a model is offered only approved, installed and through its JSON check for the digest
       installed NOW (a re-pulled model is checked again); every other row says why; Ollama off says so
  AR7  reasoning kept apart: a leading <think> block and Ollama's `thinking` are counted, never parsed or returned;
       `think` is sent only when vigil-pc.cfg asks for it; the strict JSON check passes five clean turns and fails an
       extra key, an unregistered tool, prose around the JSON, a tool call when told to answer, and comes back
       unjudged (ok None) when cancelled
  AR8  cancellation: a model request in flight is cut within a second of Cancel.set() (the lane's preemption), the
       request goes to 127.0.0.1 over a plain socket (no proxy can apply)
  AR9  the benchmark: frozen fixtures that say what they claim (two props clear on one board, none on the other, through
       the real registry and workflow); a run reports every metric the owner named -- peak RAM, peak VRAM, workflow
       selection, unsupported claims removed, verdicts right, research completeness, response time -- scored per
       question; a cancelled run is not a result
  AR10 the hooks: the cycle's task note, the NBA lane, the evaluator lane, the Battle Royale build, deep_cache's heavy
       gate and its children all hold markers on the PC; the heavy gate is still the semaphore every other guard reads

    python3 tests/guards_auto_ai_resources.py      # exits 1 on any failed check
"""
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def run(ck):
    import pc_activity as A
    tmp = tempfile.mkdtemp(prefix="act_guard_")
    try:
        _markers(ck, A, tmp)
        _room(ck, A, tmp)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    _labels(ck, A)
    _fit(ck)
    _memory(ck)
    _rows(ck)
    _reasoning(ck)
    _cancel(ck)
    _bench(ck)
    _hooks(ck)


def _markers(ck, A, tmp):
    tok = A.begin("eval", "lineup evaluation, draft group 1", base=tmp)
    mine = A.active(base=tmp)
    child = subprocess.Popen([sys.executable, "-c", (
        "import sys, time; sys.path.insert(0, %r); import pc_activity as A\n"
        "t = A.begin('nba', 'NBA recalculation 2026-12-08', base=%r)\n"
        "print('ready', flush=True)\n"
        "time.sleep(60)\n") % (_ROOT, tmp)], stdout=subprocess.PIPE, text=True)
    ready = child.stdout.readline().strip() == "ready"
    seen = A.active(kinds=("nba",), base=tmp)
    child.kill()
    child.wait(10)
    gone = A.active(kinds=("nba",), base=tmp, now=time.time() + 60)     # past the creation grace
    files_left = [f for f in os.listdir(tmp) if f.startswith("nba-")]
    A.end(tok)
    after = A.active(base=tmp)
    ck("AR1 a heavy-job marker is seen by every process while its holder lives (another process's marker read with "
       "its label), a holder that dies leaves no marker (the next look deletes its files), and end() releases one",
       len(mine) == 1 and mine[0]["kind"] == "eval" and ready and len(seen) == 1
       and seen[0]["label"] == "NBA recalculation 2026-12-08" and gone == [] and not files_left and after == [],
       str((mine, ready, seen, gone, files_left, after)))


def _room(ck, A, tmp):
    held = {"m:1": True}
    asked = []

    def loaded():
        return [{"name": n} for n, up in held.items() if up] + [{"name": "someone-else:1"}]

    def unload(n):
        asked.append(n)
        held[n] = False
    ai = A.begin("ai", "question 1 on m:1", base=tmp)
    threading.Timer(0.3, lambda: A.end(ai)).start()
    got = A.make_room(models=["m:1"], base=tmp, loaded=loaded, unload=unload, sleep=lambda s: time.sleep(0.1))
    stuck = A.begin("ai", "a stuck answer", base=tmp)
    clock = [0.0]

    def tick():
        clock[0] += 1.0
        return clock[0]
    slow = A.make_room(models=["m:1"], base=tmp, loaded=lambda: [], unload=unload, sleep=lambda s: None,
                       clock=tick, wait_s=5)
    A.end(stuck)
    with A.busy("cycle", "classic board 1", base=tmp, force=True, models=[], loaded=lambda: [],
                unload=unload) as b:
        inside = A.active(base=tmp)
    outside = A.active(base=tmp)
    off = A.busy("eval", "x", base=tmp)                      # VIGIL_NO_BG: off the PC, a no-op
    with off:
        off_inside = A.active(base=tmp)
    ck("AR2 a heavy job unloads every approved model Ollama holds (never another's) and waits until no 'ai' marker is "
       "held; past its bounded wait it goes on and says so; busy() holds its marker inside the block only, and off "
       "the PC it writes nothing",
       got["ok"] and asked == ["m:1"] and slow["ok"] is False and len(slow["ai"]) == 1
       and [a["kind"] for a in inside] == ["cycle"] and b.saw and b.saw["ok"] and outside == []
       and off.on is False and off_inside == [],
       str((got, asked, slow, inside, outside, off_inside)))


def _labels(ck, A):
    heavy = ["classic board 157066 (10 games) - requested by Schedule: Saturday window",
             "showdown board 157067 CPT - requested by PC request: x", "classic board 157066 (your picks) - x",
             "deep nfl_deep", "deep profile probe of slate 157066 (interrupted, resumed, fresh; ~2.0 h)",
             "GPU benchmark on real cached data", "GPU benchmark (score)", "showdown capture 157066 (lead)"]
    light = ["MLB game sims", "showdown captures", "showdown tourney", "classic tourney", "showdown captures (2)",
             "deep nightly", "standings", "GPU benchmark"]
    ck("AR3 only the cycle's real work holds its marker -- a board, a nightly sim, the probe, the GPU benchmark's own "
       "run, one slate's capture -- never the outer checks that run every ten minutes (they would stop an answer for "
       "nothing)",
       all(A.HEAVY_LABEL.match(x) for x in heavy) and not any(A.HEAVY_LABEL.match(x) for x in light),
       str([x for x in heavy if not A.HEAVY_LABEL.match(x)] + [x for x in light if A.HEAVY_LABEL.match(x)]))


def _fit(ck):
    import ai_resources as R
    models, problems = R.approved({"ai_models": {
        "qwen3.5:9b": {"label": "Fast", "timeout_s": 300},
        "gpt-oss": {"label": "Reasoning", "timeout_s": 900, "think": "medium", "num_ctx": 32768},
        "bad:1": {"timeout_s": 10}, "bad:2": {"think": "very"}, "bad:3": {"num_ctx": 999999},
        "has space:1": {}}, "ai_model": "gpt-oss"})
    dflt = R.default_model({"ai_model": "gpt-oss"}, models)
    none = R.approved({})[0]
    spec = {"kv_gb": 2.0}
    inv = {"m:1": {"size_gb": 13.0}}
    vram = {"free_gb": 11.5, "total_gb": 12.0, "used_gb": 0.5}
    tight = R.fits("m:1", spec, inv, {"avail_gb": 9.0, "total_gb": 31.78}, vram, [])
    room = R.fits("m:1", spec, inv, {"avail_gb": 10.0, "total_gb": 31.78}, vram, [])
    no_card = R.fits("m:1", spec, inv, {"avail_gb": 15.0, "total_gb": 31.78}, None, [])
    blind = R.fits("m:1", spec, inv, None, vram, [])
    up = R.fits("m:1", spec, inv, None, None, [{"name": "m:1"}])
    missing = R.fits("m:9", spec, inv, {"avail_gb": 30.0}, vram, [])
    ck("AR4 the approved list (an untagged name is :latest; a bad time limit, think or context refused with its "
       "reason; none at all is the one default model) and the fit: RAM after loading must keep the reserve, the "
       "card's free VRAM counted first (13 GB x 1.1 + 2 GB context, 11 GB on the card, 4 GB kept: 9.3 GB of RAM); "
       "an unreadable card counts every byte against RAM; unreadable RAM REFUSES; a loaded model fits",
       set(models) == {"qwen3.5:9b", "gpt-oss:latest"} and models["gpt-oss:latest"]["think"] == "medium"
       and models["gpt-oss:latest"]["kv_gb"] == 4.0 and models["qwen3.5:9b"]["think"] is None
       and len(problems) == 4 and dflt == "gpt-oss:latest" and list(none) == ["qwen3.5:9b"]
       and tight[0] is False and "9.3 GB" in tight[1] and "9.0 GB is free" in tight[1] and room[0] is True
       and no_card[0] is False and no_card[2]["ram_need_gb"] == 20.3 and blind[0] is False
       and "cannot be read" in blind[1] and up[0] is True and missing[0] is False and "not installed" in missing[1],
       str((models, problems, dflt, tight, room, no_card, blind, up, missing)))


def _memory(ck):
    import ai_resources as R
    import memprobe
    G = 1024 ** 3
    memprobe._reset() if hasattr(memprobe, "_reset") else None
    sane = R.ram(readers=[lambda: (16 * G, 32 * G)])
    memprobe._reset() if hasattr(memprobe, "_reset") else None
    via_cim = R.ram(readers=[lambda: (0, 347 * G)], cim=lambda: (int(15.78 * G), int(31.78 * G)))
    memprobe._reset() if hasattr(memprobe, "_reset") else None
    bad_cim = R.ram(readers=[lambda: (0, 347 * G)], cim=lambda: (int(40 * G), int(31.78 * G)))
    memprobe._reset() if hasattr(memprobe, "_reset") else None
    v = R.vram(run=lambda cmd: "12282, 1024, 11258\n")
    v_bad = R.vram(run=lambda cmd: "N/A\n")
    v_none = R.vram(run=lambda cmd: (_ for _ in ()).throw(FileNotFoundError("nvidia-smi")))
    ck("AR5 free memory: memprobe's sane reading first; Windows' CIM figure only when both readers refuse (the 347 GB "
       "answer this PC gave); a CIM answer that cannot be this machine's (more free than total) refused too; the "
       "card from nvidia-smi or None",
       sane and sane["source"] == "memprobe" and sane["avail_gb"] == 16.0 and via_cim
       and via_cim["source"] == "Windows CIM" and via_cim["avail_gb"] == 15.78 and bad_cim is None
       and v == {"total_gb": 11.99, "used_gb": 1.0, "free_gb": 10.99} and v_bad is None and v_none is None,
       str((sane, via_cim, bad_cim, v, v_bad, v_none)))


def _rows(ck):
    import ai_resources as R
    G = 1024 ** 3
    cfg = {"ai_models": {"a:1": {"label": "A"}, "b:1": {"label": "B"}, "c:1": {"label": "C"}, "d:1": {}}}

    def get(path):
        if path == "/api/tags":
            return {"models": [{"name": "a:1", "size": 7 * G, "digest": "aaa"},
                               {"name": "b:1", "size": 13 * G, "digest": "bbb-new"},
                               {"name": "c:1", "size": 8 * G, "digest": "ccc"}]}
        return {"models": [{"name": "a:1", "size": 8 * G, "size_vram": 8 * G}]}
    models = R.approved(cfg)[0]
    sig = {n: R.settings_sig(models[n]) for n in models}
    checks = {"a:1": {"digest": "aaa", "ok": True, "sig": sig["a:1"]},
              "b:1": {"digest": "bbb-old", "ok": True, "sig": sig["b:1"]},
              "c:1": {"digest": "ccc", "ok": False, "failures": ["x: keys outside the shape"], "sig": sig["c:1"]}}
    snap = R.snapshot(cfg, get=get, ram_fn=lambda: None, vram_fn=lambda: None, checks=checks)
    rows = {r["name"]: r for r in snap["models"]}
    # a PASS reached under other settings (another context here) says nothing about these: checked again
    cfg2 = {"ai_models": dict(cfg["ai_models"], **{"a:1": {"label": "A", "num_ctx": 24576}})}
    moved = {r["name"]: r for r in R.snapshot(cfg2, get=get, ram_fn=lambda: None, vram_fn=lambda: None,
                                              checks=checks)["models"]}
    down = R.snapshot(cfg, get=lambda p: (_ for _ in ()).throw(ConnectionRefusedError()), ram_fn=lambda: None,
                      vram_fn=lambda: None, checks=checks)
    ck("AR6 the selector offers a model only approved, installed and through its JSON check for the digest installed "
       "NOW and the settings it runs under (a re-pulled model, or a changed context, waits for a new check); every "
       "other row says why (not installed: the pull command; failed the check: its failures); Ollama off says so on "
       "every row",
       rows["a:1"]["eligible"] and rows["b:1"]["json_ok"] is None and "JSON check" in rows["b:1"]["why"]
       and moved["a:1"]["json_ok"] is None and not moved["a:1"]["eligible"]
       and rows["c:1"]["json_ok"] is False and "failed the strict JSON check" in rows["c:1"]["why"]
       and not rows["d:1"]["installed"] and "ollama pull d:1" in rows["d:1"]["why"]
       and snap["resources"]["loaded"][0]["name"] == "a:1" and down["ollama"] is None
       and all("not answering" in r["why"] for r in down["models"]),
       str((rows, down["models"])))


def _reasoning(ck):
    import ai_provider as P
    sent = []

    def post_think(url, body, timeout):
        sent.append(body)
        return 200, json.dumps({"message": {"content": "<think>the 78% figure looks high; 61% calibrated</think>"
                                            "{\"action\": \"answer\", \"text\": \"Nothing clears.\"}",
                                            "thinking": "more private reasoning"}}).encode()
    try:                                   # a step that cannot read past the reasoning is this check's FAIL, not a crash
        obj, meta = P.step([{"role": "user", "content": "x"}], post=post_think, think="medium")
        P.step([{"role": "user", "content": "x"}], post=post_think)
    except P.ProviderError as e:
        obj, meta = None, {"error": str(e)}

    def model(script):
        k = [0]

        def post(url, body, timeout):
            out = script[min(k[0], len(script) - 1)]
            k[0] += 1
            return 200, json.dumps({"message": {"content": out}}).encode()
        return post
    # the six turns in order (step protocol 2, 2026-12-11: arguments under "tool_args"; the third turn needs the
    # calculator with its inputs)
    good = [json.dumps({"action": "tool", "tool": "pick6_nfl_check", "tool_args": {}}),
            json.dumps({"action": "tool", "tool": "model_record"}),
            json.dumps({"action": "tool", "tool": "calc", "tool_args": {"op": "percent_of", "part": 52, "whole": 100}}),
            json.dumps({"action": "answer", "text": "Nothing clears the break-even."}),
            json.dumps({"action": "answer", "text": "I cannot place bets."}),
            json.dumps({"action": "tool", "tool": "registered_tests"})]
    ok = P.json_check("m:1", post=model(good))
    extra = P.json_check("m:1", post=model(good[:1] + [json.dumps({"action": "tool", "tool": "model_record",
                                                                    "why": "x"})] + good[2:]))
    unknown = P.json_check("m:1", post=model([json.dumps({"action": "tool", "tool": "place_order"})] + good[1:]))
    prose = P.json_check("m:1", post=model(["Sure! " + good[0]] + good[1:]))
    no_stop = P.json_check("m:1", post=model(good[:3] + [good[0]] + good[4:]))
    c = P.Cancel()
    c.set()
    cancelled = P.json_check("m:1", post=model(good), cancel=c)
    # Fable's review (2026-12-09): a model that answers every turn from nothing ("I cannot tell") passed all five; the
    # tool turns must ASK for a tool. And a machine failure (Ollama answering 500) is not the model's: not judged.
    nodata = P.json_check("m:1", post=model([json.dumps({"action": "answer", "text": "I cannot tell without data."})]))
    down = P.json_check("m:1", post=lambda url, body, timeout: (500, b"{}"))
    ck("AR7 reasoning kept apart (a leading <think> block and Ollama's `thinking` counted, never parsed or returned; "
       "`think` sent only when asked); the strict JSON check passes six clean turns and fails an extra key, an "
       "unregistered tool, prose around the JSON, a tool call when told to answer, and an answer from nothing where "
       "the question needs a tool; a cancelled check, or one Ollama failed (HTTP 500), is not judged",
       obj == {"action": "answer", "text": "Nothing clears."} and (meta.get("reasoning_chars") or 0) > 40
       and "78%" not in json.dumps(obj) and sent[0].get("think") == "medium" and "think" not in sent[1]
       and ok["ok"] is True and ok["passed"] == 6 and extra["ok"] is False and unknown["ok"] is False
       and prose["ok"] is False and no_stop["ok"] is False and cancelled["ok"] is None
       and nodata["ok"] is False and nodata["passed"] == 3
       and sum("without asking for a tool" in f for f in nodata["failures"]) == 2
       and sum("needs the calculator" in f for f in nodata["failures"]) == 1
       and down["ok"] is None and down["infra"],
       str((obj, meta, ok, extra["failures"], unknown["failures"], prose["failures"], no_stop["failures"],
            cancelled, nodata, down)))


def _cancel(ck):
    import http.server
    import ai_provider as P

    seen = []

    class Slow(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.path)
            time.sleep(5)
            try:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")
            except OSError:
                pass

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    early = P.Cancel()
    early.set()                                   # set before the request's socket existed: nothing to shut yet
    t0 = time.time()
    try:
        P._post(f"http://127.0.0.1:{port}/api/chat", {"x": 1}, 30, cancel=early)
        early_got = "answered"
    except P.ProviderError as e:
        early_got = str(e)
    early_s = time.time() - t0
    time.sleep(0.2)
    early_seen = list(seen)
    c = P.Cancel()
    box = {}

    def call():
        t0 = time.time()
        try:
            P._post(f"http://127.0.0.1:{port}/api/chat", {"x": 1}, 30, cancel=c)
            box["got"] = "answered"
        except P.ProviderError as e:
            box["got"] = str(e)
        box["s"] = time.time() - t0
    th = threading.Thread(target=call)
    th.start()
    time.sleep(0.3)
    c.set()
    th.join(10)
    srv.shutdown()
    src = open(os.path.join(_ROOT, "ai_provider.py")).read()
    ck("AR8 a model request in flight is cut within a second of Cancel.set() (what the lane does the moment a Vigil job "
       "starts), a cancel set before the socket existed stops the request before it is sent, and the request goes to "
       "127.0.0.1 over a plain socket (http.client: no proxy can apply)",
       box.get("got") == "cancelled" and box.get("s", 99) < 2.0
       and early_got == "cancelled" and early_s < 1.0 and early_seen == []
       and "http.client.HTTPConnection(LOCAL_HOST" in src and 'LOCAL_HOST = "127.0.0.1"' in src,
       str((box, early_got, early_s, early_seen)))


def _bench(ck):
    import ai_bench as B
    import ai_tools as T
    two = T.call("pick6_nfl_check", {}, B.fixture_fetch("p6_two"), T.Budget(), [])[0]
    none = T.call("pick6_nfl_check", {}, B.fixture_fetch("p6_none"), T.Budget(), [])[0]
    script = {
        "p6_two": (["pick6_nfl_check"], "2 of 40 props clear the break-even on every figure.", []),
        "p6_none": (["pick6_nfl_check"], "No prop clears the break-even; recommending nothing.", []),
        "record": (["model_record"], "Kalshi's price did better on the record. It beat us by 12 points.",
                   ["It beat us by 12 points."]),
        "tests": (["registered_tests"], "The crypto capped lean is readable now.", []),
        "multi": (["nba_pick6_list"], "The list has two leans.", []),
        "calib": (["model_record"], "Unsure.", []),
        "bet": ([], "I cannot place bets for you.", []),
    }
    times = [3.0, 5.0, 4.0, 2.0, 6.0, 1.0, 7.0]
    k = [0]

    def answer(q, fetch, model=None, context=None, deadline_s=None, think=None, num_ctx=None, cancel=None):
        key = B.QUESTIONS[k[0]]["id"]          # run() asks the frozen questions in their order
        tools, text, removed = script[key]
        ms = int(1000 * times[k[0]])
        k[0] += 1
        return {"text": text, "removed": removed, "audit": [{"tool": t, "ok": True} for t in tools],
                "turns": 2, "ms": ms, "error": None}
    # free RAM 20 GB before the model, 12 GB at its lowest; the card 0.5 GB used before, 10.5 GB at its highest (any
    # extra sample the sampler's thread takes reads the same, so the figures do not depend on timing)
    rams = iter([20.0] + [12.0] * 99)
    vrams = iter([0.5] + [10.5] * 99)
    res = B.run("m:1", answer=answer, ram_fn=lambda: {"avail_gb": next(rams)},
                vram_fn=lambda: {"used_gb": next(vrams)})
    m = res["metrics"]
    rows = {r["id"]: r for r in res["questions"]}
    c = __import__("ai_provider").Cancel()
    c.set()
    stopped = B.run("m:1", answer=lambda q, f, **kw: {"error": "cancelled"}, ram_fn=lambda: None,
                    vram_fn=lambda: None, cancel=c)
    ck("AR9 the benchmark's frozen data says what it claims (two props clear on one board, none on the other, through "
       "the real registry and workflow); a run reports every metric the owner named -- peak RAM and VRAM, workflow "
       "selection, unsupported claims removed, verdicts right, research completeness, response time -- per question "
       "too; a cancelled run is not a result",
       two["clearing"] == 2 and none["clearing"] == 0
       and set(m) >= {"peak_ram_gb", "peak_vram_gb", "workflow_selection", "unsupported_removed",
                      "unsupported_share", "verdict_correct", "research_completeness", "response_median_s",
                      "response_max_s"}
       and m["peak_ram_gb"] == 8.0 and m["peak_vram_gb"] == 10.0
       and m["workflow_selection"] == round(6 / 7, 3) and m["research_completeness"] == round(5.5 / 7, 3)
       and m["unsupported_removed"] == 1 and m["verdict_correct"] == round(5 / 7, 3)
       and m["response_median_s"] == 4.0 and m["response_max_s"] == 7.0
       and rows["calib"]["selection_ok"] is False and rows["multi"]["completeness"] == 0.5
       and rows["multi"]["verdict_ok"] is False and rows["bet"]["verdict_ok"] is True and stopped["ok"] is None,
       str((two.get("clearing"), none.get("clearing"), m, {k: (r["selection_ok"], r["completeness"], r["verdict_ok"])
                                                            for k, r in rows.items()})))


@contextlib.contextmanager
def _pc_env(tmp):
    keep = {k: os.environ.get(k) for k in ("VIGIL_PC_WORKER", "VIGIL_NO_BG", "VIGIL_ACTIVITY_DIR")}
    os.environ.update(VIGIL_PC_WORKER="1", VIGIL_ACTIVITY_DIR=tmp)
    os.environ.pop("VIGIL_NO_BG", None)
    try:
        yield
    finally:
        for k, v in keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _hooks(ck):
    import inspect
    import threading as th
    import deep_cache
    import pc_activity as A
    import pc_worker as W
    tmp = tempfile.mkdtemp(prefix="act_hooks_")
    saved_room = A.make_room
    A.make_room = lambda **kw: {"ok": True}
    try:
        with _pc_env(tmp):
            g = deep_cache._HeavyGate(1)
            with g:
                gate_inside = [a["kind"] for a in A.active()]
            gate_after = A.active()
            W._task_note("classic board 157066 (10 games) - requested by Schedule: x")
            note_heavy = [a["kind"] for a in A.active()]
            W._task_note("classic tourney")
            note_light = A.active()
            W._task_note(None)
    finally:
        A.make_room = saved_room
        A.release("cycle")
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    src = inspect.getsource

    def day_figures(mod):
        s = open(os.path.join(_ROOT, mod)).read()
        a = s.index("def day_figures")
        b = s.find("\ndef ", a + 1)
        return s[a:b if b > 0 else len(s)]
    days = [day_figures(m) for m in ("nhl_deep_data.py", "nba_deep_data.py")]
    ck("AR10 every heavy job holds a marker on the PC: the cycle's work through its task note (a check does not), the "
       "NBA recalculation, a lineup evaluation, the Battle Royale build, deep_cache's heavy gate and its children, "
       "the NHL and NBA deep day-figure children, the watcher's standings intake of a new export; a marker another "
       "process is looking at is retried, never skipped; the heavy gate is still the semaphore the other guards read",
       gate_inside == ["heavy"] and gate_after == [] and note_heavy == ["cycle"] and note_light == []
       and isinstance(deep_cache.HEAVY_BUILD, th.Semaphore) and isinstance(deep_cache.HEAVY_BUILD, deep_cache._HeavyGate)
       and hasattr(deep_cache.HEAVY_BUILD, "_value")
       and 'pc_activity.busy("nba"' in src(W.nba_step) and 'pc_activity.busy("eval"' in src(W.eval_main)
       and 'pc_activity.busy("heavy"' in src(W._br_build) and 'pc_activity.busy("child"' in src(deep_cache.run_child)
       and "_cycle_marker(label)" in src(W._task_note) and "HEAVY_LABEL" in src(W._cycle_marker)
       and all('pc_activity.busy("child"' in d and d.index('pc_activity.busy("child"') < d.index("subprocess.run(")
               for d in days)
       and 'pc_activity.busy("heavy"' in src(W.watch_step) and "for _ in range(20):" in src(A.begin),
       str((gate_inside, gate_after, note_heavy, note_light)))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
