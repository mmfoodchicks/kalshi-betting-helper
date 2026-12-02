"""The registered read of the crypto terminal's direction-lean test (registered 2026-12-02).

The question. The direction bars at 1, 3 and 5 minutes read "Direction uncertain": the first rule
(research/crypto_scenarios.py, part B) asked from which lean size EVERY larger lean beat a coin flip by 2 SE on
development, and the rare largest leans failed it (|p - 0.5| >= 0.10: 48.6% at 3 minutes over 247 rows), so no
threshold existed. The same development bins showed the leans between 0.03 and 0.10 (a 53-60% reading) picking
the side 53.8-56.0% of the time. Those minutes are SEEN. This is the question they suggested, asked of minutes
nobody has read: does a lean inside that capped band pick the side more often than a coin?

THE RULE is research/data/crypto_lean/prereg.json, committed with this file BEFORE any row it reads existed.
This docstring describes it; the file decides.

  Data: the server's cx_preds rows only (crypto_terminal.log_pred: p1 / p3 / p5 = P(up) at 1 / 3 / 5 minutes from
    the last COMPLETE minute, logged at the 15-minute looks 60 s or more before the close; y1 / y3 / y5 graded
    off Coinbase's one-minute candles by crypto_terminal.label_pred). A row counts only when its 15-minute window
    OPENED at or after the registration time and it was logged after it. Every earlier row is refused in the SQL
    (crypto_terminal.lean_sql) and nothing here can widen that.
  Band: 0.03 <= |p - 0.5| < 0.10 on the logged four-decimal p (whole 1/10,000ths: 300 <= gap < 1000).
  Hit: the favoured side (up when p > 0.5) is the side the price ended on; a tie or a missing bar (y NULL) is
    not a forecast with an outcome and is left out, as the development bins left them out.
  Statistic, per horizon: R = hits / forecasts in the band, its SE the ratio estimator's clustered by 15-minute
    WINDOW across coins (five coins and four looks of one window are one cluster: they move together and their
    horizons overlap): Var(R) = G/(G-1) x sum_g (k_g - R n_g)^2 / N^2. z = (R - 0.5) / SE.
  Criterion: a horizon PASSES when z > 2.0 and it has the minimum forecasts and windows. Each horizon is judged
    alone (three one-sided looks at 2 SE: at most 6.8% family-wise under the global null); Holm's verdict at a
    family-wise one-sided 5% is reported beside it and decides nothing.
  Window: 28 days from the registration time; if any horizon is short of the minimum at 28 days the window runs
    to 35, 42, 49 or 56 days -- chosen by COUNTS of forecasts alone, never an outcome. Read once, not before the
    window's end + 6 hours, with no forecast of the window still ungraded.
  A pass changes one thing: that horizon's bar may show the lean's side when the live reading is inside the band,
    labelled with THIS read's hit rate and interval (never p itself); outside the band, and at every horizon that
    did not pass, the bar stays "Direction uncertain". A fail is "not established", never "no skill".
  Reported, deciding nothing: the leans below and above the band, and the band by coin.

    python3 research/crypto_lean_read.py status --record crypto-record-latest.json   # counts only, any time
    python3 research/crypto_lean_read.py read --record crypto-record-latest.json     # once, after the read date
    python3 research/crypto_lean_read.py read --db /path/to/crypto_record.db         # the same, off a copy of the file

`--record` is the server's own summary (/api/crypto/record, pulled to sim-history as errors/crypto-record-latest.json
by the error-log workflow): its "lean" block holds the sums the server computed with the SAME statement, and only
after the read date. Stdlib only.
"""
import contextlib
import hashlib
import json
import math
import os
import sqlite3
import subprocess
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(_HERE, "..")
sys.path.insert(0, ROOT)
REG = os.path.join(_HERE, "data", "crypto_lean", "prereg.json")
OUT = os.path.join(_HERE, "data", "crypto_lean", "read.json")
HOLM_Z = (2.128, 1.960, 1.645)          # one-sided, family-wise 5% over three horizons (Phi^-1 of 1 - .05/3, /2, /1)


def prereg():
    with open(REG, encoding="utf-8") as fh:
        return json.load(fh)


def _sha(rel):
    with open(os.path.join(ROOT, rel), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def ratio(s):
    """(R, SE, z vs 0.5) from one horizon's sums [G, N, K, sum n^2, sum nk, sum k^2]; None under two windows."""
    g, n, k, snn, snk, skk = s
    if not n or g < 2:
        return None
    r = k / n
    var = g / (g - 1.0) * max(0.0, skk - 2 * r * snk + r * r * snn) / (n * n)
    se = math.sqrt(var)
    return {"windows": g, "forecasts": n, "hits": k, "rate": r, "se": se, "z": (r - 0.5) / se if se > 0 else None}


def verdict(sums, reg):
    """The registered decision from the sums alone."""
    m, zmin = reg["minimum"], reg["criterion"]["z_min"]
    out = {}
    for h in reg["horizons_min"]:
        row = sums[str(h)]
        b = ratio(row["band"])
        enough = bool(b and b["forecasts"] >= m["forecasts"] and b["windows"] >= m["windows"])
        out[str(h)] = {"band": b, "enough": enough,
                       "passed": bool(enough and b["z"] is not None and b["z"] > zmin),
                       "verdict": ("insufficient: under the registered minimum" if not enough else
                                   "PASS: the capped lean beat a coin flip by more than 2 SE" if b["z"] is not None
                                   and b["z"] > zmin else "not established"),
                       "below_band": ratio(row["below"]), "above_band": ratio(row["above"]),
                       "by_coin": {c: ratio(v) for c, v in row["by_coin"].items()}}
    # Holm, reported beside (decides nothing): the largest z against the strictest threshold, stop at the first miss
    order = sorted((h for h in out if out[h]["enough"] and out[h]["band"]["z"] is not None),
                   key=lambda h: -out[h]["band"]["z"])
    alive = True
    for i, h in enumerate(order):
        alive = alive and out[h]["band"]["z"] > HOLM_Z[i]
        out[h]["holm_pass"] = alive
    return out


def power(reg):
    """What the registration states about power, recomputed: at the development band rate, the chance z > 2 when
    the SE is the WORST the minimum allows (every forecast of a window perfectly tied: n_eff = windows) and at
    the expected window count. A normal approximation, an estimate -- the live design effect is not known."""
    phi = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))                 # noqa: E731
    out = {}
    for h, d in reg["development"]["band"].items():
        eff = d["hit"] - 0.5
        row = {}
        for lab, g in (("at_minimum_windows", reg["minimum"]["windows"]), ("at_expected_windows", reg["power"]["expected_windows"])):
            se = 0.5 / math.sqrt(g)
            row[lab] = {"full": round(phi(eff / se - 2.0), 3), "half": round(phi(0.5 * eff / se - 2.0), 3)}
        out[h] = row
    return out


def _dirty():
    try:
        r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True,
                           text=True, timeout=30)
        return bool(r.stdout.strip()) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def refusal(lean, reg, now=None, dirty=None, already=None):
    """Why the read may not run, or None. `lean` is the server's block (or the one built from a db copy)."""
    import crypto_terminal as CT
    now = time.time() if now is None else now
    already = os.path.exists(OUT) if already is None else already
    dirty = _dirty() if dirty is None else dirty
    if already:
        return "already read: research/data/crypto_lean/read.json exists (the read is once)"
    if dirty:
        return "the working tree has uncommitted changes to tracked files"
    for rel, want in reg["frozen_sha256"].items():
        if _sha(rel) != want:
            return f"{rel} is not the file that was registered"
    if CT.lean_path_sig() != reg["path_sig"]:
        return "crypto_terminal's forecast / label / read functions are not the registered ones (run from the registration's tree)"
    if not lean or lean.get("id") != reg["id"]:
        return "no lean block for this registration in the record"
    if "end_ts" not in lean:
        return "the record's lean block carries no window (no forecast table yet)"
    if lean.get("start_ts") != reg["window"]["start_ts"] or lean.get("band_bp") != reg["band_bp"]:
        return "the record's window start or band is not the registered one"
    if lean.get("path_sig") != reg["path_sig"]:
        return "the server logged or summed with different functions than the registered ones"
    if (lean["end_ts"] - lean["start_ts"]) / 86400.0 not in reg["window"]["days_steps"]:
        return "the record's window is not one of the registered lengths"
    if now < lean["end_ts"] + reg["window"]["read_after_end_s"]:
        return "sealed: not before " + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(lean["end_ts"] + reg["window"]["read_after_end_s"]))
    if lean.get("pending"):
        return f"{lean['pending']} forecast(s) of the window are still ungraded"
    if lean.get("sealed") or "sums" not in lean:
        return "the record carries no sums (it was written before the read date): pull it again"
    return None


def from_db(path, reg, now=None):
    """The server's lean block rebuilt from a copy of crypto_record.db with the server's own function."""
    import crypto_terminal as CT
    old = os.environ.get("CRYPTO_DB")
    os.environ["CRYPTO_DB"] = path
    try:
        with contextlib.closing(sqlite3.connect(path)) as c:
            c.execute(f"SELECT 1 FROM {CT.PRED_TABLE} LIMIT 1")
        with _reg_as(CT, reg):
            return CT.lean_test(now)
    finally:
        if old is None:
            os.environ.pop("CRYPTO_DB", None)
        else:
            os.environ["CRYPTO_DB"] = old


@contextlib.contextmanager
def _reg_as(CT, reg):
    saved = CT.lean_reg
    CT.lean_reg = lambda: reg
    try:
        yield
    finally:
        CT.lean_reg = saved


def _lean(args, reg):
    if "--db" in args:
        return from_db(args[args.index("--db") + 1], reg)
    with open(args[args.index("--record") + 1], encoding="utf-8") as fh:
        return (json.load(fh) or {}).get("lean")


def main(argv):
    reg = prereg()
    if len(argv) < 3 or argv[0] not in ("status", "read") or argv[1] not in ("--db", "--record"):
        print(__doc__)
        return 2
    lean = _lean(argv[1:], reg)
    if argv[0] == "status":
        # counts only: never an outcome, whatever the date
        print(json.dumps({k: (lean or {}).get(k) for k in ("id", "start_ts", "end_ts", "not_before_ts", "counts",
                                                           "pending", "sealed", "path_sig_ok")}, indent=1))
        return 0
    why = refusal(lean, reg)
    if why:
        print("REFUSED: " + why)
        return 1
    res = {"id": reg["id"], "read_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "window": {"start_ts": lean["start_ts"], "end_ts": lean["end_ts"]}, "band_bp": reg["band_bp"],
           "prereg_sha256": hashlib.sha256(open(REG, "rb").read()).hexdigest(), "sums": lean["sums"],
           "horizons": verdict(lean["sums"], reg)}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    for h, v in res["horizons"].items():
        b = v["band"] or {}
        print(f"{h} min: {v['verdict']}" + (f" -- {b['hits']}/{b['forecasts']} = {100 * b['rate']:.2f}% +/- "
                                             f"{100 * b['se']:.2f} over {b['windows']} windows, z {b['z']:.2f}" if b else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
