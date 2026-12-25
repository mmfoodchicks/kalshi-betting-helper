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
  BQ5  the nightly jobs let the Build queue in before the first and between them, never more than once in five minutes,
       and a failure there never stops them
  BQ6  the page says a press is on its way at once; a player pool that never answers no longer swallows it (and every
       press after it): it goes, or says it did not when picks are saved for that slate
  BQ8  a scheduled build failing beside a queued Build the PC has already tried does not make that Build read as untried
  BQ7  nothing the PC does for itself goes ahead of a press: on 2026-12-20 it came back at about 7:45 am with his classic
       queued and saved showdown snapshots until 8:32 before it read the queue. The snapshots stop for a press (and for
       the rebuild after the inactives), a scheduled showdown more than two hours from its lock waits for a pressed
       classic; a press the PC has already tried and could not build holds nothing back; a queue that did not answer is
       asked again and then shown as failing, never read as empty in silence
  BQ9  the PC builds a showdown for itself only on game day (the owner, 2026-12-25: "showdowns run far too often ... I don't
       want my computer to be inundated"; 46 builds seen for 12 games since 12-10, 33 of them days early, because
       DraftKings moved a price or a status): four hours out, again in the last hour, then only for a status that moved

    python3 tests/guards_auto_build_queue.py      # exits 1 on any failed check
"""
import contextlib
import datetime
import io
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

N_CHECKS = 9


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
    ck("BQ5 the nightly jobs look at the Build queue before the first and again once five minutes have passed (a press used "
       "to wait for every one), not after quick ones, and a failure in that look is recorded and stops nothing",
       slow == look + ["nfl_deep"] + look + ["nba_matchup", "nfl_matchup"]
       and quick == look + ["nfl_deep", "nba_matchup"] + look + ["nfl_matchup"] and ("classic tourney", "ValueError") in results,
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


def _first_checks(ck):
    import clock
    import dfs_tourney
    import dk
    import boardshare
    import pc_worker as W
    import sd_capture
    names = ("_api", "_yield_point", "_cfg_value", "_protect_safe", "_job_result", "_ship_boards", "_notify", "_report_attempt",
             "_picked_builds", "_build_banner", "_tourney_state_path", "_sd_pool_sig",
             "_cl_profile", "_mem_watch", "_mem_report", "_stamp_profile", "_ckpt_landed", "_cl_sims")
    keep = {n: getattr(W, n) for n in names}
    old = (dk.slates, dk.contests, dk.slate_for, sd_capture.due, sd_capture.captured, sd_capture.capture, boardshare._DIR,
           dfs_tourney.build_nfl_showdown, dfs_tourney.build_nfl_classic, dfs_tourney.available)
    tmp = tempfile.mkdtemp(prefix="vigil-first-guard-")
    lock = datetime.datetime(2026, 12, 20, 11, 0, tzinfo=clock.MT).timestamp()
    now, queue, did, results, naps = [lock - 170 * 60], [], [], [], []
    try:
        for n in names:
            setattr(W, n, lambda *a, **k: None)
        boardshare._DIR = os.path.join(tmp, "boards")
        os.makedirs(boardshare._DIR)
        W._tourney_state_path = lambda: os.path.join(tmp, "state.json")
        W._job_result = lambda label, e=None: results.append((label, e is None))
        down = [0]

        def api(url, tok, path, **k):
            if path == "/api/dfs/tourney/requests":
                if down[0]:
                    down[0] -= 1
                    raise OSError("no answer")
                return {"requests": [dict(r) for r in queue]}
            return {}
        W._api = api

        class _T:
            def __getattr__(self, k):
                return getattr(time, k)

            def time(self):
                return now[0]

            def sleep(self, s):
                naps.append(s)
        W.time = _T()
        main = {"draft_group_id": 7, "contest_type": 21, "games": 11, "tag": None, "starts": _est(lock)}
        sds = [{"draft_group_id": g, "contest_type": 96, "games": 1, "tag": None, "starts": _est(lock + h * 3600)}
               for g, h in ((21, 0), (22, 1), (23, 7))]
        dk.slates = lambda sport: [main] + sds
        dk.contests = lambda sport, draft_group_id=None: [{"draft_group_id": g, "prize_pool": 1e6} for g in (21, 22, 23)]
        dk.slate_for = lambda sport, draft_group_id=None: {"csv": "x", "starts": _est(lock)}
        sd_capture.captured = lambda: set()
        sd_capture.due = lambda slates, t, done: [(g, "lead", lock + 9 * 3600) for g in (21, 22, 23)]
        arrive = [None]                                  # a press that lands while capture N runs

        def capture(dg, label, lk):
            did.append(("capture", dg))
            if arrive[0] == dg:
                queue.append({"dg": 7, "kind": "classic", "ts": int(now[0])})
            return {"status": "captured", "replay": "exact"}
        sd_capture.capture = capture
        press = {"dg": 7, "kind": "classic", "ts": int(now[0])}

        def shots(q, arrives=None, at=None, done=None):
            queue[:], arrive[0], now[0] = q, arrives, lock - (at or 170) * 60
            W._tourney_state_save({"cl_windows": {"7": done}} if done else {})
            del did[:]
            W._task_sd_capture("u", "t")
            return [g for _w, g in did]
        cap = {"free": shots([]), "pressed": shots([press]), "mid": shots([], arrives=21),
               "tried": shots([dict(press, attempt={"ts": 1, "why": "no pool"})]), "showdown": shots([dict(press, kind="showdown", dg=22)]),
               "inactives": shots([], at=80), "rebuilt": shots([], at=80, done="2026-12-20 pregame")}
        # the schedule's showdowns beside a pressed classic (23 starts too late to be the schedule's own yet)
        dfs_tourney.available = lambda: True

        def showdown(dg, **k):
            did.append(("showdown", dg))
        dfs_tourney.build_nfl_showdown = showdown

        def shows(q, at):
            queue[:], now[0] = q, lock - at * 60
            del did[:]
            W._task_showdown_tourney("u", "t")
            return [g for _w, g in did]
        sd = {"alone": shows([], 170), "classic pressed": shows([press], 170), "near lock": shows([press], 100),
              "both pressed": shows([press, dict(press, kind="showdown", dg=23)], 170),
              "showdown pressed": shows([dict(press, kind="showdown", dg=23)], 170),
              "tried": shows([dict(press, attempt={"ts": 1, "why": "x"})], 170)}
        # a left-over build is sized for the after-the-inactives window, not for lock
        asked = {}
        W._cl_sims = lambda due, board: asked.setdefault("sims", due) and 1
        W._cl_profile = lambda due, board, window: (asked.setdefault("profile", due),
                                                    {"name": "standard", "requested": "standard", "why": ""})[1]
        queue[:], now[0] = [], lock - 200 * 60
        W._tourney_state_save({"cl_started": {"7": {"window": "2026-12-19 saturday night", "ts": 1}}})
        dfs_tourney.build_nfl_classic = lambda dg, **k: None
        W._task_classic_tourney("u", "t")
        sized = {k: round((lock - v) / 60) for k, v in asked.items()}
        # the queue that does not answer
        del results[:]
        queue[:], down[0] = [press], 1
        once = (sorted(W._tourney_requests("u", "t")), list(results), list(naps))
        del results[:]
        down[0] = 2
        never = (W._tourney_requests("u", "t"), list(results))
    finally:
        W.time = time
        for n, f in keep.items():
            setattr(W, n, f)
        (dk.slates, dk.contests, dk.slate_for, sd_capture.due, sd_capture.captured, sd_capture.capture, boardshare._DIR,
         dfs_tourney.build_nfl_showdown, dfs_tourney.build_nfl_classic, dfs_tourney.available) = old
        shutil.rmtree(tmp, ignore_errors=True)
    ck("BQ7 a press goes before everything the PC does for itself: showdown snapshots stop for one (even one that lands while "
       "they run) and for the rebuild after the inactives, a scheduled showdown over two hours from lock waits for a "
       "pressed classic, a press already tried holds nothing back; a left-over build is sized for the 85-minute window; a "
       "queue that did not answer is asked again, then shown as failing",
       cap == {"free": [21, 22, 23], "pressed": [], "mid": [21], "tried": [21, 22, 23], "showdown": [], "inactives": [],
               "rebuilt": [21, 22, 23]}
       and sd == {"alone": [21, 22], "classic pressed": [], "near lock": [21], "both pressed": [23],
                  "showdown pressed": [23, 21, 22], "tried": [21, 22]}
       and sized == {"sims": 85, "profile": 85} and once == ([7], [("Build queue", True)], [2])
       and never == ({}, [("Build queue", False)]), str((cap, sd, sized, once, never)))


def _game_day_checks(ck):
    """BQ9: the owner, 2026-12-25: "showdowns run far too often ... I don't want my computer to be inundated". The real
    task over a week of ten-minute looks, DraftKings moving a price every day."""
    import clock
    import dfs_tourney
    import dk
    import boardshare
    import pc_worker as W
    names = ("_yield_point", "_ship_boards", "_notify", "_report_attempt", "_picked_builds", "_build_banner",
             "_tourney_requests", "_press_waiting", "_sd_pool_sig", "_status_changed")
    keep = {n: getattr(W, n) for n in names}
    old = (dk.slates, dk.contests, dk.slate_for, dfs_tourney.build_nfl_showdown, dfs_tourney.available, boardshare._DIR,
           boardshare.get, boardshare.put)
    lock = datetime.datetime(2026, 12, 27, 18, 20, tzinfo=clock.MT).timestamp()
    now, boards, built, reads, wanted, moved, fail, quiet = [0], {}, [], [], {}, [False], [0], [False]
    day = lambda: "same" if quiet[0] else str(int(now[0] // 86400))      # DraftKings moves something every day
    try:
        for n in names:
            setattr(W, n, lambda *a, **k: None)
        W._tourney_requests = lambda url, tok: wanted
        W._sd_pool_sig = lambda slate: slate["csv"]
        W._status_changed = lambda board: (moved[0] and board["built_ts"] < lock - 25 * 60, "Some Player in->out")

        class _T:
            def __getattr__(self, k):
                return getattr(time, k)

            def time(self):
                return now[0]
        W.time = _T()
        dk.slates = lambda sport: [{"draft_group_id": g, "contest_type": 96, "games": 1, "starts": _est(lock)} for g in (5, 6)]
        dk.contests = lambda sport: [{"draft_group_id": 5, "prize_pool": 1e6}, {"draft_group_id": 6, "prize_pool": 2e4}]

        def slate_for(sport, draft_group_id=None):
            reads.append(draft_group_id)
            return {"csv": day(), "starts": _est(lock)}
        dk.slate_for = slate_for
        boardshare.get = lambda name, ttl=None: (boards.get(name), 0)
        boardshare.put = boards.__setitem__
        dfs_tourney.available = lambda: True

        def build(dg, **k):
            if fail[0]:
                fail[0] -= 1
                raise OSError("DraftKings did not answer")
            now[0] += 8 * 60
            built.append((dg, round((lock - now[0]) / 60)))
            return {"kind": "showdown", "engine": dfs_tourney.SD_ENGINE, "version": dfs_tourney.VERSION, "pool_sig": day(),
                    "built_ts": int(now[0]), "lineups_legal": 1, "worlds": 1}
        dfs_tourney.build_nfl_showdown = build

        def week(off=(), press=None, status=False, fails=0, days=7, still=False):
            """(minutes before lock each board landed, DraftKings pools read before game day). `off`: minutes-before-lock
            spans the PC was off; `press`: (dg, minutes before lock) a Build pressed, left on file one look after it was
            built (the site drops it when the board arrives); `still`: DraftKings moves nothing."""
            boards.clear(), wanted.clear()
            del built[:], reads[:]
            moved[0], fail[0], quiet[0], early = status, fails, still, None
            now[0] = lock - days * 86400
            while now[0] < lock + 40 * 60:
                left = (lock - now[0]) / 60
                if press and left <= press[1] and not wanted and not any(b[0] == press[0] and b[1] <= press[1] for b in built):
                    wanted[press[0]] = {"dg": press[0], "ts": int(now[0]), "kind": "showdown"}
                if early is None and left <= 240:
                    early = len(reads)
                arrived = press and any(b[0] == press[0] and b[1] <= press[1] for b in built)
                if not any(lo <= left <= hi for hi, lo in off):
                    with contextlib.redirect_stdout(io.StringIO()):
                        W._task_showdown_tourney("u", "t")
                if arrived:
                    wanted.clear()
                now[0] += 600
            return [m if dg == 5 else (dg, m) for dg, m in built], early
        got = {"plain": week(), "status": week(status=True), "off at four hours": week(off=((250, 115),)),
               "off in the last hour": week(off=((65, 24),), still=True), "pressed on Tuesday": week(press=(5, 5 * 1440)),
               "small one pressed": week(press=(6, 3000)), "failed once": week(fails=1), "off all day": week(off=((9999, 0),))}
    finally:
        W.time = time
        for n, f in keep.items():
            setattr(W, n, f)
        (dk.slates, dk.contests, dk.slate_for, dfs_tourney.build_nfl_showdown, dfs_tourney.available, boardshare._DIR,
         boardshare.get, boardshare.put) = old
    ck("BQ9 the PC builds a showdown for itself only on game day, however often DraftKings moves a price: once four hours "
       "out and once in the last hour, a third time only for a status that moved, a missed or failed one made up; its "
       "pool is not even read before that; a press of Build is built any day, a small contest's only by a press",
       got == {"plain": ([232, 44], 0), "status": ([232, 44, 16], 0), "off at four hours": ([102, 44], 0),
               "off in the last hour": ([232, 14], 0), "pressed on Tuesday": ([7192, 224, 46], 2),
               "small one pressed": ([(6, 2992), 224, 46], 2), "failed once": ([222, 44], 0), "off all day": ([], 0)}, str(got))


def _tried_checks(ck):
    import app as A
    import boardshare
    import errlog
    tmp = tempfile.mkdtemp(prefix="vigil-tried-guard-")
    old = (boardshare._DIR, A._pc_auth_ok, A._auth, errlog.note, A._SIM_TOKEN)
    notes, ts = [], int(time.time()) - 60
    try:
        boardshare._DIR, A._SIM_TOKEN = tmp, "guardtoktried"
        A._pc_auth_ok = lambda: True
        errlog.note = lambda code, e=None, path=None, msg=None, **k: notes.append((code, msg or str(e)))
        c, h = A.app.test_client(), {"X-Sim-Token": "guardtoktried"}

        def tried():
            rows = c.get("/api/dfs/tourney/requests", headers=h).get_json()["requests"]
            return [(r["dg"], (r.get("attempt") or {}).get("why")) for r in rows]

        def report(req_ts, why):
            c.post("/api/dfs/tourney/attempt", headers=h, json={"dg": 21, "req_ts": req_ts, "why": why, "kind": "showdown"})
            return tried()
        req = {"sport": "nfl", "kind": "showdown", "ts": ts, "starts_ts": time.time() + 86400, "pick": {"exclude": []}}
        A._tourney_json_save(A._TOURNEY_REQ, {"21": req})
        seen = [tried(), report(ts, "player picker: x"), report(0, "no projections yet"), report(0, "no projections yet")]
        logged = [m for code, m in notes if code == "TOURN-attempt-sd"]
        A._tourney_json_save(A._TOURNEY_REQ, {"21": dict(req, ts=ts + 30)})       # pressed again: a clean start
        again = [tried(), report(0, "no projections yet")]
    finally:
        boardshare._DIR, A._pc_auth_ok, A._auth, errlog.note, A._SIM_TOKEN = old
        shutil.rmtree(tmp, ignore_errors=True)
    ck("BQ8 the schedule's own failure on a slate never erases what became of the Build queued for it (it read as untried again "
       "and held the PC's own work back for days); a new press starts clean, and each failure is ledgered once an hour",
       seen == [[(21, None)], [(21, "player picker: x")], [(21, "player picker: x")], [(21, "player picker: x")]]
       and len(logged) == 2 and again == [[(21, None)], [(21, None)]], str((seen, logged, again)))


def run(ck):
    _site_checks(ck)
    _pc_checks(ck)
    _closed_checks(ck)
    _nightly_checks(ck)
    _page_checks(ck)
    _first_checks(ck)
    _game_day_checks(ck)
    _tried_checks(ck)


if __name__ == "__main__":
    bad = []

    def _check(name, ok, detail=""):
        print(("  ok  " if ok else "FAIL  ") + name + ("" if ok else f"  [{detail}]"))
        if not ok:
            bad.append(name)
    run(_check)
    print(f"{N_CHECKS - len(bad)} passed, {len(bad)} failed")
    sys.exit(1 if bad else 0)
