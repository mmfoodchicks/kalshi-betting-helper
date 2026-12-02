"""Postgame files made AWAY from the PC and committed (2026-12-02): research/data/dk_postgame/postgame_<cid>.json.

The PC makes a postgame itself after each standings intake (dk_postgame.tick). This is the same computation for
the contests whose summaries were committed from away (research/data/dk_fields/), each against the board the PC
served (errors/tourney-<dg>.json on the data branch, fetched into a folder first):

    git fetch origin sim-history
    git show origin/sim-history:errors/tourney-<dg>.json > <boards dir>/tourney-<dg>.json     (each draft group)
    python3 -I research/dk_postgame_build.py <boards dir> [--exports <dir of export folders>] [--only CID ...]

Real points, in order of preference: the owner's export when it is at hand (its PLAYER TABLE only --
dk_postgame.points_from_export reads four columns and no entrant; the export is opened read-only where it lies
and never copied, and this script is run with -I from outside that folder); else, for a classic slate, Sleeper's
box scores scored by DraftKings' rules (dfslog, the look-back's own source: it can differ from DraftKings' figure
by a two-point conversion or a return); else the summary's listed players. The source is stamped on every file.

Showdowns also get each real most-copied build's expected copies under the served field, rebuilt exactly from
the board's players (research/sd_field.measures) -- numpy, so here and not in dk_postgame.

Only player names, counts and scores are written. Nothing here changes a board.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")
FIELDS = os.path.join(ROOT, "research", "data", "dk_fields")
_HANDLE_COLS = ("EntryName", "EntryId")


def find_export(exports_dir, cid):
    """The first contest-standings-<cid>.csv under the exports folder, or None."""
    if not exports_dir:
        return None
    for d, _dirs, files in sorted(os.walk(exports_dir)):
        for fn in sorted(files):
            if fn == f"contest-standings-{cid}.csv":
                return os.path.join(d, fn)
    return None


def sleeper_points(pool, season, week):
    """{name key: points} for a classic pool from Sleeper's weekly box scores (dfslog.actuals_nfl / _lookup)."""
    import dfslog
    import dk_postgame as PG
    actuals = dfslog.actuals_nfl(f"nfl:{season}:w{week}") or {}
    out = {}
    for r in pool or []:
        pos = (r.get("position") or r.get("pos") or "").upper().split("/")[0]
        v = dfslog._lookup("nfl", actuals, {"name": r.get("name"), "pos": pos, "team": r.get("team")})
        if v is not None:
            out[PG._norm(r.get("name"))] = float(v)
    return out


def build_one(cid, boards_dir, exports_dir=None, log=print):
    import dk
    import dk_postgame as PG
    import dk_standings
    index = json.load(open(os.path.join(FIELDS, "index.json")))
    row = index[str(cid)]
    summ = json.load(open(os.path.join(FIELDS, f"dk_field_{cid}.json")))
    dg = int(row["draft_group_id"])
    bp = os.path.join(boards_dir, f"tourney-{dg}.json")
    board = json.load(open(bp)) if os.path.exists(bp) else None
    try:
        detail = dk.contest_detail(int(cid)) or {}
    except Exception as e:
        log(f"[postgame] {cid}: no contest detail ({type(e).__name__})")
        detail = {}
    try:
        pool = dk.players(dg) or None
    except Exception as e:
        log(f"[postgame] {cid}: no pool ({type(e).__name__})")
        pool = None
    points = src = None
    ex = find_export(exports_dir, cid)
    if ex:
        text, _sha = dk_standings.read_text(ex)
        points, src = PG.points_from_export(text), "the export's player table (every player DraftKings listed)"
        # the export at hand must be the one the summary was made from. Its sha256 is the .zip's and this is
        # the .csv inside, so the check is by content: the entry count and every listed player's points
        rows = len(text.splitlines()) - 1
        off = [o["name"] for o in summ["ownership"] if o.get("fpts") is not None
               and abs(points.get(PG._norm(o["name"]), -999.0) - float(o["fpts"])) > 1e-6]
        if rows != int(summ["entries"]) or off:
            raise SystemExit(f"{cid}: the export at hand is not the one the committed summary was made from "
                             f"({rows} rows against {summ['entries']} entries; {len(off)} players' points differ)")
        del text
    elif summ.get("kind") == "classic" and board and (board.get("slate") or {}).get("week"):
        y, m = int(row["starts"][:4]), int(row["starts"][5:7])
        points = sleeper_points(pool or [dict(p, position=p.get("pos")) for p in board.get("players") or []],
                                y if m >= 3 else y - 1, int(board["slate"]["week"]))
        src = "Sleeper's box scores scored by DraftKings' rules (no export at hand; a figure can differ from DraftKings')"
        if not points:
            points = src = None
    expected = None
    if summ.get("kind") == "showdown" and board:
        try:
            import research.sd_field as SF
            mp = os.path.join(SF.MECH, f"{cid}.json")
            real = SF.real_side(summ, json.load(open(mp)) if os.path.exists(mp) else None)
            P, idx = SF.universe(board)
            f0, _b = SF.served(P, idx)
            expected = (SF.measures(P, idx, f0, real).get("builds") or {}).get("rows")
        except Exception as e:
            log(f"[postgame] {cid}: served-field copies not computed ({type(e).__name__}: {e})")
    pg = PG.compute(summ, board, detail=detail, pool=pool, points=points, points_source=src, expected_rows=expected)
    pg["computed_ts"] = int(os.path.getmtime(os.path.join(FIELDS, f"dk_field_{cid}.json")))    # stable across rebuilds
    blob = json.dumps(pg, indent=1, sort_keys=True)
    if any(c in blob for c in _HANDLE_COLS) or re.search(r'"user', blob):
        raise SystemExit(f"{cid}: an entrant column reached the postgame")
    os.makedirs(PG.COMMITTED_DIR, exist_ok=True)
    with open(os.path.join(PG.COMMITTED_DIR, f"postgame_{cid}.json"), "w") as fh:
        fh.write(blob + "\n")
    b = pg.get("best") or {}
    log(f"[postgame] {cid} {summ.get('kind')}: first {pg['result']['first']}, best {b.get('points')}, "
        f"lists {sorted((pg.get('lists') or {}).keys())}, points from {src or 'the summary'}")
    return pg


def main(argv):
    boards_dir = argv[0]
    exports = argv[argv.index("--exports") + 1] if "--exports" in argv else None
    only = argv[argv.index("--only") + 1:] if "--only" in argv else None
    index = json.load(open(os.path.join(FIELDS, "index.json")))
    for cid in sorted(index):
        if only and cid not in only:
            continue
        build_one(cid, boards_dir, exports)


if __name__ == "__main__":
    main(sys.argv[1:])
