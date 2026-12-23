"""Guards for the registered back-to-back minutes read (2026-12-23; section B2; research/reports/nba_b2b.md).

  B21  the rule is frozen (the report's block hashes to the script's), the shift is the registered one, and a second read
       is refused
  B22  the stored read's verdict is the rule applied to its own figures; it FAILED, so nothing in production imports it

    python3 tests/guards_auto_nba_b2b.py      # exits 1 on any failed check
"""
import glob
import json
import os
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def run(check):
    from research import nba_b2b_read as R
    with open(R.OUT, encoding="utf-8") as fh:
        d = json.load(fh)
    try:
        R.main(["read", "/nonexistent"])
        again = "read twice"
    except SystemExit as e:
        again = str(e)
    got = [round(R.shift(y), 3) for y in (10, 26, 35, 40, 48)]
    check("B21 the back-to-back rule is frozen, its shift is the registered one, and it is never read twice",
          R.prereg_hash() == R.PREREG_SHA256 == d["rule_sha256"] and got == [0, 0, -1.332, -2.072, -2.072]
          and "has been read" in again, f"{got} {again}")
    prod = [os.path.basename(p) for p in glob.glob(os.path.join(_ROOT, "*.py"))
            if "nba_b2b" in open(p, encoding="utf-8").read()]
    check("B22 the stored verdict is the rule on its own figures (FAIL), and nothing in production imports the candidate",
          R.decide(d) == d["rule"] and d["rule"]["verdict"] == "FAIL" and not prod, f"{d['rule']} {prod}")


if __name__ == "__main__":
    bad = []

    def _check(name, ok, detail=""):
        print(("  ok  " if ok else "FAIL  ") + name + ("" if ok else f"  [{detail}]"))
        if not ok:
            bad.append(name)
    run(_check)
    sys.exit(1 if bad else 0)
