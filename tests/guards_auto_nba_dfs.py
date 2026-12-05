"""Guards for the NBA DFS core (2026-12-02; nba_dfs.py, dk._LINEUP_TYPES["nba"], the /api/nba/dfs routes,
static/nbadfs.js). Section ND.

What each group proves:
  * RULES: DraftKings' NBA game types (70 Classic, 81 Showdown Captain Mode; nothing else is offered) and the
    rules as read off DraftKings' own gametype rules endpoint -- the slot order, the cap, two teams, two games on
    classic, the 1.5x captain, late swap on classic only.
  * FILE: DraftKings' real 2026-12-02 salary files parse (318 classic players over nine games, 34 showdown
    players each with a CPT row at 1.5x); a pool built from DraftKings' draftables feed IS DraftKings' own file,
    row for row; malformed files are refused with the reason; Eastern Game Info reads as Eastern; an unknown
    status is questionable, never healthy.
  * EXACT: the optimizer equals a brute force over EVERY 8-subset (an independent slot matching) on random
    multi-position pools, with and without the owner's rules; showdown equals a brute force over every captain
    and five; the value objective (Dinkelbach) equals the brute-force best ratio; on DraftKings' real slate the
    search with dominance, without it, and an independent exhaustive search (no dominance, a value-only bound,
    another order) agree; a search the time limit stops never says proven.
  * PORTFOLIO and SETTINGS: uniqueness, exposure caps and floors, locks, excludes, team and game exposure, the
    salary window, the questionable and uncertain-rotation caps hold in every lineup; a Questionable player is
    never in a lineup without the setting; the second lineup is the exact best given the first.
  * POOL: a projection for a player outside the file is ignored and counted; nobody unprojected is built;
    DraftKings' AvgPointsPerGame changes nothing a build picks.
  * EXPORT: the upload file is DraftKings' slot header and the file's own ids, every lineup re-checked against
    the original text; an illegal edit (wrong slot, a player twice, over the cap, an unknown id, a UTIL id at
    CPT, one team) is refused; ids round-trip to the same players.
  * LATE SWAP: a player whose game has started never moves; nothing from a started game is added; the swap is
    the exact best (brute force); later starters take UTIL, then G/F; showdown is refused.
  * AVAILABILITY (nba_availability, merged from the projection audit): filter_pool before every search and
    check_lineup before every export -- OUT never (no override, DraftKings' OUT included); doubtful, questionable,
    unknown, stale and unread players only when the owner confirms each by id; probable and active in; the gate's
    decisions are nba_availability's own; late swap gates who comes in and never re-gates a started player; no
    projection means no timed read, so every player waits for a confirmation; no group switch exists.
  * ROUTES and SCREEN: the routes with projections unavailable (they say so and build nothing) and with a
    stand-in model; the screen escapes every name, has no inline handlers, labels the historical average and the
    unmodelled ownership, and reads times in Mountain time.
  * THE SERVER'S LIMITS (the 2026-12-02 review of 99003c0): dominance's game and team conditions each have a pool
    that fails without them (a mutated copy of _dominated is run and must go wrong); no request makes a search run
    past SOLVE_TIME_S on the server (a late swap asking 60 s gets 4; the PC keeps the owner's); one search a
    process, a second told "busy" (429) at once; on the server a projection is only READ (a build() that cannot
    promise read-only is refused, never called) and its worlds are kept to WORLDS_SERVER_MAX a player as float32
    COPIES, measured; every route is behind the dfs tier.
  * THE REAL PROJECTION (nba_dfs_proj, merged): load_projections runs against the module's REAL build() -- its
    read-only web path on a fixture store built by its own precompute over the projection audit's synthetic
    league -- and the core reads that shape: ids, worlds with None rows, the canonical status records and the
    gate, the flags, the validation verdict and its caveats on the card, the server's worlds cap, a built lineup.

Hermetic: no network (DraftKings' files are committed fixtures, research/data/fixtures/nba_dfs, their sources in
its manifest.json); nba_dfs_proj is stubbed everywhere but THE REAL PROJECTION, which builds its store in a temporary
boardshare directory from the synthetic league of tests/guards_auto_nba_projection.py. Every check that depends on the clock (a status read's age, a game's
start) passes its own `now`, or uses a slate dated 2099, so no result changes with the day the guard runs.

    python3 tests/guards_auto_nba_dfs.py       # exits 1 on any failed check
"""
import itertools
import json
import os
import random
import re
import sys
import time
import types

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
_FIX = os.path.join(_ROOT, "research", "data", "fixtures", "nba_dfs")

_CLASSES = [("PG",), ("SG",), ("SF",), ("PF",), ("C",), ("PG", "SG"), ("SG", "SF"), ("SF", "PF"), ("PF", "C"),
            ("PG", "SF")]


def _guarded(ck, label, fn, *a):
    try:
        fn(*a)
    except Exception as e:
        import traceback
        ck("ND " + label + " (the checks raised)", False, f"{type(e).__name__}: {e} " + traceback.format_exc()[-900:])


def _read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


# ---- independent references ------------------------------------------------------------------------------------
def _slots_of(N, pos):
    return frozenset(s for p in pos for s in N._POS_SLOTS[p])


def _slot_dfs(sets, slots):
    """Slot-driven backtracking (the solver's matcher is player-driven augmenting paths): fill each slot in order
    with an unused player eligible for it."""
    if len(sets) != len(slots):
        return False
    used = [False] * len(sets)

    def rec(i):
        if i == len(slots):
            return True
        for j, s in enumerate(sets):
            if not used[j] and slots[i] in s:
                used[j] = True
                if rec(i + 1):
                    return True
                used[j] = False
        return False
    return rec(0)


def _bf(rows, slots, cap, min_games=0, min_teams=2, salary_min=0, team_max=None, game_max=None, q_max=None,
        unc_max=None, forced=(), prev=(), max_overlap=None, fixed=(), team_caps=None, game_caps=None):
    """The best legal lineup by brute force over every k-subset of `rows` (k = open slots): (value, rows) or None."""
    best = None
    k = len(slots)
    forced = set(forced)
    fpids = {r.pid for r in fixed}
    for combo in itertools.combinations(rows, k):
        pids = [r.pid for r in combo]
        if len(set(pids)) < k or fpids & set(pids) or not forced <= set(pids):
            continue
        allr = list(fixed) + list(combo)
        sal = sum(r.sal for r in allr)
        if sal > cap or sal < salary_min:
            continue
        teams, games = {}, {}
        for r in allr:
            teams[r.team] = teams.get(r.team, 0) + 1
            games[r.game] = games.get(r.game, 0) + 1
        if len(teams) < min_teams or (min_games and len(games) < min_games):
            continue
        if team_max is not None and max(teams.values()) > team_max:
            continue
        if game_max is not None and max(games.values()) > game_max:
            continue
        if team_caps and any(teams.get(t, 0) > c for t, c in team_caps.items()):
            continue
        if game_caps and any(games.get(g, 0) > c for g, c in game_caps.items()):
            continue
        if q_max is not None and sum(r.q for r in allr) > q_max:
            continue
        if unc_max is not None and sum(r.unc for r in allr) > unc_max:
            continue
        pset = {r.pid for r in allr}
        if max_overlap is not None and any(len(pset & set(m)) > max_overlap for m in prev):
            continue
        if not _slot_dfs([r.slots for r in combo], list(slots)):
            continue
        v = sum(r.val for r in combo)
        if best is None or v > best[0] + 1e-12:
            best = (v, combo)
    return best


def _rand_classic(N, rng, n, n_games, sal_hi=115, flags=False):
    rows = []
    for i in range(n):
        g = i % n_games if i < 2 * n_games else rng.randrange(n_games)
        team = f"T{g}{rng.randrange(2)}"
        # one of each base position first, so most pools can fill the eight slots; the rest any class
        pos = _CLASSES[i] if i < 5 else rng.choice(_CLASSES)
        sal = 100 * rng.randrange(30, sal_hi)
        val = round(sal / 1000.0 * 5 * rng.uniform(0.6, 1.4) + rng.uniform(-3, 3), 3)
        rows.append(N._Row(i, i, _slots_of(N, pos), sal, val, team, f"G{g}", flags and rng.random() < 0.25,
                           flags and rng.random() < 0.25, 0, "classic", i))
    return rows


# ---- RULES -----------------------------------------------------------------------------------------------------
def _rules_checks(ck, N):
    import dk
    ck("ND R1: DraftKings' NBA formats are an allowlist of the two salary-cap lineups of whole games -- Classic (70) "
       "and Showdown Captain Mode (81), read off the lobby's own GameTypes list -- and Classic is NBA's main type",
       dk._LINEUP_TYPES.get("nba") == {70, 81} and dk._CLASSIC_TYPES.get("nba") == {70}
       and N.GAME_TYPES == {"classic": 70, "showdown": 81}, str(dk._LINEUP_TYPES))
    # the live NBA lobby of 2026-12-02 (draft groups and type ids exactly as read; contest names abridged)
    lobby = {"DraftGroups": [
        {"DraftGroupId": 157582, "Sport": "NBA", "ContestTypeId": 70, "ContestStartTimeSuffix": None, "GameCount": 9,
         "StartDateEst": "2026-12-02T19:00:00.0000000"},
        {"DraftGroupId": 157730, "Sport": "NBA", "ContestTypeId": 188, "ContestStartTimeSuffix": None, "GameCount": 9,
         "StartDateEst": "2026-12-02T19:00:00.0000000"},
        {"DraftGroupId": 157731, "Sport": "NBA", "ContestTypeId": 73, "ContestStartTimeSuffix": " (NBA Tiers)",
         "GameCount": 9, "StartDateEst": "2026-12-02T19:00:00.0000000"},
        {"DraftGroupId": 157732, "Sport": "NBA", "ContestTypeId": 343, "ContestStartTimeSuffix": " (Points)",
         "GameCount": 9, "StartDateEst": "2026-12-02T19:00:00.0000000"},
        {"DraftGroupId": 157733, "Sport": "NBA", "ContestTypeId": 81, "ContestStartTimeSuffix": " (DEN @ PHI)",
         "GameCount": 1, "StartDateEst": "2026-12-02T19:00:00.0000000"},
        {"DraftGroupId": 157735, "Sport": "NBA", "ContestTypeId": 70, "ContestStartTimeSuffix": " (Turbo)",
         "GameCount": 6, "StartDateEst": "2026-12-02T20:00:00.0000000"},
        {"DraftGroupId": 157736, "Sport": "NBA", "ContestTypeId": 70, "ContestStartTimeSuffix": " (Night)",
         "GameCount": 2, "StartDateEst": "2026-12-02T21:00:00.0000000"},
        {"DraftGroupId": 157737, "Sport": "NBA", "ContestTypeId": 188, "ContestStartTimeSuffix": " (Night)",
         "GameCount": 2, "StartDateEst": "2026-12-02T21:00:00.0000000"},
        {"DraftGroupId": 157739, "Sport": "NBA", "ContestTypeId": 193, "ContestStartTimeSuffix": " (MIN @ LAC)",
         "GameCount": 1, "StartDateEst": "2026-12-02T22:30:00.0000000"},
        {"DraftGroupId": 157740, "Sport": "NBA", "ContestTypeId": 112, "ContestStartTimeSuffix": " (2H MIN @ LAC)",
         "GameCount": 1, "StartDateEst": "2026-12-02T23:30:00.0000000"}],
        "Contests": [{"n": "NBA $300K Zone Special [$100K to 1st]", "dg": 157582},
                     {"n": "NBA Snake $1 12-Player", "dg": 157730},
                     {"n": "NBA Showdown $1 3-Player (DEN @ PHI)", "dg": 157733},
                     {"n": "NBA $1 3-Player (Turbo)", "dg": 157735}, {"n": "NBA $1 3-Player (Night)", "dg": 157736}]}
    rc, gt = dk.racing._cached, dk._get
    try:
        dk.racing._cached = lambda key, ttl, build: build()
        dk._get = lambda url, timeout=25, meta=None: lobby
        got = [s["draft_group_id"] for s in dk.slates("nba")]
    finally:
        dk.racing._cached, dk._get = rc, gt
    ck("ND R2: on that lobby the NBA slate list keeps the main, Turbo and Night classics and the showdown -- never "
       "the UNTAGGED Snake beside the main slate, Tiers, Single Stat, Snake Showdown or the second-half In-Game",
       sorted(got) == [157582, 157733, 157735, 157736], str(got))
    ck("ND R3: the rules as DraftKings' gametype rules state them: Classic slots PG SG SF PF C G F UTIL in that order "
       "(lineupTemplate 1-8), Showdown CPT + five UTIL, $50,000, two teams, two games on classic, the captain 1.5x, "
       "late swap on classic only, and the draftables' roster slot ids",
       N.CLASSIC_SLOTS == ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
       and N.SHOWDOWN_SLOTS == ("CPT", "UTIL", "UTIL", "UTIL", "UTIL", "UTIL") and N.CAP == 50000
       and N.MIN_TEAMS == 2 and N.CLASSIC_MIN_GAMES == 2 and N.CPT_MULT == 1.5
       and N.LATE_SWAP == {"classic": True, "showdown": False} and N.MAX_UPLOAD_ROWS == 500
       and N.SLOT_IDS == {458: "PG", 459: "SG", 460: "SF", 461: "PF", 462: "C", 464: "G", 463: "F", 465: "UTIL",
                          476: "CPT", 475: "UTIL"}
       and N._POS_SLOTS["C"] == ("C", "UTIL"))


# ---- FILE ------------------------------------------------------------------------------------------------------
def _file_checks(ck, N):
    import csv
    import io
    cl_text = _read(_FIX, "DKSalaries_157582.csv")
    sd_text = _read(_FIX, "DKSalaries_157733.csv")
    cl = N.parse_csv(cl_text)
    sd = N.parse_csv(sd_text)
    rows = list(csv.DictReader(io.StringIO(cl_text.lstrip("\ufeff"))))
    st_out = sum(1 for r in rows if r["Status"] == "OUT")
    st_q = sum(1 for r in rows if r["Status"] == "Q")
    ok_slots = all(p["slots"] == frozenset(r["Roster Position"].split("/")) for p, r in zip(cl["players"], rows))
    ck("ND F1: DraftKings' nine-game classic file parses -- 318 players over nine games, each player's slots EXACTLY "
       "his Roster Position, his upload id the file's ID, OUT and Q read from the Status column, no player's Roster "
       "Position disagreeing with his position, the first tip 7:00 PM ET (00:00 UTC)",
       cl["mode"] == "classic" and len(cl["players"]) == 318 and len(cl["games"]) == 9 and ok_slots
       and all(p["id"] == r["ID"] for p, r in zip(cl["players"], rows))
       and sum(p["avail"] == "out" for p in cl["players"]) == st_out > 0
       and sum(p["avail"] == "questionable" for p in cl["players"]) == st_q > 0
       and not cl["notes"] and cl["first_start_ts"] == 1796256000,
       str((cl["mode"], len(cl["players"]), len(cl["games"]), cl["notes"][:2], cl["first_start_ts"])))
    ck("ND F2: DraftKings' showdown file parses -- 34 players, each a UTIL row and a CPT row with their own ids, the "
       "CPT salary exactly 1.5x the UTIL salary on every player (DraftKings' rule, read from the file), one game",
       sd["mode"] == "showdown" and len(sd["players"]) == 34 and len(sd["games"]) == 1
       and all(p["cpt_id"] and p["cpt_id"] != p["id"] and p["cpt_salary"] == p["salary"] * 3 // 2
               for p in sd["players"]) and not sd["notes"], str(sd["notes"][:2]))

    def body(text):
        return [tuple(r) for r in csv.reader(io.StringIO(text.lstrip("\ufeff")))]
    feed_sd = json.loads(_read(_FIX, "draftables_157733.json"))
    feed_cl = json.loads(_read(_FIX, "draftables_157582_2games.json"))
    mine_sd = body(N.csv_from_draftables(feed_sd))
    mine_cl = body(N.csv_from_draftables(feed_cl))
    real_cl = body(cl_text)
    keep = [r for r in real_cl[1:] if r[6].split(" ")[0] in ("DEN@PHI", "CHA@BOS")]
    ck("ND F3: a pool built from DraftKings' draftables feed IS DraftKings' own salary file, row for row and in order "
       "-- the upload ids (a classic player's first feed row, a showdown player's CPT and UTIL rows), the Roster "
       "Position in roster-slot-id order (PG/SF/F/G/UTIL), Eastern Game Info, FPPG (0 where the feed shows '-'), "
       "the status",
       mine_sd == body(sd_text) and mine_cl[0] == real_cl[0] and mine_cl[1:] == keep and len(keep) > 50,
       str((len(mine_sd), len(mine_cl), len(keep))))

    head = "Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame,Status\n"

    def row(i, name, pos, rp, sal, game, team, st=""):
        return f"{pos},{name} ({i}),{name},{i},{rp},{sal},{game},{team},20,{st}\n"
    g1, g2 = "AAA@BBB 12/02/2026 07:00PM ET", "CCC@DDD 12/02/2026 08:30PM ET"
    good = head + row(11, "A One", "PG", "PG/G/UTIL", 5000, g1, "AAA") + row(12, "B Two", "C", "C/UTIL", 6000, g2, "DDD")
    bads = {
        "duplicate id": head + row(11, "A One", "PG", "PG/G/UTIL", 5000, g1, "AAA") + row(11, "B", "C", "C/UTIL", 6000, g2, "DDD"),
        "team not in game": head + row(11, "A One", "PG", "PG/G/UTIL", 5000, g1, "ZZZ") + row(12, "B", "C", "C/UTIL", 6000, g2, "DDD"),
        "name+id": head + "PG,A One (99),A One,11,PG/G/UTIL,5000," + g1 + ",AAA,20,\n" + row(12, "B", "C", "C/UTIL", 6000, g2, "DDD"),
        "salary": head + row(11, "A One", "PG", "PG/G/UTIL", "5000.5", g1, "AAA") + row(12, "B", "C", "C/UTIL", 6000, g2, "DDD"),
        "one game": head + row(11, "A One", "PG", "PG/G/UTIL", 5000, g1, "AAA") + row(12, "B", "C", "C/UTIL", 6000, g1, "BBB"),
        "mixed": head + row(11, "A One", "PG", "CPT", 5000, g1, "AAA") + row(12, "B", "C", "C/UTIL", 6000, g1, "BBB"),
        "no cpt row": head + row(11, "A One", "PG", "UTIL", 5000, g1, "AAA") + row(12, "B", "C", "UTIL", 6000, g1, "BBB"),
        "no id column": "Name,Salary,Game Info,TeamAbbrev,Roster Position\nA,5000," + g1 + ",AAA,PG\n",
        "bad slot": head + row(11, "A One", "PG", "PG/WR/UTIL", 5000, g1, "AAA") + row(12, "B", "C", "C/UTIL", 6000, g2, "DDD"),
    }
    refused = {}
    for k, t in bads.items():
        try:
            N.parse_csv(t)
            refused[k] = "accepted"
        except N.SlateError as e:
            refused[k] = str(e)[:50]
    s = N.parse_csv(good)
    ck("ND F4: a file that would make an export untrustworthy is refused with the reason -- a repeated id, a team "
       "outside its game, a Name + ID naming another id, a fractional salary, a classic file of one game, a file "
       "mixing formats, a showdown player without his CPT row, no ID column, a slot NBA does not have",
       all(v != "accepted" for v in refused.values()) and s["mode"] == "classic", json.dumps(refused)[:400])
    oct_ = N.parse_csv(head + row(11, "A", "PG", "PG/G/UTIL", 5000, "AAA@BBB 10/21/2026 07:00PM ET", "AAA")
                       + row(12, "B", "C", "C/UTIL", 6000, "CCC@DDD 10/21/2026 10:30PM ET", "DDD"))
    ck("ND F5: Game Info is EASTERN, standard or daylight time (DraftKings writes 'ET': 7:00 PM on 12/02 is 00:00 UTC "
       "the next day, on 10/21 it is 23:00 UTC), and a game with no readable time keeps its players with a note",
       s["games"]["AAA@BBB"]["start_ts"] == 1796256000 and s["games"]["CCC@DDD"]["start_ts"] == 1796256000 + 5400
       and oct_["games"]["AAA@BBB"]["start_ts"] == 1792623600
       and N.parse_csv(head + row(11, "A", "PG", "PG/G/UTIL", 5000, "AAA@BBB Postponed", "AAA")
                       + row(12, "B", "C", "C/UTIL", 6000, g2, "DDD"))["games"]["AAA@BBB"]["start_ts"] is None)
    ck("ND F6: statuses -- blank/None healthy, OUT/O/PPD out, Q and GTD and any word not known questionable (an "
       "unknown status never reads as healthy)",
       [N._status_class(x) for x in ("", "None", "OUT", "O", "PPD", "Q", "GTD", "D", "WHATEVER")]
       == ["ok", "ok", "out", "out", "out", "questionable", "questionable", "questionable", "questionable"])


# ---- EXACT -----------------------------------------------------------------------------------------------------
def _exact_checks(ck, N):
    rng = random.Random(20261202)
    mism, n_feasible, n_cases = [], 0, 0
    for case in range(140):
        n = rng.randrange(11, 15)
        rows = _rand_classic(N, rng, n, rng.randrange(2, 5), sal_hi=95)
        cap = rng.choice([50000, 44000, 40000])
        sol = N.solve(N.Problem(rows, N.CLASSIC_SLOTS, cap=cap, min_games=2, time_s=30))
        bf = _bf(rows, N.CLASSIC_SLOTS, cap, min_games=2)
        n_cases += 1
        if (sol is None) != (bf is None) or (sol and abs(sol["value"] - bf[0]) > 1e-6):
            mism.append((case, sol and sol["value"], bf and bf[0]))
        elif sol:
            n_feasible += 1
            if not sol["proven"] or not _slot_dfs([r.slots for r in sol["rows"]], list(N.CLASSIC_SLOTS)):
                mism.append((case, "unproven or illegal"))
    ck(f"ND E1: classic optimum = a brute force over every 8-subset with an independent slot matcher, on {n_cases} "
       f"random multi-position pools (11-14 players, 2-4 games, three caps; {n_feasible} feasible, the rest "
       "infeasible on both sides)", not mism and n_feasible > 60, str(mism[:4]))

    mism, n_feasible = [], 0
    for case in range(140):
        n = rng.randrange(11, 15)
        rows = _rand_classic(N, rng, n, rng.randrange(2, 4), flags=True)
        kw = {}
        if rng.random() < 0.4:
            kw["salary_min"] = 100 * rng.randrange(380, 470)
        if rng.random() < 0.4:
            kw["team_max"] = rng.randrange(2, 5)
        if rng.random() < 0.3:
            kw["game_max"] = rng.randrange(3, 6)
        if rng.random() < 0.4:
            kw["q_max"] = rng.randrange(0, 2)
        if rng.random() < 0.4:
            kw["unc_max"] = rng.randrange(0, 2)
        forced = []
        if rng.random() < 0.4:
            forced = [rng.randrange(n)]
        prev, mo = [], None
        if rng.random() < 0.4:
            prev = [set(rng.sample(range(n), 8))]
            mo = rng.randrange(4, 8)
        if rng.random() < 0.3:
            kw["team_caps"] = {rows[0].team: 1}
        P = N.Problem(rows, N.CLASSIC_SLOTS, cap=50000, min_games=2, prev=prev, max_overlap=mo,
                      forced={f: [rows[f]] for f in forced}, time_s=30, **kw)
        sol = N.solve(P)
        bf = _bf(rows, N.CLASSIC_SLOTS, 50000, min_games=2, forced=forced, prev=prev, max_overlap=mo, **kw)
        if (sol is None) != (bf is None) or (sol and abs(sol["value"] - bf[0]) > 1e-6):
            mism.append((case, kw, forced, mo, sol and sol["value"], bf and bf[0]))
        elif sol:
            n_feasible += 1
    ck("ND E2: and under the owner's rules -- a salary floor, team and game maxima, a team-specific cap, the "
       "questionable and uncertain-rotation caps, a lock, a uniqueness rule against an earlier lineup -- the "
       "optimum (dominance narrowed by each rule as _dominated states) still equals the brute force",
       not mism and n_feasible > 40, str(mism[:3]))

    mism, n_feasible = [], 0
    for case in range(80):
        n = rng.randrange(7, 11)
        rows = []
        for i in range(n):
            team = f"T{rng.randrange(2)}"
            sal = 100 * rng.randrange(10, 125)
            val = round(sal / 1000.0 * 5 * rng.uniform(0.6, 1.4), 3)
            rows.append(N._Row(2 * i, i, frozenset(("UTIL",)), sal, val, team, "G0", False, False, 0, "UTIL", 2 * i))
            rows.append(N._Row(2 * i + 1, i, frozenset(("CPT",)), sal * 3 // 2, val * 1.5, team, "G0", False, False,
                               0, "CPT", 2 * i + 1))
        cap = rng.choice([50000, 40000, 30000])
        sol = N.solve(N.Problem(rows, N.SHOWDOWN_SLOTS, cap=cap, min_games=0, time_s=30))
        best = None
        for c in range(n):
            cr = rows[2 * c + 1]
            for five in itertools.combinations([rows[2 * j] for j in range(n) if j != c], 5):
                sal = cr.sal + sum(r.sal for r in five)
                if sal > cap or len({cr.team} | {r.team for r in five}) < 2:
                    continue
                v = cr.val + sum(r.val for r in five)
                if best is None or v > best:
                    best = v
        if (sol is None) != (best is None) or (sol and abs(sol["value"] - best) > 1e-6):
            mism.append((case, sol and sol["value"], best))
        elif sol:
            n_feasible += 1
            if sum(r.kind == "CPT" for r in sol["rows"]) != 1 or len({r.pid for r in sol["rows"]}) != 6:
                mism.append((case, "shape"))
    ck("ND E3: showdown optimum = a brute force over every captain and every five others (captain at 1.5x points and "
       "his CPT price, both teams, a player once)", not mism and n_feasible > 40, str(mism[:3]))

    # the realistic pool: DraftKings' nine-game file with synthetic projections
    slate = N.parse_csv(_read(_FIX, "DKSalaries_157582.csv"))
    gl = sorted(slate["games"])
    mism, timing = [], []
    for seed in range(3):
        J = N.join_projections(slate, _synth(slate, seed))
        for obj in ("mean", "ceiling"):
            rows, _w = N._rows_for(slate, J["players"], obj, _opts(N, slate, J))
            a = N.solve(N.Problem(rows, N.CLASSIC_SLOTS, min_games=2, time_s=60))
            b = N.solve(N.Problem(rows, N.CLASSIC_SLOTS, min_games=2, prune=False, time_s=60))
            timing.append(a["seconds"])
            if abs(a["value"] - b["value"]) > 1e-6 or not (a["proven"] and b["proven"]):
                mism.append(("full", seed, obj, a["value"], b["value"]))
        for pair in rng.sample(list(itertools.combinations(gl, 2)), 3) + [tuple(rng.sample(gl, 3))]:
            rows, _w = N._rows_for(slate, J["players"], "mean", _opts(N, slate, J))
            rows = [r for r in rows if r.game in pair]
            a = N.solve(N.Problem(rows, N.CLASSIC_SLOTS, min_games=2, time_s=60))
            c = N.solve(N.Problem(rows, N.CLASSIC_SLOTS, min_games=2, prune=False, bound="top", order="salary",
                                  time_s=120))
            if (a is None) != (c is None) or (a and (abs(a["value"] - c["value"]) > 1e-6 or not c["proven"])):
                mism.append(("ref", seed, pair, a and a["value"], c and c["value"]))
    ck("ND E4: on DraftKings' real nine-game slate (synthetic projections, three seeds, two objectives) the search "
       "with dominance equals the search without it, and on two- and three-game cuts of it an INDEPENDENT exhaustive "
       "search (no dominance, a value-only bound, salary order) agrees; the full slate proves its optimum in under "
       f"two seconds (worst {max(timing):.2f} s here)", not mism and max(timing) < 2.0, str(mism[:3]))

    J = N.join_projections(slate, _synth(slate, 7))
    rows, _w = N._rows_for(slate, J["players"], "mean", _opts(N, slate, J))
    mism = []
    for case in range(12):
        kw = {"team_max": rng.choice([None, 2, 3]), "game_max": rng.choice([None, 3, 4]),
              "salary_min": rng.choice([0, 49500]), "q_max": None, "unc_max": None}
        prev = [set(rng.sample([r.pid for r in rows], 8)) for _ in range(rng.randrange(0, 3))]
        mo = rng.choice([5, 6, 7]) if prev else None
        f = rng.choice(rows)
        forced = {f.pid: [f]} if rng.random() < 0.5 else {}
        a = N.solve(N.Problem(rows, N.CLASSIC_SLOTS, min_games=2, prev=prev, max_overlap=mo, forced=forced,
                              time_s=60, **kw))
        b = N.solve(N.Problem(rows, N.CLASSIC_SLOTS, min_games=2, prev=prev, max_overlap=mo, forced=forced,
                              prune=False, time_s=60, **kw))
        if (a is None) != (b is None) or (a and abs(a["value"] - b["value"]) > 1e-6):
            mism.append((case, kw, a and a["value"], b and b["value"]))
    ck("ND E5: on the real slate under random owner rules (team/game maxima, a salary floor, uniqueness against "
       "earlier lineups, a lock) the pruned and unpruned searches agree", not mism, str(mism[:3]))

    # the value objective (Dinkelbach) against the brute-force best ratio, end to end through a generated file
    mism = []
    for case in range(25):
        text, proj = _gen_slate(rng, rng.randrange(11, 14), rng.randrange(2, 4))
        s = N.parse_csv(text)
        J = N.join_projections(s, proj)
        res = N.build(s, J, {"objective": "value"})
        rws, _w = N._rows_for(s, J["players"], "mean", _opts(N, s, J))
        best = None
        for combo in itertools.combinations(rws, 8):
            if len({r.pid for r in combo}) < 8 or sum(r.sal for r in combo) > N.CAP:
                continue
            if len({r.team for r in combo}) < 2 or len({r.game for r in combo}) < 2:
                continue
            if not _slot_dfs([r.slots for r in combo], list(N.CLASSIC_SLOTS)):
                continue
            ratio = 1000 * sum(r.val for r in combo) / sum(r.sal for r in combo)
            if best is None or ratio > best:
                best = ratio
        got = res["lineups"][0]["objective_value"] if res["lineups"] else None
        if (got is None) != (best is None) or (got is not None and abs(got - best) > 1e-3):
            mism.append((case, got, best))
    ck("ND E6: the value objective (projected points per $1,000 used) is exact: Dinkelbach's iterations of exact "
       "solves equal the brute-force best ratio over every legal lineup", not mism, str(mism[:3]))

    J3 = N.join_projections(slate, _synth(slate, 3))
    rows, _w = N._rows_for(slate, J3["players"], "mean", _opts(N, slate, J3))
    seen = []
    for lim in (0.02, 0.5, 2.0):
        quick = N.solve(N.Problem(rows, N.CLASSIC_SLOTS, min_games=2, prune=False, bound="top", order="salary",
                                  time_s=lim))
        legal = quick["rows"] is None or _slot_dfs([r.slots for r in quick["rows"]], list(N.CLASSIC_SLOTS))
        seen.append((quick is not None and quick["proven"] is False and quick["stopped"] and legal,
                     quick["rows"] is not None))
    ck("ND E7: a search the time limit stops says so (proven False, stopped) -- with no lineup yet it returns no "
       "rows (never None, which means PROVEN infeasible), with one it returns only a legal lineup; nothing claims an "
       "optimum it did not prove", all(a for a, _b in seen), str(seen))

    # the slot assignment: the latest starters hold the most flexible slots (exhaustive over legal assignments)
    bad = []
    for case in range(60):
        rws = _rand_classic(N, rng, 8, 3)
        if not _slot_dfs([r.slots for r in rws], list(N.CLASSIC_SLOTS)):
            continue
        start = {r.pid: rng.choice([100, 200, 300, 400]) for r in rws}
        pick = N._assign(rws, list(N.CLASSIC_SLOTS), start)
        order = sorted(range(8), key=lambda i: (-start[rws[i].pid], rws[i].uid))
        best = None
        for perm in itertools.permutations(range(8)):
            if all(N.CLASSIC_SLOTS[perm[i]] in rws[i].slots for i in range(8)):
                sc = [N._FLEX.get(N.CLASSIC_SLOTS[perm[i]], 1) for i in order]
                best = sc if best is None or sc > best else best
        got = [N._FLEX.get(N.CLASSIC_SLOTS[pick[i]], 1) for i in order]
        if got != best or len(set(pick)) != 8 or not all(N.CLASSIC_SLOTS[pick[i]] in rws[i].slots for i in range(8)):
            bad.append(case)
    ck("ND E8: the slot assignment is legal and puts the LATEST starter in the most flexible slot (UTIL, then G/F), "
       "then the next latest -- the lexicographic best over every legal assignment (brute force over 8! orders)",
       not bad, str(bad[:5]))


def _fresh(read_ts=None):
    """The canonical status record of a player NOT listed on a report read at `read_ts` (nba_projection's shape)."""
    return {"value": "active", "level": "active", "source": "ESPN injury report (not listed)",
            "read_ts": time.time() if read_ts is None else read_ts}


def _opts(N, slate, J, now=None):
    """_rows_for's options with the availability gate built the way build() builds it."""
    return {"gates": N.gate_pool(slate, J, now=time.time() if now is None else now)}


def _restamp(proj, ts):
    """A copy of synthetic projections whose status reads all happened at `ts`."""
    out = dict(proj, players=[dict(x, status=dict(x["status"], read_ts=ts)) for x in proj["players"]])
    return out


def _synth(slate, seed, q_boost=0.0, read_ts=None):
    """Synthetic projections shaped like the projection module's contract: about five points per $1,000, each with
    the board's canonical status record (not listed on a report read at `read_ts`, default now)."""
    rng = random.Random(seed)
    out = []
    for p in slate["players"]:
        m = max(0.0, p["salary"] / 1000.0 * 5.0 * rng.gauss(1.0, 0.18) + rng.gauss(0, 2))
        if q_boost and p["avail"] == "questionable":
            m += q_boost
        sd = 0.25 * m + 3
        out.append({"dk_id": p["id"], "name": p["name"], "team": p["team"], "salary": p["salary"],
                    "fp": {"mean": m, "median": m - 0.3, "p10": max(0, m - 1.28 * sd), "p25": max(0, m - 0.67 * sd),
                           "p75": m + 0.67 * sd, "p90": m + 1.28 * sd, "p95": m + 1.64 * sd, "sd": sd},
                    "minutes": {"mean": 30, "p10": 24, "p50": 30, "p90": 36}, "status": _fresh(read_ts),
                    "flags": []})
    return {"players": out, "worlds": None, "meta": {"synthetic": True}}


def _gen_slate(rng, n, n_games, statuses=False, year=2026, dk_status=None, read_ts=None):
    """A DraftKings-shaped classic file and matching synthetic projections (fresh status reads at `read_ts`)."""
    head = "Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame,Status\n"
    lines, proj = [head], []
    import nba_dfs as N
    order = ("PG", "SG", "SF", "PF", "C", "F", "G", "UTIL")
    for i in range(n):
        g = i % n_games if i < 2 * n_games else rng.randrange(n_games)
        away, home = f"A{g}A", f"H{g}H"
        team = away if rng.random() < 0.5 else home
        pos = rng.choice(_CLASSES)
        rp = "/".join(s for s in order if s in _slots_of(N, pos))
        sal = 100 * rng.randrange(30, 115)
        pid = 40000000 + i
        st = rng.choice(["", "", "", "Q", "OUT"]) if statuses else ""
        st = (dk_status or {}).get(i, st)
        hh = 7 + g
        lines.append(f"{'/'.join(pos)},P{i} ({pid}),P{i},{pid},{rp},{sal},{away}@{home} 12/02/{year} "
                     f"{hh:02d}:00PM ET,{team},{rng.uniform(5, 50):.1f},{st}\n")
        m = round(sal / 1000.0 * 5 * rng.uniform(0.6, 1.4) + rng.uniform(-3, 3), 3)
        proj.append({"dk_id": str(pid), "name": f"P{i}", "team": team,
                     "fp": {"mean": m, "median": m, "p10": m * 0.5, "p25": m * 0.7, "p75": m * 1.2, "p90": m * 1.4,
                            "p95": m * 1.5, "sd": 5.0}, "status": _fresh(read_ts), "flags": []})
    return "".join(lines), {"players": proj}


# ---- PORTFOLIO and SETTINGS ------------------------------------------------------------------------------------
def _portfolio_checks(ck, N):
    import dfs_portfolio as DP
    slate = N.parse_csv(_read(_FIX, "DKSalaries_157582.csv"))
    J = N.join_projections(slate, _synth(slate, 11))
    P = slate["players"]
    healthy = sorted((p for p in P if p["avail"] == "ok"), key=lambda p: -J["players"][p["pid"]]["fp"]["mean"])
    lock, excl, mn = healthy[5], healthy[0], healthy[9]
    S = {"n": 10, "min_unique": 3, "max_exposure": 50, "locks": [lock["id"]], "excludes": [excl["id"]],
         "exposure": {mn["id"]: {"min": 40, "max": 60}}, "team_exposure": 30, "team_stack": 3, "game_exposure": 40,
         "game_stack": 4, "salary_min": 48000, "salary_max": 50000}
    t = time.time()
    r = N.build(slate, J, S)
    secs = time.time() - t
    L = r["lineups"]
    sets = [frozenset(x["pid"] for x in lu["lineup"]) for lu in L]
    expo = {}
    for s in sets:
        for pid in s:
            expo[pid] = expo.get(pid, 0) + 1
    cap = DP.cap_count(50, 10)
    team_stacks, game_stacks = {}, {}
    for lu in L:
        tc, gc = {}, {}
        for x in lu["lineup"]:
            tc[x["team"]] = tc.get(x["team"], 0) + 1
            gc[x["game"]] = gc.get(x["game"], 0) + 1
        for k, v in tc.items():
            if v >= 3:
                team_stacks[k] = team_stacks.get(k, 0) + 1
        for k, v in gc.items():
            if v >= 4:
                game_stacks[k] = game_stacks.get(k, 0) + 1
    ok = (len(L) == 10 and not r["refused"] and all(lock["pid"] in s for s in sets)
          and all(excl["pid"] not in s for s in sets)
          and all(len(a & b) <= 5 for a, b in itertools.combinations(sets, 2))
          and all(c <= cap for pid, c in expo.items() if pid not in (lock["pid"], mn["pid"]))
          and 4 <= expo.get(mn["pid"], 0) <= 6
          and max(team_stacks.values(), default=0) <= DP.cap_count(30, 10)
          and max(game_stacks.values(), default=0) <= DP.cap_count(40, 10)
          and all(48000 <= lu["salary"] <= 50000 for lu in L)
          and all(lu["proven"] for lu in L)
          and all(x["avail"] == "ok" for lu in L for x in lu["lineup"])
          and r["concentration"]["entries"] == 10)
    ck("ND P1: a ten-entry portfolio on the real slate keeps every rule in every lineup -- the lock in all, the "
       "exclusion in none, any two sharing at most 5 of 8 (unique 3), every other player at most 50% (5), the "
       "40-60% player between 4 and 6, at most 30% of entries stacking 3+ from a team and 40% with 4+ from a game, "
       f"salary $48,000-$50,000, each lineup proven, no questionable player ({secs:.1f} s)",
       ok and secs < 20, json.dumps({"n": len(L), "ref": r["refused"], "mn": expo.get(mn["pid"]),
                                     "ts": team_stacks, "gs": game_stacks})[:400])
    v = [lu["objective_value"] for lu in L]
    ck("ND P2: the portfolio is built in order and says so: each lineup no better than the one before it (each is the "
       "best remaining given the earlier ones) and the result labels the set as sequential, not jointly optimal",
       all(a >= b - 1e-9 for a, b in zip(v, v[1:])) and r["sequential"] and "not jointly" in r["labels"]["portfolio"])

    # the second lineup of a small generated slate is the brute-force best given the first
    rng = random.Random(5)
    bad = []
    for case in range(15):
        text, proj = _gen_slate(rng, 13, 3)
        s = N.parse_csv(text)
        Jg = N.join_projections(s, proj)
        res = N.build(s, Jg, {"n": 2, "min_unique": 2})
        if len(res["lineups"]) < 2:
            continue
        first = frozenset(x["pid"] for x in res["lineups"][0]["lineup"])
        rws, _w = N._rows_for(s, Jg["players"], "mean", _opts(N, s, Jg))
        bf = _bf(rws, N.CLASSIC_SLOTS, N.CAP, min_games=2, prev=[first], max_overlap=6)
        if bf is None or abs(bf[0] - res["lineups"][1]["objective_value"]) > 1e-6:
            bad.append((case, bf and bf[0], res["lineups"][1]["objective_value"]))
    ck("ND P3: a portfolio's second lineup is the brute-force best legal lineup sharing at most 6 players with the "
       "first (unique 2)", not bad, str(bad[:3]))

    # questionable: never in a lineup until the owner confirms him by id, even as the best players on the slate
    Jq = N.join_projections(slate, _synth(slate, 12, q_boost=40.0))
    qs = {p["pid"] for p in P if p["avail"] == "questionable"}          # DraftKings lists them Q
    q_ids = [P[pid]["id"] for pid in sorted(qs)]
    d_ = N.build(slate, Jq, {"n": 3})
    a_ = N.build(slate, Jq, {"n": 3, "confirmed": q_ids})
    c_ = N.build(slate, Jq, {"n": 3, "confirmed": q_ids, "q_max": 1})
    qlock = next(p for p in P if p["avail"] == "questionable")
    l_ = N.build(slate, Jq, {"locks": [qlock["id"]], "confirmed": [qlock["id"]]})
    out_p = next(p for p in P if p["avail"] == "out")
    refused = {}
    for k, v in {"lock unconfirmed Q": {"locks": [qlock["id"]]}, "lock OUT": {"locks": [out_p["id"]]},
                 "lock OUT confirmed": {"locks": [out_p["id"]], "confirmed": [out_p["id"]]},
                 "group allow": {"questionable": "allow"}}.items():
        try:
            N.build(slate, Jq, v)
            refused[k] = "accepted"
        except ValueError as e:
            refused[k] = str(e)[:70]
    ck("ND Q1: a Questionable player is NEVER in a lineup until the owner confirms him BY ID -- default builds hold "
       "none even when the projection makes them the best players on the slate; confirmed, they are taken; q_max 1 "
       "holds at most one confirmed player a lineup; locking one needs his confirmation; an OUT player cannot be "
       "locked even 'confirmed'; there is no group 'allow' (refused with the reason)",
       all(not (qs & {x["pid"] for x in lu["lineup"]}) for lu in d_["lineups"]) and len(d_["lineups"]) == 3
       and all(qs & {x["pid"] for x in lu["lineup"]} for lu in a_["lineups"])
       and all(len(qs & {x["pid"] for x in lu["lineup"]}) <= 1 for lu in c_["lineups"])
       and qlock["pid"] in {x["pid"] for x in l_["lineups"][0]["lineup"]}
       and all(v != "accepted" for v in refused.values()) and "confirm" in refused["group allow"],
       json.dumps(refused)[:400])

    # the owner's settings that cannot be honoured are refused with the reason, never a 500 or a silent drop
    qp = next(p for p in P if p["avail"] == "questionable")
    op = next(p for p in P if p["avail"] == "out")
    bad_settings = {
        "n inf": {"n": "inf"}, "n nan": {"n": float("nan")}, "n fraction": {"n": 2.5},
        "exposure junk": {"exposure": {healthy[1]["id"]: {"min": "abc"}}},
        "exposure inf": {"exposure": {healthy[1]["id"]: {"max": float("inf")}}},
        "exposure min > max": {"exposure": {healthy[1]["id"]: {"min": 60, "max": 40}}},
        "min exposure on a questionable player": {"exposure": {qp["id"]: {"min": 50}}},
        "min exposure on an out player": {"exposure": {op["id"]: {"min": 50}}, "confirmed": [op["id"]]},
        "captain on classic": {"captains": [healthy[2]["id"]]},
        "locked and excluded": {"locks": [healthy[2]["id"]], "excludes": [healthy[2]["id"]]},
        "unknown lock": {"locks": ["123"]}, "objective": {"objective": "ownership"},
        "salary window": {"salary_min": 49000, "salary_max": 48000},
    }
    why = {}
    for k, v in bad_settings.items():
        try:
            N.build(slate, J, v)
            why[k] = "accepted"
        except ValueError as e:
            why[k] = str(e)[:60]
    allowed_min = N.build(slate, J, {"n": 2, "confirmed": [qp["id"]], "exposure": {qp["id"]: {"min": 50}}})
    ck("ND P5: a setting that cannot be honoured is refused with its reason (a ValueError the route answers 400) -- "
       "non-numbers, infinities and fractions, junk or inverted exposures, a minimum exposure on an unconfirmed "
       "questionable player (a minimum is no confirmation) or on an out player even 'confirmed', a captain on "
       "classic, a player locked and excluded, an id not in the file, an unknown objective, an inverted salary window; "
       "with the questionable player confirmed the minimum is met",
       all(v != "accepted" for v in why.values())
       and sum(qp["pid"] in {x["pid"] for x in lu["lineup"]} for lu in allowed_min["lineups"]) >= 1,
       json.dumps(why)[:500])

    # uncertain rotation: the flag and the cap
    Ju = N.join_projections(slate, _synth(slate, 13))
    unc = set()
    for pid, pr in Ju["players"].items():
        if pid % 3 == 0:
            pr["minutes"] = {"mean": 24, "p10": 6, "p50": 26, "p90": 34}
            unc.add(pid)
        if pid % 7 == 0:
            pr["flags"] = ["rotation uncertain"]
            unc.add(pid)
    capped = N.build(slate, Ju, {"n": 3, "uncertain_max": 1})
    free = N.build(slate, Ju, {"n": 1})
    ck("ND Q2: the uncertain-rotation cap: a player is uncertain when the projection flags his role or his low tenth "
       "of minutes is half his median or less; uncertain_max 1 holds at most one a lineup (an uncapped build takes "
       "more)", all(len(unc & {x["pid"] for x in lu["lineup"]}) <= 1 for lu in capped["lineups"])
       and len(capped["lineups"]) == 3 and len(unc & {x["pid"] for x in free["lineups"][0]["lineup"]}) > 1
       and N.uncertain_rotation({"flags": ["Rotation risk"], "minutes": {}})
       and not N.uncertain_rotation({"flags": [], "minutes": {"p10": 20, "p50": 30}}))

    # showdown portfolio and captain locks on the real showdown file
    sd = N.parse_csv(_read(_FIX, "DKSalaries_157733.csv"))
    Js = N.join_projections(sd, _synth(sd, 3))
    cpt = sorted((p for p in sd["players"] if p["avail"] == "ok"), key=lambda p: Js["players"][p["pid"]]["fp"]["mean"])[5]
    rs = N.build(sd, Js, {"n": 4, "captains": [cpt["cpt_id"]], "team_exposure": 100})
    ok = all(lu["lineup"][0]["slot"] == "CPT" and lu["lineup"][0]["pid"] == cpt["pid"]
             and lu["lineup"][0]["id"] == cpt["cpt_id"] and lu["lineup"][0]["salary"] == cpt["cpt_salary"]
             and len({x["team"] for x in lu["lineup"]}) == 2 and lu["salary"] <= 50000
             and [x["slot"] for x in lu["lineup"]] == list(N.SHOWDOWN_SLOTS) for lu in rs["lineups"])
    ck("ND P4: showdown on DraftKings' real file: a player locked AS captain is the CPT of every lineup at his CPT id "
       "and CPT price, both teams in every lineup, CPT first then five UTIL",
       ok and len(rs["lineups"]) == 4, str(rs.get("refused")))


# ---- POOL ------------------------------------------------------------------------------------------------------
def _pool_checks(ck, N):
    slate = N.parse_csv(_read(_FIX, "DKSalaries_157582.csv"))
    out = _synth(slate, 21)
    out["players"].append({"dk_id": "99999999", "name": "Ghost Player", "team": "SAS",
                           "fp": {"mean": 500.0, "median": 500, "p10": 400, "p25": 450, "p75": 520, "p90": 550,
                                  "p95": 560, "sd": 10}})
    J = N.join_projections(slate, out)
    r = N.build(slate, J, {"n": 3})
    ids_file = set(slate["rows"])
    ck("ND N1: the file IS the pool -- a projection for a player outside it (500 points, 'Ghost Player') is ignored "
       "and counted, and every lineup holds only the file's ids",
       J["counts"]["outside_file_ignored"] == 1 and "Ghost Player" in J["outside_file"]
       and all(x["id"] in ids_file for lu in r["lineups"] for x in lu["lineup"]))
    part = _synth(slate, 22)
    keep = {p["dk_id"] for p in part["players"][::2]}
    part["players"] = [x for x in part["players"] if x["dk_id"] in keep]
    Jp = N.join_projections(slate, part)
    rp = N.build(slate, Jp, {"n": 2})
    ck("ND N2: a player in the file with no projection is shown and never built",
       Jp["counts"]["no_projection"] == 318 - len(keep)
       and all(x["id"] in keep for lu in rp["lineups"] for x in lu["lineup"]))
    none = N.build(slate, {"available": False, "why": "NBA projections are not available yet", "players": {}}, {})
    ck("ND N3: with no projections nothing is built and the reason is said",
       none["lineups"] == [] and "not available" in none["error"])
    # DraftKings' AvgPointsPerGame (historical) changes nothing a build picks
    text = _read(_FIX, "DKSalaries_157582.csv")
    lines = text.splitlines()
    rng = random.Random(3)
    flipped = [lines[0]] + [",".join(c if j != 8 else f"{rng.uniform(0, 90):.1f}" for j, c in enumerate(ln.split(",")))
                            for ln in lines[1:]]
    s2 = N.parse_csv("\n".join(flipped))
    J1 = N.join_projections(slate, _synth(slate, 30))
    J2 = N.join_projections(s2, _synth(s2, 30))
    a = [N.lineup_ids(lu) for lu in N.build(slate, J1, {"n": 3})["lineups"]]
    b = [N.lineup_ids(lu) for lu in N.build(s2, J2, {"n": 3})["lineups"]]
    src = _read(_ROOT, "nba_dfs.py")
    # each TOP-LEVEL function's body (fetch_pool holds an inner `def build():` that a bare search finds first)
    opt_src = "".join(src[src.index(f"\ndef {fn}("):src.index("\ndef ", src.index(f"\ndef {fn}(") + 5)]
                      for fn in ("_obj_value", "_rows_for", "solve", "_solve_one", "build", "_dominated", "late_swap"))
    ck("ND N4: DraftKings' AvgPointsPerGame is a HISTORICAL average, never tonight's projection: rewriting every "
       "player's average changes no lineup, and no optimizer function reads it",
       a == b and a and "hist_fppg" not in opt_src and '"hist"' not in opt_src
       and s2["players"][0]["hist_fppg"] != slate["players"][0]["hist_fppg"])
    called = {}

    def fake_build(players, game_date, now=None, n_worlds=2000, seed=None, *, simulate=False):
        called.update(n=len(players), date=game_date, keys=sorted(players[0]), simulate=simulate, n_worlds=n_worlds)
        return _synth(slate, 1)
    Jf = N.load_projections(slate, builder=fake_build)
    ck("ND N5: the projection model is called with the FILE's pool (its ids, positions, salaries, statuses) and the "
       "slate's date as the owner's Mountain-time board date (nba_dfs_proj.build's game_date), simulate=False on "
       "the server and no world count of ours",
       called.get("n") == 318 and called.get("date") == "2026-12-02" and "dk_id" in called.get("keys", [])
       and "salary" in called.get("keys", []) and called.get("simulate") is False and called.get("n_worlds") == 2000
       and Jf["available"] and Jf["counts"]["projected"] == 318, str(called))


# ---- EXPORT ----------------------------------------------------------------------------------------------------
def _export_checks(ck, N):
    import csv
    import io
    text = _read(_FIX, "DKSalaries_157582.csv")
    slate = N.parse_csv(text)
    NOW = slate["first_start_ts"] - 7200                 # 5:00 PM ET, two hours before the first tip
    J = N.join_projections(slate, _synth(slate, 41, read_ts=NOW - 120))
    r = N.build(slate, J, {"n": 5, "min_unique": 2}, now=NOW)
    ids = [N.lineup_ids(lu) for lu in r["lineups"]]
    ex = N.export_csv(text, ids, now=NOW, proj_joined=J)
    back = list(csv.reader(io.StringIO(ex["csv"])))
    by_id = {row["ID"]: row for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff")))}
    rt_ok = back[0] == list(N.CLASSIC_SLOTS) and back[1:] == ids
    legal = all(slot in by_id[i]["Roster Position"].split("/") for row in back[1:] for slot, i in zip(back[0], row))
    sal_ok = all(sum(int(by_id[i]["Salary"]) for i in row) <= 50000 for row in back[1:])
    names_ok = all([by_id[i]["Name"] for i in row] == [x["name"] for x in lu["lineup"]]
                   for row, lu in zip(back[1:], r["lineups"]))
    ck("ND X1: the upload file is DraftKings' slot header (PG,SG,SF,PF,C,G,F,UTIL) and one row of the FILE's ids a "
       "lineup; read back against the original file every id is the same player, in a slot his Roster Position "
       "holds, under the cap", ex["ok"] and rt_ok and legal and sal_ok and names_ok, str(back[:2]))
    lu = list(ids[0])
    P = slate["players"]
    c_only = next(p for p in P if p["slots"] == frozenset(("C", "UTIL")) and p["id"] not in lu)
    dear = sorted(P, key=lambda p: -p["salary"])
    edits = {
        "C at PG": [c_only["id"]] + lu[1:],
        "a player twice": lu[:7] + [lu[0]],
        "unknown id": ["12345"] + lu[1:],
        "seven players": lu[:7],
    }
    over = list(lu)
    for p in dear:
        for k, slot in enumerate(N.CLASSIC_SLOTS):
            if slot in p["slots"] and p["id"] not in over and k < 8:
                over[k] = p["id"]
                break
        if sum(slate["players"][N._pid_of(slate, x)]["salary"] for x in over) > 50000 and len(set(over)) == 8:
            break
    edits["over the cap"] = over
    one_game = None
    games = {}
    for p in P:
        games.setdefault(p["game"], []).append(p)
    for g, ps in games.items():
        ids_g = []
        for slot in N.CLASSIC_SLOTS:
            c = next((p["id"] for p in sorted(ps, key=lambda p: p["salary"]) if slot in p["slots"]
                      and p["id"] not in ids_g), None)
            if c:
                ids_g.append(c)
        if len(ids_g) == 8:
            one_game = ids_g
            break
    edits["one game"] = one_game
    res = {k: N.export_csv(text, [v], now=NOW, proj_joined=J) for k, v in edits.items() if v}
    ck("ND X2: an edited lineup that breaks a rule is refused before any CSV is written -- a center at PG, a player "
       "twice, an id not in the file, seven players, over the $50,000 cap, every player from one game -- each with "
       "its reason", len(res) == 6 and all(not v["ok"] and "csv" not in v for v in res.values()),
       json.dumps({k: (v.get("results") or [{}])[0].get("errors") for k, v in res.items()})[:500])
    sd_text = _read(_FIX, "DKSalaries_157733.csv")
    sd = N.parse_csv(sd_text)
    Js = N.join_projections(sd, _synth(sd, 4, read_ts=NOW - 120))
    rs = N.build(sd, Js, {"n": 2}, now=NOW)
    sids = [N.lineup_ids(x) for x in rs["lineups"]]
    exs = N.export_csv(sd_text, sids, now=NOW, proj_joined=Js)
    sback = list(csv.reader(io.StringIO(exs["csv"])))
    sby = {row["ID"]: row for row in csv.DictReader(io.StringIO(sd_text.lstrip("\ufeff")))}
    swap = list(sids[0])
    cpt_p = sd["players"][N._pid_of(sd, swap[0])]
    swap[0] = cpt_p["id"]                                        # his UTIL id at CPT
    bad_sd = N.export_csv(sd_text, [swap], now=NOW, proj_joined=Js)
    ck("ND X3: a showdown upload is CPT,UTIL,UTIL,UTIL,UTIL,UTIL with the CPT row's id at CPT and UTIL ids after; a "
       "UTIL id at CPT is refused",
       exs["ok"] and sback[0] == list(N.SHOWDOWN_SLOTS)
       and all(sby[row[0]]["Roster Position"] == "CPT" and all(sby[i]["Roster Position"] == "UTIL" for i in row[1:])
               for row in sback[1:]) and not bad_sd["ok"])
    many = N.export_csv(text, [ids[0]] * 501, now=NOW, proj_joined=J)
    ck("ND X4: DraftKings' 500-lineup limit a file holds, and the export takes the ORIGINAL text (it re-parses the "
       "file itself, never a cached slate)", not many["ok"] and "500" in many.get("error", "")
       and "original_csv" in _read(_ROOT, "nba_dfs.py")[_read(_ROOT, "nba_dfs.py").index("def export_csv("):][:60])


# ---- LATE SWAP -------------------------------------------------------------------------------------------------
def _lateswap_checks(ck, N):
    text = _read(_FIX, "DKSalaries_157582.csv")
    slate = N.parse_csv(text)
    now = 1796256000 + 600            # 7:10 PM ET: the 7:00 games have tipped, 7:30 and 8:00 have not
    J = N.join_projections(slate, _synth(slate, 51, read_ts=now - 60))
    P = slate["players"]
    # a lineup holding players of the 7:00 PM games (DEN@PHI, MEM@DET) and later ones
    early = {"DEN@PHI", "MEM@DET"}
    S = {"n": 1, "team_max": 2}
    base = None
    for seed in range(40):
        Jb = N.join_projections(slate, _synth(slate, 100 + seed))
        lu = N.build(slate, Jb, S)["lineups"][0]
        if 2 <= sum(x["game"] in early for x in lu["lineup"]) <= 5:
            base = lu
            break
    ids = N.lineup_ids(base)
    res = N.late_swap(slate, J, ids, now=now)
    after = res["lineup"]["lineup"]
    locked_kept = all(after[i]["id"] == ids[i] for i in range(8) if P[N._pid_of(slate, ids[i])]["game"] in early)
    no_new_started = all(x["game"] not in early or x["id"] in ids for x in after)
    legal = N.validate(slate, [[x["id"] for x in after]], now=0)["ok"]
    ck("ND L1: late swap never moves a player whose game has started -- every 7:00 PM player keeps his exact slot and "
       "id at 7:10 PM -- adds nobody from a started game, and the new lineup is legal (slots, cap, teams, games)",
       base is not None and locked_kept and no_new_started and legal and len(res["locked"]) >= 2,
       str((res.get("error"), [x["name"] for x in after])))
    # exactness against brute force on a generated slate, and the late starters in the flexible slots
    rng = random.Random(77)
    bad, flex_bad, n_ok = [], [], 0
    for case in range(30):
        tx, proj = _gen_slate(rng, 14, 3)
        s = N.parse_csv(tx)
        Jg = N.join_projections(s, proj)
        b = N.build(s, Jg, {"n": 1})
        if not b["lineups"]:
            continue
        cur = N.lineup_ids(b["lineups"][0])
        starts = sorted({g["start_ts"] for g in s["games"].values()})
        now_ = starts[0] + 60
        Jl = N.join_projections(s, _restamp(proj, now_ - 60))     # the reads as of the swap
        r2 = N.late_swap(s, Jl, cur, now=now_)
        if r2.get("error"):
            continue
        n_ok += 1
        out = r2["lineup"]["lineup"]
        fixed_idx = [i for i in range(8) if s["players"][N._pid_of(s, cur[i])]["start_ts"] <= now_]
        if any(out[i]["id"] != cur[i] for i in fixed_idx):
            bad.append((case, "moved"))
            continue
        rws, _w = N._rows_for(s, Jl["players"], "mean", _opts(N, s, Jl, now_))
        fixed_rows = [r for r in rws if r.pid in {N._pid_of(s, cur[i]) for i in fixed_idx}]
        cand = [r for r in rws if s["players"][r.pid]["start_ts"] > now_]
        open_slots = [N.CLASSIC_SLOTS[i] for i in range(8) if i not in fixed_idx]
        bf = _bf(cand, open_slots, N.CAP, min_games=2, fixed=fixed_rows)
        got = sum(Jg["players"][x["pid"]]["fp"]["mean"] for i, x in enumerate(out) if i not in fixed_idx)
        if bf is None or abs(bf[0] - got) > 1e-6:
            bad.append((case, bf and bf[0], got))
        # placement among the open slots: latest starters most flexible (exhaustive)
        free = [(i, x) for i, x in enumerate(out) if i not in fixed_idx]
        order = sorted(range(len(free)), key=lambda k: (-(free[k][1]["start_ts"] or 0), free[k][1]["pid"]))
        best = None
        for perm in itertools.permutations(range(len(free))):
            if all(open_slots[perm[k]] in s["players"][free[k][1]["pid"]]["slots"] for k in range(len(free))):
                sc = [N._FLEX.get(open_slots[perm[k]], 1) for k in order]
                best = sc if best is None or sc > best else best
        got_sc = [N._FLEX.get(free[k][1]["slot"], 1) for k in order]
        if got_sc != best:
            flex_bad.append(case)
    ck("ND L2: the swap is the brute-force best over the open slots (players of games not started, the locked "
       "players' salary, teams and games counted), and the later starters hold UTIL, then G/F",
       not bad and not flex_bad and n_ok >= 15, str((bad[:3], flex_bad[:3], n_ok)))
    sd = N.parse_csv(_read(_FIX, "DKSalaries_157733.csv"))
    r3 = N.late_swap(sd, J, ["1"] * 6, now=now)
    ck("ND L3: showdown has no late swap (DraftKings' game type 81: allowLateSwap false) and says so",
       "no late swap" in (r3.get("error") or ""))


# ---- ROUTES and SCREEN -----------------------------------------------------------------------------------------
def _route_checks(ck, N):
    import app as A
    text = _read(_FIX, "DKSalaries_157582.csv")
    c = A.app.test_client()
    tok = {"X-Sim-Token": "guard-token"}
    saved_tok, saved_mod = A._SIM_TOKEN, sys.modules.get("nba_dfs_proj", "missing")
    A._SIM_TOKEN = "guard-token"
    N._PROJ_CACHE.clear()
    try:
        sys.modules["nba_dfs_proj"] = None                  # import nba_dfs_proj -> ImportError: not built yet
        r1 = c.post("/api/nba/dfs/slate", json={"csv": text}, headers=tok)
        r2 = c.post("/api/nba/dfs/build", json={"csv": text, "settings": {"n": 1}}, headers=tok)
        text99, hand = _hand_slate(N)                       # a hand-built legal lineup: no projection needed
        r3a = c.post("/api/nba/dfs/validate", json={"csv": text99, "lineups": [hand]}, headers=tok)
        r3 = c.post("/api/nba/dfs/validate", json={"csv": text99, "lineups": [hand], "confirmed": hand}, headers=tok)
        r4 = c.post("/api/nba/dfs/validate", json={"csv": text99, "lineups": [hand[:7] + [hand[0]]],
                                                   "confirmed": hand}, headers=tok)
        stub = types.ModuleType("nba_dfs_proj")
        stub.build = lambda players, game_date=None, simulate=False: _synth(N.parse_csv(text), 61)
        sys.modules["nba_dfs_proj"] = stub
        N._PROJ_CACHE.clear()
        r5 = c.post("/api/nba/dfs/build", json={"csv": text, "settings": {"n": 2}}, headers=tok)
        j5 = r5.get_json()
        r6 = c.post("/api/nba/dfs/validate", json={"csv": text, "lineups": j5.get("export_ids"),
                                                   "signature": j5.get("signature")}, headers=tok)
        r7 = c.post("/api/nba/dfs/validate", json={"csv": text, "lineups": j5.get("export_ids"),
                                                   "signature": "0000"}, headers=tok)
        r8 = c.post("/api/nba/dfs/build", json={"csv": text, "settings": {"n": N.MAX_SERVER_LINEUPS + 1}},
                    headers=tok)
        import dk
        gt, rc = dk._get, dk.racing._cached
        feed = json.loads(_read(_FIX, "draftables_157733.json"))
        try:
            dk._get = lambda url, timeout=25, meta=None: feed
            dk.racing._cached = lambda key, ttl, build: build()
            r9 = c.get("/api/nba/dfs/pool?dg=157733", headers=tok)
        finally:
            dk._get, dk.racing._cached = gt, rc
    finally:
        A._SIM_TOKEN = saved_tok
        if saved_mod == "missing":
            sys.modules.pop("nba_dfs_proj", None)
        else:
            sys.modules["nba_dfs_proj"] = saved_mod
        N._PROJ_CACHE.clear()
    j1, j2, j3, j4, j6 = r1.get_json(), r2.get_json(), r3.get_json(), r4.get_json(), r6.get_json()
    j3a = r3a.get_json()
    dk_out = {p["id"] for p in N.parse_csv(text)["players"] if p["avail"] == "out"}
    ck("ND W1: with no projection model the slate route serves the pool (318 players, the historical average beside "
       "a blank projection) and says projections are unavailable; build answers 409 with the reason and no lineup",
       r1.status_code == 200 and len(j1["players"]) == 318 and j1["projections"]["available"] is False
       and "not available" in j1["projections"]["why"] and all(p["mean"] is None for p in j1["players"])
       and any(p["hist_fppg"] for p in j1["players"]) and j1["ownership"] == "not modelled yet"
       and r2.status_code == 409 and "not available" in j2["error"]
       and all(p["gate"]["decision"] == ("blocked" if p["id"] in dk_out else "confirm") for p in j1["players"]),
       str((r1.status_code, r2.status_code)))
    ck("ND W2: with no projection there is no timed status read, so a hand-built lineup is refused (422, the "
       "availability gate naming each player) until the owner confirms its players; confirmed, it validates and "
       "exports; a player twice is refused (422)",
       r3a.status_code == 422 and "availability" in json.dumps(j3a.get("results"))
       and r3.status_code == 200 and j3["ok"] and j3["csv"].startswith("PG,SG,SF,PF,C,G,F,UTIL")
       and r4.status_code == 422 and not j4["ok"], str((j3a.get("error"), j4))[:300])
    ck("ND W3: with a projection model the build route returns lineups and their upload ids; those ids validate "
       "against the same file and export; a signature from another file is refused (409); more lineups than the "
       "server builds is refused (400)",
       r5.status_code == 200 and len(j5["lineups"]) == 2 and r6.status_code == 200 and j6["ok"]
       and j6["csv"].count("\n") == 3 and r7.status_code == 409 and r8.status_code == 400,
       str((r5.status_code, r6.status_code, r7.status_code, r8.status_code)))
    ck("ND W4: the pool route serves DraftKings' draftables as DraftKings' own file text",
       r9.status_code == 200 and r9.get_json()["csv"].lstrip("\ufeff").splitlines()
       == _read(_FIX, "DKSalaries_157733.csv").lstrip("\ufeff").splitlines())


def _hand_slate(N):
    """(text, ids): a generated classic file dated 2099 and a legal lineup of its cheapest eligible players."""
    for seed in range(50):
        text, _proj = _gen_slate(random.Random(2099 + seed), 40, 3, year=2099)
        s = N.parse_csv(text)
        ids = []
        for slot in N.CLASSIC_SLOTS:
            p = next((p for p in sorted(s["players"], key=lambda p: (p["salary"], p["id"]))
                      if slot in p["slots"] and p["id"] not in ids), None)
            if p is None:
                break
            ids.append(p["id"])
        if len(ids) == 8 and N.validate(s, [ids])["ok"]:
            return text, ids
    raise AssertionError("no hand lineup in 50 generated slates")


# ---- AVAILABILITY (nba_availability) -----------------------------------------------------------------------------
_SPECIAL = {0: "out", 1: "doubtful", 2: "questionable", 3: "unknown", 4: "stale", 5: "no read time", 6: "probable",
            7: "DraftKings OUT", 8: "DraftKings Q"}


def _av_slate(N, read_at):
    """A 2099 classic file whose first nine players carry every status nba_availability distinguishes, each a $3,000
    player projected 60 points above his salary (the optimizer wants every one), the rest not listed on fresh reads."""
    text, proj = _gen_slate(random.Random(4242), 36, 3, year=2099, dk_status={7: "OUT", 8: "Q"})
    lines = text.splitlines()
    for i in range(9):                                   # the specials cost $3,000 (column 5)
        cells = lines[1 + i].split(",")
        cells[5] = "3000"
        lines[1 + i] = ",".join(cells)
    text = "\n".join(lines) + "\n"
    rec = {0: {"value": "out", "level": "out", "espn": "Out", "source": "ESPN injury report", "read_ts": read_at},
           1: {"value": "questionable", "level": "doubtful", "espn": "Doubtful", "source": "ESPN injury report",
               "read_ts": read_at},
           2: {"value": "questionable", "level": "questionable", "espn": "Questionable",
               "source": "ESPN injury report", "read_ts": read_at},
           3: {"value": "unknown", "level": "unknown", "source": "the board's report for his game was not read",
               "read_ts": None},
           4: dict(_fresh(read_at - 7200)),
           5: {"value": "active", "level": "active", "source": "ESPN injury report (not listed)"},
           6: {"value": "active", "level": "probable", "espn": "Probable", "source": "ESPN injury report",
               "read_ts": read_at}}
    for i, x in enumerate(proj["players"]):
        x["status"] = dict(rec.get(i, _fresh(read_at)))
        if i < 9:
            m = 60.0 + 15.0
            x["fp"] = {"mean": m, "median": m, "p10": m * 0.5, "p25": m * 0.7, "p75": m * 1.2, "p90": m * 1.4,
                       "p95": m * 1.5, "sd": 5.0}
    return text, proj


def _av_checks(ck, N):
    import nba_availability as AV
    probe = N.parse_csv(_av_slate(N, 0)[0])
    t0 = probe["first_start_ts"] - 7200                  # two hours before the 2099 slate's first tip
    text, proj = _av_slate(N, t0 - 60)
    s = N.parse_csv(text)
    J = N.join_projections(s, proj)
    P = s["players"]
    gates = N.gate_pool(s, J, now=t0)
    want = {0: "blocked", 1: "confirm", 2: "confirm", 3: "confirm", 4: "confirm", 5: "confirm", 6: "ok",
            7: "blocked", 8: "confirm"}
    same = all(gates[pid]["decision"] == AV.gate(N.status_record(P[pid], J), now=t0)["decision"] for pid in gates)
    rest_ok = all(gates[pid]["decision"] == "ok" for pid in range(9, len(P)))
    ck("ND AV1: every player's gate IS nba_availability's (filter_pool / gate on the status record): OUT and "
       "DraftKings' OUT blocked; doubtful, questionable, unknown, stale (read 2 h before), no read time and "
       "DraftKings' Q held for a confirmation; probable and the fresh 'not listed' in",
       same and rest_ok and all(gates[i]["decision"] == d for i, d in want.items()),
       json.dumps({_SPECIAL[i]: gates[i]["decision"] for i in want}))
    specials = set(range(9))
    held = {1, 2, 3, 4, 5, 8}
    b0 = N.build(s, J, {"n": 3}, now=t0)
    conf_all = [P[i]["id"] for i in range(9)]
    b1 = N.build(s, J, {"n": 3, "confirmed": conf_all}, now=t0)
    in0 = set().union(*[{x["pid"] for x in lu["lineup"]} for lu in b0["lineups"]])
    in1 = set().union(*[{x["pid"] for x in lu["lineup"]} for lu in b1["lineups"]])
    ck("ND AV2: filter_pool before the search -- with every special projected 75 points at $3,000, an unconfirmed "
       "build holds none of the held or blocked players (the probable one is in); with all nine 'confirmed', the held "
       "ones enter and OUT -- the board's or DraftKings' -- still never does (no override)",
       len(b0["lineups"]) == 3 and not (in0 & (specials - {6})) and 6 in in0
       and len(b1["lineups"]) == 3 and not (in1 & {0, 7}) and len(in1 & held) >= 4
       and b0["availability"]["needs_confirmation"] >= 6 and b0["availability"]["gate"] == "nba_availability.filter_pool",
       str((sorted(in0 & specials), sorted(in1 & specials))))
    lu1 = next(lu for lu in b1["lineups"] if any(x["pid"] in held for x in lu["lineup"]))
    ids1 = N.lineup_ids(lu1)
    used_held = [P[x["pid"]]["id"] for x in lu1["lineup"] if x["pid"] in held]
    e_none = N.export_csv(text, [ids1], now=t0, proj_joined=J)
    e_conf = N.export_csv(text, [ids1], now=t0, proj_joined=J, confirmed=used_held)
    # the board's OUT player swapped into a legal slot (he costs $3,000, so the cap holds)
    k = next(k for k, slot in enumerate(N.CLASSIC_SLOTS) if slot in P[0]["slots"] and P[0]["id"] not in ids1)
    with_out = list(ids1)
    with_out[k] = P[0]["id"]
    e_out = N.export_csv(text, [with_out], now=t0, proj_joined=J, confirmed=conf_all)
    later = P[0]["start_ts"] + 60                        # his game has tipped: an entered lineup's history
    # the lineup's other players confirmed, so only an OUT verdict on the started man could stop it
    e_hist = N.validate(s, [with_out], now=later, gate={"proj": J, "confirmed": with_out})
    ck("ND AV3: check_lineup before every export -- a lineup holding a held player is refused ('availability', "
       "naming him) until the owner confirms him; OUT is refused even confirmed; a player whose game has started is "
       "history and is not re-gated",
       not e_none["ok"] and "availability" in e_none["error"] and e_conf["ok"]
       and not e_out["ok"] and "availability" in e_out["error"] and P[0]["name"] in e_out["error"]
       and not any("availability" in x for x in e_hist["results"][0]["errors"]),
       str((e_none.get("error"), e_out.get("error"), e_hist["results"][0]["errors"]))[:400])
    # late swap: the open slots pass the gate; started players are not re-gated
    starts = sorted({g["start_ts"] for g in s["games"].values()})
    t1 = starts[0] + 60
    Jl = N.join_projections(s, _restamp(proj, t1 - 60))
    for i, x in enumerate(_av_slate(N, t1 - 60)[1]["players"][:9]):      # keep the specials' own records
        Jl["statuses"][i] = N._status_rec_of(x)
    cur = N.lineup_ids(b0["lineups"][0])
    sw0 = N.late_swap(s, Jl, cur, now=t1)
    sw1 = N.late_swap(s, Jl, cur, settings={"confirmed": conf_all}, now=t1)
    live_held = {i for i in held if P[i]["start_ts"] > t1}
    got0 = {x["pid"] for x in (sw0.get("lineup") or {}).get("lineup", [])}
    got1 = {x["pid"] for x in (sw1.get("lineup") or {}).get("lineup", [])}
    ck("ND AV4: late swap gates who comes IN -- unconfirmed, no held or blocked player enters the open slots even at "
       "75 points for $3,000; confirmed, the held players of games not yet started do; OUT never",
       not sw0.get("error") and not (got0 & (specials - {6}) - {N._pid_of(s, x) for x in cur})
       and not sw1.get("error") and (not live_held or got1 & live_held) and not (got1 & {0, 7}),
       str((sw0.get("error"), sw1.get("error"), sorted(got0 & specials), sorted(got1 & specials), sorted(live_held))))
    src = _read(_ROOT, "nba_dfs.py")
    body = lambda fn: src[src.index(f"\ndef {fn}("):src.index("\ndef ", src.index(f"\ndef {fn}(") + 5)]
    ck("ND AV5: the gates are wired where they must be -- gate_pool runs nba_availability.filter_pool; build and "
       "late swap take their candidates from it; validate runs nba_availability.check_lineup; export ALWAYS passes "
       "a gate; the slate route shows it; no group switch remains",
       "AV.filter_pool(" in body("gate_pool") and "gate_pool(" in body("build") and "gate_pool(" in body("late_swap")
       and "AV.check_lineup(" in body("validate") and 'gate={"proj": proj_joined' in body("export_csv")
       and "_gate_word(g)" in body("_rows_for") and "import nba_availability as AV" in src
       and '"questionable"' not in body("_rows_for"))
    none = N.gate_pool(N.parse_csv(_read(_FIX, "DKSalaries_157582.csv")), None, now=t0)
    ck("ND AV6: no projection means no timed read: every player waits for a confirmation, DraftKings' OUT is blocked",
       all(g["decision"] in ("confirm", "blocked") for g in none.values())
       and any(g["decision"] == "blocked" for g in none.values()))


def _screen_checks(ck, N):
    js = _read(_ROOT, "static", "nbadfs.js")
    html = _read(_ROOT, "templates", "index.html")
    app_js = _read(_ROOT, "static", "app.js")
    css = _read(_ROOT, "static", "style.css")
    # a bare field in a MARKUP line (one that builds HTML); plain-text messages are escaped where they are drawn
    bare = [m for ln in js.splitlines() if "<" in ln and "${" in ln
            for m in re.findall(r"\$\{(?:[a-zA-Z_.]+\.)?(?:name|team|opp|game|status|id|why|error|note|flags|"
                                r"source|msg|slot|positions)\}", ln)]
    ck("ND S1: the screen: mounted on the NBA tab and opened from initNBA, its script included, no inline handlers, "
       "every name, team, status and message escaped (no bare field in the markup)",
       'id="nbaDfs"' in html and "/static/nbadfs.js?v={{ v }}" in html
       and 'if (typeof nbaDfsShow === "function") nbaDfsShow($("nbaDfs"));' in app_js
       and not re.search(r"\son[a-z]+=", js) and "_ndEsc(" in js and not bare, str(bare[:5]))
    ck("ND S2: the screen says what it is not: DraftKings' AvgPointsPerGame labelled a historical average, ownership "
       "'not modelled yet', projections unavailable said in words, simulated figures labelled simulated, a lineup "
       "not proven optimal said so; times in Mountain time",
       "historical" in js and "not modelled yet" in js and "Projections unavailable: ${_ndEsc(pj.why" in js
       and "Simulated (" in js
       and "not proven optimal" in js.lower() and "America/Denver" in js and "MT" in js)
    ck("ND S4: the screen confirms players ONE BY ONE (a Confirm toggle on each held player, in the pool and in a "
       "lineup) and sends the confirmations with every build, check, export and late swap; it offers no group "
       "'allow questionable' switch",
       js.count('data-nd="confirm"') >= 2 and "s.confirmed = _ND.confirmed.slice();" in js
       and js.count("confirmed: _ND.confirmed.slice()") >= 2 and 'data-ndset="questionable"' not in js
       and "allow" not in js.lower().replace("allowed", "").replace("allows", ""))
    ck("ND S3: mobile first: the pool table scrolls inside its own box (never the page), the controls wrap",
       ".nd-scroll {" in css and "overflow-x: auto" in css[css.index(".nd-scroll {"):css.index(".nd-scroll {") + 200]
       and ".nd-ctl {" in css and "flex-wrap: wrap" in css[css.index(".nd-ctl {"):css.index(".nd-ctl {") + 200])


# ---- THE SERVER'S LIMITS (the review of 99003c0) -------------------------------------------------------------------
def _mutant(N, drop):
    """A copy of _dominated with the two lines `drop` (the condition and its `continue`) removed, compiled in the
    module's own namespace -- the mutation the review ran."""
    import inspect
    src = inspect.getsource(N._dominated)
    lines = src.splitlines(True)
    at = [i for i, ln in enumerate(lines) if ln.strip() == drop]
    assert len(at) == 1 and lines[at[0] + 1].strip() == "continue", drop
    del lines[at[0]:at[0] + 2]
    ns = dict(vars(N))
    exec("".join(lines), ns)
    return ns["_dominated"]


def _with_dominated(N, fn, P):
    saved = N._dominated
    N._dominated = fn
    try:
        return N.solve(P)
    finally:
        N._dominated = saved


_GAME_RULE = "if P.min_games >= 2 and len(games) == 1 and p.game not in games:"
_TEAM_RULE = "if P.min_teams >= 2 and len(teams) == 1 and p.team not in teams:"


def _dominance_checks(ck, N):
    # classic: game G1 holds the whole field; G2 holds one man, p (PG only, dearer and worse than three G1 point
    # guards). Every lineup needs two games, so p is in EVERY legal lineup -- his only dominators all sit in G1.
    R = N._Row
    pg, sg, sf, pf, c = (_slots_of(N, (x,)) for x in ("PG", "SG", "SF", "PF", "C"))
    rows, k = [], 0
    for slots, n in ((pg, 3), (sg, 2), (sf, 2), (pf, 2), (c, 2)):
        for _ in range(n):
            rows.append(R(k, k, slots, 5000, 40.0, "AAA" if k % 2 else "BBB", "G1", False, False, 0, "classic", k))
            k += 1
    p = R(k, k, pg, 6000, 10.0, "CCC", "G2", False, False, 0, "classic", k)
    rows.append(p)
    P = N.Problem(rows, N.CLASSIC_SLOTS, cap=50000, min_games=2, time_s=30)
    real = N.solve(P)
    bf = _bf(rows, N.CLASSIC_SLOTS, 50000, min_games=2)
    mut = _with_dominated(N, _mutant(N, _GAME_RULE), P)
    real_ok = bool(real and real["proven"] and abs(real["value"] - bf[0]) < 1e-9 and p.pid in {r.pid for r in real["rows"]})
    ck("ND D1: dominance's GAME condition is load-bearing: a pool whose second game holds one man, every dominator of "
       "his in the first game -- the solver keeps him (the brute-force optimum, 290, holds him); the same search with "
       "that one condition removed from _dominated drops him and finds no lineup (or a worse one)",
       real_ok and bf[0] == 290.0 and (mut is None or not mut.get("rows") or mut["value"] < bf[0] - 1e-9),
       str((real and real["value"], bf and bf[0], mut and mut.get("value"))))
    # showdown: team T1 holds seven men, T2 one, p (dearer and worse at UTIL and at CPT than all seven): both teams
    # are needed, so p is in every legal lineup
    rows = []
    for i in range(7):
        rows.append(R(2 * i, i, frozenset(("UTIL",)), 5000, 40.0, "T1", "G0", False, False, 0, "UTIL", 2 * i))
        rows.append(R(2 * i + 1, i, frozenset(("CPT",)), 7500, 60.0, "T1", "G0", False, False, 0, "CPT", 2 * i + 1))
    rows.append(R(14, 7, frozenset(("UTIL",)), 6000, 10.0, "T2", "G0", False, False, 0, "UTIL", 14))
    rows.append(R(15, 7, frozenset(("CPT",)), 9000, 15.0, "T2", "G0", False, False, 0, "CPT", 15))
    P = N.Problem(rows, N.SHOWDOWN_SLOTS, cap=50000, min_games=0, time_s=30)
    real = N.solve(P)
    best = None
    for cpt in range(8):
        cr = rows[2 * cpt + 1]
        for five in itertools.combinations([rows[2 * j] for j in range(8) if j != cpt], 5):
            if cr.sal + sum(r.sal for r in five) > 50000 or len({cr.team} | {r.team for r in five}) < 2:
                continue
            v = cr.val + sum(r.val for r in five)
            best = v if best is None or v > best else best
    mut = _with_dominated(N, _mutant(N, _TEAM_RULE), P)
    ck("ND D2: dominance's TEAM condition is load-bearing in showdown: one man on the second team, every dominator "
       "(at UTIL and at CPT) on the first -- the solver keeps him (the brute-force optimum, 230); without that "
       "condition the search drops him and finds no lineup (or a worse one)",
       bool(real and real["proven"] and abs(real["value"] - best) < 1e-9 and 7 in {r.pid for r in real["rows"]})
       and best == 230.0 and (mut is None or not mut.get("rows") or mut["value"] < best - 1e-9),
       str((real and real["value"], best, mut and mut.get("value"))))


def _limit_checks(ck, N):
    import app as A
    text = _read(_FIX, "DKSalaries_157582.csv")
    slate = N.parse_csv(text)
    now = 1796256000 + 600            # 7:10 PM ET on the fixture's night: the 7:00 games have tipped
    J = N.join_projections(slate, _synth(slate, 51, read_ts=now - 60))
    lu = None
    for seed in range(40):
        b = N.build(slate, N.join_projections(slate, _synth(slate, 100 + seed)), {"n": 1, "team_max": 2})["lineups"][0]
        if 2 <= sum(x["game"] in {"DEN@PHI", "MEM@DET"} for x in b["lineup"]) <= 5:
            lu = b
            break
    ids = N.lineup_ids(lu)
    seen = []
    real_solve = N.solve

    def spy(P):
        seen.append(P.time_s)
        return real_solve(P)
    saved_pc = os.environ.pop("VIGIL_PC_WORKER", None)
    try:
        N.solve = spy
        r_srv = N.late_swap(slate, J, ids, settings={"time_s": 60}, now=now)
        srv = list(seen)
        del seen[:]
        b_srv = N.build(slate, J, {"n": 1, "time_s": 60}, now=now)
        srv_b = list(seen)
        del seen[:]
        os.environ["VIGIL_PC_WORKER"] = "1"
        N.late_swap(slate, J, ids, settings={"time_s": 60}, now=now)
        pc = list(seen)
    finally:
        N.solve = real_solve
        os.environ.pop("VIGIL_PC_WORKER", None)
        if saved_pc is not None:
            os.environ["VIGIL_PC_WORKER"] = saved_pc
    ck(f"ND T1: no request runs a search past SOLVE_TIME_S ({N.SOLVE_TIME_S:g} s) on the server: a late swap asking "
       "time_s 60 searches at most 4 s a solve, a build likewise; on the PC (VIGIL_PC_WORKER) the owner's 60 stands",
       lu is not None and srv and max(srv) <= N.SOLVE_TIME_S and srv_b and max(srv_b) <= N.SOLVE_TIME_S
       and pc and max(pc) == 60 and not r_srv.get("error") and b_srv["lineups"],
       str((srv, srv_b, pc, r_srv.get("error"))))
    # one search a process: a second is told busy at once, never queued
    c = A.app.test_client()
    tok = {"X-Sim-Token": "guard-token"}
    saved_tok, saved_mod = A._SIM_TOKEN, sys.modules.get("nba_dfs_proj", "missing")
    A._SIM_TOKEN = "guard-token"
    stub = types.ModuleType("nba_dfs_proj")
    stub.build = lambda players, game_date=None, simulate=False: _synth(slate, 61)
    held = N._SEARCH.acquire(blocking=False)
    t0 = time.time()
    try:
        sys.modules["nba_dfs_proj"] = stub
        N._PROJ_CACHE.clear()
        busy = []
        for fn, a in ((N.build, (slate, J, {"n": 1})), (N.late_swap, (slate, J, ids, {}, now))):
            try:
                fn(*a)
                busy.append(False)
            except N.Busy:
                busy.append(True)
        rb = c.post("/api/nba/dfs/build", json={"csv": text, "settings": {"n": 1}}, headers=tok)
        rl = c.post("/api/nba/dfs/lateswap", json={"csv": text, "lineup": ids}, headers=tok)
        waited = time.time() - t0
    finally:
        if held:
            N._SEARCH.release()
        A._SIM_TOKEN = saved_tok
        if saved_mod == "missing":
            sys.modules.pop("nba_dfs_proj", None)
        else:
            sys.modules["nba_dfs_proj"] = saved_mod
        N._PROJ_CACHE.clear()
    after = N.build(slate, J, {"n": 1}, now=now)          # the fixture night's clock, never the day it runs
    ck("ND T2: one lineup search a process (nba_dfs._SEARCH, never waited on): while one runs, build and late swap "
       "raise Busy and the build and late-swap routes answer 429 'busy, try again' at once; released, the next build "
       "runs",
       held and busy == [True, True] and rb.status_code == 429 and rb.get_json().get("busy") is True
       and "busy, try again" in rb.get_json().get("error", "") and rl.status_code == 429 and waited < 5
       and after["lineups"] and not N._SEARCH.locked(), str((busy, rb.status_code, rl.status_code, waited)))
    src = _read(_ROOT, "app.py")
    bodies = {}
    for name in ("pool", "slate", "build", "validate", "lateswap"):
        i = src.index(f"\ndef api_nba_dfs_{name}(")
        bodies[name] = src[i:src.index("\n@app.route", i)]
    ck("ND T3: every NBA DFS route is behind the dfs tier (_locked(\"dfs\")), the slate and validate routes "
       "included", all('_locked("dfs")' in b for b in bodies.values()),
       str([k for k, b in bodies.items() if '_locked("dfs")' not in b]))


def _server_read_checks(ck, N):
    import array
    import gc
    import tracemalloc
    slate = N.parse_csv(_read(_FIX, "DKSalaries_157582.csv"))
    calls = []

    def computes(players, game_date=None):
        calls.append("computes")
        return _synth(slate, 1)

    def b_simulate(players, game_date=None, simulate=True):
        calls.append(("simulate", simulate))
        return _synth(slate, 2)

    def b_read_only(players, game_date=None, read_only=False):
        calls.append(("read_only", read_only))
        return _synth(slate, 3)

    def reader(players, game_date=None):
        calls.append("read")
        return _synth(slate, 4)
    saved_pc = os.environ.pop("VIGIL_PC_WORKER", None)
    try:
        j_refused = N.load_projections(slate, builder=computes)
        j_sim = N.load_projections(slate, builder=b_simulate)
        j_ro = N.load_projections(slate, builder=b_read_only)
        j_rd = N.load_projections(slate, builder=computes, reader=reader)
        srv_calls = list(calls)
        del calls[:]
        os.environ["VIGIL_PC_WORKER"] = "1"
        j_pc = N.load_projections(slate, builder=computes)
        pc_calls = list(calls)
    finally:
        os.environ.pop("VIGIL_PC_WORKER", None)
        if saved_pc is not None:
            os.environ["VIGIL_PC_WORKER"] = saved_pc
    ck("ND M1: on the server a projection is only READ -- a build() that can promise nothing (no simulate, no "
       "read_only) is refused and never called; build(simulate=...) is called with simulate=False, "
       "build(read_only=...) with read_only=True, and a read() is preferred to any build; on the PC build() runs",
       not j_refused["available"] and "only READS" in j_refused["why"]
       and srv_calls == [("simulate", False), ("read_only", True), "read"]
       and j_sim["available"] and j_ro["available"] and j_rd["available"]
       and pc_calls == ["computes"] and j_pc["available"], str((srv_calls, pc_calls, j_refused.get("why"))))

    # the worlds: COPIES, float32, at most WORLDS_SERVER_MAX a player on the server
    def with_worlds(n_w, holes=()):
        out = _synth(slate, 5)
        out["worlds"] = [None if i in holes else [float(i % 97) + 0.25 + (k % 13) for k in range(n_w)]
                         for i in range(len(out["players"]))]
        return out
    saved_pc = os.environ.pop("VIGIL_PC_WORKER", None)
    try:
        src = with_worlds(3000, holes={0, 5})
        J = N.join_projections(slate, src)
        first = J["worlds"][1][0] if J["worlds"] and 1 in J["worlds"] else None
        src["worlds"][1][0] = -999.0                       # the builder's own list changes after the join
        os.environ["VIGIL_PC_WORKER"] = "1"
        Jpc = N.join_projections(slate, with_worlds(3000))
    finally:
        os.environ.pop("VIGIL_PC_WORKER", None)
        if saved_pc is not None:
            os.environ["VIGIL_PC_WORKER"] = saved_pc
    ws = J["worlds"] or {}
    ck(f"ND M2: on the server a projection's worlds are kept to WORLDS_SERVER_MAX ({N.WORLDS_SERVER_MAX:,}) a player "
       "as float32 COPIES (array('f'): the builder's list changed afterwards leaves them as they were); a man the "
       "model gives no worlds (None) has none and the rest keep theirs; on the PC all 3,000 are kept",
       J["n_worlds"] == N.WORLDS_SERVER_MAX and J["worlds_given"] == 3000
       and all(isinstance(w, array.array) and w.typecode == "f" and len(w) == N.WORLDS_SERVER_MAX for w in ws.values())
       and 0 not in ws and 5 not in ws and len(ws) == 316 and J["counts"]["with_worlds"] == 316
       and first == ws[1][0] and ws[1][0] != -999.0
       and Jpc["n_worlds"] == 3000 and all(len(w) == 3000 for w in Jpc["worlds"].values()),
       str((J["n_worlds"], J.get("worlds_given"), len(ws))))

    # measured: what a joined projection RETAINS once the builder's answer is gone (250 players x 10,000 worlds)
    def retained(pc):
        saved = os.environ.pop("VIGIL_PC_WORKER", None)
        if pc:
            os.environ["VIGIL_PC_WORKER"] = "1"
        try:
            sub = dict(slate, players=slate["players"][:250])
            gc.collect()
            tracemalloc.start()
            out = _synth(sub, 6)
            out["worlds"] = [[float(i) + k * 0.001 for k in range(10000)] for i in range(250)]
            built = tracemalloc.get_traced_memory()[0]
            J = N.join_projections(sub, out)
            del out
            gc.collect()
            kept = tracemalloc.get_traced_memory()[0]
            tracemalloc.stop()
            return built / 1e6, kept / 1e6, J["n_worlds"]
        finally:
            os.environ.pop("VIGIL_PC_WORKER", None)
            if saved is not None:
                os.environ["VIGIL_PC_WORKER"] = saved
    b_srv, k_srv, n_srv = retained(False)
    b_pc, k_pc, n_pc = retained(True)
    ck(f"ND M3: measured (tracemalloc, 250 players x 10,000 worlds): the builder's lists take {b_srv:.0f} MB; once "
       f"they are gone the server's joined projection keeps {k_srv:.1f} MB ({n_srv:,} float32 worlds a player), the "
       f"PC's {k_pc:.1f} MB (all {n_pc:,}) -- a reference to the builder's lists would have kept all {b_srv:.0f}",
       n_srv == 2000 and n_pc == 10000 and b_srv > 60 and k_srv < 4 and k_pc < 14, str((b_srv, k_srv, b_pc, k_pc)))


# ---- THE REAL PROJECTION (nba_dfs_proj's read-only web path on a fixture store) -----------------------------------
def _proj_fixture_csv(N, G):
    """A DraftKings-shaped classic file for the projection audit's synthetic league (DDD @ AAA, CCC @ BBB on its
    date, 2024-11-16; six men a team, every position) plus a debut the board does not carry."""
    head = "Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame,Status\n"
    gi = {"AAA": "DDD@AAA 11/16/2024 07:00PM ET", "DDD": "DDD@AAA 11/16/2024 07:00PM ET",
          "BBB": "CCC@BBB 11/16/2024 07:30PM ET", "CCC": "CCC@BBB 11/16/2024 07:30PM ET"}
    order = ("PG", "SG", "SF", "PF", "C", "F", "G", "UTIL")
    classes = [("PG",), ("SG",), ("SF",), ("PF",), ("C",), ("PG", "SG")]
    lines, k = [head], 0
    for i, team in enumerate(("AAA", "BBB", "CCC", "DDD")):
        for j in range(6):
            pid, uid = 1000 + 10 * i + j, 70000 + k
            k += 1
            rp = "/".join(x for x in order if x in _slots_of(N, classes[j]))
            lines.append(f"{'/'.join(classes[j])},{G._nm(pid)} ({uid}),{G._nm(pid)},{uid},{rp},{4000 + 500 * (5 - j)},"
                         f"{gi[team]},{team},20.0,\n")
    lines.append(f"C,Nobody Atall (79999),Nobody Atall,79999,C/UTIL,3000,{gi['AAA']},AAA,0,\n")
    return "".join(lines)


def _real_proj_checks(ck, N):
    import array
    import copy
    import inspect
    import shutil
    import tempfile
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import app as A
    import boardshare
    import matchups
    import nba_dfs_proj as X
    import nba_matchup as NM
    import guards_auto_nba_projection as G
    saved = (NM._PARAMS, boardshare._DIR, N.WORLDS_SERVER_MAX, os.environ.pop("VIGIL_PC_WORKER", None), A._SIM_TOKEN)
    saved_fns = (X.simulate, NM.load_book, NM.dfs_projections, X.build)
    tmp = tempfile.mkdtemp(prefix="nbadfs_core_guard_")
    boom, seen = [], {}
    try:
        P = G._params()
        NM._PARAMS = P
        boardshare._DIR = os.path.join(tmp, "boards")
        now = time.time()
        state, entries = G._state(P), G._league()
        st = {1000: G._st("out", "Out", "AAA", now - 60), 1003: G._st("doubtful", "Doubtful", "AAA", now - 60)}
        b = NM.board(G.DATE, games=G._games(now), statuses=st, state=state, with_market=False, min_minutes=18.0)
        matchups.publish("nba", G.DATE, b)
        pre = X.precompute(G.DATE, n_worlds=300, state=state, entries=entries, now=now)
        text = _proj_fixture_csv(N, G)
        slate = N.parse_csv(text)
        real_build = X.build

        def _no(*a, **k):
            boom.append(1)
            raise AssertionError("the web path simulated or loaded the book")

        def spy(*a, **kw):
            seen.update(args=len(a), kw=sorted(kw), date=kw.get("game_date"), simulate=kw.get("simulate"))
            seen["out"] = real_build(*a, **kw)
            return seen["out"]
        spy.__signature__ = inspect.signature(real_build)
        X.simulate, NM.load_book, NM.dfs_projections, X.build = _no, _no, _no, spy
        N.WORLDS_SERVER_MAX = 250                      # under the store's 300, so the server's cap bites
        N._PROJ_CACHE.clear()
        J = N.load_projections(slate)                  # no builder given: the module itself, as the routes call it
        A._SIM_TOKEN = "guard-token"
        rs = A.app.test_client().post("/api/nba/dfs/slate", json={"csv": text}, headers={"X-Sim-Token": "guard-token"})
        X.simulate, NM.load_book, NM.dfs_projections, X.build = saved_fns
        out = seen.get("out") or {}
        rows = out.get("players") or []
        W = out.get("worlds") or []
        pid_of = {p["id"]: p["pid"] for p in slate["players"]}
        by_name = {p["name"]: p["pid"] for p in slate["players"]}
        proj_rows = [(j, r) for j, r in enumerate(rows) if r.get("fp")]
        ids_ok = bool(proj_rows) and all(pid_of.get(str(r["dk_id"])) in J["players"] for _j, r in proj_rows)
        # by name + team alone: the same answer with every upload id stripped
        bare = copy.deepcopy(out)
        for r in bare["players"]:
            r["dk_id"], r["cpt_id"] = None, None
        Jn = N.join_projections(slate, bare)
        names_ok = (set(Jn["players"]) == set(J["players"])
                    and all(Jn["players"][k]["fp"] == J["players"][k]["fp"] for k in J["players"]))
        # worlds: the store's None rows (OUT, the debut) have none; every projected man the store holds keeps ALL
        # the store's worlds as its quarter-point int16 array, uncopied (2026-12-05: 50,000 worlds; the float cap
        # -- 250 here -- binds only float lists); one projected man's worlds removed (the shape of a man the store
        # lacks, projected off the canonical record) leaves him without and the rest with theirs
        ws = J["worlds"] or {}
        none_rows = [j for j, w in enumerate(W) if w is None]
        w_ok = (none_rows and J["n_worlds"] == pre.get("n_worlds", 300) == J["worlds_given"]
                and all(ws[pid_of[str(r["dk_id"])]] is W[j] and W[j].typecode in ("h", "i")
                        for j, r in proj_rows if W[j] is not None)
                and all(pid_of[str(rows[j]["dk_id"])] not in ws for j in none_rows))
        holed = copy.deepcopy(out)
        hj = proj_rows[0][0]
        holed["worlds"][hj] = None
        Jh = N.join_projections(slate, holed)
        w_ok = w_ok and pid_of[str(rows[hj]["dk_id"])] not in Jh["worlds"] and len(Jh["worlds"]) == len(ws) - 1
        # the canonical status records pass through unchanged, and the gate reads them
        st_ok = all(J["statuses"][pid_of[str(r["dk_id"])]] == {k: r["status"][k] for k in N._REC_KEYS
                                                                if k in r["status"]} for r in rows
                    if isinstance(r.get("status"), dict) and str(r.get("dk_id")) in pid_of)
        gates = N.gate_pool(slate, J)
        g_out, g_dbt = gates[by_name[G._nm(1000)]], gates[by_name[G._nm(1003)]]
        g_ok = gates[by_name[G._nm(1001)]]
        gate_ok = (g_out["decision"] == "blocked" and g_dbt["decision"] == "confirm" and g_ok["decision"] == "ok"
                   and g_ok["read_ts"] == rows[[r["name"] for r in rows].index(G._nm(1001))]["status"]["read_ts"])
        # the flags, as the module wrote them; minutes_fill_far is the team's fill, never a role doubt
        fl_ok = all(J["players"][pid_of[str(r["dk_id"])]]["flags"] == [str(f) for f in r["flags"]][:24]
                    for _j, r in proj_rows)
        fill_far = [r for _j, r in proj_rows if "minutes_fill_far" in r["flags"]]
        def role(r):
            """The rule as stated (uncertain_rotation's docstring), read off the module's own row."""
            m = r.get("minutes") or {}
            pp, p10 = m.get("p_play"), m.get("p10")
            p50 = m.get("p50") if m.get("p50") is not None else m.get("mean")
            return bool({"dnp_risk", "low_minutes", "returning"} & set(r["flags"])
                        or (pp is not None and pp < 0.8)
                        or (p10 is not None and p50 is not None and p50 >= 8 and p10 <= 0.5 * p50))
        role_ok = (not N.uncertain_rotation({"flags": ["minutes_fill_far"], "minutes": {}})
                   and N.uncertain_rotation({"flags": ["dnp_risk"], "minutes": {}})
                   and all(N.uncertain_rotation(J["players"][pid_of[str(r["dk_id"])]]) == role(r)
                           for _j, r in proj_rows))
        # the validation verdict and its caveats reach the card
        val = (out.get("meta") or {}).get("validation") or {}
        withcav = copy.deepcopy(out)
        withcav["meta"]["validation"] = dict(val, caveats=["the fill is measured to mis-deal a short-handed team",
                                                           "<b>escaped</b>"])
        Jc = N.join_projections(slate, withcav)
        js = _read(_ROOT, "static", "nbadfs.js")
        jv = (rs.get_json() or {}).get("projections", {}).get("meta", {}).get("validation") or {}
        val_ok = (J["meta"]["validation"]["label"] == val.get("label") and jv.get("label") == val.get("label")
                  and J["meta"]["validation"]["caveats"] == list(val.get("caveats") or [])
                  and Jc["meta"]["validation"]["caveats"] == withcav["meta"]["validation"]["caveats"]
                  and "_ndValidation(pm)" in js and "v.caveats" in js and "cav.join" in js)
        lu = N.build(slate, J, {"n": 1})
        sim = (lu["lineups"] or [{}])[0].get("simulated") or {}
        detail = {"date": seen.get("date"), "simulate": seen.get("simulate"), "boom": boom, "ids": ids_ok,
                  "names": names_ok, "worlds": w_ok, "none_rows": len(none_rows), "statuses": st_ok, "gate": gate_ok,
                  "flags": fl_ok, "fill_far": len(fill_far), "role": role_ok, "validation": val_ok,
                  "label": val.get("label"), "lineup": bool(lu["lineups"]), "sim_n": sim.get("n_worlds"),
                  "route": rs.status_code}
        ck("ND PJ1: the core on the REAL nba_dfs_proj.build (its read-only web path; a fixture store from its own "
           "precompute): called with the owner's Mountain-time board date and simulate=False, nothing simulated and no "
           "book loaded; every projected row joins by its upload id AND by name + team alone; the store's worlds are "
           "kept whole as its quarter-point int16 arrays (all 300 here; the float cap of 250 does not bind them), "
           "None rows (OUT, the debut, a man the "
           "store lacks) have none and the rest keep theirs; the canonical status records pass through unchanged and "
           "the gate reads them (Out blocked, Doubtful waits for a confirmation, a fresh read is ok with its read "
           "time); the module's flags pass through and minutes_fill_far is never a role doubt; the validation label "
           "and its caveats reach the slate route and the card; a lineup builds with its simulated spread",
           seen.get("date") == G.DATE == "2024-11-16" and seen.get("simulate") is False and not boom and ids_ok
           and names_ok and w_ok and st_ok and gate_ok and fl_ok and role_ok and val_ok and J["available"]
           and lu["lineups"] and sim.get("n_worlds") == 300 and sim.get("label") == "simulated" and rs.status_code == 200,
           str(detail)[:900])
    finally:
        X.simulate, NM.load_book, NM.dfs_projections, X.build = saved_fns
        NM._PARAMS, boardshare._DIR, N.WORLDS_SERVER_MAX = saved[0], saved[1], saved[2]
        if saved[3] is not None:
            os.environ["VIGIL_PC_WORKER"] = saved[3]
        A._SIM_TOKEN = saved[4]
        N._PROJ_CACHE.clear()
        shutil.rmtree(tmp, ignore_errors=True)


def run(ck):
    import shutil
    import tempfile
    import boardshare
    import nba_dfs as N
    # the slate route registers the file's pool for the injury watch (nba_dfs_live): every file this run writes goes
    # to a temporary boardshare directory, never the instance's
    saved_dir = boardshare._DIR
    tmp = tempfile.mkdtemp(prefix="nbadfs_guard_run_")
    boardshare._DIR = os.path.join(tmp, "boards")
    try:
        _run(ck, N)
    finally:
        boardshare._DIR = saved_dir
        shutil.rmtree(tmp, ignore_errors=True)


def _run(ck, N):
    _guarded(ck, "rules", _rules_checks, ck, N)
    _guarded(ck, "the salary file", _file_checks, ck, N)
    _guarded(ck, "exactness", _exact_checks, ck, N)
    _guarded(ck, "portfolios and settings", _portfolio_checks, ck, N)
    _guarded(ck, "the pool", _pool_checks, ck, N)
    _guarded(ck, "export", _export_checks, ck, N)
    _guarded(ck, "late swap", _lateswap_checks, ck, N)
    _guarded(ck, "availability", _av_checks, ck, N)
    _guarded(ck, "routes", _route_checks, ck, N)
    _guarded(ck, "screen", _screen_checks, ck, N)
    _guarded(ck, "dominance conditions", _dominance_checks, ck, N)
    _guarded(ck, "the server's limits", _limit_checks, ck, N)
    _guarded(ck, "server reads", _server_read_checks, ck, N)
    _guarded(ck, "the real projection", _real_proj_checks, ck, N)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    t0 = time.time()
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed ({time.time() - t0:.0f} s)")
    sys.exit(1 if FAIL else 0)
