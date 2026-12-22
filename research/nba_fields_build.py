"""Summarize a DraftKings NBA standings export AWAY from the PC (the owner sends one to a session), commit only the
summary (research/reports/nba_fields.md).

The export names every entrant, so it is read here and never written anywhere: the summary is made by the PC's
own path (dk_standings_nba.build_summary: the same parse, pool and contest calls, the same handle refusal) and
written to research/data/dk_fields_nba/dk_field_nba_<cid>.json with its row in index.json. With --build (the NBA
builder's lineups for that draft group, nba_dfs.build's JSON) the postgame is written too, to
research/data/dk_postgame_nba/postgame_nba_<cid>.json.

    python3 research/nba_fields_build.py EXPORT [--cid N] [--fetch | --detail D.json --pool P.json]
                                         [--build B.json] [--projected-own O.json] [--dry-run]

EXPORT is DraftKings' contest-standings-<cid>.zip or the .csv inside it; keep it OUTSIDE the repository (the
secret scan refuses one by name, header, gzipped or zipped). --fetch reads the contest's detail and the draft
group's pool from DraftKings live (dk.contest_detail, dk.players); --detail / --pool read saved copies of those
two answers instead. Without either, the summary has no cash line, payouts, salaries or shape and says so.
A field under dk_standings_nba.COMMIT_MIN_ENTRIES (1,000) is refused (exit 2, nothing written): a small contest's
summary would tie its lineups to the owner by elimination. An export taken while entries still have time remaining is
refused too: 198863468 was committed on 2026-12-17 from a copy written during MIL @ HOU's fourth quarter and stood as
the field's last word until the owner sent the final one (2026-12-22: eight players' points had moved, the cash line
248.0 -> 248.25). --dry-run still prints either's headline figures.
"""
import argparse
import json
import os
import sys

_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")


def _load(path):
    if not path:
        return None
    with open(path) as f:
        return json.load(f)


def _inside_repo(path):
    root = os.path.realpath(_ROOT)
    p = os.path.realpath(path)
    return p == root or p.startswith(root + os.sep)


def main(argv=None):
    import dk_standings as S
    import dk_standings_nba as SN
    import dk_postgame as PG
    import dk_postgame_nba as PGN
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("export")
    ap.add_argument("--cid", type=int, default=None)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--detail")
    ap.add_argument("--pool")
    ap.add_argument("--build")
    ap.add_argument("--projected-own")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-dir", default=SN.COMMITTED_DIR)
    ap.add_argument("--postgame-dir", default=PGN.COMMITTED_DIR)
    a = ap.parse_args(argv)
    cid = a.cid or S.contest_id(a.export)
    if not cid:
        ap.error("no contest id: name the export contest-standings-<cid>.(zip|csv) or pass --cid")
    if _inside_repo(a.export):
        print(f"note: {a.export} is inside the repository -- move it out; it must never be staged", file=sys.stderr)
    text, sha = S.read_text(a.export)
    if a.fetch:
        import dk
        detail_fn, players_fn = dk.contest_detail, dk.players
    else:
        d, p = _load(a.detail), _load(a.pool)
        detail_fn = (lambda _cid: d) if d else None
        players_fn = (lambda _dg: p) if p else None
    handles = set()
    summ, detail = SN.build_summary(text, sha, cid, detail_fn, players_fn, handles_out=handles)
    ok, why = SN.committable(summ)
    if not ok and not a.dry_run:
        del text
        handles.clear()
        print(f"refused: {why}", file=sys.stderr)
        return 2
    if not summ["final"] and not a.dry_run:
        del text
        handles.clear()
        print("refused: entries still have time remaining -- a committed summary is made from the FINAL export; "
              "download it again once the contest is over", file=sys.stderr)
        return 2
    summ["source"] = ("the owner's export, summarized off the PC by research/nba_fields_build.py; the export itself "
                      "stays out of git")
    points = PG.points_from_export(text)
    del text
    pg = None
    if a.build:
        pool_rows = players_fn(detail.get("draft_group_id")) if (players_fn and detail.get("draft_group_id")) else None
        pg = PGN.compute(summ, _load(a.build), detail=detail, pool=pool_rows, points=points,
                         points_source="the export's player table (every player DraftKings listed)",
                         projected_own=_load(a.projected_own))
        SN.check_no_handles(pg, handles, {r["name"] for r in summ.get("ownership") or ()})
    print(json.dumps({"contest_id": cid, "kind": summ["kind"], "entries": summ["entries"], "final": summ["final"],
                      "first": summ["points"]["first"], "cash_line": summ["points"].get("cash_line"),
                      "unique_entries_pct": summ["duplicates"].get("unique_entries_pct"),
                      "postgame": bool(pg)}, indent=1))
    handles.clear()
    if a.dry_run:
        return 0
    os.makedirs(a.out_dir, exist_ok=True)
    with open(os.path.join(a.out_dir, f"dk_field_nba_{cid}.json"), "w") as f:
        json.dump(summ, f, indent=1, sort_keys=True)
    ipath = os.path.join(a.out_dir, "index.json")
    index = _load(ipath) if os.path.exists(ipath) else {}
    index[str(cid)] = dict(SN.index_row(summ, detail), source=summ["source"])
    with open(ipath, "w") as f:
        json.dump(index, f, indent=1, sort_keys=True)
    if pg:
        os.makedirs(a.postgame_dir, exist_ok=True)
        with open(os.path.join(a.postgame_dir, f"postgame_nba_{cid}.json"), "w") as f:
            json.dump(pg, f, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
