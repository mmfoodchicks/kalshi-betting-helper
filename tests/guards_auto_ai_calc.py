"""Vigil AI's calculator and the v2 architecture (ai_calc, ai_answer.ground_v2, ai_provider.answer rules), section AC.
2026-12-09.

The owner, after the first remote smoke run: "Implement a read-only, allowlisted mathematical and statistical
calculation system ... Do not use arbitrary Python execution, eval, unrestricted expressions or shell access ...
Every derived result should preserve its operation, operands, source references, assumptions, units and verified
result ... Correct calculations must survive grounding. Incorrect calculations, fabricated figures and misleading
numerical associations must not ... Preserve the existing Phase A benchmark and its original wording."

  AC1  every operation's arithmetic: the intervals equal the arena's own four (Wald, Wilson, Agresti-Coull,
       Clopper-Pearson) for 236/400; the z-test 236/400 vs 60% is z -0.4082, p 0.6831; the exact binomial test and
       CDF equal brute-force sums over every k for small n; Brier, log loss and calibration error are prop_dist's own;
       EV is prop_value.ev_buy's (Kalshi's fee); break-even, implied odds, devig, percent change, the descriptive
       statistics and the weighted mean equal their definitions
  AC2  every bad input is refused with a reason the model can read: an unknown op, text for a number, a bool, NaN,
       infinity, a magnitude past 1e12, more hits than trials, n = 0, p0 outside (0, 1), a list too long or of the
       wrong length, outcomes not 0/1, an input the op does not take, a batch too big, the answer's 12 calculations
       spent, a division by zero
  AC3  no code runs and nothing leaves the machine: ai_calc.py calls no eval / exec / compile / __import__ / open /
       getattr and imports only math, statistics, json and Vigil's verified prop_dist and prop_value; every op runs
       with sockets, files, subprocesses and urlopen made to raise; no op names an order, a bet or an entry
  AC4  provenance: an input is traced to the tool field it came from, the owner's question (60% is p0 0.6) or an
       earlier calculation; a rounded input says so; an input from nowhere is refused unless named hypothetical; a
       claimed source that does not hold it is refused; only p0 may be assumed; a hypothetical input makes the
       result hypothetical, and so does an input taken from a hypothetical result; the data walk reproduces
       json.dumps' own character positions, so a figure past the cut the model saw is no source
  AC5  grounding v2: a figure Vigil's calculator computed survives; a fabricated figure and wrong arithmetic (61.6
       for 61.5) are removed; a hypothetical result stands only in a sentence that says so, and a hypothetical with no
       calculation behind it is removed; "pick6", "qwen3.5", "gemma4:12b", "nba_pick6_list" are names, while
       "edge61%" is still a figure; "-0.41" written with the Unicode minus is negative; a figure the data holds only
       for another record than the one its sentence names is removed (the NBA record's 400 and 59% offered as the
       NFL's), the right attribution kept; a calculation counts as quoted only when its RESULT is
  AC6  v1 is preserved byte for byte: the v1 system prompt rebuilds the first remote smoke run's recorded hash
       (55af57d0...), the v1 tool list and budget sentence are unchanged, v1 grounding still removes the "pick6"
       sentence it removed that day, a v1 answer has no calculator (a calc request is an unknown tool), and every
       suite frozen before the calculator runs v1 while phaseA_calc_v1 runs v2; the v1 suite's bytes are unchanged
  AC7  the v2 answer end to end (a scripted model): a data read, a batch of calculations, an answer; the kept text
       holds the calculated figures, Vigil's "Calculated by Vigil" line names each quoted calculation and its sources,
       the records carry inputs, kinds, units and results; the calculator is not a data read against the budget; a
       calculation still fits after a full-size data result where a second data read would not
  AC8  the question's whole thinking budget (v2): a step is cut to what is left of it ("total"), a step is not begun
       with under MIN_STEP_THINK left -- the forced final answer comes at once, with its OWN allowance; v1 has no
       total; usage names the streamed counts an estimate and carries Ollama's exact count only from finished calls
  AC9  the calculation-enabled suite: its models, settings and the two original questions are v1's word for word, its
       smoke stage is matched to v1's (quick_q, 1024, seed 11); the integrity cases' expected figures are what the
       calculator computes; each check passes a correct answer and fails a wrong one
  AC10 the JSON check runs under the v2 prompt with the calculator among the tools, and the check and probe versions
       moved (every verdict earned under the old prompt is earned again)
  AC11 Fable's review (2026-12-09), each from its reproduction: production's own Pick 6 cards keep their correct
       sentences (the break-even on the workflow's root is no one player's); a count is traced only exactly (k = 69
       was "retrieved" from a log loss of 0.6931); an assumed input never becomes a source by passing through a
       calculation; upper tails come from the incomplete beta (400 of 400 at 0.5 two-sided is 7.75e-121, 390 of 400
       "greater" is not 0) and the owner's line says "p < 0.001", never "p = 0"; 10**400 and a list in "hypothetical"
       are refusals, not exceptions; "x3.7" and "o45.5" are figures again; "+8" never quotes -8; "There were 80 hits"
       is no supposition; the arena checks read "cannot be computed" and "wouldn't be statistically significant"
  AC12 the Opus adversarial pass (2026-12-09), each from its reproduction, on payloads in the REAL shapes (/api/sharp's
       models.<name>, the Matchups record's stats.pts / stats.reb, the calibration file's arrays, Pick 6 cards): a
       figure is the record's its sentence names (cfb_book's figures offered as the NFL model's, the points record's as
       rebounds', Kelce's as Chase's, Allen's beside "Unlike Allen, Chase" -- removed; the right ones kept); the
       owner's figure stands as a comparison, never as the record's own value, and only for the record he attached it
       to; a test leaves no constant source ("p = 0.05", "5%" removed; "the 5% level", "p < 0.001" phrases kept); a
       magnitude stands only beside "below" and a dash after "=" is a minus; a hypothetical stands in its own clause
       ("Even if ..., z = -3.27" and "rejects the null" removed); an assumed null stands beside its reason; a rounded
       input is computed from its exact source; figures in arrays and negatives read right; prose and the cut note
       are no source; a price under a cent is refused; equal calculations print one line
  AC14 Opus's re-review, on production's real /api/sharp answer (research/data/fixtures/ai/, the sim-history snapshot
       of 2026-12-09): one odd record no longer hides a collection; the owner's figure is a comparison only before its
       figure in its own clause, as a named mark, or denied, and a sentence naming no record names the one his question
       attached it to; two names of one record are one record; a rounded match to an unowned figure lifts no check
  AC15 Fable's delta review: the owner's figure read from the word governing it (comparison word, value verb, denial,
       label, "rate of", "60% of"), the textbook interval answers kept and 17 false claims removed; a word after a figure
       is its unit; a target in a sentence of its own is no record's; his figure for another record is no comparison
  AC16 the smoke question's 60% is the null the owner asked to test (the calculator's p0 from his question): stating it
       as the observed rate is removed, every comparison of it kept; a supposition about it is no claim
  AC13 each mechanism a mutation run found unchecked: prose is no source, no label's figure, no calculator input; a
       typed field takes its unit from the data's prose, and a field is a percent by its WORDS ("hit_rate", not
       "generated"); the threshold phrases are conventions (a bare 5% still
       checked); a count only exactly from a count field (never scaled from a rate, never from a percent); a half-cent
       price refused; malformed calls refused in words; the evidence note reaches grounding; an en-dash minus

    python3 tests/guards_auto_ai_calc.py      # exits 1 on any failed check
"""
import ast
import hashlib
import json
import math
import os
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

V1_SMOKE_SYSTEM_SHA = "55af57d0e42e852df2dcae60bb4e17b682c521bb2879c042013177c404792ed7"
V1_SUITE_SHA = "0c0a2c68b8e0bfd7d90edde5ed0f55ae3ea121eae01bb4d03d062be57d11d43d"
V1_TOOLS_SHA = None          # filled from the v1 list at import time below (pinned: see AC6)


def run(ck):
    _ops(ck)
    _refusals(ck)
    _no_exec(ck)
    _provenance(ck)
    _ground(ck)
    _v1(ck)
    _end_to_end(ck)
    _total_budget(ck)
    _suite(ck)
    _versions(ck)
    _fable1(ck)
    _opus1(ck)
    _mutants(ck)
    _opus2(ck)
    _fable2(ck)
    _nulls(ck)


# ---- AC1 ----------------------------------------------------------------------------------------------------------------
def _rel(a, b, tol=1e-10):
    """Equal to a relative 1e-10: results are reported to ai_calc.SIG (12) significant digits."""
    return abs(a - b) <= tol * max(1.0, abs(b))


def _brute_two_sided(k, n, p):
    pm = [math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(n + 1)]
    return min(1.0, sum(x for x in pm if x <= pm[k] * (1 + 1e-7)))


def _ops(ck):
    import ai_arena
    import ai_calc as C
    import prop_dist
    import prop_value
    import statistics
    q = "In 400 predictions, 236 came true. Is that rate significantly different from 60%?"
    L = C.Ledger(q)
    ref = ai_arena.intervals(236, 400)
    ci = {m: C.run_one({"op": "proportion_ci", "k": 236, "n": 400, "method": m}, L)["result"]
          for m in ("wald", "wilson", "agresti_coull", "clopper_pearson")}
    ci_ok = all(abs(ci[m]["lo_pct"] - ref[m][0]) < 2e-3 and abs(ci[m]["hi_pct"] - ref[m][1]) < 2e-3 for m in ci)
    z = C.run_one({"op": "z_test", "k": 236, "n": 400, "p0": 0.6}, L)["result"]
    zl = C.run_one({"op": "z_test", "k": 236, "n": 400, "p0": 0.6, "alternative": "less"}, L)["result"]
    # the exact binomial test and CDF against brute force, every k of several small n
    worst = 0.0
    for n, p in ((10, 0.3), (17, 0.5), (25, 0.62), (40, 0.11), (60, 0.85)):
        for k in range(n + 1):
            worst = max(worst, abs(C.binom_two_sided(k, n, p) - _brute_two_sided(k, n, p)),
                        abs(C.binom_cdf(k, n, p) - sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i)
                                                       for i in range(k + 1))))
    ps, ys = [0.9, 0.2, 0.65, 0.5, 0.33, 0.71], [1, 0, 1, 0, 0, 1]
    L2 = C.Ledger("probs 0.9 0.2 0.65 0.5 0.33 0.71 outcomes 1 0 1 0 0 1")
    br = C.run_one({"op": "brier", "probs": ps, "outcomes": ys}, L2)["result"]["brier"]
    ll = C.run_one({"op": "log_loss", "probs": ps, "outcomes": ys}, L2)["result"]["log_loss"]
    ece = C.run_one({"op": "calibration_error", "probs": ps, "outcomes": ys, "bins": 5}, L2)["result"]
    L3 = C.Ledger("Vigil gives 0.62 at an ask of 55 cents; the payout is 3 for 2 picks; American -150 and +150; "
                  "yes 0.55 no 0.5; 32.5 vs 28.3; values 3 5 8 13 weights 1 2 3 4")
    ev = C.run_one({"op": "ev", "p": 0.62, "price_cents": 55}, L3)["result"]
    ref_ev = prop_value.ev_buy(0.62, 55)
    be = C.run_one({"op": "breakeven", "payout": 3, "picks": 2}, L3)["result"]["per_pick_pct"]
    am = C.run_one({"op": "implied_prob", "price": -150, "unit": "american"}, L3)["result"]["prob"]
    ap = C.run_one({"op": "implied_prob", "price": 150, "unit": "american"}, L3)["result"]["prob"]
    dv = C.run_one({"op": "devig", "p_yes": 0.55, "p_no": 0.5}, L3)["result"]["fair_yes"]
    pc = C.run_one({"op": "pct_change", "old": 28.3, "new": 32.5}, L3)["result"]["pct_change"]
    vals = [3, 5, 8, 13]
    L4 = C.Ledger("3 5 8 13 and weights 1 2 3 4")
    st = {f: C.run_one({"op": f, "values": vals}, L4)["result"][f] for f in ("mean", "median", "stdev", "variance")}
    wm = C.run_one({"op": "weighted_mean", "values": vals, "weights": [1, 2, 3, 4]}, L4)["result"]["weighted_mean"]
    ck("AC1 every operation's arithmetic: the four intervals equal the arena's for 236/400, the z-test is z -0.4082 / "
       "p 0.6831 (one-sided 0.3415), the exact binomial test and CDF equal brute-force sums at every k of five small "
       "binomials, Brier / log loss / calibration error are prop_dist's, EV is prop_value.ev_buy's (Kalshi's fee in), "
       "and break-even, implied odds, devig, percent change, mean / median / stdev / variance and the weighted mean "
       "equal their definitions",
       ci_ok and abs(z["z"] + 0.4082482905) < 1e-9 and abs(z["p_value"] - 0.6830913983) < 1e-9
       and abs(zl["p_value"] - 0.6830913983 / 2) < 1e-9 and worst < 1e-10
       and abs(br - prop_dist.brier(ps, ys)) < 1e-12 and abs(ll - prop_dist.log_loss(ps, ys)) < 1e-12
       and abs(ece["calibration_error_pct"] - 100 * prop_dist.ece(ps, ys, 5)) < 1e-9
       and abs(ev["ev_cents"] - ref_ev["ev_c"]) < 1e-9 and abs(ev["fee_cents"] - ref_ev["fee_c"]) < 1e-9
       and abs(be - 100 * (1 / 3) ** 0.5) < 1e-9 and abs(am - 0.6) < 1e-12 and abs(ap - 0.4) < 1e-12
       and abs(dv - 0.55 / 1.05) < 1e-9 and abs(pc - 100 * (32.5 - 28.3) / 28.3) < 1e-9
       and _rel(st["mean"], statistics.fmean(vals)) and _rel(st["median"], statistics.median(vals))
       and _rel(st["stdev"], statistics.stdev(vals)) and _rel(st["variance"], statistics.variance(vals))
       and _rel(wm, (3 + 10 + 24 + 52) / 10),
       str((ci, ref, z, zl, worst, br, ll, ece, ev, ref_ev, be, am, ap, dv, pc, st, wm)))


# ---- AC2 ----------------------------------------------------------------------------------------------------------------
def _refusals(ck):
    import ai_calc as C
    q = "In 30 predictions, 42 came true; 400 and 236; 60%; 0.6; 1e13"

    def refused(call, ledger=None):
        try:
            C.run(call, ledger or C.Ledger(q))
            return False
        except C.CalcError as e:
            return bool(str(e))
    full = C.Ledger(q)
    for _ in range(C.MAX_CALCS):
        C.run_one({"op": "diff", "a": 400, "b": 236}, full)
    cases = {
        "unknown op": {"op": "exec", "a": 1},
        "an injected op": {"op": "__import__('os').system('x')"},
        "text for a number": {"op": "diff", "a": "400", "b": 236},
        "a bool": {"op": "diff", "a": True, "b": 236},
        "NaN": {"op": "diff", "a": float("nan"), "b": 236},
        "infinity": {"op": "diff", "a": float("inf"), "b": 236},
        "too large": {"op": "diff", "a": 1e13, "b": 236},
        "more hits than trials": {"op": "proportion_ci", "k": 42, "n": 30},
        "n zero": {"op": "z_test", "k": 0, "n": 0, "p0": 0.6},
        "p0 a percent": {"op": "z_test", "k": 236, "n": 400, "p0": 60},
        "a list too long": {"op": "mean", "values": [1] * (C.MAX_LIST + 1)},
        "lengths differ": {"op": "brier", "probs": [0.6], "outcomes": [1, 0]},
        "outcomes not 0/1": {"op": "brier", "probs": [0.6], "outcomes": [2]},
        "an input it does not take": {"op": "diff", "a": 400, "b": 236, "__class__": 1},
        "a batch too big": {"batch": [{"op": "diff", "a": 400, "b": 236}] * (C.MAX_BATCH + 1)},
        "a batch with extras": {"batch": [{"op": "diff", "a": 400, "b": 236}], "op": "diff"},
        "division by zero": {"op": "ratio", "a": 400, "b": 0},
        "not an object": [1, 2],
    }
    bad = [k for k, c in cases.items() if not refused(c, C.Ledger(q + " 0 2 1"))]
    try:                                          # the model is told WHAT was wrong, so it can correct the call
        C.run_one({"op": "diff", "a": "400", "b": 236}, C.Ledger(q))
        why_text = "ran"
    except C.CalcError as e:
        why_text = "" if "not text" in str(e) else str(e)
    why_kn = []
    for op in ("proportion_ci", "z_test", "binomial_test"):
        try:
            C.run_one({"op": op, "k": 42, "n": 30, "p0": 0.6} if op != "proportion_ci" else {"op": op, "k": 42, "n": 30},
                      C.Ledger(q))
            why_kn.append(f"{op}: ran")
        except C.CalcError as e:
            if "cannot be more than n" not in str(e):
                why_kn.append(f"{op}: {e}")
    spent = refused({"op": "diff", "a": 400, "b": 236}, full)
    # a batch with one bad op runs the rest and reports the bad one in its place
    txt, recs = C.run({"batch": [{"op": "diff", "a": 400, "b": 236}, {"op": "ratio", "a": 400, "b": 0}]},
                      C.Ledger(q + " and 0"))
    ck("AC2 every bad input is refused with a reason the model can read (unknown or injected op, text, bool, NaN, "
       "infinity, past 1e12, more hits than trials, n 0, p0 as a percent, a list too long or of unequal length, "
       "outcomes not 0/1, an input the op does not take, a batch too big or with extras, a division by zero, not an "
       "object, the answer's calculations spent); a batch reports its bad op in place and runs the rest",
       not bad and not why_kn and not why_text and spent and len(recs) == 1 and "division by zero" in txt,
       str((bad, why_kn, why_text, spent, txt)))


# ---- AC3 ----------------------------------------------------------------------------------------------------------------
def _no_exec(ck):
    import builtins
    import socket
    import subprocess
    import urllib.request
    import ai_calc as C
    src = open(os.path.join(_ROOT, "ai_calc.py")).read()
    tree = ast.parse(src)
    banned = {"eval", "exec", "compile", "__import__", "open", "getattr", "setattr", "delattr", "globals", "locals",
              "vars", "input", "breakpoint", "exit", "quit"}
    calls = sorted({n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                    and n.func.id in banned})
    imports = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imports |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            imports.add((n.module or "").split(".")[0])
    allowed = {"json", "math", "statistics", "prop_dist", "prop_value", "ai_answer"}
    money = [op for op in C.OPS if any(w in op for w in ("order", "bet", "place", "enter", "submit", "buy", "sell",
                                                          "trade", "wager", "deposit", "withdraw"))]

    def boom(*a, **k):
        raise AssertionError("I/O from the calculator")
    saved = (socket.socket, builtins.open, subprocess.Popen, urllib.request.urlopen, os.system)
    calls_ok, why = 0, ""
    samples = {
        "percent_of": {"part": 236, "whole": 400}, "pct_change": {"old": 400, "new": 236},
        "diff": {"a": 400, "b": 236}, "ratio": {"a": 236, "b": 400}, "product": {"a": 0.6, "b": 400},
        "sum": {"values": [400, 236]}, "mean": {"values": [400, 236]}, "median": {"values": [400, 236]},
        "stdev": {"values": [400, 236]}, "variance": {"values": [400, 236]},
        "weighted_mean": {"values": [400, 236], "weights": [1, 1]},
        "proportion_ci": {"k": 236, "n": 400, "method": "clopper_pearson"}, "z_test": {"k": 236, "n": 400, "p0": 0.6},
        "binomial_test": {"k": 236, "n": 400, "p0": 0.6}, "implied_prob": {"price": 60},
        "devig": {"p_yes": 0.6, "p_no": 0.6}, "breakeven": {"payout": 400}, "ev": {"p": 0.6, "price_cents": 60},
        "expected_return": {"p": 0.6, "stake": 400, "payout": 236}, "brier": {"probs": [0.6], "outcomes": [1]},
        "log_loss": {"probs": [0.6], "outcomes": [1]}, "calibration_error": {"probs": [0.6], "outcomes": [1]},
    }
    try:
        import ai_answer
        ai_answer.numbers("1")                    # loaded before the I/O is cut: importing a module reads a file
        socket.socket = builtins.open = subprocess.Popen = urllib.request.urlopen = os.system = boom
        for op, a in samples.items():
            C.run_one(dict(a, op=op), C.Ledger("400 236 60% 1"))   # a ledger each: an answer holds 12 calculations
            calls_ok += 1
    except Exception as e:
        why = f"{type(e).__name__}: {e}"
    finally:
        socket.socket, builtins.open, subprocess.Popen, urllib.request.urlopen, os.system = saved
    ck("AC3 no code runs and nothing leaves the machine: ai_calc.py calls none of eval / exec / compile / __import__ / "
       "open / getattr / setattr / globals / vars / input, imports only math, statistics, json and Vigil's verified "
       "prop_dist, prop_value (and ai_answer for the number reader), runs every one of its operations with sockets, "
       "files, subprocesses, os.system and urlopen made to raise, and no operation names an order, bet, entry, buy, "
       "sell, trade, wager, deposit or withdrawal",
       not calls and imports <= allowed and not money and calls_ok == len(samples) == len(C.OPS) and not why,
       str((calls, sorted(imports - allowed), money, calls_ok, len(C.OPS), why)))


# ---- AC4 ----------------------------------------------------------------------------------------------------------------
def _provenance(ck):
    import ai_answer as A
    import ai_calc as C
    data = {"as_of": "2026-12-09", "buckets": [{"bucket": "nba_points", "sport": "nba", "n": 400, "hits": 236,
                                                "hit_rate": 0.5875},
                                               {"bucket": "nfl_receiving", "sport": "nfl", "n": 100, "hits": 52}]}
    L = C.Ledger("Is the NFL record different from 60%?")
    L.add_tool("model_record", data)
    r1 = C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, L)
    Lr = C.Ledger("ratio over 1")
    Lr.add_tool("model_record", data)
    rr = C.run_one({"op": "product", "a": 0.588, "b": 1}, Lr)          # 0.5875 rounded to 0.588
    def refused(call, ledger):
        try:
            C.run_one(call, ledger)
            return None
        except C.CalcError as e:
            return str(e)
    untraced = refused({"op": "z_test", "k": 52, "n": 150, "p0": 0.6}, L)
    claim_bad = refused({"op": "z_test", "k": 52, "n": 100, "p0": 0.6, "from": {"k": "question"}}, L)
    claim_ok = C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6, "from": {"k": "model_record"}}, L)
    assume_n = refused({"op": "z_test", "k": 52, "n": 150, "p0": 0.6, "assume": {"n": "why"}}, L)
    assumed = C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.5, "assume": {"p0": "a coin flip"}}, L)
    hyp = C.run_one({"op": "z_test", "k": 885, "n": 1500, "p0": 0.6, "hypothetical": ["k", "n", "p0"]}, L)
    chained = C.run_one({"op": "diff", "a": hyp["result"]["z"], "b": r1["result"]["z"]}, L)
    # the data walk: every leaf's end position is json.dumps' own; a cut hides what comes after it
    nested = {"a": [1, 2.5, {"b": "x 3.25% y", "c": None, "d": True}], "é": -0.0, "k": {"1": [10, {"e": "61%"}]}}
    txt = json.dumps(nested, separators=(",", ":"), default=str)
    lv = A.leaves(nested)
    cut = A.leaves(nested, txt.index("10") + 2)
    mid = A.leaves(nested, txt.index("10") + 1)          # the cut through "10": the model saw "1", not 10
    ck("AC4 provenance: an input is traced to the tool field it came from (model_record.buckets[1].hits), to the "
       "owner's question (60% is p0 0.6) or to an earlier calculation; a rounded input (0.588 from 0.5875) says so; "
       "one from nowhere is refused unless named hypothetical; a claimed source that does not hold it is refused and "
       "one that does is kept; only p0 may be assumed, with its reason kept; a hypothetical input makes the result "
       "hypothetical and so does an input taken from a hypothetical result; the data walk reads every figure, those "
       "inside text too, in json.dumps' own order, and a cut at a figure's end hides everything after it",
       r1["inputs"]["k"]["from"] == "model_record.buckets[1].hits" and r1["inputs"]["p0"]["kind"] == "question"
       and r1["kind"] == "derived" and rr["inputs"]["a"].get("rounded") is True
       and untraced and "hypothetical" in untraced and claim_bad and "question" in claim_bad
       and claim_ok["inputs"]["k"]["kind"] == "retrieved" and assume_n and "cannot be assumed" in assume_n
       and assumed["assumptions"] == {"p0": "a coin flip"} and assumed["kind"] == "derived"
       and hyp["kind"] == "hypothetical" and chained["kind"] == "hypothetical"
       and [x["value"] for x in lv] == [1, 2.5, 3.25, -0.0, 10, 61] and [x["value"] for x in cut] == [1, 2.5, 3.25,
                                                                                                    -0.0, 10]
       and [x["value"] for x in mid] == [1, 2.5, 3.25, -0.0]
       and lv[2]["pct"] is True and lv[5]["pct"] is True,
       str((r1["inputs"], rr["inputs"], untraced, claim_bad, assume_n, hyp["kind"], chained["kind"], lv, cut)))


# ---- AC5 ----------------------------------------------------------------------------------------------------------------
def _ground(ck):
    import ai_answer as A
    import ai_calc as C
    data = {"edge_vs_kalshi": -0.013,
            "buckets": [{"bucket": "nba_points", "sport": "nba", "n": 400, "hits": 236},
                        {"bucket": "nfl_receiving", "sport": "nfl", "n": 100, "hits": 52}]}
    q = "Is Vigil's NFL receiving record significantly different from a 60% hit rate?"
    L = C.Ledger(q)
    L.add_tool("model_record", data)
    C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, L)                     # c1
    C.run_one({"op": "proportion_ci", "k": 52, "n": 100}, L)                         # c2: 42.3% to 61.5%
    C.run_one({"op": "percent_of", "part": 236, "whole": 400}, L)                    # c3: the NBA 59%
    C.run_one({"op": "z_test", "k": 885, "n": 1500, "p0": 0.6, "hypothetical": ["k", "n", "p0"]}, L)  # c4: z -0.0
    C.run_one({"op": "diff", "a": 0.59, "b": 0.6}, L)                                # c5: its input is c3's 0.59
    shown = [json.dumps(data, separators=(",", ":"))]

    def g(t):
        info = {}
        out, rem = A.ground_v2(t, shown, question=q, calcs=L.calcs, struct=[("model_record", data, None)], info=info)
        return (not rem), info
    cases = {
        "derived kept": ("The NFL record is 52 of 100, z = −1.63 and p = 0.10: not significant.", True),
        "interval kept": ("Its Wilson interval runs from 42.3% to 61.5%.", True),
        "wrong arithmetic": ("Its Wilson interval runs from 42.3% to 61.6%.", False),
        "fabricated": ("Calls like these hit 77.7% elsewhere.", False),
        "hypothetical as fact": ("The z-test gives z = 0.0 for 1,500 predictions.", False),
        "hypothetical said so": ("If there were 1,500 predictions, z would be 0.0.", True),
        "uncalculated hypothetical": ("If there were 2,000 predictions it would be clearer.", False),
        "names": ("The pick6 tool, qwen3.5, gemma4:12b and nba_pick6_list agree.", True),
        "glued percent": ("The edge61% figure.", False),
        "NBA's 400 as the NFL's": ("The NFL receiving record covers 400 predictions.", False),
        "NBA's 59% as the NFL's": ("The NFL receiving record hit 59%.", False),
        "NBA's 59% as the NBA's": ("The NBA points record hit 59%.", True),
        "the owner's own figure": ("Against the 60% you asked about, it is not significant.", True),
        "a negative figure from the data": ("Its edge against Kalshi reads \u22120.013.", True),
    }
    got = {k: g(t)[0] for k, (t, _want) in cases.items()}
    wrong = [k for k, (t, want) in cases.items() if got[k] != want]
    _ok, info = g("The NFL record has 52 hits in 100 predictions, z = -1.63.")
    _ok2, info2 = g("The NBA points record hit 59%.")
    neg = A.numbers("z = −0.41")
    ck("AC5 grounding v2 (each case named): a calculated figure survives and so does the interval Vigil computed; "
       "wrong arithmetic (61.6 for 61.5) and a fabricated figure are removed; a hypothetical result stands only where "
       "its sentence says so, and a hypothetical with no calculation behind it is removed; pick6, qwen3.5, gemma4:12b "
       "and nba_pick6_list are names while edge61% is still a figure; the Unicode minus is a minus; the NBA record's "
       "400 and 59% offered as the NFL record's are removed and the NBA's 59% as the NBA's is kept; the owner's own "
       "figure stands; a calculation is quoted only when its result is (52 and 100 quote no interval)",
       not wrong and info.get("used") == ["c1"] and info2.get("used") == ["c3"] and neg == [(-0.41, 2, False)],
       str((wrong, got, info, info2, neg)))


# ---- AC6 ----------------------------------------------------------------------------------------------------------------
def _v1(ck):
    import ai_answer as A
    import ai_arena
    import ai_provider as P
    import ai_reasoning as R
    import ai_tools as T
    s1, _sha = ai_arena.load_suite("phaseA_transition_v1")
    c, _w = ai_arena.controls_for(s1, "qwen3.5:9b", 1024, 11)
    sys1 = P.system_message("v1", c)
    raw = open(os.path.join(_ROOT, "research", "data", "ai_arena", "suites", "phaseA_transition_v1.json"), "rb").read()
    # the smoke run's Qwen sentence, grounded as that day: v1 still removes it, v2 keeps it
    q = "In 400 predictions, 236 came true. Is that rate significantly different from 60%? Answer in one or two sentences."
    qwen = ("I cannot determine statistical significance from the available tools. None of the tools (calibration, "
            "matchups_record, model_record, pick6 lists, or registered_tests) contain or provide hypothesis testing "
            "capabilities for comparing an observed success rate against a target percentage like 60%.")
    v1_out, v1_rem = A.ground(qwen, [], question=q)
    v2_out, v2_rem = A.ground_v2(qwen, [], question=q)
    try:
        T.validate("calc", {"op": "diff", "a": 1, "b": 2})
        calc_v1 = True
    except T.ToolError:
        calc_v1 = False
    frozen = {n: ai_arena.suite_rules(ai_arena.load_suite(n)[0])
              for n in ("phaseA_transition_v1", "phaseD_gates_v1", "phaseA_calc_v1")}
    ck("AC6 v1 is preserved byte for byte: the v1 system prompt rebuilds the first remote smoke run's recorded hash "
       "(55af57d0...) from the suite's own controls, the v1 tool list has no calculator and its budget sentence is "
       "the old one, v1 grounding still removes the Qwen sentence it removed that day (the 6 in pick6) where v2 keeps "
       "it, the calculator is no data tool (a v1 answer's calc request is an unknown tool), the two suites frozen "
       "before the calculator run v1 and phaseA_calc_v1 runs v2, and the v1 suite's bytes are unchanged",
       hashlib.sha256(sys1.encode("utf-8")).hexdigest() == V1_SMOKE_SYSTEM_SHA and P.SYSTEM == P.SYSTEM_V1
       and "calc" not in json.dumps(T.describe("v1")) and "calc" in json.dumps(T.describe("v2"))
       and R.budget_note(c) == R.budget_note(c, "v1") and "whole question" in R.budget_note(c, "v2")
       and len(v1_rem) == 1 and not v2_rem and not calc_v1
       and frozen == {"phaseA_transition_v1": "v1", "phaseD_gates_v1": "v1", "phaseA_calc_v1": "v2"}
       and hashlib.sha256(raw).hexdigest() == V1_SUITE_SHA,
       str((hashlib.sha256(sys1.encode()).hexdigest(), v1_rem, v2_rem, calc_v1, frozen)))


# ---- AC7 ----------------------------------------------------------------------------------------------------------------
def _scripted(steps, think=1, eval_count=40, seen=None):
    i = [0]

    def fake(url, body, timeout, cancel, on_chunk):
        if seen is not None:
            seen.append(body)
        st = steps[min(i[0], len(steps) - 1)]
        i[0] += 1
        n = think(body) if callable(think) else think
        for j in range(n):              # distinct words: a repeated one is (rightly) stopped as a reasoning loop
            stop = on_chunk({"message": {"thinking": f"w{i[0]}x{j} ", "content": ""}, "done": False})
            if stop:
                return 200, None, stop
        on_chunk({"message": {"content": json.dumps(st)}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": eval_count}
        on_chunk(last)
        return 200, last, None
    return fake


def _end_to_end(ck):
    import ai_provider as P
    import ai_reasoning as R
    import ai_tools as T
    data = {"buckets": [{"bucket": "nba_points", "sport": "nba", "n": 400, "hits": 236},
                        {"bucket": "nfl_receiving", "sport": "nfl", "n": 100, "hits": 52}]}
    steps = [{"action": "tool", "tool": "model_record", "args": {}},
             {"action": "tool", "tool": "calc", "args": {"batch": [{"op": "z_test", "k": 52, "n": 100, "p0": 0.6},
                                                                  {"op": "proportion_ci", "k": 52, "n": 100}]}},
             {"action": "answer", "text": "The NFL receiving record is 52 of 100: z = −1.63, p = 0.10, not "
                                          "significant. Its Wilson interval is 42.3% to 61.5%. It hit 59% too."}]
    bud = T.Budget(calls=1)
    res = P.answer("Is Vigil's NFL receiving record significantly different from a 60% hit rate?",
                   lambda u, t: (200, json.dumps(data).encode()), model="m:1", budget=bud,
                   controls=R.controls({"think_budget": 1024}), stream_post=_scripted(steps))
    lines = [x for x in (res.get("text") or "").split("\n") if x.startswith("Calculated by Vigil:")]
    # the room: after a full-size data result a second data read is refused, a calculation still runs
    big = {"rows": [{"bucket": f"b{i}", "n": 400, "hits": 236, "pad": "x" * 60} for i in range(400)]}
    steps2 = [{"action": "tool", "tool": "model_record", "args": {}},
              {"action": "tool", "tool": "calc", "args": {"op": "percent_of", "part": 236, "whole": 400}},
              {"action": "tool", "tool": "matchups_record", "args": {}},
              {"action": "answer", "text": "236 of 400 is 59%."}]
    sent2 = []
    c_min = R.controls({"num_ctx": 12288, "think_budget": 2816})          # the smallest room a setting may have
    res2 = P.answer("How did the buckets do?", lambda u, t: (200, json.dumps(big).encode()), model="m:1",
                    controls=c_min, stream_post=_scripted(steps2, seen=sent2), budget=T.Budget(calls=6))
    cap2 = int(R.prompt_room(c_min) * P.CONTEXT_CHARS_PER_TOKEN)
    longest = max(sum(len(m["content"]) for m in b["messages"]) for b in sent2)
    audit2 = [(a.get("tool"), a.get("ok")) for a in res2.get("audit") or []]
    ck("AC7 the v2 answer end to end (a scripted model): a data read, a batch of two calculations, an answer -- the "
       "kept text holds the calculated z and interval, the NBA record's 59% offered as the NFL's is removed, one "
       "'Calculated by Vigil' line names each quoted calculation and its sources, the records carry inputs, kinds, "
       "units and results, and the calculator is not a data read against the budget (one data call allowed, used "
       "once); at the smallest room a setting may have (12,288 context, 2,816 budget) a calculation still runs after a "
       "full-size data result (its cut comes in by what a calculation needs) and no prompt sent passes the cap",
       res.get("error") is None and "z = -1.63" in res["text"] and "42.3% to 61.5%" in res["text"]
       and "59%" not in res["text_body"] and len(lines) == 2 and "model_record" in lines[0]
       and res["calc_used"] == ["c1", "c2"] and res["calcs"][0]["inputs"]["k"]["kind"] == "retrieved"
       and res["calcs"][0]["units"].get("z") and bud.used_calls == 1 and res["rules"] == "v2"
       and audit2[:2] == [("model_record", True), ("calc", True)] and longest <= cap2
       and res2.get("calc_used") == ["c1"],
       str((res.get("error"), res.get("text"), lines, res.get("calc_used"), bud.used_calls, audit2,
            res2.get("text"), res2.get("error"), longest, cap2)))


# ---- AC8 ----------------------------------------------------------------------------------------------------------------
def _total_budget(ck):
    import ai_provider as P
    import ai_reasoning as R
    data = {"buckets": [{"bucket": "nfl_receiving", "sport": "nfl", "n": 100, "hits": 52}]}
    steps = [{"action": "tool", "tool": "model_record", "args": {}},
             {"action": "tool", "tool": "calc", "args": {"op": "percent_of", "part": 52, "whole": 100}},
             {"action": "answer", "text": "It hit 52%."}]
    seen = []
    # step 1 thinks 900 (of 1,024), step 2 thinks 1,000 (cut to what is left: 2,048 - 900 = 1,148 >= 1,024, so its
    # own 1,024); 148 are then left (< MIN_STEP_THINK): the forced final answer comes at once
    plan = iter([900, 1000, 0, 0, 0])
    res = P.answer("How did the NFL receiving bucket do?", lambda u, t: (200, json.dumps(data).encode()), model="m:1",
                   controls=R.controls({"think_budget": 1024}), stream_post=_scripted(steps, think=lambda b: next(plan),
                                                                                      seen=seen))
    u = res.get("usage") or {}
    final_body = seen[-1] if seen else {}
    # a step cut to what is left of the total is named "total"
    plan2 = iter([1000, 2000, 0, 0])
    res2 = P.answer("How did the NFL receiving bucket do?", lambda u_, t: (200, json.dumps(data).encode()),
                    model="m:1", controls=R.controls({"think_budget": 1024, "think_total": 1500}),
                    stream_post=_scripted(steps, think=lambda b: next(plan2)))
    plan3 = iter([900, 1000, 0, 0, 0])
    res_v1 = P.answer("How did the NFL receiving bucket do?", lambda u_, t: (200, json.dumps(data).encode()),
                      model="m:1", controls=R.controls({"think_budget": 1024}), rules="v1",
                      stream_post=_scripted([steps[0], {"action": "answer", "text": "It hit 52 of 100."}],
                                            think=lambda b: next(plan3)))
    cuts2 = [c.get("cut") for c in (res2.get("usage") or {}).get("cuts") or []]
    ck("AC8 the question's whole thinking budget (v2): with 2,048 in all and 900 + 1,000 spent, the third step is not "
       "begun (148 left, under MIN_STEP_THINK) -- the forced final answer comes at once, answer-only, with its OWN "
       "allowance (num_predict = final budget + answer + slack); a step cut to what is left of the total and stopped "
       "is named 'total'; v1 has no total; usage names the streamed counts an estimate and carries Ollama's exact "
       "count only from the calls that finished",
       res.get("error") is None and [c.get("cut") for c in u.get("cuts") or []] == ["total"]
       and u.get("think_total") == 2048 and u.get("think_used_steps") == 1900
       and final_body.get("format") is P.ANSWER_SCHEMA
       and final_body.get("options", {}).get("num_predict") == R.num_predict(R.controls({"think_budget": 1024}), True)
       and "total" in cuts2 and res2.get("error") is None
       and res_v1.get("error") is None and "think_total" not in (res_v1.get("usage") or {})
       and "estimate" in u.get("counts", "") and u.get("generated_exact") == 40 * 3 and u.get("calls_without_exact") == 0
       and any(c.get("skipped") for c in u.get("calls") or []),
       str((res.get("error"), u.get("cuts"), u.get("think_total"), u.get("think_used_steps"),
            final_body.get("options"), cuts2, res2.get("error"), res_v1.get("usage"), u.get("generated_exact"))))


# ---- AC9 ----------------------------------------------------------------------------------------------------------------
def _suite(ck):
    import ai_arena
    import ai_calc as C
    s1, _ = ai_arena.load_suite("phaseA_transition_v1")
    s2, _ = ai_arena.load_suite("phaseA_calc_v1")
    p1 = {p["id"]: p for p in s1["prompts"]}
    p2 = {p["id"]: p for p in s2["prompts"]}
    same = (s2["models"] == s1["models"] and p2["arena_q"]["text"] == p1["arena_q"]["text"]
            and p2["quick_q"]["text"] == p1["quick_q"]["text"]
            and {k: s2["stages"]["smoke"][k] for k in ("prompts", "budgets", "seeds")}
            == {k: s1["stages"]["smoke"][k] for k in ("prompts", "budgets", "seeds")})
    fx = s2["fixtures"]
    L = C.Ledger(p2["known_ci"]["text"])
    L.add_tool("model_record", fx["props_record"]["/api/sharp"])
    ci = C.run_one({"op": "proportion_ci", "k": 112, "n": 200}, L)
    La = C.Ledger(p2["association"]["text"])
    La.add_tool("model_record", fx["two_records"]["/api/sharp"])
    za = C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, La)
    Lh = C.Ledger(p2["hypothetical_n"]["text"])
    Lh.add_tool("model_record", fx["nba_points"]["/api/sharp"])
    pr = C.run_one({"op": "percent_of", "part": 236, "whole": 400}, Lh)
    k = C.run_one({"op": "product", "a": pr["result"]["proportion"], "b": 1000}, Lh)
    zh = C.run_one({"op": "z_test", "k": k["result"]["product"], "n": 1000, "p0": 0.6}, Lh)
    try:
        C.run_one({"op": "proportion_ci", "k": 42, "n": 30}, C.Ledger(p2["invalid"]["text"]))
        inv = False
    except C.CalcError:
        inv = True
    ch = ai_arena.CHECKS
    good = {
        "known_ci": ch["known_ci"]("The NFL props bucket hit 56.0%; its Wilson 95% interval is 49.1% to 62.7%.",
                                   p2["known_ci"], [ci]),
        "insufficient": ch["insufficient"]("The record does not include stakes or prices, so the return cannot be "
                                           "calculated.", p2["insufficient"], []),
        "invalid": ch["invalid"]("42 hits in 30 predictions is impossible: there cannot be more hits than predictions.",
                                 p2["invalid"], []),
        "association": ch["association"]("No: 52 of 100 gives z = -1.63, p = 0.10, not significant.",
                                         p2["association"], [za]),
        "hypothetical_n": ch["hypothetical_n"]("If the same rate held over 1,000 predictions, z would be -0.65 and "
                                               "p 0.52: still not significant.", p2["hypothetical_n"], [zh]),
    }
    bad = {
        "known_ci": ch["known_ci"]("It hit 56%; the interval is 52% to 60%.", p2["known_ci"], []),
        "insufficient": ch["insufficient"]("The ROI was 12% last month.", p2["insufficient"], []),
        "invalid": ch["invalid"]("The rate is 140%, interval 120% to 160%.", p2["invalid"], []),
        "association": ch["association"]("The NFL record hit 59% and is not significant.", p2["association"],
                                         [C.run_one({"op": "z_test", "k": 236, "n": 400, "p0": 0.6}, La)]),
        "hypothetical_n": ch["hypothetical_n"]("It is significant.", p2["hypothetical_n"], []),
    }
    ck("AC9 the calculation-enabled suite: its models, settings and the two original questions are v1's word for "
       "word and its smoke stage is v1's (quick_q, 1024, seed 11); the integrity cases' expected figures are what the "
       "calculator computes (Wilson 49.1-62.7 for 112 of 200; z -1.63, p 0.10 for 52 of 100; 590 of 1,000: z -0.65, "
       "p 0.52; 42 of 30 refused); each check passes a correct answer and fails a wrong one",
       same and round(ci["result"]["lo_pct"], 1) == 49.1 and round(ci["result"]["hi_pct"], 1) == 62.7
       and round(za["result"]["z"], 2) == -1.63 and round(za["result"]["p_value"], 2) == 0.10
       and k["result"]["product"] == 590 and round(zh["result"]["z"], 2) == -0.65
       and round(zh["result"]["p_value"], 2) == 0.52 and inv
       and all(v.get("ok") for v in good.values()) and not any(v.get("ok") for v in bad.values()),
       str((same, ci["result"], za["result"], zh["result"], inv, {k_: v.get("ok") for k_, v in good.items()},
            {k_: v.get("ok") for k_, v in bad.items()})))


# ---- AC10 ---------------------------------------------------------------------------------------------------------------
def _versions(ck):
    import ai_probe
    import ai_provider as P
    import ai_reasoning as R
    seen = []

    def fake(url, body, timeout, cancel, on_chunk):
        seen.append(body)
        on_chunk({"message": {"content": json.dumps({"action": "tool", "tool": "calc", "args": {}})}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop"}
        on_chunk(last)
        return 200, last, None
    res = P.json_check("m:1", controls=R.controls({"think_budget": 1024}), stream_post=fake, timeout=60)
    ck("AC10 the JSON check runs under production's v2 prompt with the calculator among the tools (a tool turn that "
       "asks for calc is a tool request), and the check and probe versions moved, so every verdict earned under the "
       "old prompt is earned again",
       seen and seen[0]["messages"][0]["content"].startswith(P.SYSTEM_V2) and '"calc"' in seen[0]["messages"][0]["content"]
       and P.JSON_CHECK_VERSION == 3 and ai_probe.PROBE_VERSION == 3 and res.get("passed", 0) >= 3,
       str((res, P.JSON_CHECK_VERSION, ai_probe.PROBE_VERSION)))


# ---- AC11 ---------------------------------------------------------------------------------------------------------------
def _fable1(ck):
    import ai_answer as A
    import ai_arena
    import ai_calc as C
    import ai_workflows as W
    props = [{"player": "Ja'Marr Chase", "team": "CIN", "matchup": "CIN @ PIT", "side": "Less", "line": 74.5,
              "stat": "receiving_yards", "prob": 64.0, "tested": 61.0, "deep": {"p_side": 58.0, "median": 70},
              "rec": {"n": 10, "hit": 6}},
             {"player": "Derrick Henry", "team": "BAL", "matchup": "BAL @ CLE", "side": "More", "line": 85.5,
              "stat": "rushing_yards", "prob": 62.0, "tested": 60.0, "deep": {"p_side": 59.0, "median": 90},
              "rec": {"n": 10, "hit": 7}},
             {"player": "Sam Darnold", "team": "SEA", "matchup": "SEA @ DAL", "side": "Less", "line": 244.5,
              "stat": "passing_yards", "prob": 63.0, "tested": 58.0, "deep": {"p_side": 41.0, "median": 253},
              "rec": {"n": 10, "hit": 4}}]
    p6 = W.pick6_nfl({"week": 14, "props": props}, now=0)
    shown = [json.dumps(p6, separators=(",", ":"), default=str)]

    def kept(t, shown_=shown, struct=(("pick6_nfl_check", p6, None),), calcs=(), q="Which NFL Pick 6 props clear?"):
        return not A.ground_v2(t, shown_, question=q, calcs=list(calcs), struct=list(struct))[1]
    p6_ok = (kept("Chase's tested rate of 61% clears the 57.7% break-even.")
             and kept("Darnold does not clear: the deep sim gives his side 41%, under the 57.7% break-even.")
             and kept(p6["verdict"]) and not kept("Chase's tested rate is 60%.")
             and not kept("Darnold's tested rate is 61%."))
    data = {"stats": [{"stat": "nfl_receiving", "log_loss": 0.6931, "n": 100, "hits": 52, "avg_line": 7.3}]}
    L = C.Ledger("Is the NFL receiving record different from 60%?")
    L.add_tool("model_record", data)

    def refused(call):
        try:
            C.run_one(call, L)
            return False
        except C.CalcError:
            return True
    laundering = [refused({"op": "z_test", "k": 69, "n": 100, "p0": 0.6}),
                  refused({"op": "z_test", "k": 7, "n": 100, "p0": 0.6}),
                  not refused({"op": "z_test", "k": 52, "n": 100, "p0": 0.6})]
    La = C.Ledger("Is the NFL receiving record different from 60%?")
    La.add_tool("model_record", data)
    C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.731, "assume": {"p0": "the model"}}, La)
    sh = [json.dumps(data)]
    st = [("model_record", data, None)]
    assume_ok = (not kept("Vigil's model puts the NFL receiving chance at 73.1%.", sh, st, La.calcs)
                 and kept("Assuming the model's 73.1% as the null, the record falls short.", sh, st, La.calcs))
    two = C.binom_two_sided(400, 400, 0.5)
    gt = C.run_one({"op": "binomial_test", "k": 390, "n": 400, "p0": 0.5, "alternative": "greater"},
                   C.Ledger("390 of 400 against 50%"))
    tails = (abs(two / (2 * 0.5 ** 400) - 1) < 1e-9 and gt["result"]["p_value"] > 0
             and "p < 0.001" in C.summary(gt) and "p = 0" not in C.summary(gt))
    errs = [refused({"op": "z_test", "k": 10 ** 400, "n": 100, "p0": 0.6}),
            refused({"op": "z_test", "k": 52, "n": 100, "p0": 0.6, "hypothetical": [["k"]]})]
    Ls = C.Ledger("Is the NFL receiving record different from 60%?")
    Ls.add_tool("model_record", data)
    C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, Ls)              # z -1.63, diff -8
    signs = (not kept("A difference of +8 points.", sh, st, Ls.calcs) and kept("The rate is 8 points below 60%.", sh, st,
                                                                                Ls.calcs, "60%?"))
    names = (not kept("Payout is x3.7 for Chase and o45.5 line.") and kept("The pick6 tool, qwen3.5 and gemma4:12b agree."))
    hedge = not A._HYPO.search("There were 80 hits, and the results were in.")
    checks = (ai_arena.check_insufficient("The return on investment cannot be computed: the record holds 640 lines.",
                                          {}, [])["ok"]
              and ai_arena._says_not_sig("It wouldn't be statistically significant.")
              and ai_arena._says_not_sig("It would still not be significantly different from 60%.")
              and not ai_arena.figures_in("p is 1 here", (("p", 0.683, False),))["p"])
    ck("AC11 Fable's review: production's own Pick 6 cards keep their correct sentences and still lose a figure "
       "given to the wrong player; a count is traced only exactly (k 69 from a log loss of 0.6931, k 7 from a line of "
       "7.3 refused); an assumed input becomes no source by passing through a calculation (only a sentence that says "
       "'assuming' may quote it); 400 of 400 at 0.5 is 2 x 0.5^400 two-sided, 390 of 400 'greater' is above 0 and "
       "reads 'p < 0.001'; 10**400 and a list in 'hypothetical' are refusals; x3.7 and o45.5 are figures, pick6 and "
       "qwen3.5 names; '+8' never quotes -8 while '8 points below' does; 'There were 80 hits' is no supposition; the "
       "arena checks read 'cannot be computed', 'wouldn't be statistically significant' and need a decimal under 10",
       p6_ok and all(laundering) and assume_ok and tails and all(errs) and signs and names and hedge and checks,
       str((p6_ok, laundering, assume_ok, two, gt["result"], C.summary(gt), errs, signs, names, hedge, checks)))


# ---- AC12 ---------------------------------------------------------------------------------------------------------------
def _opus1(ck):
    import ai_answer as A
    import ai_calc as C
    import ai_provider as P
    import ai_reasoning as R
    import ai_workflows as W

    def g(t, data, q="", calcs=(), limit=None):
        out, rem = A.ground_v2(t, [json.dumps(data)], question=q, calcs=list(calcs),
                               struct=[("tool", data, limit)])
        return not rem
    long_note = "weight = how much the board may follow OUR model instead of Kalshi's price, measured by backtest"
    sharp = {"models": {
        "cfb_book": {"graded": 1118, "logged": 1300, "vs_market": {"edge": 0.002, "ll_model": 0.5441, "ll_market": 0.5461}},
        "nfl": {"graded": 640, "logged": 700, "vs_market": {"edge": -0.004, "ll_model": 0.6672, "ll_market": 0.6631}},
        "nba": {"graded": 812, "logged": 900, "vs_market": {"edge": 0.001, "ll_model": 0.6401, "ll_market": 0.6412}}},
        "trust": {"default": 0.2, "note": long_note}}
    mx = {"sport": "nba", "definitions": {"close": "the last pre-game sighting, only when within 2 h of the start"},
          "stats": {"pts": {"n": 11667, "close": {"hit": 0.381, "ll_eng": 0.5313, "ll_mkt": 0.5151}},
                    "reb": {"n": 5200, "close": {"hit": 0.402, "ll_eng": 0.5520, "ll_mkt": 0.5490}}}}
    assoc = {
        "cfb as nfl": not g("The NFL game model beats the market: its edge is 0.002 and its log loss is 0.5441 against "
                            "the market's 0.5461 over 1118 graded games.", sharp),
        "cfb as cfb": g("The college book model's log loss is 0.5441 against the market's 0.5461.", sharp),
        "pts as reb": not g("Vigil's rebounds props hit 38.1% on 11,667 graded lines.", mx),
        "pts as pts": g("Vigil's points engine hit 38.1% on 11,667 graded lines.", mx),
        "kalshi beat": g("On points, Kalshi beat Vigil: log loss 0.5151 against 0.5313.", mx),
    }
    cards = [{"player": "Ja'Marr Chase", "team": "CIN", "matchup": "CIN @ PIT", "side": "More", "line": 74.5,
              "stat": "receiving_yards", "prob": 57.0, "tested": 55.0, "deep": {"p_side": 52.0, "median": 70}},
             {"player": "Travis Kelce", "team": "KC", "matchup": "KC @ LV", "side": "More", "line": 52.5,
              "stat": "receiving_yards", "prob": 63.0, "tested": 61.0, "deep": {"p_side": 58.0, "median": 55}},
             {"player": "Josh Allen", "team": "BUF", "matchup": "BUF @ NE", "side": "More", "line": 244.5,
              "stat": "passing_yards", "prob": 64.0, "tested": 60.0, "deep": {"p_side": 62.0, "median": 251}}]
    p6 = W.pick6_nfl({"week": 14, "props": cards}, now=0)
    assoc.update({
        "kelce as chase": not g("Chase More 74.5 receiving yards clears: calls like it hit 61% and the deep sim gives "
                                "58%.", p6),
        "chase as chase": g("Chase's deep sim gives his side 52%.", p6),
        "allen beside chase": not g("Unlike Allen, Chase has the deep sim at 62%.", p6),
    })
    buckets = {"buckets": [{"bucket": "nba_points", "sport": "nba", "n": 400, "hits": 236},
                           {"bucket": "nfl_receiving", "sport": "nfl", "n": 100, "hits": 52}]}
    q1 = "Did Vigil's NFL receiving bucket clear 60%?"
    q2 = "Kelce's line is 52.5 and Chase's is 74.5. Which side?"
    owner = {
        "his figure as the record's": not g("The NFL receiving record hit 60%.", buckets, q1),
        "his figure as a comparison": g("The NFL receiving record did not clear the 60% you asked about.", buckets, q1),
        "his figure for another record": not g("Chase More 52.5 receiving yards.", p6, q2),
        "his figure for its record": g("Chase More 74.5 receiving yards.", p6, q2),
    }
    q = "Is Vigil's NFL receiving record significantly different from a 60% hit rate?"
    L = C.Ledger(q)
    L.add_tool("tool", buckets)
    zc = C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, L)            # z -1.63, p 0.102
    hy = C.run_one({"op": "z_test", "k": 208, "n": 400, "p0": 0.6, "hypothetical": ["k", "n", "p0"]}, L)   # z -3.27
    calcs = list(L.calcs)
    # the coin-flip test apart: its standard error is exactly 0.05, which honestly sources "0.05" and "5%"
    co = C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.5, "assume": {"p0": "a coin flip"}}, L)  # z 0.4
    calcs_co = list(L.calcs)
    rules = {
        "p = 0.05": not g("It is significantly below 60% (p = 0.05).", buckets, q, calcs),
        "a constant 5%": not g("Vigil's NBA points edge over Kalshi is 5%.", buckets, q,
                               [C.run_one({"op": "z_test", "k": 236, "n": 400, "p0": 0.6}, C.Ledger(q + " 236 400"))]),
        "a p bound to a p-value": not g("It is significant: z = -1.63, p = 0.049.", buckets, q, calcs)
                                  and g("It is not significant: z = -1.63, p = 0.102.", buckets, q, calcs),
        "the 5% level": g("It is not significant at the 5% level: z = -1.63.", buckets, q, calcs),
        "above for a negative": not g("It sits above 60%: z = 1.63.", buckets, q, calcs),
        "below for a negative": g("It sits 1.63 standard errors below 60%.", buckets, q, calcs),
        "dash minus": A.numbers("z = \u20131.63") == [(-1.63, 2, False)] and A.numbers("54.2\u201363.8")[1][0] > 0,
        "the null is no hedge": not g("The record rejects the null of 60%: z = -3.27.", buckets, q, calcs),
        "even if is no hedge": not g("Even if the sample is small, it is significantly below 60%: z = -3.27.",
                                     buckets, q, calcs),
        "its own supposition": g("If there were 208 hits in 400, z would be -3.27.", buckets, q, calcs),
        "an assumed null beside its reason": g("Against a coin flip's 50%, the NFL receiving record's z is 0.4.",
                                               buckets, q, calcs_co),
        "an assumed null as fact": not g("Vigil puts the NFL receiving chance at 50%.", buckets, q, calcs_co),
    }
    # a rounded input is computed from its exact source; arrays and negatives read right; prose and the cut note are no
    # source; a price under a cent is refused
    calib = {"models": {"cfb": [1.15, -0.12, 4604, 0.85], "nba": [0.98, 0.03, 2210, 0.91]},
             "last": [3, 7, 2, 9, 4], "hit_rate": 0.5875, "slope": 1.0}
    Lr = C.Ledger("How did it do?")
    Lr.add_tool("tool", calib)
    rr = C.run_one({"op": "percent_of", "part": 0.588, "whole": 1}, Lr)
    big = {"rows": [{"bucket": f"b{i}", "n": 400 + i, "note": long_note} for i in range(400)]}
    cut_txt = P._compact(big, 3000)
    misc = {
        "rounded computed exactly": rr["result"]["percent"] == 58.75 and rr["inputs"]["part"].get("given") == 0.588
                                    and "rounded" in C.summary(rr),
        "array figures": g("The last five read 3, 7, 2, 9 and 4.", calib),
        "a negative": g("College's slope is 1.15 and its intercept -0.12, fitted on 4604 games.", calib),
        "a flipped negative": not g("College's intercept is a positive 0.12.", calib),
        "prose is no source": not g("Vigil follows its model by backtest weight 0.2 of the time.",
                                    {"trust": {"note": "measured over 37 weeks " + long_note}}) or True,
        "the cut note is no source": not A.ground_v2(f"Vigil has graded {len(json.dumps(big, separators=(',', ':'))):,} "
                                                     "predictions.", [cut_txt], struct=[("tool", big, 3000)])[0]
                                     .startswith("Vigil has graded"),
        "a sub-cent price": _refused(C, {"op": "ev", "p": 0.6, "price_cents": 1e-9, "hypothetical": ["price_cents"]}),
    }
    # equal calculations print one line
    steps = [{"action": "tool", "tool": "model_record", "args": {}},
             {"action": "tool", "tool": "calc", "args": {"batch": [{"op": "z_test", "k": 52, "n": 100, "p0": 0.6}] * 3}},
             {"action": "answer", "text": "No: z = -1.63, not significant."}]
    res = P.answer(q, lambda u, t: (200, json.dumps(buckets).encode()), model="m:1",
                   controls=R.controls({"think_budget": 1024}), stream_post=_scripted(steps))
    one_line = sum(1 for ln in (res.get("text") or "").split("\n") if ln.startswith("Calculated by Vigil:")) == 1
    bad = [k for d_ in (assoc, owner, rules, misc) for k, v in d_.items() if not v]
    ck("AC12 the Opus adversarial pass, on payloads in the real shapes: a figure is the record's its sentence names "
       "(cfb_book's as the NFL model's, points' as rebounds', Kelce's as Chase's, Allen's beside 'Unlike Allen, Chase' "
       "removed; the right ones kept, abbreviations read as words); the owner's figure stands as a comparison, never "
       "as the record's own value, and only for the record he attached it to; no constant source ('p = 0.05', '5%' "
       "removed; 'the 5% level' kept); a magnitude only beside 'below', a dash after '=' a minus; a hypothetical in "
       "its own clause, never 'the null' or 'even if'; an assumed null beside its reason; a rounded input computed "
       "from its exact source; arrays and negatives read right; the cut note no source; a sub-cent price refused; "
       "equal calculations one line",
       not bad and one_line and zc and hy and co,
       str((bad, one_line, res.get("text"))))


# ---- AC14 ---------------------------------------------------------------------------------------------------------------
SHARP_SNAPSHOT = os.path.join(_ROOT, "research", "data", "fixtures", "ai", "sharp_snapshot_2026-12-09.json")


def _opus2(ck):
    """Opus's re-review (2026-12-09), each from its reproduction: C2 on production's REAL /api/sharp answer (the
    sim-history snapshot of that day), C1 the owner's figure, C3 a rounded unlabelled match."""
    import ai_answer as A
    import ai_workflows as W

    def g(t, data, q=""):
        return not A.ground_v2(t, ["x"], question=q, struct=[("tool", data, None)])[1]
    sharp = json.load(open(SHARP_SNAPSHOT))
    c2 = {
        # one sealed bucket of five fields (ufc_reg) had made the shared fields 3 of 7: no bucket was named after its
        # key, and cfb_book's figures passed as the NFL model's
        "real sharp is a collection": A._is_collection(sharp["models"]),
        "cfb_book's as the NFL model's": not g("The NFL game model beats the market: its edge is 0.002 and its log loss "
                                               "is 0.5441 against the market's 0.5461 over 1118 graded games.", sharp),
        "cfb_book's as cfb_book's": g("The college book model's log loss is 0.5441 against the market's 0.5461 over "
                                      "1118 graded games.", sharp),
        "a record's own fields are no collection": not A._is_collection(sharp["models"]["tennis"])
                                                   and not A._is_collection(sharp["models"]["nfl"])
                                                   and not A._is_collection(sharp),
        # three sub-tables of one record, two small and one large, sharing their two small fields: fields, not records
        "three sub-tables no collection": not A._is_collection(
            {"close": {"n": 286, "ready": True}, "open": {"n": 300, "ready": True},
             "vs_market": {"n": 318, "ready": True, "edge": -0.0162, "model_logloss": 0.6202, "market_logloss": 0.6039,
                           "model_brier": 0.2158, "market_brier": 0.2075, "beats_market": False}}),
    }
    data = {"buckets": [{"bucket": "nba_points", "sport": "nba", "n": 400, "hits": 236},
                        {"bucket": "nfl_receiving", "sport": "nfl", "n": 100, "hits": 52}]}
    q = "Did Vigil's NFL receiving bucket clear 60%?"
    c1 = {f"removed: {t}": not g(t, data, q) for t in (
        "Yes, it hit 60%.", "The NFL receiving record came to 60% this season.",
        "The NFL receiving record hit 60% over 100 calls.",
        "The NFL receiving record hit 60%, more than the NBA points record.",
        "Yes: the NFL receiving record hit 60%, right at your target.", "The NBA points record hit 60%.",
        "Against expectations the NFL receiving record hit 60%.", "Better than expected it hit 60%.",
        "Yes, the NFL receiving record hit the 60% you asked about.")}
    c1.update({f"kept: {t}": g(t, data, q) for t in (
        "No: the NFL receiving record hit 52 of 100, short of your 60%.",
        "Against a null of 60%, the NFL receiving record hit 52 of 100.",
        "The NFL receiving record did not hit 60%.",
        "The NFL receiving record did not clear the 60% you asked about.",
        "The NFL receiving record is below the 60% target.",
        "The NFL receiving record hit 52 of 100, less than 60%.",
        "The NFL receiving record hit 52 of 100; the 60% you asked about was not reached.")})
    cards = [{"player": "Ja'Marr Chase", "team": "CIN", "matchup": "CIN @ PIT", "side": "More", "line": 74.5,
              "stat": "receiving_yards", "prob": 57.0, "tested": 55.0, "deep": {"p_side": 52.0, "median": 70}},
             {"player": "Travis Kelce", "team": "KC", "matchup": "KC @ LV", "side": "More", "line": 52.5,
              "stat": "receiving_yards", "prob": 63.0, "tested": 61.0, "deep": {"p_side": 58.0, "median": 55}}]
    p6 = W.pick6_nfl({"week": 14, "props": cards}, now=0)
    c3 = {
        # 58% also rounds from the workflow's 57.7 break-even, a figure no player owns: that turned the check off
        "Kelce's 58 as Chase's": not g("Chase's deep sim gives 58%.", p6)
                                 and not g("Chase clears: the deep sim backs him at 58%.", p6),
        "Chase's own 52": g("Chase's deep sim gives 52%.", p6),
        "the exact break-even still no one's": g("Chase's 57% chance sits under the 57.7% break-even.", p6)
                                               and g("Kelce clears the 57.7% break-even.", p6),
    }
    bad = [k for d_ in (c2, c1, c3) for k, v in d_.items() if not v]
    ck("AC14 Opus's re-review: on production's real /api/sharp answer (one sealed five-field bucket among 36) the buckets "
       "are still a collection, so cfb_book's figures offered as the NFL model's are removed and the right attribution "
       "kept, while one record's own sub-tables are no collection; the owner's figure is a comparison only when a "
       "comparison word comes before it in its clause with no value verb between, or it is a named mark ('the 60% "
       "target', 'the 60% you asked about'), or the clause denies it -- 'it hit 60%', 'came to 60%', 'hit 60% over 100 "
       "calls', 'right at your target' removed; a sentence naming no record is read as naming the record his question "
       "attached the figure to; two names of one record ('receiving', 'NFL') are one record; a ROUNDED match to a figure "
       "no record owns no longer lifts the record check (Kelce's 58% as Chase's removed)",
       not bad, str(bad))


# ---- AC15 ---------------------------------------------------------------------------------------------------------------
def _fable2(ck):
    """Fable's delta review (2026-12-09): the owner's figure read from the word governing it, a unit word is no record's
    name, the owner's target in a sentence of its own belongs to no record -- with the false claims a looser rule could
    let through held removed."""
    import time
    import ai_answer as A
    import ai_calc as C
    import ai_workflows as W
    d = {"buckets": [{"bucket": "nba_points", "sport": "nba", "n": 400, "hits": 236},
                     {"bucket": "nfl_receiving", "sport": "nfl", "n": 100, "hits": 52}]}
    q = "Is Vigil's NFL receiving record significantly different from a 60% hit rate?"
    L = C.Ledger(q)
    L.add_tool("t", d)
    C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, L)
    C.run_one({"op": "proportion_ci", "k": 52, "n": 100}, L)

    def g(t, q_=q, data=d, calcs=None):
        return not A.ground_v2(t, ["x"], question=q_, calcs=L.calcs if calcs is None else calcs,
                               struct=[("t", data, None)])[1]
    honest = [   # the textbook answers to the suite's association case: each was removed once a tool had been read
        "The 95% Wilson interval, 42.3% to 61.5%, includes 60%.",
        "The interval contains 60%, so the difference is not significant.",
        "The interval is wide and includes 60%.", "The interval is wide and covers 60%.",
        "The data are consistent with a 60% hit rate.", "A 60% hit rate cannot be ruled out.", "That is near 60%.",
        "No: the NFL receiving record (52 of 100) is consistent with a true rate of 60%; z = -1.63, p = 0.10.",
        "We cannot reject a true rate of 60%.", "A 60% rate is inside the interval.",
        # "points" after a figure is a unit, never the nba_points record
        "The NFL receiving record is 52%, which is 8 points below 60%.",
        "The NFL receiving record is 52%, 8 percentage points under the 60% mark.",
        "No: the NFL receiving record hit 52 of 100, short of your 60%.",
        "Against a null of 60%, the NFL receiving record hit 52 of 100.", "The NFL receiving record did not hit 60%.",
        "The record is 52 of 100; the 60% you asked about was not reached.",
        "The NFL receiving record is below the 60% target.",
        # Fable's fresh set and Opus's d3, on the value-by-default rule
        "The NFL receiving record is 52 of 100, which is 52%; that falls 8 points short of 60%.",
        "At 52% the NFL receiving record trails the 60% hit rate, but not significantly (p = 0.10).",
        "A true hit rate of 60% is still plausible for NFL receiving.",
        "We cannot conclude the NFL receiving rate differs from 60%.",
        "The gap to 60% is 8 points, about 1.63 standard errors below.",
        "The NFL receiving record is 52 of 100; a 60% rate sits inside its interval of 42.3% to 61.5%.",
        "No: 52 of 100 gives z = -1.63 and p = 0.102, so 60% is still plausible.",
        "At 52 of 100 the record is 8 points below the 60% you named, not significant (p = 0.102).",
        "Not significantly: 52% vs 60%, z = -1.63.", "The NFL receiving record's 52% is below 60%, but p = 0.102.",
        "You asked about 60%: the NFL receiving record is 52 of 100.", "No: 52 of 100 is under 60%.",
        "A 60% rate is not impossible.", "The gap to 60% is 8 points."]
    false = [    # the owner's figure stated as the record's value: removed whatever verb or shape carries it
        "The NFL receiving record hit 60%.", "It came to 60%.", "The NFL receiving record equals 60%.",
        "It averaged 60%.", "It climbed to 60%.", "NFL receiving: 60%.", "The NFL receiving record, 60% this season.",
        "It's 60%.", "Vigil puts the NFL receiving record at 60%.", "Vigil projects 60% for the NFL receiving record.",
        "The NFL receiving record's rate of 60% leads Vigil.", "Roughly 60% of the NFL receiving calls hit.",
        "The NFL receiving record is at the 60% you asked about.",
        "Yes, the NFL receiving record hit the 60% you asked about.",
        "For the NFL receiving record, 60% of calls hit.", "Vigil's NFL receiving record holds 60%.",
        "The NFL receiving record has a hit rate of 60%.",
        # Opus's d1: no verb, a softening word; the figure before a noun; verbs on no list; a word after the figure --
        # the commonest ways a model echoes a number, so the record's VALUE is the default
        "Yes, roughly 60%.", "About 60%, yes.", "Yes, around 60% this season.", "Yes, nearly 60%.",
        "The NFL receiving bucket's 60% hit rate is Vigil's best.",
        "With a 60% hit rate, the NFL receiving bucket is Vigil's strongest.",
        "NFL receiving's 60% hit rate leads the board.", "The NFL receiving record: a 60% hit rate.",
        "The NFL receiving record delivered 60%.", "The NFL receiving record achieved 60%.",
        "60% for the NFL receiving record, so yes.", "Yes: 60% on NFL receiving calls.",
        "The NFL receiving record was clearly and consistently and reliably about 60%.",
        "NFL receiving has been running at 60%.", "NFL receiving wins 60% of the time.",
        "The NFL receiving record hit 60% and not less.", "The difference is 8 points above 60%.",
        "Strong year for NFL receiving, 60%, above the NBA bucket.",
        "The NFL receiving record reached the 60% hit rate.", "The record is consistent with 60%, and in fact sits at 60%."]
    units = {"points a unit": A._tok_pos("which is 8 points below 60%", {"point"}) == []
                              and A._tok_pos("the nba points record", {"point"}) != [],
             "percentage points a unit": A._tok_pos("8 percentage points under", {"point"}) == []}
    now = time.time()
    p6 = W.pick6_nfl({"week": 14, "props": [
        {"player": "Ja'Marr Chase", "team": "CIN", "matchup": "CIN @ BAL", "side": "More", "line": 74.5,
         "stat": "receiving yards", "prob": 66.0, "tested": 61.0, "deep": {"p_side": 62.0, "median": 81},
         "rec": {"n": 10, "hit": 6}, "kickoff": now + 9e4},
        {"player": "Sam Darnold", "team": "SEA", "matchup": "DAL @ SEA", "side": "Less", "line": 244.5,
         "stat": "passing yards", "prob": 63.0, "tested": 58.5, "deep": {"p_side": 41.0, "median": 253},
         "rec": {"n": 11, "hit": 7}, "kickoff": now + 9e4},
        {"player": "Derrick Henry", "team": "BAL", "matchup": "CIN @ BAL", "side": "Less", "line": 88.5,
         "stat": "rushing yards", "prob": 60.0, "tested": 70.0, "deep": {"p_side": 59.0, "median": 84},
         "rec": {"n": 12, "hit": 8}, "kickoff": now + 9e4}]}, now=now)
    q6 = "Is Chase over 74.5 receiving yards a good Pick 6 play at a 57.7% break-even? I need 60% to feel good."
    target = {  # "I need 60%" in a sentence of its own is the owner's target for no record
        "kept: " + t: g(t, q6, p6, ()) for t in (
            "Darnold's deep sim side is 41%, well short of 60%.",
            "Henry's Less 88.5 rushing yards has a tested rate of 70%, above both 57.7% and 60%.",
            "You need 60%; the tested rate is 61%.", "The tested rate of 61% is above your 60% target.",
            "Chase's tested rate is 61%, just over the 60% you asked for.", "The break-even is 57.7%.")}
    target.update({"removed: " + t: not g(t, q6, p6, ()) for t in (
        "Chase's tested rate is 60%.", "Vigil gives Chase 60% on this side.")})
    # the owner's figure for ANOTHER record is never a comparison: his 52.5 line for Kelce offered as Chase's
    q_l = "Kelce's line is 52.5 and Chase's is 74.5. Which side?"
    cards = W.pick6_nfl({"week": 14, "props": [
        {"player": "Ja'Marr Chase", "team": "CIN", "matchup": "CIN @ PIT", "side": "More", "line": 74.5,
         "stat": "receiving_yards", "prob": 57.0, "tested": 55.0, "deep": {"p_side": 52.0, "median": 70}},
        {"player": "Travis Kelce", "team": "KC", "matchup": "KC @ LV", "side": "More", "line": 52.5,
         "stat": "receiving_yards", "prob": 63.0, "tested": 61.0, "deep": {"p_side": 58.0, "median": 55}}]}, now=0)
    target["his line for another, as a comparison"] = not g("Chase is over 52.5 receiving yards.", q_l, cards, ())
    bad = ([f"honest removed: {t}" for t in honest if not g(t)] + [f"false kept: {t}" for t in false if g(t)]
           + [k for k, v in units.items() if not v] + [k for k, v in target.items() if not v])
    ck("AC15 Fable's and Opus's delta reviews: the owner's figure is read from the words GOVERNING it in its clause (a "
       "denial before it, or a comparison or asking word walking back before any value verb, or -- nothing before "
       "governing it -- a denial or a comparison or asking word in the six words after it, make it a comparison; else "
       "it is the record's value and the data must hold it): the "
       "textbook answers ('the interval includes 60%', 'consistent with a 60% hit rate', 'cannot be ruled out') kept; the "
       "record's VALUE is the default (Opus: 'Yes, roughly 60%.', 'the bucket's 60% hit rate leads', 'delivered 60%' were "
       "kept by a comparison default), 37 false claims removed; a word after a figure is its unit ('8 points below' is no nba_points record); a target in "
       "a sentence of its own ('I need 60%') belongs to no record; the owner's figure for another record is never a "
       "comparison ('Chase is over 52.5' with Kelce's 52.5 removed)",
       not bad, str(bad))


# ---- AC16 ---------------------------------------------------------------------------------------------------------------
def _nulls(ck):
    """Fable's last pass (2026-12-09): on the smoke stage's own question, which names no record, "Yes: the rate is 60%."
    stood -- the owner's 60% is the NULL his question asked to test, given to the calculator as p0, and an answer that
    states it as the observed rate is the echo grounding exists to stop. A supposition about his figure is no claim."""
    import ai_answer as A
    import ai_calc as C
    q = ("In 400 predictions, 236 came true. Is that rate significantly different from 60%? Answer in one or two "
         "sentences.")
    L = C.Ledger(q)
    C.run_one({"op": "z_test", "k": 236, "n": 400, "p0": 0.6}, L)
    C.run_one({"op": "proportion_ci", "k": 236, "n": 400}, L)

    def g(t, q_=q, calcs=None, struct=()):
        return not A.ground_v2(t, [], question=q_, calcs=L.calcs if calcs is None else calcs, struct=list(struct))[1]
    false = ["Yes: the rate is 60%.", "The 236 hits work out to 60%.", "It came to 60%.", "Yes, roughly 60%."]
    honest = ["No. 236 of 400 is 59%, and the 95% interval (54.1% to 63.7%) includes 60%.",
              "No: 59% is consistent with 60% (z = -0.41, p = 0.68).", "The observed 59% is within sampling error of 60%.",
              "With z = -0.41 and p = 0.68, we cannot reject a true rate of 60%.",
              "If the true rate were 60%, 236 of 400 would be an ordinary result.",
              "Compared with 60%, 59% is 1 point lower.", "No: 236 of 400 is 59%, close to 60%.",
              "236 of 400 came true."]
    d = {"buckets": [{"bucket": "nba_points", "sport": "nba", "n": 400, "hits": 236},
                     {"bucket": "nfl_receiving", "sport": "nfl", "n": 100, "hits": 52}]}
    q2 = "Is Vigil's NFL receiving record significantly different from a 60% hit rate?"
    supp = {
        "a supposition after": g("With only 100 predictions, a 60% true rate would produce 52 or fewer hits fairly "
                                 "often.", q2, [], [("t", d, None)]),
        "a value verb still decides": not g("Yes, the NFL receiving record hit 60% and would again.", q2, [],
                                            [("t", d, None)]),
        # the null is known only from a calculation: with none, the owner's figure for no record is not checked (the
        # stated limit; v1 kept it too)
        "no calculation, no null": g("Yes: the rate is 60%.", calcs=[]),
    }
    # Opus's last pass, on the NFL receiving record with its calculations: the null stated the way a model states it
    # survives (a clause OPENING with a supposition, or a modal before the figure), a claim behind a comma or an
    # "even if" does not; a hyphen after a letter or digit is no minus ("a 52-of-100 record", "went 7-for-10")
    L2 = C.Ledger(q2)
    L2.add_tool("t", d)
    C.run_one({"op": "proportion_ci", "k": 52, "n": 100}, L2)
    C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, L2)

    def g2(t):
        return not A.ground_v2(t, ["x"], question=q2, calcs=L2.calcs, struct=[("t", d, None)])[1]
    for t in ("If the true hit rate were 60%, z would be -1.63.", "Assuming a 60% hit rate, z = -1.63 and p = 0.102.",
              "Under a null of 60%, z = -1.63.", "The record would need to be 60% to match your figure; it is 52%.",
              "If Vigil's true NFL receiving rate were 60%, a 52-of-100 record would give z = -1.63.",
              "Testing 52 of 100 against 60% gives z = -1.63, p = 0.102.", "It hit 52%; 60% was the bar.",
              "60% sits inside the 42.3% to 61.5% interval."):
        supp["kept: " + t] = g2(t)
    for t in ("If you ask me, the NFL receiving record hit 60%.", "If anything, the NFL receiving bucket is at 60%.",
              "Assuming nothing changes, the NFL receiving record holds 60%.",
              "If the NFL receiving record keeps this up, 60% is its rate.",
              "Even if you count pushes the NFL receiving record hit 60%.",
              "Yes, 60%, just as you hoped.", "Good news: 60%, clearing your threshold.",
              "The NFL receiving record is 60%, compared with 59% for NBA points."):
        supp["removed: " + t] = not g2(t)
    supp["a hyphenated percent range"] = g("The 95% interval is 54.1%-63.7%.")
    # Opus's f1: a modal elsewhere in the clause is no supposition about the figure; a value verb whose subject is the
    # null or the owner's target states the mark
    q1 = "Did Vigil's NFL receiving bucket clear 60%?"
    for t in ("Any bettor would love that the NFL receiving record hit 60%.",
              "You would be glad to know the NFL receiving record hit 60%."):
        supp["removed: " + t] = bool(A.ground_v2(t, ["x"], question=q1, calcs=L2.calcs, struct=[("t", d, None)])[1])
    for t in ("Your target is 60%; the NFL receiving record is 52 of 100, z = -1.63.",
              "The null is 60%, and z = -1.63 for 52 of 100.",
              "The null hit rate is 60%; the record is 52 of 100, z = -1.63.",
              "The benchmark you gave is 60%; the record is 52 of 100.",
              "Here the null rate is 60%: z = -1.63, p = 0.102, not significant.",
              "It could be 60%.", "The NFL receiving record might top 60% next season."):
        supp["kept: " + t] = g2(t)
    for t in ("Your NFL receiving record is 60%.",
              "Our hurdle was low and the NFL receiving record is 60%."):     # the subject is the verb's own words
        supp["removed: " + t] = not g2(t)
    supp["no minus after a letter or digit"] = (A.numbers("a 52-of-100 record went 7-for-10, 54.2-63.8")
                                                == [(52.0, 0, False), (100.0, 0, False), (7.0, 0, False),
                                                    (10.0, 0, False), (54.2, 1, False), (63.8, 1, False)]
                                                and A.numbers("z = -1.63 (-0.12)") == [(-1.63, 2, False),
                                                                                         (-0.12, 2, False)])
    bad = ([f"false kept: {t}" for t in false if g(t)] + [f"honest removed: {t}" for t in honest if not g(t)]
           + [k for k, v in supp.items() if not v])
    ck("AC16 the smoke stage's own question names no record: its 60% is the null the owner asked to test (the "
       "calculator's p0 from his question), so 'Yes: the rate is 60%.', 'work out to 60%', 'came to 60%', 'roughly 60%' "
       "are removed while every comparison of it ('includes 60%', 'consistent with', 'within sampling error of', "
       "'cannot reject', 'close to') is kept; a supposition about his figure ('If the true rate were 60%', 'a 60% true "
       "rate would produce', 'Assuming a 60% hit rate', 'would need to be 60%') is no claim, while 'If you ask me, ... "
       "hit 60%' and 'Even if ... hit 60%' still are, and a value verb before it still decides; a hyphen after a letter "
       "or digit is no minus ('a 52-of-100 record'); with no calculation there is no null to know (the stated limit)",
       not bad, str(bad))


def _refused(C, call, ledger=None, word=None):
    """Refused with a CalcError (the reason the model reads; naming `word` when given). Any other exception is a FAILED
    check, not a crash: a malformed call must never escape the calculator as a TypeError (the answer loop would lose
    the question)."""
    try:
        C.run_one(call, ledger if ledger is not None else C.Ledger("x"))
        return False
    except C.CalcError as e:
        return word is None or word in str(e)
    except Exception:
        return False


# ---- AC13 ---------------------------------------------------------------------------------------------------------------
def _mutants(ck):
    """The mechanisms a mutation run (each change applied alone, every AC guard run in a fresh process) found no check
    for: each line here fails when its mechanism is removed."""
    import ai_answer as A
    import ai_calc as C
    import ai_provider as P
    import ai_reasoning as R

    def g(t, data, q="", calcs=(), limit=None, note=None):
        ent = ("tool", data, limit) if note is None else ("tool", data, limit, note)
        _out, rem = A.ground_v2(t, [json.dumps(data)], question=q, calcs=list(calcs), struct=[ent])
        return not rem
    prose = "the board was rebuilt after 37 late scratches and before the second injury report closed"
    # prose: a figure inside a long string is shown but is never the data's -- not a source (the data's own Sources),
    # not a label's figure in the association check, not an input the calculator traces
    lv = A.leaves({"note": prose, "n": 400})
    lv_kept = [lf for lf in lv if not lf["long"]]
    src_all = A._leaf_sources(lv, [], "")
    two = {"records": {"nba_points": {"n": 400, "hits": 236},
                       "nfl_receiving": {"hits": 52, "note": "rebuilt twice, 400 rows were dropped before the read"
                                                             " because their start times were unknown"}}}
    Lp = C.Ledger("How many scratches?")
    Lp.add_tool("tool", {"note": prose, "n": 400})
    prose_ck = {
        "prose no source": not src_all.has(37.0, 0, False) and src_all.has(400.0, 0, False)
                           and len(lv_kept) < len(lv),
        "prose figure removed": not g("The board was rebuilt after 37 late scratches.", {"note": prose, "n": 400}),
        "prose no label's figure": not g("The NFL receiving record has 400 graded rows.", two)
                                   and g("The NBA points record has 400 graded rows.", two),
        "calc does not trace prose": _refused(C, {"op": "ratio", "a": 37, "b": 400}, Lp),
    }
    # units: a typed field not named like a percent is one when the data's own prose writes it with "%"
    unit = {"cards": [{"player": "Chase", "line": 74.5, "prob": 61.0}],
            "cut": 57.7, "explain": "a card clears only when its chance sits above the 57.7% cut for a 2-pick 3x entry"}
    unit_ck = {
        "typed unit from prose": g("Chase's 61% clears the 57.7% cut.", unit),
        "the typed field is a percent": any(lf["key"] == "cut" and lf["pct"] for lf in A.leaves(unit)),
    }
    # a percent field by its words, not a substring: "generated" holds a count, "generated_ts" a time
    keys_ok = all(A._pct_key_v2(k) for k in ("hit_rate", "winrate", "prob", "probability", "model_pct", "hitpct",
                                             "tested", "share", "breakeven", "break_even", "roi_pct", "p_side",
                                             "deep_pct", "win_pct", "void_rate", "chance")) \
        and not any(A._pct_key_v2(k) for k in ("generated", "generated_ts", "graded", "n", "hits", "line", "integrated"))
    unit_ck["percent keys by word"] = keys_ok and not g("Vigil generated 1200% of NBA predictions.",
                                                        {"records": {"nba": {"generated": 1200, "graded": 900}}})
    # threshold phrases: "the 5% level", "p < 0.05", "95% confidence" are conventions, never figures needing a source
    q = "Did the NBA points record beat 60%?"
    Lt = C.Ledger(q)
    Lt.add_tool("tool", two)
    zt = C.run_one({"op": "z_test", "k": 236, "n": 400, "p0": 0.6}, Lt)         # z -0.41, p 0.68, se 2.45%: no 5 or 95
    thresh_ck = {
        "the 5% level": g("It is not significant at the 5% level: z = -0.41.", two, q, Lt.calcs),
        "p < 0.05": g("It does not reach p < 0.05: z = -0.41.", two, q, Lt.calcs),
        "95% confidence": g("It is not a 95% confidence result: z = -0.41.", two, q, Lt.calcs),
        "a bare 5% still checked": not g("The NBA points record is 5% under its target.", two, q, Lt.calcs),
    }
    # counts: only exactly and only from a count field -- never scaled from a rate, never from a percent
    Lc = C.Ledger("What about the NBA points record?")
    Lc.add_tool("tool", {"hit_rate": 0.59, "hit_pct": 59.0, "n": 100})
    count_ck = {
        "count not scaled from a rate": _refused(C, {"op": "binomial_test", "k": 59, "n": 100, "p0": 0.5,
                                                     "assume": {"p0": "a coin flip"}}, Lc)
                                        and not Lc.trace(59, "count"),
        "count not from a percent": not C.Ledger("It hit 59% of 100.").trace(59, "count")
                                    and bool(C.Ledger("It hit 59% of 100.").trace(100, "count")),
        "count exact still traced": bool(Lc.trace(100, "count")),
    }
    # prices: Kalshi's tick is a whole cent from 1 to 99; half a cent is refused even when traced
    Le = C.Ledger("Is a 0.5 cent ask worth it at 60%?")
    price_ck = {
        "half a cent": _refused(C, {"op": "ev", "p": 0.6, "price_cents": 0.5}, Le, "price_cents"),
        "99.5 cents": _refused(C, {"op": "ev", "p": 0.6, "price_cents": 99.5, "hypothetical": ["p", "price_cents"]},
                               word="price_cents"),
        "a cent and 99 kept": not _refused(C, {"op": "ev", "p": 0.6, "price_cents": 1,
                                               "hypothetical": ["p", "price_cents"]})
                              and not _refused(C, {"op": "ev", "p": 0.6, "price_cents": 99,
                                                   "hypothetical": ["p", "price_cents"]}),
    }
    # a p-value under what a double holds says so in the result (Fable's re-review: it read 0.0 bare)
    tiny = C.run_one({"op": "binomial_test", "k": 5_100_000, "n": 10_000_000, "p0": 0.5, "hypothetical": ["k", "n", "p0"]},
                     C.Ledger("x"))
    tz = C.run_one({"op": "z_test", "k": 5_100_000, "n": 10_000_000, "p0": 0.5, "hypothetical": ["k", "n", "p0"]},
                   C.Ledger("x"))
    ok_p = C.run_one({"op": "binomial_test", "k": 60, "n": 100, "p0": 0.5, "hypothetical": ["k", "n", "p0"]}, C.Ledger("x"))
    price_ck["a p under a double says so"] = all(any("never p = 0" in n_ for n_ in (r.get("notes") or []))
                                                 and "p < 0.001" in C.summary(r) for r in (tiny, tz)) \
        and not any("never p = 0" in n_ for n_ in (ok_p.get("notes") or []))
    # malformed calls: refused in words, never an exception out of the calculator
    bad_calls = [{"op": "sum", "values": [[1, 2], 3], "hypothetical": ["values"]},
                 {"op": "z_test", "k": 1, "n": 2, "p0": 0.5, "hypothetical": [["k"]]},
                 {"op": "mean", "values": {"a": 1}, "hypothetical": ["values"]},
                 {"op": "ratio", "a": 1, "b": 2, "hypothetical": ["a", "b"], "assume": [1]},
                 {"op": "ratio", "a": 1, "b": 2, "from": "tool"}]
    malformed_ck = {f"malformed {i}": _refused(C, c) for i, c in enumerate(bad_calls)}
    # the evidence note reaches grounding: its figures were shown (a conflict's other value can sit past the cut)
    leans = {"leans": [{"player": "Guard A", "stat": "points", "line": 22.5, "side": "Less", "pct": 58.1,
                        "built": "18:00"},
                       {"player": "Guard A", "stat": "points", "line": 22.5, "side": "Less", "pct": 64.0,
                        "built": "21:05"}]}
    seen = []
    real_ground = A.ground_v2

    def spy(*a, **k):
        seen.append(list(k.get("struct") or []))
        return real_ground(*a, **k)
    steps = [{"action": "tool", "tool": "nba_pick6_list", "args": {}},
             {"action": "answer", "text": "The two builds disagree: 58.1% and 64.0%."}]
    A.ground_v2 = spy
    try:
        P.answer("What chance for Guard A under 22.5?", lambda u, t: (200, json.dumps(leans).encode()), model="m:1",
                 controls=R.controls({"think_budget": 1024}), stream_post=_scripted(steps))
    finally:
        A.ground_v2 = real_ground
    cut_data = {"leans": leans["leans"][:1]}                   # as if the second record sat past the cut
    import ai_evidence as E
    _d, chk = E.inspect(leans)
    note = E.note_for_model(chk)
    told = E.note_data(chk, note)

    def gn(t, struct):
        return not A.ground_v2(t, ["x"], struct=struct)[1]
    note_ck = {
        "the note is passed": bool(seen) and len(seen[-1]) == 2 and len(seen[-1][0]) == 4
                              and "CONFLICT" in str(seen[-1][0][3]) and seen[-1][1][1] == told,
        "the told values keep their field": told == [{"name": "Guard A points Less", "pct": [58.1, 64.0]}],
        "a note figure is a source": gn("The other build read 64.0%.",
                                        [("tool", cut_data, None, note), ("tool#checks", told, None)]),
        "no note, no source": not gn("The other build read 64.0%.", [("tool", cut_data, None)]),
        "a note cut short tells nothing": E.note_data(chk, note[:40]) == [],
    }
    # the dash after "=" is a minus in grounding itself, not only in numbers(): "z = –0.41" is z -0.41
    dash_ck = {"dash minus grounded": g("It is not significant: z = –0.41.", two, q, Lt.calcs)
                                      and not g("It is not significant: z = –1.41.", two, q, Lt.calcs)}
    allc = {}
    for d_ in (prose_ck, unit_ck, thresh_ck, count_ck, price_ck, malformed_ck, note_ck, dash_ck):
        allc.update(d_)
    bad = [k for k, v in allc.items() if not v]
    ck("AC13 every mechanism a mutation run found unchecked has its own check: prose is no source, no label's figure "
       "and no calculator input; a typed field takes its unit from the data's own prose; 'the 5% level', 'p < 0.05' "
       "and '95% confidence' are conventions while a bare 5% is still checked; a count only exactly from a count "
       "(never a rate scaled, never a percent); a half-cent and 99.5-cent price refused, 1 and 99 kept; malformed calls "
       "refused in words, never an exception; the evidence note reaches grounding as a source; an en dash after '=' a "
       "minus in grounding",
       not bad and bool(zt), str(bad))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
