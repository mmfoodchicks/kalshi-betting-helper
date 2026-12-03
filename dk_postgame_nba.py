"""NBA postgame: one DraftKings NBA contest after it is over -- our recommended lineups beside the field that
entered (the owner's sections 1 and 13; football's is dk_postgame, approved 2026-11-30).

For a contest whose FINAL standings were summarized (dk_standings_nba: player names and counts, never an
entrant) and the lineups the NBA DFS builder recommended for its draft group (nba_dfs.build's return shape --
{"lineups": [{"lineup": [{slot, name, salary, mean, ...}], "sum_mean", ...}]} -- or plain [[(slot, name)]]),
`compute` returns:

  result       the winning score and lineup, the cash line, the median, the entries.
  best         SHOWDOWN: the best 1 CPT + 5 UTIL DraftKings allowed on the real points (dk_postgame.showdown_best:
               exact, the captain at 1.5x salary and points, $50,000, both teams -- NBA's Captain Mode rules are
               football's). CLASSIC: not computed -- it needs an exact NBA classic solver over the eight
               multi-position slots (nba_dfs.solve, in review); said so, never approximated.
  lineups      every recommended lineup on the real points (dk_postgame.lineup_points: the captain at 1.5x), its
               rank in the real field read off the summary's knots and its paper payout from DraftKings' own table
               (dk.contest_detail's payouts, dk_postgame.place: ties the knots prove are split as DraftKings
               splits them), the projection beside the real score; the totals paid against the fees.
  duplication  whether any recommended build is one of the field's 20 most-copied (copies below that are not in
               the summary and are said to be unknown), and the field's unique-entry share.
  ownership    real ownership (the summary's) against a projected ownership WHEN one is given; there is no NBA
               ownership model yet, so it says "not modelled yet" and shows the real figures alone.

PAPER: our entries are not in the field (dk_postgame.PAPER_NOTE). Real points are DraftKings' own, from the
export's player table (dk_postgame.points_from_export: player names and points only, the UTIL row's base score in
a showdown) or the summary's ownership table. A player with no known points makes a lineup "not scored".

Where it runs: the PC after dk_standings_nba.intake (`tick`, pc_worker._task_standings) into the deep store as
dk_postgame_nba_<cid>, or away from the PC by research/nba_fields_build.py --build, committed under
research/data/dk_postgame_nba/. The NBA board does not store its builds yet (nba_dfs is in review), so the PC's
tick scores lineups only when a lineups_fn finds them; the result, the best showdown lineup, duplication and the
real ownership are computed either way. Nothing here changes a board.
"""
import json
import os

import dk_postgame as PG
import errlog

VERSION = 1
KEY = "dk_postgame_nba_{cid}"
COMMITTED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "dk_postgame_nba")
NOT_MODELLED = "not modelled yet: Vigil has no NBA ownership model, so only the real ownership is shown"
MISSES = 10


def _rows_of(build):
    """The recommended lineups as [{"lineup": [{slot, name}], "proj": ...}], whichever shape they came in."""
    if not build:
        return []
    rows = build.get("lineups") if isinstance(build, dict) else build
    out = []
    for r in rows or []:
        if isinstance(r, dict) and isinstance(r.get("lineup"), list):
            lu = [{"slot": x.get("slot"), "name": x.get("name")} for x in r["lineup"] if isinstance(x, dict)]
            out.append({"lineup": lu, "proj": r.get("sum_mean"), "objective": r.get("objective")})
        elif isinstance(r, (list, tuple)):
            out.append({"lineup": [{"slot": s, "name": n} for s, n in r], "proj": None, "objective": None})
    return out


def _key(lineup):
    """A lineup as the summary keys a build: showdown the captain then the rest sorted, classic the sorted set."""
    cpt = [PG._norm(x["name"]) for x in lineup if x.get("slot") == "CPT"]
    rest = sorted(PG._norm(x["name"]) for x in lineup if x.get("slot") != "CPT")
    return tuple(cpt + rest)


def _summary_key(names, showdown):
    if showdown:
        return tuple([PG._norm(names[0])] + sorted(PG._norm(n) for n in names[1:]))
    return tuple(sorted(PG._norm(n) for n in names))


def score_lineups(rows, points, summary, payouts=None, fee=None):
    """Each recommended lineup on the real points, placed in the field and paid on paper; the totals."""
    entries, unscored = [], 0
    for r in rows:
        pts, names = PG.lineup_points(r, points)
        if pts is None:
            unscored += 1
            continue
        pl = PG.place(pts, summary, payouts) or {}
        entries.append({"points": pts, "proj": r.get("proj"), "rank": pl.get("rank"), "top_pct": pl.get("top_pct"),
                        "cashed": pl.get("cashed"), "prize": pl.get("prize"), "tied": pl.get("tied"),
                        "lineup": [nm + (" (CPT)" if s == "CPT" else "") for s, nm in names]})
    out = {"n": len(rows), "scored": len(entries), "not_scored": unscored}
    if not entries:
        return out
    ps = sorted(e["points"] for e in entries)
    paid = [e["prize"] for e in entries]
    out.update(best=ps[-1], best_rank=min((e["rank"] for e in entries if e["rank"] is not None), default=None),
               median=round(0.5 * (ps[(len(ps) - 1) // 2] + ps[len(ps) // 2]), 2),
               cashed=sum(1 for e in entries if e["cashed"]),
               fees=(round(fee * len(entries), 2) if fee else None),
               paid=(round(sum(paid), 2) if all(v is not None for v in paid) else None),
               entries=entries)
    if out["fees"] and out["paid"] is not None:
        out["roi_pct"] = round(100.0 * (out["paid"] - out["fees"]) / out["fees"], 1)
    with_proj = [e for e in entries if e["proj"] is not None]
    if with_proj:
        out["proj_minus_real_mean"] = round(sum(e["proj"] - e["points"] for e in with_proj) / len(with_proj), 2)
    return out


def duplication(summary, rows):
    """Our builds against the field's most-copied (the summary's 20, names only)."""
    showdown = summary.get("kind") == "showdown"
    d = summary.get("duplicates") or {}
    copied = {_summary_key(m["lineup"], showdown): m["copies"] for m in d.get("most_copied") or []}
    floor = min(copied.values()) if copied else None
    ours = []
    for r in rows:
        k = _key(r["lineup"])
        c = copied.get(k)
        ours.append({"lineup": [x["name"] + (" (CPT)" if x.get("slot") == "CPT" else "") for x in r["lineup"]],
                     "real_copies": c,
                     "note": None if c is not None else (
                         f"not among the field's {len(copied)} most-copied builds (fewer than {floor} copies; the "
                         "summary keeps no count below that)" if copied else "the summary lists no duplicated build")})
    return {"field_unique_entries_pct": d.get("unique_entries_pct"), "field_max_copies": d.get("max_copies"),
            "field_pair_collision": d.get("distinct_pair_collision"), "ours": ours}


def ownership_vs(summary, projected=None):
    """Real ownership (the summary's) against a projected one ({name: pct}) when given; else the real figures and
    NOT_MODELLED."""
    real = summary.get("ownership") or []
    showdown = summary.get("kind") == "showdown"
    if not projected:
        return {"projected": NOT_MODELLED,
                "real_top": [{k: r.get(k) for k in ("name", "pct", "cpt_pct", "util_pct", "fpts") if k in r}
                             for r in real[:20]], "showdown": showdown}
    proj = {PG._norm(k): float(v) for k, v in projected.items() if v is not None}
    rows = []
    for r in real:
        p = proj.get(PG._norm(r["name"]))
        if p is not None and r.get("pct") is not None:
            rows.append({"name": r["name"], "real": r["pct"], "projected": round(p, 2), "miss": round(r["pct"] - p, 2)})
    rows.sort(key=lambda x: x["miss"])
    mae = round(sum(abs(x["miss"]) for x in rows) / len(rows), 2) if rows else None
    return {"projected": "given", "n": len(rows), "mae_pct_points": mae, "over_owned_by_field": rows[-MISSES:][::-1],
            "under_owned_by_field": rows[:MISSES], "showdown": showdown}


def compute(summary, build=None, detail=None, pool=None, points=None, points_source=None, projected_own=None):
    """The postgame of one NBA contest (the module's docstring)."""
    if not summary:
        raise ValueError("no summary")
    detail = detail or {}
    showdown = summary.get("kind") == "showdown"
    if points is None:
        points = {PG._norm(o["name"]): float(o["fpts"]) for o in summary.get("ownership") or []
                  if o.get("fpts") is not None}
        points_source = points_source or "the summary's ownership table"
    pts = summary.get("points") or {}
    top = (summary.get("top_lineups") or [None])[0] or {}
    out = {"version": VERSION, "sport": "nba", "contest_id": summary.get("contest_id"), "kind": summary.get("kind"),
           "points_source": points_source, "paper_note": PG.PAPER_NOTE,
           "result": {"first": pts.get("first"), "winner": top.get("lineup"), "cash_line": pts.get("cash_line"),
                      "median": pts.get("median"), "entries": summary.get("entries")}}
    if showdown and pool:
        best = PG.showdown_best([{"name": p.get("name"), "team": p.get("team"), "salary": p.get("salary"),
                                  "cpt_salary": p.get("cpt_salary")} for p in pool], points)
        out["best"] = best or {"why": "no legal lineup on the known points"}
    elif showdown:
        out["best"] = {"why": "no player pool for the draft group"}
    else:
        out["best"] = {"why": "not computed: the best NBA classic lineup needs an exact solver over the eight "
                              "multi-position slots (nba_dfs.solve, in review); never approximated here"}
    rows = _rows_of(build)
    payouts = detail.get("payouts") or None
    if rows:
        out["lineups"] = score_lineups(rows, points, summary, payouts, detail.get("entry_fee"))
        out["duplication"] = duplication(summary, rows)
    else:
        out["lineups"] = {"why": "no recommended lineups were stored for this draft group (the NBA board does not "
                                 "keep its builds yet)"}
        out["duplication"] = duplication(summary, [])
    if not payouts:
        out["payout_note"] = "no payout table: ranks are shown, prizes are not"
    out["ownership"] = ownership_vs(summary, projected_own)
    return out


def load(cid):
    """(postgame, ts): the committed file when there is one, else the deep store's; (None, None) when neither."""
    path = os.path.join(COMMITTED_DIR, f"postgame_nba_{int(cid)}.json")
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f), int(os.path.getmtime(path))
        except (OSError, ValueError) as e:
            errlog.note("POSTGAMENBA-committed", e, path=path)
    import deep_cache
    return deep_cache.load(KEY.format(cid=int(cid)))


def tick(drop_dir=None, lineups_fn=None, detail_fn=None, players_fn=None, log=print):
    """The PC's pass after dk_standings_nba.intake: every NBA export whose contest has a summary and no postgame
    gets one, once (the export read for its player table only). `lineups_fn(draft_group_id, kind)` returns the
    recommended lineups when the NBA board stored them; none does yet. One bad file is ledgered; the rest land."""
    import deep_cache
    import dk_standings
    import dk_standings_nba as SN
    drop_dir = drop_dir or SN.DROP_DIR
    try:
        names = sorted(os.listdir(drop_dir))
    except OSError:
        return []
    if detail_fn is None or players_fn is None:
        import dk
        detail_fn = detail_fn or dk.contest_detail
        players_fn = players_fn or dk.players
    wrote = []
    for fn in names:
        cid = dk_standings.contest_id(fn)
        if not cid or not fn.lower().endswith((".csv", ".zip")) or cid in wrote:
            continue
        try:
            if load(cid)[0]:
                continue
            summ, _ts = SN.summary(cid)
            if not summ:
                continue
            text, _sha = dk_standings.read_text(os.path.join(drop_dir, fn))
            points = PG.points_from_export(text)
            del text
            dg = (summ.get("contest") or {}).get("draft_group_id")
            build = lineups_fn(dg, summ.get("kind")) if (lineups_fn and dg) else None
            pg = compute(summ, build, detail=detail_fn(cid) or {}, pool=(players_fn(dg) if dg else None),
                         points=points, points_source="the export's player table (every player DraftKings listed)")
            deep_cache.save(KEY.format(cid=cid), pg)
            wrote.append(cid)
            log(f"[vigil-pc] NBA postgame: contest {cid} ({summ.get('kind')}) computed")
        except Exception as e:
            errlog.note("POSTGAMENBA-tick", e, path=fn)
    return wrote
