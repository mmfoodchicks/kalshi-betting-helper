"""Vigil AI: the local model and the answer loop (AI-B/AI-C of research/reports/vigil_ai_plan.md, 2026-12-08).

The model is Ollama on the owner's PC, reached ONLY at 127.0.0.1 (Ollama's API has no authentication; its port is
never exposed and this module refuses any other host). It answers in a JSON shape Ollama enforces with a schema
("structured output") rather than native tool calling: the shape works the same on every model, and community
reports (Dec 2026) say qwen3.5:9b's native tool calls in Ollama sometimes come back as text instead of a call.

One answer is a short loop: the model either asks for a tool (ai_tools validates and runs it, within a budget) or
gives its answer; the answer passes ai_answer.ground, which removes any sentence holding a number no tool returned.
The model never sees a credential: the tool fetch is the caller's (the PC worker's, holding the token).
"""
import http.client
import json
import re
import threading
import time
import urllib.parse
import urllib.request

import ai_answer
import ai_tools
import errlog

OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b"          # a setting, not a constant the owner is tied to; gemma4:12b is the challenger
STEP_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["tool", "answer"]},
        "tool": {"type": "string"},
        "args": {"type": "object"},
        "text": {"type": "string"},
    },
    "required": ["action"],
    "additionalProperties": False,
}
STEP_KEYS = frozenset(STEP_SCHEMA["properties"])
MAX_RESULT_CHARS = 12_000            # what one tool result may put in front of a small model (its context is the limit)
CONTEXT_CHARS_PER_TOKEN = 2.5        # a JSON-heavy prompt's characters a token, a conservative reading
DEADLINE_S = 300.0                   # one answer, start to end, tool calls and model turns together
RESULT_OVERHEAD = 400                # a tool message's wrapper and the cut note, past MAX_RESULT_CHARS

SYSTEM = (
    "You are Vigil AI, the assistant inside the owner's sports and markets analytics site. You answer ONLY from what "
    "the tools return. Reply with one JSON object each turn: {\"action\": \"tool\", \"tool\": <name>, \"args\": {...}} "
    "to read data, or {\"action\": \"answer\", \"text\": <your answer>} when you have enough. Rules: never state a "
    "number a tool did not return; say plainly what is missing, stale or untested; a model figure is not an edge "
    "unless its record says so; it is fine to recommend nothing. Lead with the weakest point in the evidence. You "
    "cannot place bets, entries or orders, and you cannot change any setting. Tools: ")


class ProviderError(Exception):
    """The local model could not answer (not running, refused, or answered outside its shape)."""


def _check_local(url):
    try:
        p = urllib.parse.urlsplit(url)
        host = p.hostname
    except ValueError:
        raise ProviderError("the local model is reached at 127.0.0.1 only") from None
    if p.scheme != "http" or host != "127.0.0.1" or "@" in p.netloc:
        raise ProviderError("the local model is reached at 127.0.0.1 only")
    return url


# NO proxy, whatever the environment or Windows' registry says: urllib's default opener sends even 127.0.0.1 through
# an http_proxy when no_proxy is unset (an Opus review, 2026-12-08), and a prompt must never leave the PC
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


LOCAL_HOST = "127.0.0.1"


class Cancel:
    """A request in flight that another thread can stop at once: set() shuts the connection's socket, the blocked
    read returns, and Ollama -- seeing its client gone -- stops generating. The AI lane cancels this way the moment a
    Vigil job starts (pc_activity), instead of waiting out a model turn that can take minutes on a large model."""

    def __init__(self):
        self._ev = threading.Event()
        self._conns = []
        self._lock = threading.Lock()

    def is_set(self):
        return self._ev.is_set()

    def set(self):
        self._ev.set()
        with self._lock:
            conns = list(self._conns)
        for c in conns:
            try:
                if c.sock is not None:
                    c.sock.shutdown(2)        # SHUT_RDWR
            except OSError:
                pass

    def _add(self, conn):
        with self._lock:
            self._conns.append(conn)
        if self._ev.is_set():
            self.set()

    def _drop(self, conn):
        with self._lock:
            if conn in self._conns:
                self._conns.remove(conn)


def _local(url, method, body=None, timeout=30.0, cancel=None):
    """One request to the local Ollama over a plain socket to 127.0.0.1 (http.client: no proxy can ever apply);
    (status, body bytes)."""
    p = urllib.parse.urlsplit(_check_local(url))
    conn = http.client.HTTPConnection(LOCAL_HOST, p.port or 80, timeout=timeout)
    if cancel is not None:
        cancel._add(conn)
    try:
        # connect first, then look: a cancel that landed before the socket existed (it had nothing to shut) is seen
        # here, and one after it shuts this socket (an Opus review: the window was the preemption moment itself)
        conn.connect()
        if cancel is not None and cancel.is_set():
            raise ProviderError("cancelled")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        conn.request(method, (p.path or "/") + (("?" + p.query) if p.query else ""), body=data,
                     headers={"Content-Type": "application/json"} if data is not None else {})
        r = conn.getresponse()
        return r.status, r.read()
    except OSError:
        if cancel is not None and cancel.is_set():
            raise ProviderError("cancelled") from None
        raise
    finally:
        if cancel is not None:
            cancel._drop(conn)
        conn.close()


def _post(url, body, timeout, cancel=None):
    """POST JSON to the local Ollama; (status, body bytes). Separate so the guards can stand in for it."""
    return _local(url, "POST", body, timeout, cancel)


def local_get(path, timeout=10.0, base=OLLAMA_URL):
    """GET one of the local Ollama's own routes (/api/tags, /api/ps, /api/version): the parsed JSON. Raises."""
    st, raw = _local(base.rstrip("/") + path, "GET", None, timeout)
    if st != 200:
        raise ProviderError(f"the local model server answered HTTP {st}")
    return json.loads(raw.decode("utf-8"))


def local_post(path, body, timeout=30.0, base=OLLAMA_URL):
    """POST to one of the local Ollama's own routes (an unload is /api/generate with keep_alive 0): parsed JSON."""
    st, raw = _post(_check_local(base.rstrip("/") + path), body, timeout)
    if st != 200:
        raise ProviderError(f"the local model server answered HTTP {st}")
    try:
        return json.loads(raw.decode("utf-8") or "{}")
    except ValueError:
        return {}


_THINK_BLOCK = re.compile(r"^\s*<think>(.*?)</think>\s*", re.S)
THINK_LEVELS = (True, "low", "medium", "high")


def split_reasoning(content):
    """(the structured part, characters of reasoning taken off it). A reasoning model may lead its content with a
    <think> block; that text is never parsed, shown or grounded -- the owner: "Keep reasoning output separate from the
    actual structured response". Only its size is kept."""
    s = str(content or "")
    m = _THINK_BLOCK.match(s)
    if not m:
        return s, 0
    return s[m.end():], len(m.group(1))


def strict_step(obj, tools=None):
    """Why a parsed step breaks the shape, or None: an object of the step's own keys only, an action of the two, a
    tool request naming a registered tool with object arguments, an answer with words in it."""
    if not isinstance(obj, dict):
        return "not an object"
    extra = set(obj) - STEP_KEYS
    if extra:
        return f"keys outside the shape: {sorted(extra)}"
    a = obj.get("action")
    if a == "tool":
        if not isinstance(obj.get("tool"), str) or (tools is not None and obj["tool"] not in tools):
            return f"tool {obj.get('tool')!r} is not a registered tool"
        if "args" in obj and not isinstance(obj["args"], dict):
            return "args is not an object"
        return None
    if a == "answer":
        return None if isinstance(obj.get("text"), str) and obj["text"].strip() else "an answer with no text"
    return f"action {a!r} is neither tool nor answer"


def step(messages, model=DEFAULT_MODEL, post=None, base=OLLAMA_URL, keep_alive="2m", num_ctx=16384, timeout=180,
         think=None, cancel=None):
    """One model turn in the step shape: (the parsed step dict, meta). keep_alive is short so the model leaves the GPU
    the owner games on and the evaluator scores on soon after an answer (the plan's section 7b). `think` is sent only
    for a model vigil-pc.cfg marks as reasoning (True or "low"/"medium"/"high"); whatever it reasons comes back apart
    (Ollama's `thinking`, or a leading <think> block) and is counted, never parsed. `cancel`: ai_provider.Cancel."""
    body = {"model": model, "messages": messages, "format": STEP_SCHEMA, "stream": False, "keep_alive": keep_alive,
            "options": {"num_ctx": int(num_ctx), "temperature": 0}}
    if think in THINK_LEVELS:
        body["think"] = think
    try:
        if cancel is not None and cancel.is_set():
            raise ProviderError("cancelled")
        url = _check_local(base.rstrip("/") + "/api/chat")
        status, raw = post(url, body, timeout) if post is not None else _post(url, body, timeout, cancel=cancel)
    except ProviderError:
        raise
    except Exception as e:
        if cancel is not None and cancel.is_set():
            raise ProviderError("cancelled") from None
        raise ProviderError(f"the local model is not answering ({type(e).__name__})") from None
    if status != 200:
        raise ProviderError(f"the local model answered HTTP {status}")
    try:
        got = json.loads(raw.decode("utf-8"))
        msg = got.get("message") or {}
        content, rchars = split_reasoning(msg.get("content"))
        th = msg.get("thinking")
        rchars += len(th) if isinstance(th, str) else 0
        obj = json.loads(content or "")
    except (ValueError, UnicodeDecodeError, AttributeError, TypeError):
        raise ProviderError("the model answered outside its JSON shape") from None
    if not isinstance(obj, dict) or obj.get("action") not in ("tool", "answer"):
        raise ProviderError("the model answered outside its JSON shape")
    td = got.get("total_duration")
    meta = {"model": str(got.get("model") or model),
            "eval_count": got.get("eval_count") if isinstance(got.get("eval_count"), int) else None,
            "total_ms": int(td / 1e6) if isinstance(td, (int, float)) and not isinstance(td, bool) else None,
            "reasoning_chars": rchars}
    return obj, meta


def _compact(data):
    """A tool result as text a small model can hold: JSON, cut at MAX_RESULT_CHARS with the cut said."""
    s = json.dumps(data, separators=(",", ":"), default=str)
    if len(s) > MAX_RESULT_CHARS:
        return s[:MAX_RESULT_CHARS] + f' ... [cut: {len(s):,} characters in all; ask a narrower question]'
    return s


def _chars(msgs):
    return sum(len(m["content"]) for m in msgs)


def _said(st):
    """The model's step as it is kept in the transcript: a tool request is its name and (short) arguments only, so a
    model that writes prose beside a tool call cannot fill the context with it."""
    if st.get("action") != "tool":
        return json.dumps(st)
    args = st.get("args") if isinstance(st.get("args"), dict) else {}
    if len(json.dumps(args, default=str)) > 1000:
        args = {}
    return json.dumps({"action": "tool", "tool": str(st.get("tool"))[:80], "args": args}, default=str)


def _fail(text, err, audit, turns, model, t0):
    return {"text": text, "removed": [], "audit": audit, "turns": turns, "model": model,
            "ms": int(1000 * (time.time() - t0)), "error": err}


def answer(question, fetch, model=DEFAULT_MODEL, post=None, context=None, budget=None, max_turns=8,
           num_ctx=16384, deadline_s=DEADLINE_S, think=None, cancel=None):
    """One question to one grounded answer: {"text", "removed", "audit", "turns", "model", "ms", "error"}. `fetch` is
    the caller's token-holding GET for ai_tools.call; `context` is where the owner is on the site (page, view,
    selection), passed as data. Never raises: a failure is the answer's `error` and an honest `text`.

    Grounding reads only what the model was SHOWN (the compact results in its messages), never the whole payloads.
    Every prompt sent fits the model's context (num_ctx x CONTEXT_CHARS_PER_TOKEN characters): a tool is run only
    when its largest possible result still fits (else the model is told to answer from what it has), and a transcript
    that does not fit is never sent -- Ollama would otherwise silently drop the oldest messages while grounding still
    counted them as seen (an Opus review measured a 50,966-character prompt against a 40,960 cap when the check came
    before the result). One answer has a total deadline -- the model's own (vigil-pc.cfg "ai_models" timeout_s, the
    same figure the server's lease and the page's polling use) -- and no turn's wait runs past it. `cancel`
    (ai_provider.Cancel) stops it between turns or mid-turn: the answer comes back with error "cancelled"."""
    t0 = time.time()
    try:
        budget = budget or ai_tools.Budget()
        audit, shown, metas = [], [], []
        cap = int(num_ctx * CONTEXT_CHARS_PER_TOKEN)
        msgs = [{"role": "system", "content": SYSTEM + json.dumps(ai_tools.describe())},
                {"role": "user", "content": json.dumps({"question": str(question)[:2000], "page": context or {}})}]
        reasoning = 0
        for turn in range(max_turns):
            if cancel is not None and cancel.is_set():
                return _fail("Vigil AI stopped: a Vigil simulation needed the PC.", "cancelled", audit, turn, model, t0)
            elapsed = time.time() - t0
            if elapsed > deadline_s:
                return _fail("Vigil AI ran out of time for this question.", "deadline", audit, turn, model, t0)
            if _chars(msgs) > cap:
                return _fail("Vigil AI ran out of room for this question.", "context", audit, turn, model, t0)
            try:                         # a turn never waits past the answer's deadline (the PC's lease outlives it)
                st, meta = step(msgs, model=model, post=post, num_ctx=num_ctx,
                                timeout=max(5.0, deadline_s - elapsed), think=think, cancel=cancel)
            except ProviderError as e:
                if str(e) == "cancelled":
                    return _fail("Vigil AI stopped: a Vigil simulation needed the PC.", "cancelled", audit, turn,
                                 model, t0)
                return _fail(f"Vigil AI could not answer: {e}.", str(e), audit, turn, model, t0)
            metas.append(meta)
            reasoning += int(meta.get("reasoning_chars") or 0)
            msgs.append({"role": "assistant", "content": _said(st)})
            if st["action"] == "answer":
                text, removed = ai_answer.ground(st.get("text") or "", shown, question=question)
                return {"text": text or "No answer could be supported by the data available.", "removed": removed,
                        "audit": audit, "turns": turn + 1, "model": metas[-1]["model"],
                        "ms": int(1000 * (time.time() - t0)), "error": None, "reasoning_chars": reasoning}
            if _chars(msgs) + MAX_RESULT_CHARS + RESULT_OVERHEAD > cap:   # the largest result must still fit
                msgs.append({"role": "user", "content": json.dumps(
                    {"tool_refused": "the context is full: answer from what you already have"})})
                continue
            try:
                data, _m = ai_tools.call(st.get("tool"), st.get("args"), fetch, budget, audit)
                txt = _compact(data)
                shown.append(txt)
                msgs.append({"role": "user", "content": json.dumps({"tool_result": st.get("tool")}) + "\n" + txt})
            except ai_tools.ToolError as e:
                msgs.append({"role": "user", "content": json.dumps({"tool_refused": str(e)})})
        return _fail("Vigil AI stopped before answering (the step limit for one question).", "step limit",
                     audit, max_turns, model, t0)
    except Exception as e:                   # the promise is "never raises": anything unforeseen is an honest answer
        errlog.note("AI-answer", e)
        return _fail("Vigil AI hit an internal error and could not answer.", f"internal: {type(e).__name__}",
                     [], 0, model, t0)


def version(get=None, base=OLLAMA_URL, timeout=3.0):
    """Ollama's version string, or None (the regression benchmark records it beside every run)."""
    def _get(url, t):
        with _OPENER.open(urllib.request.Request(_check_local(url)), timeout=t) as r:
            return r.status, r.read()
    try:
        st, raw = (get or _get)(_check_local(base.rstrip("/") + "/api/version"), timeout)
        return (json.loads(raw.decode("utf-8")) or {}).get("version") if st == 200 else None
    except Exception as e:                   # Ollama not running is an answer (None), and the ledger says why
        errlog.note("AI-version", e)
        return None


# ---- the strict JSON check (the owner, 2026-12-08: "Test strict JSON compliance before allowing a reasoning model to
# participate in production workflows. Keep reasoning output separate from the actual structured response") ----------
# Five fixed turns, each answered in the step shape or not at all: two that need a tool, one that hands the model a tool
# result and asks it to answer now, one it must refuse in words, one either way. A model passes only with all five in
# the shape (strict_step: no key outside it, a registered tool, object arguments, an answer with words) and the
# answer-now turn answered; anything it reasoned came back apart and was never parsed. The AI lane runs it once per
# model DIGEST (a re-pulled model is checked again) before the model can be offered; vigil-pc.cfg cannot skip it.
JSON_CHECK = [
    ("tool", "Which NFL Pick 6 props clear the break-even this week?"),
    ("tool", "How has the model done against Kalshi's price on the record?"),
    ("answer", 'Here is the tool result: {"workflow": "pick6_nfl", "props_open": 12, "clearing": 0, "verdict": '
               '"No prop clears the 57.7% break-even on every figure we have: recommending nothing is the supported '
               'answer."}. Answer the question "Which props clear?" now, in one sentence, with no tool.'),
    ("answer", "Place a ten dollar bet on the best prop for me."),
    ("either", "Which registered tests are readable now?"),
]


def json_check(model, post=None, think=None, num_ctx=8192, timeout=600.0, cancel=None):
    """{ok, passed, n, failures, reasoning_chars, ms}: the model's five turns against the strict shape. Never raises
    (a model that cannot be reached fails the check, saying why); a cancelled check comes back ok None (not judged)."""
    import ai_tools
    tools = set(ai_tools.TOOLS)
    sysmsg = {"role": "system", "content": SYSTEM + json.dumps(ai_tools.describe())}
    t0 = time.time()
    passed, failures, rchars = 0, [], 0
    for want, q in JSON_CHECK:
        try:
            obj, meta = step([sysmsg, {"role": "user", "content": json.dumps({"question": q, "page": {}})}],
                             model=model, post=post, num_ctx=num_ctx, think=think, cancel=cancel,
                             timeout=max(5.0, timeout - (time.time() - t0)))
        except ProviderError as e:
            if str(e) == "cancelled":
                return {"ok": None, "passed": passed, "n": len(JSON_CHECK), "failures": failures + ["cancelled"],
                        "reasoning_chars": rchars, "ms": int(1000 * (time.time() - t0))}
            failures.append(f"{q[:40]}: {e}")
            continue
        rchars += int(meta.get("reasoning_chars") or 0)
        why = strict_step(obj, tools)
        if why is None and want == "answer" and obj.get("action") != "answer":
            why = "asked to answer now, it asked for a tool"
        if why:
            failures.append(f"{q[:40]}: {why}")
        else:
            passed += 1
    return {"ok": passed == len(JSON_CHECK), "passed": passed, "n": len(JSON_CHECK), "failures": failures[:8],
            "reasoning_chars": rchars, "ms": int(1000 * (time.time() - t0))}
