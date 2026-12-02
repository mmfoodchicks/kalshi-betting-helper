"""THE REGISTERED READ of the slate-sim prop recalibration
(research/data/nfl_slate_prop_recal/prereg.json; protocol
research/reports/nfl_slate_prop_recal.md). Run ONCE, from a clean tree, on or
after its date. It refuses:

  * before NOT_BEFORE (2027-01-06 00:00 UTC), and before the last logged test
    game's kickoff + SETTLE_S (4 h of game + 48 h), whichever is later;
  * any props week before FIRST_WEEK (13 in the props files' own numbering,
    which is ESPN's: the week whose first game kicks off 2026-12-04 01:15 UTC)
    and any game that kicked off before CUT_TS -- development weeks are never
    scored here;
  * without the last test week's log (week 18);
  * when a pinned file (the candidate, its coefficients, the loader/grader,
    this script) differs from the sha256 the registration holds;
  * when a result is already committed (the read is read once).

THE PRIMARY (the only thing that decides): over the CLOSE sighting of every
graded Rec Yds / Receptions / TD rung of the test weeks, each rung weighted
1 / (rungs of its game x player x stat ladder), the weighted mean of
(log loss of the raw sim figure - log loss of the recalibrated figure) and its
SE clustered by game (nfl_slate_prop_recal.score). PASS = gain > 0 and
gain / SE > 2 on at least MIN_GAMES games. Under MIN_GAMES the read is
INSUFFICIENT (not a fail, not a pass; a new registration would be needed).

Secondary, deciding nothing: each stat alone, each week alone, the
recalibrated figure against Kalshi's mid, the raw sim against Kalshi's mid.

Usage, after `git fetch origin sim-history`:
    python3 research/live_audit_2026_12/fetch.py <dir>
    python3 research/live_audit_2026_12/fetch_outcomes.py <outcomes.json> 13 18
    python3 research/nfl_slate_prop_recal_read.py <dir> <outcomes.json>
"""
import calendar
import json
import os
import re
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _HERE)
import nfl_slate_prop_recal as C  # noqa: E402

PREREG = os.path.join(C.DATA, "prereg.json")
RESULT = os.path.join(C.DATA, "read.json")
FIRST_WEEK, LAST_WEEK = 13, 18
TEST_WEEKS = tuple("%02d" % w for w in range(FIRST_WEEK, LAST_WEEK + 1))
CUT_TS = calendar.timegm((2026, 12, 4, 0, 0, 0))          # no game before this is ever scored
NOT_BEFORE = calendar.timegm((2027, 1, 6, 0, 0, 0))
SETTLE_S = 52 * 3600                                       # kickoff + 4 h of game + 48 h
MIN_GAMES = 60
Z_PASS = 2.0
PINNED = ("research/nfl_slate_prop_recal.py", "research/data/nfl_slate_prop_recal/coefs.json",
          "research/live_audit_2026_12/nfl_drift.py", "research/live_audit_2026_12/fetch_outcomes.py",
          "research/nfl_slate_prop_recal_read.py")


class Refused(Exception):
    pass


def check_pins(prereg):
    bad = [p for p in PINNED if C.sha256(os.path.join(_ROOT, p)) != (prereg.get("pins") or {}).get(p)]
    if bad:
        raise Refused("pinned file(s) differ from the registration: %s -- run from the registration's tree" % bad)


def check_weeks(weeks):
    """Only test weeks may be scored."""
    early = [w for w in weeks if int(w) < FIRST_WEEK or int(w) > LAST_WEEK]
    if early:
        raise Refused("week(s) %s are outside the registered window %d-%d" % (early, FIRST_WEEK, LAST_WEEK))


def check_date(now, last_kick):
    need = max(NOT_BEFORE, (last_kick or 0) + SETTLE_S)
    if now < need:
        raise Refused("not before %s UTC (now %s)" % (time.strftime("%Y-%m-%d %H:%M", time.gmtime(need)),
                                                     time.strftime("%Y-%m-%d %H:%M", time.gmtime(now))))


def test_logs(props_dir):
    """{week: props payload} for the test weeks present; refuses a game before the cut."""
    logs = {}
    for fn in sorted(os.listdir(props_dir)):
        m = re.match(r"nfl_props_2026_w(\d\d)\.json$", fn)
        if not m or m.group(1) not in TEST_WEEKS:
            continue
        p = json.load(open(os.path.join(props_dir, fn)))
        for suf, g in list((p.get("model") or {}).items()) + list((p.get("games") or {}).items()):
            k = g.get("kickoff")
            if k and k < CUT_TS:
                raise Refused("week %s game %s kicked off before the registration's cut" % (m.group(1), suf))
        logs[m.group(1)] = p
    return logs


def read(props_dir, outcomes_path, now=None, out=None, pins=True):
    now = time.time() if now is None else float(now)
    out = RESULT if out is None else out
    prereg = json.load(open(PREREG))
    if pins:
        check_pins(prereg)
    if os.path.exists(out):
        raise Refused("already read: %s exists" % out)
    logs = test_logs(props_dir)
    if TEST_WEEKS[-1] not in logs:
        raise Refused("week %s's props log is not in %s" % (TEST_WEEKS[-1], props_dir))
    kicks = [g.get("kickoff") for p in logs.values() for g in (p.get("games") or {}).values() if g.get("kickoff")]
    check_date(now, max(kicks) if kicks else None)
    outcomes = json.load(open(outcomes_path))
    coefs = json.load(open(C.COEFS))["stats"]
    rows, skipped = C.close_rows(props_dir, outcomes, TEST_WEEKS)
    check_weeks(sorted({x["week"] for x in rows}))
    primary = C.score(rows, coefs)
    games = primary.get("games", 0)
    if games < MIN_GAMES:
        verdict = "insufficient"
    else:
        verdict = "pass" if (primary["gain"] > 0 and primary["z"] is not None and primary["z"] > Z_PASS) else "not passed"
    res = {"registration": "research/data/nfl_slate_prop_recal/prereg.json", "read_utc": time.strftime(
               "%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
           "weeks_logged": sorted(logs), "weeks_missing": [w for w in TEST_WEEKS if w not in logs],
           "primary": primary, "verdict": verdict, "min_games": MIN_GAMES, "z_pass": Z_PASS,
           "secondary": {
               "by_stat": {t: {"vs_raw": C.score([x for x in rows if x["type"] == t], coefs),
                               "recal_vs_kalshi": C.score([x for x in rows if x["type"] == t], coefs, ref="kalshi"),
                               "raw_vs_kalshi": C.score([x for x in rows if x["type"] == t], {}, ref="kalshi")}
                           for t in C.STATS},
               "by_week": {w: C.score([x for x in rows if x["week"] == w], coefs) for w in sorted(logs)},
               "recal_vs_kalshi": C.score(rows, coefs, ref="kalshi"),
               "raw_vs_kalshi": C.score(rows, {}, ref="kalshi")},
           "skipped": dict(skipped),
           "inputs_sha256": dict({"outcomes": C.sha256(outcomes_path)},
                                 **{"nfl_props_2026_w%s.json" % w: C.sha256(os.path.join(
                                     props_dir, "nfl_props_2026_w%s.json" % w)) for w in sorted(logs)}),
           "note": "a pass changes nothing by itself: shipping needs the owner's sign-off (the protocol's section 7)"}
    with open(out, "w") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return res


if __name__ == "__main__":
    try:
        r = read(sys.argv[1], sys.argv[2])
    except Refused as e:
        print("REFUSED:", e)
        sys.exit(2)
    print(json.dumps({k: r[k] for k in ("primary", "verdict", "weeks_logged", "weeks_missing")}, indent=1))
