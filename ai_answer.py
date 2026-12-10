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
    r"|(?<=[A-Za-z_][A-Za-z_])\d+(?![\d%]|\.\d|" + _PCT_WORD + r")", re.I)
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
NOTICES = (NOTICE, NOTICE_V2, NOTICE_HYPO, NOTICE_ASSOC)


def _blank(m):
    return " " * len(m.group(0))


def _mask_v2(s):
    """Dates, times, weeks, quarters, names and threshold phrases blanked, LENGTH KEPT (positions are read)."""
    return _EXEMPT.sub(_blank, _THRESH.sub(_blank, _IDENT.sub(_blank, s)))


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
                       r"plausible|excludes?|excluding|trail\w*|lag\w*|behind|shy|gap|distance)$", re.I)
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
            if any(_CMP_NOUN.match(x) for x in words[max(0, j - 4):j]):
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
    for ent in struct or []:
        lv += [lf for lf in leaves(ent[1], ent[2]) if not lf["long"]]
        if len(ent) > 3 and ent[3]:
            notes.append(str(ent[3]))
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

    for line in text.strip().split("\n"):
        kept = []
        for sent in _sentences(line):
            masked = _mask_v2(sent)
            toks = _tok_pos(masked, vocab)
            why, sent_used = None, []
            for m in _NUM_V2.finditer(masked):
                c = _canon(m.group(0))
                if not c:
                    continue
                v, d, pct = c
                pos = m.start()
                unsigned = m.group(0)[:1] not in "+-"
                named = _named(toks, pos)
                sym = _symbol(masked, pos)
                if sym and not qsrc.has(v, d, pct) and not _is_symbol(sym, v, d, pct, calcs, lv):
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
                    if not ((_near(_NEG_DIR, masked, pos) or _near(_UNSIGNED, masked, pos))
                            and not _near(_POS_DIR, masked, pos)):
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
            if why:
                removed.append(sent)
                reasons.append(why)
            else:
                kept.append(sent)
                used.update(i for i in sent_used if i)
        if kept or not line.strip():
            lines_out.append(" ".join(kept))
    out = "\n".join(lines_out).strip()
    notes_out = [n for r, n in (("unsourced", NOTICE_V2), ("hypothetical", NOTICE_HYPO),
                                ("association", NOTICE_ASSOC)) if r in reasons]
    if notes_out:
        out = (out + "\n\n" if out else "") + " ".join(notes_out)
    if info is not None:
        info["used"] = [r.get("id") for r in calcs if r.get("id") in used]
        info["reasons"] = reasons
    return out, removed
