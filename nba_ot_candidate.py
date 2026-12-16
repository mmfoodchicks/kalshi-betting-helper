"""The overtime-production candidate (2026-12-16; registered in research/reports/nba_ot_conservation.md). NOTHING in
production imports this module: it exists so the registered read can play the candidate beside the engine.

THE DEFECT (Fable's audit of the NBA projection engine, 2026-12-16, reproduced; guard NC1 pins it as a known limit):
nba_dfs_proj.simulate adds overtime's 25 team-minutes a period correctly, but its usage-conservation factor
f = (ref / vol) ^ eta (eta 1.0 as fitted) measures each world's volume on ALL its minutes against the all-worlds
average -- so an overtime world's ~10% larger volume is scaled straight back and its extra minutes produce nothing
(both teams' fantasy points -0.2% in a one-period world while their minutes are +10.4%). Means barely move (the
average already contains the overtime worlds); the shared upside of an overtime game is lost: a star's p95 about
half a point low, a 4+2 stack's p95-p99 1-4 points low (Fable's overtime_size run, 5,000 worlds, synthetic roster).

THE CANDIDATE: the same function with the conservation measured on REGULATION minutes -- the reference volume is the
mean over worlds of each team's volume at its regulation minutes, and each world's factor is computed from its
regulation minutes -- so overtime minutes produce at the conserved regulation rate. Five exact source substitutions
on nba_dfs_proj.simulate (each must occur once), and no other change: no new random draw, so a world with no
overtime takes every draw the engine takes.

WHY A FORK: nba_dfs_proj.simulate is frozen by the registered fill test (research/reports/nba_dfs_proj.md PREREG2,
read once on/after 2027-02-03; guard DF14 pins its source). The engine is not touched until this candidate passes
its own registered read, and it is never adopted by hand.

SIMULATE_SHA256 pins the exact source the substitutions were written against: if simulate ever changes, the
candidate refuses to build rather than silently play a different engine.
"""
import hashlib
import inspect

import nba_dfs_proj as X

SIMULATE_SHA256 = "2cc54c7cc05f905c6ec4e8288c837f154d11508cf538f1752f3f9b65c88e011a"   # nba_dfs_proj.simulate as of 2026-12-16 (frozen by PREREG2)

# regs[w][s] is keyed by SIDE, never by list position: a side with no parts skips pass 1's append, and a list would
# then index the other side's minutes (Fable's review of 010e5d4: an empty side raised IndexError; OT2 pins it).
_SUBS = (
    ("    worlds = []\n", "    worlds = []\n    regs = {}\n"),
    ("            if k_ot:\n                idx = list(mins)",
     "            reg_m = dict(mins)\n            if k_ot:\n                idx = list(mins)"),
    ("            ms.append(mins)\n        worlds.append(ms)",
     "            ms.append(mins)\n            regs.setdefault(w, {})[s] = reg_m\n        worlds.append(ms)"),
    ("        for ms in worlds:\n            for s in (0, 1):\n                for i, m in ms[s].items():",
     "        for w_, ms in enumerate(worlds):\n            for s in (0, 1):\n                for i, m in regs.get(w_, {}).get(s, {}).items():"),
    ("                    vol = sum(vr[s][i][k] * m for i, m in mins.items())",
     "                    vol = sum(vr[s][i][k] * m for i, m in regs[w][s].items())"),
)


def source_sha():
    """sha256 of nba_dfs_proj.simulate's source as it stands."""
    return hashlib.sha256(inspect.getsource(X.simulate).encode()).hexdigest()


_built = None


def simulate_ot(game, Xp, n, rng):
    """The candidate: nba_dfs_proj.simulate with the conservation measured on regulation minutes. Same arguments and
    return as simulate. Refuses (RuntimeError) when simulate's source is not the one registered."""
    global _built
    if _built is None:
        src = inspect.getsource(X.simulate)
        if hashlib.sha256(src.encode()).hexdigest() != SIMULATE_SHA256:
            raise RuntimeError("nba_ot_candidate refuses: nba_dfs_proj.simulate is not the source it was registered "
                               "against (SIMULATE_SHA256)")
        for a, b in _SUBS:
            if src.count(a) != 1:
                raise RuntimeError(f"nba_ot_candidate refuses: a substitution does not occur exactly once: {a!r}")
            src = src.replace(a, b)
        ns = dict(X.__dict__)
        exec(compile(src.replace("def simulate(", "def simulate_ot(", 1), "<nba_ot_candidate>", "exec"), ns)
        _built = ns["simulate_ot"]
    return _built(game, Xp, n, rng)
