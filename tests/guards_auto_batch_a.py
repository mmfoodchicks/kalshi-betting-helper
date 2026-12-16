"""Guards for the 2026-12-16 handoff's Batch A (section BA): urgent NBA correctness and visibility.

The owner's handoff (2026-12-16) after the 12-15 / 12-16 NBA slates:
  BA1  the league's injury report as Vigil can know it (nba_injury_report): a club on the SECOND night of a
       back-to-back (it played the previous ET day, read off that day's ESPN scoreboard) has its report due 1 p.m. in
       its own time zone on game day, any other club 5 p.m. the day before; a scoreboard that could not be read makes
       the back-to-back UNKNOWN, never "no". The 12-16 case: San Antonio, home to Toronto after playing at Cleveland
       on 12-15, read at 10 a.m. MT -> its report still due at 1:00 PM CST (12:00 PM MT).
  BA2  the NBA DFS card never draws a check mark for a player ESPN does not list: "not listed", amber while his
       club's report is still due, muted after; only the owner's own word is green (the owner saw Spurs players
       ticked before the Spurs had filed). The gate is unchanged.
  BA3  the card's freshness block keeps every clock apart and warns when the injury watch saw a status change after
       the simulation the card shows, and when the owner's lineups predate the projections shown.
  BA4  /api/version/full says which code runs: this server's commit, the PC's commit from its heartbeat and whether
       they agree, and every engine version read from the source (never imported); the footer draws it once a page.
  BA7  the injury watch names the night's store as the projection engine does (nba_dfs_proj.store_name).
  BA8  a projection STORE rebuilt after the PC's recalculation is a new input (Fable's audit 2026-12-16, D1,
       reproduced): the PC is asked again and the owner's minutes limit is still applied an hour later -- before, the
       store (newer than the recalculation) was served without the limit and nothing was owed. Mutation-checked: with
       the store left out of the request the defect comes back.
  BA9  a request the PC has not answered for 10 minutes is asked again and the card says how long it has waited
       (before: one request on file for 80 minutes, "about a minute" on the card).
  BA10 the boardshare sweep keeps the watch's small state (its reads, the owner's words, his files, the requests owed)
       for 8 days; a night's large stores still go after a day.
  BA12 CI runs the whole suite: it installs the PC's packages (numpy) and pyyaml beside the server's, with time to finish
       (found 2026-12-16: CI had been red on every commit for days -- ~15 guard files died at import without numpy, and
       AI6 compared against a proxy only a proxied box has -- while every local suite was green).
  BA11 the owner's word carries where he read it and when (the owner, 2026-12-16: "a streamlined manual confirmation
       system with source attribution and timestamps"): a source from a fixed list, that source's own time (two days
       back at most, never ahead), a short note; the same word again keeps its first time (nothing recalculated) and
       is stamped reconfirmed; "available" puts a man in play and never lifts an OUT; a whole club's ticked players
       are recorded in one request, each on his own; the card links the league's report (never fetched) and its
       status words keep REPORTED / NO DESIGNATION / STALE / YOUR WORD apart.

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_batch_a.py      # exits 1 on any failed check
"""
import datetime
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

_UTC = datetime.timezone.utc


def _ts(*a):
    return datetime.datetime(*a, tzinfo=_UTC).timestamp()


def _report_checks(ck):
    import nba_injury_report as R
    import nba_pbp as PB
    tip = _ts(2026, 12, 17, 1, 0)             # 7:00 PM CST, 12-16
    now = _ts(2026, 12, 16, 17, 0)            # 10:00 AM MT
    prev = R.played_on("2026-12-15", fetch=lambda d: [{"home": "CLE", "away": "SA"}, {"home": "DEN", "away": "LAL"}],
                       now=now)
    code = {"SAS": "SA"}.get
    reps = R.team_reports([{"home": "SAS", "away": "TOR", "start_ts": tip}], prev,
                          reads={frozenset({"SA", "TOR"}): {"read_ts": now - 600, "listed": 1, "ok": True}},
                          now=now, code=lambda t: code(t, t))
    sas = next(r for r in reps if r["team"] == "SAS")
    tor = next(r for r in reps if r["team"] == "TOR")
    ck("BA1 the 12-16 case: San Antonio (played at Cleveland on 12-15) is on the second night of a back-to-back, its "
       "report due 1:00 PM CST on game day (12:00 PM MT) and still ahead at 10 AM MT; Toronto designated by 5 PM EST "
       "the day before and its game-day resubmission closes 1 PM EST (11:00 AM MT), still ahead too (the December "
       "2025 rule: the day-before designation is not the last word); back-to-backs first; the text names the file's "
       "own code (SAS)",
       sas["b2b"] is True and sas["due_ts"] == _ts(2026, 12, 16, 19, 0) and sas["state"] == "due_ahead"
       and sas["first_ts"] is None and "12:00 PM MT" in sas["text"] and sas["text"].startswith("SAS:")
       and sas["espn"] == "SA" and tor["b2b"] is False and tor["first_ts"] == _ts(2026, 12, 15, 22, 0)
       and tor["due_ts"] == _ts(2026, 12, 16, 18, 0) and tor["state"] == "due_ahead" and "11:00 AM MT" in tor["text"]
       and "first designation" in tor["text"] and reps[0]["team"] == "SAS" and "1 listed" in sas["text"],
       json.dumps(reps)[:700])
    bad = R.played_on("2026-12-15", fetch=lambda d: 1 / 0, now=now)
    unk = R.team_reports([{"home": "SAS", "away": "TOR", "start_ts": tip}], bad, now=now, code=lambda t: code(t, t))
    early = _ts(2026, 12, 25, 17, 0)          # noon EST, 12-25
    ck("BA1 a scoreboard that could not be read makes the back-to-back UNKNOWN (never 'no'), the text says so and the "
       "failed read raises nothing; with it unknown the LATER possible deadline stands (1 PM local) -- an early tip "
       "(5 PM local or earlier) closes at 10 AM local only when it is known NOT to be a back-to-back",
       bad["ok"] is False and all(r["b2b"] is None and r["due_ts"] == _ts(2026, 12, 16, 18 if r["espn"] == "TOR"
                                                                         else 19, 0)
                                  and "unknown" in r["text"] for r in unk)
       and R.due_ts("NY", early, False) == _ts(2026, 12, 25, 15, 0) and R.due_ts("NY", early, None)
       == _ts(2026, 12, 25, 18, 0) and R.due_ts("NY", early, True) == _ts(2026, 12, 25, 18, 0),
       json.dumps(unk)[:500])
    # daylight time and Phoenix (no daylight time)
    oct_tip = _ts(2026, 10, 26, 0, 30)        # 7:30 PM CDT 10-25
    phx_tip = _ts(2026, 12, 17, 2, 0)         # 7:00 PM MST 12-16
    ck("BA1 each club's own time zone: a back-to-back in daylight time is due 1 PM CDT (18:00 UTC); Phoenix keeps no "
       "daylight time (5 PM MST the day before = 00:00 UTC; game day 1 PM MST = 20:00 UTC); every franchise has a "
       "zone; the official report's link is the league's own page",
       R.due_ts("SA", oct_tip, True) == _ts(2026, 10, 25, 18, 0)
       and R.first_ts("PHX", phx_tip, False) == _ts(2026, 12, 16, 0, 0)
       and R.due_ts("PHX", phx_tip, False) == _ts(2026, 12, 16, 20, 0)
       and set(PB.FRANCHISES) <= set(R.TEAM_TZ) and R.due_ts("XYZ", tip, True) is None
       and R.OFFICIAL_URL.startswith("https://www.nba.com/"),
       str([R.due_ts("SA", oct_tip, True), R.due_ts("PHX", phx_tip, False)]))


def _watch_checks(ck):
    """BA6: the injury watch reads the previous ET day's scoreboard once a date (production, or an injected fetch --
    never a network read in a guard that injects only its games) and the card's view carries the team reports."""
    import boardshare
    import nba_dfs_live as L
    saved = boardshare._DIR
    d = tempfile.mkdtemp(prefix="batcha_")
    boardshare._DIR = os.path.join(d, "boards")
    try:
        tip = _ts(2026, 12, 17, 1, 0)
        now = _ts(2026, 12, 16, 17, 0)
        games = [{"game_id": "401", "home": "SA", "away": "TOR", "start_ts": tip, "date": L.board_date(tip)}]
        calls = []

        def fetch(day):
            calls.append(day)
            return [{"home": "CLE", "away": "SA"}]
        L.tick(now=now, games=games, read=lambda ids: ({}, {}), recalc=lambda *a: None, sleep=lambda s: None,
               played=fetch)
        live = L._load(L.LIVE_FILE)
        L.tick(now=now + 60, games=games, read=lambda ids: ({}, {}), recalc=lambda *a: None, sleep=lambda s: None,
               played=fetch)
        boardshare._DIR = os.path.join(d, "boards2")
        L.tick(now=now, games=games, read=lambda ids: ({}, {}), recalc=lambda *a: None, sleep=lambda s: None)
        quiet = L._load(L.LIVE_FILE)
        boardshare._DIR = os.path.join(d, "boards")
        slate = {"players": [{"name": "Victor Wembanyama", "team": "SAS"}],
                 "games": {"TOR@SAS": {"home": "SAS", "away": "TOR", "start_ts": tip}}, "first_start_ts": tip}
        v = L.view(slate, now=now, live=live, overrides={})
    finally:
        boardshare._DIR = saved
        shutil.rmtree(d, ignore_errors=True)
    reps = v.get("team_reports") or []
    sas = next((r for r in reps if r["team"] == "SAS"), {})
    ck("BA6 the injury watch reads the previous ET day's scoreboard once a date (12-15 for a 12-16 tip; kept, not "
       "read again a minute later), never when a guard injects only its games; the card's view carries each club's "
       "report line (SAS on a back-to-back, due 12:00 PM MT, still ahead) with the rule and the not-read note",
       calls == ["2026-12-15"] and (live.get("played_prev") or {}).get("2026-12-16", {}).get("teams") == ["CLE", "SA"]
       and "played_prev" not in quiet and sas.get("b2b") is True and sas.get("state") == "due_ahead"
       and "12:00 PM MT" in (sas.get("text") or "") and "1 p.m. local" in (v.get("report_rule") or "")
       and "does not read the league's report" in (v.get("not_read") or ""), json.dumps([calls, reps])[:700])


def _js_fn(src, name):
    m = re.search(r"function " + name + r"\([^)]*\) \{.*?\n\}", src, re.S)
    return m.group(0) if m else ""


def _node(code):
    node = shutil.which("node")
    if not node:
        return None
    r = subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=30)
    return r.stdout if r.returncode == 0 else ("ERR " + r.stderr[-400:])


def _card_checks(ck):
    js = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    consts = "".join(m.group(0) for m in re.finditer(r"const _ND_(?:NOT_READ|LEGEND|SOURCES) = .*?;\n", js))
    lib = consts + "\n".join(_js_fn(js, n) for n in ("_ndTeamRep", "_ndCap", "_ndStatusWord", "_ndFresh",
                                                     "_ndOfficialLink", "_ndSrcForm", "_ndSrcTs", "_ndCfmForm",
                                                     "_ndTeamReports"))
    harness = lib + r"""
const _ndMT = (t) => "T" + t, _ndEsc = (x) => String(x);
var _ND = {live: {team_reports: [{team: "SAS", state: "due_ahead", due_ts: 500, text: "SAS: report due"},
                                 {team: "TOR", state: "due_passed", due_ts: 100, text: "TOR: was due"}],
                 official_url: "https://www.nba.com/players/injury-report", report_rule: "RULE", not_read: "NOTREAD"},
           confirmed: [], slate: null, builtTs: null, src: {source: "nba_report", at: "", note: ""}, cfm: null, busy: false};
const P = (team, gate, avail, extra) => Object.assign({team, gate, avail}, extra || {});
const NL = {source: "ESPN injury report (not listed)", read_ts: 400, level: "active"};
const out = {
  sas: _ndStatusWord(P("SAS", NL, "ok"), false),
  tor: _ndStatusWord(P("TOR", NL, "ok"), false),
  owner: _ndStatusWord(P("SAS", {source: "OWNER-CONFIRMED available (you, typed T1)", read_ts: 400, level: "active"}, "ok",
                         {owner: {status: {kind: "available"}}}), false),
  prob: _ndStatusWord(P("SAS", {flag: "PROBABLE", level: "probable", read_ts: 400}, "ok"), false),
  out: _ndStatusWord(P("SAS", {flag: "OUT", level: "out", read_ts: 400}, "out"), false),
  dkout: _ndStatusWord(P("SAS", {flag: "OUT", level: "out", read_ts: 400, source: "ESPN; DraftKings' file lists O"}, "out"), false),
  q: _ndStatusWord(P("SAS", {flag: "QUESTIONABLE", level: "questionable", read_ts: 400}, "confirm"), false),
  qc: _ndStatusWord(P("SAS", {flag: "QUESTIONABLE", level: "questionable", read_ts: 400}, "confirm"), true),
  stale: _ndStatusWord(P("SAS", {source: "ESPN injury report (not listed)", level: "active", read_ts: 300, stale: true}, "confirm"), false),
  notime: _ndStatusWord(P("SAS", {source: "ESPN injury report (not listed)", level: "active"}, "confirm"), false),
  unk: _ndStatusWord(P("SAS", {flag: "STATUS UNKNOWN", level: "unknown"}, "confirm"), false)};
// the club form: ticked by default = no designation or stale; a reported word unticked; an ESPN OUT disabled
_ND.slate = {players: [P("SAS", NL, "ok", {id: "1", name: "A"}),
                       P("SAS", {source: "x", level: "active", read_ts: 300, stale: true}, "confirm", {id: "2", name: "B"}),
                       P("SAS", {flag: "QUESTIONABLE", level: "questionable", read_ts: 400}, "confirm", {id: "3", name: "C"}),
                       P("SAS", {flag: "OUT", level: "out", read_ts: 400}, "out", {id: "4", name: "D"}),
                       P("TOR", NL, "ok", {id: "5", name: "E"})]};
_ND.cfm = {team: "SAS", ids: _ND.slate.players.filter((p) => p.team === "SAS" &&
           ["none", "stale"].includes(_ndStatusWord(p, false).kind)).map((p) => p.id)};
out.cfmIds = _ND.cfm.ids;
out.cfm = _ndCfmForm();
_ND.cfm = {team: "SAS", ids: ["1", "2", "3", "5", "6"]};
out.cfm5 = _ndCfmForm();
_ND.cfm = {team: "SAS", ids: out.cfmIds};
out.reports = _ndTeamReports(_ND.live);
// "HH:MM" in MT -> epoch: 2026-12-16 10:00 MT is 17:00 UTC; a time still ahead is yesterday's
const now = Date.UTC(2026, 11, 16, 17, 0);
out.ts1 = _ndSrcTs("09:30", now); out.ts2 = _ndSrcTs("17:00", now); out.ts3 = _ndSrcTs("junk", now);
out.ts4 = _ndSrcTs("25:00", now);
_ND.slate = {read_ts: 10, projections: {meta: {live_recalc_ts: 100, store: {built_ts: 80}}}};
const ch = (ts) => ({games: [{read_ts: 150}], changes: [{kind: "status", ts, name: "Camara", from: "questionable", to: "active"}]});
out.freshAfter = _ndFresh(ch(200));
out.freshBefore = _ndFresh(ch(50));
_ND.builtTs = 90;
out.builtBefore = _ndFresh(ch(50));
out.noLive = _ndFresh(null);
console.log(JSON.stringify(out));
"""
    res = _node(harness)
    if res is None:
        ck("BA2 node is available to run the card's status words", False, "node not found")
        return
    try:
        o = json.loads(res)
    except ValueError:
        ck("BA2 the card's status words run under node", False, res[:600])
        return
    keys = ("sas", "tor", "owner", "prob", "out", "dkout", "q", "qc", "stale", "notime", "unk")
    words = [o[k]["word"] for k in keys]
    ck("BA2 four kinds of status, never blurred: NO DESIGNATION for a player ESPN does not list (amber with his club's "
       "report due time while it is still due, muted after), REPORTED with the reporter's word and name (ESPN, or "
       "DraftKings' file where its stricter word set the level), STALE for a read too old or with no time, YOUR WORD "
       "the only green apart from a man the owner confirmed for this build; never a check mark; the tooltip says "
       "Vigil does not read the league's report",
       o["sas"]["word"].startswith("No designation · report due") and o["sas"]["cls"] == "nd-q"
       and o["sas"]["kind"] == "none" and o["tor"]["word"] == "No designation" and o["tor"]["cls"] == "nd-muted"
       and o["owner"]["word"] == "Available · your word" and o["owner"]["cls"] == "nd-ok"
       and o["owner"]["kind"] == "owner" and o["prob"]["word"] == "Probable · ESPN" and o["prob"]["cls"] == ""
       and o["out"]["word"] == "Out · ESPN" and o["out"]["cls"] == "nd-out" and o["dkout"]["word"] == "Out · DK file"
       and o["q"]["word"] == "Questionable · ESPN" and o["q"]["cls"] == "nd-q" and o["qc"]["cls"] == "nd-ok"
       and o["stale"]["kind"] == "stale" and o["stale"]["word"].startswith("No designation · stale, read T300")
       and o["notime"]["word"] == "No designation · stale, no read time" and o["unk"]["word"] == "No read"
       and o["stale"]["cls"] == "nd-q" and not any("✓" in w for w in words)
       and sum(o[k]["cls"] == "nd-ok" for k in keys) == 2 and "NOTREAD" in o["tor"]["title"],
       json.dumps({k: o[k] for k in keys})[:1200])
    ck("BA11 the card links the league's own injury report (opened by the owner, never fetched), prints the four "
       "status words' legend, and the club form ticks by default only the players with no designation or a stale "
       "read -- a reported word stays unticked and an ESPN OUT cannot be ticked; each team line offers it; 'the "
       "starting five' records exactly five (disabled otherwise), with a count and untick-all; the breakdown shows "
       "the share of worlds a man plays",
       'href="https://www.nba.com/players/injury-report"' in o["reports"] and 'rel="noopener noreferrer"' in o["reports"]
       and "Status words: Reported" in o["reports"] and 'data-team="SAS"' in o["reports"]
       and o["cfmIds"] == ["1", "2"] and 'data-id="4" disabled' in o["cfm"] and "an OUT is never overridden" in o["cfm"]
       and 'data-nd="srcsel"' in o["cfm"] and 'data-nd="cfmgo" data-kind="available"' in o["cfm"]
       and re.search(r'data-kind="starting" disabled', o["cfm"]) and 'data-kind="starting" title' in o["cfm5"]
       and "5 ticked" in o["cfm5"] and 'data-nd="cfmnone"' in o["cfm"]
       and "plays in ${_ndNum(100 * m.p_play, 0)}% of worlds" in js
       and "fetch(" not in _js_fn(js, "_ndOfficialLink"), json.dumps({k: o[k] for k in ("cfmIds",)}) + o["cfm"][:400])
    ck("BA11 the source's time the owner types (HH:MM, Mountain) becomes the epoch of that time today in MT -- "
       "yesterday when it is still ahead (a report filed the evening before) -- and anything else is no time",
       o["ts1"] == int(_ts(2026, 12, 16, 16, 30)) and o["ts2"] == int(_ts(2026, 12, 16, 0, 0)) and o["ts3"] is None
       and o["ts4"] is None,
       json.dumps([o["ts1"], o["ts2"], o["ts3"]]))
    ck("BA2 the old check mark for a gate-ok player is gone from the table and the detail",
       'p.avail === "ok" ? "✓"' not in js and '(p.gate || {}).flag || "available"' not in js
       and "_ndStatusWord(p, conf)" in js, "")
    ck("BA3 the freshness block lists every clock apart and warns when a status change came after the simulation the "
       "card shows (the injury watch's recalculation first, then the stored build), and when the owner's lineups "
       "predate the projections shown; it draws before the watch has a payload",
       "predate injury news" in o["freshAfter"] and "Camara" in o["freshAfter"]
       and "predate injury news" not in o["freshBefore"] and "before the projections" in o["builtBefore"]
       and "before the projections" not in o["freshBefore"] and "Salary pool read" in o["noLive"]
       and "Simulation the card shows: T100" in o["freshBefore"] and "if (!v) return _ND.slate ? _ndFresh(null)" in js,
       json.dumps({k: o[k] for k in ("freshAfter", "freshBefore", "builtBefore")})[:900])


def _flag_checks(ck):
    """BA5: every flag the projection can set has a tap explanation (the owner's handoff 1.4)."""
    src = open(os.path.join(_ROOT, "nba_dfs_proj.py"), encoding="utf-8").read()
    js = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    emitted = set(re.findall(r'flags\.append\("([a-z_0-9]+)"\)', src))
    emitted |= set(re.findall(r'return \["([a-z_0-9]+)"\]', src))
    m = re.search(r'_STATUS_FLAGS = \(([^)]*)\)', src)
    emitted |= set(re.findall(r'"([a-z_]+)"', m.group(1))) if m else set()
    emitted |= {"not_projected", "role?"}
    why = _js_fn(js, "_ndFlagWhy")
    missing = sorted(f for f in emitted if (f'{f}:' not in why and f'"{f}":' not in why))
    ck("BA5 every flag the projection code can set (nba_dfs_proj's flags.append / _pool_flags / _STATUS_FLAGS, plus "
       "not_projected and the card's role?) has a tap explanation; each flag is a button that opens his detail row, "
       "which lists each flag with what set it; pool_more_severe names DraftKings' file word and ESPN's, each with its "
       "read time, and says when ESPN's read is the newer (the 12-15 Camara case: the file's Q was stale)",
       len(emitted) >= 20 and not missing and 'data-nd="open" data-id="${_ndEsc(p.id)}" title="${_ndEsc(_ndFlagWhy(f, p))}"'
       in js and "_ndFlagList(p)" in js and "ESPN's read is NEWER than the file" in why
       and "never graded" not in why, str(missing))


def _version_checks(ck):
    import app
    os.environ["RENDER_GIT_COMMIT"] = "40a74608d45f48ab33f785cef4c0f8b770bb41dd"
    d = tempfile.mkdtemp()
    path = os.path.join(d, "pc_status.json")
    saved = app._PC_STATUS_PATH
    out = {}
    try:
        app._PC_STATUS_PATH = path
        for k, commit in (("off", None), ("same", "40a74608d45f48ab"), ("older", "6975054aaaaaaaaa")):
            if commit:
                with open(path, "w") as fh:
                    json.dump({"ts": __import__("time").time(), "commit": commit}, fh)
            with app.app.test_request_context("/api/version/full"):
                out[k] = app._api_version_full().get_json()
    finally:
        app._PC_STATUS_PATH = saved
        os.environ.pop("RENDER_GIT_COMMIT", None)
        shutil.rmtree(d, ignore_errors=True)
    eng = out["same"]["engines"]
    ck("BA4 /api/version/full says which code runs: the server's commit, the PC's from its heartbeat and whether they "
       "agree (unknown with the PC off), and every engine version read from the source -- a value for each",
       out["off"]["server_commit"] == "40a74608d45f" and out["off"]["same_code"] is None
       and out["same"]["same_code"] is True and out["older"]["same_code"] is False
       and out["same"]["pc"]["state"] == "on" and out["older"]["pc"]["state"] == "behind"
       and len(eng) >= 7 and all(e["value"] is not None for e in eng)
       and {e["name"] for e in eng} >= {"artifacts.SCHEMA", "nba_dfs_proj.VERSION", "nfl_deep_sim.ENGINE_VERSION"},
       json.dumps(out)[:700])
    src = open(os.path.join(_ROOT, "app.py"), encoding="utf-8").read()
    route = src[src.index('@app.route("/api/version/full")'):src.index('@app.route("/api/version")\n')]
    js = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    tpl = open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8").read()
    ck("BA4 the route imports no engine (it reads constants from source text), the minute-poll /api/version stays the "
       "small build token, and the footer reads the full route once a page load",
       "import nfl" not in route and "import nba" not in route and "import dfs" not in route
       and 'return jsonify({"v": _asset_version()})' in src and "_drawVersions();" in js
       and 'fetch("/api/version/full"' in js and 'id="buildVersions"' in tpl
       and "setInterval(_drawVersions" not in js, "")


class _Watch(object):
    """The NBA watch's synthetic night (the projection guards' league; a temp boardshare dir; the PC 'on'), as in
    Fable's audit repros (scratchpad fable_a/common.py)."""

    def __enter__(self):
        import time
        sys.path.insert(0, os.path.join(_ROOT, "tests"))
        import boardshare
        import matchups
        import nba_dfs as N
        import nba_dfs_live as L
        import nba_dfs_proj as X
        import nba_matchup as NM
        import guards_auto_nba_projection as G
        import guards_auto_nba_dfs as T
        from guards_auto_nba_dfs_live import _listing
        self.B, self.M, self.N, self.L, self.X, self.NM, self.G, self.T = boardshare, matchups, N, L, X, NM, G, T
        self.listing = _listing
        self.saved = (boardshare._DIR, NM._PARAMS, L.N_WORLDS, boardshare.pc_status, L.board_date)
        self.dir = tempfile.mkdtemp(prefix="batcha_w_")
        boardshare._DIR = os.path.join(self.dir, "boards")
        self.P = G._params()
        NM._PARAMS = self.P
        L.N_WORLDS = 2000
        boardshare.pc_status = lambda: {"state": "on"}
        self.now = n0 = time.time()
        bd = self.saved[4]
        # the fixture night is 2024-11-16 on the real clock (the module prunes requests two days back)
        L.board_date = lambda ts: (G.DATE if ts > n0 - 86400 else "2024-11-14" if ts > n0 - 4 * 86400 else bd(ts))
        self.state, self.entries = G._state(self.P), G._league()
        self.games = G._games(self.now)
        self.gl = [dict(g, date=G.DATE) for g in self.games]
        return self

    def publish(self, st):
        G = self.G
        self.M.publish("nba", G.DATE, self.NM.board(G.DATE, games=self.games, statuses=st, state=self.state,
                                                    with_market=False, min_minutes=18.0))

    def slate(self):
        s = self.N.parse_csv(self.T._proj_fixture_csv(self.N, self.G))
        self.L.register_pool(self.N.slate_date(s), s["players"], now=self.now)
        return s

    def tick(self, t, read):
        return self.L.tick(now=t, games=self.gl, read=read, sleep=lambda s: None)

    def lane(self, t):
        L = self.L
        return [L.recalc(r["date"], r["payload"], state=self.state, entries=self.entries, req=r)
                for r in L.pending_requests(now=t)]

    def load(self, slate):
        self.N._PROJ_CACHE.clear()
        return self.N.load_projections(slate)

    def rc(self):
        return dict((self.L._load(self.L.LIVE_FILE).get("recalc") or {}).get(self.G.DATE) or {})

    def __exit__(self, *a):
        B, NM, L = self.B, self.NM, self.L
        B._DIR, NM._PARAMS, L.N_WORLDS, B.pc_status, L.board_date = self.saved
        self.N._PROJ_CACHE.clear()
        shutil.rmtree(self.dir, ignore_errors=True)


def _store_rebuild_run(mutate=False):
    """D1's scenario: the owner types a minutes limit, the PC recalculates with it, then the board's listing moves in
    the other game and the night's store is rebuilt; an hour of server passes with the PC lane polled each time.
    Returns (minutes mean served, caps_applied, path served, requests the PC answered after the rebuild)."""
    import time as _time
    with _Watch() as E:
        L, X, G, N = E.L, E.X, E.G, E.N
        orig = L._store_mtime
        if mutate:
            L._store_mtime = lambda d: None
        try:
            now = E.now
            st = {1000: G._st("out", "Out", "AAA", now - 60)}
            E.publish(st)
            X.precompute(G.DATE, n_worlds=300, state=E.state, entries=E.entries, now=now)
            slate = E.slate()
            capped = next(p for p in slate["players"] if p["name"] == G._nm(1001))

            def rd(t):
                return lambda gids: (E.listing([("AAA", G._nm(1000), "Out")], "900", t) if gids == ["900"]
                                     else ({}, {}))
            t1 = now + 2000
            E.tick(t1, rd(t1))
            E.lane(t1)
            E.tick(t1 + 60, rd(t1 + 60))
            L.set_override(dict(capped, start_ts=now + 7200), "minutes", minutes=14, now=t1 + 100)
            t2 = t1 + 400
            E.tick(t2, rd(t2))
            E.lane(t2)
            E.tick(t2 + 60, rd(t2 + 60))
            st2 = dict(st)
            st2[1013] = dict(G._st("doubtful", "Doubtful", "BBB", t2 + 500), game_id="901")
            E.publish(st2)
            _time.sleep(0.02)                     # the rebuilt store lands with a later file time
            real = X.time

            class _T(object):
                def time(self):
                    return t2 + 600

                def __getattr__(self, k):
                    return getattr(_time, k)
            X.time = _T()
            try:
                X.precompute(G.DATE, n_worlds=300, state=E.state, entries=E.entries, now=t2 + 600)
            finally:
                X.time = real
            answered = 0
            t = t2 + 600
            for k in range(1, 13):
                t = t2 + 600 + 300 * k
                E.tick(t, rd(t))
                answered += len(E.lane(t))
            E.tick(t + 30, rd(t + 30))
            J = E.load(slate)
            ov = N.live_overlay(slate, J, now=t + 40)
            return (J["players"][capped["pid"]]["minutes"]["mean"], ov["live"]["caps_applied"],
                    J["meta"].get("path") or "", answered)
        finally:
            L._store_mtime = orig


def _store_checks(ck):
    import nba_dfs_live as L
    import nba_dfs_proj as X
    ck("BA7 the injury watch names the night's projection store exactly as the projection engine does (it spells the "
       "name so the background owner never imports the engine)",
       L._store_name("2026-12-16") == X.store_name("2026-12-16"), (L._store_name("2026-12-16"),
                                                                    X.store_name("2026-12-16")))
    good = _store_rebuild_run()
    bad = _store_rebuild_run(mutate=True)
    ck("BA8 a store rebuilt after the PC's recalculation asks the PC again: an hour later the owner's 14-minute limit "
       "is still applied (minutes mean <= 14, caps applied, the watch's recalculation served); with the store left out "
       "of the request (mutation) the store is served without the limit and nothing is asked",
       good[0] <= 14.0 + 1e-9 and good[1] is True and good[2].startswith("the injury watch's recalculation")
       and good[3] >= 1 and bad[0] > 14.0 + 1e-9 and bad[1] is False and bad[3] == 0, json.dumps([good, bad]))


def _slow_answer_run(mutate=False):
    """A slow PC: it is playing the first request when the stall re-asks; its answer to the FIRST request lands.
    Returns (requests still owed, applied?)."""
    with _Watch() as E:
        L, G = E.L, E.G
        orig = L._first_ts
        if mutate:
            L._first_ts = lambda r: (r or {}).get("req_ts") or 0
        try:
            now = E.now
            E.publish({1000: G._st("out", "Out", "AAA", now - 60)})
            E.slate()

            def rd(t):
                return lambda gids: (E.listing([("AAA", G._nm(1000), "Out")], "900", t) if gids == ["900"]
                                     else ({}, {}))
            E.tick(now + 2000, rd(now + 2000))
            first = L.pending_requests(now=now + 2000)       # the lane takes the request and starts playing
            E.tick(now + 2600, rd(now + 2600))               # 10 minutes: the stall re-ask
            for r in first:                                  # the slow answer to the FIRST request lands
                L.recalc(r["date"], r["payload"], state=E.state, entries=E.entries, req=r)
            E.tick(now + 2660, rd(now + 2660))
            return len(L.pending_requests(now=now + 2660)), bool(E.rc().get("players")) and not E.rc().get("pending")
        finally:
            L._first_ts = orig


def _stall_checks(ck):
    slow, slow_bad = _slow_answer_run(), _slow_answer_run(mutate=True)
    ck("BA9 a stall's re-ask never makes a slow PC play the same inputs twice: its answer to the FIRST request, landing "
       "after the re-ask, is applied and nothing is owed; with the re-ask's own time as the bar (mutation) the same "
       "inputs are owed again", slow == (0, True) and slow_bad[0] == 1, json.dumps([slow, slow_bad]))
    with _Watch() as E:
        L, G = E.L, E.G
        slate = E.slate()
        now = E.now

        def rd(t):
            return lambda gids: (E.listing([("AAA", G._nm(1000), "Out")], "900", t) if gids == ["900"] else ({}, {}))
        seen = []
        for k in range(0, 5):                     # 20 minutes of passes, PC on, its lane never answering
            t = now + 2000 + 300 * k
            E.tick(t, rd(t))
            req = L._load(L.REQ_FILE).get(G.DATE) or {}
            seen.append((round(req.get("req_ts", 0) - now), (L.view(slate, now=t)["recalc_pending"] or {})
                         .get("why", "")))
    ck("BA9 a request the PC has not answered for 10 minutes is asked again (a new request time at +10 and +20 "
       "minutes, none before) and the card says how long the PC has been silent",
       [s[0] for s in seen] == [2000, 2000, 2600, 2600, 3200]
       and seen[1][1].startswith("waiting for the PC") and "has not answered for 10 minutes" in seen[2][1]
       and "has not answered for 20 minutes" in seen[4][1], json.dumps(seen))


def _sweep_checks(ck):
    import time
    import boardshare
    import nba_dfs as N
    import nba_dfs_live as L
    saved = boardshare._DIR
    d = tempfile.mkdtemp(prefix="batcha_s_")
    boardshare._DIR = os.path.join(d, "boards")
    try:
        os.makedirs(boardshare._DIR, exist_ok=True)
        small = [L.LIVE_FILE, L.OVERRIDES_FILE, L.POOLS_FILE, L.REQ_FILE, N.SEEN_FILE]
        for name in small:
            L._save(name, {"x": 1})
        boardshare.put("nbadfs_2026-12-16", {"rows": {}})
        boardshare.put(L.RECALC_FILE + "2026-12-16", {"rows": {}})
        names = sorted(os.listdir(boardshare._DIR))
        old = time.time() - 86400 - 60
        for f in names:
            os.utime(os.path.join(boardshare._DIR, f), (old, old))
        boardshare.put("any_other_board", {"x": 1})
        left = sorted(os.listdir(boardshare._DIR))
        very = time.time() - 9 * 86400
        for f in left:
            os.utime(os.path.join(boardshare._DIR, f), (very, very))
        boardshare.put("any_other_board", {"x": 2})
        gone = sorted(os.listdir(boardshare._DIR))
    finally:
        boardshare._DIR = saved
        shutil.rmtree(d, ignore_errors=True)
    ck("BA10 a day after its last write the watch's small state survives the sweep (reads, the owner's words, his "
       "files, the requests owed, the slates seen) while the night's stores go; past 8 days it goes too",
       all(f"{n}.json" in left for n in small) and "nbadfs_2026-12-16.pkl" not in left
       and (L.RECALC_FILE + "2026-12-16.pkl") not in left and not any(f.startswith("nbadfs_") for f in gone),
       json.dumps([names, left, gone]))


def _attribution_checks(ck):
    """BA11, the server: the owner's word with its source and time; the club batch through the route."""
    import time
    import boardshare
    import nba_dfs_live as L
    saved = boardshare._DIR
    d = tempfile.mkdtemp(prefix="batcha_o_")
    boardshare._DIR = os.path.join(d, "boards")
    now = time.time()
    tip = now + 7200
    pl = {"name": "Alpha One", "team": "SAS", "start_ts": tip, "game": "TOR@SAS"}
    errs = []
    try:
        for bad in ({"source": "twitter"}, {"source_ts": now + 600}, {"source_ts": now - 3 * 86400},
                    {"note": "x" * 121}, {"source_ts": "noon"}):
            try:
                L.set_override(pl, "available", now=now, **bad)
                errs.append(("accepted", bad))
            except ValueError:
                pass
        a = L.set_override(pl, "available", now=now, source="nba_report", source_ts=now - 900, note="  per  1 pm report ")
        b = L.set_override(pl, "available", now=now + 300, source="team", source_ts=now + 200)
        sig_a = L._ov_sig({"k|SA": a}, {"SA"})
        sig_b = L._ov_sig({"k|SA": b}, {"SA"})
        rq_a = L.req_sig({"date": "d", "overrides": {"k|SA": dict(a, tip_ts=tip)}})
        rq_b = L.req_sig({"date": "d", "overrides": {"k|SA": dict(b, tip_ts=tip)}})
        c = L.set_override(pl, "out", now=now + 400, source="reporter")
        ov = L.active_overrides(now + 500)
        merged_out = L.merge_status({"value": "active", "level": "active", "read_ts": now}, list(ov.values())[0],
                                    now=now + 500)
        L.set_override(pl, "available", now=now + 600, source="nba_report", source_ts=now + 500)
        ov2 = list(L.active_overrides(now + 700).values())[0]
        espn_out = L.merge_status({"value": "out", "level": "out", "read_ts": now, "source": "ESPN"}, ov2, now=now + 700)
        plays = L.merge_status({"value": "questionable", "level": "questionable", "read_ts": now}, ov2, now=now + 700)
    finally:
        boardshare._DIR = saved
        shutil.rmtree(d, ignore_errors=True)
    ck("BA11 the owner's word carries its source (a fixed list), that source's own time (two days back at most, never "
       "ahead) and a short note -- anything else refused; the same word again keeps its first time (its signature AND "
       "the PC's request signature: attribution is no input, so nothing is recalculated) and takes the new attribution, stamped reconfirmed; a new word is a new time; "
       "'available' puts a questionable man in play, names its source and time, and never lifts an ESPN OUT",
       not errs and a["status"]["source_label"] == "the NBA's official injury report" and a["status"]["note"]
       == "per 1 pm report" and a["status"]["source_ts"] == round(now - 900) and b["status"]["ts"] == a["status"]["ts"]
       and b["status"]["reconfirmed_ts"] == now + 300 and b["status"]["source"] == "team" and sig_a == sig_b
       and rq_a == rq_b
       and "note" not in b["status"] and c["status"]["ts"] == now + 400 and merged_out["level"] == "out"
       and "source: a reporter or news report" in merged_out["source"] and espn_out["level"] == "out"
       and espn_out.get("owner_pending") == "available" and plays["level"] == "active"
       and "OWNER-CONFIRMED available" in plays["source"] and "source: the NBA's official injury report, as of"
       in plays["source"], json.dumps([errs, a, b, c, merged_out, espn_out, plays], default=str)[:1500])
    # the route: one word for several players, each on his own; a bad source refused before anything is recorded
    import app as A
    sys.path.insert(0, os.path.join(_ROOT, "tests"))
    from guards_auto_nba_dfs_live import _gen
    import nba_dfs as N
    text = _gen()                              # tips in 2099: every player still ahead
    slate = N.parse_csv(text)
    later = [p for p in slate["players"] if p["team"] == "AAA" and (p.get("start_ts") or 0) > now]
    ids = [p["id"] for p in later] + ["nope"]
    boardshare._DIR = os.path.join(d, "boards2")
    os.makedirs(boardshare._DIR, exist_ok=True)
    saved_tok = A._SIM_TOKEN
    A._SIM_TOKEN = "guard-token"
    hdr = {"X-Sim-Token": "guard-token"}
    try:
        with A.app.test_client() as c:
            r_bad = c.post("/api/nba/dfs/override", json={"csv": text, "ids": ids, "kind": "available",
                                                          "source": "twitter"}, headers=hdr)
            n_bad = len(L.active_overrides(now))
            r_kind = c.post("/api/nba/dfs/override", json={"csv": text, "ids": ids, "kind": "minutes"}, headers=hdr)
            r_many = c.post("/api/nba/dfs/override", json={"csv": text, "ids": ["x"] * 41, "kind": "available"},
                            headers=hdr)
            r = c.post("/api/nba/dfs/override", json={"csv": text, "ids": ids, "kind": "available",
                                                      "source": "nba_report", "source_ts": now - 60}, headers=hdr)
            j = r.get_json() or {}
            n_ok = len(L.active_overrides(now))
            srcs = {v["status"].get("source") for v in L.active_overrides(now).values()}
    finally:
        A._SIM_TOKEN = saved_tok
        boardshare._DIR = saved
        shutil.rmtree(d, ignore_errors=True)
    ck("BA11 a whole club's ticked players are recorded in one request, each on his own with the same source and time; "
       "an id not in the file is named, never guessed; a bad source records nobody; more than 40 at once is refused, never "
       "cut; several players take a status word only; the view carries the league's report link and the source list",
       r_bad.status_code == 400 and n_bad == 0 and r_kind.status_code == 400 and r_many.status_code == 400
       and r.status_code == 200
       and len(j.get("set") or []) == len(later) == n_ok and [x["id"] for x in j.get("skipped") or []] == ["nope"]
       and srcs == {"nba_report"} and (j.get("live") or {}).get("official_url", "").startswith("https://www.nba.com/")
       and "nba_report" in ((j.get("live") or {}).get("sources") or {}),
       json.dumps([r_bad.status_code, n_bad, r_kind.status_code, r.status_code, j.get("set"), j.get("skipped")],
                  default=str)[:800])


def _ci_checks(ck):
    wf = open(os.path.join(_ROOT, ".github", "workflows", "guards.yml"), encoding="utf-8").read()
    m = re.search(r"timeout-minutes:\s*(\d+)", wf)
    pc = open(os.path.join(_ROOT, "requirements-pc.txt"), encoding="utf-8").read()
    ck("BA12 CI installs what the guards import: the server's requirements, the PC's (numpy) and pyyaml, and gives the "
       "whole suite 60 minutes; the server's own requirements still hold no numpy (requirements-pc.txt says why)",
       "-r requirements.txt" in wf and "-r requirements-pc.txt" in wf and "pyyaml" in wf and "numpy" in pc
       and m is not None and int(m.group(1)) >= 60
       and "numpy" not in open(os.path.join(_ROOT, "requirements.txt"), encoding="utf-8").read(), wf[-600:])


def run(ck):
    _ci_checks(ck)
    _report_checks(ck)
    _watch_checks(ck)
    _card_checks(ck)
    _flag_checks(ck)
    _version_checks(ck)
    _store_checks(ck)
    _stall_checks(ck)
    _sweep_checks(ck)
    _attribution_checks(ck)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
