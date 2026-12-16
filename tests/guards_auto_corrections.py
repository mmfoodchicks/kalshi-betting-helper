"""Guards for the prediction record's corrections (2026-12-16; section CR; predlog.CORRECTIONS).

The owner's handoff, 8.6: "A December 5 audit identified a logger incorrectly filing a Jaguars-Titans game ...
Identify the affected record and append an auditable correction. Do not silently overwrite historical forecasts.
Recompute dependent summaries."

The rows (found by Fable's review of the registered deep-weight read, research/reports/nfl_deep_weight_rule.md
section 9, and re-found in the published pairs export errors/nfl-deep-pairs-latest.json on 2026-12-16: the only two
of 288 whose ticker date and logged start disagree): KXNFLGAME-26NOV29TENJAC-JAC and -TEN, logged 2026-11-19 16:33 UTC
with the event start 2026-11-15 18:00 UTC, each carrying the drive model ("nfl"), the deep engine ("nfl_deep") and the
book ("nfl_book").

  CR1  the correction is on file for both tickers and every bucket, with its reason and its reference; it reaches
       the table on any connection (a reader that never called init_db) and seeding again never duplicates or
       removes one
  CR2  every summary leaves a corrected row out -- vs_market, pairs (the calibrations), close_report, by_series,
       the blend fit -- for the owner's bucket and every shadow; status counts them; the row itself, its figure and
       its settlement are untouched
  CR3  the paired export keeps the rows and marks them `corrected` (the registered read ran on them as logged)
  CR4  the detector lists every row whose ticker date and logged start are more than a day apart, across buckets,
       says whether a correction covers it, and leaves a correctly dated row alone; the real rows read 14 days
  CR5  /api/sharp carries the corrections and the detector's list

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_corrections.py      # exits 1 on any failed check
"""
import json
import os
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_REAL = ("KXNFLGAME-26NOV29TENJAC-JAC", "KXNFLGAME-26NOV29TENJAC-TEN")
_REAL_EVENT_TS = 1794765600          # 2026-11-15 18:00 UTC, as the logger recorded it
_REAL_LOGGED_TS = 1795624380         # 2026-11-19 16:33 UTC
# close_report reads only rows where the model and the price disagree (|p - m| > 0.005): 35 of the 40 honest rows
_CLOSE_N = sum(1 for i in range(40) if abs(0.30 + (i % 8) / 20.0 - 0.5) > 0.005)


class _Db(object):
    def __enter__(self):
        import predlog
        self.P = predlog
        self.saved = predlog._DB
        predlog._DB = os.path.join(tempfile.mkdtemp(prefix="cr_"), "predlog.db")
        return predlog

    def __exit__(self, *a):
        self.P._DB = self.saved


def _seed(P):
    """The two misfiled rows (owner + two shadows) and 40 honest NFL rows, all graded."""
    good_ev = 1797456000                                     # 2026-12-15 23:00 UTC = 26DEC15 Eastern
    rows = [(t, p, None, m, _REAL_EVENT_TS) for t, p, m in ((_REAL[0], 0.93, 0.41), (_REAL[1], 0.07, 0.59))]
    for i in range(40):
        rows.append((f"KXNFLGAME-26DEC15AA{i:03d}-AA", 0.30 + (i % 8) / 20.0, None, 0.5, good_ev))
    P.log_many("nfl", rows)
    P.log_shadow("nfl_deep", [(r[0], 0.6, None, 0.5) for r in rows])
    P.log_shadow("nfl_book", [(r[0], 0.55, None, 0.5) for r in rows])
    with P._conn() as c:
        c.execute("UPDATE predictions SET graded=1, outcome=(CASE WHEN prob > 0.5 THEN 1 ELSE 0 END), "
                  "close_mkt = mkt + 0.03, close_mkt_ts = ts")
        c.execute("UPDATE predictions SET ts=? WHERE ticker IN (?, ?)", (_REAL_LOGGED_TS, *_REAL))


def run(ck):
    import inspect
    import predlog as P0
    c1 = next((k for k in P0.CORRECTIONS if k["id"] == "C1"), None)

    # ---- CR1 ---------------------------------------------------------------------------------------------------
    with _Db() as P:
        import sqlite3
        raw = sqlite3.connect(P._DB)          # a table made by someone else's code, no corrections yet
        raw.execute("CREATE TABLE predictions (ticker TEXT PRIMARY KEY, model TEXT, prob REAL, close_time INTEGER, "
                    "ts INTEGER, graded INTEGER DEFAULT 0, outcome INTEGER, resolved_ts INTEGER, mkt REAL)")
        raw.commit()
        raw.close()
        P._seeded.discard(P._DB)
        n1 = len(P.corrected_tickers())        # a reader that never called init_db
        P.init_db()
        P.init_db()
        P._seeded.discard(P._DB)
        with P._conn() as c:
            n2 = c.execute("SELECT COUNT(*) FROM corrections").fetchone()[0]
    ck("CR1 the TEN/JAC correction is on file for both tickers and every bucket, with its reason and the report it "
       "came from; any connection seeds it, and seeding again neither duplicates nor removes it",
       c1 is not None and set(c1["tickers"]) == set(_REAL) and c1["models"] == "*" and c1["kind"] == "exclude"
       and "2026-11-15" in c1["reason"] and "nfl_deep_weight_rule.md" in c1["ref"] and n1 == 2 and n2 == 2
       and "DELETE FROM corrections" not in inspect.getsource(P0),
       json.dumps({"c1": bool(c1), "n1": n1, "n2": n2}))

    # ---- CR2 / CR3 ---------------------------------------------------------------------------------------------
    with _Db() as P:
        P.init_db()
        _seed(P)
        import calibrate
        out = {m: {"vs": (P.vs_market(m) or {}).get("n"), "pairs": len(P.pairs(m))} for m in ("nfl", "nfl_deep", "nfl_book")}
        close_n = (P.close_report("nfl") or {}).get("n")
        series_n = sum(v.get("n", 0) for v in P.by_series("nfl", min_n=1).values())
        blend_n = len(calibrate._blend_rows("nfl"))
        st = P.status()
        with P._conn() as c:
            kept = {r["ticker"]: (r["prob"], r["outcome"], r["graded"]) for r in
                    c.execute("SELECT ticker, prob, outcome, graded FROM predictions WHERE ticker IN (?, ?)", _REAL)}
            sh = c.execute("SELECT COUNT(*) FROM shadow WHERE ticker IN (?, ?)", _REAL).fetchone()[0]
        pr = P.paired_rows("nfl", ["nfl_deep", "nfl_book"])
        marks = {r["ticker"]: r.get("corrected") for r in pr if r["ticker"] in _REAL}
        others = [r for r in pr if r["ticker"] not in _REAL and r.get("corrected")]
    ck("CR2 every summary leaves the corrected rows out -- the market comparison, the calibration rows, the "
       "closing-line verdict, the per-series split and the blend fit -- for the drive model and both shadows, and "
       "status counts them; the rows themselves, their figures and settlements stay exactly as logged",
       all(v["vs"] == 40 and v["pairs"] == 40 for v in out.values()) and close_n == _CLOSE_N and series_n == 40
       and blend_n == 40 and st["nfl"].get("corrected") == 2 and st["nfl_deep"].get("corrected") == 2
       and st["nfl_book"].get("corrected") == 2 and st["nfl"]["logged"] == 42
       and kept == {_REAL[0]: (0.93, 1, 1), _REAL[1]: (0.07, 0, 1)} and sh == 4,
       json.dumps({"out": out, "close": close_n, "series": series_n, "blend": blend_n, "st": st, "kept": kept}))
    ck("CR3 the paired export keeps both rows and marks them corrected (C1); no other row carries a mark",
       len(pr) == 42 and marks == {_REAL[0]: ["C1"], _REAL[1]: ["C1"]} and not others,
       json.dumps({"n": len(pr), "marks": marks}))

    # ---- CR4 ---------------------------------------------------------------------------------------------------
    with _Db() as P:
        P.init_db()
        _seed(P)
        P.log_many("nba", [("KXNBAGAME-26DEC01LALBOS-LAL", 0.6, None, 0.5, 1796943600)])   # 2026-12-10 23:00Z: 9 off
        P.log_many("nba", [("KXNBAGAME-26DEC02LALBOS-BOS", 0.6, None, 0.5, 1796252400)])   # 2026-12-02 23:00Z: same
        # a late Eastern game: 2026-12-03 01:00Z is Dec 2 in Eastern time -- one day from its 26DEC01 ticker (not
        # listed), two in UTC (listed by a detector that forgot the clock)
        P.log_many("nba", [("KXNBAGAME-26DEC01NYKMIA-NYK", 0.6, None, 0.5, 1796259600)])
        dm = P.date_mismatches()
    got = {r["ticker"]: (r["gap_days"], r["corrected"]) for r in dm["rows"]}
    ck("CR4 the detector lists every row whose ticker date and logged start (Eastern) are more than a day apart, in "
       "any bucket, and says whether a correction covers it; a correctly dated row, and a late game one Eastern day off, "
       "are not listed; the real rows "
       "read 14 days",
       dm["n"] == 3 and got.get(_REAL[0]) == (14, True) and got.get(_REAL[1]) == (14, True)
       and got.get("KXNBAGAME-26DEC01LALBOS-LAL") == (9, False) and "KXNBAGAME-26DEC02LALBOS-BOS" not in got
       and "KXNBAGAME-26DEC01NYKMIA-NYK" not in got
       and P0._tkdate_gap(_REAL[0], _REAL_EVENT_TS) == 14 and P0._tkdate_gap("NOTATICKER", 1) is None
       and P0._tkdate_gap(_REAL[0], None) is None,
       json.dumps({"n": dm["n"], "got": got}))

    # ---- CR5 ---------------------------------------------------------------------------------------------------
    with _Db() as P:
        P.init_db()
        _seed(P)
        import app as A
        saved = (A.APP_PASSWORD, A._SIM_TOKEN)
        A.APP_PASSWORD, A._SIM_TOKEN = "cr-test-pass", "cr-test-token-" + "x" * 30
        try:
            r = A.app.test_client().get("/api/sharp", headers={"X-Sim-Token": A._SIM_TOKEN})
            body = r.get_json() or {}
        finally:
            A.APP_PASSWORD, A._SIM_TOKEN = saved
    ck("CR5 /api/sharp (which the snapshot workflow publishes) carries the corrections and the detector's list, and "
       "its buckets' scores already leave the corrected rows out",
       r.status_code == 200 and any(k.get("id") == "C1" for k in body.get("corrections", []))
       and (body.get("date_mismatches") or {}).get("n") == 2
       and ((body.get("models") or {}).get("nfl") or {}).get("vs_market", {}).get("n") == 40,
       json.dumps({"status": r.status_code, "keys": sorted(body)})[:400])


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
