"""Guards for the Pick6 paper ledger (2026-11-27; pick6_ledger.py, static/pick6log.js, the /api/pick6/ledger
routes; the owner's backlog item 7) and the NFL week sim's any-line stat histograms (nfl_dfs_sim.stat_hist).
What each group proves:

  * P1-P2 entry validation: 2-6 picks, two different players, each player and stat once, the stat one the
    sport offers (or a hand-graded one with its market kind), a line with at most two decimals, a positive
    stake, a schedule the entry can reach with DraftKings' payout for all correct -- each refusal names its field;
  * P3-P5 the rules DraftKings states (its pages, read by the owner 2026-11-27): an exact line is VOID, More or
    Less; the entry's paper result off the owner's schedule; an entry with a pick in review stays open;
  * P6 participation per sport from the data each grader reads (NFL snaps or a recorded stat, never gp; NBA
    ESPN's DNP flag, minutes, stats; MLB plate appearances / pitches), the specialized-stat borderline, and
    manual review with the evidence wherever the box cannot establish it; P7 when each box is final;
  * PD the Pardon: a losing More pick on a full-game stat is voided where the box establishes the qualifying
    exit (MLB one plate appearance), a loss where it establishes it does not (NFL second-half yards or an
    excluded position, NBA time after halftime in ESPN's play-by-play, MLB 2+ PA or a pitcher, an event-based
    or part-game market, a sport the policy does not list), and review naming what is missing otherwise;
  * P8 Vigil's figure at entry (any half-point line off the histograms, the board's line without them);
  * P9-P10 end to end on a scratch ledger, the owner's review decisions, the record and the research split
    (outright / non-void accuracy, voids by cause, Wilson intervals) against hand computations; SQL sums only;
  * D1-D5 the histograms: exact against the samples on adversarial floats and on a simulated game (combos
    included), the board unchanged by asking for them, built only where the PC builds, read by the pricer;
  * P11 the routes stay behind the app's basic auth; P12 the screen; P13 the rules and the background owner;
  * K1-K3 the specialized participation tables the owner read (NBA first quarter, game-first, second-half first
    scorer; MLB first-event, strikeout race) from ESPN's starters and play-by-play and statsapi's lineup and starts;
    W1-W2 whole-number lines as modeled More / tie / Less, exact in counts, the half-line path unchanged; R1-R4
    refunds under two non-void picks, a checked hand-typed pick, the whole-line figure in the ledger, the card.

Hermetic: every box is a fixture, every board a stub, the store a scratch file; nothing is fetched.

    python3 tests/guards_auto_pick6.py       # exits 1 on any failed check
"""
import base64
import datetime
import inspect
import math
import os
import random
import re
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_TODAY = datetime.date(2026, 11, 27)


def _good(**over):
    d = {"sport": "nfl", "game_date": "2026-11-29", "stake": 10, "entry_type": "Standard",
         "schedule": "3/3=6, 2/3=1",
         "picks": [{"player": "Ja'Marr Chase", "stat": "rec_yd", "line": 74.5, "side": "more"},
                   {"player": "Josh Allen", "stat": "pass_yd", "line": 244.5, "side": "Less"},
                   {"player": "Saquon Barkley", "stat": "rush_yd", "line": 89.5, "side": "More"}]}
    d.update(over)
    return d


def _refused(L, d, needle):
    try:
        L.validate(d, today=_TODAY)
    except ValueError as e:
        return needle in str(e)
    return False


def _sl(first, last, pos, **stats):
    return {"player": {"first_name": first, "last_name": last, "position": pos}, "stats": stats}


def _nba_summary(rows, plays=None):
    """An ESPN NBA summary in the shape nba_matchup_data.parse_box and nba_pbp.parse_summary read. rows:
    (team, id, name, dnp, starter, min, pts, reb, ast, tpm); plays: (period, clock, type, [ids], shooting)."""
    keys = ["minutes", "points", "rebounds", "assists", "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
            "steals", "blocks", "turnovers"]
    teams = {}
    for team, pid, name, dnp, starter, mn, pts, reb, ast, tpm in rows:
        ath = {"athlete": {"id": str(pid), "displayName": name, "position": {"abbreviation": "G"}},
               "starter": starter, "didNotPlay": dnp,
               "stats": [] if dnp else [str(mn), str(pts), str(reb), str(ast), f"{tpm}-{tpm + 2}", "0", "0", "0"]}
        teams.setdefault(team, []).append(ath)
    d = {"boxscore": {"players": [{"team": {"id": str(t)}, "statistics": [{"keys": keys, "athletes": a}]}
                                  for t, a in teams.items()]},
         "header": {"competitions": [{"competitors": [
             {"homeAway": "home", "score": "100", "team": {"id": "1"}},
             {"homeAway": "away", "score": "98", "team": {"id": "2"}}]}]}}
    if plays:
        d["plays"] = [{"period": {"number": per}, "clock": {"displayValue": clk}, "type": {"text": ty},
                       "text": ty, "shootingPlay": shoot, "team": {"id": "1"},
                       "participants": [{"athlete": {"id": str(x)}} for x in ids]}
                      for per, clk, ty, ids, shoot in plays]
    return d


def _game(seed_names=("A", "B")):
    """A synthetic week-sim game: a QB, a back and two receivers a side."""
    pl = []
    for t, o in (seed_names, seed_names[::-1]):
        pl += [{"name": f"{t} QB", "pos": "QB", "team": t, "opp": o, "proj_pts": 18.0,
                "means": {"pass_yd": 245.0, "rush_yd": 14.0, "rec_yd": 0.0, "rec": 0.0, "pass_td": 1.6,
                          "rush_td": 0.1, "rec_td": 0.0, "int": 0.8, "fum": 0.2}},
               {"name": f"{t} RB", "pos": "RB", "team": t, "opp": o, "proj_pts": 13.0,
                "means": {"pass_yd": 0.0, "rush_yd": 62.0, "rec_yd": 21.0, "rec": 2.7, "pass_td": 0.0,
                          "rush_td": 0.45, "rec_td": 0.1, "int": 0.0, "fum": 0.1}},
               {"name": f"{t} WR1", "pos": "WR", "team": t, "opp": o, "proj_pts": 14.0,
                "means": {"pass_yd": 0.0, "rush_yd": 2.0, "rec_yd": 71.0, "rec": 5.4, "pass_td": 0.0,
                          "rush_td": 0.0, "rec_td": 0.45, "int": 0.0, "fum": 0.05}},
               {"name": f"{t} TE", "pos": "TE", "team": t, "opp": o, "proj_pts": 8.0,
                "means": {"pass_yd": 0.0, "rush_yd": 0.0, "rec_yd": 38.0, "rec": 3.6, "pass_td": 0.0,
                          "rush_td": 0.0, "rec_td": 0.3, "int": 0.0, "fum": 0.02}}]
    return {"label": f"{seed_names[1]} @ {seed_names[0]}", "teams": list(seed_names), "players": pl}


def run(ck):
    import pick6_ledger as L
    import store

    # ---- P1-P2 validation -------------------------------------------------------------------------------
    e = L.validate(_good(), today=_TODAY)
    ck("P1 a good entry validates: the side normalized, each stat's label the registry's (a full-game stat), the "
       "schedule sorted as [k, n, x], dated ahead of today so not historical",
       e["picks"][0]["side"] == "More" and e["picks"][0]["stat_label"] == "Receiving yards"
       and all(p["kind"] == "full" for p in e["picks"])
       and e["schedule"] == [[3, 3, 6.0], [2, 3, 1.0]] and e["historical"] == 0 and e["stake"] == 10.0, str(e))
    one = _good(picks=_good()["picks"][:1])
    seven = _good(picks=[{"player": f"P{i}", "stat": "rec", "line": 3.5, "side": "More"} for i in range(7)])
    same = _good(picks=[{"player": "Josh Allen", "stat": "pass_yd", "line": 244.5, "side": "More"},
                        {"player": "Josh  Allen", "stat": "rush_yd", "line": 30.5, "side": "More"}], schedule="2/2=3")
    dup = _good(picks=[{"player": "Josh Allen", "stat": "pass_yd", "line": 244.5, "side": "More"},
                       {"player": "josh allen", "stat": "pass_yd", "line": 250.5, "side": "Less"},
                       {"player": "Saquon Barkley", "stat": "rush_yd", "line": 89.5, "side": "More"}])
    p0 = _good()["picks"]
    refusals = {
        "one pick": _refused(L, one, "2 to 6 picks"),
        "seven picks": _refused(L, seven, "2 to 6 picks"),
        "one player": _refused(L, same, "two different players"),
        "player+stat twice": _refused(L, dup, "repeats a player and stat"),
        "bad sport": _refused(L, _good(sport="cricket"), "sport must be"),
        "bad stat": _refused(L, _good(picks=[dict(p0[0], stat="tackles")] + p0[1:]), "stat is not one of NFL"),
        "bad side": _refused(L, _good(picks=[dict(p0[0], side="Over")] + p0[1:]), "More or Less"),
        "three decimals": _refused(L, _good(picks=[dict(p0[0], line=74.555)] + p0[1:]), "two decimals"),
        "NaN stake": _refused(L, _good(stake="nan"), "stake must be more than"),
        "zero stake": _refused(L, _good(stake=0), "stake must be more than"),
        "no full-count payout": _refused(L, _good(schedule="2/3=1"), "payout for all 3 correct"),
        "row past the picks": _refused(L, _good(schedule="3/3=6, 4/4=10"), "<= 3"),
        "k over n": _refused(L, _good(schedule="3/3=6, 3/2=1"), "correct <= live"),
        "row twice": _refused(L, _good(schedule="3/3=6, 3=5"), "appears twice"),
        "not k/n=x": _refused(L, _good(schedule="six pays 25"), "is not k/n=x"),
        "far future": _refused(L, _good(game_date="2027-03-01"), "within the last 400 days"),
        "bad date": _refused(L, _good(game_date="11/29/2026"), "YYYY-MM-DD"),
        "control char": _refused(L, _good(picks=[dict(p0[0], player="Ja\x07Marr")] + p0[1:]), "control character"),
        "bad kind": _refused(L, _good(sport="golf", schedule="2/2=3", picks=[
            {"player": "A", "stat": "Birdies", "line": 4.5, "side": "More", "kind": "weird"},
            {"player": "B", "stat": "Strokes", "line": 70.5, "side": "Less"}]), "market kind must be"),
    }
    ck("P1b validation refuses, naming the field: 1 or 7 picks, one player twice, a player and stat twice, an "
       "unknown sport, stat or side, a line with three decimals, a NaN or zero stake, a schedule without the "
       "full-count payout, a row past the pick count, k over n, a duplicate row, a row that is not k/n=x, a date "
       "out of range, a control character, an unknown market kind",
       all(refusals.values()), str({k: v for k, v in refusals.items() if not v}))
    lol = L.validate(_good(sport="lol", schedule="2/2=3", picks=[
        {"player": "Faker", "stat": "kills", "line": 3.5, "side": "More"},
        {"player": "Chovy", "stat": "custom", "stat_label": "Longest kill streak", "line": 3.5, "side": "Less",
         "kind": "event"}]), today=_TODAY)
    golf = L.validate(_good(sport="golf", game_date="2026-11-20", schedule="2/2=3", picks=[
        {"player": "A Golfer", "stat": "Birdies or better", "line": 4.5, "side": "More"},
        {"player": "B Golfer", "stat": "Strokes", "line": 70.5, "side": "Less", "kind": "part"}]), today=_TODAY)
    ck("P1c a hand-graded stat keeps the label typed and the market kind named (full by default; a sport with no "
       "registry takes any stat as custom); an entry dated before today is historical",
       lol["picks"][1]["stat"] == "custom" and lol["picks"][1]["stat_label"] == "Longest kill streak"
       and lol["picks"][1]["kind"] == "event" and golf["picks"][0]["kind"] == "full" and golf["picks"][1]["kind"] == "part"
       and golf["picks"][0]["stat_label"] == "Birdies or better" and golf["historical"] == 1,
       f"{lol['picks']} {golf['picks']}")
    ck("P2 the schedule's shorthand k=x is k of all n picks; a trailing x is allowed; rows sort by live count",
       L.parse_schedule("5=20, 6=25x, 5/5 = 10", 6) == [[6, 6, 25.0], [5, 6, 20.0], [5, 5, 10.0]])

    # ---- P3-P5 the stated rules ---------------------------------------------------------------------------
    o = L.outcome
    ck("P3 a stat against a line: over a More hits, under it misses, a Less the other way, and a stat exactly "
       "on the line is a tie",
       (o(75, 74.5, "More"), o(74, 74.5, "More"), o(74, 74.5, "Less"), o(75, 74.5, "Less"), o(3, 3, "More"),
        o(3.0, 3, "Less")) == ("hit", "miss", "hit", "miss", "tie", "tie"))
    sc = L.scores
    ck("P4 a tie is VOID (TIE_RULE 'void': DraftKings' rules pages, read by the owner 2026-11-27, More or Less) and, "
       "like a void, a pending pick or one in review, adds nothing to the record; a hit at 0.6 is -ln 0.6 and Brier "
       "0.16, a miss -ln 0.4 and 0.36; no Vigil figure, no Vigil score",
       L.TIE_RULE == "void" and sc("tie", 0.6) == (None, None, None) and sc("void", 0.6) == (None, None, None)
       and sc("review", 0.6) == (None, None, None) and sc("pending", 0.6) == (None, None, None)
       and sc("hit", 0.6) == (1, round(-math.log(0.6), 6), 0.16) and sc("miss", 0.6) == (0, round(-math.log(0.4), 6), 0.36)
       and sc("hit", None) == (1, None, None))
    st = L.settle
    six = [[6, 6, 25], [5, 6, 2]]
    r_all = st(6, ["hit"] * 6, six)
    r_miss = st(6, ["hit"] * 5 + ["miss"], six)
    r_tie = st(6, ["hit"] * 5 + ["tie"], six)
    r_tie_typed = st(6, ["hit"] * 5 + ["tie"], six + [[5, 5, 10]])
    r_two = st(6, ["hit"] * 4 + ["miss"] * 2, six)
    r_void = st(6, ["hit"] * 5 + ["void"], six)
    r_void_typed = st(6, ["hit"] * 5 + ["void"], six + [[5, 5, 10]])
    r_void_miss_aon = st(6, ["hit"] * 4 + ["miss", "void"], [[6, 6, 25]])
    r_void_desc = st(6, ["hit"] * 4 + ["miss", "void"], six + [[5, 5, 10]])
    r_pend = st(6, ["hit"] * 5 + ["pending"], six)
    r_rev = st(6, ["hit"] * 5 + ["review"], six)
    r_none = st(2, ["void", "void"], [[2, 2, 3]])
    r_one_hit = st(3, ["hit", "void", "tie"], [[3, 3, 6]])
    r_one_miss = st(3, ["miss", "void", "void"], [[3, 3, 6]])
    r_two_left = st(3, ["hit", "hit", "void"], [[3, 3, 6]])
    ck("P5 the entry's paper result off the owner's schedule: 6/6 pays 25x, 5/6 2x, 4/6 nothing; a TIE leaves the "
       "entry like a void (5 live, waiting for DraftKings' 5/5 figure, then paying it as credits); a void with no "
       "5/5 row waits, pays the typed row once given; an all-or-nothing schedule with a live miss pays 0 even "
       "reduced; a count the rows describe pays only what they list; a pick pending or IN REVIEW leaves it open "
       "(saying how many wait for the owner); an entry left with ZERO or ONE non-void pick (voids, ties, pardons) "
       "is REFUNDED at the stake whatever that pick did, saying cash or credits is not stated; two left pay at the "
       "reduced level from the typed schedule as before, waiting when that row is missing",
       r_all[0] == "settled" and r_all[3] == 25 and r_miss[3] == 2 and r_two[3] == 0.0
       and r_tie[0] == "awaiting_payout" and "5/5" in r_tie[5] and r_tie_typed[3] == 10 and r_tie_typed[4] == 1
       and r_void[0] == "awaiting_payout" and r_void_typed == ("settled", 5, 5, 10.0, 1, None)
       and r_void_miss_aon == ("settled", 5, 4, 0.0, 0, None) and r_void_desc[3] == 0.0
       and r_pend[0] == "open" and r_rev[0] == "open" and "1 pick waiting for your review" in r_rev[5]
       and r_none[:5] == ("settled", 0, 0, 1.0, 0) and r_none[5].startswith("refunded")
       and r_one_hit[:4] == ("settled", 1, 1, 1.0) and r_one_miss[:4] == ("settled", 1, 0, 1.0)
       and "cash or Pick6 credits" in r_one_miss[5] and r_two_left[0] == "awaiting_payout" and "2/2" in r_two_left[5]
       and r_all[4] == 0,
       str([r_tie, r_void_typed, r_void_miss_aon, r_rev, r_none, r_one_hit, r_two_left]))

    # ---- P6 participation, P7 readiness -------------------------------------------------------------------
    def gp(box, sport, pl, stat, line, side, kind="full"):
        return L.grade_pick(box, {"sport": sport, "player": pl, "stat": stat, "line": line, "side": side,
                                  "kind": kind}, "the box")
    sl = L.parse_sleeper([
        _sl("Ja'Marr", "Chase", "WR", gp=1, rec=7, rec_yd=75, rush_yd=3, h1_rec_yd=40),
        _sl("Josh", "Allen", "QB", gp=1, off_snp=0, st_snp=0, pass_yd=0),
        _sl("Taysom", "Hill", "TE", gp=1, off_snp=0, st_snp=4),
        _sl("Bench", "Back", "RB", gms_active=1, pos_rank_ppr=999),
        _sl("Mike", "Williams", "WR", gp=1, rec_yd=40),
        _sl("Mike", "Williams", "WR", gp=1, rec_yd=12),
        _sl("Buffalo", "Bills", "DEF", gp=1)])
    n_chase = gp(sl, "nfl", "Ja'Marr Chase", "rec_yd", 74.5, "More")
    n_rr = gp(sl, "nfl", "Ja'Marr Chase", "rush_rec_yd", 78, "More")
    n_zero = gp(sl, "nfl", "Josh Allen", "pass_yd", 244.5, "Less")
    n_st = gp(sl, "nfl", "Taysom Hill", "rush_yd", 9.5, "Less")
    n_act = gp(sl, "nfl", "Bench Back", "rush_yd", 9.5, "Less")
    n_miss = gp(sl, "nfl", "Saquon Barkley", "rush_yd", 89.5, "More")
    n_two = gp(sl, "nfl", "Mike Williams", "rec_yd", 30.5, "More")
    ck("P6 NFL participation (one snap): Sleeper's snap counts decide where present (0 + 0 snaps is VOID, cause "
       "dnp; a special-teams snap is a snap), else a recorded stat is one; an active row with gp 0 and no stat goes "
       "to REVIEW with its evidence (gms_active shown, gp never read as a snap); a name not in the box or two "
       "matches go to review; an exact line is a tie; team defenses are not players",
       n_chase[:2] == ("hit", 75.0) and n_rr[0] == "tie" and n_rr[1] == 78.0
       and n_zero[0] == "void" and n_zero[5] == "dnp" and "snaps 0" in n_zero[2]
       and n_st[0] == "hit" and n_st[4]["snaps"] == 4
       and n_act[0] == "review" and n_act[3] == "participation" and "gms_active 1" in n_act[2]
       and n_act[4]["recorded"] == [] and n_miss[0] == "review" and n_miss[3] == "participation"
       and n_two[0] == "review" and "2 matches" in n_two[2] and "buffalo bills" not in sl,
       str([n_chase[:4], n_zero[:4], n_act[:4], n_miss[:4], n_two[:4]]))
    box = L.parse_mlb_box({"teams": {
        "home": {"players": {
            "a": {"person": {"fullName": "Shohei Ohtani"}, "stats": {"batting": {
                "plateAppearances": 4, "atBats": 3, "hits": 2, "runs": 1, "rbi": 2, "totalBases": 5, "homeRuns": 1},
                "pitching": {}}},
            "b": {"person": {"fullName": "Bench Bat"}, "stats": {"batting": {}, "pitching": {}}},
            "c": {"person": {"fullName": "Pinch Runner"}, "stats": {"batting": {
                "plateAppearances": 0, "atBats": 0, "runs": 1, "stolenBases": 1}, "pitching": {}}},
            "d": {"person": {"fullName": "Old Feed"}, "stats": {"batting": {"atBats": 2, "hits": 1}}},
            "e": {"person": {"fullName": "Old Feed Two"}, "stats": {"batting": {"runs": 0}}}}},
        "away": {"players": {
            "f": {"person": {"fullName": "Tarik Skubal"}, "stats": {"batting": {}, "pitching": {
                "numberOfPitches": 98, "strikeOuts": 8, "outs": 19, "hits": 4, "earnedRuns": 1}}},
            "g": {"person": {"fullName": "Pickoff Arm"}, "stats": {"pitching": {"numberOfPitches": 0, "outs": 1}}},
            "h": {"person": {"fullName": "Old Arm"}, "stats": {"pitching": {"outs": 3, "strikeOuts": 1}}}}}}})
    m = {k: gp(box, "mlb", *a) for k, a in {
        "hrr": ("Shohei Ohtani", "hrr", 4.5, "More"), "bench": ("Bench Bat", "hit", 0.5, "More"),
        "pr_hit": ("Pinch Runner", "hit", 0.5, "Less"), "pr_run": ("Pinch Runner", "run", 0.5, "More"),
        "pr_sb": ("Pinch Runner", "sb", 0.5, "More"), "old": ("Old Feed", "hit", 0.5, "More"),
        "old2": ("Old Feed Two", "run", 0.5, "Less"), "k": ("Tarik Skubal", "p_k", 7.5, "More"),
        "kbat": ("Tarik Skubal", "hit", 0.5, "Less"), "pick0": ("Pickoff Arm", "p_outs", 0.5, "More"),
        "oldarm": ("Old Arm", "p_k", 0.5, "More")}.items()}
    ck("P6b MLB participation: batting needs a plate appearance, pitching a pitch. An empty block is VOID (bench; a "
       "pitcher on a batting stat); a pinch runner with 0 PA is VOID on hits (a standard stat) but goes to REVIEW on "
       "runs and stolen bases (special categories may have unlisted exceptions); an old feed without the count is "
       "met on an at-bat, else review; a pitching line with 0 pitches is void; without the count, an out is met",
       m["hrr"][:2] == ("hit", 5.0) and m["bench"][0] == "void" and m["bench"][5] == "dnp"
       and m["pr_hit"][0] == "void" and m["pr_run"][0] == "review" and m["pr_sb"][0] == "review"
       and m["pr_run"][3] == "participation" and m["old"][0] == "hit" and m["old2"][0] == "review"
       and m["k"][:2] == ("hit", 8.0) and m["kbat"][0] == "void" and m["pick0"][0] == "void"
       and m["oldarm"][0] == "hit", str({k: v[:4] for k, v in m.items()}))
    nb = L.parse_nba_summary(_nba_summary([(1, 101, "Nikola Jokic", False, True, 36, 28, 12, 10, 1),
                                           (1, 102, "Bench Guy", True, False, 0, 0, 0, 0, 0),
                                           (1, 103, "Garbage Time", False, False, 0, 0, 0, 0, 0),
                                           (2, 104, "One Rebound", False, False, 0, 0, 1, 0, 0),
                                           (2, 105, "Luka Doncic", False, True, 38, 33, 8, 9, 4)]))
    b = {k: gp(nb, "nba", *a) for k, a in {
        "pra": ("Nikola Jokic", "pra", 49.5, "More"), "dnp": ("Bench Guy", "pts", 4.5, "Less"),
        "secs": ("Garbage Time", "pts", 0.5, "Less"), "reb": ("One Rebound", "reb", 0.5, "More"),
        "tpm": ("Luka Doncic", "tpm", 3.5, "Less")}.items()}
    ck("P6c NBA participation (one second): ESPN's did-not-play flag is VOID; minutes or any stat is met (one "
       "rebound at 0 MIN played); an ACTIVE line at 0 MIN with no stats could be seconds on the floor and goes to "
       "REVIEW; points + rebounds + assists sums, threes read the made half of 3PM-3PA",
       b["pra"][:2] == ("hit", 50.0) and b["dnp"][0] == "void" and b["dnp"][5] == "dnp"
       and b["secs"][0] == "review" and b["secs"][3] == "participation" and b["reb"][:2] == ("hit", 1.0)
       and b["tpm"][:2] == ("miss", 4.0), str({k: v[:4] for k, v in b.items()}))
    rd = L.ready
    ck("P7 a box is read only once final: football the Tuesday after the game date (a Thursday game is not ready "
       "on Monday, a Monday game is on Tuesday), baseball and basketball the next day",
       not rd("nfl", "2026-11-26", datetime.date(2026, 11, 30)) and rd("nfl", "2026-11-26", datetime.date(2026, 12, 1))
       and rd("nfl", "2026-11-30", datetime.date(2026, 12, 1)) and not rd("nfl", "2026-12-01", datetime.date(2026, 12, 1))
       and not rd("mlb", "2026-09-01", datetime.date(2026, 9, 1)) and rd("nba", "2026-11-26", _TODAY))

    # ---- PD the Pardon --------------------------------------------------------------------------------
    hand = {k: L.decide(*a) for k, a in {
        "less": ("nfl", "", 74.5, "Less", 80, "met", {"pos": "WR", "half_split": False}),
        "more_hit": ("nfl", "", 74.5, "More", 80, "met", {"pos": "WR", "half_split": False}),
        "mlb_1pa": ("mlb", "bat", 0.5, "More", 0, "met", {"pa": 1, "ab": 1}),
        "mlb_2pa": ("mlb", "bat", 0.5, "More", 0, "met", {"pa": 2, "ab": 2}),
        "mlb_nopa": ("mlb", "bat", 0.5, "More", 0, "met", {"pa": None, "ab": 1}),
        "mlb_pit": ("mlb", "pit", 5.5, "More", 3, "met", {"pitches": 40}),
        "nfl_k": ("nfl", "", 0.5, "More", 0, "met", {"pos": "K", "half_split": True}),
        "nfl_2h": ("nfl", "", 74.5, "More", 60, "met", {"pos": "WR", "half_split": True, "second_half": "rec +12"}),
        "nfl_nosplit": ("nfl", "", 74.5, "More", 60, "met", {"pos": "WR", "half_split": False}),
        "nfl_same": ("nfl", "", 74.5, "More", 60, "met", {"pos": "WR", "half_split": True, "second_half": None}),
        "nba_2h": ("nba", "", 20.5, "More", 12, "met", {"first_half": True, "second_half": "Q3 7:41"}),
        "nba_1h": ("nba", "", 20.5, "More", 12, "met", {"first_half": True, "second_half": None}),
        "nba_nopbp": ("nba", "", 20.5, "More", 12, "met", {"first_half": None}),
        "nhl": ("nhl", "", 2.5, "More", 1, "met", None),
        "wnba": ("wnba", "", 12.5, "More", 8, "met", None),
        "golf": ("golf", "", 4.5, "More", 3, "met", None)}.items()}
    ev_ = {k: L.decide(*a, kind=kd) for k, a, kd in (
        ("event", ("mlb", "bat", 30.5, "More", 12, "met", {"pa": 1}), "event"),
        ("part", ("mlb", "bat", 0.5, "More", 0, "met", {"pa": 1}), "part"))}
    ck("PD1 the Pardon voids only an UNSUCCESSFUL MORE pick on a FULL-GAME stat where the box establishes the exit: "
       "a Less miss and a More hit grade normally; MLB, a hitter with exactly one plate appearance is VOID (cause "
       "pardon), two are a loss, no count is review, a pitcher is excluded (loss); an event-based or part-game "
       "market is never pardoned; a sport the policy does not list is not pardoned",
       hand["less"][0] == "miss" and hand["more_hit"][0] == "hit"
       and hand["mlb_1pa"][0] == "void" and hand["mlb_1pa"][4] == "pardon" and "exactly one plate" in hand["mlb_1pa"][2]
       and hand["mlb_2pa"][0] == "miss" and "2 plate appearances" in hand["mlb_2pa"][2]
       and hand["mlb_nopa"][0] == "review" and hand["mlb_nopa"][3] == "pardon"
       and hand["mlb_pit"][0] == "miss" and "pitchers are excluded" in hand["mlb_pit"][2]
       and ev_["event"][0] == "miss" and "not a full-game stat" in ev_["event"][2] and ev_["part"][0] == "miss"
       and hand["golf"][0] == "miss" and "lists no Golf rule" in hand["golf"][2],
       str({k: v[:3] for k, v in {**hand, **ev_}.items()}))
    ck("PD2 NFL and NBA: a loss only where the data establishes the pick does not qualify -- a kicker (excluded), "
       "second-half yards in Sleeper's half split, ESPN's play-by-play showing time after halftime -- and REVIEW "
       "naming what is missing everywhere else: Sleeper's weekly stats carry no snaps by half, a half split with no "
       "second-half yards proves nothing, ESPN does not log who starts a period, no play-by-play; NHL and WNBA have "
       "no grader that reads ice time by period or playing time by half",
       hand["nfl_k"][0] == "miss" and "kickers are excluded" in hand["nfl_k"][2]
       and hand["nfl_2h"][0] == "miss" and "rec +12" in hand["nfl_2h"][2]
       and hand["nfl_nosplit"][0] == "review" and "no half split" in hand["nfl_nosplit"][2]
       and hand["nfl_same"][0] == "review" and "not established" in hand["nfl_same"][2]
       and hand["nba_2h"][0] == "miss" and "Q3 7:41" in hand["nba_2h"][2]
       and hand["nba_1h"][0] == "review" and "who starts a period" in hand["nba_1h"][2]
       and hand["nba_nopbp"][0] == "review" and "no ESPN play-by-play" in hand["nba_nopbp"][2]
       and hand["nhl"][0] == "review" and "ice time by period" in hand["nhl"][2]
       and hand["wnba"][0] == "review" and "playing time by half" in hand["wnba"][2]
       and all(hand[k][3] == "pardon" for k in ("nfl_nosplit", "nfl_same", "nba_1h", "nhl", "wnba")),
       str({k: v[:3] for k, v in hand.items() if k.startswith(("nfl", "nba", "nhl", "wnba"))}))
    # ESPN's play-by-play: a shot in Q3 shows Jokic after halftime; Bench In enters and leaves in Q2 (first half
    # only); Luka's Q3 in-and-out at one dead ball plays no time and his Q4 technical names the bench
    pbp = _nba_summary([(1, 201, "Nikola Jokic", False, True, 30, 18, 9, 7, 0),
                        (1, 202, "Bench In", False, False, 6, 4, 1, 0, 0),
                        (2, 203, "Luka Doncic", False, True, 20, 15, 3, 4, 2)],
                       plays=[(1, "11:40", "Jump Shot", [201], True), (2, "5:00", "Substitution", [202, 203], False),
                              (2, "2:00", "Substitution", [203, 202], False), (3, "7:41", "Jump Shot", [201], True),
                              (3, "4:00", "Substitution", [203, 999], False), (3, "4:00", "Substitution", [999, 203], False),
                              (4, "1:00", "Technical Foul", [203], False)])
    halves = L.nba_halves(pbp)
    ck("PD3 nba_halves reads ESPN's play-by-play through nba_pbp's own parse: a play that shows him on the floor or a "
       "substitution with time on both sides proves time after halftime (Jokic's Q3 shot); an in-and-out at one "
       "dead ball and a technical foul prove nothing (Luka); a bench player's Q2 stint is first-half only",
       halves is not None and halves[1] == {201: "Q3 7:41"} and {201, 202, 203} <= halves[0]
       and L.nba_halves({"boxscore": {}}) is None, str(halves))
    nbp = L.parse_nba_summary(pbp)
    pj = gp(nbp, "nba", "Nikola Jokic", "pts", 20.5, "More")
    pb = gp(nbp, "nba", "Bench In", "pts", 6.5, "More")
    ck("PD4 ...and the grader reads it: Jokic's losing More is a loss (on the floor after halftime, Q3 7:41), the "
       "bench player's waits for review with the reason (ESPN does not log who starts a period)",
       pj[0] == "miss" and "Q3 7:41" in pj[2] and pb[0] == "review" and pb[3] == "pardon"
       and "who starts a period" in pb[2], str([pj[:4], pb[:4]]))

    # ---- P8 Vigil's figure at entry -------------------------------------------------------------------
    import boardshare
    import nfl_dfs_sim
    import nfl_game_sim
    saved = (boardshare.get, nfl_game_sim.current_week)
    board = {"props": [{"player": "Ja'Marr Chase", "stat": "rec yds", "line": 74.5, "side": "More", "prob": 61.0}]}
    pieces = {"board": (board, 600), "dists": (None, None)}
    boardshare.get = lambda name, max_age: (pieces["board"] if name.startswith("nfl_sim_board_")
                                            else pieces["dists"] if name.startswith("nfl_sim_dists_") else (None, None))
    nfl_game_sim.current_week = lambda preseason=False, day=None: 13
    try:
        pk = lambda **kw: dict({"player": "JaMarr Chase", "stat": "rec_yd", "stat_label": "Receiving yards",  # noqa: E731
                                "line": 74.5, "side": "More"}, **kw)
        m_same = L.model_prob("nfl", "2026-11-29", pk())
        m_other = L.model_prob("nfl", "2026-11-29", pk(side="Less"))
        m_line = L.model_prob("nfl", "2026-11-29", pk(line=79.5))
        m_hist = L.model_prob("nfl", "2026-11-20", pk(), historical=True)
        m_stat = L.model_prob("nfl", "2026-11-29", pk(stat="pass_td"))
        # NBA has a model since 2026-11-28 (pick6_nba, guards_auto_pick6_quick): with no board it says so
        m_nba = L.model_prob("nba", "2026-11-29", pk(stat="pts"))
        m_nhl = L.model_prob("nhl", "2026-11-29", pk(stat="custom"))
        m_none = L.model_prob("wnba", "2026-11-29", pk(stat="pts"))
        xs = [60.2, 74.5, 74.6, 80.0, 91.3, 70.0, 75.1, 74.4]
        pieces["dists"] = ({"n": len(xs), "dists": {"Ja'Marr Chase": {
            "rec_yd": nfl_dfs_sim.stat_hist(xs), "rush_rec_yd": nfl_dfs_sim.stat_hist([x + 3 for x in xs])}}}, 300)
        d_any = L.model_prob("nfl", "2026-11-29", pk(line=79.5))
        d_less = L.model_prob("nfl", "2026-11-29", pk(line=74.5, side="Less"))
        d_combo = L.model_prob("nfl", "2026-11-29", pk(stat="rush_rec_yd", line=77.5))
        d_whole = L.model_prob("nfl", "2026-11-29", pk(line=75))
        d_whole_less = L.model_prob("nfl", "2026-11-29", pk(line=75, side="Less"))
        d_none = L.model_prob("nfl", "2026-11-29", pk(stat="rec", stat_label="Receptions", line=4.5))
    finally:
        boardshare.get, nfl_game_sim.current_week = saved
    ck("P8 without the histograms Vigil's figure is the NFL Pick 6 board's at EXACTLY the owner's line (the other "
       "side its complement), never another line (it names the line it does price), never for an entry saved after "
       "its game date, a stat it does not price, or a sport with no Pick 6 model",
       m_same[0] == 0.61 and "week 13" in m_same[1] and m_other[0] == 0.39 and m_line[0] is None
       and "74.5 only" in m_line[1] and m_hist == (None, "saved after its game date: no pre-game figure")
       and m_stat[0] is None and m_nba[0] is None and "no NBA matchup board" in m_nba[1]
       and m_none[0] is None and "no WNBA Pick 6 model" in m_none[1] and m_nhl[0] is None,
       str([m_same, m_other, m_line, m_stat, m_nba, m_none]))
    ck("P8a with the week sim's histograms ANY half-point line is priced exactly (79.5: 2 of 8 worlds over; the Less "
       "side at 74.5: 4 of 8 at or under), the yardage sums too (rush + rec at 77.5) -- each a figure, its source "
       "and its model kind (no outright or tie: a half-point line has none) -- and a stat the sim gives him none "
       "of says so",
       d_any == (0.25, d_any[1], {"model": "nfl_week_hist"}) and "any line" in d_any[1] and d_less[0] == 0.5
       and d_less[2] == {"model": "nfl_week_hist"}
       and d_combo[0] == 0.5 and d_none[0] is None and "gives him no receptions" in d_none[1],
       str([d_any, d_less, d_combo, d_none]))
    ck("P8c a WHOLE-number line is priced as MODELED More / tie / Less off the same histogram (75: 2 of 8 worlds above "
       "75.5, 2 within (74.5, 75.5], 4 at or under 74.5); the figure the ledger keeps is P(More | not a tie) = 2/6, "
       "the record's (a tie is void), with the outright P(More) and P(tie) beside it and the source saying modeled",
       d_whole[0] == 0.3333 and d_whole[2] == {"p_outright": 0.25, "p_tie": 0.25, "model": "nfl_week_hist"}
       and "MODELED" in d_whole[1] and "not a calibrated real-world rate" in d_whole[1] and "if not a tie" in d_whole[1]
       and d_whole_less[0] == 0.6667 and d_whole_less[2]["p_outright"] == 0.5, str([d_whole, d_whole_less]))
    src = inspect.getsource(L._nfl_prob) + inspect.getsource(L._mlb_prob) + inspect.getsource(L._lol_prob)
    ck("P8b the figure is READ off the shared pieces (boardshare.get, the cached slate), never built: no board(), "
       "analyze_slate only cached_only, no _game_sim",
       "boardshare.get(" in src and ".board(" not in src and "cached_only=True" in src and "_game_sim(" not in src)

    # ---- D the any-line histograms (nfl_dfs_sim.stat_hist) ------------------------------------------------
    up = lambda x: math.nextafter(x, math.inf)     # noqa: E731
    dn = lambda x: math.nextafter(x, -math.inf)    # noqa: E731
    adv = [74.5, up(74.5), dn(74.5), -0.5, up(-0.5), dn(-0.5), 0.0, 1e-300, -1e-300, 3.0, 2.5, up(2.5), 120.25,
           -7.75, 0.4999999999999999, 0.5000000000000001, 250.5]
    h = nfl_dfs_sim.stat_hist(adv)
    lines = [m_ + 0.5 for m_ in range(-10, 260)]
    bad = [ln for ln in lines if nfl_dfs_sim.hist_over(h, len(adv), ln) != sum(1 for x in adv if x > ln) / len(adv)]
    # the lattice map itself far out, where a subtraction would round: x > m + 0.5 exactly when j(x) >= m + 1
    big = [1e15 + 0.5, up(1e15 + 0.5), dn(1e15 + 0.5), 2.0 ** 51 + 0.5]
    lat_bad = [(x, m_) for x in big for m_ in (int(x) - 2, int(x) - 1, int(x), int(x) + 1)
               if (nfl_dfs_sim._lattice(x) >= m_ + 1) != (x > m_ + 0.5)]
    ck("D1 a stat histogram gives P(stat > L) EXACTLY at every half-point line, on adversarial floats (values on a "
       "line, one ulp either side of it, signed zeros' neighbours, negatives), and the lattice map holds at 1e15 + 0.5 "
       "and 2^51 + 0.5 and their neighbours: comparisons only, no subtraction to round; a whole-number line is "
       "refused, an all-zero stat is no histogram",
       not bad and not lat_bad and nfl_dfs_sim.hist_over(h, len(adv), 3.0) is None
       and nfl_dfs_sim.stat_hist([0.0, 0.0]) is None and nfl_dfs_sim.hist_over(None, 4, 0.5) == 0.0,
       str(bad[:5]) + str(lat_bad[:3]))
    g = _game()
    random.seed(11)
    plain = nfl_dfs_sim.simulate_game(g, n=600)
    random.seed(11)
    both = nfl_dfs_sim.simulate_game(g, n=600, with_dists=True, with_components=True)
    random.seed(11)
    plain2 = nfl_dfs_sim.simulate_game(g, n=600, with_components=True)
    worst = []
    for row in both["players"]:
        dd = both["dists"].get(row["name"]) or {}
        comps = row["comps"]
        for k in nfl_dfs_sim.DIST_STATS + tuple(nfl_dfs_sim.DIST_COMBOS):
            xs = comps[k] if k in comps else [a + b2 for a, b2 in zip(*(comps[s] for s in nfl_dfs_sim.DIST_COMBOS[k]))]
            if not any(xs):
                if k in dd:
                    worst.append((row["name"], k, "zero stat kept"))
                continue
            lo, hi = math.floor(min(xs)) - 2, math.ceil(max(xs)) + 2
            for m_ in range(lo, hi):
                if nfl_dfs_sim.hist_over(dd.get(k), 600, m_ + 0.5) != sum(1 for x in xs if x > m_ + 0.5) / 600:
                    worst.append((row["name"], k, m_ + 0.5))
                    break
    ck("D2 on a simulated game every player's histogram (passing, rushing, receiving yards, receptions, and the "
       "rush + rec / pass + rush sums drawn world by world) equals the full worlds' count at every half-point line "
       "from below his minimum to above his maximum",
       not worst and len(both["dists"]) == 8 and "rush_rec_yd" in both["dists"]["A RB"], str(worst[:5]))
    props_ok = all(abs(100 * L._side_prob(nfl_dfs_sim.hist_over(
        both["dists"][p["player"]][{"pass yds": "pass_yd", "rush yds": "rush_yd", "rec yds": "rec_yd",
                                    "receptions": "rec"}[p["stat"]]], 600, p["line"]), "More", p["side"]) - p["prob"])
                   <= 0.05 + 1e-9 for p in both["props"])
    ck("D3 asking for the histograms changes nothing else: the same seed gives the same props, players and stacks "
       "with and without them (no draw consumed), a call without them carries no `dists` key, and every board prop's "
       "figure is the histogram's at that prop's line",
       plain["props"] == both["props"] and plain2["players"] == both["players"] and plain["stacks"] == both["stacks"]
       and "dists" not in plain and props_ok and both["props"])
    bsrc = inspect.getsource(nfl_dfs_sim.board)
    bbsrc = inspect.getsource(nfl_dfs_sim._build_board)
    ck("D4 only the PC builds them (VIGIL_PC_WORKER, set where pc_worker runs: never an extra pass in a web worker), "
       "into a piece of their own -- popped off the board before it is cached or shared, so /api/nfl/sim's JSON "
       "never carries bytes and the board is the board it was",
       'pc = _os.environ.get("VIGIL_PC_WORKER") == "1"' in bsrc
       and "val = _build_board(season, week, preseason=preseason, with_dists=pc)" in bsrc
       and 'dists = val.pop("_dists", None) if val else None' in bsrc
       and "boardshare.put(dists_name(season, week, preseason), dists)" in bsrc
       and bsrc.index('val.pop("_dists"') < bsrc.index("_cache[key] = (_time.time(), val)")
       and 'if with_dists:          # popped by board()' in bbsrc
       and nfl_dfs_sim.dists_name("2026", 13) == "nfl_sim_dists_2026_w13_0")
    import pickle
    size = len(pickle.dumps(both["dists"], protocol=4))
    ck("D5 the pieces are small: one game of eight players at 600 worlds pickles under 20 KB (the measured week: "
       "387 players, 1,609 player-stats, 92,008 uint16 bins, 210 KB, +1.8 s on a 6.7 s week, on the PC)", size < 20000, str(size))

    # ---- P9-P10 end to end on a scratch ledger -----------------------------------------------------------
    tmp = tempfile.mkdtemp(prefix="p6l-")
    saved_db, saved_ens = store.DB_PATH, L._ensured[0]
    store.DB_PATH, L._ensured[0] = os.path.join(tmp, "ledger.db"), False
    try:
        prices = {"Ja'Marr Chase": 0.6, "Josh Allen": 0.7}
        pricer = lambda sport, gd, p, historical=False, now=None: (  # noqa: E731
            (prices[p["player"]], "stub") if p["player"] in prices else (None, "no model figure"))
        a = L.add_entry(_good(), now=1_800_000_000, today=_TODAY, pricer=pricer)
        bb = L.add_entry(_good(stake=5, schedule="3/3=6", picks=[
            {"player": "Ja'Marr Chase", "stat": "rec", "line": 6.5, "side": "More"},
            {"player": "Josh Allen", "stat": "pass_td", "line": 1.5, "side": "More"},
            {"player": "Derrick Henry", "stat": "rush_yd", "line": 90.5, "side": "More"}]),
            now=1_800_000_100, today=_TODAY, pricer=pricer)
        cc = L.add_entry(_good(stake=2, schedule="2/2=3", picks=[
            {"player": "Josh Allen", "stat": "rush_yd", "line": 20.5, "side": "More"},
            {"player": "Saquon Barkley", "stat": "rush_yd", "line": 99.5, "side": "More"}]),
            now=1_800_000_150, today=_TODAY, pricer=pricer)
        sleeper = L.parse_sleeper([
            _sl("Ja'Marr", "Chase", "WR", gp=1, rec=6, rec_yd=80, h1_rec_yd=50),
            _sl("Josh", "Allen", "QB", gp=1, pass_yd=230, pass_td=2, pass_att=31),
            _sl("Saquon", "Barkley", "RB", gp=1, rush_yd=102, rush_att=20),
            _sl("Derrick", "Henry", "RB", gms_active=1, off_snp=0, st_snp=0)])
        calls = []
        stub = lambda sport, gd, budget: (calls.append((sport, gd)), sleeper)[1]  # noqa: E731
        early = L.grade_due(now=1_800_000_200, today=datetime.date(2026, 11, 30), boxes=stub)
        n = L.grade_due(now=1_800_000_300, today=datetime.date(2026, 12, 1), boxes=stub)
        ea, eb, ec = L.entry(a["id"]), L.entry(bb["id"]), L.entry(cc["id"])
        ck("P9 end to end: three entries priced at entry, nothing graded before the Tuesday, then one box read for "
           "the week: A 3/3 settles at 6x ($60 on $10); B's losing More on Chase is a loss (Sleeper's half split shows "
           "second-half yards, so no pardon), Henry's 0 snaps a void (dnp), and B settles at 0; C's losing More on "
           "Allen (no half split for him) waits in review, so C stays open and its pick counts nowhere yet",
           early == 0 and n == 7 and calls == [("nfl", "2026-11-29")]
           and [p["result"] for p in ea["picks"]] == ["hit", "hit", "hit"] and ea["payout"] == 60.0
           and [p["result"] for p in eb["picks"]] == ["miss", "hit", "void"] and eb["picks"][2]["void_cause"] == "dnp"
           and "rec +30" in eb["picks"][0]["note"] and eb["status"] == "settled" and eb["payout"] == 0.0
           and ec["picks"][0]["result"] == "review" and ec["picks"][0]["review"] == "pardon"
           and ec["picks"][0]["decisions"] == ["loss", "pardoned"] and "evidence" in ec["picks"][0]
           and ec["status"] == "open" and "waiting for your review" in (ec["why"] or ""),
           f"{early} {n} {[p['result'] for p in eb['picks']]} {[(p['result'], p['note']) for p in ec['picks']]}")
        allen_c = ec["picks"][0]["id"]
        wrong = None
        try:
            L.set_pick(allen_c, decision="met")
        except ValueError as ex:
            wrong = str(ex)
        pard = L.set_pick(allen_c, decision="pardoned", now=1_800_000_350)
        L.set_pick(allen_c, reset=True, now=1_800_000_360)
        again = L.grade_due(now=1_800_000_370, today=datetime.date(2026, 12, 1), boxes=stub)
        lost = L.set_pick(allen_c, decision="loss", now=1_800_000_380)
        ck("PD5 the owner's review: an answer that does not fit the review is refused; 'pardoned' voids the pick "
           "(cause pardon) and C, left with one non-void pick, is REFUNDED ($2 back, flagged refunded); re-graded it is "
           "back in review and open again; 'loss' settles C at 0 (1 of 2)",
           wrong and "does not answer this pick" in wrong and pard["picks"][0]["result"] == "void"
           and pard["picks"][0]["void_cause"] == "pardon" and pard["status"] == "settled" and pard["refunded"] == 1
           and pard["payout"] == 2.0 and pard["pnl"] == 0.0 and again == 0 and lost["refunded"] == 0
           and lost["picks"][0]["result"] == "miss" and lost["status"] == "settled" and lost["n_hit"] == 1
           and lost["payout"] == 0.0, f"{wrong} {pard['status']} {again} {lost['status']}")
        allen_a = ea["picks"][1]["id"]
        ov = L.set_pick(allen_a, void=True, now=1_800_000_400)
        typed = L.add_schedule_rows(a["id"], "2/2=3", now=1_800_000_500)
        back = L.set_pick(allen_a, reset=True, now=1_800_000_600)
        regraded = L.grade_due(now=1_800_000_700, today=datetime.date(2026, 12, 1), boxes=stub)
        by_hand = L.set_pick(eb["picks"][0]["id"], actual=7, now=1_800_000_800)
        bad = None
        try:
            L.set_pick(eb["picks"][0]["id"], actual="lots")
        except ValueError as ex:
            bad = str(ex)
        ck("P9b the owner's hand: a void reduces A to 2 live picks and WAITS for DraftKings' 2/2 figure (cause owner), "
           "the typed row settles it (credits, 3x), a reset sends the pick back to the auto-grader (6x again), a "
           "typed final stat grades a pick by hand (B's miss becomes a hit; B 2/2 live, no 2/2 row: waits) and a "
           "non-number is refused",
           ov["status"] == "awaiting_payout" and "2/2" in ov["why"] and ov["picks"][1]["void_cause"] == "owner"
           and typed["status"] == "settled" and typed["payout_x"] == 3.0 and typed["credits"] == 1
           and back["status"] == "open" and regraded == 1 and L.entry(a["id"])["payout_x"] == 6.0
           and by_hand["picks"][0]["result"] == "hit" and by_hand["picks"][0]["graded_by"] == "owner"
           and by_hand["status"] == "awaiting_payout" and bad == "the final stat must be a number",
           f"{ov['status']} {typed['status']} {back['status']} {regraded} {by_hand['status']} {bad}")
        rec = L.record()
        # priced and counted: A Chase .6 hit, A Allen .7 hit, B Chase .6 hit (by hand), B Allen .7 hit, C Allen .7 miss
        want_ll = (-math.log(0.6) * 2 - math.log(0.7) * 2 - math.log(0.3)) / 5
        want_br = (0.16 * 2 + 0.09 * 2 + 0.49) / 5
        cal = rec["calibration_all"]
        chase = next(h_ for h_ in rec["hit_rate"] if h_["stat"] == "Receiving yards")
        rush = next(h_ for h_ in rec["hit_rate"] if h_["stat"] == "Rushing yards")
        ra = rec["roi_all"]
        ck("P10 the record against a hand computation: hit rate by sport / stat / side (a void counts nowhere, small "
           "samples flagged), Vigil's mean figure, log loss and Brier on the priced picks only, paper ROI on SETTLED "
           "entries only (B waits for its payout row)",
           cal["n"] == 5 and abs(cal["log_loss"] - round(want_ll, 4)) < 1e-9 and abs(cal["brier"] - round(want_br, 4)) < 1e-9
           and cal["vigil_pct"] == 66.0 and cal["hit_pct"] == 80.0 and cal["flag"] == "small sample"
           and chase["n"] == 1 and chase["hits"] == 1 and rush["n"] == 3 and rush["voids"] == 1 and rush["hits"] == 2
           and ra["n"] == 2 and ra["staked"] == 12.0 and ra["returned"] == 60.0 and ra["pnl"] == 48.0
           and ra["roi_pct"] == 400.0 and rec["status"]["awaiting_payout"]["n"] == 1 and rec["in_review"] == {},
           f"{cal} {chase} {rush} {ra} {rec['status']}")
        res = {(r_["sport"], r_["side"]): r_ for r_ in rec["research"]}
        mo, le, al = res[("nfl", "More")], res[("nfl", "Less")], res[("all", "More")]
        ck("P10a the research split, by sport and side (and all sports): OUTRIGHT accuracy counts a void as not a hit "
           "(More: 5 of 7), accuracy CONDITIONAL on a non-void outcome leaves it out (5 of 6), and the void rate by "
           "cause (1 did-not-play of 7), each with its n and a 95% Wilson interval",
           mo["outright"]["k"] == 5 and mo["outright"]["n"] == 7 and mo["conditional"]["n"] == 6
           and mo["void"]["k"] == 1 and mo["void_by_cause"]["dnp"]["k"] == 1 and mo["void_by_cause"]["pardon"]["k"] == 0
           and le["outright"]["k"] == 1 and le["outright"]["n"] == 1 and al["outright"] == mo["outright"]
           and (mo["outright"]["pct"], mo["outright"]["lo"], mo["outright"]["hi"]) == L.wilson(5, 7)
           and L.wilson(5, 7) == (71.4, 35.9, 91.8) and L.wilson(0, 5)[1] == 0.0 and L.wilson(5, 5)[2] == 100.0
           and L.wilson(5, 5)[1] > 50 and mo["flag"] == "small sample", f"{mo} {le}")
        rsrc = inspect.getsource(L.record) + inspect.getsource(L._calib_row) + inspect.getsource(L._roi_row) \
            + inspect.getsource(L._research_row)
        lsrc = inspect.getsource(L.listing)
        ck("P10b the record path is SQL sums -- no fetchall anywhere in it, every figure a SUM/COUNT with GROUP BY, "
           "nothing in review or pending counted -- and the listing is a page (LIMIT, capped at 100)",
           "fetchall" not in rsrc and rsrc.count("SUM(") >= 20 and rsrc.count("GROUP BY") >= 6
           and rsrc.count("result NOT IN ('pending', 'review')") >= 2
           and "LIMIT ? OFFSET ?" in lsrc and "min(int(limit), 100)" in lsrc and "fetchall" not in lsrc)
        po = L.add_entry(_good(game_date="2026-11-24", stake=2, schedule="2/2=3", picks=[
            {"player": "Josh Allen", "stat": "pass_yd", "line": 244.5, "side": "More"},
            {"player": "Saquon Barkley", "stat": "rush_yd", "line": 89.5, "side": "More"}]),
            now=1_800_000_900, today=datetime.date(2026, 11, 23), pricer=pricer)
        why = "no regular-season NFL game on 2026-11-24 (test)"
        n_why = L.grade_due(now=1_800_001_000, today=datetime.date(2026, 12, 1),
                            boxes=lambda sport, gd, budget: {"_why": why} if gd == "2026-11-24" else sleeper)
        pw = L.entry(po["id"])
        fsrc = inspect.getsource(L._fetch_box)
        ck("P10c a date the weekly feed cannot grade (no regular-season game that day: current_week answers 18 for "
           "every playoff date) leaves its picks pending with the reason, never a grade",
           n_why == 0 and [p["result"] for p in pw["picks"]] == ["pending", "pending"]
           and all(p["note"] == why for p in pw["picks"]) and pw["status"] == "open"
           and "nfl_live.schedule(week, season, seasontype=2)" in fsrc and "_et_day(" in fsrc and '"_why"' in fsrc,
           f"{n_why} {[(p['result'], p['note']) for p in pw['picks']]}")
        L.delete_entry(po["id"])
        ok_del = L.delete_entry(bb["id"])
        ck("P10d a deleted entry takes its picks with it", ok_del and L.entry(bb["id"]) is None
           and L.record()["calibration_all"]["n"] == 3)

        # ---- P11 the routes ------------------------------------------------------------------------------
        import app as A
        c = A.app.test_client()
        # Switch the login on for this block with a throwaway test value. The module global is named off the
        # names _auth itself reads (the one beside APP_USER), which also pins that _auth is what gates them.
        gate = next(nm for nm in A._auth.__code__.co_names if nm.startswith("APP_") and nm != "APP_USER")
        saved_gate = getattr(A, gate)
        setattr(A, gate, "p6l-test")
        try:
            hdr = {"Authorization": "Basic " + base64.b64encode(f"{A.APP_USER}:p6l-test".encode()).decode()}
            anon = [c.get("/api/pick6/ledger").status_code, c.post("/api/pick6/ledger", json=_good()).status_code,
                    c.post("/api/pick6/ledger/grade").status_code, c.delete(f"/api/pick6/ledger/{a['id']}").status_code,
                    c.post("/api/pick6/ledger/pick/1", json={"void": True}).status_code]
            got = c.get("/api/pick6/ledger", headers=hdr)
            body = got.get_json() or {}
            bad_add = c.post("/api/pick6/ledger", json={"sport": "nfl", "picks": []}, headers=hdr)
            bad_pick = c.post("/api/pick6/ledger/pick/999999", json={"void": True}, headers=hdr)
            bad_rows = c.post(f"/api/pick6/ledger/{a['id']}/schedule", json={"text": "9/9=1"}, headers=hdr)
            bad_dec = c.post(f"/api/pick6/ledger/pick/{ea['picks'][0]['id']}", json={"decision": "pardoned"}, headers=hdr)
        finally:
            setattr(A, gate, saved_gate)
        auth_src = inspect.getsource(A._auth)
        ck("P11 every ledger route is behind the app's basic auth (401 without it; only /healthz and /robots.txt are "
           "open, unchanged), the read returns entries, record, sports, rules, the Pardon and the market kinds, and bad "
           "input is a 400 naming the field (a review answer to a pick not in review too) or a 404",
           anon == [401] * 5 and got.status_code == 200
           and {"entries", "record", "sports", "rules", "pardon", "kinds"} <= set(body)
           and set(body["pardon"]) == {"nfl", "nba", "wnba", "mlb", "nhl"}
           and bad_add.status_code == 400 and "game date" in (bad_add.get_json() or {}).get("error", "")
           and bad_pick.status_code == 404 and bad_rows.status_code == 400 and bad_dec.status_code == 400
           and 'request.path in ("/healthz", "/robots.txt")' in auth_src and "pick6" not in auth_src,
           f"{anon} {got.status_code} {bad_add.status_code} {bad_pick.status_code} {bad_rows.status_code} {bad_dec.status_code}")
    finally:
        store.DB_PATH, L._ensured[0] = saved_db, saved_ens

    # ---- P12 the screen -----------------------------------------------------------------------------------
    js = open(os.path.join(_ROOT, "static", "pick6log.js"), encoding="utf-8").read()
    html = open(os.path.join(_ROOT, "templates", "index.html"), encoding="utf-8").read()
    appjs = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    inline = [h_ for h_ in ("onclick=", "onchange=", "oninput=", "onsubmit=") if h_ in js]
    raw = re.findall(r"\$\{(?!_p6lEsc\()[^}]*\.(?:player|stat_label|note|model_src|entry_type|why|text|source|label|"
                     r"stat|bin|evidence|basis|review)\}", js)
    box_ = html[html.index('<section id="p6LedgerBox"'):]
    box_ = box_[:box_.index("</section>")]
    p6views = [html[html.index(f'<div id="tab-{pg}"'):html.index(f"<!-- /tab-{pg} -->")] for pg in ("nfl", "nba")]
    p6views = [v[v.index('<div class="view hidden" data-view="pick6">'):] for v in p6views]
    ck("P12 the card has no inline handlers, escapes every name and server string it draws (no raw ${x.player}, "
       "${p.evidence} and the like), offers the review answers and a market kind for a hand-typed stat, prints a tie "
       "as void, is mounted in the Pick 6 view of both the NFL and the NBA page, loads after the page script, opens its intro "
       "as a p.sub, and times are Mountain",
       not inline and not raw and js.count("_p6lEsc(") >= 40 and 'id="p6LedgerBox" class="card p6l"' in box_
       and 'data-p6l-decide="${p.id}"' in js and '{ decision: ds.p6lD }' in js and 'data-p6l-f="kind"' in js
       and '"tie (void)"' in js and "Outright counts every decided pick and a void as NOT a hit" in js
       and '<p class="sub">' in box_
       and all('<div class="mount" data-mount="p6ledger"></div>' in v[:v.index("</div>\n    </div>") + 6] for v in p6views)
       and '<script src="/static/pick6log.js?v={{ v }}"></script>' in html
       and html.index("/static/app.js?v=") < html.index("/static/pick6log.js?v=")
       and '_mountShared("p6LedgerBox", page, "pick6", "p6ledger");' in appjs
       and appjs.count('_mountP6Ledger("nfl")') == 1 and appjs.count('_mountP6Ledger("nba")') == 1
       and js.count('"America/Denver"') == 2 and "addEventListener(\"click\", _p6lOnClick)" in js,
       f"inline={inline} raw={raw[:5]}")
    css = open(os.path.join(_ROOT, "static", "style.css"), encoding="utf-8").read()
    ck("P12b at phone width: the form's fields wrap (auto-fit grid, wrapping pick rows), the record's tables scroll "
       "inside their own box, never the page",
       ".p6l-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));" in css
       and ".p6l-pick { display: flex; flex-wrap: wrap;" in css and ".p6l-scroll { overflow-x: auto; max-width: 100%;" in css)

    # ---- P13 the rules and the background owner -----------------------------------------------------------
    rules = {r["id"]: r for r in L.RULES}
    rec_src = open(os.path.join(_ROOT, "mlb_recorder.py"), encoding="utf-8").read()
    stated = ("played", "special", "tie")
    ck("P13 the card's rules are the grader's: participation, the specialized-stat exception and the tie are "
       "'stated by DraftKings, confirmed by the owner 2026-11-27' citing the rules pages, the Pardon 'stated by "
       "DraftKings, read by the owner' citing the Pardon Policy, nothing left UNVERIFIED; every rule has a basis; the "
       "background owner grades an hour at a time, ledgered on failure",
       set(rules) == {"played", "special", "tie", "pardon", "missing", "payout", "picks", "timing", "model"}
       and all(rules[k]["basis"].startswith("stated by DraftKings, confirmed by the owner 2026-11-27") for k in stated)
       and all("pick6-rules-and-scoring-n" in rules[k]["source"] for k in stated)
       and rules["pardon"]["basis"] == "stated by DraftKings, read by the owner 2026-11-27"
       and "pardon-policy" in rules["pardon"]["source"] and "VOID" in rules["tie"]["text"]
       and all(r.get("basis") and r["verified"] for r in L.RULES) and "UNVERIFIED" not in str(L.RULES)
       and "one snap" in rules["played"]["text"] and "one second" in rules["played"]["text"]
       and "pick6_ledger.tick()" in rec_src and 'errlog.note("MREC-pick6", _e)' in rec_src
       and L._GRADE_EVERY_S == 3600)
    ck("P13b the Pardon's rules are data beside the code that reads them: the five sports the policy names, the "
       "NFL's offensive positions, MLB's batting block only, and the market kinds with their requirements (only "
       "'full' pardonable; the five specialized ones checked, each to its sport; 'event'/'part' carry none)",
       set(L.PARDON) == {"nfl", "nba", "wnba", "mlb", "nhl"} and L.PARDON["nfl"]["eligible"] == ("QB", "RB", "WR", "TE", "FB")
       and L.PARDON["mlb"]["blocks"] == ("bat",)
       and set(L.KINDS) == {"full", "nba_q1", "nba_first", "nba_first_2h", "mlb_first", "mlb_k_race", "event", "part"}
       and set(L._CHECKED_KINDS) == {k for k, v in L.KINDS.items() if v["sports"]}
       and L.KINDS["event"]["req"] is None and L.KINDS["part"]["req"] is None
       and "starts the second half" in L.KINDS["nba_first_2h"]["req"] and "three strikeouts" in L.KINDS["mlb_k_race"]["req"]
       and "exactly one plate appearance" in L.PARDON["mlb"]["exit"] and "goalies" in L.PARDON["nhl"]["excluded"])
    _run_v3(ck)
    _run_v4(ck)


def _mlb_pl(name, order=None, bat=None, pit=None):
    d = {"person": {"fullName": name}, "stats": {"batting": bat or {}, "pitching": pit or {}}}
    if order is not None:
        d["battingOrder"] = order
    return d


def _run_v3(ck):
    """The owner's 2026-11-27 additions: refunds under two non-void picks, the specialized participation
    tables (NBA and MLB), and whole-number lines as modeled More / tie / Less."""
    import pick6_ledger as L
    import nfl_dfs_sim
    import store

    # ---- K the specialized market kinds ------------------------------------------------------------------
    def refused(d, needle):
        try:
            L.validate(d, today=_TODAY)
        except ValueError as e:
            return needle in str(e)
        return False
    base = {"sport": "mlb", "game_date": "2026-11-29", "stake": 5, "schedule": "2/2=3"}
    ok = L.validate(dict(base, picks=[
        {"player": "Gerrit Cole vs Tarik Skubal", "stat": "custom", "stat_label": "Strikeout race", "line": 0.5,
         "side": "More", "kind": "mlb_k_race"},
        {"player": "Aaron Judge", "stat": "custom", "stat_label": "First home run", "line": 0.5, "side": "More",
         "kind": "mlb_first"}]), today=_TODAY)
    ck("K1 a hand-typed stat takes a specialized market kind for its own sport only (NBA kinds on an MLB entry are "
       "refused, naming the sport), and a strikeout race must name both pitchers 'A vs B'",
       [p["kind"] for p in ok["picks"]] == ["mlb_k_race", "mlb_first"]
       and refused(dict(base, picks=[{"player": "A", "stat": "custom", "stat_label": "Q1 points", "line": 4.5,
                                      "side": "More", "kind": "nba_q1"},
                                     {"player": "B", "stat": "hit", "line": 0.5, "side": "More"}]), "is NBA only")
       and refused(dict(base, picks=[{"player": "Gerrit Cole", "stat": "custom", "stat_label": "K race", "line": 0.5,
                                      "side": "More", "kind": "mlb_k_race"},
                                     {"player": "B", "stat": "hit", "line": 0.5, "side": "More"}]), "'A vs B'"))
    pbp = _nba_summary([(1, 301, "Starter One", False, True, 30, 10, 2, 2, 0),
                        (1, 302, "Bench Early", False, False, 8, 2, 1, 0, 0),
                        (1, 303, "Bench Late", False, False, 6, 2, 0, 0, 0),
                        (1, 304, "Swap Only", False, False, 0, 0, 0, 0, 0),
                        (1, 306, "Starter Three", False, True, 30, 8, 3, 1, 0),
                        (1, 307, "Starter Four", False, True, 30, 8, 3, 1, 0),
                        (1, 308, "Starter Five", False, True, 30, 8, 3, 1, 0),
                        (1, 309, "Starter Six", False, True, 30, 8, 3, 1, 0),
                        (2, 305, "Away Guy", False, False, 20, 6, 2, 2, 0)],
                       plays=[(1, "9:00", "Substitution", [302, 306], False),
                              (1, "6:00", "Substitution", [304, 307], False),
                              (1, "6:00", "Substitution", [307, 304], False),
                              (2, "10:00", "Substitution", [303, 308], False),
                              (3, "11:00", "Jump Shot", [301], True),
                              (3, "8:00", "Substitution", [303, 301], False)])
    nb = L.parse_nba_summary(pbp)

    def kind_of(box, sport, player, kind):
        return L.check_kind(box, {"sport": sport, "player": player, "kind": kind})
    q = {n: kind_of(nb, "nba", n, "nba_q1")[0] for n in ("Starter One", "Bench Early", "Bench Late", "Swap Only")}
    f = {n: kind_of(nb, "nba", n, "nba_first")[0] for n in ("Starter One", "Bench Early", "Away Guy")}
    h2 = {n: kind_of(nb, "nba", n, "nba_first_2h")[0] for n in ("Starter One", "Bench Late", "Bench Early")}
    ck("K2 NBA, off ESPN's starter flags (trusted only where a team lists five) and play-by-play: first-quarter "
       "markets -- a starter or a first-quarter entry with time is met, a bench player with no first-quarter record "
       "is not met (void), an in-and-out at one dead ball is review; game-first markets -- the starter flag decides, "
       "a team without five flagged starters is review; second-half first scorer -- on the floor before any "
       "third-quarter entry started it, a third-quarter entry did not, no third-quarter record is review",
       q == {"Starter One": "met", "Bench Early": "met", "Bench Late": "not_met", "Swap Only": "unknown"}
       and f == {"Starter One": "met", "Bench Early": "not_met", "Away Guy": "unknown"}
       and h2 == {"Starter One": "met", "Bench Late": "not_met", "Bench Early": "unknown"}, f"{q} {f} {h2}")
    mb = L.parse_mlb_box({"teams": {
        "home": {"players": {
            "a": _mlb_pl("Aaron Judge", "200", {"plateAppearances": 4, "homeRuns": 1}),
            "b": _mlb_pl("Pinch Hitter", "201", {"plateAppearances": 1}),
            "c": _mlb_pl("Lineup Scratch", "300", {"plateAppearances": 0}),
            "d": _mlb_pl("Bench Guy"),
            "e": _mlb_pl("Gerrit Cole", None, None, {"gamesStarted": 1, "strikeOuts": 2, "numberOfPitches": 80}),
            "f": _mlb_pl("Reliever", None, None, {"gamesStarted": 0, "strikeOuts": 4, "numberOfPitches": 30})}},
        "away": {"players": {
            "g": _mlb_pl("Tarik Skubal", None, None, {"gamesStarted": 1, "strikeOuts": 7, "numberOfPitches": 95}),
            "h": _mlb_pl("Soft Tosser", None, None, {"gamesStarted": 1, "strikeOuts": 1, "numberOfPitches": 70}),
            "i": _mlb_pl("Old Feed Arm", None, None, {"strikeOuts": 5, "numberOfPitches": 60})}}}})
    mf = {n: kind_of(mb, "mlb", n, "mlb_first")[0] for n in ("Aaron Judge", "Pinch Hitter", "Lineup Scratch",
                                                             "Bench Guy")}
    nolist = L.parse_mlb_box({"teams": {"home": {"players": {"a": _mlb_pl("No Order", None, {"plateAppearances": 3})}}}})
    kr = {pair: kind_of(mb, "mlb", pair, "mlb_k_race")[0] for pair in (
        "Gerrit Cole vs Tarik Skubal", "Gerrit Cole vs Reliever", "Gerrit Cole vs Soft Tosser",
        "Gerrit Cole vs Old Feed Arm", "Gerrit Cole vs Nobody")}
    ck("K3 MLB, off statsapi: first-event markets need the starting lineup (battingOrder N00) AND a plate appearance "
       "-- a starter with 4 PA is met, a substitute (201) or a starter with 0 PA is not, a player with no batting "
       "order is not where the feed carries it and review where it carries none; the strikeout race needs both "
       "pitchers to start (gamesStarted) and one to reach three strikeouts -- a reliever or neither reaching three "
       "voids it, a start the feed does not record or a pitcher not found is review",
       mf == {"Aaron Judge": "met", "Pinch Hitter": "not_met", "Lineup Scratch": "not_met", "Bench Guy": "not_met"}
       and kind_of(nolist, "mlb", "No Order", "mlb_first")[0] == "unknown"
       and kr == {"Gerrit Cole vs Tarik Skubal": "met", "Gerrit Cole vs Reliever": "not_met",
                  "Gerrit Cole vs Soft Tosser": "not_met", "Gerrit Cole vs Old Feed Arm": "unknown",
                  "Gerrit Cole vs Nobody": "unknown"}, f"{mf} {kr}")

    # ---- W whole-number lines ------------------------------------------------------------------------------
    up = lambda x: math.nextafter(x, math.inf)     # noqa: E731
    dn = lambda x: math.nextafter(x, -math.inf)    # noqa: E731
    xs = [74.5, up(74.5), dn(74.5), 75.0, 75.5, up(75.5), 0.0, 1e-300, -0.5, up(-0.5), 3.0, 2.5, 120.25, -7.75]
    h = nfl_dfs_sim.stat_hist(xs)
    bad = []
    for L_ in range(-10, 130):
        got = nfl_dfs_sim.hist_mtl(h, len(xs), L_)
        want = (sum(1 for x in xs if x > L_ + 0.5), sum(1 for x in xs if L_ - 0.5 < x <= L_ + 0.5),
                sum(1 for x in xs if x <= L_ - 0.5))
        if got["counts"] != want or sum(got["counts"]) != len(xs) or got["more"] + got["tie"] + got["less"] != 1.0 \
                and abs(got["more"] + got["tie"] + got["less"] - 1.0) > 1e-12:
            bad.append((L_, got["counts"], want))
    half_same = all(nfl_dfs_sim.hist_mtl(h, len(xs), L_ + 0.5) is None
                    and nfl_dfs_sim.hist_over(h, len(xs), L_ + 0.5) == sum(1 for x in xs if x > L_ + 0.5) / len(xs)
                    for L_ in range(-10, 130))
    zero = [nfl_dfs_sim.hist_mtl(None, 4, L_)["counts"] for L_ in (-1, 0, 2)]
    ck("W1 a whole-number line's MODELED More / tie / Less: counts above L + 0.5, in (L - 0.5, L + 0.5], at or under "
       "L - 0.5, equal to the worlds' own counts at every L on adversarial floats, summing to n exactly; the "
       "half-point path is unchanged (no tie, the exact count); an all-zero stat ties 0 and sits under every line above",
       not bad and half_same and zero == [(4, 0, 0), (0, 4, 0), (0, 0, 4)], str(bad[:4]))
    random.seed(5)
    sim = nfl_dfs_sim.simulate_game(_game(("C", "D")), n=500, with_dists=True, with_components=True)
    wbad = []
    for row in sim["players"]:
        for k in nfl_dfs_sim.DIST_STATS:
            vals = row["comps"][k]
            if not any(vals) or k not in sim["dists"].get(row["name"], {}):
                continue
            ints = sum(1 for v in vals if float(v).is_integer())
            for L_ in range(int(min(vals)) - 1, int(max(vals)) + 2):
                c = nfl_dfs_sim.hist_mtl(sim["dists"][row["name"]][k], 500, L_)["counts"]
                if c != (sum(1 for v in vals if v > L_ + 0.5), sum(1 for v in vals if L_ - 0.5 < v <= L_ + 0.5),
                         sum(1 for v in vals if v <= L_ - 0.5)):
                    wbad.append((row["name"], k, L_))
                    break
            if ints > len(vals) // 10:
                wbad.append((row["name"], k, "integer-valued draws"))
    ck("W2 on a simulated game every player's More / tie / Less at every whole line equals the full worlds' counts, "
       "and the week board's yards and receptions are CONTINUOUS draws (almost none integer-valued), so a modeled tie "
       "is the mass within half a unit of the line -- a convention, not a simulated event",
       not wbad and "_build_board(season, week, preseason=preseason, with_dists=pc)" in inspect.getsource(nfl_dfs_sim.board)
       and "discrete" not in inspect.getsource(nfl_dfs_sim._build_board), str(wbad[:4]))

    # ---- R refunds, and the whole-line figure through the ledger ------------------------------------------
    tmp = tempfile.mkdtemp(prefix="p6l3-")
    saved_db, saved_ens = store.DB_PATH, L._ensured[0]
    store.DB_PATH, L._ensured[0] = os.path.join(tmp, "ledger.db"), False
    try:
        whole = lambda sport, gd, p, historical=False, now=None: (  # noqa: E731
            (None, "custom") if p["stat"] == "custom" else
            (0.4, "stub whole line", {"p_outright": 0.36, "p_tie": 0.1}) if p["line"] == 75 else (0.7, "stub"))
        e1 = L.add_entry({"sport": "nfl", "game_date": "2026-11-29", "stake": 4, "schedule": "2/2=3", "picks": [
            {"player": "Ja'Marr Chase", "stat": "rec_yd", "line": 75, "side": "More"},
            {"player": "Josh Allen", "stat": "pass_yd", "line": 244.5, "side": "More"}]},
            now=1_800_000_000, today=_TODAY, pricer=whole)
        box = L.parse_sleeper([_sl("Ja'Marr", "Chase", "WR", gp=1, rec_yd=75, rec=6),
                               _sl("Josh", "Allen", "QB", gp=1, pass_yd=260, pass_att=30)])
        L.grade_due(now=1_800_000_100, today=datetime.date(2026, 12, 1), boxes=lambda s, g, b: box)
        g1 = L.entry(e1["id"])
        calls = []
        mbox = L.parse_mlb_box({"teams": {"home": {"players": {
            "a": _mlb_pl("Aaron Judge", "200", {"plateAppearances": 4, "homeRuns": 1, "hits": 2}),
            "b": _mlb_pl("Pinch Hitter", "201", {"plateAppearances": 1, "hits": 0})}}}})
        e2 = L.add_entry({"sport": "mlb", "game_date": "2026-09-20", "stake": 3, "schedule": "2/2=3", "picks": [
            {"player": "Aaron Judge", "stat": "custom", "stat_label": "First home run", "line": 0.5, "side": "More",
             "kind": "mlb_first"},
            {"player": "Pinch Hitter", "stat": "custom", "stat_label": "First hit", "line": 0.5, "side": "More",
             "kind": "mlb_first"}]}, now=1_800_000_000, today=datetime.date(2026, 9, 19), pricer=whole)
        mstub = lambda s, g, b: (calls.append(g), mbox)[1]  # noqa: E731
        L.grade_due(now=1_800_000_200, today=datetime.date(2026, 9, 25), boxes=mstub)
        L.grade_due(now=1_800_000_300, today=datetime.date(2026, 9, 25), boxes=mstub)
        g2 = L.entry(e2["id"])
        typed = L.set_pick(g2["picks"][0]["id"], actual=1, now=1_800_000_400)
        rec = L.record()
        ck("R1 an entry left with one non-void pick is REFUNDED: Chase's whole-line 75 is a tie (void) and the entry, "
           "Allen's hit beside it, settles at the stake ($4 back, P/L 0, flagged refunded with the reason) and counts "
           "in the paper ROI as a push",
           g1["picks"][0]["result"] == "tie" and g1["status"] == "settled" and g1["refunded"] == 1
           and g1["payout"] == 4.0 and g1["pnl"] == 0.0 and "refunded" in g1["why"]
           and rec["roi_all"]["n"] == 2 and rec["roi_all"]["pnl"] == 0.0, f"{g1['status']} {g1['why']} {rec['roi_all']}")
        ck("R2 a hand-typed specialized pick is checked from the box once: Judge (starting lineup, 4 PA) is 'requirement "
           "met: type the outcome' with the evidence kept, the substitute's first-hit pick is VOID (cause dnp); the box "
           "is read once (a met pick is not re-read); the owner's typed 1 grades Judge's pick, and the entry -- one "
           "non-void pick -- is refunded",
           g2["picks"][0]["result"] == "pending" and "requirement met" in g2["picks"][0]["note"]
           and "batting_order 200" in (g2["picks"][0]["evidence"] or "")
           and g2["picks"][1]["result"] == "void" and g2["picks"][1]["void_cause"] == "dnp"
           and calls == ["2026-09-20"] and typed["picks"][0]["result"] == "hit" and typed["refunded"] == 1,
           f"{[(p['result'], p['note']) for p in g2['picks']]} {calls} {typed['status']}")
        ck("R3 the whole-line figure reaches the ledger: the pick keeps P(More | not a tie) as its figure (the record "
           "scores it only off a non-void outcome) and the modeled outright P(More) and P(tie) beside it",
           e1["picks"][0]["p_model"] == 0.4 and e1["picks"][0]["p_outright"] == 0.36 and e1["picks"][0]["p_tie"] == 0.1
           and e1["picks"][1]["p_tie"] is None and rec["calibration_all"]["n"] == 1, str(e1["picks"][0]))
    finally:
        store.DB_PATH, L._ensured[0] = saved_db, saved_ens
    js = open(os.path.join(_ROOT, "static", "pick6log.js"), encoding="utf-8").read()
    ck("R4 the card says it: a refunded entry reads 'refunded · stake back (cash or credits not stated)', a whole-line "
       "figure reads 'if not a tie' with the outright and tie and 'modeled', and the market kinds offered are the "
       "entry's sport's",
       "refunded · stake back (cash or credits not stated)" in js and "if not a tie" in js and "by the rounding convention; modeled)" in js
       and "k.sports.includes(dr.sport)" in js)


def _run_v4(ck):
    """2026-11-27, after the integer-stats study: every pick keeps WHICH model gave Vigil's figure, and every
    surface that shows a week-board probability says the board is measured overconfident -- labels only."""
    import json
    import sqlite3
    import boardshare
    import nfl_dfs_sim
    import nfl_game_sim
    import pick6_ledger as L
    import store

    # ---- P14 the model kind, per pick, and the figures themselves unchanged ------------------------------
    saved = (boardshare.get, nfl_game_sim.current_week)
    board = {"props": [{"player": "Ja'Marr Chase", "stat": "rec yds", "line": 74.5, "side": "More", "prob": 61.0}]}
    xs = [60.2, 74.5, 74.6, 80.0, 91.3, 70.0, 75.1, 74.4]
    h = nfl_dfs_sim.stat_hist(xs)
    pieces = {"dists": (None, None)}
    boardshare.get = lambda name, max_age: ((board, 600) if name.startswith("nfl_sim_board_")
                                            else pieces["dists"] if name.startswith("nfl_sim_dists_") else (None, None))
    nfl_game_sim.current_week = lambda preseason=False, day=None: 13
    try:
        pk = lambda **kw: dict({"player": "JaMarr Chase", "stat": "rec_yd", "stat_label": "Receiving yards",  # noqa: E731
                                "line": 74.5, "side": "More"}, **kw)
        lean = L.model_prob("nfl", "2026-11-29", pk())
        pieces["dists"] = ({"n": len(xs), "dists": {"Ja'Marr Chase": {"rec_yd": h}}}, 300)
        half = L.model_prob("nfl", "2026-11-29", pk(line=79.5))
        whole = L.model_prob("nfl", "2026-11-29", pk(line=75))
    finally:
        boardshare.get, nfl_game_sim.current_week = saved
    mt = nfl_dfs_sim.hist_mtl(h, len(xs), 75)
    ck("P14 every priced pick names the model that gave its figure -- the week board's histograms (any line) or its "
       "own Pick 6 lean line, both the CONTINUOUS week board; the baseball sheet; the LoL board -- and the figure "
       "itself is the board's, untouched: the lean is its prob / 100, a half line the histogram's own count "
       "(hist_over), a whole line More / (1 - tie) off hist_mtl",
       lean[0] == 0.61 and lean[2] == {"model": "nfl_week_lean"}
       and half[0] == round(nfl_dfs_sim.hist_over(h, len(xs), 79.5), 4) and half[2]["model"] == "nfl_week_hist"
       and whole[0] == round(mt["more"] / (1 - mt["tie"]), 4) and whole[2]["model"] == "nfl_week_hist"
       and set(L.MODEL_KINDS) == {"nfl_week_hist", "nfl_week_lean", "mlb_sheet", "lol_board", "nba_matchup"}
       and all(k in L.MODEL_KINDS for k, _ in L._KIND_PREFIX)
       and '{"model": "mlb_sheet"}' in inspect.getsource(L._mlb_prob)
       and '{"model": "lol_board"}' in inspect.getsource(L._lol_prob),
       str([lean, half, whole]))

    tmp = tempfile.mkdtemp(prefix="p6l4-")
    saved_db, saved_ens = store.DB_PATH, L._ensured[0]
    try:
        # an OLD table (no model_kind column), its picks priced by each board, then the migration
        store.DB_PATH, L._ensured[0] = os.path.join(tmp, "old.db"), False
        with sqlite3.connect(store.DB_PATH) as c:
            c.execute("""CREATE TABLE pick6_picks (id INTEGER PRIMARY KEY AUTOINCREMENT, entry_id INTEGER NOT NULL,
                         idx INTEGER NOT NULL, sport TEXT NOT NULL, player TEXT NOT NULL, stat TEXT NOT NULL,
                         stat_label TEXT NOT NULL, line REAL NOT NULL, side TEXT NOT NULL, p_model REAL,
                         model_src TEXT, result TEXT DEFAULT 'pending')""")
            olds = [(0.25, "NFL week sim, week 13, 8 worlds, 5 min old, any line"),
                    (0.61, "NFL Pick 6 board, week 13, 10 min old"), (0.55, "baseball Pick 6 sheet, NYY @ BOS"),
                    (0.58, "LoL Pick 6 board, 3 min old"), (None, "Vigil has no NBA Pick 6 model"),
                    (None, "NFL Pick 6 board missing: a text that merely starts alike, with no figure")]
            for i, (p, src) in enumerate(olds):
                c.execute("INSERT INTO pick6_picks (entry_id, idx, sport, player, stat, stat_label, line, side, "
                          "p_model, model_src) VALUES (1, ?, 'nfl', 'X', 'rec_yd', 'Receiving yards', 74.5, 'More', ?, ?)",
                          (i, p, src))
        L._ensure()
        with sqlite3.connect(store.DB_PATH) as c:
            back = [r[0] for r in c.execute("SELECT model_kind FROM pick6_picks ORDER BY idx")]
            figs = [r[0] for r in c.execute("SELECT p_model FROM pick6_picks ORDER BY idx")]
        # a new ledger: the kind stored at entry, the caveat beside every week-board figure only
        store.DB_PATH, L._ensured[0] = os.path.join(tmp, "new.db"), False
        kinds = {"Ja'Marr Chase": (0.6, "NFL week sim, week 13, any line", {"model": "nfl_week_hist"}),
                 "Josh Allen": (0.7, "NFL Pick 6 board, week 13", {"model": "nfl_week_lean"})}
        pricer = lambda sport, gd, p, historical=False, now=None: kinds.get(p["player"], (None, "no model figure"))  # noqa: E731
        e = L.add_entry({"sport": "nfl", "game_date": "2026-11-29", "stake": 5, "schedule": "3/3=5", "picks": [
            {"player": "Ja'Marr Chase", "stat": "rec_yd", "line": 74.5, "side": "More"},
            {"player": "Josh Allen", "stat": "pass_yd", "line": 244.5, "side": "More"},
            {"player": "Derrick Henry", "stat": "rush_yd", "line": 80.5, "side": "Less"}]},
            now=1_800_000_000, today=_TODAY, pricer=pricer)
        ps = e["picks"]
    finally:
        store.DB_PATH, L._ensured[0] = saved_db, saved_ens
    ck("P14b the kind is STORED on each pick (a pick with no figure keeps none), the listing says the week board's "
       "caveat beside its figures and only there, and a ledger made before the column reads each old pick's kind "
       "back from its source text exactly (no figure, no kind; no figure moved)",
       [p["model_kind"] for p in ps] == ["nfl_week_hist", "nfl_week_lean", None]
       and [p["p_model"] for p in ps] == [0.6, 0.7, None]
       and ps[0]["model_caveat"] == L.WEEK_BOARD_CAVEAT and ps[1]["model_caveat"] == L.WEEK_BOARD_CAVEAT
       and ps[2]["model_caveat"] is None
       and back == ["nfl_week_hist", "nfl_week_lean", "mlb_sheet", "lol_board", None, None]
       and figs == [p for p, _ in olds], str([back, [(p["model_kind"], p["model_caveat"] is not None) for p in ps]]))

    # ---- P15 the wording, held to the measurement that produced it ---------------------------------------
    ev = json.load(open(os.path.join(_ROOT, "research", "data", "nfl_discrete_alloc_eval.json")))
    sp = {s: ev["moments"][s]["spread"]["legacy"]["realized_over_model"] for s in ("rec", "rec_yd", "rush_yd", "pass_yd")}
    cd = ev["card"]
    appjs = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    js = open(os.path.join(_ROOT, "static", "pick6log.js"), encoding="utf-8").read()
    hsrc = open(os.path.join(_ROOT, "research", "nfl_discrete_alloc_eval.py"), encoding="utf-8").read()
    ssrc = open(os.path.join(_ROOT, "nfl_dfs_sim.py"), encoding="utf-8").read()
    m_prop = re.search(r'const NFL_WEEK_PROP_CAVEAT = "([^"]*)";', appjs)
    m_card = re.search(r'const NFL_WEEK_CARD_CAVEAT = "([^"]*)";', appjs)
    wc = L.WEEK_BOARD_CAVEAT
    lo3, hi3 = min(sp["rec"], sp["rec_yd"], sp["rush_yd"]), max(sp["rec"], sp["rec_yd"], sp["rush_yd"])
    card_txt = m_card.group(1) if m_card else ""
    fn = appjs[appjs.index("function _nflWeekCaveat("):appjs.index("function renderNFLSim()")]
    model_rule = next(r["text"] for r in L.RULES if r["id"] == "model")
    ck("P15 the week board is said to be measured overconfident wherever its probabilities show -- the Pick 6 view, "
       "the ledger's NFL picks and its rules (one text, the ledger's and the page's equal), the Sim and Best ball "
       "cards (their OWN floor / ceiling / boom, measured as the card computes them) -- every figure in the words "
       "the committed evaluation's, beside its definition; escaped, muted, no inline handler",
       m_prop is not None and m_prop.group(1) == wc and "measured overconfident" in wc
       and f"{lo3:.1f}-{hi3:.1f}x" in wc and f"passing yards {sp['pass_yd']}x" in wc
       and f"against {ev['meta']['games']} real 2025-26 games" in wc
       and "research/reports/nfl_discrete_alloc.md" in wc and wc in model_rule
       and f"{100 * cd['actual_below_floor']:.1f}% of real DraftKings scores fell under its floor" in card_txt
       and f"{100 * cd['actual_above_ceiling']:.1f}% over its ceiling" in card_txt
       and f"came {cd['boom_obs_pct']:.1f}% of the time against {cd['boom_pred_pct']:.1f}% shown" in card_txt
       and f"against {ev['meta']['games']} real 2025-26 games" in card_txt
       # the meaning: the card figures ARE the board's floor (10th pct), ceiling (90th) and boom (1.5 x proj)
       and "floor = 10th and ceiling = 90th percentile" in cd["definition"]
       and '"card": {"floor": r["floor"], "ceiling": r["ceiling"], "boom_pct": r["boom_pct"]' in hsrc
       and '"floor": round(pct(arr, 0.10), 1)' in ssrc and '"ceiling": round(pct(arr, 0.90), 1)' in ssrc
       and "boom = proj * 1.5" in ssrc and 'card["boom_obs"] += int(act["dk"] >= 1.5 * cd["proj"])' in hsrc
       and "escapeHtml(text)" in fn and "var(--muted)" in fn and not re.search(r"\son[a-z]+=", fn)
       and appjs.count("_nflWeekCaveat(NFL_WEEK_CARD_CAVEAT)") == 2 and appjs.count("_nflWeekCaveat(NFL_WEEK_PROP_CAVEAT)") == 1
       and "${p.model_caveat ? `<div class=\"small p6l-muted\">${_p6lEsc(p.model_caveat)}</div>` : \"\"}" in js,
       f"prop={m_prop is not None and m_prop.group(1) == wc} card={card_txt[:80]}")

    # ---- P16 no number moved: the views print exactly what they printed ----------------------------------
    sims = appjs[appjs.index("function renderNFLSimCards("):appjs.index("async function loadNFL()")]
    ck("P16 labels only: the Sim cards still print proj / floor / ceil / boom as the board sends them, Best ball its "
       "ceiling and boom, the Pick 6 view its lean %, and the ledger Vigil's figure -- the same template text, "
       "nothing rescaled or rounded (and the board itself is pinned byte for byte by DA4)",
       all(t in sims for t in ("proj <b>${p.proj_pts}</b>", "floor ${p.floor}", "ceil <b class=\"ev pos\">${p.ceiling}</b>",
                               "boom ${p.boom_pct}%", "<b class=\"ev pos\">${p.ceiling}</b></span>",
                               "<span class=\"fr-num\">${p.boom_pct}%</span>", "<b>${p.prob}%</b>"))
       and "Vigil <b>${_p6lPct(p.p_model)}%</b>" in js)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
