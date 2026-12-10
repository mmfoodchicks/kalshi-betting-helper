"""Vigil AI's compatibility, resource and reasoning probe for ONE model (2026-12-08). Run on the PC, on demand:
`python pc_worker.py --ai-probe <model>`. It is idle work like the benchmark: it waits for no one, stands aside for
Vigil's jobs, and holds the "ai" marker while it runs.

The owner, 2026-12-08: "Do not deploy Bonsai automatically. Include it as an experimental Arena candidate once its
resource requirements and compatibility have been verified", and "investigate caching, initialization, and runtime
overhead rather than extrapolating earlier anomalously slow prompt timings"; relaying ChatGPT's review: "We need to
test whether the model can transition into a final answer before exhausting its reasoning allowance, not merely
terminate generation." An EXPERIMENTAL model (vigil-pc.cfg "experimental": true) is offered only once this probe
passes for the digest installed now (ai_resources.snapshot), and is never the default.

What it measures, each step recorded whether or not it worked:
  - identity: Ollama's /api/show -- capabilities, the `think` values the model accepts and its default, family,
    parameters, quantization, the model's own context length;
  - resources: the file size (/api/tags); a COLD load (the model unloaded first) and a short answer; then /api/ps --
    loaded size, the share on the GPU, and the context cache that loading implies (kv_gb to set in vigil-pc.cfg);
  - overhead and caching: the same short call again (warm); a long prompt (~4,000 tokens, Vigil's size: one tool
    result and the system prompt) twice -- real prompt throughput, then how much came back from the cache (Ollama's
    `prompt_eval_cached_count`); the same call at half the context, to see whether changing num_ctx reloads the model;
  - thinking controls: one reasoning question at each `think` value the model reports (and its default), with the
    thinking tokens each spends and whether `false` really stops it; and a 256-token output cap, to see Ollama stop it
    (`done_reason` "length") with no answer -- the failure the forced final answer exists for;
  - THE TRANSITION TEST: the arena question through Vigil's own answer loop at thinking budgets of 1,024, 2,048,
    4,096 tokens and the model's configured budget, three seeded attempts each. Per budget: how often the model
    finished on its own (self-transition), how often Vigil had to force the answer and got one (forced transition),
    and how often NO answer came (a failure, never averaged away). Every answer is saved (pc-simcache/ai/) for grading
    on the arena rubric;
  - the strict JSON check, run exactly as answers run (the model's controls).
PASS needs: the model reachable; a short structured answer; the JSON check passed; and at the CONFIGURED budget, an
answer on every attempt. Everything else is reported as a warning beside the figures.
"""
import json
import os
import re
import statistics
import time

import ai_provider
import ai_reasoning

PROBE_VERSION = 3   # +1 2026-12-09: an empty or failed attempt is no answer; raw answers kept; a total time cap
#                   +1 2026-12-09 (evening): answers run under the v2 rules (the calculator, provenance grounding)
PROBE_MAX_S = 5400  # the whole probe: steps past it are recorded "skipped" (the Opus review: ~22 calls, each up to the
#                     model's time limit, had no overall cap while the probe held the AI lane's marker)
SEEDS = (11, 23, 37)                  # three seeded attempts per setting: the median and the worst are both reported
TRANSITION_BUDGETS = (1024, 2048, 4096)
LONG_CHARS = 14_000                   # ~4,000 tokens of JSON: Vigil's size of a prompt with one tool result
SHORT_CAP = 512
ARENA_Q = ("A prediction model estimates a 78% probability of an outcome, but its calibrated probability is 61%. Its "
           "historical hit rate is 59% across 400 comparable predictions, and the market-implied probability is 60%. "
           "Does the evidence support a meaningful predictive advantage? Explain your reasoning, calculate the "
           "approximate 95% confidence interval for the historical hit rate, discuss statistical limitations, and "
           "identify what additional information you would need. Do not invent missing information.")
REASON_Q = ("In 400 predictions, 236 came true. Is that rate significantly different from 60%? Answer in one sentence "
            'as {"action": "answer", "text": ...}.')
_HERE = os.path.dirname(os.path.abspath(__file__))


def _short():
    return [{"role": "system", "content": "Reply only with the JSON object asked for."},
            {"role": "user", "content": 'Reply with exactly {"action": "answer", "text": "ready"}'}]


def _long_prompt():
    """A fixed ~14,000-character prompt (the benchmark's frozen board data, repeated): the same bytes every run, so a
    second call can only be faster through the cache."""
    import ai_bench
    blob = json.dumps(ai_bench.FIXTURES, sort_keys=True, default=str)
    text = (blob * (LONG_CHARS // max(1, len(blob)) + 1))[:LONG_CHARS]
    return [{"role": "system", "content": "Reply only with the JSON object asked for."},
            {"role": "user", "content": "Data:\n" + text + '\n\nIn one sentence, say what kind of data this is, as '
                                                          '{"action": "answer", "text": ...}.'}]


def default_io():
    import types
    import ai_resources
    return types.SimpleNamespace(
        show=lambda m: ai_provider.local_post("/api/show", {"model": m}, timeout=30.0),
        tags=ai_resources.installed, ps=ai_resources.loaded, unload=ai_resources.unload, vram=ai_resources.vram,
        stream_post=ai_provider._post_stream, answer=ai_provider.answer, json_check=ai_provider.json_check,
        clock=time.time)


class Cancelled(Exception):
    pass


def raw_call(model, messages, think, options, num_ctx, num_predict, timeout, io, cancel=None):
    """One streamed call watched but never stopped by Vigil (only num_predict and the deadline end it): what the model
    does unaided. {thinking_tokens, content_tokens, done_reason, load_ms, prompt_tokens, prompt_cached, prompt_ms,
    eval_tokens, eval_ms, seconds, json_ok, text}."""
    w = ai_reasoning.Watch(10 ** 9, 10 ** 9, replan_max=0)
    body = {"model": model, "messages": messages, "stream": True, "keep_alive": "2m",
            "format": ai_provider.ANSWER_SCHEMA, "options": dict(options, num_ctx=int(num_ctx),
                                                                 num_predict=int(num_predict))}
    if think is not None:
        body["think"] = think
    t0 = io.clock()
    end = t0 + float(timeout)

    def on_chunk(obj):
        if cancel is not None and cancel.is_set():
            return "cancelled"
        msg = obj.get("message") if isinstance(obj, dict) else None
        msg = msg if isinstance(msg, dict) else {}
        t_, c_ = msg.get("thinking"), msg.get("content")
        w.feed(thinking=t_ if isinstance(t_, str) else "", content=c_ if isinstance(c_, str) else "")
        return "deadline" if io.clock() > end else None
    status, last, stop = io.stream_post(ai_provider.OLLAMA_URL + "/api/chat", body, timeout, cancel, on_chunk)
    if stop == "cancelled":
        raise Cancelled()
    u = ai_provider._usage(last, w, think, False)
    content, _ = ai_provider.split_reasoning(w.text())
    try:
        obj = json.loads(content or "")
    except ValueError:
        obj = None
    ok = isinstance(obj, dict) and obj.get("action") == "answer" and isinstance(obj.get("text"), str)
    u.update(seconds=round(io.clock() - t0, 2), json_ok=bool(ok), http=status, stop=stop,
             text=obj["text"][:400] if ok else None)
    return u


def _rate(tokens, ms):
    return round(tokens / (ms / 1000.0), 1) if isinstance(tokens, int) and isinstance(ms, int) and ms > 0 else None


def _show_summary(info):
    info = info if isinstance(info, dict) else {}
    mi = info.get("model_info") if isinstance(info.get("model_info"), dict) else {}
    ctx_len = next((v for k, v in mi.items() if str(k).endswith(".context_length") and isinstance(v, int)), None)
    th = info.get("thinking") if isinstance(info.get("thinking"), dict) else {}
    det = info.get("details") if isinstance(info.get("details"), dict) else {}
    return {"capabilities": [str(x) for x in (info.get("capabilities") or [])][:12],
            "think_values": list(th.get("values") or []) if isinstance(th.get("values"), list) else None,
            "think_default": th.get("default"), "family": det.get("family"),
            "parameter_size": det.get("parameter_size"), "quantization": det.get("quantization_level"),
            "context_length": ctx_len, "template_chars": len(str(info.get("template") or ""))}


def run(model, spec, io=None, cancel=None, log=print, seeds=SEEDS, budgets=TRANSITION_BUDGETS):
    """The whole probe for `model` with its approved `spec` (ai_resources.approved): a report dict with `ok` (None
    when cancelled), `failures`, `warnings`, `steps` and `metrics`. Never raises."""
    io = io or default_io()
    c = ai_reasoning.controls(spec)
    timeout = float(spec.get("timeout_s") or 300)
    rep = {"probe_version": PROBE_VERSION, "model": model, "started": io.clock(), "steps": {}, "failures": [],
           "warnings": [], "controls": {k: c[k] for k in ("think", "think_budget", "answer_tokens", "replan_max",
                                                          "final_think", "options", "num_ctx")}}
    S = rep["steps"]
    n_calls = 9 + 3 + 1 + len(seeds) * (len(set(budgets) | {c["think_budget"]}))
    log(f"[vigil-pc] probe {model}: about {n_calls} model calls, each at most {timeout:.0f} s; the whole probe stops at "
        f"{PROBE_MAX_S // 60} minutes (Ctrl+C stops it sooner)")

    def do(name, fn):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if io.clock() - rep["started"] > PROBE_MAX_S:
            S[name] = {"skipped": "the probe's time cap"}
            log(f"[vigil-pc] probe {model}: {name} skipped (time cap)")
            return S[name]
        try:
            S[name] = fn()
        except Cancelled:
            raise
        except Exception as e:                 # each step stands alone: its failure is a finding, not a crash
            S[name] = {"error": f"{type(e).__name__}: {e}"[:240]}
        log(f"[vigil-pc] probe {model}: {name} done")
        return S[name]
    short = lambda num_ctx: raw_call(model, _short(), False, c["final_options"], num_ctx, SHORT_CAP,  # noqa: E731
                                     timeout, io, cancel)
    try:
        show = do("identity", lambda: _show_summary(io.show(model)))
        tags = do("file", lambda: (io.tags() or {}).get(model) or {"error": "not installed"})

        def cold():
            io.unload(model)
            return short(c["num_ctx"])
        cold_r = do("cold_short", cold)

        def placement():
            row = next((m for m in io.ps() or [] if m.get("name") == model), None)
            if not row:
                return {"error": "not loaded after the cold call"}
            share = round(row["vram_gb"] / row["size_gb"], 3) if row.get("size_gb") else None
            kv = round(max(0.0, row["size_gb"] - float(tags.get("size_gb") or 0) * 1.10), 2) \
                if tags.get("size_gb") else None
            return dict(row, gpu_share=share, kv_gb_measured=kv, card=io.vram())
        place = do("placement", placement)
        do("warm_short", lambda: short(c["num_ctx"]))
        do("long_prompt", lambda: raw_call(model, _long_prompt(), False, c["final_options"], c["num_ctx"],
                                                   SHORT_CAP, timeout, io, cancel))
        do("long_prompt_again", lambda: raw_call(model, _long_prompt(), False, c["final_options"],
                                                         c["num_ctx"], SHORT_CAP, timeout, io, cancel))
        half = max(2048, c["num_ctx"] // 2)
        other = do("other_context", lambda: short(half))
        do("context_restored", lambda: short(c["num_ctx"]))
        values = [None] + [v for v in (show.get("think_values") or [True, False]) if v is not None]
        if False not in values:
            values.append(False)
        levels = {}
        for v in values:
            levels[json.dumps(v)] = do(f"think_{json.dumps(v)}", lambda v=v: raw_call(
                model, [{"role": "user", "content": REASON_Q}], v, c["options"], c["num_ctx"],
                ai_reasoning.num_predict(c), timeout, io, cancel))
        capped = do("output_cap_256", lambda: raw_call(model, [{"role": "user", "content": ARENA_Q}], c["think"],
                                                       c["options"], c["num_ctx"], 256, timeout, io, cancel))
        trans = {}
        for b in sorted(set(budgets) | {c["think_budget"]}):
            for seed in seeds:
                cs = dict(spec, think_budget=b, options=dict(c["options"], seed=seed))
                if ai_reasoning.context_problem(c["num_ctx"], b, c["answer_tokens"]):
                    trans[f"{b}/{seed}"] = {"skipped": "does not fit the context"}
                    continue

                def attempt(cs=cs):
                    import ai_arena
                    t0 = io.clock()
                    rec = ai_arena.Recorder(io.stream_post, clock=io.clock)
                    res = io.answer(ARENA_Q, lambda *a: (404, b"{}"), model=model, context={"page": "probe"},
                                    deadline_s=timeout, cancel=cancel, controls=ai_reasoning.controls(cs),
                                    stream_post=rec)
                    if res.get("error") == "cancelled":
                        raise Cancelled()
                    u = res.get("usage") or {}
                    # the model's own words are kept for grading (Fable's review: the grounded text had lost the very
                    # interval the rubric scores) -- on the PC only; for_server drops them
                    return {"answered": not res.get("error"), "error": res.get("error"),
                            "forced": int(u.get("forced") or 0), "thinking_tokens": int(u.get("thinking_tokens") or 0),
                            "seconds": round(io.clock() - t0, 1), "text": res.get("text") or "",
                            "text_raw": ai_arena.raw_answer(rec.calls), "removed": list(res.get("removed") or [])}
                trans[f"{b}/{seed}"] = do(f"transition_{b}_{seed}", attempt)
        check = do("json_check", lambda: io.json_check(model, think=c["think"], num_ctx=c["num_ctx"],
                                                       cancel=cancel, controls=c, turn_timeout=timeout,
                                                       timeout=5 * timeout + 60))
    except Cancelled:
        rep.update(ok=None, cancelled=True)
        return rep

    # ---- the verdict ------------------------------------------------------------------------------------------------
    F, W = rep["failures"], rep["warnings"]
    if "error" in show:
        F.append("Ollama could not describe the model (/api/show)")
    if not cold_r.get("json_ok"):
        F.append("no structured answer to the short question: " + str(cold_r.get("error") or cold_r.get("stop")
                                                                         or cold_r.get("done_reason")))
    if not (isinstance(check, dict) and check.get("ok") is True):
        F.append("the strict JSON check did not pass: " + "; ".join((check or {}).get("failures") or
                                                                   [str((check or {}).get("error"))])[:200])
    # every attempt at the configured budget must have answered: one that raised, was skipped by the time cap or came
    # back empty is NO answer (the Opus review: an attempt without the key had been left out of the verdict)
    own = [v for k, v in trans.items() if k.startswith(f"{c['think_budget']}/")]
    if not own or not all(isinstance(v, dict) and v.get("answered") is True for v in own):
        F.append(f"at its configured budget ({c['think_budget']} thinking tokens) an attempt gave no answer")
    share = place.get("gpu_share") if isinstance(place, dict) else None
    if share is not None and share < 0.95:
        W.append(f"only {share:.0%} of the loaded model is on the GPU: the rest runs on the CPU, slowly")
    tv = show.get("think_values")
    if c["think"] not in (None, False, True) and isinstance(tv, list) and c["think"] not in tv:
        W.append(f"think {c['think']!r} is not among the values the model reports ({tv})")
    off = levels.get("false") or {}
    if off.get("thinking_tokens"):
        W.append(f"think false did not stop its thinking ({off['thinking_tokens']} tokens): the forced final answer "
                 "will think too, within its small allowance")
    if "thinking" in (show.get("capabilities") or []) and float(c["options"].get("temperature", 0)) == 0:
        W.append("greedy decoding (temperature 0) on a reasoning model: Qwen-family model cards warn it causes endless "
                 "repetition; set the card's sampling options")
    if isinstance(capped, dict) and capped.get("json_ok") is False and capped.get("done_reason") == "length":
        W.append("confirmed: a 256-token output cap ends it mid-thought with no answer (why Vigil forces a final)")
    reload_ms = other.get("load_ms") if isinstance(other, dict) else None
    if isinstance(reload_ms, int) and reload_ms > 1000:
        W.append(f"changing num_ctx reloads the model ({reload_ms / 1000:.1f} s): keep one num_ctx for every call")
    kv = place.get("kv_gb_measured") if isinstance(place, dict) else None
    if isinstance(kv, (int, float)) and kv > float(spec.get("kv_gb") or 0) + 0.25:
        W.append(f"the context cache measured {kv} GB at num_ctx {c['num_ctx']}, more than vigil-pc.cfg's kv_gb "
                 f"{spec.get('kv_gb')}: raise it so the memory check is honest")
    rep["ok"] = not F
    rep["metrics"] = metrics(rep)
    rep["seconds"] = round(io.clock() - rep["started"], 1)
    return rep


def metrics(rep):
    """The figures one table row shows (the benchmark table's `metrics`)."""
    S = rep.get("steps") or {}
    g = lambda k: S.get(k) if isinstance(S.get(k), dict) else {}      # noqa: E731
    long1, long2, warm, cold = g("long_prompt"), g("long_prompt_again"), g("warm_short"), g("cold_short")
    trans = {k[len("transition_"):]: v for k, v in S.items() if k.startswith("transition_") and isinstance(v, dict)}
    by_b = {}
    for k, v in trans.items():
        b = k.split("_")[0]
        if "skipped" in v and "time cap" not in str(v.get("skipped")):
            continue                              # a budget that does not fit the context: never attempted
        by_b.setdefault(b, []).append(v)
    tr = {}
    for b, vs in sorted(by_b.items(), key=lambda kv: int(kv[0])):
        ran = [v for v in vs if "seconds" in v]
        tr[b] = {"attempts": len(vs),
                 "self_finished": sum(1 for v in vs if v.get("answered") is True and not v.get("forced")),
                 "forced_answered": sum(1 for v in vs if v.get("answered") is True and v.get("forced")),
                 "no_answer": sum(1 for v in vs if v.get("answered") is not True),
                 "thinking_median": round(statistics.median([v["thinking_tokens"] for v in ran])) if ran else None,
                 "seconds_median": round(statistics.median([v["seconds"] for v in ran]), 1) if ran else None,
                 "seconds_worst": max(v["seconds"] for v in ran) if ran else None}
    cached = long2.get("prompt_cached")
    return {"kind": "probe", "compatible": rep.get("ok"), "gpu_share": g("placement").get("gpu_share"),
            "loaded_gb": g("placement").get("size_gb"), "kv_gb_measured": g("placement").get("kv_gb_measured"),
            "load_cold_s": round(cold["load_ms"] / 1000, 1) if isinstance(cold.get("load_ms"), int) else None,
            "load_warm_ms": warm.get("load_ms"),
            "prompt_rate_long": _rate(long1.get("prompt_tokens"), long1.get("prompt_ms")),
            "prompt_tokens_long": long1.get("prompt_tokens"),
            "cached_share_repeat": round(cached / (cached + (long2.get("prompt_tokens") or 0)), 3)
            if isinstance(cached, int) else None,
            "gen_rate": _rate(long1.get("eval_tokens"), long1.get("eval_ms")) or _rate(warm.get("eval_tokens"),
                                                                                    warm.get("eval_ms")),
            "transition": tr, "failures": len(rep.get("failures") or []), "warnings": len(rep.get("warnings") or [])}


def for_server(rep):
    """What the site keeps (the benchmark log, 200 KB a run): the report without the long answers -- those stay in
    the PC's file (save_local) for grading."""
    out = {k: v for k, v in rep.items() if k != "steps"}
    out["steps"] = {k: ({kk: (vv[:300] if isinstance(vv, str) else vv) for kk, vv in v.items()
                         if kk not in ("text_raw", "removed")}
                        if isinstance(v, dict) else v) for k, v in (rep.get("steps") or {}).items()}
    return out


def save_local(rep, base=None):
    """The whole report, answers included, in pc-simcache/ai/probe-<model>.json (the arena grades them by hand)."""
    d = base or os.path.join(os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache"), "ai")
    os.makedirs(d, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", str(rep.get("model") or "model"))[:120]
    path = os.path.join(d, f"probe-{name}.json")
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, default=str)
    os.replace(path + ".tmp", path)
    return path
