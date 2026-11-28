"""Guards for the injury-opportunity screen (2026-11-28, opportunity.py, the quick picker's list). The owner: who can
we take advantage of when a receiver, a defensive back or a power forward is out -- a list to take into the app,
check each player's line and run it through the picker. A screen of what the models already apply, never a new
number: NBA the Matchups engine's teammates-out term; NFL Sleeper's projected share against his own recent share.

    python3 tests/guards_auto_opportunity.py      # exits 1 on any failed check
"""
import os
import re
import sys
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _nba_player(name, team, opp, gid, boosts=(), status=None):
    facs = [{"factor": "x: Teammates out", "effect": {"stat": st, "delta_mean": d, "mult": m, "weight": "shipped"},
             "detail": {"feature": "tm_out"}} for st, d, m in boosts]
    facs.append({"factor": "points: Pace", "effect": {"stat": "pts", "delta_mean": 3.0, "mult": 1.2, "weight": "shipped"},
                 "detail": {"feature": "pace"}})
    return {"name": name, "team": team, "opp": opp, "game_id": gid, "pos": "F",
            "status": {"value": status or "active"}, "factors": facs if status != "out" else [],
            "markets": [{"stat": "pts", "adjusted_mean": 24.0}, {"stat": "reb", "adjusted_mean": 9.0}]}


def run(ck):
    import boardshare
    import opportunity as O
    now = time.time()
    # ---- NBA ---------------------------------------------------------------------------------------------------
    g1 = {"game_id": "1", "start_ts": now + 3600, "label": "BOS @ NYK"}
    g2 = {"game_id": "2", "start_ts": now - 60, "label": "LAL @ GSW"}       # under way: never listed
    p1 = [_nba_player("Josh Hart", "NYK", "BOS", "1", [("reb", 1.4, 1.16), ("pts", 0.9, 1.04)]),
          _nba_player("Mikal Bridges", "NYK", "BOS", "1", [("pts", 1.2, 1.06)]),
          _nba_player("OG Anunoby", "NYK", "BOS", "1", status="out"),
          _nba_player("Jaylen Brown", "BOS", "NYK", "1"),          # only a pace factor, no teammates-out gain
          _nba_player("Kristaps Porzingis", "BOS", "NYK", "1", status="out")]
    p1[3]["status"] = {"value": "active"}
    p2 = [_nba_player("Austin Reaves", "LAL", "GSW", "2", [("pts", 3.0, 1.2)]),
          _nba_player("Luka Doncic", "LAL", "GSW", "2", status="out")]
    idx = {"players": p1 + p2, "games": [g1, g2]}
    store = {"matchups_nba_2026-11-28": (idx, 120.0), "matchups_nba_2026-11-28_g1": ({"players": p1}, 120.0),
             "matchups_nba_2026-11-28_g2": ({"players": p2}, 120.0)}
    saved = boardshare.get
    boardshare.get = lambda name, max_age=None: store.get(name, (None, None))
    try:
        nba = O.nba("2026-11-28", now)
    finally:
        boardshare.get = saved
    names = [r["player"] for r in nba["rows"]]
    hart = next((r for r in nba["rows"] if r["player"] == "Josh Hart"), {})
    ck("OP1 NBA: the list is the players whose engine projection gains from a teammate ruled out (the shipped "
       "teammates-out factor, never another factor), ranked by the relative gain, each with who is out on his team "
       "and -- information only -- who is out on the other; a player with no teammate out, and every player of a "
       "game under way, is left off",
       names == ["Josh Hart", "Mikal Bridges"] and [b["stat"] for b in hart["boosts"]] == ["reb", "pts"]
       and hart["boosts"][0]["delta"] == 1.4 and hart["teammates_out"] == ["OG Anunoby"]
       and hart["opp_out"] == ["Kristaps Porzingis"] and "upper bound" in nba["source"] and nba["caveat"] == O.CAVEAT,
       str(nba["rows"]))

    # ---- NFL ---------------------------------------------------------------------------------------------------
    def row(pid, first, last, team, opp, pos, pts, tgt=0.0, car=0.0, tag=None):
        return {"player_id": pid, "team": team, "opponent": opp,
                "player": {"first_name": first, "last_name": last, "position": pos, "injury_status": tag},
                "stats": {"pts_ppr": pts, "rec_tgt": tgt, "rush_att": car}}
    rows = [row("1", "Wide", "One", "LAR", "CAR", "WR", 0.0, tag="Out"),            # ruled out: Sleeper drops him
            row("2", "Wide", "Two", "LAR", "CAR", "WR", 14.0, tgt=9.0),
            row("3", "Run", "Back", "LAR", "CAR", "RB", 13.0, tgt=3.0, car=17.0),
            row("4", "Tight", "End", "LAR", "CAR", "TE", 8.0, tgt=5.0),
            row("5", "Trade", "Guy", "KC", "DEN", "WR", 9.0, tgt=6.0),              # was a Ram: traded, not hurt
            row("6", "Car", "Wr", "CAR", "LAR", "WR", 12.0, tgt=8.0),
            row("7", "Car", "Rb", "CAR", "LAR", "RB", 12.0, tgt=2.0, car=16.0)]

    def wk(n, w1=True):
        pl = {"2": ["LAR", 5.0, 0.0], "3": ["LAR", 3.0, 16.0], "4": ["LAR", 5.0, 0.0], "5": ["LAR", 4.0, 0.0],
              "6": ["CAR", 8.0, 0.0], "7": ["CAR", 2.0, 15.0]}
        if w1:
            pl["1"] = ["LAR", 9.0, 0.0]
        return {"pl": pl, "tot": {"LAR": [26.0 if w1 else 17.0, 16.0], "CAR": [10.0, 15.0]}}
    hist = {w: wk(w) for w in range(5, 11)}
    sched = [{"home": "LAR", "away": "CAR", "date": "2026-11-29T21:05Z", "state": "pre"},
             {"home": "DEN", "away": "KC", "date": "2026-11-29T18:00Z", "state": "pre"}]
    import nfl_game_sim
    saved_cw = nfl_game_sim.current_week
    nfl_game_sim.current_week = lambda preseason=False, day=None: 12
    try:
        nfl = O.nfl("2026-11-29", now=1795885000.0, rows=rows, hist=hist, doubt={}, sched=sched)
        nfl_other_day = O.nfl("2026-11-30", now=1795885000.0, rows=rows, hist=hist, doubt={}, sched=sched)
        nfl_started = O.nfl("2026-11-29", now=1795885000.0 + 10 ** 6, rows=rows, hist=hist, doubt={}, sched=sched)
    finally:
        nfl_game_sim.current_week = saved_cw
    by = {r["player"]: r for r in nfl["rows"]}
    two = by.get("Wide Two", {})
    m = (two.get("moves") or [{}])[0]
    ck("OP2 NFL: a regular with no projection this week (Sleeper drops a man ruled out) is the absence -- his tag "
       "and his recent share of the targets named; a teammate Sleeper now gives a bigger share than his own last 6 "
       "games is listed with both shares and the jump (Wide Two: 9 of 17 projected targets = 52.9% against 5/26 = "
       "19.2%); a player projected for ANOTHER team was traded, not hurt, and is no absence; a team with nobody "
       "out lists nobody; another date's games and games under way are left off",
       list(by)[:1] == ["Wide Two"] and set(by) == {"Wide Two", "Tight End", "Run Back"}
       and m.get("what") == "targets" and m.get("proj_share") == 52.9 and m.get("recent_share") == 19.2
       and [o["name"] for o in two.get("out", [])] == ["Wide One"] and two["out"][0]["why"] == "tagged Out"
       and two["out"][0]["recent_tgt_share"] == 34.6 and not any(r["team"] == "CAR" for r in nfl["rows"])
       and nfl_other_day["rows"] == [] and nfl_started["rows"] == [],
       str([nfl["rows"], nfl_other_day.get("why"), nfl_started.get("why")]))

    # ---- the route and the screen ----------------------------------------------------------------------------
    import app as A
    c = A.app.test_client()
    saved_tok = A._SIM_TOKEN
    A._SIM_TOKEN = "guard-token"
    try:
        r = c.get("/api/opportunity?sport=nhl&date=2026-11-28", headers={"X-Sim-Token": "guard-token"})
    finally:
        A._SIM_TOKEN = saved_tok
    js = open(os.path.join(_ROOT, "static", "pick6quick.js")).read()
    ck("OP3 the route answers (a sport it does not cover says so), the picker draws the list with a Check that fills "
       "the player and the prop that moved, and every board-supplied string in it is escaped",
       r.status_code == 200 and "NBA and NFL" in (r.get_json() or {}).get("why", "")
       and "/api/opportunity?" in js and 'data-p6qact="oppcheck"' in js and "_P6Q_OPP_STAT" in js
       and not re.findall(r"\$\{\s*[A-Za-z_][\w.]*\.(?:player|name|why|team|opp|pos|source|caveat|label)\s*\}", js))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
