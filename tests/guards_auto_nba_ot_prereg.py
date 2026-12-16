"""Guards for the registered overtime-production test (2026-12-16; section OT; research/reports/nba_ot_conservation.md).

The owner (2026-12-16): "Preserve the registered February minutes-fill experiment and register the overtime scoring
correction separately."

  OT1  the rule is frozen: the report's OTPREREG block hashes to the read script's PREREG_SHA256; the window opens
       after the February fill window closes and the read is not before 2027-04-22; the February fill registration
       is untouched (its block still hashes to FILL_PREREG_SHA256, its window and read date as registered)
  OT2  the candidate IS the engine where overtime never happens (overtime off: every player's fantasy points and
       minutes world for world) -- no new random draw
  OT3  the candidate's overtime worlds produce (one-period worlds 8%+ above regulation worlds, the engine's within
       2%: NC1's known limit), on the same seed and the same minutes
  OT4  the guard rails: the candidate refuses any simulate source but the registered one; the read refuses before
       its date, after its lapse, and on a changed rule; nothing in production imports the candidate; nba_dfs_proj
       .simulate is still the registered source (the fill test's freeze and this registration agree)

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_nba_ot_prereg.py      # exits 1 on any failed check
"""
import os
import random
import re
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "research"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _teams():
    import guards_auto_nba_consistency as NC
    import nba_dfs_proj as X
    import nba_matchup as NM
    return NC._teams(X, NM, NM.params())


def _split(res, n, n_parts):
    """Both teams' mean fantasy points in regulation worlds and in one-period worlds (team minutes 265)."""
    reg, ot = [], []
    for w in range(n):
        tm = sum(res[(0, i)]["min"][w] for i in range(n_parts))
        tot = sum(res[(s, i)]["fp"][w] for s in (0, 1) for i in range(n_parts))
        if abs(tm - 240.0) < 0.5:
            reg.append(tot)
        elif abs(tm - 265.0) < 0.5:
            ot.append(tot)
    return (sum(reg) / len(reg) if reg else None), (sum(ot) / len(ot) if ot else None), len(reg), len(ot)


def run(ck):
    import nba_dfs_proj as X
    import nba_ot_candidate as C
    import nba_ot_read as R
    import nba_dfs_proj_backtest as BT

    fill_ok = BT.fill_prereg_hash() == BT.FILL_PREREG_SHA256
    ck("OT1 the overtime rule is frozen (the report's block hashes to the read's PREREG_SHA256); its window opens "
       "after the February fill window closes and its read is not before 2027-04-22; the February fill registration "
       "is untouched -- its block still hashes to its sha, its window 2026-12-03..2027-01-31 and its read 2027-02-03",
       R.PREREG_SHA256 and R.prereg_hash() == R.PREREG_SHA256 and R.WINDOW[0] > BT.FILL_WINDOW[1]
       and R.READ_NOT_BEFORE == "2027-04-22" and R.WINDOW == ("2027-02-04", "2027-04-18") and fill_ok
       and BT.FILL_WINDOW == ("2026-12-03", "2027-01-31") and BT.FILL_READ_NOT_BEFORE == "2027-02-03",
       str([R.prereg_hash(), R.PREREG_SHA256, fill_ok]))

    Xp = X.params()
    off = dict(Xp, overtime=dict(Xp.get("overtime") or {}, p_ot=0.0))
    n = 600
    a = X.simulate({"parts": _teams()}, off, n, random.Random(11))
    b = C.simulate_ot({"parts": _teams()}, off, n, random.Random(11))
    keys = [k for k in a if isinstance(k, tuple)]
    same = all(a[k]["fp"] == b[k]["fp"] and a[k]["min"] == b[k]["min"] for k in keys)
    # a side with no men (Fable's review of 010e5d4: the first candidate indexed regs by list position and raised
    # IndexError on either empty side, which would have killed the registered read on one such row)
    one = []
    t0, t1 = _teams()
    for parts in ([[], t1], [t0, []]):
        for pp in (off, dict(Xp, overtime=dict(Xp.get("overtime") or {}, p_ot=0.3, p_more=0.0))):
            try:
                ea = X.simulate({"parts": parts}, pp, 300, random.Random(5))
                eb = C.simulate_ot({"parts": parts}, pp, 300, random.Random(5))
                kk = [k for k in ea if isinstance(k, tuple)]
                one.append(pp is not off or all(ea[k]["fp"] == eb[k]["fp"] and ea[k]["min"] == eb[k]["min"]
                                                for k in kk))
            except Exception as e:
                one.append(f"{type(e).__name__}: {e}")
    ck("OT2 where overtime never happens the candidate IS the engine: every player's fantasy points and minutes, "
       "world for world, on the same seed (it takes no new random draw); a game with one side EMPTY plays in both "
       "arms, with and without overtime, and is the engine's with overtime off",
       same and len(keys) >= 20 and one == [True] * 4, str([len(keys), one]))

    forced = dict(Xp, overtime=dict(Xp.get("overtime") or {}, p_ot=0.3, p_more=0.0))
    n = 2500
    a = X.simulate({"parts": _teams()}, forced, n, random.Random(13))
    b = C.simulate_ot({"parts": _teams()}, forced, n, random.Random(13))
    nparts = len(_teams()[0])
    ra, oa, nr, no = _split(a, n, nparts)
    rb, ob, _nr, _no = _split(b, n, nparts)
    mins_same = all(a[k]["min"] == b[k]["min"] for k in keys)
    ck("OT3 the candidate's overtime worlds produce: with overtime forced to 30% of worlds, its one-period worlds "
       "score 8%+ above its regulation worlds while the engine's sit within 2% (NC1's known limit), on the same seed "
       "and the same minutes",
       None not in (ra, oa, rb, ob) and nr > 500 and no > 500 and 0.98 <= oa / ra <= 1.02 and ob / rb >= 1.08
       and mins_same, str([ra, oa, rb, ob, nr, no]))

    refused = []
    saved_sha, saved_built = C.SIMULATE_SHA256, C._built
    try:
        C.SIMULATE_SHA256, C._built = "0" * 64, None
        try:
            C.simulate_ot({"parts": _teams()}, off, 10, random.Random(1))
        except RuntimeError as e:
            refused.append("candidate" if "refuses" in str(e) else str(e))
    finally:
        C.SIMULATE_SHA256, C._built = saved_sha, saved_built
    for today in ("2027-04-21", "2027-10-01"):
        try:
            R.read("/nonexistent", today=today)
        except SystemExit as e:
            refused.append(today if "refuses" in str(e) else str(e))
    saved_rule = R.PREREG_SHA256
    try:
        R.PREREG_SHA256 = "0" * 64
        try:
            R.read("/nonexistent", today="2027-04-22")
        except SystemExit as e:
            refused.append("rule" if "rule is not frozen" in str(e) else str(e))
    finally:
        R.PREREG_SHA256 = saved_rule
    prod = []
    for fn in os.listdir(_ROOT):
        if fn.endswith(".py") and fn != "nba_ot_candidate.py":
            if re.search(r"^\s*(import|from)\s+nba_ot_candidate\b", open(os.path.join(_ROOT, fn), encoding="utf-8",
                                                                         errors="ignore").read(), re.M):
                prod.append(fn)
    ck("OT4 the guard rails: the candidate refuses a simulate source other than the registered one; the read refuses "
       "before 2027-04-22, on/after its 2027-10-01 lapse, and on a changed rule; no production module imports the "
       "candidate; nba_dfs_proj.simulate is still the registered source (the fill test's freeze and this "
       "registration agree)",
       refused == ["candidate", "2027-04-21", "2027-10-01", "rule"] and not prod
       and C.source_sha() == C.SIMULATE_SHA256, str([refused, prod]))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
