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

and, since 2026-12-04 (an outside review: the comparison held only Cash of the owner's four dropdown choices), the
builder's four buttons as each builds one lineup -- btn_cash, btn_ceiling, btn_leverage (its jittered restarts on a
saved seed, `button_leverage_seed`), btn_confident -- read on the same evaluation fights against the same field.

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
# DraftKings' slate may lock before ESPN's first bell (a prelim slate, a schedule ESPN has late): from this long
# before ESPN's bell the slate is read, and the window runs off the EARLIER of the two (Fable's review: with the
# window on ESPN's bell alone, a lock 35+ minutes earlier was refused on every look and the card had no capture)
LOOKAHEAD_S = 150 * 60


def in_window(first_start, now=None):
    now = time.time() if now is None else now
    return bool(first_start) and first_start - CAPTURE_WINDOW_S[0] <= now <= first_start - CAPTURE_WINDOW_S[1]


def _log(payload):
    """Every frozen version into the look-back (INSERT OR IGNORE: a second call adds nothing). Called on each look,
    the stored payload included, so a capture whose logging failed is logged on the next one (Fable's review)."""
    import dfslog
    for ver, lg in (payload.get("log") or {}).items():
        dfslog.log_lineups("ufc", payload["event_key"], payload["event_date"], None, payload["draft_group_id"], {},
                           f"cmp:{ver}", "classic", [(lg["rows"], lg["salary"], lg["proj"])], note=lg["note"])


def capture(now=None):
    """The frozen comparison for the card about to lock, or None (outside the window, no card, no slate, or
    DraftKings' own slate already started). Already captured: the stored payload, unchanged."""
    import boardshare
    import clock
    import dfslog
    import dk
    import nfl_dfs
    import simulate
    import ufc_combo
    import ufc_sim
    now = time.time() if now is None else now
    board = ufc_combo._board()
    fs = ufc_sim.first_start(board) if board else None
    if not fs or not (fs - LOOKAHEAD_S <= now <= fs - CAPTURE_WINDOW_S[1]):
        return None
    got = dk.slate_for("ufc")
    if not got or not got.get("csv"):
        if in_window(fs, now):
            errlog.note("UFCCMP-slate", msg="no DraftKings MMA slate inside the capture window")
        return None
    # DraftKings' own lock, beside ESPN's first bell: slate_for falls back to a slate already under way when none is
    # upcoming, and a frozen version must never be read off a slate that has locked (Fable's review)
    dk_ts = nfl_dfs.iso_ts(got.get("starts"))
    if dk_ts and now > dk_ts - CAPTURE_WINDOW_S[1]:
        errlog.note("UFCCMP-locked", msg=f"DraftKings slate {got.get('draft_group_id')} starts {got.get('starts')}: "
                                         "too late to freeze before its lock")
        return None
    if not in_window(min(fs, dk_ts) if dk_ts else fs, now):
        return None
    dg = got.get("draft_group_id")
    name = f"{NAME}_{dg}"
    cur, _age = boardshare.get(name, None)
    if cur:
        _log(cur)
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
    day = clock.today_et().isoformat()
    event_key, event_date, _wk = dfslog.event_of("ufc", {"date": day, "draft_group_id": dg})
    by = {p["name"]: p for p in players}
    log = {}
    for ver, v in res["versions"].items():
        rows = [{"name": n, "salary": by[n]["salary"], "proj": round(float(by[n]["proj"]), 2), "pos": "F",
                 "team": by[n].get("game")} for n in v["names"]]
        log[ver] = {"rows": rows, "salary": v["salary"], "proj": v["proj"],
                    "note": json.dumps({"fresh": v["fresh"], "same_bout_pairs": v["same_bout_pairs"],
                                        "field_hash": res["field_hash"], "inputs_sig": res["inputs_sig"],
                                        "worlds": res["worlds"]})}
    payload = {"draft_group_id": dg, "event": board.get("event"), "first_start": fs, "dk_start_ts": dk_ts,
               "captured_ts": int(now), "dk_starts": got.get("starts"), "ufc": ufc_status,
               "event_key": event_key, "event_date": event_date, "log": log, **res}
    boardshare.put(name, payload)
    _log(payload)
    return payload


def tick():
    """The recorder's ten-minute pass: capture once inside the window."""
    try:
        return capture()
    except Exception as e:
        errlog.note("UFCCMP-tick", e)
        return None
