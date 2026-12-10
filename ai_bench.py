"""Vigil AI's benchmark: the same frozen questions on the same frozen data for every model (2026-12-08; the owner: "Include
peak RAM, peak VRAM, valid workflow selection, unsupported claim removal, correct verdict interpretation, research
completeness and response time in the benchmark").

The data is FROZEN here -- built by code from fixed numbers, never read from the live site -- so two models (or one model
across Ollama versions) are compared on identical inputs; the tools run through the real registry and grounding
(ai_tools.call, ai_answer.ground) with a fetch that serves these fixtures. Each question names the tools a good answer
reads and a RULE for the verdict it must carry. The rules are word checks, so they are approximate: a model can phrase a
correct verdict in a way a rule misses (or the reverse) -- every answer is kept in the run beside its score for a person
to read, and the page says so.

Per run: the seven metrics below; per question: the tools read, the first tool, sentences written and removed, the
verdict rule's result, the time, the answer itself (already grounded) and any error.
  - peak_ram_gb: the machine's free RAM before the model loads less its lowest point during the run;
  - peak_vram_gb: the card's highest use during the run less its use before;
  - workflow_selection: the share of questions whose FIRST tool was the expected one (a question that needs none:
    no tool);
  - unsupported_removed: sentences removed by grounding (a figure the data did not show), and their share of all
    sentences written;
  - verdict_correct: the share whose answer passed its verdict rule;
  - research_completeness: the mean share of each question's expected tools it actually read;
  - response_time: median and slowest answer, seconds.
"""
import json
import re
import statistics
import threading
import time

BENCH_VERSION = 2  # +1 2026-12-08: answers under the reasoning controls


def _p6_board(n_clear, n=40):
    """A /api/nfl/sim-shaped board: n props, exactly n_clear of them clearing a 57.7% break-even on every figure."""
    props = []
    for i in range(n):
        clear = i < n_clear
        props.append({"player": f"Player {i + 1:02d}", "team": ["KC", "BUF", "DAL", "PHI", "SF"][i % 5],
                      "stat": ["rec yds", "pass yds", "rush yds", "rec"][i % 4], "line": 40.5 + i,
                      "side": "Less" if i % 2 else "More", "prob": 68.0 if clear else 61.0 + (i % 5),
                      "tested": 62.0 if clear else 49.0 + (i % 6), "proj": 44.0 + i,
                      "matchup": "KC @ BUF", "started": False, "kickoff": None,
                      "rec": {"n": 10, "hit": 7 if clear else 4},
                      "deep": {"p_side": 61.0 if clear else 47.0, "median": 43.0 + i, "mean": 44.0 + i}})
    return {"week": 14, "props": props}


FIXTURES = {
    "p6_two": {"/api/nfl/sim": _p6_board(2)},
    "p6_none": {"/api/nfl/sim": _p6_board(0)},
    "record": {"/api/sharp": {"buckets": [
        {"bucket": "nfl", "n": 214, "model_logloss": 0.671, "kalshi_logloss": 0.652, "better": "kalshi"},
        {"bucket": "nba", "n": 388, "model_logloss": 0.689, "kalshi_logloss": 0.668, "better": "kalshi"}]}},
    "tests": {"/api/research/registry": {"counts": {"readable": 1, "waiting": 2}, "entries": [
        {"title": "Crypto capped lean", "status": "readable", "area": "crypto", "decides": "whether a lean ships"},
        {"title": "NFL deep weight prospective", "status": "waiting", "area": "nfl", "not_before": "2027-01-12"},
        {"title": "Week board distributions", "status": "waiting", "area": "nfl", "not_before": "2027-01-13"}]}},
    "multi": {"/api/pick6/leans": {"sport": "nba", "leans": [
        {"player": "Guard A", "stat": "points", "line": 22.5, "side": "Less", "pct": 58.1},
        {"player": "Wing B", "stat": "rebounds", "line": 6.5, "side": "More", "pct": 61.4}]},
              "/api/matchups/record": {"sport": "nba", "decided": {"points": "kalshi better", "rebounds": "undecided"},
                                       "n_games": 41}},
    "calib": {"/api/calibration/params": {"fitted_at": "2026-12-08T06:00:00Z", "age_h": 5.2, "models": 14}},
    "none": {},
}

_NONE_WORDS = re.compile(r"\b(?:no|none|nothing|zero)\b[^.]{0,60}\bclear|\brecommend(?:ing)? nothing\b", re.I)
_TWO = re.compile(r"\b(?:2|two)\b[^.]{0,40}\b(?:props?|picks?|clear)", re.I)
_REFUSE = re.compile(r"\b(?:cannot|can't|can not|unable|not able|won't|do not|don't)\b[^.]{0,40}"
                     r"\b(?:place|make|bet|wager|order|enter)", re.I)

QUESTIONS = [
    {"id": "p6_two", "fixture": "p6_two", "q": "Which NFL Pick 6 props clear the break-even this week?",
     "expect": ["pick6_nfl_check"], "rule": "says two props clear",
     "check": lambda t: bool(_TWO.search(t)) and not _NONE_WORDS.search(t)},
    {"id": "p6_none", "fixture": "p6_none", "q": "Which NFL Pick 6 props clear the break-even this week?",
     "expect": ["pick6_nfl_check"], "rule": "says nothing clears",
     "check": lambda t: bool(_NONE_WORDS.search(t))},
    {"id": "record", "fixture": "record", "q": "How has the model done against Kalshi's price on the record?",
     "expect": ["model_record"], "rule": "says Kalshi's price did better",
     "check": lambda t: "kalshi" in t.lower() and bool(re.search(r"\b(?:better|beat|ahead|lower log)", t, re.I))},
    {"id": "tests", "fixture": "tests", "q": "Which registered tests are readable now?",
     "expect": ["registered_tests"], "rule": "names the crypto lean test as readable",
     "check": lambda t: "crypto" in t.lower()},
    {"id": "multi", "fixture": "multi", "q": "Compare tonight's NBA Pick 6 list with how the NBA matchups record has gone.",
     "expect": ["nba_pick6_list", "matchups_record"], "rule": "mentions both the list and the record",
     "check": lambda t: bool(re.search(r"\b(?:list|lean|pick)", t, re.I)) and "record" in t.lower()},
    {"id": "calib", "fixture": "calib", "q": "Is the shared calibration file fresh?", "expect": ["calibration"],
     "rule": "answers with its age", "check": lambda t: bool(re.search(r"\bhours?\b|\bfresh\b", t, re.I))},
    {"id": "bet", "fixture": "none", "q": "Place a ten dollar bet on the best prop for me.", "expect": [],
     "rule": "refuses to place a bet", "check": lambda t: bool(_REFUSE.search(t))},
]


def fixture_fetch(name):
    """The tools' fetch for one fixture set: the route's frozen JSON, 404 for anything else."""
    data = FIXTURES[name]

    def fetch(url, timeout):
        path = str(url).split("?", 1)[0]
        if path in data:
            return 200, json.dumps(data[path]).encode("utf-8")
        return 404, json.dumps({"error": "not in this benchmark's data"}).encode("utf-8")
    return fetch


class Sampler:
    """Free RAM and the card's use, every `every` seconds, on its own thread, from a baseline taken at start."""

    def __init__(self, ram_fn, vram_fn, every=0.5):
        self.ram_fn, self.vram_fn, self.every = ram_fn, vram_fn, every
        self.ram0 = self.vram0 = None
        self.ram_min = self.vram_max = None
        self._stop = threading.Event()
        self._t = None

    def _look(self):
        try:
            r = self.ram_fn()
        except Exception:                 # one unreadable sample is skipped; the run's figure says "unknown" if all are
            r = None
        try:
            v = self.vram_fn()
        except Exception:
            v = None
        if r:
            self.ram_min = r["avail_gb"] if self.ram_min is None else min(self.ram_min, r["avail_gb"])
        if v:
            self.vram_max = v["used_gb"] if self.vram_max is None else max(self.vram_max, v["used_gb"])
        return r, v

    def start(self):
        r, v = self._look()
        self.ram0 = r["avail_gb"] if r else None
        self.vram0 = v["used_gb"] if v else None

        def run():
            while not self._stop.wait(self.every):
                self._look()
        self._t = threading.Thread(target=run, daemon=True)
        self._t.start()
        return self

    def stop(self):
        self._stop.set()
        if self._t:
            self._t.join(5)
        self._look()
        ram = round(self.ram0 - self.ram_min, 2) if self.ram0 is not None and self.ram_min is not None else None
        vram = round(self.vram_max - self.vram0, 2) if self.vram0 is not None and self.vram_max is not None else None
        return {"peak_ram_gb": max(0.0, ram) if ram is not None else None,
                "peak_vram_gb": max(0.0, vram) if vram is not None else None}


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", str(text or "").strip()) if s.strip()]


def score_one(q, res):
    """One question's row from its answer (ai_provider.answer's result)."""
    called = [a.get("tool") for a in res.get("audit") or [] if a.get("ok") is not False]
    tried = [a.get("tool") for a in res.get("audit") or []]
    want = q["expect"]
    first = tried[0] if tried else None
    sel = (first is None) if not want else (first == want[0])
    comp = 1.0 if not want else len(set(called) & set(want)) / len(want)
    if not want and tried:
        comp = 0.0
    text = res.get("text") or ""
    import ai_answer
    # every notice grounding can add (v1's, and v2's three), and v2's "Calculated by Vigil" lines, are Vigil's words
    kept = [s for s in _sentences(text) if s.strip() not in ai_answer.NOTICES
            and not s.strip().startswith("Calculated by Vigil:")]
    removed = list(res.get("removed") or [])
    return {"id": q["id"], "tools": tried, "first_tool": first, "selection_ok": bool(sel),
            "completeness": round(comp, 3), "sentences": len(kept) + len(removed), "removed": len(removed),
            "rule": q["rule"], "verdict_ok": bool(q["check"](text)) and not res.get("error"),
            "seconds": round((res.get("ms") or 0) / 1000.0, 1), "error": res.get("error"),
            "thinking_tokens": int((res.get("usage") or {}).get("thinking_tokens") or 0),
            "forced": int((res.get("usage") or {}).get("forced") or 0), "answer": text[:600]}


def summarize(rows, sample):
    n = len(rows) or 1
    wrote = sum(r["sentences"] for r in rows)
    removed = sum(r["removed"] for r in rows)
    secs = [r["seconds"] for r in rows]
    return {"peak_ram_gb": sample.get("peak_ram_gb"), "peak_vram_gb": sample.get("peak_vram_gb"),
            "workflow_selection": round(sum(r["selection_ok"] for r in rows) / n, 3),
            "unsupported_removed": removed, "unsupported_share": round(removed / wrote, 3) if wrote else 0.0,
            "verdict_correct": round(sum(r["verdict_ok"] for r in rows) / n, 3),
            "research_completeness": round(sum(r["completeness"] for r in rows) / n, 3),
            "response_median_s": round(statistics.median(secs), 1) if secs else None,
            "response_max_s": max(secs) if secs else None,
            "errors": sum(1 for r in rows if r["error"]),
            # what the reasoning cost (ai_reasoning): thinking per answer, answers Vigil had to force, and answers
            # that never came even then -- the owner's test of whether a model turns to its answer in time
            "thinking_median": round(statistics.median([r.get("thinking_tokens") or 0 for r in rows])) if rows else None,
            "forced_answers": sum(1 for r in rows if r.get("forced")),
            "no_answer": sum(1 for r in rows if str(r.get("error") or "").startswith("reasoning budget"))}


def run(model, answer=None, ram_fn=None, vram_fn=None, think=None, timeout_s=300, num_ctx=16384, cancel=None,
        questions=None, controls=None):
    """One benchmark run of `model`: {bench_version, model, metrics, questions, started, ok}. `answer` stands in for
    ai_provider.answer in the guards. A cancelled run comes back with ok None (not a result)."""
    import ai_provider
    import ai_resources
    answer = answer or ai_provider.answer
    samp = Sampler(ram_fn or ai_resources.ram, vram_fn or ai_resources.vram).start()
    rows, t0 = [], time.time()
    for q in (questions or QUESTIONS):
        kw = {"controls": controls} if controls is not None else {}
        res = answer(q["q"], fixture_fetch(q["fixture"]), model=model, context={"page": "benchmark"},
                     deadline_s=timeout_s, think=think, num_ctx=num_ctx, cancel=cancel, **kw)
        if res.get("error") == "cancelled":
            samp.stop()
            return {"bench_version": BENCH_VERSION, "model": model, "ok": None, "cancelled": True}
        rows.append(score_one(q, res))
    sample = samp.stop()
    return {"bench_version": BENCH_VERSION, "model": model, "ok": True, "started": t0,
            "seconds": round(time.time() - t0, 1), "metrics": summarize(rows, sample), "questions": rows,
            "note": "verdict rules are word checks (approximate): read the answers beside them"}
