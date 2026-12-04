"""Postgame: one DraftKings contest after it is over, the board we served beside the field that entered.

The owner approved it on 2026-11-30 ("Yep please") after the week-12 look-back was written out by hand
(research/reports/cl_field2_validation.md section 2, research/reports/sd_kickers.md): every board list scored on
the real points, placed in the real field and paid from DraftKings' own table. This makes that a function.

For a contest whose FINAL standings the owner exported (dk_standings: only the summary is ever kept -- player
names and counts, never an entrant), and the board the PC served for its draft group, `compute` returns:

  result       the winning score and lineup, the cash line, the field's median.
  best         the best lineup DraftKings allowed on the real points. Showdown: an EXACT search (captain at 1.5x
               salary and points, $50,000, both teams; `showdown_best`, held to a brute force by the guards).
               Classic: the lineup sheet's own optimizer with the real points as the projection, as dfs_hindsight
               does -- "the sheet's rules" (no tight end at FLEX, no defense facing your own players), so the
               best lineup our builder could have built, not necessarily DraftKings' true optimum.
  lists        each board list and the 20-entry portfolio scored on the real points; each score's rank in the
               real field read off the summary's rank knots (linear between knots, dfs_hindsight.finish) and its
               paper payout from DraftKings' payout table. PAPER: our entries are not added to the field and ties
               are not split, so a rank is "about", and a payout is what that rank paid.
  duplication  the field's most-copied lineup and its copies, the share of entries holding a lineup nobody else
               held, and -- where a real most-copied build is also a lineup the board printed -- the board's
               expected copies beside the real ones.
  ownership    real against the board's field share and best-lineup share, the ten largest misses each way
               (showdown: captain and flex apart).

Real points are DraftKings' own, from the export's player table (`points_from_export`: player names and
points only) or, without one, the summary's listed players. A player with no known points makes a lineup
"not scored": it is counted, never scored as 0.

Where it runs: the PC, once per contest, right after dk_standings.intake (`tick`, in the standings task), into
the deep store as dk_postgame_<cid>; or away from the PC by research/dk_postgame_build.py, committed under
research/data/dk_postgame/ (a committed file wins, as a committed summary does). The server only reads
(`load`): /api/dfs/fields?cid= carries it and the Real fields card folds it out. Nothing here changes a board.
"""
import itertools
import json
import os
import time

import errlog

VERSION = 1
KEY = "dk_postgame_{cid}"
COMMITTED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "dk_postgame")
CAP = 50000
CPT_MULT = 1.5
LISTS = ("top_win", "top_money", "top_top1", "top_top01", "top_ev")
LIST_TOP = 20             # lineups of each list scored (the week-12 look-back's count for a showdown)
MISSES = 10
PAPER_NOTE = ("paper: our entries are not added to the field and ties are not split (except across the ranks the "
              "summary itself shows at one exact score), so a rank is approximate and a payout is what that rank paid")


def _norm(s):
    return " ".join(str(s or "").split()).lower()


# ---- real points -------------------------------------------------------------------------------
def points_from_summary(summary):
    """{name key: DraftKings points} for the summary's listed players (its 40 most owned)."""
    return {_norm(o.get("name")): float(o["fpts"]) for o in (summary or {}).get("ownership") or []
            if o.get("fpts") is not None}


def points_from_export(text):
    """{name key: base DraftKings points} for EVERY player in a standings export's player table -- columns 8-11
    only (Player, Roster Position, %Drafted, FPTS). No entry row is kept and no entrant column is read. A
    showdown lists a man twice; the FLEX row's figure is his base score (dk_standings.parse's rule), the CPT
    row / 1.5 only for a man nobody played at FLEX."""
    import csv
    flex, cpt = {}, {}
    for r in csv.reader(text.splitlines()):
        if len(r) > 10 and r[7].strip() and r[7].strip() != "Player":
            try:
                v = float(r[10] or 0.0)
            except ValueError:
                continue
            (cpt if r[8].strip().upper() == "CPT" else flex)[_norm(r[7])] = v
    for nm, v in cpt.items():
        flex.setdefault(nm, round(v / CPT_MULT, 4))
    return flex


# ---- the best lineup DraftKings allowed --------------------------------------------------------------
def _units(pts):
    # scores in 1/200ths of a point (DraftKings' points sit on a 0.02 lattice): a flex counts 2 units of these
    # and a captain 3, so every comparison in the search is exact integer arithmetic
    return int(round(float(pts) * 200))


def showdown_best(pool, points, cap=CAP):
    """The best 1 CPT + 5 FLEX on the real points: {"points", "salary", "captain", "flex", "unknown"} or None.

    `pool`: [{name, team, salary, cpt_salary}] (dk.players rows, or a board's); `points` {name key: points}.
    DraftKings' rules and nothing else: the captain costs cpt_salary (1.5x) and scores 1.5x, the six cost at
    most `cap`, and both teams are in the lineup. A player with no known points cannot be in the answer and is
    counted in `unknown`.

    Exact. Every captain is tried; the flex candidates are cut first by dominance within a team: a man is
    dropped when six or more of his own teammates each score at least as much for no more salary (ties by pool
    order). Any lineup holding him can swap him for one of those six not already in it (at most five others
    are), losing no points, spending no more and keeping the same teams -- so some best lineup survives."""
    rows = []
    unknown = []
    for p in pool or []:
        k = _norm(p.get("name"))
        if not k or not p.get("salary"):
            continue
        if k not in points:
            unknown.append(p.get("name"))
            continue
        sal = int(p["salary"])
        rows.append({"name": p.get("name"), "team": (p.get("team") or "").upper(), "sal": sal,
                     "csal": int(p.get("cpt_salary") or round(sal * CPT_MULT)), "u": _units(points[k])})
    n = len(rows)
    order = sorted(range(n), key=lambda i: (-rows[i]["u"], rows[i]["sal"], i))
    rank = {i: r for r, i in enumerate(order)}
    keep = []
    for i in range(n):
        a = rows[i]
        dom = sum(1 for j in range(n) if j != i and rows[j]["team"] == a["team"] and rows[j]["u"] >= a["u"]
                  and rows[j]["sal"] <= a["sal"] and rank[j] < rank[i])
        if dom < 6:
            keep.append(i)
    keep.sort(key=lambda i: rank[i])
    best = None
    for c in range(n):
        budget = cap - rows[c]["csal"]
        if budget < 0:
            continue
        cu = 3 * rows[c]["u"]                # the captain's 1.5x and a flex's 1x, both doubled: whole numbers
        others = [i for i in keep if i != c and rows[i]["sal"] <= budget]
        for combo in itertools.combinations(others, 5):
            s = sum(rows[i]["sal"] for i in combo)
            if s > budget:
                continue
            teams = {rows[c]["team"]} | {rows[i]["team"] for i in combo}
            if len(teams - {""}) < 2:
                continue
            u = cu + 2 * sum(rows[i]["u"] for i in combo)
            if best is None or u > best[0]:
                best = (u, c, combo, s + rows[c]["csal"])
    if best is None:
        return None
    u, c, combo, sal = best
    return {"points": round(u / 400.0, 2), "salary": sal,
            "captain": {"name": rows[c]["name"], "team": rows[c]["team"], "points": round(rows[c]["u"] * 1.5 / 200.0, 2)},
            "flex": [{"name": rows[i]["name"], "team": rows[i]["team"], "points": round(rows[i]["u"] / 200.0, 2)}
                     for i in combo],
            "unknown": len(unknown), "rules": "DraftKings': captain at 1.5x salary and points, $50,000, both teams (exact search)"}


def classic_best(pool, points):
    """The best classic lineup on the real points by the lineup sheet's own optimizer (dfs_hindsight.best_lineup:
    the sheet's rules, not DraftKings' true optimum), or None. A pool player with no known points scores 0 there
    (a man who did not play scores 0 on DraftKings too) and is counted."""
    import dfs_hindsight
    import nfl_dfs
    players, unknown = [], 0
    for r in pool or []:
        pos = (r.get("pos") or r.get("position") or "").upper().split("/")[0]
        pos = "RB" if pos == "FB" else pos
        elig = nfl_dfs._elig(pos)
        if not elig or not r.get("salary"):
            continue
        v = points.get(_norm(r.get("name")))
        if v is None:
            unknown += 1
            v = 0.0
        players.append({"name": r.get("name"), "pos": pos, "team": r.get("team"),
                        "opp": nfl_dfs._opp_of(r.get("team"), r.get("game")) if r.get("game") else r.get("opp"),
                        "salary": int(float(r["salary"])), "proj": float(v), "ceiling": float(v), "floor": float(v),
                        "own": 0.0, "elig": elig})
    pts, lu, secs = dfs_hindsight.best_lineup(players)
    if not lu:
        return None
    return {"points": pts, "salary": sum(p["salary"] for p in lu),
            "players": [{"name": p["name"], "pos": p["pos"], "team": p["team"], "points": p["proj"]} for p in lu],
            "unknown": unknown, "optimizer_s": secs,
            "rules": "the sheet's rules: no tight end at FLEX, no defense facing your own players (the best lineup "
                     "our builder could have built, not necessarily DraftKings' true optimum)"}


# ---- a score in the real field -----------------------------------------------------------------------
def prize(rank, payouts):
    """What DraftKings paid finishing position `rank` (its payout table's [{from, to, prize}]); 0 past the last
    paid place, None without a table."""
    if not payouts:
        return None
    for row in payouts:
        if int(row["from"]) <= rank <= int(row["to"]):
            return float(row["prize"])
    return 0.0


def place(points, summary, payouts=None):
    """{"rank", "of", "top_pct", "cashed", "prize"} for a score: its rank by the summary's rank knots (linear
    between knots), whether it reached the cash line, and what that rank paid."""
    import dfs_hindsight
    f = dfs_hindsight.finish(points, summary)
    if not f:
        return None
    p = prize(f["rank"], payouts)
    # A score the summary's knots show at SEVERAL ranks was a tie at least that wide (DAL @ GB: 117.06 from 5th
    # to past 200th). Paying it the first of those ranks read fifteen thousand dollars for a lineup whose real
    # share was a few hundred: over the span the knots prove, the prizes are split as DraftKings splits them.
    same = [int(r) for r, v in (summary.get("rank_points") or []) if abs(float(v) - float(points)) < 1e-4]
    if len(same) >= 2 and p is not None:
        lo, hi = min(same), max(same)
        p = round(sum(prize(r, payouts) for r in range(lo, hi + 1)) / (hi - lo + 1), 2)
        f["tied"] = {"from": lo, "to_at_least": hi}
    if p is not None and f.get("cashed") is False:
        p = 0.0                              # the cash line is the export's own; a rank rounded onto the last paid place is not a cash
    elif p == 0.0 and f.get("cashed"):
        p = float(payouts[-1]["prize"])      # ...and a score at the cash line is paid the last place's prize
    f["prize"] = p
    return f


def lineup_points(row, points):
    """(real points, names) of one board row -- a showdown captain at 1.5x -- or (None, names) when any player's
    points are not known."""
    total, names = 0.0, []
    for p in row.get("lineup") or []:
        nm = p.get("name")
        names.append((p.get("slot") or p.get("pos") or "", nm))
        v = points.get(_norm(nm))
        if v is None:
            total = None
        elif total is not None:
            total += v * (CPT_MULT if p.get("slot") == "CPT" else 1.0)
    return (round(total, 2) if total is not None and names else None), names


def _portfolio(node):
    """A board's 20-entry portfolio rows, whichever shape the board kept them in (showdown: {"5", "10", "20"},
    each {"entries"}; classic: {"entries"}); the largest when there is no 20."""
    p = (node or {}).get("portfolio")
    if not isinstance(p, dict):
        return []
    if isinstance(p.get("entries"), list):
        return p["entries"]
    sized = {k: v for k, v in p.items() if isinstance(v, dict) and isinstance(v.get("entries"), list)}
    if "20" in sized:
        return sized["20"]["entries"]
    return sized[max(sized, key=lambda k: len(sized[k]["entries"]))]["entries"] if sized else []


def board_node(board, cid):
    """The part of a board that holds one contest's lists: the board itself (showdown), or results[cid]
    (classic); None when the board did not price that contest.

    A showdown board prices ONE contest (its `contest`), and its lists are chosen for that contest's payout table
    and size. The CIN @ WAS board (draft group 156793) priced the $444 Field General (1,251 entries, 275 paid);
    the first postgame read it as the $1.2M Monday Night Showdown's (70,588 entries) and said it had priced it."""
    if (board or {}).get("kind") == "classic":
        return (board.get("results") or {}).get(str(cid))
    bid = ((board or {}).get("contest") or {}).get("id")
    if board and bid is not None and str(bid) != str(cid):
        return None
    return board


def score_lists(board, cid, points, summary, payouts=None, fee=None):
    """Each board list (its first LIST_TOP rows) and the portfolio on the real points."""
    node = board_node(board, cid)
    if not node:
        return {}
    out = {}
    named = [(k, (node.get(k) or [])[:LIST_TOP]) for k in LISTS] + [("portfolio", _portfolio(node))]
    for name, rows in named:
        if not rows:
            continue
        scored, unscored, entries = [], 0, []
        for r in rows:
            pts, names = lineup_points(r, points)
            if pts is None:
                unscored += 1
                continue
            pl = place(pts, summary, payouts) or {}
            scored.append((pts, pl))
            entries.append({"points": pts, "rank": pl.get("rank"), "cashed": pl.get("cashed"), "prize": pl.get("prize"),
                            "tied": pl.get("tied"),
                            "proj": r.get("proj"),
                            "lineup": [nm + (" (CPT)" if s == "CPT" else "") for s, nm in names]})
        if not scored:
            out[name] = {"n": len(rows), "scored": 0, "not_scored": unscored}
            continue
        ps = sorted(p for p, _ in scored)
        bp, bpl = max(scored, key=lambda x: x[0])
        paid = [pl.get("prize") for _, pl in scored]
        out[name] = {"n": len(rows), "scored": len(scored), "not_scored": unscored,
                     "best": bp, "best_rank": bpl.get("rank"),
                     "median": round(0.5 * (ps[(len(ps) - 1) // 2] + ps[len(ps) // 2]), 2),
                     "cashed": sum(1 for _, pl in scored if pl.get("cashed")),
                     "fees": (round(fee * len(scored), 2) if fee else None),
                     "paid": (round(sum(paid), 2) if all(v is not None for v in paid) else None),
                     "entries": sorted(entries, key=lambda e: -e["points"])[:(20 if name == "portfolio" else 3)]}
    return out


# ---- duplication --------------------------------------------------------------------------------------------
def _build_key(names):
    """A lineup as the standings summary keys it: showdown (captain, sorted flex); classic the sorted nine."""
    cpt = [n[:-6] for n in names if n.endswith(" (CPT)")]
    rest = sorted(_norm(n) for n in names if not n.endswith(" (CPT)"))
    return (_norm(cpt[0]),) + tuple(rest) if cpt else tuple(rest)


def duplication(summary, board, cid, expected_rows=None):
    """The field's duplication, and the board's expected copies beside the real copies of every real most-copied
    build the board printed (a showdown board stamps expected_copies on its rows; a classic board never prints
    one, so there the count of real builds found among its lists is all that is said). `expected_rows`
    (research/sd_field.measures' rows for the served field) covers all 20 real builds when given."""
    du = (summary or {}).get("duplicates") or {}
    kind = summary.get("kind")
    n = int(summary.get("with_lineup") or summary.get("entries") or 0)
    out = {"distinct_lineups": du.get("distinct_lineups"), "entries": n, "max_copies": du.get("max_copies"),
           "unique_entries_pct": (round(100.0 - float(du["entries_in_duplicated_lineups_pct"]), 2)
                                  if du.get("entries_in_duplicated_lineups_pct") is not None else None),
           "pair_collision": du.get("distinct_pair_collision"),
           "board_pair_collision": ((board or {}).get("field_duplication") or {}).get("model_pair_collision")}
    mc = du.get("most_copied") or []
    if mc:
        top = mc[0]
        out["most_copied"] = {"lineup": ([top["lineup"][0] + " (CPT)"] + top["lineup"][1:]) if kind == "showdown"
                              else top["lineup"], "copies": top["copies"]}
    node = board_node(board, cid) or {}
    printed = {}
    rows = [(k, r) for k in LISTS for r in (node.get(k) or [])] + [("portfolio", r) for r in _portfolio(node)]
    chalk = node.get("chalk") or ((board or {}).get("field_model") or {}).get("chalk")
    if isinstance(chalk, dict):
        rows.append(("chalk", chalk))
    for lst, r in rows:
        names = [p.get("name", "") + (" (CPT)" if p.get("slot") == "CPT" else "") for p in r.get("lineup") or []]
        if names:
            printed.setdefault(_build_key(names), (lst, r.get("expected_copies")))
    found = []
    for b in mc:
        names = ([b["lineup"][0] + " (CPT)"] + b["lineup"][1:]) if kind == "showdown" else b["lineup"]
        hit = printed.get(_build_key(names))
        if hit:
            found.append({"lineup": names, "copies": b["copies"], "list": hit[0],
                          "expected_copies": hit[1] if kind == "showdown" else None})
    out["real_builds_listed"] = len(mc)
    out["on_board"] = found
    if expected_rows:
        import math
        rr = [{"lineup": [r["captain"] + " (CPT)"] + list(r["flex"]), "copies": r["copies"],
               "expected_copies": r["expected"], "field_rank": r["rank"]} for r in expected_rows]
        pos = [r["expected_copies"] / r["copies"] for r in rr if r["expected_copies"] > 0]
        out["served_field"] = {"rows": rr, "in_universe": sum(1 for r in rr if r["field_rank"] is not None),
                               "geomean_expected_over_real": (round(math.exp(sum(math.log(x) for x in pos) / len(pos)), 3)
                                                              if pos else None),
                               "what": "each real most-copied build's expected copies under the field the board "
                                       "served (entries x its field weight), rebuilt exactly from the board's players"}
    return out


# ---- ownership ---------------------------------------------------------------------------------------------
def _misses(rows, key):
    over = sorted((r for r in rows if r[key] is not None and r[key] - r["real"] > 0), key=lambda r: r["real"] - r[key])
    under = sorted((r for r in rows if r[key] is not None and r[key] - r["real"] < 0), key=lambda r: r[key] - r["real"])
    return over[:MISSES], under[:MISSES]


def _own_table(real, board_players, field_key, opt_key):
    """One ownership comparison: `real` {name key: (display name, real %)} over the summary's listed players.
    A listed player the board does not hold reads a board share of 0 (he was not in our field at all)."""
    bp = {_norm(p.get("name")): p for p in board_players or []}
    rows = []
    for k, (nm, pct) in real.items():
        p = bp.get(k)
        rows.append({"name": nm, "real": round(pct, 2), "on_board": p is not None,
                     "field": (float(p.get(field_key) or 0.0) if p else 0.0),
                     "opt": (float(p[opt_key]) if p and p.get(opt_key) is not None else (0.0 if not p else None))})
    n = max(1, len(rows))
    over, under = _misses(rows, "field")
    opt_rows = [r for r in rows if r["opt"] is not None]
    return {"players": len(rows),
            "field_mae": round(sum(abs(r["field"] - r["real"]) for r in rows) / n, 2),
            "opt_mae": (round(sum(abs(r["opt"] - r["real"]) for r in opt_rows) / len(opt_rows), 2) if opt_rows else None),
            "board_over": over, "board_under": under}


def ownership(summary, board):
    """Real ownership against the board's field share and best-lineup share over the summary's listed players:
    classic any slot; showdown captain and flex apart."""
    own = (summary or {}).get("ownership") or []
    P = (board or {}).get("players") or []
    if summary.get("kind") == "showdown":
        cpt = {_norm(o["name"]): (o["name"], float(o.get("cpt_pct") or 0.0)) for o in own}
        flex = {_norm(o["name"]): (o["name"], float(o["pct"]) - float(o.get("cpt_pct") or 0.0)) for o in own}
        return {"captain": _own_table(cpt, P, "field_cpt_pct", "opt_cpt_pct"),
                "flex": _own_table(flex, P, "field_flex_pct", "opt_flex_pct")}
    return {"any": _own_table({_norm(o["name"]): (o["name"], float(o["pct"])) for o in own}, P, "field_pct", "opt_pct")}


# ---- one contest ----------------------------------------------------------------------------------------------
def compute(summary, board, detail=None, pool=None, points=None, points_source=None, expected_rows=None):
    """The whole postgame for one contest. `detail` is dk.contest_detail(cid) (the payout table and fee),
    `pool` dk.players(draft group) (every player DraftKings offered; the board's own players when absent),
    `points` the real DraftKings points by name key (the summary's listed players when absent)."""
    import clock
    import datetime
    import nfl_dfs
    cid = summary.get("contest_id")
    kind = summary.get("kind")
    con = dict(summary.get("contest") or {})
    detail = detail or {}
    payouts = detail.get("payouts") or None
    fee = detail.get("entry_fee") or con.get("entry_fee")
    if points is None:
        points, points_source = points_from_summary(summary), "the summary's listed players (its 40 most owned)"
    pool_src = "DraftKings' player pool for the draft group"
    if not pool and (board or {}).get("players"):
        pool = [dict(p, position=p.get("pos")) for p in board["players"]]
        pool_src = "the board's own players (DraftKings' pool was not at hand)"
    elif not pool:
        pool = [dict(o, position=o.get("pos")) for o in summary.get("ownership") or [] if o.get("salary")]
        pool_src = "the summary's listed players (no pool and no board at hand)"
    pts = summary.get("points") or {}
    starts = nfl_dfs.iso_ts(con.get("starts") or detail.get("starts"))
    top = (summary.get("top_lineups") or [None])[0]
    out = {"version": VERSION, "contest_id": cid, "kind": kind, "name": con.get("name") or detail.get("name"),
           "starts_utc": con.get("starts") or detail.get("starts"),
           "starts_mt": (datetime.datetime.fromtimestamp(starts, clock.MT).strftime("%a %b %-d, %-I:%M %p MT")
                         if starts else None),
           "entries": summary.get("entries"), "entry_fee": fee, "computed_ts": int(time.time()),
           "points_source": points_source, "pool_source": pool_src, "paper_note": PAPER_NOTE,
           "result": {"first": pts.get("first"), "cash_line": pts.get("cash_line"), "median": pts.get("median"),
                      "top_1pct": pts.get("top_1pct"), "places_paid": con.get("places_paid") or detail.get("places_paid"),
                      "first_prize": con.get("first_prize") or detail.get("first_prize"),
                      "winner": ({"points": top["points"],
                                  "lineup": [nm + (" (CPT)" if s == "CPT" else "") for s, nm in top["lineup"]]}
                                 if top and top.get("lineup") else None)}}
    try:
        best = showdown_best(pool, points) if kind == "showdown" else classic_best(pool, points)
    except Exception as e:
        errlog.note("POSTGAME-best", e, path=str(cid))
        best = None
    if best:
        best["finish"] = place(best["points"], summary, payouts)
    out["best"] = best
    if board:
        out["board"] = {"draft_group_id": board.get("draft_group_id"), "built_ts": board.get("built_ts"),
                        "mins_before_lock": (board.get("mins_before_lock") if board.get("mins_before_lock") is not None
                                             else (int((starts - int(board["built_ts"])) // 60)
                                                   if starts and board.get("built_ts") else None)),
                        "priced_this_contest": board_node(board, cid) is not None,
                        "requested_by": (board.get("requested_by") or {}).get("by")}
        out["lists"] = score_lists(board, cid, points, summary, payouts, fee)
        out["ownership"] = ownership(summary, board)
    else:
        out["board"] = None
        out["why_no_board"] = "no board was served for this draft group"
    out["duplication"] = duplication(summary, board, cid, expected_rows=expected_rows)
    return out


# ---- stored beside the summary -----------------------------------------------------------------------------
def load(cid):
    """(postgame, ts) for one contest: the committed file when there is one, else the deep store's; (None, 0)
    when neither. Reads only -- this is all a web worker ever does with a postgame."""
    path = os.path.join(COMMITTED_DIR, f"postgame_{int(cid)}.json")
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f), int(os.path.getmtime(path))
        except (OSError, ValueError) as e:
            errlog.note("POSTGAME-committed", e, path=path)
    import deep_cache
    pg, ts = deep_cache.load(KEY.format(cid=int(cid)))
    return pg, ts


def tick(drop_dir=None, board_fn=None, detail_fn=None, players_fn=None, log=print):
    """The PC's pass, after dk_standings.intake: every export in the drop folder whose contest has a summary and
    no postgame yet gets one, once, into the deep store (the deep sync ships it). The export is read for its
    player table only. A contest whose board is no longer on disk still gets its result, best lineup and
    duplication. Returns the contest ids written; one bad file is ledgered and the rest still land."""
    import deep_cache
    import dk_standings
    drop_dir = drop_dir or dk_standings.DROP_DIR
    names = dk_standings.export_names(drop_dir)      # the top of the folder and one folder down
    if detail_fn is None or players_fn is None:
        import dk
        detail_fn = detail_fn or dk.contest_detail
        players_fn = players_fn or dk.players
    if board_fn is None:
        import boardshare

        def board_fn(kind, dg):
            return boardshare.get(f"{'sd' if kind == 'showdown' else 'cl'}_tourney_nfl_{int(dg)}", None)[0]
    wrote = []
    for fn in names:
        cid = dk_standings.contest_id(fn)
        if not cid or not fn.lower().endswith((".csv", ".zip")) or cid in wrote:
            continue
        try:
            if load(cid)[0]:
                continue
            summ, _ts = dk_standings.summary(cid)
            if not summ:
                continue
            text, _sha = dk_standings.read_text(os.path.join(drop_dir, fn))
            points = points_from_export(text)
            del text
            dg = (summ.get("contest") or {}).get("draft_group_id")
            board = board_fn(summ.get("kind"), dg) if dg else None
            pg = compute(summ, board, detail=detail_fn(cid) or {}, pool=(players_fn(dg) if dg else None),
                         points=points, points_source="the export's player table (every player DraftKings listed)")
            deep_cache.save(KEY.format(cid=cid), pg)
            wrote.append(cid)
            log(f"[vigil-pc] postgame: contest {cid} ({summ.get('kind')}) computed")
        except Exception as e:
            errlog.note("POSTGAME-tick", e, path=fn)
    return wrote
