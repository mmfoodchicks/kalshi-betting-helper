"""DraftKings NBA DFS: the salary file, the rules, an exact optimizer, portfolios, late swap, the upload CSV
(2026-12-02; the owner's priority 2).

Everything a lineup is checked against comes from DraftKings, read on 2026-12-02:

  * Game types (the lobby's own GameTypes list, www.draftkings.com/lobby/getcontests?sport=NBA): Classic is
    70 ("Create an 8-player lineup while staying under the $50,000 salary cap. Includes Late Swap."), Showdown
    Captain Mode is 81. The same lobby carried Tiers (73), Single Stat - Points (343), In-Game Showdown (H2)
    (112: the second HALF of a game, not the game a projection is for), Snake (188) and Snake Showdown (193):
    none takes a salary-cap lineup of the whole game, so dk._LINEUP_TYPES["nba"] lists 70 and 81 only.
  * The rules (api.draftkings.com/lineups/v1/gametypes/{70,81}/rules): Classic is eight slots in the order PG,
    SG, SF, PF, C, G, F, UTIL (lineupTemplate order 1-8), salary cap 50,000, players from at least TWO games and
    at least TWO teams (gameCount.minValue 2, teamCount.minValue 2), every player once (uniquePlayers), late swap
    allowed. Showdown Captain Mode is CPT ("Scores 1.5x Fantasy Points") plus five UTIL, cap 50,000, both teams
    (teamCount.minValue 2, error INVALID_TEAM_COUNT_SD), every player once, late swap NOT allowed.
  * Multi-position eligibility (the salary file and the draftables feed agree, checked on all 318 players of
    draft group 157582): a player's "Roster Position" lists every slot he may fill -- PG/G/UTIL,
    PG/SG/G/UTIL, SG/SF/F/G/UTIL, SF/PF/F/UTIL, PF/C/F/UTIL, C/UTIL, PG/SF/F/G/UTIL. A center is a C or a UTIL
    and never an F; DraftKings' column, not a rule of ours, decides.
  * The captain's price: each player is listed TWICE in a showdown file, a CPT row at 1.5x his UTIL salary
    (Jokic 19,200 / 12,800; Maxey 15,300 / 10,200 on DEN @ PHI 157733), each row with its OWN id. The CPT row's
    salary is read from the file, never computed.
  * The ids (DKSalaries.csv, www.draftkings.com/lineup/getavailableplayerscsv): the file's ID column is a
    draftable id -- a classic player's FIRST row in the draftables feed (every one of 318 checked), a showdown
    player's CPT row and UTIL row each their own. A lineup is uploaded by those ids (the "Name + ID" column is
    the name and that id), so the export carries exactly the file's ids and nothing else; dk.salaries_csv
    writes DraftKings' playerDkId instead (6 digits, not an upload id) and is not used here.
  * Game Info is "DEN@PHI 12/02/2026 07:00PM ET": Eastern, said so. The draftables feed carries UTC with a Z;
    csv_from_draftables writes it back in the file's own Eastern shape (dk._export_game), so a pool fetched from
    DraftKings and a file the owner downloads are the same text (a guard holds them equal row for row).

The pool IS the file: a player not in it does not exist, and every exported lineup is re-checked against the
ORIGINAL file -- ids, slots, salary, teams, games -- before a byte of CSV is written.

Availability is nba_availability's one gate (research/reports/nba_projection_audit.md section 4), applied to every
NEW lineup this module builds, edits, late-swaps or exports: filter_pool before any search, check_lineup before any
export. OUT never enters (no override); doubtful, questionable, unknown, stale (read over an hour ago) and
no-read-time players enter only when the owner confirms each by id; probable and active enter. The status a player
is gated on is the projection's canonical record (the board's ESPN read, its source and read time), made STRICTER --
never milder -- by DraftKings' own Status column (DraftKings OUT is out; its Q / GTD is questionable). With no
projection there is no timed read, so every player needs the owner's confirmation. Players whose games have started
are an entered lineup's history and are not re-gated (late swap cannot move them).

Projections come from nba_dfs_proj.build (another workstream; its return shape is the contract this module
reads -- `players` with dk_id, fp {mean, median, p10, p25, p75, p90, p95, sd}, minutes, status, starter, flags;
`worlds` players x n or None). Until it exists the module says projections are unavailable and builds nothing:
DraftKings' AvgPointsPerGame is shown as a HISTORICAL average and is never used as tonight's projection.

The optimizer (`solve`) is EXACT for the objective it is given: a branch and bound over the pool sorted by value,
bounded by a knapsack table (the best k players under the remaining salary, positions relaxed), with slot
legality an exact bipartite matching and every DraftKings rule checked at the leaf. Two exact reductions keep it
fast in pure Python: dominance (a player is dropped only when enough players who can fill every slot he can,
cost no more and score no less exist that one of them is always free to replace him -- see _dominated, which
also says which owner settings narrow it), and the table's suffix bound. A search that hits its time limit says
"not proven optimal" and keeps the best lineup it found; nothing claims optimality it did not prove. Guards
(tests/guards_auto_nba_dfs.py) hold it equal to a brute force over every subset on small random pools and to an
independent exhaustive search (no dominance, a value-only bound, another order) on real slates.

Objectives are LINEAR in the players, and named for what they are: mean (expected points), median, floor and
ceiling (the SUM of each player's quantile -- not the lineup's own quantile, which no sum gives; when the
projection carries simulated worlds the lineup's simulated distribution is reported beside it, labelled
simulated), and value (projected points per $1,000 of salary used: a ratio, solved exactly by Dinkelbach's
parametric method, each step an exact solve). Nothing here is called "+EV" or "top 1%": no field, ownership or
payout is modelled for NBA yet.
"""

import array
import collections
import csv
import hashlib
import io
import math
import os
import re
import threading
import time

import errlog
import nba_availability as AV

# ---- DraftKings' rules (sources in the module docstring) ------------------------------------------------------
CLASSIC_SLOTS = ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
SHOWDOWN_SLOTS = ("CPT", "UTIL", "UTIL", "UTIL", "UTIL", "UTIL")
CAP = 50000
CPT_MULT = 1.5
CLASSIC_MIN_GAMES = 2
MIN_TEAMS = 2
GAME_TYPES = {"classic": 70, "showdown": 81}
LATE_SWAP = {"classic": True, "showdown": False}
MAX_UPLOAD_ROWS = 500          # DraftKings' help: "you cannot exceed 500 lineups in a single CSV file"
# The roster slots a base position can fill (DraftKings' Roster Position column; used only to cross-check it).
_POS_SLOTS = {"PG": ("PG", "G", "UTIL"), "SG": ("SG", "G", "UTIL"), "SF": ("SF", "F", "UTIL"),
              "PF": ("PF", "F", "UTIL"), "C": ("C", "UTIL")}
# The draftables feed's rosterSlotId for each NBA slot (lineupTemplate of game types 70 and 81).
SLOT_IDS = {458: "PG", 459: "SG", 460: "SF", 461: "PF", 462: "C", 464: "G", 463: "F", 465: "UTIL",
            476: "CPT", 475: "UTIL"}
# A late-swap slot's flexibility: the later a player's game, the more flexible the slot he should hold, so a
# swap after the early games lock still has somewhere to go (UTIL takes anyone, G and F take a family).
_FLEX = {"UTIL": 3, "G": 2, "F": 2}

# Statuses. DraftKings' NBA glossary (gametype rules): Q (Questionable), O / OUT, GTD, PPD. Anything that is not
# healthy and not out is treated as QUESTIONABLE -- an unknown word must never read as healthy.
_HEALTHY = {"", "NONE", "ACTIVE", "HEALTHY", "AVAILABLE", "PROBABLE", "P"}
_OUT = {"OUT", "O", "IR", "INJ", "SUSP", "SUS", "SUSPENDED", "NA", "DNP", "INACTIVE", "PPD", "POSTPONED"}

HEADER = ["Position", "Name + ID", "Name", "ID", "Roster Position", "Salary", "Game Info", "TeamAbbrev",
          "AvgPointsPerGame", "Status", "Starting"]
_REQUIRED = ("Name", "ID", "Roster Position", "Salary", "Game Info", "TeamAbbrev")
_GAME_RE = re.compile(r"^\s*([A-Za-z0-9]{2,4})\s*@\s*([A-Za-z0-9]{2,4})\b(.*)$")
_WHEN_RE = re.compile(r"^\s*(\d{2})/(\d{2})/(\d{4})\s+(\d{1,2}):(\d{2})\s*([AP]M)\s*(?:ET|EST|EDT)?\s*$", re.I)

OBJECTIVES = ("mean", "median", "floor", "ceiling", "value")
# One lineup's search stops here and keeps the best lineup found (labelled "not proven optimal"); a portfolio has
# its own total budget. These are BACKSTOPS for a pathological request, never the expected time. Measured:
#   the guards (2026-12-02, DraftKings' 9-game main slate, 318 players / 275 healthy, synthetic projections): a
#   proven optimum in 0.04 s, a ten-entry portfolio with every cap 0.4 s;
#   the review (2026-12-02, a 220-player nine-game synthetic pool): one lineup mean 0.19 s, value 0.07 s; 20
#   lineups mean 0.77 s, ceiling 0.75 s -- all proven; process peak RSS 76 MB.
# The search runs in the web worker (pure Python, one core), so on the server no request may ask for more than
# SOLVE_TIME_S a search (_time_cap: a late swap's time_s of 60 stops at 4), and one search runs at a time in a
# process (_SEARCH: gunicorn runs 8 threads a worker; a second request is told "busy", never queued behind it).
SOLVE_TIME_S = 4.0
PORTFOLIO_TIME_S = 12.0
MAX_SERVER_LINEUPS = 20        # the server's web worker builds up to this many; more is the PC's work
# On the server a projection's simulated worlds are kept to this many a player, as float32 (array('f')): 250 players
# x 10,000 worlds as Python lists retained the builder's ~80 MB a slate in a cache of two slates a worker (the
# review's estimate, ~480 MB over three workers); 2,000 is 2 MB a slate. The worlds feed only the lineup's
# simulated spread, which is labelled with the count it used.
# Since 2026-12-05 the projections' own worlds come as INTEGER arrays of quarter points (nba_dfs_proj's store and the
# injury watch's recalculation, 50,000 worlds, int16: 100 KB a man): those are kept WHOLE and uncopied -- the cap
# below bounds only float lists, which no production path gives any more -- and an integer-typed array is always
# read as quarter points (x QUARTER).
WORLDS_SERVER_MAX = 2000
QUARTER = 0.25
_EPS = 1e-9


class SlateError(ValueError):
    """The file (or feed) is not a DraftKings NBA salary file this module can trust; the message says why."""


class Busy(RuntimeError):
    """Another search is running in this process; the caller says "busy, try again" (never waits behind it)."""


_SEARCH = threading.Lock()


def on_pc():
    """True on the owner's PC (pc_worker sets VIGIL_PC_WORKER): there a search and a projection build may run long."""
    return bool(os.environ.get("VIGIL_PC_WORKER"))


def _time_cap(t):
    """A search's time limit: the owner's on the PC, at most SOLVE_TIME_S on the server."""
    return t if on_pc() else min(t, SOLVE_TIME_S)


def _one_search(fn):
    """Runs `fn` holding this process's search lock, without waiting for it: Busy when another search holds it."""
    def run(*a, **kw):
        if not _SEARCH.acquire(blocking=False):
            raise Busy("another lineup search is running on this server process; try again in a moment")
        try:
            return fn(*a, **kw)
        finally:
            _SEARCH.release()
    run.__name__, run.__doc__, run.__wrapped__ = fn.__name__, fn.__doc__, fn
    return run


# ---- the salary file -------------------------------------------------------------------------------------------
def _game_ts(mo, dd, yy, hh, mi, ampm):
    import datetime
    import clock
    h = int(hh) % 12 + (12 if ampm.upper() == "PM" else 0)
    try:
        dt = datetime.datetime(int(yy), int(mo), int(dd), h, int(mi), tzinfo=clock.ET)
    except ValueError:
        return None
    return int(dt.timestamp())


def _status_class(s):
    s = (s or "").strip().upper()
    if s in _HEALTHY:
        return "ok"
    if s in _OUT:
        return "out"
    return "questionable"


def _starting(v):
    v = (v or "").strip().lower()
    if v in ("y", "yes", "true", "1", "starting", "starter", "confirmed", "s"):
        return True
    if v in ("n", "no", "false", "0", "bench", "not starting"):
        return False
    return None


def _num(v):
    try:
        f = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def parse_csv(text):
    """A DraftKings NBA salary file (DKSalaries.csv) -> the slate dict every other function reads.

    {mode: classic|showdown, slots, players: [...], games: {key: {away, home, start_ts}}, rows: {id: (pid, kind)},
     signature, n_rows, notes}. Each player: pid (index), name, team, opp, game, start_ts, positions, slots
     (classic: the Roster Position set), salary, id (classic upload id / showdown UTIL id), cpt_id, cpt_salary
     (showdown), status (as written), avail (ok | questionable | out), starting (True/False/None),
     hist_fppg (DraftKings' AvgPointsPerGame: SHOWN as a historical average, never a projection).
    SlateError on anything that would make an exported lineup untrustworthy."""
    text = (text or "")
    if text[:1] == "\ufeff":
        text = text[1:]
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise SlateError("the file has no players (paste DraftKings' salary CSV with its header row)")
    rdr = csv.reader(io.StringIO("\n".join(lines)))
    head = [h.strip() for h in next(rdr)]
    col = {h.lower(): i for i, h in enumerate(head)}
    missing = [h for h in _REQUIRED if h.lower() not in col]
    if missing:
        raise SlateError("this is not DraftKings' salary file: no " + ", ".join(missing) + " column "
                         "(download it from the contest's Export to CSV, header row included)")

    def cell(r, name):
        i = col.get(name.lower())
        return (r[i] if i is not None and i < len(r) else "").strip()

    raw, notes = [], []
    seen_ids = set()
    for ln, r in enumerate(rdr, start=2):
        if not any(c.strip() for c in r):
            continue
        rid = cell(r, "ID")
        if not rid.isdigit():
            raise SlateError(f"line {ln}: ID {rid[:20]!r} is not a DraftKings id")
        if rid in seen_ids:
            raise SlateError(f"line {ln}: ID {rid} appears twice")
        seen_ids.add(rid)
        name = cell(r, "Name")
        if not name:
            raise SlateError(f"line {ln}: no Name")
        nid = cell(r, "Name + ID")
        if nid and not nid.endswith(f"({rid})"):
            raise SlateError(f"line {ln}: 'Name + ID' {nid[:40]!r} does not carry ID {rid}")
        sal = _num(cell(r, "Salary"))
        if sal is None or sal <= 0 or sal != int(sal):
            raise SlateError(f"line {ln}: salary {cell(r, 'Salary')[:12]!r} for {name} is not a whole dollar amount")
        rp = [x.strip().upper() for x in cell(r, "Roster Position").split("/") if x.strip()]
        if not rp:
            raise SlateError(f"line {ln}: no Roster Position for {name}")
        gm = _GAME_RE.match(cell(r, "Game Info"))
        if not gm:
            raise SlateError(f"line {ln}: Game Info {cell(r, 'Game Info')[:40]!r} is not DraftKings' 'AWY@HOM "
                             "MM/DD/YYYY HH:MMPM ET'")
        away, home = gm.group(1).upper(), gm.group(2).upper()
        when = _WHEN_RE.match(gm.group(3) or "")
        start = _game_ts(*when.groups()) if when else None
        if start is None and (gm.group(3) or "").strip():
            # a postponed or reworded game keeps its players; with no start time it is locked for late swap
            note = f"{away}@{home}: no readable start time in {gm.group(3).strip()[:30]!r}"
            if note not in notes:
                notes.append(note)
        team = cell(r, "TeamAbbrev").upper()
        if team not in (away, home):
            raise SlateError(f"line {ln}: {name}'s team {team} is not in his game {away}@{home}")
        pos = [x.strip().upper() for x in cell(r, "Position").split("/") if x.strip()]
        raw.append({"id": rid, "name": name, "team": team, "away": away, "home": home, "start": start,
                    "positions": pos, "rp": rp, "salary": int(sal), "status": cell(r, "Status").upper(),
                    "starting": _starting(cell(r, "Starting")), "hist": _num(cell(r, "AvgPointsPerGame")),
                    "line": ln})
    if not raw:
        raise SlateError("the file has no players")

    rps = {x for r in raw for x in r["rp"]}
    if "CPT" in rps:
        if not rps <= {"CPT", "UTIL"} or any(len(r["rp"]) != 1 for r in raw):
            raise SlateError("a showdown file lists each player as CPT or UTIL, one slot a row; this one mixes "
                             "formats")
        mode, slots = "showdown", SHOWDOWN_SLOTS
    else:
        bad = rps - set(CLASSIC_SLOTS)
        if bad:
            raise SlateError(f"roster positions {sorted(bad)} are not NBA Classic slots (PG SG SF PF C G F UTIL)")
        mode, slots = "classic", CLASSIC_SLOTS

    games = {}
    for r in raw:
        key = f"{r['away']}@{r['home']}"
        g = games.setdefault(key, {"away": r["away"], "home": r["home"], "start_ts": r["start"]})
        if g["start_ts"] != r["start"]:
            raise SlateError(f"game {key} carries two start times in the file")
    teams_game = {}
    for key, g in games.items():
        for t in (g["away"], g["home"]):
            if teams_game.setdefault(t, key) != key:
                raise SlateError(f"team {t} plays twice in the file ({teams_game[t]} and {key})")

    players, rows = [], {}
    if mode == "classic":
        seen = {}
        for r in raw:
            k = (r["name"].lower(), r["team"])
            if k in seen:
                raise SlateError(f"{r['name']} ({r['team']}) is listed twice in a classic file")
            seen[k] = 1
            derived = sorted({s for p in r["positions"] for s in _POS_SLOTS.get(p, ())})
            if r["positions"] and set(derived) != set(r["rp"]):
                notes.append(f"{r['name']}: Roster Position {'/'.join(r['rp'])} differs from his position "
                             f"{'/'.join(r['positions'])}; DraftKings' Roster Position decides")
            players.append(_player(len(players), r, frozenset(r["rp"])))
            rows[r["id"]] = (players[-1]["pid"], "classic")
        if len(games) < CLASSIC_MIN_GAMES:
            raise SlateError(f"a classic lineup needs players from {CLASSIC_MIN_GAMES}+ games and this file has "
                             f"{len(games)}")
    else:
        if len(games) != 1:
            raise SlateError(f"a showdown file is one game; this one has {len(games)}")
        by = collections.OrderedDict()
        for r in raw:
            by.setdefault((r["name"].lower(), r["team"]), {})
            slot = r["rp"][0]
            if slot in by[(r["name"].lower(), r["team"])]:
                raise SlateError(f"{r['name']} has two {slot} rows")
            by[(r["name"].lower(), r["team"])][slot] = r
        for k, two in by.items():
            if set(two) != {"CPT", "UTIL"}:
                raise SlateError(f"{k[0]} ({k[1]}) needs a CPT row and a UTIL row; the file has "
                                 f"{'/'.join(sorted(two))}")
            u, c = two["UTIL"], two["CPT"]
            if c["salary"] != round(u["salary"] * CPT_MULT):
                notes.append(f"{u['name']}: CPT salary {c['salary']:,} is not 1.5x his UTIL {u['salary']:,}; the "
                             "file's CPT price is used")
            if c["status"] != u["status"]:
                notes.append(f"{u['name']}: CPT and UTIL rows carry different statuses; the stricter is used")
            p = _player(len(players), u, frozenset(("UTIL",)))
            p["cpt_id"], p["cpt_salary"] = c["id"], c["salary"]
            order = {"ok": 0, "questionable": 1, "out": 2}
            if order[_status_class(c["status"])] > order[p["avail"]]:
                p["avail"], p["status"] = _status_class(c["status"]), c["status"]
            players.append(p)
            rows[u["id"]] = (p["pid"], "UTIL")
            rows[c["id"]] = (p["pid"], "CPT")
    sig = hashlib.sha256("\n".join(sorted(
        f"{r['id']}|{r['name']}|{r['team']}|{'/'.join(r['rp'])}|{r['salary']}|{r['away']}@{r['home']}|{r['start']}"
        for r in raw)).encode()).hexdigest()[:16]
    first = min((g["start_ts"] for g in games.values() if g["start_ts"]), default=None)
    return {"mode": mode, "slots": list(slots), "players": players, "games": games, "rows": rows,
            # whether the file HAS a Starting column: DraftKings' own export has none, and then says nothing of starters
            "starting_col": "starting" in col,
            "signature": sig, "n_rows": len(raw), "notes": notes[:30], "n_notes": len(notes),
            "first_start_ts": first, "game_type_id": GAME_TYPES[mode]}


def _player(pid, r, slots):
    opp = r["home"] if r["team"] == r["away"] else r["away"]
    return {"pid": pid, "id": r["id"], "name": r["name"], "team": r["team"], "opp": opp,
            "game": f"{r['away']}@{r['home']}", "start_ts": r["start"], "positions": r["positions"],
            "slots": slots, "salary": r["salary"], "cpt_id": None, "cpt_salary": None,
            "status": r["status"], "avail": _status_class(r["status"]), "starting": r["starting"],
            "hist_fppg": r["hist"]}


# ---- DraftKings' draftables feed -> the same file ----------------------------------------------------------------
STARTING_ATTR = "in starting lineup"      # DraftKings' own name for the mark in a draftables file's attribute list
STARTING_ATTR_ID = 100                    # ... and its id, used only when the file carries no attribute list at all
FIVE = 5


def starting_marks(d, per):
    """{player key of `per`: "Y" | "N"} from DraftKings' "In Starting Lineup" game attribute (2026-12-24, the owner:
    "Build starter fix"). Read on one file fetched after its games (2026-12-16): five marked a club, 40 of 40 the box
    score's starters. "Y": DraftKings marks him (on any of his rows). "N": it does not, and it marks exactly FIVE of
    his club -- only then is not being marked news. No entry: his club's five are not in the file (none marked yet, or
    a count that is not five, which is never read as a lineup).

    The attribute is found by DraftKings' NAME for it in the file's own attribute list; a list that does not name it
    marks nobody (an id means whatever the list says it means). Only a file with no list at all falls back to the
    id seen under that name."""
    defs = (d or {}).get("playerGameAttributes")
    if defs:
        sid = next((a.get("id") for a in defs if str(a.get("name") or "").strip().lower() == STARTING_ATTR), None)
    else:
        sid = STARTING_ATTR_ID
    if sid is None:
        return {}

    def marked(x):
        return any(a.get("id") == sid and str(a.get("value")).strip().lower() == "true"
                   for a in (x.get("playerGameAttributes") or []))
    team = {pid: (lst[0][2].get("teamAbbreviation") or "") for pid, lst in per.items()}
    on = {pid for pid, lst in per.items() if any(marked(x) for _i, _s, x in lst)}
    n_on = collections.Counter(team[pid] for pid in on)
    return {pid: ("Y" if pid in on else "N") for pid in per if pid in on or (team[pid] and n_on.get(team[pid]) == FIVE)}


def csv_from_draftables(d):
    """DraftKings' draftables JSON for one NBA draft group -> DKSalaries.csv text, row for row the file DraftKings'
    own export writes (ids, Roster Position in the feed's slot order, salary, Eastern Game Info, team, FPPG,
    status). SlateError when the feed holds a slot this module does not know (DraftKings changed the template).

    The last column, Starting, is DraftKings' own "In Starting Lineup" mark (starting_marks): Y for a man it marks,
    N for his teammates once it marks exactly five of the club, blank while it does not (the export DraftKings
    itself writes has no such column, so a pasted file leaves it blank)."""
    import dk
    rows = [x for x in (d or {}).get("draftables") or [] if x.get("displayName") and x.get("draftableId")]
    if not rows:
        raise SlateError("DraftKings returned no players for that draft group")
    fppg_id = next((s.get("id") for s in (d.get("draftStats") or []) if (s.get("abbr") or "").upper() == "FPPG"),
                   None)
    per = collections.OrderedDict()
    for x in rows:
        slot = SLOT_IDS.get(x.get("rosterSlotId"))
        if slot is None:
            raise SlateError(f"DraftKings lists roster slot {x.get('rosterSlotId')} this module does not know")
        per.setdefault(x.get("playerId") or x["displayName"], []).append((x.get("rosterSlotId"), slot, x))
    showdown = any(s == "CPT" for v in per.values() for _i, s, _x in v)
    try:
        marks = starting_marks(d, per)
    except Exception as e:
        # the marks are an extra: a shape this does not expect (the attribute list was seen on one file) must never
        # take the salaries and statuses down with it -- fetch_pool would answer "no such slate" with nothing said
        errlog.note("NBADFS-marks", e)
        marks = {}
    out = []
    for _pid, lst in per.items():
        x0 = lst[0][2]             # the player's first row: a classic player's upload id (all 318 checked)
        comp = x0.get("competition") or {}
        game = dk._export_game((comp.get("name") or "").replace(" ", ""), comp.get("startTime"))
        attrs = {a.get("id"): a.get("value") for a in (x0.get("draftStatAttributes") or [])}
        raw_ppg = attrs.get(fppg_id) if fppg_id is not None else None
        f = _num(raw_ppg)
        # DraftKings' own file writes 0 where the feed shows "-" (no games yet): 2026-12-02, Amari Williams et al.
        ppg = f"{f:g}" if f is not None else ("0" if str(raw_ppg or "").strip() == "-" else "")
        st = (x0.get("status") or "").strip()
        st = "" if st.upper() in ("NONE", "") else st.upper()
        if x0.get("isDisabled") and not st:
            st = "OUT"
        pos = x0.get("position") or ""
        if showdown:
            for _i, slot, x in lst:
                out.append([pos, f"{x['displayName']} ({x['draftableId']})", x["displayName"], str(x["draftableId"]),
                            slot, int(x.get("salary") or 0), game, x.get("teamAbbreviation") or "", ppg, st,
                            marks.get(_pid, "")])
        else:
            out.append([pos, f"{x0['displayName']} ({x0['draftableId']})", x0["displayName"],
                        # DraftKings' file lists the slots in roster-slot id order (PG/SF/F/G/UTIL: F is 463, G 464)
                        str(x0["draftableId"]), "/".join(s for _i, s, _x in sorted(lst, key=lambda t: t[0])),
                        int(x0.get("salary") or 0), game,
                        x0.get("teamAbbreviation") or "", ppg, st, marks.get(_pid, "")])
    out.sort(key=lambda r: -r[5])          # DraftKings' own file runs salary high to low (stable on feed order)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADER)
    w.writerows(out)
    return buf.getvalue()


def fetch_pool(draft_group_id):
    """{csv, draft_group_id, source, age_s} for an NBA draft group, read through dk._get (which falls back to the
    copy the PC relays while DraftKings refuses the server). Cached 10 minutes like dk's own pool reads; a failure
    is held 60 s (dk._lobby_cached). None when DraftKings has nothing."""
    import dk
    try:
        dg = int(draft_group_id)
    except (TypeError, ValueError):
        return None

    def build():
        meta = {}
        try:
            d = dk._get(dk._DRAFTABLES.format(dg=dg), timeout=30, meta=meta)
        except Exception as e:
            errlog.note("NBADFS-pool", e, path=str(dg))
            return None
        try:
            text = csv_from_draftables(d)
        except SlateError as e:
            errlog.note("NBADFS-pool-shape", e, path=str(dg))
            return {"error": str(e)}
        return {"csv": text, "draft_group_id": dg, "source": meta.get("source", "draftkings"),
                "age_s": meta.get("age_s", 0.0), "fetched_ts": time.time()}
    return dk._lobby_cached(("nba_dfs_pool", dg), 600, build)


# ---- a classic slate after its first tip (late swap) ------------------------------------------------------------
# DraftKings' lobby lists a draft group only while its contests take entries, so a classic slate left the tab's
# picker at its FIRST tip and took late swap for the later games with it (2026-12-05, 7:45 PM MT: the 5:30 PM BOS @
# DET + 8:00 PM MEM @ POR classic was gone fifteen minutes before the game the owner still had to swap). Every
# classic slate the lobby lists is remembered (the picker's route, and the injury watch's background pass while a
# night's games are in its window); one the lobby has dropped is listed again, marked in progress, from its first tip
# until its LAST game starts. Showdown is never kept: DraftKings allows it no late swap (game type 81).
SEEN_FILE = "nbadfs_slates_seen"
SEEN_KEEP_S = 36 * 3600           # an NBA night's slates all tip inside a day; older memories are dropped
SEEN_REFRESH_S = 600              # a listed slate's seen time is rewritten at most this often (one small JSON file)
# A slate a successful lobby read was missing more than this before its first tip was WITHDRAWN, never in progress.
# DraftKings closes entry at the first game's scheduled tip; the margin covers a lobby that drops it a little early.
WITHDRAWN_MARGIN_S = 600
# The most pools one call reads to learn a dropped slate's starts, and only for a slate whose lobby start has passed:
# a failed lobby read answers [] and would otherwise send every remembered slate (tomorrow's too) to DraftKings in one
# web request, 30 s a timeout (Fable's review). The rest are read on later calls.
MAX_POOL_READS = 2
# A slate whose lobby start is further past than this is over (an NBA night's last tip comes ~10.5 h after its first,
# noon to 10:30 PM ET on Christmas): its pool is never read. The reads go nearest-first, so last night's slates -- kept
# 36 h, their starts never learned when the tab was not opened -- cannot take tonight's reads (Fable's second review).
OVER_AFTER_S = 12 * 3600
_SEEN_FIELDS = ("draft_group_id", "sport", "starts", "games", "contest_type", "tag", "matchup")


def _seen_load():
    import nba_dfs_live as L
    return L._load(SEEN_FILE)


def remember_slates(rows, now=None):
    """Records every classic slate in `rows` (dk.slates rows: the lobby's) in the shared memory, so a slate the
    lobby drops at its first tip can still be listed for late swap (late_swap_slates), and stamps `gone_ts` on a
    remembered slate the first time a lobby read is missing it. Only a NON-EMPTY read counts as missing anything:
    dk.slates answers [] for a failed or throttled read, which says nothing about any slate."""
    import nba_dfs_live as L
    now = time.time() if now is None else now
    rows = [r for r in rows or [] if not r.get("in_progress")]
    keep = [r for r in rows if r.get("contest_type") == GAME_TYPES["classic"]
            and isinstance(r.get("draft_group_id"), int)]
    with L._FileLock(SEEN_FILE):
        d = _seen_load()
        changed = False
        for r in keep:
            k = str(r["draft_group_id"])
            e = d.get(k) or {}
            row = {f: r.get(f) for f in _SEEN_FIELDS}
            if e.get("row") != row or "gone_ts" in e or now - (e.get("seen_ts") or 0) >= SEEN_REFRESH_S:
                d[k] = dict({f: v for f, v in e.items() if f != "gone_ts"}, row=row, seen_ts=now)
                changed = True
        if rows:
            have = {str(r.get("draft_group_id")) for r in rows}
            for k, e in d.items():
                if k not in have and isinstance(e, dict) and e.get("gone_ts") is None:
                    e["gone_ts"] = now
                    changed = True
        for k in list(d):
            if not isinstance(d[k], dict) or now - (d[k].get("seen_ts") or 0) > SEEN_KEEP_S:
                d.pop(k)
                changed = True
        if changed:
            L._save(SEEN_FILE, d)


def _lobby_ts(starts):
    """The lobby's StartDateEst ("2026-12-05T19:30:00.0000000": Eastern wall-clock time, no zone) as epoch seconds,
    or None. Only gates which pools are read; the kept window is the pool's own UTC starts."""
    import datetime
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", str(starts or ""))
    if not m:
        return None
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.fromisoformat(m.group(1)).replace(tzinfo=ZoneInfo("America/New_York")).timestamp()
    except Exception as e:                      # no tz database: read the pool (the old behaviour), but say so
        errlog.note("NBADFS-seen-tz", e)
        return None


def _pool_starts(dg):
    """(first tip, last tip) of a draft group off its pool (fetch_pool: cached, relay-aware), or None when the pool
    cannot be read or gives no start. A game with no start in the file is locked for late swap, so only the starts
    it gives count."""
    got = fetch_pool(dg)
    if not got or got.get("error"):
        return None
    try:
        slate = parse_csv(got["csv"])
    except SlateError as e:
        errlog.note("NBADFS-seen-pool", e, path=str(dg))
        return None
    starts = [g["start_ts"] for g in (slate.get("games") or {}).values() if g.get("start_ts")]
    return (min(starts), max(starts)) if starts else None


def late_swap_slates(listed, now=None, starts=None):
    """The classic slates the lobby no longer lists (`listed`: dk.slates rows) whose first game has started and last
    has not, each as a lobby row marked `in_progress` with `first_start_ts` / `last_start_ts` (no contests: DraftKings
    takes no new entries; its late swap moves an entered lineup's players whose games have not started). The starts
    are read once per draft group off its pool (`starts(dg)`, default _pool_starts) and kept in the memory; a pool
    that cannot be read is tried again on a later call and its slate is not listed meanwhile -- it could not be
    loaded either. A slate a lobby read was missing more than WITHDRAWN_MARGIN_S before its first tip (withdrawn) is
    never listed; one nobody saw go is given the benefit (the background pass looks from the lock - 90 min, so a
    slate there was a chance to see go almost always was)."""
    import nba_dfs_live as L
    now = time.time() if now is None else now
    remember_slates(listed, now)
    have = {str(r.get("draft_group_id")) for r in listed or []}
    d = _seen_load()
    out, learned, reads = [], {}, 0

    def latest_first(kv):
        e = kv[1] if isinstance(kv[1], dict) else {}
        row = e.get("row") if isinstance(e.get("row"), dict) else {}
        return -(e.get("first_start_ts") or _lobby_ts(row.get("starts")) or 0)
    for k, e in sorted(d.items(), key=latest_first):
        row = e.get("row") if isinstance(e, dict) else None
        if k in have or not isinstance(row, dict) or now - (e.get("seen_ts") or 0) > SEEN_KEEP_S:
            continue
        first, last = e.get("first_start_ts"), e.get("last_start_ts")
        if first is None or last is None:
            lobby_first = _lobby_ts(row.get("starts"))
            if lobby_first is not None and not (lobby_first - WITHDRAWN_MARGIN_S <= now <= lobby_first + OVER_AFTER_S):
                continue                        # not started by the lobby's clock, or long over
            if reads >= MAX_POOL_READS:
                continue                        # this call's reads are spent; a later call reads the rest
            reads += 1
            got = (starts or _pool_starts)(row["draft_group_id"])
            if not got:
                continue
            first, last = float(got[0]), float(got[1])
            learned[k] = (first, last)
        gone = e.get("gone_ts")
        if gone is not None and gone < first - WITHDRAWN_MARGIN_S:
            continue
        if first <= now < last:
            out.append(dict(row, in_progress=True, first_start_ts=first, last_start_ts=last, n_contests=0,
                            top_pool=0.0, top_name=""))
    if learned:
        with L._FileLock(SEEN_FILE):
            d = _seen_load()
            for k, (first, last) in learned.items():
                if isinstance(d.get(k), dict):
                    d[k].update(first_start_ts=first, last_start_ts=last)
            L._save(SEEN_FILE, d)
    out.sort(key=lambda r: (r["last_start_ts"], -(r.get("games") or 0)))
    return out


# ---- projections (nba_dfs_proj) --------------------------------------------------------------------------------
_PROJ_CACHE = collections.OrderedDict()       # signature -> (ts, joined); one entry, ten minutes
# one file a worker (was two): at 50,000 worlds a nine-game file's quarter-point worlds are ~20 MB, and the owner
# works one file at a time -- a second file costs a ~0.2 s re-read, not another 20 MB in each of three web workers
_PROJ_KEEP = 1
_PROJ_TTL_S = 600
_FP_KEYS = ("mean", "median", "p10", "p25", "p75", "p90", "p95", "sd")


def _norm(name):
    s = re.sub(r"[^a-z0-9 ]", "", (name or "").lower().replace("-", " "))
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return " ".join(s.split())


def _params(fn):
    import inspect
    try:
        return inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {}


def _call_build(fn, slate, read_only=False):
    """Calls nba_dfs_proj.build (or .read) with the slate's pool under whichever names its signature takes: the
    contract is the RETURN shape; the arguments are this module's offer (players / pool, the date, the slate, and
    on the server read_only=True -- a promise the module must keep: read a published projection, compute nothing)."""
    import clock
    pool = [{"dk_id": p["id"], "cpt_id": p["cpt_id"], "name": p["name"], "team": p["team"], "opp": p["opp"],
             "positions": list(p["positions"]), "roster_positions": sorted(p["slots"]), "salary": p["salary"],
             "cpt_salary": p["cpt_salary"], "status": p["status"], "game": p["game"], "start_ts": p["start_ts"],
             "hist_fppg": p["hist_fppg"]} for p in slate["players"]]
    first = slate.get("first_start_ts")
    # the projection module's date is the owner's MOUNTAIN-time date of the slate (the Matchups board's date,
    # nba_dfs_proj.build's contract); an NBA tip is never late enough for it to differ from the Eastern date
    date = clock.mt_date(first).isoformat() if first else None
    offer = {"players": pool, "pool": pool, "slate": {"mode": slate["mode"], "games": slate["games"],
                                                      "signature": slate["signature"], "date": date},
             "date": date, "game_date": date, "mode": slate["mode"]}
    if read_only:
        # both spellings of the promise: nba_dfs_proj.build(simulate=False) reads its precomputed store and the
        # canonical records and simulates nothing (its docstring, measured 0.10-0.12 s on a 9-game night)
        offer["read_only"] = True
        offer["simulate"] = False
    params = _params(fn)
    kw = {k: v for k, v in offer.items() if k in params}
    if not kw:
        first_param = next(iter(params.values()), None)
        if first_param is not None and first_param.kind in (first_param.POSITIONAL_ONLY,
                                                            first_param.POSITIONAL_OR_KEYWORD):
            return fn(pool)
    return fn(**kw)


def _unavailable(why):
    return {"available": False, "players": {}, "worlds": None, "n_worlds": 0, "meta": {}, "counts": {}, "why": why}


def load_projections(slate, builder=None, reader=None, minutes_model=None):
    """{available, why, players: {pid: proj}, worlds: {pid: [..]} or None, n_worlds, meta, counts} for a slate.

    The projections module's players are matched to the FILE by dk_id (either of a showdown player's two ids),
    then by name and team; a projection for anyone outside the file is ignored and counted, never added. A
    player the file lists with no projection is shown and never built.

    WHERE IT RUNS. Every route calls this inside a web request, so on the server (no VIGIL_PC_WORKER) it only READS
    a published projection: its read() when nba_dfs_proj has one, else nba_dfs_proj.build called with
    simulate=False (the module's read-only web path: its precomputed store and the canonical records, nothing
    simulated) or read_only=True -- and a build() that takes neither is refused (it could compute inside the
    request). On the PC build() runs as it is. `builder` / `reader` are for the guards (stand-ins for the module's
    two).

    `minutes_model` "headroom": the owner's switch (_second_minutes) -- the night on the registered, UNPROVEN
    alternative fill when the PC's simulation of it covers this file, else the standard projection saying so
    (`minutes_model` on the answer: asked, served, why). None, the default, is the standard model: that path does not
    read a byte of the other's files."""
    now = time.time()
    if minutes_model is not None:
        got = _second_minutes(slate, minutes_model, now)
        if got.get("available"):
            return got
        return dict(load_projections(slate, builder=builder, reader=reader),
                    minutes_model={"asked": str(minutes_model)[:20], "served": "standard", "ts": None,
                                   "why": got["why"]})
    server = not on_pc()
    date = slate_date(slate)
    live = builder is None and reader is None
    # a new recalculation by the injury watch (nba_dfs_live) is a new projection: the cache is keyed on its file
    key = f"{slate['signature']}|{_recalc_mtime(date) if live else None}"
    if live:
        hit = _PROJ_CACHE.get(key)
        if hit and now - hit[0] < _PROJ_TTL_S:
            return _prelock(slate, hit[1], now)
        try:
            import nba_dfs_proj
        except ImportError:
            return _unavailable("NBA projections are not available yet (the projection model is still being built)")
        reader = getattr(nba_dfs_proj, "read", None) if server else None
        builder = getattr(nba_dfs_proj, "build", None)
        if reader is None and builder is None:
            return _unavailable("the projection module has neither read() nor build()")
    fn, read_only = (reader, False) if (server and reader is not None) else (builder, server)
    if fn is None or (read_only and not {"read_only", "simulate"} & set(_params(fn))):
        return _unavailable("this server only READS a published NBA projection, and the projection module offers no "
                            "read-only call (read(), build(simulate=False) or build(read_only=True)); the PC builds "
                            "projections")
    try:
        out = _call_build(fn, slate, read_only=read_only)
    except Exception as e:
        errlog.note("NBADFS-proj", e, path=key)
        return {"available": False, "players": {}, "worlds": None, "n_worlds": 0, "meta": {}, "counts": {},
                "why": f"the projection model failed ({type(e).__name__}); nothing was built"}
    if live:
        out = with_recalc(slate, out, date)
    joined = join_projections(slate, out)
    if joined.get("available"):
        _PROJ_CACHE[key] = (now, joined)
        while len(_PROJ_CACHE) > _PROJ_KEEP:
            _PROJ_CACHE.popitem(last=False)
    return _prelock(slate, joined, now) if live else joined


def _second_minutes(slate, model, now):
    """The slate on the registered headroom fill (nba_dfs_live.ALT: the PC's simulation of the night, asked for by the
    owner's switch), joined like the standard projection; or {"available": False, "why": ...}. The FIGURES and worlds
    are that simulation's; every player's STATUS is the newer of its own and the published board's, because outside
    the injury watch's window only the board's read stays fresh. A man it did not project is shown unprojected, never
    given the standard model's figure among the other's. Started games: nba_prelock keeps the STANDARD model's rows
    only, so a row of this model stands when it was made and had landed before the tip, else the frozen standard row
    does, flagged `standard_minutes`. Never raises."""
    try:
        import nba_dfs_live as L
        if model != L.ALT:
            return {"available": False, "why": "no such minutes model"}
        date = slate_date(slate)
        landed = L.recalc_mtime(date, L.ALT) if date else None
        if landed is None:
            return {"available": False, "why": "its simulation has not landed for this night yet"}
        key = f"{slate['signature']}|{L.ALT}|{landed}"
        hit = _PROJ_CACHE.get(key)
        if hit and now - hit[0] < _PROJ_TTL_S:
            joined = hit[1]
        else:
            rc = L.published(date, L.ALT)
            if not rc or not isinstance(rc.get("out"), dict) or not isinstance(rc.get("ts"), (int, float)):
                return {"available": False, "why": "its simulation could not be read (NBALIVE-read)"}
            keys = set(rc.get("keys") or ())
            if any(L.key_of(p["name"], p["team"]) not in keys for p in slate["players"]):
                return {"available": False, "why": "its simulation does not cover every player of this file yet"}
            o = dict(rc["out"])
            o["meta"] = dict(o.get("meta") or {}, live_recalc_ts=rc["ts"], live_status_read_ts=rc.get("status_read_ts"),
                             path="the second minutes model (nba_dfs_live.recalc_alt), the PC's simulation")
            joined = join_projections(slate, o)
            if not joined.get("available"):
                return {"available": False, "why": joined.get("why") or "its simulation matched no player of this file"}
            joined["statuses"] = _newest_statuses(slate, date, joined.get("statuses") or {}, now)
            five = rc.get("five")
            joined["minutes_model"] = {
                "asked": L.ALT, "served": L.ALT, "ts": rc["ts"], "landed_ts": landed, "why": None,
                # whose starting five THIS simulation knew ({club: {applied, why}}); None: made before it could know
                "five": ({str(t)[:6]: {"applied": bool((v or {}).get("applied")),
                                       "by": "you" if (v or {}).get("by") == "you" else "DraftKings",
                                       "why": str(v["why"])[:120] if (v or {}).get("why") else None}
                          for t, v in list(five.items())[:40]} if isinstance(five, dict) else None)}
            _PROJ_CACHE[key] = (now, joined)
            while len(_PROJ_CACHE) > _PROJ_KEEP:
                _PROJ_CACHE.popitem(last=False)
        mm = joined["minutes_model"]
        import nba_prelock
        return nba_prelock.apply_frozen(slate, joined, now=now, clean=_clean_proj,
                                        own_ts=max(mm["ts"], mm["landed_ts"]))
    except Exception as e:
        errlog.note("NBADFS-alt", e, path=slate.get("signature"))
        return {"available": False, "why": f"its simulation could not be served ({type(e).__name__})"}


def _newest_statuses(slate, date, have, now):
    """{pid: status record}: for each player the newer of `have` (a simulation's record) and the published board's
    canonical one (nba_projection.for_pool, read only: what the standard path gates on outside the watch's window)."""
    import nba_projection as NP
    pool = [{"name": p["name"], "team": p["team"]} for p in slate["players"]]
    recs = NP.for_pool(date, pool, now=now, engine_fill=False)
    out = dict(have)
    for i, p in enumerate(slate["players"]):
        st = _status_rec_of({"status": (recs[i] or {}).get("status")}) if i < len(recs) and recs[i] else None
        cur = have.get(p["pid"])
        if st is not None and (cur is None or (st.get("read_ts") or 0) > (cur.get("read_ts") or 0)):
            out[p["pid"]] = st
    return out


def _prelock(slate, joined, now):
    """The projection with every STARTED game's players on their rows frozen at lock (nba_prelock.apply_frozen):
    laid on per request, AFTER the cache -- a game tips inside the cache's ten minutes, and the cached projection is
    the file's, never a moment's. A recalculation or a store rebuild made after a game began re-simulates that game
    (with the owner's limits expired at the tip and whatever was listed since); without this the card, the
    optimizer, late swap and the export gate all read it as his projection (2026-12-15: the Spurs' rows, made after
    their tip). A started player with nothing kept before his tip is unprojected and says why. Only the module's
    own projection (never a guard's stand-in builder); off wherever nba_prelock has no database."""
    try:
        import nba_prelock
        return nba_prelock.apply_frozen(slate, joined, now=now, clean=_clean_proj)
    except Exception as e:
        errlog.note("NBADFS-prelock", e, path=slate.get("signature"))
        return joined


def slate_date(slate):
    """The projection's date for a file: the owner's Mountain-time date of its first tip (nba_dfs_proj's game_date)."""
    import clock
    first = slate.get("first_start_ts")
    return clock.mt_date(first).isoformat() if first else None


def _recalc_mtime(date):
    if not date:
        return None
    try:
        import nba_dfs_live
        return nba_dfs_live.recalc_mtime(date)
    except Exception as e:
        errlog.note("NBADFS-live", e, path=date)
        return None


def with_recalc(slate, out, date):
    """The projection to join for this file: the injury watch's recalculation (nba_dfs_live.published -- the same
    model, simulate=True, on the watch's newer status read) when it is newer than the read projection's simulation
    store and covers EVERY player of the file; otherwise the read projection as it came."""
    try:
        import nba_dfs_live as L
        rc = L.published(date) if date else None
    except Exception as e:
        errlog.note("NBADFS-live", e, path=date)
        return out
    if not rc or not isinstance(rc.get("out"), dict) or not isinstance(rc.get("ts"), (int, float)):
        return out
    st = ((out or {}).get("meta") or {}).get("store") or {}
    if isinstance(st.get("built_ts"), (int, float)) and st["built_ts"] >= rc["ts"]:
        return out
    keys = set(rc.get("keys") or ())
    if any(L.key_of(p["name"], p["team"]) not in keys for p in slate["players"]):
        return out                       # a file loaded since: its players wait for the next recalculation
    o = dict(rc["out"])
    o["meta"] = dict(o.get("meta") or {}, live_recalc_ts=rc["ts"], live_status_read_ts=rc.get("status_read_ts"),
                     path="the injury watch's recalculation (nba_dfs_live: nba_dfs_proj on the newest injury read)")
    return o


def live_overlay(slate, joined, now=None):
    """The injury watch's newest reads and the owner's overrides laid on a joined projection (nba_dfs_live.overlay;
    per request, never cached). A failure leaves the projection as it was and says so."""
    try:
        import nba_dfs_live as L
        return L.overlay(slate, joined, now=now)
    except Exception as e:
        errlog.note("NBADFS-live", e, path=slate.get("signature"))
        # fail CLOSED: every record keeps the 10-minute near-tip rule (`watched`), so a broken overlay can never let an
        # unrefreshed read through on the hour rule near the tip -- the owner confirms instead (review of 967575f, S3)
        j = dict(joined or {})
        j["statuses"] = {k: (dict(v, watched=True) if isinstance(v, dict) else v)
                         for k, v in (j.get("statuses") or {}).items()}
        j["live"] = {"error": f"the injury watch could not be read ({type(e).__name__}); near the tip every read "
                              "older than 10 minutes waits for your confirmation"}
        return j


def _five_of(x):
    """A projection row's starting-five note (nba_dfs_proj._row: only a simulation that knew his club's five writes
    one), as three plain values, or None."""
    f = x.get("starting_five")
    if not isinstance(f, dict) or not isinstance(f.get("starting"), bool):
        return None
    return {"starting": f["starting"], "minutes_before": _num(f.get("minutes_before")),
            "minutes_after": _num(f.get("minutes_after"))}


def _clean_proj(x):
    fp = x.get("fp") if isinstance(x.get("fp"), dict) else {}
    f = {k: _num(fp.get(k)) for k in _FP_KEYS}
    if f["median"] is None:
        f["median"] = _num(fp.get("p50"))
    mins = x.get("minutes") if isinstance(x.get("minutes"), dict) else {}
    m = {k: _num(mins.get(k)) for k in ("mean", "p10", "p50", "p90", "p_play")}
    flags = [str(v)[:60] for v in (x.get("flags") or []) if v is not None][:24] if isinstance(
        x.get("flags"), (list, tuple)) else []
    stats = {str(k)[:24]: _num(v) for k, v in (x.get("stats") or {}).items()} if isinstance(
        x.get("stats"), dict) else {}
    st = x.get("status")
    word = (st.get("level") or st.get("value") or "") if isinstance(st, dict) else (st or "")
    return {"fp": f, "minutes": m, "stats": {k: v for k, v in list(stats.items())[:16] if v is not None},
            "status": str(word).upper()[:20], "status_record": _status_rec_of(x), "starter": x.get("starter"),
            "starting_five": _five_of(x),
            "dd_prob": _num(x.get("dd_prob")), "td_prob": _num(x.get("td_prob")),
            "fp_per_min": _num(x.get("fp_per_min")), "value_per_k": _num(x.get("value_per_k")),
            "flags": flags, "salary": _num(x.get("salary")),
            "meta": {str(k)[:24]: v for k, v in list((x.get("meta") or {}).items())[:8]
                     if isinstance(v, (str, int, float, bool)) or v is None} if isinstance(x.get("meta"), dict)
            else {}}


_REC_KEYS = ("value", "level", "espn", "source", "read_ts", "date")


def _status_rec_of(x):
    """The canonical status record a projection carries (nba_projection's record `status`: ESPN's word, level,
    source, read_ts), copied; a bare word is kept as a record with NO read time (so it is never trusted unconfirmed);
    None when the projection says nothing."""
    st = x.get("status")
    if isinstance(st, dict):
        rec = {k: st.get(k) for k in _REC_KEYS if k in st}
        rt = rec.get("read_ts")
        if isinstance(rt, bool) or not isinstance(rt, (int, float)) or not math.isfinite(rt):
            rec["read_ts"] = None
        return rec
    if isinstance(st, str) and st.strip():
        return {"value": st.strip().lower(), "source": "the projection's status word (no read time)", "read_ts": None}
    return None


def join_projections(slate, out):
    """The projections module's answer joined to the file (see load_projections)."""
    if not isinstance(out, dict) or not isinstance(out.get("players"), list):
        return {"available": False, "players": {}, "worlds": None, "n_worlds": 0, "meta": {}, "counts": {},
                "why": "the projection model returned no players"}
    by_id, by_name = {}, {}
    for p in slate["players"]:
        by_id[str(p["id"])] = p["pid"]
        if p["cpt_id"]:
            by_id[str(p["cpt_id"])] = p["pid"]
        by_name.setdefault((_norm(p["name"]), p["team"]), p["pid"])
    got, outside, mism, statuses = {}, [], [], {}
    idx_of = {}
    for i, x in enumerate(out["players"]):
        if not isinstance(x, dict):
            continue
        pid = by_id.get(str(x.get("dk_id") or "").strip())
        if pid is None:
            pid = by_name.get((_norm(x.get("name")), str(x.get("team") or "").upper()))
        if pid is None:
            outside.append(str(x.get("name") or x.get("dk_id"))[:40])
            continue
        if pid in got:
            continue
        c = _clean_proj(x)
        if c["status_record"] is not None and pid not in statuses:
            statuses[pid] = c["status_record"]      # kept for a ruled-out player too (he carries no figures)
        if c["fp"]["mean"] is None:
            continue
        sal = slate["players"][pid]["salary"]
        if c["salary"] is not None and int(c["salary"]) != sal:
            mism.append(slate["players"][pid]["name"])
        got[pid] = c
        idx_of[pid] = i
    worlds, n_worlds, n_given = None, 0, 0
    W = out.get("worlds")
    # the worlds are COPIED (never the builder's own rows, which would keep its whole matrix alive in the cache),
    # and on the server kept to WORLDS_SERVER_MAX a player as float32 -- simulated worlds are exchangeable, so the
    # first N are a sample of N, and the lineup's simulated spread says how many it used
    keep = None if on_pc() else WORLDS_SERVER_MAX
    try:
        if isinstance(W, (list, tuple)) and len(W) == len(out["players"]) and got:
            # nba_dfs_proj's read-only path gives worlds only to the men its store holds (None for a man projected
            # off the canonical record alone): those men have worlds, the rest none, and a lineup holding one of
            # them shows no simulated spread (_lineup_sims). Lengths that disagree keep no worlds at all.
            have = {pid: W[i] for pid, i in idx_of.items()
                    if isinstance(W[i], (list, tuple, array.array)) and len(W[i])}
            lens = {len(w) for w in have.values()}
            if len(lens) == 1:
                n_given = lens.pop()
                if all(_quarter(w) for w in have.values()):
                    # the store's / the recalculation's compact quarter points: kept whole, no copy (int16, 100 KB a
                    # man at 50,000; the file they came from is read per version, so nothing is shared with a builder)
                    n_worlds = n_given
                    worlds = dict(have)
                else:
                    n_worlds = n_given if keep is None else min(n_given, keep)
                    worlds = {pid: array.array("f", w[:n_worlds]) for pid, w in have.items()}
            elif len(lens) > 1:
                errlog.note("NBADFS-worlds", ValueError(f"worlds of {len(lens)} different lengths"))
        elif W is not None and hasattr(W, "shape"):            # a numpy matrix (the PC)
            if W.shape[0] == len(out["players"]):
                n_given = int(W.shape[1])
                n_worlds = n_given if keep is None else min(n_given, keep)
                worlds = {pid: array.array("f", W[i][:n_worlds].tolist()) for pid, i in idx_of.items()}
    except (AttributeError, IndexError, TypeError, ValueError, OverflowError) as e:
        errlog.note("NBADFS-worlds", e)
        worlds, n_worlds = None, 0
    meta = _clean_meta(out.get("meta"))
    n_pool = len(slate["players"])
    return {"available": bool(got), "why": None if got else "the projection model matched no player in this file",
            "players": got, "statuses": statuses, "worlds": worlds, "n_worlds": n_worlds, "meta": meta,
            "worlds_given": n_given,
            "counts": {"pool": n_pool, "projected": len(got), "no_projection": n_pool - len(got),
                       "with_worlds": len(worlds or {}),
                       "outside_file_ignored": len(outside), "salary_mismatch": len(mism)},
            "outside_file": outside[:20], "salary_mismatch": mism[:20]}


# nba_dfs_proj's own flags for a man whose ROLE is in doubt (its _row): dnp_risk = P(he plays) under 0.8, low_minutes
# = a mean under 10 minutes, returning = 3+ games missed. Its minutes_fill_far is about the TEAM's 240-minute fill,
# not his role, and is not one.
_ROLE_FLAGS = ("dnp_risk", "low_minutes", "returning")


def _clean_meta(m):
    """The projection's meta for the card: its scalars, plus nba_dfs_proj's validation verdict (label, detail and the
    caveats the card prints beside the label), its notes (no simulation store yet, a store older than the board) and
    its store's build time -- each bounded, nothing else nested."""
    if not isinstance(m, dict):
        return {}
    out = {str(k)[:32]: v for k, v in list(m.items())[:40] if isinstance(v, (str, int, float, bool)) or v is None}

    def strs(xs, n, w):
        return [str(x)[:w] for x in xs if isinstance(x, (str, int, float))][:n] if isinstance(xs, (list, tuple)) else []
    v = m.get("validation")
    if isinstance(v, dict):
        out["validation"] = {"label": str(v.get("label") or "unproven")[:40], "detail": str(v.get("detail") or "")[:600],
                             "caveats": strs(v.get("caveats"), 12, 400)}
    elif isinstance(v, str):
        out["validation"] = {"label": v[:40], "detail": "", "caveats": []}
    if m.get("notes"):
        out["notes"] = strs(m.get("notes"), 8, 400)
    st = m.get("store")
    if isinstance(st, dict):
        out["store"] = {k: st.get(k) for k in ("built_ts", "age_s", "n_worlds", "inputs_current")
                        if isinstance(st.get(k), (int, float, bool)) or st.get(k) is None}
    return out


def uncertain_rotation(proj):
    """True when the projection says his role is in doubt: one of its role flags (_ROLE_FLAGS) or a flag naming
    rotation, role or uncertain minutes, P(he plays) under 0.8, or minutes whose low tenth is half his median or less
    (a real chance he loses the role). A reading rule for the owner's cap, not a fitted number."""
    if not proj:
        return False
    for f in proj.get("flags") or ():
        f = f.lower()
        if f in _ROLE_FLAGS or "rotation" in f or "uncertain" in f or "role" in f:
            return True
    m = proj.get("minutes") or {}
    if m.get("p_play") is not None and m["p_play"] < 0.8:
        return True
    p10, p50 = m.get("p10"), m.get("p50") if m.get("p50") is not None else m.get("mean")
    return p10 is not None and p50 is not None and p50 >= 8 and p10 <= 0.5 * p50


# DraftKings' own Status column as one of nba_availability's levels. It can only make a player LESS available: an
# unknown word is "unknown" (a confirmation), never healthy.
_DK_LEVEL = {"OUT": "out", "O": "out", "IR": "out", "INJ": "out", "SUSP": "out", "SUS": "out", "SUSPENDED": "out",
             "NA": "out", "DNP": "out", "INACTIVE": "out", "PPD": "out", "POSTPONED": "out",
             "D": "doubtful", "DOUBTFUL": "doubtful", "Q": "questionable", "QUESTIONABLE": "questionable",
             "GTD": "questionable", "DTD": "questionable", "P": "probable", "PROBABLE": "probable"}
_STRICT = ("out", "doubtful", "questionable", "unknown", "probable", "active")       # strictest first


def status_record(player, proj_joined=None, file_ts=None):
    """The status record nba_availability gates this player on: the projection's canonical record (the board's
    ESPN read, with its source and read time) when there is one, else an UNKNOWN record with no read time; then
    DraftKings' Status column applied only where it is stricter (DraftKings OUT is out whatever the board read).

    One stricter word gives way (the owner, 2026-12-22): a QUESTIONABLE in a file read at `file_ts` (the slate's
    `file_ts`, None when not known) when the injury watch SAW ESPN drop him from Questionable / Day-To-Day after it
    (`cleared` on his record, nba_dfs_live.clears_dk_questionable). Being absent from ESPN's list is not that -- ESPN
    never lists many men DraftKings rules out -- and an Out or a Doubtful is never lifted here."""
    base = ((proj_joined or {}).get("statuses") or {}).get(player["pid"])
    rec = dict(base) if base else {"value": "unknown", "level": "unknown", "read_ts": None,
                                   "source": "no injury report read for him (no projection carries one)"}
    word = (player.get("status") or "").strip().upper()
    dk = "active" if word in _HEALTHY else _DK_LEVEL.get(word, "unknown")
    lv = AV.level_of(rec)
    if rec.get("owner") and lv == "active":
        # the owner's OWNER-CONFIRMED "starting" (nba_dfs_live.merge_status) is newer than the file he downloaded: it
        # may lift DraftKings' doubtful or questionable, NEVER its OUT (an OUT is never overridden; review of 83481c2)
        if dk == "out":
            rec.update(level="out", value="out", owner_conflict=True, owner_pending=rec.get("owner_kind") or "starting",
                       source=f"{rec.get('source')}; DraftKings' file lists {word} -- an OUT is never overridden")
            return rec
        if dk != "active":
            rec["source"] = f"{rec.get('source')}; DraftKings' file (older) lists {word}"
        return rec
    if dk != "active" and _STRICT.index(dk) < _STRICT.index(lv):
        if dk == "questionable" and lv == "active" and rec.get("cleared"):
            import nba_dfs_live as L
            if L.clears_dk_questionable(rec["cleared"], file_ts):
                c = rec["cleared"]
                rec["dk_overruled"] = word
                rec["source"] = (f"ESPN took him off its injury list ({c.get('word') or 'Questionable'} until "
                                 f"{L.mt_clock(c['listed_ts'])}, gone at {L.mt_clock(c['ts'])}), after your DraftKings "
                                 f"file was read ({L.mt_clock(file_ts)}), which still says {word}")
                return rec
        rec["level"] = dk
        rec["value"] = "out" if dk == "out" else "questionable" if dk in ("doubtful", "questionable") else dk
        rec["source"] = f"{rec.get('source') or 'no source'}; DraftKings' file lists {word}"
    return rec


def _stale_of(now):
    """Each player's stale limit: an hour, or 10 minutes from 30 minutes before his game's tip
    (nba_availability.stale_limit; the league's starters are submitted then, research/reports/nba_lineup_sources.md)
    -- the 10 minutes only where the injury watch is READING his game (its record carries `watched`,
    nba_dfs_live.watching): nothing else refreshes a read that often, so with the watch off or refused every player
    near the tip would wait for a one-by-one confirmation (the review of 83481c2, S1)."""
    return lambda p: (AV.stale_limit(p.get("start_ts"), now) if (p.get("status") or {}).get("watched")
                      else AV.STATUS_STALE_S)


def confirmed_ids(slate, idents):
    """The owner's confirmations as the players' upload ids (a showdown CPT id names the same player).
    ValueError for an id not in the file."""
    out = []
    for x in idents or ():
        pid = _pid_of(slate, x)
        if pid is None:
            raise ValueError(f"confirmed: id {str(x)[:20]} is not in this file")
        if slate["players"][pid]["id"] not in out:
            out.append(slate["players"][pid]["id"])
    return out


def gate_pool(slate, proj_joined, now=None, confirmed=()):
    """{pid: gate} for the whole file through nba_availability.filter_pool (the gate every new lineup passes):
    each gate {decision ok | confirm | blocked, allowed, level, stale, reason} plus the flag, the source, the read
    time and whether the owner confirmed him. `confirmed`: upload ids (confirmed_ids)."""
    now = time.time() if now is None else now
    fts = slate.get("file_ts")
    pool = [{"player_id": p["id"], "name": p["name"], "pid": p["pid"], "status": status_record(p, proj_joined, fts),
             "start_ts": p["start_ts"]} for p in slate["players"]]
    ok, out = AV.filter_pool(pool, now=now, confirmed=confirmed, id_key="player_id", stale_s=_stale_of(now))
    gates = {}
    for x in ok:
        gates[x["pid"]] = dict(x["availability"], _rec=x["status"])
    for b in out:
        gates[b["player"]["pid"]] = dict(b["gate"], _rec=b["player"]["status"])
    conf = {str(c) for c in confirmed or ()}
    for pid, g in gates.items():
        rec = g.pop("_rec")
        c = AV.classify(rec, now=now, stale_s=AV.stale_limit(slate["players"][pid]["start_ts"], now))
        g.update(flag=("STALE" if c["stale"] and g["decision"] != "blocked" else c["flag"]), source=c["source"],
                 read_ts=c["read_ts"], confirmed=slate["players"][pid]["id"] in conf)
        if isinstance(rec.get("cleared"), dict):
            # when the watch saw ESPN drop him, and DraftKings' word it outranks (None: the file says nothing)
            g["cleared"] = dict({k: rec["cleared"].get(k) for k in ("ts", "listed_ts", "word")},
                                over=rec.get("dk_overruled"))
    return gates


def _gate_word(g):
    if g is None:
        return "no availability read"
    return ("out: " if g["decision"] == "blocked" else "needs your confirmation: ") + g["reason"]


# ---- the exact optimizer -----------------------------------------------------------------------------------------
class _Row(object):
    __slots__ = ("rid", "pid", "slots", "cls", "sal", "su", "val", "team", "game", "q", "unc", "start", "kind",
                 "key", "uid")

    def __init__(self, rid, pid, slots, sal, val, team, game, q, unc, start, kind, uid):
        self.rid, self.pid, self.slots, self.sal, self.val = rid, pid, slots, sal, val
        self.team, self.game, self.q, self.unc, self.start, self.kind, self.uid = team, game, q, unc, start, kind, uid
        self.cls = None
        self.su = 0
        self.key = None


def _match(classes, counts, slot_list):
    """Is there an assignment of counts[c] players of each class c (a frozenset of slot names) to distinct slots
    of slot_list? Kuhn's augmenting paths over the expanded players."""
    people = [classes[c] for c, n in enumerate(counts) for _ in range(n)]
    if len(people) > len(slot_list):
        return False
    owner = [-1] * len(slot_list)

    def aug(i, seen):
        for s, name in enumerate(slot_list):
            if name in people[i] and not seen[s]:
                seen[s] = True
                if owner[s] < 0 or aug(owner[s], seen):
                    owner[s] = i
                    return True
        return False
    for i in range(len(people)):
        if not aug(i, [False] * len(slot_list)):
            return False
    return True


def _assign(rows, slot_list, start_of=None):
    """One legal assignment of `rows` to `slot_list` (a list of names), or None: the one that gives the LATEST
    starter the most flexible slot, then the next latest, and so on (late swap: UTIL, then G/F, hold the late
    games). Exhaustive over the legal assignments (at most eight players)."""
    order = sorted(range(len(rows)), key=lambda i: (-((start_of or {}).get(rows[i].pid) or 0), rows[i].uid))
    best = [None, None]
    used = [False] * len(slot_list)
    pick = [None] * len(rows)

    def rec(k, score):
        if k == len(order):
            if best[0] is None or score > best[0]:
                best[0], best[1] = list(score), list(pick)
            return
        i = order[k]
        tried = set()
        for s, name in enumerate(slot_list):
            if used[s] or name not in rows[i].slots or name in tried:
                continue
            tried.add(name)                      # two UTIL instances are the same choice
            used[s] = True
            pick[i] = s
            score.append(_FLEX.get(name, 1))
            rec(k + 1, score)
            score.pop()
            used[s] = False
            pick[i] = None
    rec(0, [])
    return best[1]


class Problem(object):
    """One lineup to solve. rows: _Row list (the candidates, values set); slots: the open slot names (late swap
    removes the fixed ones); fixed: rows already placed (late swap's locked players: their salary, team and game
    count toward every rule); forced: pid -> candidate rows (a lock: one of them must be in the lineup)."""

    def __init__(self, rows, slots, cap=CAP, min_games=0, min_teams=MIN_TEAMS, salary_min=0, team_max=None,
                 game_max=None, team_caps=None, game_caps=None, q_max=None, unc_max=None, prev=(), max_overlap=None,
                 fixed=(), forced=None, prune=True, time_s=SOLVE_TIME_S, bound="table", order="value"):
        self.rows, self.slots, self.cap, self.min_games, self.min_teams = rows, list(slots), cap, min_games, min_teams
        self.salary_min, self.team_max, self.game_max = salary_min or 0, team_max, game_max
        self.team_caps, self.game_caps = dict(team_caps or {}), dict(game_caps or {})
        self.q_max, self.unc_max = q_max, unc_max
        self.prev = [frozenset(x) for x in prev]
        self.max_overlap = max_overlap
        self.fixed, self.forced = list(fixed), dict(forced or {})
        self.prune, self.time_s, self.bound, self.order = prune, time_s, bound, order


def _team_limited(P):
    return bool(P.team_max or P.game_max or P.team_caps or P.game_caps)


def _dominated(P, rows, classic):
    """The rows an exact search may drop: p goes when a set D of rows each dominates it -- fills every slot p can
    (slots superset), costs no more (exactly as much when a salary floor is set), scores no less, and ranks above
    it in the strict order (value, cheaper, earlier) -- and D is big enough that, in ANY lineup holding p, some
    member of D is outside it and can take p's slot:

      * classic (one row a player): |D| >= the number of distinct slots D and p can fill (D's members in a lineup
        hold distinct slots of that union, and p holds one more); a showdown player has two rows, so there
        |players of D| >= 6 (the whole lineup);
      * the team and game rules: when every OTHER lineup member sits in one game G (classic, two games needed) or
        on one team T (showdown, both teams needed), the substitute must come from outside it -- so D may not lie
        wholly inside a single game (team) that is not p's own; members from p's own game (team) are safe;
      * the owner's settings: a team or game cap restricts D to p's own TEAM (counts unchanged); a cap on
        questionable or uncertain-rotation players keeps D to rows no more flagged than p; a uniqueness rule keeps
        D to players in no earlier lineup (the swap cannot raise an overlap); forced and fixed rows are never
        dropped.

    The swap keeps every rule, never lowers the score, and strictly raises the lineup in that order, so the
    order's best optimal lineup holds no dropped row: dropping them all at once is exact (the guards hold it
    equal to the unpruned search)."""
    same_team = _team_limited(P)
    floor_eq = P.salary_min > 0
    prev_union = set().union(*P.prev) if (P.prev and P.max_overlap is not None) else set()
    keep_always = {r.rid for rr in P.forced.values() for r in rr}
    out = set()
    n_size = len(P.slots) + len(P.fixed)
    for i, p in enumerate(rows):
        if p.rid in keep_always:
            continue
        D_pids, union, games, teams = set(), set(p.slots), set(), set()
        for q in rows[:i]:                      # rows are sorted by the strict order: only earlier rows rank above
            if q.pid == p.pid or not (q.slots >= p.slots) or q.val < p.val:
                continue
            if (q.sal != p.sal) if floor_eq else (q.sal > p.sal):
                continue
            if same_team and q.team != p.team:
                continue
            if P.q_max is not None and q.q and not p.q:
                continue
            if P.unc_max is not None and q.unc and not p.unc:
                continue
            if q.pid in prev_union:
                continue
            D_pids.add(q.pid)
            union |= q.slots
            games.add(q.game)
            teams.add(q.team)
        if not D_pids:
            continue
        need = len(union) if classic else n_size
        if len(D_pids) < need:
            continue
        if not same_team:
            if P.min_teams >= 2 and len(teams) == 1 and p.team not in teams:
                continue
            if P.min_games >= 2 and len(games) == 1 and p.game not in games:
                continue
        out.add(p.rid)
    return out


def _tables(rows, K, B, every):
    """Suffix knapsack tables: tab[c][k][b] = the best total value of k rows taken from rows[c*every:] with salary
    units <= b, positions and duplicate players relaxed (an upper bound for any completion). -inf when no k fit."""
    NEG = float("-inf")
    cur = [[0.0] * (B + 1)] + [[NEG] * (B + 1) for _ in range(K)]
    snaps = {}
    n = len(rows)
    last_c = (n - 1) // every if n else 0
    snaps[last_c + 1] = [list(x) for x in cur]
    for j in range(n - 1, -1, -1):
        r = rows[j]
        s, v = r.su, r.val
        if s <= B:
            for k in range(K, 0, -1):
                prev, row = cur[k - 1], cur[k]
                if s:
                    shifted = prev[:B + 1 - s]
                    tail = row[s:]
                    row[s:] = [a if a >= b + v else b + v for a, b in zip(tail, shifted)]
                else:
                    cur[k] = [a if a >= b + v else b + v for a, b in zip(row, prev)]
        if j % every == 0:
            snaps[j // every] = [list(x) for x in cur]
    return snaps


def _top_values(rows, K, every):
    """The value-only bound (the reference search's): tab[c][k] = the sum of the k best values in rows[c*every:]."""
    snaps = {}
    n = len(rows)
    for c in range((n - 1) // every + 2):
        vals = sorted((r.val for r in rows[c * every:]), reverse=True)
        acc, t = [0.0], 0.0
        for k in range(K):
            if k < len(vals):
                t += vals[k]
                acc.append(t)
            else:
                acc.append(float("-inf"))
        snaps[c] = acc
    return snaps


def solve(P):
    """The best lineup for Problem P: {rows: [_Row], value, proven, nodes, pruned, seconds} or None when no
    lineup satisfies every rule. `proven` is False only when the time limit stopped the search."""
    t0 = time.time()
    classic = "CPT" not in P.slots and not any(r.kind == "CPT" for r in P.fixed)
    fixed_pids = {r.pid for r in P.fixed}
    rows = [r for r in P.rows if r.pid not in fixed_pids]
    # DraftKings' minimums can only be met by players there to pick: when the usable players (and the fixed ones)
    # cover fewer games or teams than the rules need, no lineup exists -- said at once. On 2026-12-05 the 8 PM game's
    # players were all held for a confirmation, the 5:30 game alone was left, and the server's 4 s ran out before
    # the search could PROVE there was no lineup: "the time limit stopped the search" on the owner's default build
    # (2.7 s here to prove it; the server's one core is slower). Exact: a lineup's players come from these rows.
    have_g = {r.game for r in rows} | {r.game for r in P.fixed}
    have_t = {r.team for r in rows} | {r.team for r in P.fixed}
    if (P.min_games and len(have_g) < P.min_games) or len(have_t) < P.min_teams:
        return None
    # the strict order dominance ranks by: value, then cheaper, then the row's stable id
    rows.sort(key=lambda r: (-r.val, r.sal, r.uid))
    dropped = _dominated(P, rows, classic) if P.prune else set()
    rows = [r for r in rows if r.rid not in dropped]
    if P.order != "value":                 # the reference search walks another order (salary high to low)
        rows.sort(key=lambda r: (-r.sal, -r.val, r.uid))
    forced = {pid: [r for r in rr if r.rid not in dropped and r.pid not in fixed_pids]
              for pid, rr in P.forced.items() if pid not in fixed_pids}
    if any(not v for v in forced.values()):
        return None
    forced_rids = {r.rid for rr in forced.values() for r in rr}
    free = [r for r in rows if r.pid not in forced]
    K = len(P.slots)
    if K - len(forced) < 0:
        return None
    # salary units: the gcd of every salary and the cap (DraftKings prices in $100s: 500 units), else $100 floors
    import functools
    g = functools.reduce(math.gcd, [P.cap] + [r.sal for r in rows] + [r.sal for r in P.fixed])
    unit = g if g and P.cap // g <= 2000 else 100
    for r in rows:
        r.su = r.sal // unit
    classes, cls_of = [], {}
    for r in rows:
        if r.slots not in cls_of:
            cls_of[r.slots] = len(classes)
            classes.append(r.slots)
        r.cls = cls_of[r.slots]
    memo = {}

    def feasible(counts):
        t = tuple(counts)
        v = memo.get(t)
        if v is None:
            v = memo[t] = _match(classes, counts, P.slots)
        return v

    fixed_sal = sum(r.sal for r in P.fixed)
    team_n0 = collections.Counter(r.team for r in P.fixed)
    game_n0 = collections.Counter(r.game for r in P.fixed)
    q0 = sum(1 for r in P.fixed if r.q)
    u0 = sum(1 for r in P.fixed if r.unc)
    ov0 = [len(fixed_pids & m) for m in P.prev]
    every = 4
    best = {"val": float("-inf"), "rows": None}
    stats = {"nodes": 0, "stopped": False}
    deadline = t0 + max(0.05, P.time_s)

    def team_ok(team, n):
        cap_t = P.team_caps.get(team)
        if cap_t is not None and n > cap_t:
            return False
        return P.team_max is None or n <= P.team_max

    def game_ok(game, n):
        cap_g = P.game_caps.get(game)
        if cap_g is not None and n > cap_g:
            return False
        return P.game_max is None or n <= P.game_max

    def run(cands, base_rows):
        n = len(cands)
        k_need = K - len(base_rows)
        B = max(0, (P.cap - fixed_sal - sum(r.sal for r in base_rows)) // unit)
        if P.bound == "table":
            tabs = _tables(cands, k_need, B, every)
        else:
            tabs = _top_values(cands, k_need, every)
        last = (n - 1) // every + 1          # the empty suffix's table (0 when there are no candidates)

        def ub(j, k, b):
            c = j // every if j < n else last
            t = tabs.get(c)
            if t is None:
                t = tabs[last]
            if P.bound == "table":
                return t[k][b if b <= B else B] if b >= 0 else float("-inf")
            return t[k]
        counts = [0] * len(classes)
        team_n = collections.Counter(team_n0)
        game_n = collections.Counter(game_n0)
        pids = set(fixed_pids)
        ov = list(ov0)
        state = {"q": q0, "u": u0}
        for r in base_rows:
            counts[r.cls] += 1
            team_n[r.team] += 1
            game_n[r.game] += 1
            pids.add(r.pid)
            state["q"] += r.q
            state["u"] += r.unc
            for m, M in enumerate(P.prev):
                if r.pid in M:
                    ov[m] += 1
        if not feasible(counts):
            return
        for t, c_ in team_n.items():
            if not team_ok(t, c_):
                return
        for gm, c_ in game_n.items():
            if not game_ok(gm, c_):
                return
        if P.q_max is not None and state["q"] > P.q_max or P.unc_max is not None and state["u"] > P.unc_max:
            return
        if P.max_overlap is not None and any(o > P.max_overlap for o in ov):
            return
        chosen = list(base_rows)
        sal0 = fixed_sal + sum(r.sal for r in base_rows)
        val0 = sum(r.val for r in base_rows)
        if sal0 > P.cap:
            return

        def leaf(sal, val):
            if sal < P.salary_min:
                return
            if len(team_n) < P.min_teams or (P.min_games and len(game_n) < P.min_games):
                return
            if val > best["val"] + _EPS:
                best["val"], best["rows"] = val, list(chosen)

        def rec(start, k, sal, val):
            if k == 0:
                leaf(sal, val)
                return
            stats["nodes"] += 1
            if not (stats["nodes"] & 1023) and time.time() > deadline:
                stats["stopped"] = True
            if stats["stopped"]:
                return
            b = (P.cap - sal) // unit
            for j in range(start, n - k + 1):
                if val + ub(j, k, b) <= best["val"] + _EPS:
                    break
                r = cands[j]
                if r.pid in pids or sal + r.sal > P.cap:
                    continue
                if val + r.val + ub(j + 1, k - 1, (P.cap - sal - r.sal) // unit) <= best["val"] + _EPS:
                    continue
                if not team_ok(r.team, team_n[r.team] + 1) or not game_ok(r.game, game_n[r.game] + 1):
                    continue
                if r.q and P.q_max is not None and state["q"] + 1 > P.q_max:
                    continue
                if r.unc and P.unc_max is not None and state["u"] + 1 > P.unc_max:
                    continue
                if P.max_overlap is not None and any(r.pid in M and ov[m] + 1 > P.max_overlap
                                                     for m, M in enumerate(P.prev)):
                    continue
                counts[r.cls] += 1
                if not feasible(counts):
                    counts[r.cls] -= 1
                    continue
                pids.add(r.pid)
                team_n[r.team] += 1
                game_n[r.game] += 1
                state["q"] += r.q
                state["u"] += r.unc
                hit = [m for m, M in enumerate(P.prev) if r.pid in M]
                for m in hit:
                    ov[m] += 1
                chosen.append(r)
                rec(j + 1, k - 1, sal + r.sal, val + r.val)
                chosen.pop()
                for m in hit:
                    ov[m] -= 1
                state["q"] -= r.q
                state["u"] -= r.unc
                game_n[r.game] -= 1
                if not game_n[r.game]:
                    del game_n[r.game]
                team_n[r.team] -= 1
                if not team_n[r.team]:
                    del team_n[r.team]
                pids.discard(r.pid)
                counts[r.cls] -= 1
                if stats["stopped"]:
                    return
        if k_need == 0:
            leaf(sal0, val0)
        else:
            rec(0, k_need, sal0, val0)

    import itertools
    combos = itertools.product(*[forced[pid] for pid in sorted(forced)]) if forced else [()]
    for combo in combos:
        if stats["stopped"]:
            break
        if len({r.pid for r in combo}) != len(combo):
            continue
        cands = [r for r in free if r.rid not in forced_rids]
        run(cands, list(combo))
    out = {"rows": best["rows"], "value": best["val"] if best["rows"] is not None else None,
           "proven": not stats["stopped"], "stopped": stats["stopped"], "nodes": stats["nodes"],
           "pruned": len(dropped), "candidates": len(rows), "seconds": round(time.time() - t0, 3)}
    if best["rows"] is None and not stats["stopped"]:
        return None                      # PROVEN: no lineup satisfies every rule
    return out                           # rows None here means the time limit stopped it before any lineup


def _stopped_why():
    return ("the time limit stopped the search before it found a lineup (nothing is proven either way; try a "
            "longer time limit)")


# ---- from a slate to a problem ---------------------------------------------------------------------------------
def _obj_value(objective, proj, floor_q=25, ceil_q=90):
    fp = proj["fp"]
    if objective in ("mean", "value"):
        return fp["mean"]
    if objective == "median":
        return fp["median"]
    if objective == "floor":
        return fp["p10"] if floor_q == 10 else fp["p25"]
    if objective == "ceiling":
        return fp["p95"] if ceil_q == 95 else fp["p90"]
    return None


def _rows_for(slate, proj, objective, opts, exclude=(), lam=0.0):
    """The candidate rows (one a classic player; a CPT and a UTIL row a showdown player), valued for the
    objective, with everyone the rules or the owner's settings keep out left out -- and why, per player."""
    rows, why_out = [], {}
    showdown = slate["mode"] == "showdown"
    gates = opts.get("gates") or {}
    for p in slate["players"]:
        pid = p["pid"]
        pr = proj.get(pid)
        if pid in exclude:
            why_out[pid] = "excluded by you"
            continue
        if pr is None:
            why_out[pid] = "no projection"
            continue
        g = gates.get(pid)
        if g is None or not g["allowed"]:        # nba_availability.filter_pool said no (or was never asked)
            why_out[pid] = _gate_word(g)
            continue
        q = g["decision"] == "confirm"           # in only because the owner confirmed him: counts toward q_max
        v = _obj_value(objective, pr, opts.get("floor_q", 25), opts.get("ceil_q", 90))
        if v is None:
            why_out[pid] = f"the projection has no {objective} figure"
            continue
        unc = uncertain_rotation(pr)
        if objective == "value":
            v = v - lam * p["salary"]
        if showdown:
            rows.append(_Row(len(rows), pid, frozenset(("UTIL",)), p["salary"], v, p["team"], p["game"], q, unc,
                             p["start_ts"], "UTIL", 2 * pid))
            cv = (pr["fp"]["mean"] * CPT_MULT - lam * p["cpt_salary"]) if objective == "value" else v * CPT_MULT
            rows.append(_Row(len(rows), pid, frozenset(("CPT",)), p["cpt_salary"], cv, p["team"], p["game"], q, unc,
                             p["start_ts"], "CPT", 2 * pid + 1))
        else:
            rows.append(_Row(len(rows), pid, p["slots"], p["salary"], v, p["team"], p["game"], q, unc, p["start_ts"],
                             "classic", pid))
    return rows, why_out


def _describe(slate, proj, placed, worlds, objective, n_worlds, gates=None, keep=None):
    """placed: [(slot name, row)] in DraftKings' slot order -> the lineup dict. `keep`: see _lineup_sims."""
    P = slate["players"]
    gates = gates or {}
    out, tot = [], collections.Counter()
    for slot, r in placed:
        p = P[r.pid]
        pr = proj.get(r.pid) or {}
        mult = CPT_MULT if slot == "CPT" else 1.0
        upload = p["cpt_id"] if slot == "CPT" else p["id"]
        sal = p["cpt_salary"] if slot == "CPT" else p["salary"]
        fp = pr.get("fp") or {}
        row = {"slot": slot, "id": upload, "pid": r.pid, "name": p["name"], "team": p["team"], "opp": p["opp"],
               "game": p["game"], "start_ts": p["start_ts"], "salary": sal, "status": p["status"],
               "avail": _AVAIL.get((gates.get(r.pid) or {}).get("decision"), "unknown"),
               "flag": (gates.get(r.pid) or {}).get("flag"), "uncertain": uncertain_rotation(pr),
               "positions": p["positions"],
               "mean": _r2(fp.get("mean"), mult), "median": _r2(fp.get("median"), mult),
               "p25": _r2(fp.get("p25"), mult), "p90": _r2(fp.get("p90"), mult)}
        out.append(row)
        tot["salary"] += sal
        for k in ("mean", "median", "p25", "p90"):
            if row[k] is not None:
                tot[k] += row[k]
    res = {"lineup": out, "salary": tot["salary"], "remaining": CAP - tot["salary"],
           "sum_mean": round(tot["mean"], 2), "sum_median": round(tot["median"], 2),
           "sum_p25": round(tot["p25"], 2), "sum_p90": round(tot["p90"], 2),
           "teams": sorted({x["team"] for x in out}), "games": sorted({x["game"] for x in out})}
    if worlds and n_worlds:
        res["simulated"] = _lineup_sims(placed, worlds, n_worlds, keep=keep)
    return res


_AVAIL = {"ok": "ok", "confirm": "confirmed", "blocked": "out"}     # a built lineup's confirm-level men were confirmed


def _r2(v, mult=1.0):
    return None if v is None else round(v * mult, 2)


def _quarter(w):
    """An integer-typed array of worlds is in quarter points (nba_dfs_proj.WORLDS_SCALE)."""
    return isinstance(w, array.array) and w.typecode in ("h", "i", "l")


def _world_totals(placed, worlds, n):
    """The lineup's score in each of the projection's shared worlds, in world order (array of doubles), or None when
    a player has no worlds. Each world's total is the SAME arithmetic _lineup_sims always did (slot by slot, captain
    at 1.5x, an integer array in quarter points), so the figures below are unchanged."""
    tot = [0.0] * n
    for slot, r in placed:
        w = worlds.get(r.pid)
        if w is None or len(w) != n:
            return None
        m = (CPT_MULT if slot == "CPT" else 1.0) * (QUARTER if _quarter(w) else 1.0)
        tot = [a + m * b for a, b in zip(tot, w)]
    return array.array("d", tot)


def _lineup_sims(placed, worlds, n, keep=None):
    """The lineup's own simulated distribution off the projection's worlds (the captain at 1.5x; an integer array is
    in quarter points). `keep`, a list, receives the unsorted world totals (the portfolio report's input)."""
    w_tot = _world_totals(placed, worlds, n)
    if w_tot is None:
        return None
    if keep is not None:
        keep.append(w_tot)
    tot = sorted(w_tot)

    def q(x):
        return round(tot[min(n - 1, max(0, int(round(x * (n - 1)))))], 2)
    return {"n_worlds": n, "mean": round(sum(tot) / n, 2), "p10": q(0.10), "p25": q(0.25), "p50": q(0.50),
            "p75": q(0.75), "p90": q(0.90), "p95": q(0.95), "label": "simulated"}


def _place(slate, rows, slot_list, fixed_pairs=()):
    """[(slot, row)] in DraftKings' slot order: fixed rows keep their slots, the rest take the open ones with
    the latest starters in the most flexible slots (_assign)."""
    full = list(slate["slots"])
    taken = {}
    for slot_idx, r in fixed_pairs:
        taken[slot_idx] = r
    open_idx = [i for i in range(len(full)) if i not in taken]
    start_of = {p["pid"]: p["start_ts"] for p in slate["players"]}
    if slate["mode"] == "showdown":
        cpt = [r for r in rows if r.kind == "CPT"]
        utl = sorted([r for r in rows if r.kind != "CPT"], key=lambda r: (-r.sal, r.uid))
        seq = cpt + utl
        placed = list(taken.items())
        for i, r in zip(open_idx, seq):
            placed.append((i, r))
        placed.sort(key=lambda t: t[0])
        return [(full[i], r) for i, r in placed]
    pick = _assign(rows, [full[i] for i in open_idx], start_of)
    if pick is None:
        return None
    placed = list(taken.items()) + [(open_idx[pick[k]], rows[k]) for k in range(len(rows))]
    placed.sort(key=lambda t: t[0])
    return [(full[i], r) for i, r in placed]


def _settings(raw, slate):
    """The owner's build settings, normalised; ValueError with the setting named on a bad one."""
    raw = raw or {}
    n = len(slate["slots"])

    def num(k, lo, hi, default=None, cast=int):
        v = raw.get(k)
        if v in (None, ""):
            return default
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{k} must be a number")
        if not math.isfinite(f):
            raise ValueError(f"{k} must be a number")
        if cast is int and f != int(f):
            raise ValueError(f"{k} must be a whole number")
        f = cast(f)
        if not lo <= f <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}")
        return f
    obj = raw.get("objective") or "mean"
    if obj not in OBJECTIVES:
        raise ValueError(f"objective must be one of {', '.join(OBJECTIVES)}")
    q = raw.get("questionable") or "exclude"
    if q != "exclude":
        # nba_availability: doubtful / questionable / unknown / stale players are confirmed ONE BY ONE, by id
        raise ValueError("questionable players are never allowed as a group: confirm each one by id (confirmed)")
    out = {"objective": obj, "questionable": q,
           "floor_q": num("floor_q", 10, 25, 25), "ceil_q": num("ceil_q", 90, 95, 90),
           "n": num("n", 1, MAX_UPLOAD_ROWS, 1), "q_max": num("q_max", 0, n, None),
           "uncertain_max": num("uncertain_max", 0, n, None),
           "salary_min": num("salary_min", 0, CAP, 0), "salary_max": num("salary_max", 1, CAP, CAP),
           "min_unique": num("min_unique", 1, n, 1), "max_exposure": num("max_exposure", 1, 100, 100),
           "team_max": num("team_max", 1, n, None), "game_max": num("game_max", 1, n, None),
           "team_stack": num("team_stack", 2, n, 3), "team_exposure": num("team_exposure", 0, 100, None),
           "game_stack": num("game_stack", 2, n, 4), "game_exposure": num("game_exposure", 0, 100, None),
           "time_s": _time_cap(num("time_s", 0.2, 60, SOLVE_TIME_S, float))}
    if out["floor_q"] not in (10, 25) or out["ceil_q"] not in (90, 95):
        raise ValueError("floor_q is 10 or 25 and ceil_q is 90 or 95")
    if out["salary_min"] > out["salary_max"]:
        raise ValueError("salary_min is above salary_max")
    for k in ("locks", "excludes", "captains", "confirmed"):
        v = raw.get(k) or []
        if not isinstance(v, (list, tuple)) or len(v) > (400 if k == "confirmed" else 60):
            raise ValueError(f"{k} must be a list of ids (60 at most)")
        out[k] = [str(x).strip() for x in v if str(x).strip()]
    expo = raw.get("exposure") or {}
    if not isinstance(expo, dict) or len(expo) > 120:
        raise ValueError("exposure must be {id: {min, max}} (120 players at most)")
    out["exposure"] = {}
    for k, v in expo.items():
        if not isinstance(v, dict):
            raise ValueError("each exposure is {min, max}")
        try:
            lo = 0.0 if v.get("min") in (None, "") else float(v.get("min"))
            hi = 100.0 if v.get("max") in (None, "") else float(v.get("max"))
        except (TypeError, ValueError):
            raise ValueError(f"exposure for {k}: min and max are whole percentages")
        if not (math.isfinite(lo) and math.isfinite(hi)) or lo != int(lo) or hi != int(hi):
            raise ValueError(f"exposure for {k}: min and max are whole percentages")
        lo, hi = int(lo), int(hi)
        if not 0 <= lo <= hi <= 100:
            raise ValueError(f"exposure for {k}: min and max are 0-100 with min <= max")
        out["exposure"][str(k)] = (lo, hi)
    return out


def _pid_of(slate, ident):
    """A player's pid from an upload id (either showdown row) or None."""
    hit = slate["rows"].get(str(ident).strip())
    return None if hit is None else hit[0]


@_one_search
def build(slate, proj_joined, settings=None, n=None, now=None, diagnostics=True):
    """A portfolio of `n` lineups (default the settings' n), each the EXACT best remaining lineup given the earlier
    ones and the owner's rules -- sequential, so the portfolio as a whole is not jointly optimal, and it says so.

    Settings (all optional): objective, confirmed (ids of players the availability gate holds for a confirmation)
    and q_max (the most confirmed players a lineup), uncertain_max, salary_min /
    salary_max, locks / excludes / captains (ids; captains = showdown players locked AS captain), exposure
    {id: {min, max}} and max_exposure (% of the entries), min_unique (players each lineup must differ by),
    team_max / game_max (per lineup), team_exposure (% of entries a team may hold team_stack+ players in; on a
    showdown the captain's team), game_exposure (% of entries with game_stack+ players from one game).
    Returns {lineups, notes, refused?, ...}; ValueError on a malformed setting."""
    if not proj_joined or not proj_joined.get("available"):
        return {"error": (proj_joined or {}).get("why") or "projections are unavailable", "lineups": []}
    S = _settings(settings, slate)
    n = int(n or S["n"])
    t0 = time.time()
    now = t0 if now is None else now
    proj = proj_joined["players"]
    conf = confirmed_ids(slate, S["confirmed"])
    gates = gate_pool(slate, proj_joined, now=now, confirmed=conf)
    showdown = slate["mode"] == "showdown"
    notes, refused = [], []
    lock_pids, ex_pids, cpt_pids = [], set(), []
    for k, dest in (("locks", lock_pids), ("captains", cpt_pids)):
        for ident in S[k]:
            pid = _pid_of(slate, ident)
            if pid is None:
                raise ValueError(f"{k}: id {ident} is not in this file")
            if pid not in dest:
                dest.append(pid)
    if cpt_pids and not showdown:
        raise ValueError("a captain lock is for showdown files")
    if len(cpt_pids) > 1:
        raise ValueError("one captain a lineup")
    for ident in S["excludes"]:
        pid = _pid_of(slate, ident)
        if pid is None:
            raise ValueError(f"excludes: id {ident} is not in this file")
        ex_pids.add(pid)
    for pid in lock_pids + cpt_pids:
        p = slate["players"][pid]
        if pid in ex_pids:
            raise ValueError(f"{p['name']} is both locked and excluded")
        if pid not in proj:
            raise ValueError(f"{p['name']} is locked but has no projection")
        g = gates[pid]
        if g["decision"] == "blocked":
            raise ValueError(f"{p['name']} cannot be locked: {g['reason']} (OUT never enters a lineup)")
        if not g["allowed"]:
            raise ValueError(f"{p['name']} needs your confirmation before he can be locked: {g['reason']}")
    expo_pid = {}
    for ident, (lo, hi) in S["exposure"].items():
        pid = _pid_of(slate, ident)
        if pid is None:
            raise ValueError(f"exposure: id {ident} is not in this file")
        expo_pid[pid] = (lo, hi)
        if lo > 0 and pid not in lock_pids and pid not in cpt_pids:
            p = slate["players"][pid]
            if pid in ex_pids:
                raise ValueError(f"{p['name']} has a minimum exposure and is excluded")
            if pid not in proj:
                raise ValueError(f"{p['name']} has a minimum exposure but no projection")
            g = gates[pid]
            if g["decision"] == "blocked":
                raise ValueError(f"{p['name']} cannot have a minimum exposure: {g['reason']}")
            if not g["allowed"]:
                # a minimum is a choice of SOME lineups; it is no confirmation of the player himself
                raise ValueError(f"{p['name']} needs your confirmation before he can have a minimum exposure: "
                                 f"{g['reason']}")
    import dfs_portfolio
    max_n = {pid: dfs_portfolio.cap_count(hi, n) for pid, (lo, hi) in expo_pid.items()}
    min_n = {pid: -(-lo * n // 100) for pid, (lo, hi) in expo_pid.items() if lo > 0}
    g_cap = dfs_portfolio.cap_count(S["max_exposure"], n) if S["max_exposure"] < 100 else None
    team_cap_n = dfs_portfolio.cap_count(S["team_exposure"], n) if S["team_exposure"] is not None else None
    game_cap_n = dfs_portfolio.cap_count(S["game_exposure"], n) if S["game_exposure"] is not None else None
    opts = {"gates": gates, "floor_q": S["floor_q"], "ceil_q": S["ceil_q"]}
    used = collections.Counter()
    team_hits, game_hits = collections.Counter(), collections.Counter()
    lineups, prev = [], []
    all_teams = {p["team"] for p in slate["players"]}
    all_games = {p["game"] for p in slate["players"]}
    w_totals = []                  # the first REPORT_WORLD_LINEUPS lineups' world totals (the portfolio report)
    worlds = proj_joined.get("worlds")
    n_w = proj_joined.get("n_worlds") or 0
    deadline = t0 + PORTFOLIO_TIME_S
    for i in range(n):
        left = n - i
        excl = set(ex_pids)
        # every capped player, counted or not: a 0% cap keeps a man out of lineup 1 too (Opus's review: the loop ran
        # over `used` only, so a man at 0% made the first lineup and the report called him "at his cap")
        for pid in set(used) | set(max_n):
            cap_p = max_n.get(pid, g_cap)
            if pid in lock_pids or pid in cpt_pids:
                continue
            if cap_p is not None and used[pid] >= cap_p:
                excl.add(pid)
        force = list(lock_pids) + list(cpt_pids)
        for pid, need in min_n.items():
            if need - used[pid] >= left and pid not in force:
                force.append(pid)
        team_caps = {}
        if team_cap_n is not None:
            for t in set(team_hits) | (all_teams if team_cap_n <= 0 else set()):
                if team_hits[t] >= team_cap_n:          # 0%: no team may hold a stack, from lineup 1 on
                    team_caps[t] = S["team_stack"] - 1
        game_caps = {}
        if game_cap_n is not None and not showdown:
            for gm in set(game_hits) | (all_games if game_cap_n <= 0 else set()):
                if game_hits[gm] >= game_cap_n:
                    game_caps[gm] = S["game_stack"] - 1
        sol, how = _solve_one(slate, proj, S, opts, excl, force, cpt_pids, team_caps, game_caps, prev,
                              min(S["time_s"], max(0.2, deadline - time.time())), team_cap_n)
        if sol is None:
            refused.append(f"lineup {i + 1}: {how}")
            break
        placed = _place(slate, sol["rows"], slate["slots"])
        keep = w_totals if len(w_totals) < REPORT_WORLD_LINEUPS and len(w_totals) == len(lineups) else None
        lu = _describe(slate, proj, placed, worlds, S["objective"], n_w, gates, keep=keep)
        lu.update(objective=S["objective"], objective_value=round(sol["value"], 4), proven=sol["proven"],
                  nodes=sol["nodes"], pruned=sol["pruned"], candidates=sol["candidates"], seconds=sol["seconds"],
                  dinkelbach=sol.get("dinkelbach"))
        lu["explain"] = _explain(slate, proj, lu, sol, S, prev, lock_pids, cpt_pids, force)
        lineups.append(lu)
        ids = frozenset(r.pid for r in sol["rows"])
        prev.append(ids)
        for pid in ids:
            used[pid] += 1
        tc = collections.Counter(r.team for r in sol["rows"])
        if showdown:
            ct = next(r.team for r in sol["rows"] if r.kind == "CPT")
            team_hits[ct] += 1
        else:
            for t, c in tc.items():
                if c >= S["team_stack"]:
                    team_hits[t] += 1
            for gm, c in collections.Counter(r.game for r in sol["rows"]).items():
                if c >= S["game_stack"]:
                    game_hits[gm] += 1
        if time.time() > deadline and i + 1 < n:
            refused.append(f"stopped after {i + 1} lineups: the portfolio's {PORTFOLIO_TIME_S:.0f} s budget on this "
                           "server is spent (a larger portfolio is the PC's work)")
            break
    for pid, need in min_n.items():
        if used[pid] < need:
            refused.append(f"{slate['players'][pid]['name']}: minimum exposure {need} entries not reached "
                           f"({used[pid]})")
    restrictions = None
    if lineups and diagnostics:
        try:
            first_force = list(lock_pids) + list(cpt_pids) + [pid for pid, need in min_n.items()
                                                              if need >= n and pid not in lock_pids + cpt_pids]
            restrictions = restriction_report(slate, proj, S, opts, ex_pids, first_force, cpt_pids, lineups,
                                              used, max_n, g_cap, team_hits, team_cap_n, game_hits, game_cap_n,
                                              budget_s=max(0.0, min(RESTRICT_CHECK_S, deadline + 4.0 - time.time())))
        except Exception as e:                    # display only: the report never costs the lineups
            errlog.note("NBADFS-restrict", e)
    conc = None
    report = None
    if lineups:
        conc = dfs_portfolio.concentration([{"lineup": lu["lineup"]} for lu in lineups])
        try:
            report = portfolio_report(lineups, w_totals if len(w_totals) == min(len(lineups),
                                                                                REPORT_WORLD_LINEUPS) else [],
                                      mode=slate["mode"], n_games=len(all_games))
        except Exception as e:                    # display only: a failed report never costs the lineups
            errlog.note("NBADFS-report", e)
    held = [slate["players"][pid]["name"] for pid, g in gates.items() if g["decision"] == "confirm" and not g["allowed"]
            and pid in proj]
    return {"mode": slate["mode"], "objective": S["objective"], "lineups": lineups, "requested": n,
            "notes": notes, "refused": refused, "concentration": conc,
            "availability": {"gate": "nba_availability.filter_pool", "blocked": sum(
                g["decision"] == "blocked" for g in gates.values()), "needs_confirmation": len(held),
                "needs_confirmation_names": held[:40], "confirmed": sorted(
                    slate["players"][pid]["name"] for pid, g in gates.items() if g["decision"] == "confirm"
                    and g["allowed"])},
            "portfolio": report,
            "restrictions": restrictions,
            "proven_all": all(lu["proven"] for lu in lineups) if lineups else False,
            "sequential": n > 1, "seconds": round(time.time() - t0, 3),
            "settings": {k: v for k, v in S.items() if k not in ("exposure",)},
            "labels": {"objective": _OBJ_LABEL[S["objective"]],
                       "portfolio": "each lineup is the exact best under your rules GIVEN the lineups before it; "
                                    "the set as a whole is built in order, not jointly"},
            "ownership": "not modelled yet"}


RESTRICT_CHECK_S = 3.0            # the most the "did it change the result?" re-solves may take, in all


# What each build setting does, in the owner's words where he asked (5.4: "unsure whether Game Size controls the
# number of teams represented in a lineup" -- it does not). One line a setting; the card shows them.
SETTING_HELP = {
    "n": "How many lineups to build. Each is the exact best under your rules GIVEN the lineups before it.",
    "min_unique": "Every two lineups must differ by at least this many players (1 = only not identical).",
    "max_exposure": "No player may be in more than this % of the lineups (per-player limits in his row win).",
    "salary_min": "Each lineup uses at least this much salary.",
    "salary_max": "Each lineup uses at most this much salary (DraftKings' cap is $50,000).",
    "q_max": "At most this many players you confirmed by hand (doubtful, questionable, unknown or stale) in a lineup.",
    "uncertain_max": "At most this many players whose rotation role the projection flags as uncertain, per lineup.",
    "team_max": "At most this many players from ONE team in a lineup. This is the setting that limits a team.",
    "game_max": "At most this many players from ONE game in a lineup. This is the setting that limits a game.",
    "team_exposure": "At most this % of lineups may hold a STACK from one team (stack = the 'stack size' below). "
                     "Off unless set.",
    "team_stack": "Only used by 'team stack exp%': how many players from one team count as a stack. Alone it "
                  "does nothing.",
    "game_exposure": "At most this % of lineups may hold 'game size' or more players from one game. Off unless "
                     "set.",
    "game_stack": "Only used by 'game exp%': how many players from one game count. It does NOT set how many teams "
                  "or games a lineup uses -- use 'max per team' / 'max per game' for that. Alone it does nothing.",
}
# DraftKings' own rules the optimizer always applies (never a setting): the cap, the slots, and on a classic slate
# players from at least two games.


def restriction_report(slate, proj, S, opts, ex_pids, force, cpt_pids, lineups, used, max_n, g_cap, team_hits,
                       team_cap_n, game_hits, game_cap_n, budget_s=RESTRICT_CHECK_S):
    """For every build setting: is it ACTIVE (not its off value), and did it affect the result? (5.4)

    - A per-lineup limit (salary min/max, max per team/game, max confirmed, max uncertain role) is checked by
      solving lineup 1 again WITHOUT it: "changed lineup 1" with the objective it would have had, or "did not change
      lineup 1" (it may still bind a later lineup), or "not checked" when the time budget ran out.
    - A portfolio limit (unique, exposures) is checked by whether it BOUND: a pair at exactly the minimum
      difference, a player / team / game at its cap. Bound means it held a lineup back; whether a different
      portfolio would have scored more needs a rebuild, which this does not do.
    - A setting that only modifies another (stack size, game size) is inactive while its parent is off."""
    t_end = time.time() + max(0.0, budget_s)
    rows = []
    n = len(lineups)
    showdown = slate["mode"] == "showdown"
    size = len(slate["slots"])
    v1 = lineups[0].get("objective_value") if lineups else None
    off_val = {"salary_min": 0, "salary_max": CAP, "team_max": None, "game_max": None, "q_max": None,
               "uncertain_max": None}
    for k in ("salary_min", "salary_max", "team_max", "game_max", "q_max", "uncertain_max"):
        active = S.get(k) != off_val[k]
        r = {"key": k, "value": S.get(k), "active": active, "help": SETTING_HELP.get(k)}
        if not active:
            r["effect"] = "off"
        elif not lineups[0].get("proven"):
            r["effect"] = "not checked (lineup 1 was not proven optimal)"   # a re-solve could win on time alone
        elif v1 is None or time.time() >= t_end:
            r["effect"] = "not checked (time)"
        else:
            S2 = dict(S, **{k: off_val[k]})
            try:
                sol, _why = _solve_one(slate, proj, S2, opts, set(ex_pids), list(force), cpt_pids, {}, {}, [],
                                       max(0.2, min(1.0, t_end - time.time())))
            except Exception as e:
                errlog.note("NBADFS-restrict", e)
                sol = None
            if sol is None or not sol.get("proven"):
                r["effect"] = "not checked (time)"
            elif round(sol["value"], 4) > v1 + 1e-3:          # v1 is stored to 4 decimals
                r["effect"] = "changed lineup 1"
                r["without"] = round(sol["value"], 4)
                r["with"] = v1
            else:
                r["effect"] = "did not change lineup 1"
        rows.append(r)
    sets = [{x.get("pid") for x in lu.get("lineup") or []} for lu in lineups]
    mu = S.get("min_unique") or 1
    r = {"key": "min_unique", "value": mu, "active": mu > 1, "help": SETTING_HELP["min_unique"]}
    if mu > 1 and n >= 2:
        least = min(size - len(sets[i] & sets[j]) for i in range(n) for j in range(i + 1, n))
        r["effect"] = "bound" if least == mu else "not binding"
        r["detail"] = f"the closest two lineups differ by {least} players"
    else:
        r["effect"] = "off" if mu <= 1 else "not binding (one lineup)"
    rows.append(r)
    caps = {pid: c for pid, c in max_n.items() if c < n}            # a cap of every lineup caps nothing
    r = {"key": "max_exposure", "value": S.get("max_exposure"),
         "active": (g_cap is not None and g_cap < n) or bool(caps), "help": SETTING_HELP["max_exposure"]}
    at = []
    for pid in set(used) | set(caps):                # a 0% cap binds a man who never entered
        c = used.get(pid, 0)
        cap = caps.get(pid, g_cap if pid not in max_n else None)
        if cap is not None and cap < n and c >= cap and pid not in force:
            at.append(slate["players"][pid]["name"])
    if r["active"]:
        r["effect"] = "bound" if at else "not binding"
        if at:
            r["detail"] = "at their cap: " + ", ".join(sorted(at)[:12])
    else:
        r["effect"] = "off"
    rows.append(r)
    for k, hits, cap_n, size_k in (("team_exposure", team_hits, team_cap_n, "team_stack"),
                                   ("game_exposure", game_hits, game_cap_n, "game_stack")):
        if showdown and k == "game_exposure":
            continue
        r = {"key": k, "value": S.get(k), "active": cap_n is not None, "help": SETTING_HELP[k]}
        if cap_n is None:
            r["effect"] = "off"
        elif cap_n <= 0:
            r["effect"] = "bound"
            r["detail"] = "0%: no lineup may hold one"
        else:
            full = sorted(str(t) for t, c in hits.items() if c >= cap_n)
            r["effect"] = "bound" if full else "not binding"
            if full:
                r["detail"] = "at their cap: " + ", ".join(full[:12])
        rows.append(r)
        if not showdown:
            rows.append({"key": size_k, "value": S.get(size_k), "active": cap_n is not None,
                         "help": SETTING_HELP[size_k],
                         "effect": "used by " + k.replace("_", " ") if cap_n is not None
                         else f"inactive: '{k.replace('_', ' ')}' is off, so this does nothing"})
    return {"rows": rows, "always": "DraftKings' own rules always apply: the $50,000 cap, the slots"
            + ("" if showdown else ", and players from at least two games") + "."}


SCORE_MAX_LINEUPS = 3              # lineups one request scores on the worlds: ~0.24 s each at 50,000 worlds on one
                                   # core (Fable's timing), so a Check (one lineup) scores and an Export of many skips


class _Pid(object):
    __slots__ = ("pid",)

    def __init__(self, pid):
        self.pid = pid


def score_lineups(slate, proj_joined, lineups):
    """Each lineup (upload ids in DraftKings' slot order) scored on the projection's shared worlds, as a built
    lineup is (`_lineup_sims`: its own simulated spread, a showdown captain at 1.5x) -- the handoff's 7.4 for a
    lineup typed or edited by hand. None for a lineup with an id not in the file, a player without worlds, or no
    worlds at all. A request of more than SCORE_MAX_LINEUPS lineups (an Export) is not scored at all: the built
    lineups already carry their build-time spread."""
    worlds = (proj_joined or {}).get("worlds")
    n = (proj_joined or {}).get("n_worlds") or 0
    out = []
    if len(lineups or []) > SCORE_MAX_LINEUPS:
        return [None] * len(lineups)
    for lu in lineups or []:
        placed = []
        for ident in lu or []:
            hit = slate["rows"].get(str(ident).strip())
            if hit is None:
                placed = None
                break
            pid, kind = hit
            placed.append(("CPT" if kind == "CPT" else "UTIL", _Pid(pid)))
        out.append(_lineup_sims(placed, worlds, n) if placed and worlds and n else None)
    return out


COMPARE_TIME_S = 8.0               # the whole comparison's search time on the server, split over the objectives


def compare_objectives(slate, proj_joined, settings=None, now=None):
    """The handoff's 5.6, a research view: ONE lineup per objective (mean, median, floor, ceiling, value) under the
    owner's other settings, every one scored on the SAME simulated worlds (its own simulated spread, _lineup_sims),
    with how many players each shares with the mean lineup. Display only; nothing is entered or kept.

    Not a held-out test: the worlds are the ones the projection summarizes (its per-player quantiles, which the
    median / floor / ceiling objectives sum, come from them), and a higher simulated p90 is not a contest finish --
    no field, ownership or payout is modelled. No objective here is shown to make more money."""
    base = dict(settings or {})
    base.pop("n", None)
    rows = []
    t_end = time.time() + COMPARE_TIME_S      # ONE budget for the five searches (Fable: five full caps ~20 s)
    for k, obj in enumerate(OBJECTIVES):
        left = len(OBJECTIVES) - k
        S = dict(base, objective=obj, n=1,
                 time_s=round(max(0.4, min(SOLVE_TIME_S, (t_end - time.time()) / left)), 2))
        try:
            r = build(slate, proj_joined, S, n=1, now=now, diagnostics=False)
        except ValueError as e:
            rows.append({"objective": obj, "error": str(e)})
            continue
        lu = (r.get("lineups") or [None])[0]
        if not lu:
            rows.append({"objective": obj, "error": "; ".join(r.get("refused") or []) or r.get("error")
                         or "no lineup"})
            continue
        rows.append({"objective": obj, "label": _OBJ_LABEL[obj], "proven": lu.get("proven"),
                     "objective_value": lu.get("objective_value"), "salary": lu.get("salary"),
                     "sum_mean": lu.get("sum_mean"), "simulated": lu.get("simulated"),
                     "players": [x["name"] for x in lu.get("lineup") or []],
                     "pids": [x["pid"] for x in lu.get("lineup") or []]})
    mean_ids = next((set(r["pids"]) for r in rows if r.get("objective") == "mean" and r.get("pids")), None)
    for r in rows:
        if r.get("pids") is not None:
            r["shared_with_mean"] = len(set(r["pids"]) & mean_ids) if mean_ids is not None else None
            r.pop("pids")
    return {"rows": rows, "n_worlds": proj_joined.get("n_worlds") or 0,
            "note": ("Every lineup is scored on the same simulated worlds (the projection's own, not held out). A "
                     "higher simulated p90 is not a contest result: no field, ownership or payout is modelled, and "
                     "no objective here is shown to make more money.")}


REPORT_WORLD_LINEUPS = 20         # lineups whose world totals the report keeps (20 x 50,000 doubles = 8 MB)
REPORT_CORR_WORLDS = 10_000       # worlds the pairwise correlations read (a stride over all of them)
REPORT_PAIRS_MAX = 45             # pairs listed (every pair up to ten lineups; the most-shared beyond)
SHARED_WARN_PCT = 75              # a pair whose shared players carry this share of a lineup's projection


def _q(sorted_vals, x):
    n = len(sorted_vals)
    return round(sorted_vals[min(n - 1, max(0, int(round(x * (n - 1)))))], 2)


def portfolio_report(lineups, totals=(), mode=None, n_games=None):
    """The portfolio diagnostics the handoff's 5.5 asks for, for the lineups a build returned (display only; it
    changes no lineup):

      teams / games   how many entries hold at least one player of each team / game, and the average number held
      pairs           for two lineups: the players they share, the share of EACH lineup's projected mean those
                      shared players carry (the 2026-12-16 case: two lineups 276.4 and 276.1 sharing six players,
                      ~81% of the projection), and -- for the first REPORT_WORLD_LINEUPS -- the correlation of their
                      simulated scores over the shared worlds (a stride of REPORT_CORR_WORLDS)
      outcomes        the portfolio's best entry in each shared world: its mean and quantiles, and the share of
                      worlds each lineup is the best (a tie to the earlier lineup). These are the model's worlds, not
                      a contest: no field, no ownership, no payout
      warnings        pairs whose shared players carry SHARED_WARN_PCT%+ of a lineup's projection; a team or game in
                      every entry (three entries up)

    `totals`: the first lineups' world totals in world order (_world_totals), or empty."""
    n = len(lineups)
    sets, means = [], []
    team_e, team_p, game_e, game_p = (collections.Counter() for _ in range(4))
    for lu in lineups:
        rows = lu.get("lineup") or []
        m = {}
        for x in rows:
            m[x.get("pid")] = (x.get("name"), x.get("mean") or 0.0)
        sets.append(m)
        means.append(sum(v[1] for v in m.values()))
        for t, c in collections.Counter(x.get("team") for x in rows).items():
            team_e[t] += 1
            team_p[t] += c
        for g, c in collections.Counter(x.get("game") for x in rows).items():
            game_e[g] += 1
            game_p[g] += c
    pct = (lambda c: round(100.0 * c / n, 1)) if n else (lambda c: 0.0)
    teams = [{"team": t, "entries": c, "pct": pct(c), "players_avg": round(team_p[t] / n, 2)}
             for t, c in sorted(team_e.items(), key=lambda kv: (-kv[1], -team_p[kv[0]], str(kv[0])))]
    games = [{"game": g, "entries": c, "pct": pct(c), "players_avg": round(game_p[g] / n, 2)}
             for g, c in sorted(game_e.items(), key=lambda kv: (-kv[1], -game_p[kv[0]], str(kv[0])))]
    k = len(totals)
    z = []
    if k >= 2:
        nw = len(totals[0])
        step = max(1, nw // REPORT_CORR_WORLDS)
        for t in totals:
            v = t[::step]
            mu = sum(v) / len(v)
            d = [x - mu for x in v]
            sd = math.sqrt(sum(x * x for x in d) / len(d))
            z.append([x / sd for x in d] if sd > 0 else None)
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            shared = [pid for pid in sets[i] if pid in sets[j]]
            si = sum(sets[i][pid][1] for pid in shared)
            sj = sum(sets[j][pid][1] for pid in shared)
            corr = None
            if i < k and j < k and z[i] is not None and z[j] is not None:
                corr = round(sum(map(lambda a, b: a * b, z[i], z[j])) / len(z[i]), 3)
            pairs.append({"a": i + 1, "b": j + 1, "shared_n": len(shared),
                          "shared": sorted(sets[i][pid][0] for pid in shared),
                          "shared_pct_a": round(100.0 * si / means[i], 1) if means[i] else None,
                          "shared_pct_b": round(100.0 * sj / means[j], 1) if means[j] else None,
                          "corr": corr})
    every = n <= 10
    shown = pairs if every else sorted(pairs, key=lambda p: (-p["shared_n"], -(p["shared_pct_a"] or 0),
                                                            p["a"], p["b"]))[:REPORT_PAIRS_MAX]
    corrs = [p["corr"] for p in pairs if p["corr"] is not None]
    outcomes = None
    if k >= 2:
        best, wins = [], collections.Counter()
        for row in zip(*totals):
            b = max(row)
            best.append(b)
            wins[row.index(b)] += 1           # a tie goes to the earlier lineup
        srt = sorted(best)
        outcomes = {"lineups": k, "n_worlds": len(best), "mean": round(sum(best) / len(best), 2),
                    "p10": _q(srt, 0.10), "p50": _q(srt, 0.50), "p90": _q(srt, 0.90), "p99": _q(srt, 0.99),
                    "best_share": [round(100.0 * wins[i] / len(best), 1) for i in range(k)],
                    "label": "the best of the portfolio's lineups in each simulated world: the model's worlds, not a "
                             "contest (no field, ownership or payout)"}
    warnings = []
    for p in sorted(pairs, key=lambda p: -max(p["shared_pct_a"] or 0, p["shared_pct_b"] or 0)):
        hi = max(p["shared_pct_a"] or 0, p["shared_pct_b"] or 0)
        if hi >= SHARED_WARN_PCT and len(warnings) < 12:
            warnings.append(f"lineups {p['a']} and {p['b']} share {p['shared_n']} players carrying "
                            f"{p['shared_pct_a']:g}% / {p['shared_pct_b']:g}% of their projections")
    # "in every entry" only where the slate does not force it: a showdown holds both teams of its one game, and a
    # classic slate of two games holds both (DraftKings' two-game rule) -- those always fire and say nothing
    if n >= 3 and mode != "showdown":
        warnings += [f"{t['team']} is in every entry" for t in teams if t["entries"] == n][:6]
        if not (isinstance(n_games, int) and n_games <= CLASSIC_MIN_GAMES):
            warnings += [f"{g['game']} is in every entry" for g in games if g["entries"] == n][:6]
    return {"entries": n, "teams": teams, "games": games, "pairs": shown, "pairs_total": len(pairs),
            "pairs_every": every,
            "summary": {"mean_shared": round(sum(p["shared_n"] for p in pairs) / len(pairs), 2) if pairs else None,
                        "max_shared": max((p["shared_n"] for p in pairs), default=None),
                        "mean_corr": round(sum(corrs) / len(corrs), 3) if corrs else None,
                        "max_corr": max(corrs) if corrs else None,
                        "corr_lineups": k, "corr_worlds": len(z[0]) if z and z[0] is not None else None},
            "outcomes": outcomes, "warnings": warnings}


_OBJ_LABEL = {"mean": "projected points (the sum of the players' means)",
              "median": "the sum of the players' median projections (not the lineup's own median)",
              "floor": "the sum of the players' low-quantile projections (not the lineup's own quantile)",
              "ceiling": "the sum of the players' high-quantile projections (not the lineup's own quantile)",
              "value": "projected points per $1,000 of salary used (exact, by Dinkelbach's method)"}


def _problem(slate, rows, S, force, cpt_pids, team_caps, game_caps, prev, time_s, fixed=(), slots=None,
             prune=True):
    showdown = slate["mode"] == "showdown"
    forced = {}
    for pid in force:
        rr = [r for r in rows if r.pid == pid]
        if pid in cpt_pids:
            rr = [r for r in rr if r.kind == "CPT"]
        forced[pid] = rr
    size = len(slate["slots"])
    return Problem(rows, slots if slots is not None else slate["slots"], cap=min(CAP, S["salary_max"]),
                   min_games=0 if showdown else CLASSIC_MIN_GAMES, min_teams=MIN_TEAMS,
                   salary_min=S["salary_min"], team_max=S["team_max"], game_max=S["game_max"],
                   team_caps=team_caps, game_caps=game_caps,
                   q_max=S["q_max"], unc_max=S["uncertain_max"],
                   prev=prev, max_overlap=(size - S["min_unique"]) if prev and S["min_unique"] > 1 else (
                       size - 1 if prev else None),
                   fixed=fixed, forced=forced, prune=prune, time_s=time_s)


def _solve_one(slate, proj, S, opts, excl, force, cpt_pids, team_caps, game_caps, prev, time_s, team_cap_n=None,
               fixed=(), slots=None, prune=True):
    """(solution, None) or (None, why). The value objective runs Dinkelbach: maximize sum(mean) - lam*sum(salary)
    exactly, set lam to the winner's ratio, repeat until the best is 0 -- the ratio's exact optimum."""
    showdown = slate["mode"] == "showdown"
    if S["objective"] != "value":
        rows, why = _rows_for(slate, proj, S["objective"], opts, excl)
        if showdown and team_caps:
            rows = [r for r in rows if not (r.kind == "CPT" and r.team in team_caps)]
            team_caps = {}
        sol = solve(_problem(slate, rows, S, force, cpt_pids, team_caps, game_caps, prev, time_s, fixed, slots,
                             prune))
        if sol is None:
            return None, _why_none(slate, rows, force, S, fixed)
        return (sol, None) if sol["rows"] is not None else (None, _stopped_why())
    # Dinkelbach: lam is the best ratio found so far; an exact solve of sum(mean - lam*salary) either finds a
    # lineup above 0 (a better ratio: lam moves up to it) or proves none exists (lam is the optimum).
    lam, t_end, it = 0.0, time.time() + time_s, 0
    sol_best = None
    fixed_mean = sum((proj.get(r.pid) or {}).get("fp", {}).get("mean") or 0.0 for r in fixed) if fixed else 0.0
    while True:
        it += 1
        rows, why = _rows_for(slate, proj, "value", opts, excl, lam=lam)
        if showdown and team_caps:
            rows = [r for r in rows if not (r.kind == "CPT" and r.team in team_caps)]
        tc = {} if showdown else team_caps
        fx = [_revalue(r, proj, lam) for r in fixed]
        sol = solve(_problem(slate, rows, S, force, cpt_pids, tc, game_caps, prev, max(0.2, t_end - time.time()),
                             fx, slots, prune))
        if sol is None or sol["rows"] is None:
            if sol_best is not None:          # only the time limit can end a later step this way
                sol_best["proven"] = False
                return sol_best, None
            return (None, _why_none(slate, rows, force, S, fixed)) if sol is None else (None, _stopped_why())
        pts = fixed_mean + sum(_mean_of(r, proj) for r in sol["rows"])
        sal = sum(r.sal for r in fx) + sum(r.sal for r in sol["rows"])
        obj = sol["value"] + sum(r.val for r in fx)
        ratio = (pts / sal * 1000) if sal else 0.0
        sol["dinkelbach"] = {"iterations": it, "ratio_per_k": round(ratio, 4)}
        if sol_best is not None and sol_best["value"] > ratio:
            sol_best["proven"] = sol_best["proven"] and sol["proven"]
            sol_best["dinkelbach"] = sol["dinkelbach"]
            sol = sol_best                    # a stopped step can return worse than the ratio already held
        sol["value"] = max(ratio, sol["value"] if sol is sol_best else ratio)
        if not sol["proven"]:
            return sol, None
        if obj <= 1e-7:
            return sol, None
        if it >= 30:                          # never seen (it converges in a handful); say so if it happens
            sol["proven"] = False
            return sol, None
        sol_best = sol
        lam = pts / sal


def _revalue(r, proj, lam):
    m = _mean_of(r, proj)
    x = _Row(r.rid, r.pid, r.slots, r.sal, m - lam * r.sal, r.team, r.game, r.q, r.unc, r.start, r.kind, r.uid)
    return x


def _mean_of(r, proj):
    m = ((proj.get(r.pid) or {}).get("fp") or {}).get("mean") or 0.0
    return m * CPT_MULT if r.kind == "CPT" else m


def _why_none(slate, rows, force, S, fixed=()):
    if not rows:
        return "no player can be used (every one is out, excluded, unprojected or held out by a setting)"
    # the fixed rows count: a late swap's started players are fixed and never in `rows`, and a swap that failed for
    # another reason must not blame their game (Fable's review)
    games = sorted({r.game for r in rows} | {r.game for r in fixed or ()})
    if slate["mode"] != "showdown" and len(games) < CLASSIC_MIN_GAMES:
        others = sorted({p["game"] for p in slate["players"]} - set(games))
        return (f"no legal lineup: DraftKings needs players from {CLASSIC_MIN_GAMES}+ games and only "
                f"{', '.join(games)} has players you can use -- every {', '.join(others) or 'other'} player is out, "
                "unprojected or held for your confirmation (an injury read older than an hour needs it; confirm the "
                "ones you want, then build)")
    if force:
        return ("no legal lineup holds every locked player under the cap and your rules: " +
                ", ".join(slate["players"][p]["name"] for p in force))
    return "no legal lineup satisfies the cap, the roster slots, DraftKings' team/game rules and your settings"


def _explain(slate, proj, lu, sol, S, prev, lock_pids, cpt_pids, force):
    """Plain words on why this lineup: what it maximizes, what bound it, who rides on a setting."""
    out = []
    out.append(("Proven optimal" if sol["proven"] else "NOT proven optimal (the time limit stopped the search; "
                "this is the best lineup it found)") + f" for {_OBJ_LABEL[S['objective']]}" +
               (", given the lineups above" if prev else "") + ".")
    nt, ng = len(lu["teams"]), len(lu["games"])
    out.append(f"Salary ${lu['salary']:,} of ${CAP:,} (${lu['remaining']:,} left); "
               f"{nt} team{'s' if nt != 1 else ''}, {ng} game{'s' if ng != 1 else ''}.")
    best_val = sorted(lu["lineup"], key=lambda x: -((x["mean"] or 0) / max(1, x["salary"])))[:2]
    if best_val:
        out.append("Best value: " + ", ".join(f"{x['name']} ({1000 * (x['mean'] or 0) / max(1, x['salary']):.2f} "
                                              f"pts per $1K)" for x in best_val) + ".")
    locked = [x["name"] for x in lu["lineup"] if x["pid"] in set(force)]
    if locked:
        out.append("Locked in (your lock or a minimum exposure): " + ", ".join(locked) + ".")
    qs = [f"{x['name']} ({x['flag'] or 'unconfirmed status'})" for x in lu["lineup"] if x["avail"] == "confirmed"]
    if qs:
        out.append("In only because you confirmed him: " + ", ".join(qs) + ".")
    unc = [x["name"] for x in lu["lineup"] if x["uncertain"]]
    if unc:
        out.append("Uncertain rotation role: " + ", ".join(unc) + ".")
    if slate["mode"] == "classic":
        out.append("Slots: the latest games hold UTIL, then G and F, so a late swap has room.")
    return out


# ---- late swap -----------------------------------------------------------------------------------------------
# What a change has to gain before Late swap suggests it (the owner, 2026-12-23, after the first night: "it changed like 3
# times within 2 minutes and went back and forth between 2 lineups until it changed again at 5:29 and had no time to change
# back"; the last was worth 1.3 points). The two lineups were level and a teammate's status moved a club's projections by two
# points and back, so the best of the two flipped each time. A lineup's own spread is ~35 points: three is about three
# points of cash chance in a hundred, and under it he is only being moved around. Once he has changed it, more for an
# hour. Display rules, not measurements. A man of his who may not play is always worth a change, whatever the size.
SWAP_WORTH_PTS = 3.0
SWAP_AGAIN_PTS = 5.0
SWAP_AGAIN_S = 3600


def swap_bar(changed_ts=None, now=None):
    """The projected points a late swap has to add; `changed_ts`: when he last changed this lineup's players (by his phone's
    clock when he took it on the page, so one a little ahead of ours still counts)."""
    now = time.time() if now is None else now
    return SWAP_AGAIN_PTS if changed_ts and abs(now - changed_ts) < SWAP_AGAIN_S else SWAP_WORTH_PTS


def _swap_size(slate, proj, S, gates, pids, new, now, changed_ts):
    """How much a swap from the players `pids` to `new` is worth, and whether it is worth making: {gain (points, a man who is
    out counted 0), bar, held (his men still to play whom the gate keeps out), worth (None: the same men in other slots)}."""
    P = slate["players"]
    goal = "mean" if S["objective"] == "value" else S["objective"]          # points per $1K is not a size in points
    out = {x for x in pids if gates[x]["level"] == "out"}

    def total(xs):
        return sum(_obj_value(goal, proj[x], S["floor_q"], S["ceil_q"]) or 0.0 for x in xs if x in proj and x not in out)
    held = [P[x]["name"] for x in pids if P[x]["start_ts"] and P[x]["start_ts"] > now and not gates[x]["allowed"]]
    gain, bar = round(total(new) - total(pids), 1), swap_bar(changed_ts, now)
    return {"gain": gain, "bar": bar, "held": held, "worth": None if set(new) == set(pids) else bool(held) or gain >= bar}


@_one_search
def late_swap(slate, proj_joined, current, settings=None, now=None, changed_ts=None):
    """Re-optimize a classic lineup after some games have started. `current`: the lineup's eight upload ids in
    DraftKings' slot order. A player whose game has started (or whose start the file does not give) is LOCKED in
    his slot; the open slots take the best lineup from players whose games have not started, with the salary
    left, every DraftKings rule checked on the whole lineup, and the latest starters placed in UTIL, then G/F.
    Showdown has no late swap (DraftKings' game type 81: allowLateSwap false). `changed_ts`: when he last changed this
    lineup, for whether the answer is worth making (`worth`, `gain`, `bar`; _swap_size)."""
    if slate["mode"] != "classic" or not LATE_SWAP["classic"]:
        return {"error": "DraftKings allows no late swap in Showdown Captain Mode (game type 81)"}
    now = time.time() if now is None else now
    entries = [str(x).strip() for x in (current or [])]
    if len(entries) != len(CLASSIC_SLOTS):
        return {"error": f"a classic lineup is {len(CLASSIC_SLOTS)} ids in DraftKings' slot order "
                         f"({', '.join(CLASSIC_SLOTS)})"}
    check = validate(slate, [entries], now=now)          # structure only: an entered lineup is history
    if check["results"][0]["errors"]:
        return {"error": "the current lineup is not legal: " + "; ".join(check["results"][0]["errors"])}
    proj = (proj_joined or {}).get("players") or {}
    S = _settings(settings, slate)
    # every player who can still come IN passes the gate; the started ones are locked and not re-gated
    gates = gate_pool(slate, proj_joined, now=now, confirmed=confirmed_ids(slate, S["confirmed"]))
    opts = {"gates": gates, "floor_q": S["floor_q"], "ceil_q": S["ceil_q"]}
    P = slate["players"]
    fixed_pairs, locked, open_slots = [], [], []
    for i, ident in enumerate(entries):
        pid = _pid_of(slate, ident)
        p = P[pid]
        started = p["start_ts"] is None or p["start_ts"] <= now
        if started:
            pr = proj.get(pid)
            v = _obj_value(S["objective"], pr, S["floor_q"], S["ceil_q"]) if pr else 0.0
            r = _Row(-1 - i, pid, p["slots"], p["salary"], v or 0.0, p["team"], p["game"], False, False,
                     p["start_ts"], "classic", pid)
            fixed_pairs.append((i, r))
            locked.append({"slot": CLASSIC_SLOTS[i], "name": p["name"], "id": p["id"],
                           "why": "his game has started" if p["start_ts"] else "the file gives no start time"})
        else:
            open_slots.append(CLASSIC_SLOTS[i])
    if not open_slots:
        return {"error": "every game in this lineup has started; nothing can be swapped", "locked": locked}
    if not proj_joined or not proj_joined.get("available"):
        return {"error": (proj_joined or {}).get("why") or "projections are unavailable", "locked": locked}
    gone = {pid for pid in range(len(P)) if P[pid]["start_ts"] is None or P[pid]["start_ts"] <= now}
    fixed_rows = [r for _i, r in fixed_pairs]
    sol, how = _solve_one(slate, proj, S, opts, gone, [], [], {}, {}, [], S["time_s"], None,
                          fixed=fixed_rows, slots=open_slots)
    if sol is None:
        return {"error": f"no legal swap: {how}", "locked": locked}
    placed = _place(slate, sol["rows"], slate["slots"], fixed_pairs)
    lu = _describe(slate, proj, placed, proj_joined.get("worlds"), S["objective"], proj_joined.get("n_worlds") or 0,
                   gates)
    before = [{"slot": CLASSIC_SLOTS[i], "name": P[_pid_of(slate, x)]["name"], "id": x} for i, x in enumerate(entries)]
    moved = [{"slot": a["slot"], "out": a["name"], "in": b["name"]} for a, b in zip(before, lu["lineup"])
             if a["id"] != b["id"]]
    lu.update(proven=sol["proven"], objective=S["objective"], objective_value=round(sol["value"], 4),
              seconds=sol["seconds"])
    size = _swap_size(slate, proj, S, gates, [_pid_of(slate, x) for x in entries], [r["pid"] for r in lu["lineup"]], now,
                      changed_ts)
    return {"lineup": lu, "locked": locked, "before": before, "changes": moved, **size,
            "explain": [("Proven optimal" if sol["proven"] else "NOT proven optimal (time limit)") +
                        f" for {_OBJ_LABEL[S['objective']]} with {len(locked)} player(s) locked where they are.",
                        "Locked players never move; open slots take players whose games have not started and who "
                        "pass the availability gate (doubtful, questionable, unknown or stale only if you confirmed "
                        "them), the latest games in UTIL, then G and F."]}


# ---- validation and the upload file ------------------------------------------------------------------------------
def validate(slate, lineups, now=None, gate=None):
    """Each lineup (upload ids in DraftKings' slot order) checked against the FILE: every id in it, the right row
    for the slot (a showdown CPT id at CPT, a UTIL id at UTIL; a classic player's Roster Position holding the
    slot), no player twice, the salary from the file's own salaries at or under $50,000, two teams (and two
    games on classic). With `gate` ({"proj": the joined projections or None, "confirmed": upload ids}) every
    player whose game has not started also passes nba_availability.check_lineup (OUT never; a confirm-level
    player only when confirmed) -- an error, not a warning. Warnings (never blocking): DraftKings lists him OUT or
    questionable, a game already started. {ok, results: [{errors, warnings, salary}]}."""
    slots = slate["slots"]
    res = []
    P = slate["players"]
    now = time.time() if now is None else now
    if len(lineups) > MAX_UPLOAD_ROWS:
        return {"ok": False, "results": [], "error": f"DraftKings takes at most {MAX_UPLOAD_ROWS} lineups a file"}
    for lu in lineups:
        errs, warns, sal = [], [], 0
        ids = [str(x).strip() for x in (lu or [])]
        if len(ids) != len(slots):
            res.append({"errors": [f"{len(ids)} players; DraftKings' {slate['mode']} lineup is {len(slots)} "
                                   f"({', '.join(slots)})"], "warnings": [], "salary": None})
            continue
        seen, teams, games = set(), set(), set()
        for slot, ident in zip(slots, ids):
            hit = slate["rows"].get(ident)
            if hit is None:
                errs.append(f"{slot}: id {ident[:12]} is not in this salary file")
                continue
            pid, kind = hit
            p = P[pid]
            if slate["mode"] == "showdown":
                if (slot == "CPT") != (kind == "CPT"):
                    errs.append(f"{slot}: {p['name']}'s id {ident} is his {kind} id")
                sal += p["cpt_salary"] if kind == "CPT" else p["salary"]
            else:
                if slot not in p["slots"]:
                    errs.append(f"{slot}: {p['name']} is {'/'.join(sorted(p['slots']))} in this file, not {slot}")
                sal += p["salary"]
            if pid in seen:
                errs.append(f"{p['name']} is in the lineup twice")
            seen.add(pid)
            teams.add(p["team"])
            games.add(p["game"])
            if p["avail"] == "out":
                warns.append(f"{p['name']} is listed {p['status'] or 'OUT'}")
            elif p["avail"] == "questionable":
                warns.append(f"{p['name']} is listed {p['status']}")
            if p["start_ts"] is not None and p["start_ts"] <= now:
                warns.append(f"{p['name']}'s game has started: DraftKings will not change that slot")
        if sal > CAP:
            errs.append(f"salary ${sal:,} is over the ${CAP:,} cap")
        if len(teams) < MIN_TEAMS and not any("not in this salary file" in e for e in errs):
            errs.append("DraftKings needs players from at least two teams")
        if slate["mode"] == "classic" and len(games) < CLASSIC_MIN_GAMES and not any(
                "not in this salary file" in e for e in errs):
            errs.append("DraftKings needs players from at least two games")
        if gate is not None:
            live = [P[pid] for pid in seen if P[pid]["start_ts"] is None or P[pid]["start_ts"] > now]
            recs = [{"player_id": p["id"], "name": p["name"],
                     "status": status_record(p, gate.get("proj"), slate.get("file_ts")),
                     "start_ts": p["start_ts"]} for p in live]
            try:
                AV.check_lineup(recs, now=now, confirmed=gate.get("confirmed") or (), id_key="player_id",
                                stale_s=_stale_of(now))
            except AV.LineupBlocked as e:
                errs.append(f"availability: {e}")
        res.append({"errors": errs, "warnings": warns, "salary": sal})
    return {"ok": bool(res) and all(not r["errors"] for r in res), "results": res}


def export_csv(original_csv, lineups, now=None, proj_joined=None, confirmed=(), file_ts=None):
    """The upload file: DraftKings' slot header (PG,SG,SF,PF,C,G,F,UTIL or CPT,UTIL x5) and one row of upload ids
    a lineup, written only after every lineup re-validates against the ORIGINAL salary file (re-parsed here, never
    a cached copy) AND passes nba_availability.check_lineup (statuses from `proj_joined`, the owner's
    `confirmed` ids; with no projection every player needs a confirmation; `file_ts`: when the file was read, for
    status_record). {ok, csv} or {ok: False, results}."""
    slate = dict(parse_csv(original_csv), file_ts=file_ts)
    rows = [[str(x).strip() for x in (lu or [])] for lu in lineups]
    if not rows:
        return {"ok": False, "error": "no lineups to export", "results": []}
    now = time.time() if now is None else now
    check = validate(slate, rows, now=now, gate={"proj": proj_joined, "confirmed": confirmed_ids(slate, confirmed)})
    if not check["ok"]:
        bad = [f"lineup {i + 1}: {'; '.join(r['errors'])}" for i, r in enumerate(check["results"]) if r["errors"]]
        return {"ok": False, "results": check["results"],
                "error": check.get("error") or ("nothing exported -- " + " | ".join(bad[:5])
                                                + (f" | and {len(bad) - 5} more" if len(bad) > 5 else ""))}
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(slate["slots"])
    w.writerows(rows)
    return {"ok": True, "csv": buf.getvalue(), "n": len(rows), "mode": slate["mode"],
            "signature": slate["signature"], "results": check["results"]}


def lineup_ids(lu):
    """The upload ids of a built lineup in DraftKings' slot order."""
    return [x["id"] for x in lu["lineup"]]


# ---- what the tab's pool table shows -----------------------------------------------------------------------------
# nba_dfs_proj's flags that restate a player's STATUS (its _STATUS_FLAGS, guard ST7 holds the two equal)
_STATUS_CHIPS = ("out", "doubtful", "questionable", "probable", "status_unknown", "status_stale",
                 "status_no_read_time", "gate_confirm", "gate_blocked", "pool_more_severe")


def _live_flags(player, pr, g, espn_rec):
    """A projected player's flags with the status ones read off the gate as it stands NOW, in the projection's own
    order: the projection carries the status it was SIMULATED on, so after a clearance, or a newer DraftKings file, his
    row could say "questionable gate_confirm" beside a status column that no longer did. `pool_more_severe`: the loaded
    file's own word is stricter than ESPN's (`espn_rec`) as the GATE reads words -- the owner's 2026-12-21 export
    showed it on six men the gate held for nothing. A row frozen at lock keeps the flags it was frozen with: it is a
    record."""
    flags = [str(f) for f in (pr.get("flags") or [])]
    if pr.get("frozen"):
        return flags
    out = []
    lv = g.get("level")
    if lv and lv != "active":
        out.append("status_unknown" if lv == "unknown" else lv)
    if g.get("stale"):
        out.append("status_stale")
    if not isinstance(g.get("read_ts"), (int, float)):
        out.append("status_no_read_time")
    if g.get("decision") in ("confirm", "blocked"):
        out.append("gate_confirm" if g["decision"] == "confirm" else "gate_blocked")
    word = (player.get("status") or "").strip().upper()
    dk = None if word in _HEALTHY else _DK_LEVEL.get(word)
    if dk and _STRICT.index(dk) < _STRICT.index(AV.level_of(espn_rec)):
        out.append("pool_more_severe")
    return out + [f for f in flags if f not in _STATUS_CHIPS]


def pool_view(slate, proj_joined, gates=None):
    """One row a player for the tab: the file's facts, the projection's figures where there is one, and None (shown
    as a dash) where there is not -- never DraftKings' average in a projection's place -- and the availability
    gate's word on him (gate_pool with no confirmations: the screen holds the owner's)."""
    proj = (proj_joined or {}).get("players") or {}
    gates = gates if gates is not None else gate_pool(slate, proj_joined)
    live = (proj_joined or {}).get("live") or {}
    owner = {o.get("pid"): o for o in (live.get("overrides") or [])}
    his = live.get("starting") or {}                 # {pid: in the five the owner ticked for his club}, where it stands
    # whose five the simulation shown was played with, by ESPN's code of the club (the file writes DraftKings')
    import nba_projection as NP
    knew = ((proj_joined or {}).get("minutes_model") or {}).get("five") or {}

    def five_of(p, pr):
        f = (pr or {}).get("starting_five")
        return dict(f, by=(knew.get(NP._DK_TEAM.get(p["team"], p["team"])) or {}).get("by")) if f else None
    espn = (proj_joined or {}).get("statuses") or {}
    out = []
    for p in slate["players"]:
        pr = proj.get(p["pid"])
        g = gates.get(p["pid"]) or {}
        fp = (pr or {}).get("fp") or {}
        mins = (pr or {}).get("minutes") or {}
        mean = fp.get("mean")
        out.append({"pid": p["pid"], "id": p["id"], "cpt_id": p["cpt_id"], "name": p["name"], "team": p["team"],
                    "opp": p["opp"], "game": p["game"], "start_ts": p["start_ts"], "salary": p["salary"],
                    "cpt_salary": p["cpt_salary"], "positions": p["positions"],
                    "slots": sorted(p["slots"], key=lambda s: CLASSIC_SLOTS.index(s) if s in CLASSIC_SLOTS else 9),
                    "status": p["status"],
                    "avail": {"blocked": "out", "confirm": "confirm"}.get(g.get("decision"), "ok"),
                    "gate": {k: g.get(k) for k in ("decision", "level", "flag", "stale", "reason", "source", "read_ts",
                                                   "cleared")},
                    "starter": (pr or {}).get("starter") if pr else p["starting"], "hist_fppg": p["hist_fppg"],
                    # DraftKings' own mark in the file loaded NOW (True, False once his club's five are marked, None),
                    # and what the simulation shown did with its club's five, if it knew it
                    # -- or the owner's own five for his club, where it is the one in force
                    "starting": his.get(p["pid"], p["starting"]), "starting_by": "you" if p["pid"] in his else None,
                    "starting_five": five_of(p, pr),
                    "projected": pr is not None, "minutes": mins or None, "mean": fp.get("mean"),
                    "median": fp.get("median"), "floor": fp.get("p25"), "p10": fp.get("p10"),
                    "ceiling": fp.get("p90"), "p95": fp.get("p95"), "sd": fp.get("sd"),
                    "value_per_k": (round(1000 * mean / p["salary"], 2) if mean is not None else None),
                    "uncertain": uncertain_rotation(pr),
                    "flags": _live_flags(p, pr, g, espn.get(p["pid"])) if pr else [],
                    "stats": (pr or {}).get("stats") or {}, "dd_prob": (pr or {}).get("dd_prob"),
                    "td_prob": (pr or {}).get("td_prob"), "fp_per_min": (pr or {}).get("fp_per_min"),
                    "ownership": None,
                    # nba_prelock: his row frozen at lock (when it was staged, its source's time), or why a started
                    # player has no projection
                    "frozen": (pr or {}).get("frozen"),
                    "no_projection_reason": (((proj_joined or {}).get("prelock") or {}).get("unprojected")
                                             or {}).get(p["pid"]),
                    # the owner's OWNER-CONFIRMED words on him (nba_dfs_live), never an automatic source's
                    "owner": ({k: owner[p["pid"]].get(k) for k in ("label", "status", "minutes", "tip_ts")}
                              if p["pid"] in owner else None)})
    return out
