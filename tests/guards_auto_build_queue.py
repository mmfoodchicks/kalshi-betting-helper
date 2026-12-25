"""Guards for the tab's Build button on a classic slate (2026-12-25; section BQ). The owner: "I sat there for hours
watching the PC not pick it up, then for a showdown to trip it immediately" (Sunday 2026-12-20).

  BQ1  a classic press is never refused because DraftKings' lobby did not answer (a showdown pressed the same minute was
       queued); a slate whose biggest contest really is under $1M still is, by name and figure
  BQ2  every press is ledgered with what became of it -- queued, refused, cancelled -- and so is its handing to the PC,
       once; no player's name reaches the ledger
  BQ3  a classic slate he has built himself is rebuilt once after its inactives, 85-40 minutes before its lock, as the
       Sunday main slate is: never one with no board, a showdown, one outside its window or past lock, never twice, and
       his own press inside the window is that window's build
  BQ4  the Saturday-night build the PC was closed in the middle of (the owner, that Sunday: "I was playing league the night
       before and was lagging so I closed the terminal") is finished when the PC is back, once, while there is room before
       the after-the-inactives window; a build that failed, or landed, leaves nothing to finish
  BQ5  the nightly jobs let the Build queue in between them, never more than once in five minutes, and a failure there
       never stops them
  BQ6  the page says a press is on its way at once; a player pool that never answers no longer swallows it (and every
       press after it): it goes, or says it did not when picks are saved for that slate

    python3 tests/guards_auto_build_queue.py      # exits 1 on any failed check
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

N_CHECKS = 6


def _est(ts):
    """DraftKings' lobby start string: Eastern, no zone."""
    import clock
    return datetime.datetime.fromtimestamp(ts, clock.ET).strftime("%Y-%m-%dT%H:%M:%S.0000000")


def _site_checks(ck):
    import app as A
    import boardshare
    import dk
    import errlog
    import racing
    keep = (boardshare._DIR, dk._get, dk.contests, dk.slates, errlog.note, A._pc_auth_ok, dict(racing._form_cache))
    tmp, said = tempfile.mkdtemp(prefix="vigil-queue-guard-"), []
    c = A.app.test_client()

    def press(dg, kind="classic", **more):
        return c.post("/api/dfs/tourney/request", json=dict(sport="nfl", dg=dg, kind=kind, label="x", **more))

    def rows(code):
        return [m for k, m in said if k == code]
    try:
        boardshare._DIR = tmp
        errlog.note = lambda code, *a, **k: said.append((code, str(k.get("msg") or "")))
        A._TOURNEY_SEEN.clear()

        def dead(*a, **k):
            raise OSError("timed out")
        dk._get = dead                               # the lobby does not answer: slates() and contests() both empty
        for k in [k for k in racing._form_cache if str(k[0]).startswith("dk_")]:
            racing._form_cache.pop(k)
        sd, cl = press(1583, "showdown").get_json(), press(1579).get_json()
        on_list = sorted((r["dg"], r["kind"]) for r in A._tourney_pending())
        dk.slates = lambda sport: []

        def lobby(dg, pool):                         # dk.contests on a lobby that lists one slate
            row = {"prize_pool": pool, "draft_group_id": dg}
            return lambda sport, draft_group_id=None: [row] if draft_group_id in (None, dg) else []
        dk.contests = lobby(1600, 250000.0)
        small, locked = press(1600), press(1601)
        ck("BQ1 a classic Build pressed while DraftKings' lobby does not answer is queued like a showdown's, for the PC to "
           "decide; a slate whose biggest contest is $250,000 is still refused, with the figure, and so is one a lobby that "
           "did answer no longer lists",
           sd.get("queued") is True and cl.get("queued") is True and on_list == [(1579, "classic"), (1583, "showdown")]
           and small.status_code == 400 and "$250,000" in small.get_json()["error"]
           and locked.status_code == 400 and "no longer lists" in locked.get_json()["error"]
           and all(r["dg"] not in (1600, 1601) for r in A._tourney_pending()),
           str((sd, cl, on_list, small.get_json(), locked.get_json())))

        # ---- BQ2 ------------------------------------------------------------------------------------------------
        dk.contests = lobby(1579, 2.5e6)
        again = press(1579).get_json()
        bad = press(1579, pick={"force": "Secret Name"})
        press(1583, "showdown", cancel=True)
        A._pc_auth_ok = lambda: True
        for _i in range(3):
            got = c.get("/api/dfs/tourney/requests").get_json()["requests"]
        p, h = rows("TOURN-press"), rows("TOURN-handed")
        ck("BQ2 the ledger says what became of every press -- queued, queued over an older one, refused and why, "
           "cancelled -- and when the PC was handed it, once; a pick's names never reach it",
           p == ["dg 1583 showdown: queued", "dg 1579 classic: queued",
                 "dg 1600 classic: refused - its biggest contest is $250,000",
                 "dg 1601 classic: refused - DraftKings no longer lists this slate",
                 "dg 1579 classic: queued, replacing the one queued",
                 "dg 1579 classic: refused - the player picks could not be read", "dg 1583 showdown: cancelled"]
           and again["replaced"] is True and bad.status_code == 400
           and [r["dg"] for r in got] == [1579] and len(h) == 1 and h[0].startswith("handed to the PC: dg 1579 classic ")
           and not any("Secret" in m for _k, m in said), str((p, h, bad.get_json()))[:700])
    finally:
        boardshare._DIR, dk._get, dk.contests, dk.slates, errlog.note, A._pc_auth_ok = keep[:6]
        racing._form_cache.clear()
        racing._form_cache.update(keep[6])
        A._TOURNEY_SEEN.clear()
        shutil.rmtree(tmp, ignore_errors=True)


def _pc_checks(ck):
    import boardshare
    import dfs_tourney
    import dk
    import pc_worker as W
    tmp = tempfile.mkdtemp(prefix="vigil-queue-guard-")
    names = ("_api", "_picked_builds", "_yield_point", "_build_banner", "_mem_watch", "_cl_profile", "_mem_report",
             "_ship_boards", "_notify", "_ckpt_landed", "_stamp_profile", "_tourney_resave", "_report_attempt")
    keep = {n: getattr(W, n) for n in names}
    old = (boardshare._DIR, dk.slates, dk.slate_for, dfs_tourney.build_nfl_classic, dfs_tourney.available, W.time.time)
    now0 = time.time()
    built, reqs, clock_ = [], [], [now0]
    try:
        boardshare._DIR = os.path.join(tmp, "boards")
        os.makedirs(boardshare._DIR)
        for n in names:
            setattr(W, n, lambda *a, **k: None)
        W._cl_profile = lambda *a, **k: {"name": "standard", "requested": "standard", "why": ""}
        W._tourney_resave = lambda *a, **k: True
        W._api = lambda url, tok, path, **k: {"requests": list(reqs)}

        def build(dg, **k):
            built.append((dg, bool(k.get("fresh_inputs"))))
            return {"kind": "classic", "built_ts": clock_[0], "candidates": 1, "worlds": 1, "contests": [], "timings": {}}
        dfs_tourney.build_nfl_classic, dfs_tourney.available = build, lambda: True
        dk.slate_for = lambda sport, draft_group_id=None: {"csv": "x"}

        class _T:                                     # the worker's clock alone: files keep the machine's own time
            def __getattr__(self, k):
                return getattr(time, k)

            def time(self):
                return clock_[0]
        real_time, W.time = W.time, _T()
        lock = now0 + 6 * 3600
        S = [{"draft_group_id": 3, "contest_type": 21, "games": 3, "tag": "(Fri)", "starts": _est(lock)},      # he built it
             {"draft_group_id": 4, "contest_type": 21, "games": 2, "tag": "(Late)", "starts": _est(lock)},     # he did not
             {"draft_group_id": 5, "contest_type": 96, "games": 1, "tag": None, "starts": _est(lock)}]
        dk.slates = lambda sport: S
        boardshare.put("cl_tourney_nfl_3", {"kind": "classic", "built_ts": now0 - 600, "timings": {}})
        boardshare.put("cl_tourney_nfl_5", {"kind": "classic", "built_ts": now0 - 600, "timings": {}})

        def at(mins, n=1):
            clock_[0], start = lock - 60 * mins, len(built)
            for _i in range(n):
                W._task_classic_tourney("u", "t")
            return built[start:]
        import clock
        sat = datetime.datetime(2027, 1, 2, 20, 0, tzinfo=clock.MT).timestamp()       # the main slate's own evening
        sunday = [dict(S[0], starts=_est(sat + 15 * 3600))]
        evening = (W._cl_window_key(sat + 15 * 3600, now=sat), W._cl_after_inactives(sunday, set(), now=sat),
                   W._cl_after_inactives(sunday, set(), now=sat + 15 * 3600 - 60 * 70),
                   W._cl_after_inactives(sunday, {3}, now=sat + 15 * 3600 - 60 * 70))
        # a Saturday classic listed 42 minutes before its lock whose turn comes after 6 pm, behind a longer build
        S6, turn = [dict(S[0], starts=_est(sat + 1200))], [sat - 60 * 22, sat + 60]
        dk.slates, keep_key = (lambda sport: S6), W._cl_window_key
        asked = []

        def ticking(st, now=None):
            asked.append(turn[min(len(asked), 1)])
            return keep_key(st, now=asked[-1])
        W._cl_window_key = ticking
        clock_[0] = sat + 60
        W._task_classic_tourney("u", "t")
        behind, W._cl_window_key = list(built), keep_key
        dk.slates = lambda sport: S
        early, inside, after, past = at(300), at(80, n=2), at(30), at(-10)
        # his press inside the next slate's window is that window's build
        lock2 = lock + 86400
        S[:] = [{"draft_group_id": 7, "contest_type": 21, "games": 2, "tag": "(Sat)", "starts": _est(lock2)}]
        boardshare.put("cl_tourney_nfl_7", {"kind": "classic", "built_ts": now0 - 600, "timings": {}})
        lock = lock2
        reqs[:] = [{"dg": 7, "kind": "classic", "ts": int(lock2 - 60 * 75)}]
        pressed = at(74)
        reqs.clear()
        then = at(60, n=2)
        W.time = real_time
        ck("BQ3 a classic slate he has built is built again once, on fresh inputs, 85-40 minutes before its own lock; "
           "one he never built, a showdown and the hours outside the window (the main slate's Saturday night too) build nothing, nor does a second pass; his "
           "own press inside the window is that window's build",
           evening == ("2027-01-02 saturday night", [], [(3, sunday[0])], [])
           and behind == [] and len(asked) == 2 and early == [] and inside == [(3, True)] and after == [] and past == [] and pressed == [(7, True)] and then == [],
           str((evening, behind, asked, early, inside, after, past, pressed, then)))
    finally:
        W.time = time
        for n, f in keep.items():
            setattr(W, n, f)
        boardshare._DIR, dk.slates, dk.slate_for, dfs_tourney.build_nfl_classic, dfs_tourney.available = old[:5]
        shutil.rmtree(tmp, ignore_errors=True)


class _Closed(BaseException):
    """The terminal closed: nothing in the worker catches it, so nothing after the build runs."""


def _closed_checks(ck):
    import boardshare
    import clock
    import dfs_tourney
    import dk
    import pc_worker as W
    tmp = tempfile.mkdtemp(prefix="vigil-closed-guard-")
    names = ("_api", "_picked_builds", "_yield_point", "_mem_watch", "_mem_report", "_mem_stop", "_ship_boards", "_notify",
             "_ckpt_landed", "_stamp_profile", "_tourney_resave", "_report_attempt", "_cl_profile", "_build_banner")
    keep = {n: getattr(W, n) for n in names}
    old = (boardshare._DIR, dk.slates, dk.slate_for, dfs_tourney.build_nfl_classic, dfs_tourney.available)
    lock = datetime.datetime(2026, 12, 20, 11, 0, tzinfo=clock.MT).timestamp()
    now, how, built, marks = [0.0], ["land"], [], {}
    try:
        for n in names:
            setattr(W, n, lambda *a, **k: None)
        W._tourney_resave = lambda *a, **k: True
        W._cl_profile = lambda *a, **k: {"name": "standard", "requested": "standard", "why": ""}
        W._api = lambda url, tok, path, **k: {"requests": []}

        def build(dg, **k):
            built.append(round((lock - now[0]) / 60))
            if how[0] == "close":
                raise _Closed()
            if how[0] == "fail":
                raise RuntimeError("no projections")
            if how[0] == "nothing":
                return None
            return {"kind": "classic", "built_ts": now[0], "candidates": 1, "worlds": 1, "contests": [], "timings": {}}
        dfs_tourney.build_nfl_classic, dfs_tourney.available = build, lambda: True
        dk.slate_for = lambda sport, draft_group_id=None: {"csv": "x"}
        dk.slates = lambda sport: [{"draft_group_id": 7, "contest_type": 21, "games": 11, "tag": None, "starts": _est(lock)}]

        class _T:
            def __getattr__(self, k):
                return getattr(time, k)

            def time(self):
                return now[0]
        W.time = _T()

        def story(name, saturday, *later):
            """Saturday 9:41 pm's build ends as `saturday` says, then one pass at each (minutes to lock): what built."""
            boardshare._DIR = os.path.join(tmp, name, "boards")
            os.makedirs(boardshare._DIR)
            del built[:]
            now[0], how[0] = lock - 799 * 60, saturday
            try:
                W._task_classic_tourney("u", "t")
            except _Closed:
                pass
            how[0], out = "land", []
            for mins in later:
                now[0], n = lock - mins * 60, len(built)
                W._task_classic_tourney("u", "t")
                b, _age = boardshare.get("cl_tourney_nfl_7", None)
                out.append((len(built) - n, ((b or {}).get("requested_by") or {}).get("why") if len(built) > n else None))
            marks[name] = W._tourney_state().get("cl_started")
            return out
        full = W._CL_FULL_GUESS_S / 60 + 10 + W._CL_PREGAME_MIN[0]
        got = {"closed": story("a", "close", 180, 170, 80), "same night": story("b", "close", 780, 180),
               "no room": story("c", "close", full - 1, 80), "just room": story("d", "close", full + 1),
               "failed": story("e", "fail", 180), "nothing": story("f", "nothing", 180), "landed": story("g", "land", 180)}
    finally:
        W.time = time
        for n, f in keep.items():
            setattr(W, n, f)
        boardshare._DIR, dk.slates, dk.slate_for, dfs_tourney.build_nfl_classic, dfs_tourney.available = old
        shutil.rmtree(tmp, ignore_errors=True)
    sat = "scheduled (2026-12-19 saturday night)"
    left = sat + ": the PC was closed during it, finishing it now"
    pre = "scheduled (2026-12-20 pregame)"
    ck("BQ4 a Saturday-night build the PC was closed in the middle of is finished once when the PC is back, and still built "
       "again after the inactives; with no room before that window it waits for it; one that failed, had nothing to build "
       "or landed is not started again on Sunday morning",
       got == {"closed": [(1, left), (0, None), (1, pre)], "same night": [(1, sat), (0, None)],
               "no room": [(0, None), (1, pre)], "just room": [(1, left)], "failed": [(0, None)], "nothing": [(0, None)],
               "landed": [(0, None)]} and marks == {k: {} for k in "abcdefg"}, str((got, marks)))


def _nightly_checks(ck):
    import pc_worker as W
    names = ("_api", "_yield_point", "_task_sd_capture", "_task_showdown_tourney", "_task_classic_tourney", "_job_result",
             "_notify")
    keep = {n: getattr(W, n) for n in names}
    import deep_cache
    import matchups
    import nba_matchup
    import pcstamp
    import pro_sim
    seen, clock_, step = [], [1000.0], [400.0, 100.0, 400.0]      # what each job takes
    old = (pro_sim.in_season, nba_matchup.run_job, matchups.nfl_data_job, deep_cache.save, pcstamp.banner)

    def job(name):
        def run_(*a, **k):
            seen.append(name)
            clock_[0] += step.pop(0)
        return run_
    try:
        for n in names:
            setattr(W, n, lambda *a, **k: None)
        # three jobs are due (nfl_deep, nba_matchup, nfl_matchup): the server holds a fresh copy of the rest
        have = {f"{k}.pkl": 60 for k in ("mlb_deep", "f1", "nascar", "nfl_season", "nhl_deep", "nba_deep", "cfb", "nfl",
                                         "nba_season", "nhl_season", "model_trust")}
        W._api = lambda url, tok, path, **k: {"have": have, "requested": {}}
        results = []
        W._job_result = lambda label, e=None: results.append((label, type(e).__name__ if e else None))
        W._task_showdown_tourney = lambda u, t: seen.append("showdowns")
        W._task_sd_capture = lambda u, t: seen.append("captures")

        def classic(u, t):
            seen.append("classics")
            raise ValueError("the lobby is down")
        W._task_classic_tourney = classic
        pro_sim.in_season = lambda lg: lg == "nfl"
        nba_matchup.run_job, matchups.nfl_data_job = job("nba_matchup"), job("nfl_matchup")
        deep_cache.save = lambda *a, **k: None
        pcstamp.banner = lambda *a, **k: None
        import nfl_deep_season
        import nfl_season
        o2 = (nfl_deep_season.run_deep, nfl_deep_season.publishable, nfl_season._season)
        nfl_deep_season.run_deep, nfl_deep_season.publishable = (lambda *a, **k: job("nfl_deep")() or {}), (lambda a: False)
        nfl_season._season = lambda: 2026

        class _T:
            def __getattr__(self, k):
                return getattr(time, k)

            def time(self):
                return clock_[0]
        W.time = _T()
        try:
            W._task_deep("u", "t")
            slow = list(seen)
            del seen[:]
            step[:] = [100.0, 250.0, 100.0]
            W._task_deep("u", "t")
            quick = list(seen)
        finally:
            nfl_deep_season.run_deep, nfl_deep_season.publishable, nfl_season._season = o2
    finally:
        W.time = time
        for n, f in keep.items():
            setattr(W, n, f)
        pro_sim.in_season, nba_matchup.run_job, matchups.nfl_data_job, deep_cache.save, pcstamp.banner = old
    look = ["captures", "showdowns", "classics"]
    ck("BQ5 the nightly jobs look at the Build queue again between two of them once five minutes have passed (a press used "
       "to wait for every one), not after quick ones, and a failure in that look is recorded and stops nothing",
       slow == ["nfl_deep"] + look + ["nba_matchup", "nfl_matchup"]
       and quick == ["nfl_deep", "nba_matchup"] + look + ["nfl_matchup"] and ("classic tourney", "ValueError") in results,
       str((slow, quick, results[:8])))


def _page_checks(ck):
    app = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    fn = app[app.index("async function dfsTourneyRequest() {"):app.index("async function dfsTourneyCancel(")]
    if not shutil.which("node"):
        ck("(node absent: the Build button's page check) BQ6", True)
        return
    js = """
const said = [], sent = []; let ready, saved = {};
let _dfsTourneyBusy = false, _dfsTourneyData = null, _dfsTourneyDg = null, _dfsTourneyPicked = false;
const $ = () => ({value: "7"}); const localStorage = {getItem: (k) => saved[k] || null};
const _dfsSlateOf = () => ({games: 3}), _dfsSlateWhat = () => "3-game classic", _dfsDkWhen = () => "Fri";
const renderDfsTourneyBuild = (m) => said.push(m), renderDfsTourney = () => 0, loadDfsTourneyList = () => 0;
const dfsPickReady = () => ready, dfsPickPayload = () => null;
const waits = []; const setTimeout = (f, ms) => { waits.push(ms); Promise.resolve().then(() => Promise.resolve()).then(() => f()); };
const fetch = async (u, o) => { sent.push(JSON.parse(o.body).dg); return {json: async () => ({queued: true, ts: 1})}; };
""" + fn + """
(async () => {
  const out = {};
  const press = async (r, s) => { ready = r; saved = s; said.length = 0; sent.length = 0; await dfsTourneyRequest();
                                  return {first: said[0], last: said[said.length - 1], sent: sent.length, busy: _dfsTourneyBusy}; };
  out.never = await press(new Promise(() => 0), {});
  out.neverPicks = await press(new Promise(() => 0), {"vigil.pick.dg.7": "{}"});
  out.loaded = await press(Promise.resolve(), {"vigil.pick.dg.7": "{}"});
  out.waits = waits;
  console.log(JSON.stringify(out));
})();
"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        d = {}
    first = "sending 3-game classic to the PC's queue..."
    ck("BQ6 the page says a Build press is on its way at once; a pool that never answers does not hold it (it goes), unless "
       "picks are saved for that slate, when it says it was NOT sent; and the button works again either way",
       (d.get("never") or {}).get("first") == first and d["never"]["sent"] == 1 and d["never"]["busy"] is False
       and d["neverPicks"]["sent"] == 0 and d["neverPicks"]["last"].startswith("NOT sent") and d["neverPicks"]["busy"] is False
       and d["loaded"]["sent"] == 1 and d["loaded"]["last"].startswith("queued:") and set(d["waits"]) == {20000},
       (r.stdout + r.stderr)[-600:])


def run(ck):
    _site_checks(ck)
    _pc_checks(ck)
    _closed_checks(ck)
    _nightly_checks(ck)
    _page_checks(ck)


if __name__ == "__main__":
    bad = []

    def _check(name, ok, detail=""):
        print(("  ok  " if ok else "FAIL  ") + name + ("" if ok else f"  [{detail}]"))
        if not ok:
            bad.append(name)
    run(_check)
    print(f"{N_CHECKS - len(bad)} passed, {len(bad)} failed")
    sys.exit(1 if bad else 0)
