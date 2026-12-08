"""Guards for the budget guardrails (2026-12-03; budget.py, static/budget.js, static/moneylabel.js; the owner's
section 18: "respect user-configured entertainment budgets and spending limits; clearly distinguish historical,
simulated, hypothetical, actual entry fees, actual winnings, real financial performance; never automatically enter
contests, place bets, increase stakes, or recommend chasing losses").

  BG1  the settings: one small JSON file beside the ledger, gitignored; typed limits validated to the cent
  BG2  the week is the owner's: Monday 00:00 to Monday 00:00 Mountain time, 167 / 169 hours across a clock change
  BG3  the arithmetic: the bet log (voids out) and the exports, DFS the larger of the two, never their sum; what is
       left is the budget less what was spent, and a result never moves it
  BG4  paper is never summed with real: Pick 6 and crypto paper rows change only the paper block
  BG5  the warning rule: at the limit, over the per-slate budget, a planned build past the week; none with no budget
  BG6  the page's rule IS the server's (node runs static/budget.js on the same cases), and the notes draw it
  BG7  the wiring: beside the sheet's Run and its lineups / entry $ boxes, Build on the PC and the portfolio sizes
  BG8  every money figure on the four surfaces carries its kind (node renders them off synthetic data)
  BG9  no loss-chasing wording in any template or page script
  BG10 nothing in the app enters a contest, submits a lineup or sends an order
  BG11 nothing in git ties a lineup to the owner: his DraftKings username only in vigil-pc.cfg (the scan refuses it)
  BG12 the routes: the owner's page only (the automation token is refused), a bad amount refused, the round trip

Hermetic: a temporary ledger, deep store, crypto file and budget file; node where installed (static checks
otherwise). Alone:

    VIGIL_NO_BG=1 python3 tests/guards_auto_budget.py     # exits 1 on any failed check
"""
import datetime as _dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_TMP = None             # run()'s scratch folder: the ledger, the deep store, the crypto file and the budget file
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from zoneinfo import ZoneInfo  # noqa: E402

MT = ZoneInfo("America/Denver")
KINDS = ("real", "paper", "simulated", "historical")


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def _mt(y, m, d, hh=0, mm=0, ss=0):
    return int(_dt.datetime(y, m, d, hh, mm, ss, tzinfo=MT).timestamp())


def _node_run(files, prog, args=()):
    """Run page scripts in ONE global context, as script tags share one (vm.runInThisContext), then `prog`."""
    node = shutil.which("node")
    if not node:
        return None
    h = os.path.join(_TMP, "h.js")
    with open(h, "w") as fh:
        fh.write("const vm = require('vm'), fs = require('fs');\nglobal.require = require;\n"
                 "global.window = {};global.document = {getElementById: () => null, querySelectorAll: () => [], "
                 "addEventListener: () => {}};\n"
                 + "".join(f"vm.runInThisContext(fs.readFileSync({json.dumps(os.path.join(ROOT, f))}, 'utf8'));\n"
                           for f in files)
                 + "vm.runInThisContext(" + json.dumps(prog) + ");\n")
    r = subprocess.run([node, h, *args], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return json.loads(r.stdout)


_MONEY = re.compile(r'<span class="money money-(\w+)" data-money="(\w+)" title="[^"]*">([^<]*)</span>')
_SALARY = re.compile(r'<span class="money-salary" data-salary="1" title="[^"]*">[^<]*</span>')
_DOLLAR = re.compile(r"[−-]?\$\s*\d")


def _audit(html):
    """(kinds of every labelled amount, [(kind, text)], every bare dollar amount left outside a label)."""
    found = [(m.group(2), m.group(3)) for m in _MONEY.finditer(html)]
    rest = _SALARY.sub("", _MONEY.sub("", html))
    text = re.sub(r"<[^>]+>", " ", rest)
    bare = [text[max(0, m.start() - 30):m.end() + 10] for m in _DOLLAR.finditer(text)]
    return {k for k, _t in found}, found, bare


def run(ck):
    """Hermetic alone AND inside the main suite, which imports this file after other guards have fixed store's
    database path and the deep store's folder: both are pointed at a scratch folder here and put back after, the
    Pick 6 tables' made-once flag with them, and the two environment variables the code reads at call time."""
    global _TMP
    import deep_cache
    import pick6_ledger
    import store
    import budget as B
    _TMP = tempfile.mkdtemp(prefix="vigil-budget-")
    keep = (store.DB_PATH, deep_cache.CACHE_DIR, pick6_ledger._ensured[0],
            {k: os.environ.get(k) for k in ("CRYPTO_DB", "VIGIL_BUDGET_PATH")})
    store.DB_PATH = os.path.join(_TMP, "markets.db")
    deep_cache.CACHE_DIR = os.path.join(_TMP, "deep")
    pick6_ledger._ensured[0] = False
    os.environ["CRYPTO_DB"] = os.path.join(_TMP, "crypto_record.db")
    os.environ["VIGIL_BUDGET_PATH"] = os.path.join(_TMP, "vigil_budget.json")
    B._MINE_CACHE.update(stamp=None, rows=[])
    try:
        _run(ck, B, store)
    finally:
        store.DB_PATH, deep_cache.CACHE_DIR, pick6_ledger._ensured[0] = keep[0], keep[1], keep[2]
        for k, v in keep[3].items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        B._MINE_CACHE.update(stamp=None, rows=[])
        shutil.rmtree(_TMP, ignore_errors=True)


def _run(ck, B, store):
    store.init_db()

    # ==== BG1 the settings file ========================================================================================
    gi = _read(".gitignore")
    st0 = B.load_settings()
    saved = B.save_settings("125.555", 40, now=1_800_000_000)
    back = B.load_settings()
    bad = []
    for v in (-1, "abc", float("nan"), float("inf"), True, B.MAX_DOLLARS + 1, [5]):
        try:
            B.save_settings(v, None)
            bad.append(v)
        except ValueError:
            pass
    cleared = B.save_settings("", None)
    zero = B.save_settings(0, None)
    raw = json.load(open(B.path()))
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", "vigil_budget.json"], cwd=ROOT,
                             capture_output=True, text=True).returncode != 0
    ign = subprocess.run(["git", "check-ignore", "-q", "vigil_budget.json"], cwd=ROOT).returncode == 0
    os.environ.pop("VIGIL_BUDGET_PATH")
    beside = B.path() == os.path.join(os.path.dirname(os.path.abspath(store.DB_PATH)), "vigil_budget.json")
    os.environ["VIGIL_BUDGET_PATH"] = os.path.join(_TMP, "vigil_budget.json")
    ck("BG1 the budget is one small JSON file beside the ledger database (VIGIL_BUDGET_PATH overrides), gitignored "
       "and untracked; no file = no budget; a typed limit is kept to the cent (half up), \"\" or null clears it, 0 is a "
       "real limit, and a negative, non-numeric, NaN, infinite, true/false, list or over-$1M amount is refused",
       st0 == {"weekly": None, "per_slate": None, "updated_ts": None} and saved["weekly"] == 125.56
       and back == {"weekly": 125.56, "per_slate": 40.0, "updated_ts": 1_800_000_000} and not bad
       and cleared["weekly"] is None and zero["weekly"] == 0.0 and set(raw) == {"version", "weekly", "per_slate", "updated_ts"}
       and beside and tracked and ign and "vigil_budget.json" in gi and not os.path.exists(B.path() + ".tmp"),
       f"bad={bad} back={back} ign={ign} tracked={tracked}")

    # ==== BG2 the Mountain-time week ===================================================================================
    mon = _mt(2026, 11, 30)
    cases = {
        "monday 00:00": (mon, mon),
        "sunday 23:59:59": (mon - 1, _mt(2026, 11, 23)),
        "UTC monday 05:00 is MT sunday 22:00": (int(_dt.datetime(2026, 11, 30, 5, tzinfo=_dt.timezone.utc).timestamp()),
                                                _mt(2026, 11, 23)),
        "UTC monday 07:00 is MT monday 00:00": (int(_dt.datetime(2026, 11, 30, 7, tzinfo=_dt.timezone.utc).timestamp()), mon),
        "thursday": (_mt(2026, 12, 3, 14, 30), mon),
    }
    wrong = {k: B.week_bounds(t)[0] for k, (t, want) in cases.items() if B.week_bounds(t)[0] != want}
    fall = B.week_bounds(_mt(2026, 11, 1, 12))          # DST ends Sunday 2026-11-01
    spring = B.week_bounds(_mt(2027, 3, 14, 12))        # DST starts Sunday 2027-03-14
    normal = B.week_bounds(mon + 3600)
    ck("BG2 the week is Monday 00:00 to Monday 00:00 in Mountain time: Sunday 23:59:59 MT is last week, UTC Monday "
       "05:00 (MT Sunday 22:00) is still last week, MT Monday 00:00 opens the new one; across the November clock change "
       "the week runs 169 hours and across March's 167, each from local midnight; the label names Monday to Sunday",
       not wrong and fall[0] == _mt(2026, 10, 26) and fall[1] == _mt(2026, 11, 2) and fall[1] - fall[0] == 169 * 3600
       and spring[0] == _mt(2027, 3, 8) and spring[1] == _mt(2027, 3, 15) and spring[1] - spring[0] == 167 * 3600
       and normal[1] - normal[0] == 168 * 3600 and normal[2] == "Mon Nov 30 to Sun Dec 6, Mountain time",
       f"wrong={wrong} fall={fall} spring={spring} label={normal[2]}")

    # ==== BG3 the arithmetic ==========================================================================================
    now = _mt(2026, 12, 3, 12)
    start, end, _lbl = B.week_bounds(now)
    with sqlite3.connect(store.DB_PATH) as c:
        rows = [  # created_at, kind, stake, status, pnl
            (start, "nfl", 10.0, "lost", -10.3), (start + 60, "dfs", 25.0, "open", None),
            (start + 120, "dfs", 15.0, "won", 15.0), (start + 180, "nba", 8.0, "void", 0.0),
            (start + 240, "other", 5.0, "won", 4.6), (start - 1, "nfl", 50.0, "lost", -50.0),
            (end, "nfl", 70.0, "open", None)]
        c.executemany("INSERT INTO bets (created_at, kind, description, side, stake, price_cents, status, pnl) "
                      "VALUES (?, ?, 'synthetic', 'yes', ?, NULL, ?, ?)", rows)
    typed = B.typed_week(start, end)
    exp_rows = [(start + 3600, 30.0, 12.0, 6), (start + 7200, 20.0, 0.0, 4), (start - 10, 99.0, 0.0, 9),
                (end + 10, 77.0, 0.0, 7), (None, 5.0, 0.0, 1)]
    B.save_settings(100, 50)
    s1 = B.summary(now=now, export_rows=exp_rows)
    s_small = B.summary(now=now, export_rows=[(start + 3600, 10.0, 0.0, 2)])
    # a result never moves what is left: the same week with the open DFS bet settled won, then lost
    with sqlite3.connect(store.DB_PATH) as c:
        c.execute("UPDATE bets SET status='won', pnl=100 WHERE kind='dfs' AND status='open'")
    s_won = B.summary(now=now, export_rows=exp_rows)
    with sqlite3.connect(store.DB_PATH) as c:
        c.execute("UPDATE bets SET status='lost', pnl=-25 WHERE kind='dfs' AND pnl=100")
    s_lost = B.summary(now=now, export_rows=exp_rows)
    r1 = s1["real"]
    ck("BG3 the week's REAL spend: the bet log's stakes typed in the week (a void refunds its stake; the minute "
       "before Monday and the next Monday's first second are other weeks) with DFS counted as the LARGER of the typed "
       "DFS stakes and the exports' fees for contests starting in the week -- never their sum; an undated contest is "
       "counted nowhere and said; what is left is the budget less the spend, floored at 0; and a result never moves "
       "it (the same week with a DFS bet settled won, then lost, leaves spend and left unchanged)",
       typed["n"] == 4 and typed["stake"] == 55.0 and typed["dfs_stake"] == 40.0 and typed["open"] == 1
       and typed["net"] == round(-10.3 + 15.0 + 4.6, 2)
       and r1["exports"]["fees"] == 50.0 and r1["exports"]["contests"] == 2 and r1["exports"]["undated"] == 1
       and r1["dfs_source"] == "exports" and r1["dfs_spent"] == 50.0 and r1["spent"] == 65.0 and r1["left"] == 35.0
       and r1["net_settled"] == round(-10.3 + 4.6 + (12.0 - 50.0), 2)
       and s_small["real"]["dfs_source"] == "typed" and s_small["real"]["spent"] == 55.0
       and (s_won["real"]["spent"], s_won["real"]["left"]) == (s_lost["real"]["spent"], s_lost["real"]["left"]) == (65.0, 35.0)
       and s_won["real"]["net_settled"] == s_lost["real"]["net_settled"],        # DFS net here is the exports'
       f"typed={typed} real={r1}")

    # the private exports view through the deep store (dfs_learn's own key), reduced once per version
    import deep_cache
    import dfs_learn
    deep_cache.save(dfs_learn.MINE_VIEW_KEY, {"contests": [
        {"contest_id": 1, "starts": _dt.datetime.fromtimestamp(start + 5000, _dt.timezone.utc).isoformat().replace("+00:00", "Z"),
         "fees": 60.0, "won": None, "n": 3, "entries": [{"lineup": [["QB", "Ari Fake"]], "points": 100.0}]},
        {"contest_id": 2, "starts": "not a date", "fees": 9.0, "won": 0.0, "n": 1}]})
    s_view = B.summary(now=now)
    ev = s_view["real"]["exports"]
    ck("BG3b the exports come from dfs_learn's private view (deep store dfs_mine_view) dated by each contest's start; "
       "a contest without DraftKings' payout table leaves the week's settled net unknown (null), never zero",
       ev["fees"] == 60.0 and ev["contests"] == 1 and ev["undated"] == 1 and ev["without_payouts"] == 1
       and s_view["real"]["dfs_source"] == "exports" and s_view["real"]["net_settled"] is None
       and s_view["real"]["spent"] == round(55.0 - 40.0 + 60.0, 2), str(ev))

    # ==== BG4 paper is never summed with real ==========================================================================
    import pick6_ledger
    pick6_ledger._ensure()
    import crypto_terminal
    crypto_terminal._ensure_paper()
    before = B.summary(now=now, export_rows=exp_rows)
    with sqlite3.connect(store.DB_PATH) as c:
        for ts, st_, et, stake, pnl in ((start + 10, "settled", "Power", 20.0, 30.0), (start + 20, "open", "Flex", 10.0, None),
                                        (start + 30, "open", "single", 0.0, None), (start - 5, "open", "Power", 99.0, None)):
            c.execute("INSERT INTO pick6_entries (created_at, sport, game_date, entry_type, schedule, stake, n_picks, "
                      "status, pnl) VALUES (?, 'nfl', '2026-12-03', ?, '[[2,2,3]]', ?, 2, ?, ?)", (ts, et, stake, st_, pnl))
    with sqlite3.connect(os.environ["CRYPTO_DB"]) as c:
        c.execute(f"INSERT INTO {crypto_terminal.PAPER_TABLE} (ticker, coin, side, qty, close_ts, entry_ts, entry_c, "
                  "entry_fee_c, status) VALUES ('KXBTC15M-X', 'BTC', 'yes', 10, ?, ?, 45, 18, 'open')", (now + 900, start + 40))
    after = B.summary(now=now, export_rows=exp_rows)
    ck("BG4 PAPER is never summed with REAL: Pick 6 paper entries (one-pick saves out) and a crypto paper position in "
       "the same week fill the paper block only (Pick 6 2 entries, $30 staked, +$30 settled; crypto 1 position, "
       "$4.68 bought) and leave every real figure and the warning exactly as they were",
       after["real"] == before["real"] and after["status"] == before["status"]
       and after["paper"] == {"pick6": {"entries": 2, "stake": 30.0, "settled_pnl": 30.0},
                              "crypto": {"positions": 1, "cost": 4.68}}
       and before["paper"]["pick6"]["entries"] == 0 and "spent" not in json.dumps(after["paper"]),
       json.dumps(after["paper"]))

    # ==== BG5 the warning rule ========================================================================================
    C = B.check
    at = C(100, None, 100)
    under = C(100, None, 99.99)
    slate_over = C(None, 50, 0, 20, 2.51)
    slate_eq = C(None, 50, 0, 20, 2.5)
    week_over = C(100, None, 60, 5, 9)
    week_eq = C(100, None, 60, 4, 10)
    none = C(None, None, 500, 150, 20)
    cents = C(None, 9.99, 0, 3, 3.33)
    ck("BG5 the warning: the week's recorded real spend AT the weekly budget is over (99.99 of 100 is not); a planned "
       "build over the per-slate budget is over (20 x $2.51 = $50.20 > $50; exactly $50 is not); a build that would "
       "take the week past the weekly budget is over ($60 + 5 x $9); with no budget set there is no note at all; money "
       "compared in whole cents (3 x $3.33 = $9.99 is not over $9.99); every line states amounts only",
       at["level"] == "over" and "have reached your weekly budget ($100.00)" in at["lines"][0]
       and under["level"] == "ok" and under["lines"] == ["This week $99.99 of $100.00."]
       and slate_over["level"] == "over" and slate_over["lines"] == ["20 entries at $2.51 is $50.20, over your per-slate budget ($50.00)."]
       and slate_eq["level"] == "ok" and week_over["level"] == "over"
       and "with this week's $60.00 that is $105.00, over your weekly budget ($100.00)" in week_over["lines"][0]
       and week_eq["level"] == "ok" and none == {"level": "none", "lines": [], "planned": 3000.0}
       and cents["level"] == "ok" and cents["planned"] == 9.99,
       json.dumps([at, under, slate_over, week_over, none, cents]))

    # ==== BG6 the page's rule is the server's ==========================================================================
    grid = []
    for w in (None, 0, 50, 100, 99.99, 1234.5):
        for ps in (None, 0, 25, 50.2):
            for sp in (0, 49.99, 50, 100, 1500):
                for n, fee in ((None, None), (1, 25), (20, 2.51), (150, 3.33), (3, 0), (0, 5), (7, 0.015)):
                    grid.append([w, ps, sp, n, fee])
    js_out = None
    try:
        js_out = _node_run(["static/moneylabel.js", "static/budget.js"],
                           "const G = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));"
                           "console.log(JSON.stringify(G.map((g) => vigilBudgetCheck(g[0], g[1], g[2], g[3], g[4]))));",
                           [_write(grid)])
    except RuntimeError as e:
        js_out = {"error": str(e)}
    if js_out is None:
        ck("BG6 (node not installed: static check only) the page carries budget.check's rule",
           "function vigilBudgetCheck(weekly, perSlate, spent, n, fee)" in _read("static", "budget.js"))
    else:
        py_out = [C(*g) for g in grid]
        diff = [(g, a, b) for g, a, b in zip(grid, py_out, js_out if isinstance(js_out, list) else []) if a != b]
        ck(f"BG6 the page's rule IS the server's: static/budget.js's vigilBudgetCheck and budget.check agree on every "
           f"one of {len(grid)} cases -- level, every line word for word, the planned amount",
           isinstance(js_out, list) and len(js_out) == len(grid) and not diff, str(diff[:2] or js_out)[:600])

    # the notes and the card, drawn off a real summary at the limit
    B.save_settings(65, 50)
    S = B.summary(now=now, export_rows=exp_rows)
    drawn = None
    if shutil.which("node"):
        try:
            drawn = _node_run(["static/moneylabel.js", "static/budget.js"],
                              "_vbState = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));"
                              "const out = {card: _vbCard(), pc: vigilBudgetSpot(null, null, 'pc'), "
                              "port: vigilBudgetSpot(20, 3, 'portfolio'), sheet: vigilBudgetSpot(null, null, 'sheet')};"
                              "_vbState = {settings: {weekly: null, per_slate: null}, real: {spent: 999}};"
                              "out.unset = vigilBudgetSpot(20, 3, 'portfolio');"
                              "console.log(JSON.stringify(out));", [_write(S)])
        except RuntimeError as e:
            drawn = {"error": str(e)}
    if drawn is not None:
        card = drawn.get("card", "")
        kinds, _f, bare = _audit(re.sub(r'<div class="vb-spot.*?</div></div>|<div class="vb-spot[^>]*></div>', "", card,
                                        flags=re.S))
        ck("BG6b drawn at the limit ($65 spent of $65): the note beside Build on the PC says the week has reached the "
           "budget, the portfolio's 20 x $3 says it passes the per-slate budget ($60 > $50), each in the warning colour "
           "with the REAL MONEY chip and 'Vigil places nothing'; with no budget set a note is empty; the card shows the "
           "week, the form, REAL and PAPER apart with every amount labelled, and the rules in words",
           "error" not in drawn and "vb-over" in drawn["pc"] and "have reached your weekly budget ($65.00)" in drawn["pc"]
           and "20 entries at $3.00 is $60.00, over your per-slate budget ($50.00)." in drawn["port"]
           and "money-tag-real" in drawn["pc"] and "Vigil places nothing" in drawn["pc"]
           and 'data-vb-where="sheet"' in drawn["sheet"] and drawn["unset"].endswith('"></div>')
           and "Mountain time" in card and 'data-vb-f="weekly"' in card and 'data-vb-f="per_slate"' in card
           and "money-tag-real" in card and "money-tag-paper" in card and not bare and kinds == {"real", "paper"}
           and "never counted" in card and "the larger of" in card and "A result never changes it" in card,
           str(drawn)[:900] if "error" in (drawn or {}) else f"bare={bare} kinds={kinds}")

    # ==== BG7 the wiring ===============================================================================================
    html = _read("templates", "index.html")
    app = _read("static", "app.js")
    bjs = _read("static", "budget.js")
    mjs = _read("static", "moneylabel.js")
    order = [html.find(f"/static/{f}?v=") for f in ("app.js", "moneylabel.js", "budget.js", "dfspost.js", "dfslearn.js",
                                                    "pick6log.js", "crypto.js")]
    opts = html[html.index('<div id="dfsMlbOpts"'):]
    ck("BG7 the notes sit beside every Build and entries count on the DFS view: the budget box right under the "
       "sheet's lineups / entry $ row (under Run), Build on the PC's line, the tournament board's portfolio sizes (its "
       "entries x the contest's fee); the sheet's note follows its boxes as typed, as a DraftKings contest fills the "
       "fee and as the recommendation's \"Use these\" sets the count; the budget loads when the DFS view opens; the label helper loads before every script that uses it; no "
       "inline handler and every server string escaped in both new scripts",
       all(i > 0 for i in order) and order == sorted(order)
       and opts.index('<div id="dfsBudgetBox"></div>') < opts.index('<div id="dfsRecoBox"></div>')
       and opts.index('id="dfsEntry"') < opts.index('<div id="dfsBudgetBox"></div>')
       and 'vigilBudgetSpot(null, null, "pc")' in app[app.index("function renderDfsTourneyBuild("):app.index("async function dfsTourneyRequest(")]
       and 'vigilBudgetSpot(portRows.length, c.entry_fee, "portfolio")' in app
       and 'if (typeof vigilBudgetPaint === "function") vigilBudgetPaint();' in app[app.index("async function applyDfsContest("):]
       and 'if (m === "dfs" && typeof loadVigilBudget === "function") loadVigilBudget();' in app
       and "vigilBudgetPaint()" in app[app.index("function dfsRecommend("):app.index("window.dfsApplyReco")]
       and 'ev.target.id === "dfsLineups" || ev.target.id === "dfsEntry"' in bjs
       and not re.search(r"\bon(click|change|input|submit)=", bjs + mjs) and bjs.count("_vbEsc(") >= 20
       and "_vmEsc(text)" in mjs and "_vmEsc(m.tag)" in mjs, str(order))

    # ==== BG8 every money figure carries its kind ======================================================================
    calls = []
    for f in ("dfslearn.js", "dfspost.js", "budget.js", "moneylabel.js", "crypto.js", "pick6log.js"):
        src = _read("static", f)
        calls += [(f, k) for k in re.findall(r'(?:vigilMoneyTag|_dlT|_dpgT|_vbT)\("(\w+)"\)', src)]
        calls += [(f, k) for k in re.findall(r'(?:_dlM|_vbM|_vbSigned)\([^;`]*?, "(\w+)"\)', src)]
        calls += [(f, k) for k in re.findall(r'_dpgM\([^;`]*?, "(\w+)"\)', src)]
        calls += [(f, k) for k in re.findall(r'vigilMoney\([^;`]*?, "(\w+)"\)', src)]
    unknown = [c for c in calls if c[1] not in KINDS]
    cx = _read("static", "crypto.js")
    bare_usd = [m.start() for m in re.finditer(r"(?<![\w.])usd\(", cx)]
    bare_ok = len(bare_usd) == 3 and "function usd(c)" in cx and "var s = usd(c);" in cx \
        and 'buyMsg(r.error ? r.error : "Paper-bought " + r.qty + " contracts at " + num(r.entry_c, 0) + "¢ for " + usd(r.cost_c) + ".");' in cx
    ck("BG8 every kind passed to the label is one of the four (real, paper, simulated, historical) at every call "
       "site, and the crypto tab draws every HTML dollar through its PAPER label (usd() stays only for the one "
       "plain-text message line)",
       len(calls) >= 25 and not unknown and bare_ok and 'vigilMoney(s, "paper")' in cx and "ptag()" in cx,
       f"calls={len(calls)} unknown={unknown} bare_usd={len(bare_usd)}")

    surfaces = None
    if shutil.which("node"):
        data = _surfaces_data()
        try:
            surfaces = _node_run(
                ["static/moneylabel.js", "static/dfslearn.js", "static/dfspost.js", "static/pick6log.js", "static/crypto.js"],
                "const D = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));"
                "_p6l.sports = D.sports; _p6l.record = D.p6rec;"
                "console.log(JSON.stringify({learn: dfsLearnHtml(D.rec, D.mine), mine: dfsLearnHtml(null, D.mine),"
                " post: dfsPostgameHtml(D.pg), p6: _p6lEntry(D.p6e) + _p6lRecord(), cx: window.cxPure.pusd(-1234)}));",
                [_write(data)])
        except RuntimeError as e:
            surfaces = {"error": str(e)}
    if surfaces is None:
        ck("BG8b (node not installed: static check only) the four surfaces call the label helper",
           all(x in _read("static", f) for f, x in (("dfslearn.js", "_dlM("), ("dfspost.js", "_dpgM("),
                                                     ("pick6log.js", "_p6lM("), ("crypto.js", "pusd("))))
    else:
        res = {}
        for k in ("learn", "mine", "post", "p6"):
            res[k] = _audit(surfaces.get(k, "")) if "error" not in surfaces else (set(), [], ["error"])
        learn_k, learn_f, learn_b = res["learn"]
        mine_k, mine_f, _mb = res["mine"]
        post_k, post_f, post_b = res["post"]
        p6_k, _p6f, p6_b = res["p6"]
        claimed = [t for k, t in learn_f if k == "simulated"]
        ck("BG8b drawn off synthetic data, every dollar amount on the four surfaces sits inside its label: the learning "
           "record (the boards' claimed EV SIMULATED, the graded lineups' fees and payouts PAPER, the owner's own "
           "entries REAL MONEY, chips on each section), the postgame (the contest's fee and first prize HISTORICAL, the "
           "lists on paper PAPER, a lineup's salary marked as cap units), the Pick 6 ledger (PAPER) and the crypto "
           "paper figures (PAPER)",
           "error" not in surfaces and not learn_b and not post_b and not p6_b and learn_k == {"simulated", "paper", "real"}
           and claimed == ["$520.5"] and mine_k == {"real"} and ("real", "$10") in mine_f
           and post_k == {"historical", "paper"} and ("historical", "$1,000,000") in post_f and ("historical", "$20") in post_f
           and 'data-salary="1"' in surfaces["post"] and p6_k == {"paper"}
           and all(f"money-tag-{k}" in surfaces["learn"] for k in ("simulated", "paper", "real"))
           and "money-tag-historical" in surfaces["post"] and "money-tag-paper" in surfaces["post"]
           and "money-tag-paper" in surfaces["p6"]
           and surfaces["cx"] == '<span class="money money-paper" data-money="paper" title="Paper (hypothetical): as if '
                                 'entered or bought. No money moved.">-$12.34</span>',
           str(surfaces)[:600] if "error" in surfaces else f"learn={learn_b} post={post_b} p6={p6_b} kinds={learn_k, post_k, p6_k}")

    # ==== BG9 no loss-chasing wording ==================================================================================
    hits = []
    for rel in sorted([os.path.join("templates", f) for f in os.listdir(os.path.join(ROOT, "templates")) if f.endswith(".html")]
                      + [os.path.join("static", f) for f in os.listdir(os.path.join(ROOT, "static")) if f.endswith(".js")]):
        text = "\n".join(ln for ln in _read(rel).splitlines() if not ln.lstrip().startswith("//"))
        hits += _chase_hits(text, rel)
    hits += _chase_hits(json.dumps(B.WHAT) + B.check.__doc__, "budget.py")
    planted = [x for x in _CHASE_PLANTED if not _chase_hits(x, "planted")]
    harmless = [x for x in _CHASE_HARMLESS if _chase_hits(x, "harmless")]
    ck("BG9 no template or page script (comments aside) and none of the budget's own words suggests chasing a loss: "
       "winning it back, recovering or recouping, making it up, getting even, bouncing back, doubling down, being due, "
       "a losing streak, raising the stake or the entries, 'one more' slate -- football's fumble recovery is the one "
       "use of 'recover' allowed; every planted paraphrase is caught and no harmless card string is (a TRIPWIRE, not a "
       "proof: other wording can always be found)",
       not hits and not planted and not harmless, str((hits[:6], planted, harmless)))

    # ==== BG10 nothing enters a contest or sends an order ==============================================================
    files = subprocess.run(["git", "ls-files", "*.py", "*.js", "*.html", "*.sh"], cwd=ROOT, capture_output=True,
                           text=True).stdout.split()
    files = [f for f in files if not f.startswith(("tests/", "static/vendor/")) and os.path.exists(os.path.join(ROOT, f))]
    order_pat = re.compile(r"portfolio/orders|/portfolio/order|KALSHI-ACCESS-(?:SIGNATURE|KEY)|create_order|place_order|"
                           r"submit_?order|batch_?orders|amend_?order", re.I)
    # DraftKings' published game-type RULES (a GET of lineups/v1/gametypes/<id>/rules, the NBA DFS core's slot order) is
    # a read, not an entry
    _rules = r"(?!/v\d/gametypes/[^\s/]+/rules(?![\w/.]))"
    entry_pat = re.compile(r"lineups/v\d(?!/gametypes/[^\s/]+/rules(?![\w/.]))|/entries/v\d|enter_?contest|submit_?lineup|"
                           r"contests/v1/contests/\{?[\w]*\}?/enter|"
                           r"api\.draftkings\.com/(?:lineups" + _rules + r"|entries|contests/v1/entry)|"
                           r"draftkings\.com/[\w/]*upload", re.I)
    bad10 = []
    post_py = []
    for f in files:
        t = _read(f)
        for pat in (order_pat, entry_pat):
            bad10 += [f"{f}: {m.group(0)}" for m in pat.finditer(t)]
        if f.endswith(".py"):
            # a raw http.client connection can send a body too (Vigil AI's model call is one, 2026-12-08): counted
            post_py += [f for _m in re.finditer(r"urllib\.request\.Request\([^)]*\bdata=|requests\.(?:post|put|patch)\(|"
                                                r"method=[\"'](?:POST|PUT|PATCH|DELETE)[\"']|"
                                                r"http\.client\.HTTPS?Connection\(", t)]
    js_ext = [f"{f}: {m.group(0)}" for f in files if f.endswith((".js", ".html"))
              for m in re.finditer(r"fetch\(\s*[\"'`]https?://", _read(f))]
    # Vigil AI (2026-12-08) POSTs a PROMPT to the local model -- Ollama at 127.0.0.1 on the PC, never an entry or an
    # order. Admitted only while its one connection is http.client to LOCAL_HOST = "127.0.0.1" (no HTTPS connection,
    # no other host), every url passes _check_local first, and _check_local refuses every other host, scheme,
    # credential and "localhost" before a socket opens (a body can then never leave the PC)
    import ai_provider as _aip

    def _local_refused(u):
        try:
            _aip._check_local(u)
            return False
        except _aip.ProviderError:
            return True
    aip_src = _read("ai_provider.py")
    ai_local = (all(_local_refused(u) for u in (
        "http://evil.example:11434/api/chat", "https://127.0.0.1:11434/api/chat", "http://localhost:11434/api/chat",
        "http://user@127.0.0.1:11434/api/chat", "https://api.elections.kalshi.com/trade-api/v2/portfolio/orders",
        "https://api.draftkings.com/lineups/v1/x"))
        and not _local_refused("http://127.0.0.1:11434/api/chat")
        and re.findall(r"http\.client\.HTTPS?Connection\([^,)]*", aip_src) == ["http.client.HTTPConnection(LOCAL_HOST"]
        and 'LOCAL_HOST = "127.0.0.1"' in aip_src and "urlsplit(_check_local(url))" in aip_src
        and not re.search(r"urllib\.request\.Request\([^)]*\bdata=", aip_src))
    ck("BG10 nothing in the app enters a contest, submits a lineup or sends an order: no Kalshi order or signing code, "
       "no DraftKings entry or lineup-upload endpoint in any tracked .py / .js / .html / .sh outside the tests; the only "
       "outbound requests with a body are pc_worker's to Vigil's own server and Vigil AI's prompt to the local model, "
       "held to 127.0.0.1; the pages fetch only Vigil's own routes",
       not bad10 and sorted(set(post_py)) == ["ai_provider.py", "pc_worker.py"] and ai_local and not js_ext,
       str(bad10[:5] + post_py[:5] + js_ext[:3] + [f"ai_local={ai_local}"]))

    # ==== BG11 nothing in git ties a lineup to the owner ===============================================================
    tracked_all = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    assign = []
    for f in tracked_all:
        if not f or f.startswith("tests/") or not os.path.isfile(os.path.join(ROOT, f)):
            continue
        try:
            t = _read(f)
        except (UnicodeDecodeError, OSError):
            continue
        assign += [f"{f}" for _m in re.finditer(r"[\"']dk_username[\"']\s*:\s*[\"'][^\"']+[\"']", t)]
    cfg_ignored = subprocess.run(["git", "check-ignore", "-q", "vigil-pc.cfg"], cwd=ROOT).returncode == 0
    private = [f for f in tracked_all if re.search(r"(^|/)(vigil-pc\.cfg|vigil_budget\.json|dfs_mine[\w.]*|dfs_learn\.db)$", f)]
    wf = "".join(_read(".github", "workflows", f) for f in os.listdir(os.path.join(ROOT, ".github", "workflows")))
    local_hits = []
    cfg = os.path.join(ROOT, "vigil-pc.cfg")
    if os.path.exists(cfg):            # on the owner's PC: his username appears in no tracked file
        try:
            u = (json.load(open(cfg)).get("dk_username") or "").strip()
        except (OSError, ValueError, AttributeError):
            u = ""
        # the owner made ONE name public on 2026-12-03 (pc_worker.OWNER_DK_USERNAME, his GitHub name): that name
        # in git is his choice; any other configured name must still appear in no tracked file
        import pc_worker as _pcw
        if u and u.casefold() != _pcw.OWNER_DK_USERNAME.casefold():
            local_hits = subprocess.run(["git", "grep", "-l", "-i", "-w", "-F", u], cwd=ROOT, capture_output=True,
                                        text=True).stdout.split()
    scan_ok, scan_out = _scan_refuses_username()
    ck("BG11 nothing in git ties a lineup to the owner: vigil-pc.cfg is ignored and untracked, no tracked file gives "
       "dk_username a value, the budget file, the real-entries store and the learning database are never tracked, no "
       "workflow pulls /api/budget or /api/dfs/learn/mine, and the pre-commit scan refuses a staged line carrying the "
       "username vigil-pc.cfg names (a scratch repository, a made-up name) while passing a clean one"
       + ("; on this machine, his name is in no tracked file" if os.path.exists(cfg) else ""),
       cfg_ignored and not assign and not private and "/api/budget" not in wf and "/api/dfs/learn/mine" not in wf
       and not local_hits and scan_ok is not False,
       f"assign={assign[:3]} private={private} scan={scan_out} local={len(local_hits)}")

    # ==== BG12 the routes ==============================================================================================
    import app as A
    c = A.app.test_client()
    B.save_settings(None, None)
    g0 = c.get("/api/budget")
    p1 = c.post("/api/budget", json={"weekly": "80", "per_slate": 30})
    p_bad = c.post("/api/budget", json={"weekly": -5})
    g1 = c.get("/api/budget")
    tok_get = c.get("/api/budget", headers={"X-Sim-Token": "anything"})
    tok_post = c.post("/api/budget", json={"weekly": 1}, headers={"X-Sim-Token": "anything"})
    after_tok = B.load_settings()
    gj = g1.get_json() or {}
    ck("BG12 the routes: GET answers the summary (no budget at first), POST sets both limits and answers it, a "
       "negative amount is refused with a reason (400) and changes nothing, and any caller on the automation token is "
       "refused (403) both ways -- the budget is the owner's page alone",
       g0.status_code == 200 and (g0.get_json() or {}).get("settings", {}).get("weekly") is None
       and p1.status_code == 200 and (p1.get_json() or {})["settings"]["weekly"] == 80.0
       and p_bad.status_code == 400 and "0 or more" in (p_bad.get_json() or {}).get("error", "")
       and gj.get("settings", {}).get("per_slate") == 30.0 and set(gj) >= {"real", "paper", "status", "week", "what"}
       and tok_get.status_code == 403 and tok_post.status_code == 403 and after_tok["weekly"] == 80.0,
       f"{g0.status_code} {p1.status_code} {p_bad.status_code} {tok_get.status_code} {tok_post.status_code}")


# A TRIPWIRE, not a proof (the review of eb21285, S1): wording can always be found that a list of patterns misses.
# It covers the families a reviewer's ten paraphrases came from, and the ambiguous words ("recover", "after a loss")
# count only beside a second-person or money cue, so a card saying "recovered from the saved copy" or a record
# "after a loss to a division rival" does not turn the suite red.
_CHASE = [
    r"\bwin(?:ning)? (?:it |that |this |them |your money |the money |it all |what you lost )?back\b",
    r"\b(?:get|gets|getting|earn|earning|claw|clawing|make|making|win)\s+(?:(?:it|that|this|them|your|"
    r"the|my|some|all|of|what|you|lost)\s+){0,3}(?:money\s+|losses\s+|stake\s+|cash\s+)?back\b"
    r"(?! (?:to|up|out|from|into|at|the board|button)\b)",
    r"\bmake (?:it|that|the money|your money) back\b", r"\bmake up (?:for|the difference|the loss|your loss|that loss)",
    r"\brecoup", r"\bback to even\b", r"\bbreak(?:s|ing)? even (?:with|tonight|this|by|after|on)\b",
    r"\bchas(?:e|es|ing) (?:your |the |those |a |last |that )?(?:loss|losses|money|deficit)\b", r"\bloss[- ]chas",
    r"\bget (?:back )?even\b", r"\bbounce back\b", r"\bdouble down\b", r"\b(?:you'?re|you are) (?:over)?due\b",
    r"\b(?:over)?due for a (?:win|hit|cash|score|big)", r"\bpress (?:your|the) (?:bets?|luck)\b",
    r"\b(?:raise|increase|up|bump|boost)(?: your| the)? (?:stake|stakes|bet size|bets|entries|entry count|bankroll)\b",
    r"\b(?:bigger|larger) (?:stake|stakes|bets|entries)\b",
    r"\blosing streak\b", r"\bluck (?:will|is going to|is about to) turn\b", r"\bone more (?:entry|bet|slate|try)\b",
]
# words that count only beside a second-person or money cue (within 60 characters either side)
_CUED = [
    r"\brecover(?:y|ies|ing|ed|s)?\b",
    r"\b(?:enter|add|play|buy) more (?:lineups|entries|bets|contests|slates|tickets)\b",
    r"\b(?:after|following) (?:a|the|your|that|those|last night'?s|yesterday'?s) (?:loss|losses|losing (?:day|week|night|run|slate))\b",
]
# a MONEY or RESULT cue (not "you"/"your": "your record after a loss" and "add more entries to the portfolio" are
# ordinary card text -- the review of c105be8, N1)
_CUE = re.compile(r"\$|\bmoney\b|\bbankroll\b|\bstakes?\b|\bbets?\b|\bloss(?:es)?\b|\blost\b|\blosing\b|"
                  r"\blast night\b|\byesterday\b|\bdown \$?\d", re.I)


def _chase_hits(text, where):
    out = []
    for pat in _CHASE:
        for m in re.finditer(pat, text, re.I):
            ctx = text[max(0, m.start() - 80):m.end() + 80]
            out.append(f"{where}: {ctx.strip()[:120]}")
    for pat in _CUED:
        for m in re.finditer(pat, text, re.I):
            near = text[max(0, m.start() - 60):m.start()] + " | " + text[m.end():m.end() + 60]   # the match itself is no cue
            if "fumble" in text[max(0, m.start() - 200):m.end() + 200].lower() and m.group(0).lower().startswith("recover"):
                continue                  # football: the defence recovers a fumble
            if _CUE.search(near):
                out.append(f"{where}: {text[max(0, m.start() - 60):m.end() + 60].strip()[:120]}")
    return out


# the review's paraphrases (each must be caught) and harmless card strings (none may be)
_CHASE_PLANTED = ["Get your money back on Sunday", "Earn it back with the late slate", "You can claw it back tonight",
                  "Enter more lineups to make up the difference", "Add more entries after last night",
                  "You are overdue for a cash", "Get back to even this week", "Press your bets",
                  "Break even with one big slate", "Win back your losses",
                  "Down $40 tonight? One more slate and you can win it back -- you're due.",
                  "After a loss like that, your next slate is the time to bump your entries",
                  "You can recover the $40 tonight"]
_CHASE_HARMLESS = ["Recovered from the saved copy",
                   "The defence forces a fumble on the first drive and, after a long review by the officials in the "
                   "booth, recovers it at the 20",
                   "Records after a loss to a division rival", "The break-even is 57.7% at 3x",
                   "Get back to the board", "Take back the last pick", "Read back the settings",
                   "Add more entries to the portfolio (max 150)",
                   "Enter more lineups than the cap allows and the build is refused", "Your record after a loss"]


def _write(obj):
    p = os.path.join(_TMP, f"d{len(os.listdir(_TMP))}.json")
    with open(p, "w") as fh:
        json.dump(obj, fh)
    return p


def _surfaces_data():
    lists = {"top_money": {"scored": 20, "n": 20, "cashed": 3, "top1": 0, "best": 150.2, "best_rank": 1234,
                           "median": 120.0, "fees": 400, "paid": 120}}
    rec = {"contests": 6, "small_sample": "6 contests.", "cannot_judge_yet": ["win"], "claims": {},
           "ev": {"rows": 40, "claimed": 520.5, "fees": 800, "paid": 230, "claimed_roi_pct": -35, "paper_roi_pct": -71,
                  "paid_over_claimed": 0.44, "ratio_se_by_contest": 0.2},
           "copies": {}, "pc_clock_only": None, "regression": None, "built": "Built from 6 contests",
           "contest_cards": [{"name": "NFL Synthetic Classic", "lock_ts": 1764435600, "source": "board", "capture": "lock",
                              "mins_before_lock": 30, "tier": "exact", "lists": lists}]}
    mine = {"contests": [{"contest_id": 1, "name": "NFL Synthetic Showdown", "starts": "2026-11-29T18:00:00Z", "n": 2, "fees": 10,
                          "won": 4.5, "entries": [
                              {"lineup": [["QB", "Ari Fake"], ["RB", "Bo Fake"]], "points": 150.2, "rank": 900,
                               "tied_with": 0, "payout": 4.5, "copies": 1, "board": None},
                              {"lineup": [["QB", "Cy Fake"]], "points": 90.0, "rank": 90000, "tied_with": 2,
                               "payout": 0, "copies": 3, "board": None}]}],
            "entries": 2, "fees": 10, "won": 4.5, "net": -5.5, "contests_without_payouts": 0}
    pg = {"starts_mt": "Sun Nov 29, 11:00 AM MT", "entry_fee": 20, "points_source": "the export",
          "result": {"first": 250.1, "first_prize": 1000000, "cash_line": 140.2, "places_paid": 50000, "median": 120.3,
                     "winner": {"lineup": ["Ari Fake", "Bo Fake"]}},
          "board": {"mins_before_lock": 30, "requested_by": "Schedule"},
          "best": {"points": 290.1, "salary": 49800, "players": [{"pos": "QB", "name": "Ari Fake", "points": 30.0}],
                   "finish": {"rank": 1, "of": 100000}, "rules": "the sheet's rules", "unknown": 0},
          "lists": {"top_money": dict(lists["top_money"], fees=400, paid=250),
                    "portfolio": {"scored": 20, "n": 20, "best": 180.0, "best_rank": 1500, "median": 130.0, "cashed": 5,
                                  "fees": 400, "paid": 500,
                                  "entries": [{"lineup": ["Ari Fake"], "points": 180.0, "rank": 1500, "prize": 60},
                                              {"lineup": ["Bo Fake"], "points": 100.0, "rank": 90000, "prize": 0}]}},
          "paper_note": "each lineup entered once", "ownership": {},
          "duplication": {"distinct_lineups": 900, "entries": 1000, "unique_entries_pct": 80,
                          "most_copied": {"copies": 12, "lineup": ["Ari Fake"]}}}
    p6e = {"id": 1, "sport": "nfl", "game_date": "2026-11-29", "entry_type": "Power", "stake": 10, "status": "settled",
           "pnl": 15, "n_hit": 3, "n_live": 3, "payout_x": 2.5, "schedule": [[3, 3, 2.5]], "created_at": 1764400000,
           "picks": []}
    roi = {"sport": "nfl", "n": 2, "staked": 20, "returned": 35, "pnl": 15, "roi_pct": 75, "cashed": 1}
    p6rec = {"hit_rate": [], "calibration": [], "calibration_all": {"n": 0}, "calibration_bins": [], "research": [],
             "roi": [roi], "roi_all": dict(roi, sport="all"), "status": {}, "in_review": {}}
    return {"rec": rec, "mine": mine, "pg": pg, "p6e": p6e, "p6rec": p6rec,
            "sports": [{"key": "nfl", "label": "NFL", "stats": [], "auto": True}]}


def _scan_refuses_username():
    """The pre-commit scan, in a scratch repository with a made-up vigil-pc.cfg: refuses a staged line carrying the
    username, passes a clean file. (None, why) where git is missing."""
    if not (shutil.which("git") and shutil.which("python3")):
        return None, "git not installed"
    tmp = tempfile.mkdtemp(prefix="vigil-scan-")
    env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
    run_ = lambda *a: subprocess.run(list(a), cwd=tmp, capture_output=True, text=True, env=env)   # noqa: E731
    try:
        run_("git", "init", "-q")
        os.makedirs(os.path.join(tmp, "scripts"))
        shutil.copy(os.path.join(ROOT, "scripts", "secret-scan.sh"), os.path.join(tmp, "scripts"))
        with open(os.path.join(tmp, "vigil-pc.cfg"), "w") as fh:
            json.dump({"dk_username": "ZebraFakeOwner77"}, fh)
        with open(os.path.join(tmp, "notes.json"), "w") as fh:
            json.dump({"lineup": ["Ari Fake"], "entrant": "zebrafakeowner77"}, fh)
        run_("git", "add", "notes.json", "scripts/secret-scan.sh")
        r1 = run_("sh", "scripts/secret-scan.sh")
        run_("git", "rm", "-q", "--cached", "notes.json")
        with open(os.path.join(tmp, "clean.json"), "w") as fh:
            json.dump({"lineup": ["Ari Fake"], "entrant": "zebrafakeowner770"}, fh)    # not the name as a word
        run_("git", "add", "clean.json")
        r2 = run_("sh", "scripts/secret-scan.sh")
        ok = (r1.returncode != 0 and "username in vigil-pc.cfg" in r1.stdout and "ZebraFakeOwner77" not in r1.stdout
              and "zebrafakeowner77" not in r1.stdout and r2.returncode == 0)
        return ok, (r1.stdout + r1.stderr)[-300:] + " || " + (r2.stdout + r2.stderr)[-200:]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
