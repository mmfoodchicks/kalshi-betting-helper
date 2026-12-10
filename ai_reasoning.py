"""Vigil AI's reasoning controls (2026-12-08; the owner: "investigate configurable reasoning budgets, model-specific
thinking controls, context limits, output token limits, structured final-answer enforcement, and protection against
reasoning loops. Do not assume that simply increasing context and timeout is the solution. We need the model to
complete useful analytical work efficiently.").

What the runtime offers, and what it does not (docs.ollama.com, read 2026-12-08; research/reports/ai_reasoning_controls.md):
  - `think`: true / false or a model's NAMED level; a model's own values and default come from /api/show
    ({"thinking": {"values", "default"}}); numbers are not accepted; a model that cannot turn thinking off runs its
    lowest level on false. There is NO thinking-token budget.
  - `options.num_predict`: the most tokens generated (a backstop -- the Bonsai card: a small cap "ends generation
    mid-thought, before any answer").
  - the final response's timing fields, `prompt_eval_cached_count` among them (prompt tokens read from the cache).

So Vigil enforces what the runtime cannot. Each model turn is STREAMED and watched (Watch, below), and stopped:
  - at the model's thinking budget (`think_budget` tokens);
  - when it has announced its final answer `replan_max` times and is still deliberating. Measured on the owner's two
    Bonsai 2.5 27B runs of the arena question: run 2 announced it fourteen times ("Let's produce final", "Potential
    final", ...), the third at 26% of its thinking, with every figure and the outline already done; run 1's third came
    at 84%, before the 8,192-token context ran out with no answer;
  - on a degenerate loop: a sentence back 6+ times, or a 300-word window whose 8-word phrases had mostly been
    written before. No real run reaches it: at most 3 repeats of a sentence (6 stop it) and a PEAK of 17% / 29% / 29%
    of a window (Bonsai run 1 / run 2 / Ornith; 50% stops it), measured at every step of the replay -- the end-of-run
    shares are lower (Fable's review corrected the 4-17% first quoted), which is why the re-planning rule exists apart
    from the loop rule.
A stopped turn is followed by ONE forced final answer: the model's notes so far, an instruction to answer now, the
answer-only JSON shape, its `final_think` setting and a small thinking allowance. If that is stopped too, the answer
says so honestly -- never a silent wait, never another model.

A cut is never the end of the answer (the owner, relaying ChatGPT's review, 2026-12-08: "a hard token limit alone
could simply recreate Bonsai's first failure ... We need to test whether the model can transition into a final answer
before exhausting its reasoning allowance, not merely terminate generation"). Three things keep the two apart:
  - the forced final call has its OWN allowance: run 1's thinking and its answer shared one 8,192-token context, and the
    thinking took all of it;
  - a model setting whose prompt room, thinking budget and answer allowance do not fit its context is refused
    (`context_problem`, enforced by ai_resources.approved);
  - the model is told its budget at the start of every turn (`budget_note`), so it can finish on its own -- whether it
    does is MEASURED per model (ai_probe: the self-transition and forced-transition rates), never assumed.
"""
import re

# Defaults for a model whose vigil-pc.cfg entry does not set them (each one is a setting, ai_resources.approved).
THINK_BUDGET = 4096          # thinking tokens a turn before Vigil stops it
ANSWER_TOKENS = 2048         # the visible JSON step's tokens (an arena-length answer ran ~2,400 in Bonsai's run 2)
REPLAN_MAX = 3               # final-answer announcements before Vigil stops the deliberation (0 = off)
TOTAL_FACTOR = 2             # the question's whole thinking budget (v2), in steps' budgets, unless think_total is set
MIN_STEP_THINK = 256         # a step is not begun with less of the total left: the forced final answer comes instead
MIN_THINK = 1024             # never stopped for re-planning before this many thinking tokens
FINAL_THINK_BUDGET = 768     # what the forced final call may still think (a model that cannot turn thinking off)
NOTES_CHARS = 4000           # the tail of the stopped thinking handed to the forced final call
NUM_PREDICT_SLACK = 256      # num_predict = budget + answer + slack: Ollama's own backstop, past Vigil's
# Tokens of a model's context kept for the prompt: the system prompt with the tools (~2,000 characters), the budget note,
# the question and the page (up to ~2,100), the model's tool request, and ONE tool result at its largest
# (ai_provider.MAX_RESULT_CHARS 12,000 + RESULT_OVERHEAD 400) -- ~17,000 characters, ~6,800 tokens at 2.5 characters a
# token. It was 4,096 until Fable's review (2026-12-09): an approved 8,192-token context then left room for NO tool
# result, every tool was refused "the context is full" and the model answered from nothing. A guard runs a max-size
# result through answer() at the smallest setting this allows (RS5).
PROMPT_ROOM_MIN = 7168

# The loop rule (degenerate repetition, the failure greedy decoding is known for on reasoning models)
LOOP_SENTENCE_REPEATS = 6
LOOP_SENTENCE_MIN = 40       # characters, after normalising
LOOP_SHINGLE = 8             # words
LOOP_WINDOW = 300            # words
LOOP_SHARE = 0.5             # of a window's shingles already written before it
LOOP_EVERY = 50              # words between window checks

# Announcing the final answer, in the words reasoning models use (case-insensitive). Built on the two Bonsai runs, then
# checked on the arena's fifth model, HELD OUT: it matched nothing there ("Let me write the answer" is another model's
# phrasing), so the "let me / I'll ... present" family was added (fitted now on three runs of two models; no longer
# held out). Phrasing is model-specific: the token budget is the control that holds for every model, this is second.
REPLAN = re.compile(
    r"(?i)\b(?:let'?s|let\s+me|i\s+will|i'?ll|we|i|now|need(?:\s+to)?|time\s+to|ready\s+to|maybe)\s+"
    r"(?:need\s+(?:to\s+)?)?(?:now\s+)?"
    r"(?:write|produce|draft|craft|compose|plan|output|formulate|deliver|give|present)\s+(?:out\s+)?"
    r"(?:the\s+|a\s+|our\s+|my\s+)?(?:final|answer|response|comprehensive\s+answer)\b"
    r"|\bpotential\s+final\b|\bfinal\s+(?:answer\s+)?structure\b|\bneed\s+answer\s+structure\b")

SAMPLING_KEYS = {"temperature": (0.0, 2.0), "top_p": (0.0, 1.0), "top_k": (0, 1000), "min_p": (0.0, 1.0),
                 "presence_penalty": (-2.0, 2.0), "frequency_penalty": (-2.0, 2.0), "repeat_penalty": (0.5, 2.0),
                 "seed": (0, 2 ** 31 - 1)}
DEFAULT_OPTIONS = {"temperature": 0, "seed": 7}      # unchanged for a model that sets nothing (back-compatible)


def controls(spec=None):
    """The controls one model's turns run under, from its approved spec (ai_resources.approved fills and checks every
    key; a spec without them gets the defaults)."""
    s = spec or {}
    opts = dict(DEFAULT_OPTIONS)
    opts.update(s.get("options") or {})
    fopts = dict(opts)
    fopts.update(s.get("final_options") or {})
    tb = int(s.get("think_budget") or THINK_BUDGET)
    return {"think": s.get("think"), "think_budget": tb,
            # the whole question's thinking across every call (v2 answers only; ai_provider.answer): Gemma's two calls
            # on the first smoke run were 630 and 803 tokens -- each under its 1,024 a call, 1,433 together
            "think_total": int(s.get("think_total") or TOTAL_FACTOR * tb),
            "answer_tokens": int(s.get("answer_tokens") or ANSWER_TOKENS),
            "replan_max": int(REPLAN_MAX if s.get("replan_max") is None else s.get("replan_max")),
            "final_think": s.get("final_think", False), "options": opts, "final_options": fopts,
            "num_ctx": int(s.get("num_ctx") or 16384)}


def context_problem(num_ctx, think_budget, answer_tokens):
    """Why a model's thinking budget and answer allowance leave too little of its context for the prompt, or None."""
    room = int(num_ctx) - (int(think_budget) + int(answer_tokens) + NUM_PREDICT_SLACK)
    if room < PROMPT_ROOM_MIN:
        return (f"num_ctx {num_ctx} leaves {room} tokens for the prompt after a {think_budget}-token thinking budget and "
                f"a {answer_tokens}-token answer (at least {PROMPT_ROOM_MIN} needed): raise num_ctx or lower the budget")
    return None


def prompt_room(c):
    """Tokens of the model's context left for the prompt once this turn's generation is reserved."""
    return int(c["num_ctx"]) - num_predict(c)


def budget_note(c, rules="v1"):
    """The sentence every turn carries, so a model can finish on its own before Vigil has to stop it. v1 is the text
    every answer carried until 2026-12-09, byte for byte; v2 also names the question's whole budget."""
    if rules == "v2":
        return (f" Think briefly: about {c['think_budget']} tokens of reasoning a step and {c['think_total']} for the "
                "whole question. As soon as you know the answer, stop reasoning and give it; do not re-plan it.")
    return (f" Think briefly: you have about {c['think_budget']} tokens of reasoning for each step. As soon as you know "
            "the answer, stop reasoning and give it; do not restate or re-plan a finished answer.")


def final_budget(c):
    """What the forced final call may still think: FINAL_THINK_BUDGET, never more than the turn's own budget (a model
    set to think 512 tokens a turn is not handed 768 when it is told to stop)."""
    return min(FINAL_THINK_BUDGET, int(c["think_budget"]))


def num_predict(c, final=False):
    """Ollama's own backstop for one call: the thinking Vigil allows, the answer, and a little slack."""
    return (final_budget(c) if final else c["think_budget"]) + c["answer_tokens"] + NUM_PREDICT_SLACK


def _norm_sentence(s):
    return re.sub(r"[^a-z0-9%.=+-]+", " ", s.lower()).strip()


class Watch:
    """One streamed turn, watched chunk by chunk (one chunk is one token in Ollama's stream). feed() returns None to
    go on, or why the turn must stop: "budget", "replan", "loop" or "answer_cap". Reasoning is read here for its
    SHAPE only (counts, repeats, announcements) -- never parsed for content, never shown."""

    def __init__(self, think_budget, answer_tokens, replan_max=REPLAN_MAX, min_think=MIN_THINK):
        self.think_budget, self.answer_tokens = int(think_budget), int(answer_tokens)
        self.replan_max, self.min_think = int(replan_max), int(min_think)
        self.thinking_tokens = self.content_tokens = 0
        self.thinking = []           # the text, kept for the forced final's notes (its tail) and the shape checks
        self.content = []
        self.replans = 0
        self._tail = ""              # unscanned thinking for the announcement regex (a match can span chunks)
        self._words, self._first, self._shingles = [], {}, []
        self._partial = ""
        self._sentences = {}
        self._next_check = LOOP_WINDOW
        self._lead = ""              # leading content held until it shows whether reasoning arrives inline
        self._inline = None          # True while the content is inside a leading <think> block
        self._close = ""             # inside it: a possible start of </think> held for the next chunk
        self._done = 0               # in _tail: matches ending at or before this were decided on an earlier chunk
        self.why = None

    # ---- the text ---------------------------------------------------------------------------------------------------
    def feed(self, thinking="", content=""):
        if self.why:
            return self.why
        if content:
            thinking, content = self._route(thinking, content)
            if content:
                self.content.append(content)
                self.content_tokens += 1
        if thinking:
            self.thinking.append(thinking)
            self.thinking_tokens += 1
            self._scan(thinking)
        self.why = self._verdict()
        return self.why

    def _route(self, thinking, content):
        """A model whose reasoning arrives inline (content opening with <think>, possibly split across chunks): that
        block is reasoning, counted and watched as such; what follows </think> is the answer."""
        if self._inline is None:
            lead = (self._lead + content).lstrip()
            if not lead or (len(lead) < 7 and "<think>".startswith(lead)):
                self._lead += content                 # still undecided
                return thinking, ""
            content, self._lead = self._lead + content, ""
            self._inline = lead.startswith("<think>")
        if self._inline:
            # the closing tag can arrive split across chunks ("</th" | "ink>"): what could be its start is held back
            # until the next chunk shows (the Opus review, 2026-12-09: a split tag left every later token, the answer
            # included, counted as thinking)
            content, self._close = self._close + content, ""
            if "</think>" in content:
                head, content = content.split("</think>", 1)
                self._inline = False
                return thinking + head, content
            for k in range(min(len(content), 7), 0, -1):
                if "</think>".startswith(content[-k:]):
                    content, self._close = content[:-k], content[-k:]
                    break
            return thinking + content, ""
        return thinking, content

    def text(self):
        """The answer's text (any undecided lead included: a stream that ended inside it)."""
        return "".join(self.content) + (self._lead if self._inline is None else "")

    def _scan(self, text):
        # announcements: scan the unscanned tail plus a little overlap, so a phrase split across chunks is found once
        buf = self._tail + text
        last, held = 0, None
        for m in REPLAN.finditer(buf):
            if m.end() <= self._done:
                continue                          # decided on an earlier chunk (counted, or not a match then)
            if m.end() == len(buf):
                held = m.start()                  # its last word may go on ("final" | "ized"): the next chunk decides
                break
            self.replans += 1
            last = m.end()
        cut = max(last, len(buf) - 60)
        if held is not None:
            cut = min(cut, held)                  # keep the held match whole for the next chunk
        self._tail = buf[cut:]
        self._done = max(0, len(buf) - 1 - cut)   # every match ending before the buffer's last character is settled
        # sentences (exact repeats, normalised)
        self._partial += text
        parts = re.split(r"(?<=[.!?])\s+|\n", self._partial)
        self._partial = parts.pop() if parts else ""
        for s in parts:
            n = _norm_sentence(s)
            if len(n) >= LOOP_SENTENCE_MIN:
                self._sentences[n] = self._sentences.get(n, 0) + 1
        # 8-word phrases, each with where it was first written
        for w in re.findall(r"\S+", text.lower()):
            self._words.append(w)
            if len(self._words) >= LOOP_SHINGLE:
                sh = " ".join(self._words[-LOOP_SHINGLE:])
                self._shingles.append(self._first.setdefault(sh, len(self._shingles)))
            if len(self._words) > LOOP_SHINGLE:
                del self._words[0]

    def loop_share(self):
        """The share of the last LOOP_WINDOW phrases that had been written before the window began."""
        n = len(self._shingles)
        if n < LOOP_WINDOW:
            return 0.0
        start = n - LOOP_WINDOW
        return sum(1 for j in range(start, n) if self._shingles[j] < start) / LOOP_WINDOW

    def _verdict(self):
        if self.content_tokens > self.answer_tokens:
            return "answer_cap"
        if self.thinking_tokens > self.think_budget:
            return "budget"
        if self.replan_max and self.replans >= self.replan_max and self.thinking_tokens >= self.min_think \
                and not self.content_tokens:
            return "replan"
        if self._sentences and max(self._sentences.values()) >= LOOP_SENTENCE_REPEATS:
            return "loop"
        if len(self._shingles) >= self._next_check:
            self._next_check = len(self._shingles) + LOOP_EVERY
            if self.loop_share() >= LOOP_SHARE:
                return "loop"
        return None

    def notes(self, limit=NOTES_CHARS):
        """The tail of the stopped thinking, for the forced final call (the model's own working; never shown)."""
        t = "".join(self.thinking)
        return t[-limit:] if len(t) > limit else t

    def summary(self):
        return {"thinking_tokens": self.thinking_tokens, "content_tokens": self.content_tokens,
                "replans": self.replans, "loop_share": round(self.loop_share(), 3),
                "max_sentence_repeats": max(self._sentences.values()) if self._sentences else 0, "cut": self.why}


WHY_TEXT = {"budget": "its thinking reached the budget", "replan": "it had settled on its answer and kept deliberating",
            "loop": "its reasoning was repeating itself", "answer_cap": "its answer passed the length limit",
            "length": "it reached the output limit",
            "total": "its reasoning for this question reached the question's whole budget",
            "refused": "its last three requests were refused, so no further tool or calculation can run"}


def final_messages(msgs, why, notes):
    """The forced final call's messages: the conversation so far, the model's own notes (cut to NOTES_CHARS), and an
    instruction to answer now in the answer-only shape, from the evidence above, with no tool."""
    # ChatGPT's review (2026-12-08): the answer call keeps the original evidence (the conversation, every tool result);
    # the notes are UNVERIFIED model output -- labelled so, never in `shown`, so grounding removes any figure in them the
    # evidence does not hold; one forced call only (run_turn), validated like any answer.
    out = list(msgs)
    if notes:
        out.append({"role": "assistant", "content": "[my working notes so far: unverified, not shown to the owner]\n"
                                                    + notes})
    out.append({"role": "user", "content": (
        "Stop deliberating: " + WHY_TEXT.get(why, why) + ". Write the final answer now as a JSON object "
        "{\"action\": \"answer\", \"text\": ...}. State only what the evidence above supports: your notes are "
        "unverified working, and a figure in them that the evidence does not show must not appear. No tool, no further "
        "analysis.")})
    return out

