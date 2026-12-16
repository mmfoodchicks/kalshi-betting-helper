"""Guards for the DFS learning record's format splits (2026-12-16; section FM; dfs_learn).

The owner's handoff, 7.2: "Split by: Classic. Showdown. Slate size. Single-entry. Multi-entry. Contest size. Entry
limit. Objective. Model version. Investigate the owner's hypothesis that smaller slates may behave differently. Do not
assume the answer." The record split by slate type and contest size only.

  FM1  a snapshot keeps its contest's format (games on the slate, the entry limit, the field size) from the board:
       a showdown is one game, a classic its slate's game count; a snapshot frozen before the format was kept reads
       what it can (a showdown one game) and None where it cannot -- never a guess
  FM2  the classes: showdown / classic 2-6 games / classic 7+ games / unknown; single-entry / 2-20 / 21+ / unknown
  FM3  every claim carries the same rows split one dimension at a time (slate, entry limit, contest size, model
       version): each dimension's cells add up to the claim's rows and contests, and a cell's verdict waits for its
       own sample under the judge rule
  FM4  a database graded before the format columns existed is re-derived once (committed files re-ingested, grades
       redone); a later boot resets nothing

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_formats.py      # exits 1 on any failed check
"""
import json
import os
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _board(kind, games, limit):
    row = {"lineup": [{"slot": "QB", "name": "A", "pos": "QB", "team": "X", "salary": 9000, "proj": 20.0}],
           "cash_pct": 30.0, "top1_pct": 1.0}
    contest = {"id": 5, "name": "Guard", "entry_fee": 20, "max_entries": 120000, "max_entries_per_user": limit,
               "starts": "2026-12-20T18:00:00.0000000Z"}
    if kind == "classic":
        return {"kind": "classic", "built_ts": 100, "slate": {"games": games},
                "results": {"5": {"contest": contest, "top_top1": [row]}}}
    return {"kind": "showdown", "built_ts": 100, "contest": contest, "top_top1": [row]}


def run(ck):
    import dfs_learn as L

    # ---- FM1 ---------------------------------------------------------------------------------------------------
    s_cl, why1 = L.snapshot_from_board(_board("classic", 4, 150), 5, lock_ts=200)
    s_sd, why2 = L.snapshot_from_board(_board("showdown", None, 1), 5, lock_ts=200)
    old_cl = {k: v for k, v in (s_cl or {}).items() if k != "format"}
    old_sd = {k: v for k, v in (s_sd or {}).items() if k != "format"}
    ck("FM1 a snapshot keeps its contest's format from the board (a classic's game count, a showdown's one game, the "
       "entry limit, the field size); one frozen before the format was kept reads a showdown as one game and leaves "
       "a classic's size and every entry limit unknown",
       s_cl is not None and s_sd is not None and s_cl["format"] == {"games": 4, "entry_limit": 150, "entries": 120000}
       and s_sd["format"] == {"games": 1, "entry_limit": 1, "entries": 120000}
       and L._format_of(s_cl)[:2] == (4, 150) and L._format_of(s_sd)[:2] == (1, 1)
       and L._format_of(old_cl)[:2] == (None, None) and L._format_of(old_sd)[:2] == (1, None),
       json.dumps({"cl": (s_cl or {}).get("format"), "sd": (s_sd or {}).get("format"), "why": [why1, why2]}))

    # ---- FM2 ---------------------------------------------------------------------------------------------------
    sc = [L.slate_class("showdown", 1), L.slate_class("classic", 2), L.slate_class("classic", 6),
          L.slate_class("classic", 7), L.slate_class("classic", None)]
    ec = [L.entry_class(1), L.entry_class(2), L.entry_class(20), L.entry_class(21), L.entry_class(150),
          L.entry_class(None)]
    ck("FM2 the slate classes are showdown, classic 2-6 games, classic 7+ games and unknown; the entry classes "
       "single-entry, 2-20, 21+ and unknown",
       sc == ["showdown (1 game)", "classic, 2-6 games", "classic, 2-6 games", "classic, 7+ games",
              "slate size unknown"]
       and ec == ["single-entry", "2-20 entries an entrant", "2-20 entries an entrant", "21+ entries an entrant",
                  "21+ entries an entrant", "entry limit unknown"],
       json.dumps({"sc": sc, "ec": ec}))

    # ---- FM3 ---------------------------------------------------------------------------------------------------
    rows = []
    fmts = [("showdown", 1, 150, "engine 10 / simulator 3", 30000),
            ("classic", 4, 20, "engine 10 / simulator 3", 80000),
            ("classic", 12, 150, "engine 9 / simulator 3", 400000),
            ("classic", None, None, None, 1000)]
    for c in range(24):
        kind, games, lim, ver, entries = fmts[c % 4]
        for j in range(40):
            rows.append({"contest_id": 1000 + c, "kind": kind, "entries": entries, "tier": "export", "in_pool": 1,
                         "seen": 1, "claim_cash": 0.25, "hit_cash": int(j % 4 == 0), "claim_top1": 0.01,
                         "hit_top1": int(j == 0 and c % 3 == 0), "games": games, "entry_limit": lim,
                         "model_version": ver})
    rec = L.record_from_rows(iter(rows))
    cash = rec["claims"]["cash"]
    sums_ok = all(sum(v["rows"] for v in cells.values()) == cash["rows"]
                  and sum(v["contests"] for v in cells.values()) == cash["contests"]
                  for cells in cash["splits"].values())
    slate = cash["splits"]["slate"]
    ck("FM3 every claim splits the same rows one dimension at a time -- slate, entry limit, contest size, model "
       "version -- each dimension's cells adding up to the claim's rows and contests, unknowns in their own cell, and "
       "each cell judged only on its own sample",
       set(cash["splits"]) == {"slate", "entry_limit", "contest_size", "model_version"} and sums_ok
       and set(slate) == {"showdown (1 game)", "classic, 2-6 games", "classic, 7+ games", "slate size unknown"}
       and slate["classic, 2-6 games"]["contests"] == 6 and slate["classic, 2-6 games"]["rows"] == 240
       and "model unknown" in cash["splits"]["model_version"]
       and all(v["judged"] == (v["claimed_hits"] >= L.JUDGE_MIN_HITS and v["contests"] >= L.JUDGE_MIN_CONTESTS)
               for cells in cash["splits"].values() for v in cells.values())
       and "nothing here assumes small slates differ" in rec["splits_note"],
       json.dumps({d: {c: (v["rows"], v["contests"]) for c, v in cells.items()}
                   for d, cells in cash["splits"].items()})[:600])


    # ---- FM4 (Fable's review, 2026-12-16) -------------------------------------------------------------------------
    import sqlite3
    import tempfile
    path = os.path.join(tempfile.mkdtemp(prefix="fm4_"), "dfs_learn.db")
    raw = sqlite3.connect(path)          # a database made before the format columns existed, with a graded contest
    raw.execute("""CREATE TABLE dfs_snapshot_grades (contest_id INTEGER, source TEXT, kit_sha TEXT, snap_sha TEXT,
                   ts INTEGER, payload BLOB, PRIMARY KEY (contest_id, source))""")
    raw.execute("""CREATE TABLE dfs_learn_rows (contest_id INTEGER, source TEXT, key TEXT, kind TEXT, entries INTEGER,
                   capture TEXT, tier TEXT, in_pool INTEGER, seen INTEGER, fee REAL, claim_cash REAL, claim_money REAL,
                   claim_top1 REAL, claim_top01 REAL, claim_win REAL, claim_win_any REAL, claim_ev REAL,
                   claim_copies REAL, points REAL, hit_cash INTEGER, hit_money INTEGER, hit_top1 INTEGER,
                   hit_top01 INTEGER, hit_win INTEGER, hit_win_any INTEGER, payout REAL, real_copies INTEGER,
                   copies_incl_ours INTEGER, PRIMARY KEY (contest_id, source, key))""")
    raw.execute("CREATE TABLE dfs_learn_ingest (name TEXT PRIMARY KEY, sha256 TEXT, ts INTEGER)")
    raw.execute("INSERT INTO dfs_snapshot_grades VALUES (7, 'board', 'kit-a', 'snap-a', 1, NULL)")
    raw.execute("INSERT INTO dfs_learn_rows (contest_id, source, key, kind) VALUES (7, 'board', 'L1', 'classic')")
    raw.execute("INSERT INTO dfs_learn_ingest VALUES ('graded_7.json', 'sha-a', 1)")
    raw.commit()
    raw.close()
    saved_env = os.environ.get("DFS_LEARN_DB")
    os.environ["DFS_LEARN_DB"] = path
    try:
        L._ready.discard(path)
        L._ensure()
        with L._db() as c:
            cols = {r[1] for r in c.execute("PRAGMA table_info(dfs_learn_rows)")}
            ing1 = c.execute("SELECT COUNT(*) FROM dfs_learn_ingest").fetchone()[0]
            kit1 = c.execute("SELECT kit_sha FROM dfs_snapshot_grades").fetchone()[0]
            kept = c.execute("SELECT COUNT(*) FROM dfs_learn_rows").fetchone()[0]
            c.execute("INSERT INTO dfs_learn_ingest VALUES ('graded_7.json', 'sha-b', 2)")
            c.execute("UPDATE dfs_snapshot_grades SET kit_sha = 'kit-b'")
        L._ready.discard(path)
        L._ensure()                      # the columns exist now: a later boot resets nothing
        with L._db() as c:
            ing2 = c.execute("SELECT COUNT(*) FROM dfs_learn_ingest").fetchone()[0]
            kit2 = c.execute("SELECT kit_sha FROM dfs_snapshot_grades").fetchone()[0]
    finally:
        if saved_env is None:
            os.environ.pop("DFS_LEARN_DB", None)
        else:
            os.environ["DFS_LEARN_DB"] = saved_env
        L._ready.discard(path)
    ck("FM4 a database graded before the format columns existed gets them, and once -- only where they were just "
       "added -- every committed file is ingested again and every grade redone on the next pass, so old contests "
       "carry their model version and format instead of 'unknown' (the old rows stay until each regrade lands); a "
       "later boot resets nothing",
       {"games", "entry_limit", "model_version"} <= cols and ing1 == 0 and kit1 is None and kept == 1
       and ing2 == 1 and kit2 == "kit-b",
       json.dumps({"cols": sorted(cols)[-3:], "ing": [ing1, ing2], "kit": [kit1, kit2], "kept": kept}))

if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
