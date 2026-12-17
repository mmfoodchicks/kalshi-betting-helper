"""NBA DFS for large-field tournaments (GPPs): lineups chosen for the TOP of the field off Vigil's own correlated
worlds, a two-entry portfolio diversified on purpose -- EXPERIMENTAL, the PC and research only
(research/reports/nba_gpp.md, 2026-12-17; the owner: "improve tournament-winning potential, not just squeeze another
two projected points out of the optimizer").

NOTHING HERE IS THE DEFAULT. The mean optimizer (nba_dfs.build, objective "mean") is unchanged and stays what the
tab builds. This module's lineups are computed and FROZEN before each night's lock by the PC's capture
(nba_gpp_capture) beside the mean optimizer's own two, and a registered test on real results decides whether any of
them earns a place (research/data/nba_gpp/prereg.json). Until it passes, nothing shows them as better.

WHY A NEW OBJECTIVE. The builder's "ceiling" objective sums each player's own 90th percentile: a sum of player
quantiles is not the lineup's quantile (nba_dfs says so), and it never looks at what the rest of the field needs to
score. In a 64,542-entry contest the money is at the top 0.1% (2026-12-16: 314.25 points, 0.794 of that night's best
possible lineup; the winner 349.25, 0.883), so what counts is how often a lineup gets there -- a property of the
lineup's JOINT distribution, which the projection already simulates (nba_dfs_proj: minutes dealt to 240 a team, a
shared game script, a copula across teammates and opponents).

THE METHOD (gpp_portfolio).
  1. Candidates. In each of SOLVE_WORLDS simulated worlds the best lineup DraftKings allows is found by the
     builder's own exact search (nba_dfs.solve) on that world's points. Those lineups are what a GPP win looks like
     in Vigil's own simulation: a correlated game stack where the script and the minutes broke the same way, the
     cheap man whose minutes jumped. The mean optimizer's best lineup is added so the method can always choose it.
  2. Targets. A DISJOINT set of EVAL_WORLDS worlds is solved the same way; each world's target is TOP_FRAC of its
     own best lineup (the development contests' top-0.1% scores read 0.794 and 0.843 of the real optimum on the
     two large multi-game classics; TOP_FRAC 0.82 between them, fixed before any test slate).
  3. Selection. Every candidate is scored in every evaluation world (int16 quarter points, the store's own). The
     first entry is the candidate that reaches the target in the most evaluation worlds; the second is the one
     that adds the most worlds where NEITHER had reached it -- max(L1, L2) is what pays -- among candidates sharing
     at most OVERLAP_MAX players with the first (the owner: "maintaining meaningful diversification"). Candidates
     are made on the solve worlds and chosen on the evaluation worlds, so the choice is not scored on the worlds
     that made it (the optimizer's curse a one-pool selection carries).
  4. What it reports beside the pair: each entry's simulated mean, its share of evaluation worlds at the target,
     the pair's combined share, and every player's share of the solve worlds' best lineups (opt_share) -- the NFL
     boards found the public drafts like an optimizer (CLAUDE.md, "Ownership"), so opt_share is captured nightly
     for the ownership test the owner's exports will judge. No ownership or duplication figure is applied here:
     the four development exports cannot fit one that Vigil's own pre-lock projection would feed (research report,
     section 5).

Classic slates of MIN_GAMES or more games only: a two- or three-game slate's top is another shape (2026-12-15: the
top 0.1% at 0.943 of the optimum) and showdown is its own contest.
"""
import random

import nba_dfs as ND

GPP_VERSION = "nba-gpp-1"
SOLVE_WORLDS = 2000          # worlds whose best lineup becomes a candidate (0.026 s an exact solve, 12 games)
EVAL_WORLDS = 4000           # disjoint worlds the candidates are chosen on (their best lineups set the targets)
TOP_FRAC = 0.82              # target = this share of the world's best lineup (development: 0.794, 0.843)
OVERLAP_MAX = 4              # the second entry shares at most this many of the first's eight players
MIN_GAMES = 4                # classic slates of at least this many games
SEED = 20261217              # the world split is seeded: one store, one answer
SOLVE_TIME_S = 10.0          # one world's exact search (never reached in development: 0.04 s at most)


class GppRefused(ValueError):
    """The slate or its projection cannot carry the method; the message says why."""


def _base_rows(slate, proj_joined, now=None):
    """The candidate rows the builder itself would use (nba_dfs: the availability gate, a projection, worlds): the
    same players a mean lineup may hold, so the comparison is between objectives, never between pools."""
    gates = ND.gate_pool(slate, proj_joined, now=now)
    rows, why = ND._rows_for(slate, proj_joined["players"], "mean", {"gates": gates})
    worlds = proj_joined.get("worlds") or {}
    keep = [r for r in rows if r.pid in worlds]
    return keep, {"gated_out": len(why), "no_worlds": len(rows) - len(keep)}


def _scale(w):
    return ND.QUARTER if ND._quarter(w) else 1.0


def world_values(rows, worlds, w):
    """Each row's points in world `w` (the store's quarter points read as points)."""
    return [worlds[r.pid][w] * _scale(worlds[r.pid]) for r in rows]


def solve_world(slate, rows, vals, time_s=SOLVE_TIME_S):
    """The best lineup DraftKings allows at these values: (points, frozenset of pids) or None. The builder's exact
    search; rows are copied so the caller's stay untouched."""
    rr = [ND._Row(i, r.pid, r.slots, r.sal, v, r.team, r.game, False, False, r.start, r.kind, r.uid)
          for i, (r, v) in enumerate(zip(rows, vals))]
    sol = ND.solve(ND.Problem(rr, slate["slots"], min_games=ND.CLASSIC_MIN_GAMES, min_teams=ND.MIN_TEAMS,
                              time_s=time_s))
    if not sol or sol.get("rows") is None:
        return None
    return sol["value"], frozenset(r.pid for r in sol["rows"]), bool(sol.get("proven"))


def split_worlds(n, n_solve, n_eval, seed=SEED):
    """(solve worlds, evaluation worlds): disjoint, a seeded draw without replacement from the store's n."""
    if n_solve + n_eval > n:
        raise GppRefused(f"the projection holds {n} worlds; the method needs {n_solve + n_eval}")
    idx = list(range(n))
    random.Random(seed).shuffle(idx)
    return idx[:n_solve], idx[n_solve:n_solve + n_eval]


def _np():
    """numpy: the PC's (requirements-pc.txt); the server has none and never runs this method."""
    try:
        import numpy
    except ImportError:
        raise GppRefused("numpy is not installed here: the method runs on the PC")
    return numpy


def _matrix(rows, worlds, ws):
    """players x worlds points (numpy float64), the rows' order."""
    np = _np()
    M = np.empty((len(rows), len(ws)), dtype=np.float64)
    wi = np.asarray(ws, dtype=np.int64)
    for i, r in enumerate(rows):
        a = np.frombuffer(worlds[r.pid], dtype=np.int16) if ND._quarter(worlds[r.pid]) and \
            worlds[r.pid].typecode == "h" else np.asarray(worlds[r.pid], dtype=np.float64)
        M[i] = a[wi] * _scale(worlds[r.pid])
    return M


def gpp_portfolio(slate, proj_joined, n_solve=SOLVE_WORLDS, n_eval=EVAL_WORLDS, top_frac=TOP_FRAC,
                  overlap_max=OVERLAP_MAX, seed=SEED, now=None, time_s=SOLVE_TIME_S, deadline=None):
    """Two entries for a large-field tournament (module docstring). Returns {"lineups": [pid lists], "entries":
    [{pids, sim_mean, hit_share}], "pair_hit_share", "opt_share": {pid: share}, "candidates", "notes", ...}.
    GppRefused when the slate or projection cannot carry it, or when `deadline` (epoch seconds: the capture passes
    the lock) passes before the last world is solved -- a hard slate never holds the PC's boards pass past it."""
    import time
    np = _np()

    def check_time():
        if deadline is not None and time.time() >= deadline:
            raise GppRefused("the deadline passed before every world was solved")
    if slate.get("mode") != "classic":
        raise GppRefused("classic slates only (a showdown is its own contest)")
    games = {p["game"] for p in slate["players"]}
    if len(games) < MIN_GAMES:
        raise GppRefused(f"{len(games)} games: the method is for classic slates of {MIN_GAMES}+ games")
    if not proj_joined or not proj_joined.get("available"):
        raise GppRefused((proj_joined or {}).get("why") or "projections are unavailable")
    n = int(proj_joined.get("n_worlds") or 0)
    rows, counts = _base_rows(slate, proj_joined, now=now)
    if len(rows) < len(slate["slots"]):
        raise GppRefused("too few players with simulated worlds to fill a lineup")
    worlds = proj_joined["worlds"]
    sw, ew = split_worlds(n, n_solve, n_eval, seed)
    cands, opt_count, unproven = {}, {}, 0
    for w in sw:
        check_time()
        got = solve_world(slate, rows, world_values(rows, worlds, w), time_s)
        if got is None:
            continue
        _v, key, proven = got
        unproven += 0 if proven else 1
        cands[key] = cands.get(key, 0) + 1
        for pid in key:
            opt_count[pid] = opt_count.get(pid, 0) + 1
    means = [proj_joined["players"][r.pid]["fp"]["mean"] for r in rows]
    mean_best = solve_world(slate, rows, means, time_s)
    if mean_best is not None:
        cands.setdefault(mean_best[1], 0)
    if not cands:
        raise GppRefused("no world produced a lineup")
    tgt = []
    for w in ew:
        check_time()
        got = solve_world(slate, rows, world_values(rows, worlds, w), time_s)
        unproven += 0 if (got and got[2]) else 1
        tgt.append(top_frac * got[0] if got else float("inf"))
    T = np.asarray(tgt)
    M = _matrix(rows, worlds, ew)
    pos = {r.pid: i for i, r in enumerate(rows)}
    keys = sorted(cands, key=lambda k: (-cands[k], sorted(k)))
    S = np.stack([M[[pos[p] for p in sorted(k)]].sum(axis=0) for k in keys])      # candidates x eval worlds
    H = S >= T[None, :]
    hit = H.mean(axis=1)
    first = int(np.argmax(hit))                       # ties: the earlier key (more solve worlds, then pids)
    covered = H[first]
    gain = (H & ~covered[None, :]).sum(axis=1).astype(float)
    ok = np.array([len(keys[first] & k) <= overlap_max for k in keys])
    gain[~ok] = -1.0
    gain[first] = -1.0
    second = int(np.argmax(gain)) if gain.max() >= 0 else None
    picks = [first] + ([second] if second is not None else [])
    pair_hit = float((H[picks].any(axis=0)).mean())
    entries = [{"pids": sorted(keys[i]), "sim_mean": round(float(S[i].mean()), 2),
                "hit_share": round(float(hit[i]), 4), "solve_worlds_optimal": cands[keys[i]]} for i in picks]
    mean_key = mean_best[1] if mean_best else None
    mean_i = keys.index(mean_key) if mean_key in keys else None
    notes = [f"candidates: {len(keys)} distinct best lineups from {len(sw)} simulated worlds",
             f"chosen on {len(ew)} other worlds; target {top_frac} x each world's best lineup",
             f"the two entries share {len(keys[first] & keys[second]) if second is not None else '-'} players "
             f"(at most {overlap_max})"]
    if unproven:
        notes.append(f"{unproven} world search(es) stopped on time: their lineup or target is the best found")
    if second is None:
        notes.append(f"no second candidate shares {overlap_max} or fewer players with the first: one entry")
    return {"version": GPP_VERSION, "lineups": [e["pids"] for e in entries], "entries": entries,
            "pair_hit_share": round(pair_hit, 4),
            "mean_lineup": ({"pids": sorted(mean_key), "sim_mean": round(float(S[mean_i].mean()), 2),
                             "hit_share": round(float(hit[mean_i]), 4)} if mean_i is not None else None),
            "opt_share": {pid: round(c / max(1, len(sw)), 4) for pid, c in sorted(opt_count.items())},
            "candidates": len(keys), "n_solve": len(sw), "n_eval": len(ew), "top_frac": top_frac,
            "overlap_max": overlap_max, "seed": seed, "counts": counts, "notes": notes,
            "target_mean": round(float(T[np.isfinite(T)].mean()), 2) if np.isfinite(T).any() else None}


def lineup_real(pids, points):
    """A lineup's real DraftKings points (points: {pid: real points}); None when any player has no real figure."""
    vals = [points.get(p) for p in pids]
    return None if any(v is None for v in vals) else round(sum(vals), 2)


def real_optimum(slate, points, allowed=None):
    """The best lineup DraftKings allowed on the real points (the registered read's yardstick), over `allowed` pids
    (default every player with a real figure)."""
    rows = []
    for p in slate["players"]:
        v = points.get(p["pid"])
        if v is None or (allowed is not None and p["pid"] not in allowed):
            continue
        rows.append(ND._Row(len(rows), p["pid"], p["slots"], p["salary"], v, p["team"], p["game"], False, False,
                            p.get("start_ts"), "classic", p["pid"]))
    got = solve_world(slate, rows, [r.val for r in rows], time_s=60.0)
    return None if got is None else {"points": round(got[0], 2), "pids": sorted(got[1]), "proven": got[2]}


def _dk_points(stats):
    import nba_dfs_proj as X
    return X.dk_score({k: float(stats.get(k) or 0) for k in X.STATS})
