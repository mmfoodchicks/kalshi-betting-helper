"""Guards for the NFL rematch join (2026-12-04). A Kalshi game was matched by its TEAM PAIR alone
(kalshi_nfl.game_prices, nfl_game_sim._suffix_for, nfl_matchup's board and game lines): the predlog row for
KXNFLGAME-26NOV29TENJAC (both sides) was written 2026-11-19 16:33 UTC with event_ts 2026-11-15 18:00 -- the
kickoff of the FIRST meeting of the two clubs, four days after it was played. The week-11 board, rebuilt after
that game had settled out of the index, found the 11-29 rematch by its pair and logged the played game's
simulation (home field reversed) under the rematch's ticker. predlog rows are write-once, so it stuck.

  RM1  the match is the pair AND the suffix's own Eastern date: two meetings of one pair each get their own
       event, an unlisted date or an unknown kickoff gets None, and the Eastern date is read (Monday night is
       01:15Z Tuesday); a week-18 game and its wild-card rematch six days later stay apart
  RM2  kalshi_nfl.game_prices REQUIRES the kickoff and returns the dated event's tickers, or None
  RM3  nfl_game_sim._suffix_for: with a kickoff, the dated match; with none passed (only frozen nfl_dfs_sim's
       preseason pool calls it so) a pair Kalshi lists twice is refused, never a coin flip by index order
  RM4  the replay: the week-11 board built after the first meeting was played, the index holding only the
       rematch -- the card is unpriced and NOTHING is logged (model, deep shadow, book)
  RM5  both meetings listed, the rematch first in the index: the board's sim, card and every logged row (model,
       nfl_deep, nfl_book) are the upcoming first meeting's, at its own kickoff
  RM6  belt and braces (nfl_game_sim.pregame_loggable): a game ESPN has in play, one past its kickoff that ESPN
       still calls "pre", and one on the Kalshi-derived schedule's placeholder kickoff (date_approx) are shown
       priced but never logged
  RM7  the props log and the Matchups game lines take no other meeting's market
  RM8  no pair-only join is left in kalshi_nfl / nfl_game_sim / nfl_matchup: the pair is compared only inside
       kalshi_nfl.match_suffix and unique_suffix

    python3 tests/guards_auto_nfl_rematch.py      # exits 1 on any failed check
"""
import contextlib
import datetime
import inspect
import os
import re
import sys
import time
import types

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

FIRST, REMATCH = "26NOV15JACTEN", "26NOV29TENJAC"      # the real pair: JAX @ TEN, then TEN @ JAX


@contextlib.contextmanager
def _patched(*trip):
    saved = [(o, n, getattr(o, n)) for o, n, _ in trip]
    try:
        for o, n, v in trip:
            setattr(o, n, v)
        yield
    finally:
        for o, n, v in saved:
            setattr(o, n, v)


def _index(*events):
    """{suffix: entry} in kalshi_nfl._build's shape for [(suffix, home, away, total_rungs)] -- Kalshi's codes
    in the tickers (JAC), canon keys (JAX) -- in the order given (dict order is what a pair-only join picked)."""
    import kalshi_nfl as K
    idx = {}
    for suffix, home, away, rungs in events:
        h, a = K._canon(home), K._canon(away)
        idx[suffix] = {
            "ml": {h: 55.0, a: 47.0}, "spread": {}, "total": {n: {"over": 50.0, "under": 52.0} for n in rungs},
            "ticker": {h: f"KXNFLGAME-{suffix}-{home}", a: f"KXNFLGAME-{suffix}-{away}"},
            "close": 1.9e9, "q": {}, "tick": {}, "players": {}, "names": {},
            "no": {"ml": {h: 46.0, a: 54.0}, "spread": {}, "players": {}},
            "pair": frozenset({h, a})}
    return idx


def _et_suffix(ts, teams):
    """A Kalshi suffix for a kickoff epoch: its EASTERN date, computed here apart from the code under test."""
    from zoneinfo import ZoneInfo
    d = datetime.datetime.fromtimestamp(ts, ZoneInfo("America/New_York")).date()
    return d.strftime("%y") + ("JANFEBMARAPRMAYJUNJULAUGSEPOCTNOVDEC"[(d.month - 1) * 3:d.month * 3]) \
        + d.strftime("%d") + teams


def _iso(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def _board(games, idx):
    """nfl_game_sim._build_board on stand-ins: `games` [(home, away, date, state, date_approx)], the index
    `idx`. Returns (board, {model: rows logged}, carried, sims' ladders, errlog codes). Nothing touches the
    network or a database."""
    import calibrate
    import errlog
    import kalshi_nfl as K
    import nfl_data
    import nfl_game_sim as G
    import predlog
    logged, carried, ladders, notes = {}, [], {}, []

    def prof(ab, home, date, state, approx):
        return {"abbr": ab, "home": home, "date": date, "state": state, "date_approx": approx,
                "book": {"home": 0.58, "away": 0.42}}
    pairs = [(prof(h, True, d, s, ap), prof(a, False, d, s, ap)) for h, a, d, s, ap in games]

    def fake_sim(h, a, n=0, ladders=None, prop_lad=None):
        seen_ladders[(h["abbr"], a["abbr"])] = ladders      # what the sim was seeded with: the game's own market
        return {"home": h["abbr"], "away": a["abbr"], "home_name": h["abbr"], "away_name": a["abbr"],
                "date": h.get("date"), "state": h.get("state"), "exp_home": 24.0, "exp_away": 20.0,
                "exp_total": 44.0, "mean_margin": 4.0, "spread_ladder": [], "n_sims": n, "p_home": 0.6,
                "total_ladder": [], "players": [], "props": []}
    seen_ladders = ladders
    deep_mod = types.ModuleType("nfl_deep_sim")
    deep_mod.simulate = lambda *a, **k: {"p_home": 0.57, "p_away": 0.41, "p_tie": 0.02, "exp_home": 23.0,
                                         "exp_away": 20.0, "exp_total": 43.0, "mean_margin": 3.0, "n_sims": 600}
    had_deep = sys.modules.get("nfl_deep_sim")
    sys.modules["nfl_deep_sim"] = deep_mod
    try:
        with _patched((nfl_data, "week_games", lambda season, week: pairs),
                      (K, "index", lambda: idx),
                      (G, "simulate_game", fake_sim),
                      (G, "same_game_parlay", lambda *a, **k: None),
                      (G, "_deep_profiles", lambda season, week: {ab: {} for g in games for ab in g[:2]}),
                      (calibrate, "apply", lambda sport, p: p),
                      (predlog, "init_db", lambda: None),
                      (predlog, "log_many", lambda model, rows: logged.setdefault(model, []).extend(rows)),
                      (predlog, "log_shadow", lambda model, rows: logged.setdefault(model, []).extend(rows)),
                      (predlog, "carry", lambda key, groups: carried.append((key, groups))),
                      (errlog, "note", lambda code, *a, **k: notes.append(code))):
            b = G._build_board(2026, 11, n=50)
    finally:
        if had_deep is None:
            sys.modules.pop("nfl_deep_sim", None)
        else:
            sys.modules["nfl_deep_sim"] = had_deep
    return b, logged, carried, ladders, notes


def run(ck):
    import kalshi_nfl as K
    import nfl_game_sim as G

    # ---- RM1 the dated match
    idx = _index((FIRST, "TEN", "JAC", ()), (REMATCH, "JAC", "TEN", ()))
    wk18, wc = "27JAN03BUFMIA", "27JAN09MIABUF"
    idx_wc = _index((wk18, "MIA", "BUF", ()), (wc, "BUF", "MIA", ()))
    got = {
        "first": K.match_suffix(idx, "TEN", "JAX", "2026-11-15T18:00Z"),
        "rematch": K.match_suffix(idx, "JAX", "TEN", "2026-11-29T18:00Z"),
        "rematch_epoch": K.match_suffix(idx, "JAX", "TEN", 1795975200),          # 2026-11-29 18:00Z
        "unlisted": K.match_suffix(idx, "TEN", "JAX", "2026-12-20T18:00Z"),
        "no_kickoff": K.match_suffix(idx, "TEN", "JAX", None),
        "garbage": K.match_suffix(idx, "TEN", "JAX", "next sunday"),
        "wk18": K.match_suffix(idx_wc, "MIA", "BUF", "2027-01-03T18:00Z"),
        "wildcard": K.match_suffix(idx_wc, "BUF", "MIA", "2027-01-09T21:30Z"),
        "mnf_et": K.kick_date("2026-11-17T01:15Z"),
        "sleeper_day": K.kick_date("2026-11-29"),
        "suffix_date": K.suffix_date(REMATCH),
    }
    ck("RM1 a Kalshi game is the pair AND the suffix's own Eastern date: the 11-15 JAX @ TEN and the 11-29 rematch "
       "each get their own event (by ISO string or epoch), a date with no listed event or an unreadable or missing "
       "kickoff gets None, Monday night's 01:15Z kickoff is Monday in Eastern time, and a week-18 game and its "
       "wild-card rematch six days later stay apart",
       got["first"] == FIRST and got["rematch"] == REMATCH and got["rematch_epoch"] == REMATCH
       and got["unlisted"] is None and got["no_kickoff"] is None and got["garbage"] is None
       and got["wk18"] == wk18 and got["wildcard"] == wc
       and got["mnf_et"] == datetime.date(2026, 11, 16) and got["sleeper_day"] == datetime.date(2026, 11, 29)
       and got["suffix_date"] == datetime.date(2026, 11, 29) and K.DAY_SLACK == 1, str(got))

    # ---- RM2 game_prices requires the kickoff
    with _patched((K, "index", lambda: idx)):
        p_first = K.game_prices("TEN", "JAX", "2026-11-15T18:00Z")
        p_rem = K.game_prices("JAX", "TEN", "2026-11-29T18:00Z")
        p_none = K.game_prices("TEN", "JAX", "2026-12-20T18:00Z")
        try:
            K.game_prices("TEN", "JAX")
            two_arg = "answered"
        except TypeError:
            two_arg = "TypeError"
    sig = inspect.signature(K.game_prices).parameters
    ck("RM2 kalshi_nfl.game_prices takes the kickoff (required: no default) and returns THAT game's tickers -- the "
       "11-15 game's for 11-15, the rematch's for 11-29 -- and None on a date Kalshi has not listed",
       "kickoff" in sig and sig["kickoff"].default is inspect.Parameter.empty and two_arg == "TypeError"
       and (p_first or {}).get("home_ticker") == f"KXNFLGAME-{FIRST}-TEN" and (p_first or {}).get("suffix") == FIRST
       and (p_rem or {}).get("home_ticker") == f"KXNFLGAME-{REMATCH}-JAC" and p_none is None,
       f"{p_first} {p_rem} {p_none} {two_arg}")

    # ---- RM3 _suffix_for: dated, or (undated, frozen nfl_dfs_sim only) unambiguous
    one = _index((REMATCH, "JAC", "TEN", ()))
    ck("RM3 nfl_game_sim._suffix_for matches by the kickoff's date when given one (None for a kickoff of None); "
       "called without one -- frozen nfl_dfs_sim's preseason pool, the only such caller -- it refuses a pair "
       "Kalshi lists twice and takes a pair listed once",
       G._suffix_for(idx, "TEN", "JAX", "2026-11-15T18:00Z") == FIRST
       and G._suffix_for(idx, "TEN", "JAX", None) is None
       and G._suffix_for(idx, "TEN", "JAX") is None and G._suffix_for(one, "TEN", "JAX") == REMATCH
       and "nfl_game_sim._suffix_for(idx, h, a)" in open(os.path.join(_ROOT, "nfl_dfs_sim.py")).read(),
       f"{G._suffix_for(idx, 'TEN', 'JAX')} {G._suffix_for(one, 'TEN', 'JAX')}")

    now = time.time()
    # ---- RM4 the replay: the first meeting played, only the rematch listed
    ko_played, ko_rem = now - 4 * 86400, now + 10 * 86400
    rem = _et_suffix(ko_rem, "TENJAC")
    b4, log4, car4, _lad4, notes4 = _board([("TEN", "JAX", _iso(ko_played), "post", False)],
                                           _index((rem, "JAC", "TEN", (41,))))
    g4 = (b4 or {}).get("games") or [{}]
    ck("RM4 the 11-19 replay: the week-11 board rebuilt after JAX @ TEN was played, the index holding only the "
       "TEN @ JAX rematch -- the card carries no Kalshi price and nothing is logged (no model, deep shadow or book "
       "row, nothing carried) under the rematch's ticker",
       b4 and len(g4) == 1 and "kalshi" not in g4[0] and "edge_home" not in g4[0]
       and log4 == {} and car4 == [], f"{g4[0].get('kalshi')} {log4} {car4} {notes4}")

    # ---- RM5 both meetings listed, the rematch FIRST in the index
    ko_first, ko_rem2 = now + 2 * 86400, now + 16 * 86400
    first, rem2 = _et_suffix(ko_first, "JACTEN"), _et_suffix(ko_rem2, "TENJAC")
    idx5 = _index((rem2, "JAC", "TEN", (38,)), (first, "TEN", "JAC", (44,)))
    b5, log5, car5, lad5, notes5 = _board([("TEN", "JAX", _iso(ko_first), "pre", False)], idx5)
    g5 = (b5 or {}).get("games") or [{}]
    want = {f"KXNFLGAME-{first}-TEN", f"KXNFLGAME-{first}-JAC"}
    kick = int(datetime.datetime.fromisoformat(_iso(ko_first).replace("Z", "+00:00")).timestamp())
    rows = {m: sorted((r[0], r[4]) for r in rs) for m, rs in log5.items()}
    ck("RM5 both meetings listed and the rematch first in the index (a pair-only join's pick): the upcoming "
       "game's sim is seeded with ITS ladders, its card with ITS tickers, and every logged row -- the model's, "
       "the deep engine's shadow and the book's -- is filed under its own ticker at its own kickoff",
       (lad5.get(("TEN", "JAX")) or {}).get("total") == [44]
       and (g5[0].get("kalshi") or {}).get("home_ticker") == f"KXNFLGAME-{first}-TEN"
       and set(rows) == {"nfl", "nfl_deep", "nfl_book"}
       and all({t for t, _e in rs} == want and all(e == kick for _t, e in rs) for rs in rows.values()),
       f"{lad5} {g5[0].get('kalshi')} {rows} {notes5}")

    # ---- RM6 pregame_loggable: in play, past its kickoff but still "pre", and a placeholder kickoff
    out6 = {}
    for name, ko, state, approx in (("in_play", now - 1800, "in", False),
                                    ("espn_lag", now - 600, "pre", False),
                                    ("placeholder", now + 3 * 3600, "pre", True),
                                    ("control", now + 3 * 3600, "pre", False)):
        sfx = _et_suffix(ko, "JACTEN")
        b6, log6, car6, _l6, _n6 = _board([("TEN", "JAX", _iso(ko), state, approx)],
                                          _index((sfx, "TEN", "JAC", (44,))))
        g6 = (b6 or {}).get("games") or [{}]
        out6[name] = (bool(g6[0].get("kalshi")), sorted(log6), len(car6))
    ck("RM6 a pre-game number is logged only for a game provably ahead of its kickoff (pregame_loggable): one ESPN "
       "has in play, one past its kickoff that ESPN still calls \"pre\" (the feed lags the whistle) and one on the "
       "Kalshi-derived schedule's 23:00Z placeholder are priced on the card and logged NOWHERE; the control logs "
       "all three kinds",
       out6["in_play"] == (True, [], 0) and out6["espn_lag"] == (True, [], 0)
       and out6["placeholder"] == (True, [], 0)
       and out6["control"] == (True, ["nfl", "nfl_book", "nfl_deep"], 1)
       and G.pregame_loggable({"state": "pre", "date": None}) is False
       and G.pregame_loggable({"state": None, "date": _iso(now + 3600)}) is False, str(out6))

    # ---- RM7 the props log and the Matchups game lines
    import nfl_props_log as P
    import nfl_matchup as M
    t15 = 1794765600      # 2026-11-15 18:00Z
    lines = {}
    with _patched((K, "index", lambda: idx),
                  (K, "implied", lambda sfx: {"favourite": "TEN", "margin": 3.0 if sfx == FIRST else 7.0,
                                              "total": 44.0})):
        lines["dated"] = M.game_lines([("TEN", "JAX")], suffix_of={frozenset({"TEN", "JAX"}): FIRST})
        lines["unnamed"] = M.game_lines([("TEN", "JAX")], suffix_of={})
        lines["undated_twice"] = M.game_lines([("TEN", "JAX")])
    with _patched((K, "index", lambda: one),
                  (K, "implied", lambda sfx: {"favourite": "JAX", "margin": 7.0, "total": 41.0})):
        lines["undated_once"] = M.game_lines([("TEN", "JAX")])
    ck("RM7 the props log refuses another meeting's suffix for this week's game (an undated test suffix proves "
       "nothing and keeps its pair), and the Matchups game lines read the board's dated suffix -- none when the "
       "board named none, and without dates only a pair Kalshi lists once",
       P._other_meeting(REMATCH, t15) is True and P._other_meeting(FIRST, t15) is False
       and P._other_meeting("LACKC", t15) is False
       and (lines["dated"].get("TEN") or {}).get("margin") == 3.0 and lines["unnamed"] == {}
       and lines["undated_twice"] == {} and (lines["undated_once"].get("JAX") or {}).get("margin") == 7.0,
       str(lines))

    # ---- RM8 no pair-only join left
    pat = re.compile(r"\.get\(\s*[\"']pair[\"']\s*\)\s*[!=]=|==\s*\w+\.get\(\s*[\"']pair[\"']\s*\)")
    allowed = inspect.getsource(K.match_suffix) + inspect.getsource(K.unique_suffix)
    left = {}
    for f in ("kalshi_nfl.py", "nfl_game_sim.py", "nfl_matchup.py", "nfl_props_log.py"):
        src = open(os.path.join(_ROOT, f)).read()
        if f == "kalshi_nfl.py":
            src = src.replace(inspect.getsource(K.match_suffix), "").replace(inspect.getsource(K.unique_suffix), "")
        hits = pat.findall(src)
        if hits:
            left[f] = hits
    ck("RM8 the pair is compared only inside kalshi_nfl.match_suffix and unique_suffix: no pair-only join to the "
       "Kalshi NFL index is left in kalshi_nfl, nfl_game_sim, nfl_matchup or nfl_props_log",
       left == {} and len(pat.findall(allowed)) == 2, str(left))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
