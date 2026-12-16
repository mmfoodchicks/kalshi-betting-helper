"""The postgame as a learning system (2026-12-02; the owner's priorities 1 and 4): every recommendation the
tournament boards showed before lock, frozen AT lock with the figures it claimed, graded on DraftKings' real
results once the contest's standings arrive, and pooled across slates into a calibration record -- what the
boards claimed (cash, top 1%, top 0.1%, first place, EV, expected copies) against what happened.

Four parts, each where its data lives:

  SNAPSHOT  (the server; dfs_hindsight.tick, the recorder's half-hourly pass). Every NFL tournament board on disk
            -- the automatic board and the player picker's (`..._pick`) -- is read for each contest it priced. Before
            lock its lists are STAGED (dfs_snapshot_pending: overwritable, the latest pre-lock build); at the first
            pass after lock they are FROZEN (dfs_snapshots), from the board on disk when it was built before lock,
            else from the staged copy, else not at all (a board built after lock is post-lock information and never
            becomes a pre-lock figure: the week-7 Millionaire board, 196653900, was built 115 s after its lock).
            dfs_snapshots is WRITE-ONCE in the database itself: triggers abort any UPDATE or DELETE, and a second
            insert for the same (contest, source) -- INSERT OR REPLACE included -- is ignored. The lineup sheet's
            logged builds (dfslog's dfs_builds, logged before lock) are frozen beside them as source "sheet".
            Frozen: every list row (top_money, top_top1, top_top01, top_win, top_ev), every portfolio size, the
            chalk, the classic board's probes, each with what it claimed (projection, cash / money / top 1% /
            top 0.1% / win %, EV, ROI, expected copies, best-lineup share, each player's field ownership) and the
            board's build time and model versions.
  KIT       (the PC, after dk_standings.intake and dk_postgame.tick; or research/dfs_learn_build.py from away). What
            grading needs from the owner's standings export, and nothing that names an entrant: every player's
            DraftKings points, the score histogram of every entry (exact ranks, exact ties), DraftKings' payout
            table, and the exact count of entries holding each lineup the served boards printed. A kit is refused
            for an export that is not final (time remaining) or not the one the summary was made from.
  GRADE     (wherever the snapshot is). Each frozen lineup on the real points: its rank (entries strictly above
            plus one), its tie group, cash / money / top-1% / top-0.1% / first-place hits by the board's OWN lines
            (rank <= places paid, money places, int(1% x maximum entries), int(0.1% x maximum entries)), its paper
            payout with our entry added at its score and the tied positions' prizes SPLIT as DraftKings splits them,
            and its real copies. Without a kit (a contest summarized from away with no export at hand) the
            committed summary grades it: cash and first place exactly (the summary's cash line and winning score),
            the top 1% / 0.1% against the summary's own lines (one place deeper than the board's), rank and payout
            off the rank knots -- every such row says so (tier "summary").
  RECORD    (the server's background, and committed from away). The plain board's distinct lineups pooled across
            contests: reliability by claimed-probability bins with Wilson 95% intervals, Brier scores, observed over
            claimed with a standard error CLUSTERED BY CONTEST (rows of one contest share one football game: the
            honest sample size is the contest count), EV against paper payouts, and expected against real copies by
            slate type and contest size. Claims too rare to judge yet are named as such. Only snapshots the SERVER
            saw before lock (server_seen: the upload's arrival or the recorder's staging, on the server's clock)
            decide anything; one whose pre-lock status rests on the PC's clock alone is graded and reported apart.

The owner's REAL entries are apart from all of it: the PC reads them out of the export by the DraftKings
username in vigil-pc.cfg ("dk_username"; absent = skipped), never stores the username, and keeps them in the
deep store (dfs_mine), which reaches the server through the deep sync and nowhere else -- never git, never a
committed file, never a route a workflow pulls. Their winnings are computed from DraftKings' payout table with
ties split (the export carries no winnings column).

Pure Python: the server is one core and memory-constrained; the record is aggregated by iterating SQL cursors,
never by holding every row. Nothing here changes a board.
"""
import contextlib
import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import threading
import time
import zlib

import errlog

VERSION = 1
LISTS = ("top_money", "top_top1", "top_top01", "top_win", "top_ev")
CPT_MULT = 1.5
KIT_KEY = "dfs_kit_{cid}"
MINE_KEY = "dfs_mine"                  # the owner's REAL entries, every contest, one private record (PC -> server)
MINE_VIEW_KEY = "dfs_mine_view"        # the same with the boards' claims beside them (built on the server)
RECORD_KEY = "dfs_learn_record"
COMMITTED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "dfs_learn")
_BOARD = re.compile(r"^(cl|sd)_tourney_nfl_(\d+)(_pick)?\.pkl$")
_CAPTURE_MAX_AGE_S = 2 * 86400         # board files and locks this recent are read (dfs_hindsight's window)
_STAGE_AHEAD_S = 2 * 86400             # a board is staged only when its lock is this close
GRADE_LIMIT = 12                       # snapshots graded per pass
# The record's judgement rule, set in the same commit as the first record (not before its numbers were seen): a
# claim is judged only once the boards expected at least
# JUDGE_MIN_HITS hits of it across at least JUDGE_MIN_CONTESTS contests. Below that it is shown, labelled
# "cannot be judged yet".
JUDGE_MIN_HITS = 10.0
JUDGE_MIN_CONTESTS = 5
# A contest whose lineups could not all be scored (a player with no known points) is graded but left out of the
# pool when fewer than this share were scored: the scored ones would be the popular players' lineups.
POOL_MIN_SCORED = 0.9
SIZE_BUCKETS = ((0, 50000, "under 50k entries"), (50000, 150000, "50k-150k entries"),
                (150000, 10 ** 9, "150k+ entries"))
CLAIMS = (
    # name, claimed column, hit column, bin edges (probabilities), what
    ("cash", "claim_cash", "hit_cash", (0, .05, .10, .20, .30, .40, .50, 1.0001),
     "finishes in a paid place (rank <= places paid)"),
    ("money", "claim_money", "hit_money", (0, .05, .10, .20, .30, .40, .50, 1.0001),
     "finishes where the prize beats the fee (rank <= money places)"),
    ("top1", "claim_top1", "hit_top1", (0, .005, .01, .02, .03, .05, .10, 1.0001),
     "finishes in the top 1% (rank <= int(1% x maximum entries))"),
    ("top01", "claim_top01", "hit_top01", (0, .0005, .001, .0025, .005, .01, 1.0001),
     "finishes in the top 0.1% (rank <= int(0.1% x maximum entries))"),
    ("win_any", "claim_win_any", "hit_win_any", (0, .00001, .0001, .001, .01, 1.0001),
     "first place or a share of it (nobody strictly above)"),
    ("win", "claim_win", "hit_win", (0, .00001, .0001, .001, .01, 1.0001),
     "outright first place (nobody above or level)"),
)
COPY_BINS = (0.0, 0.5, 2.0, 5.0, 20.0, 100.0, float("inf"))
_PU = 10 ** 7          # the record's probability unit (exact integer sums)
_DU = 10 ** 4          # its dollar unit


def _norm(s):
    return " ".join(str(s or "").split()).lower()


def _h(x):
    """A DraftKings score in exact hundredths (its points sit on a 0.02 lattice; a captain's 1.5x on 0.01)."""
    return int(round(float(x) * 100))


def lineup_key(pairs, kind):
    """One lineup as a string: showdown 'CPT <captain> | <flex sorted>', classic the nine names sorted. `pairs` is
    [(slot, name)]; names normalised (case, spacing) so the board's spelling and the export's meet."""
    if kind == "showdown":
        cpt = [_norm(n) for s, n in pairs if str(s).upper() == "CPT"]
        rest = sorted(_norm(n) for s, n in pairs if str(s).upper() != "CPT")
        return "CPT " + (cpt[0] if cpt else "?") + " | " + " | ".join(rest)
    return " | ".join(sorted(_norm(n) for _s, n in pairs))


def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), default=str)


def _sha(x):
    return hashlib.sha256(_canon(x).encode()).hexdigest()


# ---- a board's recommendations, as claimed ----------------------------------------------------------------
def _contests(board):
    """[(contest dict, node)] the board priced: a showdown board is one contest; a classic board's results[cid]."""
    if (board or {}).get("kind") == "classic":
        return [((n or {}).get("contest") or {"id": int(cid)}, n) for cid, n in (board.get("results") or {}).items()]
    return [((board or {}).get("contest") or {}, board)] if board else []


def _claims(row):
    c = {k: row.get(k) for k in ("proj", "salary", "cash_pct", "money_pct", "top1_pct", "win_pct", "win_any_pct",
                                 "ev", "ev_notie", "roi_pct", "expected_copies", "opt_pct")}
    if row.get("top01_pct") is not None:
        c["top01_pct"], c["top01_from"] = row["top01_pct"], "the row's top01_pct"
    else:
        t = (row.get("rare") or {}).get("top01") or {}
        if t.get("of_worlds"):
            # the showdown board prints no top-0.1% column; its rare figures carry the same probability summed over
            # the worlds (rare_counts: top01 x n), rounded to 0.1 of a world
            c["top01_pct"] = round(100.0 * float(t.get("worlds_worth") or 0.0) / float(t["of_worlds"]), 5)
            c["top01_from"] = "rare.top01: worlds' worth / worlds"
    if "allowed" in row:
        c["allowed"] = bool(row["allowed"])
    if row.get("rare"):
        c["rare"] = row["rare"]
    return c


def _lineup_rows(row):
    """[[slot, name, team, salary, proj, ownership]] of a board row (showdown: the slot's field ownership; classic:
    the player's field share)."""
    out = []
    for p in row.get("lineup") or []:
        own = p.get("own") if p.get("own") is not None else p.get("field_pct")
        out.append([p.get("slot") or p.get("pos") or "", p.get("name"), p.get("team"), p.get("salary"), p.get("proj"),
                    own])
    return out


def _portfolios(node):
    """{"portfolio_<n>": rows} whichever shape the board kept (showdown "5"/"10"/"20"; classic one "entries")."""
    p = (node or {}).get("portfolio")
    if not isinstance(p, dict):
        return {}
    if isinstance(p.get("entries"), list):
        return {f"portfolio_{len(p['entries'])}": p["entries"]}
    return {f"portfolio_{k}": v["entries"] for k, v in p.items()
            if isinstance(v, dict) and isinstance(v.get("entries"), list)}


def _portfolio_claims(node):
    """{"portfolio_<n>": {"p_any_top1_pct", "in_sample"}}: the chance the board claimed that at least one of the
    portfolio's entries finishes in the top 1% (its selection score, in-sample as the board says)."""
    p = (node or {}).get("portfolio")
    if not isinstance(p, dict):
        return {}
    out = {}
    if isinstance(p.get("entries"), list):
        k, pa = len(p["entries"]), p.get("p_any_top1_pct")
        if isinstance(pa, list) and len(pa) >= k and k:
            out[f"portfolio_{k}"] = {"p_any_top1_pct": pa[k - 1], "in_sample": True}
        return out
    for k, v in p.items():
        if isinstance(v, dict) and isinstance(v.get("entries"), list) and v.get("p_any_top1_pct") is not None:
            out[f"portfolio_{k}"] = {"p_any_top1_pct": v["p_any_top1_pct"],
                                     "in_sample": bool((v.get("p_any_basis") or {}).get("in_sample", True))}
    return out


def _model(board):
    b = board or {}
    fm = b.get("field_model") or {}
    sim = b.get("simulator") or {}
    return {"board_version": b.get("version"), "engine": b.get("engine"), "model": b.get("model"),
            "sims": b.get("sims"), "worlds": b.get("worlds"), "simulator_version": sim.get("version"),
            "simulator_model": sim.get("model"), "deep_weight": sim.get("deep_weight"),
            "field_model": {k: fm.get(k) for k in ("kind", "beta", "top_share_pct", "model", "max_own_pct",
                                                   "collision") if fm.get(k) is not None},
            "model_pair_collision": (b.get("field_duplication") or {}).get("model_pair_collision"),
            "profile": (b.get("profile") or {}).get("name"), "requested_by": (b.get("requested_by") or {}).get("by"),
            "picked": bool(b.get("picked")), "pool_sig": b.get("pool_sig"), "status_sig": b.get("status_sig"),
            "eval_artifact": b.get("eval_artifact"),
            # the build's settings, its seed and the classic generator's entropy (2026-12-16, handoff 7.1)
            "settings": b.get("settings"), "seed": b.get("seed"), "rng_entropy": b.get("rng_entropy")}


def _lock_of(contest):
    import nfl_dfs
    return nfl_dfs.iso_ts(contest.get("starts"))     # DraftKings' contest clock is UTC with a Z


def snapshot_from_board(board, cid, source="board", capture="lock", lock_ts=None):
    """(snapshot, None) of one contest's recommendations on a board, or (None, why). Refused when the board was
    built AFTER the contest locked: a pre-lock figure is never taken from a post-lock build."""
    node = None
    contest = {}
    for c, n in _contests(board):
        if str(c.get("id")) == str(cid):
            contest, node = c, n
    if node is None:
        return None, "the board did not price this contest"
    lock = lock_ts if lock_ts is not None else _lock_of(contest)
    built = (board or {}).get("built_ts")
    if not lock or not built:
        return None, "no lock time or no build time on the board"
    if int(built) > int(lock):
        return None, f"built {int(built) - int(lock)} s after lock (post-lock information)"
    kind = board.get("kind") or "showdown"
    lineups, lists = {}, {}
    named = [(k, node.get(k) or []) for k in LISTS] + sorted(_portfolios(node).items())
    chalk = node.get("chalk") or (board.get("field_model") or {}).get("chalk")
    if isinstance(chalk, dict) and chalk.get("lineup"):
        named.append(("chalk", [chalk]))
    probes = [r for r in node.get("probes") or [] if isinstance(r, dict) and r.get("available") and r.get("lineup")]
    if probes:
        named.append(("probes", probes))
    for name, rows in named:
        keys = []
        for r in rows:
            L = _lineup_rows(r)
            if not L:
                continue
            k = lineup_key([(x[0], x[1]) for x in L], kind)
            keys.append(k)
            lineups.setdefault(k, {"lineup": L, "claims": _claims(r)})
        if keys:
            lists[name] = keys
    body = {"version": VERSION, "contest_id": int(cid), "source": source, "kind": kind,
            "draft_group_id": board.get("draft_group_id"), "lock_ts": int(lock), "built_ts": int(built),
            "mins_before_lock": round((int(lock) - int(built)) / 60.0, 1),
            "contest": {k: contest.get(k) for k in ("id", "name", "entry_fee", "max_entries", "places_paid",
                                                    "prize_pool", "first_prize", "starts")},
            "money_places": node.get("money_places") or board.get("money_places"),
            "model": _model(board), "lineups": lineups, "lists": lists,
            "portfolio_claims": _portfolio_claims(node),
            # the contest's format, for the record's splits (the handoff's 7.2): games on the slate, the entry limit
            # per entrant, the field size
            "format": {"games": 1 if kind == "showdown" else ((board.get("slate") or {}).get("games")),
                       "entry_limit": contest.get("max_entries_per_user"), "entries": contest.get("max_entries")}}
    body["sha256"] = _sha(body)
    body["capture"] = capture
    return body, None


def snapshot_from_sheets(rows, cid, kind, lock_ts, dg):
    """(snapshot, None) of the lineup sheet's logged builds of a draft group (dfslog dfs_builds rows logged BEFORE
    lock), or (None, why). Their claims are the sheet's own: projection and the simulated band."""
    lineups, lists = {}, {}
    for r in rows:
        if int(r.get("ts") or 0) > int(lock_ts):
            continue                                        # logged after lock: not a pre-lock recommendation
        try:
            players = json.loads(r.get("players") or "[]")
        except ValueError:
            continue
        pairs = [("CPT" if p.get("captain") else (p.get("slot") or p.get("pos") or ""), p.get("name")) for p in players]
        if not pairs:
            continue
        k = lineup_key(pairs, kind)
        name = "sheet:" + str(r.get("objective") or "")
        lists.setdefault(name, []).append(k)
        lineups.setdefault(k, {"lineup": [[s, n, None, None, None, None] for s, n in pairs],
                               "claims": {"proj": r.get("total_proj"), "floor": r.get("floor"),
                                          "median": r.get("median"), "ceiling": r.get("ceiling"),
                                          "max": r.get("max"), "salary": r.get("total_salary"),
                                          "logged_ts": r.get("ts")}})
    if not lineups:
        return None, "no sheet build logged before lock"
    body = {"version": VERSION, "contest_id": int(cid), "source": "sheet", "kind": kind, "draft_group_id": dg,
            "lock_ts": int(lock_ts), "built_ts": max(int(v["claims"]["logged_ts"] or 0) for v in lineups.values()),
            "contest": {"id": int(cid)}, "model": {}, "lineups": lineups, "lists": lists}
    body["mins_before_lock"] = round((int(lock_ts) - body["built_ts"]) / 60.0, 1)
    body["sha256"] = _sha({k: v for k, v in body.items() if k != "mins_before_lock"})
    body["capture"] = "lock"
    return body, None


# ---- the write-once store: its own SQLite file ---------------------------------------------------------------------
# Measured 2026-12-02 on the committed snapshots: one frozen board is 110-255 KB of JSON (8-18 KB through zlib), a
# grade 33-62 KB (3-4 KB). A season is ~6-8 frozen snapshots a week (the $1M+ showdowns, the main slate's two
# contests, picked boards, the sheet) over 22 weeks: 33-46 MB as JSON, ~3-4 MB packed. A table that may never be
# pruned (the triggers below) does not belong in the main store, so it has its own file beside it (as the crypto
# record does) and every payload is stored zlib-packed.
_WRITE_ONCE = "dfs_snapshots is write-once: a snapshot frozen at lock is never changed"
_db_lock = threading.Lock()
_ready = set()


def db_path():
    explicit = os.environ.get("DFS_LEARN_DB")
    if explicit:
        return explicit
    import store
    return os.path.join(os.path.dirname(os.path.abspath(store.DB_PATH)), "dfs_learn.db")


@contextlib.contextmanager
def _db():
    with _db_lock:
        c = sqlite3.connect(db_path(), timeout=30)
        try:
            c.execute("PRAGMA journal_mode=WAL")
            with c:
                yield c
        finally:
            c.close()


def _pack(obj):
    return zlib.compress(json.dumps(obj, separators=(",", ":")).encode(), 6)


def _unpack(blob):
    if blob is None:
        return None
    if isinstance(blob, str):
        return json.loads(blob)
    return json.loads(zlib.decompress(blob).decode())


def _ensure():
    path = db_path()
    if path in _ready:
        return
    with _db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS dfs_snapshots (
            contest_id INTEGER, source TEXT, draft_group_id INTEGER, kind TEXT, lock_ts INTEGER, built_ts INTEGER,
            frozen_ts INTEGER, sha256 TEXT, seen INTEGER, payload BLOB, PRIMARY KEY (contest_id, source))""")
        # the database itself refuses a rewrite: no UPDATE, no DELETE, and a second insert (INSERT OR REPLACE
        # included, whose implicit delete fires no trigger) is dropped before it reaches the row
        c.execute(f"""CREATE TRIGGER IF NOT EXISTS dfs_snapshots_no_update BEFORE UPDATE ON dfs_snapshots
            BEGIN SELECT RAISE(ABORT, '{_WRITE_ONCE}'); END""")
        c.execute(f"""CREATE TRIGGER IF NOT EXISTS dfs_snapshots_no_delete BEFORE DELETE ON dfs_snapshots
            BEGIN SELECT RAISE(ABORT, '{_WRITE_ONCE}'); END""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS dfs_snapshots_once BEFORE INSERT ON dfs_snapshots
            WHEN EXISTS (SELECT 1 FROM dfs_snapshots WHERE contest_id = NEW.contest_id AND source = NEW.source)
            BEGIN SELECT RAISE(IGNORE); END""")
        c.execute("""CREATE TABLE IF NOT EXISTS dfs_snapshot_pending (
            contest_id INTEGER, source TEXT, draft_group_id INTEGER, lock_ts INTEGER, built_ts INTEGER,
            staged_ts INTEGER, payload BLOB, PRIMARY KEY (contest_id, source))""")
        c.execute("""CREATE TABLE IF NOT EXISTS dfs_snapshot_grades (
            contest_id INTEGER, source TEXT, kit_sha TEXT, snap_sha TEXT, ts INTEGER, payload BLOB,
            PRIMARY KEY (contest_id, source))""")
        c.execute("""CREATE TABLE IF NOT EXISTS dfs_learn_rows (
            contest_id INTEGER, source TEXT, key TEXT, kind TEXT, entries INTEGER, capture TEXT, tier TEXT,
            in_pool INTEGER, seen INTEGER, fee REAL, claim_cash REAL, claim_money REAL, claim_top1 REAL,
            claim_top01 REAL, claim_win REAL, claim_win_any REAL, claim_ev REAL, claim_copies REAL, points REAL,
            hit_cash INTEGER, hit_money INTEGER, hit_top1 INTEGER, hit_top01 INTEGER, hit_win INTEGER,
            hit_win_any INTEGER, payout REAL, real_copies INTEGER, copies_incl_ours INTEGER,
            PRIMARY KEY (contest_id, source, key))""")
        have = {r[1] for r in c.execute("PRAGMA table_info(dfs_learn_rows)")}
        added = []
        for col, typ in (("games", "INTEGER"), ("entry_limit", "INTEGER"), ("model_version", "TEXT")):
            if col not in have:                # the format splits (2026-12-16); workers migrate at once on boot
                try:
                    c.execute(f"ALTER TABLE dfs_learn_rows ADD COLUMN {col} {typ}")
                    added.append(col)
                except sqlite3.OperationalError as e:
                    errlog.note("LEARN-migrate", e, path=col)
        c.execute("CREATE TABLE IF NOT EXISTS dfs_learn_ingest (name TEXT PRIMARY KEY, sha256 TEXT, ts INTEGER)")
        if added:
            # Rows graded before the format columns existed hold NULL in them, and nothing re-derived them: the
            # committed files are skipped while their sha is unchanged and a grade while its kit is (Fable's review,
            # 2026-12-16 -- the server's record put every old contest under "model unknown" while the committed
            # record named its engine). So once, where the columns were just added: every committed file is
            # ingested again and every graded snapshot regraded on the next pass, from the snapshots themselves.
            # An old grade's rows stay until its regrade lands (a kit no longer on hand keeps them as they were).
            c.execute("DELETE FROM dfs_learn_ingest")
            c.execute("UPDATE dfs_snapshot_grades SET kit_sha = NULL")
        # the SERVER's clock on each board build: when these exact bytes first arrived through the PC's upload
        c.execute("""CREATE TABLE IF NOT EXISTS dfs_board_arrivals (
            name TEXT, sha256 TEXT, arrived_ts INTEGER, PRIMARY KEY (name, sha256))""")
        c.execute("CREATE TABLE IF NOT EXISTS dfs_learn_notes (key TEXT PRIMARY KEY, ts INTEGER)")
    _ready.add(path)


def note_arrival(name, data, now=None):
    """The upload route's hook: the server's own time a tournament board's exact bytes first arrived. A board's
    built_ts is the PC's clock; this is the evidence a build existed on the server before lock."""
    if not _BOARD.match(str(name or "")):
        return False
    _ensure()
    sha = hashlib.sha256(data).hexdigest()
    now = int(time.time() if now is None else now)
    with _db() as c:
        c.execute("INSERT OR IGNORE INTO dfs_board_arrivals (name, sha256, arrived_ts) VALUES (?,?,?)",
                  (name, sha, now))
        c.execute("DELETE FROM dfs_board_arrivals WHERE arrived_ts < ?", (now - 30 * 86400,))
    return True


def _arrived(name, sha):
    with _db() as c:
        r = c.execute("SELECT arrived_ts FROM dfs_board_arrivals WHERE name=? AND sha256=?", (name, sha)).fetchone()
    return r[0] if r else None


def _note_once(key, code, msg, path=None):
    """Ledger a capture problem ONCE, ever (a board that keeps failing would otherwise note every half hour)."""
    with _db() as c:
        cur = c.execute("INSERT OR IGNORE INTO dfs_learn_notes (key, ts) VALUES (?,?)", (key, int(time.time())))
        fresh = cur.rowcount == 1
    if fresh:
        errlog.note(code, msg=msg, path=path or key)
    return fresh


def freeze(snap, now=None):
    """Write one snapshot ONCE. Returns "frozen", "exists" (the same content was already frozen) or "differs" (a
    different snapshot was frozen first: it stands, this one is dropped and ledgered)."""
    _ensure()
    now = int(time.time() if now is None else now)
    with _db() as c:
        old = c.execute("SELECT sha256 FROM dfs_snapshots WHERE contest_id=? AND source=?",
                        (int(snap["contest_id"]), snap["source"])).fetchone()
        if old:
            if old[0] == snap["sha256"]:
                return "exists"
            errlog.note("LEARN-differs", msg="a second, different snapshot for a frozen contest was dropped",
                        path=f"{snap['contest_id']}:{snap['source']}")
            return "differs"
        c.execute("INSERT INTO dfs_snapshots (contest_id, source, draft_group_id, kind, lock_ts, built_ts, frozen_ts, "
                  "sha256, seen, payload) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (int(snap["contest_id"]), snap["source"], snap.get("draft_group_id"), snap["kind"],
                   int(snap["lock_ts"]), int(snap["built_ts"]), now, snap["sha256"],
                   int(bool((snap.get("server_seen") or {}).get("before_lock"))), _pack(snap)))
    return "frozen"


def frozen(cid, source):
    """(snapshot, frozen_ts) or (None, None)."""
    _ensure()
    with _db() as c:
        r = c.execute("SELECT payload, frozen_ts FROM dfs_snapshots WHERE contest_id=? AND source=?",
                      (int(cid), source)).fetchone()
    return (_unpack(r[0]), r[1]) if r else (None, None)


def _stage(snap, now):
    """Keep the latest pre-lock build of a contest, overwritable until lock, so a board rebuilt AFTER lock cannot
    erase the one the owner saw. Its staged_ts is the server's clock: proof the build was here before lock."""
    with _db() as c:
        c.execute("INSERT OR REPLACE INTO dfs_snapshot_pending (contest_id, source, draft_group_id, lock_ts, built_ts, "
                  "staged_ts, payload) VALUES (?,?,?,?,?,?,?)",
                  (int(snap["contest_id"]), snap["source"], snap.get("draft_group_id"), int(snap["lock_ts"]),
                   int(snap["built_ts"]), int(now), _pack(snap)))


def _staged(cid, source):
    """(staged snapshot, staged_ts) or (None, None)."""
    with _db() as c:
        r = c.execute("SELECT payload, staged_ts FROM dfs_snapshot_pending WHERE contest_id=? AND source=?",
                      (int(cid), source)).fetchone()
    return (_unpack(r[0]), r[1]) if r else (None, None)


def _staged_built(cid, source):
    with _db() as c:
        r = c.execute("SELECT built_ts, staged_ts FROM dfs_snapshot_pending WHERE contest_id=? AND source=?",
                      (int(cid), source)).fetchone()
    return (r[0], r[1]) if r else (None, None)


def _frozen_ids(dg, source):
    with _db() as c:
        return {int(r[0]) for r in c.execute("SELECT contest_id FROM dfs_snapshots WHERE draft_group_id=? AND source=?",
                                             (int(dg), source))}


def _ever_seen(dg, source):
    """Whether this server ever staged or froze a board of this draft group and source."""
    with _db() as c:
        return (c.execute("SELECT 1 FROM dfs_snapshots WHERE draft_group_id=? AND source=? LIMIT 1",
                          (int(dg), source)).fetchone() is not None
                or c.execute("SELECT 1 FROM dfs_snapshot_pending WHERE draft_group_id=? AND source=? LIMIT 1",
                             (int(dg), source)).fetchone() is not None)


def _sheet_rows(dg):
    import dfslog
    import store
    dfslog._ensure()
    with store._lock, store._conn() as c:
        rows = c.execute("SELECT ts, objective, players, total_salary, total_proj, floor, median, ceiling, max "
                         "FROM dfs_builds WHERE sport='nfl' AND draft_group_id=? AND backtest=0 "
                         "AND objective NOT LIKE 'tourney:%'", (int(dg),)).fetchall()
    return [dict(r) for r in rows]


def server_seen(arrived_ts, staged, lock):
    """{"ts", "before_lock", "how"}: the earliest SERVER-clock evidence that this build was here -- its bytes'
    upload arrival, or the recorder staging it -- and whether that came before lock. A board's own built_ts is the
    PC's clock: a PC running slow could stamp a post-lock build pre-lock, and a build finished before lock but
    uploaded after it was never on the server before lock. Only a snapshot seen before lock is pooled."""
    ev = [(t, how) for t, how in ((arrived_ts, "its upload arrived"), (staged, "the recorder staged it"))
          if t is not None]
    if not ev:
        return {"ts": None, "before_lock": False, "how": "no server-clock evidence"}
    t, how = min(ev)
    return {"ts": int(t), "before_lock": int(t) < int(lock), "how": f"{how} on the server's clock"}


def _file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# {board file: (mtime, its first lock)} of boards already staged by this process: an unchanged board whose contests
# have not locked is not unpickled again (1-5 MB each, every half hour, beside capture_tourney's own read); and
# {board file: mtime} of boards whose every contest is done (frozen, or its window over and ledgered)
_seen = {}
_done = {}


def capture(now=None, boards_dir=None, get=None):
    """The server's pass: stage every board before its lock, freeze each of its contests at the first pass after.
    Returns {"staged": n, "frozen": n}."""
    import boardshare
    _ensure()
    d = boards_dir or boardshare._DIR
    get = get or boardshare.get
    now = time.time() if now is None else now
    out = {"staged": 0, "frozen": 0}
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for fn in names:
        m = _BOARD.match(fn)
        if not m:
            continue
        dg, source = int(m.group(2)), ("board_pick" if m.group(3) else "board")
        path = os.path.join(d, fn)
        try:
            mtime = os.stat(path).st_mtime
        except OSError:
            continue
        if _done.get(path) == mtime:
            continue
        if time.time() - mtime > _CAPTURE_MAX_AGE_S:
            if not _ever_seen(dg, source):
                # a board this server never staged nor froze, and too old to read now: say so once, never silently
                _note_once(f"old:{fn}:{int(mtime)}", "LEARN-unseen",
                           f"a tournament board older than {_CAPTURE_MAX_AGE_S // 3600} h was never staged or frozen "
                           "(the recorder did not run while it was current)", path=fn)
            _done[path] = mtime
            continue
        hit = _seen.get(path)
        if hit and hit[0] == mtime and now < hit[1]:
            continue
        try:
            payload, _age = get(fn[:-4], None)
            if not payload or payload.get("sport", "nfl") != "nfl":
                continue
            locks = [x for x in (_lock_of(c) for c, _n in _contests(payload)) if x]
            if locks and now < min(locks):
                _seen[path] = (mtime, min(locks))
            sha = None
            done_ids = _frozen_ids(dg, source)
            all_done = True
            for contest, _node in _contests(payload):
                cid, lock = contest.get("id"), _lock_of(contest)
                if not cid or not lock or int(cid) in done_ids:
                    continue
                if now < lock:
                    all_done = False
                    if lock - now > _STAGE_AHEAD_S or int(payload.get("built_ts") or 0) > now:
                        continue
                    sb, _st = _staged_built(cid, source)
                    if sb == payload.get("built_ts"):
                        continue
                    snap, why = snapshot_from_board(payload, cid, source, "lock", lock)
                    if snap:
                        _stage(snap, now)
                        out["staged"] += 1
                    continue
                if now - lock > _CAPTURE_MAX_AGE_S:
                    _note_once(f"window:{cid}:{source}", "LEARN-postlock",
                               "the capture window closed with this contest unfrozen", path=f"{cid}:{source}")
                    continue
                snap, why = snapshot_from_board(payload, cid, source, "lock", lock)
                if snap is not None:
                    if sha is None:
                        sha = _file_sha(path)
                    sb, st = _staged_built(cid, source)
                    snap["server_seen"] = server_seen(_arrived(fn, sha), st if sb == snap["built_ts"] else None, lock)
                else:
                    snap, st = _staged(cid, source)      # the board on disk came after lock: the staged one stands
                    if snap is not None:
                        snap["capture"] = "lock (staged before lock; the board on disk was built after it)"
                        snap["server_seen"] = server_seen(None, st, lock)
                if snap is None:
                    _note_once(f"nopre:{cid}:{source}", "LEARN-postlock", f"no pre-lock board to freeze ({why})",
                               path=f"{cid}:{source}")
                    continue
                if not snap["server_seen"]["before_lock"]:
                    snap["capture"] += " -- not seen by the server before lock (graded, never pooled)"
                if freeze(snap, now) == "frozen":
                    out["frozen"] += 1
                if source == "board":
                    sh, _w = snapshot_from_sheets(_sheet_rows(dg), cid, snap["kind"], lock, dg)
                    if sh:
                        # a sheet build is logged in the server's own store at build time: the server's clock
                        sh["server_seen"] = {"ts": sh["built_ts"], "before_lock": sh["built_ts"] < lock,
                                             "how": "logged by the server when it was built"}
                        if freeze(sh, now) == "frozen":
                            out["frozen"] += 1
            if all_done:
                _done[path] = mtime
        except Exception as e:
            errlog.note("LEARN-capture", e, path=fn)
    return out


# ---- the grading kit: what grading needs from an export, and no entrant --------------------------------------
def _export_rows(text):
    rd = csv.reader(io.StringIO(text))
    head = next(rd, None)
    import dk_standings
    if not head or head[:6] != dk_standings._HEADER:
        raise ValueError("not a DraftKings standings export")
    return rd


def _entry_user(cell):
    m = re.search(r"\((\d+)/(\d+)\)\s*$", cell or "")
    return (cell[:m.start()] if m else (cell or "")).strip()


def want_keys(boards, cid):
    """{lineup key} of every lineup the given boards printed for this contest (plain and picked)."""
    out = set()
    for b in boards:
        if not b:
            continue
        snap, _why = snapshot_from_board(b, cid, "x", "x", lock_ts=10 ** 12)     # every row, whatever its lock
        if snap:
            out.update(snap["lineups"])
    return out


def kit_from_export(text, summary, detail, want=(), username=None):
    """(kit, mine) from one standings export. `want`: the lineup keys whose exact copies to count. `username`: the
    owner's DraftKings username (vigil-pc.cfg), whose entries come back in `mine` and nowhere else; None skips
    them. Raises ValueError on an export that is not final or not the one `summary` was made from."""
    import dk_postgame
    import dk_standings
    kind = summary.get("kind")
    hist, copies, mine, n, not_final = {}, {}, [], 0, 0
    want = set(want or ())
    user = (username or "").strip().casefold() or None
    for r in _export_rows(text):
        if len(r) < 6:
            continue
        try:
            pts = float(r[4] or 0.0)
        except ValueError:
            continue
        n += 1
        try:
            if float(r[3] or 0.0) != 0.0:
                not_final += 1
        except ValueError:
            not_final += 1
        hp = _h(pts)
        hist[hp] = hist.get(hp, 0) + 1
        try:
            lu = dk_standings.parse_lineup(r[5])
        except ValueError:
            lu = None
        k = lineup_key(lu, kind) if lu else None
        if k is not None and k in want:
            copies[k] = copies.get(k, 0) + 1
        if user and _entry_user(r[2]).casefold() == user:
            mine.append({"points": pts, "dk_rank": int(r[0]) if r[0].strip().isdigit() else None,
                         "lineup": [list(x) for x in (lu or [])], "key": k})
    if not_final:
        raise ValueError(f"not final: {not_final} entries still had time remaining")
    if n != int(summary.get("entries") or -1):
        raise ValueError(f"{n} rows against the summary's {summary.get('entries')} entries: not the export the "
                         "summary was made from")
    points = dk_postgame.points_from_export(text)
    off = [o["name"] for o in summary.get("ownership") or [] if o.get("fpts") is not None
           and abs(points.get(_norm(o["name"]), -999.0) - float(o["fpts"])) > 1e-6]
    if off:
        raise ValueError(f"{len(off)} listed players' points differ from the summary's: not its export")
    # The owner's own lineups' copies go on HIS rows only, never into the kit: a kit names no entrant and holds no
    # lineup of his that the boards did not print (so it can never say what he played). One more pass, those keys.
    extra = {m["key"] for m in mine if m["key"]} - want
    own = {}
    if extra:
        for r in _export_rows(text):
            if len(r) < 6:
                continue
            try:
                lu = dk_standings.parse_lineup(r[5])
            except ValueError:
                continue
            k = lineup_key(lu, kind) if lu else None
            if k in extra:
                own[k] = own.get(k, 0) + 1
    for m in mine:
        m["copies"] = (copies.get(m["key"], 0) if m["key"] in want else own.get(m["key"])) if m["key"] else None
    d = detail or {}
    kit = {"version": VERSION, "contest_id": summary.get("contest_id"), "kind": kind, "exact": True,
           "entries": n, "summary_sha256": summary.get("sha256"),
           "points": points, "points_source": "the export's player table (every player DraftKings listed)",
           "score_hist": sorted(([h, c] for h, c in hist.items()), reverse=True),
           "payouts": d.get("payouts") or None, "entry_fee": d.get("entry_fee"),
           "places_paid": d.get("places_paid"), "max_entries": d.get("max_entries"),
           "copies": {k: copies.get(k, 0) for k in sorted(want)},
           "copies_scope": "every lineup the served boards printed for this contest (exact counts over every entry)"}
    kit["sha256"] = _sha({k: v for k, v in kit.items() if k != "sha256"})
    return kit, mine


def summary_kit(summary, detail, points, points_source):
    """A kit for a contest whose export is not at hand: the summary's lines grade it (tier "summary")."""
    d = detail or {}
    mc = {}
    kind = summary.get("kind")
    for b in ((summary.get("duplicates") or {}).get("most_copied") or []):
        L = b.get("lineup") or []
        pairs = ([("CPT", L[0])] + [("FLEX", x) for x in L[1:]]) if kind == "showdown" else [("", x) for x in L]
        mc[lineup_key(pairs, kind)] = int(b["copies"])
    kit = {"version": VERSION, "contest_id": summary.get("contest_id"), "kind": kind, "exact": False,
           "entries": summary.get("entries"), "summary_sha256": summary.get("sha256"),
           "points": {_norm(k): float(v) for k, v in (points or {}).items()}, "points_source": points_source,
           "score_hist": None, "payouts": d.get("payouts") or None, "entry_fee": d.get("entry_fee"),
           "places_paid": d.get("places_paid"), "max_entries": d.get("max_entries"),
           "copies": mc, "copies_scope": "the summary's 20 most-copied builds only (any other lineup: not counted)"}
    kit["sha256"] = _sha({k: v for k, v in kit.items() if k != "sha256"})
    return kit


# ---- grading -----------------------------------------------------------------------------------------------------
def _prize_span(payouts, lo, hi):
    """The mean of DraftKings' prizes over finishing positions lo..hi (a tie group splits them equally)."""
    if not payouts:
        return None
    tot = 0.0
    for row in payouts:
        a, b = max(lo, int(row["from"])), min(hi, int(row["to"]))
        if b >= a:
            tot += (b - a + 1) * float(row["prize"])
    return round(tot / (hi - lo + 1), 4)


class _Field:
    """Exact ranks off a score histogram: above(s) entries strictly above, level(s) entries on s."""

    def __init__(self, hist):
        self.scores = [int(h) for h, _c in hist]            # descending
        self.counts = [int(c) for _h, c in hist]
        self.cum = []
        t = 0
        for c in self.counts:
            self.cum.append(t)                               # entries strictly above scores[i]
            t += c
        self.n = t

    def at(self, s):
        """(above, level) for a score in hundredths."""
        lo, hi = 0, len(self.scores)
        while lo < hi:                                       # first index whose score <= s
            mid = (lo + hi) // 2
            if self.scores[mid] > s:
                lo = mid + 1
            else:
                hi = mid
        if lo == len(self.scores):
            return self.n, 0
        return self.cum[lo], (self.counts[lo] if self.scores[lo] == s else 0)


def lineup_points(L, points):
    """(real points, unknown names) of a frozen lineup on {name key: points}; a captain at 1.5x."""
    tot, unknown = 0.0, []
    for x in L:
        v = points.get(_norm(x[1]))
        if v is None:
            unknown.append(x[1])
        else:
            tot += float(v) * (CPT_MULT if str(x[0]).upper() == "CPT" else 1.0)
    return (None if unknown else round(tot, 2)), unknown


def _summary_copies(summary, kind):
    mc = {}
    for b in ((summary or {}).get("duplicates") or {}).get("most_copied") or []:
        L = b.get("lineup") or []
        pairs = ([("CPT", L[0])] + [("FLEX", x) for x in L[1:]]) if kind == "showdown" else [("", x) for x in L]
        mc[lineup_key(pairs, kind)] = int(b["copies"])
    return mc


def grade(snap, kit, summary=None, own_counts=None):
    """Every frozen lineup on the real results (see the module docstring). `summary` (dk_standings) is needed for a
    summary-tier kit and adds its most-copied counts to any kit. `own_counts` ({lineup key: the owner's own entries
    holding it}, from the private record; None where it is not known) takes his entries out of a lineup's real
    copies: the expected copies are the PUBLIC's, and the real counts include any of our own entries."""
    kind = snap["kind"]
    con = snap.get("contest") or {}
    C = int(con.get("max_entries") or kit.get("max_entries") or kit.get("entries") or 0)
    places = int(con.get("places_paid") or kit.get("places_paid") or 0)
    mplaces = int(snap.get("money_places") or places)
    fee = con.get("entry_fee") if con.get("entry_fee") is not None else kit.get("entry_fee")
    r1, r01 = max(1, int(0.01 * C)), max(1, int(0.001 * C))
    exact = bool(kit.get("score_hist"))
    field = _Field(kit["score_hist"]) if exact else None
    payouts = kit.get("payouts")
    copies = dict(_summary_copies(summary, kind))
    copies.update(kit.get("copies") or {})
    kit_scope = set((kit.get("copies") or {}).keys())
    sp = (summary or {}).get("points") or {}
    out = {}
    for key, rec in snap["lineups"].items():
        pts, unknown = lineup_points(rec["lineup"], kit["points"])
        g = {"points": pts}
        if unknown:
            g["unknown"] = unknown[:6]
        if key in copies:
            g["copies"] = copies[key]
            g["copies_src"] = "export" if key in kit_scope and kit.get("exact") else "summary top 20"
            if own_counts is not None:
                g["copies_ours"] = int(own_counts.get(key, 0))
        if pts is not None:
            s = _h(pts)
            if exact:
                above, level = field.at(s)
                g.update(rank=above + 1, level=level, tier="exact",
                         hit={"cash": above < places, "money": above < mplaces, "top1": above < r1,
                              "top01": above < r01, "win_any": above == 0, "win": above == 0 and level == 0},
                         payout=_prize_span(payouts, above + 1, above + 1 + level))
            else:
                import dk_postgame
                first, cash = sp.get("first"), sp.get("cash_line")
                pl = dk_postgame.place(pts, summary or {}, payouts) or {}
                hit = {"cash": (s >= _h(cash)) if cash is not None else None,
                       "top1": (s >= _h(sp["top_1pct"])) if sp.get("top_1pct") is not None else None,
                       "top01": (s >= _h(sp["top_0_1pct"])) if sp.get("top_0_1pct") is not None else None,
                       "win_any": (s >= _h(first)) if first is not None else None,
                       "win": (s > _h(first)) if first is not None else None}
                hit["money"] = hit["cash"] if mplaces == places else (
                    (pl.get("rank") or 10 ** 9) <= mplaces if pl.get("rank") else None)
                g.update(rank=pl.get("rank"), tier="summary", hit=hit, payout=pl.get("prize"),
                         approx="rank and payout off the summary's rank knots; top 1% / 0.1% against the summary's "
                                "own lines (one place deeper than the board's); cash and first place exact")
        out[key] = g
    lists = {}
    for name, keys in snap["lists"].items():
        gs = [out[k] for k in keys]
        sc = [x for x in gs if x["points"] is not None]
        paid = [x.get("payout") for x in sc]
        ps = sorted(x["points"] for x in sc)
        best = max(sc, key=lambda x: x["points"]) if sc else None
        lists[name] = {"n": len(keys), "scored": len(sc),
                       "cashed": sum(1 for x in sc if (x.get("hit") or {}).get("cash")),
                       "top1": sum(1 for x in sc if (x.get("hit") or {}).get("top1")),
                       "top01": sum(1 for x in sc if (x.get("hit") or {}).get("top01")),
                       "first": sum(1 for x in sc if (x.get("hit") or {}).get("win_any")),
                       "fees": round(float(fee) * len(sc), 2) if fee else None,
                       "paid": round(sum(paid), 2) if sc and all(v is not None for v in paid) else None,
                       "best": best["points"] if best else None, "best_rank": best.get("rank") if best else None,
                       "median": round(0.5 * (ps[(len(ps) - 1) // 2] + ps[len(ps) // 2]), 2) if ps else None}
    return {"version": VERSION, "contest_id": snap["contest_id"], "source": snap["source"],
            "snap_sha": snap["sha256"], "kit_sha": kit.get("sha256"), "tier": "exact" if exact else "summary",
            "points_source": kit.get("points_source"), "copies_scope": kit.get("copies_scope"),
            "entries": kit.get("entries"), "lines": {"capacity": C, "places_paid": places, "money_places": mplaces,
                                                     "top1_rank": r1, "top01_rank": r01},
            "paper_note": "paper: each lineup entered once, added to the real field at its score; a tie splits the "
                          "tied positions' prizes as DraftKings does",
            "lineups": out, "lists": lists}


def rows_from(snap, gr):
    """The record's rows: one per graded lineup. In the calibration pool (in_pool): the automatic board's
    lineups only (the picked board and the sheets are graded and shown, never pooled). seen: the SERVER saw this
    build before lock (server_seen); the record's verdicts read only those, and the rest are reported apart as
    resting on the PC's clock alone."""
    out = []
    con = snap.get("contest") or {}
    scored = sum(1 for g in gr["lineups"].values() if g["points"] is not None)
    pool_ok = snap["source"] == "board" and scored >= POOL_MIN_SCORED * max(1, len(gr["lineups"]))
    seen = int(bool((snap.get("server_seen") or {}).get("before_lock")))
    games, lim, ver = _format_of(snap)
    fmt = {"games": games, "entry_limit": lim, "model_version": ver}
    for key, g in gr["lineups"].items():
        c = snap["lineups"][key]["claims"]
        h = g.get("hit") or {}

        def p(k):
            return None if c.get(k) is None else float(c[k]) / 100.0

        def b(k):
            return None if h.get(k) is None else int(bool(h[k]))
        out.append({"contest_id": int(snap["contest_id"]), "source": snap["source"], "key": key, "kind": snap["kind"],
                    "entries": int(gr.get("entries") or con.get("max_entries") or 0), "capture": snap.get("capture"),
                    "tier": g.get("tier") or gr["tier"], "in_pool": int(pool_ok and g["points"] is not None),
                    "seen": seen,
                    "fee": con.get("entry_fee"), "claim_cash": p("cash_pct"), "claim_money": p("money_pct"),
                    "claim_top1": p("top1_pct"), "claim_top01": p("top01_pct"), "claim_win": p("win_pct"),
                    "claim_win_any": p("win_any_pct"), "claim_ev": c.get("ev"), "claim_copies": c.get("expected_copies"),
                    "points": g["points"], "hit_cash": b("cash"), "hit_money": b("money"), "hit_top1": b("top1"),
                    "hit_top01": b("top01"), "hit_win": b("win"), "hit_win_any": b("win_any"),
                    "payout": g.get("payout"),
                    "real_copies": ((g["copies"] - g.get("copies_ours", 0)) if g.get("copies_src") == "export"
                                    else None),
                    "copies_incl_ours": (None if g.get("copies_src") != "export"
                                         else int("copies_ours" not in g)), **fmt})
    # The portfolio's own claim -- at least one entry in the top 1% -- one row a contest (in_pool 2), the LARGEST
    # portfolio only: the smaller ones are its prefixes, and counting nested sizes as separate rows would count one
    # outcome several times.
    pc = snap.get("portfolio_claims") or {}
    if pc:
        name = max(pc, key=lambda k: int(k.split("_")[1]))
        keys = snap["lists"].get(name) or []
        hits = [(gr["lineups"][k].get("hit") or {}).get("top1") for k in keys]
        if keys and all(h is not None for h in hits):
            out.append({"contest_id": int(snap["contest_id"]), "source": snap["source"], "key": name,
                        "kind": snap["kind"], "entries": int(gr.get("entries") or con.get("max_entries") or 0),
                        "capture": snap.get("capture"), "tier": gr["tier"], "in_pool": 2 if pool_ok else 0,
                        "seen": seen, "claim_top1": float(pc[name]["p_any_top1_pct"]) / 100.0,
                        "hit_top1": int(any(hits)), **fmt})
    return out


# ---- the record ------------------------------------------------------------------------------------------------
def wilson(k, n, z=1.96):
    """The Wilson score interval for k of n, as (low, high); (None, None) for n = 0."""
    if not n:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def clustered_ratio(pairs):
    """Observed over expected, sum O / sum E, with a standard error clustered by contest: pairs [(O_c, E_c)]."""
    so, se = sum(o for o, _e in pairs), sum(e for _o, e in pairs)
    g = len(pairs)
    if se <= 0:
        return None, None
    r = so / se
    if g < 2 or so == 0:
        return r, None             # no hit at all: the spread between contests says nothing (it would read 0)
    v = g / (g - 1) * sum((o - r * e) ** 2 for o, e in pairs) / (se * se)
    return r, math.sqrt(v)


def _format_of(snap):
    """(games, entry limit, model version) of a snapshot; a snapshot frozen before the format was kept (2026-12-16)
    gives what it can -- a showdown is one game -- and None where it cannot say."""
    f = snap.get("format") or {}
    games = f.get("games") if f.get("games") is not None else (1 if snap.get("kind") == "showdown" else None)
    lim = f.get("entry_limit", (snap.get("contest") or {}).get("max_entries_per_user"))
    m = snap.get("model") or {}
    ver = None
    if m.get("engine") is not None or m.get("simulator_version") is not None:
        ver = f"engine {m.get('engine')} / simulator {m.get('simulator_version')}"
    try:
        games = int(games) if games is not None else None
        lim = int(lim) if lim is not None else None
    except (TypeError, ValueError):
        games = lim = None
    return games, lim, ver


SLATE_CLASSES = (("showdown", "showdown (1 game)"), ("small", "classic, 2-6 games"), ("large", "classic, 7+ games"))
ENTRY_CLASSES = (("single", "single-entry"), ("limited", "2-20 entries an entrant"), ("mass", "21+ entries an entrant"))


def slate_class(kind, games):
    """The owner's small-slate question (handoff 7.2: "Do not assume the answer") needs classic slates split by size."""
    if kind == "showdown":
        return SLATE_CLASSES[0][1]
    if games is None:
        return "slate size unknown"
    return SLATE_CLASSES[1][1] if games <= 6 else SLATE_CLASSES[2][1]


def entry_class(limit):
    if limit is None:
        return "entry limit unknown"
    return ENTRY_CLASSES[0][1] if limit <= 1 else (ENTRY_CLASSES[1][1] if limit <= 20 else ENTRY_CLASSES[2][1])


def _size(entries):
    for lo, hi, name in SIZE_BUCKETS:
        if lo <= int(entries or 0) < hi:
            return name
    return SIZE_BUCKETS[-1][2]


def _kind_cell(bk):
    """One claim within one slate type: lineups, contests, claimed and real hits, real / claimed by contest."""
    r, se = clustered_ratio([(o, e / _PU) for _c, (o, e, _k) in sorted(bk.items())])
    sp = sum(e for _o, e, _k in bk.values())
    return {"rows": sum(k for _o, _e, k in bk.values()), "contests": len(bk),
            "claimed_hits": round(sp / _PU, 3), "hits": sum(o for o, _e, _k in bk.values()),
            "observed_over_claimed": None if r is None else round(r, 4),
            "ratio_se_by_contest": None if se is None else round(se, 4),
            "judged": sp >= JUDGE_MIN_HITS * _PU and len(bk) >= JUDGE_MIN_CONTESTS}


SPLITS = ("slate", "entry_limit", "contest_size", "model_version")


def _split_cells(r):
    """{dimension: cell} for one record row (handoff 7.2's split by format; the kind is already by_kind)."""
    return {"slate": slate_class(r.get("kind"), r.get("games")), "entry_limit": entry_class(r.get("entry_limit")),
            "contest_size": _size(r.get("entries")), "model_version": r.get("model_version") or "model unknown"}


def record_from_rows(rows):
    """The calibration record over an ITERABLE of pool rows (rows_from's shape, in_pool rows only; consumed once,
    never held): every claim's reliability bins, Brier score and clustered observed/claimed, EV against paper
    payouts, expected against real copies."""
    # Every sum is an exact integer (probabilities in units of 1e-7 -- the finest a board prints is a 0.00001%
    # top-0.1% figure -- dollars in 1e-4, copies in tenths), so the record is the same whatever order its rows
    # arrive in: the server reads them off SQL, the committed build off its files.
    acc = {name: {"bins": [[0, 0, 0] for _ in range(len(edges) - 1)], "n": 0, "sp": 0, "hits": 0, "brier": 0,
                  "by_c": {}, "tiers": {}, "by_kind": {}, "splits": {d: {} for d in SPLITS}}
           for name, _c, _hc, edges, _w in CLAIMS}
    ev = {"n": 0, "claim": 0, "paid": 0, "fees": 0, "by_c": {}, "by_kind": {}}
    port = {}                                     # kind -> {contest: (hit, claim in _PU)}
    cp = {"groups": {}, "bins": [[0, 0, 0] for _ in range(len(COPY_BINS) - 1)], "rows": 0,
          "zero_claim_copied": 0, "zero_claim": 0}
    contests, kinds = set(), {}
    for r in rows:
        cid = r["contest_id"]
        if r.get("in_pool") == 2:
            if r.get("claim_top1") is not None and r.get("hit_top1") is not None:
                port.setdefault(r["kind"], {})[cid] = (int(r["hit_top1"]), int(round(float(r["claim_top1"]) * _PU)), 1)
            continue
        contests.add(cid)
        kinds[cid] = r["kind"]
        for name, ccol, hcol, edges, _w in CLAIMS:
            p, y = r.get(ccol), r.get(hcol)
            if p is None or y is None:
                continue
            a = acc[name]
            P, Y = int(round(float(p) * _PU)), int(y)
            i = next(j for j in range(len(edges) - 1) if P < round(edges[j + 1] * _PU))
            a["bins"][i][0] += 1
            a["bins"][i][1] += P
            a["bins"][i][2] += Y
            a["n"] += 1
            a["sp"] += P
            a["hits"] += Y
            a["brier"] += (P - Y * _PU) ** 2
            o, e = a["by_c"].get(cid, (0, 0))
            a["by_c"][cid] = (o + Y, e + P)
            bk = a["by_kind"].setdefault(r["kind"], {})
            o, e, k = bk.get(cid, (0, 0, 0))
            bk[cid] = (o + Y, e + P, k + 1)
            for d, cell in _split_cells(r).items():
                sk = a["splits"][d].setdefault(cell, {})
                o, e, k = sk.get(cid, (0, 0, 0))
                sk[cid] = (o + Y, e + P, k + 1)
            a["tiers"][r["tier"]] = a["tiers"].get(r["tier"], 0) + 1
        if r.get("claim_ev") is not None and r.get("payout") is not None:
            C_, Pd = int(round(float(r["claim_ev"]) * _DU)), int(round(float(r["payout"]) * _DU))
            ev["n"] += 1
            ev["claim"] += C_
            ev["paid"] += Pd
            ev["fees"] += int(round(float(r.get("fee") or 0.0) * _DU))
            o, e = ev["by_c"].get(cid, (0, 0))
            ev["by_c"][cid] = (o + Pd, e + C_)
            bk = ev["by_kind"].setdefault(r["kind"], {})
            o, e, k = bk.get(cid, (0, 0, 0))
            bk[cid] = (o + Pd, e + C_, k + 1)
        if r.get("real_copies") is not None and r.get("claim_copies") is not None:
            e, n = int(round(float(r["claim_copies"]) * 10)), int(r["real_copies"])
            cp["rows"] += 1
            gk = (r["kind"], _size(r["entries"]))
            g = cp["groups"].setdefault(gk, {"n": 0, "e": 0, "r": 0, "contests": set(), "lr": [], "e_zero": 0,
                                             "incl_ours": 0})
            g["n"] += 1
            g["e"] += e
            g["r"] += n
            g["contests"].add(cid)
            g["incl_ours"] += int(bool(r.get("copies_incl_ours")))
            if e >= 5 and n >= 1:
                g["lr"].append(math.log(10.0 * n / e))
            if e == 0:
                g["e_zero"] += 1
                cp["zero_claim"] += 1
                cp["zero_claim_copied"] += int(n >= 2)
            i = next(j for j in range(len(COPY_BINS) - 1) if e < COPY_BINS[j + 1] * 10)
            cp["bins"][i][0] += 1
            cp["bins"][i][1] += e
            cp["bins"][i][2] += n
    claims_out, cannot = {}, []
    for name, _c, _hc, edges, what in CLAIMS:
        a = acc[name]
        G = len(a["by_c"])
        ratio, se = clustered_ratio([(o, e / _PU) for _c, (o, e) in sorted(a["by_c"].items())])
        judged = a["sp"] >= JUDGE_MIN_HITS * _PU and G >= JUDGE_MIN_CONTESTS
        if not judged:
            cannot.append(name)
        bins = []
        for j, (n, sp, hits) in enumerate(a["bins"]):
            if not n:
                continue
            lo, hi = wilson(hits, n)
            m = sp / _PU / n
            bins.append({"from": edges[j], "to": min(1.0, edges[j + 1]), "n": n, "claimed": round(m, 6),
                         "observed": round(hits / n, 6), "hits": hits, "wilson95": [round(lo, 6), round(hi, 6)],
                         "claim_inside": lo <= m <= hi})
        mean = a["sp"] / _PU / a["n"] if a["n"] else None
        claims_out[name] = {
            "what": what, "rows": a["n"], "contests": G, "claimed_hits": round(a["sp"] / _PU, 3), "hits": a["hits"],
            "observed_over_claimed": None if ratio is None else round(ratio, 4),
            "ratio_se_by_contest": None if se is None else round(se, 4),
            "brier": round(a["brier"] / (_PU * _PU) / a["n"], 6) if a["n"] else None,
            # the same rows forecast flat at their own mean claim m, mean of (m - y)^2 = m^2 - 2m y_bar + y_bar:
            # what the claims' spread between lineups is worth (a lower brier than this one)
            "brier_flat": (round(mean * mean - 2 * mean * a["hits"] / a["n"] + a["hits"] / a["n"], 6)
                           if a["n"] else None),
            "judged": judged, "tiers": a["tiers"], "bins": bins,
            "by_kind": {kd: _kind_cell(bk) for kd, bk in sorted(a["by_kind"].items())},
            # the same cell, one dimension at a time (handoff 7.2); a cell's verdict waits for its own sample
            "splits": {d: {cell: _kind_cell(bk) for cell, bk in sorted(cells.items())}
                       for d, cells in a["splits"].items()}}
    er, ese = clustered_ratio([(o / _DU, e / _DU) for _c, (o, e) in sorted(ev["by_c"].items())])
    ev_kind = {}
    for kd, bk in sorted(ev["by_kind"].items()):
        r_, se_ = clustered_ratio([(o / _DU, e / _DU) for _c, (o, e, _k) in sorted(bk.items())])
        ev_kind[kd] = {"rows": sum(k for _o, _e, k in bk.values()), "contests": len(bk),
                       "claimed": round(sum(e for _o, e, _k in bk.values()) / _DU, 2),
                       "paid": round(sum(o for o, _e, _k in bk.values()) / _DU, 2),
                       "paid_over_claimed": None if r_ is None else round(r_, 4),
                       "ratio_se_by_contest": None if se_ is None else round(se_, 4),
                       # most of a claimed EV is first-place money: EV is judged only once first place (or a share)
                       # is, for that format (the claims' own rule, below)
                       "judged": bool((claims_out.get("win_any") or {}).get("by_kind", {}).get(kd, {}).get("judged"))}
    ev = {k: (v / _DU if k in ("claim", "paid", "fees") else v) for k, v in ev.items() if k != "by_kind"}
    copies = []
    for (kind, size), g in sorted(cp["groups"].items()):
        copies.append({"kind": kind, "size": size, "rows": g["n"], "contests": len(g["contests"]),
                       "expected": round(g["e"] / 10.0, 1), "real": g["r"],
                       "log_ratio": round(math.log(10.0 * g["r"] / g["e"]), 3) if g["e"] > 0 and g["r"] > 0 else None,
                       "ratio": round(10.0 * g["r"] / g["e"], 3) if g["e"] > 0 else None,
                       "geomean_ratio": round(math.exp(math.fsum(g["lr"]) / len(g["lr"])), 3) if g["lr"] else None,
                       "geomean_rows": len(g["lr"]), "claimed_zero": g["e_zero"],
                       "rows_incl_ours": g["incl_ours"]})
    copies_kind = {}
    for kd in sorted({g["kind"] for g in copies}):
        gs = [g for g in copies if g["kind"] == kd]
        cs = set()
        for (kind, _sz), g in cp["groups"].items():
            if kind == kd:
                cs |= g["contests"]
        rs = [g["ratio"] for g in gs if g["ratio"] is not None]
        e_sum = sum(g["expected"] for g in gs)
        copies_kind[kd] = {"rows": sum(g["rows"] for g in gs), "contests": len(cs),
                           "expected": round(e_sum, 1), "real": sum(g["real"] for g in gs),
                           "ratio": round(sum(g["real"] for g in gs) / e_sum, 3) if e_sum > 0 else None,
                           "ratio_low": min(rs) if rs else None, "ratio_high": max(rs) if rs else None,
                           "judged": e_sum >= JUDGE_MIN_HITS and len(cs) >= JUDGE_MIN_CONTESTS}
    port_out = {kd: _kind_cell(bk) for kd, bk in sorted(port.items())}
    copy_bins = [{"from": COPY_BINS[j], "to": COPY_BINS[j + 1] if COPY_BINS[j + 1] != float("inf") else None,
                  "n": n, "mean_expected": round(se_ / 10.0 / n, 2), "mean_real": round(sr / n, 2)}
                 for j, (n, se_, sr) in enumerate(cp["bins"]) if n]
    n_c = len(contests)
    return {"version": VERSION, "contests": n_c,
            "kinds": {k: sum(1 for v in kinds.values() if v == k) for k in sorted(set(kinds.values()))},
            "claims": claims_out, "cannot_judge_yet": cannot,
            "judge_rule": f"a claim is judged once the boards expected {JUDGE_MIN_HITS:g}+ hits of it over "
                          f"{JUDGE_MIN_CONTESTS}+ contests",
            "ev": {"rows": ev["n"], "contests": len(ev["by_c"]), "claimed": round(ev["claim"], 2),
                   "paid": round(ev["paid"], 2), "fees": round(ev["fees"], 2),
                   "paid_over_claimed": None if er is None else round(er, 4),
                   "ratio_se_by_contest": None if ese is None else round(ese, 4),
                   "claimed_roi_pct": round(100 * (ev["claim"] - ev["fees"]) / ev["fees"], 1) if ev["fees"] else None,
                   "paper_roi_pct": round(100 * (ev["paid"] - ev["fees"]) / ev["fees"], 1) if ev["fees"] else None,
                   "by_kind": ev_kind},
            "splits_note": ("each claim split one dimension at a time -- slate (showdown, classic 2-6 games, classic 7+ "
                            "games), entry limit, contest size, model version -- over the same rows; a cell's verdict "
                            "waits for its own sample (the judge rule), and nothing here assumes small slates differ"),
            "portfolio_top1": {"what": "at least one of the largest portfolio's entries in the top 1% (the board's "
                                       "in-sample coverage figure)", "by_kind": port_out},
            "copies": {"groups": copies, "bins": copy_bins, "rows": cp["rows"], "by_kind": copies_kind,
                       "claimed_zero": cp["zero_claim"], "claimed_zero_copied_2plus": cp["zero_claim_copied"]},
            "small_sample": (f"{n_c} contest{'' if n_c == 1 else 's'}. Rows within a contest share one game, so the "
                             "contest count is the honest sample size; the bin intervals treat rows as independent "
                             "and read too narrow, the by-contest standard errors do not.")}


# ---- committed (from away) and live rows, the record and the owner's view ---------------------------------------
def _committed_files(prefix):
    try:
        return sorted(f for f in os.listdir(COMMITTED_DIR) if f.startswith(prefix) and f.endswith(".json"))
    except OSError:
        return []


def load_kit(cid):
    """(kit, where) for a contest: the PC's deep store first (made from the export on the PC), else a committed
    one; (None, None) when neither."""
    import deep_cache
    k, _ts = deep_cache.load(KIT_KEY.format(cid=int(cid)))
    if k:
        return k, "deep store"
    path = os.path.join(COMMITTED_DIR, f"kit_{int(cid)}.json")
    if os.path.exists(path):
        try:
            with open(path) as fh:
                return json.load(fh), "committed"
        except (OSError, ValueError) as e:
            errlog.note("LEARN-kit-read", e, path=path)
    return None, None


def _store_grade(snap, gr):
    rows = rows_from(snap, gr)
    with _db() as c:
        c.execute("INSERT OR REPLACE INTO dfs_snapshot_grades (contest_id, source, kit_sha, snap_sha, ts, payload) "
                  "VALUES (?,?,?,?,?,?)", (int(snap["contest_id"]), snap["source"], gr.get("kit_sha"),
                                           snap["sha256"], int(time.time()), _pack(gr)))
        c.execute("DELETE FROM dfs_learn_rows WHERE contest_id=? AND source=?", (int(snap["contest_id"]), snap["source"]))
        _insert_rows(c, rows)


_ROW_COLS = ("contest_id", "source", "key", "kind", "entries", "capture", "tier", "in_pool", "fee", "claim_cash",
             "claim_money", "claim_top1", "claim_top01", "claim_win", "claim_win_any", "claim_ev", "claim_copies",
             "points", "hit_cash", "hit_money", "hit_top1", "hit_top01", "hit_win", "hit_win_any", "payout",
             "real_copies", "copies_incl_ours", "seen", "games", "entry_limit", "model_version")


def _insert_rows(c, rows):
    c.executemany(f"INSERT OR REPLACE INTO dfs_learn_rows ({', '.join(_ROW_COLS)}) VALUES "
                  f"({', '.join('?' for _ in _ROW_COLS)})", [tuple(r.get(k) for k in _ROW_COLS) for r in rows])


def grade_due(limit=GRADE_LIMIT):
    """Grade every frozen snapshot whose contest now has a kit (or a newer kit than its grade). Returns how many."""
    import dk_standings
    _ensure()
    with _db() as c:
        todo = [(r[0], r[1], r[2]) for r in c.execute(
            "SELECT s.contest_id, s.source, g.kit_sha FROM dfs_snapshots s LEFT JOIN dfs_snapshot_grades g "
            "ON g.contest_id = s.contest_id AND g.source = s.source ORDER BY s.lock_ts")]
    done = 0
    mine = None
    for cid, source, kit_sha in todo:
        if done >= limit:
            break
        try:
            kit, _where = load_kit(cid)
            if not kit:
                continue
            if mine is None:
                import deep_cache
                mine = deep_cache.load(MINE_KEY)[0] or {}
            own = own_counts(mine, cid)
            # a grade is redone when the kit changes or the owner's entries for the contest arrive after it
            sig = kit.get("sha256", "") + ("" if own is None else ":own:" + _sha(own)[:16])
            if sig == kit_sha:
                continue
            summ, _ts = dk_standings.summary(cid)
            snap, _f = frozen(cid, source)
            gr = grade(snap, kit, summ, own_counts=own)
            gr["kit_sha"] = sig
            _store_grade(snap, gr)
            done += 1
        except Exception as e:
            errlog.note("LEARN-grade", e, path=f"{cid}:{source}")
    return done


def own_counts(mine, cid):
    """{lineup key: the owner's entries holding it} for one contest from the private record, or None when the PC
    has not read his entries for it (no dk_username, or the export not read since)."""
    c = ((mine or {}).get("contests") or {}).get(str(cid))
    if c is None:
        return None
    out = {}
    for e in c.get("entries") or []:
        if e.get("key"):
            out[e["key"]] = out.get(e["key"], 0) + 1
    return out


def _ingest_committed():
    """The committed (from-away) graded files into the rows table, each once per version."""
    n = 0
    for fn in _committed_files("graded_"):
        path = os.path.join(COMMITTED_DIR, fn)
        try:
            raw = open(path, "rb").read()
            sha = hashlib.sha256(raw).hexdigest()
            with _db() as c:
                old = c.execute("SELECT sha256 FROM dfs_learn_ingest WHERE name=?", (fn,)).fetchone()
            if old and old[0] == sha:
                continue
            doc = json.loads(raw)
            del raw
            with _db() as c:
                for g in doc.get("graded") or []:
                    c.execute("DELETE FROM dfs_learn_rows WHERE contest_id=? AND source=?",
                              (int(doc["contest_id"]), "retro:" + g["snapshot"]["source"]))
                    rows = rows_from(g["snapshot"], g["grade"])
                    for r in rows:
                        r["source"] = "retro:" + r["source"]
                    _insert_rows(c, rows)
                c.execute("INSERT OR REPLACE INTO dfs_learn_ingest (name, sha256, ts) VALUES (?,?,?)",
                          (fn, sha, int(time.time())))
            n += 1
        except Exception as e:
            errlog.note("LEARN-ingest", e, path=fn)
    return n


# The pool: the automatic board's lineups, a contest's lock-time capture winning over its committed retro grade;
# {seen} 1 = the server saw the build before lock (the verdicts), 0 = the PC's clock alone (reported apart).
_POOL_SQL = ("SELECT * FROM dfs_learn_rows WHERE in_pool IN (1, 2) AND seen = {seen} AND (source = 'board' OR "
             "(source = 'retro:board' AND contest_id NOT IN (SELECT contest_id FROM dfs_learn_rows WHERE "
             "source = 'board' AND in_pool = 1)))")
PC_CLOCK_NOTE = ("graded the same way, but the server has no record of these builds before lock: that they came "
                 "before lock rests on the PC's own clock. Reported apart; no verdict reads them.")


def _contest_cards(limit=24):
    """Per graded contest, newest first: what was graded and how each list did on paper (live grades first; a
    committed one only where no lock-time grade exists)."""
    cards, have = [], set()
    with _db() as c:
        cur = c.execute("SELECT g.contest_id, g.source, g.payload, s.payload FROM dfs_snapshot_grades g JOIN "
                        "dfs_snapshots s ON s.contest_id = g.contest_id AND s.source = g.source ORDER BY s.lock_ts DESC")
        for cid, source, gp, sp in cur:
            snap, gr = _unpack(sp), _unpack(gp)
            cards.append(_card(snap, gr))
            have.add((cid, source))
            if len(cards) >= limit:
                break
    for fn in reversed(_committed_files("graded_")):
        if len(cards) >= limit:
            break
        try:
            with open(os.path.join(COMMITTED_DIR, fn)) as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as e:
            errlog.note("LEARN-card", e, path=fn)
            continue
        for g in doc.get("graded") or []:
            if (int(doc["contest_id"]), g["snapshot"]["source"]) not in have:
                cards.append(_card(g["snapshot"], g["grade"]))
        cards.extend(doc.get("excluded") or [])
    cards.sort(key=lambda x: -(x.get("lock_ts") or 0))
    return cards[:limit]


def _card(snap, gr):
    con = snap.get("contest") or {}
    return {"contest_id": snap["contest_id"], "source": snap["source"], "kind": snap["kind"], "name": con.get("name"),
            "lock_ts": snap["lock_ts"], "built_ts": snap["built_ts"], "mins_before_lock": snap.get("mins_before_lock"),
            "capture": snap.get("capture"), "tier": gr.get("tier"), "entries": gr.get("entries"),
            "server_seen": snap.get("server_seen"),
            "points_source": gr.get("points_source"), "entry_fee": con.get("entry_fee"),
            "model": {k: (snap.get("model") or {}).get(k) for k in ("engine", "simulator_version", "board_version")},
            "lists": gr.get("lists")}


def rebuild_record():
    """The server's record: committed and live rows pooled (a contest's lock-time capture wins over its committed
    retro grade), the per-contest cards and the regression case. Saved to the deep store for the route."""
    import deep_cache
    _ensure()
    _ingest_committed()
    with _db() as c:
        cur = c.execute(_POOL_SQL.format(seen=1))
        cols = [d[0] for d in cur.description]
        rec = record_from_rows(dict(zip(cols, r)) for r in cur)
        cur = c.execute(_POOL_SQL.format(seen=0))
        cols = [d[0] for d in cur.description]
        rec["pc_clock_only"] = dict(record_from_rows(dict(zip(cols, r)) for r in cur), what=PC_CLOCK_NOTE)
    rec["contest_cards"] = _contest_cards()
    rec["regression"] = _committed_json("regression_198214967.json")
    rec["built"] = "live: the server's lock-time snapshots with the committed grades of earlier contests"
    rec["ts"] = int(time.time())
    deep_cache.save(RECORD_KEY, rec)
    return rec


def _committed_json(name):
    path = os.path.join(COMMITTED_DIR, name)
    try:
        with open(path) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        errlog.note("LEARN-committed", e, path=path)
        return None


_NOTE_CLAIMS = {"cash": "cash", "money": "money", "top1": "top1", "top01": "top01", "win": "win",
                "win_any": "win_any"}


def _ratio_text(r, se, n, unit="contest"):
    s = "" if n == 1 else "s"
    if r is None:
        return f"nothing to compare yet ({n} {unit}{s})"
    return f"realized {r:.2f}x" + (f" (SE {se:.2f})" if se is not None else " (no hit yet, so no SE)") + \
        f" over {n} {unit}{s}"


def _short(r, se, n, judged, verified):
    """The history row's few characters: the same numbers as the note, fewer words."""
    lead = "" if verified else "PC clock: "
    if not n:
        return "none verified yet" if verified else "PC clock: none yet"
    if not judged:
        return f"{lead}not judged yet ({n})"
    return f"{lead}{r:.2f}x" + (f" ±{se:.2f}" if se is not None else "") + f" ({n})"


def _note(cell, kind, verified):
    """One tier's words for one claim and format, from the record's own numbers -- never a rescaled claim."""
    if not cell or not cell.get("contests"):
        return {"text": f"no {'verified ' if verified else ''}{kind} contest yet", "judged": False, "contests": 0,
                "ratio": None, "se": None, "short": _short(None, None, 0, False, verified)}
    n, r, se = cell["contests"], cell.get("observed_over_claimed"), cell.get("ratio_se_by_contest")
    if cell.get("judged"):
        text = _ratio_text(r, se, n)
    else:
        text = f"cannot be judged yet ({n} contest{'' if n == 1 else 's'})"
        if not verified and r is not None:
            if cell.get("hits") == 0 and cell.get("claimed_hits") is not None:
                text += f"; so far 0 real of {cell['claimed_hits']:.2f} claimed"
            else:
                text += f"; so far {_ratio_text(r, se, n)}"
    return {"text": text, "judged": bool(cell.get("judged")), "contests": n, "ratio": r, "se": se,
            "short": _short(r, se, n, bool(cell.get("judged")), verified)}


def claim_notes(rec):
    """{format: {claim: {"verified": note, "pc_clock": note}}} for the board's columns: cash, money, top1, top01,
    win, win_any, ev, copies, portfolio_top1. The verdict is the VERIFIED tier's (the server saw the builds before
    lock); the PC-clock tier is said apart and decides nothing. The board's own figure is never touched: these are
    words beside it."""
    out = {}
    pc = (rec or {}).get("pc_clock_only") or {}
    for kind in ("classic", "showdown"):
        row = {}
        for tier, R, verified in (("verified", rec or {}, True), ("pc_clock", pc, False)):
            for claim, name in _NOTE_CLAIMS.items():
                cell = (((R.get("claims") or {}).get(name) or {}).get("by_kind") or {}).get(kind)
                row.setdefault(claim, {})[tier] = _note(cell, kind, verified)
            e = ((R.get("ev") or {}).get("by_kind") or {}).get(kind)
            n_ = _note(e and dict(e, observed_over_claimed=e.get("paid_over_claimed")), kind, verified)
            if e and not e.get("judged"):
                n_["text"] = (f"cannot be judged yet ({e['contests']} contest{'' if e['contests'] == 1 else 's'}): "
                              "most of an EV claim is first-place money, and first place cannot be judged yet")
                if not verified and e.get("paid_over_claimed") is not None:
                    n_["text"] += (f"; below the top, paid {e['paid_over_claimed']:.2f}x the claim so far"
                                   + (f" (SE {e['ratio_se_by_contest']:.2f})" if e.get("ratio_se_by_contest") is not None
                                      else ""))
            row.setdefault("ev", {})[tier] = n_
            c = ((R.get("copies") or {}).get("by_kind") or {}).get(kind)
            if c and c.get("contests"):
                rng = (f"{c['ratio_low']:.1f}x" if c["ratio_low"] == c["ratio_high"]
                       else f"{c['ratio_low']:.1f}-{c['ratio_high']:.1f}x")
                t = (f"real copies of the boards' lineups ran {rng} the expected over {c['contests']} contest"
                     f"{'' if c['contests'] == 1 else 's'} with exports; counts include any entries of our own")
                if not c.get("judged"):
                    t += f" (below the rule: {JUDGE_MIN_CONTESTS}+ contests)"
                row.setdefault("copies", {})[tier] = {
                    "text": t, "judged": bool(c.get("judged")), "contests": c["contests"], "ratio": c.get("ratio"),
                    "low": c["ratio_low"], "high": c["ratio_high"],
                    "short": f"{'' if verified else 'PC clock: '}real {rng} ({c['contests']})"}
            else:
                row.setdefault("copies", {})[tier] = {"text": "no copies counted yet", "judged": False,
                                                      "contests": 0, "ratio": None,
                                                      "short": _short(None, None, 0, False, verified)}
            cellp = (((R.get("portfolio_top1") or {}).get("by_kind")) or {}).get(kind)
            row.setdefault("portfolio_top1", {})[tier] = _note(cellp, kind, verified)
        out[kind] = row
    reg = (rec or {}).get("regression")
    if reg and reg.get("ratio") is not None:
        out["showdown"]["copies"]["example"] = (f"one LV @ CLE board lineup: {reg['board_printed_expected_copies']} "
                                                f"expected, {reg['real']['copies']} real ({reg['ratio']:.2f}x)")
    for kind, row in out.items():
        # the duplication note beside a large expected-copies figure: the board's EV already splits a tied prize
        # by ITS copies, and real copies have run higher, so a shared prize is likely smaller than the EV shows
        meas = [t for t in ("verified", "pc_clock") if row["copies"][t]["contests"]]
        if meas:
            t = meas[0]
            c = row["copies"][t]
            rng = f"{c['low']:.1f}x" if c["low"] == c["high"] else f"{c['low']:.1f}-{c['high']:.1f}x"
            row["dup_note"] = (f"The EV already splits a tied prize among the board's expected copies, but real copies "
                               f"of the boards' lineups have run {rng} the expected ({c['contests']} contest"
                               f"{'' if c['contests'] == 1 else 's'} with exports"
                               f"{'' if t == 'verified' else ', on the PC clock'}"
                               + (f"; {row['copies']['example']}" if row["copies"].get("example") else "")
                               + "; counts include any entries of our own), so a shared prize is likely smaller "
                               "than the EV shows.")
        else:
            row["dup_note"] = ("The EV already splits a tied prize among the board's expected copies; real copies have "
                               "not been counted for this format yet.")
    return out


def load_record():
    """(record, ts) for the route: the server's live record, else the committed one. Reads only."""
    import deep_cache
    rec, ts = deep_cache.load(RECORD_KEY)
    if not rec:
        path = os.path.join(COMMITTED_DIR, "record.json")
        rec = _committed_json("record.json")
        ts = int(os.path.getmtime(path)) if rec else None
    if rec:
        rec = dict(rec, notes=claim_notes(rec))       # a few strings off the stored numbers, for the board's columns
    return rec, ts


# ---- the owner's REAL entries ------------------------------------------------------------------------------------
def mine_from(kit, entries, fee):
    """The owner's entries of one contest, each placed EXACTLY in the field it was part of: rank (entries strictly
    above plus one), the tie group (him included) and DraftKings' split prize over the tied positions."""
    field = _Field(kit["score_hist"])
    out = []
    for m in entries:
        above, level = field.at(_h(m["points"]))
        level = max(1, level)
        out.append({"points": round(float(m["points"]), 2), "rank": above + 1, "tied_with": level - 1,
                    "dk_rank": m.get("dk_rank"), "lineup": m["lineup"], "key": m["key"],
                    "copies": m.get("copies"),
                    "payout": _prize_span(kit.get("payouts"), above + 1, above + level)})
    paid = [x["payout"] for x in out]
    return {"entries": sorted(out, key=lambda x: x["rank"]), "n": len(out), "entry_fee": fee,
            "fees": round(float(fee or 0.0) * len(out), 2),
            "won": round(sum(paid), 2) if all(v is not None for v in paid) else None,
            "how": "winnings from DraftKings' payout table, ties split as DraftKings splits them (the export carries "
                   "no winnings column)"}


def tick_pc(drop_dir=None, username=None, detail_fn=None, board_fn=None, log=print):
    """The PC's pass, after dk_postgame.tick: every export in the drop folder whose contest has a summary gets its
    grading kit once (deep store dfs_kit_<cid>), and -- when vigil-pc.cfg names the owner's DraftKings username --
    his own entries (deep store dfs_mine; the username itself is never stored). One bad file is ledgered and the
    rest still land. Returns the contest ids written."""
    import deep_cache
    import dk_standings
    drop_dir = drop_dir or dk_standings.DROP_DIR
    names = dk_standings.export_names(drop_dir)      # the top of the folder and one folder down
    if detail_fn is None:
        import dk
        detail_fn = dk.contest_detail
    if board_fn is None:
        import boardshare

        def board_fn(kind, dg, pick):
            pre = "sd" if kind == "showdown" else "cl"
            return boardshare.get(f"{pre}_tourney_nfl_{int(dg)}{'_pick' if pick else ''}", None)[0]
    mine_all, _ts = deep_cache.load(MINE_KEY)
    mine_all = dict(mine_all or {"contests": {}})
    mine_all.setdefault("contests", {})
    wrote = []
    for fn in names:
        cid = dk_standings.contest_id(fn)
        if not cid or not fn.lower().endswith((".csv", ".zip")) or cid in wrote:
            continue
        try:
            have_kit = deep_cache.load(KIT_KEY.format(cid=cid))[0] is not None
            if have_kit and (not username or str(cid) in mine_all["contests"]):
                continue
            summ, _ts = dk_standings.summary(cid)
            if not summ:
                continue
            dg = (summ.get("contest") or {}).get("draft_group_id")
            boards = [board_fn(summ.get("kind"), dg, p) for p in (False, True)] if dg else []
            text, _sha = dk_standings.read_text(os.path.join(drop_dir, fn))
            detail = detail_fn(cid) or {}
            kit, mine = kit_from_export(text, summ, detail, want_keys(boards, cid), username=username)
            del text
            if not have_kit:
                deep_cache.save(KIT_KEY.format(cid=cid), kit)
            if username:
                mine_all["contests"][str(cid)] = dict(mine_from(kit, mine, kit.get("entry_fee")),
                                                      name=(summ.get("contest") or {}).get("name"),
                                                      starts=(summ.get("contest") or {}).get("starts"),
                                                      kind=summ.get("kind"))
                mine_all["ts"] = int(time.time())
                deep_cache.save(MINE_KEY, mine_all)
            wrote.append(cid)
            log(f"[vigil-pc] learning record: contest {cid} kit made"
                + (f", {len(mine)} of the owner's entries" if username else ""))
        except Exception as e:
            errlog.note("LEARN-kit", e, path=fn)
    return wrote


def _claims_for(cid):
    """{lineup key: (source, claims)} of a contest's frozen snapshots, the committed retro ones where none."""
    out = {}
    for source in ("board", "board_pick"):
        snap, _f = frozen(cid, source)
        if snap:
            for k, v in snap["lineups"].items():
                out.setdefault(k, (source, v["claims"], snap.get("capture")))
    if out:
        return out
    doc = _committed_json(f"graded_{int(cid)}.json") or {}
    for g in doc.get("graded") or []:
        for k, v in g["snapshot"]["lineups"].items():
            out.setdefault(k, (g["snapshot"]["source"], v["claims"], g["snapshot"].get("capture")))
    return out


def rebuild_mine_view():
    """The owner's REAL entries with each board's claim beside any lineup the board printed; totals of real fees
    and winnings, apart from anything hypothetical. Private: the deep store only."""
    import deep_cache
    mine, ts = deep_cache.load(MINE_KEY)
    if not mine:
        return None
    contests, fees, won, n, unknown = [], 0.0, 0.0, 0, 0
    for cid, c in sorted((mine.get("contests") or {}).items(), key=lambda kv: str(kv[1].get("starts") or "")):
        claims = _claims_for(cid)
        ents = []
        for e in c.get("entries") or []:
            hit = claims.get(e.get("key"))
            ents.append(dict(e, board=({"source": hit[0], "capture": hit[2],
                                        **{k: hit[1].get(k) for k in ("expected_copies", "cash_pct", "top1_pct",
                                                                      "win_pct", "ev", "proj")}} if hit else None)))
        contests.append(dict(c, contest_id=int(cid), entries=ents))
        fees += float(c.get("fees") or 0.0)
        if c.get("won") is None:
            unknown += 1
        else:
            won += float(c["won"])
        n += int(c.get("n") or 0)
    view = {"contests": list(reversed(contests)), "entries": n, "fees": round(fees, 2), "won": round(won, 2),
            "net": round(won - fees, 2), "contests_without_payouts": unknown, "mine_ts": ts, "ts": int(time.time())}
    deep_cache.save(MINE_VIEW_KEY, view)
    return view


def load_mine():
    """(view, ts) of the owner's REAL entries for the route, or (None, None). Reads only."""
    import deep_cache
    return deep_cache.load(MINE_VIEW_KEY)


def _has_live_grades():
    _ensure()
    with _db() as c:
        return c.execute("SELECT 1 FROM dfs_snapshot_grades LIMIT 1").fetchone() is not None


def tick(now=None):
    """The server's pass (dfs_hindsight.tick, the recorder's half-hourly hook): capture, grade what has a kit, and
    rebuild the record and the owner's view when anything moved."""
    import deep_cache
    moved = 0
    try:
        cap = capture(now=now)
        moved += cap.get("frozen", 0)
    except Exception as e:
        errlog.note("LEARN-capture-pass", e)
    try:
        moved += grade_due()
    except Exception as e:
        errlog.note("LEARN-grade-pass", e)
    # Until a lock-time snapshot is graded here, the route serves the committed record as it stands (load_record):
    # nothing to rebuild, and no deep-store write from a pass that found nothing (the suite runs this pass).
    rec_age = deep_cache.age(RECORD_KEY)
    newest = max([os.path.getmtime(os.path.join(COMMITTED_DIR, f)) for f in _committed_files("graded_")] or [0])
    if moved or (_has_live_grades() and (rec_age is None or time.time() - rec_age < newest)):
        try:
            rebuild_record()
        except Exception as e:
            errlog.note("LEARN-record", e)
    mine_age, view_age = deep_cache.age(MINE_KEY), deep_cache.age(MINE_VIEW_KEY)
    if mine_age is not None and (moved or view_age is None or mine_age < view_age):
        try:
            rebuild_mine_view()
        except Exception as e:
            errlog.note("LEARN-mine", e)
    return moved
