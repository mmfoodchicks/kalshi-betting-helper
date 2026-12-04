"""Guards for the NFL projection map (2026-12-02; research/reports/nfl_projection_map.md, nfl_projection.py, static/nflproj.js).
The owner's section 16 (unified data architecture and projection transparency), NFL side: every NFL payload that shows a
player or game projection names its model, version, data time, projection time, adjustments and validation status,
and the screens draw one line from it. No model number moves.

  NJ1  the builders: every surface's meta has the contract's keys, a known validation status, adjustments with a
       name / applied / note, and times that are numbers or None -- never a made-up one
  NJ2  the DEFINITIONS the map rests on, read from the code: the slate reads Sleeper through nfl_data and not through
       weekly_games (so it never re-splits usage), the week board / DFS / tournament path does; the constants the slate's
       meta quotes are the engine's own; the slate's trims are not the week board's
  NJ3  the routes carry it: slate, week board, week ratings, Matchups (index and game), tournament board, props-log
       export, Pick 6 quote -- through the Flask test client on stubbed boards; and the sheet, parlay, presets,
       opportunity, viewer attachments by their call sites
  NJ4  the viewer's head carries the meta (a piece through nfl_viewer.serve)
  NJ5  the label: nfl_projection.line and static/nflproj.js write the same words from one meta (node), escaped; the
       screens call it (the summaries, the sheet and board banners, the Matchups status, the viewer head, the quick
       picker); the script is loaded and precached
  NJ6  a payload without a meta draws nothing; a failing builder never costs its payload (attach / safe)

    python3 tests/guards_auto_nfl_projection.py      # exits 1 on any failed check
"""
import inspect
import json
import os
import shutil
import subprocess
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_KEYS = {"meta_version", "surface", "model", "version", "projection_ts", "data_ts", "data_basis", "adjustments", "validation"}


def _guarded(ck, label, fn, *a):
    try:
        fn(*a)
    except Exception as e:
        import traceback
        ck(label + " (the checks raised)", False, f"{type(e).__name__}: {e} " + traceback.format_exc()[-600:])


def _surfaces():
    import nfl_projection as NP
    slate = {"season": "2026", "week": 13, "engine": "drive", "games": [], "n_games": 0}
    piece = {"schema": 1, "built_ts": 1.7e9, "provenance": {"profiles": "nightly deep", "profiles_ts": 1.69e9, "engine_sha": "abcdef012345"}}
    board = {"version": 7, "engine": 12, "model": "engine", "built_ts": 1.7e9, "inputs": {"built_ts": 1.69e9, "usage": {"applied": True, "reason": "r"}},
             "simulator": {"model": "engine"}}
    mx = {"season": 2026, "week": 13, "built_ts": 1.7e9, "as_of": "nflverse pbp through 2026 week 12", "tuning": {}}
    return {
        "slate": NP.slate(slate), "combo": NP.combo(slate, 13), "week_board": NP.week_board({"season": "2026"}, 13),
        "pick6": NP.pick6(13), "dfs_sheet": NP.dfs_sheet({"week": 13, "inputs": {"built_ts": 1.69e9}}, 13),
        "tourney": NP.tourney(board), "viewer": NP.viewer(piece), "matchups": NP.matchups(mx),
        "props_log": NP.props_log({}, 1.7e9), "opportunity": NP.opportunity(), "week_ratings": NP.week_ratings({"built_at": 1.7e9}),
    }


def _contract_checks(ck):
    import nfl_projection as NP
    ms = _surfaces()
    bad = []
    for name, m in ms.items():
        if not isinstance(m, dict) or not _KEYS <= set(m) or m["surface"] != name:
            bad.append((name, "keys"))
            continue
        if m["validation"]["status"] not in NP.STATUS_WORD or not m["validation"]["text"]:
            bad.append((name, "validation"))
        if not m["model"] or not m["version"] or not m["adjustments"]:
            bad.append((name, "model/version/adjustments"))
        if any(set(a) != {"name", "applied", "note"} or not a["note"] or a["applied"] not in (True, False, None) for a in m["adjustments"]):
            bad.append((name, "adjustment"))
        for t in ("projection_ts", "data_ts"):
            if m[t] is not None and not isinstance(m[t], int):
                bad.append((name, t))
        json.dumps(m)
    ck("NJ1 every NFL surface's meta has the contract's keys (surface, model, version, projection and data times, data basis, "
       "adjustments, validation), a known validation status with its sentence, adjustments that each say applied / not / n/a "
       "with a note, integer-or-None times, and serializes", not bad and len(ms) == 11, str(bad))
    ck("NJ1b a surface that cannot say a time says None, never a made-up one: the DFS sheet's DATA time is the weekly build's "
       "(None when this process has none), the matchups board has no data time, the opportunity screen no data time",
       ms["matchups"]["data_ts"] is None and ms["opportunity"]["data_ts"] is None
       and NP.dfs_sheet({"week": 13}, 13)["data_ts"] is None, "")


def _definition_checks(ck):
    import nfl_data
    import nfl_dfs_sim
    import nfl_game_sim as G
    import nfl_projection as NP
    sl = NP.slate({"season": "2026", "week": 1})
    ad = {a["name"]: a for a in sl["adjustments"]}
    wb = {a["name"]: a for a in NP.week_board({"season": "2026"}, 1)["adjustments"]}
    ck("NJ2 the slate's meta quotes the engine's own constants (the bias trims, the TD and FG trims, the residual defence exponent, "
       "the deep weight) -- read live, so a changed constant changes the line", str(G._PROJ_BIAS) in ad["sleeper_pin"]["note"]
       and str(G._TD_CAL) in ad["td_fg_trims"]["note"] and str(G._FG_CAL) in ad["td_fg_trims"]["note"]
       and str(G._DEF_EXP) in ad["defence_factor"]["note"] and str(G._DEEP_WEIGHT) in ad["deep_blend"]["note"], str(ad.keys()))
    src_data, src_week = inspect.getsource(nfl_data), inspect.getsource(nfl_dfs_sim.weekly_games)
    ck("NJ2b the claim the map rests on, read from the code: the slate's Sleeper reader (nfl_data) never touches the recent-usage "
       "re-split or the matchup hook, the week board's reader (nfl_dfs_sim.weekly_games) applies both -- so the slate says "
       "usage not applied and the week board says it is the week's own (applied or not, with its reason)",
       "nfl_usage" not in src_data and "nfl_matchup" not in src_data and "nfl_usage.apply" in src_week and "nfl_matchup.apply" in src_week
       and ad["usage_resplit"]["applied"] is False and "usage_resplit" in wb and wb["slate_trims"]["applied"] is False, "")
    src_sim = inspect.getsource(G.simulate_game)
    ck("NJ2c the slate's player trims are the slate's alone: _PROJ_BIAS is applied inside nfl_game_sim.simulate_game and nowhere in "
       "the week board's module (nfl_dfs_sim), the reason the same player's yards differ between the two surfaces by design",
       "_PROJ_BIAS" in src_sim and "_PROJ_BIAS" not in inspect.getsource(nfl_dfs_sim), "")
    import nfl_adp
    ck("NJ2d the identity defect the map reports (a pinned file, not changed): nfl_dfs_sim keys its ADP lookup by the raw lowercased "
       "name while nfl_adp.consensus() is keyed by nfl_adp._norm, so a Jr., a hyphen, an apostrophe or a period misses -- pinned "
       "here as the line it is, so the fix (one line, nfl_dfs_sim._build_board) shows up as this check changing",
       'adp=adp.get(p["name"].lower())' in inspect.getsource(nfl_dfs_sim._build_board)
       and nfl_adp._norm("Marvin Harrison Jr.") != "marvin harrison jr." and nfl_adp._norm("Amon-Ra St. Brown") != "amon-ra st. brown", "")


def _route_checks(ck):
    import app as A
    c = A.app.test_client()
    tok = {"X-Sim-Token": "guard-token"}
    saved = A._SIM_TOKEN
    A._SIM_TOKEN = "guard-token"
    import deep_cache
    import matchups
    import nfl_dfs_sim
    import nfl_game_sim
    import nfl_live
    import nfl_props_log
    import nfl_track
    import pick6_ledger
    pend = []

    def stub(obj, name, val):
        pend.append((obj, name, getattr(obj, name)))
        setattr(obj, name, val)
    try:
        slate = {"season": "2026", "week": 13, "engine": "drive", "n_games": 1, "games": [{"label": "A @ B"}], "preseason": False}
        stub(nfl_game_sim, "board", lambda week=1, preseason=False: dict(slate))
        stub(nfl_game_sim, "current_week", lambda *a, **k: 13)
        stub(nfl_live, "overlay", lambda d: d)
        stub(nfl_track, "record_from_board", lambda d: None)
        r1 = c.get("/api/nfl/slate?week=13", headers=tok).get_json()
        stub(nfl_dfs_sim, "board", lambda week=1, preseason=False: {"season": "2026", "week": week, "n_games": 1, "games": [{}], "props": []})
        r2 = c.get("/api/nfl/sim?week=13", headers=tok).get_json()
        stub(nfl_live, "board", lambda week=1: {"engine": "ratings", "games": [{}], "n": 1, "built_at": 1.7e9, "week": week})
        r3 = c.get("/api/nfl/week?week=13", headers=tok).get_json()
        mx = {"sport": "nfl", "season": 2026, "week": 13, "built_ts": 1.7e9, "as_of": "x", "players": [{"name": "A"}], "games": [], "notes": []}
        stub(matchups, "board", lambda sport, key=None: (dict(mx), 5.0, False))
        stub(matchups, "drop_started", lambda p: (p, []))
        stub(matchups, "buildable", lambda key: True)
        stub(matchups, "game", lambda sport, key, gid: (dict(mx, game_id=gid), 5.0))
        stub(matchups, "started_piece", lambda p: False)
        r4 = c.get("/api/matchups?sport=nfl&date=2026-12-02", headers=tok).get_json()
        r5 = c.get("/api/matchups?sport=nfl&date=2026-12-02&game=401", headers=tok).get_json()
        r5b = c.get("/api/matchups?sport=nba&date=2026-12-02", headers=tok).get_json()
        stub(A, "_tourney_board", lambda sport, dg, pick=False: ({"kind": "classic", "version": 7, "engine": 12, "model": "engine", "built_ts": 1.7e9,
                                                                   "inputs": {"built_ts": 1.69e9}}, 10))
        stub(A, "_tourney_pending", lambda: [])
        stub(A, "_tourney_last_attempt", lambda *a, **k: None)
        stub(A, "_tourney_built_ts", lambda *a, **k: None)
        r6 = c.get("/api/dfs/tourney?sport=nfl&dg=999", headers=tok).get_json()
        stub(deep_cache, "load", lambda key: ("nfl_props_2026_w13" if key == nfl_props_log.LATEST else {"games": {}}, 1.7e9))
        r7 = c.get("/api/nfl/props_log", headers=tok).get_json()
        stub(pick6_ledger, "quote", lambda d, **k: {"player": "A", "sides": {}, "verdict": {}})
        r8 = c.post("/api/pick6/quote", json={"sport": "nfl"}, headers=tok).get_json()
        r8b = c.post("/api/pick6/quote", json={"sport": "nba"}, headers=tok).get_json()
    finally:
        for o, n, v in reversed(pend):
            setattr(o, n, v)
        A._SIM_TOKEN = saved
    got = {"slate": (r1, "slate"), "sim": (r2, "week_board"), "week": (r3, "week_ratings"), "matchups index": (r4, "matchups"),
           "matchups game": (r5, "matchups"), "tourney": (r6, "tourney"), "pick6 quote": (r8, "pick6")}
    ok = {k: isinstance(d, dict) and (d.get("projection_meta") or {}).get("surface") == s for k, (d, s) in got.items()}
    props_ok = isinstance(r7, dict) and (r7.get("projection_meta") or {}).get("surface") == "props_log"
    ck("NJ3 the routes carry the meta: the slate, the week board (and so the Pick 6 list and Best ball), the week ratings board, "
       "Matchups (index and game piece), a tournament board, the props-log export and an NFL Pick 6 quote each answer with a "
       "projection_meta naming its own surface -- through the Flask test client; an NBA Matchups answer and an NBA quote do NOT carry "
       "an NFL meta (they have their own)", all(ok.values()) and props_ok and (r5b or {}).get("projection_meta") is None
       and (r8b or {}).get("projection_meta") is None, str((ok, props_ok, r5b and list(r5b)[:6])))
    ck("NJ3b the figures did not move: each route's payload is the stub's plus one key (the slate's games, the sim's props, the "
       "tournament board's inputs are untouched)", r1["games"] == [{"label": "A @ B"}] and r2["n_games"] == 1
       and r6["inputs"] == {"built_ts": 1.69e9} and r4["players"] == [{"name": "A"}], "")
    src = inspect.getsource(A)
    ck("NJ3c the attachments with a heavier route are there by their call sites: the lineup sheet, the NFL parlay's job result (the "
       "wrapper sits inside the job), the NFL presets (Best Bets), the opportunity screen's NFL answer",
       "nfl_projection.dfs_sheet" in src and "_core_plain = _core" in src and "nfl_projection.combo, None, week" in src
       and "nfl_projection.combo, payload" in src and "nfl_projection.opportunity" in src, "")


def _viewer_checks(ck):
    import nfl_projection as NP
    import nfl_viewer as V
    src = inspect.getsource(V.serve)
    m = NP.viewer({"schema": 1, "built_ts": 1.7e9, "provenance": {"profiles": "nightly deep", "profiles_ts": 1.69e9, "engine_sha": "abcdef012345"}})
    ck("NJ4 the viewer's head gets the meta (serve adds it beside age_s, started and k), built from the piece: its build time, the "
       "profiles' own data time, the engine's hash, the deep engine's validation (walk-forward, blend weight pending) and the "
       "sack artifact named as an adjustment", 'head["projection_meta"]' in src and m["projection_ts"] == 1700000000
       and m["data_ts"] == 1690000000 and "abcdef01" in m["version"] and m["validation"]["status"] == "partly"
       and any(a["name"] == "sack_artifact" for a in m["adjustments"]), str(m))


def _label_checks(ck):
    import nfl_projection as NP
    ms = _surfaces()
    ms["evil"] = dict(ms["slate"], model="<img src=x onerror=alert(1)>")
    py = {k: NP.line(m) for k, m in ms.items()}
    ck("NJ5a the label's shape in Python: 'Projection: <model> · data <time MT> · <validation>' for every surface; a surface with "
       "no time says so", all(v.startswith("Projection: ") and " MT · " in v for v in py.values())
       and NP.line(dict(ms["slate"], data_ts=None, projection_ts=None)).endswith("data time not recorded MT · tested: trails the market"), str(py["slate"]))
    js_path = os.path.join(_ROOT, "static", "nflproj.js")
    assert os.path.exists(js_path)
    if not shutil.which("node"):
        ck("(skipped for a stated reason: node is not on this machine's path; CI's runner has it) the label under node", True)
    else:
        harness = ("const vm=require('vm'),fs=require('fs');const ctx={console,Intl,Date,String,Number,Object,Array,isFinite};vm.createContext(ctx);"
                   "vm.runInContext(fs.readFileSync(JS_PATH,'utf8'),ctx);const ms=JSON.parse(MS);const o={};"
                   "for(const k of Object.keys(ms)){o[k]=[ctx.nflProjText(ms[k]),ctx.nflProjLine({projection_meta:ms[k]})];}"
                   "o.none=ctx.nflProjLine({});o.nul=ctx.nflProjLine(null);console.log(JSON.stringify(o));")
        harness = harness.replace("JS_PATH", json.dumps(js_path)).replace("MS", json.dumps(json.dumps(ms)))
        r = subprocess.run(["node", "-e", harness], capture_output=True, text=True, timeout=60)
        o = json.loads(r.stdout.strip().splitlines()[-1])
        same = {k: o[k][0] == py[k] for k in ms}
        ck("NJ5b the browser writes the SAME words as Python from one meta, for every surface (MT time included), escapes the "
           "model (no live tag; the tooltip too), and draws nothing without a meta (NJ6: none, null)",
           all(same.values()) and "<img" not in o["evil"][1] and "&lt;img" in o["evil"][1] and o["none"] == "" and o["nul"] == "",
           str((same, r.stderr[-300:])))
    app_js = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    calls = {"matchups.js": "nflProjLine(d)", "nflview.js": "nflProjLine(_NV.head)", "pick6quick.js": "nflProjLine(q)"}
    seen = {f: calls[f] in open(os.path.join(_ROOT, "static", f), encoding="utf-8").read() for f in calls}
    idx = open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8").read()
    sw = open(os.path.join(_ROOT, "static", "sw.js"), encoding="utf-8").read()
    ck("NJ5c the screens call it: the slate and week board summaries, the sim summary (Sim, Best ball and Pick 6 share it), the "
       "sheet's and the tournament board's banners, the combo result and the Best Bets line, the Matchups status, the viewer head, "
       "the quick picker's result and opportunity list; the script is loaded before the picker and precached",
       app_js.count("nflProjLine(d)") >= 6 and "nflProjLine(dd)" in app_js and all(seen.values()) and "/static/nflproj.js" in idx and "/static/nflproj.js" in sw
       and "nflproj.js" in inspect.getsource(__import__("app")._asset_version), str((app_js.count("nflProjLine(d)"), seen)))


def _safety_checks(ck):
    import nfl_projection as NP
    p = {"a": 1}
    boom = NP.safe(lambda: 1 / 0)
    ck("NJ6 a failing builder costs nothing: safe() answers None (ledgered NFLPROJ-build) and attach() then returns the payload "
       "unchanged; a non-dict payload comes back as it was; attach never mutates its input",
       boom is None and NP.attach(p, boom) is p and NP.attach("x", {"m": 1}) == "x"
       and NP.attach(p, {"m": 1}) == {"a": 1, "projection_meta": {"m": 1}} and p == {"a": 1}, "")


def _review_checks(ck):
    """The reviewers' findings on the first build (R1-R7): each pinned so it cannot come back."""
    import nfl_game_sim as G
    import nfl_projection as NP
    names = []
    real = NP._mtime
    NP._mtime = lambda n: (names.append(n), 1.7e9)[1]
    saved_cw = G.current_week
    try:
        G.current_week = lambda preseason=False, day=None: 13
        m1 = NP.combo(None, 13)
        m1b = NP.combo({}, None)
        NP.pick6()
        NP.pick6(7)
    finally:
        NP._mtime = real
        G.current_week = saved_cw
    ck("NJ7 R1: a caller with no payload (the parlay route, the presets) names the CURRENT season's board file, so the label has a "
       "time (it stat'ed nfl_slate_None_w13_0 and read 'time not recorded'); with no week either it asks for the current week",
       f"nfl_slate_{G._season()}_w13_0" in names and not any("None" in n for n in names) and "time not recorded" not in NP.line(m1)
       and m1b["projection_ts"] == 1700000000, str(names))
    ck("NJ8 R2: Pick 6 with no week reads the current week's board, never week 1's (a past week's file): the quote route passes "
       "the body's week when it has one",
       f"nfl_sim_board_{G._season()}_w13_0" in names and not any("_w1_" in n for n in names) and "_w7_" in names[-1],
       str(names))
    boards = {k: NP.tourney({"kind": k, "model": "engine", "version": 7, "engine": 12, "built_ts": 1.7e9, "inputs": {}})["validation"]["text"]
              for k in ("classic", "showdown")}
    ck("NJ9 R3: the tournament label quotes each format's own finding -- classic the 2-4x selection inflation (cl_worlds.md), "
       "showdown the DAL @ GB hold (shown/fresh 0.92-1.00) and the flatter served field (sd_dup.md) and NOT the classic one; "
       "each quoted sentence is in its report",
       "2-4x too high" in boards["classic"] and "0.92-1.00" in boards["showdown"] and "flatter" in boards["showdown"]
       and "2-4x" not in boards["showdown"] and "0.92" not in boards["classic"]
       and "the board's own win and EV figures are 2-4x too high" in open(os.path.join(_ROOT, "research", "reports", "cl_worlds.md")).read()
       and "shown/fresh 0.92-1.00" in open(os.path.join(_ROOT, "research", "reports", "sd_worlds.md")).read()
       and "flatter than the real one" in open(os.path.join(_ROOT, "research", "reports", "sd_dup.md")).read(), str(boards))
    tun = lambda t: {a["name"]: a["applied"] for a in NP.matchups({"tuning": t})["adjustments"]}["tuning"]
    ck("NJ10 R4: Matchups' tuning reads applied only when some stat's entry is an ADOPTED Platt (family platt and b > 0, mx_record."
       "apply_tuning's own `live` test): an entry with no family, or a b of 0, is a fitted-not-adopted stat",
       tun({"rec": {"family": None}}) is False and tun({"rec": {"family": "platt", "b": 0}}) is False and tun({}) is False
       and tun(None) is False and tun({"rec": {"family": "platt", "a": 0.1, "b": 0.9}, "yds": {"family": None}}) is True, "")
    pre = {a["name"]: a for a in NP.slate({"preseason": True, "season": "2026", "week": 2})["adjustments"]}
    reg = {a["name"]: a for a in NP.slate({"preseason": False, "season": "2026", "week": 2})["adjustments"]}
    ck("NJ11 R6: a preseason slate says what the code does -- no defence factor, no deep blend, the _PRE trims; the regular season "
       "keeps its three as applied", pre["defence_factor"]["applied"] is False and pre["deep_blend"]["applied"] is False
       and str(G._TD_CAL_PRE) in pre["td_fg_trims"]["note"] and reg["defence_factor"]["applied"] is True
       and reg["deep_blend"]["applied"] is (G._DEEP_WEIGHT > 0) and str(G._TD_CAL) in reg["td_fg_trims"]["note"]
       # since the 2026-12-04 read the weight is 0: "not applied", and the note says why rather than "weight 0.0"
       and (G._DEEP_WEIGHT > 0 or "100-game read" in reg["deep_blend"]["note"]), "")
    wb = {a["name"]: a for a in NP._usage_adj({"usage": {"applied": None, "reason": "no weekly build of this week in this process"}})}
    ck("NJ12 R7: the week-stamp fallback reads 'not recorded on this board (built in another process)', not as if the re-split "
       "were skipped; its applied stays None (unknown)", "not recorded on this board" in wb["usage_resplit"]["note"]
       and "another process" in wb["usage_resplit"]["note"] and wb["usage_resplit"]["applied"] is None, "")
    sw = open(os.path.join(_ROOT, "static", "sw.js"), encoding="utf-8").read()
    import re as _re
    _v = _re.search(r'SHELL = "vigil-shell-v(\d+)"', sw)
    # at least the bump made for nflproj.js (v141): a later script's bump moves it on, never back
    ck("NJ13 R5: the service worker's shell was bumped for the new script (v141 or later) and precaches nflproj.js",
       bool(_v) and int(_v.group(1)) >= 141 and "/static/nflproj.js" in sw, _v.group(0) if _v else "no SHELL")


def run(ck):
    _guarded(ck, "contract", _contract_checks, ck)
    _guarded(ck, "definitions", _definition_checks, ck)
    _guarded(ck, "routes", _route_checks, ck)
    _guarded(ck, "viewer", _viewer_checks, ck)
    _guarded(ck, "label", _label_checks, ck)
    _guarded(ck, "safety", _safety_checks, ck)
    _guarded(ck, "review", _review_checks, ck)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name[:150] + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
