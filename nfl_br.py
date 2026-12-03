"""NFL Battle Royale draft assistance (2026-12-02; the rules and the design: research/reports/dk_battle_royale.md;
the build: research/reports/dk_battle_royale_build.md). The owner's section 15.

THE CONTEST, as DraftKings' own explainer states it (everything else is unknown): a live snake draft in a pod, 30
seconds a pick, seven rounds -- QB, RB, WR, WR, TE, FLEX (RB/WR/TE) and one bench (any of the four) -- no defense,
no kicker, players from at least two NFL teams (else the lineup is void), starters chosen after the games from the
drafted seven (best ball: the bench does not count), no swaps, every pod ranked on one tournament leaderboard. The
scoring it lists equals dk_scoring.NFL_OFF (DraftKings Classic offense) item for item; the items it does not list
(two-point conversions, return and fumble-recovery touchdowns) are assumed Classic. Pod size, payouts, the exact
slate, the full table and how opponents draft are NOT known.

NOTHING HERE TOUCHES DRAFTKINGS. Its terms bar automated interaction with the site; the owner TYPES every pick of
his pod (his and the others') into the board on the DFS tab (static/nflbr.js), as he types Pick 6 entries. This
module never imports dk / dk_relay and opens no connection of its own beyond the simulator's usual Sleeper / ESPN
reads (guard BR6).

WHAT IS SHIPPED: one compact table per NFL week (`build_table`), built OFF the web worker -- by the PC's boards pass
(`pc_build`) or, with the PC off, the server's `nfl_br` deep job in a niced child under deep_cache.HEAVY_BUILD --
and only READ by `/api/nfl/br/table`. Per player: position, team, game, kickoff, and his DraftKings-points
distribution (mean, median, p90, p95, SD) over all the source's worlds; and his points in the first N_BROWSER
JOINT worlds (the same simulated world for every player: a quarterback and his receivers, two men of one game, move
together) as base64 int16 of 50 x points. The 30-second clock cannot wait for a server round trip, so the browser
does every per-pick calculation itself.

THE SOURCE, never a new projection:
  1. "engine": the tournament engine's own worlds (nfl_dfs_engine through nfl_dfs_sim.player_pool, model
     "engine"; integer events, so 50 x points is exact) -- read from the PC's worlds cache (pool_cache) when an
     entry covers the whole week, else simulated on the PC by the same call (which files them in that cache).
  2. "legacy", the WEAKER source, said on the table and every surface: the week board's simulator (player_pool,
     model "legacy") -- joint worlds too, but its player spreads were measured too NARROW (real variance 3.4-4.4x
     its own on receptions and yards, research/reports/nfl_discrete_alloc.md), so its upper tails understate. Used
     where numpy and the deep tables are absent (the server). The week board's per-STAT histograms (nfl_sim_dists)
     were not used: they are marginals of single stats and cannot give a roster's DraftKings points.
"""
import base64
import math
import os
import sys
import time

import errlog

SLOTS = ("QB", "RB", "WR", "WR", "TE", "FLEX")
FLEX_OK = ("RB", "WR", "TE")
POSITIONS = ("QB", "RB", "WR", "TE")
ROUNDS = 7                       # six starters and one bench
SCALE = 50                       # NFL_OFF on integer events: every score is a multiple of 0.02, so 50 x points is exact
N_BROWSER = 2000                 # joint worlds shipped to the browser (the design's figure; ~5.3 KB a player)
PER_TEAM = {"QB": 2, "RB": 4, "WR": 6, "TE": 3}    # the table's depth a team, by mean (a two-game pod drafts deep)
MIN_MEAN = 0.5                   # below this a man is not draftable in any sense
N_ENGINE = 4000                  # worlds when the PC simulates the week itself (the summaries read all of them)
N_LEGACY = 2000
ENGINE_WORKERS = 2
TABLE_PREFIX = "nflbr_"
TABLE_VERSION = 1
TABLE_MAX_AGE_S = 6 * 3600       # rebuilt at most every 6 h (the projections it reads move on that scale)
ENGINE_KEEP_S = 36 * 3600        # the server never replaces an engine table younger than this with a legacy one
# A PC table that fell back to the legacy source after its ENGINE attempt failed (NFLBR-engine) is not retried
# before this: "due" on every boards pass would start a child for the whole-week engine simulation (107 s on two
# workers, measured) every five minutes all day while the cause stood (the review of 7412e0b, 2026-12-03).
ENGINE_RETRY_S = 3600


def table_name(season, week):
    return f"{TABLE_PREFIX}{season}_w{int(week):02d}"


# ---- the contest's roster rules ------------------------------------------------------------------------------
def best_six(players):
    """The best-ball score of a roster: [(pos, points)] -> what its six starting slots hold. The QB slot takes the
    best QB, RB the best RB, WR the best two WRs, TE the best TE, FLEX the best RB / WR / TE left; a slot with no
    eligible man is empty (0); the rest is bench. Every eligible man fills a slot first (a negative score included,
    as DraftKings fills its starting spots), then the highest sum -- exact by an exchange argument (each position's
    own slots take its best men; FLEX the best of what is left), held against a brute force over every assignment
    (guard BR1)."""
    by = {"QB": [], "RB": [], "WR": [], "TE": []}
    for pos, pts in players:
        if pos in by:
            by[pos].append(pts)
    for v in by.values():
        v.sort(reverse=True)
    tot = 0
    left = []
    for pos, k in (("QB", 1), ("RB", 1), ("WR", 2), ("TE", 1)):
        tot += sum(by[pos][:k])
        if pos != "QB":
            left += by[pos][k:]
    if left:
        tot += max(left)
    return tot


def roster_fits(positions):
    """Can these drafted positions (at most seven) sit in QB, RB, WR, WR, TE, FLEX (RB/WR/TE) and one bench (any)?"""
    spots = [("QB",), ("RB",), ("WR",), ("WR",), ("TE",), FLEX_OK, POSITIONS]
    if len(positions) > len(spots) or any(p not in POSITIONS for p in positions):
        return False
    used = [False] * len(spots)

    def place(i):
        if i == len(positions):
            return True
        for j, s in enumerate(spots):
            if not used[j] and positions[i] in s:
                used[j] = True
                if place(i + 1):
                    return True
                used[j] = False
        return False
    return place(0)


def lineup_valid(teams):
    """DraftKings' Battle Royale rule: players from at least two NFL teams, or the lineup is void."""
    return len({t for t in teams if t}) >= 2


# ---- the table ---------------------------------------------------------------------------------------------------
def _quantile(srt, q):
    """Linear-interpolated quantile of a sorted list (numpy's default definition)."""
    n = len(srt)
    h = (n - 1) * q
    lo = int(math.floor(h))
    hi = min(n - 1, lo + 1)
    return srt[lo] + (h - lo) * (srt[hi] - srt[lo])


def _summary(arr):
    """(mean, median, p90, p95, sd) -- numpy when the row is an array (a cached engine pool holds 100,000+ worlds a
    man: never a Python list of all of them), else plain Python."""
    try:
        import numpy as np
        if isinstance(arr, np.ndarray):
            a = np.asarray(arr, dtype=np.float64)
            q = np.quantile(a, [0.5, 0.9, 0.95])
            return (float(a.mean()), float(q[0]), float(q[1]), float(q[2]),
                    float(a.std(ddof=1)) if a.size > 1 else 0.0)
    except ImportError:
        pass
    w = [float(x) for x in arr]
    n = len(w)
    srt = sorted(w)
    mean = sum(w) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in w) / (n - 1)) if n > 1 else 0.0
    return mean, _quantile(srt, 0.5), _quantile(srt, 0.9), _quantile(srt, 0.95), sd


def pack(points):
    """base64 of little-endian int16 of round(SCALE x points) (exact for engine worlds; legacy rounds to 0.02)."""
    import array
    a = array.array("h", (max(-32768, min(32767, int(round(float(x) * SCALE)))) for x in points))
    if sys.byteorder != "little":
        a.byteswap()
    return base64.b64encode(a.tobytes()).decode("ascii")


def unpack(b64):
    """The inverse of pack, in SCALE units (the guards; the browser has its own decoder)."""
    import array
    a = array.array("h")
    a.frombytes(base64.b64decode(b64))
    if sys.byteorder != "little":
        a.byteswap()
    return list(a)


def _engine_cached(season, week):
    """(pool, n, call) from the PC's worlds cache: the newest ENGINE entry for this week that covers the whole week
    (a showdown's or a main slate's entry holds only some games). None off the PC or on a miss."""
    try:
        import json
        import pool_cache
        if not pool_cache.enabled():
            return None
        for path, _mt, _b in pool_cache.entries():
            try:
                with open(os.path.join(path, "manifest.json")) as fh:
                    call = (json.load(fh).get("call") or {})
            except (OSError, ValueError):
                continue
            if call.get("model") != "engine" or str(call.get("season")) != str(season) \
                    or int(call.get("week") or -1) != int(week) or call.get("preseason") or call.get("teams"):
                continue
            got = pool_cache.load(os.path.basename(path), compact=True)
            if got is not None:
                return got[0], int(call.get("n") or 0), call
        return None
    except Exception as e:
        errlog.note("NFLBR-cache", e)
        return None


def _source_pool(season, week, allow_simulate, workers, source):
    """(pool, n_worlds, source, note) -- module docstring, THE SOURCE."""
    import nfl_dfs_sim as S
    if source in (None, "engine"):
        got = _engine_cached(season, week)
        if got is not None:
            return got[0], got[1], "engine", (f"the tournament engine's own worlds for week {week}: an entry of the "
                                              f"PC's worlds cache ({got[1]:,} worlds, the whole week)")
        if allow_simulate:
            try:
                __import__("numpy")          # the engine model needs it (the PC); absent on the server
                # files a whole-week entry in the PC's worlds cache (24 entries / 12 GB, oldest pruned first):
                # at most one every TABLE_MAX_AGE_S, so up to four a day count against the 24
                pool = S.player_pool(week, n=N_ENGINE, season=season, model="engine", compact=True,
                                     workers=workers or ENGINE_WORKERS)
                if pool:
                    return pool, N_ENGINE, "engine", (f"the tournament engine (nfl_dfs_engine through "
                                                      f"nfl_dfs_sim.player_pool), {N_ENGINE:,} worlds of the week")
            except ImportError:
                pass
            except Exception as e:
                errlog.note("NFLBR-engine", e)
    if source in (None, "legacy"):
        pool = S.player_pool(week, n=N_LEGACY, season=season, model="legacy")
        if pool:
            return pool, N_LEGACY, "legacy", (
                "WEAKER SOURCE: the week board's simulator (joint worlds, but its player spreads were measured too "
                "narrow -- real variance 3.4-4.4x its own on receptions and yards -- so the upper tails, which a "
                "best-ball tournament pays on, understate)")
    return None, 0, None, None


def build_table(season=None, week=None, allow_simulate=True, workers=None, n_browser=N_BROWSER, source=None):
    """The week's table (module docstring). `source` forces "engine" or "legacy" (the guards); by default the
    engine's cached worlds, else the engine simulated here when numpy and the deep tables are present, else the
    legacy simulator. The PC or a niced child only: it simulates or memory-maps a whole week."""
    import nfl_dfs_sim as S
    t0 = time.time()
    season, week = current(season, week)
    pool, n_all, src, note = _source_pool(season, week, allow_simulate, workers, source)
    if not pool:
        return {"version": TABLE_VERSION, "season": season, "week": week, "status": "none", "built_ts": time.time(),
                "why": f"no simulated pool for week {week}"}
    games = {}
    try:
        for g in (S.weekly_games(season, week) or {}).values():
            for t in g.get("teams") or []:
                games[t] = (g.get("label"), g.get("kickoff"))
    except Exception as e:
        errlog.note("NFLBR-games", e)
    rows = []
    for name, p in pool.items():
        if p.get("pos") not in POSITIONS:            # no defense, no kicker: not roster spots in this contest
            continue
        arr = p.get("arr")
        try:
            if arr is None or not len(arr):
                continue
        except TypeError:
            continue
        mean, med, p90, p95, sd = _summary(arr)
        if mean < MIN_MEAN:
            continue
        label, kick = games.get(p.get("team"), (None, None))
        rows.append({"name": name, "pos": p["pos"], "team": p.get("team"), "opp": p.get("opp"), "game": label,
                     "kickoff": kick, "mean": round(mean, 2), "median": round(med, 2), "p90": round(p90, 2),
                     "p95": round(p95, 2), "sd": round(sd, 2), "_arr": arr})
    keep = []
    by_team = {}
    for r in sorted(rows, key=lambda r: (-r["mean"], r["name"])):
        k = (r["team"], r["pos"])
        if by_team.get(k, 0) < PER_TEAM[r["pos"]]:
            by_team[k] = by_team.get(k, 0) + 1
            keep.append(r)
    nb = min([n_browser] + [len(r["_arr"]) for r in keep]) if keep else 0
    n_all = min(len(r["_arr"]) for r in keep) if keep else n_all     # what the summaries actually read
    for r in keep:
        r["w"] = pack(r.pop("_arr")[:nb])
    import dk_scoring
    return {"version": TABLE_VERSION, "season": season, "week": week, "status": "ok", "built_ts": time.time(),
            "secs": round(time.time() - t0, 1), "source": src, "source_note": note, "n_worlds_summary": n_all,
            "engine_tried": bool(allow_simulate and source in (None, "engine") and src != "engine"),
            "n_worlds": nb, "scale": SCALE, "players": keep,
            "worlds_layout": "each player's `w`: base64 of little-endian int16, value = DraftKings points x scale, "
                             "world i the same simulated world for every player",
            "roster": {"slots": list(SLOTS), "bench": 1, "rounds": ROUNDS, "flex": list(FLEX_OK), "min_teams": 2,
                       "no_dst_k": True},
            "scoring": dict(dk_scoring.NFL_OFF),
            "scoring_note": ("DraftKings' explainer lists pass TD 4, a point per 25 pass yards, rush/rec TD 6, a point "
                             "per 10 rush/rec yards, a point a reception, -1 per interception or lost fumble, +3 at "
                             "300 pass / 100 rush / 100 rec yards -- dk_scoring.NFL_OFF item for item; two-point "
                             "conversions and return / fumble-recovery touchdowns are assumed Classic (not listed)"),
            "unknown": ["pod size (typed by the owner)", "payouts", "the exact slate (tick its games)",
                        "the full scoring table", "how opponents draft (no ADP)"]}


# ---- where it is built --------------------------------------------------------------------------------------------
def current(season=None, week=None):
    """(season, week) the table is for: the NFL tab's week (nfl_game_sim.current_week) unless named."""
    import nfl_dfs_sim as S
    import nfl_game_sim as G
    return str(season or S._season()), int(week or G.current_week())


def due(season=None, week=None, want_engine=False, keep_engine_s=0):
    """(season, week) when the week's table should be (re)built, else None: missing, or (want_engine, the PC)
    built from the weaker source, or older than TABLE_MAX_AGE_S -- except that an ENGINE table younger than
    keep_engine_s is kept (the server: the PC holds its rebuild through every slate build window, all of a game
    day, and a legacy table is no replacement for an engine one hours old)."""
    import boardshare
    season, week = current(season, week)
    have, age = boardshare.get(table_name(season, week), None)
    if not isinstance(have, dict) or have.get("status") != "ok" or age is None:
        return season, week
    if want_engine and have.get("source") != "engine":
        if have.get("engine_tried") and age <= ENGINE_RETRY_S:
            return None                 # the engine failed here within the hour: the legacy table stands till then
        return season, week
    if age <= TABLE_MAX_AGE_S or (have.get("source") == "engine" and age <= keep_engine_s):
        return None
    return season, week


def server_due():
    """The server's test (app.py's nfl_br job and run_job): an engine table is kept ENGINE_KEEP_S."""
    return due(keep_engine_s=ENGINE_KEEP_S)


def publish(season=None, week=None, **kw):
    import boardshare
    t = build_table(season, week, **kw)
    if t.get("status") == "ok":
        boardshare.put(table_name(t["season"], t["week"]), t)
    out = {k: t.get(k) for k in ("season", "week", "status", "source", "secs", "n_worlds", "why")}
    out["players"] = len(t.get("players") or [])
    return out


def _publish_blob(raw):
    import pickle
    job = pickle.loads(raw)
    return pickle.dumps(publish(job.get("season"), job.get("week"), allow_simulate=job.get("allow_simulate", True)),
                        protocol=pickle.HIGHEST_PROTOCOL)


def publish_isolated(season=None, week=None, allow_simulate=True, timeout=1800):
    """publish() in a niced child (the server's placement, the caller holding deep_cache.HEAVY_BUILD; the PC's
    too). A failed child returns {"status": "none", "why": ...} (ledgered NFLBR-child with its stderr's tail)."""
    import pickle
    import subprocess
    try:
        out = subprocess.run(
            [sys.executable, "-c", "import os\ntry:\n    os.nice(10)\nexcept (AttributeError, OSError):\n    pass\n"
             "import sys, nfl_br; sys.stdout.buffer.write(nfl_br._publish_blob(sys.stdin.buffer.read()))"],
            input=pickle.dumps({"season": season, "week": week, "allow_simulate": allow_simulate}),
            cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout)
        if out.returncode == 0 and out.stdout:
            return pickle.loads(out.stdout)
        errlog.note("NFLBR-child", msg=f"child rc={out.returncode}",
                    detail=(out.stderr or b"")[-400:].decode("utf-8", "replace"))
    except Exception as e:
        errlog.note("NFLBR-child", e)
    return {"status": "none", "why": "the table's child failed (ledgered NFLBR-child)"}


def pc_build():
    """The PC's boards pass: the current week's table when missing, past TABLE_MAX_AGE_S or built from the weaker
    source, off the engine's worlds (the cache, else simulated here). A payload or {"skipped": why} -- never None."""
    try:
        import pro_sim
        if not pro_sim.in_season("nfl"):
            return {"skipped": "out of season"}
    except Exception as e:
        errlog.note("NFLBR-season", e)
    d = due(want_engine=True)
    if not d:
        return {"skipped": "the week's table is current"}
    return publish_isolated(*d)


def run_job():
    """The server's fallback (app.py's `nfl_br` deep job, PC-first; the caller holds HEAVY_BUILD): the legacy
    simulator only (no numpy here), marked as the weaker source."""
    d = server_due()
    if not d:
        return {"fresh": True, "built": time.time()}
    return dict(publish_isolated(*d, allow_simulate=False), built=time.time())


def read_table(season=None, week=None):
    """The web route's read (never builds): the stored table or {"status": "none", "why": ...}."""
    import boardshare
    season, week = current(season, week)
    t, age = boardshare.get(table_name(season, week), None)
    if not isinstance(t, dict) or t.get("status") != "ok":
        return {"status": "none", "season": season, "week": week,
                "why": (f"no Battle Royale table for week {week} yet: the PC's boards pass builds it (the server's "
                        f"nfl_br job when the PC is off), every {TABLE_MAX_AGE_S // 3600} h")}
    return dict(t, age_s=round(age or 0))
