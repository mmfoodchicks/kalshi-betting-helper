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
