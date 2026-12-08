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
import re

# A percent is "%" or the word ("58 percent", "per cent", "pct"): an Opus review measured "It reads N percent." accepted
# for 47 of 101 integers when only "%" counted (2026-12-08) -- the word must meet the same percent-only rule.
_PCT_WORD = r"\s*(?:percent|per\s*cent|pct)\b"
_NUM = re.compile(r"(?<![\d.,])[-+]?\$?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:%|" + _PCT_WORD + ")?",
                  re.I)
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
