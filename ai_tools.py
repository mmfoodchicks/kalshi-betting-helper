"""Vigil AI: the fenced tool registry (AI-B of research/reports/vigil_ai_plan.md, 2026-12-08).

The assistant's model (Ollama on the owner's PC) never touches Vigil directly. It names a tool and its arguments in a
JSON shape; this module checks the name against an allowlist, validates every argument against the tool's schema,
runs the call within a per-answer budget, and scrubs the result before the model sees it. The PC worker's token
opens every route on the site, so the assistant's door is deliberately NARROWER than the token: only the READ routes
listed here, by GET, with the parameters listed here.

Rules held by guards (tests/guards_auto_ai.py, AI1-AI5):
  - READ tools only in this release, GET only, each to one fixed route. No route that queues, saves, places or
    changes anything is reachable; COMPUTE tools (enqueueing the owner's existing jobs behind a confirmation card)
    are the next step and get their own level and guard.
  - An unknown tool, an unknown argument, a wrong type, a value off its range or list, or an attempt to override a
    fixed argument is refused with a reason the model can read -- never guessed at.
  - A budget per answer (calls, seconds, bytes); a result over its size cap is refused, not truncated into a lie.
  - The token is added by the executor, outside anything the model sees; results are scrubbed of any key that names
    a credential and of long key-shaped strings before they reach a prompt.
"""
import json
import re
import time
import urllib.parse

READ, COMPUTE = "READ", "COMPUTE"


class ToolError(Exception):
    """A call this registry will not make; its text is shown to the model so it can correct itself."""


def _int(lo, hi, default=None):
    return {"type": "int", "min": lo, "max": hi, "default": default}


def _enum(*vals, default=None):
    return {"type": "enum", "values": vals, "default": default}


def _num(lo, hi, default=None):
    return {"type": "num", "min": lo, "max": hi, "default": default}


# name -> {route, level, desc, params, fixed, max_bytes}. Each route is a GET route in app.py (guard AI1 checks) that
# changes nothing when read. Left out on purpose (an Opus review, 2026-12-08): the raw NFL week board (multi-MB; the
# model's cut saw part of the first game and none of the props -- the pick6_nfl_check workflow is its compact form),
# and /api/nfl/record (reading it grades due games and fetches ESPN: not a read).
TOOLS = {
    "pick6_nfl_check": {
        "route": "/api/nfl/sim", "level": READ, "max_bytes": 6_000_000, "post": "pick6_nfl",
        "desc": "The NFL Pick 6 WORKFLOW: every prop not yet kicked off as an evidence card -- Vigil's figure, the "
                "tested hit rate of calls like it, the deep sim's figure, his record -- each with its weakest point, "
                "and the code's verdict against the break-even.",
        "params": {"week": _int(0, 18, 0)}, "wparams": {"breakeven": _num(1, 99, 57.7)}, "fixed": {}},
    "nba_pick6_list": {
        "route": "/api/pick6/leans", "level": READ, "max_bytes": 3_000_000,
        "desc": "Tonight's NBA Pick 6 leans from the Matchups engine (points, rebounds, assists, threes, PRA).",
        "params": {}, "fixed": {"sport": "nba"}},
    "model_record": {
        "route": "/api/sharp", "level": READ, "max_bytes": 3_000_000,
        "desc": "Every graded prediction bucket against the Kalshi price logged beside it: the live record of each "
                "model against the market.",
        "params": {}, "fixed": {}},
    "matchups_record": {
        "route": "/api/matchups/record", "level": READ, "max_bytes": 3_000_000,
        "desc": "The Matchups prop engine's graded record per stat, engine against Kalshi.",
        "params": {"sport": _enum("nba", "nfl", default="nba")}, "fixed": {}},
    "calibration": {
        "route": "/api/calibration/params", "level": READ, "max_bytes": 2_000_000,
        "desc": "The shared calibration file: each model's fitted calibration and trust weights, and when fitted.",
        "params": {}, "fixed": {}},
    "registered_tests": {
        "route": "/api/research/registry", "level": READ, "max_bytes": 2_000_000,
        "desc": "Every registered (pre-written) test: what it tests, its read date and its status.",
        "params": {}, "fixed": {}},
}

# keys whose values never reach a prompt, whatever a route returns
_SECRET_KEY = re.compile(r"token|secret|app_pass|key_id|cookie|authorization|pass(?:word|wd)|api_?k(?:ey)|"
                         r"private_?k(?:ey)|(?:^|_)auth(?:$|_)|credential|bearer|signature", re.I)
_SECRETISH = re.compile(r"[A-Za-z0-9/+_-]{40,}")


def describe(rules="v1"):
    """The tool list as the model sees it: names, levels, descriptions and parameters -- never a route or a token.
    "v1" is the list every answer was given until 2026-12-09, byte for byte (the frozen arena suites run under it);
    "v2" is compact -- every data tool is READ, so its level goes; each argument is one short text -- and adds Vigil's
    calculator (ai_calc), which is no route: the system prompt's fixed room (ai_reasoning.PROMPT_ROOM_MIN) has to hold
    it beside the largest tool result."""
    out = []
    for name, t in sorted(TOOLS.items()):
        specs = {**t["params"], **t.get("wparams", {})}
        if rules == "v2":
            args = {}
            for k, sp in specs.items():
                rng = "|".join(sp["values"]) if sp["type"] == "enum" else f"{sp['type']} {sp['min']:g}-{sp['max']:g}"
                args[k] = rng + (f", default {sp['default']:g}" if isinstance(sp.get("default"), (int, float))
                                 else f", default {sp['default']}" if sp.get("default") is not None else "")
            # "tool_args", the key a v2 step carries them under (ai_provider.STEP_SCHEMA_V2, step protocol 2)
            out.append(dict({"name": name, "description": t["desc"]}, **({"tool_args": args} if args else {})))
            continue
        out.append({"name": name, "level": t["level"], "description": t["desc"],
                    "parameters": {k: {kk: vv for kk, vv in spec.items() if vv is not None}
                                   for k, spec in specs.items()}})
    if rules == "v2":
        import ai_calc
        out.append(ai_calc.describe())
    return out


def validate(name, args):
    """(tool, clean args) or ToolError naming the first problem."""
    if not isinstance(name, str) or name not in TOOLS:
        raise ToolError(f"there is no tool called {str(name)[:40]!r}; the tools are: {', '.join(sorted(TOOLS))}")
    t = TOOLS[name]
    args = {} if args is None else args
    if not isinstance(args, dict):
        raise ToolError("arguments must be a JSON object")
    specs = {**t["params"], **t.get("wparams", {})}
    for k in args:
        if k in t["fixed"]:
            raise ToolError(f"{name}: {k} is fixed and cannot be set")
        if k not in specs:
            raise ToolError(f"{name}: no argument called {str(k)[:30]!r}")
    clean = {}
    for k, spec in specs.items():
        v = args.get(k, spec.get("default"))
        if v is None:
            raise ToolError(f"{name}: {k} is required")
        if spec["type"] == "int":
            if isinstance(v, bool) or not isinstance(v, int):
                raise ToolError(f"{name}: {k} must be a whole number")
            if not spec["min"] <= v <= spec["max"]:
                raise ToolError(f"{name}: {k} must be {spec['min']}-{spec['max']}")
        elif spec["type"] == "num":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not spec["min"] <= v <= spec["max"]:
                raise ToolError(f"{name}: {k} must be a number from {spec['min']:g} to {spec['max']:g}")
        elif spec["type"] == "enum":
            if v not in spec["values"]:
                raise ToolError(f"{name}: {k} must be one of {', '.join(spec['values'])}")
        clean[k] = v
    clean.update(t["fixed"])
    return t, clean


def scrub(obj, depth=0):
    """A copy of a route's answer with credential-named keys dropped and key-shaped strings replaced."""
    if depth > 40:
        return "<too deep>"
    if isinstance(obj, dict):
        return {k: scrub(v, depth + 1) for k, v in obj.items() if not _SECRET_KEY.search(str(k))}
    if isinstance(obj, list):
        return [scrub(v, depth + 1) for v in obj]
    if isinstance(obj, str):
        return _SECRETISH.sub("<redacted>", obj)
    return obj


class Budget:
    """Per answer: at most `calls` tool calls, `seconds` of tool time and `bytes` read."""

    def __init__(self, calls=6, seconds=90.0, bytes_=12_000_000):
        self.calls, self.seconds, self.bytes = calls, seconds, bytes_
        self.used_calls, self.used_seconds, self.used_bytes = 0, 0.0, 0

    def check(self):
        if self.used_calls >= self.calls:
            raise ToolError(f"the budget of {self.calls} tool calls for one answer is spent")
        if self.used_seconds >= self.seconds:
            raise ToolError(f"the budget of {self.seconds:g} s of tool time for one answer is spent")
        if self.used_bytes >= self.bytes:
            raise ToolError("the data budget for one answer is spent")


def call(name, args, fetch, budget, audit, base_url="", timeout=30.0):
    """Run one validated READ call: `fetch(url, timeout)` -> (status, body bytes) is the PC worker's GET with its
    token (supplied there, never here or in the prompt). Appends one audit row and returns (scrubbed JSON, meta).
    Raises ToolError for anything refused or failed, with a reason the model can read."""
    t, clean = validate(name, args)
    if t["level"] != READ:
        raise ToolError(f"{name} needs the owner's confirmation")
    budget.check()
    url_args = {k: v for k, v in clean.items() if k not in t.get("wparams", {})}
    url = base_url.rstrip("/") + t["route"] + (("?" + urllib.parse.urlencode(url_args)) if url_args else "")
    if timeout is not None and timeout < 1.0:
        raise ToolError("no time is left for another tool read")
    t0 = time.time()
    row = {"tool": name, "args": clean, "route": t["route"], "at": int(t0)}
    try:
        # never longer than 30 s, and never past what is left of the answer's own deadline (the owner: the cap
        # covers the whole attempt, tool reads included)
        status, body = fetch(url, min(30.0, float(timeout if timeout is not None else 30.0)))
    except Exception as e:
        row.update(ok=False, why=type(e).__name__, ms=int(1000 * (time.time() - t0)))
        audit.append(row)
        budget.used_calls += 1
        raise ToolError(f"{name} could not be read ({type(e).__name__})") from None
    dt = time.time() - t0
    budget.used_calls += 1
    budget.used_seconds += dt
    budget.used_bytes += len(body or b"")
    row.update(ms=int(1000 * dt), bytes=len(body or b""), status=status)
    if status != 200:
        row.update(ok=False, why=f"HTTP {status}")
        audit.append(row)
        why = ""
        try:                                # the route's own reason ("simulating the week ... retry shortly")
            j = json.loads((body or b"").decode("utf-8"))
            if isinstance(j, dict):
                why = str(scrub(j.get("error") or j.get("note") or ""))[:200]
        except (ValueError, UnicodeDecodeError):
            why = ""
        raise ToolError(f"{name} answered HTTP {status}" + (f": {why}" if why else ""))
    if len(body or b"") > t["max_bytes"]:
        row.update(ok=False, why="too large")
        audit.append(row)
        raise ToolError(f"{name}'s answer is larger than its {t['max_bytes']:,}-byte cap")
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        row.update(ok=False, why="not JSON")
        audit.append(row)
        raise ToolError(f"{name} did not answer JSON") from None
    data = scrub(data)
    if t.get("post"):                       # a workflow: the code reaches the verdict, the model explains it
        import ai_workflows
        try:
            data = getattr(ai_workflows, t["post"])(data, **{k: clean[k] for k in t.get("wparams", {})})
        except Exception as e:              # an odd payload is a refusal the model reads, never a crash
            import errlog
            errlog.note("AI-workflow", e, path=name)
            row.update(ok=False, why="workflow failed")
            audit.append(row)
            raise ToolError(f"{name}: the workflow could not read this answer ({type(e).__name__})") from None
    row["ok"] = True
    audit.append(row)
    return data, {"tool": name, "fetched_at": int(t0), "ms": row["ms"], "bytes": row["bytes"]}
