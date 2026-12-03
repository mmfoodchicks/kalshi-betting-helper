"""The UFC classic builders, frozen side by side before each card locks (2026-12-03).

An outside review replayed UFC 331 (research/data/ufc/20260919T210108Z): the builder's one-fighter-a-bout rule --
ours, not DraftKings' -- kept Van + Pantoja out of the max-projection lineup, which scored 262.97 real points off
ESPN's box against 467.07 for the DraftKings-legal one. One card is one card (the ownership-led lineup did better
WITH the rule), so the builder does not change. Instead, between CAPTURE_WINDOW_S before the card's first bell,
the background owner freezes every version on ONE set of inputs -- the same DraftKings salaries, the same
projections, the same simulated fights, the same field (simulate.ufc_compare):

  house_proj   the builder as it is (max projection, one fighter a bout)
  dk_proj      the same under DraftKings' rules only
  joint_cash   the six fighters chosen TOGETHER for the field's cash line (top 45%)
  joint_top1   the same for the field's top 1%

Each version is logged into the DFS look-back (objective "cmp:<version>"), graded off ESPN's box like any other
lineup (dfslog.actuals_ufc), and the whole capture is kept as the board `ufc_dfs_cmp_<draft group>` for the
standings export, when the owner sends it. Write once: the first capture in the window stands. Nothing here
builds a fight simulation (the board is the cached one) or enters a contest.
"""
import json
import time

import errlog

NAME = "ufc_dfs_cmp"
# from 45 to 10 minutes before the first bell: the recorder ticks every ten minutes, so two or three looks land
# inside it and a refused DraftKings read (relayed by the PC within five) is retried
CAPTURE_WINDOW_S = (45 * 60, 10 * 60)


def in_window(first_start, now=None):
    now = time.time() if now is None else now
    return bool(first_start) and first_start - CAPTURE_WINDOW_S[0] <= now <= first_start - CAPTURE_WINDOW_S[1]


def capture(now=None):
    """The frozen comparison for the card about to lock, or None (outside the window, no card, no slate). Already
    captured: the stored payload, unchanged."""
    import boardshare
    import clock
    import dfslog
    import dk
    import simulate
    import ufc_combo
    import ufc_sim
    now = time.time() if now is None else now
    board = ufc_combo._board()
    fs = ufc_sim.first_start(board) if board else None
    if not in_window(fs, now):
        return None
    got = dk.slate_for("ufc")
    if not got or not got.get("csv"):
        errlog.note("UFCCMP-slate", msg="no DraftKings MMA slate inside the capture window")
        return None
    dg = got.get("draft_group_id")
    name = f"{NAME}_{dg}"
    cur, _age = boardshare.get(name, None)
    if cur:
        return cur
    players = simulate.parse_dk_csv(got["csv"])
    ufc_status = simulate.apply_ufc(players)
    try:
        dfslog.adjust("ufc", players)            # the builder's own look-back correction, as dfs_build applies it
    except Exception as e:
        errlog.note("UFCCMP-adjust", e)
    simulate._estimate_ownership(players, 6, "ufc")
    res = simulate.ufc_compare(players)
    if not res:
        errlog.note("UFCCMP-compare", msg=f"no comparison for draft group {dg} (no simulated fights matched?)")
        return None
    payload = {"draft_group_id": dg, "event": board.get("event"), "first_start": fs, "captured_ts": int(now),
               "dk_starts": got.get("starts"), "ufc": ufc_status, **res}
    boardshare.put(name, payload)
    day = clock.today_et().isoformat()
    event_key, event_date, _wk = dfslog.event_of("ufc", {"date": day, "draft_group_id": dg})
    by = {p["name"]: p for p in players}
    for ver, v in res["versions"].items():
        rows = [{"name": n, "salary": by[n]["salary"], "proj": round(float(by[n]["proj"]), 2), "pos": "F",
                 "team": by[n].get("game")} for n in v["names"]]
        note = json.dumps({"fresh": v["fresh"], "same_bout_pairs": v["same_bout_pairs"],
                           "field_hash": res["field_hash"], "inputs_sig": res["inputs_sig"], "worlds": res["worlds"]})
        dfslog.log_lineups("ufc", event_key, event_date, None, dg, {}, f"cmp:{ver}", "classic",
                           [(rows, v["salary"], v["proj"])], note=note)
    return payload


def tick():
    """The recorder's ten-minute pass: capture once inside the window."""
    try:
        return capture()
    except Exception as e:
        errlog.note("UFCCMP-tick", e)
        return None
