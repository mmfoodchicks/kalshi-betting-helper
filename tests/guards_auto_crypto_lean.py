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


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
