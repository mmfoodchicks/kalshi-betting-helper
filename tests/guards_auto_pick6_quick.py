"""Guards for the Pick 6 quick picker (2026-11-28; pick6_ledger.quote / add_single / singles / quick_players,
pick6_nba.py, static/pick6quick.js). The owner: a player who is playing, the prop, the line, which sides DraftKings
offers; Vigil's modeled chance of each and the call (the likelier side, or take / fade against the break-even);
Clear or Save to a daily list that grades itself. NBA had no Pick 6 figure at all: the Matchups engine's
published distribution now prices any line.

    python3 tests/guards_auto_pick6_quick.py      # exits 1 on any failed check
"""
import os
import random
import re
import shutil
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _nba_board(N, P, game_start, rate=0.712345678, m_hat=33.37, name="Jalen Brunson", second=None):
    """A published NBA board as the engine writes one: the index (players, games) and the game's piece, the
    market's params rounded as nba_matchup rounds them, its rungs at the engine's own figures."""
    key = "min_dist6" if N._shipped(P)[1] == "m6" else "min_dist"
    nodes = N.min_nodes(m_hat, P, key)
    phi, kappa = P["disp"]["pts"][0], P["disp"]["pts"][1]
    kmax = max(N.LINES["pts"]) + 1
    sf = N.mixture_sf(rate, m_hat, nodes, phi, kappa, kmax)
    mk = {"stat": "pts", "baseline_mean": 22.0, "adjusted_mean": round(rate * m_hat, 2),
          "dist": {"family": "negbin_minutes_mixture",
                   "params": {"phi": phi, "kappa": kappa, "minutes": N._round(m_hat, 1), "rate_adj": N._sig(rate),
                              "minutes_nodes": len(nodes)}},
          "lines": [{"k": k, "p": N._round(sf[k], 4)} for k in N.LINES["pts"]]}
    pl = {"name": name, "team": "NYK", "opp": "BOS", "game_id": "401", "pos": "G", "status": None, "markets": [mk]}
    players = [pl] + ([dict(pl, name=second)] if second else [])
    idx = {"players": [{k: v for k, v in p.items() if k != "markets"} | {"markets": [
        {"stat": "pts", "adjusted_mean": mk["adjusted_mean"], "lines": []}]} for p in players],
           "games": [{"game_id": "401", "start_ts": game_start, "label": "BOS @ NYK"}]}
    piece = {"game_id": "401", "games": idx["games"], "players": players}
    return idx, piece, sf


def run(ck):
    import boardshare
    import nba_matchup as N
    import pick6_nba as Q
    import pick6_ledger as L
    import store

    # P6Q1: the copied survival functions are the engine's, to the last bit
    rng = random.Random(7)
    worst = 0.0
    P = N.params()
    for _ in range(300):
        mu, phi, kappa, kmax = rng.uniform(0.2, 40), rng.uniform(0.8, 3.0), rng.uniform(0.0, 0.4), rng.randint(5, 60)
        worst = max(worst, max(abs(a - b) for a, b in zip(Q.nb_sf_all(mu, phi, kappa, kmax),
                                                          N.nb_sf_all(mu, phi, kappa, kmax))))
        nodes = [rng.uniform(0.3, 1.5) for _ in range(rng.randint(3, 20))]
        r, m = rng.uniform(0.05, 1.2), rng.uniform(5, 40)
        worst = max(worst, max(abs(a - b) for a, b in zip(Q.mixture_sf(r, m, nodes, phi, kappa, kmax),
                                                          N.mixture_sf(r, m, nodes, phi, kappa, kmax))))
    ck("P6Q1 pick6_nba's negative-binomial and minutes-mixture survival functions are nba_matchup's, line for line "
       "(300 random inputs, exact), and its minutes nodes are the engine's under the shipped minutes model",
       worst == 0.0 and all(Q.nodes_for(m, P) == N.min_nodes(m, P, "min_dist6" if N._shipped(P)[1] == "m6" else "min_dist")
                            for m in (4.0, 12.0, 19.9, 27.3, 36.6, 44.0)), f"worst {worst}")

    # P6Q2: the NBA figure at any line, off a board published the engine's way
    now = time.time()
    idx, piece, sf = _nba_board(N, P, now + 3600)
    store_ = {"matchups_nba_2026-11-28": (idx, 600.0), "matchups_nba_2026-11-28_g401": (piece, 600.0)}
    saved_get = boardshare.get
    boardshare.get = lambda name, max_age=None: store_.get(name, (None, None))
    try:
        pk = lambda **kw: dict({"player": "Jalen Brunson", "stat": "pts", "stat_label": "Points", "line": 24.5,  # noqa: E731
                                "side": "More", "kind": "full"}, **kw)
        half_m = Q.price("2026-11-28", pk(), now, L._norm)
        half_l = Q.price("2026-11-28", pk(side="Less"), now, L._norm)
        whole = Q.price("2026-11-28", pk(line=25.0), now, L._norm)
        reb = Q.price("2026-11-28", pk(stat="stl", stat_label="Steals"), now, L._norm)
        rebuilt = Q.mixture_sf(N._sig(0.712345678), N._round(33.37, 1), Q.nodes_for(N._round(33.37, 1), P),
                               P["disp"]["pts"][0], P["disp"]["pts"][1], 50)
        ok_half = abs(half_m[0] - rebuilt[25]) < 1e-12 and abs(half_m[0] + half_l[0] - 1.0) < 1e-12 \
            and abs(half_m[0] - sf[25]) < Q.REPRO_TOL and half_m[2]["model"] == "nba_matchup"
        more, tie = rebuilt[26], rebuilt[25] - rebuilt[26]
        ok_whole = abs(whole[0] - more / (1 - tie)) < 1e-12 and abs(whole[2]["p_tie"] - round(tie, 4)) < 1e-9
        # a game already started, a tampered rate, two players by one name: refused with the reason
        store_["matchups_nba_2026-11-28"] = (dict(idx, games=[dict(idx["games"][0], start_ts=now - 60)]), 600.0)
        started = Q.price("2026-11-28", pk(), now, L._norm)
        bad = _nba_board(N, P, now + 3600)
        bad[1]["players"][0]["markets"][0]["dist"]["params"]["rate_adj"] = 0.9
        store_.update({"matchups_nba_2026-11-28": (bad[0], 600.0), "matchups_nba_2026-11-28_g401": (bad[1], 600.0)})
        tamper = Q.price("2026-11-28", pk(), now, L._norm)
        two = _nba_board(N, P, now + 3600, second="Jalen  Brunson")
        store_.update({"matchups_nba_2026-11-28": (two[0], 600.0), "matchups_nba_2026-11-28_g401": (two[1], 600.0)})
        amb = Q.price("2026-11-28", pk(), now, L._norm)
        none = Q.price("2026-11-29", pk(), now, L._norm)
        via_ledger = L.model_prob("nba", "2026-11-28", pk())
    finally:
        boardshare.get = saved_get
    ck("P6Q2 NBA at ANY line: a half line is the engine's own survival function at floor(line)+1 rebuilt from the "
       "published parameters (Less its complement), within the reproduction tolerance of the engine's own rung; a "
       "whole line is More / (1 - P(exactly the line)) with that tie kept beside it; a stat the engine does not "
       "price, a game already started, a rebuild that misses the engine's own rungs, two players by one name and "
       "a date with no board are each refused with the reason",
       ok_half and ok_whole and reb[0] is None and "only" in reb[1] and started[0] is None and "started" in started[1]
       and tamper[0] is None and "does not reproduce" in tamper[1] and amb[0] is None and "two players" in amb[1]
       and none[0] is None and "no NBA matchup board" in none[1] and via_ledger[0] is None,
       str([half_m[:2], whole[:2], reb, started, tamper, amb, none]))

    # P6Q3: the call
    def fake(p_more):
        def pricer(sport, gd, pick, historical=False, now=None):
            if p_more is None:
                return None, "no figure here"
            return (p_more if pick["side"] == "More" else 1 - p_more), "fake board", {"model": "nba_matchup"}
        return pricer
    base = {"sport": "nba", "game_date": "2026-11-28", "player": "Jalen Brunson", "stat": "pts", "line": 24.5}
    import datetime
    today = datetime.date(2026, 11, 28)
    both = L.quote(dict(base, offered="both", breakeven=57.7), today=today, pricer=fake(0.62))
    both_low = L.quote(dict(base, offered="both", breakeven=57.7), today=today, pricer=fake(0.45))
    hi_take = L.quote(dict(base, offered="more", breakeven=57.7), today=today, pricer=fake(0.60))
    lo_fade = L.quote(dict(base, offered="less", breakeven=57.7), today=today, pricer=fake(0.60))
    nof = L.quote(dict(base, offered="both"), today=today, pricer=fake(None))
    errs = []
    for bad_d in (dict(base, sport="mlb"), dict(base, stat="xyz"), dict(base, line="abc"), dict(base, offered="up"),
                  dict(base, breakeven=150), dict(base, player="")):
        try:
            L.quote(bad_d, today=today, pricer=fake(0.5))
            errs.append(None)
        except ValueError as e:
            errs.append(str(e))
    ck("P6Q3 the call: both sides offered names the likelier side with its modeled chance -- take when it clears the "
       "break-even, pass when neither does; one side offered says take or fade against the break-even; no figure "
       "says why; the default break-even is a 2-pick entry paying 3x (57.7%); a bad sport, prop, line, offer, "
       "break-even or an empty player is refused with the reason; the NBA caveat rides every NBA figure",
       both["verdict"]["call"] == "take" and both["verdict"]["side"] == "More" and set(both["sides"]) == {"More", "Less"}
       and both_low["verdict"]["call"] == "pass" and both_low["verdict"]["side"] == "Less"
       and hi_take["verdict"]["call"] == "take" and set(hi_take["sides"]) == {"More"}
       and lo_fade["verdict"]["call"] == "fade" and lo_fade["verdict"]["side"] == "Less"
       and nof["verdict"]["call"] == "none" and "no figure here" in nof["verdict"]["text"]
       and L.DEFAULT_BREAKEVEN == 57.7 and both["caveat"] == Q.CAVEAT and all(errs),
       str([both["verdict"], both_low["verdict"], hi_take["verdict"], lo_fade["verdict"], nof["verdict"], errs]))

    # P6Q4: save, the daily list, grading, and the entries' list / ROI left alone
    tmp = tempfile.mkdtemp(prefix="p6q-")
    saved_db, saved_ens = store.DB_PATH, L._ensured[0]
    try:
        store.DB_PATH, L._ensured[0] = os.path.join(tmp, "p6q.db"), False
        store.init_db()
        s1 = L.add_single(dict(base, side="More"), today=today, pricer=fake(0.62))
        dup = None
        try:
            L.add_single(dict(base, side="More"), today=today, pricer=fake(0.62))
        except ValueError as e:
            dup = str(e)
        s2 = L.add_single(dict(base, player="Jayson Tatum", side="Less", line=27.5), today=today, pricer=fake(None))
        lst = L.singles(sport="nba", days=14, today=today)
        box = {"jalen brunson": {"pts": 31, "min": 36}, "jayson tatum": {"pts": 29, "min": 37}}
        try:
            n_graded = L.grade_due(today=datetime.date(2026, 11, 29), boxes=lambda s, g, b: _nba_box(L, box))
        except Exception as e:                          # noqa: BLE001 -- the check reports it
            n_graded = repr(e)
        after = L.singles(sport="nba", days=14, today=today)
        ent = L.listing()
        rec = L.record()
    finally:
        store.DB_PATH, L._ensured[0] = saved_db, saved_ens
        shutil.rmtree(tmp, ignore_errors=True)
    picks = {p["player"]: p for d in after["days"] for p in d["picks"]}
    ck("P6Q4 Save puts one pick on the daily list priced at that moment (a duplicate refused, a pick with no figure "
       "kept and graded all the same); the box grades it -- 31 points over 24.5 a hit, 29 under 27.5 a miss -- the "
       "day's tally counts them; the entries' own list and the paper ROI leave quick picks out (no stake), the "
       "per-pick record counts them",
       s1["entry_type"] == "single" and s1["picks"][0]["p_model"] == 0.62 and dup and "already" in dup
       and s2["picks"][0]["p_model"] is None and lst["days"][0]["open"] == 2
       and picks.get("Jalen Brunson", {}).get("result") == "hit" and picks.get("Jayson Tatum", {}).get("result") == "miss"
       and after["days"][0]["hits"] == 1 and after["days"][0]["misses"] == 1 and ent == []
       and rec["roi_all"]["n"] == 0 and sum(h["n"] for h in rec["hit_rate"]) == 2,
       str([n_graded, [(p["player"], p["result"], p["actual"]) for p in picks.values()], after["days"][:1], rec["roi_all"]]))

    # P6Q5: who is playing -- an NBA game already started leaves the list
    idx2, piece2, _sf = _nba_board(N, P, now + 3600)
    idx2 = dict(idx2, players=idx2["players"] + [dict(idx2["players"][0], name="Late Guy", game_id="402")],
                games=idx2["games"] + [{"game_id": "402", "start_ts": now - 30, "label": "LAL @ GSW"}])
    boardshare.get = lambda name, max_age=None: {"matchups_nba_2026-11-28": (idx2, 60.0)}.get(name, (None, None))
    try:
        qp = L.quick_players("nba", "2026-11-28", now=now)
    finally:
        boardshare.get = saved_get
    ck("P6Q5 the selector lists the NBA board's players whose game has not started, with the props Vigil prices "
       "for each and his projection; a started game's players are gone",
       [p["name"] for p in qp["players"]] == ["Jalen Brunson"] and "pts" in qp["players"][0]["stats"],
       str(qp))

    # P6Q6: the page -- routes answer, the mounts exist, every string escaped, no inline handlers
    import app as A
    c = A.app.test_client()
    tok = {"X-Sim-Token": "guard-token"}
    saved_tok = A._SIM_TOKEN
    A._SIM_TOKEN = "guard-token"
    try:
        r1 = c.post("/api/pick6/quote", json=dict(base, sport="mlb"), headers=tok)
        r2 = c.get("/api/pick6/players?sport=nhl&date=2026-11-28", headers=tok)
    finally:
        A._SIM_TOKEN = saved_tok
    js = open(os.path.join(_ROOT, "static", "pick6quick.js")).read()
    html = open(os.path.join(_ROOT, "templates", "index.html")).read()
    # a BARE field interpolated into the markup (no function around it, no ternary): the shape that lets an owner-
    # or board-supplied string through unescaped; every such field is wrapped in _p6qEsc (or a number formatter)
    raw = re.findall(r"\$\{\s*[A-Za-z_][\w.]*\.(?:player|name|stat_label|model_src|src|why|text|caveat|game|team|"
                     r"opp|pos|msg|date|line|label)\s*(?:\|\|\s*\"[^\"]*\")?\s*\}", js)
    ck("P6Q6 the routes answer (a sport the picker does not cover is a 400 with the reason); the picker is mounted "
       "on the NFL tab's Pick 6 view and the NBA tab; every owner- or board-supplied string in pick6quick.js goes "
       "through _p6qEsc and it has no inline handler; the page loads it",
       r1.status_code == 400 and "NFL and NBA" in (r1.get_json() or {}).get("error", "") and r2.status_code == 200
       and 'id="p6QuickNFL"' in html and 'id="p6QuickNBA"' in html and "/static/pick6quick.js" in html
       and not raw and not re.search(r"\son[a-z]+=", js), str(raw[:5]))


def _nba_box(L, box):
    """The ESPN NBA box in the shape parse_nba_summary writes (participation met, the stat line)."""
    return {k: [{"part": {"": ("met", {"minutes": float(v["min"]), "dnp": False, "any_stat": True,
                                        "first_half": True, "second_half": True})},
                 "spec": {}, "stats": {"": {"pts": float(v["pts"]), "reb": 0.0, "ast": 0.0, "tpm": 0.0, "stl": 0.0,
                                            "blk": 0.0, "tov": 0.0}}}] for k, v in box.items()}


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
