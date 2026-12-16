"""Guards for Batch E's records and labels (2026-12-16; section BE): the comparable record across sports (handoff
9.4), the Model health card (7.7), the NFL Pick 6 view's correlation claim (9.2) and the ceiling board's scope (9.3).

  BE1  predlog.comparable is a brute force over the same rows: the model's and the market's log loss and Brier on
       the rows with a price, the edge, its SE clustered by Eastern event day, each side's calibration error; shadow
       rows included, corrected rows left out, rows with no price COUNTED and never scored on one side
  BE2  a bucket sealed for a registered read answers counts only, a thin bucket says it is too few, the verdict
       follows the 2-SE rule, and the answer says buckets are never ranked against each other
  BE3  research_rows: newest first, the cap, null where no price was logged, a sealed bucket refused; both routes
       answer (the sealed one 403) and the error-log workflow pulls the record and the rows (rows compact)
  BE4  the Model health card draws every bucket (sealed: counts only), escapes names, says it is not a ranking, and
       is mounted on the Research page
  BE5  the NFL Pick 6 view no longer says it is correlation-aware for an entry: each row is that prop alone; the
       ceiling board says it is one week's list and that there is no season-long best-ball tracker
  BE6  each NBA lineup shows the cap left in its header and a totals row at its foot (12.1)
  BE7  a bucket a registered read decides gets no SE, z or verdict (descriptive figures only)
  BE8  one unreadable timestamp leaves the record answering for every bucket

    python3 tests/guards_auto_batch_e.py      # exits 1 on any failed check
"""
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


class _Db(object):
    def __enter__(self):
        import predlog
        self.P = predlog
        self.saved = predlog._DB
        predlog._DB = os.path.join(tempfile.mkdtemp(prefix="be_"), "predlog.db")
        predlog.init_db()
        return predlog

    def __exit__(self, *a):
        self.P._DB = self.saved


def _ll(q, y):
    q = min(0.999, max(0.001, q))
    return -math.log(q if y else 1 - q)


def _seed(P, model="nba", n=240, days=12, seed=3):
    """n graded rows over `days` Eastern days (19:00 ET starts), a tenth with no price, plus shadow rows on half."""
    rng = random.Random(seed)
    base = 1796517000                                   # 2026-12-05 19:30 ET (00:30 UTC on the 6th)
    rows, truth = [], []
    for i in range(n):
        # odd rows start at 13:00 ET, the same Eastern day as the 19:00 games but a DIFFERENT UTC date: the clusters
        # are Eastern days, so a UTC day would split each one in two
        ev = base + 86400 * (i % days) - (6 * 3600 if i % 2 else 0)
        p = rng.uniform(0.1, 0.9)
        m = None if i % 10 == 3 else min(0.95, max(0.05, p + rng.uniform(-0.15, 0.15)))
        y = 1 if rng.random() < (m if m is not None else p) else 0
        t = f"KXNBAGAME-T{i:04d}"
        rows.append((t, p, None, m, ev))
        truth.append((t, p, m, y, ev))
    P.log_many(model, rows)
    P.log_shadow(model + "_alt", [(r[0], min(0.97, r[1] + 0.05), None, r[3]) for r in rows[::2]])
    with P._conn() as c:
        for t, p, m, y, ev in truth:
            c.execute("UPDATE predictions SET graded=1, outcome=? WHERE ticker=?", (y, t))
    return truth


def _brute(truth, days_of):
    import collections
    pr = [(p, m, y, days_of(ev)) for _t, p, m, y, ev in truth if m is not None]
    n = len(pr)
    lp = sum(_ll(p, y) for p, m, y, d in pr) / n
    lm = sum(_ll(m, y) for p, m, y, d in pr) / n
    edge = lm - lp
    by = collections.defaultdict(lambda: [0.0, 0])
    for p, m, y, d in pr:
        by[d][0] += _ll(m, y) - _ll(p, y)
        by[d][1] += 1
    G = len(by)
    se = math.sqrt(G / (G - 1) * sum((s - edge * k) ** 2 for s, k in by.values())) / n

    def ece(get):
        b = collections.defaultdict(lambda: [0, 0.0, 0.0])
        for row in pr:
            q, y = get(row), row[2]
            k = min(9, max(0, int(q * 10)))
            b[k][0] += 1
            b[k][1] += q
            b[k][2] += y
        return sum(abs(s / c - h / c) * c for c, s, h in b.values()) / n
    return {"paired": n, "lp": lp, "lm": lm, "edge": edge, "se": se, "days": G,
            "ece_m": ece(lambda r: r[0]), "ece_k": ece(lambda r: r[1]),
            "bp": sum((p - y) ** 2 for p, m, y, d in pr) / n}


def _node(js_files, prog):
    node = shutil.which("node")
    if not node:
        return None
    d = tempfile.mkdtemp(prefix="be_js_")
    h = os.path.join(d, "h.js")
    with open(h, "w") as fh:
        fh.write("const vm = require('vm'), fs = require('fs');\n"
                 "global.window = global;global.document = {getElementById: () => null, querySelectorAll: () => [], "
                 "querySelector: () => null, addEventListener: () => {}};\n"
                 + "".join(f"vm.runInThisContext(fs.readFileSync({json.dumps(os.path.join(_ROOT, f))}, 'utf8'));\n"
                           for f in js_files)
                 + "vm.runInThisContext(" + json.dumps(prog) + ");\n")
    r = subprocess.run([node, h], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return json.loads(r.stdout)


def run(ck):
    import datetime as dt
    import clock

    def eday(ts):
        return dt.datetime.fromtimestamp(ts, clock.ET).date().isoformat()

    # ---- BE1 / BE2 ---------------------------------------------------------------------------------------------
    with _Db() as P:
        truth = _seed(P)
        # one row of the bucket is under a correction: it must leave every figure
        bad = truth[0]
        with P._conn() as cc:                 # a correction row in this temp database only (CORRECTIONS is code)
            cc.execute("INSERT INTO corrections (cid, ticker, model, kind, reason, ref, added) VALUES "
                       "('BE-T', ?, '*', 'exclude', 'guard', 'guard', '2026-12-16')", (bad[0],))
            cc.commit()
        try:
            got = P.comparable("nba")
            alt = P.comparable("nba_alt")
            br = _brute(truth[1:], eday)
            P.SEALED["nba_alt"] = "a guard's sealed read"
            sealed = P.comparable("nba_alt")
            cross = P.cross_sport()
            rows = P.research_rows("nba")
            rows_cap = P.research_rows("nba", limit=5)
            rows_sealed = P.research_rows("nba_alt")
            import app as A
            c = A.app.test_client()
            r_ok = c.get("/api/predlog/rows?model=nba")
            r_seal = c.get("/api/predlog/rows?model=nba_alt")
            r_cross = c.get("/api/predlog/cross")
        finally:
            P.SEALED.pop("nba_alt", None)
    no_mkt = sum(1 for t in truth[1:] if t[2] is None)
    close = lambda a, b, tol=5e-5: a is not None and abs(a - b) <= tol
    ck("BE1 the comparable record is a brute force over the same rows: log loss, Brier, the edge and its SE clustered "
       "by Eastern event day, each side's calibration error; a corrected row left out; rows with no price counted "
       "('no price', labelled) and never scored on one side",
       got["graded"] == len(truth) - 1 and got["no_market"] == no_mkt and got["paired"] == br["paired"]
       and got["days"] == br["days"] and close(got["model_logloss"], br["lp"]) and close(got["market_logloss"], br["lm"])
       and close(got["edge"], br["edge"]) and close(got["edge_se"], br["se"]) and close(got["model_brier"], br["bp"])
       and close(got["model_ece"], br["ece_m"], 5e-4) and close(got["market_ece"], br["ece_k"], 5e-4)
       and "no market price" in (got.get("missing") or "")
       # the shadow bucket: every second row, less the corrected one (a '*' correction reaches every bucket)
       and alt["graded"] == len(truth[2::2]) and alt["paired"] == sum(1 for t in truth[2::2] if t[2] is not None),
       json.dumps({"got": {k: got.get(k) for k in ("graded", "paired", "no_market", "days", "edge", "edge_se",
                                                     "model_ece", "market_ece")}, "brute": br})[:700])
    z = got.get("z")
    want = ("model better" if z >= 2 else "market better" if z <= -2 else "not separable") if z is not None else None
    with _Db() as P:
        _seed(P, n=40, days=3)
        thin = P.comparable("nba")
    ck("BE2 a bucket sealed for a registered read answers counts only (no score, no bins); a bucket with fewer than "
       "30 priced rows or 5 days says it is too few; the verdict follows the 2-SE rule; the record says buckets are "
       "never ranked against each other",
       sealed.get("sealed") and "edge" not in sealed and "bins" not in sealed and sealed["graded"] == alt["graded"]
       and "too few" in (thin.get("verdict") or "") and "edge" not in thin
       and want is not None and got["verdict"].startswith(want)
       and "never" in cross["note"] and "ranking" in cross["note"] and set(cross["buckets"]) >= {"nba", "nba_alt"},
       json.dumps({"sealed": sealed, "thin": thin.get("verdict"), "verdict": got.get("verdict"), "z": z})[:600])

    # ---- BE3 ---------------------------------------------------------------------------------------------------
    wf = open(os.path.join(_ROOT, ".github", "workflows", "error-log.yml"), encoding="utf-8").read()
    days_desc = [r[1] for r in rows]
    ck("BE3 research rows come newest first, capped, null where no price was logged, own and shadow alike; a sealed "
       "bucket is refused (the route 403); the routes answer; the workflow pulls the record and the NBA / NHL / "
       "college / soccer rows, the rows compact",
       rows and len(rows) == len(truth) - 1 and days_desc == sorted(days_desc, reverse=True) and len(rows_cap) == 5
       and sum(1 for r in rows if r[3] is None) == no_mkt and rows_sealed is None
       and r_ok.status_code == 200 and (r_ok.get_json() or {}).get("n") == len(rows)
       and r_seal.status_code == 403 and r_cross.status_code == 200
       and '"calib-cross:/api/predlog/cross"' in wf and "predlog-rows-nba:/api/predlog/rows?model=nba" in wf
       and 'compact = os.environ["NAME"].startswith("predlog-rows-")' in wf,
       json.dumps({"n": len(rows or []), "codes": [r_ok.status_code, r_seal.status_code, r_cross.status_code]}))

    # ---- BE4 ---------------------------------------------------------------------------------------------------
    html = open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8").read()
    rjs = open(os.path.join(_ROOT, "static", "research.js"), encoding="utf-8").read()
    demo = {"note": cross["note"], "min_n": 30, "min_days": 5,
            "buckets": {"nba": dict(got), "<b>x</b>": {"graded": 3, "paired": 3, "no_market": 0, "days": 1,
                                                       "verdict": "too few to compare"},
                        "ufc_reg": {"graded": 12, "paired": 12, "no_market": 0, "days": 3, "sealed": "a read"}}}
    js = _node(["static/modelhealth.js"], "console.log(JSON.stringify({h: modelHealthHtml(" + json.dumps(demo) + ")}))")
    mounted = ('id="mhCard"' in html and 'id="mhList"' in html and "/static/modelhealth.js" in html
               and html.index('id="mhCard"') > html.index('id="tab-research"')
               and "initModelHealth" in rjs)
    if js is None:
        ck("BE4 (node not installed: static check only) the Model health card is mounted on the Research page",
           mounted, "")
    else:
        hh = js["h"]
        ck("BE4 the Model health card draws every bucket (a sealed one as counts only, a thin one as too few), escapes "
           "names, prints the edge with its SE and the verdict, says it is not a ranking, and is mounted on the Research "
           "page",
           mounted and "sealed for a registered read" in hh and "too few to compare" in hh and "<b>x</b>" not in hh
           and "&lt;b&gt;x&lt;/b&gt;" in hh and "±" in hh and got["verdict"] in hh and "ranking" in hh,
           hh[:600])

    # ---- BE5 ---------------------------------------------------------------------------------------------------
    app_js = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    ck("BE5 the NFL Pick 6 view says each row is that prop alone and that Vigil does not combine picks (it said "
       "'correlation-aware ... the sim already knows', and no entry figure exists); the ceiling board says it is one "
       "week's list and that Vigil has no season-long best-ball tracker",
       "the sim already knows" not in app_js and "Correlation-aware prop More/Less" not in app_js
       and "Each row is that prop on its own." in app_js and "Vigil does not combine your picks" in app_js
       and "no season-long best-ball tracker" in app_js, "")

    # ---- BE6 ---------------------------------------------------------------------------------------------------
    nd = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    ck("BE6 every NBA lineup shows what is left under the cap in its header and a totals row at its foot (salary, "
       "slots filled, projected points), over the cap in red (handoff 12.1; MB1 measures the card at 412 px)",
       'class="nd-lutot"' in nd and "${_ndMoney(left)} left" in nd and "${_ndMoney(-left)} over" in nd
       and "${cells}${foot}</tbody>" in nd and "${head} · ${capTxt}" in nd, "")


    # ---- BE7 / BE8 (Fable's review, 2026-12-16) -------------------------------------------------------------------
    with _Db() as P:
        _seed(P, model="nba_book", n=240, days=12, seed=9)
        with P._conn() as cc:       # the model far better than the price on every row: a verdict would read 2+ SE
            cc.execute("UPDATE predictions SET prob = CASE WHEN outcome = 1 THEN 0.97 ELSE 0.03 END")
            cc.commit()
        reg = P.comparable("nba_book")
        open_ = P.comparable("nba_book_alt")       # its shadow rows: a bucket outside the list
        with P._conn() as cc:       # one row's start written in milliseconds (or corrupt): no clock reads it
            cc.execute("UPDATE predictions SET event_ts = 1797000000000 WHERE ticker = 'KXNBAGAME-T0007'")
            cc.commit()
        try:
            bad = P.cross_sport()
            bad_err = None
        except Exception as e:      # the guard reports the failure rather than hiding it
            bad, bad_err = None, repr(e)
    ck("BE7 a bucket a registered read decides (predlog.REGISTERED: nfl_deep, nba_deep, nhl_deep, the four book "
       "buckets, tennis_model) shows its descriptive figures but no SE, z or verdict -- a daily 2-SE verdict would be "
       "an unscheduled look -- and says which read decides it; a bucket outside the list keeps its verdict",
       reg.get("edge") is not None and reg.get("edge") > 0.1 and reg.get("edge_se") is None and reg.get("z") is None
       and "no verdict here" in (reg.get("verdict") or "") and "13.2" in (reg.get("registered") or "")
       and {"nfl_deep", "nba_deep", "nhl_deep", "nba_book", "nhl_book", "nfl_book", "cfb_book",
            "tennis_model"} <= set(P.REGISTERED)
       and open_.get("edge_se") is not None and "on these rows" in (open_.get("verdict") or "")
       and not (set(P.REGISTERED) & set(P.SEALED)),
       json.dumps({"reg": {k: reg.get(k) for k in ("edge", "edge_se", "z", "verdict")},
                   "open": {k: open_.get(k) for k in ("edge_se", "verdict")}})[:600])
    ck("BE8 a row whose start no clock can read (a millisecond stamp) does not take the comparable record down: it "
       "has no day and every bucket still answers",
       bad_err is None and bad is not None and bad["buckets"]["nba_book"]["graded"] == 240
       and bad["buckets"]["nba_book_alt"]["graded"] == 120,
       str(bad_err or (bad or {}).get("buckets", {}).get("nba_book"))[:400])

if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
