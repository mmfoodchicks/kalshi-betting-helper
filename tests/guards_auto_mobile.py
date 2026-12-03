"""Guards for the phone-width pass (2026-12-03; the owner's section 17, UI and mobile). Every card added in the
2026-12-02 sprint is drawn by the REAL page -- the template as the app renders it, every script and the stylesheet
-- in Chromium at 412 px wide (deviceScaleFactor 1), its data answered from fixtures made by the app's own code where
it has one, every fold opened, and measured (tests/mobile_harness.js):

  MB1  NBA DFS (the NBA tab): the pool table with every status, a player's breakdown with the owner's controls,
       the injury watch with changes, three built lineups
  MB2  the NFL Battle Royale draft board, mid-draft (recommendation, roster, board, players left)
  MB3  the budget card at its limit, with the sheet's note
  MB4  the DFS learning record (the committed record) and the owner's REAL entries
  MB5  Real fields and the postgame: a classic Millionaire and a showdown (committed summaries and postgames)
  MB6  the NFL projection label on the week board's summary line
  MB7  the game viewer's Players tab with two players opened (a real piece, 60 simulated games)
  MB8  the NBA DFS pool table's columns, in the owner's order: name, position(s), team / opponent, salary, mean,
       median, p90, minutes, value (points per $1K), status with its read time (Mountain), flags

Each card must leave the page at most 412 px wide (document.scrollingElement.scrollWidth), hold nothing past the
screen's edge outside a box that scrolls sideways, and keep every button, link, field and fold at 32 px or more.
Without node, Playwright or its Chromium (CI's runner may lack them) the browser checks are skipped and say why;
the static checks still run. Screenshots only with VIGIL_MOBILE_SHOTS=<folder> (never committed). Alone:

    VIGIL_NO_BG=1 python3 tests/guards_auto_mobile.py      # exits 1 on any failed check
"""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
W = 412
_NODE_PATHS = ("/opt/node-tools/node_modules", "/usr/local/lib/node_modules", "/usr/lib/node_modules",
               "/usr/local/lib/node_modules_global")


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def _playwright():
    """(node, NODE_PATH) where node can load Playwright and its Chromium is installed, else (None, why)."""
    node = shutil.which("node")
    if not node:
        return None, "node is not installed"
    paths = [p for p in (os.environ.get("NODE_PATH") or "").split(os.pathsep) if p] + list(_NODE_PATHS)
    env = dict(os.environ, NODE_PATH=os.pathsep.join(p for p in paths if os.path.isdir(p)))
    try:
        r = subprocess.run([node, "-e", "const p = require('playwright').chromium.executablePath(); "
                                        "process.stdout.write(require('fs').existsSync(p) ? 'ok' : 'missing ' + p)"],
                           capture_output=True, text=True, env=env, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"node could not run ({type(e).__name__})"
    if r.stdout.strip() != "ok":
        return None, ("Playwright is not installed for node" if "Cannot find module" in r.stderr
                      else f"Playwright's Chromium is not installed ({(r.stdout or r.stderr).strip()[:120]})")
    return node, env["NODE_PATH"]


# ---- fixtures, each from the app's own code where it has one ------------------------------------------------------
_DFS_OPEN = """
  const $ = (id) => document.getElementById(id);
  document.querySelector('[data-tab="sim"]').click();
  $("simMode").value = "dfs"; simModeChange();
  $("dfsSport").value = "nfl"; $("dfsSport").dispatchEvent(new Event("change"));
  await __sleep(500);
"""


def _nba_fixture(A, now):
    """The NBA DFS card's answers off the real routes: a committed DraftKings file, synthetic projections in the
    projection module's shape (some players out, questionable, stale or role-flagged), three lineups from the
    real optimizer, the injury watch's own view with changes laid on, one player with the owner's words."""
    import nba_dfs as N
    import nba_dfs_live
    text = _read("research", "data", "fixtures", "nba_dfs", "DKSalaries_157582.csv")
    slate = N.parse_csv(text)
    rng = random.Random(7)
    players = []
    for i, p in enumerate(slate["players"]):
        m = max(0.0, p["salary"] / 1000.0 * 5.0 * rng.uniform(0.7, 1.3))
        sd = 0.25 * m + 3
        level = "out" if i % 19 == 3 else "questionable" if i % 13 == 5 else "active"
        st = {"value": level, "level": level, "source": "ESPN injury report", "read_ts": now - 1800 - 60 * (i % 7)}
        if i % 29 == 11:
            st = dict(st, read_ts=None, source="the projection's status word (no read time)")
        flags = [["dnp_risk"], ["low_minutes", "returning"], ["back_to_back"], []][i % 4] if i % 3 == 0 else []
        players.append({"dk_id": p["id"], "name": p["name"], "team": p["team"], "salary": p["salary"],
                        "fp": {"mean": m, "median": m - 0.4, "p10": max(0, m - 1.28 * sd), "p25": max(0, m - 0.67 * sd),
                               "p75": m + 0.67 * sd, "p90": m + 1.28 * sd, "p95": m + 1.64 * sd, "sd": sd},
                        "minutes": {"mean": 18 + (i % 18), "p10": 8 + (i % 9), "p50": 18 + (i % 18), "p90": 30 + (i % 9)},
                        "status": st, "flags": flags, "stats": {"pts": round(m * 0.5, 1), "reb": 4.2, "ast": 3.1},
                        "dd_prob": 0.12, "td_prob": 0.01, "fp_per_min": 1.02, "starter": i % 2 == 0})
    joined = N.join_projections(slate, {"players": players, "worlds": None, "meta": {"synthetic": True}})
    keep = A._nba_dfs_proj
    A._nba_dfs_proj = lambda s: N.live_overlay(s, N.join_projections(s, {"players": players, "worlds": None,
                                                                       "meta": {"synthetic": True}}))
    try:
        c = A.app.test_client()
        sl = c.post("/api/nba/dfs/slate", json={"csv": text}).get_json()
        built = c.post("/api/nba/dfs/build", json={"csv": text, "settings": {"n": 3}}).get_json()
    finally:
        A._nba_dfs_proj = keep
    # the games are tonight: a breakdown shows the owner's controls only before his game tips
    shift = (now + 3 * 3600) - (sl.get("first_start_ts") or now)
    sl["first_start_ts"] = (sl.get("first_start_ts") or now) + shift
    for row in sl["players"]:
        if row.get("start_ts"):
            row["start_ts"] += shift
    sl["read_ts"] = now
    out = next(r for r in sl["players"] if r["avail"] == "out")
    q = next(r for r in sl["players"] if r["avail"] == "confirm")
    star = max(sl["players"], key=lambda r: r["salary"])
    star["owner"] = {"label": "OWNER-CONFIRMED", "status": {"kind": "starting", "ts": now - 600},
                     "minutes": {"limit": 28.5, "ts": now - 600}, "tip_ts": star["start_ts"]}
    try:
        live = nba_dfs_live.view(slate, since=now - 7200)
    except Exception as e:                     # the watch's own view: a fixture without it still draws the card
        live = {"games": [], "error": f"{type(e).__name__}"}
    live = dict(live or {}, every_s=300, window_s=5400, recalc_ts=now - 120, n_changes=2,
                starters="No automatic source confirms a starter; only what you type is OWNER-CONFIRMED.",
                changes=[{"kind": "status", "name": out["name"], "from": "questionable", "to": "out",
                          "from_word": "may play", "to_word": "will not play", "ts": now - 900},
                         {"kind": "proj", "name": star["name"], "mean_from": 48.2, "mean_to": 51.9,
                          "minutes_from": 33.0, "minutes_to": 35.5, "ts": now - 120}])
    return {"slate": sl, "build": built, "live": live, "csv": text, "open": [out["id"], q["id"], star["id"]],
            "confirmed": [q["id"]]}, joined


def _br_table(now):
    """A Battle Royale table in nfl_br's shape (its own pack): 64 players over four games, 600 joint worlds."""
    import nfl_br
    rng = random.Random(11)
    teams = ["KC", "BUF", "PHI", "DAL", "SF", "SEA", "DET", "GB"]
    shape = {"QB": (19, 7), "RB": (13, 7), "WR": (12, 7), "TE": (8, 5)}
    n = 600
    team_w = {t: [rng.gauss(0, 1) for _ in range(n)] for t in teams}
    players = []
    for ti, t in enumerate(teams):
        opp = teams[ti ^ 1]
        game = f"{teams[ti & ~1]} @ {teams[ti | 1]}"
        for pos, k in (("QB", 1), ("RB", 2), ("WR", 3), ("TE", 2)):
            for j in range(k):
                mu, sd = shape[pos]
                mu *= 1.0 - 0.25 * j
                pts = [max(-2.0, mu + sd * (0.6 * team_w[t][w] + 0.8 * rng.gauss(0, 1))) for w in range(n)]
                srt = sorted(pts)
                players.append({"name": f"{['Christopher', 'Jonathan', 'Alexander', 'Maximilian'][j % 4]} "
                                        f"{['Saint-Brown', 'Smith-Njigba', 'Valdes-Scantling', 'Amon-Ra'][ti % 4]} {t}{pos}{j}",
                                "pos": pos, "team": t, "opp": opp, "game": game, "kickoff": "Sun 11:00 AM MT",
                                "mean": round(sum(pts) / n, 2), "median": round(srt[n // 2], 2),
                                "p90": round(srt[int(0.9 * n)], 2), "p95": round(srt[int(0.95 * n)], 2), "sd": sd,
                                "w": nfl_br.pack(pts)})
    t = {"version": 1, "season": 2026, "week": 14, "status": "ok", "built_ts": now - 600, "secs": 1.0,
         "source": "engine", "source_note": "the tournament engine's worlds (synthetic, for this check)",
         "n_worlds_summary": n, "n_worlds": n, "scale": nfl_br.SCALE, "players": players, "age_s": 600,
         "roster": {"slots": ["QB", "RB", "WR", "WR", "TE", "FLEX"], "bench": 1, "rounds": 7},
         "scoring_note": "DraftKings' explainer lists pass TD 4 and the rest, item for item",
         "unknown": ["pod size (typed by the owner)", "payouts", "the exact slate (tick its games)",
                     "how opponents draft (no ADP)"]}
    by_pos = {}
    for p in sorted(players, key=lambda p: -p["mean"]):
        by_pos.setdefault(p["pos"], []).append(p)
    order = by_pos["WR"][:3] + by_pos["RB"][:3] + by_pos["QB"][:2] + by_pos["TE"][:1] + by_pos["WR"][3:6]
    picks = [{"name": p["name"], "pos": p["pos"], "team": p["team"]} for p in order]
    return t, picks


def _viewer_fixture(now):
    """A real viewer piece (nfl_viewer.build_game on the deep engine's tables, 60 games, the viewer guard's stub
    roster) served the way the route serves it: the head and one game."""
    import nfl_deep_sim as E
    import nfl_projection
    import nfl_viewer as V
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import guards_viewer as VP
    T = E.tables()
    hp, ap = E.league_profile(T, "GB"), E.league_profile(T, "CAR")
    keep = V.flavor
    V.flavor = lambda season: ({}, 0)
    try:
        piece = V.build_game(2026, 14, "GB", "CAR", now + 86400, "Packers", "Panthers", by="the PC",
                             rows=VP._stub_rows(), profs={"GB": hp, "CAR": ap}, T=T, n=60)
    finally:
        V.flavor = keep
    head = {k: piece[k] for k in piece if k != "games"}
    head.update(age_s=60, started=False, k=0, projection_meta=nfl_projection.safe(nfl_projection.viewer, piece))
    body = '{"head":' + json.dumps(head) + ',"game":' + piece["games"][0] + "}"
    week = {"week": 14, "games": [{"home": "GB", "away": "CAR", "home_name": "Packers", "away_name": "Panthers",
                                   "p_home_deep": 0.62, "exp_home_deep": 24.1, "exp_away_deep": 19.8,
                                   "deep_n_sims": 5000}]}
    return body, week, head["projection_meta"]


def _mine_fixture():
    lu = [["QB", "Christopher Saint-Brown"], ["RB", "Jonathan Smith-Njigba"], ["WR", "Alexander Valdes-Scantling"],
          ["WR", "Maximilian Amon-Ra"], ["WR", "Bo Fake"], ["TE", "Cy Fake"], ["FLEX", "Di Fake"], ["DST", "Packers"]]
    return {"contests": [{"contest_id": 1, "name": "NFL $2.5M Fantasy Football Millionaire [$1M to 1st]",
                          "starts": "2026-11-29T18:00:00Z", "n": 2, "fees": 40, "won": 25, "kind": "classic",
                          "entries": [{"lineup": lu, "points": 171.42, "rank": 12045, "tied_with": 3, "payout": 25,
                                       "copies": 1, "board": {"source": "board", "capture": "lock", "expected_copies": 0.4,
                                                              "cash_pct": 21.3, "top1_pct": 1.1, "win_pct": 0.0004,
                                                              "ev": 18.2, "proj": 140.1}},
                                      {"lineup": lu[::-1], "points": 120.0, "rank": 98000, "tied_with": 0, "payout": 0,
                                       "copies": 2, "board": None}]}],
            "entries": 2, "fees": 40, "won": 25, "net": -15, "contests_without_payouts": 0}


def _budget_fixture(now):
    """budget.summary itself, at its limit: $100 a week, $50 a slate, $100 recorded (run()'s scratch ledger)."""
    import budget as B
    import store
    B.save_settings(100, 50)
    store.add_bet("dfs", "NFL Millionaire, 20 entries", "entries", 60.0, None)
    store.add_bet("nfl", "KC moneyline", "yes", 40.0, 55)
    return B.summary(now=now, export_rows=[(now - 3600, 60.0, 25.0, 20)])


def _cards(A, now):
    """Every card: (name, root selector, snippet, its answers). The routes' answers come through the real routes
    (the test client) wherever the app has one that reads committed data."""
    import nfl_projection
    c = A.app.test_client()
    api = {}
    cards = []
    api["/api/tiers"] = c.get("/api/tiers").get_json()      # the page's boot reads it before wiring the tabs
    # the scratch deep store is empty, so these read the committed record, summaries and postgames
    api["/api/dfs/learn"] = c.get("/api/dfs/learn").get_json()
    api["/api/dfs/fields"] = c.get("/api/dfs/fields").get_json()
    for cid in (198107824, 198214967):
        api[f"/api/dfs/fields?cid={cid}"] = c.get(f"/api/dfs/fields?cid={cid}").get_json()
    api["/api/dfs/learn/mine"] = {"mine": _mine_fixture(), "ts": now}
    api["/api/budget"] = _budget_fixture(now)

    nba, _j = _nba_fixture(A, now)
    api["/api/nba/dfs/slate"] = nba["slate"]
    api["/api/nba/dfs/build"] = nba["build"]
    api["/api/nba/dfs/live"] = nba["live"]
    cards.append(("nba_dfs", "#nbaDfs", """
  document.querySelector('[data-tab="nba"]').click();
  await __sleep(500);
  const el = document.getElementById("nbaDfs");
  nbaDfsShow(el);
  _ND.csv = __F.csv; _ND.source = "your file DKSalaries.csv";
  await _ndReadSlate(el);
  _ndSettings.n = "3";
  await _ndBuild(el);
  _ND.live = __F.live; _ND.confirmed = __F.confirmed.slice();
  for (const id of __F.open) _ND.open[id] = true;
  _ndDraw(el);
""", {"csv": nba["csv"], "live": nba["live"], "open": nba["open"], "confirmed": nba["confirmed"]}))

    table, picks = _br_table(now)
    api["/api/nfl/br/table"] = table
    cards.append(("nfl_br", "#nflBrBox", _DFS_OPEN + """
  nflBrMount();
  document.getElementById("nflBrDet").open = true;
  for (let i = 0; i < 40 && !_br.table; i++) await __sleep(100);
  _br.st.picks = __F.picks; _br.st.pod = 6; _br.st.seat = 3;
  _brRecompute();
""", {"picks": picks}))

    cards.append(("budget", "#dfsBudgetBox", _DFS_OPEN + """
  $("dfsLineups").value = 20; $("dfsEntry").value = 3;
  await loadVigilBudget();
""", None))

    cards.append(("learning_record", "#dfsLearnBox", _DFS_OPEN + """
  await loadDfsLearn();
""", None))

    for cid, name in ((198107824, "fields_classic"), (198214967, "fields_showdown")):
        cards.append((name, "#dfsFields", _DFS_OPEN + f"""
  await loadDfsFields();
  document.querySelector("#dfsFields details").open = true;
  await loadDfsField({cid});
""", None))

    body, week, vmeta = _viewer_fixture(now)
    api["/api/nfl/viewer"] = body
    wb = nfl_projection.safe(nfl_projection.week_board, {"n_games": 16, "week": 14}, 14)
    cards.append(("projection_label", "#nflWeekSummary", """
  document.querySelector('[data-tab="nfl"]').click();
  await __sleep(400);
  document.getElementById("nflWeekSummary").innerHTML = nflProjLine({projection_meta: __F.meta})
    + "<b>16</b> games · Week 14 · 5,000 sims/game · <i>the week board</i>";
""", {"meta": wb or vmeta}))

    cards.append(("viewer_players", "#nvOverlay", """
  document.querySelector('[data-tab="nfl"]').click();
  await __sleep(400);
  _nflWeekData = __F.week;
  nvOpen("GB", "CAR");
  for (let i = 0; i < 50 && !document.querySelector('[data-nv="tab"][data-tab="players"]'); i++) await __sleep(100);
  document.querySelector('[data-nv="tab"][data-tab="players"]').click();
  await __sleep(300);
  for (const k of [0, 1]) { const rows = document.querySelectorAll('[data-nv="pexp"]'); if (rows[k * 2]) rows[k * 2].click(); await __sleep(200); }
""", {"week": week}))
    return api, cards


def _browser_checks(ck, node, node_path):
    import app as A
    now = time.time()
    html = A.app.test_client().get("/").get_data(as_text=True)
    api, cards = _cards(A, now)
    shots = os.environ.get("VIGIL_MOBILE_SHOTS") or None
    tmp = tempfile.mkdtemp(prefix="vigil-mobile-spec-")
    try:
        spec = {"html": html, "static_dir": os.path.join(ROOT, "static"), "api": api, "width": W, "shots_dir": shots,
                "cards": [{"name": n, "root": r, "js": js, "fixture": fx, "root_fixed": r == "#nvOverlay"}
                          for n, r, js, fx in cards]}
        sp = os.path.join(tmp, "spec.json")
        with open(sp, "w") as fh:
            json.dump(spec, fh)
        try:
            # a hung browser fails ONE check, never the suite (the review of 7432450, S2); the guard takes ~25 s
            r = subprocess.run([node, os.path.join(ROOT, "tests", "mobile_harness.js"), sp], capture_output=True,
                               text=True, env=dict(os.environ, NODE_PATH=node_path), timeout=240)
        except (subprocess.SubprocessError, OSError) as e:
            ck("MB0 the browser harness runs", False, f"{type(e).__name__}: {e}"[:400])
            return
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        res = {x["name"]: x for x in json.loads(r.stdout)}
        if shots:                               # the whole measurement beside the screenshots, for the person checking
            with open(os.path.join(shots, "results.json"), "w") as fh:
                json.dump(res, fh, indent=1)
    except ValueError:
        ck("MB0 the browser harness runs", False, (r.stderr or r.stdout)[-800:])
        return
    labels = {
        "nba_dfs": "MB1 NBA DFS: the pool table (every status, a breakdown with the owner's controls open), the injury "
                   "watch with two changes, three built lineups",
        "nfl_br": "MB2 the NFL Battle Royale board mid-draft: the recommendation, the roster, the board, players left",
        "budget": "MB3 the budget card at its limit with the sheet's note (20 entries x $3)",
        "learning_record": "MB4 the DFS learning record (the committed record) and the owner's REAL entries",
        "fields_classic": "MB5a Real fields and the postgame of a classic Millionaire (committed summary and postgame)",
        "fields_showdown": "MB5b Real fields and the postgame of a showdown (committed summary and postgame)",
        "projection_label": "MB6 the NFL projection label on the week board's summary line",
        "viewer_players": "MB7 the game viewer's Players tab, two players opened (a real piece)",
    }
    for name, lab in labels.items():
        x = res.get(name) or {}
        ov = x.get("overlay")
        ov_ok = ov is None or (ov["box_sw"] <= ov["box_cw"] + 1 and ov["sw"] <= ov["cw"] + 1)
        ok = (x.get("found") and (x.get("shown") or [0])[0] > 10 and (x.get("shown") or [0, 0])[1] > 60
              and x.get("sw", 10 ** 6) <= W and not x.get("wide") and not x.get("small") and not x.get("tiny")
              and ov_ok
              and not x.get("snippet_error"))
        ck(f"{lab}: at {W} px the page is {x.get('sw')} px wide (no sideways scroll), nothing past the screen's edge "
           f"outside a box that scrolls sideways, every tap target 32 px or more, no text under 11 px (the card "
           f"drawn and on screen)",
           bool(ok), json.dumps({k: x.get(k) for k in ("sw", "found", "shown", "wide", "small", "tiny", "overlay", "snippet_error",
                                                        "errors")})[:900])


def _static_checks(ck):
    js = _read("static", "nbadfs.js")
    css = _read("static", "style.css")
    pool = js[js.index("function _ndPoolTable()"):js.index("function _ndDetail(")]
    heads = re.findall(r'th\("(\w+)", "([^"]+)"|<th[^>]*>([^<]+)</th>', pool)
    order = [h[1] or h[2] for h in heads]
    want = ["Player", "Pos", "Team", "Salary", "Mean", "Median", "p90", "Min", "Pts/$1K", "Status", "Flags"]
    ck("MB8 the NBA DFS pool table's columns, in the owner's order: name, position(s), team / opponent, salary, "
       "mean, median, p90, minutes, value (points per $1K), status with its read time in Mountain time, flags -- "
       "each from the payload as served (no figure computed in the browser), an owner's word shown as his word with "
       "the time he typed it; the rest after them",
       order[:len(want)] == want and "const readTs = (p.gate || {}).read_ts;" in pool
       and 'readTs ? `read ${_ndMT(readTs)}` : "no read time"}' in pool and "p.value_per_k" in pool
       # an owner's word is shown as his word with the time he typed it, never as a fresh read (review of 7432450, N1)
       and 'startsWith("OWNER-CONFIRMED") && p.owner && p.owner.status ? `your word, typed ${_ndMT(p.owner.status.ts)}`' in pool
       and "_ndNum(p.ceiling)" in pool and "(p.flags || [])" in pool and "value_per_k = " not in js
       and ".nd-scroll { overflow-x: auto;" in css,
       str(order))


def run(ck):
    """Hermetic alone and inside the main suite: the ledger, the deep store, the boards folder (the NBA slate route
    registers the night's pool there -- the review of 7432450, S1), the budget file and the crypto file point at a
    scratch folder while the fixtures are made, and are put back after."""
    _static_checks(ck)
    node, node_path = _playwright()
    if not node:
        ck(f"MB0 the phone-width browser checks are skipped here: {node_path} (they run where node, Playwright "
           f"and its Chromium are installed); the harness and its cards are in place",
           os.path.exists(os.path.join(ROOT, "tests", "mobile_harness.js")))
        return
    import boardshare
    import deep_cache
    import store
    tmp = tempfile.mkdtemp(prefix="vigil-mobile-")
    keep = (store.DB_PATH, deep_cache.CACHE_DIR, {k: os.environ.get(k) for k in ("VIGIL_BUDGET_PATH", "CRYPTO_DB")},
            boardshare._DIR)
    store.DB_PATH, deep_cache.CACHE_DIR = os.path.join(tmp, "m.db"), os.path.join(tmp, "deep")
    boardshare._DIR = os.path.join(tmp, "boards")
    os.makedirs(boardshare._DIR, exist_ok=True)
    os.environ["VIGIL_BUDGET_PATH"] = os.path.join(tmp, "budget.json")
    os.environ["CRYPTO_DB"] = os.path.join(tmp, "crypto.db")
    try:
        store.init_db()
        _browser_checks(ck, node, node_path)
    finally:
        store.DB_PATH, deep_cache.CACHE_DIR, boardshare._DIR = keep[0], keep[1], keep[3]
        for k, v in keep[2].items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
