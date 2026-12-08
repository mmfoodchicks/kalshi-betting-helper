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
       a time; a result lands only under its own lease, once, within its cap; a lapsed lease FAILS the job (never
       answered twice), a question nobody claimed EXPIRES (the PC off), a cancelled one is never claimed; the page's
       view never shows the lease; finished jobs are dropped after their keep
  AI9  the routes: asking, reading and cancelling refuse a caller on the automation token (the owner's page only); a
       question is queued, read back with the PC's light, claimed and answered only through the PC's token door, a
       wrong lease is refused (409), the page sees the answer and never the lease, a cancelled question is never
       claimed, an unknown id says so
  AI10 the PC's lane: one look claims, answers with the configured model and the page's context, and posts the answer
       under the job's own id and lease; no job is no work; the tools' fetch reads only this site's /api/ paths and
       carries the token in its header (never in the url); pc_loop starts the lane and stops it on an update, and
       `"ai": false` switches it off
  AI11 the lease outlives the answer: LEASE_S covers the answer's deadline, one tool read and the post, and no model
       turn waits past the deadline (an Opus review: a 300 s lease beside a 300 s deadline checked only between turns
       failed every slow answer)
  AI12 the page (Tools > Vigil AI): one nav button and one opener; its script reads and writes only /api/ai/ routes,
       escapes every figure it draws (the answer, the tool names, the question), shows how many sentences were
       removed and never their words, keeps the
       question box to the queue's own limit, guards every browser-storage call, and lets only the latest question's
       polling draw

    python3 tests/guards_auto_ai.py      # exits 1 on any failed check
"""
import json
import os
import re
import sys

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
    no_proxy = (not any(isinstance(h, _ur.ProxyHandler) for h in P._OPENER.handlers)
                and any(isinstance(h, _ur.ProxyHandler) for h in _ur.build_opener().handlers))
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
       and res["removed"] == ["It is a 91% lock."] and len(res["audit"]) == 1 and res["audit"][0]["tool"] == "pick6_nfl_check"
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
    try:
        t = 1_800_000_000.0
        empty = Q.ask("  ", now=t)[0] is None
        long_ = Q.ask("x" * (Q.MAX_QUESTION + 1), now=t)[0] is None
        ids = [Q.ask(f"q{i}", {"page": "nfl"}, now=t + i)[0] for i in range(Q.MAX_QUEUED)]
        sixth = Q.ask("one too many", now=t + 9)
        c1 = Q.claim("pc", now=t + 10)
        c_busy = Q.claim("pc", now=t + 11)
        wrong = Q.finish(c1["id"], "not-the-lease", {"text": "x"}, now=t + 12)
        big = Q.finish(c1["id"], c1["lease"], {"text": "x" * (Q.MAX_RESULT_BYTES + 10)}, now=t + 12)
        ok = Q.finish(c1["id"], c1["lease"], {"text": "an answer", "error": None}, now=t + 13)
        again = Q.finish(c1["id"], c1["lease"], {"text": "twice"}, now=t + 14)
        view = Q.get(c1["id"], now=t + 15)
        cancelled = Q.cancel(ids[1], now=t + 16)
        c2 = Q.claim("pc", now=t + 17)                      # ids[1] cancelled: the next waiting one is ids[2]
        lapsed = Q.get(c2["id"], now=t + 17 + Q.LEASE_S + 1)
        late = Q.finish(c2["id"], c2["lease"], {"text": "late"}, now=t + 17 + Q.LEASE_S + 2)
        expired = Q.get(ids[4], now=t + 4 + Q.QUEUE_TTL_S + 1)
        gone = Q.get(c1["id"], now=t + 13 + Q.KEEP_S + 1)
        # the PC asks every five seconds: a look with nothing waiting and nothing to sweep leaves the file untouched
        s0 = os.stat(Q._path())
        idle_claims = [Q.claim("pc", now=t + 13 + Q.KEEP_S + 1) for _ in range(3)]
        idle_get = Q.get(ids[4], now=t + 13 + Q.KEEP_S + 1)
        s1 = os.stat(Q._path())
        quiet = (idle_claims == [None, None, None] and idle_get is not None
                 and (s0.st_ino, s0.st_mtime_ns) == (s1.st_ino, s1.st_mtime_ns))
    finally:
        if saved is None:
            os.environ.pop("VIGIL_AI_QUEUE_DIR", None)
        else:
            os.environ["VIGIL_AI_QUEUE_DIR"] = saved
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AI8 the queue refuses an empty, over-long or sixth waiting question; the PC claims the oldest, one at a time; "
       "a result lands only under its own lease, once, within its cap; a lapsed lease fails the job and a late result "
       "is refused; an unclaimed question expires; a cancelled one is never claimed; the page never sees the lease; "
       "finished jobs drop after their keep; a look that changes nothing never rewrites the file",
       empty and long_ and all(ids) and sixth[0] is None and c1["id"] == ids[0] and c_busy is None
       and wrong[0] is False and big[0] is False and ok == (True, None) and again[0] is False
       and view["status"] == "done" and view["result"]["text"] == "an answer" and "lease" not in view
       and cancelled and c2["id"] == ids[2] and lapsed["status"] == "failed" and late[0] is False
       and expired["status"] == "expired" and "off" in expired["error"] and gone is None and quiet,
       str((sixth, c1, c_busy, wrong, big, ok, again, view, c2, lapsed, late, expired, gone, quiet)))


def _route_checks(ck):
    import shutil
    import tempfile
    import app as AP
    tmp = tempfile.mkdtemp(prefix="aiq_routes_")
    saved_dir = os.environ.get("VIGIL_AI_QUEUE_DIR")
    saved = (AP._SIM_TOKEN, AP._pc_note_seen)
    os.environ["VIGIL_AI_QUEUE_DIR"] = tmp
    AP._SIM_TOKEN, AP._pc_note_seen = "guard-token", (lambda *a, **k: None)
    try:
        c = AP.app.test_client()
        tok = {"X-Sim-Token": "guard-token"}
        ask_tok = c.post("/api/ai/ask", json={"question": "q"}, headers=tok)
        ask_bad = c.post("/api/ai/ask", json={"question": "  "})
        ask_form = c.post("/api/ai/ask", data='{"question": "q"}', content_type="text/plain")
        ask = c.post("/api/ai/ask", json={"question": "Which Pick 6 props clear?", "context": {"page": "nfl"}})
        jid = (ask.get_json() or {}).get("id")
        job_tok = c.get(f"/api/ai/job?id={jid}", headers=tok)
        queued = c.get(f"/api/ai/job?id={jid}").get_json() or {}
        claim_bad = c.post("/api/pc/ai/claim", headers={"X-Sim-Token": "wrong"})
        claim = (c.post("/api/pc/ai/claim", headers=tok).get_json() or {}).get("job") or {}
        res_wrong = c.post("/api/pc/ai/result", headers=tok,
                           json={"id": jid, "lease": "not-it", "result": {"text": "x"}})
        res_noauth = c.post("/api/pc/ai/result", json={"id": jid, "lease": claim.get("lease"), "result": {"text": "x"}})
        res_ok = c.post("/api/pc/ai/result", headers=tok,
                        json={"id": jid, "lease": claim.get("lease"), "result": {
                            "text": "Nothing clears.", "removed": ["It is a 91% lock."], "error": None}})
        done = c.get(f"/api/ai/job?id={jid}").get_json() or {}
        jid2 = (c.post("/api/ai/ask", json={"question": "second"}).get_json() or {}).get("id")
        can_tok = c.post("/api/ai/cancel", json={"id": jid2}, headers=tok)
        can_form = c.post("/api/ai/cancel", data='{"id": "%s"}' % jid2, content_type="text/plain")
        can = c.post("/api/ai/cancel", json={"id": jid2}).get_json() or {}
        after = (c.post("/api/pc/ai/claim", headers=tok).get_json() or {})
        unknown = c.get("/api/ai/job?id=doesnotexist").get_json() or {}
    finally:
        AP._SIM_TOKEN, AP._pc_note_seen = saved
        if saved_dir is None:
            os.environ.pop("VIGIL_AI_QUEUE_DIR", None)
        else:
            os.environ["VIGIL_AI_QUEUE_DIR"] = saved_dir
        shutil.rmtree(tmp, ignore_errors=True)
    ck("AI9 the routes: asking, reading and cancelling refuse the automation token (403); an empty question is refused "
       "(400); the page's two writes take JSON only (a text/plain cross-site form is 415); a question is queued and "
       "read back with the PC's light; only the PC's token claims it and posts its answer, a wrong lease is refused "
       "(409); the page sees the answer and how many sentences were removed -- never their words -- and never the "
       "lease; a cancelled question is never claimed; an unknown id says so",
       ask_tok.status_code == 403 and ask_bad.status_code == 400 and ask.status_code == 200 and bool(jid)
       and ask_form.status_code == 415 and can_form.status_code == 415
       and (done.get("result") or {}).get("removed_n") == 1 and "removed" not in (done.get("result") or {})
       and "91%" not in json.dumps(done)
       and job_tok.status_code == 403 and queued.get("status") == "queued" and "pc" in queued
       and claim_bad.status_code == 403 and claim.get("id") == jid and claim.get("context") == {"page": "nfl"}
       and res_wrong.status_code == 409 and res_noauth.status_code == 403 and res_ok.status_code == 200
       and done.get("status") == "done" and (done.get("result") or {}).get("text") == "Nothing clears."
       and "lease" not in done and "worker" not in done and can_tok.status_code == 403 and can.get("ok") is True
       and after.get("job") is None and unknown.get("status") == "unknown",
       str((ask_tok.status_code, ask_bad.status_code, queued, claim, res_wrong.status_code, res_noauth.status_code,
            res_ok.status_code, done, can, after, unknown)))


def _lane_checks(ck):
    import inspect
    import ai_provider as P
    import ai_queue as Q
    import pc_loop as L
    import pc_worker as W
    posted, seen = [], {}

    def claim():
        return {"job": {"id": "abc123", "lease": "L1", "question": "Which clear?", "context": {"page": "nfl"}}}

    def answer(q, fetch, model=None, context=None):
        seen.update(q=q, model=model, context=context, fetch=fetch)
        return {"text": "Nothing clears.", "removed": [], "audit": [], "turns": 1, "model": model, "ms": 1200,
                "error": None}
    free = (lambda: None)
    did = W.ai_step("http://srv.example", "TOK", "qwen3.5:9b", claim=claim, answer=answer,
                    post=lambda b: posted.append(json.loads(b.decode("utf-8"))), busy=free)
    idle = W.ai_step("http://srv.example", "TOK", "m", claim=lambda: {"job": None},
                     answer=lambda *a, **k: posted.append("ran") or {}, post=lambda b: posted.append("posted"),
                     busy=free)
    claimed_busy = []
    held = W.ai_step("http://srv.example", "TOK", "m", claim=lambda: claimed_busy.append(1) or claim(),
                     answer=answer, post=lambda b: posted.append("posted"),
                     busy=lambda: "the cycle is building (classic board 157066)")
    real_busy = W._br_busy(task="classic board 157066") and not W._br_busy(task="nightly sims")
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
    ck("AI10 the PC's lane: one look claims the question, answers it with the configured model and the page's "
       "context, and posts the answer under the job's own id and lease; no job is no work; nothing is claimed while the "
       "cycle builds a board (the plan's 7b); the tools' fetch reads only this site's /api/ paths with the token in "
       "its header, never the url, and never follows a redirect; pc_loop starts the lane and stops it on an update; "
       "'\"ai\": false' switches it off",
       did is True and posted[:1] == [{"id": "abc123", "lease": "L1", "result": {
           "text": "Nothing clears.", "removed": [], "audit": [], "turns": 1, "model": "qwen3.5:9b", "ms": 1200,
           "error": None}}] and seen.get("model") == "qwen3.5:9b" and seen.get("context") == {"page": "nfl"}
       and idle is False and held is False and claimed_busy == [] and real_busy and no_redirect
       and len(posted) == 1 and all(fenced) and fence_opened == [] and st == 200
       and body == b'{"ok": 1}'
       and got.get("url") == "http://srv.example/api/sharp?x=1" and got.get("tok") == "TOK"
       and "TOK" not in got.get("url", "")
       and "threading.Thread(target=_ai_lane" in loop_src and "_stop_ai()" in inspect.getsource(L.main)
       and '_cfg_value("ai") is False' in inspect.getsource(W.ai_main) and '"--ai"' in inspect.getsource(W),
       str((did, idle, held, claimed_busy, real_busy, no_redirect, posted, seen.get("model"), fenced, fence_opened,
            got)))
    ck("AI11 the lease outlives the answer: LEASE_S covers the answer's deadline, one tool read (30 s) and a minute "
       "for the post; and the loop clamps every model turn's wait to what is left of the deadline (AI6 measures it)",
       Q.LEASE_S >= P.DEADLINE_S + 30 + 60
       and "timeout=max(5.0, min(180.0, deadline_s - elapsed))" in inspect.getsource(P.answer),
       f"LEASE_S {Q.LEASE_S} DEADLINE_S {P.DEADLINE_S}")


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
    ck("AI12 the page: one Tools button and one opener; its script calls only /api/ai/ask, /api/ai/job and "
       "/api/ai/cancel, escapes the answer, the tools and the question (h()), shows the removed COUNT only, holds the box to "
       "the queue's own limit, wraps every storage call in try, and only the latest question's polling draws (_gen)",
       tools.count('data-tab="ai"') == 1 and html.count('data-tab="ai"') == 1
       and "ai: () => { if (typeof initVigilAI === \"function\") initVigilAI(); }," in appjs
       and '<script src="/static/aiask.js' in html
       and urls == {"/api/ai/ask", "/api/ai/job", "/api/ai/cancel"}
       and "h(text)" in js and "h(a.tool)" in js and "h(j.question)" in js and not raw_draws
       and "Number(r.removed_n)" in js and "r.removed " not in js and "r.removed)" not in js
       and m is not None and int(m.group(1)) == Q.MAX_QUESTION
       and storage and all("try {" in ln and ln.index("try {") < ln.index("localStorage.") for ln in storage)
       and "if (gen !== _gen) return;" in js,
       str((sorted(urls), m and m.group(1), raw_draws, storage)))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
