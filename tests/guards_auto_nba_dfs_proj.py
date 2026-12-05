"""Guards for the NBA DFS projection engine (2026-12-02; nba_dfs_proj.py, research/reports/nba_dfs_proj.md).

Each check pins a DEFINITION, on a synthetic league built through the production code (the projection audit's
fixture: nba_matchup.replay, nba_matchup.board, matchups.publish, nba_projection.for_pool):

  DF1  DraftKings scoring against hand-worked box lines (double- and triple-double, a negative line, the captain),
       the inner loop's scorer and nba_matchup.dk_points equal to dk_score on random lines
  DF2  minutes conservation: every world's regulation minutes sum to 240 a team (+25 an overtime period), no man
       above 48 (+5 a period), at least five men, whatever the play draws
  DF3  OUT: zero minutes, no projection, no world, the gate blocks him; his minutes go to the men who play
  DF4  the interface: every row's keys, worlds players x n aligned with the rows, quantiles ordered, the mean of
       the worlds is the row's mean, E[fp] = the weighted stat means + 1.5 P(DD) + 3 P(TD) (bonuses from lines)
  DF5  determinism: one seed, one answer (whatever the pool's order); another seed, another draw
  DF6  no leakage: a book that holds the date is refused; a game dated on or after the lock changes nothing
  DF7  the injury term is applied ONCE: board players simulate on the canonical record's own rates; a record
       claimed again raises; a newer absence set is re-derived from without_teammates_out (equal to the engine's
       own figure from scratch, never the board's figure multiplied); a record whose distribution still carries
       rung 6 is refused
  DF8  availability: rows carry the status record, nba_availability.filter_pool / check_lineup gate them
       (OUT blocked, doubtful only when confirmed), questionable is flagged with its if-out scenario
  DF9  the engine's numbers are the engine's: engine_inputs equals nba_matchup.predict's rates and minutes
  DF10 the committed fit and verdict: params load and factor back, the debut volume is the league's rates, both
       rule's text hashes to the recorded value and validation.json's label is the rule applied to its metrics;
       the read's uncommitted inputs pinned by sha256
  DF11 the 240 fill (headroom vs proportional); DF12 the web path (read only, the DFS core's matching rules)
  DF13 the review's fixes: caveats on every payload, the board date (Mountain / Eastern / tip time), the
       children's stderr tail in the ledger

    python3 tests/guards_auto_nba_dfs_proj.py      # exits 1 on any failed check
"""
import json
import math
import os
import random
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATE = "2024-11-16"


def _pool(G, outs=(), extra=None):
    pool = []
    for i, team in enumerate(("AAA", "BBB", "CCC", "DDD")):
        for j in range(6):
            pid = 1000 + 10 * i + j
            pool.append({"dk_id": f"dk{pid}", "name": G._nm(pid), "team": team, "positions": ["PG", "G", "UTIL"],
                         "salary": 4000 + 500 * (5 - j), "status": "O" if pid in outs else None})
    pool.append({"dk_id": "dk_debut", "name": "Nobody Atall", "team": "AAA", "positions": ["C"], "salary": 3000})
    if extra:
        pool += extra
    return pool


# the registered engine's functions as committed with PREREG / PREREG2 (research/reports/nba_dfs_proj.md): the owner's
# minutes limits are a fork beside them (DF14), never an edit -- sha256[:16] of each function's source
FROZEN_SRC = {"simulate": "2cc54c7cc05f905c",
              "_team_minutes": "7ee000d5a5ede915",
              "water_fill": "15ad070e849926b4",
              "headroom_fill": "d05c39a1d76d3f91",
              "node_draw": "958e8340a970aa36",
              "script_loading": "d7794ab0c6b27a93",
              "_volume_rates": "0b5b0a608681c377"}


def run(ck):
    import boardshare
    import matchups
    import nba_availability as AV
    import nba_dfs_proj as X
    import nba_matchup as NM
    import nba_matchup_profiles as M
    import nba_projection as NP
    import guards_auto_nba_projection as G

    # ---- DF1 scoring -------------------------------------------------------------------------------------------
    hand = [({"pts": 25, "reb": 10, "ast": 3, "tpm": 2, "stl": 1, "blk": 0, "tov": 4}, 25 + 1 + 12.5 + 4.5 + 2 - 2 + 1.5),
            ({"pts": 20, "reb": 11, "ast": 12, "tpm": 0, "stl": 2, "blk": 1, "tov": 5},
             20 + 13.75 + 18 + 4 + 2 - 2.5 + 1.5 + 3.0),
            ({"pts": 9, "reb": 10, "ast": 10, "tpm": 1, "stl": 0, "blk": 0, "tov": 0}, 9 + 0.5 + 12.5 + 15 + 1.5),
            ({"pts": 10, "reb": 9, "ast": 9, "tpm": 0, "stl": 10, "blk": 0, "tov": 0}, 10 + 11.25 + 13.5 + 20 + 1.5),
            ({"pts": 0, "reb": 0, "ast": 0, "tpm": 0, "stl": 0, "blk": 0, "tov": 3}, -1.5),
            ({}, 0.0)]
    bad = [(ln, X.dk_score(ln), want) for ln, want in hand if X.dk_score(ln) != want]
    rng = random.Random(3)
    lines = [{k: rng.randint(0, 14 if k != "pts" else 45) for k in X.STATS} for _ in range(3000)]
    for ln in lines:
        ln["pts"] = max(ln["pts"], 3 * ln["tpm"])
    eq_nm = all(X.dk_score(ln) == NM.dk_points(ln) for ln in lines)
    eq_7 = all(X._score7(ln["tpm"], ln["pts"] - 3 * ln["tpm"], ln["reb"], ln["ast"], ln["stl"], ln["blk"], ln["tov"])[0]
               == X.dk_score(ln) for ln in lines)
    cap = X.dk_score(hand[1][0], captain=True) == 1.5 * hand[1][1]
    ck("DF1 DraftKings NBA scoring on hand-worked lines: a double-double +1.5, a triple-double +4.5 in all (the "
       "double's bonus too), steals count toward the bonus, a negative line, an empty line 0; the Showdown captain "
       "is 1.5x the whole line; the simulation's inlined scorer and nba_matchup.dk_points equal dk_score on 3,000 "
       "random lines", not bad and eq_nm and eq_7 and cap, str(bad))

    # ---- DF2 minutes conservation --------------------------------------------------------------------------------
    Xp = X.params()
    nodes = [0.3 + 0.07 * i for i in range(20)]
    rate = {"pts": 0.5, "reb": 0.2, "ast": 0.1, "tpm": 0.06, "stl": 0.03, "blk": 0.02, "tov": 0.05}
    disp = {s: (1.2, 0.01) for s in X.STATS}

    def team(n, side, pp):
        return [X.Part(("p", side * 100 + i), side, 36.0 - 2 * i, nodes, pp, rate=rate, disp=disp, out=True,
                       st_e=1.0 if i < 5 else 0.0) for i in range(n)]
    Xot = dict(Xp, overtime={"p_ot": 0.3, "p_more": 0.3})
    worst = 0.0
    n_ot = 0
    over = False
    few = False
    for nn, pp in ((13, 0.9), (5, 1.0), (9, 0.2)):
        parts = [team(nn, 0, pp), team(nn, 1, pp)]
        res = X.simulate({"parts": parts}, Xot, 400, random.Random(nn))
        for w in range(400):
            for s in (0, 1):
                ms = [res[(s, i)]["min"][w] for i in range(nn)]
                tot = sum(ms)
                k = round((tot - 240.0) / 25.0)
                worst = max(worst, abs(tot - 240.0 - 25.0 * k))
                n_ot += k > 0
                over = over or max(ms) > 48.0 + 5.0 * k + 1e-9
                few = few or sum(1 for m in ms if m > 0) < 5
    ck("DF2 240 regulation minutes a team in EVERY world (plus exactly 25 an overtime period), nobody above 48 (+5 a "
       "period), at least five men on the floor even when the play draws leave fewer -- on 13-man, 5-man and "
       "mostly-DNP rosters", worst < 1e-9 and n_ot > 0 and not over and not few, str([worst, n_ot, over, few]))

    # ---- DF14 the owner's minutes limits: the fork of the minutes pass ----------------------------------------------
    import hashlib
    import inspect

    def _sha(fn):
        return hashlib.sha256(inspect.getsource(fn).encode()).hexdigest()[:16]
    frozen = {f.__name__: _sha(f) for f in (X.simulate, X._team_minutes, X.water_fill, X.headroom_fill, X.node_draw,
                                            X.script_loading, X._volume_rates)}
    tail = "    # each team's expected volume per stat"
    s_sim, s_cap = inspect.getsource(X.simulate), inspect.getsource(X.simulate_capped)
    same_tail = s_sim[s_sim.index(tail):] == s_cap[s_cap.index(tail):]
    Xhr = dict(Xot, fill={"mode": "headroom", "H": 28.0, "gamma": 1.0})
    parity = True
    for nn, pp in ((13, 0.9), (5, 1.0), (9, 0.2)):
        for XX in (Xot, Xhr):
            pa = [team(nn, 0, pp), team(nn, 1, pp)]
            pb = [team(nn, 0, pp), team(nn, 1, pp)]
            parity = parity and (X.simulate({"parts": pa}, XX, 200, random.Random(40 + nn))
                                 == X.simulate_capped({"parts": pb}, XX, 200, random.Random(40 + nn), {}))

    def _mean(r, key):
        return sum(r[key]["min"]) / 400.0
    cap_res = {}
    for label, XX in (("prop", Xot), ("headroom", Xhr)):
        for nn, pp in ((13, 0.9), (9, 0.2)):
            base = X.simulate({"parts": [team(nn, 0, pp), team(nn, 1, pp)]}, XX, 400, random.Random(77))
            got = X.simulate_capped({"parts": [team(nn, 0, pp), team(nn, 1, pp)]}, XX, 400, random.Random(77),
                                    {(0, 0): 20.0, (0, 2): 15.0})
            worst_c, over_c, n_ot_c = 0.0, 0.0, 0
            for w in range(400):
                for sd in (0, 1):
                    ms = [got[(sd, i)]["min"][w] for i in range(nn)]
                    k = round((sum(ms) - 240.0) / 25.0)
                    n_ot_c += k > 0
                    worst_c = max(worst_c, abs(sum(ms) - 240.0 - 25.0 * k))
                over_c = max(over_c, got[(0, 0)]["min"][w] - 20.0, got[(0, 2)]["min"][w] - 15.0)
            lost = sum(_mean(base, (0, i)) - _mean(got, (0, i)) for i in (0, 2))
            gained = sum(_mean(got, (0, i)) - _mean(base, (0, i)) for i in range(nn) if i not in (0, 2))
            fp_down = all(sum(got[(0, i)]["fp"]) < sum(base[(0, i)]["fp"]) for i in (0, 2))
            # (the mostly-DNP roster brings extra men in, which moves later draws: there the means are not paired)
            cap_res[(label, nn)] = (worst_c < 1e-9, over_c <= 1e-9, n_ot_c > 0, lost > 5.0,
                                    abs(lost - gained) < 1e-6 if nn == 13 else gained > 0.0,
                                    fp_down, sum(1 for i in range(nn) if i not in (0, 2)
                                                 and _mean(got, (0, i)) > _mean(base, (0, i)) + 1e-9) >= 4)
    # a limit he never reaches changes nothing: the ninth man (about 20 minutes a game) limited to 47
    base = X.simulate({"parts": [team(13, 0, 0.9), team(13, 1, 0.9)]}, Xp, 300, random.Random(5))
    high = X.simulate_capped({"parts": [team(13, 0, 0.9), team(13, 1, 0.9)]}, Xp, 300, random.Random(5), {(0, 8): 47.0})
    never = max(base[(0, 8)]["min"]) < 47.0
    # five men and one limited, nobody left to play: the team is short, and only then
    short = X.simulate_capped({"parts": [team(5, 0, 1.0), team(5, 1, 1.0)]}, Xp, 50, random.Random(3), {(0, 0): 20.0})
    short_tot = {round(sum(short[(0, i)]["min"][w] for i in range(5)), 6) for w in range(50)}
    wf = (X.water_fill_caps([30.0, 30.0, 30.0], 90.0, [48.0, 48.0, 10.0]) == [40.0, 40.0, 10.0]
          and X.water_fill_caps([10.0, 20.0, 30.0], 240.0, [48.0] * 3) == X.water_fill([10.0, 20.0, 30.0], 240.0, 48.0)
          and X.water_fill_caps([36.0, 30.0, 24.0, 18.0, 12.0, 6.0], 240.0, [48.0] * 6)
          == X.water_fill([36.0, 30.0, 24.0, 18.0, 12.0, 6.0], 240.0, 48.0)
          and X.water_fill_caps([0.0, 0.0, 0.0], 30.0, [48.0, 48.0, 5.0]) == [12.5, 12.5, 5.0])
    ck("DF14 the owner's minutes limits are a FORK, the registered engine untouched: simulate, _team_minutes, "
       "water_fill, headroom_fill and their helpers hash to the registered source; simulate_capped's stat pass is "
       "simulate's text line for line; with no caps it is simulate draw for draw (three rosters, both fills, "
       "overtime on); a limited man never passes his limit in any world (overtime included), his team still plays "
       "240 (+25 a period), the minutes he loses are exactly what his teammates gain and his points fall; a limit "
       "he never reaches changes nothing; five men with one limited and nobody left is the one short team (212, and "
       "20 an overtime period)",
       frozen == FROZEN_SRC
       and same_tail and parity and all(all(v) for v in cap_res.values()) and never and base == high
       and short_tot <= {212.0, 232.0, 252.0, 272.0, 292.0} and 212.0 in short_tot and wf,
       str([frozen, same_tail, parity, cap_res, never, base == high, short_tot, wf]))

    saved = (NM._PARAMS, boardshare._DIR)
    tmp = tempfile.mkdtemp(prefix="nbadfs_guard_")
    try:
        P = G._params()
        NM._PARAMS = P
        boardshare._DIR = os.path.join(tmp, "boards")
        now = time.time()
        games = G._games(now)
        entries = G._league()
        state = G._state(P)
        st = {1000: G._st("out", "Out", "AAA", now - 60), 1003: G._st("doubtful", "Doubtful", "AAA", now - 60)}
        b = NM.board(G.DATE, games=games, statuses=st, state=state, with_market=False, min_minutes=18.0)
        matchups.publish("nba", G.DATE, b)
        pool = _pool(G)
        out = X.build(pool, G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries)
        rows = {r["dk_id"]: r for r in out["players"]}

        # ---- DF3 OUT ---------------------------------------------------------------------------------------------
        r0 = rows["dk1000"]
        st_free = {1003: st[1003]}
        b_free = NM.board(G.DATE, games=games, statuses=st_free, state=state, with_market=False, min_minutes=18.0)
        matchups.publish("nba", G.DATE, b_free)
        free = X.build(pool, G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries)
        rf = {r["dk_id"]: r for r in free["players"]}
        matchups.publish("nba", G.DATE, b)
        more = all(rows[f"dk{p}"]["minutes"]["mean"] > rf[f"dk{p}"]["minutes"]["mean"] for p in (1001 + 1, 1004))
        ck("DF3 a player ESPN lists OUT has zero minutes, no projection, no worlds and a blocked gate; with him OUT his "
           "teammates' minutes rise (the 240 fill) -- here 1002 and 1004 against the same board with him active",
           r0["fp"] is None and r0["minutes"]["mean"] == 0.0 and out["worlds"][[p["dk_id"] for p in pool].index("dk1000")]
           is None and r0["gate"]["decision"] == "blocked" and "out" in r0["flags"] and more,
           str([r0["minutes"], r0["gate"], [rows[f"dk{p}"]["minutes"]["mean"] for p in (1002, 1004)],
                [rf[f"dk{p}"]["minutes"]["mean"] for p in (1002, 1004)]]))

        # ---- DF15 build(minutes_caps=): the owner's limits through the fork, the rest of the night untouched ----------
        ids = [p_["dk_id"] for p_ in pool]
        j_cap, j_out = ids.index("dk1001"), ids.index("dk1000")
        lim = 12.0
        capd = X.build(pool, G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries,
                       minutes_caps={j_cap: lim, j_out: 20.0})
        rc_ = {r["dk_id"]: r for r in capd["players"]}
        none = X.build(pool, G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries,
                       minutes_caps={})
        mates = [f"dk{q}" for q in (1002, 1004, 1005)]
        his_game = next(set((g_["home"], g_["away"])) for g_ in games if "AAA" in (g_["home"], g_["away"]))
        other = [i for i, p_ in enumerate(pool) if p_["team"] not in his_game]
        web = X.build(pool, G.DATE, now=now, minutes_caps={j_cap: lim})
        bad = X.build(pool, G.DATE, now=now, n_worlds=50, seed=7, simulate=True, state=state, entries=entries,
                      minutes_caps={j_cap: 60.0})
        mc = (capd["meta"].get("minutes_caps") or {})
        ck("DF15 build(minutes_caps={row: limit}) plays the limited man's game through the fork: his minutes sit at or "
           "under the limit (mean and p90) and his points fall, each teammate's minutes rise, the other game's rows and "
           "worlds are the uncapped build's exactly (same seed, played by simulate); meta says which limits were "
           "applied, that a man ruled OUT took none, and that the redistribution is not validated; his row carries "
           "minutes_cap; no caps is the old build exactly; the read-only web path applies none and says so; a limit "
           "over 48 is refused",
           rows["dk1001"]["minutes"]["mean"] > lim + 3 and rc_["dk1001"]["minutes"]["mean"] <= lim + 1e-9
           and rc_["dk1001"]["minutes"]["p90"] <= lim + 1e-9
           and rc_["dk1001"]["fp"]["mean"] < rows["dk1001"]["fp"]["mean"]
           and all(rc_[m]["minutes"]["mean"] > rows[m]["minutes"]["mean"] for m in mates)
           and len(other) == 12 and all(capd["players"][i]["fp"] == out["players"][i]["fp"]
                                        and capd["worlds"][i] == out["worlds"][i] for i in other)
           and mc.get("applied") == {str(j_cap): lim} and str(j_out) in (mc.get("not_applied") or {})
           and "not validated" in mc.get("note", "") and rc_["dk1001"]["minutes_cap"]["applied"] is True
           and "minutes_cap" not in rc_["dk1002"]
           and [r["fp"] for r in none["players"]] == [r["fp"] for r in out["players"]] and none["worlds"] == out["worlds"]
           and "minutes_caps" not in none["meta"]
           and (web["meta"].get("minutes_caps") or {}).get("applied") == {}
           and "minutes_caps" in (bad["meta"].get("error") or ""),
           str([len(other), web["meta"].get("minutes_caps"),
                rows["dk1001"]["minutes"], rc_["dk1001"]["minutes"], mc, bad["meta"].get("error"),
                [(rows[m]["minutes"]["mean"], rc_[m]["minutes"]["mean"]) for m in mates]])[:900])

        # ---- DF4 interface ---------------------------------------------------------------------------------------
        keys = ("dk_id", "name", "team", "opp", "positions", "salary", "status", "starter", "minutes", "stats",
                "dd_prob", "td_prob", "fp", "fp_per_min", "value_per_k", "hist_fppg", "flags", "meta",
                "availability", "gate", "uncertainty")
        proj = [r for r in out["players"] if r["fp"] is not None]
        ok_keys = all(all(k in r for k in keys) for r in out["players"])
        ok_q = all(r["fp"]["p10"] <= r["fp"]["p25"] <= r["fp"]["median"] <= r["fp"]["p75"] <= r["fp"]["p90"]
                   <= r["fp"]["p95"] and r["fp"]["sd"] > 0 and r["dd_prob"] >= r["td_prob"]
                   and set(r["stats"]) == set(X.STATS) and r["starter"] in ("confirmed", "projected", "unknown")
                   and r["meta"]["validation"] in ("unproven", "validated_mean", "validated")
                   and {"mean", "p10", "p50", "p90"} <= set(r["minutes"]) for r in proj)
        W = out["worlds"]
        ok_w = len(W) == len(pool) and all((W[j] is None) == (r["fp"] is None) for j, r in enumerate(out["players"])) \
            and all(len(W[j]) == 400 and abs(sum(W[j]) / 400 - r["fp"]["mean"]) < 1e-3
                    for j, r in enumerate(out["players"]) if r["fp"] is not None)
        ident = max(abs(r["fp"]["mean"] - (sum(X.DK_W[s] * r["stats"][s] for s in X.STATS) + 1.5 * r["dd_prob"]
                                           + 3.0 * r["td_prob"])) for r in proj)
        debut = rows["dk_debut"]
        ck("DF4 the interface: every row carries the contract's keys; worlds is players x n aligned with the rows (None "
           "exactly where fp is None), each world list's mean is the row's mean; the quantiles are ordered, P(DD) >= "
           "P(TD); the mean IS the weighted stat means + 1.5 P(DD) + 3 P(TD) (the bonuses come from the simulated "
           "lines); a debut the book has never seen is returned with fp None and a reason, never a made-up number",
           ok_keys and ok_q and ok_w and ident < 0.02 and len(proj) >= 18 and debut["fp"] is None
           and debut["reason"] and "unmatched" in debut["flags"], str([ok_keys, ok_q, ok_w, ident, len(proj), debut["reason"]]))

        # ---- DF5 determinism -------------------------------------------------------------------------------------
        again = X.build(pool, G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries)
        other = X.build(pool, G.DATE, now=now, n_worlds=400, seed=8, simulate=True, state=state, entries=entries)
        rev = X.build(list(reversed(pool)), G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries)
        rv = {r["dk_id"]: r for r in rev["players"]}
        same = again["worlds"] == out["worlds"] and [r["fp"] for r in again["players"]] == [r["fp"] for r in out["players"]]
        order = all(rv[k]["fp"] == rows[k]["fp"] for k in rows)
        diff = other["worlds"] != out["worlds"]
        ck("DF5 one seed, one answer: the same pool and seed give identical worlds and rows, the pool in reverse order "
           "gives every man the same figures, another seed another draw", same and order and diff,
           str([same, order, diff]))

        # ---- DF6 no leakage --------------------------------------------------------------------------------------
        held = dict(state, through=G.DATE)
        ref = X.build(pool, G.DATE, now=now, n_worlds=200, seed=7, simulate=True, state=held, entries=entries)
        refused = all(r["fp"] is None and "already holds" in (r["reason"] or "") for r in ref["players"])
        import copy
        later = copy.deepcopy([e for e in entries if "AAA" in (e["home"], e["away"])][-1])
        later["id"], later["day"], later["date"] = "998", G.DATE, G.DATE + "T01:00Z"
        for pid, r in later["players"].items():
            r[2 + 3] = 0          # nobody played (PF index 5 = played): a game after the lock must not move the play model
        later["dnp"] = {}
        leak = X.build(pool, G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries + [later])
        app_ok = X.appearances(entries + [later], G.DATE) == X.appearances(entries, G.DATE)
        # the check can fail: read the day AFTER, the same game is history and moves the play model
        sens = X.appearances(entries + [later], "2024-11-17") != X.appearances(entries, "2024-11-17")
        ck("DF6 no leakage: a book that already holds the slate's date is refused for every row (it would read that "
           "date's results); a game dated on the lock's day or later (every man a DNP) changes neither the play "
           "model's history nor any projection -- while the same game, read a day later, does move the history",
           refused and app_ok and sens and leak["worlds"] == out["worlds"], str([refused, app_ok, sens]))

        # ---- DF7 the injury term once ----------------------------------------------------------------------------
        recs = NP.for_pool(G.DATE, pool, now=now, engine_fill=True, state=state)
        rec = {r["name"]: r for r in recs if r}
        r2 = rec[G._nm(1002)]
        twice = False
        try:
            NP.claim_injury(r2, "nba_dfs_proj")
        except NP.InjuryAppliedTwice:
            twice = True
        same_rates = all(rows[f"dk{p}"]["meta"]["rates_used"]["pts"]
                         == rec[G._nm(p)]["projection"]["stats"]["pts"]["dist"]["rate_adj"]
                         and rows[f"dk{p}"]["meta"]["rung6"] == "board" for p in (1002, 1004)
                         if rec[G._nm(p)]["projection"] and rec[G._nm(p)]["projection"]["stats"].get("pts"))
        # the pool rules 1002 out after the board's read: his teammates' rung 6 is re-derived, from scratch
        pool_new = _pool(G, outs=(1002,))
        newer = X.build(pool_new, G.DATE, now=now, n_worlds=200, seed=7, simulate=True, state=state, entries=entries)
        rn = {r["dk_id"]: r for r in newer["players"]}
        book = state["book"]
        ctx_new = NM.team_context(book, "AAA", G.DATE, lambda pid: pid in (1000, 1002), P, book.team("AAA"))
        sn = book.player(1004, G.DATE)
        eng = X.engine_inputs(P, book, sn, "AAA", "DDD", True, ctx_new, state["logs"].get(1004) or [], G.DATE)
        used = rn["dk1004"]["meta"]["rates_used"]["pts"]
        wo = NP.without_teammates_out(rec[G._nm(1004)])
        x_new = NM.tm_out_x(ctx_new)["pts"]
        rederived = (rn["dk1004"]["meta"]["rung6"] == "re-derived" and "rung6_rederived" in rn["dk1004"]["flags"]
                     and abs(used / eng["rate"]["pts"] - 1) < 2e-5
                     and abs(used - wo["projection"]["stats"]["pts"]["dist"]["rate_adj"] * math.exp(0.2186 * x_new)) < 1e-12
                     and abs(used / rows["dk1004"]["meta"]["rates_used"]["pts"]
                             - math.exp(0.2186 * x_new) / rec[G._nm(1004)]["projection"]["stats"]["pts"]["adjustments"]
                             ["teammates_out"]) < 1e-4)
        broken = copy.deepcopy(rec[G._nm(1004)])
        broken["projection"]["stats"]["pts"]["adjustments"]["teammates_out"] = None
        refused_carry = False
        try:
            X.reapply_rung6(broken, P, ctx_new, "test")
        except NP.InjuryAppliedTwice:
            refused_carry = True
        ck("DF7 the teammates-out term is applied ONCE: board players are simulated on the canonical record's own "
           "rate_adj (never re-multiplied), a canonical record claimed again raises InjuryAppliedTwice; when the pool "
           "rules a regular out after the board's read, his teammates' rates are re-derived from "
           "without_teammates_out(record) x the term for the new set -- equal to the engine's own figure from scratch, "
           "not the board's figure multiplied again -- and a record whose distribution still carries the term (its "
           "multiplier unreadable) is refused",
           twice and same_rates and rederived and refused_carry,
           str([twice, same_rates, rederived, used, eng["rate"]["pts"], refused_carry]))

        # ---- DF8 availability ------------------------------------------------------------------------------------
        r3 = rows["dk1003"]
        ok_rows, excl = AV.filter_pool(out["players"], now=now, id_key="dk_id")
        ok_ids = {r["dk_id"] for r in ok_rows}
        ok_conf, _ex = AV.filter_pool(out["players"], now=now, id_key="dk_id", confirmed=["dk1003"])
        blocked = False
        try:
            AV.check_lineup([rows["dk1000"], rows["dk1002"]], now=now, id_key="dk_id")
        except AV.LineupBlocked:
            blocked = True
        scen = (r3["scenarios"] or {}).get("if_out") or {}
        q_out = X.build(pool, G.DATE, now=now, n_worlds=200, seed=7, simulate=True, state=state, entries=entries, questionable="out")
        rq = {r["dk_id"]: r for r in q_out["players"]}
        ck("DF8 availability rides every row: the status RECORD (ESPN's word, level, source, read time), its "
           "classification and the gate -- nba_availability.filter_pool on the rows drops the OUT man and the "
           "unconfirmed doubtful one, takes the doubtful one when the owner confirms him by id, check_lineup raises "
           "on a lineup holding the OUT man; the doubtful man is flagged, needs confirmation and carries his "
           "teammates' figures with him out; questionable='out' rules him out instead",
           r3["status"]["level"] == "doubtful" and "doubtful" in r3["flags"] and r3["gate"]["decision"] == "confirm"
           and "dk1000" not in ok_ids and "dk1003" not in ok_ids and "dk1002" in ok_ids
           and "dk1003" in {r["dk_id"] for r in ok_conf} and blocked and len(scen.get("teammates") or {}) >= 3
           and rq["dk1003"]["fp"] is None and rq["dk1003"]["minutes"]["mean"] == 0.0,
           str([r3["status"], r3["gate"], sorted(ok_ids)[:5], blocked, scen.get("teammates")]))

        # ---- DF9 the engine's numbers ----------------------------------------------------------------------------
        ctx = NM.team_context(book, "AAA", G.DATE, lambda pid: pid == 1000, P, book.team("AAA"))
        own_t, opp_t = book.team("AAA"), book.team("DDD")
        worst_r = 0.0
        for pid in (1002, 1004, 1005):
            sn = book.player(pid, G.DATE)
            nets = (NM.net_rating(own_t, P), NM.net_rating(opp_t, P))
            mrow = NM.minutes_row(sn, "AAA", book.teams["AAA"].tg, sn["pos"], ctx, nets[0], nets[1])
            pr = NM.predict(sn, own_t, opp_t, P, True, ctx, state["logs"].get(pid) or [], M._day(G.DATE), mrow)
            inp = X.engine_inputs(P, book, sn, "AAA", "DDD", True, ctx, state["logs"].get(pid) or [], G.DATE)
            for m in NM.MARKETS:
                worst_r = max(worst_r, abs(inp["rate"][m] / pr["markets"][m]["rate"] - 1))
            worst_r = max(worst_r, abs(inp["m_hat"] - pr["m_hat"]), max(abs(a - b) for a, b in zip(inp["nodes"],
                                                                                                      pr["nodes"])))
        ck("DF9 engine_inputs is the Matchups engine: its per-minute rates, minutes projection and nodes equal "
           "nba_matchup.predict's for the same book and absences", worst_r < 1e-12, str(worst_r))

        # ---- DF11 the fill: the registered default and the measured opt-in ----------------------------------------
        frng = random.Random(11)
        worst_f, bad_b = 0.0, False
        for _ in range(400):
            raw = [frng.uniform(0, 40) for _ in range(frng.randint(5, 13))]
            for H, gm in ((28.0, 1.0), (36.0, 2.0)):
                o = X.headroom_fill(raw, 240.0, 48.0, H, gm)
                worst_f = max(worst_f, abs(sum(o) - 240.0))
                bad_b = bad_b or min(o) < -1e-12 or max(o) > 48.0 + 1e-12
        short = [36.0, 30.0, 28.0, 24.0, 20.0, 12.0]          # 150 of 240: a short-handed team
        hp = X.headroom_fill(short, 240.0, 48.0, 28.0, 1.0)
        pr = X.water_fill(short, 240.0, 48.0)
        star_kept = hp[0] - short[0] < pr[0] - short[0] and hp[-1] - short[-1] > pr[-1] - short[-1]
        d_rows = [r for r in out["players"] if r["fp"] is not None]
        flagged = all("minutes_fill_far" in r["flags"] and r["meta"]["team_fill_scale"] >= 1.15
                      and any(a.get("name") == "minutes_fill_far" for a in r["meta"]["adjustments"]) for r in d_rows)
        head = X.build(pool, G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries, fill="headroom")
        h_rows = [r for r in head["players"] if r["fp"] is not None]
        hd = {r["dk_id"]: r for r in head["players"]}
        star = max(d_rows, key=lambda r: r["meta"]["minutes_projected"])["dk_id"]
        plain = X.build(pool, G.DATE, now=now, n_worlds=400, seed=7, simulate=True, state=state, entries=entries, fill="proportional")
        ck("DF11 the 240 fill: the measured headroom fill always sums to exactly 240 with every man in [0, 48]; on a "
           "short-handed team it moves the star less and the bench more than the registered proportional fill; the "
           "default IS the registered fill (fill='proportional' gives the identical worlds); every row of a team the "
           "default fill stretches past 1.15 carries minutes_fill_far with the measured bias, a headroom build carries "
           "no such flag, is labelled unproven, and gives that team's top man fewer minutes; an unknown fill is refused",
           worst_f < 1e-9 and not bad_b and star_kept and flagged and plain["worlds"] == out["worlds"]
           and h_rows and all("minutes_fill_far" not in r["flags"] and r["meta"]["validation"] == "unproven"
                              for r in h_rows) and head["meta"]["validation"]["label"] == "unproven"
           and hd[star]["minutes"]["mean"] < rows[star]["minutes"]["mean"]
           and X.build(pool, G.DATE, now=now, n_worlds=50, seed=7, simulate=True, state=state, entries=entries,
                       fill="nope")["meta"].get("error"),
           str([worst_f, bad_b, star_kept, flagged, hd[star]["minutes"], rows[star]["minutes"]]))
        # ---- DF12 the web path: read only, the core's matching rules, statuses unchanged -------------------------
        matchups.publish("nba", G.DATE, b)
        pre = X.precompute(G.DATE, n_worlds=300, state=state, entries=entries, now=now)
        store, _sa = X.load_store(G.DATE)
        # the DFS core's pool: DraftKings' upload ids (dk_id = the draftable id, a showdown's captain id beside it)
        core = [dict(p, dk_id=50000 + k, cpt_id=60000 + k) for k, p in enumerate(_pool(G))]
        core[3]["name"] = core[3]["name"].upper() + " Jr."           # a spelling the board does not use
        boom = []
        saved_sim, saved_book, saved_fill = X.simulate, NM.load_book, NM.dfs_projections

        def _no(*a, **k):
            boom.append(1)
            raise AssertionError("the web path simulated or loaded the book")
        X.simulate, NM.load_book, NM.dfs_projections = _no, _no, _no
        try:
            t_w = time.time()
            web = X.build(core, G.DATE, now=now)             # the core's call: players + the date, nothing else
            t_w = time.time() - t_w
        finally:
            X.simulate, NM.load_book, NM.dfs_projections = saved_sim, saved_book, saved_fill
        recs_w = NP.for_pool(G.DATE, core, now=now, engine_fill=False)
        wr = web["players"]

        def core_join(slate, out):
            """The DFS core's matching (nba_dfs.join_projections): the upload id (either id), then name + team."""
            by_id, by_name = {}, {}
            for i, p in enumerate(slate):
                by_id[str(p["dk_id"])] = i
                by_id[str(p["cpt_id"])] = i
                by_name.setdefault((NP._norm(p["name"]), p["team"]), i)
            hit = {}
            for x in out["players"]:
                i = by_id.get(str(x.get("dk_id") or "").strip())
                if i is None:
                    i = by_name.get((NP._norm(x.get("name")), str(x.get("team") or "").upper()))
                if i is not None:
                    hit.setdefault(i, x)
            return hit
        joined = core_join(core, web)
        by_name_only = core_join([dict(p, dk_id=-1 - k, cpt_id=-1000 - k) for k, p in enumerate(core)], web)
        unchanged = all(r["status"] == rc["status"] for r, rc in zip(wr, recs_w) if rc)
        # the web path keeps the store's worlds as quarter-point arrays (unpack_worlds_q, meta worlds_scale): the
        # store's own points once scaled (2026-12-05, 50,000 worlds: Python floats were ~320 MB a nine-game file)
        stored_ok = all(web["worlds"][j].typecode in ("h", "i")
                        and [x * web["meta"]["worlds_scale"] for x in web["worlds"][j]]
                        == X.unpack_worlds(store["worlds"][r["player_id"]])
                        for j, r in enumerate(wr) if web["worlds"] and web["worlds"][j] is not None)
        same_fp = all(r["fp"]["mean"] == store["rows"][r["player_id"]]["fp"]["mean"] for r in wr
                      if r["fp"] and r["meta"].get("path") == "store")
        bench = [r for r in wr if r["fp"] and r["name"] in (G._nm(1005), G._nm(1035))]
        # no store: the canonical figures, conditional, no worlds
        import pickle as _pk
        os.remove(os.path.join(boardshare._DIR, X.store_name(G.DATE) + ".pkl"))
        bare = X.build(core, G.DATE, now=now)
        br = [r for r in bare["players"] if r["fp"]]
        # the board's inputs change after the store (1002 ruled out): the web path never projects him
        X.precompute(G.DATE, n_worlds=300, state=state, entries=entries, now=now)
        st2 = dict(st)
        st2[1002] = G._st("out", "Out", "AAA", now - 30)
        b2 = NM.board(G.DATE, games=games, statuses=st2, state=state, with_market=False, min_minutes=18.0)
        matchups.publish("nba", G.DATE, b2)
        late = X.build(core, G.DATE, now=now)
        lt = {r["dk_id"]: r for r in late["players"]}
        d_late = X.due(G.DATE)
        a2, b3 = X.precompute(G.DATE, n_worlds=200, state=state, entries=entries, now=now, publish=False), \
            X.precompute(G.DATE, n_worlds=200, state=state, entries=entries, now=now, publish=False)
        ck("DF12 the web path (the DFS core's call, build(players, game_date) in a gunicorn worker) simulates nothing "
           "and loads no book: it reads the date's precomputed store (precompute: every man of the board's games, the "
           "bench included) and the canonical records; every row carries the pool's own dk_id and cpt_id, so the core "
           "finds every one by the upload id AND by name + team alone (a spelling the board does not use still "
           "matches); every status is the canonical record unchanged (read_ts kept); worlds are the store's, its "
           "means the simulation's; with no store the canonical figures come back flagged, conditional on playing, "
           "no worlds; a man the board rules out after the store was built is never projected and his teammates say "
           "so; a rebuilt store on unchanged inputs is identical",
           not boom and pre.get("rows", 0) >= 20 and len(joined) == len(core) and len(by_name_only) == len(core)
           and all(str(r["dk_id"]) == str(c["dk_id"]) and r["cpt_id"] == c["cpt_id"] for r, c in zip(wr, core))
           and unchanged and all(isinstance(r["status"].get("read_ts"), float) for r in wr if r["fp"])
           and stored_ok and same_fp and web["worlds"] is not None and len(bench) == 2
           and br and all("no_simulation" in r["flags"] and "conditional_on_playing" in r["flags"] for r in br)
           and bare["worlds"] is None
           and lt[50002]["fp"] is None and lt[50002]["gate"]["decision"] == "blocked"
           and all("teammate_out_after_simulation" in lt[50000 + k]["flags"] for k in (4,) if lt[50000 + k]["fp"])
           and d_late is not None and a2["store"]["worlds"] == b3["store"]["worlds"] and _pk is not None
           and t_w < 2.0,
           str([boom, pre, len(joined), len(by_name_only), unchanged, stored_ok, same_fp, len(bench), len(br),
                lt[50002]["fp"], d_late, round(t_w, 3)])[:700])

        # ---- DF13 the review's fixes: caveats on every payload, the date convention, the child's stderr ----------
        import datetime as _dt
        import errlog
        import subprocess

        def _cav(p):
            v = (p.get("meta") or {}).get("validation")
            return isinstance(v, dict) and v.get("caveats") == list(X.CAVEATS) and isinstance(v.get("label"), str)
        payloads = {"web": late, "simulate": out, "headroom": head,
                    "error": X.build(pool, G.DATE, now=now, simulate=True, fill="nope")}
        cav_ok = {k: _cav(p) for k, p in payloads.items()}
        cav_text = len(X.CAVEATS) >= 5 and all(isinstance(c, str) and len(c) > 40 for c in X.CAVEATS) \
            and any("25 minutes BEFORE the rule" in c for c in X.CAVEATS) \
            and any("upper bound" in c for c in X.CAVEATS) and any("DRESSED" in c for c in X.CAVEATS) \
            and any("minutes_fill_far" in c for c in X.CAVEATS) and any("0.66" in c for c in X.CAVEATS) \
            and X.validation_label() is not X.validation_label()          # a fresh dict: a caller cannot edit it

        def _rows(p):
            return json.dumps([{k: v for k, v in r.items() if k != "meta"} for r in p["players"]], sort_keys=True,
                              default=str) + json.dumps(None if p["worlds"] is None else
                                                        [None if w is None else list(w) for w in p["worlds"]])
        # a 7:30 PM ET tip on G.DATE is 00:30 UTC the next day and 5:30 PM MT on G.DATE
        d0 = _dt.date.fromisoformat(G.DATE)
        tip = _dt.datetime(d0.year, d0.month, d0.day, 0, 30, tzinfo=_dt.timezone.utc).timestamp() + 86400
        next_day = (d0 + _dt.timedelta(days=1)).isoformat()
        et = X.build(core, G.DATE, now=now, date_basis="et")
        by_tip = X.build(core, next_day, now=now, date_basis="et", tip_ts=tip)        # a UTC date passed, the tip decides
        by_rows = X.build([dict(p, start_ts=tip) for p in core], None, now=now)       # the pool's own start_ts
        bad_basis = X.build(core, G.DATE, now=now, date_basis="utc")
        date_ok = (_rows(et) == _rows(late) and et["meta"]["date"]["board_date"] == G.DATE
                   and "agree" in et["meta"]["date"]["from"]
                   and late["meta"]["date"] == {"game_date_in": G.DATE, "date_basis": "mt",
                                                "from": "the Mountain-time date passed", "board_date": G.DATE}
                   and by_tip["meta"]["game_date"] == G.DATE and "disagrees" in by_tip["meta"]["date"]
                   and _rows(by_tip) == _rows(late)
                   and by_rows["meta"]["date"]["board_date"] == G.DATE and "disagrees" not in by_rows["meta"]["date"]
                   and [r["fp"] for r in by_rows["players"]] == [r["fp"] for r in late["players"]]
                   and bad_basis["meta"].get("error") and X.board_date(G.DATE)[0] == G.DATE)
        # the children keep the last few hundred bytes of their stderr in the ledger row
        notes, saved_run, saved_note = [], subprocess.run, errlog.note
        errlog.note = lambda code, exc=None, msg="", path=None, detail=None: notes.append((code, exc, msg, detail))
        try:
            subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a, 1, b"", b"x" * 2000 + b"ValueError: END")
            r_pre = X.precompute_isolated(G.DATE)
            r_bld = X.build_isolated(core[:2], G.DATE)

            def _timeout(*a, **k):
                raise subprocess.TimeoutExpired("child", 1, output=b"", stderr=b"y" * 2000 + b"STUCK HERE")
            subprocess.run = _timeout
            X.precompute_isolated(G.DATE)
        finally:
            subprocess.run, errlog.note = saved_run, saved_note
        by_code = {}
        for n in notes:
            by_code.setdefault(n[0], []).append(n)
        pre_n, bld_n = by_code.get("NBADFS-pre-child") or [], by_code.get("NBADFS-child") or []
        tail_ok = (len(pre_n) == 2 and pre_n[0][3].endswith("ValueError: END") and len(pre_n[0][3]) == 400
                   and "rc=1" in pre_n[0][2] and pre_n[1][2].endswith("STUCK HERE") and len(pre_n[1][2]) <= 320
                   and len(bld_n) == 1 and bld_n[0][3].endswith("ValueError: END") and "skipped" in r_pre
                   and r_bld["meta"].get("error"))
        ck("DF13 the review of the read: every payload (the web path, the simulation, the headroom fill, a refused "
           "call) carries meta['validation']['caveats'] -- the registration's timing, announced absences as an upper "
           "bound, the play model fitted on dressed men, the fill's depleted-team stars, 2026-27 running high -- as a "
           "fresh copy; the date: the Mountain date by default, an Eastern date taken as the same board (identical "
           "rows), a tip time (passed, or the pool's start_ts) deciding through clock.mt_date over a wrong date passed "
           "(a 00:30 UTC tip is the evening before in MT), the disagreement stated, an unknown convention refused; the "
           "children's ledger rows carry the last 400 bytes of stderr (300 in the message on a timeout)",
           all(cav_ok.values()) and cav_text and date_ok and tail_ok,
           str([cav_ok, cav_text, date_ok, et["meta"].get("date"), by_tip["meta"].get("date"),
                by_rows["meta"].get("date"), [(n[0], (n[2] or "")[-30:], len(n[3] or "")) for n in notes]])[:900])
    finally:
        NM._PARAMS, boardshare._DIR = saved

    # ---- DF10 the committed fit and verdict ------------------------------------------------------------------------
    from research import nba_dfs_proj_backtest as BT
    LT = Xp["_LT"]
    C = Xp["copula"]["team_cov"]
    recon = max(abs(sum(LT[i][k] * LT[j][k] for k in range(len(LT))) - C[i][j]) for i in range(len(C))
                for j in range(len(C)))
    league = tuple(M.LEAGUE_PER_MIN[s] for s in ("tpm",)) + (M.LEAGUE_PER_MIN["pts"] - 3 * M.LEAGUE_PER_MIN["tpm"],) \
        + tuple(M.LEAGUE_PER_MIN[s] for s in ("reb", "ast", "stl", "blk", "tov"))
    with open(os.path.join(X.DATA_DIR, "validation.json")) as fh:
        v = json.load(fh)
    verdicts = [BT.decide(v["seasons"][str(s)]["metrics"])[:2] for s in BT.TEST_SEASONS]
    refused_early = False
    try:
        BT.readfill(None, today="2027-02-02")      # the headroom fill's registered read refuses before its date
    except SystemExit:
        refused_early = True
    want = ("validated" if all(p and i for p, i in verdicts) else "validated_mean" if all(p for p, _ in verdicts)
            else "unproven")
    # the read's inputs are not committed: validation.json pins each by sha256 and says so (review of the read)
    pinned = (all(len(((v.get("inputs") or {}).get(f"{k}_{s}.pkl.gz") or {}).get("sha256") or "") == 64
                  for s in BT.TEST_SEASONS for k in ("rows", "eval"))
              and "Not reproducible from committed files alone" in (v.get("reproducible") or "")
              and "cff5f70" in (v.get("registration") or "") and "18:23-18:25" in v["registration"])
    ck("DF10 the committed fit factors back (the team block's Cholesky reproduces its covariance), a debut's volume "
       "is the league's per-minute rates, the fit names 2024-25; the rule's text hashes to the recorded value and "
       "validation.json's label is the registered rule applied to its own stored metrics (and what every row "
       "carries); the held-out rows and eval files the read used are pinned there by sha256, with the statement that "
       "they are not committed and when the rows were built relative to the rule",
       recon < 1e-9 and all(abs(a - b) < 1e-12 for a, b in zip(X._DEBUT_VOL, league)) and Xp["fit"]["season"] == 2024
       and BT.prereg_hash() == BT.PREREG_SHA256 == v["rule_sha256"] and v["label"] == want
       and X.validation_label()["label"] == want and BT.fill_prereg_hash() == BT.FILL_PREREG_SHA256
       and refused_early and pinned,
       str([recon, v.get("label"), want, refused_early, pinned]))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
