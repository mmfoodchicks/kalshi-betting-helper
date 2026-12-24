"""Guards for the registered starting-five read (2026-12-24; section SR; research/reports/nba_starters.md).

  SR1  the rule is frozen (the report's block hashes to the script's), `moved` is the registered one, a side without
       exactly five flagged starters is left alone, and a second read is refused
  SR2  the stored read's verdict is the rule applied to its own figures, and nothing in production imports the
       candidate (the build holds its OWN copy of the move, equal to this one: tests/guards_auto_nba_five.py FV2)

    python3 tests/guards_auto_nba_starters.py      # exits 1 on any failed check
"""
import glob
import json
import os
import re
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

VERDICT = "PASS"


def run(check):
    from research import nba_starter_read as R
    with open(R.OUT, encoding="utf-8") as fh:
        d = json.load(fh)
    try:
        R.main(["read", "/nonexistent"])
        again = "read twice"
    except SystemExit as e:
        again = str(e)
    got = [round(R.moved(*x), 3) for x in ((15, .1, True), (30, .9, True), (20, .8, False), (3, 1.0, False), (12, 0.0, True))]
    man = lambda st: {"act": {"starter": st}}
    fives = [R.five({"men": [man(1)] * 5 + [man(0)] * 7}), R.five({"men": [man(1)] * 4 + [man(0)] * 8}),
             R.five({"men": [man(1)] * 6 + [man(0)] * 6})]
    check("SR1 the starting-five rule is frozen, its move is the registered one, only a side with exactly five flagged "
          "starters is touched, and it is never read twice",
          R.prereg_hash() == R.PREREG_SHA256 == d["rule_sha256"] and got == [22.277, 30.0, 15.6, 1.0, 21.6]
          and fives == [True, False, False] and "has been read" in again
          and (d["TARGET"], d["UP"], d["UP_ST"], d["DOWN"], d["worlds"]) == (R.TARGET, R.UP, R.UP_ST, R.DOWN, R.WORLDS),
          f"{got} {fives} {again}")
    # a production module may NAME the read (the build's comments say where its rule came from); none may import it
    prod = [os.path.basename(p) for p in glob.glob(os.path.join(_ROOT, "*.py"))
            if re.search(r"^\s*(?:from|import)\s[^#\n]*nba_starter", open(p, encoding="utf-8").read(), re.M)
            or re.search(r"import_module\([^)]*nba_starter|__import__\([^)]*nba_starter",
                         open(p, encoding="utf-8").read())]
    tails = d["tails_below_p10_above_p90"]
    flip = dict(d, points_everyone=dict(d["points_everyone"], z=1.9))
    wide = dict(d, tails_below_p10_above_p90=dict(tails, new=[0.2, tails["new"][1]]))
    check(f"SR2 the stored verdict is the rule on its own figures ({VERDICT}), a criterion that fails fails the rule, and "
          "nothing in production imports the candidate",
          R.decide(d) == d["rule"] and d["rule"]["verdict"] == VERDICT and R.decide(flip)["verdict"] == "FAIL"
          and R.decide(wide)["verdict"] == "FAIL" and not prod, f"{d['rule']} {prod}")


if __name__ == "__main__":
    bad = []

    def _check(name, ok, detail=""):
        print(("  ok  " if ok else "FAIL  ") + name + ("" if ok else f"  [{detail}]"))
        if not ok:
            bad.append(name)
    run(_check)
    print(f"{2 - len(bad)} passed, {len(bad)} failed")
    sys.exit(1 if bad else 0)
