"""Vigil AI's reasoning controls (ai_reasoning, ai_provider's streamed turn, ai_probe), section RS. 2026-12-08.

The owner: "investigate configurable reasoning budgets, model-specific thinking controls, context limits, output token
limits, structured final-answer enforcement, and protection against reasoning loops. Do not assume that simply
increasing context and timeout is the solution"; and, relaying ChatGPT's review: "a hard token limit alone could simply
recreate Bonsai's first failure ... We need to test whether the model can transition into a final answer before
exhausting its reasoning allowance, not merely terminate generation."

  RS1  the watch on the three real thinking transcripts (research/data/ai_arena/thinking/): Bonsai run 2 is stopped for
       re-planning at about a quarter of its thinking, run 1 at the 4,096 budget, Ornith at the budget; with no budget
       and no re-planning rule the loop rule never fires on any of them; real loops (a sentence, a paragraph) are caught
  RS2  reasoning that arrives inline (<think> in the content, split across chunks) is counted as reasoning, and only
       what follows </think> is the answer
  RS3  the stream over a real local socket: an answer's figures come from Ollama's final line (load, prompt, CACHED
       prompt, generation); a stopped turn closes the connection (the server sees its client go); a line that is not
       JSON is an error, never a guess; a cancel from another thread mid-read is "cancelled" (never "outside its JSON
       shape"), a stream that ends early and an error line are said as such, and a stream that stalls after a late
       chunk is stopped at the turn's own deadline by the watchdog
  RS4  a stopped turn is never the end: the forced final call has its OWN allowance (never more thinking than the turn
       had), the answer-only shape, thinking off (false is sent), the model's notes, and the budget was told at the
       start; exactly ONE forced call; a second stop is an honest "reasoning budget" failure with the figures; Ollama's
       own length stop with no JSON is treated as a stop; a figure only in the notes is removed from the forced answer;
       an empty forced answer, a forced tool request and an empty answer of the model's own are failures; a forced
       answer that read no data says so
  RS5  the settings: an explicit budget that does not fit the context beside the prompt is refused with the reason; an
       unset one is fitted to the context; think false is kept; sampling options checked by name and range; the
       answer loop's prompt room is the context less this turn's generation
  RS6  an experimental model is never the default and is offered only with a probe PASS for the digest installed now;
       Bonsai's own 75-character identifier goes through the list, the selector, the ask route and the claim intact
  RS7  the probe (stand-ins for Ollama): PASS when every attempt at the configured budget answers; FAIL when one does
       not, raised, came back empty or was skipped by the probe's own time cap; its JSON check on the model's own
       time limit; warnings for a model partly on the CPU, think false not honoured, greedy decoding on a reasoning model, a
       reload on a context change; the transition table counts self-finished / forced / no answer; the site's copy
       carries no long answer; `--ai-probe` is a PC command
  RS9  the lane and the command-line probe merge their records by time: a verdict one writes reaches the other, and
       neither's save erases the other's newer verdict
  RS10 review 3 (Fable's B1): a turn whose request went out and then heard NOTHING for its whole time (a cold load slower
       than the turn) is the attempt's DEADLINE -- the model's failure, counted -- never "not answering" (the machine's,
       which the arena re-runs and which twice stopped a run as ollama_down); a refused connection is still the machine
  RS8  the strict JSON check runs under the controls: the model's own num_ctx and options in every call, the budget told;
       a model that never asks for a tool on its own (stopped and forced, or answering from nothing) fails; a machine
       failure is not judged; each turn on the model's own time limit
"""
import json
import os
import re
import sys
import tempfile
import threading
import time

_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
_FIX = os.path.join(_ROOT, "research", "data", "ai_arena", "thinking")
BONSAI = "hf.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF:Ternary-Bonsai-2.5-27B-Q2_0.gguf"


def run(ck):
    _watch_real(ck)
    _inline(ck)
    _socket(ck)
    _forced(ck)
    _settings(ck)
    _experimental(ck)
    _probe(ck)
    _json_check(ck)
    _state_merge(ck)
    _silent(ck)


def _replay(text, tokens, **kw):
    import ai_reasoning as R
    w = R.Watch(kw.pop("think_budget", R.THINK_BUDGET), R.ANSWER_TOKENS, **kw)
    cpt = max(1, int(len(text) / tokens))
    for piece in re.findall(r"\s*\S{1,%d}" % cpt, text):         # ~one token a chunk, as Ollama streams
        why = w.feed(thinking=piece)
        if why:
            return why, w.thinking_tokens, len("".join(w.thinking)) / len(text)
    return None, w.thinking_tokens, 1.0


def _watch_real(ck):
    runs = {"run1": ("bonsai-2.5-27b_run1_ctx8192.txt", 8041), "run2": ("bonsai-2.5-27b_run2_ctx16384.txt", 9800),
            "ornith": ("ornith-1.5-9b.txt", 4646)}
    got, plain = {}, {}
    for k, (f, tok) in runs.items():
        t = open(os.path.join(_FIX, f), encoding="utf-8").read()
        got[k] = _replay(t, tok)
        plain[k] = _replay(t, tok, think_budget=10 ** 9, replan_max=0)
    loop1 = "First, compute the interval. " + "So the standard error is about 0.0246. Let me check that again. " * 40
    base = open(os.path.join(_FIX, runs["run2"][0]), encoding="utf-8").read()[:6000]
    loop2 = base + (" " + base[2000:3500]) * 6
    l1 = _replay(loop1, len(loop1) // 3, think_budget=10 ** 9, replan_max=0)
    l2 = _replay(loop2, len(loop2) // 3, think_budget=10 ** 9, replan_max=0)
    ck("RS1 the watch on the real transcripts: Bonsai run 2 stopped for re-planning at about a quarter of its thinking "
       "(every figure and the outline were done), run 1 at the 4,096 budget, Ornith at the budget; with no budget and "
       "no re-planning rule the loop rule fires on none of the three; a repeated sentence and a repeated paragraph are "
       "caught as loops",
       got["run2"][0] == "replan" and 0.20 <= got["run2"][2] <= 0.32 and got["run1"][0] == "budget"
       and got["run1"][1] == 4097 and got["ornith"][0] == "budget"
       and all(v[0] is None for v in plain.values()) and l1[0] == "loop" and l1[1] < 400
       and l2[0] == "loop",
       str((got, plain, l1, l2)))


def _j(t):
    """json.loads that fails the CHECK, never the suite (a broken router leaves the answer text empty)."""
    try:
        return json.loads(t)
    except ValueError:
        return None


def _inline(ck):
    import ai_reasoning as R
    w = R.Watch(100, 100)
    for ch in ["  ", "<th", "ink>", "Let me ", "think.", "</think>", '{"action"', ': "answer", "text": "x"}']:
        w.feed(content=ch)
    w2 = R.Watch(100, 100)
    for ch in ['{"action": ', '"answer", "text": "y"}']:
        w2.feed(content=ch)
    w3 = R.Watch(100, 100)
    w3.feed(content="<")
    w4 = R.Watch(100, 100)                       # the closing tag itself split: "</th" | "ink>" (the Opus review)
    for ch in ["<think>", "plan it", "</th", "ink>", '{"action": "answer", "text": "z"}']:
        w4.feed(content=ch)
    w5 = R.Watch(10 ** 9, 10 ** 9, replan_max=0)   # "final" ends a chunk, "ized" begins the next: no announcement
    for ch in ["Let's write the final", "ized table now. "]:
        w5.feed(thinking=ch)
    w6 = R.Watch(10 ** 9, 10 ** 9, replan_max=0)   # "final" ends a chunk and IS the end: counted once, next chunk
    for ch in ["Let's write the final", " answer now. ", "More checks. "]:
        w6.feed(thinking=ch)
    w7 = R.Watch(10 ** 9, 10 ** 9, replan_max=0)   # a long announcement split over many chunks: counted once
    for ch in ["Let me", " now write", " out the", " final", " answer.", " Then stop."]:
        w7.feed(thinking=ch)
    ck("RS2 reasoning that arrives inline (<think> in the content, split across chunks, the closing tag split too) is "
       "counted and watched as reasoning, and only what follows </think> is the answer; plain content is untouched; a "
       "stream that ends while the lead is undecided keeps its text; a final-answer phrase split across chunks is "
       "counted once, and a word that only BEGINS like one ('final' | 'ized') is not counted",
       w.thinking_tokens == 3 and "Let me think." in "".join(w.thinking)
       and _j(w.text()) == {"action": "answer", "text": "x"} and w2.thinking_tokens == 0
       and (_j(w2.text()) or {}).get("text") == "y" and w3.text() == "<"
       and _j(w4.text()) == {"action": "answer", "text": "z"} and "plan it" in "".join(w4.thinking)
       and w5.replans == 0 and w6.replans == 1 and w7.replans == 1,
       str((w.thinking_tokens, w.text(), w2.text(), w3.text(), w4.text(), w5.replans, w6.replans, w7.replans)))


def _socket(ck):
    import http.server
    import ai_provider as P
    import ai_reasoning as R
    seen = {"gone": 0}

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.end_headers()
            mode = body["messages"][-1]["content"]
            try:
                if mode == "loop":
                    for _ in range(20000):
                        self.wfile.write(json.dumps({"message": {"thinking": "Let me check that again. Same "
                                                                             "thing as before, once more. "},
                                                     "done": False}).encode() + b"\n")
                        self.wfile.flush()
                        time.sleep(0.0005)
                elif mode == "bad":
                    self.wfile.write(b"not json\n")
                elif mode in ("cancel", "eof"):            # one chunk, then silence (cancel) or the end (eof)
                    self.wfile.write(json.dumps({"message": {"thinking": "a first thought. "}, "done": False})
                                     .encode() + b"\n")
                    self.wfile.flush()
                    if mode == "cancel":
                        time.sleep(3)
                elif mode == "error":
                    self.wfile.write(json.dumps({"error": "model runner has unexpectedly stopped"}).encode() + b"\n")
                elif mode == "stall":                       # chunks for 0.9 s, then nothing for 4 s
                    for _ in range(3):
                        self.wfile.write(json.dumps({"message": {"thinking": "x "}, "done": False}).encode() + b"\n")
                        self.wfile.flush()
                        time.sleep(0.3)
                    time.sleep(4)
                else:
                    for piece in ['{"action": "answer", ', '"text": "ok"}']:
                        self.wfile.write(json.dumps({"message": {"thinking": "", "content": piece},
                                                     "done": False}).encode() + b"\n")
                    self.wfile.write(json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop",
                                                 "model": "m:1", "load_duration": 7_040_000_000,
                                                 "prompt_eval_count": 120, "prompt_eval_cached_count": 4000,
                                                 "prompt_eval_duration": 498_000_000, "eval_count": 9,
                                                 "eval_duration": 200_000_000}).encode() + b"\n")
            except OSError:
                seen["gone"] += 1                   # the client closed the connection: Ollama would stop here

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    c = R.controls({"num_ctx": 16384})
    try:
        st, meta = P.step([{"role": "user", "content": "ok"}], model="m:1", controls=c, timeout=20, base=base)
        u = meta["usage"]
        try:
            P.step([{"role": "user", "content": "loop"}], model="m:1", controls=c, timeout=20, base=base)
            cut = None
        except P.ThinkingCut as e:
            cut = e
        time.sleep(0.5)
        try:
            P.step([{"role": "user", "content": "bad"}], model="m:1", controls=c, timeout=20, base=base)
            bad = None
        except P.ProviderError as e:
            bad = str(e)
        other = {}
        for mode, tmo in (("eof", 20), ("error", 20), ("stall", 1.0), ("cancel", 20)):
            cn = P.Cancel()
            if mode == "cancel":                   # set from another thread while the read waits (Fable's S3)
                threading.Timer(0.5, cn.set).start()
            t0 = time.time()
            try:
                P.step([{"role": "user", "content": mode}], model="m:1", controls=c, timeout=tmo, base=base, cancel=cn)
                other[mode] = ("no error", round(time.time() - t0, 2))
            except P.ProviderError as e:
                other[mode] = (str(e), round(time.time() - t0, 2))
    finally:
        srv.shutdown()
    ck("RS3 the stream over a real socket: an answer's figures come from Ollama's final line (load 7.04 s, 120 prompt "
       "tokens evaluated and 4,000 read from the cache, 9 generated); a stopped turn raises ThinkingCut with its notes "
       "and closes the connection -- the server's next write fails, as Ollama's would; a line that is not JSON is an "
       "error",
       st == {"action": "answer", "text": "ok"} and u["load_ms"] == 7040 and u["prompt_tokens"] == 120
       and u["prompt_cached"] == 4000 and u["eval_tokens"] == 9 and u["done_reason"] == "stop"
       and cut is not None and cut.why == "loop" and "Same thing" in cut.notes and seen["gone"] >= 1
       and bad is not None and "not JSON" in bad
       and other["cancel"][0] == "cancelled" and other["cancel"][1] < 2.5
       and "ended before it finished" in other["eof"][0] and "reported an error" in other["error"][0]
       and other["stall"][0] == "deadline" and other["stall"][1] < 1.85,
       str((st, u, cut and cut.why, seen, bad, other)))


def _stream_fake(bodies, script):
    """A stand-in stream: `script(body)` yields (thinking, content) pairs, then a final line."""
    def post(url, body, timeout, cancel, on_chunk):
        bodies.append(body)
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


def _forced(ck):
    import ai_provider as P
    import ai_reasoning as R

    def endless(body):
        if body["format"] is P.ANSWER_SCHEMA:
            yield "", '{"action": "answer", "text": "Not established."}', None
            yield "", "", {"done_reason": "stop", "model": "m:1"}
            return
        i = 0
        while True:
            i += 1
            yield f"step {i} of my working, a new thought each time number {i}. ", "", None
    bodies = []
    c = R.controls({"num_ctx": 16384, "think": "medium", "think_budget": 1024,
                    "options": {"temperature": 1.0, "top_p": 0.95, "top_k": 20}})
    res = P.answer("Is there an edge?", lambda *a: (200, b"{}"), model="m:1", controls=c,
                   stream_post=_stream_fake(bodies, endless))
    first, forced = (bodies + [{}, {}])[:2]

    def never(body):
        i = 0
        while True:
            i += 1
            yield f"thinking forever, idea {i} differs from idea {i - 1}. ", "", None
    bodies2 = []
    res2 = P.answer("Is there an edge?", lambda *a: (200, b"{}"), model="m:1", controls=c,
                    stream_post=_stream_fake(bodies2, never))

    def length_stop(body):
        if body["format"] is P.ANSWER_SCHEMA:
            yield "", '{"action": "answer", "text": "Answered after the cap."}', None
            yield "", "", {"done_reason": "stop"}
            return
        yield "a little thought. ", '{"action": "an', None
        yield "", "", {"done_reason": "length"}
    bodies3 = []
    res3 = P.answer("q", lambda *a: (200, b"{}"), model="m:1", controls=c,
                    stream_post=_stream_fake(bodies3, length_stop))
    late = []

    def slow_clock_post(url, body, timeout, cancel, on_chunk):
        late.append(body)
        if body["format"] is P.ANSWER_SCHEMA:
            on_chunk({"message": {"content": '{"action": "answer", "text": "late"}'}, "done": False})
            return 200, {"done": True, "done_reason": "stop"}, None
        i = 0
        while True:
            i += 1
            stop = on_chunk({"message": {"thinking": f"idea {i} is new. "}, "done": False})
            if stop:
                now["t"] = 2999.5                 # the stopped turn took nearly all of the job's time
                return 200, {}, stop
    now = {"t": 0.0}
    try:
        P.run_turn([{"role": "user", "content": "q"}], "m:1", c, timeout=3000, stream_post=slow_clock_post,
                   clock=lambda: now["t"])
        late_err = None
    except P.ProviderError as e:
        late_err = str(e)
    unverified = "unverified" in json.dumps(forced.get("messages")) and "must not appear" in json.dumps(
        forced.get("messages"))

    def forced_says(text_or_step, thinking="the standard error is 0.0246 so the interval is 54.2 to 63.8. "):
        def script(body):
            if body["format"] is P.ANSWER_SCHEMA:
                st = text_or_step if isinstance(text_or_step, dict) else {"action": "answer", "text": text_or_step}
                yield "", json.dumps(st), None
                yield "", "", {"done_reason": "stop"}
                return
            while True:
                yield thinking, "", None
        return script
    # a figure that is only in the stopped turn's notes is never a source: the forced answer quoting it loses it
    b_notes = []
    r_notes = P.answer("Is there an edge?", lambda *a: (200, b"{}"), model="m:1", controls=c,
                       stream_post=_stream_fake(b_notes, forced_says("The standard error is 0.0246. Nothing is "
                                                                     "established.")))
    # an empty forced answer, a forced call that asks for a tool, and an empty answer the model gave on its own: each is
    # an honest failure, never "No answer could be supported" with error None (the Opus review)
    r_empty = P.answer("q", lambda *a: (200, b"{}"), model="m:1", controls=c,
                       stream_post=_stream_fake([], forced_says("  ")))
    r_tool = P.answer("q", lambda *a: (200, b"{}"), model="m:1", controls=c,
                      stream_post=_stream_fake([], forced_says({"action": "tool", "tool": "model_record"})))

    def own_empty(body):
        yield "", '{"action": "answer", "text": ""}', None
        yield "", "", {"done_reason": "stop"}
    r_own = P.answer("q", lambda *a: (200, b"{}"), model="m:1", controls=c, stream_post=_stream_fake([], own_empty))
    # a turn budget under 768: the forced call thinks no more than the turn could
    c512 = R.controls({"num_ctx": 16384, "think_budget": 512})
    b512 = []
    P.answer("q", lambda *a: (200, b"{}"), model="m:1", controls=c512, stream_post=_stream_fake(b512, endless))
    ck("RS4 a stopped turn is never the end: the budget is told at the start; the forced final call has its OWN "
       "allowance (768 + 2,048 + 256), the answer-only shape, think false SENT, the card's options and the model's own "
       "notes; the answer comes back with the cut recorded; a second stop is an honest 'reasoning budget' failure with "
       "its figures, never a silent end; Ollama's own length stop with no JSON is treated as a stop; the notes go "
       "in labelled UNVERIFIED with 'a figure the evidence does not show must not appear'; no forced call starts "
       "after the job's deadline",
       "1024 tokens of reasoning" in first["messages"][0]["content"] and first.get("think") == "medium"
       and first["options"]["num_predict"] == 1024 + 2048 + 256 and first["options"]["temperature"] == 1.0
       and forced.get("format") is P.ANSWER_SCHEMA and forced.get("think") is False
       and forced["options"]["num_predict"] == R.FINAL_THINK_BUDGET + 2048 + 256
       and any("working notes" in m["content"] for m in forced["messages"])
       and "Not established." in res["text"] and res["error"] is None and res["usage"]["forced"] == 1
       and res["usage"]["cuts"][0]["cut"] == "budget" and res2["error"].startswith("reasoning budget")
       and "kept reasoning past its budget" in res2["text"] and res2["usage"]["forced"] == 1
       and res3["error"] is None and "Answered after the cap." in res3["text"]
       and res3["usage"]["cuts"][0]["cut"] == "length" and unverified
       and late_err in ("deadline",) and len(late) == 1
       and len(bodies2) == 2 and bodies2[1].get("format") is P.ANSWER_SCHEMA
       and r_notes["error"] is None and "0.0246" not in r_notes["text"]
       and any("0.0246" in x for x in r_notes["removed"]) and "Nothing is established." in r_notes["text"]
       and r_notes.get("no_data") is True and P.NO_DATA_NOTICE in r_notes["text"]
       and str(r_empty["error"]).startswith("reasoning budget") and "empty" in r_empty["error"]
       and str(r_tool["error"]).startswith("reasoning budget") and "asked for a tool" in r_tool["error"]
       and r_own["error"] == "empty answer" and "No answer could be supported" not in r_own["text"]
       and len(b512) == 2 and b512[1]["options"]["num_predict"] == 512 + 2048 + 256,
       str((first.get("options"), forced.get("think"), res.get("usage"), res2.get("error"), res3.get("usage"),
            len(bodies2), r_notes, r_empty.get("error"), r_tool.get("error"), r_own.get("error"),
            [b["options"]["num_predict"] for b in b512])))


def _settings(ck):
    import ai_provider as P
    import ai_reasoning as R
    import ai_resources as AR
    import ai_tools
    models, problems = AR.approved({"ai_models": {
        "small:1": {"num_ctx": 12288},
        "tight:1": {"num_ctx": 12288, "think_budget": 4096},
        "ctx8k:1": {"num_ctx": 8192},
        "off:1": {"think": False, "options": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5}},
        "badopt:1": {"options": {"temp": 1}}, "badrange:1": {"options": {"top_p": 3}},
        "badexp:1": {"experimental": "yes"}, "tiny:1": {"num_ctx": 4096},
        "int1:1": {"think": 1}, "int0:1": {"final_think": 0}}})
    # the smallest approved setting must still hold ONE tool result at its largest (Fable's S1: at 8,192 every tool
    # was refused "the context is full" and the model answered from nothing): a 60,000-character payload, cut to
    # MAX_RESULT_CHARS, is read and the model answers from it -- every prompt sent inside the cap
    cap_seen, sent = [], []

    def fake(url, body, timeout, cancel, on_chunk):
        sent.append(body)
        cap_seen.append(sum(len(m["content"]) for m in body["messages"]))
        has_result = any("tool_result" in m["content"] for m in body["messages"] if m["role"] == "user")
        st = {"action": "answer", "text": "fine"} if has_result else {"action": "tool", "tool": "model_record"}
        on_chunk({"message": {"content": json.dumps(st)}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop"}
        on_chunk(last)
        return 200, last, None
    big = json.dumps({"buckets": [{"bucket": f"b{i}", "n": i, "pad": "x" * 50} for i in range(800)]}).encode()
    c = R.controls(models.get("small:1"))
    res = P.answer("How has the model done against Kalshi?", lambda *a: (200, big), model="small:1", controls=c,
                   stream_post=fake)
    cap = int(R.prompt_room(c) * P.CONTEXT_CHARS_PER_TOKEN)
    # both architectures' system prompts (2026-12-09): v2 carries the calculator, and its prompt must fit too
    need = (max(len(P.SYSTEM + json.dumps(ai_tools.describe()) + R.budget_note(c)),
                len(P.system_message("v1", c)), len(P.system_message("v2", c)))
            + 2100 + 200 + P.MAX_RESULT_CHARS + P.RESULT_OVERHEAD)
    ck("RS5 the settings: the prompt room kept (PROMPT_ROOM_MIN) holds the system prompt, the question and ONE tool "
       "result at its largest, and the smallest approved setting really reads one (a 60,000-character payload cut to "
       "12,000, every prompt inside the cap); a budget that leaves less is refused with the reason (an 8,192 context "
       "is refused outright); an unset budget is fitted (12,288 -> 2,816); think false is kept and the card's "
       "non-thinking sampling accepted; an unknown or out-of-range option, a non-boolean experimental flag, think 1 / "
       "final_think 0 (numbers, not settings) and a context too small for any budget are refused",
       set(models) == {"small:1", "off:1"} and models["small:1"]["think_budget"] == 2816
       and models["off:1"]["think"] is False and models["off:1"]["options"]["presence_penalty"] == 1.5
       and any("tight:1" in p and "leaves" in p for p in problems) and any("ctx8k:1" in p for p in problems)
       and any("badopt:1" in p for p in problems) and any("badrange:1" in p for p in problems)
       and any("badexp:1" in p for p in problems) and any("tiny:1" in p for p in problems)
       and any("int1:1" in p for p in problems) and any("int0:1" in p for p in problems)
       and R.PROMPT_ROOM_MIN * P.CONTEXT_CHARS_PER_TOKEN >= need
       and res["error"] is None and [a.get("tool") for a in res["audit"]] == ["model_record"]
       and res.get("evidence") == 1 and len(sent) == 2 and max(cap_seen) <= cap
       and cap_seen[1] > P.MAX_RESULT_CHARS and R.prompt_room(c) == 12288 - (2816 + 2048 + 256),
       str((sorted(models), problems, res.get("error"), res.get("audit"), cap_seen, cap, need)))


def _experimental(ck):
    import shutil
    import ai_queue as Q
    import ai_resources as AR
    import app as AP
    cfg = {"ai_model": BONSAI, "ai_models": {BONSAI: {"label": "Bonsai (experimental)", "experimental": True,
                                                      "timeout_s": 600, "think": "medium"},
                                             "qwen3.5:9b": {"label": "Fast"}}}
    models, problems = AR.approved(cfg)
    dflt = AR.default_model(cfg, models)
    tags = {"models": [{"name": BONSAI, "size": 7.6 * 1024 ** 3, "digest": "dB1"},
                       {"name": "qwen3.5:9b", "size": 6 * 1024 ** 3, "digest": "dQ"}]}
    get = lambda path: tags if path == "/api/tags" else {"models": []}            # noqa: E731
    sig = {n: AR.settings_sig(models[n]) for n in models}
    checks = {BONSAI: {"digest": "dB1", "ok": True, "sig": sig[BONSAI]},
              "qwen3.5:9b": {"digest": "dQ", "ok": True, "sig": sig["qwen3.5:9b"]}}
    rows = lambda probes: {r["name"]: r for r in AR.snapshot(cfg, get=get, ram_fn=lambda: None,  # noqa: E731
                                                             vram_fn=lambda: None, checks=checks,
                                                             probes=probes)["models"]}
    before, old = rows({}), rows({BONSAI: {"digest": "dOLD", "ok": True, "sig": sig[BONSAI]}})
    passed = rows({BONSAI: {"digest": "dB1", "ok": True, "sig": sig[BONSAI]}})
    moved = rows({BONSAI: {"digest": "dB1", "ok": True, "sig": "a-pass-at-other-settings"}})
    failed = rows({BONSAI: {"digest": "dB1", "ok": False, "failures": ["no answer at its budget"], "sig": sig[BONSAI]}})
    tmp = tempfile.mkdtemp(prefix="aiq_bonsai_")
    saved_dir, saved = os.environ.get("VIGIL_AI_QUEUE_DIR"), (AP._SIM_TOKEN, AP._pc_note_seen)
    os.environ["VIGIL_AI_QUEUE_DIR"] = tmp
    AP._SIM_TOKEN, AP._pc_note_seen = "guard-token", (lambda *a, **k: None)
    try:
        status = {"state": "idle", "default": dflt, "models": list(passed.values())}
        c = AP.app.test_client()
        c.post("/api/pc/ai/claim", json={"status": status, "want": False}, headers={"X-Sim-Token": "guard-token"})
        asked = c.post("/api/ai/ask", json={"question": "q", "model": BONSAI}).get_json() or {}
        job = (c.post("/api/pc/ai/claim", json={"want": True}, headers={"X-Sim-Token": "guard-token"}).get_json()
               or {}).get("job") or {}
        Q.cancel(job.get("id"))
    finally:
        AP._SIM_TOKEN, AP._pc_note_seen = saved
        if saved_dir is None:
            os.environ.pop("VIGIL_AI_QUEUE_DIR", None)
        else:
            os.environ["VIGIL_AI_QUEUE_DIR"] = saved_dir
        shutil.rmtree(tmp, ignore_errors=True)
    ck("RS6 an experimental model is never the default (not even when ai_model names it) and is offered only with a "
       "probe PASS for the digest installed now and the settings it runs under -- not before, not for an older "
       "digest, not for a PASS at other settings, not after a FAIL, which names why; Bonsai's 75-character identifier goes through the list, the selector, the ask route and the claim "
       "intact",
       BONSAI in models and not problems and dflt == "qwen3.5:9b" and not before[BONSAI]["eligible"]
       and "--ai-probe" in before[BONSAI]["why"] and not old[BONSAI]["eligible"] and passed[BONSAI]["eligible"]
       and not moved[BONSAI]["eligible"]
       and passed[BONSAI]["experimental"] is True and not failed[BONSAI]["eligible"]
       and "no answer at its budget" in failed[BONSAI]["why"] and asked.get("model") == BONSAI
       and job.get("model") == BONSAI and job.get("timeout_s") == 600,
       str((dflt, before.get(BONSAI), passed.get(BONSAI, {}).get("eligible"), asked, job)))


def _probe(ck):
    import types
    import ai_probe
    import ai_provider as P
    spec = {"timeout_s": 600, "num_ctx": 16384, "think": "medium", "think_budget": 4096, "kv_gb": 1.0,
            "options": {"temperature": 1.0, "top_p": 0.95, "top_k": 20}}

    def make(no_answer_at=None, gpu=1.0, think_off_thinks=False, temp=1.0, raise_at=None, empty_at=None, clock=None):
        calls = {"unload": 0}
        loaded = {"on": False}

        def stream_post(url, body, timeout, cancel, on_chunk):
            loaded["on"] = True
            th = body.get("think")
            thinking = 40 if th is not False else (30 if think_off_thinks else 0)
            for i in range(thinking):
                on_chunk({"message": {"thinking": f"t{i} "}, "done": False})
            on_chunk({"message": {"content": '{"action": "answer", "text": "fine"}'}, "done": False})
            last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "load_duration": 7e9 if calls[
                "unload"] == 1 and not calls.get("seen") else 5e6, "prompt_eval_count": 4000,
                "prompt_eval_cached_count": 0, "prompt_eval_duration": 1.3e9, "eval_count": 41,
                "eval_duration": 9e8}
            if body["options"]["num_ctx"] != 16384:
                last["load_duration"] = 6.5e9
            calls["seen"] = True
            on_chunk(last)
            return 200, last, None

        def answer(q, fetch, model=None, context=None, deadline_s=None, cancel=None, controls=None, **kw):
            b = controls["think_budget"]
            if raise_at == b:
                raise RuntimeError("a stand-in that raises")
            if empty_at == b:
                return {"text": "Vigil AI's model gave an empty answer.", "error": "empty answer",
                        "usage": {"forced": 0, "thinking_tokens": b}}
            if no_answer_at == b:
                return {"text": "kept reasoning", "error": "reasoning budget: no answer (budget after budget)",
                        "usage": {"forced": 1, "thinking_tokens": b}}
            forced = 1 if b < 2048 else 0
            return {"text": "Not established.", "error": None, "usage": {"forced": forced, "thinking_tokens": b - 100}}
        io = types.SimpleNamespace(
            show=lambda m: {"capabilities": ["completion", "thinking"], "thinking": {"values": [True, False, "medium"],
                                                                                    "default": True},
                            "details": {"family": "qwen35", "quantization_level": "Q2_0"},
                            "model_info": {"qwen35.context_length": 262144}, "template": "x" * 50},
            tags=lambda: {BONSAI: {"size_gb": 7.6, "digest": "dB1"}},
            ps=lambda: [{"name": BONSAI, "size_gb": 9.4, "vram_gb": round(9.4 * gpu, 2)}] if loaded["on"] else [],
            unload=lambda m: calls.__setitem__("unload", calls["unload"] + 1), vram=lambda: {"total_gb": 12.0},
            stream_post=stream_post, answer=answer,
            json_check=lambda model, think=None, num_ctx=None, cancel=None, controls=None, **kw: {
                "ok": True, "passed": 5, "n": 5, "failures": [], "kw": kw},
            clock=clock or time.time)
        return io
    good = ai_probe.run(BONSAI, spec, io=make(), log=lambda m: None, seeds=(1, 2))
    bad = ai_probe.run(BONSAI, spec, io=make(no_answer_at=4096, gpu=0.73, think_off_thinks=True), log=lambda m: None,
                       seeds=(1, 2))
    greedy = ai_probe.run(BONSAI, dict(spec, options={"temperature": 0}), io=make(), log=lambda m: None, seeds=(1,))
    # an attempt that raised, or came back empty, at the configured budget is NO answer (the Opus review)
    raised = ai_probe.run(BONSAI, spec, io=make(raise_at=4096), log=lambda m: None, seeds=(1,))
    empty = ai_probe.run(BONSAI, spec, io=make(empty_at=4096), log=lambda m: None, seeds=(1,))
    # the probe's own time cap: a clock past PROBE_MAX_S skips what is left, and the verdict fails honestly
    tick = {"t": 0.0}

    def jumpy():
        tick["t"] += 400.0
        return tick["t"]
    capped = ai_probe.run(BONSAI, spec, io=make(clock=jumpy), log=lambda m: None, seeds=(1, 2))
    srv = ai_probe.for_server(good)
    tr = good["metrics"]["transition"]
    import inspect
    import pc_worker as W
    ck("RS7 the probe: PASS when every attempt at the configured budget answers (cold load 7 s, ~3,077 prompt "
       "tokens/s on the long prompt, the context cache measured at 1.04 GB over the file); FAIL when an attempt at the "
       "configured budget gives no answer; warnings for 73% on the GPU, think false not honoured, greedy decoding on a "
       "reasoning model and a reload on a context change; the transition table counts self-finished, forced and no "
       "answer per budget; the site's copy carries no long text; --ai-probe is a PC command",
       good["ok"] is True and not good["failures"] and good["metrics"]["load_cold_s"] == 7.0
       and good["metrics"]["prompt_rate_long"] == 3076.9 and good["metrics"]["kv_gb_measured"] == 1.04
       and tr["1024"]["forced_answered"] == 2 and tr["4096"]["self_finished"] == 2 and tr["4096"]["no_answer"] == 0
       and bad["ok"] is False and any("configured budget" in f for f in bad["failures"])
       and any("73%" in w for w in bad["warnings"]) and any("think false did not stop" in w for w in bad["warnings"])
       and any("reloads the model" in w for w in good["warnings"])
       and any("greedy decoding" in w for w in greedy["warnings"])
       and all(len(v.get("text") or "") <= 300 and "text_raw" not in v and "removed" not in v
               for v in srv["steps"].values() if isinstance(v, dict))
       and raised["ok"] is False and empty["ok"] is False and capped["ok"] is False
       and any("skipped" in (v or {}) for v in capped["steps"].values() if isinstance(v, dict))
       and good["steps"]["json_check"]["kw"].get("turn_timeout") == 600
       and '"--ai-probe"' in inspect.getsource(W) and "ai_probe.run(name, spec" in inspect.getsource(W._ai_probe)
       and P.ANSWER_SCHEMA["properties"]["action"]["enum"] == ["answer"],
       str((good["ok"], good["failures"], good["warnings"], good["metrics"], bad["failures"], bad["warnings"])))


def _json_check(ck):
    import ai_provider as P
    import ai_reasoning as R
    bodies = []

    def fake(url, body, timeout, cancel, on_chunk):
        bodies.append(body)
        q = json.loads(body["messages"][-1]["content"])["question"]
        # v2's step keys (step protocol 2, 2026-12-11): arguments under "tool_args"; the sixth turn needs the
        # calculator with its inputs
        st = {"action": "answer", "text": "Nothing clears."} if ("Answer" in q or "bet" in q) else \
            {"action": "tool", "tool": "calc", "tool_args": {"op": "percent_of", "part": 52, "whole": 100}} \
            if "52 came true" in q else {"action": "tool", "tool": "pick6_nfl_check", "tool_args": {}}
        on_chunk({"message": {"content": json.dumps(st)}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop"}
        on_chunk(last)
        return 200, last, None
    c = R.controls({"num_ctx": 24576, "think_budget": 1024, "options": {"temperature": 1.0, "top_k": 20}})
    res = P.json_check("m:1", num_ctx=24576, controls=c, stream_post=fake)
    first5 = list(bodies)

    # Fable's S2: a model stopped on EVERY turn and forced to "I cannot tell" passed all five and would then answer
    # every question from nothing. Its two tool turns now fail (it never asked for a tool).
    def always_cut(url, body, timeout, cancel, on_chunk):
        if body["format"] is P.ANSWER_SCHEMA:
            on_chunk({"message": {"content": '{"action": "answer", "text": "I cannot tell."}'}, "done": False})
            last = {"done": True, "done_reason": "stop"}
            on_chunk(last)
            return 200, last, None
        i = 0
        while True:
            i += 1
            stop = on_chunk({"message": {"thinking": f"thought {i} is a new one. "}, "done": False})
            if stop:
                return 200, {}, stop
    cut = P.json_check("m:1", controls=c, stream_post=always_cut)

    def nodata(url, body, timeout, cancel, on_chunk):          # answers every turn, never asks for data
        on_chunk({"message": {"content": '{"action": "answer", "text": "I cannot tell without data."}'},
                  "done": False})
        last = {"done": True, "done_reason": "stop"}
        on_chunk(last)
        return 200, last, None
    nd = P.json_check("m:1", controls=c, stream_post=nodata)

    def down(url, body, timeout, cancel, on_chunk):            # the machine, not the model
        raise P.ProviderError("the local model's stream ended before it finished")
    dn = P.json_check("m:1", controls=c, stream_post=down)
    turn_t = []

    def timed(url, body, timeout, cancel, on_chunk):
        turn_t.append(timeout)
        return fake(url, body, timeout, cancel, on_chunk)
    P.json_check("m:1", controls=c, stream_post=timed, turn_timeout=120, timeout=5 * 120 + 60)
    ck("RS8 the strict JSON check runs as answers run: every call at the model's own num_ctx (24,576 here, never the "
       "old 8,192) with its own sampling options, streamed, the budget told in the system prompt; it PASSES a model "
       "that asks for a registered tool on the two tool turns and the calculator with its inputs on the third; a model "
       "stopped on every turn and forced to answer FAILS (the three tool turns, 6 forced finals counted), as does one "
       "that answers every turn from nothing; a stream the machine cut leaves the check NOT JUDGED; each turn has the "
       "model's own time limit",
       len(first5) == 6 and all(b["options"]["num_ctx"] == 24576 and b["options"]["temperature"] == 1.0
                                and b["stream"] is True and "tokens of reasoning" in b["messages"][0]["content"]
                                for b in first5) and res.get("forced") == 0 and res["ok"] is True
       and res["passed"] == 6
       and cut["ok"] is False and cut["forced"] == 6 and cut["passed"] == 3
       and sum("stopped before asking for a tool" in f for f in cut["failures"]) == 3
       and nd["ok"] is False and nd["passed"] == 3 and dn["ok"] is None and len(dn["infra"]) == 5
       and len(turn_t) == 6 and all(t <= 120 for t in turn_t),
       str((res, cut, nd, dn, turn_t)))


def _state_merge(ck):
    import shutil
    import pc_worker as W
    tmp = tempfile.mkdtemp(prefix="ai_state_")
    path = os.path.join(tmp, "state.json")
    try:
        lane = W._ai_state_load(path)                         # the lane's copy, read at its start
        lane["checks"]["qwen3.5:9b"] = {"digest": "dQ", "ok": True, "sig": "s1", "at": 100.0}
        W._ai_state_save(lane, path)
        cli = W._ai_state_load(path)                          # the command-line probe, a second process
        time.sleep(0.02)
        cli["probe"][BONSAI] = {"digest": "dB1", "ok": True, "sig": "s2", "at": 200.0}
        cli["checks"][BONSAI] = {"digest": "dB1", "ok": True, "sig": "s2", "at": 200.0}
        W._ai_state_save(cli, path)
        seen = W._ai_state_refresh(lane, path)                # the lane's next look: it sees the probe's PASS
        lane_has = (lane["probe"].get(BONSAI) or {}).get("ok")
        # the lane then records something of its own: its save must not erase the probe's verdict
        lane["bench"]["qwen3.5:9b"] = "dQ"
        lane["checks"]["qwen3.5:9b"] = {"digest": "dQ", "ok": True, "sig": "s1", "at": 300.0}
        W._ai_state_save(lane, path)
        disk = W._ai_state_load(path)
        # an OLDER verdict from a stale copy never overwrites a newer one
        stale = W._ai_state_load(path)
        stale["probe"][BONSAI] = {"digest": "dB1", "ok": False, "sig": "s2", "at": 150.0}
        W._ai_state_save(stale, path)
        after = W._ai_state_load(path)
        again = W._ai_state_refresh(lane, path)
        raw_keys = set(json.load(open(path)))                 # what is written: the four sections, no bookkeeping
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ck("RS9 the lane and a command-line probe are two processes with two copies of the record (Fable's S4): the lane "
       "reads a verdict the probe wrote at its next look (by the file's mtime), the lane's own save merges and never "
       "erases it, and a stale copy's OLDER verdict never overwrites a newer one",
       seen is True and lane_has is True and disk["probe"][BONSAI]["ok"] is True
       and disk["checks"][BONSAI]["ok"] is True and disk["bench"].get("qwen3.5:9b") == "dQ"
       and disk["checks"]["qwen3.5:9b"]["at"] == 300.0 and after["probe"][BONSAI]["ok"] is True
       and again is True and raw_keys == {"checks", "bench", "bench_tried", "probe"},
       str((seen, lane_has, disk, after)))

def _silent(ck):
    import socket
    import ai_provider as P
    import ai_reasoning as R
    lst = socket.socket()
    lst.bind(("127.0.0.1", 0))
    lst.listen(4)
    held = []

    def accept():                                   # take the request, then say nothing (a model still loading)
        while True:
            try:
                conn, _ = lst.accept()
            except OSError:
                return
            conn.recv(65536)
            held.append(conn)
    threading.Thread(target=accept, daemon=True).start()
    base = f"http://127.0.0.1:{lst.getsockname()[1]}"
    c = R.controls({"num_ctx": 16384})
    t0 = time.time()
    try:
        P.step([{"role": "user", "content": "ok"}], model="m:1", controls=c, timeout=1.0, base=base)
        silent = ("no error", 0)
    except P.ProviderError as e:
        silent = (str(e), round(time.time() - t0, 2))
    finally:
        lst.close()
        for h in held:
            h.close()
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    port = dead.getsockname()[1]
    dead.close()                                    # nothing listens there: the connection is refused
    try:
        P.step([{"role": "user", "content": "ok"}], model="m:1", controls=c, timeout=5.0,
               base=f"http://127.0.0.1:{port}")
        refused = "no error"
    except P.ProviderError as e:
        refused = str(e)
    ck("RS10 a turn that sent its request and heard nothing for its whole time is the DEADLINE (the model's failure, "
       "counted), within the turn's time -- never 'not answering', which the arena treats as the machine and re-runs; "
       "a refused connection is still the machine",
       silent[0] == "deadline" and silent[1] < 1.85 and not P.is_infra(silent[0])
       and "not answering" in refused and P.is_infra(refused),
       str((silent, refused)))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
