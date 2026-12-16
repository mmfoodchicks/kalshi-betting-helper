"""Guards for Vigil AI's tool registry and grounding (2026-12-08, section AI; research/reports/vigil_ai_plan.md AI-B and
section 7c). The model names a tool in a JSON shape; these hold the fence around it and the check on its words:

  AI1  the registry: every tool is READ, routed to one GET route that exists in app.py (no methods= list, so no
       POST) and that is none of the routes that queue, save, place or change anything; describe() shows the model
       names, levels, descriptions and parameters -- never a route
  AI2  validation refuses an unknown tool, an unknown or fixed argument, a wrong type (a bool is not a whole number),
       a value off its range or list and a non-object; defaults fill; fixed arguments are added by the registry
  AI3  the executor: one audit row per call, the budget (calls, seconds, bytes) refuses the call past it, a failed
       fetch / an HTTP error / a body over the cap / non-JSON each refuse with a reason, the URL carries only
       validated arguments, and the token never appears (the executor's fetch holds it); results are scrubbed of
       credential-named keys at any depth and of long key-shaped strings
  AI4  grounding: a sentence with a number the results do not hold is REMOVED and the notice appended; quoted
       numbers survive in their roundings and as percents of fractions, with thousands separators and dollar signs;
       numbers the owner typed in his question survive; dates, clock times and week numbers are not figures; an
       answer with nothing invented passes untouched
  AI5  nothing in the registry or the grounding step reads vigil-pc.cfg, an environment variable or a key
  AI6  the local model: reached at 127.0.0.1 only (any other host or https refused before a request), asked for the
       step JSON shape with streaming off, temperature 0 and a short keep_alive; a reply outside the shape is an
       error; the answer loop runs a tool, feeds back a refusal for a bad one, grounds the final words (an invented
       figure removed), never puts the token in a message, and turns a model that is down or loops into an honest
       answer, never an exception
  AI7  the NFL Pick 6 workflow: games kicked off (by flag or by kickoff time) are out; each card carries Vigil's
       figure, the tested rate, the deep sim's figure and his record, EXPERIMENTAL, its weakest point first (the
       tested rate under the break-even, the deep sim leaning the other way); a row clears only when the tested
       rate, the board and the deep sim all reach the break-even; the order is the tested rate's; "nothing clears"
       is the verdict when nothing does; through the registry the break-even never reaches the URL
  AI8  the question queue: an empty, over-long or sixth waiting question is refused; the PC claims the oldest, one at
       a time, with the question's model and time limit; a result lands only under its own lease, once, within its
       cap; once answering, the lease is the model's own time limit plus the margin, never renewed; while it waits for
       memory each report renews it, and a silent wait lapses (failed, saying it was waiting for memory); a Vigil job
       sends it back to the queue saying why (next in line), and too many pauses fail it; a queued question waits as
       long as the PC is heard from (however long Vigil's simulations run), expires when the PC goes silent, and never
       waits past MAX_WAIT_S; the page never sees the lease and gets poll_until; a look that changes nothing never
       rewrites the file
  AI9  the routes: asking, reading, cancelling and the status refuse the automation token (the owner's page only); the
       page's writes take JSON only (a cross-site text/plain form is 415); a model is accepted only when the PC last
       reported it offered (approved, installed, through its JSON check) -- an unknown or not-offered model is
       refused with the reason -- and the question carries that model's time limit; the PC's claim stores its status
       and claims only when it says it can; progress and requeue answer 409 to a wrong lease; the page sees how many
       sentences were removed, never their words, and never the lease; the benchmark is posted through the token
       door and read by the owner's page only
  AI10 the PC's lane: it stands aside while a Vigil job runs (claims nothing, reports "simulations"); it answers with
       EXACTLY the job's model, at the job's time limit, with the model's think setting -- a model not offered is
       refused in words and no other model is used; it waits (reporting why) until the model fits in free memory,
       unloads any other approved model first, and holds the "ai" marker while it works; a Vigil job appearing
       mid-answer cancels the request at once, unloads the model and sends the question back to the queue; idle, it
       runs a model's JSON check (recorded against the digest) and then its benchmark (posted), never waiting for
       room; the tools' fetch reads only this site's /api/ paths with the token in the header and follows no
       redirect; pc_loop starts the lane and stops it on an update; "ai": false switches it off
  AI11 one time limit end to end: vigil-pc.cfg's timeout_s for the model is what the PC reports, what the question
       carries, what the lease is built on (plus a margin covering a tool read and the post), what the answer's
       deadline is, the most any single model turn waits, and what the page polls up to
  AI12 the page (Tools > Vigil AI): one nav button and one opener; its script reads and writes only /api/ai/ routes;
       the model list is the PC's report only (models not offered greyed with their reason) and the question names
       the model picked; the resource indicator shows the lane's state, free RAM and VRAM, what is loaded and what
       Vigil is running; every figure drawn is escaped; the removed sentences as a count only; the question box keeps
       the queue's own limit; every storage call guarded; only the latest question's polling draws, up to poll_until
  AI13 the lane after the 2026-12-09 reviews: a finished answer's post is retried through a site swap (and given up
       honestly after AI_RESULT_RETRY_S); an experimental model is never loaded by idle work; every look takes in a
       verdict another process wrote; a model use stands aside for ANOTHER process's (the arena, a CLI benchmark or
       probe) -- idle work answers "busy", a question waits; Ctrl+C cancels the request in flight and unloads the
       model; a JSON check the machine failed (a 5xx, Ollama down) is kept with its reason, tried again only after
       its backoff and shown on the page; a 4xx is the setting's failure, judged
  AI14 review 3 (Fable's N1): a question whose second look finds another process's model use waits for it with its own
       "ai" marker RELEASED -- markers never nest, so an arena run that began in that window is not deadlocked

    python3 tests/guards_auto_ai.py      # exits 1 on any failed check
"""
import json
import os
import re
import sys
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def run(ck):
    import ai_answer as A
    import ai_tools as T

    # ---- AI1 --------------------------------------------------------------------------------------------------------
    src = open(os.path.join(_ROOT, "app.py")).read()
    routes = {}
    for m in re.finditer(r'@app\.route\("([^"]+)"([^)]*)\)', src):
        routes.setdefault(m.group(1), []).append(m.group(2))
    forbidden = re.compile(r"/(add|save|queue|build|eval|book|budget|upload|relay|delete|cancel|order|place|enter|"
                           r"recalc|approve|settings|config|grade)\b")
    bad = []
    for name, t in T.TOOLS.items():
        r = t["route"]
        if t["level"] != T.READ or r not in routes or any("methods" in a for a in routes[r]) or forbidden.search(r):
            bad.append(name)
    desc = json.dumps(T.describe())
    ck("AI1 every tool is READ and routed to one GET route that exists in app.py (no methods= list) and is none of "
       "the routes that queue, save, place or change anything; the model's tool list shows names, levels, "
       "descriptions and parameters, never a route",
       not bad and len(T.TOOLS) >= 5 and "/api/" not in desc and all(d["level"] == "READ" for d in T.describe()),
       str(bad))

    # ---- AI2 --------------------------------------------------------------------------------------------------------
    def refused(name, args):
        try:
            T.validate(name, args)
            return False
        except T.ToolError:
            return True
    _t, d0 = T.validate("pick6_nfl_check", {})
    _t, d1 = T.validate("pick6_nfl_check", {"week": 14})
    _t, fx = T.validate("nba_pick6_list", None)
    ck("AI2 validation refuses an unknown tool, an unknown argument, a fixed one, a wrong type (bools and strings are "
       "not whole numbers), a value off its range or list and a non-object; the default fills; fixed arguments are "
       "the registry's own",
       d0 == {"week": 0, "breakeven": 57.7} and d1 == {"week": 14, "breakeven": 57.7} and fx == {"sport": "nba"}
       and refused("place_order", {}) and refused("pick6_nfl_check", {"weeks": 3})
       and refused("nba_pick6_list", {"sport": "nfl"}) and refused("pick6_nfl_check", {"week": True})
       and refused("pick6_nfl_check", {"week": "14"}) and refused("pick6_nfl_check", {"week": 19})
       and refused("pick6_nfl_check", {"week": -1}) and refused("matchups_record", {"sport": "mlb"})
       and refused("pick6_nfl_check", [14]) and refused(None, {})
       and "nfl_pick6_list" not in T.TOOLS and "nfl_record" not in T.TOOLS,
       str((d0, d1, fx)))

    # ---- AI3 --------------------------------------------------------------------------------------------------------
    seen = []

    def fetch_ok(url, timeout):
        seen.append(url)
        return 200, json.dumps({"props": [{"p": 0.588, "sim_token": "abc", "nested": {"Authorization": "x",
                                                                                     "note": "K" * 50},
                                           "api" + "_key": "k1", "private_key": "k2", "auth": "k3",
                                           "credentials": "k4", "author": "kept"}]}).encode()
    audit, bud = [], T.Budget(calls=2)
    got, meta = T.call("matchups_record", {"sport": "nfl"}, fetch_ok, bud, audit, base_url="https://app.example")
    T.call("model_record", {}, fetch_ok, bud, audit)
    try:
        T.call("model_record", {}, fetch_ok, bud, audit)
        over = False
    except T.ToolError as e:
        over = "budget" in str(e)

    def outcome(fetch, cap=None):
        b, a = T.Budget(), []
        saved = T.TOOLS["model_record"]["max_bytes"]
        if cap:
            T.TOOLS["model_record"]["max_bytes"] = cap
        try:
            T.call("model_record", {}, fetch, b, a)
            return "ok", a
        except T.ToolError as e:
            return str(e), a
        finally:
            T.TOOLS["model_record"]["max_bytes"] = saved
    boom = outcome(lambda u, t: (_ for _ in ()).throw(TimeoutError("x")))
    http = outcome(lambda u, t: (502, json.dumps({"error": "simulating the week in the background"}).encode()))
    T.TOOLS["_compute_probe"] = dict(T.TOOLS["model_record"], level=T.COMPUTE)
    try:
        T.call("_compute_probe", {}, fetch_ok, T.Budget(), [])
        compute_refused = False
    except T.ToolError as e:
        compute_refused = "confirmation" in str(e)
    finally:
        T.TOOLS.pop("_compute_probe", None)
    big = outcome(lambda u, t: (200, b"[" + b"1," * 600 + b"1]"), cap=100)
    notjson = outcome(lambda u, t: (200, b"<html>"))
    flat = json.dumps(got)
    ck("AI3 the executor writes one audit row a call, refuses the call past its budget, refuses a failed fetch, an "
       "HTTP error, an over-cap body and non-JSON with a reason; the URL carries only validated arguments; results "
       "are scrubbed of credential-named keys at any depth and of long key-shaped strings",
       seen[0] == "https://app.example/api/matchups/record?sport=nfl" and seen[1] == "/api/sharp" and over
       and len(audit) == 2 and compute_refused and "simulating the week" in http[0]
       and all(k not in flat for k in ("k1", "k2", "k3", "k4")) and "kept" in flat
       and all(r["ok"] for r in audit) and "could not be read" in boom[0] and not boom[1][0]["ok"]
       and "HTTP 502" in http[0] and "cap" in big[0] and "JSON" in notjson[0]
       and "sim_token" not in flat and "Authorization" not in flat and "K" * 50 not in flat and "0.588" in flat
       and meta["tool"] == "matchups_record",
       str((seen, audit, boom[0], http[0], big[0], notjson[0], flat)))

    # ---- AI4 --------------------------------------------------------------------------------------------------------
    results = {"rows": [{"player": "Dak Prescott", "p": 0.588, "line": 251.5, "median": 238, "salary": 11200,
                         "note": "tested 55% at this figure"}]}
    clean = "Dak Prescott's Lower 251.5 reads 58.8% on the board. The deep sim's median is 238."
    keep, r0 = A.ground(clean, results)
    mixed = ("Lower 251.5 reads 59%. Tested calls like it hit 55%. He has a 78% chance to go under. "
             "His salary is $11,200. Kickoff is Dec 8 at 6:15 PM, week 14. You asked about 6 picks.")
    out, removed = A.ground(mixed, results, question="best 6 picks for tonight")
    invented_only, r2 = A.ground("This lineup wins 78% of the time.", results)
    exact = {"prob": 58.8}
    prec = [A.ground(t, exact)[0] == A.NOTICE for t in ("It reads 59.4%.", "It reads 58.6%.", "It reads 59.49%.")]
    prec_ok = [A.ground(t, exact)[1] == [] for t in ("It reads 59%.", "It reads 58.8%.", "It reads 58.80%.")]
    escapes = [A.ground(t, exact)[0] == A.NOTICE for t in (
        "Mayfield 91% to go over.", "This decent 85% call is strong.", "Market 66% looks soft.",
        "Over the past week 75% of calls hit.", "The board runs x3.4 too high.", "A .75 correlation backs it.")]
    exempt = A.ground("Kickoff Dec 8 at 6:15 PM, week 14, on 3rd down in Q4.", exact)
    abbr = A.ground("Amon-Ra St. Brown clears 91% here. The rest holds.", exact)
    lines = A.ground("First line reads 58.8%.\nSecond line has 12% more.\nThird line.", exact)
    pct_only = A.ground("His median is 238. That is a 238% lock.", {"deep_median": 238})
    pct_words = [A.ground(t, {"deep_median": 238})[1] != [] for t in (
        "That is a 238 percent lock.", "That is a 238 per cent lock.", "That is a 238 pct lock.")]
    pct_word_ok = A.ground("It reads 58.8 percent, or 59 percent.", exact)[1] == []
    pct_not_word = A.ground("His median is 238 percentage-wise.", {"deep_median": 238})[1] == []
    ck("AI4 grounding REMOVES a sentence holding a number the results do not hold and appends the notice; a number "
       "matches only at its OWN written precision (59.4% is not 58.8%); a percent matches only a value that was a "
       "percent, written '%' or in words (a median of 238 is not 238% nor 238 percent); quoted numbers survive as percents of fractions, with separators and "
       "dollar signs; the owner's own numbers survive; dates, times, weeks, Q1-Q4 and 1st-4th are not figures, but a "
       "month-like word (Mayfield, decent, Market), 'week 75%', a letter-glued x3.4 and a bare .75 are; an "
       "abbreviation never splits a sentence; line breaks are kept; nothing invented passes untouched",
       keep == clean and r0 == [] and removed == ["He has a 78% chance to go under."]
       and "78%" not in out and out.endswith(A.NOTICE) and "$11,200" in out and "6:15 PM" in out
       and "6 picks" in out and "59%" in out and invented_only == A.NOTICE and len(r2) == 1
       and all(prec) and all(prec_ok) and all(escapes) and exempt[1] == []
       and abbr[1] == ["Amon-Ra St. Brown clears 91% here."] and abbr[0].startswith("The rest holds.")
       and lines[0].split("\n")[:2] == ["First line reads 58.8%.", "Third line."]
       and pct_only[1] == ["That is a 238% lock."] and all(pct_words) and pct_word_ok and pct_not_word,
       str((keep, out, removed, invented_only, prec, prec_ok, escapes, exempt, abbr, lines, pct_only, pct_words,
            pct_word_ok, pct_not_word)))

    # ---- AI5 --------------------------------------------------------------------------------------------------------
    blob = open(os.path.join(_ROOT, "ai_tools.py")).read() + open(os.path.join(_ROOT, "ai_answer.py")).read()
    ck("AI5 neither the registry nor the grounding step reads vigil-pc.cfg, the environment or a key (the PC worker's "
       "fetch holds the token, outside anything the model sees)",
       "vigil-pc.cfg" not in blob and "os.environ" not in blob and "open(" not in blob and "X-Sim-Token" not in blob)
    _provider_checks(ck)
    _workflow_checks(ck)
    _queue_checks(ck)
    _route_checks(ck)
    _lane_checks(ck)
    _page_checks(ck)


def _provider_checks(ck):
    import ai_provider as P
    import ai_tools as T
    calls = []

    def post_never(url, body, timeout):
        calls.append(url)
        return 200, b"{}"
    refused = []
    for base in ("http://evil.example:11434", "https://127.0.0.1:11434", "http://user@127.0.0.1:11434",
                 "http://localhost:11434"):
        try:
            P.step([{"role": "user", "content": "x"}], post=post_never, base=base)
            refused.append(False)
        except P.ProviderError:
            refused.append(True)
    sent = {}

    def post_shape(url, body, timeout):
        sent.update(body)
        return 200, json.dumps({"model": "qwen3.5:9b", "message": {"content": "not json"}}).encode()
    try:
        P.step([{"role": "user", "content": "x"}], post=post_shape)
        shape_err = False
    except P.ProviderError:
        shape_err = True
    script = [{"action": "tool", "tool": "pick6_nfl_check", "args": {"week": 14}},
              {"action": "tool", "tool": "place_order", "args": {}},
              {"action": "answer", "text": "Lower 251.5 reads 58.8%. It is a 91% lock."}]
    seen_msgs = []

    def post_script(url, body, timeout):
        seen_msgs.append(json.dumps(body["messages"]))
        st = script[min(len(seen_msgs) - 1, len(script) - 1)]
        return 200, json.dumps({"model": "qwen3.5:9b", "message": {"content": json.dumps(st)}}).encode()
    TOKEN = "tok-SHOULD-NEVER-REACH-A-PROMPT"

    def fetch(url, timeout):
        assert TOKEN                      # the caller's fetch holds the token; nothing here passes it on
        return 200, json.dumps({"props": [{"player": "Dak Prescott", "line": 251.5, "prob": 58.8, "tested": 55,
                                           "side": "Less", "stat": "pass yds"}]}).encode()
    res = P.answer("Dak under?", fetch, post=post_script)
    down = P.answer("x", fetch, post=lambda u, b, t: (_ for _ in ()).throw(ConnectionRefusedError()))
    loop = P.answer("x", fetch, post=lambda u, b, t: (200, json.dumps({"message": {"content": json.dumps(
        {"action": "tool", "tool": "model_record"})}}).encode()), budget=T.Budget(calls=50), max_turns=3)

    def scripted(steps):
        k = [0]

        def post(u, b, t):
            st = steps[min(k[0], len(steps) - 1)]
            k[0] += 1
            return 200, json.dumps({"model": "m", "total_duration": "odd", "message": {"content": json.dumps(st)}}).encode()
        return post
    # a workflow that raises (the hook is wrapped): a refusal the model reads, never an exception; and malformed
    # shapes the workflow reads defensively (deep as a list, rec as text, a prop that is not an object)
    import ai_workflows as W
    saved_wf = W.pick6_nfl
    W.pick6_nfl = lambda data, **k: (_ for _ in ()).throw(KeyError("boom"))
    try:
        odd = P.answer("x", fetch, post=scripted([{"action": "tool", "tool": "pick6_nfl_check"},
                                                  {"action": "answer", "text": "Nothing clears."}]))
    finally:
        W.pick6_nfl = saved_wf
    shapes = W.pick6_nfl({"props": [{"player": "A", "deep": [1], "rec": "x", "prob": 70, "tested": 60}, 7, None]})
    late = P.answer("x", fetch, post=scripted([{"action": "answer", "text": "x"}]), deadline_s=-1)
    # every prompt SENT fits the context (the Opus review measured 50,966 characters against a 40,960 cap when the
    # check came before the result): measure the opening prompt, allow it 2,000 more -- no 12,000-character result
    # fits, so the tool is refused and the model answers; its 5,000 characters of prose beside the tool call are not
    # kept (else the next prompt overflows and the answer fails "context")
    def _size(b):
        return sum(len(m["content"]) for m in b["messages"])
    probe = []

    def post_probe(u, b, t):
        probe.append(_size(b))
        return 200, json.dumps({"message": {"content": json.dumps({"action": "answer", "text": "ok"})}}).encode()
    P.answer("x", fetch, post=post_probe)
    tight = int((probe[0] + 2000) / P.CONTEXT_CHARS_PER_TOKEN) + 1
    full, sizes = [], []

    def post_full(u, b, t):
        full.append(json.dumps(b["messages"]))
        sizes.append(_size(b))
        st = ({"action": "tool", "tool": "model_record", "text": "y" * 5000} if len(full) < 3
              else {"action": "answer", "text": "done"})
        return 200, json.dumps({"message": {"content": json.dumps(st)}}).encode()
    capped = P.answer("x", fetch, post=post_full, num_ctx=tight)
    # room for one cut result but not two: one tool read, then refusals, and still every prompt fits
    roomy = int((probe[0] + P.MAX_RESULT_CHARS + P.RESULT_OVERHEAD + 3000) / P.CONTEXT_CHARS_PER_TOKEN) + 1
    sizes2, k2 = [], [0]

    def post_two(u, b, t):
        sizes2.append(_size(b))
        k2[0] += 1
        st = {"action": "tool", "tool": "model_record"} if k2[0] < 4 else {"action": "answer", "text": "done"}
        return 200, json.dumps({"message": {"content": json.dumps(st)}}).encode()
    huge = {"rows": [{"k": i, "v": "z " * 40} for i in range(600)]}
    two = P.answer("x", lambda u, t: (200, json.dumps(huge).encode()), post=post_two, num_ctx=roomy,
                   budget=T.Budget(calls=10))
    never = []
    tiny = P.answer("x", fetch, post=lambda u, b, t: (never.append(1), (200, b"{}"))[1], num_ctx=10)
    fits = (max(sizes) <= int(tight * P.CONTEXT_CHARS_PER_TOKEN) and capped["audit"] == []
            and max(sizes2) <= int(roomy * P.CONTEXT_CHARS_PER_TOKEN) and len(two["audit"]) == 1
            and two["error"] is None and tiny["error"] == "context" and not never)
    waits = []

    def post_wait(u, b, t):
        waits.append(t)
        st = {"action": "tool", "tool": "model_record"} if len(waits) < 2 else {"action": "answer", "text": "ok"}
        return 200, json.dumps({"message": {"content": json.dumps(st)}}).encode()
    P.answer("x", fetch, post=post_wait, deadline_s=20)
    clamped = len(waits) == 2 and all(5.0 <= w <= 20.0 for w in waits)
    # grounding reads what the model SAW: a figure past the compact cut does not source the answer
    big = {"rows": [{"k": i, "v": "x " * 30} for i in range(400)], "tail": 77.7}   # spaced: the scrub keeps it
    unseen = P.answer("x", lambda u, t: (200, json.dumps(big).encode()),
                      post=scripted([{"action": "tool", "tool": "model_record"},
                                     {"action": "answer", "text": "The tail reads 77.7."}]))
    import urllib.request as _ur
    # an empty ProxyHandler is dropped from the opener AND keeps the default (environment / registry) one out, so
    # the opener holds no proxy handler at all -- while a default opener does
    # Under a proxy set in the environment (as this sandbox has, and the owner's PC may): the provider's own
    # construction holds none, while a default opener built the same moment does. The proxy is SET here, so the check
    # means the same on a runner with no proxy at all (CI had failed it since the AI work: GitHub's runners have none,
    # so the default opener had no proxy handler either and the comparison could not pass).
    _saved_env = {k: os.environ.get(k) for k in ("http_proxy", "HTTP_PROXY")}
    os.environ["http_proxy"] = os.environ["HTTP_PROXY"] = "http://127.0.0.1:9"
    try:
        no_proxy = (not any(isinstance(h, _ur.ProxyHandler) for h in P._OPENER.handlers)
                    and not any(isinstance(h, _ur.ProxyHandler)
                                for h in _ur.build_opener(_ur.ProxyHandler({})).handlers)
                    and any(isinstance(h, _ur.ProxyHandler) for h in _ur.build_opener().handlers)
                    and "_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))"
                    in open(P.__file__, encoding="utf-8").read())
    finally:
        for k, v in _saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    ck("AI6 the local model is reached at 127.0.0.1 only (another host, https, credentials or 'localhost' refused "
       "before any request) through an opener with NO proxy; asked for the step shape with streaming off, temperature 0 and a short keep_alive; a reply outside "
       "the shape is an error; the loop runs the tool, feeds back the refusal of a bad one, grounds the final words "
       "(the invented 91% removed) against what the model SAW (a figure past the compact cut does not count), never "
       "puts the token in a message; a malformed payload, a model that is down or loops, the deadline and a full "
       "context each end in an honest answer, never an exception; every prompt SENT fits the context (a tool runs only "
       "when its largest result fits, prose beside a tool call is not kept, a transcript that cannot fit is never "
       "sent) and no turn waits past the deadline",
       refused == [True, True, True, True] and not calls and shape_err and sent.get("format") == P.STEP_SCHEMA
       and odd["error"] is None and odd["audit"][0]["ok"] is False and "workflow failed" in odd["audit"][0]["why"]
       and shapes["props_open"] == 1
       and late["error"] == "deadline" and "context is full" in full[-1] and capped["error"] is None and fits
       and clamped
       and unseen["removed"] == ["The tail reads 77.7."] and no_proxy
       and sent.get("stream") is False and sent.get("keep_alive") == "2m" and sent["options"]["temperature"] == 0
       and res["error"] is None and "58.8%" in res["text"] and "91%" not in res["text"]
       and res["removed"] == ["It is a 91% lock."] and res["audit"][0]["tool"] == "pick6_nfl_check"
       # since 2026-12-10 (v2) a request for a tool that does not exist is in the audit too, refused (the calculation
       # smoke run: Bonsai 2.5's six malformed requests were nowhere) -- and still never run
       and len(res["audit"]) == 2 and res["audit"][1]["tool"] == "place_order" and res["audit"][1]["ok"] is False
       and res["audit"][1].get("route") is None
       and "tool_refused" in seen_msgs[2] and not any(TOKEN in m for m in seen_msgs)
       and down["error"] and "could not answer" in down["text"] and loop["error"] == "step limit",
       str((refused, calls, shape_err, res, down.get("error"), loop.get("error"), sizes, sizes2,
            two.get("audit"), two.get("error"), tiny.get("error"), waits)))


def _workflow_checks(ck):
    import ai_tools as T
    import ai_workflows as W
    now = 1_800_000_000
    board = {"week": 14, "props": [
        {"player": "A", "started": True, "prob": 80, "tested": 70, "side": "More", "line": 5.5, "stat": "receptions"},
        {"player": "B", "kickoff": now - 60, "prob": 80, "tested": 70, "side": "More", "line": 5.5, "stat": "receptions"},
        {"player": "C", "prob": 75, "tested": 55, "side": "More", "line": 60.5, "stat": "rec yds", "matchup": "X @ Y"},
        {"player": "D", "prob": 64, "tested": 62, "side": "Less", "line": 4.5, "stat": "receptions",
         "deep": {"p_side": 61, "median": 4}, "rec": {"n": 10, "hit": 7}},
        {"player": "E", "prob": 63, "tested": 60, "side": "Less", "line": 244.5, "stat": "pass yds",
         "deep": {"p_side": 41, "median": 253}},
        {"player": "F", "prob": 70, "side": "More", "line": 30.5, "stat": "rush yds"}]}
    out = W.pick6_nfl(board, now=now)
    by = {r["player"]: r for r in out["rows"]}
    strict = W.pick6_nfl(board, breakeven=65, now=now)
    seen = []

    def fetch(url, timeout):
        seen.append(url)
        return 200, json.dumps(board).encode()
    via, _m = T.call("pick6_nfl_check", {"week": 14, "breakeven": 60}, fetch, T.Budget(), [])
    crowd = [{"player": f"H{i}", "team": "X", "prob": 80, "tested": 75, "side": "More", "line": 1.5, "stat": "rec",
              "deep": {"p_side": 30}} for i in range(15)]
    crowd += [{"player": f"C{i}", "team": "Y", "prob": 62, "tested": 60, "side": "Less", "line": 1.5, "stat": "rec",
               "deep": {"p_side": 61}} for i in range(3)]
    crowd += [{"player": "D", "team": None, "prob": 90, "tested": 58, "side": "More", "line": 9.5, "stat": "rush yds"}]
    cut = W.pick6_nfl({"props": crowd}, now=now, top=5)
    shown_clear = [r["player"] for r in cut["rows"] if r["clears_breakeven"]]
    bad_be = False
    try:
        T.validate("pick6_nfl_check", {"breakeven": True})
    except T.ToolError:
        bad_be = True
    ck("AI7 the NFL Pick 6 workflow drops games kicked off (flag or kickoff time), cards Vigil's figure beside the "
       "tested rate, the deep sim and his record, EXPERIMENTAL, weakest point first (a missing tested rate named); a "
       "row clears only when all reach the break-even; every clearing row is shown however many higher-tested rows "
       "do not clear; one pick a player; the tested rate orders the rest; nothing clearing says recommend nothing; through the "
       "registry the break-even stays out of the URL and a bool break-even is refused",
       [r["player"] for r in out["rows"]] == ["D", "E", "C", "F"] and out["props_open"] == 4 and out["clearing"] == 1
       and by["D"]["clears_breakeven"] and not by["E"]["clears_breakeven"] and not by["C"]["clears_breakeven"]
       and not by["F"]["clears_breakeven"] and "under the 57.7% break-even" in by["C"]["weakest_point"]
       and "leans the other way" in by["E"]["weakest_point"] and by["D"]["record"] == "7 of 10"
       and all(r["status"] == "EXPERIMENTAL" for r in out["rows"]) and strict["clearing"] == 0
       and "recommending nothing" in strict["verdict"] and seen == ["/api/nfl/sim?week=14"]
       and via["breakeven"] == 60 and via["workflow"] == "pick6_nfl" and bad_be
       and sorted(shown_clear) == ["C0", "C1", "C2", "D"] and cut["clearing"] == 4
       and [r["player"] for r in out["rows"]].count("D") == 1
       and "no tested rate" in by["F"]["weakest_point"],
       str((out, seen, via.get("breakeven"))))


def _queue_checks(ck):
    import shutil
    import tempfile
    import ai_queue as Q
    tmp = tempfile.mkdtemp(prefix="aiq_guard_")
    saved = os.environ.get("VIGIL_AI_QUEUE_DIR")
    os.environ["VIGIL_AI_QUEUE_DIR"] = tmp
    st = {"state": "idle", "models": [{"name": "m:1", "eligible": True, "timeout_s": 300}]}
    try:
        t = 1_800_000_000.0
        Q.set_status(st, now=t)
        empty = Q.ask("  ", now=t)[0] is None
        long_ = Q.ask("x" * (Q.MAX_QUESTION + 1), now=t)[0] is None
        ids = [Q.ask(f"q{i}", {"page": "nfl"}, model="m:1", timeout_s=300, now=t + i)[0] for i in range(Q.MAX_QUEUED)]
        sixth = Q.ask("one too many", now=t + 9)
        c1 = Q.claim("pc", now=t + 10)
        c_busy = Q.claim("pc", now=t + 11)
        wrong = Q.finish(c1["id"], "not-the-lease", {"text": "x"}, now=t + 12)
        big = Q.finish(c1["id"], c1["lease"], {"text": "x" * (Q.MAX_RESULT_BYTES + 10)}, now=t + 12)
        pa = Q.progress(c1["id"], c1["lease"], "answering", "m:1", now=t + 12)
        mid = Q.get(c1["id"], now=t + 12)
        Q.progress(c1["id"], c1["lease"], "answering", "m:1", now=t + 100)
        mid2 = Q.get(c1["id"], now=t + 100)
        ok = Q.finish(c1["id"], c1["lease"], {"text": "an answer", "error": None}, now=t + 120)
        again = Q.finish(c1["id"], c1["lease"], {"text": "twice"}, now=t + 121)
        view = Q.get(c1["id"], now=t + 122)
        cancelled = Q.cancel(ids[1], now=t + 125)
        c2 = Q.claim("pc", now=t + 130)                      # ids[1] cancelled: the next waiting one is ids[2]
        pw = Q.progress(c2["id"], c2["lease"], "waiting_resources", "needs about 9.3 GB of free RAM", now=t + 140)
        still = Q.get(c2["id"], now=t + 250)
        lapsed = Q.get(c2["id"], now=t + 140 + Q.PROGRESS_LEASE_S + 1)
        late = Q.finish(c2["id"], c2["lease"], {"text": "late"}, now=t + 270)
        c3 = Q.claim("pc", now=t + 300)
        rq = Q.requeue(c3["id"], c3["lease"], "paused: classic board 157066 needed the PC", now=t + 310)
        back = Q.get(c3["id"], now=t + 311)
        again3 = Q.claim("pc", now=t + 312)
        bounce = []
        cur = again3
        for i in range(Q.MAX_REQUEUES + 2):
            Q.requeue(cur["id"], cur["lease"], "paused", now=t + 320 + 2 * i)
            v = Q.get(cur["id"], now=t + 321 + 2 * i)
            bounce.append(v["status"])
            if v["status"] != "queued":
                break
            cur = Q.claim("pc", now=t + 321 + 2 * i)
        Q.set_status(dict(st, state="simulations"), now=t + 500)  # the PC heard: a queued question keeps waiting
        waiting = Q.get(ids[4], now=t + 605)
        silent = Q.get(ids[4], now=t + 500 + Q.PC_SILENT_S + 1)
        long_id = Q.ask("a long wait", now=t + 2000)[0]
        Q.set_status(dict(st, state="idle"), now=t + 2000 + Q.MAX_WAIT_S - 10)
        too_long = Q.get(long_id, now=t + 2000 + Q.MAX_WAIT_S + 1)
        s0 = os.stat(Q._path())
        idle = [Q.claim("pc", now=t + 2000 + Q.MAX_WAIT_S + 1) for _ in range(3)]
        s1 = os.stat(Q._path())
        quiet = idle == [None, None, None] and (s0.st_ino, s0.st_mtime_ns) == (s1.st_ino, s1.st_mtime_ns)
    finally:
        if saved is None:
            os.environ.pop("VIGIL_AI_QUEUE_DIR", None)
        else:
            os.environ["VIGIL_AI_QUEUE_DIR"] = saved
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AI8 the queue refuses an empty, over-long or sixth waiting question; the PC claims the oldest, one at a time, "
       "with its model and time limit; a result lands only under its own lease, once, within its cap; answering, the "
       "lease is the model's time limit plus the margin and is never renewed; waiting for memory each report renews it "
       "and a silent wait lapses saying so; a Vigil job sends a question back (next in line), too many pauses fail it; "
       "a queued question waits while the PC is heard, expires when it goes silent and never past MAX_WAIT_S; the "
       "page never sees the lease and gets poll_until; a look that changes nothing never rewrites the file",
       empty and long_ and all(ids) and sixth[0] is None and c1["id"] == ids[0] and c1["model"] == "m:1"
       and c1["timeout_s"] == 300 and c_busy is None and wrong[0] is False and big[0] is False and pa == (True, None)
       and mid["lease_until"] == t + 12 + 300 + Q.LEASE_MARGIN_S and mid2["lease_until"] == mid["lease_until"]
       and ok == (True, None) and again[0] is False and view["status"] == "done" and "lease" not in view
       and view["poll_until"] == round(view["created"] + Q.MAX_WAIT_S + 300 + Q.LEASE_MARGIN_S)
       and cancelled and c2["id"] == ids[2] and pw == (True, None) and still["status"] == "running"
       and still["phase"] == "waiting_resources" and "9.3 GB" in still["detail"]
       and lapsed["status"] == "failed" and "waited for memory" in lapsed["error"] and late[0] is False
       and rq == (True, None) and back["status"] == "queued" and "classic board" in back["note"]
       and again3["id"] == c3["id"] and bounce[-1] == "failed" and bounce.count("queued") == Q.MAX_REQUEUES - 1
       and waiting["status"] == "queued" and silent["status"] == "expired" and "off" in silent["error"]
       and too_long["status"] == "expired" and "hours" in too_long["error"] and quiet,
       str((sixth, c1, c_busy, mid.get("lease_until"), view.get("poll_until"), still, lapsed, back, bounce, waiting,
            silent, too_long, quiet)))
    _restart_checks(ck)


def _restart_checks(ck):
    import shutil
    import tempfile
    import ai_queue as Q
    tmp = tempfile.mkdtemp(prefix="aiq_restart_")
    saved = os.environ.get("VIGIL_AI_QUEUE_DIR")
    os.environ["VIGIL_AI_QUEUE_DIR"] = tmp
    try:
        t = 1_800_000_000.0
        Q.set_status({"state": "idle", "models": [{"name": "m:1", "eligible": True, "timeout_s": 300}]}, now=t)
        jid = Q.ask("q", model="m:1", timeout_s=300, now=t)[0]
        a = Q.claim("lane-100-1", now=t + 1)
        same = Q.claim("lane-100-1", now=t + 2)        # the same lane asking again: its question stays its own
        held = Q.get(jid, now=t + 2)
        plain = Q.claim("pc", now=t + 3)               # an unnamed caller never takes a lane's question away
        b = Q.claim("lane-200-9", now=t + 4)           # the lane restarted (an update stopped it mid-answer)
        view = Q.get(jid, now=t + 5)
        stale = Q.finish(jid, a["lease"], {"text": "from the old lane"}, now=t + 6)
        fresh = Q.finish(jid, b["lease"], {"text": "an answer", "error": None}, now=t + 7) if b else None
        # two lanes running at once take one question from each other: the bouncing stops at MAX_REQUEUES
        jid2 = Q.ask("bounced", model="m:1", timeout_s=300, now=t + 10)[0]
        seen = []
        for i in range(2 * Q.MAX_REQUEUES + 4):
            Q.claim("lane-A-1" if i % 2 == 0 else "lane-B-2", now=t + 11 + i)
            seen.append(Q.get(jid2, now=t + 11 + i)["status"])
            if seen[-1] == "failed":
                break
        bounced = Q.get(jid2, now=t + 40)
    finally:
        if saved is None:
            os.environ.pop("VIGIL_AI_QUEUE_DIR", None)
        else:
            os.environ["VIGIL_AI_QUEUE_DIR"] = saved
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AI8b a lane that restarted (a new name) gets the question its old self held at once -- it is asked again, the "
       "old lease refused -- instead of every claim waiting out that lease; the same lane, or an unnamed caller, never "
       "takes a running question away; two lanes taking it from each other stop at MAX_REQUEUES (it fails, saying why)",
       a and a["id"] == jid and same is None and held["status"] == "running" and plain is None
       and b and b["id"] == jid and b["lease"] != a["lease"] and view["status"] == "running"
       and view.get("requeues") == 1 and "restarted" in (view.get("note") or "") and stale[0] is False
       and fresh == (True, None) and seen[-1] == "failed" and len(seen) == Q.MAX_REQUEUES + 2   # the first claim, then MAX_REQUEUES takes
       and "restarted" in (bounced.get("error") or ""),
       str((a, same, held, plain, b, view, stale, fresh, seen, bounced.get("error"))))


def _route_checks(ck):
    import shutil
    import tempfile
    import app as AP
    tmp = tempfile.mkdtemp(prefix="aiq_routes_")
    saved_dir = os.environ.get("VIGIL_AI_QUEUE_DIR")
    saved = (AP._SIM_TOKEN, AP._pc_note_seen, AP._tourney_json, AP._tourney_json_save)
    os.environ["VIGIL_AI_QUEUE_DIR"] = tmp
    store = {}
    AP._SIM_TOKEN, AP._pc_note_seen = "guard-token", (lambda *a, **k: None)
    AP._tourney_json = lambda name: store.get(name, {})
    AP._tourney_json_save = lambda name, val: store.__setitem__(name, val) or True
    status = {"state": "idle", "default": "m:1", "models": [
        {"name": "m:1", "eligible": True, "timeout_s": 900, "label": "Fast"},
        {"name": "m:2", "eligible": False, "why": "failed the strict JSON check", "timeout_s": 300}]}
    try:
        c = AP.app.test_client()
        tok = {"X-Sim-Token": "guard-token"}
        beat = c.post("/api/pc/ai/claim", json={"status": status, "want": False}, headers=tok)
        st_tok = c.get("/api/ai/status", headers=tok)
        st = c.get("/api/ai/status").get_json() or {}
        ask_tok = c.post("/api/ai/ask", json={"question": "q"}, headers=tok)
        ask_bad = c.post("/api/ai/ask", json={"question": "  "})
        ask_form = c.post("/api/ai/ask", data='{"question": "q"}', content_type="text/plain")
        ask_unknown = c.post("/api/ai/ask", json={"question": "q", "model": "m:9"})
        ask_off = c.post("/api/ai/ask", json={"question": "q", "model": "m:2"})
        ask = c.post("/api/ai/ask", json={"question": "Which Pick 6 props clear?", "model": "m:1",
                                          "context": {"page": "nfl"}})
        jid = (ask.get_json() or {}).get("id")
        job_tok = c.get(f"/api/ai/job?id={jid}", headers=tok)
        queued = c.get(f"/api/ai/job?id={jid}").get_json() or {}
        claim_bad = c.post("/api/pc/ai/claim", json={"want": True}, headers={"X-Sim-Token": "wrong"})
        claim = (c.post("/api/pc/ai/claim", json={"status": status, "want": True}, headers=tok).get_json()
                 or {}).get("job") or {}
        prog_wrong = c.post("/api/pc/ai/progress", headers=tok, json={"id": jid, "lease": "nope", "phase": "answering"})
        prog = c.post("/api/pc/ai/progress", headers=tok, json={"id": jid, "lease": claim.get("lease"),
                                                                "phase": "answering", "detail": "m:1"})
        rq_wrong = c.post("/api/pc/ai/requeue", headers=tok, json={"id": jid, "lease": "nope", "why": "x"})
        rq = c.post("/api/pc/ai/requeue", headers=tok, json={"id": jid, "lease": claim.get("lease"),
                                                             "why": "paused: classic board 1 needed the PC"})
        paused = c.get(f"/api/ai/job?id={jid}").get_json() or {}
        claim = (c.post("/api/pc/ai/claim", json={"want": True}, headers=tok).get_json() or {}).get("job") or {}
        res_wrong = c.post("/api/pc/ai/result", headers=tok,
                           json={"id": jid, "lease": "not-it", "result": {"text": "x"}})
        res_noauth = c.post("/api/pc/ai/result", json={"id": jid, "lease": claim.get("lease"), "result": {"text": "x"}})
        res_ok = c.post("/api/pc/ai/result", headers=tok, json={"id": jid, "lease": claim.get("lease"), "result": {
            "text": "Nothing clears.", "removed": ["It is a 91% lock."], "model": "m:1", "error": None}})
        done = c.get(f"/api/ai/job?id={jid}").get_json() or {}
        jid2 = (c.post("/api/ai/ask", json={"question": "second"}).get_json() or {}).get("id")
        second = c.get(f"/api/ai/job?id={jid2}").get_json() or {}
        can_tok = c.post("/api/ai/cancel", json={"id": jid2}, headers=tok)
        can_form = c.post("/api/ai/cancel", data='{"id": "%s"}' % jid2, content_type="text/plain")
        can = c.post("/api/ai/cancel", json={"id": jid2}).get_json() or {}
        after = (c.post("/api/pc/ai/claim", json={"want": True}, headers=tok).get_json() or {})
        unknown = c.get("/api/ai/job?id=doesnotexist").get_json() or {}
        bench_noauth = c.post("/api/pc/ai/bench", json={"model": "m:1", "metrics": {}})
        bench = c.post("/api/pc/ai/bench", json={"model": "m:1", "metrics": {"verdict_correct": 0.86}}, headers=tok)
        bench_tok = c.get("/api/ai/bench", headers=tok)
        runs = (c.get("/api/ai/bench").get_json() or {}).get("runs") or []
    finally:
        AP._SIM_TOKEN, AP._pc_note_seen, AP._tourney_json, AP._tourney_json_save = saved
        if saved_dir is None:
            os.environ.pop("VIGIL_AI_QUEUE_DIR", None)
        else:
            os.environ["VIGIL_AI_QUEUE_DIR"] = saved_dir
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AI9 the routes: asking, reading, cancelling and the status refuse the automation token; the page's writes take "
       "JSON only (415); a model is accepted only when the PC last reported it offered, refused with the reason "
       "otherwise, and the question carries its time limit (no model: the PC's default model's); the PC's claim stores the status and claims only when it "
       "says it can; progress and requeue answer 409 to a wrong lease; a paused question shows why; the page sees the "
       "answer and how many sentences were removed -- never their words -- and never the lease; the benchmark goes in "
       "through the token door and out to the owner only",
       beat.status_code == 200 and (beat.get_json() or {}).get("job") is None and st_tok.status_code == 403
       and (st.get("lane") or {}).get("state") == "idle" and st.get("fresh") is True and "queue" in st
       and ask_tok.status_code == 403 and ask_bad.status_code == 400 and ask_form.status_code == 415
       and ask_unknown.status_code == 400 and "approved list" in (ask_unknown.get_json() or {}).get("error", "")
       and ask_off.status_code == 400 and "JSON check" in (ask_off.get_json() or {}).get("error", "")
       and ask.status_code == 200 and bool(jid) and job_tok.status_code == 403 and queued.get("status") == "queued"
       and queued.get("model") == "m:1" and queued.get("timeout_s") == 900 and "pc" in queued
       and claim_bad.status_code == 403 and prog_wrong.status_code == 409 and prog.status_code == 200
       and rq_wrong.status_code == 409 and rq.status_code == 200 and paused.get("status") == "queued"
       and "classic board" in (paused.get("note") or "") and claim.get("id") == jid
       and res_wrong.status_code == 409 and res_noauth.status_code == 403 and res_ok.status_code == 200
       and done.get("status") == "done" and (done.get("result") or {}).get("removed_n") == 1
       and "removed" not in (done.get("result") or {}) and "91%" not in json.dumps(done)
       and "lease" not in done and "worker" not in done and can_tok.status_code == 403
       and can_form.status_code == 415 and second.get("timeout_s") == 900 and can.get("ok") is True and after.get("job") is None
       and unknown.get("status") == "unknown" and bench_noauth.status_code == 403 and bench.status_code == 200
       and bench_tok.status_code == 403 and runs and runs[-1]["metrics"]["verdict_correct"] == 0.86,
       str((beat.status_code, st, ask_unknown.get_json(), ask_off.get_json(), queued, prog.status_code,
            rq.status_code, paused, done, second, can, after, runs)))


class _Lane:
    """A stand-in for the lane's world: the server, Ollama, the markers, the clock."""

    def __init__(self, heavy=None, fits=None, json_ok=True, eligible=True, loaded=None):
        import types
        import ai_provider as P
        self.calls, self.unloaded, self.markers, self.logs = [], [], [], []
        self.heavy_now = list(heavy or [])
        self.fit_seq = list(fits or [(True, None, {})])
        self.got = {}
        self.spec = {"m:1": {"label": "Fast", "timeout_s": 300, "think": "medium", "num_ctx": 16384, "kv_gb": 2.0},
                     "other:1": {"label": "B", "timeout_s": 300, "think": None, "num_ctx": 16384, "kv_gb": 2.0}}
        self.row = {"name": "m:1", "label": "Fast", "timeout_s": 300, "reasoning": True, "installed": True,
                    "size_gb": 7.0, "digest": "d1", "json_ok": json_ok,
                    "eligible": eligible and json_ok is True, "why": None if (eligible and json_ok is True) else "x"}
        self.saved, self.timeouts, self.snaps, self.on_api = [], [], 0, None
        lane = self

        def api(path, body, timeout=None):
            lane.calls.append((path, body))
            lane.timeouts.append((path, timeout))
            if lane.on_api is not None:
                lane.on_api(path, body)
            if path == "/api/pc/ai/claim" and body.get("want"):
                return {"job": lane.job}
            return {"ok": True}

        def snapshot(checks):
            lane.snaps += 1
            return {"models": [dict(lane.row), dict(lane.row, name="other:1", digest="d2")], "default": "other:1",
                    "problems": [], "ollama": "answering", "resources": {}}

        def marker(label):
            import contextlib

            @contextlib.contextmanager
            def cm():
                lane.markers.append(("in", label))
                yield
                lane.markers.append(("out", label))
            return cm()
        self.job = None
        self.ctx = types.SimpleNamespace(
            cfg={}, api=api, fetch=lambda u, t: (200, b"{}"), resources=lambda: {},
            snapshot=snapshot,
            heavy=lambda: list(lane.heavy_now), others=lambda: [], marker=marker,
            fits=lambda name, spec, row, res: lane.fit_seq.pop(0) if len(lane.fit_seq) > 1 else lane.fit_seq[0],
            loaded=lambda: loaded if loaded is not None else [{"name": "other:1"}],
            unload=lambda n: lane.unloaded.append(n),
            answer=self._answer, json_check=self._check, bench=self._bench, Cancel=P.Cancel,
            approved=lambda: dict(lane.spec), state={"checks": {}, "bench": {}, "bench_tried": {}},
            save_state=lambda st: lane.saved.append(json.loads(json.dumps(st))), sleep=self._sleep,
            clock=time.time, log=lambda m: lane.logs.append(m), idle_after=[0.0])
        self.answer_mode = "ok"
        self.sleeps = 0

    def _sleep(self, s):
        # a lane that waits forever (a Vigil job that never ends, memory that never frees) is a FAILED check here,
        # never a hung suite: the 200th wait raises
        self.sleeps += 1
        if self.sleeps > 200:
            raise RuntimeError("the lane waited without end")

    def tick(self):
        import pc_worker as W
        try:
            return W.ai_tick(self.ctx)
        except Exception as e:
            return f"raised: {e}"

    def _answer(self, q, fetch, model=None, context=None, deadline_s=None, think=None, num_ctx=None, cancel=None,
                controls=None):
        self.got.update(q=q, model=model, context=context, deadline_s=deadline_s, think=think, controls=controls)
        if self.answer_mode == "block":
            self.heavy_now.append({"kind": "cycle", "label": "classic board 157066", "since": time.time()})
            t0 = time.time()
            while not cancel.is_set() and time.time() - t0 < 10:
                time.sleep(0.02)
            return {"text": "", "error": "cancelled" if cancel.is_set() else None}
        if self.answer_mode == "slow":            # long enough for the lane to beat while it answers
            time.sleep(1.5)
        return {"text": "Nothing clears.", "removed": [], "audit": [], "turns": 1, "ms": 1200, "error": None}

    def _check(self, model, think=None, cancel=None, num_ctx=None, controls=None, turn_timeout=None, timeout=None):
        self.got.update(checked=model, check_think=think, check_ctx=num_ctx, check_controls=controls,
                        check_turn=turn_timeout, check_total=timeout)
        return {"ok": True, "passed": 5, "n": 5, "failures": [], "reasoning_chars": 10, "ms": 100}

    def _bench(self, model, think=None, timeout_s=None, num_ctx=None, cancel=None, controls=None):
        self.got.update(benched=model, bench_controls=controls)
        return {"bench_version": 1, "model": model, "ok": True, "metrics": {"verdict_correct": 1.0}, "questions": []}

    def posted(self, path):
        return [b for p, b in self.calls if p == path]


def _lane_checks(ck):
    import inspect
    import pc_loop as L
    import pc_worker as W
    job = {"id": "abc123", "lease": "L1", "question": "Which clear?", "context": {"page": "nfl"}, "model": "m:1",
           "timeout_s": 900}
    # a Vigil job running: stand aside, claim nothing
    sim = _Lane(heavy=[{"kind": "cycle", "label": "deep nfl_deep", "since": 1}])
    sim.job = dict(job)
    did_sim = sim.tick()
    # a question: exactly its model, at its time limit, after waiting for room; the other approved model unloaded first
    ok = _Lane(fits=[(False, "m:1 needs about 9.3 GB of free RAM; 6.0 GB is free", {}), (True, None, {})])
    ok.job = dict(job)
    did_ok = ok.tick()
    waits = [b for b in ok.posted("/api/pc/ai/progress") if b["phase"] == "waiting_resources"]
    answering = [b for b in ok.posted("/api/pc/ai/progress") if b["phase"] == "answering"]
    results = ok.posted("/api/pc/ai/result")
    # a model not offered: refused in words, nothing else used
    off = _Lane(json_ok=False)
    off.job = dict(job)
    did_off = off.tick()
    off_res = off.posted("/api/pc/ai/result")
    # a Vigil job starting mid-answer: cancelled at once, unloaded, sent back to the queue
    pre = _Lane(loaded=[])
    pre.job = dict(job)
    pre.answer_mode = "block"
    t0 = time.time()
    did_pre = pre.tick()
    pre_s = time.time() - t0
    # idle: the JSON check owed for this digest, then the benchmark; idle work never waits for room
    chk = _Lane(json_ok=None)
    did_chk = chk.tick()
    bn = _Lane()
    did_bn = bn.tick()
    full = _Lane(json_ok=None, fits=[(False, "needs 20 GB", {})])
    did_full = full.tick()
    # the tools' fetch: this site's /api/ only, token in the header, no redirect followed
    f = W._ai_fetch("http://srv.example", "TOK")
    got, opened = {}, []

    class _R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return b'{"ok": 1}'
    import urllib.request as _ur
    real_opener = W._AI_OPENER
    no_redirect = (any(isinstance(hd, W._AINoRedirect) for hd in real_opener.handlers)
                   and not any(type(hd) is _ur.HTTPRedirectHandler for hd in real_opener.handlers)
                   and W._AINoRedirect().redirect_request(None, None, 302, "Found", {}, "http://evil.example/") is None)

    class _Op:
        # every url the fetch opens is recorded and nothing reaches the network: a fence that let a path through shows
        # as an open here (the first version of this check reached a real proxy and could not tell a fence from a
        # failure)
        def open(self, req, timeout=None):
            opened.append(req.full_url)
            got.update(url=req.full_url, tok=req.get_header("X-sim-token"))
            return _R()
    W._AI_OPENER = _Op()
    fenced = []
    try:
        for p in ("http://evil.example/api/x", "//evil.example/api/x", "/static/app.js", "/api//x", "/api/\\evil",
                  "@evil.example/api/x", None):
            try:
                f(p, 1)
                fenced.append(False)
            except ValueError:
                fenced.append(True)
        fence_opened = list(opened)
        st, body = f("/api/sharp?x=1", 5)
    finally:
        W._AI_OPENER = real_opener
    loop_src = inspect.getsource(L)
    ck("AI10 the PC's lane stands aside while a Vigil job runs; answers with EXACTLY the job's model at the job's time "
       "limit and the model's think setting, after waiting (reporting why) for it to fit, the other approved model "
       "unloaded and the 'ai' marker held, under the model's own reasoning controls; a model not offered is refused "
       "in words and nothing else is used; a Vigil "
       "job appearing mid-answer cancels it at once, unloads the model and sends the question back; idle, the JSON "
       "check (recorded against the digest, run at the model's OWN context and controls -- it ran every model at "
       "8,192), then the benchmark (posted, under the same controls), never waiting for room; the fetch reads "
       "only this site's /api/ paths with the token in the header and follows no redirect; pc_loop runs the lane",
       did_sim == "simulations" and [b.get("want") for b in sim.posted("/api/pc/ai/claim")] == [False]
       and sim.posted("/api/pc/ai/claim")[0]["status"]["state"] == "simulations" and not sim.got
       and did_ok == "answered" and ok.got["model"] == "m:1" and ok.got["deadline_s"] == 900
       and ok.got["think"] == "medium" and ok.got["context"] == {"page": "nfl"} and len(waits) == 1
       and "9.3 GB" in waits[0]["detail"] and answering and ok.unloaded == ["other:1"]
       and [m[0] for m in ok.markers] == ["in", "out"] and results and results[0]["result"]["model"] == "m:1"
       and did_off == "refused" and not off.got and off_res and off_res[0]["result"]["error"] == "model unavailable"
       and "No other model was used" in off_res[0]["result"]["text"]
       and did_pre == "preempted" and pre_s < 5 and pre.unloaded == ["m:1"]
       and "classic board 157066" in pre.posted("/api/pc/ai/requeue")[0]["why"] and not pre.posted("/api/pc/ai/result")
       and did_chk == "checked" and chk.got.get("checked") == "m:1" and chk.got.get("check_think") == "medium"
       and chk.got.get("check_ctx") == 16384 and (chk.got.get("check_controls") or {}).get("num_ctx") == 16384
       and (ok.got.get("controls") or {}).get("think") == "medium" and (bn.got.get("bench_controls") or {}).get("num_ctx")
       == 16384
       and chk.saved and chk.saved[-1]["checks"]["m:1"]["digest"] == "d1"
       and chk.saved[-1]["checks"]["m:1"].get("sig") and chk.got.get("check_turn") == 300
       and chk.got.get("check_total") == 5 * 300 + 60
       and did_bn == "bench" and bn.got.get("benched") == "m:1" and bn.posted("/api/pc/ai/bench")
       and bn.ctx.state["bench"]["m:1"] == "d1"
       and did_full == "no_room" and not full.got and full.ctx.idle_after[0] > time.time()
       and all(fenced) and fence_opened == [] and st == 200 and body == b'{"ok": 1}' and no_redirect
       and got.get("url") == "http://srv.example/api/sharp?x=1" and got.get("tok") == "TOK"
       and "threading.Thread(target=_ai_lane" in loop_src and "_stop_ai()" in inspect.getsource(L.main)
       and '_cfg_value("ai") is False' in inspect.getsource(W.ai_main) and '"--ai"' in inspect.getsource(W),
       str((did_sim, did_ok, ok.got, waits, ok.unloaded, ok.markers, did_off, did_pre, pre_s, pre.unloaded,
            did_chk, chk.got, did_bn, did_full, fenced, fence_opened, no_redirect)))
    _timeout_checks(ck)
    _beat_checks(ck)
    _review_checks(ck)
    _marker_retry_checks(ck)


def _marker_retry_checks(ck):
    import contextlib
    import types
    import ai_provider as P
    import pc_worker as W
    seq = [[], [{"kind": "arena", "label": "arena t / smoke", "pid": 1}], [], []]
    depth, events = [0], []

    def marker(label):
        @contextlib.contextmanager
        def cm():
            depth[0] += 1
            events.append(depth[0])
            yield
            depth[0] -= 1
        return cm()
    ctx = types.SimpleNamespace(
        heavy=lambda: [], rivals=lambda: seq.pop(0) if seq else [], fits=lambda n, s, r, res: (True, "", {}),
        resources=lambda: {}, sleep=lambda s: None, clock=time.time, marker=marker, approved=lambda: {"m:1": {}},
        loaded=lambda: [], unload=lambda n: None, Cancel=P.Cancel, api=lambda *a, **k: {}, cfg={},
        snapshot=lambda c: {"models": []})
    out = W._ai_work(ctx, {"models": []}, "m:1", {}, {"name": "m:1"}, lambda cancel: {"text": "ok"},
                     job={"id": "j1", "lease": "L"})
    ck("AI14 a question whose second look finds another process's model use waits with its own 'ai' marker released "
       "(markers never nest: an arena run that began in that window is not deadlocked), then answers",
       out == ("done", {"text": "ok"}) and events == [1, 1] and depth[0] == 0,
       str((out, events, depth)))


def _beat_checks(ck):
    import inspect
    import itertools
    import app as AP
    import pc_activity
    import pc_worker as W
    job = {"id": "abc123", "lease": "L1", "question": "Which clear?", "context": {}, "model": "m:1", "timeout_s": 300}
    ok = _Lane(loaded=[])
    ok.job = dict(job)
    ok.ctx.worker = "lane-1-2"
    did_ok = ok.tick()
    prog_t = [t for p, t in ok.timeouts if p == "/api/pc/ai/progress"]
    want = [b for b in ok.posted("/api/pc/ai/claim") if b.get("want")]
    # a Vigil job that starts while the answering beat is in flight: seen right after it, before the model is called
    late = _Lane(loaded=[])
    late.job = dict(job)
    late.on_api = lambda p, b: (late.heavy_now.append({"kind": "cycle", "label": "deep nfl_deep", "since": 1})
                                if p == "/api/pc/ai/progress" and b.get("phase") == "answering" else None)
    did_late = late.tick()
    # a beat that fails (the server slow or away, not a 409) never stops the answer
    flaky = _Lane(loaded=[])
    flaky.job = dict(job)
    flaky.answer_mode = "slow"
    flaky.ctx.clock = itertools.count(1_000_000, 20).__next__
    n_ans = [0]

    def flaky_api(p, b):
        if p == "/api/pc/ai/progress" and b.get("phase") == "answering":
            n_ans[0] += 1
            if n_ans[0] > 1:
                raise OSError("the site answered slowly (a Render swap)")
    flaky.on_api = flaky_api
    did_flaky = flaky.tick()
    # the beat just before the model starts fails (the site mid-deploy): the question is still answered
    first = _Lane(loaded=[])
    first.job = dict(job)

    def first_api(p, b):
        if p == "/api/pc/ai/progress" and b.get("phase") == "answering":
            raise OSError("the site is mid-deploy")
    first.on_api = first_api
    did_first = first.tick()
    # while Vigil works, the lane reports its last view of the PC instead of reading Ollama and the memory again
    sim = _Lane(heavy=[{"kind": "cycle", "label": "deep nfl_deep", "since": 1}])
    sim.ctx.snap_cache = {"at": 0.0, "val": None}
    did_sim = [sim.tick() for _ in range(3)]
    snaps_heavy = sim.snaps
    sim_t = [t for p, t in sim.timeouts if p == "/api/pc/ai/claim"]
    sim.heavy_now = []
    sim.tick()
    snaps_after = sim.snaps
    ctx_src = inspect.getsource(W._ai_ctx)
    ck("AI12b every heartbeat is a short call (well inside the time a heavy job waits for room) and the lane looks for "
       "Vigil's jobs right after each -- a job that appeared during the answering beat stops the question before the "
       "model is called; a beat that fails without a 409 (before the model starts or during it) never stops the answer; while Vigil works the lane reports "
       "its last view instead of reading Ollama and the memory; every claim names this run of the lane",
       did_ok == "answered" and prog_t and all(t == W.AI_BEAT_TIMEOUT_S for t in prog_t)
       and W.AI_BEAT_TIMEOUT_S * 2 < pc_activity.ROOM_WAIT_S and want and want[0].get("worker") == "lane-1-2"
       and did_late == "preempted" and "q" not in late.got
       and "deep nfl_deep" in (late.posted("/api/pc/ai/requeue") or [{}])[0].get("why", "")
       and did_flaky == "answered" and n_ans[0] >= 2 and flaky.posted("/api/pc/ai/result")
       and did_first == "answered" and first.posted("/api/pc/ai/result")
       and did_sim == ["simulations"] * 3 and snaps_heavy == 1 and sim_t == [W.AI_BEAT_TIMEOUT_S] * 3
       and snaps_after == 2 and 'worker=f"lane-{os.getpid()}' in ctx_src and "snap_cache=" in ctx_src
       and "ai_queue.claim(worker)" in inspect.getsource(AP.api_pc_ai_claim),
       str((did_ok, prog_t, want[:1], did_late, late.got, did_flaky, n_ans, did_first, did_sim, snaps_heavy, sim_t,
            snaps_after)))


def _review_checks(ck):
    import ai_provider as P
    import ai_resources as R
    import pc_worker as W
    # (1) the result post through a site swap: two failures, then taken; and a site gone for good
    lane = _Lane()
    lane.job = {"id": "abc123", "lease": "L1", "question": "Which clear?", "model": "m:1", "timeout_s": 300}
    fails = {"n": 2}
    real_api = lane.ctx.api

    def flaky_api(path, body, timeout=None):
        if path == "/api/pc/ai/result" and fails["n"] > 0:
            fails["n"] -= 1
            raise OSError("swap in progress")
        return real_api(path, body, timeout)
    lane.ctx.api = flaky_api
    did_retry = lane.tick()
    gone = _Lane()
    gone.job = dict(lane.job)
    t = {"now": 1000.0}
    gone.ctx.clock = lambda: t["now"]
    gone.ctx.sleep = lambda s: t.__setitem__("now", t["now"] + s)
    real_gone = gone.ctx.api
    gone.ctx.api = lambda path, body, timeout=None: (_ for _ in ()).throw(OSError("site down")) \
        if path == "/api/pc/ai/result" else real_gone(path, body, timeout)
    did_gone = gone.tick()
    # (2) an experimental model with no check is never loaded by idle work; (3) every look refreshes the record
    exp = _Lane(json_ok=None, eligible=False)
    exp.row["experimental"] = True
    refreshed = []
    exp.ctx.refresh_state = lambda: refreshed.append(1)
    did_exp = exp.tick()
    # (4) another process's model use: idle work "busy"; a question waits for it, then answers
    busy_lane = _Lane()
    busy_lane.ctx.rivals = lambda: [{"kind": "arena", "label": "arena t / smoke", "pid": -1}]
    out_idle = W._ai_work(busy_lane.ctx, {"models": [], "default": None, "problems": [], "ollama": "answering",
                                          "resources": {}}, "m:1", busy_lane.spec["m:1"], busy_lane.row,
                          lambda c: {"text": "x"})
    seq = [[{"kind": "arena", "label": "arena t", "pid": -1}]] * 2 + [[]] * 50
    q_lane = _Lane()
    q_lane.ctx.rivals = lambda: seq.pop(0) if seq else []
    q_lane.job = {"id": "q2", "lease": "L2", "question": "q", "model": "m:1", "timeout_s": 300}
    did_wait = q_lane.tick()
    waited = [b for p, b in q_lane.calls if p == "/api/pc/ai/progress" and b.get("phase") == "waiting_resources"]
    # (5) Ctrl+C mid-answer: the request is cancelled and the model unloaded before it leaves
    kb = _Lane()
    looks = {"n": 0}

    def heavy_then_ctrl_c():                 # the beat reads heavy() too: Ctrl+C lands in the watch, model running
        looks["n"] += 1
        if looks["n"] > 5:
            raise KeyboardInterrupt()
        return []
    kb.ctx.heavy = heavy_then_ctrl_c
    got = {}

    def long_fn(cancel):
        got["cancel"] = cancel
        t0 = time.time()
        while not cancel.is_set() and time.time() - t0 < 10:
            time.sleep(0.02)
        return {"text": "", "error": "cancelled"}
    try:
        W._ai_work(kb.ctx, {"models": [], "default": None, "problems": [], "ollama": "answering", "resources": {}},
                   "m:1", kb.spec["m:1"], kb.row, long_fn)
        kbi = False
    except KeyboardInterrupt:
        kbi = True
    # (6) a machine-failed check: kept with its reason, backed off, shown; a 4xx is judged
    mf = _Lane(json_ok=None, eligible=False)
    mf.ctx._check_result = {"ok": None, "passed": 0, "n": 5, "failures": ["x"], "infra": ["q: the local model is "
                                                                                          "not answering (X)"]}
    checked = []
    mf.ctx.json_check = lambda model, *a, **k: (checked.append(model), dict(mf.ctx._check_result))[1]
    did_mf = mf.tick()
    stored = dict(mf.ctx.state["checks"].get("m:1") or {})
    mf.ctx.idle_after[0] = 0.0
    mf.tick()                                 # within its backoff m:1 is not checked again (the next model may be)
    cfg = {"ai_models": {"m:1": {"label": "M"}}}
    sig = R.settings_sig(R.approved(cfg)[0]["m:1"])
    tags = {"models": [{"name": "m:1", "size": 6 * 1024 ** 3, "digest": "d1"}]}
    row = R.snapshot(cfg, get=lambda p: tags if p == "/api/tags" else {"models": []}, ram_fn=lambda: None,
                     vram_fn=lambda: None, checks={"m:1": dict(stored, digest="d1", sig=sig)})["models"][0]
    exp_row = R.snapshot({"ai_models": {"m:1": {"label": "M", "experimental": True}}},
                         get=lambda p: tags if p == "/api/tags" else {"models": []}, ram_fn=lambda: None,
                         vram_fn=lambda: None, checks={})["models"][0]
    j400 = P.json_check("m:1", post=lambda url, body, timeout: (400, b"{}"))
    j503 = P.json_check("m:1", post=lambda url, body, timeout: (503, b"{}"))
    ck("AI13 the lane after the reviews: a finished answer's post is retried through a site swap and given up honestly "
       "when the site stays away; an experimental model is never loaded by idle work and every look takes in a "
       "verdict another process wrote; a model use stands aside for another process's -- idle work answers busy, a "
       "question waits (saying why) then answers; Ctrl+C cancels the request in flight and unloads the model; a JSON "
       "check the machine failed is kept with its reason, not re-run inside its backoff, and its reason shown; a 4xx "
       "is judged (failed), a 5xx is not",
       did_retry == "answered" and lane.posted("/api/pc/ai/result") and did_gone == "undelivered"
       and t["now"] - 1000.0 >= W.AI_RESULT_RETRY_S
       and did_exp != "checked" and "checked" not in [did_exp] and exp.got.get("checked") is None and refreshed
       and out_idle[0] == "busy" and did_wait == "answered" and waited
       and "another model use" in str(waited[0].get("detail"))
       and kbi and got.get("cancel") is not None and got["cancel"].is_set() and "m:1" in kb.unloaded
       and did_mf == "unjudged" and stored.get("ok") is None and stored.get("infra_n") == 1
       and checked[:1] == ["m:1"] and checked.count("m:1") == 1 and "could not run" in str(row.get("why"))
       and "--ai-probe" in str(exp_row.get("why")) and j400["ok"] is False and j503["ok"] is None,
       str((did_retry, did_gone, did_exp, refreshed, out_idle, did_wait, waited[:1], kbi, kb.unloaded, did_mf,
            stored, checked, row.get("why"), exp_row.get("why"), j400.get("ok"), j503.get("ok"))))


def _timeout_checks(ck):
    import inspect
    import ai_provider as P
    import ai_queue as Q
    import ai_resources as R
    import ai_tools as T
    import pc_worker as W
    import ai_reasoning as RS
    js = open(os.path.join(_ROOT, "static", "aiask.js"), encoding="utf-8").read()
    snap_src = inspect.getsource(R.snapshot)
    # the deadline covers the WHOLE answer (the owner, 2026-12-09: not 300 s for each model call): every call and every
    # tool read is given only what is left, and no call begins without MIN_TURN_S left -- measured on a real clock with
    # a slow stand-in model that keeps asking for a tool
    call_t, fetch_t = [], []

    def slow(url, body, timeout, cancel, on_chunk):
        call_t.append(round(timeout, 2))
        time.sleep(1.0)
        on_chunk({"message": {"content": json.dumps({"action": "tool", "tool": "model_record"})}, "done": False})
        last = {"done": True, "done_reason": "stop"}
        on_chunk(last)
        return 200, last, None

    def fetch(url, timeout):
        fetch_t.append(round(timeout, 2))
        return 200, b'{"buckets": []}'
    t0 = time.time()
    res = P.answer("q", fetch, model="m:1", controls=RS.controls({"num_ctx": 16384}), deadline_s=4.5,
                   stream_post=slow)
    took = time.time() - t0
    ck("AI11 one time limit end to end: the model's timeout_s is what the PC reports, what the question carries and the "
       "lease is built on (the margin covering a 30 s tool read and a minute for the post), and the answer's deadline; "
       "that deadline covers the whole answer -- each model call and each tool read gets only what is left, no call "
       "begins with under MIN_TURN_S left, the answer ends inside its deadline; the page polls up to it",
       '"timeout_s": s["timeout_s"]' in snap_src and Q.LEASE_MARGIN_S >= 30 + 60
       and 'int(job.get("timeout_s") or spec["timeout_s"])' in inspect.getsource(W._ai_job)
       and "deadline_s=timeout" in inspect.getsource(W._ai_job)
       and res["error"] == "deadline" and len(call_t) == 2 and call_t[0] <= 4.5 and call_t[1] < 3.6
       and fetch_t and max(fetch_t) < 3.6 and took < 4.5 and P.MIN_TURN_S >= 1.0
       and "poll_until" in js and "until + 30" in js and hasattr(T, "call"),
       f"LEASE_MARGIN_S {Q.LEASE_MARGIN_S}; calls {call_t}; fetches {fetch_t}; took {took:.2f}; {res.get('error')}")


def _page_checks(ck):
    import ai_queue as Q
    html = open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8").read()
    appjs = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    js = open(os.path.join(_ROOT, "static", "aiask.js"), encoding="utf-8").read()
    tools = html[html.index('<span class="navhead">Tools</span>'):html.index("</nav>", html.index("navhead\">Tools"))]
    page = html[html.index('<div id="tab-ai" class="page hidden">'):html.index("<!-- /tab-ai -->")]
    urls = set(re.findall(r'fetch\("([^"?]+)', js))
    m = re.search(r'id="aiQ"[^>]*maxlength="(\d+)"', page)
    raw_draws = [ln for ln in js.splitlines() if "innerHTML" in ln and ("r.text" in ln or "j.question" in ln)
                 and "h(" not in ln]
    storage = [ln.strip() for ln in js.splitlines() if "localStorage." in ln]
    ck("AI12 the page: one Tools button and one opener; its script calls only /api/ai/ routes; the model list is the "
       "PC's report alone (models not offered disabled with their reason) and the question names the model picked; "
       "the indicator shows the lane's state, free RAM and VRAM, what is loaded and what Vigil runs; every figure "
       "drawn is escaped; removed sentences as a count only; the box keeps the queue's limit; storage guarded; only "
       "the latest question draws, up to poll_until",
       tools.count('data-tab="ai"') == 1 and html.count('data-tab="ai"') == 1
       and "ai: () => { if (typeof initVigilAI === \"function\") initVigilAI();" in appjs   # (the arena card's init after)
       and '<script src="/static/aiask.js' in html and 'id="aiModel"' in page and 'id="aiLight"' in page
       and urls == {"/api/ai/ask", "/api/ai/job", "/api/ai/cancel", "/api/ai/status", "/api/ai/bench"}
       and "drawModels(lane.models || []" in js and '(m.eligible ? "" : " disabled")' in js
       and "model: model" in js and "avail_gb" in js and "free_gb" in js and "lane.activity" in js
       and "h(text)" in js and "h(a.tool)" in js and "h(j.question)" in js and "h(m.why" in js and not raw_draws
       and "Number(r.removed_n)" in js and "r.removed " not in js and "r.removed)" not in js
       and m is not None and int(m.group(1)) == Q.MAX_QUESTION
       and storage and all("try {" in ln and ln.index("try {") < ln.index("localStorage.") for ln in storage)
       and "if (gen !== _gen) return;" in js and "poll_until" in js,
       str((sorted(urls), m and m.group(1), raw_draws, storage)))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
