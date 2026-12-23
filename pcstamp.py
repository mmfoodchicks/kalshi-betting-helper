"""The local date and time at the start of every line the PC's console shows (2026-11-28; the owner: "date and time
on my pc's terminal so I know what time the last task started and also so I'll know if it ever freezes").

pc_loop and every pc_worker it starts (the cycle, --boards, --eval, --book) call install() as they start; the
stamp is the PC's own clock (the owner's local time). Only the console: a child whose output a parent reads
(gpu_bench, the profile probe's builds) never calls it, and the probe's progress parser searches inside a line
anyway. Nothing the worker uploads or logs to the server changes.
"""
import sys
import time


class _Stamped:
    """A text stream that starts each new line with "[YYYY-MM-DD HH:MM:SS] "."""

    def __init__(self, stream):
        self._s = stream
        self._bol = True

    def write(self, text):
        if not text:
            return 0
        parts = []
        for piece in str(text).splitlines(keepends=True):
            if self._bol:
                parts.append(time.strftime("[%Y-%m-%d %H:%M:%S] "))
            parts.append(piece)
            self._bol = piece.endswith(("\n", "\r"))
        self._s.write("".join(parts))
        return len(text)

    def flush(self):
        self._s.flush()

    def __getattr__(self, name):
        return getattr(self._s, name)


def install():
    """Stamp this process's stdout and stderr (once; a second call changes nothing)."""
    for name in ("stdout", "stderr"):
        cur = getattr(sys, name)
        if cur is not None and not isinstance(cur, _Stamped):
            setattr(sys, name, _Stamped(cur))


# The banner over each piece of work the PC starts, so the window says WHY it moved (2026-12-04; the owner:
# "something that tells me and differentiates between why the terminal pulled. If it was just a standard pull
# for updating the site, a code update, or a file entry"). One label per reason, kept here so every lane --
# the loop, the cycle, the boards pass, the evaluator, the watcher -- says the same thing the same way.
KINDS = {
    "start": "Started",                     # pc_loop came up (after an update, a reboot or a closed window)
    "update": "Code update",                # pc_loop pulled newer code from git and restarts on it
    "refresh": "Site refresh",              # the 5-minute boards pass: every board the site serves
    "schedule": "Schedule build",           # a tournament board the PC's own rules asked for
    "request": "Requested build",           # a tournament board you asked for (Build on the tab)
    "file": "File entry",                   # a standings export dropped in pc-standings
    "relay": "DraftKings relay",            # DraftKings refused the server; this PC fetched the page for it
    "eval": "Lineup check",                 # "Evaluate your own lineup" from the tab
    "nightly": "Nightly sims",              # the deep season jobs the server would otherwise run
    "capture": "Showdown capture",          # a frozen pre-lock snapshot of a showdown (sd_capture)
    "bench": "GPU benchmark",               # the unattended GPU-vs-CPU check
    "nba": "NBA recalculation",             # the injury watch saw a change: the night re-simulated (50,000 worlds)
    "swap": "Late swap check",               # a saved lineup's next games are near: Late swap run on it by itself
    "ai": "Vigil AI question",              # a question from the site, answered by the local model
    "arena": "Arena job",                   # an arena run the owner authorized on the site (ai_arena_remote)
}
WIDTH = 72


def banner(kind, detail=None, when=None, out=None):
    """A blank line, the reason and the PC's local clock right-aligned, a rule, then the detail lines:

                                                            Code update  12:04 PM
        ========================================================================
          9fe3f8e -> 1a2b3c4: Deep engine flip ...

    `kind` is a KINDS key (an unknown one prints as given). The time is the PC's own clock, the owner's
    local time, as the line stamps are. Returns the text written."""
    label = KINDS.get(kind, str(kind))
    t = time.localtime(time.time() if when is None else when)
    clock = time.strftime("%I:%M %p", t).lstrip("0")
    lines = ["", f"{label}  {clock}".rjust(WIDTH), "=" * WIDTH]
    for d in ([detail] if isinstance(detail, str) else list(detail or [])):
        if d:
            lines.append("  " + str(d))
    text = "\n".join(lines) + "\n"
    stream = out or sys.stdout
    stream.write(text)
    try:
        stream.flush()
    except (AttributeError, OSError, ValueError):
        pass                                # a closed or odd console: the banner is cosmetic
    return text
