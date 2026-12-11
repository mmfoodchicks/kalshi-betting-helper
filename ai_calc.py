"""Vigil AI's calculator: deterministic, allowlisted calculations with provenance (2026-12-09).

The owner, after the first remote smoke run ("Five models technically completed, three provided useful raw
calculations, and none delivered useful calculated figures through grounding"): "Implement a read-only, allowlisted
mathematical and statistical calculation system that all approved AI models can access ... The model should decide
what needs calculating, while verified code performs the calculation ... Do not use arbitrary Python execution, eval,
unrestricted expressions or shell access."

What it is:
  - A fixed table of operations (OPS). The model names one and gives its inputs by name; nothing it sends is ever
    evaluated as code. No eval / exec / compile, no imports by name, no attribute lookups on model text, no file,
    socket or process. The only Vigil code it calls is the already-verified statistics in prop_dist (Wilson, Brier,
    log loss, calibration error) and prop_value.ev_buy (Kalshi's fee, cost and EV) -- the same functions the boards use.
  - Every input is checked (a real finite number, within range, the right count) and TRACED to where the model got it
    (`Ledger.trace`): a tool result Vigil showed it (the tool and the field's path), the owner's question, or an
    earlier calculation. An input that is none of these is refused unless the model lists it as `hypothetical`; a
    null-hypothesis rate the owner never gave (a coin flip's 0.5) can be listed under `assume` with a reason. A
    result built from any hypothetical input is itself hypothetical, and grounding only lets it stand in a sentence
    that says so (ai_answer.ground_v2).
  - Every result keeps its operation, each input with its value, kind and source, the assumptions, the units and the
    method -- what the owner sees under "Calculated by Vigil".

What it is not: a way to make an unsourced number look verified. It verifies the ARITHMETIC and records where each
input came from; whether an input means what the model's sentence says it means is the association check in
ai_answer.ground_v2 (labels from the data), which is a heuristic and says so.
"""
import json
import math
import statistics

import prop_dist
import prop_value

VERSION = "calc-1"
MAX_LIST = 500             # values in one list input (a model cannot usefully send more through its JSON turn)
MAX_ABS = 1e12             # the largest magnitude accepted
MAX_N = 10_000_000         # trials in a proportion
MAX_BATCH = 6              # operations in one call
MAX_CALCS = 12             # operations in one answer
RESULT_CHARS = 2000        # one calc result as the model reads it (the context check reserves this, not a data result)
SIG = 12                   # significant digits a result is reported to (float noise trimmed, nothing rounded away)
KINDS = ("retrieved", "question", "derived", "hypothetical", "assumed", "default")


class CalcError(Exception):
    """A calculation this module will not do; its text is shown to the model so it can correct the call."""


# ---- input types -------------------------------------------------------------------------------------------------------
def _is_num(v):
    try:                                   # 10**400 is an int math.isfinite cannot take (Fable): not a number here
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    except (OverflowError, TypeError, ValueError):
        return False


def _num(name, v):
    if isinstance(v, str):
        raise CalcError(f"{name} must be a number, not text ({v[:20]!r})")
    if not _is_num(v):
        raise CalcError(f"{name} must be a finite number")
    if abs(v) > MAX_ABS:
        raise CalcError(f"{name} is larger than {MAX_ABS:g}")
    return float(v) if isinstance(v, float) else v


def _count(name, v, lo=0, hi=MAX_N):
    v = _num(name, v)
    if float(v) != int(v):
        raise CalcError(f"{name} must be a whole number")
    v = int(v)
    if not lo <= v <= hi:
        raise CalcError(f"{name} must be {lo:,}-{hi:,}")
    return v


def _prob(name, v, open_=True):
    v = float(_num(name, v))
    if open_ and not 0.0 < v < 1.0:
        raise CalcError(f"{name} is a proportion strictly between 0 and 1 (0.6 for 60%)")
    if not open_ and not 0.0 <= v <= 1.0:
        raise CalcError(f"{name} is a proportion from 0 to 1 (0.6 for 60%)")
    return v


def _list(name, v, lo_len=1):
    if not isinstance(v, list):
        raise CalcError(f"{name} must be a list of numbers")
    if not lo_len <= len(v) <= MAX_LIST:
        raise CalcError(f"{name} must hold {lo_len}-{MAX_LIST} numbers")
    return [_num(f"{name}[{i}]", x) for i, x in enumerate(v)]


# ---- the normal and binomial distributions (no scipy on the server or in the suite) -------------------------------------
def norm_cdf(z):
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def norm_ppf(q):
    """The standard normal quantile by bisection on the exact CDF (to 1e-13): no table, no approximation formula."""
    if not 0.0 < q < 1.0:
        raise CalcError("a quantile needs 0 < q < 1")
    lo, hi = -40.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if norm_cdf(mid) < q:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-13:
            break
    return (lo + hi) / 2.0


def _betacf(a, b, x):
    """The incomplete beta function's continued fraction (modified Lentz), the standard series."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 10000):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-15:
            break
    return h


def betainc(a, b, x):
    """The regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbt = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(lbt) * _betacf(a, b, x) / a
    return 1.0 - math.exp(lbt) * _betacf(b, a, 1.0 - x) / b


def binom_cdf(k, n, p):
    """P(X <= k), X ~ Binomial(n, p)."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    return betainc(n - k, k + 1.0, 1.0 - p)


def binom_sf_ge(k, n, p):
    """P(X >= k), straight from the incomplete beta -- never 1 - cdf, which loses an upper tail to rounding
    (Fable's review: 400 of 400 at 0.5 read 3.87e-121 for 7.75e-121, 390 of 400 "greater" read exactly 0)."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    return betainc(float(k), n - k + 1.0, p)


def binom_logpmf(i, n, p):
    return (math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
            + (i * math.log(p) if i else 0.0) + ((n - i) * math.log1p(-p) if n - i else 0.0))


def binom_two_sided(k, n, p):
    """The exact two-sided binomial p-value, "minlike" (every outcome no likelier than the observed one, the
    convention R's binom.test and scipy's binomtest use, relative tolerance 1e-7). The pmf is unimodal, so the other
    tail's edge is found by bisection and both tails come from the CDF: O(log n), not a sum over n."""
    lk = binom_logpmf(k, n, p) + math.log1p(1e-7)
    mode = min(n, int(math.floor((n + 1) * p)))
    if binom_logpmf(mode, n, p) <= lk:
        return 1.0
    if k <= mode:
        lo, hi = mode, n + 1                           # first j > mode with pmf(j) <= pmf(k)
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if binom_logpmf(mid, n, p) <= lk:
                hi = mid
            else:
                lo = mid
        tail = binom_sf_ge(hi, n, p) if hi <= n else 0.0
        return min(1.0, binom_cdf(k, n, p) + tail)
    lo, hi = -1, mode                                  # last j < mode with pmf(j) <= pmf(k)
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if binom_logpmf(mid, n, p) <= lk:
            lo = mid
        else:
            hi = mid
    head = binom_cdf(lo, n, p) if lo >= 0 else 0.0
    return min(1.0, head + binom_sf_ge(k, n, p))


def clopper_pearson(k, n, level):
    a = (1.0 - level) / 2.0

    def bis(f, lo=0.0, hi=1.0):
        for _ in range(200):
            mid = (lo + hi) / 2.0
            if f(mid):
                hi = mid
            else:
                lo = mid
        return (lo + hi) / 2.0
    lo = 0.0 if k == 0 else bis(lambda q: binom_sf_ge(k, n, q) >= a)
    hi = 1.0 if k == n else bis(lambda q: binom_cdf(k, n, q) <= a)
    return lo, hi


# ---- the operations ----------------------------------------------------------------------------------------------------
def _ci(a):
    k, n, level, method = a["k"], a["n"], a["level"], a["method"]
    if k > n:
        raise CalcError(f"k ({k}) cannot be more than n ({n}): there cannot be more hits than trials")
    if n < 1:
        raise CalcError("n must be at least 1")
    z = norm_ppf(1.0 - (1.0 - level) / 2.0)
    p = k / n
    se = math.sqrt(p * (1.0 - p) / n)
    note = []
    if method == "wald":
        lo, hi = p - z * se, p + z * se
        if lo < 0.0 or hi > 1.0:
            note.append("the Wald interval passed 0 or 1 and was clipped")
        lo, hi = max(0.0, lo), min(1.0, hi)
        if k in (0, n):
            note.append("Wald has zero width at 0 or n hits; Wilson or Clopper-Pearson are the honest choice")
    elif method == "wilson":
        lo, hi = prop_dist.wilson_interval(k, n, z)
    elif method == "agresti_coull":
        n2 = n + z * z
        p2 = (k + z * z / 2.0) / n2
        h = z * math.sqrt(p2 * (1.0 - p2) / n2)
        lo, hi = max(0.0, p2 - h), min(1.0, p2 + h)
    else:
        lo, hi = clopper_pearson(k, n, level)
    out = {"p_hat": p, "p_hat_pct": 100 * p, "lo": lo, "hi": hi, "lo_pct": 100 * lo, "hi_pct": 100 * hi,
           "margin_pct": 100 * (hi - lo) / 2.0, "se": se, "se_pct": 100 * se, "z_crit": z, "level_pct": 100 * level}
    return out, note


_TINY_P = 1e-300


def _tiny_note(pv):
    """A p-value under what a double holds is stored as 0 (or a denormal): the result says so, so a model reading the raw
    figure never writes "p = 0" (Fable's re-review: 5,100,000 of 10,000,000 at 0.5 is ~1e-870)."""
    return ["p_value is under 1e-300, smaller than a double holds: write p < 0.001, never p = 0"] if pv < _TINY_P else []


def _ztest(a):
    k, n, p0, alt = a["k"], a["n"], a["p0"], a["alternative"]
    if k > n:
        raise CalcError(f"k ({k}) cannot be more than n ({n}): there cannot be more hits than trials")
    p = k / n
    se = math.sqrt(p0 * (1.0 - p0) / n)
    z = (p - p0) / se
    pv = math.erfc(abs(z) / math.sqrt(2.0)) if alt == "two-sided" else (norm_cdf(z) if alt == "less"
                                                                         else 0.5 * math.erfc(z / math.sqrt(2.0)))
    note = [] if n * min(p0, 1 - p0) >= 10 else ["n x p0 under 10: the normal approximation is poor; use binomial_test"]
    return {"p_hat": p, "p_hat_pct": 100 * p, "diff_pct": 100 * (p - p0), "se_null": se, "se_null_pct": 100 * se,
            "z": z, "p_value": pv}, note + _tiny_note(pv)


def _btest(a):
    k, n, p0, alt = a["k"], a["n"], a["p0"], a["alternative"]
    if k > n:
        raise CalcError(f"k ({k}) cannot be more than n ({n}): there cannot be more hits than trials")
    if alt == "two-sided":
        pv = binom_two_sided(k, n, p0)
    elif alt == "less":
        pv = binom_cdf(k, n, p0)
    else:
        pv = binom_sf_ge(k, n, p0)
    pv = min(1.0, max(0.0, pv))
    # no constant fields ("alpha" 0.05 made every "5%" in an answer a source -- Opus): "the 5% level" and "p < 0.001"
    # are phrases grounding reads as phrases (ai_answer._THRESH)
    return {"p_hat": k / n, "p_hat_pct": 100 * k / n, "p_value": pv}, _tiny_note(pv)


def _nonzero(name, v):
    if v == 0:
        raise CalcError(f"{name} cannot be 0 (division by zero)")
    return v


def _implied(a):
    v, unit = a["price"], a["unit"]
    if unit == "cents":
        if not 0 < v < 100:
            raise CalcError("a price in cents is between 0 and 100")
        p = v / 100.0
    elif unit == "dollars":
        if not 0 < v < 1:
            raise CalcError("a price in dollars is between 0 and 1")
        p = float(v)
    elif unit == "american":
        if -100 < v < 100:
            raise CalcError("American odds are +100 or more, or -100 or less")
        p = 100.0 / (v + 100.0) if v > 0 else -v / (-v + 100.0)
    else:
        if v <= 1.0:
            raise CalcError("decimal odds are above 1")
        p = 1.0 / v
    return {"prob": p, "prob_pct": 100 * p}, ["an implied probability includes the book's margin; devig a two-way "
                                              "market to remove it"]


def _devig(a):
    y, n = a["p_yes"], a["p_no"]
    s = y + n
    return {"fair_yes": y / s, "fair_yes_pct": 100 * y / s, "fair_no": n / s, "fair_no_pct": 100 * n / s,
            "overround_pct": 100 * (s - 1.0)}, []


def _breakeven(a):
    x, picks = a["payout"], a["picks"]
    if x <= 1.0:
        raise CalcError("payout is the total returned per 1 staked when every pick wins (3 for 3x): above 1")
    per = (1.0 / x) ** (1.0 / picks)
    return {"per_pick": per, "per_pick_pct": 100 * per, "all_correct_pct": 100 / x}, []


def _ev(a):
    p, c, fee = a["p"], a["price_cents"], a["fee"]
    if not 1 <= c <= 99:
        raise CalcError("price_cents is the ask in cents, 1 to 99 (Kalshi's tick)")
    if fee == "kalshi":
        r = prop_value.ev_buy(p, c)
        return {"ev_cents": r["ev_c"], "fee_cents": r["fee_c"], "cost_cents": r["cost_c"], "roi_pct": 100 * r["roi"],
                "breakeven_pct": 100 * r["breakeven_p"]}, ["one contract at the ask, Kalshi's taker fee in"]
    ev = 100.0 * p - c
    return {"ev_cents": ev, "fee_cents": 0.0, "cost_cents": float(c), "roi_pct": 100 * ev / c,
            "breakeven_pct": float(c)}, ["no fee: a real Kalshi buy pays one"]


def _ret(a):
    p, stake, x = a["p"], a["stake"], a["payout"]
    if stake <= 0:
        raise CalcError("stake must be above 0")
    if x <= 0:
        raise CalcError("payout is the total returned per 1 staked on a win: above 0")
    exp = p * stake * x - stake
    return {"expected_profit": exp, "expected_return_pct": 100 * (p * x - 1.0)}, [
        "hypothetical: an expected value over many repeats, not a forecast of one result"]


def _pairs(a):
    ps, ys = a["probs"], a["outcomes"]
    if len(ps) != len(ys):
        raise CalcError("probs and outcomes must be the same length")
    for i, p in enumerate(ps):
        if not 0.0 <= p <= 1.0:
            raise CalcError(f"probs[{i}] is a proportion from 0 to 1")
    for i, y in enumerate(ys):
        if y not in (0, 1):
            raise CalcError(f"outcomes[{i}] must be 0 or 1")
    return [float(p) for p in ps], [int(y) for y in ys]


def _brier(a):
    ps, ys = _pairs(a)
    return {"brier": prop_dist.brier(ps, ys), "n": len(ps)}, ["always-50% scores 0.25"]


def _logloss(a):
    ps, ys = _pairs(a)
    return {"log_loss": prop_dist.log_loss(ps, ys), "n": len(ps)}, ["nats; always-50% scores 0.693"]


def _ece(a):
    ps, ys = _pairs(a)
    rows = prop_dist.reliability_table(ps, ys, a["bins"], "uniform")
    return {"calibration_error_pct": 100 * prop_dist.ece(ps, ys, a["bins"], "uniform"), "n": len(ps),
            "bins_used": len(rows)}, ["expected calibration error; biased upward on small samples"]


def _stat(fn):
    def run(a):
        v = a["values"]
        if fn in ("stdev", "variance") and len(v) < 2:
            raise CalcError(f"{fn} needs at least 2 values")
        r = {"sum": math.fsum, "mean": statistics.fmean, "median": statistics.median,
             "stdev": statistics.stdev, "variance": statistics.variance}[fn](v)
        return {fn: r, "count": len(v)}, ["sample (n - 1) definition"] if fn in ("stdev", "variance") else []
    return run


def _wmean(a):
    v, w = a["values"], a["weights"]
    if len(v) != len(w):
        raise CalcError("values and weights must be the same length")
    if any(x < 0 for x in w) or math.fsum(w) <= 0:
        raise CalcError("weights must be 0 or more and not all 0")
    return {"weighted_mean": math.fsum(x * y for x, y in zip(v, w)) / math.fsum(w), "count": len(v)}, []


def _o(role="operand", **kw):
    return dict(kw, role=role)


_K = _o(t="count")
_N = _o(t="count", lo=1)
_P0 = _o(t="prob", assumable=True)
_ALT = _o("setting", t="enum", values=("two-sided", "less", "greater"), default="two-sided")
_LEVEL = _o("setting", t="level", default=0.95)
_PROBS = _o(t="list", elem="prob")
_OUTS = _o(t="list", elem="count")

# name -> (args, fn, the result units, a one-line description for the owner)
OPS = {
    "percent_of": ({"part": _o(t="num"), "whole": _o(t="num")},
                   lambda a: ({"percent": 100 * a["part"] / _nonzero("whole", a["whole"]),
                               "proportion": a["part"] / a["whole"]}, []), {"percent": "%"}),
    "pct_change": ({"old": _o(t="num"), "new": _o(t="num")},
                   lambda a: ({"pct_change": 100 * (a["new"] - a["old"]) / abs(_nonzero("old", a["old"]))}, []),
                   {"pct_change": "%"}),
    "diff": ({"a": _o(t="num"), "b": _o(t="num")}, lambda a: ({"difference": a["a"] - a["b"]}, []),
             {"difference": "units of a (points when a and b are percents)"}),
    "ratio": ({"a": _o(t="num"), "b": _o(t="num")},
              lambda a: ({"ratio": a["a"] / _nonzero("b", a["b"])}, []), {"ratio": "x"}),
    "product": ({"a": _o(t="num"), "b": _o(t="num")}, lambda a: ({"product": a["a"] * a["b"]}, []), {}),
    "sum": ({"values": _o(t="list")}, _stat("sum"), {}),
    "mean": ({"values": _o(t="list")}, _stat("mean"), {}),
    "median": ({"values": _o(t="list")}, _stat("median"), {}),
    "stdev": ({"values": _o(t="list")}, _stat("stdev"), {}),
    "variance": ({"values": _o(t="list")}, _stat("variance"), {}),
    "weighted_mean": ({"values": _o(t="list"), "weights": _o(t="list")}, _wmean, {}),
    "proportion_ci": ({"k": _K, "n": _N, "level": _LEVEL,
                       "method": _o("setting", t="enum", values=("wilson", "wald", "agresti_coull", "clopper_pearson"),
                                    default="wilson")}, _ci, {"lo_pct": "%", "hi_pct": "%", "margin_pct": "points"}),
    "z_test": ({"k": _K, "n": _N, "p0": _P0, "alternative": _ALT}, _ztest,
               {"z": "standard errors", "p_value": "probability", "diff_pct": "points"}),
    "binomial_test": ({"k": _K, "n": _N, "p0": _P0, "alternative": _ALT}, _btest, {"p_value": "probability"}),
    "implied_prob": ({"price": _o(t="num"), "unit": _o("setting", t="enum",
                                                        values=("cents", "dollars", "american", "decimal"),
                                                        default="cents")}, _implied, {"prob_pct": "%"}),
    "devig": ({"p_yes": _o(t="prob"), "p_no": _o(t="prob")}, _devig, {"fair_yes_pct": "%"}),
    "breakeven": ({"payout": _o(t="num"), "picks": _o(t="count", lo=1, hi=20, default=1)}, _breakeven,
                  {"per_pick_pct": "%"}),
    "ev": ({"p": _o(t="prob01"), "price_cents": _o(t="num"),
            "fee": _o("setting", t="enum", values=("kalshi", "none"), default="kalshi")}, _ev,
           {"ev_cents": "cents a contract", "roi_pct": "%"}),
    "expected_return": ({"p": _o(t="prob01"), "stake": _o(t="num"), "payout": _o(t="num")}, _ret,
                        {"expected_profit": "stake units", "expected_return_pct": "%"}),
    "brier": ({"probs": _PROBS, "outcomes": _OUTS}, _brier, {"brier": "score"}),
    "log_loss": ({"probs": _PROBS, "outcomes": _OUTS}, _logloss, {"log_loss": "nats"}),
    "calibration_error": ({"probs": _PROBS, "outcomes": _OUTS,
                           "bins": _o("setting", t="count", lo=2, hi=20, default=10)}, _ece,
                          {"calibration_error_pct": "points"}),
}

# The model's view of the calculator: one compact line (the system prompt has a fixed room, ai_reasoning.PROMPT_ROOM_MIN)
DESCRIPTION = (
    "Vigil's calculator. tool_args {\"op\": name, inputs by name} or {\"batch\": [up to 6]}. Each input comes from a "
    "tool result, the owner's question or an earlier calc, else name it in \"hypothetical\": [names]; a null rate "
    "nobody gave may go in \"assume\": {\"p0\": \"why\"}. Proportions are 0-1 (0.6 = 60%). Ops: percent_of(part,whole) pct_change(old,new) diff(a,b) "
    "ratio(a,b) product(a,b) sum|mean|median|stdev|variance(values) weighted_mean(values,weights) "
    "proportion_ci(k,n,method=wilson|wald|agresti_coull|clopper_pearson,level=0.95) z_test(k,n,p0) "
    "binomial_test(k,n,p0) implied_prob(price,unit=cents|dollars|american|decimal) devig(p_yes,p_no) "
    "breakeven(payout,picks=1) ev(p,price_cents,fee=kalshi|none) expected_return(p,stake,payout) "
    "brier|log_loss|calibration_error(probs,outcomes).")


def describe():
    return {"name": "calc", "description": DESCRIPTION}      # no level: v2's list has none (every room character counts)


def _trim(v):
    if isinstance(v, float):
        return float(f"{v:.{SIG}g}")
    return v


# ---- provenance: where each input came from ------------------------------------------------------------------------------
def _decimals(v):
    if isinstance(v, int):
        return 0
    s = repr(float(v))
    if "e" in s or "E" in s:
        return 10
    return min(10, len(s.split(".", 1)[1])) if "." in s else 0


def _close(a, b):
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


class Ledger:
    """What one answer's model has seen, and the calculations made so far: the source every input is traced to.
    `add_tool(name, data, limit)` takes a tool result as the model saw it (its compact JSON cut at `limit` characters:
    a leaf past the cut was not seen and is not a source)."""

    def __init__(self, question=""):
        import ai_answer
        self.leaves = []        # {where, value, pct, labels}
        self.calcs = []         # public records, in order
        self.qvals = []         # (value, is_pct) the owner typed
        for v, d, pct in ai_answer.numbers(str(question or "")):
            self.qvals.append((v, pct))

    def add_tool(self, name, data, limit=None):
        import ai_answer
        for leaf in ai_answer.leaves(data, limit):
            if leaf.get("long"):              # a figure inside prose is shown, never the data's (as grounding reads it)
                continue
            leaf["where"] = f"{name}{leaf['path']}"
            leaf["tool"] = name
            self.leaves.append(leaf)

    # Which sources an input may come from, by its TYPE (Fable's review: matching any input at its own precision let
    # k = 69 be "retrieved (rounded from 0.6931)", a log loss read as a count -- the loophole v1 closed for "59%"):
    #   - a count (k, n, picks, an outcome) only EXACTLY and only from a field that is not a percent, never scaled,
    #     never rounded;
    #   - otherwise exact, or rounded only when the input itself has decimals (0.59 from 0.5875 says "rounded");
    #   - a percent source may be read as a proportion (60% is p0 0.6), and a fraction read as a percent only where its
    #     field is named like one (a hit_rate of 0.5875 is 58.75; a log loss of 0.6931 is never 69.31).
    def _match(self, v, src, src_pct, t="num"):
        if t == "count":
            # a count only from a count: exactly, and never from a percent ("hit 59%" is not 59 hits unless n is 100)
            if src_pct or not _close(src, v):
                return None
            return {"scaled": False, "rounded": False, "source_value": _trim(src), "exact": src}
        if _close(src, v):
            return {"scaled": False, "rounded": False, "source_value": _trim(src), "exact": src}
        d = _decimals(v)
        cands = [(src, False)]
        if src_pct and abs(src) > 1.0:
            cands.append((src / 100.0, True))
        if src_pct and abs(src) <= 1.0 and t != "prob":
            cands.append((src * 100.0, True))
        for s, scaled in cands:
            if _close(s, v):
                return {"scaled": scaled, "rounded": False, "source_value": _trim(src), "exact": s}
            if d >= 1 and _close(round(s, d), v):
                return {"scaled": scaled, "rounded": True, "source_value": _trim(src), "exact": s}
        return None

    def trace(self, v, t="num"):
        """Every place `v` could have come from, for an input of type `t` ("count", "prob" or "num"): [{kind, where,
        source_value, rounded, scaled, labels}] (the question first, then the data as shown, then calculations)."""
        out = []
        for q, pct in self.qvals:
            m = self._match(v, q, pct, t)
            if m:
                out.append(dict(m, kind="question", where="question", labels=[]))
        for lf in self.leaves:
            m = self._match(v, lf["value"], lf["pct"], t)
            if m:
                out.append(dict(m, kind="retrieved", where=lf["where"], tool=lf["tool"], labels=lf["labels"]))
        for c in self.calcs:
            for k, r in (c.get("result") or {}).items():
                if _is_num(r):
                    m = self._match(v, r, k.endswith("_pct") or k == "percent", t)
                    if m:
                        out.append(dict(m, kind="hypothetical" if c["kind"] == "hypothetical" else "derived",
                                        where=f"{c['id']}.{k}", labels=c.get("labels") or []))
        out.sort(key=lambda t: (t["rounded"], t["scaled"]))     # an exact match first, wherever it is
        return out


def _claim_ok(t, claim):
    claim = str(claim)
    return (t["kind"] == "question" and claim == "question") or t.get("tool") == claim \
        or t["where"].split(".", 1)[0] == claim


def _input(name, spec, raw, call, ledger, problems):
    """One operand checked and traced: (value, provenance) or None (a problem recorded)."""
    hyp = name in (call.get("hypothetical") or [])
    assume = (call.get("assume") or {}).get(name)
    claim = (call.get("from") or {}).get(name)
    t = spec["t"]
    try:
        if t == "count":
            v = _count(name, raw, spec.get("lo", 0), spec.get("hi", MAX_N))
        elif t == "prob":
            v = _prob(name, raw)
        elif t == "prob01":
            v = _prob(name, raw, open_=False)
        elif t == "list":
            v = _list(name, raw)
        else:
            v = _num(name, raw)
    except CalcError as e:
        problems.append(str(e))
        return None
    if hyp:
        return v, {"kind": "hypothetical"}
    if assume is not None:
        if not spec.get("assumable"):
            problems.append(f"{name} cannot be assumed: give it from the data or the question, or list it as "
                            "hypothetical")
            return None
        return v, {"kind": "assumed", "why": str(assume)[:80]}
    vals = v if isinstance(v, list) else [v]
    tt = spec.get("elem", "num") if t == "list" else ("count" if t == "count" else
                                                     "prob" if t in ("prob", "prob01") else "num")
    kinds, wheres, labels, rounded, used = {}, [], set(), False, []
    for x in vals:
        tr = ledger.trace(x, tt)
        if claim is not None:
            tr = [m for m in tr if _claim_ok(m, claim)]
        if not tr:
            where = f" in {claim}" if claim is not None else (" in any tool result, the owner's question or an "
                                                               "earlier calc")
            problems.append(f"{name} = {x:g} is not{where}: use the figure as shown, or list {name} as hypothetical "
                            "if it is an assumption")
            return None
        best = tr[0]
        kinds[best["kind"]] = kinds.get(best["kind"], 0) + 1
        rounded = rounded or best["rounded"]
        # a rounded input is computed from its exact source (Opus: 0.6 "rounded from 0.5875" made a 60% that the data
        # never held); the model's own figure is kept beside it
        used.append(best["exact"] if best["rounded"] else x)
        labels.update(best.get("labels") or [])
        if len(wheres) < 3:
            wheres.append(best["where"] + (" (rounded from %g)" % best["source_value"] if best["rounded"] else ""))
    kind = "hypothetical" if "hypothetical" in kinds else (
        next(iter(kinds)) if len(kinds) == 1 else "mixed")
    if rounded:
        given = v
        v = [float(u) for u in used] if isinstance(given, list) else float(used[0])
    prov = {"kind": kind, "from": wheres if isinstance(v, list) else wheres[0], "labels": sorted(labels)}
    if isinstance(v, list):
        prov["counts"] = kinds
    if rounded:
        prov["rounded"] = True
        prov["given"] = given if not isinstance(given, list) else f"{len(given)} values"
    if not isinstance(v, list):
        prov["ambiguous"] = len(ledger.trace(v, tt)) > 1
    return v, prov


def _setting(name, spec, raw, problems):
    if raw is None:
        return spec.get("default")
    t = spec["t"]
    try:
        if t == "enum":
            if raw not in spec["values"]:
                raise CalcError(f"{name} must be one of {', '.join(spec['values'])}")
            return raw
        if t == "level":
            v = float(_num(name, raw))
            if not 0.5 <= v < 1.0:
                raise CalcError(f"{name} is a confidence level from 0.5 to 0.999 (0.95 for 95%)")
            return v
        return _count(name, raw, spec.get("lo", 0), spec.get("hi", MAX_N))
    except CalcError as e:
        problems.append(str(e))
        return None


def run_one(call, ledger):
    """One operation: its public record (appended to the ledger) or CalcError naming every problem. Anything malformed
    the checks did not foresee is a refusal too (Fable: "hypothetical": [["k"]] raised TypeError out of the answer)."""
    try:
        return _run_one(call, ledger)
    except CalcError:
        raise
    except (TypeError, ValueError, OverflowError, KeyError, AttributeError) as e:
        raise CalcError(f"the calculation could not be read ({type(e).__name__})") from None


PAIRED = ("proportion_ci", "z_test", "binomial_test")


def _parent(where):
    """The record a traced field sits in: its path without the field's own key."""
    return str(where).rsplit(".", 1)[0] if "." in str(where) else ""


def _same_record(a, b):
    """Two traced fields of ONE record: the same dict, or one dict nested inside the other with the same identity
    (labels) -- a record's sub-dict of counts. Two sibling records, or a record and the payload's top level, are not."""
    pa, pb = _parent(a["where"]), _parent(b["where"])
    if pa == pb:
        return True
    nested = pa.startswith(pb + ".") or pb.startswith(pa + ".")
    return nested and set(a.get("labels") or []) == set(b.get("labels") or [])


def _shape(call):
    """The two unambiguous shapes models wrote beside the documented one (2026-12-10, the calculation smoke run: Gemma
    sent {"binomial_test": {"k": ...}} then {"op": ..., "inputs": {...}}; Ornith {"op": "z_test", "inputs": {...}}),
    flattened to {"op": ..., inputs by name}. Nothing is guessed: an op named twice, or an input given both inside and
    beside "inputs", stays as written and is refused with its reason."""
    if not isinstance(call, dict):
        return call
    out = dict(call)
    if "op" not in out:
        named = [k for k in out if k in OPS]
        if len(named) == 1 and isinstance(out[named[0]], dict):
            inner = out.pop(named[0])
            if not (set(inner) & set(out)):
                out.update(inner)
                out["op"] = named[0]
            else:
                return call
    if isinstance(out.get("inputs"), dict) and "inputs" not in OPS.get(out.get("op"), ({},))[0]:
        inner = out.pop("inputs")
        if set(inner) & set(out):
            return call
        out.update(inner)
    return out


def _run_one(call, ledger):
    if not isinstance(call, dict):
        raise CalcError("a calculation is a JSON object: {\"op\": name, inputs by name}")
    call = _shape(call)
    op = call.get("op")
    if not isinstance(op, str) or op not in OPS:
        raise CalcError(f"there is no op {str(op)[:30]!r}; the ops are: {', '.join(OPS)}")
    if len(ledger.calcs) >= MAX_CALCS:
        raise CalcError(f"the limit of {MAX_CALCS} calculations for one answer is spent")
    args, fn, units = OPS[op]
    extra = [k for k in call if k not in args and k not in ("op", "hypothetical", "assume", "from")]
    if extra:
        raise CalcError(f"{op}: no input called {str(extra[0])[:30]!r}; it takes {', '.join(args)}")
    for key in ("hypothetical",):
        if call.get(key) is not None and (not isinstance(call[key], list) or
                                          any(x not in args for x in call[key])):
            raise CalcError(f"{key} is a list of this op's input names")
    for key in ("assume", "from"):
        if call.get(key) is not None and (not isinstance(call[key], dict) or any(x not in args for x in call[key])):
            raise CalcError(f"{key} maps this op's input names to a short reason or source")
    problems, a, inputs = [], {}, {}
    for name, spec in args.items():
        if spec["role"] == "setting":
            a[name] = _setting(name, spec, call.get(name), problems)
            inputs[name] = {"value": a[name], "kind": "default" if call.get(name) is None else "setting"}
            continue
        if call.get(name) is None:
            if "default" in spec:
                a[name] = spec["default"]
                inputs[name] = {"value": a[name], "kind": "default"}
                continue
            problems.append(f"{op}: {name} is required")
            continue
        got = _input(name, spec, call[name], call, ledger, problems)
        if got is not None:
            a[name], prov = got
            inputs[name] = dict(prov, value=a[name] if not isinstance(a[name], list) else f"{len(a[name])} values")
    if not problems and op in PAIRED:
        # one record's hits and trials (the owner, 2026-12-10: "a valid calculation using unrelated records" must have a
        # predictable outcome). Both read from the data: they must come from ONE record -- the same dict, or one nested
        # inside the other with the same identity. Every place each value could have come from is tried, and the test
        # is refused only when no pair is one record (Fable, Opus: shared labels let NFL rushing's n meet NFL
        # receiving's hits, the top-level sport made every Matchups stat "one record", and the first trace of a 100
        # that two records hold refused an honest test). The pair found is the one recorded. Operands that compare
        # records (ratio, diff, pct_change) are allowed and say whose they are in the record's labels
        lk, ln = (inputs.get("k") or {}), (inputs.get("n") or {})
        if lk.get("kind") == "retrieved" and ln.get("kind") == "retrieved":
            claims = call.get("from") or {}

            def cands(name):
                return [m for m in ledger.trace(a[name], "count") if m["kind"] == "retrieved"
                        and (claims.get(name) is None or _claim_ok(m, claims[name]))]
            ck_, cn_ = cands("k"), cands("n")
            pair = next(((x, y) for x in ck_ for y in cn_ if _same_record(x, y)), None)
            if pair is None:
                def name_of(c_, o_):
                    if not c_:
                        return "?"
                    lab = ", ".join(sorted(c_[0].get("labels") or [])[:3])
                    same = o_ and set(c_[0].get("labels") or []) == set(o_[0].get("labels") or [])
                    return (_parent(c_[0]["where"]) if same or not lab else lab)[-60:]
                problems.append(f"k comes from one record ({name_of(ck_, cn_)}) and n from another "
                                f"({name_of(cn_, ck_)}): a test takes ONE record's hits and trials")
            else:
                for prov, m in ((lk, pair[0]), (ln, pair[1])):
                    prov["from"] = m["where"]
                    prov["labels"] = sorted(m.get("labels") or [])
    if problems:
        raise CalcError(f"{op}: " + "; ".join(problems[:4]))
    try:
        result, notes = fn(a)
    except (ValueError, ZeroDivisionError, OverflowError) as e:
        raise CalcError(f"{op}: {e}") from None
    result = {k: _trim(v) for k, v in result.items()}
    if any(isinstance(v, float) and not math.isfinite(v) for v in result.values()):
        raise CalcError(f"{op}: the result is not a finite number")
    kinds = {p.get("kind") for p in inputs.values()}
    hyp = "hypothetical" in kinds or any((p.get("counts") or {}).get("hypothetical") for p in inputs.values())
    labels = sorted({lb for p in inputs.values() for lb in (p.get("labels") or [])})
    rec = {"id": f"c{len(ledger.calcs) + 1}", "op": op, "inputs": inputs, "result": result,
           "units": units, "notes": notes, "kind": "hypothetical" if hyp else "derived", "labels": labels,
           "assumptions": {k: p.get("why") for k, p in inputs.items() if p.get("kind") == "assumed"},
           "version": VERSION}
    ledger.calcs.append(rec)
    return rec


def run(args, ledger):
    """The calc tool: one operation or a batch. (what the model reads, [records]) or CalcError when nothing ran. A
    batch runs in order; one that fails is reported in its place and the rest still run."""
    if not isinstance(args, dict):
        raise CalcError("calc takes a JSON object: {\"op\": name, inputs by name} or {\"batch\": [...]}")
    if "batch" in args:
        if set(args) != {"batch"} or not isinstance(args["batch"], list) or not 1 <= len(args["batch"]) <= MAX_BATCH:
            raise CalcError(f"batch is a list of 1-{MAX_BATCH} calculations and nothing else")
        calls = args["batch"]
    else:
        calls = [args]
    shown, recs = [], []
    for c in calls:
        try:
            r = run_one(c, ledger)
            recs.append(r)
            shown.append(for_model(r))
        except CalcError as e:
            if len(calls) == 1:
                raise
            shown.append({"error": str(e)[:300]})
    if not recs:
        raise CalcError("no calculation ran: " + "; ".join(s.get("error", "") for s in shown)[:400])
    txt = json.dumps(shown if len(shown) > 1 else shown[0], separators=(",", ":"), default=str)
    if len(txt) > RESULT_CHARS:                     # bounded by construction; never cut into a lie
        txt = json.dumps([{"calc": r["id"], "op": r["op"], "result": r["result"]} for r in recs],
                         separators=(",", ":"))[:RESULT_CHARS]
    return txt, recs


def for_model(rec):
    """What the model reads: the result, where each input came from, the units, any assumption and note."""
    ins = {k: {"value": p.get("value"), "from": p.get("from") or p.get("kind")} for k, p in rec["inputs"].items()
           if p.get("kind") not in ("default", "setting")}
    out = {"calc": rec["id"], "op": rec["op"], "result": rec["result"], "inputs": ins, "kind": rec["kind"]}
    if rec["units"]:
        out["units"] = rec["units"]
    if rec["assumptions"]:
        out["assumed"] = rec["assumptions"]
    if rec["notes"]:
        out["notes"] = rec["notes"]
    if rec["kind"] == "hypothetical":
        out["say"] = "hypothetical: say so wherever you use these figures"
    return out


# ---- the owner's line under an answer ------------------------------------------------------------------------------------
def _f(v, d=1):
    if isinstance(v, str):
        return v
    if not _is_num(v):
        return "?"
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    s = f"{v:.{d}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _fp(p):
    """A p-value for the owner: "= 0.683", or "< 0.001" -- never "= 0" (Fable: 5.5e-89 printed as p = 0)."""
    return "< 0.001" if _is_num(p) and p < 0.001 else f"= {_f(p, 3)}"


def _src(p):
    k = p.get("kind")
    if k == "question":
        return "your question"
    if k == "retrieved":
        w = p.get("from")
        return (w[0] if isinstance(w, list) and w else w or "Vigil's data").split(".", 1)[0].split("[", 1)[0]
    if k == "derived":
        return "an earlier calculation"
    return {"hypothetical": "an assumption (hypothetical)", "assumed": "an assumption"}.get(k, k or "?")


def summary(rec):
    """One line for the owner: what was calculated, from what, and the result."""
    a, r, op = {k: p.get("value") for k, p in rec["inputs"].items()}, rec["result"], rec["op"]
    srcs = sorted({_src(p) for p in rec["inputs"].values() if p.get("kind") not in ("default", "setting")})
    if op == "proportion_ci":
        meth = {"wilson": "Wilson", "wald": "Wald", "agresti_coull": "Agresti-Coull",
                "clopper_pearson": "Clopper-Pearson (exact)"}.get(a.get("method"), a.get("method"))
        s = (f"{_f(a.get('level', 0.95) * 100, 0)}% {meth} interval for {_f(a['k'], 0)} of {_f(a['n'], 0)}: "
             f"{_f(r['lo_pct'])}% to {_f(r['hi_pct'])}%")
    elif op == "z_test":
        s = (f"z-test of {_f(a['k'], 0)} of {_f(a['n'], 0)} against {_f(100 * a['p0'])}%: z = {_f(r['z'], 2)}, "
             f"{a.get('alternative')} p {_fp(r['p_value'])}")
    elif op == "binomial_test":
        s = (f"exact binomial test of {_f(a['k'], 0)} of {_f(a['n'], 0)} against {_f(100 * a['p0'])}%: "
             f"{a.get('alternative')} p {_fp(r['p_value'])}")
    else:
        main = next(iter(r.items()))
        s = f"{op.replace('_', ' ')}: {main[0].replace('_', ' ')} = {_f(main[1], 3)}"
    tail = f" (inputs from {', '.join(srcs)})" if srcs else ""
    if any(p.get("rounded") for p in rec["inputs"].values()):
        tail += "; an input the model rounded was computed from its exact source value"
    if rec["assumptions"]:
        tail += "; assumed: " + ", ".join(f"{k} ({v})" for k, v in rec["assumptions"].items())
    return ("Hypothetical: " if rec["kind"] == "hypothetical" else "") + s + tail
