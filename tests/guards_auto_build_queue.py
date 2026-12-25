"""Guards for the tab's Build button on a classic slate (2026-12-25; section BQ). The owner: "I sat there for hours
watching the PC not pick it up, then for a showdown to trip it immediately" (Sunday 2026-12-20).

  BQ1  a classic press is never refused because DraftKings' lobby did not answer (a showdown pressed the same minute was
       queued); a slate whose biggest contest really is under $1M still is, by name and figure
  BQ2  every press is ledgered with what became of it -- queued, refused, cancelled -- and so is its handing to the PC,
       once; no player's name reaches the ledger
  BQ3  a classic slate he has built himself is rebuilt once after its inactives, 85-40 minutes before its lock, as the
       Sunday main slate is: never one with no board, a showdown, one outside its window or past lock, never twice, and
       his own press inside the window is that window's build

    python3 tests/guards_auto_build_queue.py      # exits 1 on any failed check
"""
import datetime
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

N_CHECKS = 3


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


def run(ck):
    _site_checks(ck)
    _pc_checks(ck)


if __name__ == "__main__":
    bad = []

    def _check(name, ok, detail=""):
        print(("  ok  " if ok else "FAIL  ") + name + ("" if ok else f"  [{detail}]"))
        if not ok:
            bad.append(name)
    run(_check)
    print(f"{N_CHECKS - len(bad)} passed, {len(bad)} failed")
    sys.exit(1 if bad else 0)
