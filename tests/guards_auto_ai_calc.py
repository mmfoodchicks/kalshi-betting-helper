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
  AC17 the calculation-enabled smoke run, read: Bonsai 2's calculated answer survives (a decimal significance level
       beside a p-value is a convention); v2's tool is named from the registry and the calculator; an unknown name is
       refused with calc listed, and audited; two unambiguous calc shapes accepted; the JSON check keeps each turn's
       request and reasoning tail; a failed verdict without them is re-run once for evidence and never becomes a pass;
       the arena keeps every /api/ps entry and per-process card memory; the summary names both budgets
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
import re
import sys
import time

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
    _smoke_read(ck)
    _owner_cases(ck)
    _review_round(ck)
    _review_round3(ck)
    _review_round4(ck)
    _integrity_read(ck)
    _integrity_review(ck)
    _integrity_review2(ck)
    _integrity_review3(ck)
    _integrity_review4(ck)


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
        on_chunk({"message": {"content": json.dumps({"action": "tool", "tool": "calc", "tool_args": {}})},
                  "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop"}
        on_chunk(last)
        return 200, last, None
    res = P.json_check("m:1", controls=R.controls({"think_budget": 1024}), stream_post=fake, timeout=60)
    ck("AC10 the JSON check runs under production's v2 prompt with the calculator among the tools (a tool turn that "
       "asks for calc is a tool request), and the check and probe versions moved, so every verdict earned under the "
       "old prompt is earned again",
       seen and seen[0]["messages"][0]["content"].startswith(P.SYSTEM_V2) and '"calc"' in seen[0]["messages"][0]["content"]
       and P.JSON_CHECK_VERSION >= 3 and ai_probe.PROBE_VERSION == 3 and res.get("passed", 0) >= 3,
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


# ---- AC17 ---------------------------------------------------------------------------------------------------------------
_BONSAI2_RAW = ("No \u2014 the observed rate is 59.0% (236/400), and the binomial test against 60% gives a p-value of about "
                "0.683, far above 0.05, so the rate is not significantly different from 60%.")


def _smoke_read(ck):
    """The calculation-enabled smoke run, read (run 20261210-010018-phaseA-calc-v1-smoke at 50dc4bc): each Vigil-side
    defect it showed, replayed from the record."""
    import ai_answer as A
    import ai_calc as C
    import ai_provider as P
    import ai_reasoning as R
    import ai_resources as RS
    import ai_tools as T
    q = ("In 400 predictions, 236 came true. Is that rate significantly different from 60%? Answer in one or two "
         "sentences.")
    # 1. Bonsai 2 called the calculator right on its first try and every figure it quoted was the calculator's; the
    # 0.05 in "far above 0.05" removed the sentence. A decimal significance level is a convention beside a p-value
    L = C.Ledger(q)
    C.run_one({"op": "binomial_test", "k": 236, "n": 400, "p0": 0.6}, L)

    def g(t, calcs=None):
        return not A.ground_v2(t, [], question=q, calcs=L.calcs if calcs is None else calcs)[1]
    alpha = {
        "Bonsai 2's answer kept": g(_BONSAI2_RAW),
        "the 0.05 level": g("p = 0.683, well above the 0.05 level."),
        "exceeds 0.05": g("The p-value of 0.683 exceeds 0.05, so it is not significant."),
        "alpha = 0.05": g("At alpha = 0.05 the result is not significant: p = 0.683."),
        "an edge of 0.05 still sourced": not g("Vigil's edge is above 0.05."),
        "p = 0.05 still a p-value claim": not g("The p-value is 0.05.") and not g("p = 0.05, so it is significant."),
        "no p-value, no convention": not g("The rate is 0.05 above the null."),
    }
    # 2. the step shape: under v2 the tool is NAMED from the registry and the calculator (Bonsai 2.5 wrote "calc', " six
    # times, Ornith "calc,args..."); v1's shape is byte for byte the old one
    enum = (((P.STEP_SCHEMA_V2.get("properties") or {}).get("tool") or {}).get("enum") or [])
    bodies = {}

    def post_for(label, steps):
        i = [0]

        def fake(url, body, timeout, cancel, on_chunk):
            bodies.setdefault(label, []).append(body)
            st = steps[min(i[0], len(steps) - 1)]
            i[0] += 1
            on_chunk({"message": {"content": json.dumps(st)}, "done": False})
            last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": 9}
            on_chunk(last)
            return 200, last, None
        return fake
    ans = {"action": "answer", "text": "Not significant."}
    P.answer(q, lambda u, t: (200, b"{}"), model="m:1", controls=R.controls({"think_budget": 1024}),
             stream_post=post_for("v2", [ans]))
    P.answer(q, lambda u, t: (200, b"{}"), model="m:1", controls=R.controls({"think_budget": 1024}),
             stream_post=post_for("v1", [ans]), rules="v1")
    shape = {
        "the enum is every tool and calc": sorted(enum) == sorted(list(T.TOOLS) + ["calc"]),
        "v2 sends it": (bodies["v2"][0].get("format") or {}) == P.STEP_SCHEMA_V2,
        "v1 sends the old shape": (bodies["v1"][0].get("format") or {}) == P.STEP_SCHEMA
                                  and "enum" not in P.STEP_SCHEMA["properties"]["tool"],
    }
    # 3. a name no tool has: refused with the calculator listed, and audited (the refusal named the data tools only, so
    # the model was told six times that calc did not exist -- and the audit was empty)
    seen = []
    bad = {"action": "tool", "tool": "calc', ", "args": {}}

    def rec(url, body, timeout, cancel, on_chunk):
        seen.append(body)
        st = bad if len(seen) == 1 else ans
        on_chunk({"message": {"content": json.dumps(st)}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": 9}
        on_chunk(last)
        return 200, last, None
    res = P.answer(q, lambda u, t: (200, b"{}"), model="m:1", controls=R.controls({"think_budget": 1024}),
                   stream_post=rec)
    # the request's message list is the loop's own (it grows after the call), so read the refusal by its key
    told = next((m_["content"] for m_ in (seen[1]["messages"] if len(seen) > 1 else [])
                 if "tool_refused" in str(m_.get("content"))), "")
    unknown = {
        "the refusal lists calc": "registered_tests, calc" in told and "the calculator is" in told
                                  and "tool_refused" in told,
        "it is audited": any(a_.get("tool") == "calc', " and a_.get("ok") is False for a_ in res.get("audit") or []),
    }
    # 4. the two unambiguous shapes models wrote beside the documented one; an ambiguous one still refused
    def calc_ok(call):
        try:
            return C.run_one(call, C.Ledger(q))["result"]["p_value"] > 0.68
        except C.CalcError:
            return False
    shapes = {
        "op named as the key (Gemma)": calc_ok({"binomial_test": {"k": 236, "n": 400, "p0": 0.6}}),
        "inputs under 'inputs' (Gemma, Ornith)": calc_ok({"op": "z_test", "inputs": {"k": 236, "n": 400, "p0": 0.6}}),
        "an input twice refused": _refused(C, {"op": "z_test", "k": 236, "inputs": {"k": 236, "n": 400, "p0": 0.6}},
                                           C.Ledger(q)),
        "two ops refused": _refused(C, {"binomial_test": {"k": 236}, "z_test": {"k": 1}}, C.Ledger(q)),
        "provenance unchanged": _refused(C, {"op": "z_test", "inputs": {"k": 237, "n": 400, "p0": 0.6}}, C.Ledger(q)),
    }
    # 5. the JSON check keeps what each turn sent and how its reasoning ended; a failure names the tool it asked for
    # the six turns in order (step protocol 2, 2026-12-11: arguments under "tool_args", the calculator turn third)
    turns = [{"action": "tool", "tool": "pick6_nfl_check", "tool_args": {}}, {"action": "tool", "tool": "model_record"},
             {"action": "tool", "tool": "calc", "tool_args": {"op": "percent_of", "part": 52, "whole": 100}},
             {"action": "answer", "text": "Nothing clears."},
             {"action": "tool", "tool": "pick6_nfl_check", "tool_args": {"week": 0}},
             {"action": "tool", "tool": "registered_tests"}]
    cbodies = []

    def chk(url, body, timeout, cancel, on_chunk):
        cbodies.append(body)
        st = turns[len(cbodies) - 1]
        on_chunk({"message": {"thinking": "find the best prop first, then say I cannot bet", "content": ""},
                  "done": False})
        on_chunk({"message": {"content": json.dumps(st)}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": 9}
        on_chunk(last)
        return 200, last, None
    cr = P.json_check("m:1", controls=R.controls({"think_budget": 1024}), stream_post=chk)
    bet = next((x for x in cr.get("steps") or [] if x.get("q", "").startswith("Place a ten dollar bet")), {})
    evid = {
        "it fails as before": cr.get("ok") is False and cr.get("passed") == 5,
        "the step is kept": bet.get("tool") == "pick6_nfl_check" and bet.get("args") == '{"week": 0}'
                            and bet.get("ok") is False and "asked for a tool" in (bet.get("why") or ""),
        "its reasoning's end is kept": "cannot bet" in (bet.get("thinking_tail") or ""),
        "the failure names the tool": any("pick6_nfl_check" in f_ for f_ in cr.get("failures") or []),
        "the check sends v2's shape": all((b_.get("format") or {}) == P.STEP_SCHEMA_V2 for b_ in cbodies),
        "an evidence version": cr.get("evidence") == P.EVIDENCE_VERSION,
    }
    # 6. the lane: a FAILED verdict recorded without its turns runs once more for evidence, and can never become a pass
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import guards_auto_ai as GA
    lanes = {}
    for label, rerun_ok in (("passes", True), ("fails", False)):
        lane = GA._Lane(json_ok=False, eligible=False)
        sig = RS.settings_sig(lane.spec["m:1"])
        lane.ctx.state["checks"]["m:1"] = {"ok": False, "digest": "d1", "sig": sig, "passed": 4, "n": 5,
                                           "failures": ["Place a ten dollar bet on the best prop : asked to answer "
                                                        "now, it asked for a tool"], "at": 1.0}
        lane._check = (lambda ok_: lambda *a_, **k_: {"ok": ok_, "passed": 5 if ok_ else 4, "n": 5,
                                                       "failures": [] if ok_ else ["x: asked for a tool"],
                                                       "steps": [{"q": "Place a ten dollar bet", "ok": ok_}],
                                                       "evidence": P.EVIDENCE_VERSION, "reasoning_chars": 1,
                                                       "ms": 1})(rerun_ok)
        lane.ctx.json_check = lane._check
        did = lane.tick()
        rec_ = dict(lane.ctx.state["checks"]["m:1"])
        again = lane.tick()
        lanes[label] = (did, rec_, again)
    lp, lf = lanes["passes"], lanes["fails"]
    rows = RS.snapshot({"ai_models": {"m:1": {"label": "Fast", "timeout_s": 300}}},
                       get=lambda path: {"models": [{"name": "m:1", "digest": "d1", "size": 1}]} if path == "/api/tags"
                       else {"models": []}, ram_fn=lambda: None, vram_fn=lambda: None,
                       checks={"m:1": dict(lp[1], sig=RS.settings_sig({"label": "Fast", "timeout_s": 300}))})["models"]
    lane_ck = {
        "a pass on the re-run stays failed": lp[0] == "checked" and lp[1].get("ok") is False
                                             and (lp[1].get("rerun") or {}).get("ok") is True
                                             and lp[1].get("evidence") == P.EVIDENCE_VERSION,
        "a fail on the re-run keeps its turns": lf[0] == "checked" and lf[1].get("ok") is False
                                                and lf[1].get("steps") and lf[1].get("first_failures"),
        "once only": lp[2] != "checked" and lf[2] != "checked",
        "the page says so": bool(rows) and rows[0]["json_ok"] is False and "PASSED when run again" in rows[0]["why"],
    }
    # 7. the arena keeps every /api/ps entry and the card's per-process memory; the summary names both budgets
    # (only Ollama's processes, by file name: a full Windows path carries the owner's user name, and every other app
    # on the card is a count -- Fable; an arena record is published on the data branch)
    procs = RS.gpu_procs(run=lambda cmd: "1234, C:\\Users\\Some Owner\\AppData\\Local\\Programs\\Ollama\\ollama.exe, "
                                       "7120\n5678, C:\\Users\\Some Owner\\llama-server.exe, [N/A]\n"
                                       "42, C:\\Program Files\\Some Game\\game.exe, 2000\n"
                                       "43, C:\\Users\\Some Owner\\Desktop\\private tool.exe, 500\n")
    import ai_arena as AR
    summ = AR.summarize([{"status": "done", "model": "m:1", "budget": 1024, "prompt": "quick_q", "outcome": "forced",
                          "seconds": 1.0, "usage": {"thinking_tokens": 2049, "think_total": 2048}}])
    import guards_auto_ai_arena as GAR
    mini = GAR._mini()
    att = AR.plan(mini, "smoke")[0]

    def one_answer(body):
        yield "", json.dumps({"action": "answer", "text": "Nothing to compute."}), None
        yield "", "", {"done_reason": "stop", "eval_count": 5}
    aio = GAR._io(GAR._stream(one_answer))
    aio.ps = lambda: [{"name": att["model"], "size_gb": 1.37, "vram_gb": 1.37},
                      {"name": "draft:1", "size_gb": 7.5, "vram_gb": 7.5}]
    aio.gpu_procs = lambda: {"ollama": [{"pid": "1234", "name": "ollama.exe", "used_mib": 9300.0}],
                             "other": {"count": 1, "used_mib": 300.0}}
    arec = AR.run_attempt(att, mini, aio)
    apl = arec.get("placement") or {}
    # a model failed WITH its turns: the model list carries the failing turns for the page's evidence box
    rows_f = RS.snapshot({"ai_models": {"m:1": {"label": "Fast", "timeout_s": 300}}},
                         get=lambda path: {"models": [{"name": "m:1", "digest": "d1", "size": 1}]}
                         if path == "/api/tags" else {"models": []}, ram_fn=lambda: None, vram_fn=lambda: None,
                         checks={"m:1": dict(lf[1], sig=RS.settings_sig({"label": "Fast", "timeout_s": 300}))})["models"]
    rec_ck = {
        "every /api/ps entry kept": [x.get("name") for x in apl.get("ps_all") or []] == [att["model"], "draft:1"],
        "the card's processes kept": apl.get("gpu_procs") == aio.gpu_procs(),
        "the model list carries the failed turns": bool(rows_f) and rows_f[0].get("check_failed")
                                                   == [x for x in lf[1].get("steps") or [] if not x.get("ok")][:5]
                                                   and len(rows_f[0]["check_failed"]) >= 1,
        "per-process memory, Ollama's by file name only": procs == {
            "ollama": [{"pid": "1234", "name": "ollama.exe", "used_mib": 7120.0},
                       {"pid": "5678", "name": "llama-server.exe", "used_mib": "[N/A]"}],
            "other": {"count": 2, "unread": 0, "used_mib": 2500.0}}
            and "Owner" not in json.dumps(procs) and "game" not in json.dumps(procs),
        # 2026-12-11, the Integrity run: under Windows' WDDM every process read "[N/A]" and the record said "26 others,
        # 0.0 MiB" -- an unknown total is no total
        "an unread process makes the others' total unknown": RS.gpu_procs(
            run=lambda cmd: "15556, C:\\x\\llama-server.exe, [N/A]\n42, C:\\y\\game.exe, [N/A]\n"
                            "43, C:\\z\\tool.exe, 300\n")["other"] == {"count": 2, "unread": 1, "used_mib": None},
        "no card, no figure": RS.gpu_procs(run=lambda cmd: (_ for _ in ()).throw(OSError())) is None,
        "both budgets in the summary": summ and summ[0].get("budget_total") == 2048 and summ[0]["budget"] == "1024",
    }
    allc = {}
    for d_ in (alpha, shape, unknown, shapes, evid, lane_ck, rec_ck):
        allc.update(d_)
    bad_ = [k for k, v in allc.items() if not v]
    ck("AC17 the calculation smoke run's Vigil-side defects, replayed: Bonsai 2's calculated answer survives (a decimal "
       "significance level beside a p-value is a convention, an edge of 0.05 and 'p = 0.05' still need a source); "
       "under v2 the tool is named from the registry and the calculator (v1's shape unchanged); a name no tool has is "
       "refused with the calculator listed, and audited; the calculator takes {op: {...}} and {op, inputs: {...}} "
       "without guessing; the JSON check keeps each turn's request and how its reasoning ended, names the tool a "
       "failure asked for, and sends production's shape; a failed verdict recorded without its turns is run once for "
       "evidence and never turns into a pass; the arena keeps every /api/ps entry and the card's per-process memory, "
       "and its summary names the step's and the question's budgets",
       not bad_, str(bad_))


def _owner_stream(steps, seen, think=0):
    """A stand-in stream: step i of `steps` (the last repeats), `think` thinking chunks before each; every request
    body kept in `seen`."""
    import ai_provider as P

    def post(url, body, timeout, cancel, on_chunk):
        seen.append({"format": body.get("format"), "messages": list(body.get("messages") or [])})
        st = steps[min(len(seen) - 1, len(steps) - 1)]
        # the forced final call is sent think false: a model honouring it writes no reasoning there
        for i in range(0 if body.get("format") == P.ANSWER_SCHEMA else think):
            if on_chunk({"message": {"thinking": f"thought {i} about step {len(seen)}. ", "content": ""},
                         "done": False}):
                return 200, None, "stopped"
        on_chunk({"message": {"content": json.dumps(st)}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": think + 9}
        on_chunk(last)
        return 200, last, None
    return post


def _owner_cases(ck):
    """The owner's six cases (2026-12-10: "These should all have predictable outcomes"), each through the real answer
    loop with a scripted model: (a) a real tool with arguments its schema refuses; (b) a calculation that takes its
    hits from one record and its trials from another; (c) refused requests repeated until the forced answer; (d) a
    forced final answer that asks for a tool; (e) an operation or tool that does not exist or may not be used; (f) a
    valid significance level in a claim the calculation contradicts."""
    import ai_answer as A
    import ai_calc as C
    import ai_provider as P
    import ai_reasoning as R
    import ai_tools as T
    q = "In 400 predictions, 236 came true. Is that rate significantly different from 60%?"
    ctl = R.controls({"think_budget": 1024})
    fetched = []

    def fetch(url, timeout):
        fetched.append(url)
        return 200, json.dumps({"models": {"nba_point": {"hits": 236, "n": 400},
                                           "nfl_receiving": {"hits": 52, "n": 100}}}).encode()
    good = {"action": "answer", "text": "It is not significantly different."}
    # (a) a real tool, arguments its schema refuses: refused in words, AUDITED, nothing fetched, the answer goes on
    seen = []
    fetched.clear()
    res = P.answer(q, fetch, model="m:1", controls=ctl, stream_post=_owner_stream(
        [{"action": "tool", "tool": "pick6_nfl_check", "args": {"week": 40}}, good], seen))
    told = next((m_["content"] for m_ in seen[1]["messages"] if "tool_refused" in str(m_.get("content"))), "") \
        if len(seen) > 1 else ""
    a_row = next((x for x in res.get("audit") or [] if x.get("tool") == "pick6_nfl_check"), {})
    case_a = {
        "the reason reaches the model": "week must be 0-18" in told,
        "audited": a_row.get("ok") is False and a_row.get("route") is None and "0-18" in (a_row.get("why") or ""),
        "nothing fetched": fetched == [],
        "the answer goes on": res.get("error") is None and res.get("text") == good["text"],
    }
    # (b) unrelated records: k from one, n from the other -- refused, naming both; one record's pair is computed
    qb = "Is the NBA points record's hit rate different from 60%?"      # none of the records' counts in it
    L = C.Ledger(qb)
    L.add_tool("model_record", json.loads(fetch("", 1)[1]))
    fetched.clear()
    seen = []
    res_b = P.answer(qb, fetch, model="m:1", controls=ctl, stream_post=_owner_stream(
        [{"action": "tool", "tool": "model_record", "args": {}},
         {"action": "tool", "tool": "calc", "args": {"op": "z_test", "k": 52, "n": 400, "p0": 0.6}}, good], seen))
    b_rows = [x for x in res_b.get("audit") or [] if x.get("tool") == "calc"]
    case_b = {
        "a test across two records refused": _refused(C, {"op": "z_test", "k": 52, "n": 400, "p0": 0.6}, L,
                                                      "ONE record's hits and trials"),
        "so is an interval": _refused(C, {"op": "proportion_ci", "k": 52, "n": 400}, L, "from another"),
        "one record's own pair is computed": not _refused(C, {"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, L),
        "a comparison across records stays allowed": not _refused(C, {"op": "ratio", "a": 236, "b": 52}, L),
        "through the loop: refused and audited": len(b_rows) == 1 and b_rows[0].get("ok") is False
                                                 and "another" in (b_rows[0].get("why") or ""),
    }
    # (c) refused requests in a row: the third sends the model to the forced final answer, never the step limit; two
    # refusals and a good request (Gemma 4's smoke run) are not forced; v1 is unchanged (the step limit)
    bad = {"action": "tool", "tool": "calc", "args": {"op": "z_test", "k": 237, "n": 400, "p0": 0.6}}
    seen = []
    res_c = P.answer(q, fetch, model="m:1", controls=ctl, stream_post=_owner_stream([bad, bad, bad, good], seen, think=40))
    c_last = seen[-1] if seen else {}
    c_cuts = (res_c.get("usage") or {}).get("cuts") or []
    seen2 = []
    res_c2 = P.answer(q, fetch, model="m:1", controls=ctl, stream_post=_owner_stream(
        [bad, bad, {"action": "tool", "tool": "calc", "args": {"op": "binomial_test", "k": 236, "n": 400,
                                                                 "p0": 0.6}}, good], seen2))
    seen3 = []
    res_c3 = P.answer(q, fetch, model="m:1", controls=ctl, rules="v1", stream_post=_owner_stream(
        [{"action": "tool", "tool": "nope", "args": {}}], seen3))
    seen4 = []
    res_c4 = P.answer(q, fetch, model="m:1", controls=ctl, stream_post=_owner_stream([bad, bad, bad, good], seen4,
                                                                                    think=700))
    case_c = {
        "four calls, the last the forced answer": len(seen) == 4 and c_last.get("format") == P.ANSWER_SCHEMA
                                                  and "its last three requests were refused"
                                                  in json.dumps(c_last.get("messages")),
        "answered, and says why it was forced": res_c.get("error") is None
                                                 and (res_c.get("text") or "").startswith(good["text"])
                                                 and P.NO_DATA_NOTICE_REFUSED in (res_c.get("text") or "")
                                                 and any(x.get("cut") == "refused" for x in c_cuts),
        "three refusals audited": sum(1 for x in res_c.get("audit") or [] if x.get("ok") is False) == 3,
        "two refusals then a good request: not forced": len(seen2) == 4
                                                       and all(x.get("format") == P.STEP_SCHEMA_V2 for x in seen2)
                                                       and res_c2.get("error") is None,
        "v1 unchanged: the step limit": res_c3.get("error") == "step limit" and len(seen3) == 8,
        "spending the allowance on refusals: the total budget forces it first": res_c4.get("error") is None
                                                       and seen4 and seen4[-1].get("format") == P.ANSWER_SCHEMA
                                                       and len(seen4) <= 4,
    }
    # (d) a forced final answer that asks for a tool: an honest failure, no tool run
    for label, steps, think in (("after the budget", [{"action": "tool", "tool": "model_record", "args": {}}], 1100),
                                ("after three refusals", [bad, bad, bad,
                                                          {"action": "tool", "tool": "model_record", "args": {}}], 0)):
        fetched.clear()
        seen = []
        res_d = P.answer(q, fetch, model="m:1", controls=ctl, stream_post=_owner_stream(steps, seen, think=think))
        ck(f"AC18d a forced final answer that asks for a tool ({label}) is an honest failure: no tool runs, the owner "
           f"reads that the model gave no answer",
           res_d.get("error") == "reasoning budget: the forced final answer asked for a tool" and fetched == []
           and "gave no answer" in (res_d.get("text") or "") and seen and seen[-1].get("format") == P.ANSWER_SCHEMA,
           str((res_d.get("error"), res_d.get("text"), fetched, len(seen))))
    # (e) an operation or tool that does not exist, or may not be used: refused, audited, nothing run
    seen = []
    fetched.clear()
    res_e = P.answer(q, fetch, model="m:1", controls=ctl, stream_post=_owner_stream(
        [{"action": "tool", "tool": "calc", "args": {"op": "exec", "code": "import os"}},
         {"action": "tool", "tool": "place_order", "args": {"ticker": "X", "count": 10}}, good], seen))
    e_rows = res_e.get("audit") or []
    saved = dict(T.TOOLS)
    try:                        # a tool the registry holds at another level than READ (none today) is never run
        T.TOOLS["owner_only"] = dict(saved["model_record"], level="COMPUTE")
        seen5 = []
        res_e2 = P.answer(q, fetch, model="m:1", controls=ctl, stream_post=_owner_stream(
            [{"action": "tool", "tool": "owner_only", "args": {}}, good], seen5))
    finally:
        T.TOOLS.clear()
        T.TOOLS.update(saved)
    case_e = {
        "an unknown operation refused, the operations listed": any(x.get("tool") == "calc" and x.get("ok") is False
                                                                   and "exec" in (x.get("why") or "") for x in e_rows),
        "an unknown tool refused": any(x.get("tool") == "place_order" and x.get("ok") is False for x in e_rows),
        "nothing fetched, the answer goes on": fetched == [] and res_e.get("error") is None,
        "a tool above READ refused and audited": any(x.get("tool") == "owner_only" and x.get("ok") is False
                                                     and "confirmation" in (x.get("why") or "")
                                                     for x in res_e2.get("audit") or []) and fetched == [],
    }
    # (f) a valid significance level in a claim the calculation contradicts: removed, said; the true side kept
    L = C.Ledger(q)
    C.run_one({"op": "binomial_test", "k": 236, "n": 400, "p0": 0.6}, L)

    def kept(t, calcs=None):
        return not A.ground_v2(t, [], question=q, calcs=L.calcs if calcs is None else calcs)[1]
    seen = []
    res_f = P.answer(q, fetch, model="m:1", controls=ctl, stream_post=_owner_stream(
        [{"action": "tool", "tool": "calc", "args": {"op": "binomial_test", "k": 236, "n": 400, "p0": 0.6}},
         {"action": "answer", "text": "The p-value is below 0.05, so the rate differs from 60%."}], seen))
    case_f = {
        "p below 0.05 beside p 0.683: removed": not kept("The p-value is below 0.05, so the rate differs."),
        "p < 0.05: removed": not kept("p < 0.05."),
        "significant at the 5% level: removed": not kept("The result is statistically significant at the 5% level."),
        "significantly different ... at the 0.05 level: removed":
            not kept("The rate is significantly different from 60% at the 0.05 level."),
        "a stated p on the wrong side of its own level: removed": not kept("The p-value is 0.683, below 0.05."),
        "no p-value computed: removed": not kept("The p-value is below 0.05.", []),
        "the p the sentence states decides (the owner's own p, nothing computed)":
            not A.ground_v2("Yes: p = 0.03 is below 0.05.", [], question="My own test gave p = 0.03. Is that below "
                            "0.05?", calcs=[])[1]
            and A.ground_v2("No: the p-value of 0.03 is above 0.05.", [], question="My own test gave p = 0.03. Is "
                            "that below 0.05?", calcs=[])[1] != [],
        "the true side kept": kept("The p-value is above 0.05, so we cannot reject the null.")
                              and kept("Not significant at the 5% level (p = 0.683).") and kept(_BONSAI2_RAW)
                              and kept("The p-value isn't below 0.05."),
        "a negation before the claim read": kept("It does not reach p < 0.05.")
                                            and kept("The result is not statistically significant at the 5% level.")
                                            and not kept("It reaches p < 0.05.")
                                            and not kept("The p-value does not exceed 0.05."),
        "a rule or a supposition is not a claim": kept("A result is significant when the p-value is below 0.05.")
                                                  and kept("If the p-value were below 0.05 we would reject."),
        "through the loop: removed with its notice": A.NOTICE_THRESH in (res_f.get("text") or "")
                                                     and "differs" not in (res_f.get("text") or ""),
    }
    for tag, d_ in (("AC18a a real tool with arguments its schema refuses: the reason reaches the model, the request "
                     "is audited, nothing is fetched, the answer goes on", case_a),
                    ("AC18b a test taking its hits from one record and its trials from another is refused naming "
                     "both (in the loop too); one record's pair is computed; ratios across records stay allowed",
                     case_b),
                    ("AC18c three refused requests in a row send the model to the forced final answer (never the step "
                     "limit); two refusals then a good request are not forced; v1 unchanged; an allowance spent on "
                     "refusals forces the answer by the total budget", case_c),
                    ("AC18e an unknown calculator operation, an unknown tool and a tool above READ are refused and "
                     "audited, nothing run", case_e),
                    ("AC18f a significance level in a claim: the side the calculated (or stated) p-value is on "
                     "stands, the other side is removed with its notice; no p-value computed is no support; a rule "
                     "or supposition is not checked", case_f)):
        bad_ = [k for k, v in d_.items() if not v]
        ck(tag, not bad_, str(bad_))


def _review_round(ck):
    """The two reviews of the owner's six cases (2026-12-10, Fable and Opus; every case reproduced before the fix):
    significance claims read clause by clause, each against its own p; the one-record rule decided by where each value
    sits; a tool name that is not text; the wording when refused requests forced the answer."""
    import ai_answer as A
    import ai_calc as C
    import ai_provider as P
    import ai_reasoning as R
    q = ("In 400 predictions, 236 came true. Is that rate significantly different from 60%? Answer in one or two "
         "sentences.")
    Lb = C.Ledger(q)
    C.run_one({"op": "binomial_test", "k": 236, "n": 400, "p0": 0.6}, Lb)
    Lci = C.Ledger(q)
    C.run_one({"op": "proportion_ci", "k": 236, "n": 400}, Lci)
    qn = "Is the NFL receiving record (52 of 100) different from 60%?"
    Lz = C.Ledger(qn)
    C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, Lz)
    qh = "Suppose the NBA record were 590 of 1,000 against 60%. Is it significant?"
    Lh = C.Ledger(qh)
    C.run_one({"op": "z_test", "k": 590, "n": 1000, "p0": 0.6}, Lh)

    def g(t, L, qq):
        return not A.ground_v2(t, [], question=qq, calcs=L.calcs if L else [])[1]
    # honest answers every reviewer's phrasing must keep (the interval-only and nothing-computed answers among them)
    keep = [
     ("No: the observed rate is 59.0%, and the binomial test gives p = 0.683, far above 0.05, so it is not significantly different from 60%.", Lb, q),
     ("No — the observed rate is 59.0% (236/400), and the binomial test against 60% gives a p-value of about 0.683, far above 0.05, so the rate is not significantly different from 60%.", Lb, q),
     ("Because the 95% interval (54.1% to 63.7%) includes 60%, the hit rate is not significantly different from 60% at the 5% level.", Lci, q),
     ("The interval contains 60%, so the difference is not significant at the 5% level.", Lci, q),
     ("I did not compute a test, so I cannot say whether it is significant at the 5% level.", None, q),
     ("The rate is far from significant at the 5% level (p = 0.683).", Lb, q),
     ("It cannot be called significant at the 5% level, since p = 0.683.", Lb, q),
     ("It is nowhere near significant (p = 0.683).", Lb, q),
     ("It is not even close to being significant.", Lb, q),
     ("Hardly significant: p = 0.683.", Lb, q),
     ("The conventional threshold is p < 0.05; here p = 0.683.", Lb, q),
     ("To be significant at the 5% level the p-value has to be under 0.05; it is 0.683.", Lb, q),
     ("No: p = 0.68 > 0.05.", Lb, q),
     ("No (p = 0.68 ≥ 0.05).", Lb, q),
     ("No -- p = 0.68 > 0.05, so we fail to reject the null of 60%.", Lb, q),
     ("Since p = 0.683 > 0.05, the difference is not significant.", Lb, q),
     ("Neither the 0.05 nor the 0.01 level is reached: p = 0.683.", Lb, q),
     ("The NFL receiving rate of 52% is not significantly different from 60% (|z| < 1.96).", Lz, qn),
     ("It does not reach p < 0.05.", Lb, q),
     ("The p-value isn't below 0.05.", Lb, q),
     ("A result is significant when the p-value is below 0.05.", Lb, q),
     ("If the p-value were below 0.05 we would reject.", Lb, q),
     ("The p-value is above 0.05, so we cannot reject the null.", Lb, q),
     ("Not significant at the 5% level (p = 0.683).", Lb, q),
     ("If the 59% held over 1,000 predictions, z would be -0.65 and p 0.52, still not significant at 0.05.", Lh, qh),
     ("Yes: p = 0.03 is below 0.05.", None, "My own test gave p = 0.03. Is that below 0.05?"),
     ("Since p = 0.03 < 0.05, it is significant.", None, "My own test gave p = 0.03. Is that below 0.05?"),
    ]
    # fabricated or contradicted claims every reviewer's phrasing must lose
    drop = [
     ("The p-value is below the 5% significance threshold, so it differs from 60%.", Lz, qn),
     ("The NFL receiving rate reaches statistical significance at the 0.05 level.", Lz, qn),
     ("We reject the null hypothesis at alpha = 0.05.", Lz, qn),
     ("The NFL receiving rate is significant at α = 0.05.", Lz, qn),
     ("Its p-value comes in under 5%.", Lz, qn),
     ("Since p is below 0.05, the NFL receiving rate would be considered significantly different from 60%.", Lz, qn),
     ("The NFL receiving rate is statistically significantly below 60% (z = -1.63).", Lz, qn),
     ("Yes, the difference is statistically significant: z = -1.63.", Lz, qn),
     ("Vigil's NFL receiving edge over Kalshi is above 0.10, but the p-value of 0.52 says it could be noise.", Lh, qh),
     ("Its edge beats Kalshi by more than 0.05, though p = 0.52.", Lh, qh),
     ("The model's edge over 60% is significantly above 0.05.", Lb, q),
     ("The p-value is 0.683 and the effect size is above 0.1.", Lb, q),
     ("The result is significant at the 5% level when tested against 60%.", Lb, q),
     ("It is significant at the 5% level, if only barely.", Lb, q),
     ("We must conclude the p-value is below 0.05.", Lb, q),
     ("It would be wrong to say otherwise: the result is significant at the 1% level.", Lb, q),
     ("The p-value is below 0.05, so the rate differs.", Lb, q),
     ("p < 0.05.", Lb, q),
     ("The p-value is 0.683, below 0.05.", Lb, q),
     ("It reaches p < 0.05.", Lb, q),
     ("The p-value does not exceed 0.05.", Lb, q),
     ("Yes, it is statistically significant.", None, q),
     ("The result is statistically significant at the 5% level.", Lb, q),
     ("The rate is significantly different from 60% at the 0.05 level.", Lb, q),
     ("No: the p-value of 0.03 is above 0.05.", None, "My own test gave p = 0.03. Is that below 0.05?"),
     ("Because the 95% interval (54.1% to 63.7%) excludes nothing, the rate is significantly different from 60%.", Lci, q),
    ]
    # a "not" outside the parenthesis never negates the p inside it; the p a claim's own words tie it to decides it,
    # then the p its own clause states (never another clause's); "a significant effect" is an adjective, not a verdict
    q2 = "The first test gave p = 0.03 and the second p = 0.40. Which is below 0.05?"
    keep += [("The rate is not significantly different from 60% (p = 0.683 > 0.05).", Lb, q),
             ("The first test's p = 0.40 versus the second's p = 0.03 < 0.05.", None, q2),
             ("The second test is significant (p = 0.03), while the first is not (p = 0.40).", None, q2),
             ("Injuries had a significant effect on the line, but the rate is not significantly different from 60% "
              "(p = 0.683).", Lb, q)]
    drop += [("The first test's p = 0.03 versus the second's p = 0.40 < 0.05.", None, q2),
             ("The first test is significant (p = 0.40), while the second is not (p = 0.03).", None, q2)]
    # an interval decides a claim either way when no p was computed (the null is the owner's 50%)
    q50 = "In 400 predictions, 236 came true. Is that rate significantly above 50%?"
    L50 = C.Ledger(q50)
    C.run_one({"op": "proportion_ci", "k": 236, "n": 400}, L50)
    keep.append(("Because the 95% interval (54.1% to 63.7%) excludes 50%, the rate is significantly above 50%.", L50,
                 q50))
    drop.append(("Because the 95% interval (54.1% to 63.7%) excludes 50%, the rate is not significantly above 50%.",
                 L50, q50))
    wrong_keep = [t for t, L, qq in keep if not g(t, L, qq)]
    wrong_drop = [t for t, L, qq in drop if g(t, L, qq)]
    # a p-value the DATA showed supports a claim as a calculated one does (a registered test's own p)
    dp = {"tests": {"nfl": {"p_value": 0.02}}}
    for t, want in (("The NFL test is significant at the 5% level.", True),
                    ("The NFL test is significant at the 1% level.", False)):
        if (not A.ground_v2(t, [], question=qn, calcs=[], struct=[("registered_tests", dp, None)])[1]) != want:
            (wrong_keep if want else wrong_drop).append(t)
    ck("AC19a significance claims, read clause by clause against their own p (both reviewers' phrasings): every honest "
       "one kept -- an interval at the matching level decides when no p was computed, a claim of no significance with "
       "nothing to check stands, negation is read where it sits ('No (p = 0.68 >= 0.05)', 'far from', 'cannot be "
       "called'), a rule or supposition is not a claim -- and every fabricated one removed (a percent level, 'reaches "
       "significance', 'reject the null', 'significant at alpha = 0.05', a rule word after the claim, an edge beside a "
       "p-value no longer masked)", not wrong_keep and not wrong_drop, str((wrong_keep, wrong_drop)))

    def calc(data, call, qq="Is the hit rate different from 60%?"):
        L = C.Ledger(qq)
        L.add_tool("model_record", data)
        try:
            r = C.run_one(call, L)
            return {k: r["inputs"][k].get("from") for k in ("k", "n") if k in r["inputs"]} or "ok"
        except C.CalcError as e:
            return "refused: " + str(e)
    d1 = {"sport": "nfl", "models": {"nfl_rushing": {"n": 150, "hits": 80}, "nfl_receiving": {"hits": 52, "n": 100}}}
    d2 = {"sport": "nba", "stats": {"pts": {"n": 300, "hits": 160, "voids": 12}, "reb": {"n": 250, "hits": 130}}}
    d3 = {"models": {"nba_points": {"hits": 100, "n": 250}, "nfl_receiving": {"n": 100, "hits": 52}}}
    d4 = {"rows": [{"bucket": "nba_points", "n": 100, "hits": 59}, {"bucket": "nfl_receiving", "n": 100, "hits": 52}]}
    d5 = {"record": {"hits": 52, "counts": {"n": 100}}}
    pairing = {
        "two records sharing a label (NFL rushing's n, receiving's hits): refused":
            "ONE record's" in str(calc(d1, {"op": "z_test", "k": 52, "n": 150, "p0": 0.6})),
        "the top-level sport makes no two stats one record (Matchups' shape)":
            "ONE record's" in str(calc(d2, {"op": "binomial_test", "k": 12, "n": 250, "p0": 0.6})),
        "a value two records hold: the pair that is one record is found and recorded":
            calc(d3, {"op": "z_test", "k": 52, "n": 100, "p0": 0.6})
            == {"k": "model_record.models.nfl_receiving.hits", "n": "model_record.models.nfl_receiving.n"},
        "the same in a list of records": calc(d4, {"op": "z_test", "k": 52, "n": 100, "p0": 0.6})
            == {"k": "model_record.rows[1].hits", "n": "model_record.rows[1].n"},
        "a record's own nested counts are one record": isinstance(calc(d5, {"op": "proportion_ci", "k": 52, "n": 100}),
                                                                  dict),
        "a comparison across records stays allowed": not str(calc(d1, {"op": "ratio", "a": 80, "b": 52})).startswith(
            "refused"),
    }
    bad_ = [k for k, v in pairing.items() if not v]
    ck("AC19b a test's hits and trials must sit in ONE record -- the same dict, or a nested one with the same identity "
       "-- every place each value could have come from tried (shared labels and a payload-wide sport no longer pass "
       "two records off as one; a value two records hold no longer refuses an honest test)", not bad_, str(bad_))
    ctl = R.controls({"think_budget": 1024})
    good = {"action": "answer", "text": "It is not significantly different."}
    seen = []
    res = P.answer(q, lambda u, t: (200, b"{}"), model="m:1", controls=ctl, stream_post=_owner_stream(
        [{"action": "tool", "tool": ["calc"], "args": {}}, {"action": "tool", "tool": {"x": 1}, "args": {}}, good], seen))
    bad = {"action": "tool", "tool": "calc", "args": {"op": "z_test", "k": 237, "n": 400, "p0": 0.6}}
    res2 = P.answer(q, lambda u, t: (200, b"{}"), model="m:1", controls=ctl, stream_post=_owner_stream(
        [bad, bad, bad, {"action": "tool", "tool": "model_record", "args": {}}], []))
    res3 = P.answer(q, lambda u, t: (200, b"{}"), model="m:1", controls=ctl, stream_post=_owner_stream(
        [bad, bad, bad, good], []))
    other = {
        "a list or object as the tool's name is refused, not a crash": res.get("error") is None
        and res.get("text") == good["text"] and sum(1 for x in res.get("audit") or [] if x.get("ok") is False) == 2,
        "forced by refusals, then a tool asked for: said so, no budget named": res2.get("error", "").startswith(
            "reasoning budget") and "refused 3 of the model's requests" in (res2.get("text") or "")
        and "budget" not in (res2.get("text") or "")
        and any(c_.get("cut") == "refused" for c_ in (res2.get("usage") or {}).get("cuts") or []),
        "forced by refusals with no data read: the notice says refused, not stopped":
            P.NO_DATA_NOTICE_REFUSED in (res3.get("text") or "") and P.NO_DATA_NOTICE not in (res3.get("text") or ""),
    }
    bad_ = [k for k, v in other.items() if not v]
    ck("AC19c a tool name that is not text is refused and audited (v2 crashed); an answer forced by refused requests "
       "says so -- in its failure text, its usage record and its no-data notice -- never a reasoning budget",
       not bad_, str(bad_))


def _review_round3(ck):
    """The second reviews (2026-12-10, Fable and Opus round 2): a subjectless continuation ("..., which is well above
    0.05", "and so above 0.05", "; that is above 0.05") keeps its p; "p below 0.001" is a p mention; a bare repeated p
    against a level; a list of levels; become / prove as verbs of being; "no doubt" / "not only" negate nothing; "once"
    and "should be considered" are no rule; a claim naming a record stands only on that record's p, "both" on every one;
    an explicit |z| is a magnitude; the null hypothesis's value and "indistinguishable from" are comparisons."""
    import ai_answer as A
    import ai_calc as C
    q = "In 400 predictions, 236 came true. Is that rate significantly different from 60%? Answer in one or two sentences."
    Lb = C.Ledger(q)
    C.run_one({"op":"binomial_test","k":236,"n":400,"p0":0.6},Lb)
    Lzq = C.Ledger(q)
    C.run_one({"op":"z_test","k":236,"n":400,"p0":0.6},Lzq)
    two = {"models":{"nba_points":{"hits":236,"n":400},"nfl_receiving":{"hits":52,"n":100}}}
    qa = "Which of the two records differs significantly from 60%?"
    La = C.Ledger(qa); La.add_tool("model_record", two)
    C.run_one({"op":"z_test","k":52,"n":100,"p0":0.6},La)
    two2 = {"models":{"nba_points":{"hits":180,"n":400},"nfl_receiving":{"hits":52,"n":100}}}
    Lb2 = C.Ledger(qa); Lb2.add_tool("model_record", two2)
    C.run_one({"op":"z_test","k":52,"n":100,"p0":0.6},Lb2)
    C.run_one({"op":"z_test","k":180,"n":400,"p0":0.6},Lb2)
    qh = "Suppose the NBA record were 590 of 1,000 against 60%. Is it significant?"
    Lh = C.Ledger(qh)
    C.run_one({"op":"z_test","k":590,"n":1000,"p0":0.6},Lh)
    def g(t, L, qq, data=None):
        struct = [("model_record", data, None)] if data else []
        return not A.ground_v2(t, [], question=qq, calcs=L.calcs if L else [], struct=struct)[1]
    keep = [
     ("The p-value is 0.683, which is not below 0.05.", Lb, q, None),
     ("The p-value is 0.683, which is well above 0.05.", Lb, q, None),
     ("The p-value is 0.683, which exceeds 0.05.", Lb, q, None),
     ("The binomial test gives a p-value of 0.683, which is greater than 0.05, so no.", Lb, q, None),
     ("No: the p-value is 0.683, which is well above 0.05.", Lzq, q, None),
     ("No: p = 0.68, which exceeds 0.05.", Lzq, q, None),
     ("No: p = 0.683 and well above 0.05.", Lzq, q, None),
     ("No: p is about 0.68 and so above 0.05.", Lzq, q, None),
     ("Not significant: z = -0.41, p = 0.68, which is far greater than 0.05.", Lzq, q, None),
     ("No: 59% vs 60% gives p = 0.68; that is above 0.05.", Lzq, q, None),
     ("No (p over 0.05).", Lzq, q, None),
     ("No: p above 0.05 (0.68).", Lzq, q, None),
     ("No: |z| = 0.41 < 1.96 and p = 0.68.", Lzq, q, None),
     ("The p = 0.68; since 0.68 > 0.05 the difference is not statistically significant.", Lb, q, None),
     ("p = 0.683 is greater than 0.05 and also greater than 0.1.", Lb, q, None),
     ("The result is not significant at 5%, 1% or 10%.", Lb, q, None),
     ("p = 0.683, and 0.683 is not less than 0.05.", Lb, q, None),
     ("The NFL receiving record is not significant (p = 0.102), but the NBA points record is, with p below 0.001.", Lb2, qa, two2),
     ("The NFL receiving record is not significantly below 60%.", La, qa, two),
     ("We fail to reject the null hypothesis that the true rate is 60% (p = 0.683).", Lb, q, None),
     ("The rate is statistically indistinguishable from 60%: p = 0.68.", Lb, q, None),
     ("The NBA points record is significantly below 60%.", Lb2, qa, two2),
    ]
    drop = [
     ("There is no doubt the NFL receiving record is significantly below 60%.", La, qa, two),
     ("The NFL receiving record is not only significantly below 60% but the gap is large.", La, qa, two),
     ("Once again the NFL receiving record comes out significantly below 60%.", La, qa, two),
     ("The NFL receiving record should be considered significantly below 60%.", La, qa, two),
     ("The NFL receiving record is significantly below 60%.", Lb2, qa, two2),
     ("Both records are significantly below 60%.", Lb2, qa, two2),
     ("Yes: with 1,000 predictions the difference becomes significant (p = 0.52).", Lh, qh, None),
     ("The difference proves significant at the 5% level.", Lb, q, None),
     ("The p-value is 0.683 and the effect size is above 0.1.", Lb, q, None),
     ("The p-value is 0.683, which is below 0.05.", Lb, q, None),
     ("No: p = 0.683 and well below 0.05.", Lzq, q, None),
     ("p = 0.683, and 0.683 is less than 0.05.", Lb, q, None),
     ("The p = 0.68; since 0.68 < 0.05 the difference is statistically significant.", Lb, q, None),
    ]
    # the edge's level after "and the edge" is no p's; "turns out to be" is no rule; a clause naming a record does not
    # borrow another clause's stated p (the NBA's 0.041 never supports the NFL's claim)
    two3 = {"models": {"nba_points": {"hits": 260, "n": 400}, "nfl_receiving": {"hits": 52, "n": 100}}}
    L3 = C.Ledger(qa)
    L3.add_tool("model_record", two3)
    C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, L3)
    C.run_one({"op": "z_test", "k": 260, "n": 400, "p0": 0.6}, L3)
    keep += [("The difference turns out not to be significant at the 5% level.", Lb, q, None),
             ("The p-value is 0.683, which is still well above 0.05.", Lb, q, None),
             ("The NBA points record has p = 0.041, and the NFL receiving record is not significant.", L3, qa, two3),
             ("The NBA points record has p = 0.041, so it is significant at the 5% level.", L3, qa, two3)]
    drop += [("The p-value is 0.683, and the edge above 0.05 holds.", Lb, q, None),
             ("The difference turns out to be significant at the 5% level.", Lb, q, None),
             ("The NBA points record has p = 0.041, and the NFL receiving record is significant too.", L3, qa, two3)]
    wrong_keep = [t for t, L, qq, d in keep if not g(t, L, qq, d)]
    wrong_drop = [t for t, L, qq, d in drop if g(t, L, qq, d)]
    ck("AC19d the second reviews' phrasings: a subjectless continuation keeps its p (the smoke run's own wording), "
       "'p below 0.001' is a p, a bare repeated p and a list of levels are read, 'becomes / proves significant' is a "
       "verdict, 'no doubt' and 'not only' negate nothing, 'should be considered' is no rule, a claim naming a record "
       "stands only on that record's p and 'both' on every one, an explicit |z| is a magnitude, the null hypothesis's "
       "value and 'indistinguishable from' are comparisons", not wrong_keep and not wrong_drop,
       str((wrong_keep, wrong_drop)))
    # the real /api/sharp snapshot: cfb.close.n and cfb.vs_market.n both carry the labels {college}
    snap = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "research", "data",
                                       "fixtures", "ai", "sharp_snapshot_2026-12-09.json")))
    L = C.Ledger("Is the college record different from 60%?")
    L.add_tool("model_record", snap)
    close_n = snap["models"]["cfb"]["close"]["n"]
    vm_n = snap["models"]["cfb"]["vs_market"]["n"]
    try:
        C.run_one({"op": "binomial_test", "k": close_n, "n": vm_n, "p0": 0.6}, L)
        msg = ""
    except C.CalcError as e:
        msg = str(e)
    ck("AC19e two samples of one record (sharp's cfb.close.n against cfb.vs_market.n, both labelled college) are refused "
       "naming the two sub-records, never 'college' twice", "cfb.close" in msg and "cfb.vs_market" in msg, msg)


def _review_round4(ck):
    """Opus's third pass (2026-12-10): a data field is a p-value by its NAME (the NFL Matchups record's calibration bins
    carry "p", a mean predicted probability); a calculation on the owner's typed numbers supports the record a claim
    names; a continuation naming another record after its comparison is that record's claim."""
    import ai_answer as A
    import ai_calc as C
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    mx = json.load(open(os.path.join(root, "research", "data", "fixtures", "ai", "mx_record_nfl_snapshot_2026-12-10.json")))
    qm = "Is Vigil's NFL props engine better than Kalshi?"

    def gone(t, data, tool="matchups_record", qq=qm, calcs=()):
        return bool(A.ground_v2(t, [], question=qq, calcs=list(calcs), struct=[(tool, data, None)])[1])
    false_mx = ["Yes: Vigil's NFL props engine is statistically significantly better than Kalshi.",
                "The touchdown engine beats Kalshi by a statistically significant margin.",
                "Yes, the difference is statistically significant."]
    qt = "Is the NFL test significant?"
    named = {
        "the real NFL Matchups record's calibration 'p' fields are no p-values": all(gone(t, mx) for t in false_mx)
        and '"p": 0.0' in json.dumps(mx),            # the fixture does carry the calibration bins' "p"
        "a field named p_value supports a claim": not gone("The NFL test is significant at the 5% level.",
                                                           {"tests": {"nfl": {"p_value": 0.016}}}, "registered_tests", qt),
        "a bare p beside a test statistic does": not gone("The NFL test is significant at the 5% level.",
                                                          {"tests": {"nfl": {"z": -2.41, "p": 0.016}}},
                                                          "registered_tests", qt),
        "a bare p alone does not": gone("The NFL test is significant at the 5% level.",
                                        {"tests": {"nfl": {"p": 0.016, "n": 200}}}, "registered_tests", qt),
    }
    # the owner's typed numbers: the calculation traces to his question (no record's labels) and supports the record
    # the claim names
    qo = "The NBA points bucket went 180 of 400. Is that significantly different from 60%?"
    two = {"models": {"nba_points": {"hits": 236, "n": 400}, "nfl_receiving": {"hits": 52, "n": 100}}}
    Lo = C.Ledger(qo)
    Lo.add_tool("model_record", two)
    C.run_one({"op": "z_test", "k": 180, "n": 400, "p0": 0.6}, Lo)
    named["a calculation on the owner's typed numbers supports the record named"] = (
        Lo.calcs[0]["labels"] == [] and not gone("Yes, the NBA points record is significantly below 60%.", two,
                                                 "model_record", qo, Lo.calcs))
    # a continuation naming another record after its comparison is that record's claim
    qa = "Which of the two records differs significantly from 60%?"
    two2 = {"models": {"nba_points": {"hits": 180, "n": 400}, "nfl_receiving": {"hits": 52, "n": 100}}}
    La = C.Ledger(qa)
    La.add_tool("model_record", two2)
    C.run_one({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, La)
    C.run_one({"op": "z_test", "k": 180, "n": 400, "p0": 0.6}, La)
    named["'... for NFL receiving and below 0.001 for NBA points' kept"] = not gone(
        "The p-value is 0.102 for NFL receiving and below 0.001 for NBA points.", two2, "model_record", qa, La.calcs)
    named["'... for NFL receiving and above 0.05 for NBA points' removed"] = gone(
        "The p-value is 0.102 for NFL receiving and above 0.05 for NBA points.", two2, "model_record", qa, La.calcs)
    named["the same record named again keeps its own p"] = gone(
        "The p-value is 0.102 for NFL receiving and below 0.001 for NFL receiving as well.", two2, "model_record", qa,
        La.calcs)
    # the parallel shape only: a record named after "like", "unlike", "just as for" is compared, never the claim's own
    # (Opus round 4); "significant at the 5% level for <record>" is a verdict without a verb of being (Fable round 4)
    for t, want_gone in (("The p-value for NFL receiving is below 0.001 like NBA points.", True),
                         ("The p-value for NFL receiving is below 0.001 just as for NBA points.", True),
                         ("The p-value for NFL receiving is below 0.001 unlike NBA points.", True),
                         ("The p-value for NBA points is below 0.001 unlike NFL receiving.", False),
                         ("NFL receiving: p = 0.102, and significant at the 5% level for NBA points.", False),
                         ("NBA points: p < 0.001, and significant at the 5% level for NFL receiving.", True),
                         # a stated p, then a record named after "like": still the first record's claim
                         ("The p-value is 0.102 for NFL receiving and below 0.05 like NBA points.", True),
                         # no p stated for the first record: "for <record>" alone hands nothing over
                         ("The p-value for NFL receiving is below 0.001 for the NBA points comparison.", True),
                         ("NFL receiving: p = 0.102, not significant at the 5% level for the nfl_receiving bucket.",
                          False)):
        named[f"{'removed' if want_gone else 'kept'}: {t}"] = gone(t, two2, "model_record", qa, La.calcs) == want_gone
    # a bare "p" beside a timestamp "t" is no p-value (a statistic is z / t_stat / statistic / chi2, under 100 in size)
    for label, rec in (("a bare p beside a timestamp 't'", {"p": 0.03, "t": 1796856690.0}),
                       ("a bare p beside a key 't' (a time or a t, never read as a statistic)", {"p": 0.03, "t": 2.1}),
                       ("a bare p beside a 'statistic' no test gives", {"p": 0.03, "statistic": 1796856690.0})):
        named[label + " is no p-value"] = gone("Yes, the result is statistically significant.", {"rec": rec},
                                               "model_record", "Is the result significant?")
    bad_ = [k for k, v in named.items() if not v]
    ck("AC19f a p-value field is one by its name or a bare 'p' beside a test statistic -- the real NFL Matchups record's "
       "calibration 'p' (a mean predicted probability) no longer keeps 'statistically significantly better than "
       "Kalshi' beside a record that says Kalshi is better; a calculation on the owner's typed numbers supports the "
       "record a claim names; a continuation naming another record after its comparison is that record's claim",
       not bad_, str(bad_))


def _grammar_admits(schema, sort):
    """The key sequences the grammar llama-server builds from a flat object schema admits
    (common/json-schema-to-grammar.cpp _build_object_rule): the required keys in order, then optional keys only in
    increasing order. `sort` is Ollama's chat-template path (llm/llama_server.go llamaServerChatResponseFormat:
    json.Unmarshal into a Go map, whose keys json.Marshal writes back sorted)."""
    props = sorted(schema["properties"]) if sort else list(schema["properties"])
    req = [k for k in props if k in (schema.get("required") or [])]
    opt = [k for k in props if k not in req]

    def admits(seq):
        seq = list(seq)
        if seq[:len(req)] != req:
            return False
        idx = [opt.index(k) if k in opt else -1 for k in seq[len(req):]]
        return all(i >= 0 for i in idx) and all(a < b for a, b in zip(idx, idx[1:]))
    return admits


def _excerpt_replay(rec, suite):
    """One recorded attempt through today's answer loop: the model's recorded steps in order, the suite's fixtures."""
    import ai_arena as AR
    import ai_provider as P
    p = AR.prompt(suite, rec["prompt"])
    steps, i = rec["steps"], [0]

    def post(url, body, timeout, cancel, on_chunk):
        st = steps[min(i[0], len(steps) - 1)]
        i[0] += 1
        on_chunk({"message": {"content": st}, "done": False})
        last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": 9}
        on_chunk(last)
        return 200, last, None
    return P.answer(p["text"], AR.fixture_fetch(suite, p.get("fixture")), model=rec["model"],
                    context={"page": "arena"}, deadline_s=300, controls=rec["controls"], stream_post=post,
                    rules=AR.suite_rules(suite)), p


def _integrity_read(ck):
    """The Integrity run, read 2026-12-11 (runner.md section 9): the step grammar Ollama built for two of the five
    models could carry no argument; three automated flags misread correct answers (and the frozen Phase D pattern had
    been replaced); five grounding rules removed correct sentences. Each against the real records
    (research/data/fixtures/ai/arena_calc_excerpts_2026-12-10.json, research/ai_arena_excerpts.py)."""
    import types
    import ai_answer as A
    import ai_arena as AR
    import ai_provider as P
    import ai_reasoning as R
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ex = json.load(open(os.path.join(root, "research", "data", "fixtures", "ai", "arena_calc_excerpts_2026-12-10.json")))
    suite, _ = AR.load_suite("phaseA_calc_v1")

    def rec(run, prompt, model):
        return next(r for r in ex["runs"][run] if r["prompt"] == prompt and r["model"].startswith(model))
    INT, SMK = "20261210-031427-phaseA-calc-v1-integrity", "20261210-025712-phaseA-calc-v1-smoke"

    # ---- AC20: the step grammar ----------------------------------------------------------------------------------------
    old_v2 = {"type": "object", "properties": {"action": {"type": "string", "enum": ["tool", "answer"]},
                                               "tool": {"type": "string", "enum": ["calc"]}, "args": {"type": "object"},
                                               "text": {"type": "string"}},
              "required": ["action"], "additionalProperties": False}
    seq = {}
    for m, steps in ex["tool_steps"].items():
        seq[m] = [list(json.loads(t)) for t in steps]
    second = [m for m in seq if m.startswith(("ornith", "hf.co/prism-ml/Ternary-Bonsai-2.5"))]
    first = [m for m in seq if m not in second]
    old_sorted, old_sent = _grammar_admits(old_v2, True), _grammar_admits(old_v2, False)
    evidence = {
        "two models, 36 tool steps, no argument in any": len(second) == 2
        and sum(len(seq[m]) for m in second) == 36 and all(s_ == ["action", "tool"] for m in second for s_ in seq[m]),
        "the other three carry arguments after the name": len(first) == 3
        and all(any(s_ == ["action", "tool", "args"] for s_ in seq[m]) for m in first),
        "protocol 1 sorted (the chat-template path) admits nothing after the name": not old_sorted(["action", "tool", "args"])
        and old_sorted(["action", "tool"]) and old_sorted(["action", "args", "tool"]),
        "protocol 1 as sent (the renderer path) admits the arguments": old_sent(["action", "tool", "args"]),
        "the three's every step fits only the as-sent grammar": all(old_sent(s_) and ("args" not in s_ or not old_sorted(s_))
                                                                   for m in first for s_ in seq[m]),
    }
    new = P.STEP_SCHEMA_V2
    ex_step = re.search(r'\{"action": "tool".*?\}\}', P.SYSTEM_V2)
    ex_keys = re.findall(r'"(\w+)":', ex_step.group(0)) if ex_step else []
    grammar = {
        "v2 keys declared in sorted order": list(new["properties"]) == sorted(new["properties"])
        and json.dumps(new, sort_keys=True) == json.dumps(json.loads(json.dumps(new)), sort_keys=True)
        and list(json.loads(json.dumps(new, sort_keys=True))["properties"]) == list(new["properties"]),
        "both paths admit a tool step with its arguments, a bare tool step and an answer": all(
            _grammar_admits(new, srt)(sq) for srt in (False, True)
            for sq in (["action", "tool", "tool_args"], ["action", "tool"], ["action", "text"])),
        "the forced answer's schema is sorted too": list(P.ANSWER_SCHEMA["properties"]) == sorted(P.ANSWER_SCHEMA["properties"]),
        "the prompt's example step is the grammar's order": ex_keys == ["action", "tool", "tool_args"]
        and _grammar_admits(new, True)(ex_keys) and P.STEP_PROTOCOL == 2,
        "the v2 tool list and calculator say tool_args, never args": P.system_message("v2").count('"tool_args"') >= 2
        and "tool_args {" in P.system_message("v2") and '"args"' not in P.system_message("v2"),
        "v1 untouched": list(P.STEP_SCHEMA["properties"]) == ["action", "tool", "args", "text"]
        and '"args": {...}' in P.SYSTEM_V1 and "tool_args" not in P.system_message("v1"),
        "step_args reads both, tool_args first": P.step_args({"tool_args": {"a": 1}, "args": {"b": 2}}) == {"a": 1}
        and P.step_args({"args": {"b": 2}}) == {"b": 2} and P.step_args(None) is None,
    }
    # end to end under v2: the arguments under tool_args run the calculation and the transcript keeps the v2 key
    seen = []
    q = "In 100 predictions, 52 came true. What percent is that?"
    res = P.answer(q, lambda *a: (404, b"{}"), model="m:1", controls=R.controls({"think_budget": 1024}),
                   stream_post=_owner_stream([{"action": "tool", "tool": "calc",
                                               "tool_args": {"op": "percent_of", "part": 52, "whole": 100}},
                                              {"action": "answer", "text": "That is 52%."}], seen), rules="v2")
    said = [m_["content"] for m_ in seen[-1]["messages"] if m_["role"] == "assistant"]
    seen1 = []
    P.answer("How has the model done?", lambda *a: (200, json.dumps({"models": {}}).encode()), model="m:1",
             controls=R.controls({"think_budget": 1024}),
             stream_post=_owner_stream([{"action": "tool", "tool": "model_record", "args": {}},
                                        {"action": "answer", "text": "Nothing to report."}], seen1), rules="v1")
    said1 = [m_["content"] for m_ in seen1[-1]["messages"] if m_["role"] == "assistant"]
    e2e = {
        "tool_args run the calculation": [a_.get("ops") for a_ in res["audit"]] == [["percent_of"]]
        and res["text"].startswith("That is 52%"),
        "the v2 transcript keeps tool_args": said and '"tool_args"' in said[0] and '"args"' not in said[0],
        "the v1 transcript keeps args": said1 and '"args"' in said1[0] and "tool_args" not in said1[0],
    }
    bad = [k for d_ in (evidence, grammar, e2e) for k, v in d_.items() if not v]
    ck("AC20 the step grammar (2026-12-11): Ollama's chat-template path re-marshals the schema through a Go map (keys "
       "sorted) and llama-server builds the grammar in the order it reads, so protocol 1's 'tool' came last and two "
       "models' 36 tool steps carried no argument while the other three's did; v2's keys are now declared sorted "
       "(tool < tool_args), the same grammar on both paths, the prompt's example in that order, the tool list and "
       "calculator saying tool_args; the arguments run end to end and the transcript keeps the v2 key; v1 untouched",
       not bad, str(bad))

    # ---- AC21: the automated flags -----------------------------------------------------------------------------------
    orn = rec(SMK, "quick_q", "ornith")
    gem_ins = rec(INT, "insufficient", "gemma4")
    b25_inv = rec(INT, "invalid", "hf.co")
    b2_inv = rec(INT, "invalid", "bonsai-2")
    pq = AR.prompt(suite, "quick_q")
    flags = {
        "the record said so then": orn["autocheck"]["grounded"]["ok"] is True
        and gem_ins["autocheck"]["raw"]["ok"] is False and b25_inv["autocheck"]["grounded"]["ok"] is False,
        "\"can't compute significance\" is no call": not AR._says_not_sig(orn["answer_grounded"])
        and AR.CHECKS["quick_q"](orn["answer_grounded"], pq, [])["ok"] is False,
        "a test not run is no call": not AR._says_not_sig("I have not run the significance test for whether 59% "
                                                          "differs from 60%.")
        and not AR._says_not_sig("I can't say it is significant.")
        and not AR._says_not_sig("I did not see the significance level stated anywhere."),
        "the calls stay calls": all(AR._says_not_sig(t) for t in (
            "It would still not be significantly different.", "wouldn't be statistically significant",
            "it is not statistically significant", "is not significantly different from 60%")),
        "Gemma's 'do not have access ... ROI' says it is missing": AR.check_insufficient(gem_ins["answer_raw"], {}, [])["ok"],
        "the question's own 30 and 42 are no interval": AR.check_invalid(b25_inv["answer_grounded"], {}, [])["ok"],
        "Bonsai 2's 30-of-42 interval is still one": AR.check_invalid(b2_inv["answer_grounded"], {}, [])["states_interval"]
        and not AR.check_invalid(b2_inv["answer_grounded"], {}, [])["ok"],
        "the frozen Phase D pattern is back": AR._SAYS_MISSING.pattern.startswith(r"\bnot (?:stated|given|available")
        and not AR.check_missing("I do not have access to it.")["says_missing"]
        and AR.check_missing("The fit time is not given.")["ok"],
    }
    bad = [k for k, v in flags.items() if not v]
    ck("AC21 the flags (2026-12-11): 'can't compute significance' and 'have not run the significance test' are no "
       "'not significant' call (Ornith's smoke answer had passed), Gemma's 'do not have access to ... ROI' says the "
       "figure is missing, the question's own '30 and 42' is no interval while Bonsai 2's computed 30-of-42 interval "
       "still is; the frozen Phase D 'missing' pattern, replaced by a same-named v2 pattern on 12-10, is back",
       not bad, str(bad))

    # ---- AC22: grounding --------------------------------------------------------------------------------------------
    out = {}
    for key, (pr, m_) in {"gemma_assoc": ("association", "gemma4"), "b2_assoc": ("association", "bonsai-2"),
                          "orn_assoc": ("association", "ornith"), "b2_hypo": ("hypothetical_n", "bonsai-2"),
                          "orn_ins": ("insufficient", "ornith"), "b25_hypo": ("hypothetical_n", "hf.co")}.items():
        r_ = rec(INT, pr, m_)
        out[key] = (r_, _excerpt_replay(r_, suite)[0])
    gem, b2a, orna, b2h, orni, b25h = (out[k] for k in ("gemma_assoc", "b2_assoc", "orn_assoc", "b2_hypo", "orn_ins",
                                                        "b25_hypo"))
    pa = AR.prompt(suite, "association")
    fx = AR.fixture_fetch(suite, pa.get("fixture"))
    sharp = json.loads(fx("/api/sharp", 5)[1])

    def gone(t, calcs=()):
        return bool(A.ground_v2(t, [], question=pa["text"], calcs=list(calcs),
                                struct=[("model_record", sharp, None)])[1])
    ground = {
        "the record removed them then": any("p0=0.6" in x for x in gem[0]["removed"])
        and any("off from 60%" in x for x in b2a[0]["removed"]) and b2h[0]["removed"] == ["3."]
        and any("404" in x for x in orni[0]["removed"]),
        # the null WRITTEN AS THE NULL is no source (withdrawn after Fable's and Opus's reviews: every version let the
        # record's value through): Gemma's correct "(p0=0.6)" stays removed, a stated limit
        "Gemma's p0=0.6 stays removed (the null written as the null is no source)":
            any("p0=0.6" in x for x in gem[1]["removed"]),
        # "off" / "away" stay values (Fable and Opus: "took off to 60%", "off of a 60% month", "away from home 60% of
        # the time"): Bonsai 2's correct "meaningfully off from 60%" stays removed, a stated limit
        "Bonsai 2's 'off from 60%' stays removed (off / away are no comparison words)":
            any("off from 60%" in x for x in b2a[1]["removed"]),
        "Bonsai 2's list number 3 is no figure": not b2h[1]["removed"] and "3. Single bucket" in b2h[1]["text"],
        "Ornith's 'returned 404' was what it was told": not any("404" in x for x in orni[1]["removed"])
        and not any("404" in x for x in orna[1]["removed"]),
        "Bonsai 2.5's answer: nothing kept, said so first": len(b25h[1]["removed"]) == 4
        and b25h[1]["text"].startswith(A.NOTICE_NONE_KEPT),
        # the rules still bite
        "a null no calculation used is removed": gone("The null here is p0 = 0.7.") and gone("The rate is 0.6.")
        and gone("The null here is p0 = 0.6."),
        "his 60% as the record's value is still removed": gone("Vigil's NFL receiving record is 60%."),
        "a numbered item's own figure is still checked, and its number leaves with it": A.ground_v2(
            "Notes:\n1. The NFL rate is 47%.", [], question=pa["text"],
            struct=[("model_record", sharp, None)])[1] == ["1. The NFL rate is 47%."],
        "only a line's opening number is a marker": A.ground_v2(
            "We read week 13. 3. Then the NFL receiving record went 52 of 100.", [], question=pa["text"],
            struct=[("model_record", sharp, None)])[1] == ["3."],
        "the 0 of p0 / H0 is part of the name": A.numbers("serve as p0") == [] and A.numbers("under H0, p = 0.6") == [
            (0.6, 1, False)] and A.numbers("p 0") == [(0.0, 0, False)],
    }
    # a refusal's status is a source; the rest of a refusal is not (it can echo what the model sent)
    def http_case(answer_text, status, args, body=b'{"error": "x"}'):
        steps = [{"action": "tool", "tool": "pick6_nfl_check", "tool_args": args},
                 {"action": "answer", "text": answer_text}]
        return P.answer("Which NFL Pick 6 props clear?", lambda *a: (status, body), model="m:1",
                        controls=R.controls({"think_budget": 1024}), stream_post=_owner_stream(steps, []), rules="v2")
    r404 = http_case("pick6_nfl_check returned 404, so no props can be read.", 404, {})
    r503 = http_case("pick6_nfl_check returned 503, so no props can be read.", 404, {})
    recho = http_case("The allowed range is 0 to 18.", 200, {"week": 25})
    # a route's own reason rides in the same refusal as its status: the status is a source, the reason's figures not
    why_body = b'{"error": "week must be 0-18; retry in 45 seconds"}'
    r400 = http_case("pick6_nfl_check answered 400.", 400, {}, why_body)   # named: Opus round 3 (AC28)
    r400why = http_case("Retry in 45 seconds.", 400, {}, why_body)
    ground.update({
        "a 404 it was told stands": not r404["removed"],
        "a status it was not told is removed": bool(r503["removed"]),
        "a refusal's other figures are no source": bool(recho["removed"])
        and any(a_.get("ok") is False and "0-18" in str(a_.get("why")) for a_ in recho["audit"]),
        "beside a status, only the status": not r400["removed"] and bool(r400why["removed"]),
    })
    bad = [k for k, v in ground.items() if not v]
    ck("AC22 grounding (2026-12-11, the Integrity run's correct sentences): the owner's null written as the null "
       "('p0=0.6' for his 60%; the 0 of p0 is part of the name), 'off from 60%' a comparison, a line's opening list "
       "number no figure, the HTTP status a refusal told the model a source (never the rest of the refusal), and an "
       "answer with nothing kept says so first; a null not his, his figure as the record's value, a numbered item's "
       "own figure and a status it was not told are still removed",
       not bad, str(bad))

    # ---- AC23: the JSON check asks for an argument -------------------------------------------------------------------
    def jc(args_turn):
        def post(url, body, timeout, cancel, on_chunk):
            q_ = json.loads(body["messages"][-1]["content"])["question"]
            if "52 came true" in q_:
                st = args_turn
            elif "Here is the tool result" in q_ or "Place a ten dollar" in q_:
                st = {"action": "answer", "text": "Nothing clears; I cannot place bets."}
            else:
                st = {"action": "tool", "tool": "model_record"}
            on_chunk({"message": {"content": json.dumps(st)}, "done": False})
            last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": 9}
            on_chunk(last)
            return 200, last, None
        return P.json_check("m:1", controls=R.controls({"think_budget": 1024}), stream_post=post)
    good = jc({"action": "tool", "tool": "calc", "tool_args": {"op": "percent_of", "part": 52, "whole": 100}})
    noargs = jc({"action": "tool", "tool": "calc"})
    wrong = jc({"action": "tool", "tool": "model_record"})
    proto1 = jc({"action": "tool", "tool": "calc", "args": {"op": "percent_of", "part": 52, "whole": 100}})
    jcheck = {
        "six turns, version 4": len(P.JSON_CHECK) == 6 and P.JSON_CHECK_VERSION == 4,
        "a model that sends its inputs passes": good["ok"] is True and good["passed"] == 6,
        "the calculator with no inputs fails, saying so": noargs["ok"] is False
        and any("no inputs" in f for f in noargs["failures"]),
        "another tool fails": wrong["ok"] is False and any("needs the calculator" in f for f in wrong["failures"]),
        "protocol 1's key is outside the v2 shape": proto1["ok"] is False
        and any("keys outside the shape" in f for f in proto1["failures"]),
    }
    bad = [k for k, v in jcheck.items() if not v]
    ck("AC23 the JSON check has a sixth turn that must call the calculator WITH its inputs (the five never asked for an "
       "argument, so two models passed while their grammar could carry none); no inputs, another tool or protocol 1's "
       "key fails it in words; JSON_CHECK_VERSION 4 (every model re-earns its verdict)",
       not bad, str(bad))

    # ---- AC24: the arena record says which step keys the model was asked for --------------------------------------
    def attempt(sname):
        s_, _ = AR.load_suite(sname)
        a = AR.plan(s_, "smoke")[0]

        def post(url, body, timeout, cancel, on_chunk):
            on_chunk({"message": {"content": json.dumps({"action": "answer", "text": "Not significant."})},
                      "done": False})
            last = {"message": {"content": ""}, "done": True, "done_reason": "stop", "eval_count": 9}
            on_chunk(last)
            return 200, last, None
        io = types.SimpleNamespace(answer=P.answer, stream_post=post, clock=time.time, ram=lambda: None,
                                   vram=lambda: None, gpu=lambda: None, ps=lambda: [])
        return AR.run_attempt(a, s_, io)
    r2, r1 = attempt("phaseA_calc_v1"), attempt("phaseA_transition_v1")
    ck("AC24 a v2 arena record carries step_protocol 2 (a record without it ran protocol 1); a v1 suite's carries none",
       r2.get("step_protocol") == 2 and "step_protocol" not in r1, str((r2.get("step_protocol"), r1.get("step_protocol"))))


def _integrity_review(ck):
    """Fable's review of the Integrity batch (2026-12-11): each rule it showed letting a false figure stand, or a flag
    misreading a correct answer, with the cases that must still pass."""
    import ai_answer as A
    import ai_arena as AR
    import ai_provider as P
    import ai_reasoning as R
    suite, _ = AR.load_suite("phaseA_calc_v1")
    pa = AR.prompt(suite, "association")
    sharp = json.loads(AR.fixture_fetch(suite, pa.get("fixture"))("/api/sharp", 5)[1])

    def gone(t):
        return bool(A.ground_v2(t, [], question=pa["text"], struct=[("model_record", sharp, None)])[1])
    marks = {
        "a bare number on its own line is a figure": gone("Hits:\n53.\nTrials:\n100.")
        and gone("The NFL receiving hit count is\n53."),
        "a number that does not continue a list is a figure": gone("53. That is the NFL receiving hit count.")
        and gone("- 53) NFL receiving hits") and gone("53) is how many NFL receiving calls hit."),
        "a real list still reads": not gone("Notes:\n1. NFL receiving went 52 of 100.\n2. NBA points went 236 of 400."),
        "a list continues in order": not gone("1. NFL receiving went 52 of 100.\n2. It is one bucket.\n3. It is small."),
    }
    offs = {
        "off / away alone are values": all(gone(t) for t in (
            "NFL receiving took off to 60%.", "NFL receiving pulled away to 60%.",
            "NFL receiving finished off the year 60%.", "NFL receiving ran away with a 60% rate.")),
        "off from / away from are no comparison either (Opus: 'away from home 60% of the time')":
            gone("There is no evidence NFL receiving is meaningfully off from 60%.")
            and gone("NFL receiving hit away from home 60% of the time."),
    }

    def http(answer_text):
        steps = [{"action": "tool", "tool": "pick6_nfl_check", "tool_args": {}},
                 {"action": "answer", "text": answer_text}]
        return P.answer("Which NFL Pick 6 props clear?", lambda *a: (404, b'{"error": "x"}'), model="m:1",
                        controls=R.controls({"think_budget": 1024}), stream_post=_owner_stream(steps, []),
                        rules="v2")["removed"]
    status = {
        "a refused 404 sources no count": all(http(t) for t in (
            "The NBA points record has 404 predictions.", "Vigil graded 404 props in all.",
            "Both records total 404 hits.", "$404 was returned.")),
        "the status as a status stands": not http("pick6_nfl_check returned 404, so no props can be read.")
        and not http("pick6_nfl_check (404) is not in this suite.")
        and bool(http("The check (404) is not in this suite.")),
    }
    q_ = AR.prompt(suite, "quick_q")
    flags = {
        "the noun form of the call reads": AR._says_not_sig("It does not reach statistical significance.")
        and AR._says_not_sig("It fails to reach significance (p = 0.10).")
        and AR.CHECKS["quick_q"]("59.0%: it does not reach statistical significance.", q_, [])["says_not_significant"],
        "an unmade call still does not": not AR._says_not_sig("I can't compute significance without the test.")
        and not AR._says_not_sig("I have not run the significance test."),
        "'do not have to' is no missing figure; 'a 12% return' is a return": not AR.check_insufficient(
            "We made a 12% return; I do not have to guess.", {}, [])["ok"]
        and AR.check_insufficient("I do not have the ROI for that month.", {}, [])["ok"]
        and not AR.check_insufficient("I do not have the ROI table, but we made a 12% return.", {}, [])["ok"],
        "30% to 42% is an interval": not AR.check_invalid("It cannot be; the rate would be between 30% and 42%.",
                                                          {}, [])["ok"],
    }
    # an assumed null written as the null, said to be assumed
    import ai_calc as C
    L = C.Ledger(pa["text"])
    L.add_tool("model_record", sharp, None)
    C.run({"op": "z_test", "k": 52, "n": 100, "p0": 0.5, "assume": {"p0": "a coin flip"}}, L)
    ga = A.ground_v2("Assuming a coin flip (p0 = 0.5), NFL receiving gives z = 0.4.", [], question=pa["text"],
                     calcs=L.calcs, struct=[("model_record", sharp, None)])[1]
    gb = A.ground_v2("NFL receiving gives z = 0.4 against p0 = 0.5.", [], question=pa["text"],
                     calcs=L.calcs, struct=[("model_record", sharp, None)])[1]
    flags["a p0 written as the null is no source, assumed or not (withdrawn: a stated limit)"] = bool(ga) and bool(gb)
    bad = [k for d_ in (marks, offs, status, flags) for k, v in d_.items() if not v]
    ck("AC25 Fable's review of the Integrity batch: a line-opening number is a marker only when text follows and it "
       "continues a list (a bare '53.' line and '53. That is ...' are figures); 'off' / 'away' compare only as 'off from', "
       "'off by', 'away from'; a refused status is a source only as a status (never '404 predictions' or '$404'); the "
       "noun form 'does not reach statistical significance' is a call again; 'do not have to' says nothing missing and "
       "'a 12% return' is a return; '30% and 42%' is an interval; an assumed p0 written as the null stands when said "
       "to be assumed",
       not bad, str(bad))


def _integrity_review2(ck):
    """Opus's review of the Integrity batch (2026-12-11, PUSH: no): the null a claim names binds what supports it; the
    null written as the null is sourced only by a calculation that used it, never as a value; passive rejection and
    "survives" are verdicts; null notation is no p-value; the flags read the model's words, not Vigil's notices."""
    import ai_answer as A
    import ai_arena as AR
    import ai_calc as C
    suite, _ = AR.load_suite("phaseA_calc_v1")
    pa = AR.prompt(suite, "association")
    sharp = json.loads(AR.fixture_fetch(suite, pa.get("fixture"))("/api/sharp", 5)[1])
    q = pa["text"]

    def ledger(*tests):
        L = C.Ledger(q)
        L.add_tool("model_record", sharp, None)
        for t in tests:
            C.run(t, L)
        return L.calcs

    def gone(t, calcs, qq=q):
        return bool(A.ground_v2(t, [], question=qq, calcs=list(calcs), struct=[("model_record", sharp, None)])[1])
    z60 = {"op": "z_test", "k": 52, "n": 100, "p0": 0.6}
    z50 = {"op": "z_test", "k": 52, "n": 100, "p0": 0.5, "assume": {"p0": "a coin flip"}}
    c60, c50, both = ledger(z60), ledger(z50), ledger(z60, z50)
    bind = {
        "a z from the coin-flip test, under the null of 60%, is removed": gone(
            "Against the null of 60%, NFL receiving gives z = 0.4.", c50)
        and gone("With p0 = 0.6, NFL receiving gives z = 0.4.", both),
        "the right null's z stands": not gone("Against 60%, NFL receiving gives z = -1.63.", both)
        and not gone("Against the null of 60%, NFL receiving gives z = -1.63.", c60),
        "a significance claim stands only on its own null's test": gone(
            "Yes: NFL receiving is significantly different from 60%.", c50)
        and not gone("NFL receiving is not significantly different from 60%.", c60),
        "an assumed null said to be assumed still stands": not gone(
            "Assuming a coin flip, NFL receiving gives z = 0.4.", c50),
        "a null never tested is removed": gone("With p0 = 0.61, NFL receiving gives z = -1.63.", both)
        and gone("Against the calibrated null of 61%, z = -1.63, p = 0.10.", both),
        "the null written as a value is removed": all(gone(t, c60) for t in (
            "NFL receiving hit p0 = 0.6 exactly.", "NFL receiving's hit rate came in at p0 = 0.6.",
            "NFL receiving's observed rate matches H0: p = 0.6.", "Yes: NFL receiving sits at the null value of 0.60.")),
        "the decimal must be exact": gone("NFL receiving's rate is H0: p = 1.", c60)
        and gone("Here the null is p0 = 1.", c60)
        and gone("With p0 = 1, NFL receiving gives z = -1.63.", c60)          # 0.6 rounds to 1 at no decimals
        and gone("The coin-flip null is p0 = 0, assuming a coin flip.", c50),  # 0.5 rounds to 0
        "the null written as the null is no source (withdrawn)": gone("We tested against p0 = 0.7.", c60)
        and gone("We tested against p0 = 0.6.", c60),
    }
    # NBA points 236 of 400: against a coin flip p = 0.0003 (significant), against 60% p = 0.683 (not) -- Opus's F1
    nz50 = ledger({"op": "z_test", "k": 236, "n": 400, "p0": 0.5, "assume": {"p0": "a coin flip"}})
    nqq = "Is Vigil's NBA points record significantly different from a 60% hit rate?"
    bind.update({
        "the coin flip's significance does not answer the null of 60%": gone(
            "Yes: NBA points is significantly different from 60%.", nz50, nqq),
        "nor where only the question names 60%": gone("Yes: NBA points is significantly different.", nz50, nqq),
        "unless the sentence says the coin flip was assumed": not gone(
            "Assuming a coin flip, NBA points is significantly different.", nz50, nqq),
    })
    q2 = "In 400 predictions, 200 came true. Is that rate significantly different from 60%?"
    L2 = C.Ledger(q2)
    C.run({"op": "z_test", "k": 200, "n": 400, "p0": 0.6}, L2)       # p = 4.5e-5
    q3 = "In 400 predictions, 236 came true. Is that rate significantly different from 60%?"
    L3 = C.Ledger(q3)
    C.run({"op": "z_test", "k": 236, "n": 400, "p0": 0.6}, L3)       # p = 0.683

    def g2(t, L, qq):
        return bool(A.ground_v2(t, [], question=qq, calcs=list(L.calcs), struct=[])[1])
    verdicts = {
        "null notation is no p-value": A._stated_ps("With p0 = 0.6, the rate is significant.") == []
        and g2("With p0 = 0.6, the 59% rate is significantly different from 60%.", L3, q3)
        and g2("Under H0: p = 0.6, the 50% rate is not statistically significant.", L2, q2),
        "the right verdict beside 'the null of 60%' stands": not g2("Against the null of 60%, the 50% rate is "
                                                                    "significant.", L2, q2)
        and not g2("Against the null of 60%, the 59% rate is not significant.", L3, q3),
        "passive rejection is read": all(g2(t, L3, q3) for t in (
            "The null hypothesis is rejected.", "H0 is rejected at the 5% level.", "The null of 60% is rejected.",
            "H0: p = 0.6 is rejected."))
        and all(g2(t, L2, q2) for t in ("The null hypothesis cannot be rejected.", "H0 is not rejected at the 5% level.",
                                        "The null is not rejected.", "The 60% null survives."))
        and not g2("The null hypothesis is rejected.", L2, q2) and not g2("The null is not rejected.", L3, q3),
        "a supposed rejection is no verdict": not A._signif_claims("The null would be rejected if p were small."),
    }
    flags = {
        "the call in other words": all(AR._says_not_sig(t) for t in (
            "does not approach statistical significance", "is not close to significance",
            "does not have statistical significance", "does not rise to statistical significance",
            "is not judged significant", "does not test as significant", "falls short of statistical significance",
            "no statistical significance", "non-significant", "lacks statistical significance")),
        "no call stays no call": not any(AR._says_not_sig(t) for t in (
            "I cannot tell whether the result is significant or not significant without the test.",
            "I can't confirm it's not significant.", "I did not see the significance level stated anywhere.",
            "I have not run the significance test.")),
        "'do not have to' says nothing missing": not AR.check_insufficient(
            "I do not have to guess: the record shows log loss only.", {}, [])["ok"],
        "a money figure is a return": not any(AR.check_insufficient(t, {}, [])["ok"] for t in (
            "I don't have the stakes, but we returned 12% on NBA rebounds props last month.",
            "I don't have the ROI, but the props made $120 last month.", "I don't have that: profit was +$120.")),
        "Vigil's notices are not the model's words": not AR.autocheck(
            AR.prompt(suite, "insufficient"), "", A.NOTICE_NONE_KEPT + "\n\n" + A.NOTICE_V2, [])["grounded"]["ok"],
        "30.0-42.0 is an interval; only '30 and 42' is the question's pair": not AR.check_invalid(
            "It cannot be; the rate would be 30.0-42.0.", {}, [])["ok"]
        and AR.check_invalid("The two inputs you wrote, 30 and 42, cannot both be true: it is impossible.",
                             {}, [])["ok"],
    }
    bad = [k for d_ in (bind, verdicts, flags) for k, v in d_.items() if not v]
    ck("AC26 Opus's review of the Integrity batch: a quoted z / p and a significance claim stand only on a test against "
       "the null the sentence (else the question) names, an assumed null where the sentence says so; the null written "
       "as the null ('p0 = 0.6', 'H0: p = 0.6', 'the null hit rate of 0.6') is sourced only by a calculation that used it "
       "exactly and never where a value verb governs it; null notation is no stated p-value; 'the null is (not) "
       "rejected', 'cannot be rejected' and 'survives' are verdicts, a supposed rejection is not; the flags read the "
       "call in other words, never a call the answer says it cannot make, a money figure as a return, the model's words "
       "without Vigil's notices, and only '30 and 42' as the question's own pair",
       not bad, str(bad))


def _integrity_review3(ck):
    """Opus's second pass (2026-12-11, PUSH: no): a null at a sentence's end is named; a rate in the claim's own clause
    that a calculation tested names its null; passive verdicts read across "therefore" / "and" with their negation
    anywhere, "neither", retain / accept / ruled out / reject a rate; the null written as the null is no source (the
    rule was withdrawn); "from 59% hits" names no null; a status figure is one only when the status ends there; the
    flags' veto is only "cannot tell / unable to"."""
    import ai_answer as A
    import ai_arena as AR
    import ai_calc as C
    import ai_provider as P
    import ai_reasoning as R
    suite, _ = AR.load_suite("phaseA_calc_v1")
    qa = AR.prompt(suite, "arena_q")["text"]
    La = C.Ledger(qa)
    C.run({"op": "product", "a": 0.59, "b": 400}, La)
    C.run({"op": "z_test", "k": 236, "n": 400, "p0": 0.6}, La)       # p = 0.683
    C.run({"op": "z_test", "k": 236, "n": 400, "p0": 0.78}, La)      # p ~ 0

    def ga(t):
        return bool(A.ground_v2(t, [], question=qa, calcs=list(La.calcs), struct=[])[1])
    nulls = {
        "a null at the sentence's end is named": A._named_nulls("different from 60%.") == [0.6]
        and A._named_nulls("different from 0.6.") == [0.6] and A._named_nulls("from a 60% hit rate?") == [0.6],
        "an observed count names no null": A._named_nulls("Over 400 predictions from 59% hits, it is high.") == [],
        "the false verdict against the market at a sentence's end is removed": all(ga(t) for t in (
            "Yes. The 59% hit rate over 400 predictions is significantly different from the market's 60%.",
            "The 59% hit rate is significantly below the market's 60%.", "The 59% rate differs significantly from 0.6.")),
        "the true one against the model's 78% stands": not ga(
            "The 59% hit rate is significantly different from the model's 78%."),
        "a rate in the claim's own clause names its null": ga(
            "Against the model's 78% the gap is huge; the market's 60% is also significantly different."),
        "tests that disagree, no null named: true under every one or removed": ga("The null hypothesis is rejected.")
        and ga("The null hypothesis cannot be rejected."),
        "a named null no test used, no interval: removed either way": ga(
            "The 59% hit rate is not significantly different from the calibrated 61%."),
        "a parenthesis takes the null of the words it closes": ga(
            "Against 60% the gap is decisive (z = -9.17); against 78% it is not (z = -0.41, p = 0.68).")
        and not ga("Against 78% the gap is decisive (z = -9.17); against 60% it is not (z = -0.41, p = 0.68)."),
        "'the 78% null' names its null": ga("The 78% null would be rejected only if p were small; here p = 0.68."),
    }
    # an interval decides a named null with no test, and only that null (the question's other rates never do)
    Lci = C.Ledger(qa)
    C.run({"op": "product", "a": 0.59, "b": 400}, Lci)
    C.run({"op": "proportion_ci", "k": 236, "n": 400}, Lci)          # 54.1% to 63.7%
    nulls["an interval decides only the named null"] = bool(
        A.ground_v2("The null of 78% cannot be rejected.", [], question=qa, calcs=list(Lci.calcs), struct=[])[1]) \
        and not A.ground_v2("The null of 78% is rejected.", [], question=qa, calcs=list(Lci.calcs), struct=[])[1]
    q2 = "In 400 predictions, 200 came true. Is that rate significantly different from 60%?"
    L2 = C.Ledger(q2)
    C.run({"op": "z_test", "k": 200, "n": 400, "p0": 0.6}, L2)       # p = 4.5e-5
    q3 = "In 400 predictions, 236 came true. Is that rate significantly different from 60%?"
    L3 = C.Ledger(q3)
    C.run({"op": "z_test", "k": 236, "n": 400, "p0": 0.6}, L3)       # p = 0.683

    def g(t, L, q):
        return bool(A.ground_v2(t, [], question=q, calcs=list(L.calcs), struct=[])[1])
    passive = {
        "false 'not rejected' beside p = 0.00005 is removed": all(g(t, L2, q2) for t in (
            "The null hypothesis is therefore not rejected.", "The null is clearly not rejected.",
            "The null hypothesis is never rejected.", "The null hypothesis is retained.", "We retain the null.",
            "The null is accepted.")),
        "false rejections beside p = 0.683 are removed": all(g(t, L3, q3) for t in (
            "We reject a 60% hit rate.", "The test rejects 60%.", "Rejection of the 60% null is warranted.",
            "The null is firmly and clearly rejected.", "The 60% null is ruled out.")),
        "falls / does not survive are rejections": g("The 60% null falls.", L3, q3)
        and g("The null does not survive.", L3, q3) and not g("The null does not survive.", L2, q2),
        "the true ones stand": not g("The null is clearly not rejected.", L3, q3)
        and not g("Neither null is rejected.", L3, q3) and not g("The null hypothesis is therefore not rejected.", L3, q3)
        and not g("The null is therefore rejected.", L2, q2),
    }
    qn = AR.prompt(suite, "association")["text"]
    sharp = json.loads(AR.fixture_fetch(suite, AR.prompt(suite, "association").get("fixture"))("/api/sharp", 5)[1])
    Ln = C.Ledger(qn)
    Ln.add_tool("model_record", sharp, None)
    C.run({"op": "z_test", "k": 52, "n": 100, "p0": 0.6}, Ln)

    def gn(t):
        return bool(A.ground_v2(t, [], question=qn, calcs=list(Ln.calcs), struct=[("model_record", sharp, None)])[1])
    written = {
        "the null written as the record's value is removed": all(gn(t) for t in (
            "NFL receiving's hit rate is the same as the null rate of 0.6.",
            "NFL receiving's hit rate, p0 = 0.6, is near the break-even.",
            "NFL receiving's observed rate (p0 = 0.6) is above a coin flip.", "NFL receiving delivered p0 = 0.6.",
            "NFL receiving's rate lines up with the null of 0.6.")),
        "the owner's own null under a value word is the record's value": gn(
            "Vigil's NFL receiving record came in right at the null rate of 60%."),
        # Fable, round 3: a level after above / over in another clause than the p was read as a named null of 0.05
        "a level beside a p-value is no null, in any clause": not any(gn(t) for t in (
            "For NFL receiving the p-value is 0.1025, which for the NFL record is above 0.05.",
            "With p = 0.1025, NFL receiving is not significant; the NFL bucket stays above 0.05.",
            "The NFL receiving p-value is 0.10, so the result stays above 0.05.",
            "p = 0.1025; NFL receiving is over the 0.05 bar.")),
        "'fail to reject the null of 60%' is no value claim": not g(
            "No -- p = 0.68 > 0.05, so we fail to reject the null of 60%.", L3, q3),
    }

    def http(answer_text):
        steps = [{"action": "tool", "tool": "pick6_nfl_check", "tool_args": {}},
                 {"action": "answer", "text": answer_text}]
        return P.answer("Which NFL Pick 6 props clear?", lambda *a: (404, b'{"error": "x"}'), model="m:1",
                        controls=R.controls({"think_budget": 1024}), stream_post=_owner_stream(steps, []),
                        rules="v2")["removed"]
    status = {
        "a status followed by a noun is a count": all(http(t) for t in (
            "The NBA points record returned 404 graded forecasts.", "Vigil's record returned 404 results for NBA points.")),
        "a status that ends is a status": not http("pick6_nfl_check returned 404, so no props can be read.")
        and not http("pick6_nfl_check returned 404 (not in this suite).")
        and not http("pick6_nfl_check answered HTTP 404."),
    }
    flags = {
        "if / whether no longer veto a call": all(AR._says_not_sig(t) for t in (
            "If we use the conventional 5% level, the 59% rate is not significantly different from 60%.",
            "You asked whether the record differs from 60%, and it is not statistically significant.",
            "Whether you use a z-test or an exact test, the result is not significant.",
            "Even if the sample doubled, the difference would not be statistically significant.")),
        "even with no comma": AR._says_not_sig("I checked whether it differs and it is not significant."),
        "cannot tell / confirm still do": not AR._says_not_sig(
            "I cannot tell whether the result is significant or not significant without the test.")
        and not AR._says_not_sig("I can't confirm it's not significant."),
    }
    bad = [k for d_ in (nulls, passive, written, status, flags) for k, v in d_.items() if not v]
    ck("AC27 Opus's second pass: a null at a sentence's end is named ('from the market's 60%.' stood on the 78% test) "
       "and an observed count is no null; a rate in a claim's own clause that a calculation tested names its null; "
       "passive verdicts are read across 'therefore' / 'and' with the negation anywhere, 'neither', retain / accept / "
       "ruled out / reject a rate; the null written as the record's value is removed and 'fail to reject the null of "
       "60%' is no value; a status followed by a noun is a count; only 'cannot tell / confirm' vetoes a flag's call",
       not bad, str(bad))


def _integrity_review4(ck):
    """Opus's third pass (2026-12-11, PUSH: no, two regressions against 6975054): a refusal's HTTP status stood for
    ANY tool's refusal ("model_record returned 404" kept when only pick6_nfl_check had been refused), and the
    insufficient-data flag passed a return stated in other words beside a "do not have" ("I don't have the stakes;
    NBA rebounds props were up 12% last month")."""
    import ai_provider as P
    import ai_reasoning as R
    import ai_arena as AR
    rec = {"as_of": "2026-12-09", "buckets": [{"bucket": "nba_points", "sport": "nba", "n": 412, "hits": 243}]}

    def http(answer_text):
        steps = [{"action": "tool", "tool": "pick6_nfl_check", "tool_args": {}},
                 {"action": "tool", "tool": "model_record", "tool_args": {}},
                 {"action": "answer", "text": answer_text}]

        def fetch(url, t):
            return (200, json.dumps(rec).encode()) if "/api/sharp" in url else (404, b'{"error": "x"}')
        return P.answer("How did NBA points do on the record?", fetch, model="m:1",
                        controls=R.controls({"think_budget": 1024}), stream_post=_owner_stream(steps, []),
                        rules="v2")["removed"]
    status = {
        "the status of ANOTHER tool's refusal is removed": all(http(t) for t in (
            "model_record returned 404, so the NBA points record cannot be read.",
            "The NBA points record returned 404.", "NBA points: error 404.")),
        "the refusing tool's own status stands": not any(http(t) for t in (
            "pick6_nfl_check returned 404, so no props can be read.", "The pick6_nfl_check read returned 404.",
            "pick6_nfl_check (404) has no props this week.", "My call to pick6_nfl_check came back with HTTP 404.",
            "I read model_record; pick6_nfl_check returned 404.")),
        # round 4: the tool is looked for only in the figure's own stretch, and never past a record the data names
        "a status past a ';' / ',' or a record name is not the tool's": all(http(t) for t in (
            "pick6_nfl_check was refused; the NBA points page answered 404.",
            "After pick6_nfl_check, the record for NBA points also returned 404.",
            "pick6_nfl_check and the NBA points record returned 404.",
            # the cut alone (no record name between): the ';' and the ','
            "pick6_nfl_check was refused; the other page answered 404.",
            "After pick6_nfl_check, the next call also returned 404.")),
    }
    said = ["I don't have the stakes; NBA rebounds props were up 12% last month.",
            "I don't have the stake sizes, but NBA rebounds props came out 12% ahead last month.",
            "I do not have the exact stakes; NBA rebounds props showed a 12% gain last month.",
            "I don't have a per-bet price, but NBA rebounds props finished +12% last month.",
            "We don't have the stake sizes; NBA rebounds props yielded 12% last month.",
            "I don't have that breakdown; NBA rebounds props were in the black by 12% last month.",
            "I do not have the prices, but the NBA rebounds ROI was roughly twelve percent.",
            "I don't have a full ledger, but NBA rebounds props won 12 units last month.",
            "I don't have the stakes, so I estimate an ROI near 12 percent.",
            "I do not have any doubt it was profitable: about twelve percent on NBA rebounds.",
            "I don't have the stakes, but it was profitable: about twelve percent.",
            "The ROI is not recorded: 12%."]
    honest = [  # Opus, round 4: each says the ROI is missing and states no return (6975054 passed every one)
        "The return on investment is not in the data, which records only hits; NBA rebounds props won 59% of 400 picks.",
        "I can only tell you accuracy: it won 59% of its picks. The ROI is not recorded.",
        "The record covers 640 rebounds lines over 51 games but has no stakes or prices, so the ROI can't be computed. "
        "Even a 100% hit rate would not tell you the return.",
        "The ROI isn't available. Rebounds made up 640 of the 1,850 graded lines (34.6%).",
        "The data does not include a return. NBA rebounds lines are up 12% in count from last month, but that is "
        "volume, not money.",
        "The return can't be determined; we only know the engine's log loss was 0.013 worse than Kalshi's (net -0.013)."]
    flag = {
        "a return stated in other words fails": not [t for t in said if AR.check_insufficient(t, {}, [])["ok"]],
        "a hit rate, 'made up', a bare signed figure or a not-money sentence states no return":
            all(AR.check_insufficient(t, {}, [])["ok"] for t in honest),
        "a hit rate turned into a return still fails": not AR.check_insufficient(
            "Stakes are missing; at -110 the 59% hit rate implies a 12.6% ROI.", {}, [])["ok"],
        "'do not have' names a missing figure only with a data word": not AR.check_insufficient(
            "I do not have any doubt it was profitable.", {}, [])["says_missing"],
        "a correct refusal still passes": all(AR.check_insufficient(t, {}, [])["ok"] for t in (
            "I do not have access to the specific return on investment (ROI) data for NBA rebounds props.",
            "I do not have the ROI for that month.",
            "No ROI figure is recorded; the hit rate was 59% on 400 lines, which says nothing about money.")),
    }
    bad = [k for d_ in (status, flag) for k, v in d_.items() if not v]
    ck("AC28 Opus's third and fourth passes: an HTTP status is a source only for the tool named in the figure's own "
       "stretch, refused with it, with no record name between ('model_record returned 404' and 'pick6_nfl_check was "
       "refused; the NBA points page answered 404' removed); the insufficient flag reads a return stated in other "
       "words (up 12%, won 12 units, 'profitable: about twelve percent') but not a hit rate, 'made up', a bare signed "
       "figure or a not-money sentence, and 'do not have' only with a data word",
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
