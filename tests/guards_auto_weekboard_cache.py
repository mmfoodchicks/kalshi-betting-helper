"""Guard for the NFL week board's shared cache (2026-11-28). The owner's week 12 Pick 6 view read "tuple index out
of range": nfl_dfs_sim._cached's expiry sweep (added 2026-11-26) read every entry's third item, and board() keeps its
week boards in the same dict as (ts, val) pairs, so the first week board cached made the next _cached store raise.

    python3 tests/guards_auto_weekboard_cache.py      # exits 1 on any failed check
"""
import os
import sys
import threading
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def run(ck):
    import nfl_dfs_sim as S
    saved = dict(S._cache)
    try:
        S._cache.clear()
        now = time.time()
        board_key = ("nfl_sim_board", 2026, 13, False)
        S._cache[board_key] = (now, {"games": []})                    # board()'s own two-item entry
        S._cache[("old",)] = (now - 100, "stale", 10)                  # an expired _cached entry
        try:
            got = S._cached(("new",), 60, lambda: "fresh")
            err = None
        except IndexError as e:
            got, err = None, repr(e)
        ck("WB-C1 a week board cached by board() (two items) never breaks the next _cached store: the sweep "
           "drops only its own expired three-item entries and keeps the board",
           err is None and got == "fresh" and board_key in S._cache and ("old",) not in S._cache
           and S._cache[("new",)][1] == "fresh", f"err={err} keys={list(S._cache)}")

        # the sweep reads a snapshot: threads storing while it runs never raise "changed size during iteration"
        errs = []

        def hammer(i):
            for j in range(400):
                try:
                    S._cached(("t", i, j), 0.0, lambda: j)
                    S._cache[("b", i, j)] = (time.time(), {})
                except Exception as e:                              # noqa: BLE001 -- the check counts them
                    errs.append(repr(e))
        ths = [threading.Thread(target=hammer, args=(i,)) for i in range(4)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        ck("WB-C2 four threads storing boards and pool entries together never raise out of the sweep",
           not errs, str(errs[:2]))
    finally:
        S._cache.clear()
        S._cache.update(saved)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
