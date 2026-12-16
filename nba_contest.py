"""The NBA live contest center, part 1 (2026-12-16; the owner's handoff, Phase 3.1, 3.2, 3.4, 3.5, 3.8).

The owner had been sending box scores, screenshots and DraftKings standings ZIPs to another assistant to learn how
a contest in progress stood. This module reads the standings export itself -- live or final, as many snapshots of
one contest as he downloads -- and answers from it: where his entries stand, what it takes to move, who behind
him still has players to come, and, once it is over, how each entry finished.

WHERE IT RUNS, AND WHAT LEAVES THE PC. A standings export names every entrant, so it is read ONLY on the PC (the
same gitignored folder dk_standings_nba reads, pc-standings-nba/: both only READ a file there, each keeps its own
index, neither moves or deletes anything). What the PC keeps and ships (the deep store, `nba_contest_<cid>`) is a
SNAPSHOT with no handle, no entry id and no other entrant's identity: every competitor is an anonymous row --
players, points, DraftKings' time remaining -- and the owner's own entries are rows marked `mine` by their "(k/n)"
number alone (found on the PC by his DraftKings username; the username is never stored). `snapshot` refuses to
return one in which any entrant's handle appears (dk_standings_nba.check_no_handles). The site is private, so the
owner's lineups may sit in that snapshot -- but NO workflow may pull it (guard CC9), and nothing tying a lineup to
the owner goes into git.

THE PARTS
  IMPORT       read_export: DraftKings' ZIP or CSV -> every entry (rank, points, time remaining, lineup) and, kept
               APART, the player table (Player, Roster Position, %Drafted, FPTS). A blank lineup is a blank entry
               (0 points, known). A slot DraftKings HIDES (a player whose game has not locked: the word in MASKS,
               or a slot missing from the lineup string) is a masked slot -- never guessed, never named.
               validate() refuses a file that is not a standings export, holds no entry, mixes game types, or
               whose ranks do not follow its points under DraftKings' tie rule.
  SCORING      score_q: THE DraftKings NBA scorer the center uses, in integer QUARTER points -- a wrapper of
               nba_dfs_proj.dk_score (the engine's own scorer, guarded DF1/NC2; pinned, never edited here), so
               live scoring, simulation grading and history share one function. BoxTable keeps one line a player:
               a later, corrected line REPLACES the earlier one (a block credited and then taken away leaves no
               trace); nothing is ever accumulated from events.
  PASTE        parse_box: the owner's pasted box score (a CSV / tab table with a header, or "Name: 24 pts, 10 reb"
               lines, or "Name 43.25" fantasy points), stamped with his source and time. Lines that do not read
               are returned unread, never guessed. No automatic live source is read (the owner is deciding
               whether Vigil may read ESPN at all); `reconstruct(points=...)` is the hook an automated source
               would feed later.
  RECONSTRUCT  reconstruct: every identifiable lineup rescored on a {player: quarter points} table and ranked by
               DraftKings' tie rule (tied entries share the best rank: 1 + the entries strictly ahead). The
               owner's points, rank, the share of the field he beats, and the gaps to 1st, 10th, 100th, the top
               1% and the cash line (only when the contest's payout table is known). `rank_kind` is EXACT only
               when every lineup is fully known and every player in one has a score; otherwise RECONSTRUCTED
               under the stated assumption (a hidden or unscored player counts 0 so far).
  OPPORTUNITY  for each of the owner's entries: the entries ahead, the entries within each range behind, who
               they hold (ownership among them), how many of their players are still hidden, DraftKings' time
               remaining against his (DraftKings' figure for the entry's players' GAMES -- not court minutes,
               and never a forecast), and what each must still gain to pass him. Scenario arithmetic only: no
               probability of being caught is ever given.
  FINAL        final_grade: points, rank, the tie, the prize with ties split as DraftKings splits them (only with
               a payout table), fee and net, exact duplicates, and the pregame projection beside the real score
               where one is given. A late-swap counterfactual needs the ORIGINAL lineup: an earlier export
               cannot supply it (a swap only changes slots that were still hidden), so without it the grade says
               so.

Totals are kept in EIGHTHS of a point (a quarter-point score x 2; a showdown captain's 1.5x is x 3), integers end
to end, so no rank ever turns on a float.

NOT VERIFIED AGAINST A REAL LIVE EXPORT (none is in this checkout): the word DraftKings writes for a hidden slot
(MASKS holds "LOCKED"; a missing slot is handled too) and whether a live export's player table lists hidden
players. A file whose masked form is neither is refused or counted malformed, never read wrongly in silence.

PART 2 (2026-12-16, the card, static/nbacontest.js; 3.6 and 3.8). `prelock_projections(cid)` finds each player's
projection FROZEN before his tip (nba_prelock). The export carries no team, so a name is matched only when exactly
one kept row inside the contest's slate window (`_slate_window`) has it. `projection_compare` sets that projection
beside the points so far, with its kind and when it was made. The live finishing projection is never a number
(`LIVE_FINISH`). `view()` says whose figures it shows (`figures`) and carries `projection`.
"""
import collections
import csv
import os
import re
import time

import dk_standings as S
import dk_standings_nba as SN
import errlog

SCHEMA = 1
KEY = "nba_contest_{cid}"
INDEX = "nba_contest_index"
SEEN = "nba_contest_seen"
MASKS = frozenset(("LOCKED",))          # what a hidden slot reads as (upper-cased); see the module docstring
MAX_ENTRIES = 250_000                   # an export past this is refused (the largest NBA GPPs run ~180,000)
MAX_CSV_BYTES = 80_000_000
HISTORY_KEEP = 24                       # snapshots remembered a contest (their small blocks; rows: first and newest)
RANGES = (5.0, 10.0, 20.0)              # "within N points behind", the default ranges
NEAR_ROWS = 40                          # anonymous rows listed each side of the owner
E8 = 8
ASSUMPTION = ("a hidden slot and a player with no score yet each count 0 points so far; DraftKings hides a player "
              "until his game locks, so this is the standing on what has been played, not a final order")
TIME_NOTE = ("DraftKings' time remaining is the minutes left in the GAMES of an entry's players (48 a player not "
             "yet started), not the minutes they will play -- a count, never a forecast")
NO_PROB = "scenario arithmetic only: no probability of being caught is given"


# ---- 3.2 THE scorer -------------------------------------------------------------------------------------------
STAT_KEYS = ("pts", "reb", "ast", "tpm", "stl", "blk", "tov")


def score_q(line):
    """DraftKings NBA Classic fantasy points of one box line {pts, reb, ast, tpm, stl, blk, tov} in integer
    QUARTER points: point 1, made three +0.5, rebound 1.25, assist 1.5, steal 2, block 2, turnover -0.5,
    double-double +1.5, triple-double +3 MORE (a triple-double earns both, 4.5), each bonus once, over points,
    rebounds, assists, steals and blocks. nba_dfs_proj.dk_score computes it (every weight a multiple of 0.25, so
    x 4 is exact); this wrapper only refuses a line that is not a box line. ValueError for a negative, fractional
    or missing count, or more threes than the points allow."""
    import nba_dfs_proj as X
    if not isinstance(line, dict):
        raise ValueError("a box line is {pts, reb, ast, tpm, stl, blk, tov}")
    clean = {}
    for k in STAT_KEYS:
        v = line.get(k, 0)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or v < 0:
            raise ValueError(f"{k}: a count is a whole number, 0 or more (got {v!r})")
        clean[k] = int(v)
    if 3 * clean["tpm"] > clean["pts"]:
        raise ValueError(f"{clean['tpm']} threes need {3 * clean['tpm']} points; the line has {clean['pts']}")
    q = X.dk_score(clean) * 4
    if q != int(q):
        raise ValueError("the scorer left the quarter-point lattice")       # cannot happen: a tripwire
    return int(q)


def q_of(points):
    """A fantasy score (DraftKings' own figure) as integer quarter points; ValueError when it is not on the 0.25
    lattice (a base NBA score always is)."""
    q = float(points) * 4
    if abs(q - round(q)) > 1e-6:
        raise ValueError(f"{points} is not a quarter-point score")
    return int(round(q))


def name_key(name):
    """A player's name as it is matched across the export, a paste and a projection: letters and digits, lower
    case, suffixes dropped."""
    s = re.sub(r"[^a-z0-9 ]", "", str(name or "").lower().replace("-", " "))
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return " ".join(s.split())


class BoxTable(object):
    """One current line a player. `put` REPLACES a player's line (a statistical correction leaves no residue);
    `points_q` is {name key: quarter points} of what is held now. Each entry keeps its source and time."""

    def __init__(self):
        self.rows = {}

    def put(self, name, line=None, fpts=None, source=None, ts=None):
        k = name_key(name)
        if not k:
            raise ValueError("a line needs a player's name")
        if line is not None:
            q = score_q(line)
            self.rows[k] = {"name": S._norm(name), "line": {s: int(line.get(s, 0)) for s in STAT_KEYS}, "q": q,
                            "kind": "box", "source": source, "ts": ts}
        elif fpts is not None:
            self.rows[k] = {"name": S._norm(name), "line": None, "q": q_of(fpts), "kind": "fpts", "source": source,
                            "ts": ts}
        else:
            raise ValueError("a line or a fantasy score")
        return self.rows[k]["q"]

    def points_q(self):
        return {k: r["q"] for k, r in self.rows.items()}


# ---- the owner's pasted box score -------------------------------------------------------------------------------
_COLS = {"player": "name", "name": "name", "pts": "pts", "points": "pts", "reb": "reb", "trb": "reb",
         "rebounds": "reb", "ast": "ast", "assists": "ast", "stl": "stl", "steals": "stl", "blk": "blk",
         "blocks": "blk", "to": "tov", "tov": "tov", "turnovers": "tov", "3pm": "tpm", "3pt": "tpm", "3p": "tpm",
         "fg3m": "tpm", "threes": "tpm", "tpm": "tpm", "fpts": "fpts", "fp": "fpts", "dk": "fpts", "min": "min",
         "pf": "pf"}
_WORDS = {"pts": "pts", "points": "pts", "point": "pts", "reb": "reb", "rebounds": "reb", "rebound": "reb",
          "ast": "ast", "assists": "ast", "assist": "ast", "stl": "stl", "steals": "stl", "steal": "stl",
          "blk": "blk", "blocks": "blk", "block": "blk", "to": "tov", "tov": "tov", "turnovers": "tov",
          "turnover": "tov", "3pm": "tpm", "3pt": "tpm", "threes": "tpm", "three": "tpm", "tpm": "tpm"}
_KV = re.compile(r"(\d+)\s*([a-z0-9]+)", re.I)


def _made(v):
    """'4' or '4-9' (made-attempted) -> 4."""
    v = str(v).strip()
    m = re.match(r"^(\d+)\s*-\s*\d+$", v)
    return int(m.group(1)) if m else int(v)


def parse_box(text, source=None, ts=None, table=None):
    """The owner's paste into a BoxTable (a new one, or `table` updated in place: a later paste of the same player
    replaces his line). Three shapes, a line each: a delimited table with a header naming the columns (comma, tab
    or '|'; a made-attempted '4-9' reads as 4 made), 'Name: 24 pts, 10 reb, 5 ast, 2 stl, 1 blk, 3 to, 4 3pm', or
    'Name 43.25' (DraftKings' own fantasy points). Returns {"table", "read": n, "unread": [lines]} -- a line that
    does not read whole is returned, never half-read."""
    table = table if table is not None else BoxTable()
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    read, unread = 0, []
    header = None
    delim = None
    if lines:
        for d in ("\t", "|", ","):
            cells = [c.strip().lower() for c in lines[0].split(d)]
            got = [_COLS.get(c) for c in cells]
            if len(cells) >= 2 and cells[0] in ("player", "name") and ("fpts" in got or sum(
                    1 for g in got if g in STAT_KEYS) >= 2):
                header, delim = [_COLS.get(c) for c in cells], d
                lines = lines[1:]
                break
    for ln in lines:
        try:
            if header:
                cells = [c.strip() for c in next(csv.reader([ln], delimiter=delim))]
                if len(cells) != len(header):
                    raise ValueError("columns")
                row = {h: c for h, c in zip(header, cells) if h}
                name = row.get("name")
                if "fpts" in row and not any(k in row for k in ("pts", "reb", "ast")):
                    table.put(name, fpts=float(row["fpts"]), source=source, ts=ts)
                else:
                    table.put(name, line={k: _made(row[k]) for k in STAT_KEYS if k in row and row[k] != ""},
                              source=source, ts=ts)
            elif ":" in ln:
                name, _, rest = ln.partition(":")
                got = {}
                for num, word in _KV.findall(rest):
                    k = _WORDS.get(word.lower())
                    if k is None or k in got:
                        raise ValueError("word")
                    got[k] = int(num)
                # every word of the line must have been a count and its stat: what is left may only be separators
                if not got or re.sub(r"[\s,;.]", "", _KV.sub("", rest)):
                    raise ValueError("nothing read")
                table.put(name, line=got, source=source, ts=ts)
            else:
                m = re.match(r"^(.*?\D)\s+(-?\d+(?:\.\d+)?)$", ln)
                if not m:
                    raise ValueError("shape")
                table.put(m.group(1), fpts=float(m.group(2)), source=source, ts=ts)
            read += 1
        except (ValueError, KeyError, StopIteration, TypeError):
            unread.append(ln[:160])
    return {"table": table, "read": read, "unread": unread}


# ---- 3.1 the export -------------------------------------------------------------------------------------------
def _lineup(text, names):
    """(kind, [(slot, name or None)]) of one Lineup cell, or (None, None) for a blank; ValueError when it is not
    an NBA lineup. A hidden slot is None: a name in MASKS, or a slot the string leaves out."""
    t = S._norm(text)
    if not t:
        return None, None
    try:
        pairs = SN.parse_lineup(t, set(names) | set(MASKS))
    except ValueError:
        pairs = []
        for p in (q.strip() for q in SN._SPLIT.split(" " + t)):
            if p:
                s, _, nm = p.partition(" ")
                pairs.append((s, S._norm(nm)))
        if not pairs or any(s not in SN.SLOT_WORDS for s, _ in pairs):
            raise ValueError(f"not an NBA lineup: {t[:60]!r}")
    c = collections.Counter(s for s, _ in pairs)
    showdown = "CPT" in c or (set(c) == {"UTIL"} and c["UTIL"] > 1)
    need = SN.SHOWDOWN_NEED if showdown else SN.CLASSIC_NEED
    if any(c[s] > need.get(s, 0) for s in c):
        raise ValueError(f"not an NBA lineup: {t[:60]!r}")
    order = (("CPT",) + ("UTIL",) * 5) if showdown else SN.CLASSIC_ORDER
    by = collections.defaultdict(list)
    for s, nm in pairs:
        by[s].append(None if (not nm or nm.upper() in MASKS) else nm)
    out = [(s, (by[s].pop(0) if by[s] else None)) for s in order]
    return ("showdown" if showdown else "classic"), out


def read_export(text):
    """The export in memory: {"kind", "entries": [{rank, points, tr, user, k, n, lineup, masked, bad}], "table":
    {name: {"slots": {roster position: share}, "fpts": base points}}, "handles", "final"}. `user` and `handles`
    never leave this process (snapshot drops them and checks)."""
    if len(text) > MAX_CSV_BYTES:
        raise ValueError("the export is larger than any DraftKings contest's")
    rows = list(csv.reader(text.splitlines()))
    if not rows or rows[0][:6] != S._HEADER:
        raise ValueError(f"not a DraftKings standings export (header {rows[0][:6] if rows else None})")
    base = S.parse(text)                               # the player table (showdown's two rows a man handled there)
    table = {}
    for (nm, slot), share in base["dk_own"].items():
        table.setdefault(nm, {"slots": {}, "fpts": None})["slots"][slot] = share
    for nm, v in base["fpts"].items():
        table.setdefault(nm, {"slots": {}, "fpts": None})["fpts"] = v
    names = set(table)
    entries, kinds = [], collections.Counter()
    for r in rows[1:]:
        if len(r) < 6:
            continue
        try:
            rank, pts = int(r[0]), float(r[4] or 0.0)
        except ValueError:
            continue
        m = re.search(r"\((\d+)/(\d+)\)\s*$", r[2])
        try:
            tr = float(r[3])
        except ValueError:
            tr = None
        e = {"rank": rank, "points": pts, "tr": tr, "user": (r[2][:m.start()] if m else r[2]).strip(),
             "k": int(m.group(1)) if m else 1, "n": int(m.group(2)) if m else 1, "lineup": None, "masked": 0,
             "bad": False}
        try:
            kind, lu = _lineup(r[5], names)
            if lu is not None:
                kinds[kind] += 1
                e["lineup"], e["kind"] = lu, kind
                e["masked"] = sum(1 for _s, nm in lu if nm is None)
        except ValueError:
            e["bad"] = True
        entries.append(e)
    if len(entries) > MAX_ENTRIES:
        raise ValueError(f"{len(entries):,} entries: more than any DraftKings contest")
    kind = kinds.most_common(1)[0][0] if kinds else None
    known = [e["tr"] for e in entries if e["tr"] is not None]
    final = bool(entries) and len(known) == len(entries) and max(known) == 0
    return {"kind": kind, "kinds": dict(kinds), "entries": entries, "table": table,
            "handles": {e["user"] for e in entries if e["user"]}, "final": final}


def validate(parsed, cid=None):
    """Raise ValueError naming what is wrong with an export before anything is kept of it: no contest id, no entry,
    two game types in one file, no readable lineup at all, or ranks that do not follow the points under
    DraftKings' tie rule (rank = 1 + the entries with strictly more points). Returns a small report."""
    E = parsed["entries"]
    if cid is None or not str(cid).isdigit():
        raise ValueError("no contest id (DraftKings names the file contest-standings-<id>)")
    if not E:
        raise ValueError("the export holds no entry")
    if len(parsed.get("kinds") or {}) > 1:
        raise ValueError(f"classic and showdown lineups in one export: {parsed['kinds']}")
    with_lu = sum(1 for e in E if e["lineup"])
    blank = sum(1 for e in E if not e["lineup"] and not e["bad"])
    bad = sum(1 for e in E if e["bad"])
    if not with_lu:
        raise ValueError(f"no NBA lineup in {len(E):,} entries (another sport's export, or every lineup hidden)")
    if bad > max(5, 0.02 * len(E)):
        raise ValueError(f"{bad:,} of {len(E):,} lineups do not read as NBA lineups")
    cnt = collections.Counter(round(e["points"] * E8) for e in E)
    ahead, want = 0, {}
    for p in sorted(cnt, reverse=True):
        want[p] = ahead + 1
        ahead += cnt[p]
    wrong = sum(1 for e in E if want[round(e["points"] * E8)] != e["rank"])
    if wrong > max(2, 0.001 * len(E)):
        raise ValueError(f"{wrong:,} of {len(E):,} ranks do not follow the points (not a whole standings file?)")
    return {"entries": len(E), "with_lineup": with_lu, "blank": blank, "unreadable": bad, "rank_mismatch": wrong,
            "masked_entries": sum(1 for e in E if e["masked"]), "masked_slots": sum(e["masked"] for e in E)}


def snapshot(parsed, cid, sha=None, username=None, file_ts=None, detail=None, now=None):
    """What is kept of one export -- no handle, no entry id. Rows are the DISTINCT fully-known lineups (a classic
    build is its set of players, slots aside; a showdown build its captain then the rest) with how many entries
    hold each, plus one row for every entry with a hidden slot (two such entries are never assumed alike), one
    for the blanks and one for the unreadable. `mine` lists the owner's entries by their "(k/n)" number and row.
    Raises dk_standings_nba.HandleLeak rather than return a snapshot naming an entrant."""
    rep = validate(parsed, cid)
    kind = parsed["kind"]
    slots = list(("CPT",) + ("UTIL",) * 5) if kind == "showdown" else list(SN.CLASSIC_ORDER)
    players, pidx = [], {}

    def pid(nm):
        if nm not in pidx:
            pidx[nm] = len(players)
            players.append(nm)
        return pidx[nm]
    rows, key_row, mine = [], {}, []
    uname = S._norm(username).lower() if username else None
    for e in parsed["entries"]:
        lu = e["lineup"]
        if lu is None:
            key = ("bad",) if e["bad"] else ("blank",)
            ids = None
        else:
            ids = [(-1 if nm is None else pid(nm)) for _s, nm in lu]
            if e["masked"]:
                key = None                                   # its own row: hidden slots are not assumed equal
            elif kind == "showdown":
                key = ("sd", ids[0], tuple(sorted(ids[1:])))
            else:
                key = ("cl", tuple(sorted(ids)))
        i = key_row.get(key) if key is not None else None
        pts8 = int(round(e["points"] * E8))
        if i is None or rows[i]["pts8"] != pts8 or rows[i]["tr"] != e["tr"]:
            i = len(rows)
            rows.append({"ids": ids, "n": 0, "pts8": pts8, "rank": e["rank"], "tr": e["tr"],
                         "state": ("unreadable" if e["bad"] else "blank") if ids is None else "lineup"})
            if key is not None:
                key_row[key] = i
        rows[i]["n"] += 1
        rows[i]["rank"] = min(rows[i]["rank"], e["rank"])
        if uname and S._norm(e["user"]).lower() == uname:
            mine.append({"row": i, "k": e["k"], "of": e["n"], "rank": e["rank"], "points": e["points"],
                         "tr": e["tr"]})
    det = detail or {}
    snap = {"schema": SCHEMA, "contest_id": int(cid), "sha256": sha, "kind": kind, "final": parsed["final"],
            "entries": len(parsed["entries"]), "slots": slots, "players": players, "rows": rows, "mine": mine,
            "table": {nm: {"slots": dict(v["slots"]), "fpts": v["fpts"]} for nm, v in parsed["table"].items()},
            "report": rep, "file_ts": file_ts, "read_ts": now if now is not None else time.time(),
            "contest": {k: det.get(k) for k in ("name", "entry_fee", "prize_pool", "places_paid", "max_entries",
                                               "starts", "draft_group_id", "payouts") if det.get(k) is not None},
            "owner_found": bool(mine), "privacy": "no handle, no entry id; competitors are anonymous rows"}
    # no forbidden key anywhere; and no entrant's handle where a NAME is kept (the players, the table, the contest's
    # facts). The fixed words of this format ("classic", "lineup", a slot) are not searched: a handle spelled like one
    # would otherwise refuse the whole contest.
    SN.check_no_handles(snap, ())
    SN.check_no_handles({"players": players, "table": sorted(snap["table"]),
                         "contest": [v for v in snap["contest"].values() if isinstance(v, str)]},
                        parsed["handles"], set(players) | set(parsed["table"]))
    if uname and any(uname == S._norm(x).lower() for x in players):
        raise SN.HandleLeak("the owner's username among the player names")
    return snap


# ---- 3.4 reconstruction -----------------------------------------------------------------------------------------
def export_points(snap):
    """{name key: quarter points} from the export's own player table (DraftKings' FPTS at the download), and the
    names it could not place on the quarter lattice."""
    out, off = {}, []
    for nm, v in (snap.get("table") or {}).items():
        if v.get("fpts") is None:
            continue
        try:
            out[name_key(nm)] = q_of(v["fpts"])
        except ValueError:
            off.append(nm)
    return out, off


def _rank_table(rows, tot):
    """{total: (rank, entries at it)} by DraftKings' tie rule, and the totals in order with their counts."""
    cnt = collections.Counter()
    for r, t in zip(rows, tot):
        cnt[t] += r["n"]
    order = sorted(cnt, reverse=True)
    rk, ahead = {}, 0
    for t in order:
        rk[t] = (ahead + 1, cnt[t])
        ahead += cnt[t]
    return rk, order, cnt


def _points_at(order, cnt, place):
    """The total of the entry at finishing place `place` (1-based), or None past the field."""
    seen = 0
    for t in order:
        seen += cnt[t]
        if seen >= place:
            return t
    return None


def reconstruct(snap, points=None, ranges=RANGES, near=NEAR_ROWS):
    """The contest rescored and ranked (module docstring: RECONSTRUCT, OPPORTUNITY). `points`: {name or name key:
    quarter points} laid OVER the export's own FPTS (a pasted box, later an automated source); None = the export's
    figures alone. Returns {"rank_kind": "EXACT" | "RECONSTRUCTED", "assumption", "points_source", "field",
    "mine": [...], "check"}; every points figure is DraftKings points (eighths exact)."""
    base, off = export_points(snap)
    over = {name_key(k): int(v) for k, v in (points or {}).items()}
    pq = dict(base)
    pq.update(over)
    showdown = snap["kind"] == "showdown"
    mult = [3] + [2] * 5 if showdown else [2] * len(snap["slots"])
    keys = [name_key(nm) for nm in snap["players"]]
    unscored = set()
    tot, masked_rows, masked_slots = [], 0, 0
    for r in snap["rows"]:
        ids = r["ids"]
        if ids is None:
            tot.append(0 if r["state"] == "blank" else r["pts8"])
            continue
        t, m = 0, 0
        for j, i in enumerate(ids):
            if i < 0:
                m += 1
                continue
            q = pq.get(keys[i])
            if q is None:
                unscored.add(snap["players"][i])
            else:
                t += mult[j] * q
        if m:
            masked_rows += r["n"]
            masked_slots += m * r["n"]
        tot.append(t)
    unreadable = sum(r["n"] for r in snap["rows"] if r["state"] == "unreadable")
    exact = not masked_rows and not unscored and not unreadable and not off
    rk, order, cnt = _rank_table(snap["rows"], tot)
    N = snap["entries"]
    # how the rescoring compares with DraftKings' own Points column (only meaningful on the export's own figures)
    full = [(r, t) for r, t in zip(snap["rows"], tot) if r["ids"] is not None and all(i >= 0 for i in r["ids"])]
    agree = sum(r["n"] for r, t in full if t == r["pts8"])
    det = snap.get("contest") or {}
    paid = det.get("places_paid")
    marks = {"first": _points_at(order, cnt, 1), "top10": _points_at(order, cnt, 10),
             "top100": _points_at(order, cnt, 100), "top1pct": _points_at(order, cnt, max(1, -(-N // 100))),
             "cash": _points_at(order, cnt, int(paid)) if paid else None}
    out_mine = []
    for me in snap.get("mine") or []:
        i = me["row"]
        t = tot[i]
        rank, tied = rk[t]
        below = sum(c for tt, c in cnt.items() if tt < t)
        gaps = {k: (None if v is None else max(0, v - t) / E8) for k, v in marks.items()}
        ahead_rows = [j for j in range(len(tot)) if tot[j] > t]
        behind = {}
        for rg in ranges:
            lo = t - int(round(rg * E8))
            js = [j for j in range(len(tot)) if lo <= tot[j] < t]
            behind[f"{rg:g}"] = _group(snap, js, tot, t, me, near)
        row = snap["rows"][i]
        out_mine.append({
            "entry": me["k"], "of": me["of"], "points": t / E8, "rank": rank, "tied_with": tied - 1, "field": N,
            "beats_pct": round(100.0 * below / (N - 1), 2) if N > 1 else None,
            "export": {"rank": me["rank"], "points": me["points"], "time_remaining": me["tr"]},
            "lineup": [{"slot": s, "player": (None if pid < 0 else snap["players"][pid]),
                        "points": (None if pid < 0 or pq.get(keys[pid]) is None
                                   else (3 if (showdown and n == 0) else 2) * pq[keys[pid]] / E8)}
                       for n, (s, pid) in enumerate(zip(snap["slots"], row["ids"] or []))],
            "hidden_slots": sum(1 for pid in (row["ids"] or []) if pid < 0),
            "gaps": gaps, "cash_line_known": marks["cash"] is not None,
            "duplicates": row["n"] - 1 if (row["ids"] is not None and all(p >= 0 for p in row["ids"])) else None,
            "ahead": _group(snap, ahead_rows, tot, t, me, near),
            "behind": behind})
    return {"contest_id": snap["contest_id"], "kind": snap["kind"], "final": snap["final"],
            "rank_kind": "EXACT" if exact else "RECONSTRUCTED",
            "assumption": None if exact else ASSUMPTION,
            "why_not_exact": None if exact else {
                "entries_with_hidden_slots": masked_rows, "hidden_slots": masked_slots,
                "players_without_a_score": sorted(unscored)[:40], "n_players_without_a_score": len(unscored),
                "unreadable_lineups": unreadable, "scores_off_the_quarter_lattice": off[:10]},
            "points_source": ("the export's own FPTS" if not over else
                              f"the export's FPTS with {len(over)} player(s) from the box score laid over"),
            "field": {"entries": N, "marks": {k: (None if v is None else v / E8) for k, v in marks.items()},
                      "places_paid": paid, "cash_line": ("unknown: the export carries no payout table" if not paid
                                                         else None)},
            "check": {"fully_known_entries": sum(r["n"] for r, _t in full), "match_dk_points": agree,
                      "note": "entries whose rescored total equals DraftKings' own Points column"},
            "time_note": TIME_NOTE, "probability": NO_PROB, "mine": out_mine}


def _group(snap, js, tot, t_me, me, near):
    """A set of competitor rows against one of the owner's entries: how many, who they hold, how many players
    they still have hidden, DraftKings' time remaining against his, and what each must still gain to pass."""
    n = sum(snap["rows"][j]["n"] for j in js)
    own = collections.Counter()
    hidden = collections.Counter()
    tr_cmp = collections.Counter()
    for j in js:
        r = snap["rows"][j]
        if r["ids"] is None:
            hidden["no lineup"] += r["n"]
            continue
        for i in set(x for x in r["ids"] if x >= 0):
            own[i] += r["n"]
        hidden[sum(1 for x in r["ids"] if x < 0)] += r["n"]
        if r["tr"] is None or me.get("tr") is None:
            tr_cmp["unknown"] += r["n"]
        else:
            tr_cmp["more" if r["tr"] > me["tr"] else "fewer" if r["tr"] < me["tr"] else "equal"] += r["n"]
    closest = sorted(js, key=lambda j: (abs(tot[j] - t_me), j))[:near]
    rows = []
    for j in closest:
        r = snap["rows"][j]
        k = None if r["ids"] is None else sum(1 for x in r["ids"] if x < 0)
        need = (t_me - tot[j]) / E8
        rows.append({"points": tot[j] / E8, "entries": r["n"], "time_remaining": r["tr"], "hidden_slots": k,
                     "players": None if r["ids"] is None else [(None if x < 0 else snap["players"][x])
                                                               for x in r["ids"]],
                     # behind him: what it must outscore him by from here (a tie needs exactly this much)
                     "to_tie": need if need >= 0 else None, "lead": -need if need < 0 else None,
                     "per_hidden_player": (round(need / k, 2) if (need > 0 and k) else None),
                     "no_hidden_players_left": bool(k == 0)})
    return {"entries": n,
            "ownership": [{"player": snap["players"][i], "pct": round(100.0 * c / n, 1)}
                          for i, c in own.most_common(15)] if n else [],
            "hidden_slots": {str(k): v for k, v in sorted(hidden.items(), key=lambda kv: str(kv[0]))},
            "time_remaining_vs_mine": dict(tr_cmp), "closest": rows}


# ---- 3.8 the final grade ----------------------------------------------------------------------------------------
def _prize(rank, tied, payouts):
    """The prize of a finish tied `tied` ways from `rank`: the tied places' prizes split evenly, as DraftKings
    splits them; None without a payout table."""
    if not payouts:
        return None
    tot = 0.0
    for r in range(rank, rank + tied):
        tot += next((float(p["prize"]) for p in payouts if int(p["from"]) <= r <= int(p["to"])), 0.0)
    return round(tot / tied, 2)


def final_grade(snap, projections=None, original=None):
    """Each of the owner's entries once the contest is FINAL (None for a live snapshot): points, rank and tie on
    the export's own figures, the prize and net when the payout table is known, exact duplicates, the pregame
    projection beside the real score when `projections` ({name: {"mean", "ts"}} or {name: mean}) is given, and a
    late-swap counterfactual when `original` ({entry number: [player names]}) is -- an export cannot supply the
    lineup before a swap."""
    if not snap.get("final"):
        return None
    rec = reconstruct(snap)
    det = snap.get("contest") or {}
    pq, _off = export_points(snap)
    proj = {name_key(k): (v.get("mean") if isinstance(v, dict) else v) for k, v in (projections or {}).items()}
    proj_ts = [v.get("ts") for v in (projections or {}).values() if isinstance(v, dict) and v.get("ts")]
    showdown = snap["kind"] == "showdown"
    out = []
    for m in rec["mine"]:
        prize = _prize(m["rank"], m["tied_with"] + 1, det.get("payouts"))
        fee = det.get("entry_fee")
        g = {"entry": m["entry"], "of": m["of"], "points": m["points"], "rank": m["rank"],
             "tied_with": m["tied_with"], "field": m["field"], "beats_pct": m["beats_pct"],
             "rank_kind": rec["rank_kind"], "duplicates": m["duplicates"], "prize": prize, "entry_fee": fee,
             "net": (round(prize - float(fee), 2) if (prize is not None and fee is not None) else None),
             "payout_note": None if prize is not None else "unknown: no payout table for this contest",
             "money": "REAL MONEY only if you entered it; the prize is DraftKings' table, not a record of a payment"}
        players = []
        psum, have = 0.0, True
        for n, sl in enumerate(m["lineup"]):
            nm = sl["player"]
            mult = 1.5 if (showdown and n == 0) else 1.0
            pm = proj.get(name_key(nm)) if nm else None
            if pm is None:
                have = False
            else:
                psum += mult * float(pm)
            players.append({"slot": sl["slot"], "player": nm, "points": sl["points"],
                            "projected": None if pm is None else round(mult * float(pm), 2),
                            "error": None if (pm is None or sl["points"] is None)
                            else round(sl["points"] - mult * float(pm), 2)})
        g["players"] = players
        g["projection"] = ({"points": round(psum, 2), "error": round(m["points"] - psum, 2),
                            "made_ts": min(proj_ts) if proj_ts else None} if (projections and have) else
                           {"points": None, "why": ("no pregame projection given" if not projections else
                                                    "a player of the lineup has no pregame projection")})
        orig = (original or {}).get(m["entry"]) or (original or {}).get(str(m["entry"]))
        if orig:
            keys = [name_key(x) for x in orig]
            if len(keys) == len(m["lineup"]) and all(k in pq for k in keys):
                t = sum((3 if (showdown and n == 0) else 2) * pq[k] for n, k in enumerate(keys))
                ahead = sum(r["n"] for r in snap["rows"] if r["pts8"] > t)
                g["late_swap"] = {"original_points": t / E8, "change": round(m["points"] - t / E8, 3),
                                  "original_rank": ahead + 1,
                                  "note": "the original lineup's points on the final scores, ranked against the "
                                          "final field with your entry as it finished"}
            else:
                g["late_swap"] = {"why": "a player of the original lineup has no final score in this export"}
        else:
            g["late_swap"] = {"why": "not calculable from exports: a swap only changes slots that were still "
                                     "hidden, so no earlier export shows the player swapped out -- give the "
                                     "original lineup"}
        out.append(g)
    return {"contest_id": snap["contest_id"], "final": True, "entries": out, "contest": det,
            "luck_note": "a result is one draw: the projection error says how the players ran against the "
                         "pregame figures, not whether the decision was good"}


# ---- the PC's intake ----------------------------------------------------------------------------------------------
def _small(snap):
    """A snapshot's history block: what is kept of an older snapshot once a newer one holds the rows."""
    return {"sha256": snap.get("sha256"), "file_ts": snap.get("file_ts"), "read_ts": snap.get("read_ts"),
            "final": snap.get("final"), "entries": snap.get("entries"), "report": snap.get("report"),
            "mine": [{k: m.get(k) for k in ("k", "of", "rank", "points", "tr")} for m in snap.get("mine") or []]}


def add_snapshot(rec, snap):
    """The contest's record with `snap` filed: {"contest_id", "first", "latest", "history"} -- the first and the
    newest snapshot keep their rows; every snapshot keeps its small block in time order (HISTORY_KEEP). A
    snapshot already filed (same sha256) changes nothing; an OLDER file than the newest held is filed in the
    history but never becomes `latest`; a final snapshot is never replaced by a live one."""
    rec = dict(rec or {"contest_id": snap["contest_id"], "first": None, "latest": None, "history": []})
    if any(h.get("sha256") == snap.get("sha256") for h in rec["history"]):
        return rec, False
    rec["history"] = sorted(rec["history"] + [_small(snap)], key=lambda h: (h.get("file_ts") or 0))[-HISTORY_KEEP:]
    cur = rec.get("latest")
    newer = cur is None or (snap.get("file_ts") or 0) >= (cur.get("file_ts") or 0)
    if cur is None or (newer and not (cur.get("final") and not snap.get("final"))) or (
            snap.get("final") and not cur.get("final")):
        rec["latest"] = snap
    first = rec.get("first")
    if first is None or (snap.get("file_ts") or 0) < (first.get("file_ts") or 0):
        rec["first"] = snap
    if rec["first"] is rec["latest"] or (rec["first"] or {}).get("sha256") == (rec["latest"] or {}).get("sha256"):
        rec["first"] = rec["latest"]
    return rec, True


def intake(drop_dir=None, username=None, detail_fn=None, log=print):
    """Every export in pc-standings-nba/ not read yet (by name, size and time, then sha256) becomes a snapshot in
    the deep store (`nba_contest_<cid>`), several of one contest kept in time order. The PC only. `detail_fn`
    (default dk.contest_detail, the read dk_standings_nba's intake already makes) supplies the payout table; with
    none the snapshot says the cash line is unknown. One bad file is ledgered (NBACON-intake) and skipped until it
    changes. Returns [(contest id, "live" | "final")] filed."""
    import deep_cache
    drop_dir = drop_dir or SN.DROP_DIR
    if not os.path.isdir(drop_dir):
        return []
    if detail_fn is None:
        import dk
        detail_fn = dk.contest_detail
    seen, _ts = deep_cache.load(SEEN)
    seen = dict(seen or {})
    index, _ts = deep_cache.load(INDEX)
    index = dict(index or {})
    wrote = []
    for fn in S.export_names(drop_dir):
        cid = S.contest_id(fn)
        if not cid or not fn.lower().endswith((".csv", ".zip")):
            continue
        path = os.path.join(drop_dir, fn)
        try:
            st = os.stat(path)
            mark = [st.st_size, int(st.st_mtime)]
            if seen.get(fn) == mark:
                continue
            seen[fn] = mark
            text, sha = S.read_text(path)
            parsed = read_export(text)
            del text
            try:
                detail = detail_fn(cid) or {}
            except Exception as e:
                errlog.note("NBACON-detail", e, path=str(cid))
                detail = {}
            sport = str(detail.get("sport") or "").upper()
            if sport and sport != "NBA":
                raise ValueError(f"contest {cid} is DraftKings' {sport}, not NBA")
            snap = snapshot(parsed, cid, sha=sha, username=username, file_ts=int(st.st_mtime), detail=detail)
            del parsed
            rec, _ts = deep_cache.load(KEY.format(cid=int(cid)))
            rec, added = add_snapshot(rec, snap)
            if added:
                deep_cache.save(KEY.format(cid=int(cid)), rec)
                lt = rec["latest"]
                index[str(cid)] = {"contest_id": int(cid), "name": (lt.get("contest") or {}).get("name"),
                                   "kind": lt["kind"], "final": lt["final"], "entries": lt["entries"],
                                   "snapshots": len(rec["history"]), "file_ts": lt.get("file_ts"),
                                   "mine": len(lt.get("mine") or []),
                                   "starts": (lt.get("contest") or {}).get("starts")}
                deep_cache.save(INDEX, index)
                wrote.append((int(cid), "final" if snap["final"] else "live"))
                log(f"[vigil-pc] NBA contest {cid}: {fn} -> {'final' if snap['final'] else 'live'} snapshot, "
                    f"{snap['entries']:,} entries, {len(snap['mine'])} of yours")
        except Exception as e:
            errlog.note("NBACON-intake", e, path=fn)
            log(f"[vigil-pc] NBA contest: {fn} not read ({type(e).__name__}: {e})")
    deep_cache.save(SEEN, {k: v for k, v in seen.items() if os.path.exists(os.path.join(drop_dir, k))})
    return wrote


# ---- 3.6 the original (pre-lock) projection beside what happened --------------------------------------------------
LIVE_FINISH = "not modelled (in-game projections are a registered model first, 3.7)"
PROCESS_NOTE = ("a rank is one draw; the projection error says how far the slate fell from the model, not whether "
                "the lineup was a good decision")
KIND_WORDS = {"frozen_at_lock": "frozen at lock", "pre_lock_not_frozen": "pre-lock, not frozen yet",
              "none": "no frozen projection"}
CARD_RANGES = (10.0, 25.0, 50.0)        # the card's "within N points behind" choices


def _slate_window(rec):
    """(lo, hi, how): the span of tip times a projection of THIS contest's players can carry. From DraftKings' own
    start when the snapshot has it; else from the earliest export held -- a live one was downloaded during the
    slate, a final one after it. Deliberately narrow: a player who also played the night before must never get
    that night's figure."""
    snap = rec["latest"]
    st = (snap.get("contest") or {}).get("starts")
    if st:
        try:
            import nfl_dfs
            t = nfl_dfs.iso_ts(st)
        except Exception as e:
            errlog.note("NBACON-starts", e, path=str(snap.get("contest_id")))
            t = None
        if isinstance(t, (int, float)):
            return t - 1800, t + 8 * 3600, "DraftKings' start time for the contest"
    hist = [h for h in (rec.get("history") or []) if isinstance(h.get("file_ts"), (int, float))]
    if not hist:
        return None, None, "no start time and no export time"
    h = min(hist, key=lambda x: x["file_ts"])
    a = h["file_ts"]
    if h.get("final"):
        return a - 20 * 3600, a + 3600, "the 20 hours before the final export was downloaded"
    return a - 8 * 3600, a + 8 * 3600, "8 hours either side of the first live export"


def prelock_projections(cid, now=None, frozen_fn=None):
    """The FROZEN pre-lock projections (nba_prelock) of a contest's players, matched by name. The export carries no
    team, so a name stands only when exactly ONE kept row inside the contest's slate window has it; two rows (two
    players of one name, or one player on two nights of the window) give him none and name him in `ambiguous`.
    A row is `frozen_at_lock` once its game is closed (write-once) and `pre_lock_not_frozen` while it is only
    staged; nba_prelock never keeps a row made after the tip. Returns {"on", "by_name": {snapshot player name:
    {"mean", "ts", "kind", "tip_ts", "staged_ts", "game", "minutes"}}, "ambiguous", "window", "note"}.
    `frozen_fn(date)` is for the guards."""
    import deep_cache
    rec, _ts = deep_cache.load(KEY.format(cid=int(cid)))
    out = {"on": False, "by_name": {}, "ambiguous": [], "window": None, "note": None}
    if not rec or not rec.get("latest"):
        out["note"] = "no snapshot of that contest"
        return out
    if frozen_fn is None:
        import nba_prelock
        if not nba_prelock.enabled():
            out["note"] = "the pre-lock store is off in this process"
            return out
        frozen_fn = nba_prelock.frozen
    lo, hi, how = _slate_window(rec)
    if lo is None:
        out["note"] = how
        return out
    import clock
    out["on"], out["window"] = True, {"lo": lo, "hi": hi, "from": how}
    dates = sorted({clock.mt_date(t).isoformat() for t in (lo, (lo + hi) / 2.0, hi)})
    hits = {}
    for d in dates:
        for _pk, f in (frozen_fn(d) or {}).items():
            tip, row = f.get("tip_ts"), f.get("row") or {}
            if not isinstance(tip, (int, float)) or not (lo <= tip <= hi):
                continue
            sts = f.get("source_ts")
            if isinstance(sts, (int, float)) and sts > tip:
                continue            # nba_prelock never keeps one; a row made after the tip is not a pregame figure
            hits.setdefault(name_key(row.get("name")), []).append(f)
    for nm in rec["latest"]["players"]:
        got = hits.get(name_key(nm)) or []
        if len(got) > 1:
            out["ambiguous"].append(nm)
            continue
        if not got:
            continue
        f = got[0]
        row = f["row"]
        mean = (row.get("fp") or {}).get("mean")
        if not isinstance(mean, (int, float)):
            continue                                   # kept as ruled out / unprojected at lock: no figure to show
        out["by_name"][nm] = {"mean": float(mean), "ts": f.get("source_ts"), "tip_ts": f.get("tip_ts"),
                              "staged_ts": f.get("staged_ts"), "game": f.get("game"),
                              "minutes": (row.get("minutes") or {}).get("mean"),
                              "kind": "frozen_at_lock" if f.get("closed_ts") else "pre_lock_not_frozen"}
    out["ambiguous"].sort()
    if not out["by_name"]:
        out["note"] = ("no pre-lock projection was kept for these players inside the contest's window (the freeze "
                       "began 2026-12-16 and keeps a game from 30 minutes before its tip)")
    return out


def projection_compare(standing, pre):
    """Each of the owner's entries with its players' pre-lock projection beside the points so far (3.6): per player
    the projected points (a showdown captain's at 1.5x), when that projection was made, its kind, the actual points
    in this answer and the difference; the entry's totals over the players that HAVE a projection, how many do not,
    and the players that moved the gap most. The live finishing projection is never a number (LIVE_FINISH)."""
    by = (pre or {}).get("by_name") or {}
    amb = set((pre or {}).get("ambiguous") or [])
    showdown = standing.get("kind") == "showdown"
    out = []
    for m in standing.get("mine") or []:
        rows, psum, asum, n_with, n_without, ts = [], 0.0, 0.0, 0, 0, []
        for n, sl in enumerate(m["lineup"]):
            nm = sl["player"]
            f = by.get(nm) if nm else None
            mult = 1.5 if (showdown and n == 0) else 1.0
            r = {"slot": sl["slot"], "player": nm, "actual": sl["points"], "projected": None, "made_ts": None,
                 "tip_ts": None, "kind": "none", "diff": None, "live_finish": None,
                 "why": None if f else ("slot still hidden by DraftKings" if nm is None else
                                        "more than one kept row has this name" if nm in amb else
                                        "no frozen projection")}
            if f:
                r.update(projected=round(mult * f["mean"], 2), made_ts=f.get("ts"), tip_ts=f.get("tip_ts"),
                         kind=f["kind"])
                n_with += 1
                if f.get("ts"):
                    ts.append(f["ts"])
                if sl["points"] is not None:
                    r["diff"] = round(sl["points"] - r["projected"], 2)
                    psum += r["projected"]
                    asum += sl["points"]
            else:
                n_without += 1
            rows.append(r)
        moved = sorted((r for r in rows if r["diff"] is not None), key=lambda r: -abs(r["diff"]))[:3]
        out.append({"entry": m["entry"], "of": m["of"], "players": rows,
                    "with_projection": n_with, "without_projection": n_without,
                    "complete": n_without == 0 and all(r["diff"] is not None for r in rows),
                    "projected": round(psum, 2) if n_with else None,
                    "actual": round(asum, 2) if n_with else None,
                    "diff": round(asum - psum, 2) if n_with else None,
                    "sums_over": "the players with both a projection and a score in this answer",
                    "made_ts": [min(ts), max(ts)] if ts else None,
                    "moved_most": [{"player": r["player"], "diff": r["diff"]} for r in moved],
                    "live_finish": None, "live_finish_note": LIVE_FINISH})
    return {"entries": out, "live_finish_note": LIVE_FINISH, "kinds": KIND_WORDS, "process_note": PROCESS_NOTE,
            "note": (pre or {}).get("note"), "ambiguous": sorted(amb), "window": (pre or {}).get("window"),
            "on": bool((pre or {}).get("on"))}



# ---- reading (the server) ---------------------------------------------------------------------------------------
def listing():
    import deep_cache
    index, ts = deep_cache.load(INDEX)
    rows = sorted((index or {}).values(), key=lambda r: (r.get("file_ts") or 0), reverse=True)
    return {"contests": rows, "ts": ts}


def view(cid, box_text=None, source=None, source_ts=None, projections=None, original=None, ranges=RANGES):
    """What the route answers for one contest: the newest snapshot rescored (with the owner's pasted box score
    laid over when `box_text` is given -- parsed here, kept nowhere), its history, and the final grade when it is
    final. Reads the deep store only."""
    import deep_cache
    rec, ts = deep_cache.load(KEY.format(cid=int(cid)))
    if not rec or not rec.get("latest"):
        return {"contest_id": int(cid), "found": False,
                "why": "no snapshot of that contest (drop its standings export into pc-standings-nba on the PC)"}
    snap = rec["latest"]
    box = None
    points = None
    if box_text:
        got = parse_box(box_text, source=source, ts=source_ts)
        known = {name_key(n) for n in snap["players"]}
        points = {k: q for k, q in got["table"].points_q().items() if k in known}
        box = {"read": got["read"], "unread": got["unread"][:20], "matched": len(points),
               "not_in_this_contest": sorted(r["name"] for k, r in got["table"].rows.items() if k not in known)[:20],
               "source": source, "source_ts": source_ts,
               "lines": [{"player": r["name"], "points": r["q"] / 4.0, "line": r["line"], "kind": r["kind"]}
                         for k, r in sorted(got["table"].rows.items()) if k in known]}
    pre = projections if (isinstance(projections, dict) and "by_name" in projections) else None
    flat = ({nm: {"mean": f["mean"], "ts": f.get("ts")} for nm, f in pre["by_name"].items()} if pre is not None
            else projections)
    standing = reconstruct(snap, points=points, ranges=ranges)
    shown = ({"whose": "box", "text": "your pasted box score laid over the export", "source": source,
              "source_ts": source_ts, "matched": len(points or {}), "export_ts": snap.get("file_ts")} if box else
             {"whose": "export", "text": "the export's own figures", "export_ts": snap.get("file_ts")})
    return {"contest_id": int(cid), "found": True, "ts": ts, "contest": snap.get("contest") or {},
            "snapshot": {k: snap.get(k) for k in ("sha256", "kind", "final", "entries", "file_ts", "read_ts",
                                                 "report", "owner_found")},
            "history": rec.get("history") or [], "box": box, "figures": shown,
            "standing": standing,
            "projection": projection_compare(standing, pre),
            "final_grade": final_grade(snap, projections=flat or None, original=original),
            "ownership_table": sorted(({"player": nm, "slots": v["slots"], "fpts": v["fpts"]}
                                       for nm, v in (snap.get("table") or {}).items()),
                                      key=lambda r: -max(list(r["slots"].values()) or [0]))[:80]}
