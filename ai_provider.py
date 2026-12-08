"""Vigil AI: the local model and the answer loop (AI-B/AI-C of research/reports/vigil_ai_plan.md, 2026-12-08).

The model is Ollama on the owner's PC, reached ONLY at 127.0.0.1 (Ollama's API has no authentication; its port is
never exposed and this module refuses any other host). It answers in a JSON shape Ollama enforces with a schema
("structured output") rather than native tool calling: the shape works the same on every model, and community
reports (Dec 2026) say qwen3.5:9b's native tool calls in Ollama sometimes come back as text instead of a call.

One answer is a short loop: the model either asks for a tool (ai_tools validates and runs it, within a budget) or
gives its answer; the answer passes ai_answer.ground, which removes any sentence holding a number no tool returned.
The model never sees a credential: the tool fetch is the caller's (the PC worker's, holding the token).
"""
import json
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
}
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


def _post(url, body, timeout):
    """POST JSON to the local Ollama; (status, body bytes). Separate so the guards can stand in for it."""
    req = urllib.request.Request(_check_local(url), data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with _OPENER.open(req, timeout=timeout) as r:
        return r.status, r.read()


def step(messages, model=DEFAULT_MODEL, post=None, base=OLLAMA_URL, keep_alive="2m", num_ctx=16384, timeout=180):
    """One model turn in the step shape: (the parsed step dict, meta). keep_alive is short so the model leaves the GPU
    the owner games on and the evaluator scores on soon after an answer (the plan's section 7b)."""
    body = {"model": model, "messages": messages, "format": STEP_SCHEMA, "stream": False, "keep_alive": keep_alive,
            "options": {"num_ctx": int(num_ctx), "temperature": 0}}
    try:
        status, raw = (post or _post)(_check_local(base.rstrip("/") + "/api/chat"), body, timeout)
    except ProviderError:
        raise
    except Exception as e:
        raise ProviderError(f"the local model is not answering ({type(e).__name__})") from None
    if status != 200:
        raise ProviderError(f"the local model answered HTTP {status}")
    try:
        got = json.loads(raw.decode("utf-8"))
        obj = json.loads((got.get("message") or {}).get("content") or "")
    except (ValueError, UnicodeDecodeError, AttributeError, TypeError):
        raise ProviderError("the model answered outside its JSON shape") from None
    if not isinstance(obj, dict) or obj.get("action") not in ("tool", "answer"):
        raise ProviderError("the model answered outside its JSON shape")
    td = got.get("total_duration")
    meta = {"model": str(got.get("model") or model),
            "eval_count": got.get("eval_count") if isinstance(got.get("eval_count"), int) else None,
            "total_ms": int(td / 1e6) if isinstance(td, (int, float)) and not isinstance(td, bool) else None}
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
           num_ctx=16384, deadline_s=DEADLINE_S):
    """One question to one grounded answer: {"text", "removed", "audit", "turns", "model", "ms", "error"}. `fetch` is
    the caller's token-holding GET for ai_tools.call; `context` is where the owner is on the site (page, view,
    selection), passed as data. Never raises: a failure is the answer's `error` and an honest `text`.

    Grounding reads only what the model was SHOWN (the compact results in its messages), never the whole payloads.
    Every prompt sent fits the model's context (num_ctx x CONTEXT_CHARS_PER_TOKEN characters): a tool is run only
    when its largest possible result still fits (else the model is told to answer from what it has), and a transcript
    that does not fit is never sent -- Ollama would otherwise silently drop the oldest messages while grounding still
    counted them as seen (an Opus review measured a 50,966-character prompt against a 40,960 cap when the check came
    before the result). One answer has a total deadline, and no turn's wait runs past it."""
    t0 = time.time()
    try:
        budget = budget or ai_tools.Budget()
        audit, shown, metas = [], [], []
        cap = int(num_ctx * CONTEXT_CHARS_PER_TOKEN)
        msgs = [{"role": "system", "content": SYSTEM + json.dumps(ai_tools.describe())},
                {"role": "user", "content": json.dumps({"question": str(question)[:2000], "page": context or {}})}]
        for turn in range(max_turns):
            elapsed = time.time() - t0
            if elapsed > deadline_s:
                return _fail("Vigil AI ran out of time for this question.", "deadline", audit, turn, model, t0)
            if _chars(msgs) > cap:
                return _fail("Vigil AI ran out of room for this question.", "context", audit, turn, model, t0)
            try:                         # a turn never waits past the answer's deadline (the PC's lease outlives it)
                st, meta = step(msgs, model=model, post=post, num_ctx=num_ctx,
                                timeout=max(5.0, min(180.0, deadline_s - elapsed)))
            except ProviderError as e:
                return _fail(f"Vigil AI could not answer: {e}.", str(e), audit, turn, model, t0)
            metas.append(meta)
            msgs.append({"role": "assistant", "content": _said(st)})
            if st["action"] == "answer":
                text, removed = ai_answer.ground(st.get("text") or "", shown, question=question)
                return {"text": text or "No answer could be supported by the data available.", "removed": removed,
                        "audit": audit, "turns": turn + 1, "model": metas[-1]["model"],
                        "ms": int(1000 * (time.time() - t0)), "error": None}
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
