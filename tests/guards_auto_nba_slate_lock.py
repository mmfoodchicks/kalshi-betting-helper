"""Guards for the NBA DFS build at a two-game slate's first lock (2026-12-05; section SL).

The owner, 5:13 PM MT, a 5:30 PM BOS @ DET + 8:00 PM MEM @ POR classic, default settings: "lineup 1: the time limit
stopped the search before it found a lineup". The late game's players carried the Matchups board's hours-old injury
read, so every one was held for the owner's confirmation (the injury watch read a game only from its OWN T-90); the
early game alone was left, DraftKings needs two games, and the server's 4 s ran out before the search could prove
there was no lineup (2.7 s on a faster box). Two fixes:

  SL1  the builder refuses AT ONCE, naming the game that has no usable players, when the usable players cover fewer
       games (or teams) than DraftKings needs -- and still builds, fast, when even one of that game's players is usable
  SL2  the injury watch reads every game of a night from 90 minutes before the NIGHT's first tip (the slate's lock),
       each still every 5 minutes, 12 a pass; the 10-minute near-tip rule still starts at a game's own T-90
  SL3  the card's watch line opens a game's window at the slate's first tip - 90
  SL4  the slate picker keeps a classic slate the lobby dropped at its first tip, in progress, until its LAST game
       starts (7:45 PM MT the same night: the two-game classic was gone from the picker with the 8 PM game still to
       swap); never a showdown (no late swap), never a slate a lobby read was missing 10+ minutes before its first
       tip (withdrawn; a failed, empty read stamps nothing; 5 minutes early is kept), never past the last tip or the
       memory's keep; the starts read once per draft group off its pool, a failed read tried again, at most two pools
       a call and none for a slate the lobby has not started (an empty read sent every remembered slate to DraftKings
       in one request)
  SL5  the route lists the kept slates only for the NBA tab (late=1), first; the DFS card's picker never sees them
       ... and the tab lets a started player DraftKings lists OUT be typed into a hand-built lineup (he can only be a
       locked slot of a lineup already entered)
  SL6  the injury watch's background pass remembers the lobby while a night is in its window, the tab asks for the
       kept slates and labels them, and a started classic slate's card says how late swap works

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_nba_slate_lock.py      # exits 1 on any failed check
"""
import os
import random
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _two_game_slate(N):
    """A DraftKings-shaped two-game classic file (game 0 tips at 7 PM ET, game 1 at 10 PM ET) and its projections."""
    head = "Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame,Status\n"
    lines, proj = [head], []
    pos_cycle = [("PG",), ("SG",), ("SF",), ("PF",), ("C",), ("PG", "SG"), ("SF", "PF"), ("PF", "C")]
    order = ("PG", "SG", "SF", "PF", "C", "F", "G", "UTIL")
    rng = random.Random(4)
    for g, (away, home, hh) in enumerate((("BOS", "DET", 7), ("MEM", "POR", 10))):
        for i in range(16):
            team = away if i % 2 else home
            pos = pos_cycle[i % len(pos_cycle)]
            slots = set(pos) | {"UTIL"} | ({"G"} if {"PG", "SG"} & set(pos) else set()) | (
                {"F"} if {"SF", "PF"} & set(pos) else set())
            rp = "/".join(s for s in order if s in slots)
            sal = 100 * rng.randrange(30, 110)
            pid = 41000000 + 100 * g + i
            lines.append(f"{'/'.join(pos)},P{g}x{i} ({pid}),P{g}x{i},{pid},{rp},{sal},{away}@{home} 12/05/2026 "
                         f"{hh:02d}:00PM ET,{team},20.0,\n")
            m = sal / 1000.0 * 5 * rng.uniform(0.8, 1.2)
            proj.append({"dk_id": str(pid), "name": f"P{g}x{i}", "team": team,
                         "fp": {"mean": m, "median": m, "p10": m * 0.5, "p25": m * 0.7, "p75": m * 1.2,
                                "p90": m * 1.4, "p95": m * 1.5, "sd": 5.0}, "flags": []})
    return N.parse_csv("".join(lines)), proj


def _builder_checks(ck):
    import nba_dfs as N
    saved = os.environ.pop("VIGIL_PC_WORKER", None)
    try:
        slate, proj = _two_game_slate(N)
        now = time.time()
        late = max(p["start_ts"] for p in slate["players"])
        late_ids = {str(p["id"]) for p in slate["players"] if p["start_ts"] == late}
        cheapest_late = min((p for p in slate["players"] if p["start_ts"] == late), key=lambda p: p["salary"])

        def statuses(usable_late=()):
            out = []
            for x in proj:
                held = x["dk_id"] in late_ids and x["dk_id"] not in usable_late
                out.append(dict(x, status=({"value": "unknown", "level": "unknown", "read_ts": None,
                                            "source": "the board's read (hours old)"} if held else
                                           {"value": "active", "level": "active", "read_ts": now - 60,
                                            "source": "ESPN injury report (not listed)"})))
            return {"players": out, "meta": {}}
        t = time.time()
        held = N.build(slate, N.join_projections(slate, statuses()), {})
        t_held = time.time() - t
        t = time.time()
        one = N.build(slate, N.join_projections(slate, statuses({str(cheapest_late["id"])})), {})
        t_one = time.time() - t
        why = (held.get("refused") or [""])[0]
        # a late swap's started players are FIXED (never in the rows): a failure for another reason must not blame
        # their game (Fable's review)
        early_rows = [r for r in N._rows_for(slate, N.join_projections(slate, statuses())["players"], "mean",
                                             {"gates": {p["pid"]: {"allowed": True, "decision": "ok"}
                                                        for p in slate["players"]}})[0]]
        late_fixed = [r for r in early_rows if r.game == "MEM@POR"][:1]
        swap_why = N._why_none(slate, [r for r in early_rows if r.game == "BOS@DET"], [], {}, late_fixed)
        src = open(os.path.join(_ROOT, "nba_dfs.py")).read()
    finally:
        if saved is not None:
            os.environ["VIGIL_PC_WORKER"] = saved
    ck("SL1 the builder refuses AT ONCE when the usable players cover fewer games than DraftKings needs, naming the "
       "game that has them and the one that does not (the owner's default build at 5:13 PM said 'the time limit "
       "stopped the search' -- every 8 PM player held, the 4 s spent proving no lineup); with one late-game player "
       "usable it builds, fast; the check is exact (a lineup's players come only from the usable rows)",
       not held.get("lineups") and "no legal lineup" in why and "BOS@DET" in why and "MEM@POR" in why
       and "time limit" not in why and t_held < 1.0
       and len(one.get("lineups") or []) == 1 and t_one < 2.0
       and "have_g = {r.game for r in rows}" in src and "only" not in swap_why,
       str((why[:200], round(t_held, 2), len(one.get("lineups") or []), round(t_one, 2), swap_why[:120])))


def _watch_checks(ck):
    import nba_dfs_live as L
    import boardshare
    t0 = 2000000000.0
    games = [{"game_id": "1", "home": "DET", "away": "BOS", "start_ts": t0 + 5400, "date": "2033-05-18"},
             {"game_id": "2", "home": "POR", "away": "MEM", "start_ts": t0 + 5400 + 9000, "date": "2033-05-18"},
             {"game_id": "3", "home": "LAL", "away": "BOS", "start_ts": t0 + 86400 + 5400, "date": "2033-05-19"}]
    calls = []

    def read(gids):
        calls.append((now_box[0], tuple(gids)))
        return {}, {g: {"ok": True, "read_ts": now_box[0], "listed": 0} for g in gids}
    now_box = [0.0]
    saved = boardshare._DIR
    tmp = tempfile.mkdtemp(prefix="nbaslate_guard_")
    boardshare._DIR = os.path.join(tmp, "boards")
    try:
        for m in range(-10, 300):                     # one pass a minute from t0 - 10 min for five hours
            now_box[0] = t0 + 60 * m
            L.tick(now=now_box[0], games=games, read=read, recalc=lambda d, p: None, sleep=lambda s: None)
        live = L._load(L.LIVE_FILE)
    finally:
        boardshare._DIR = saved
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    per = {}
    for ts, gids in calls:
        for g in gids:
            per.setdefault(g, []).append(ts)
    late = per.get("2") or []
    first_late = min(late) if late else None
    cadence = all(b - a >= L.READ_EVERY_S for v in per.values() for a, b in zip(v, v[1:]))
    within = all(t0 <= ts < games[int(g) - 1]["start_ts"] for g, v in per.items() if g in ("1", "2") for ts in v)
    entry = (live.get("games") or {}).get("2") or {}
    ck("SL2 the injury watch reads every game of a night from 90 minutes before the NIGHT's first tip (the slate's "
       "lock), not from its own T-90: the 8 PM game is read from the 5:30 game's T-90 on, every 5 minutes, until its "
       "own tip (before 2026-12-05 its players carried the board's hours-old read at the first lock and were all "
       "held); another night's game waits for its own night; the 10-minute near-tip rule still starts at a game's own "
       "T-90 (watching)",
       first_late is not None and first_late < t0 + 120 and within and cadence and "3" not in per
       and len(late) >= (9000 + 5400 - 120) // L.READ_EVERY_S
       and L.in_window(games[1], t0 + 60, L.first_tips(games).get("2033-05-18"))
       and not L.in_window(games[1], t0 + 60)
       and not L.watching({"ok": True, "read_ts": t0 + 60}, games[1]["start_ts"])
       and L.watching({"ok": True, "read_ts": games[1]["start_ts"] - 600}, games[1]["start_ts"])
       and entry.get("read_ts") is not None,
       str((first_late and first_late - t0, len(late), sorted(per), within, cadence)))


def _view_checks(ck):
    import nba_dfs as N
    import nba_dfs_live as L
    slate, _proj = _two_game_slate(N)
    first = slate["first_start_ts"]
    v = L.view(slate, now=first - 3600, live={"games": {}, "changes": [], "recalc": {}}, overrides={})
    late = [g for g in v.get("games") or [] if g.get("tip_ts") and g["tip_ts"] > first]
    ck("SL3 the card's watch line opens every game's window at the slate's first tip - 90 minutes (the late game "
       "reads 'in window' an hour before the first lock, not 'watch opens' at its own T-90)",
       late and all(g["window_open_ts"] == first - L.WINDOW_S and g["in_window"] for g in late),
       str([(g.get("game"), g.get("window_open_ts"), g.get("in_window")) for g in v.get("games") or []]))


def _et(ts):
    """An epoch as the lobby writes it: Eastern wall-clock time, no zone."""
    import datetime
    from zoneinfo import ZoneInfo
    return datetime.datetime.fromtimestamp(ts, ZoneInfo("America/New_York")).strftime("%Y-%m-%dT%H:%M:%S.0000000")


def _lobby_row(dg, games, ctype, first_ts, n=12):
    return {"draft_group_id": dg, "sport": "nba", "starts": _et(first_ts), "games": games, "contest_type": ctype,
            "tag": None, "matchup": "MEM @ POR" if games == 1 else None, "n_contests": n, "top_pool": 1000.0,
            "top_name": "a contest", "auto": None}


def _kept_checks(ck):
    import nba_dfs as N
    import nba_dfs_live as L
    import boardshare
    t0 = 2000000000.0
    first, last = t0 + 5400, t0 + 14400
    starts = {501: (first, last), 502: (last, last), 503: (t0 + 86400, t0 + 90000), 504: (first, last),
              505: (first, t0 + 9000), 506: (t0 + N.SEEN_KEEP_S + 1000, t0 + N.SEEN_KEEP_S + 5000)}
    calls = []

    def st(dg):
        calls.append(dg)
        if dg == 504 and calls.count(504) == 1:
            return None                                # the pool could not be read: tried again on a later call
        return starts.get(dg)
    lobby = [_lobby_row(dg, g, ct, starts[dg][0]) for dg, g, ct in
             ((501, 2, 70), (502, 1, 81), (503, 9, 70), (504, 3, 70), (505, 2, 70), (506, 4, 70))]
    saved = boardshare._DIR
    tmp = tempfile.mkdtemp(prefix="nbaseen_guard_")
    boardshare._DIR = os.path.join(tmp, "boards")
    try:
        before = N.late_swap_slates(lobby, now=t0, starts=st)               # all listed: nothing kept, nothing read
        n_before = len(calls)
        # 505 withdrawn before its first tip (dropped at t0 + 600); every other dropped at the first tip
        gone = N.late_swap_slates([r for r in lobby if r["draft_group_id"] != 505], now=t0 + 600, starts=st)
        mid = N.late_swap_slates([lobby[2]], now=first + 1800, starts=st)
        mid2 = N.late_swap_slates([lobby[2]], now=first + 2400, starts=st)
        at_last = N.late_swap_slates([lobby[2]], now=last, starts=st)
        kept = N._seen_load()
        live_calls = list(calls)                        # a listed slate's pool is never read
        stale = N.late_swap_slates([], now=t0 + N.SEEN_KEEP_S + 2000, starts=st)
        stale_mem = N._seen_load()
        # a failed lobby read ([]) says nothing about any slate: no gone stamp, so a slate still listed afterwards
        # and dropped at its own tip is kept
        # 508's lobby start cannot be read, so nothing gates its pool read: the pool's own first tip must
        N.remember_slates([_lobby_row(507, 2, 70, first), dict(_lobby_row(508, 2, 70, first), starts="")], now=t0)
        N.remember_slates([], now=t0 + 600)
        blip = N._seen_load().get("507") or {}
        # nobody saw them go (failed reads only): before the first tip they are not in progress, after it they are
        pre = N.late_swap_slates([], now=first - 1200, starts=lambda dg: (first, last) if dg in (507, 508) else None)
        back = N.late_swap_slates([lobby[2]], now=first + 60,
                                  starts=lambda dg: (first, last) if dg in (507, 508) else None)
        # seen missing, then listed again (a lobby blip): the gone stamp is cleared
        N.remember_slates([lobby[2]], now=t0)
        N.remember_slates([_lobby_row(507, 2, 70, first), lobby[2]], now=t0 + 60)
        cleared = N._seen_load().get("507") or {}
        # the withdrawn margin, pinned from both sides: missing 5 minutes before the first tip is DraftKings closing
        # a little early (kept), 15 minutes before is a slate withdrawn (never kept)
        L._save(N.SEEN_FILE, {})
        N.remember_slates([lobby[2], _lobby_row(509, 2, 70, first), _lobby_row(510, 2, 70, first)], now=t0)
        N.remember_slates([lobby[2], _lobby_row(509, 2, 70, first)], now=first - 900)
        N.remember_slates([lobby[2]], now=first - 300)
        margin = N.late_swap_slates([lobby[2]], now=first + 60,
                                    starts=lambda dg: (first, last) if dg in (509, 510) else None)
        # an empty (failed) lobby read: at most MAX_POOL_READS pools a call, and none for a slate whose lobby start
        # is still ahead (tomorrow's)
        L._save(N.SEEN_FILE, {})
        N.remember_slates([_lobby_row(dg, 2, 70, first if dg < 523 else t0 + 86400) for dg in range(520, 525)],
                          now=t0)
        reads = []
        N.late_swap_slates([], now=first + 60, starts=lambda dg: reads.append(dg))
        n_first = len(reads)
        N.late_swap_slates([], now=first + 60, starts=lambda dg: reads.append(dg))
        L._save(N.SEEN_FILE, {})
        N.remember_slates([_lobby_row(530, 9, 70, t0 + 86400)], now=t0)
        ahead = []
        N.late_swap_slates([], now=first + 60, starts=lambda dg: ahead.append(dg))
        # last night's three classic slates, their starts never learned (the tab was not opened in progress), and
        # tonight's dropped at its tip: tonight's is listed on the FIRST call (the reads go nearest-first, and a slate
        # 12+ hours past its lobby start is never read -- oldest-first spent both reads on last night's)
        L._save(N.SEEN_FILE, {})
        night = first + 86400
        N.remember_slates([_lobby_row(dg, 2, 70, first + 60 * (dg - 540)) for dg in (540, 541, 542)]
                          + [_lobby_row(543, 2, 70, night)], now=first - 3600)
        N.remember_slates([_lobby_row(543, 2, 70, night)], now=first + 3600)
        old_reads = []

        def st2(dg):
            old_reads.append(dg)
            return (night, night + 9000) if dg == 543 else None
        tonight = N.late_swap_slates([], now=night + 1800, starts=st2)
        # the same night: two earlier slates (an afternoon Early slate, a Turbo) whose pools do not read, and the
        # night's main slate: nearest-first reads the main slate on the first call
        L._save(N.SEEN_FILE, {})
        N.remember_slates([_lobby_row(544, 2, 70, night - 6 * 3600), _lobby_row(545, 2, 70, night - 5 * 3600),
                           _lobby_row(546, 6, 70, night)], now=night - 7 * 3600)
        N.remember_slates([_lobby_row(547, 9, 70, night + 86400)], now=night + 60)
        same_reads = []

        def st3(dg):
            same_reads.append(dg)
            return (night, night + 9000) if dg == 546 else None
        same = N.late_swap_slates([_lobby_row(547, 9, 70, night + 86400)], now=night + 1800, starts=st3)
    finally:
        boardshare._DIR = saved
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    ids = lambda rows: [r["draft_group_id"] for r in rows]              # noqa: E731
    row = next((r for r in mid if r["draft_group_id"] == 501), {})
    ck("SL4 the slate picker keeps a classic slate the lobby dropped at its first tip, marked in progress with its "
       "last tip and no contests, until its LAST game starts (2026-12-05 7:45 PM MT: the 5:30 + 8:00 PM classic was "
       "gone from the picker with the 8 PM game still to swap); never a showdown (DraftKings allows it no late swap), "
       "never a slate a non-empty lobby read was missing 10+ minutes before its first tip (withdrawn: 15 minutes early "
       "is never kept, 5 minutes early is), never at or past the last tip or past the memory's keep; each draft "
       "group's starts read once off its pool, a failed read tried again on the next call, at most two pools a call "
       "and none for a slate whose lobby start is still ahead (an empty lobby read sent every remembered slate to "
       "DraftKings in one web request; Fable's review) or 12+ hours past, nearest first, so last night's slates never "
       "take tonight's reads (Fable's second review: oldest-first hid tonight's slate on the first open)",
       before == [] and n_before == 0 and gone == []
       and ids(mid) == [501] and row.get("in_progress") is True and row.get("last_start_ts") == last
       and row.get("first_start_ts") == first and row.get("n_contests") == 0 and row.get("games") == 2
       and sorted(ids(mid2)) == [501, 504] and at_last == [] and stale == []
       and "502" not in kept and calls.count(501) == 1 and calls.count(504) == 2 and 503 not in live_calls
       and "506" not in stale_mem and "501" not in stale_mem and (kept.get("505") or {}).get("gone_ts") == t0 + 600
       and blip.get("gone_ts") is None and pre == [] and sorted(ids(back)) == [507, 508]
       and "gone_ts" not in cleared and ids(margin) == [509]
       and n_first == N.MAX_POOL_READS == 2 and len(reads) == 4 and set(reads) <= {520, 521, 522} and ahead == []
       and ids(tonight) == [543] and old_reads == [543] and ids(same) == [546] and same_reads == [546, 545],
       str((ids(margin), reads, ahead, ids(tonight), old_reads, ids(same), same_reads, ids(before), ids(gone), ids(mid), ids(mid2), ids(at_last), ids(stale), sorted(kept), calls,
            blip.get("gone_ts"), ids(pre), ids(back), cleared.get("gone_ts"))))


def _route_checks(ck):
    import app as A
    import dk
    import nba_dfs as N
    import boardshare
    now = time.time()
    saved = (boardshare._DIR, dk.slates, dk.contests, N._pool_starts, A._SIM_TOKEN)
    tmp = tempfile.mkdtemp(prefix="nbaseen_route_")
    boardshare._DIR = os.path.join(tmp, "boards")
    try:
        N.remember_slates([_lobby_row(601, 2, 70, now - 3600)], now=now - 7200)   # listed this afternoon, dropped
        dk.slates = lambda sport: [dict(_lobby_row(602, 5, 70, now + 7200), sport=sport)] if sport == "nba" else []
        dk.contests = lambda sport, draft_group_id=None: []
        N._pool_starts = lambda dg: (now - 3600, now + 3600) if dg == 601 else None
        A._SIM_TOKEN = "guard-token"
        c = A.app.test_client()
        tok = {"X-Sim-Token": "guard-token"}
        late = c.get("/api/dfs/slates?sport=nba&late=1", headers=tok).get_json() or {}
        card = c.get("/api/dfs/slates?sport=nba", headers=tok).get_json() or {}
        remembered = sorted(N._seen_load())
    finally:
        boardshare._DIR, dk.slates, dk.contests, N._pool_starts, A._SIM_TOKEN = saved
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    lr = late.get("slates") or []
    ck("SL5 /api/dfs/slates?sport=nba&late=1 (the NBA tab) lists the kept in-progress slate FIRST, then the lobby's; "
       "the DFS card's call (no late) lists the lobby alone -- nothing to enter on a started slate -- and every NBA "
       "read remembers the lobby's classic slates",
       [r.get("draft_group_id") for r in lr] == [601, 602] and lr[0].get("in_progress") is True
       and [r.get("draft_group_id") for r in card.get("slates") or []] == [602]
       and remembered == ["601", "602"],
       str(([(r.get("draft_group_id"), r.get("in_progress")) for r in lr], card.get("slates"), remembered)))


def _source_checks(ck):
    live = open(os.path.join(_ROOT, "nba_dfs_live.py")).read()
    js = open(os.path.join(_ROOT, "static", "nbadfs.js")).read()
    ck("SL6 the injury watch's background pass remembers the lobby's slates while a night is in its window (a slate "
       "is kept even if the tab was never opened before the lock); the tab asks for the kept slates (late=1), labels "
       "them 'in progress · late swap until', a started classic slate's card says how late swap works, and a started "
       "player DraftKings lists OUT can be typed into a hand-built lineup (he can only be a locked slot; Fable's review)",
       'if res and res.get("window"):' in live and 'nba_dfs.remember_slates(dk.slates("nba"))' in live
       and "/api/dfs/slates?sport=nba&late=1" in js and "in progress · late swap until" in js
       and "DraftKings takes no new entries on this slate" in js
       and 'if (p.avail === "out" && !started) continue;' in js and "p.start_ts <= nowS" in js,
       "")


def run(ck):
    _builder_checks(ck)
    _watch_checks(ck)
    _view_checks(ck)
    _kept_checks(ck)
    _route_checks(ck)
    _source_checks(ck)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
