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


def run(ck):
    _builder_checks(ck)
    _watch_checks(ck)
    _view_checks(ck)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
