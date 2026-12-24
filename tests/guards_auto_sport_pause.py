"""Guards for the paused sports (2026-12-23; section SP). The owner: "Yea, pause UFC and Tennis, once/if Kalshi ever comes
back to utah ill turn them both back on", then "Keep crypto drop soccer".

  SP1  all three are paused in the code, with nothing set on the server or the PC; VIGIL_UFC / VIGIL_TENNIS / VIGIL_SOCCER
       turn one back on without the others; no other sport (crypto among them) can be caught by it
  SP2  paused, nothing of theirs runs: the boards answer None without touching the shared store or the network, the
       prediction log takes no row, the recipes, the lineup comparison and the distance log do nothing, best bets, the live
       tab and the combo maker leave both out, the PC never queues their builds; turned on, the boards are asked for again
  SP3  the pages say it instead of "computing": the board routes, the slips, the UFC DraftKings builder; every other
       sport's builder still answers; the old slips' record is still served
  SP4  the real page at 412 px: both pages show the message once, stop asking, and draw no control that cannot work

    python3 tests/guards_auto_sport_pause.py      # exits 1 on any failed check
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


class _Env(object):
    """The two switches as given (None: not set), put back after."""

    def __init__(self, ufc=None, tennis=None, soccer=None):
        self.want = {"VIGIL_UFC": ufc, "VIGIL_TENNIS": tennis, "VIGIL_SOCCER": soccer}

    def __enter__(self):
        self.keep = {k: os.environ.pop(k, None) for k in self.want}
        os.environ.update({k: v for k, v in self.want.items() if v is not None})
        return self

    def __exit__(self, *a):
        for k, v in self.keep.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def _switch(ck):
    import sport_pause as S
    got = {}
    for name, env in (("unset", {}), ("ufc on", {"ufc": "on"}), ("tennis on", {"tennis": " ON "}), ("soccer on", {"soccer": "1"}), ("junk", {"ufc": "maybe"}), ("off", {"ufc": "off"})):
        with _Env(**env):
            got[name] = [S.paused(x) for x in ("ufc", "tennis", "soccer", "nfl", "crypto")]
    want = {"unset": [True, True, True, False, False], "ufc on": [False, True, True, False, False], "tennis on": [True, False, True, False, False],
            "soccer on": [True, True, False, False, False], "junk": [True, True, True, False, False], "off": [True, True, True, False, False]}
    says = all(f"{n} is paused" in S.message(k) and "<" not in S.message(k) for k, n in (("ufc", "UFC"), ("tennis", "Tennis"), ("soccer", "Soccer")))
    ck("SP1 UFC, tennis and soccer are paused in the code itself, with nothing set on either machine; each has its own switch, which only "
       "a clear \"on\" turns on, and no other sport is caught", got == want and says, str(got))


def _quiet(ck):
    import urllib.request
    import bestbets
    import boardshare
    import combine
    import live
    import predlog
    import soccer
    import tennis_prices
    import ufc_dfs_cmp
    import ufc_distance_log
    import ufc_presets
    import ufc_sim
    asked, net = [], []
    keep = boardshare.nonblocking, urllib.request.urlopen, live._scoreboard, live._LEAGUES, bestbets._memo.copy()
    boardshare.nonblocking = lambda name, *a, **k: asked.append(name)

    def refuse(*a, **k):
        net.append(str(a)[:80])
        raise OSError("no network in this guard")
    urllib.request.urlopen = refuse
    pulls = [n for n in dir(bestbets) if re.fullmatch(r"_[a-z_]+_rows", n) and n not in ("_ufc_rows", "_tennis_rows", "_board_rows")]
    was = {n: getattr(bestbets, n) for n in pulls}
    try:
        with _Env():
            boards = ufc_sim.board() is None and tennis_prices.board() is None and soccer.board() is None
            log = [predlog._harvest_ufc(), predlog._harvest_tennis()] == [0, 0]
            jobs = [ufc_presets.tick(), ufc_presets.tick(force=True), ufc_dfs_cmp.tick(), ufc_distance_log.tick()] == [0, 0, None, 0]
            pc = ufc_presets.pc_build() == {"skipped": "UFC is paused"}
            legs = combine._ufc_legs() == [] and combine._tennis_legs() == [] and combine.window_counts() == {}
            cats = set(combine.CATEGORIES) - set(combine.open_categories()) == {"ufc", "tennis"}
            for n in pulls:
                setattr(bestbets, n, lambda *a, **k: [])
            bestbets._memo["out"] = None
            src = set(bestbets.board("2026-12-23", "2026")["sources"])
            best = not src & {"ufc", "tennis"} and "golf" in src
            tried = []
            live._scoreboard = lambda p: tried.append(p) or {}
            quiet_live = live.confirmed_live() == [] and "football/nfl" in tried and not [p for p in tried if p.startswith("soccer/")]
            silent = asked == [] and net == []
        with _Env(ufc="on", tennis="on", soccer="on"):
            ufc_sim.board(), tennis_prices.board(), soccer.board()
            back = asked == [ufc_sim.BOARD_NAME, "tennis_board", "soccer_board"] and combine.open_categories() == combine.CATEGORIES
            bestbets._memo["out"] = None
            back = back and {"ufc", "tennis"} <= set(bestbets.board("2026-12-24", "2026")["sources"])
    finally:
        boardshare.nonblocking, urllib.request.urlopen, live._scoreboard, live._LEAGUES = keep[:4]
        for n, f in was.items():
            setattr(bestbets, n, f)
        bestbets._memo.update(keep[4])
    # the PC's boards pass: a paused sport's builder answers None for good, so queued it would hold the pass its whole 300 s
    src = open(os.path.join(_ROOT, "pc_worker.py"), encoding="utf-8").read()
    body = src[src.index("def _task_boards():"):src.index("deadline = time.time() + 300")]
    named = [ln.strip() for ln in body.splitlines() if re.search(r"_add\(.*(ufc|tennis|soccer)", ln)]
    tagged = len(named) == 4 and all(re.search(r'sport="(ufc|tennis|soccer)"\)$', ln) for ln in named)
    add = re.search(r"    def _add\(label, fn, sport=None\):\n(?:        .*\n)+", body).group(0)
    import textwrap
    import sport_pause
    q = {}
    for name, env in (("paused", {}), ("on", {"ufc": "on"})):
        box = {"builders": [], "sport_pause": sport_pause}
        exec(textwrap.dedent(add), box)
        with _Env(**env):
            for lab, sp in (("golf", None), ("ufc", "ufc"), ("tennis", "tennis")):
                box["_add"](lab, None, sp)
        q[name] = [x for x, _f in box["builders"]]
    queue = tagged and q == {"paused": ["golf"], "on": ["golf", "ufc"]}
    ok = [boards, log, jobs, pc, legs, cats, best, quiet_live, silent, back, queue]
    ck("SP2 paused, nothing of UFC's, tennis's or soccer's runs: the boards answer None without a look at the shared store or a request, "
       "the prediction log takes no row, the recipes, the lineup comparison and the distance log do nothing, best bets, the live "
       "tab and the combo maker leave them out, the PC never queues their builds; turned on, both are asked for again",
       all(ok), str((ok, asked, net[:3], sorted(src if isinstance(src, set) else []), named, q))[:1500])


def _routes(ck):
    import app as A
    import sport_pause as S
    c = A.app.test_client()
    with _Env():
        u, t, f = c.get("/api/ufc"), c.get("/api/tennis"), c.get("/api/soccer/board")
        pages = [r.status_code == 200 and r.get_json() == {"paused": True, "error": S.message(k)} for r, k in ((u, "ufc"), (t, "tennis"), (f, "soccer"))]
        slips = [c.get("/api/ufc/parlay?legs=3"), c.get("/api/tennis/parlay?legs=3"), c.get("/api/soccer/combo?n=4")]
        refused = [r.status_code == 409 and r.get_json()["error"] == S.message(k) for r, k in zip(slips, ("ufc", "tennis", "soccer"))]
        p = c.get("/api/ufc/presets").get_json()
        record = p["paused"] and "records" in p and "best_wins" in p and p.get("status") != "building"
        dfs = [c.post("/api/simulate/dfs", json=b) for b in ({"sport": "ufc", "csv": "x"}, {"csv": "x"}, {"sport": "f1", "csv": "x"})]
        said = ["paused" in (r.get_json() or {}) for r in dfs]
        builder = said == [True, True, False] and dfs[0].status_code == 409
        meta = c.get("/api/combine/meta").get_json()["categories"]
        chips = "ufc" not in meta and "tennis" not in meta and "nfl" in meta
    with _Env(ufc="on"):
        on = "ufc" in c.get("/api/combine/meta").get_json()["categories"]
    ok = pages + refused + [record, builder, chips, on]
    ck("SP3 the pages say a sport is paused instead of \"computing\" for ever: the three boards, their slip builders, the UFC "
       "DraftKings builder (its default sport too); another sport's builder still answers; the old slips' record is still "
       "served; the cross-sport maker offers neither", all(ok), str((ok, said, u.status_code, t.status_code)))


def _page(ck):
    from guards_auto_mobile import _playwright
    node, node_path = _playwright()
    if not node:
        ck(f"SP4 browser checks skipped here: {node_path} (they run where node, Playwright and Chromium are)", True)
        return
    import app as A
    c = A.app.test_client()
    with _Env():
        api = {k: c.get(k).get_json() for k in ("/api/tiers", "/api/ufc", "/api/tennis", "/api/ufc/presets", "/api/soccer/board")}
    js = """
  const real = window.fetch; let n = 0;
  window.fetch = (u, ...a) => { if (String(u).split("?")[0] === (__F.p === "soccer" ? "/api/soccer/board" : "/api/" + __F.p)) n++; return real(u, ...a); };
  showPage(__F.p, __F.v); await __sleep(700);
  const vis = (id) => { const e = document.getElementById(id); return !!e && e.getClientRects().length > 0; };
  window.__probe = { text: document.querySelector("main").innerText, n, tabs: vis("tnSubtabs"), search: vis("tnSearchRow"), soccer: vis("soccerFind") || vis("soccerAllBtn"),
    polls: [typeof _ufcPoll === "undefined" ? null : _ufcPoll, typeof _tnPoll === "undefined" ? null : _tnPoll] };
"""
    html = c.get("/").get_data(as_text=True)
    views = re.findall(r'data-view="(\w+)"', html[html.index('id="tab-ufc"'):html.index('id="tab-tennis"')])
    cards = [{"name": f"ufc-{v}", "root": "main", "js": js, "fixture": {"p": "ufc", "v": v}} for v in dict.fromkeys(views) if v != "dfs"] \
        + [{"name": "tennis", "root": "main", "js": js, "fixture": {"p": "tennis", "v": "main"}},
           {"name": "soccer", "root": "main", "js": js.replace("__sleep(700)", "__sleep(7000)"), "fixture": {"p": "soccer", "v": "main"}}]
    tmp = tempfile.mkdtemp(prefix="vigil-pause-")
    try:
        sp = os.path.join(tmp, "spec.json")
        with open(sp, "w", encoding="utf-8") as fh:
            json.dump({"html": html, "static_dir": os.path.join(_ROOT, "static"), "api": api, "width": 412, "cards": cards,
                       "shots_dir": os.environ.get("VIGIL_PAUSE_SHOTS") or None}, fh)
        r = subprocess.run([node, os.path.join(_ROOT, "tests", "mobile_harness.js"), sp], capture_output=True, text=True,
                           env=dict(os.environ, NODE_PATH=node_path), timeout=300)
        res = {m["name"]: m for m in json.loads(r.stdout)} if r.returncode == 0 else {}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = []
    for x in cards:
        m = res.get(x["name"]) or {}
        p = m.get("probe") or {}
        text, name = p.get("text") or "", {"tennis": "Tennis", "soccer": "Soccer"}.get(x["name"], "UFC")
        good = (not m.get("snippet_error") and not m.get("errors") and (m.get("sw") or 999) <= 412 and p.get("n") == 1
                and p.get("polls") == [None, None] and "Loading the" not in text and "Waiting for the card" not in text)
        wall = x["name"].startswith("ufc") and x["fixture"]["v"] not in ("main", "games", "fights", "combos")
        good = good and (wall or f"{name} is paused" in text) and not (p.get("tabs") or p.get("search") or p.get("soccer"))
        if not good:
            bad.append((x["name"], m.get("snippet_error"), m.get("errors"), m.get("sw"), {k: v for k, v in p.items() if k != "text"}, text[:300]))
    ck(f"SP4 the real page at 412 px: UFC's views, tennis and soccer say the sport is paused, ask once and stop, and show no sort, search "
       f"or tab that cannot work ({len(res)} views)", len(res) == len(cards) and not bad, str(bad)[:1500])


def run(ck):
    import traceback
    for label, fn in (("SP1", _switch), ("SP2", _quiet), ("SP3", _routes), ("SP4", _page)):
        try:
            fn(ck)
        except Exception as e:
            ck(f"{label} could not run", False, f"{type(e).__name__}: {e} {traceback.format_exc()[-900:]}")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def _ck(name, cond, detail=""):
        (PASS if cond else FAIL).append(name)
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(_ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
