"""Vigil AI: the grounding step every answer passes before the owner sees it (AI-B, research/reports/vigil_ai_plan.md
section 7c item 3, 2026-12-08).

The owner: "Rather than merely labeling invented numerical claims UNSOURCED, block or remove them." Every number in
the model's words must be one the model was SHOWN (the compact tool results in its prompt -- never the whole payload
a route returned) or one the owner typed in his question; a sentence carrying any other number is REMOVED and the
answer says a figure could not be computed from the data available. Tables and cards are drawn by code from the
results and never pass through here.

A number matches at its OWN written precision (the Opus review, 2026-12-08: "59.4%" had passed because 58.8 rounds to
59, and a 400-prop payload made every integer 0-100 "sourced"): an answer number with d decimals must equal some
source rounded to d decimals, a fraction read as a percent included (0.588 -> 58.8%, 59%). Dates, clock times, week
numbers, quarters (Q1-Q4) and the downs and quarters ordinals (1st-4th) are not figures and are masked first; a
month only counts when a real month name stands before the day, and never before a percent. Spelled-out numbers
("seventy percent") are not caught -- a known limit.
"""
import json
import math
import re

# A percent is "%" or the word ("58 percent", "per cent", "pct"): an Opus review measured "It reads N percent." accepted
# for 47 of 101 integers when only "%" counted (2026-12-08) -- the word must meet the same percent-only rule.
_PCT_WORD = r"\s*(?:percent|per\s*cent|pct)\b"
_NUM = re.compile(r"(?<![\d.,])[-+]?\$?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:%|" + _PCT_WORD + ")?",
                  re.I)
# v2 reads a sign only where no letter, digit or "%" sits right before it: "a 52-of-100 record", "went 7-for-10" and the
# ranges "54.2-63.8" and "54.1%-63.7%" hold no negative figure (Opus, Fable); v1 keeps _NUM byte for byte
_NUM_V2 = re.compile(r"(?<![\d.,])(?:(?<![A-Za-z\d%])[-+])?\$?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
                     r"(?:%|" + _PCT_WORD + ")?", re.I)
_PCT_TAIL = re.compile(r"(?:%|" + _PCT_WORD + r")$", re.I)
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_EXEMPT = re.compile(
    r"\b" + _MONTH + r"\.?\s+\d{1,2}(?![\d%]|[.,]\d|" + _PCT_WORD + r")|"  # Dec 8 (not "Dec 8%"); may end a sentence
    r"\b\d{1,2}:\d{2}\b|\b\d{4}-\d{2}-\d{2}\b|"             # 7:30, 2026-12-08
    r"\b(?:week|wk)\s*\d{1,2}(?![\d%]|[.,]\d|" + _PCT_WORD + r")|"   # week 14 (not "week 75% of calls")
    r"\b[Qq][1-4]\b|\b[1-4](?:st|nd|rd|th)\b", re.I)        # Q4, 3rd down, 4th quarter
_ABBR = re.compile(r"(?:\b(?:St|Jr|Sr|vs|No|Mr|Dr|Mt|Ft|approx|e\.g|i\.e)|\b[A-Z])\.$")
NOTICE = "A figure was removed because it could not be computed from the data available."


def _canon(tok):
    """'1,234.5%' -> (1234.5, decimals written, True); '58 percent' -> (58.0, 0, True); '238' -> (238.0, 0, False);
    None when it is not a number."""
    t = tok.replace("$", "").replace(",", "")
    m = _PCT_TAIL.search(t)
    if m:
        t = t[:m.start()]
    try:
        v = float(t)
    except ValueError:
        return None
    return v, (len(t.split(".", 1)[1]) if "." in t else 0), bool(m)


# A percent in the answer must match a value that WAS a percent in what the model saw: a field named like one, a
# figure written with "%", or a fraction (read x100). Lines, medians, counts and years are not percents -- without
# this, three-quarters of whole-number percents matched something in a workflow's own output (measured 2026-12-08).
_PCT_KEY = re.compile(r"pct|prob|p_side|p_more|p_less|p_at|rate|share|tested|percent|chance", re.I)
_KV = re.compile(r'"([A-Za-z0-9_]+)":\s*(-?\d+(?:\.\d+)?)')


def _values(obj, out, pct, key="", depth=0):
    if depth > 40 or isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out.append(float(obj))
        if _PCT_KEY.search(key) or abs(obj) <= 1.0:
            pct.append(float(obj) * (100.0 if abs(obj) <= 1.0 and not _PCT_KEY.search(key) else 1.0))
            if abs(obj) <= 1.0 and _PCT_KEY.search(key):
                pct.append(float(obj) * 100.0)
    elif isinstance(obj, str):
        for m in _KV.finditer(obj):                 # a compact JSON text keeps its keys: read them
            v = float(m.group(2))
            if _PCT_KEY.search(m.group(1)):
                pct.append(v)
                if abs(v) <= 1.0:
                    pct.append(100.0 * v)
        for m in _NUM.finditer(obj):
            c = _canon(m.group(0))
            if c:
                out.append(c[0])
                if c[2]:
                    pct.append(c[0])
                elif abs(c[0]) <= 1.0:
                    pct.append(100.0 * c[0])
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _values(v, out, pct, str(k), depth + 1)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _values(v, out, pct, key, depth + 1)


class Sources:
    """The numbers the answer may quote, matched at the precision the answer writes them."""

    def __init__(self, shown, question=""):
        vals, pct = [], []
        _values(shown, vals, pct)
        _values(question, vals, pct)
        self.vals, self.pct = vals, pct
        self._by = {}

    def has(self, v, d, is_pct=False):
        d = min(d, 4)
        k = (d, is_pct)
        if k not in self._by:
            self._by[k] = {round(x, d) for x in (self.pct if is_pct else self.vals)}
        return round(v, d) in self._by[k]


def _sentences(line):
    """A line's sentences, never split after an abbreviation (St. Brown) or a lone initial."""
    parts, out = re.split(r"(?<=[.!?])\s+", line), []
    for p in parts:
        if out and _ABBR.search(out[-1]):
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    return [p for p in out if p.strip()]


def ground(text, shown, question=""):
    """(the answer with every sentence holding an unsourced number removed, [the removed sentences]). `shown` is what
    the model was shown (strings or data); line breaks are kept; the notice is added once when anything was removed."""
    src = Sources(shown, question)
    lines_out, removed = [], []
    for line in str(text or "").strip().split("\n"):
        kept = []
        for sent in _sentences(line):
            masked = _EXEMPT.sub(" ", sent)
            bad = False
            for m in _NUM.finditer(masked):
                c = _canon(m.group(0))
                if c and not src.has(c[0], c[1], c[2]):
                    bad = True
                    break
            (removed if bad else kept).append(sent)
        if kept or not line.strip():
            lines_out.append(" ".join(kept))
    out = "\n".join(lines_out).strip()
    if removed:
        out = (out + "\n\n" if out else "") + NOTICE
    return out, removed


# ==== v2: grounding with provenance (2026-12-09) ========================================================================
# The owner, after the first remote smoke run: "Vigil currently treats performing arithmetic as inventing information"
# -- every correct derived figure was removed, three answers of three. v2 adds the calculator (ai_calc) as a source
# and keeps every rule above: a number must still be one the model was SHOWN, one the owner TYPED, or one Vigil's
# calculator COMPUTED from those. Nothing is relaxed globally. The rules, each from a reproduction (the reviews of
# 2026-12-09: Fable, then an Opus adversarial pass, `research/reports/ai_arena/runner.md` section 7):
#   - the data's figures are its TYPED fields and its short labels, read in the order the model saw them (`leaves`):
#     never a figure inside long prose (a card's "weakest point", a note), never the cut note's character count, and
#     a negative or a figure in an array read as itself (the text scan read "[1.15,-0.12]" as 1.15 and 0.12);
#   - a calculation's RESULT is a source; a hypothetical result only in the clause that supposes it ("If n were
#     1,500, z would be ..."), an assumed input only beside its assumption ("assuming a coin flip's 50%");
#   - a magnitude ("0.41 standard errors below") stands for a negative result only beside a word that says below;
#   - conventional thresholds are phrases, never sources: "p < 0.05", "the 5% level", "95% confidence";
#   - a digit inside a name is not a figure ("pick6", "qwen3.5", "gemma4:12b"); a figure glued to one letter
#     ("x3.7", "o45.5") or to a percent ("edge61%") still is; U+2212, and a dash after "=", is a minus;
#   - the association check: the data's records are told apart by their IDENTITY -- a collection's key
#     (models.cfb_book, stats.pts) and name fields (player, bucket, stat, team), abbreviations read as words (pts is
#     points); a sentence's figure must belong to the record it names nearest before it (else after it), or to no
#     record in particular; the owner's own figure stands only as a comparison ("against", "than", "your", ...) and
#     only for the record his question attached it to. It is a HEURISTIC: it reads names, not meaning; a sentence that
#     names no record is not checked, and a figure every record shares is no one's.
_IDENT = re.compile(
    r"\b[A-Za-z][\w.-]*:\d+(?:\.\d+)?[bBmM]\b"
    r"|\b(?:qwen|gemma|bonsai|ornith|llama|phi|mistral|deepseek|gpt-oss|inkling)-?\d+(?:\.\d+)?(?:b\b)?"
    r"|(?<=[A-Za-z_][A-Za-z_])\d+(?![\d%]|\.\d|" + _PCT_WORD + r")"
    # the 0 of the null's own symbol, "p0" / "H0", is part of a name (2026-12-11: Gemma's "p0=0.6" -- its 0 passed only
    # because a p of 0.1036 rounds to 0)
    r"|(?<=\b[pPhH])0(?![\d%]|\.\d)", re.I)
_THRESH = re.compile(r"\bp\s*(?:<=|>=|<|>|≤|≥)\s*0?\.(?:05|01|001|1|10)\b"
                     r"|\b(?:1|5|10)\s*(?:%|percent)\s+(?:significance\s+)?(?:level|threshold|significance)\b"
                     r"|\b(?:80|90|95|99)\s*(?:%|percent)\s+(?:confidence|interval|CI|level|band)\b", re.I)
_DASH_MINUS = re.compile(r"(?:(?<=[=≈<>(:])|(?<=[=≈<>(:]\s)|^)[‒–﹣－](?=\d)")
# a sentence that supposes: in the figure's own clause, or opening the sentence ("If n were 1,500, z would be ...").
# Not "were", "could", "projected" (Fable: "There were 80 hits" passed), not "null" or a concessive "even if" (Opus:
# "rejects the null of 60%", "Even if the sample is small, ... z = -3.27" passed)
_HYPO = re.compile(r"\b(?:if|would|suppose|supposing|assum\w*|hypothetical\w*|scenario|imagine|what\s+if)\b", re.I)
_HYPO_START = re.compile(r"^\W*(?:if|suppose|supposing|assuming|hypothetically|imagine|what\s+if|in\s+a\s+"
                         r"hypothetical)\b", re.I)
_EVEN_IF = re.compile(r"\beven\s+if\b", re.I)
_ASSUMED = re.compile(r"\b(?:assum\w*|null|baseline|coin[\s-]*flip|suppos\w*|if)\b", re.I)
_NEG_DIR = re.compile(r"\b(?:below|under|less|lower|short|fewer|behind|down|worse|negative|beneath|drop\w*|fell|"
                      r"declin\w*|trail\w*|minus)\b", re.I)
# a word that states a size with no direction: "the gap is 8 points", "a difference of 8" (Fable) -- a magnitude may
# stand beside it, as beside "below", but never beside an "above"-type word
_UNSIGNED = re.compile(r"\b(?:gap|difference|differs?|distance|margin|apart|off\s+by)\b", re.I)
_POS_DIR = re.compile(r"\b(?:above|over|more|higher|exceed\w*|better|positive|up|beat\w*|ahead|plus)\b", re.I)
_ID_KEY = re.compile(r"^(?:player|name|team|opp|opponent|bucket|stat|sport|league|matchup|game|market|model|series|"
                     r"ticker|title|label|event|book|position|pos|athlete|fighter|driver|club)$|_name$", re.I)
_SYN = {"pts": "point", "reb": "rebound", "ast": "assist", "fg3m": "three", "fg3": "three", "stl": "steal",
        "blk": "block", "tov": "turnover", "yds": "yard", "cfb": "college", "ncaaf": "college", "ats": "spread"}
_STOP = frozenset("the and for with from this that are was were has have had not but its his her they them their "
                  "you your our more less over under than into per yes true false null none all any each some most "
                  "out off also only just very much many one two three side pick picks data result results value "
                  "values record records total game games stat stats line lines model".split())
LONG_TEXT = 60              # a string longer than this is prose: its figures are not the data's
# a field named like a percent (v2): v1's words, and a break-even or a return (Pick 6's "breakeven" is 57.7, a percent).
# v1 matches its words anywhere in the name; v2 reads them per word of the name, at its start or end ("hit_rate",
# "winrate", "probability", "hitpct"), so "generated" (a count) and "generated_ts" (a time) are not percents
_PCT_KEY_V2 = re.compile(r"p_side|p_more|p_less|p_at|break_?even|roi\b|return_pct", re.I)
_PCT_WORDS_V2 = ("pct", "prob", "rate", "share", "tested", "percent", "chance")


def _pct_key_v2(key):
    if _PCT_KEY_V2.search(key):
        return True
    return any(w.startswith(t) or w.endswith(t) for w in re.split(r"[^a-z0-9]+", str(key).lower()) if w
               for t in _PCT_WORDS_V2)
NOTICE_V2 = ("A figure was removed: it was not in Vigil's data or your question, and Vigil's calculator did not "
             "compute it.")
NOTICE_HYPO = "A hypothetical figure was removed because its sentence did not say it was hypothetical."
NOTICE_ASSOC = ("A figure was removed because Vigil's data holds it for something other than what its sentence "
                "names.")
# 2026-12-11: Bonsai 2.5's every sentence was removed in the Integrity run, and the owner would have read the removal
# notice alone, as if it were the answer
NOTICE_NONE_KEPT = "Nothing in the model's answer could be kept: every sentence failed a check below."
NOTICES = (NOTICE, NOTICE_V2, NOTICE_HYPO, NOTICE_ASSOC, NOTICE_NONE_KEPT)
# The null a clause tests against, by the words that name one: "different from 60%", "against 0.6", "than 60%", "the null
# of 60%", "p0 = 0.6", "H0: p = 0.6" (2026-12-11, Opus: a significance claim or a quoted z / p was supported by a test
# against ANOTHER null -- "Yes: NBA points is significantly different from 60%" stood on a coin-flip test)
_NULL_NAMED = re.compile(r"(?:\b(?:from|against|than|versus|vs\.?|below|above|under|over|beneath|beyond|exceed\w*|"
                         r"compared\s+(?:with|to)|relative\s+to|short\s+of)|\bnull(?:\s+(?:hypothesis|hit\s+rate|rate|value|"
                         r"proportion))?(?:\s+(?:of|is|=|at))?|\b[pP]\s*(?:_?0|\u2080)\s*(?:=|\u2248|:|of|is)|"
                         r"\bH\s*(?:_?0|\u2080)\s*:?\s*(?:p|rate)?\s*(?:=|\u2248|:|of|is)?)\s*(?:a\s+|the\s+|an\s+)?"
                         r"(?:[\w'\u2019-]+\s+){0,2}?(?P<v>\d+(?:\.\d+)?\s*%|0?\.\d+)(?!\d|\.\d)"
                         r"(?!\s*(?:hits?\b(?!\s+rates?)|predictions?|games?|wins?|picks?|props?|"
                         r"of\s+(?:the\s+)?(?:time|calls|picks)))"
                         r"|(?<![\w.])(?P<v2>\d+(?:\.\d+)?\s*%|0?\.\d+)\s+(?:[\w'\u2019-]+\s+)?(?:null|hypothes[ie]s)\b"
                         r"|\bnull(?:\s+hypothesis)?\s+that\s+[^.;:]{0,40}?\b(?:is|=|of|equals?)\s+"
                         r"(?P<v3>\d+(?:\.\d+)?\s*%|0?\.\d+)(?!\d|\.\d)", re.I)
# A figure written as the null ("p0 =", "H0: p =", "the null (rate) of"): see the figure loop in ground_v2.
_NULL_NOTE_HEAD = re.compile(r"(?:\b[pP]\s*(?:_?0|\u2080)|\bH\s*(?:_?0|\u2080)\s*:?\s*(?:p|rate)?|\bnull(?:\s+(?:hypothesis|"
                             r"hit\s+rate|rate|value|proportion))?(?:\s+(?:value|rate))?)\s*(?:=|\u2248|:|of|is)\s*$", re.I)
# words that make a figure written as the null the record's own value ("sits AT the null of 60%"); never "to" (AC19a:
# "we fail to reject the null of 60%" was read as a value)
_NULL_VALUE_BEFORE = re.compile(r"^(?:at|matches|match|matched|equals|equal|equaled|equalled|exactly|right)$", re.I)


# an assumed null is said to be one ("null" alone is no such word: "the null of 60%" names the owner's)
_ASSUMED_SAID = re.compile(r"\b(?:assum\w*|suppos\w*|coin[\s-]*flip|baseline|if)\b", re.I)


def _named_nulls(txt, ctx=None):
    """The nulls a text names, as fractions (see _NULL_NAMED). A significance level is no null: "greater than 0.05"
    beside a p-value is read through the level mask (_mask_alpha), as grounding reads it -- and a level-shaped decimal
    (0.05, 0.01, 0.001, 0.1) is never one in a sentence `ctx` that speaks of a p-value or significance, wherever the p
    sits (Fable, round 3: "With p = 0.1025, NFL receiving is not significant; the NFL bucket stays above 0.05" read
    0.05 as the null)."""
    sig = bool(_P_WORD.search(str(ctx if ctx is not None else txt or "")) or re.search(
        r"significan|\breject", str(ctx if ctx is not None else txt or ""), re.I))
    out = []
    for m in _NULL_NAMED.finditer(_mask_alpha(_THRESH.sub(_blank, str(txt or "")))):
        g = (m.group("v") or m.group("v2") or m.group("v3")).replace(" ", "")
        x = float(g[:-1]) / 100.0 if g.endswith("%") else float(g)
        if sig and not g.endswith("%") and any(abs(x - lv) < 1e-12 for lv in (0.05, 0.01, 0.001, 0.1)):
            continue
        if 0.0 <= x <= 1.0:
            out.append(x)
    return out


_SEG_CUT = re.compile(r"[;:]|\.\s|\b(?:but|while|whereas|yet)\b", re.I)


def _null_segment(sent, pos):
    """The stretch of a sentence a figure at `pos` belongs to, for the null it is quoted under: back to the last ';',
    ':', full stop or but / while / whereas -- a parenthesis takes the null of the words it closes (Fable: "Against 60%
    the gap is decisive (z = -9.17); against 78% it is not (z = -0.41)" read both nulls for both z's)."""
    head = sent[:pos]
    cuts = [m.end() for m in _SEG_CUT.finditer(head)]
    return head[cuts[-1] if cuts else 0:]


def _p0_rates(txt, calcs):
    """The rates a text states that some calculation used as its null (Opus: "the market's 60% is also significantly
    different" names the null 0.6 with no preposition; the sentence's other clause had named 78%)."""
    p0s = [p_ for p_, _k in (_calc_p0(r) for r in calcs) if p_ is not None]
    return [x for x in _rates(_mask_alpha(_THRESH.sub(_blank, str(txt or ""))))
            if any(abs(x - p_) < 0.0005 for p_ in p0s)]


def _calc_p0(r):
    p_ = (r.get("inputs") or {}).get("p0")
    return (float(p_["value"]), p_.get("kind")) if isinstance(p_, dict) and isinstance(p_.get("value"), (int, float)) \
        else (None, None)


def _bind_nulls(calcs, nulls, assumed_ok):
    """The calculations a claim may stand on: one with no null, or whose null is one the claim names (an assumed null
    only where the sentence says it is assumed). No null named: every calculation."""
    if not nulls:
        return list(calcs)
    out = []
    for r in calcs:
        p0, kind = _calc_p0(r)
        if p0 is None or any(abs(p0 - x) < 0.0005 for x in nulls) or (kind == "assumed" and assumed_ok):
            out.append(r)
    return out
# A list marker opening a line ("3. Single bucket ..."): the sentence splitter made "3." a sentence of its own and its
# 3 an unsourced figure (2026-12-11, Bonsai 2's Integrity answer: a removal notice for a list number). A number is a
# marker only when TEXT follows it on its own line and it CONTINUES a list (1, or the last marker + 1): Fable's review --
# "Hits:\n53.", "53. That is the NFL receiving hit count." and "- 53) NFL receiving hits" had all hidden a made-up 53.
_LIST_MARK = re.compile(r"^\s*(?:[-*\u2022]\s*)?\(?\d{1,2}[.)]$")
_LEAD_MARK = re.compile(r"^\s*(?:[-*\u2022]\s*)?\(?\d{1,2}[.)](?=\s|$)")
_LINE_MARK = re.compile(r"^\s*(?:[-*\u2022]\s*)?\(?(\d{1,2})[.)]\s+\S")


_STATUS_BEFORE = re.compile(r"(?:\bHTTP|\bstatus(?:\s+code)?|\bcode|\berror|\breturned|\banswered|\bresponded(?:\s+with)?|"
                            r"\brefused(?:\s+with)?)\s*(?:an?\s+)?(?:HTTP\s+)?(?:status\s+)?(?:code\s+)?[:(]?\s*$", re.I)
_STATUS_AFTER = re.compile(r"\s*(?:$|[.,;:)\]!?(\u2014-]|(?:error|status|code|response|not\s+found|"
                           r"for|from|when|because|so|and|which|meaning|on)\b)", re.I)


_STATUS_CUT = re.compile(r"[;:,]|\bbut\b", re.I)


def _nearest_tool(sent, pos, names, recwords=()):
    """The tool a status figure at `pos` is the status of: the tool named last in the figure's OWN stretch of the
    sentence (back to the last ';', ':', ',' or 'but'), with no word naming a record of the data between it and the
    figure. Opus, round 3: "model_record returned 404" stood when only pick6_nfl_check had been refused; round 4:
    "pick6_nfl_check was refused; the NBA points page answered 404" and "After pick6_nfl_check, the record for NBA
    points also returned 404" stood -- the search reached past a ';' / ',' and past the record the data names."""
    head = sent[:pos]
    cuts = [m.end() for m in _STATUS_CUT.finditer(head)]
    lo = cuts[-1] if cuts else 0
    best, at, end = None, -1, -1
    for t_ in names:
        for mm in re.finditer(r"(?<![\w])" + re.escape(t_) + r"(?![\w])", head[lo:], re.I):
            if mm.start() > at:
                best, at, end = t_, mm.start(), mm.end()
    if best is None:
        return None
    between = head[lo + end:]
    if any(_norm_tok(w) in recwords for w in re.findall(r"[a-z][a-z0-9]*", between.lower())):
        return None
    return best


def _sentences_v2(line, marker=True):
    """_sentences, with a line's opening list marker kept on the sentence it numbers (`marker`: the line opens with a
    list number, see _LINE_MARK)."""
    out = []
    for p_ in _sentences(line):
        if marker and len(out) == 1 and _LIST_MARK.match(out[0]):
            out[0] = out[0] + " " + p_
        else:
            out.append(p_)
    return out


def _blank(m):
    return " " * len(m.group(0))


# ---- significance: levels as conventions, and claims about which side of a level a result fell (v2) -----------------
# 2026-12-10, the calculation smoke run and its two reviews. A significance level ("0.05", "the 5% level", "alpha =
# 0.05", a critical z of 1.96) is a CONVENTION: it needs no source -- Bonsai 2's fully calculated "p of about 0.683, far
# above 0.05" was removed for its 0.05. But which side of the level a result fell is a CLAIM about this answer's result
# (the owner: "a valid statistical threshold used in a fabricated factual claim" must have a predictable outcome), and
# with the level blanked nothing was left for grounding to hold: "The p-value is below 0.05, so the rate differs" stood
# beside a calculated p of 0.683.
#
# Everything here is read CLAUSE by clause (split at ; : , dashes and the joining words below): the first version read
# whole sentences, so a "would" anywhere switched the check off, two tests in one sentence were judged against one
# pooled p, and "the edge is above 0.10, but the p-value of 0.52 ..." masked the edge's figure (Opus, Fable).
# - A level is masked only where it is one: named as a level ("the 0.05 level", "alpha = 0.05", "the 5% significance
#   threshold", "neither the 0.05 nor the 0.01 level"), after "significant ... at", or after a comparison word or
#   symbol in a clause whose subject is a p-value ("p = 0.683 > 0.05", "the p-value is far above 0.05"); a critical z
#   beside |z| or "±". "The edge is above 0.05" and "p = 0.05" still need their source.
# - A claim: the p-value against a level (a word or a symbol), |z| against a critical value, "(statistically)
#   significant(ly)", "reach(es) significance", "reject the null" -- each read with the negation in its own clause
#   before it ("not", "cannot", "far from", "nowhere near", "hardly", "fails to", "no", "in-/non-significant") and with
#   its level ("at the 1% level") or, named nowhere, the conventional 0.05.
# - Its support, in order: the p its own clause ties to it ("the p-value of 0.683 is above 0.05"); any p its clause
#   states; then any p-value Vigil's calculator returned, the data holds (a p-value field) or the sentence states (one
#   that agrees is enough: with several tests the sentence's own is not identified -- a stated limit); then an interval
#   the calculator computed at the matching level, against the rates the sentence or the question names (inside: not
#   significant; outside: significant). With none of these, a claim of significance is removed and a claim of NO
#   significance is kept (it cannot be checked, and it claims nothing found -- Fable: "I cannot say whether it is
#   significant" and an interval-only answer were removed).
# - A clause that states a rule or supposes is not checked: a rule or conditional word before the claim in its own
#   clause ("to be significant ... has to be under 0.05", "the threshold is p < 0.05", "whether", "would", "if"), or a
#   sentence opening with a condition. "We must conclude p is below 0.05" is a claim ("must" counts only as "must be").
_ALPHA = r"0?\.(?:05|01|001|1|10)\b"
_LEVEL_PCT = r"(?:1|5|10)\s*(?:%|percent)"
_LEVEL = r"(?:" + _ALPHA + "|" + _LEVEL_PCT + ")"
_CRIT = r"(?:1\.96|2\.576|2\.58|1\.645|1\.64|2\.326|2\.33|3\.29)\b"
_CRIT_LEVEL = {"1.96": 0.05, "2.576": 0.01, "2.58": 0.01, "1.645": 0.10, "1.64": 0.10, "2.326": 0.02, "2.33": 0.02,
               "3.29": 0.001}
_NUM_P = r"(?P<v>\d*\.\d+|\d+(?:\.\d+)?)(?!\s*%|\d)"
_CMP_BELOW = r"below|under|beneath|less\s+than|lower\s+than|smaller\s+than|short\s+of"
_CMP_ABOVE = r"above|over|greater\s+than|higher\s+than|larger\s+than|more\s+than|exceeds?|exceeding|exceeded|beyond|past"
_P_WORD = re.compile(r"\bp[\s-]*values?\b|\bp\b(?=\s*(?:=|<|>|≤|≥|≈|:|\(|of\b|is\b|was\b|at\b|comes?\b|came\b|falls?\b|"
                     r"fell\b|sits?\b|stays?\b|remains?\b|\d|(?:" + _CMP_BELOW + "|" + _CMP_ABOVE + r")\b))", re.I)
_P_STATED = re.compile(r"\bp(?!0)(?:[\s-]*values?)?\s*(?:=|≈|:|\bis\b|\bwas\b|\bof\b)?\s*(?:about\s+|around\s+|roughly\s+|"
                       r"approximately\s+|~\s*)?" + _NUM_P, re.I)
_Z_STATED = re.compile(r"(?:\|z\||\bz)\s*(?:=|≈|:|\bis\b|\bwas\b|\bof\b)\s*(?:about\s+|around\s+|roughly\s+|~\s*)?"
                       r"(?P<v>[-−]?\d*\.\d+|[-−]?\d+(?:\.\d+)?)", re.I)
_SYM = r"(?P<sym><=|>=|<|>|≤|≥)"
_LEVEL_PHRASE = (r"(?:the\s+)?(?:conventional\s+|usual\s+|standard\s+|customary\s+)?(?:significance\s+)?"
                 r"(?:(?:level|threshold|cutoff|alpha|α)\s*(?:of\s+|=\s*)?)?")
_THR_WORD = re.compile(r"\b(?P<cmp>" + _CMP_BELOW + "|" + _CMP_ABOVE + r")\s+" + _LEVEL_PHRASE + "(?P<a>" + _LEVEL + ")",
                       re.I)
_THR_SYM = re.compile(_SYM + r"\s*(?P<a>" + _ALPHA + ")")
_THR_Z = re.compile(r"\|z\|\s*(?:=\s*[-−]?\d*\.?\d+\s*)?" + _SYM + r"\s*(?P<c>" + _CRIT + ")", re.I)
_SIG_PHRASE = re.compile(
    r"\bstatistically\s+(?P<neg1>in|non-?)?significant(?:ly)?\b"
    r"|\bsignificantly\s+(?:different|differs?|differed|higher|lower|above|below|better|worse|greater|smaller|more|"
    r"less|from|over|under)\b"
    r"|\b(?P<neg2>in|non-?)significant\b"
    r"|\b(?:reach|achiev|attain|show|demonstrat|establish|find|found|hit)\w*\s+(?:\w+\s+){0,2}?significance\b"
    r"|\breject(?:s|ed|ing)?\s+(?:the\s+|a\s+|an\s+)?(?:(?:\d+(?:\.\d+)?\s*%|0?\.\d+)(?:\s+(?:hit\s+rate|rate|null))?"
    r"|null|h0|h₀)(?!\w|\.\d)"
    r"|\brejection\s+of\s+(?:the\s+)?(?:\d+(?:\.\d+)?\s*%\s+)?(?:null|h0|h₀)\b"
    r"|\bsignificant\b(?=\s*(?:[.,;:)(]|$|\s+at\b|\s+(?:here|either|evidence|difference|result|effect|too|as\s+well)"
    r"\b))", re.I)
# the passive verdict (2026-12-11, Opus: "The null hypothesis is rejected." beside p = 0.683 and "cannot be rejected"
# beside p = 0.00005 both stood -- only the active "rejects the null" was read). Its negation is its own auxiliary's.
_SIG_PASSIVE = re.compile(
    r"(?:\b(?:nulls?(?:\s+hypothes[ie]s)?|hypothes[ie]s|h0|h\u2080|h_0)\b(?:\s+(?:of|that)\s+[^.;:]{0,30}?)?"
    r"|(?<![\w.])(?:\d+(?:\.\d+)?\s*%|0?\.\d+)(?:\s+(?:null|rate|hypothesis|value|line|price|figure))?)\s+"
    r"(?P<aux>(?:is|was|are|were|gets?|got|can|cannot|can't|could|couldn't|would|wouldn't|will|won't|should|"
    r"shouldn't|must|may|might|isn't|wasn't|aren't|weren't|has|have|had|hasn't|haven't|hadn't)(?:\s+not|n't)?"
    r"(?:\s+be|\s+been)?|be|been)\s+(?:\w+\s+){0,4}?(?:rejected|ruled\s+out|overturned|retained|accepted)\b", re.I)
_SIG_RETAIN = re.compile(r"\b(?:retain|accept)(?:s|ed|ing)?\s+(?:the\s+)?(?:\d+(?:\.\d+)?\s*%\s+)?(?:null|h0|h\u2080)\b",
                         re.I)
_SIG_SURVIVES = re.compile(r"\b(?:nulls?(?:\s+hypothes[ie]s)?|h0|h\u2080|h_0)(?:\s+(?:of|that)\s+[^.;:]{0,40}?)?\s+"
                           r"(?:(?P<neg>(?:does|did)\s+not\s+|(?:doesn|didn)'t\s+|cannot\s+|can't\s+|could\s*n[o']t\s+)?"
                           r"(?:still\s+)?(?:survives?|survived|stands?|holds?|remains?\s+(?:standing|plausible))"
                           r"|(?P<falls>falls|fell|collapses|collapsed))\b", re.I)
_BE_BEFORE = re.compile(r"\b(?:is|are|was|were|be|been|being|isn't|aren't|wasn't|weren't|not|nor|neither|called|"
                        r"deemed|considered|remains?|stays?|looks?|seems?|becomes?|became|proves?|proved|proven|"
                        r"turns?\s+out|turned\s+out|ends?\s+up|ended\s+up)\s+(?:\w+\s+){0,3}$", re.I)
_AT_LEVEL = re.compile(r"\bat\s+(?:the\s+)?(?:(?:α|alpha)\s*(?:=|of)?\s*)?(?P<a>" + _LEVEL + r")", re.I)
_NEG_WIN = re.compile(r"\bnot\b(?!\s+(?:only|just|merely)\b)|\bno\b(?!\s+(?:doubt|question)\b)|"
                      r"\bwithout\b(?!\s+(?:a\s+|any\s+)?doubt\b)|\b(?:never|cannot|nor|neither|hardly)\b|n't\b|"
                      r"\bfar\s+from\b|\bnowhere\s+near\b|\bfail(?:s|ed|ing)?\s+to\b|\bnot\b.{0,25}\bclose\b", re.I)
_RULE_WIN = re.compile(r"\b(?:if|would|could|might|whether|unless|when|whenever|suppose\w*|assum\w*|"
                       r"should\s+be\s+(?:below|under|less|lower|smaller|above|over|greater|higher|larger)|"
                       r"hypothetical\w*|conventionally|typically|usually|generally|convention|rule|criterion|"
                       r"(?:threshold|cutoff|level|bar)\s+(?:is|of)|needs?|needed|must\s+be|has\s+to|have\s+to|"
                       r"required?|requires|(?<!turns out )(?<!turned out )(?<!turn out )(?<!proves )(?<!proved )(?<!prove )to\s+be|"
                       r"to\s+reach|to\s+call)\b", re.I)
_CONT_VERB = (r"(?:is|was|are|were|remains?|stays?|sits?|comes?\s+in|came\s+in|falls?|fell|lies|being|exceeds?|"
              r"exceeding|exceeded)")
_CONTINUES = (r"(?!\s*(?:(?:and|so|thus|hence|it|this|that|which)\s+)*(?:" + _CONT_VERB + r"\s+)?"
              r"(?:(?!(?:the|a|an|its|their|his|her|our|your)\b)\w+\s+){0,2}(?:" + _CMP_BELOW + "|" + _CMP_ABOVE +
              r")\b)(?!\s*(?:\w+\s+){0,2}[<>≤≥])")
_CLAUSE = re.compile(r"(?:[;:]|,(?!\d{3}\b)|\s[—–]\s|\s--?\s|\b(?:but|while|whereas|though|although|so|because|"
                     r"since|and|yet|hence|thus|therefore|meaning|which)\b)" + _CONTINUES, re.I)
# a data field is a p-value by its NAME, never a bare "p" alone (Opus, 2026-12-10: the NFL Matchups record's calibration
# bins carry "p" -- each bin's mean predicted probability -- and 0.0375 kept "statistically significantly better than
# Kalshi" beside a record that says Kalshi is better); a bare "p" counts only beside a test statistic in the same record
_P_KEY = re.compile(r"^(?:p_?val(?:ue)?|pvalue|p_two(?:_sided)?|p_one(?:_sided)?|p_2s|p_two_tailed)$", re.I)
_STAT_KEY = re.compile(r"^(?:z|z_?stat|z_?score|t_?stat|t_?score|statistic|chi2|chi_?sq)$", re.I)


def _data_ps(lv):
    """[(p, labels)] of every p-value field the data showed: named as one, or a bare "p" beside a test statistic."""
    def parent(lf):
        return str(lf.get("path") or "").rsplit(".", 1)[0]
    # (a plausible statistic: finite and under 100 in size -- Opus: a bare "t" beside "p" was a timestamp)
    with_stat = {parent(lf) for lf in lv if _STAT_KEY.match(str(lf.get("key") or ""))
                 and isinstance(lf.get("value"), float) and abs(lf["value"]) < 100.0}
    out = []
    for lf in lv:
        key = str(lf.get("key") or "")
        if not isinstance(lf.get("value"), float) or not 0.0 <= lf["value"] <= 1.0:
            continue
        if _P_KEY.match(key) or (key.lower() == "p" and parent(lf) in with_stat):
            out.append((lf["value"], lf.get("labels") or set()))
    return out
NOTICE_THRESH = ("A sentence was removed because what it says about significance does not match Vigil's calculation "
                 "(or Vigil computed nothing that supports it).")


_P_LEAD = re.compile(r"\bp(?:[\s-]*values?)?\s*(?:=|≈|:|\bis\b|\bwas\b|\bof\b)?\s*(?:about\s+|around\s+|"
                     r"roughly\s+|approximately\s+|~\s*)?$", re.I)
_BARE_SYM = re.compile(r"(?<![\w.])(?P<v>\d*\.\d+)\s*" + _SYM + r"\s*(?P<a>" + _ALPHA + ")")
_BARE_WORD = re.compile(r"(?<![\w.])(?P<v>\d*\.\d+)\s+(?:is|was|remains|stays|sits)\s+(?P<mid>(?:\w+\s+){0,2}?)"
                        r"(?P<cmp>" + _CMP_BELOW + "|" + _CMP_ABOVE + r")\s+" + _LEVEL_PHRASE + "(?P<a>" + _LEVEL + ")",
                        re.I)


def _bare(sent):
    """Every bare number compared with a level that repeats a p the sentence states elsewhere: [(match, kind)]."""
    stated = {m.group("v").lstrip("0") for m in _P_STATED.finditer(sent)}
    out = []
    for rx, kind in ((_BARE_SYM, "sym"), (_BARE_WORD, "word")):
        for m in rx.finditer(sent):
            if m.group("v").lstrip("0") in stated and not _P_LEAD.search(sent[max(0, m.start() - 30):m.start()]):
                out.append((m, kind))
    return out


_LEVEL_NEXT = re.compile(r"(?:\s*,\s*(?:or\s+|and\s+|nor\s+)?|\s+(?:or|and|nor)\s+)(?:the\s+)?(" + _LEVEL + ")", re.I)


def _clauses(s):
    """[(start, end)] of each clause of a sentence."""
    cuts = [0] + [m.start() for m in _CLAUSE.finditer(s)] + [len(s)]
    return [(a, b) for a, b in zip(cuts, cuts[1:]) if b > a]


def _blank_group(s, a, b):
    return s[:a] + " " * (b - a) + s[b:]


def _mask_alpha(s):
    """Every significance level used as one, blanked (lengths kept: positions are read)."""
    spans = []
    for m in re.finditer(r"\b(?:alpha|α)\s*(?:=|of|at)?\s*" + _ALPHA, s, re.I):
        spans.append(m.span())
    for m in re.finditer(_ALPHA + r"(?=\s+(?:significance\s+)?(?:level|threshold|cutoff|alpha|significance)|\s+(?:nor|or|"
                         r"and)\s+(?:the\s+)?" + _ALPHA + r"\s+(?:significance\s+)?(?:levels?|thresholds?))", s, re.I):
        spans.append(m.span())
    for m in re.finditer(r"(?:\|z\|\s*(?:=\s*[-−]?\d*\.?\d+\s*)?[<>≤≥]=?|±|\+/-|\bcritical\s+(?:z\s+)?values?\s+(?:of\s+)?"
                         r"(?:±\s*)?)\s*(" + _CRIT + ")", s, re.I):
        spans.append(m.span(1))
    for m in re.finditer(r"\bsignifican\w*\s+(?:\w+\s+){0,3}?" + _AT_LEVEL.pattern, s, re.I):
        spans.append(m.span("a"))
        k_ = m.end("a")
        while True:
            m2 = _LEVEL_NEXT.match(s, k_)
            if not m2:
                break
            spans.append(m2.span(1))
            k_ = m2.end()
    for a, b in _clauses(s):
        c = s[a:b]
        pm = _P_WORD.search(c)
        if not pm:
            continue
        tail = c[pm.end():]
        off = a + pm.end()
        for m in _THR_WORD.finditer(tail):
            spans.append((off + m.start("a"), off + m.end("a")))
        for m in _THR_SYM.finditer(tail):
            spans.append((off + m.start("a"), off + m.end("a")))
        for m in re.finditer(r"(?:versus|vs\.?|against|compared\s+(?:to|with))\s+" + _LEVEL_PHRASE + "(?P<a>" + _ALPHA + ")",
                             tail, re.I):
            spans.append((off + m.start("a"), off + m.end("a")))
    for m, _k in _bare(s):
        spans.append(m.span("a"))
    for x, y in spans:
        s = _blank_group(s, x, y)
    return s


def _level(txt):
    t = txt.strip().lower()
    if "%" in t or "percent" in t:
        return float(re.match(r"\d+", t).group(0)) / 100.0
    return float(t)


def _negated(win):
    """Whether `win` -- the words a claim's negation can sit in (see each claim kind) -- negates it. A "No" answering
    the question never reaches one: "No:" / "No," / "No --" end a clause, and "No (p = 0.68 >= 0.05)" reads only inside
    its parenthesis."""
    return bool(_NEG_WIN.search(win))


def _near_win(before, words=4):
    """The last few words before a claim, inside its own parenthesis ("(|z| < 1.96)" is not negated by a "not" outside)."""
    tail = before.rsplit("(", 1)[-1]
    return " ".join(tail.split()[-words:]) + " "


def _signif_claims(sent):
    """Every significance claim of a sentence: [{op, level, clause, pos, tied}] -- `op` what the sentence says the
    p-value is against `level` ("<", "<=", ">", ">="), `tied` the p its clause ties to it (or None). A sentence opening
    with a condition, and a claim with a rule or conditional word before it in its clause, give none."""
    if _HYPO_START.search(sent):
        return []
    out = []
    flip = {"<": ">=", "<=": ">", ">": "<=", ">=": "<"}
    bare = _bare(sent)
    for a, b in _clauses(sent):
        c = sent[a:b]
        found = []
        for pm in _P_WORD.finditer(c):            # the p-value against a level, by a word or a symbol
            seg_end = len(c)
            nxt = _P_WORD.search(c, pm.end())
            if nxt:
                seg_end = nxt.start()
            seg = c[pm.end():seg_end]
            st = _P_STATED.match(c, pm.start())
            tied = float(st.group("v")) if st and 0.0 <= float(st.group("v")) <= 1.0 else None
            for m in _THR_SYM.finditer(seg):       # negated only just before the p ("does not reach p < 0.05")
                op = {"<": "<", "≤": "<=", "<=": "<=", ">": ">", "≥": ">=", ">=": ">="}[m.group("sym")]
                found.append((pm.end() + m.start(), op, _level(m.group("a")), tied, c[:pm.end() + m.start()],
                              _near_win(c[:pm.start()])))
            for m in _THR_WORD.finditer(seg):      # negated between the p and its comparison ("p is not below")
                below = re.fullmatch(_CMP_BELOW, m.group("cmp"), re.I) is not None
                found.append((pm.end() + m.start(), "<" if below else ">", _level(m.group("a")), tied,
                              c[:pm.end() + m.start()], c[pm.end():pm.end() + m.start()]))
        for m in _SIG_RETAIN.finditer(c):          # "we retain / accept the null": not significant
            found.append((m.start(), ">=", 0.05, None, c[:m.start()], _near_win(c[:m.start()])))
        for m in _THR_Z.finditer(c):               # |z| against a critical value: |z| < 1.96 is p > 0.05
            lvl = _CRIT_LEVEL.get(m.group("c"))
            op = {"<": ">", "≤": ">=", "<=": ">=", ">": "<", "≥": "<=", ">=": "<="}[m.group("sym")]
            zt = _Z_STATED.match(c, m.start())
            tied = math.erfc(abs(float(zt.group("v").replace("−", "-"))) / math.sqrt(2.0)) if zt else None
            found.append((m.start(), op, lvl, tied, c[:m.start()], _near_win(c[:m.start()])))
        for m in _SIG_PHRASE.finditer(c):          # significant / reaches significance / rejects the null
            word = m.group(0).lower()
            at = _AT_LEVEL.search(c, m.end(), min(len(c), m.end() + 60))
            if word.startswith("significant") and not word.startswith("significantly") and \
                    not _BE_BEFORE.search(c[:m.start()]) and not at:
                continue                               # "a significant edge": an adjective, not a verdict
            lvl = _level(at.group("a")) if at else 0.05
            neg = bool(m.group("neg1") or m.group("neg2"))
            found.append((m.start(), ">=" if neg else "<", lvl, None, c[:m.start()],
                          c[:m.start()].rsplit("(", 1)[-1][-45:]))
        for m, kind in bare:                     # "since 0.68 > 0.05": a p the sentence states, repeated
            if not a <= m.start() < b:
                continue
            pre = sent[a:m.start()]
            if kind == "sym":
                op = {"<": "<", "≤": "<=", "<=": "<=", ">": ">", "≥": ">=", ">=": ">="}[m.group("sym")]
                found.append((m.start() - a, op, _level(m.group("a")), float(m.group("v")), pre, _near_win(pre)))
            else:
                below = re.fullmatch(_CMP_BELOW, m.group("cmp"), re.I) is not None
                found.append((m.start() - a, "<" if below else ">", _level(m.group("a")), float(m.group("v")), pre,
                              m.group("mid")))
        for pos, op, lvl, tied, before, negwin in found:
            if lvl is None or _RULE_WIN.search(before):
                continue
            if _negated(negwin):
                op = flip[op]
            out.append({"op": op, "level": lvl, "clause": (a, b), "pos": a + pos, "tied": tied})
    # the passive and survival verdicts, over the whole sentence (Opus: "The null hypothesis is therefore not rejected"
    # and "firmly and clearly rejected" were cut in two by the clause splitter); each is credited to the clause its
    # subject opens in. The negation is anywhere between the subject and the verb ("is clearly not rejected").
    cls = _clauses(sent)
    for rx in (_SIG_PASSIVE, _SIG_SURVIVES):
        for m in rx.finditer(sent):
            a, b = next(((x, y) for x, y in cls if x <= m.start() < y), (0, len(sent)))
            if _RULE_WIN.search(sent[a:m.start()]):
                continue
            tail = sent[m.start("aux") if rx is _SIG_PASSIVE else m.start():m.end()].lower()
            neg = bool(re.search(r"\b(?:not|never|no\s+longer)\b|n't|cannot", tail))
            if re.search(r"\b(?:neither|no|none\s+of\s+the)\s+$", sent[a:m.start()], re.I):
                neg = not neg                  # "Neither null is rejected" (Opus)
            if rx is _SIG_PASSIVE:
                if not neg and re.search(r"\b(?:would|could|might|may|should)\b", tail):
                    continue                   # a supposition, not a verdict
                keep = re.search(r"(?:retained|accepted)\s*$", tail) is not None
                op = (">=" if neg else "<") if not keep else ("<" if neg else ">=")
            else:
                op = "<" if (neg or m.group("falls")) else ">="
            at = _AT_LEVEL.search(sent, m.end(), min(len(sent), m.end() + 60))
            out.append({"op": op, "level": _level(at.group("a")) if at else 0.05, "clause": (a, max(b, m.end())),
                        "pos": m.start(), "tied": None})
    return out


def _stated_ps(txt):
    return [float(m.group("v")) for m in _P_STATED.finditer(txt) if 0.0 <= float(m.group("v")) <= 1.0] + \
        [math.erfc(abs(float(m.group("v").replace("−", "-"))) / math.sqrt(2.0)) for m in _Z_STATED.finditer(txt)]


def _rates(txt):
    """The rates a text names, as fractions (60% -> 0.6, 0.6 -> 0.6)."""
    out = []
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(?:%|percent)|(?<![\w.])(0?\.\d+)(?![\d%])", txt):
        out.append(float(m.group(1)) / 100.0 if m.group(1) else float(m.group(2)))
    return out


_ABS_Z = re.compile(r"\|\s*z\s*\|\s*(?:=|≈|of|is|was)?\s*(?:about\s+|around\s+|roughly\s+)?$", re.I)
_ALL_WORDS = re.compile(r"\b(?:both|all|each|every|neither)\b", re.I)


# Null notation is no p-value (2026-12-11, Opus): "p0 = 0.6" read as a stated p of 0 and the p of "H0: p = 0.6" as a
# stated p of 0.6, so any significance claim beside them stood. Blanked (length kept) before claims and stated p's are
# read; the null it names is still read off the original sentence.
_NULL_NOTE = re.compile(r"\b[pP]\s*(?:_?0|\u2080)\s*(?:=|\u2248|:)\s*(?:\d+(?:\.\d+)?\s*%?|0?\.\d+)"
                        r"|(?P<h>\bH\s*(?:_?0|\u2080))\s*:?\s*(?:p|rate)?\s*(?:=|\u2248|:)\s*(?:\d+(?:\.\d+)?\s*%?|0?\.\d+)", re.I)


def _blank_null(m):
    """A null's notation blanked, keeping "H0" itself: "H0: p = 0.6 is rejected" is still a claim about H0."""
    h = m.group("h")
    return h + " " * (len(m.group(0)) - len(h)) if h else " " * len(m.group(0))


def _signif_ok(sent, question, calcs, data_ps, toks=(), same=None):
    """Whether every significance claim in `sent` is supported (see the section's head). `data_ps`: [(p, labels)] of
    the data's p-value fields; `toks`: the sentence's record names with their positions (_tok_pos); `same(a, b)`: two
    names of one record."""
    orig, sent = sent, _NULL_NOTE.sub(_blank_null, sent)
    claims = _signif_claims(sent)
    if not claims:
        return True
    sent_ps = _stated_ps(sent)
    q_nulls = _named_nulls(question)
    assumed_ok = bool(_ASSUMED_SAID.search(orig))
    same = same or (lambda x, y: x == y)

    def holds(p, op, lv):
        return {"<": p < lv, "<=": p <= lv, ">": p > lv, ">=": p >= lv}[op]
    for cl in claims:
        op, lv = cl["op"], cl["level"]
        a, b = cl["clause"]
        ct = [(t, q) for t, q in toks if a <= q < b]
        named = _named(ct, cl["pos"]) if ct else None
        # "The p-value is 0.102 for NFL receiving and below 0.001 for NBA points" (Opus): a continuation that names
        # ANOTHER record after its comparison is that record's claim -- the p stated for the first is not its own
        # Only that parallel shape: the first record bound to its own stated p, and "for <record>" directly after the
        # claim's level -- never a record named after "like", "unlike", "as", "than" (Opus: "below 0.001 like NBA
        # points" handed NFL's claim to the NBA's p)
        other = None
        pms = list(_P_WORD.finditer(sent, a, cl["pos"]))
        lvm = re.compile(_LEVEL, re.I).search(sent, cl["pos"], b)
        if pms and cl["tied"] is not None and lvm:
            between = [t for t, q in ct if pms[-1].start() < q < cl["pos"]]
            nxt = [(t, q) for t, q in ct if q >= lvm.end()]
            if between and nxt and re.fullmatch(r"\s+for\s+(?:the\s+)?", sent[lvm.end():nxt[0][1]], re.I) \
                    and not same(nxt[0][0], between[-1]):
                other = named = nxt[0][0]
        if cl["tied"] is not None and other is None:
            if not holds(cl["tied"], op, lv):
                return False
            continue
        own = _stated_ps(sent[a:b]) if other is None else []
        if own:
            if not any(holds(p, op, lv) for p in own):
                return False
            continue
        # (a calculation on the owner's typed numbers carries no record's labels: it may support the record the claim
        # names -- Opus: "180 of 400" typed in the question, the claim naming the NBA points record, was removed)
        # only a test against the null the claim names (its clause, else its sentence, else the owner's question)
        said = _named_nulls(orig[a:b], orig) or _p0_rates(orig[a:b], calcs) or _named_nulls(orig)
        bound = _bind_nulls(calcs, said or q_nulls, assumed_ok)
        # a null the sentence names and no test of it (Fable): neither claim stands unless an interval decides it
        untested = bool(said) and not data_ps and not any(
            isinstance((r.get("result") or {}).get("p_value"), (int, float)) for r in bound)
        tested = {round(_calc_p0(r)[0], 4) for r in bound if _calc_p0(r)[0] is not None
                  and isinstance((r.get("result") or {}).get("p_value"), (int, float))}
        every = not (said or q_nulls) and len(tested) > 1   # nulls disagree and none is named: true under each
        recs_all = [(float(r["result"]["p_value"]), set(r.get("labels") or [])) for r in bound
                    if isinstance((r.get("result") or {}).get("p_value"), (int, float))] + \
            [(float(p), set(lb or [])) for p, lb in data_ps]
        recs = [(p, lb) for p, lb in recs_all if named is None or not lb or any(same(named, x) for x in lb)]
        pool = [p for p, _lb in recs] + (sent_ps if named is None else [])
        if (every or _ALL_WORDS.search(sent[a:b])) and recs:
            if not all(holds(p, op, lv) for p, _lb in recs):
                return False                    # "both records are significant": every one must be
            continue
        if pool:
            if not any(holds(p, op, lv) for p in pool):
                return False
            continue
        # an interval at the matching level, against the rates the sentence or the question names
        verdict = None
        for r in calcs:
            res = r.get("result") or {}
            if r.get("op") != "proportion_ci" or not isinstance(res.get("lo"), (int, float)):
                continue
            conf = (r.get("inputs") or {}).get("level", {}).get("value", 0.95)
            if abs((1.0 - float(conf)) - lv) > 1e-9:
                continue
            own_figs = [res.get(k_) for k_ in ("lo", "hi", "p_hat")] + [float(conf), 1.0 - float(conf), lv]
            nulls = [x for x in (said or _rates(sent) + _rates(question))      # the null it names, when it names one
                     if not any(isinstance(f, (int, float)) and abs(x - f) < 0.0015 for f in own_figs)]
            inside = [res["lo"] <= x <= res["hi"] for x in nulls]
            if inside:
                verdict = (verdict or False) or (any(not i for i in inside) if op in ("<", "<=") else any(inside))
        if verdict is None:
            if op in ("<", "<=") or untested:
                return False                    # significance claimed (or a named null untested), nothing supports it
            continue                            # no significance claimed: nothing to check it against
        if not verdict:
            return False
    return True


NOTICES = NOTICES + (NOTICE_THRESH,)


def _mask_v2(s):
    """Dates, times, weeks, quarters, names and threshold phrases blanked, LENGTH KEPT (positions are read)."""
    return _mask_alpha(_EXEMPT.sub(_blank, _THRESH.sub(_blank, _IDENT.sub(_blank, s))))


def _minus(s):
    return _DASH_MINUS.sub("-", str(s or "").replace("−", "-"))


def numbers(text):
    """[(value, decimals, is_percent)] for every figure in a text, masked as grounding masks it."""
    out = []
    for m in _NUM_V2.finditer(_mask_v2(_minus(text))):
        c = _canon(m.group(0))
        if c:
            out.append(c)
    return out


def _norm_tok(t):
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]                                     # props / prop, buckets / bucket
    return _SYN.get(t, t)


def _tok(s):
    out = set()
    for t in re.findall(r"[a-z][a-z0-9]*", str(s).lower()):
        t = _norm_tok(t)
        if len(t) >= 3 and t not in _STOP:
            out.add(t)
    return out


_UNIT_BEFORE = re.compile(r"(?:\d[\d,.]*\s*%?|\bpercentage|\bpercent)\s*$", re.I)


def _tok_pos(s, vocab):
    """[(token, position)] of the sentence's words that name a record. A word right after a figure or "percentage" is
    its UNIT, not a record ("8 points below", "percentage points", "81 yards", "10 games" -- Fable: "points" was read as
    the nba_points record and a correct NFL sentence removed)."""
    out = []
    low = str(s).lower()
    for m in re.finditer(r"[a-z][a-z0-9]*", low):
        t = _norm_tok(m.group(0))
        if t in vocab and not _UNIT_BEFORE.search(low[max(0, m.start() - 24):m.start()]):
            out.append((t, m.start()))
    return out


def _named(toks, pos):
    """The record a figure at `pos` is attached to: the nearest name before it in the sentence, else after it."""
    before = [t for t, p in toks if p < pos]
    if before:
        return before[-1]
    after = [t for t, p in toks if p > pos]
    return after[0] if after else None


def _is_collection(d):
    """A dict of records keyed by name (models.{cfb, cfb_book, ...}, stats.{pts, reb, ...}): two or more record values
    sharing most of their fields, or two or more lists. Its keys name its records."""
    vals = [v for v in d.values() if isinstance(v, (dict, list))]
    if len(vals) < 2 or len(vals) < 0.6 * len(d):
        return False
    dicts = [set(v) for v in vals if isinstance(v, dict) and v]
    if len(dicts) >= 2 and len(set.intersection(*dicts)) >= 0.5 * max(len(k) for k in dicts):
        return True
    if len(dicts) >= 4:
        # one odd record must not hide the rest (Opus, on the real /api/sharp answer: the sealed ufc_reg bucket's five
        # fields made the shared set 3 of 7, so no bucket was named after its key and cfb_book's figures passed as the
        # NFL model's): the CORE is the fields three quarters of the records hold; a collection when it is 2+ fields,
        # three quarters of the records hold all of it, and it is at least half of a typical record. Not with 2-3 dict
        # values (one record's close / vs_market / by_series are its fields, not records)
        cnt = {}
        for k_ in dicts:
            for f in k_:
                cnt[f] = cnt.get(f, 0) + 1
        core = {f for f, c in cnt.items() if c >= 0.75 * len(dicts)}
        typical = sorted(len(k_) for k_ in dicts)[len(dicts) // 2]
        if len(core) >= 2 and sum(core <= k_ for k_ in dicts) >= 0.75 * len(dicts) and len(core) >= 0.5 * typical:
            return True
    if len(dicts) >= 2:
        return False
    return sum(isinstance(v, list) for v in vals) >= 2


def _ident_of(d):
    out = set()
    for k, v in d.items():
        if isinstance(v, str) and len(v) <= LONG_TEXT and _ID_KEY.search(str(k)):
            out |= _tok(v)
    return out


class _Stop(Exception):
    pass


def leaves(data, limit=None):
    """Every figure in a tool result as the model saw it: [{path, key, value, pct, pctkey, kind, long, labels}],
    walking the data in exactly the order json.dumps(data, separators=(",", ":"), default=str) writes it
    (ai_provider._compact), so a figure past the `limit`-character cut -- one the model never saw -- is left out.
    `labels`: the record's identity (its collection key, its name fields, and those of every record around it);
    `long`: a figure inside prose (a string over LONG_TEXT characters) -- shown, but not a figure of the data."""
    out, pos = [], [0]

    def scalar(obj, path, key, chain):
        txt = json.dumps(obj, default=str)
        pos[0] += len(txt)
        if limit is not None and pos[0] > limit:
            raise _Stop
        labels = set().union(*chain) if chain else set()
        pk = _pct_key_v2(key)
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            if obj == obj and obj not in (float("inf"), float("-inf")):
                out.append({"path": path, "key": key, "value": float(obj), "pct": pk, "pctkey": pk, "kind": "num",
                            "long": False, "labels": labels})
            return
        txt_s = obj if isinstance(obj, str) else str(obj)
        for v, _d, pct in numbers(txt_s):
            out.append({"path": path, "key": key, "value": v, "pct": pct or pk, "pctkey": pk, "kind": "str",
                        "long": len(txt_s) > LONG_TEXT, "labels": labels})

    def walk(obj, path, key, chain, depth):
        if limit is not None and pos[0] > limit:
            raise _Stop
        if depth > 40:                     # not descended, but its full length is counted (Fable: offsets drifted)
            pos[0] += len(json.dumps(obj, separators=(",", ":"), default=str))
            if limit is not None and pos[0] > limit:
                raise _Stop
            return None
        if isinstance(obj, dict):
            pos[0] += 1
            chain2 = chain + [_ident_of(obj)]
            coll = _is_collection(obj)
            for i, (k, v) in enumerate(obj.items()):
                pos[0] += (1 if i else 0) + len(json.dumps({k: 0}, separators=(",", ":"))) - 3
                walk(v, f"{path}.{k}", str(k), chain2 + [_tok(k)] if coll else chain2, depth + 1)
            pos[0] += 1
        elif isinstance(obj, (list, tuple)):
            pos[0] += 1
            for i, v in enumerate(obj):
                pos[0] += 1 if i else 0
                walk(v, f"{path}[{i}]", key, chain, depth + 1)
            pos[0] += 1
        else:
            scalar(obj, path, key, chain)
    try:
        walk(data, "", "", [], 0)
    except _Stop:
        pass
    # a typed figure the data's own prose writes with a percent sign IS a percent ("under the 57.7% break-even"
    # beside breakeven 57.7): the prose is never a source, but it says what unit a typed field is in
    said_pct = {round(lf["value"], 6) for lf in out if lf["kind"] == "str" and lf["pct"]}
    for lf in out:
        if lf["kind"] == "num" and not lf["pct"] and round(lf["value"], 6) in said_pct:
            lf["pct"] = lf["pctkey"] = True
    return out


def _leaf_sources(lv, texts, question):
    """The data's figures as Sources: the typed fields and short labels of `lv` (each as its field reads -- a field
    named like a percent is a percent, a fraction is also read as its percent), the texts (Vigil's own notes) and the
    owner's question."""
    src = Sources(list(texts), question)
    for lf in lv:
        if lf.get("long"):
            continue
        v = lf["value"]
        src.vals.append(v)
        if lf["kind"] == "num":
            if lf["pctkey"]:
                src.pct.append(v)
                if abs(v) <= 1.0:
                    src.pct.append(100.0 * v)
            elif abs(v) <= 1.0:
                src.pct.append(100.0 * v)
        elif lf["pct"]:
            src.pct.append(v)
        elif abs(v) <= 1.0:
            src.pct.append(100.0 * v)
    src._by = {}
    return src


def _calc_values(recs, part="result"):
    """A calculator record's figures as a source. "result": its results only -- a traced input is already a source as
    itself, and an assumed or hypothetical one must never become one by passing through a calculation; "abs": the
    results' magnitudes (a negative result quoted as a magnitude beside "below"); "hyp_in" / "assumed_in": the
    hypothetical and assumed inputs, which stand only where the sentence says so."""
    out = []
    for r in recs:
        if part in ("hyp_in", "assumed_in"):
            want = "hypothetical" if part == "hyp_in" else "assumed"
            out.append({k: p.get("value") for k, p in (r.get("inputs") or {}).items()
                        if p.get("kind") == want and isinstance(p.get("value"), (int, float))
                        and not isinstance(p.get("value"), bool)})
            continue
        res = {k: v for k, v in (r.get("result") or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        out.append([abs(v) for v in res.values()] if part == "abs" else res)
    return out


def _match_leaf(v, d, is_pct, x, x_pct):
    """(matches, exact): a sentence's figure against one data leaf, as Sources.has reads it -- the same value at the
    sentence's precision, or a fraction read as the percent the sentence writes; `exact` when nothing was rounded."""
    d = min(d, 4)
    if round(x, d) == round(v, d) and (not is_pct or x_pct or abs(x) > 1.0):
        return True, abs(x - v) < 1e-9
    if is_pct and abs(x) <= 1.0 and round(100 * x, d) == round(v, d):
        return True, abs(100 * x - v) < 1e-9
    return False, False


def _clause(sent, pos):
    """The clause holding position `pos`: the text between the separators (", ", "; ", ": ", dashes) around it."""
    cuts = [0] + [m.end() for m in re.finditer(r",\s|;\s|:\s|\s[–—-]\s|—", sent)] + [len(sent) + 1]
    for a, b in zip(cuts, cuts[1:]):
        if a <= pos < b:
            return sent[a:b]
    return sent


def _supposes(sent, pos):
    if _HYPO_START.search(sent) and not _EVEN_IF.match(sent.lstrip()):
        return True
    cl = _EVEN_IF.sub(" ", _clause(sent, pos))
    return bool(_HYPO.search(cl))


# a figure the sentence names as a statistic must BE that statistic (Opus: "p = 0.05" stood on a standard error of
# 0.049 at the precision written): "p = ..." / "p-value of ..." a p-value, "z = ..." / "z-score of ..." a z
_SYMBOL = (("p", re.compile(r"\bp(?:[\s-]*values?)?\s*(?:=|\u2248|~|is|of|was|at)?\s*$", re.I),
            re.compile(r"p_?val", re.I)),
           ("z", re.compile(r"\bz(?:[\s-]*scores?)?\s*(?:=|\u2248|~|is|of|was|at)?\s*$", re.I),
            re.compile(r"(?:^|_)z(?:$|_)|z_?score", re.I)))


def _symbol(masked, pos):
    """The statistic a figure is written as ("p", "z") from the words right before it, or None."""
    head = masked[max(0, pos - 14):pos]
    for name, rx, _key in _SYMBOL:
        if rx.search(head):
            return name
    return None


def _is_symbol(name, v, d, pct, calcs, lv):
    """Whether v (as written) is a `name` statistic Vigil holds: a calculation's result of that name, or a data field
    named so."""
    key_rx = next(k for n, _r, k in _SYMBOL if n == name)
    vals = [x for r in calcs for k, x in (r.get("result") or {}).items()
            if isinstance(x, (int, float)) and not isinstance(x, bool) and key_rx.search(k)]
    vals += [lf["value"] for lf in lv if key_rx.search(lf.get("key") or "")]
    dd = min(d, 4)
    return any(round(x, dd) == round(v, dd) or round(abs(x), dd) == round(abs(v), dd) for x in vals)


# the owner's figure as a COMPARISON, read from the words GOVERNING it in its own clause. Three review rounds shaped it:
# Opus (any comparison word within 40 characters kept "it hit 60%", "came to 60%", "right at your target"), Fable (a
# comparison word required BEFORE the figure removed "the interval includes 60%", "consistent with a 60% hit rate",
# "a 60% hit rate cannot be ruled out"), Opus again (a comparison by DEFAULT kept "Yes, roughly 60%.", "the bucket's
# 60% hit rate leads", "delivered 60%" -- the commonest ways a model echoes a number). So the record's VALUE is the
# default, as the data then must hold it; the figure is a comparison only when
#   - its clause before it denies it ("did not hit 60%"), or
#   - walking back up to six words, a comparison word or a word for the owner's asking ("you", "asked") comes before
#     any value verb ("short of your 60%", "consistent with a true rate of 60%"; "it hit 60%" is the value), or
#   - nothing before governs it and its clause after it denies it or holds a comparison or asking word within six
#     words ("A 60% hit rate cannot be ruled out", "a 60% rate is inside the interval", "the 60% you asked about")
_CMP_WORD = re.compile(r"^(?:than|against|versus|vs|your|short|below|above|under|over|beneath|beyond|exceed\w*|"
                       r"clear|clears|cleared|clearing|beat\w*|miss\w*|cutoff|threshold|target\w*|benchmark|hurdle|goal|null|compared|"
                       r"relative|differ\w*|different|break-?even|line|bar|mark|includ\w*|contain\w*|cover\w*|"
                       r"span\w*|within|inside|outside|near|close|consistent|compatible|reject\w*|rul\w*|"
                       r"plausible|excludes?|excluding|trail\w*|lag\w*|behind|shy|gap|distance|"
                       r"indistinguish\w*|distinguish\w*)$", re.I)

_VALUE_VERB = re.compile(r"^(?:is|was|were|are|be|been|being|hit|hits|came|comes|come|reach\w*|finish\w*|went|goes|"
                         r"sits?|sat|stands?|stood|reads?|scored?|scores|landed|lands?|posted|posts?|recorded|ran|runs?|"
                         r"rated|stays?|stayed|ended|ends?|got|gets|made|makes|has|had|have|shows?|showed|shown|"
                         r"returned|returns?|graded|logged|at|equal\w*|match\w*|averag\w*|total\w*|amount\w*|"
                         r"rose|rises?|risen|climb\w*|drop\w*|dipped|dips?|jump\w*|improv\w*|slipp?\w*|moved?|"
                         r"settled|fell|falls?|grew|grows?|sank|sinks?|held|holds?|hovered|hovers?|converted|cashed|"
                         r"it's|that's|he's|she's|what's|its|giv\w*|gave|puts?|project\w*|assign\w*|pric\w*|"
                         r"sees|saw|estimat\w*|forecast\w*|predict\w*|calls?|called|lists?|listed|offers?|offered|"
                         r"rates|cleared|converted|won|wins|lost|went|sat|landed)$", re.I)
_DENY = re.compile(r"\b(?:not|never|no\s+longer|n't|failed|fails|fell\s+short|falls\s+short|cannot|can't)\b", re.I)


_ASKED = re.compile(r"^(?:you|you're|asked|ask|question|wanted|mentioned|named)$", re.I)
# a supposition about his figure is no claim of the record's value. Before it: its clause OPENS with one ("If the true
# hit rate were 60%", "Assuming a 60% hit rate", "Under the null" -- Opus; "Even if you count pushes, it hit 60%" does
# not open with one, and a comma cuts "If you ask me," from the claim) or a modal stands before it ("would need to be
# 60%"). After it, with nothing before governing it: any supposition word ("a 60% true rate would produce ..." -- Fable)
_SUPPOSE_OPEN = re.compile(r"^\W*(?:if\b|assuming\b|assume\b|suppose\b|supposing\b|hypothetically\b|"
                           r"under\s+(?:a|the|an)\s+(?:null|true|hypothesi[sz]ed)\b|h0\b)", re.I)
_MODAL = re.compile(r"\b(?:would|could|might)\b", re.I)
_SUPPOSE = re.compile(r"\b(?:if|would|could|might|suppose|supposing|assum\w*|hypothetical\w*)\b", re.I)
_CLAUSE_END = re.compile(r"[,;:!?()\u2014]|\.(?!\d)")
_WORD = re.compile(r"[A-Za-z][\w'-]*")


# a value verb whose SUBJECT is a comparison noun states the mark, not the record: "Your target is 60%", "The null hit
# rate is 60%", "The benchmark you gave is 60%" (Opus: opening with the null is how a model sets up a z and p). Not
# "your": "Your NFL receiving record is 60%" is a value
_CMP_NOUN = re.compile(r"^(?:null|target\w*|benchmark|threshold|bar|break-?even|goal|hurdle|cutoff|h0|hypothes\w+)$",
                       re.I)


def _owner_compares(text, pos, end):
    """Whether the owner's figure at text[pos:end] is written as a comparison, not as a record's value. A modal counts
    only in the verb chain it governs ("would need to be 60%", "could be 60%") or reached before any value verb, never
    anywhere in the clause (Opus: "Any bettor would love that the record hit 60%" kept a false 60%)."""
    before = _CLAUSE_END.split(text[max(0, pos - 80):pos])[-1]
    before = re.sub(r"\bhit\s+rates?\b", "hitrate", before, flags=re.I)          # "hit rate" is a noun
    after = _CLAUSE_END.split(text[end:end + 80])[0]
    if _DENY.search(before) or _SUPPOSE_OPEN.search(before):
        return True
    words = _WORD.findall(before)
    tail = words[-6:]
    for i in range(len(tail) - 1, -1, -1):
        w = tail[i]
        if _CMP_WORD.match(w) or _ASKED.match(w):
            return True
        if _VALUE_VERB.match(w):
            j = len(words) - len(tail) + i              # the verb's place in the whole clause
            if any(_MODAL.search(x) for x in words[max(0, j - 3):j]):
                return True                             # "would need to be 60%", "could be 60%"
            if any(_CMP_NOUN.match(x) for x in words[max(0, j - 6):j]):
                return True                             # "Your target is 60%", "The null hit rate is 60%"
            return False
        if _MODAL.search(w):
            return True
    if _DENY.search(after) or _SUPPOSE.search(after):
        return True
    return any(_CMP_WORD.match(w) or _ASKED.match(w) for w in _WORD.findall(after)[:6])


def _near(rx, text, pos, width=40):
    return bool(rx.search(text[max(0, pos - width):pos + width]))


def ground_v2(text, shown, question="", calcs=(), struct=(), info=None):
    """(the answer with every unsupported sentence removed, [the removed sentences]) under the v2 rules above.
    `shown`: what the model was shown (used as the source only when `struct` is empty, as v1 reads it); `calcs`: the
    calculator's records (ai_calc); `struct`: [(tool, data, limit[, note])] -- the data behind each shown result, its
    cut, and Vigil's own note beside it. `info` (a dict) is filled with `used` (the calculator records quoted in what
    was kept) and `reasons`."""
    text = _minus(text)
    question = str(question or "")
    calcs = list(calcs or [])
    lv, notes = [], []
    statuses = {}
    tool_names = {str(ent[0]).split("#")[0].lower() for ent in struct or [] if ent and ent[0]}
    for ent in struct or []:
        if str(ent[0]).endswith("#refused"):
            # the HTTP status a refusal told the model: a source only written AS a status -- right after HTTP / status
            # / code / error / returned / answered / refused, or in brackets after the tool that refused -- never as
            # a count or a dollar figure (Fable and Opus: "404 predictions", "$404", "243 of 404")
            for x in re.findall(r"\bHTTP (\d{3})\b", str(ent[3] if len(ent) > 3 else "")):
                statuses.setdefault(int(x), set()).add(str(ent[0])[:-len("#refused")].lower())
            continue
        lv += [lf for lf in leaves(ent[1], ent[2]) if not lf["long"]]
        if len(ent) > 3 and ent[3]:
            notes.append(str(ent[3]))
    # every p-value field the data showed (a significance claim may stand on one, as on a calculated p)
    data_ps = _data_ps(lv)
    # the data's figures (the question's are read apart, just below: his figure is a source only as a comparison)
    base = _leaf_sources(lv, notes, "") if struct else Sources(shown, "")
    qsrc = Sources([], question)
    real = [r for r in calcs if r.get("kind") != "hypothetical"]
    hypo = [r for r in calcs if r.get("kind") == "hypothetical"]
    dsrc, dabs = Sources(_calc_values(real)), Sources(_calc_values(real, "abs"))
    hsrc = Sources(_calc_values(hypo) + _calc_values(calcs, "hyp_in"))
    habs = Sources(_calc_values(hypo, "abs"))
    asrc = Sources(_calc_values(calcs, "assumed_in"))
    why_words = set()
    for r in calcs:
        for w in (r.get("assumptions") or {}).values():
            why_words |= {t for t in _tok(w) if len(t) >= 4}
    sets = [frozenset(lf["labels"]) for lf in lv]
    recwords = set().union(*sets) if sets else set()     # every word that names a record of the data (status check)
    vocab = set()
    if len(set(sets)) > 1:                         # a name every record carries tells records apart from nothing
        allw = set().union(*sets)
        vocab = {w for w in allw if not all(w in s_ for s_ in sets)}
    # the owner's figures and the record his question attached each to (the name nearest before it, else after)
    qmask = _mask_v2(_minus(question))
    qtoks = _tok_pos(qmask, vocab)
    qfigs = []
    qcuts = [0] + [m.end() for m in re.finditer(r"[.?!;](?!\d)", qmask)] + [len(qmask) + 1]
    for m in _NUM_V2.finditer(qmask):
        c = _canon(m.group(0))
        if c:
            # the record named in the figure's OWN sentence of the question: "I need 60%" in a sentence of its own is
            # the owner's target for no record (Fable)
            lo = max(x for x in qcuts if x <= m.start())
            hi = min(x for x in qcuts if x > m.start())
            qfigs.append((c[0], c[1], c[2], _named([(t, p_) for t, p_ in qtoks if lo <= p_ < hi], m.start())))
    reasons, used = [], set()
    lines_out, removed = [], []

    q_nulls = _named_nulls(question)
    nulls = [float(p_.get("value")) for r in calcs for k, p_ in (r.get("inputs") or {}).items()
             if k == "p0" and p_.get("kind") == "question" and isinstance(p_.get("value"), (int, float))]

    def is_null(v_, d_, pct_):
        """Whether a figure is a null rate the owner's question supplied to a calculation (0.6 read as 60%)."""
        dd = min(d_, 4)
        return any(round(100.0 * x if pct_ else x, dd) == round(v_, dd) for x in nulls)

    def same_rec(a_, b_):
        """Two names of one record ("receiving" in the question, "NFL" in the answer): equal, or one record's labels
        hold both."""
        return a_ == b_ or any(a_ in s_ and b_ in s_ for s_ in sets)

    def calc_labels(v, d, pct, recs, mag):
        """The labels of every record whose RESULT holds v (as a magnitude when `mag`), and their ids."""
        out, ids = [], []
        for r in recs:
            res = Sources(_calc_values([r]))
            if res.has(v, d, pct) or (mag and Sources(_calc_values([r], "abs")).has(abs(v), d, False)):
                out.append(set(r.get("labels") or []))
                ids.append(r.get("id"))
        return out, ids

    last_mark = 0
    for line in text.strip().split("\n"):
        kept = []
        lm = _LINE_MARK.match(line)
        is_mark = bool(lm) and int(lm.group(1)) in (1, last_mark + 1)
        if is_mark:
            last_mark = int(lm.group(1))
        for si, sent in enumerate(_sentences_v2(line, is_mark)):
            masked = _mask_v2(sent)
            if si == 0 and is_mark:
                masked = _LEAD_MARK.sub(_blank, masked)      # "3." numbering a list item is no figure
            toks = _tok_pos(masked, vocab)
            why, sent_used = None, []
            for m in _NUM_V2.finditer(masked):
                c = _canon(m.group(0))
                if not c:
                    continue
                v, d, pct = c
                pos = m.start()
                unsigned = m.group(0)[:1] not in "+-"
                nt = _nearest_tool(sent, pos, tool_names, recwords) if statuses else None
                if (statuses and d == 0 and not pct and int(v) in statuses and "$" not in m.group(0)
                        and nt in statuses[int(v)]
                        and (_STATUS_BEFORE.search(sent[max(0, pos - 40):pos])
                             or re.search(re.escape(nt) + r"\s*\(\s*$", sent[max(0, pos - 60):pos], re.I))
                        and _STATUS_AFTER.match(sent[m.end():m.end() + 30])):
                    continue                        # "pick6_nfl_check returned 404": the status IT was told
                named = _named(toks, pos)
                nh = _NULL_NOTE_HEAD.search(sent[max(0, pos - 28):pos])
                if nh:
                    # a figure written as the null: the record's value under a value verb ("came in at the null of
                    # 60%", "equals the null of 60%"), or a null nobody gave ("The null is 52%") -- removed (Fable,
                    # Opus). A null written as the null is NOT itself a source: that rule (2026-12-11, first and second
                    # versions) let the record's value through in every form two reviews tried, and was withdrawn.
                    nb = sent[:max(0, pos - 28) + nh.start()]
                    nw = _WORD.findall(re.sub(r"\bhit\s+rates?\b", "hitrate", nb, flags=re.I))[-3:]
                    his = qsrc.has(v, d, pct) or (asrc.has(v, d, pct) and bool(_ASSUMED_SAID.search(sent)))
                    if any(_VALUE_VERB.match(w) or _NULL_VALUE_BEFORE.match(w) for w in nw) or not his:
                        why = "unsourced"
                        break
                sym = _symbol(masked, pos)
                if sym and not qsrc.has(v, d, pct) and not _is_symbol(
                        sym, v, d, pct, _bind_nulls(calcs, _named_nulls(_null_segment(sent, pos), sent)
                                                    or _p0_rates(_null_segment(sent, pos), calcs) or _named_nulls(sent)
                                                    or q_nulls, bool(_ASSUMED_SAID.search(sent))), lv):
                    why = "unsourced"               # written as a p or a z, and no p or z of Vigil's is that figure
                    break
                if qsrc.has(v, d, pct):
                    q_named = [qn for qv, qd, qp, qn in qfigs if qp == pct and round(qv, min(d, 4)) == round(v, min(d, 4))]
                    if named is None:
                        attached = [qn for qn in q_named if qn]
                        if attached:
                            named = attached[0]     # "Yes, it hit 60%": the record his question attached it to (Opus)
                        elif not is_null(v, d, pct):
                            continue                # the owner's figure for no record, in a sentence naming none
                        # else: the null rate his question asked to test (a calculation's p0 from his question),
                        # stated as the observed value -- "Yes: the rate is 60%" (Fable) -- the data must hold it
                    other = any(qn and not same_rec(qn, named) for qn in q_named) \
                        and not any(qn and same_rec(qn, named) for qn in q_named)
                    if not other and _owner_compares(masked, pos, m.end()):
                        continue                    # his figure, as a comparison
                    # stated as the record's own value, or his figure for ANOTHER record (his 52.5 line for Kelce
                    # offered as Chase's): it must then be the data's for this record, or a calculation's
                cands, ids, exact_global = [], [], False
                if base.has(v, d, pct):
                    for lf in lv:
                        ok, ex = _match_leaf(v, d, pct, lf["value"], lf["pct"])
                        if ok:
                            if not (lf["labels"] & vocab) and not ex:
                                continue            # a ROUNDED match to a figure no record owns lifts nothing (Opus:
                                                    # 58% matched the 57.7 break-even and Kelce's 58 passed as Chase's)
                            cands.append(lf["labels"])
                            exact_global = exact_global or (ex and not (lf["labels"] & vocab))
                    cl, _ids = calc_labels(v, d, pct, real, False)
                    cands += cl
                elif dsrc.has(v, d, pct):
                    cands, ids = calc_labels(v, d, pct, real, False)
                elif unsigned and not pct and dabs.has(abs(v), d, False):
                    if not (_ABS_Z.search(masked[max(0, pos - 24):pos])
                            or ((_near(_NEG_DIR, masked, pos) or _near(_UNSIGNED, masked, pos))
                                and not _near(_POS_DIR, masked, pos))):
                        why = "unsourced"           # a magnitude for a negative result says "below", never "above"
                        break
                    cands, ids = calc_labels(v, d, pct, real, True)
                elif hsrc.has(v, d, pct) or (unsigned and not pct and habs.has(abs(v), d, False)):
                    if not _supposes(sent, pos):
                        why = "hypothetical"
                        break
                    cands, ids = calc_labels(v, d, pct, hypo, unsigned)
                elif asrc.has(v, d, pct):
                    if not (_ASSUMED.search(sent) or (_tok(sent) & why_words)):
                        why = "hypothetical"        # an assumed figure, not said to be one
                        break
                    continue
                else:
                    why = "unsourced"
                    break
                # the association check: the figure must belong to the record the sentence names at it, or to no
                # one record (a figure only a global field holds exactly, or a calculation on the owner's numbers)
                if named and cands and not exact_global and not any(not (c_ & vocab) for c_ in cands) \
                        and not any(named in c_ for c_ in cands):
                    why = "association"
                    break
                sent_used += ids
            if not why and not _signif_ok(sent, question, real, data_ps, toks, same_rec):
                why = "threshold"                   # "p is below 0.05" beside a calculated p of 0.683
            if why:
                removed.append(sent)
                reasons.append(why)
            else:
                kept.append(sent)
                used.update(i for i in sent_used if i)
        if kept or not line.strip():
            lines_out.append(" ".join(kept))
    out = "\n".join(lines_out).strip()
    if removed and not out:
        out = NOTICE_NONE_KEPT
    notes_out = [n for r, n in (("unsourced", NOTICE_V2), ("hypothetical", NOTICE_HYPO),
                                ("association", NOTICE_ASSOC), ("threshold", NOTICE_THRESH)) if r in reasons]
    if notes_out:
        out = (out + "\n\n" if out else "") + " ".join(notes_out)
    if info is not None:
        info["used"] = [r.get("id") for r in calcs if r.get("id") in used]
        info["reasons"] = reasons
    return out, removed
