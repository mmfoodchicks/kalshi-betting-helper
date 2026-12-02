"""Guards for the crypto terminal's registered direction-lean test (2026-12-02; research/data/crypto_lean/prereg.json,
research/crypto_lean_read.py, crypto_terminal.lean_*; report research/reports/crypto_lean.md). What each proves:

  LN1  the registration is the file that was registered: its own sha256, the read script's, the direction
       weights' and the signature of the functions a forecast, its label and the read pass through;
  LN2  the rule the owner fixed: the band, the horizons, 2 SE, clusters = 15-minute windows across coins, the
       minimum, the window and its count-only extension, the read date; registered before its first row;
  LN3  the statement refuses every row before the registration, holds the band's edges in whole numbers, leaves
       ties and void rows out, and its sums are a brute force's; the clustered SE is the ratio estimator's;
  LN4  sealed means sealed: before the read date (or with a forecast pending) no outcome column is named and no
       sum is filed; the window extends on counts alone;
  LN5  the read refuses early, twice, dirty, or off different functions; the verdict is the rule's;
  LN6  the dashboard lists it, the record route and the workflow carry the block, the tab says a test is running
       and shows no lean.

    python3 tests/guards_auto_crypto_lean.py      # exits 1 on any failed check
"""
import contextlib
import hashlib
import inspect
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "research"))

# The registration, pinned. NEVER update these to make a guard pass: a changed rule or read is a new registration
# (a new file, a new start time), and the old one stands as registered.
PREREG_SHA = "8cb1365ab50452f30aeb18e352852c437f6fcd6b85bcf6fe95535b882b845516"
SCRIPT_SHA = "d87d086494e4fd886a5953539685dcb756f368c94dcaad81663017b25d36d41a"
START_TS = 1796223600            # 2026-12-02T15:00:00Z


def _sha(rel):
    with open(os.path.join(_ROOT, rel), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _read(*p):
    with open(os.path.join(_ROOT, *p), encoding="utf-8") as f:
        return f.read()


@contextlib.contextmanager
def _db(CT):
    d = tempfile.mkdtemp(prefix="cx-lean-")
    old = os.environ.get("CRYPTO_DB")
    os.environ["CRYPTO_DB"] = os.path.join(d, "crypto_record.db")
    try:
        CT.init_db()
        yield os.environ["CRYPTO_DB"]
    finally:
        if old is None:
            os.environ.pop("CRYPTO_DB", None)
        else:
            os.environ["CRYPTO_DB"] = old
        shutil.rmtree(d, ignore_errors=True)


@contextlib.contextmanager
def _patched(o, n, v):
    saved = getattr(o, n)
    setattr(o, n, v)
    try:
        yield
    finally:
        setattr(o, n, saved)


class _CountCur:
    def __init__(self, cur, sink):
        self._c, self.n = cur, 0
        sink.append(self)

    def fetchone(self):
        r = self._c.fetchone()
        self.n += r is not None
        return r

    def __iter__(self):
        for r in self._c:
            self.n += 1
            yield r


class _CountConn:
    """Counts the rows each statement hands Python."""
    def __init__(self, conn, sink):
        self._c, self._sink = conn, sink

    def execute(self, *a):
        return _CountCur(self._c.execute(*a), self._sink)

    def close(self):
        self._c.close()


def _ins(c, CT, coin, close, look, logged, p=(None, None, None), y=(None, None, None), graded=1):
    c.execute(f"""INSERT INTO {CT.PRED_TABLE} (coin, close_ts, look_s, as_of, logged_ts, level, low, high, strike, trail,
                  p1, p3, p5, y1, y3, y5, graded) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (coin, close, look, logged - 3, logged, 100.0, 99.0, 101.0, 100.0, 1, p[0], p[1], p[2], y[0], y[1], y[2], graded))


def run(ck):
    import crypto_terminal as CT
    import crypto_lean_read as R
    reg = R.prereg()

    # ---- LN1 ---------------------------------------------------------------------------------------------
    changed = [p for p, want in reg["frozen_sha256"].items() if _sha(p) != want]
    ck("LN1 the registration is the registered file (sha256 pinned here), it pins the read script and the direction "
       "weights (moves.json) by sha256, and crypto_terminal's forecast / label / read functions carry the registered "
       "signature -- never edit move_grid, move_features, direction_now, log_pred, label_pred, lean_sql, lean_sums or "
       "lean_window before the read: a change is a new registration on later minutes",
       _sha("research/data/crypto_lean/prereg.json") == PREREG_SHA and not changed
       and reg["frozen_sha256"]["research/crypto_lean_read.py"] == SCRIPT_SHA
       and set(reg["frozen_sha256"]) == {"research/crypto_lean_read.py", "research/data/crypto/moves.json"}
       and CT.lean_path_sig() == reg["path_sig"] and list(CT._LEAN_FNS) == reg["path_sig_covers"]
       and {"move_grid", "move_features", "direction_now", "log_pred", "label_pred", "lean_sql", "lean_sums",
            "lean_window"} == set(CT._LEAN_FNS), f"{changed} sig {CT.lean_path_sig()}")

    # ---- LN2 ---------------------------------------------------------------------------------------------
    w = reg["window"]
    added = None
    try:
        r = subprocess.run(["git", "log", "--diff-filter=A", "--format=%ct", "--", "research/data/crypto_lean/prereg.json"],
                           cwd=_ROOT, capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout.strip():
            added = int(r.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError):
        added = None
    ck("LN2 the rule as fixed: the band 0.03 <= |p - 0.5| < 0.10 in whole 1/10,000ths, horizons 1 / 3 / 5 minutes, "
       "z > 2.0 on the ratio estimator clustered by 15-minute window across coins, at least 2,000 forecasts in 1,000 "
       "windows a horizon, 28 days extended to 35-56 on counts alone, read once not before the end + 6 h "
       "(2026-12-30 21:00 UTC at the earliest); the window starts at 2026-12-02 15:00:00 UTC and the commit that "
       "added the file is no later (checked where git can answer)",
       reg["band_bp"] == [300, 1000] and reg["horizons_min"] == [1, 3, 5] and reg["criterion"]["z_min"] == 2.0
       and reg["minimum"]["forecasts"] == 2000 and reg["minimum"]["windows"] == 1000
       and w["start_ts"] == START_TS and w["days_steps"] == [28, 35, 42, 49, 56] and w["read_after_end_s"] == 21600
       and reg["not_before_utc"] == "2026-12-30T21:00:00Z" and START_TS + 28 * 86400 + 21600 == 1798664400
       and "ACROSS coins" in reg["statistic"] and "cluster = close_ts" in reg["statistic"]
       and (added is None or added <= START_TS) and reg["paper_only"] is True, f"added {added}")
    dev = reg["development"]["band"]
    unc = json.load(open(os.path.join(_ROOT, "research", "data", "crypto", "scenarios.json")))["uncertain"]
    devok = True
    for h in ("1", "3", "5"):
        b = [x for x in unc[h]["dev_bins"] if x["from"] in (0.03, 0.05)]
        n = sum(x["n"] for x in b)
        devok = devok and dev[h]["n"] == n and abs(dev[h]["hit"] - sum(x["n"] * x["hit"] for x in b) / n) < 5e-5
    rep = _read("research", "reports", "crypto_lean.md")
    ck("LN2b the development figures the registration and report quote are the committed bins' (0.03-0.05 and 0.05-0.1 "
       "pooled: the hit rate of the favoured side on development's forward-chained predictions), named as SEEN; the "
       "power table is the registered method recomputed (the chance of a pass IF the live rate equals development's)",
       devok and reg["power"]["values"] == R.power(reg) and "SEEN" in reg["development"]["source"]
       and all(f"{100 * dev[h]['hit']:.2f}%" in rep and f"{dev[h]['n']:,}" in rep for h in dev)
       and all(f"{reg['power']['values'][h]['at_minimum_windows']['full']:.3f}" in rep for h in dev)
       and "Nothing has been read" in rep and "It is not the chance that" in rep, str(dev))

    # ---- LN3 ---------------------------------------------------------------------------------------------
    T0 = START_TS
    W1, W2, W3 = T0 + 900, T0 + 1800, T0 + 2700           # the first three windows that OPEN at or after T0
    with _db(CT) as path:
        with contextlib.closing(sqlite3.connect(path)) as c, c:
            # refused: a window that opened before T0 (its close is T0 + 600), though logged after T0
            _ins(c, CT, "BTC", T0 + 600, 300, T0 + 300, p=(0.55, 0.55, 0.55), y=(1, 1, 1))
            # refused: logged before T0 (and its window opened before it)
            _ins(c, CT, "ETH", T0, 600, T0 - 600, p=(0.55, 0.55, 0.55), y=(1, 1, 1))
            # window 1: BTC up-lean hit, ETH down-lean hit, SOL up-lean miss; edges: 0.5299 below, 0.53 in, 0.60 above
            _ins(c, CT, "BTC", W1, 600, W1 - 598, p=(0.55, 0.53, 0.60), y=(1, 1, 1))
            _ins(c, CT, "ETH", W1, 600, W1 - 598, p=(0.44, 0.5299, 0.5999), y=(0, 0, 1))
            _ins(c, CT, "SOL", W1, 600, W1 - 598, p=(0.56, 0.47, 0.4001), y=(0, 0, 1))
            _ins(c, CT, "SOL", W1, 300, W1 - 298, p=(0.56, 0.47, 0.40), y=(None, 1, 0))          # a tie at 1 minute
            # window 2: one hit; a void row and an ungraded row never count
            _ins(c, CT, "BTC", W2, 600, W2 - 598, p=(0.57, 0.57, 0.57), y=(1, 0, 1))
            _ins(c, CT, "ETH", W2, 600, W2 - 598, p=(0.57, 0.57, 0.57), y=(1, 1, 1), graded=-1)
            _ins(c, CT, "XRP", W3, 600, W3 - 598, p=(0.57, 0.57, 0.57), graded=None)
        with contextlib.closing(sqlite3.connect(path)) as c:
            s = CT.lean_sums(c, reg, T0 + 28 * 86400, True)
            cnt = CT.lean_sums(c, reg, T0 + 28 * 86400, False)
            short = CT.lean_sums(c, reg, W1, True)
    # by hand. 1 min, band: W1 {BTC hit, ETH hit, SOL miss} (the tie out) n 3 k 2; W2 {BTC hit} n 1 k 1
    # 3 min, band: W1 {BTC .53 hit, SOL .47 x2: y 0 hit, y 1 miss} n 3 k 2 (ETH .5299 is below); W2 {BTC miss} n 1 k 0
    # 5 min, band: W1 {ETH .5999 hit, SOL .4001 miss} n 2 k 1 (BTC .60 and SOL .40 are above); W2 {BTC hit} n 1 k 1
    ck("LN3 the statement refuses every row whose window opened before the registration or that was logged before it, "
       "holds the band's edges in whole numbers (0.53 in, 0.5299 below, 0.5999 in, 0.60 above -- 0.6 - 0.5 is "
       "0.09999999999999998 in floating point), leaves a tie, a void row and an ungraded row out, and hands back "
       "per-window sums across coins: [windows, forecasts, hits, sum n^2, sum nk, sum k^2]",
       s["1"]["band"] == [2, 4, 3, 10, 7, 5] and s["3"]["band"] == [2, 4, 2, 10, 6, 4] and s["5"]["band"] == [2, 3, 2, 5, 3, 2]
       and s["3"]["below"][:3] == [1, 1, 0] and s["5"]["above"][:3] == [1, 2, 2]
       and s["1"]["by_coin"]["SOL"][:3] == [1, 1, 0] and s["1"]["by_coin"]["DOGE"][:3] == [0, 0, 0]
       and short["1"]["band"][:3] == [1, 3, 2]
       and cnt["1"] == {"windows": 3, "forecasts": 7} and cnt["5"] == {"windows": 3, "forecasts": 5}, f"{s} {cnt}")
    b = R.ratio([3, 10, 7, 36, 24, 17])                    # windows (4, 3), (4, 2), (2, 2)
    rr = 0.7
    var = 3 / 2 * ((3 - rr * 4) ** 2 + (2 - rr * 4) ** 2 + (2 - rr * 2) ** 2) / 100
    ck("LN3b the SE is the ratio estimator's clustered by window: Var(R) = G/(G-1) x sum (k_g - R n_g)^2 / N^2 -- on "
       "three windows of (forecasts, hits) (4, 3), (4, 2), (2, 2) it is the hand figure; under two windows there is "
       "no SE and no verdict",
       b["rate"] == rr and abs(b["se"] - math.sqrt(var)) < 1e-12 and abs(b["z"] - (rr - 0.5) / math.sqrt(var)) < 1e-9
       and R.ratio([1, 5, 4, 25, 20, 16]) is None and R.ratio([0, 0, 0, 0, 0, 0]) is None, str(b))

    # ---- LN4 ---------------------------------------------------------------------------------------------
    seen = []
    small = dict(reg, minimum={"forecasts": 2, "windows": 2}, window=dict(w, days_steps=[1, 2, 3]))
    with _db(CT) as path:
        with contextlib.closing(sqlite3.connect(path)) as c, c:
            for i, coin in enumerate(("BTC", "ETH")):
                _ins(c, CT, coin, W1, 600, W1 - 598, p=(0.55, 0.55, 0.55), y=(1, 1, i))
            # the second window lands on day 2: the 1-day window is short of two windows, the 2-day one is not
            _ins(c, CT, "BTC", T0 + 86400 + 900, 600, T0 + 86400 + 302, p=(0.55, 0.55, 0.55), y=(1, 1, 1))
            _ins(c, CT, "ETH", T0 + 86400 + 900, 300, T0 + 86400 + 602, p=(0.55, 0.55, 0.55), graded=None)
        real_conn = CT._conn

        class _Spy:
            def __init__(self, c):
                self._c = c

            def execute(self, q, *a):
                seen.append(q)
                return self._c.execute(q, *a)

            def close(self):
                self._c.close()

        saved = CT.lean_reg
        CT.lean_reg = lambda: small
        CT._conn = lambda *a, **k: _Spy(real_conn(*a, **k))
        try:
            end2 = T0 + 2 * 86400
            early = CT.lean_test(now=end2 + 21600 - 1)
            n_early = len(seen)
            pend = CT.lean_test(now=end2 + 21600 + 1)
            with contextlib.closing(sqlite3.connect(path)) as c, c:
                c.execute(f"UPDATE {CT.PRED_TABLE} SET graded = 1, y1 = 0, y3 = 0, y5 = 0 WHERE graded IS NULL")
            n_pend = len(seen)
            done = CT.lean_test(now=end2 + 21600 + 1)
        finally:
            CT.lean_reg, CT._conn = saved, real_conn
    names_y = [q for q in seen[:n_pend] if any(f"y{h}" in q for h in (1, 3, 5))]
    ck("LN4 sealed means sealed: before the read date, and while a forecast of the window is still ungraded, the "
       "background owner runs no statement that names an outcome column and files counts only; the window's end is "
       "the first registered length at which every horizon has its minimum, by counts alone (a 1-day window short "
       "of two windows runs to 2 days); after the date with nothing pending the sums appear, and they are final",
       early["sealed"] and "sums" not in early and early["end_ts"] == end2 and early["counts"]["1"] == {"windows": 2, "forecasts": 4}
       and pend["sealed"] and pend["pending"] == 1 and "sums" not in pend and not names_y and n_early > 0
       and not done["sealed"] and done["sums"]["1"]["band"][:3] == [2, 4, 3] and done["sums"]["5"]["band"][:3] == [2, 4, 2]
       and done["not_before_ts"] == end2 + 21600 and done["path_sig_ok"]
       and not any(f"y{h}" in CT.lean_sql(h, 300, 1000, False) for h in (1, 3, 5))
       and all(f"y{h}" in CT.lean_sql(h, 300, 1000, True) for h in (1, 3, 5)), f"{early} {pend} {names_y[:1]}")

    # ---- LN5 ---------------------------------------------------------------------------------------------
    end = T0 + 28 * 86400
    good = {"id": reg["id"], "start_ts": T0, "end_ts": end, "band_bp": [300, 1000], "pending": 0, "sealed": False,
            "path_sig": reg["path_sig"], "sums": {}}
    nb = end + 21600
    ref = lambda lean, **k: R.refusal(lean, reg, **dict({"now": nb + 1, "dirty": False, "already": False}, **k))  # noqa: E731
    ck("LN5 the read refuses before its date, a second time, from a dirty tree, with a forecast pending, without sums, "
       "off a window that is not a registered length or start, and off a record the server summed with different "
       "functions; given all of it, it runs",
       ref(good) is None and "sealed" in ref(good, now=nb - 1) and "already read" in ref(good, already=True)
       and "uncommitted" in ref(good, dirty=True) and "ungraded" in ref(dict(good, pending=2))
       and "no sums" in ref(dict(good, sealed=True)) and "registered lengths" in ref(dict(good, end_ts=end + 86400))
       and "window start" in ref(dict(good, start_ts=T0 - 900, end_ts=end - 900))
       and "different functions" in ref(dict(good, path_sig="0" * 64)) and "no lean block" in ref(None)
       and ref(dict(good, end_ts=T0 + 56 * 86400), now=T0 + 56 * 86400 + 21601) is None
       and "REFUSED" in inspect.getsource(R.main) and "os.path.exists(OUT)" in inspect.getsource(R.refusal),
       str(ref(good)))

    def sums(g, n, rate):
        # g windows of n/g forecasts each, fully tied: a share `rate` of the windows all hit, the rest all miss
        per = n // g
        hitw = int(round(g * rate))
        return [g, g * per, hitw * per, g * per * per, hitw * per * per, hitw * per * per]
    blank = {"below": [0] * 6, "above": [0] * 6, "by_coin": {}}
    v = R.verdict({"1": dict(blank, band=sums(1000, 2000, 0.54)), "3": dict(blank, band=sums(1000, 2000, 0.52)),
                   "5": dict(blank, band=sums(999, 3996, 0.60))}, reg)
    z1 = v["1"]["band"]["z"]
    se1 = math.sqrt(1000 / 999 * (540 * (2 - 0.54 * 2) ** 2 + 460 * (0.54 * 2) ** 2) / 2000 ** 2)
    ck("LN5b the verdict is the rule's: a horizon passes only when its band rate clears 50% by more than 2 SE of the "
       "window-clustered ratio AND it holds 2,000 forecasts in 1,000 windows -- 54% over 1,000 fully tied windows is "
       "z 2.5 (pass), 52% is z 1.3 (not established), 60% over 999 windows is insufficient whatever its z; Holm is "
       "reported beside and decides nothing",
       abs(z1 - 0.04 / se1) < 1e-9 and 2.5 < z1 < 2.6 and v["1"]["passed"] and v["1"]["holm_pass"]
       and not v["3"]["passed"] and v["3"]["verdict"] == "not established" and 1.2 < v["3"]["band"]["z"] < 1.3
       and not v["5"]["passed"] and v["5"]["verdict"].startswith("insufficient") and v["5"]["band"]["z"] > 6
       and R.HOLM_Z == (2.128, 1.960, 1.645), f"{z1} {v['3']['band']} {v['5']['verdict']}")

    # ---- LN6 ---------------------------------------------------------------------------------------------
    regy = {e["id"]: e for e in json.load(open(os.path.join(_ROOT, "research", "data", "research_registry.json")))}
    e = regy.get("crypto_lean_band") or {}
    js = _read("static", "crypto.js")
    appsrc = _read("app.py")
    wf = _read(".github", "workflows", "error-log.yml")
    importers = [f for f in os.listdir(_ROOT) if f.endswith(".py") and "crypto_lean_read" in _read(f)]
    ck("LN6 the research dashboard lists the registration with its script, date and report; the record route and the "
       "error-log workflow carry the lean block (sealed: counts) to sim-history; the tab says a registered test is "
       "running and its read date, and still draws every direction bar uncertain (outlook() has no validated "
       "threshold to read); no app module imports the read script",
       e.get("registration") == "research/data/crypto_lean/prereg.json" and e.get("script") == "research/crypto_lean_read.py"
       and e.get("not_before") == reg["not_before_utc"] and e.get("report") == "research/reports/crypto_lean.md"
       and e.get("result") == "research/data/crypto_lean/read.json"
       and '"lean": s.get("lean")' in appsrc and '"crypto-record:/api/crypto/record"' in wf
       and '"lean": lean_test()' in inspect.getsource(CT.write_summary)
       and "A registered test is running" in js and "L.not_before_ts" in js and "stays uncertain" in js
       and all(x["threshold"] is None for x in unc.values()) and not importers, f"{e} {importers}")
    run_scen(ck)


# ---- SC: the scenarios' live record (2026-12-02) -----------------------------------------------------------
_FEAT = {"m1": 0.4, "m3": -0.8, "m5": 1.1, "m15": -0.3, "acc": 0.2, "rsi": 0.1, "macd": -0.5, "ema_gap": 0.6,
         "px_ema9": -0.2, "vol_reg": 0.3, "vol_z": -0.4, "range_pos": 0.15, "sig": 0.0004}


def run_scen(ck):
    import crypto_terminal as CT
    js = _read("static", "crypto.js")
    T = 1796400000.0 + 900                      # a quarter-hour close
    now = T - 598
    direc = {"as_of": T - 600, "feat": dict(_FEAT), "horizons": {"1": {"p_up": 0.52}, "3": {"p_up": 0.47}, "5": {"p_up": 0.55}},
             "trailing_5m": 1}
    final = {"level": 100.0, "window_low": 99.5, "window_high": 100.4, "null": {"final_low": 0.6, "final_high": 0.3, "touch": 0.5},
             "model": {"final_low": 0.7, "final_high": 0.25, "touch": 0.45}}
    row = {"close_ts": T, "rule": {"strike": 100.2}}

    # ---- SC1 the schema ------------------------------------------------------------------------------------
    with _db(CT) as path:
        with contextlib.closing(sqlite3.connect(path)) as c, c:
            # the table as it was before the scenario columns, with a row in it
            c.execute(f"DROP TABLE {CT.PRED_TABLE}")
            c.execute(f"""CREATE TABLE {CT.PRED_TABLE} (
                coin TEXT NOT NULL, close_ts REAL NOT NULL, look_s INTEGER NOT NULL, as_of REAL NOT NULL,
                logged_ts REAL NOT NULL, level REAL, low REAL, high REAL, strike REAL, trail INTEGER,
                p1 REAL, p3 REAL, p5 REAL, fl_null REAL, fl_model REAL, fh_null REAL, fh_model REAL, tc_null REAL,
                tc_model REAL, y1 INTEGER, y3 INTEGER, y5 INTEGER, y_fl INTEGER, y_fh INTEGER, y_tc INTEGER, graded INTEGER,
                PRIMARY KEY (coin, close_ts, look_s)) WITHOUT ROWID""")
            c.execute(f"INSERT INTO {CT.PRED_TABLE} (coin, close_ts, look_s, as_of, logged_ts, p1) VALUES ('BTC', 1.0, 600, 0.0, 0.5, 0.52)")
        CT.init_db()
        CT.init_db()
        with contextlib.closing(sqlite3.connect(path)) as c:
            cols = [r[1] for r in c.execute(f"PRAGMA table_info({CT.PRED_TABLE})")]
            kept = c.execute(f"SELECT coin, p1, band, ys3 FROM {CT.PRED_TABLE}").fetchall()
            tables = sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'"))
        empty = CT.record_scen()
    ck("SC1 the scenario figures live on the forecast's OWN row: an existing cx_preds table gains the columns in place "
       "(its rows kept, idempotent), no table is added, so the forecasts' row cap (PRED_MAX_ROWS, pruned oldest "
       "first) bounds them too",
       all(col in cols for col, _t in CT.SCEN_COLS) and len(cols) == len(set(cols)) and kept == [("BTC", 0.52, None, None)]
       and tables == sorted([CT.TABLE, CT.PRED_TABLE, CT.BOOK_TABLE]) and CT.PRED_MAX_ROWS == 300_000
       and all(v["n"] == 0 for v in empty.values()), f"{cols} {tables}")

    # ---- SC2 logging ---------------------------------------------------------------------------------------
    sr = CT.scen_row(direc, T)
    O = {x["key"]: x for x in CT.outlook(direc, {"tau_s": 600})["scenarios"]}
    with _db(CT) as path:
        with contextlib.closing(CT._conn()) as c, c:
            alone = CT.log_scen(c, "BTC", 600, row, direc, sr, now)                       # no forecast row yet
            ok = CT.log_pred(c, "BTC", 600, row, direc, final, now) and CT.log_scen(c, "BTC", 600, row, direc, sr, now)
            twice = CT.log_scen(c, "BTC", 600, row, direc, dict(sr, s3u=0.9), now)
            CT.log_pred(c, "ETH", 600, row, direc, final, now)
            late = CT.log_scen(c, "ETH", 600, row, direc, sr, T - 59)                     # inside the settlement window
            ahead = CT.log_scen(c, "ETH", 600, row, dict(direc, as_of=now + 5), sr, now)  # a minute not yet complete
        with contextlib.closing(sqlite3.connect(path)) as c:
            got = c.execute(f"SELECT coin, band, s3u, s3d, s5u, s5d, scu, scd, sc_h FROM {CT.PRED_TABLE} ORDER BY coin").fetchall()
    lt = inspect.getsource(CT.log_tick)
    ck("SC2 what is logged is what the page shows (outlook()'s own figures: at 3 and 5 minutes the moved mass split "
       "evenly, the model's own split to the close), the close horizon counted from the forecast's complete minute "
       "(600 s left = 10 minutes), the band 2 one-minute SDs; written only onto a forecast row log_pred wrote, once, "
       "and refused like it inside the settlement window or from a minute not yet complete; a scenario error costs "
       "the forecast nothing (computed before the transaction, ledgered CRYPTO-scen)",
       sr["band"] == 2 * _FEAT["sig"] and sr["sc_h"] == 10 and (sr["s3u"], sr["s3d"]) == (O["3"]["up"], O["3"]["down"])
       and (sr["scu"], sr["scd"]) == (O["close"]["up"], O["close"]["down"]) and sr["s3u"] == sr["s3d"] and sr["s5u"] == sr["s5d"]
       and sr["scu"] != sr["scd"] and O["3"]["source"] == "validated"
       and not alone and ok and not twice and not late and not ahead
       and got == [("BTC", sr["band"], sr["s3u"], sr["s3d"], sr["s5u"], sr["s5d"], sr["scu"], sr["scd"], 10),
                   ("ETH", None, None, None, None, None, None, None, None)]
       and CT.scen_row({"as_of": 1.0, "feat": None}, T) is None and CT.scen_row(dict(direc, as_of=T - 1200), T)["scu"] is None
       and "log_pred(c, coin, cp15, rows[0][2], pred[0], pred[1], now):" in lt and 'errlog.note("CRYPTO-scen"' in lt
       and lt.index("scen_row(") < lt.index("with _db_lock"), f"{sr} {got} {alone} {ok} {twice} {late} {ahead}")

    # ---- SC3 the label -------------------------------------------------------------------------------------
    A, d = 1000.0 * 60, 0.001
    up, dn = 100.0 * math.exp(d), 100.0 * math.exp(-d)
    bars = {int(A + 120): (0, 0, up), int(A + 240): (0, 0, dn), int(A + 540): (0, 0, 100.05)}
    lab = CT.label_scen(bars, A, 100.0, d, 10)
    inside = CT.label_scen({int(A + 120): (0, 0, up - 1e-9), int(A + 240): (0, 0, dn + 1e-9)}, A, 100.0, d, None)
    ck("SC3 the outcome is the research's definition (crypto_scenarios.py A): r = ln(close h minutes on / level), UP "
       "(2) if r >= d, DOWN (0) if r <= -d, else SIDEWAYS (1), d the logged 2-SD band; the bar read is the one ENDING "
       "h minutes after the forecast's minute (3 min: the bar starting at +120 s; the close: +60 x (h - 1)); a "
       "missing bar or a row without a band has no outcome",
       lab == {"ys3": 2, "ys5": 0, "ysc": 1} and inside == {"ys3": 1, "ys5": 1, "ysc": None}
       and CT.label_scen(bars, A, 100.0, None, 10) == {"ys3": None, "ys5": None, "ysc": None}
       and abs(CT.scen_null_up(3) - (1 - CT._phi(2.0 / (CT.VOL_MULT * math.sqrt(3))))) < 1e-15, f"{lab} {inside}")

    # ---- SC4 grading and SC5 the record --------------------------------------------------------------------
    calls = []
    sink = []
    T2 = T + 900
    with _db(CT) as path:
        with contextlib.closing(CT._conn()) as c, c:
            for coin, cl, lk in (("BTC", T, 600), ("ETH", T, 600), ("BTC", T2, 300)):
                dd = dict(direc, as_of=cl - lk)
                r_ = dict(row, close_ts=cl)
                CT.log_pred(c, coin, lk, r_, dd, final, cl - lk + 2)
                CT.log_scen(c, coin, lk, r_, dd, CT.scen_row(dd, cl), cl - lk + 2)
            # a forecast from before the scenario columns: graded, never in the scenario record
            CT.log_pred(c, "SOL", 600, row, direc, final, now)

        def bars_for(coin, t0, t1):
            calls.append(coin)
            out = {int(t): (100.3, 99.8, 100.0) for t in range(int(T - 600), int(T2 + 300), 60)}
            if coin == "BTC":
                out[int(T - 600 + 120)] = (100.3, 99.8, 100.0 * math.exp(0.0009))       # 3 min: up for window 1
                out[int(T - 60)] = (100.3, 99.8, 100.0 * math.exp(-0.002))              # the close of window 1: down
            return out
        real = CT._conn
        with _patched(CT, "_candles_between", bars_for):
            early = CT.grade_preds(T + 284)
            g1 = CT.grade_preds(T + 286)
            n_calls = len(calls)
            g2 = CT.grade_preds(T2 + 286)
        with _patched(CT, "_conn", lambda **kw: _CountConn(real(**kw), sink)):
            rs = CT.record_scen()
        with contextlib.closing(sqlite3.connect(path)) as c:
            ys = c.execute(f"SELECT coin, close_ts, ys3, ys5, ysc, graded FROM {CT.PRED_TABLE} ORDER BY close_ts, coin").fetchall()
        CT.write_summary()
        summ = CT.summary()
    srow = CT.scen_row(direc, T)
    cl = lambda x: min(max(x, 0.0001), 0.9999)                                     # noqa: E731

    def ll(pu, pd, y):
        return -math.log(cl({2: pu, 0: pd, 1: 1 - pu - pd}[y]))
    nu3 = round(CT.scen_null_up(3), 6)
    # 3 minutes: window 1 holds BTC (up) and ETH (sideways), window 2 BTC (sideways); every row says the same
    d_up = ll(srow["s3u"], srow["s3d"], 2) - ll(nu3, nu3, 2)
    d_sd = ll(srow["s3u"], srow["s3d"], 1) - ll(nu3, nu3, 1)
    m3 = (d_up + 2 * d_sd) / 3
    se3 = math.sqrt(2 / 1 * ((d_up + d_sd - 2 * m3) ** 2 + (d_sd - m3) ** 2)) / 3
    nuc = round(CT.scen_null_up(10), 6)
    s2 = CT.scen_row(dict(direc, as_of=T2 - 300), T2)                              # window 2's row: 5 minutes left
    nu5 = round(CT.scen_null_up(5), 6)
    mc = (ll(srow["scu"], srow["scd"], 0) - ll(nuc, nuc, 0) + ll(srow["scu"], srow["scd"], 1) - ll(nuc, nuc, 1)
          + ll(s2["scu"], s2["scd"], 1) - ll(nu5, nu5, 1)) / 3
    gsrc = inspect.getsource(CT.grade_preds)
    ck("SC4 a forecast is graded only once every bar its labels read has ENDED: the latest is the 60-second look's "
       "5-minute bar, which ends 240 s after the close, and Coinbase answers a minute in progress with its price so "
       "far -- so nothing is graded before the close + 285 s (the loop's first wake after a close is +300 s); the "
       "scenario outcomes are written in the same pass off the same candle read (one a coin)",
       CT.PRED_GRADE_AFTER_S == 285 and early == 0 and g1 == 3 and n_calls == 3 and g2 == 1
       and "now - PRED_GRADE_AFTER_S" in gsrc and gsrc.count("_candles_between(") == 1
       and ys == [("BTC", T, 2, 1, 0, 1), ("ETH", T, 1, 1, 1, 1), ("SOL", T, None, None, None, 1), ("BTC", T2, 1, 1, 1, 1)],
       f"{early} {g1} {n_calls} {g2} {ys}")
    ck("SC5 the scenarios' record is SQL sums, one row a horizon (the per-window GROUP BY never leaves SQLite): the "
       "three-class log loss of the page's figures minus the walk's null's on the same row, its SE the ratio "
       "estimator's clustered by 15-minute window across coins, what was said against what happened; a forecast "
       "logged without scenario figures is not in it; the background owner files it in the summary the page reads",
       rs["3"]["n"] == 3 and rs["3"]["windows"] == 2 and abs(rs["3"]["diff_nats"] - round(m3, 5)) < 1e-9
       and abs(rs["3"]["se"] - round(se3, 5)) < 1e-9 and rs["3"]["happened"] == [0.3333, 0.6667, 0.0]
       and abs(rs["3"]["said"][0] - srow["s3u"]) < 1e-4
       and rs["close"]["n"] == 3 and rs["close"]["happened"] == [0.0, 0.6667, 0.3333]
       and rs["5"]["n"] == 3 and rs["5"]["happened"] == [0.0, 1.0, 0.0]
       and abs(rs["close"]["diff_nats"] - round(mc, 5)) < 1e-9 and s2["sc_h"] == 5
       and max(c.n for c in sink) == 1 and len(sink) == 3 and ".fetchall(" not in inspect.getsource(CT)
       and summ.get("scen") == rs and '"scen": record_scen()' in inspect.getsource(CT.write_summary),
       f"{rs} {m3} {se3}")
    appsrc = _read("app.py")
    ck("SC6 the tab shows the scenarios' record with the forecasts, apart from any money record: said against "
       "happened and millinats against the walk's null, over forecasts and windows; the record route carries it",
       '"scen": s.get("scen")' in appsrc and "predsHtml(x.preds, x.book, x.scen)" in js
       and "up / sideways / down, " in js and '" forecasts in " + h(x.windows) + " windows"' in js
       and "Said \" + three(x.said)" in js and "function predsHtml(P, B, S)" in js)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
