"""Guards for the registered test of the slate sim's prop recalibration (2026-12-02;
research/nfl_slate_prop_recal.py, research/nfl_slate_prop_recal_read.py,
research/data/nfl_slate_prop_recal/, research/reports/nfl_slate_prop_recal.md). What each proves:

  * SPR1 the registration is the file that was registered (its sha256 pinned HERE), and the five files it pins --
    the candidate, its coefficients, the loader/grader, the outcomes fetcher, the read -- are unchanged;
  * SPR2 registered before the first game of its window; the window is prospective (week 13 on, no game before
    the cut) and rushing and passing yards are not in the candidate (N2 owns the rushing shape);
  * SPR3 the candidate is the registered formula with the registered coefficients, and leaves other types alone;
  * SPR4 the statistic: the ladder-weighted paired log-loss gain and its game-clustered ratio SE, by hand;
  * SPR5 the read refuses before its date, before the last game has settled, without week 18, on a development
    week, on a game before the cut, on a changed pinned file and on a second run -- and runs end to end on a
    synthetic window;
  * SPR6 production is untouched (no app module names the candidate) and the research registry lists it.

Pure standard library: runs on CI's runner.

    python3 tests/guards_auto_slate_prop_recal.py       # exits 1 on any failed check
"""
import calendar
import glob
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "research"))
_D = os.path.join(_ROOT, "research", "data", "nfl_slate_prop_recal")
# the registration itself: editing prereg.json after 2026-12-02 fails here
_PREREG_SHA = "2e57ea2c7aec44f113eab845f817d044d0f03a01acc9cabbf587d9fbe323967b"
_FIRST_KICK = calendar.timegm((2026, 12, 4, 1, 15, 0))      # KC @ LAR, the window's first game


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _window(tmp, weeks, kick, n_games=3):
    """A synthetic props dir + outcomes: per week `n_games` games, one receiver each with a two-rung ladder."""
    oc = {"weeks": {}}
    for wk in weeks:
        model, games, players, finals = {}, {}, {}, {}
        for i in range(n_games):
            suf, eid, nm = "G%s%d" % (wk, i), "%s%d" % (wk, i), "player %s %s" % ("abcdefghij"[int(wk) % 10], "xyz"[i])
            rung = lambda p, m: {"type": "Rec Yds", "first": [kick - 9000, p, m], "last": [kick - 900, p, m], "qual": 0.9}
            model[suf] = {"kickoff": kick, "home": "KC", "rungs": {"prop|rec_yd|%s|39.5" % nm: rung(0.80, 0.70),
                                                                   "prop|rec_yd|%s|79.5" % nm: rung(0.10, 0.20)}}
            games[suf] = {"espn_id": eid, "kickoff": kick, "teams": ["KC", "LAR"]}
            players[nm] = [{"team": "KC", "rec_yd": 30.0 + 40.0 * i, "rec": 3.0, "gp": 1.0}]
            finals[eid] = {"home": "KC", "away": "LAR", "hs": 24, "as": 17, "state": "post"}
        with open(os.path.join(tmp, "nfl_props_2026_w%s.json" % wk), "w") as fh:
            json.dump({"season": 2026, "week": int(wk), "model": model, "games": games, "sleeper": {}}, fh)
        oc["weeks"][wk] = {"players": players, "games": finals}
    path = os.path.join(tmp, "outcomes.json")
    with open(path, "w") as fh:
        json.dump(oc, fh)
    return path


def run(ck):
    import nfl_slate_prop_recal as C
    import nfl_slate_prop_recal_read as R
    reg = json.load(open(os.path.join(_D, "prereg.json")))
    coefs = json.load(open(os.path.join(_D, "coefs.json")))["stats"]
    dev = json.load(open(os.path.join(_D, "dev.json")))
    rep = open(os.path.join(_ROOT, "research", "reports", "nfl_slate_prop_recal.md"), encoding="utf-8").read()

    # ---- SPR1 --------------------------------------------------------------------------------------------
    changed = [p for p, h in reg["pins"].items() if _sha(os.path.join(_ROOT, p)) != h]
    ck("SPR1 the registration is byte for byte the file registered on 2026-12-02, and the five files it pins (the "
       "candidate, its coefficients, the audit's loader/grader, the outcomes fetcher, the read script) are unchanged "
       "-- a read must run exactly what was registered",
       _sha(os.path.join(_D, "prereg.json")) == _PREREG_SHA and not changed and set(reg["pins"]) == set(R.PINNED)
       and len(R.PINNED) == 5, f"changed {changed}")

    # ---- SPR2 --------------------------------------------------------------------------------------------
    reg_ts = calendar.timegm(time.strptime(reg["registered_utc"], "%Y-%m-%dT%H:%M:%SZ"))
    ck("SPR2 registered before the window's first kickoff (2026-12-04 01:15 UTC); the window is props weeks 13-18 "
       "with no game before the cut; the fit read weeks 7-12 only; rushing and passing yards are outside the "
       "candidate (N2 owns the rushing shape on weeks 10-16)",
       reg_ts < _FIRST_KICK and R.CUT_TS <= _FIRST_KICK and R.CUT_TS > reg_ts and R.FIRST_WEEK == 13
       and R.LAST_WEEK == 18 and C.DEV_WEEKS == ("07", "08", "09", "10", "11", "12") and dev["weeks"] == list(C.DEV_WEEKS)
       and C.STATS == ("Rec Yds", "Receptions", "TD") and set(coefs) == set(C.STATS)
       and "N2" in reg["candidate"]["rushing_yards"] and reg["window"]["min_games"] == R.MIN_GAMES == 60
       and R.Z_PASS == 2.0 and R.NOT_BEFORE == calendar.timegm((2027, 1, 6, 0, 0, 0)))

    # ---- SPR3 --------------------------------------------------------------------------------------------
    c = coefs["Rec Yds"]
    want = 1.0 / (1.0 + math.exp(-(c["a"] + c["b"] * math.log(0.9 / 0.1))))
    mono = all(C.apply(coefs, t, (k + 1) / 20.0) > C.apply(coefs, t, k / 20.0) for t in C.STATS for k in range(1, 19))
    ck("SPR3 the candidate is q = sigmoid(a + b logit p) with the registered coefficients (equal to the "
       "registration's own copy), increasing in p, pulling an extreme figure toward the middle (every slope "
       "under 1), and it returns any other leg type unchanged",
       abs(C.apply(coefs, "Rec Yds", 0.9) - want) < 1e-12 and mono and coefs == reg["candidate"]["coefficients"]
       and all(0.5 < coefs[t]["b"] < 1.0 for t in C.STATS) and C.apply(coefs, "Rec Yds", 0.93) < 0.93
       and C.apply(coefs, "Rush Yds", 0.31) == 0.31 and C.apply(coefs, "Pass Yds", 0.62) == 0.62
       and C.apply(coefs, "Total", 0.5) == 0.5 and all(f"{coefs[t]['b']:.4f}" in rep for t in C.STATS),
       f"{C.apply(coefs, 'Rec Yds', 0.9)} vs {want}")

    # ---- SPR4 --------------------------------------------------------------------------------------------
    one = {"Rec Yds": {"a": 0.0, "b": 0.5}}
    rows = [{"type": "Rec Yds", "p": 0.9, "m": 0.8, "y": 0, "w": 0.5, "game": "g1"},
            {"type": "Rec Yds", "p": 0.2, "m": 0.3, "y": 1, "w": 0.5, "game": "g1"},
            {"type": "Rec Yds", "p": 0.6, "m": 0.6, "y": 1, "w": 1.0, "game": "g2"},
            {"type": "Rec Yds", "p": 0.3, "m": 0.2, "y": 0, "w": 1.0, "game": "g3"}]
    ll = lambda q, y: -math.log(q if y else 1.0 - q)
    q = lambda p: 1.0 / (1.0 + math.exp(-0.5 * math.log(p / (1.0 - p))))
    d = {}
    for x in rows:
        d.setdefault(x["game"], [0.0, 0.0])
        d[x["game"]][0] += x["w"] * (ll(x["p"], x["y"]) - ll(q(x["p"]), x["y"]))
        d[x["game"]][1] += x["w"]
    W = sum(v[1] for v in d.values())
    m = sum(v[0] for v in d.values()) / W
    se = math.sqrt(3 / 2.0 * sum((a - m * w) ** 2 for a, w in d.values())) / W
    got = C.score(rows, one)
    vs_k = C.score(rows, one, ref="kalshi")
    ck("SPR4 the statistic by hand on four rungs in three games: the ladder-weighted mean of (raw log loss - "
       "recalibrated log loss), positive when the recalibration is closer, its SE the game-clustered ratio "
       "estimator; the Kalshi reference swaps only the reference figure; an identity map scores exactly 0",
       abs(got["gain"] - m) < 1e-5 and abs(got["se"] - se) < 1e-5 and got["games"] == 3 and got["gain"] > 0
       and vs_k["gain"] != got["gain"] and C.score(rows, {})["gain"] == 0.0, f"{got} vs {m} {se}")

    # ---- SPR5 --------------------------------------------------------------------------------------------
    had_result = os.path.exists(os.path.join(_D, "read.json"))     # the guard never writes the real result
    tmp = tempfile.mkdtemp(prefix="spr_")
    try:
        kick = calendar.timegm((2027, 1, 10, 18, 0, 0))
        oc = _window(tmp, ("13", "18"), kick)
        out = os.path.join(tmp, "read.json")

        def refused(**kw):
            args = dict(now=kick + R.SETTLE_S + 60, out=out, pins=False)
            args.update(kw)
            d_ = args.pop("d", tmp)
            try:
                R.read(d_, args.pop("oc", oc), **args)
            except R.Refused as e:
                return str(e)
            return None
        early = refused(now=R.NOT_BEFORE - 1)
        unsettled = refused(now=kick + R.SETTLE_S - 60)
        t2 = tempfile.mkdtemp(prefix="spr_")
        no18 = refused(d=t2, oc=_window(t2, ("13",), kick))
        t3 = tempfile.mkdtemp(prefix="spr_")
        precut = refused(d=t3, oc=_window(t3, ("13", "18"), R.CUT_TS - 3600))
        try:
            R.check_weeks(["12", "13"])
            wk12 = None
        except R.Refused as e:
            wk12 = str(e)
        bad_pin = None
        try:
            R.check_pins({"pins": dict(reg["pins"], **{"research/data/nfl_slate_prop_recal/coefs.json": "0" * 64})})
        except R.Refused as e:
            bad_pin = str(e)
        # a development week's log in the directory is never scored
        t4 = tempfile.mkdtemp(prefix="spr_")
        oc4 = _window(t4, ("12", "13", "18"), kick)
        res4 = R.read(t4, oc4, now=kick + R.SETTLE_S + 60, out=os.path.join(t4, "read.json"), pins=False)
        res = R.read(tmp, oc, now=kick + R.SETTLE_S + 60, out=out, pins=False)
        again = refused()
        for t in (t2, t3, t4):
            shutil.rmtree(t, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ck("SPR5 the read refuses before 2027-01-06, before the last game's kickoff + 52 h, without week 18's log, on a "
       "game that kicked off before the cut, on a week before 13, on a changed pinned file and on a second run; "
       "on a synthetic window it runs end to end, scores only weeks 13-18 (a week-12 log beside them adds "
       "nothing), and calls 6 games INSUFFICIENT, never a pass",
       all(x for x in (early, unsettled, no18, precut, wk12, bad_pin, again)) and "not before" in early
       and "week 18" in no18.replace("week 18's", "week 18") and res["verdict"] == "insufficient"
       and res["primary"]["games"] == 6 and res4["primary"] == res["primary"] and res4["weeks_logged"] == ["13", "18"]
       and set(res["secondary"]) == {"by_stat", "by_week", "recal_vs_kalshi", "raw_vs_kalshi"}
       and os.path.exists(os.path.join(_D, "read.json")) == had_result,
       f"{early} | {unsettled} | {no18} | {precut} | {wk12} | {bad_pin} | {again} | {res.get('verdict')}")

    # ---- SPR6 --------------------------------------------------------------------------------------------
    users = [os.path.basename(p) for p in glob.glob(os.path.join(_ROOT, "*.py"))
             if "nfl_slate_prop_recal" in open(p, encoding="utf-8").read()]
    import research_registry as RR
    ent = [e for e in RR.REGISTRY if e["id"] == "nfl_slate_prop_recal"]
    st = RR.status(ent[0], now=calendar.timegm((2026, 12, 20, 0, 0, 0))) if ent else {}
    ck("SPR6 production is untouched -- no app module names the candidate or its read -- and the research "
       "dashboard lists the registration, sealed until 2027-01-06, with its read script and result file; the "
       "protocol says a pass needs the owner's sign-off",
       not users and len(ent) == 1 and st.get("status") == "sealed"
       and ent[0]["registration"] == "research/data/nfl_slate_prop_recal/prereg.json"
       and ent[0]["script"] == "research/nfl_slate_prop_recal_read.py"
       and ent[0]["result"] == "research/data/nfl_slate_prop_recal/read.json"
       and "owner's sign-off" in " ".join(rep.split()) and "sign-off" in json.dumps(reg["a_pass_would_change"]), f"{users} {st}")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    t0 = time.time()
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed ({time.time() - t0:.1f}s)")
    sys.exit(1 if FAIL else 0)
