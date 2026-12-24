"""NBA DFS projections: complete DraftKings fantasy-point DISTRIBUTIONS per player,
simulated as whole, internally consistent team-games (2026-12-02; the owner's
priorities 2-3; research/reports/nba_dfs_proj.md).

WHAT IS REUSED, NOT REBUILT. Every per-player number the Matchups NBA engine
already measures comes from it unchanged (nba_matchup*.py; research/reports/
nba_matchup.md): the as-of profiles (strictly earlier dates), the shipped
per-minute rates for points, rebounds, assists, threes, steals, blocks and
turnovers (each shrunk toward his position's league rate with fitted weights;
the shipped matchup rungs and teammates-out term applied), the shipped minutes
model and its 20 equal-mass minutes nodes (actual / projected, so blowouts,
foul trouble and early exits are in every draw), and each stat's fitted
negative-binomial dispersion GIVEN minutes. A player's stat marginals here are
therefore the engine's validated ones; what this module adds is the JOINT:

  1. who plays: P(he enters | dressed, not ruled out), a logistic on his own
     recent listings fitted on 2024-25 (research/nba_dfs_proj_backtest.py fit);
     a DNP is 0 fantasy points, which no per-game average carries;
  2. 240 regulation minutes a team, every world: each playing man's minutes
     drawn from the engine's nodes, then water-filled to exactly 240 with a
     48-minute cap (so teammates COMPETE for minutes, and an OUT player's
     minutes go to the men who play, in proportion to their own draws);
     overtime (a measured rate per game, 25 minutes a team a period) handed to
     the men already on the floor most, at most 5 a man a period;
  3. a game's stat lines drawn together: a Gaussian copula whose correlations
     were MEASURED on 2024-25 player-games (randomized-PIT residuals under the
     engine's own distribution given actual minutes): within a player across
     his seven stats, between teammates (a sum-to-zero competition term where
     a stat's teammates are negatively correlated -- one ball, one rebound),
     and between opponents (pace, a shared game). Nothing is imported from the
     NFL's stacking;
  4. points are drawn as 3 x threes + the rest, so no line can score fewer
     points than its threes; the rest's variance is set so points keep the
     engine's fitted variance given minutes;
  5. DraftKings points scored line by line (dk_score), the double- and
     triple-double bonuses from the SIMULATED line -- never from means
     crossing 10.

SCORING (dk_score, the ONE function the projection, the backtest and the
optimizer share): point +1, made three +0.5, rebound +1.25, assist +1.5,
steal +2, block +2, turnover -0.5, double-double +1.5, triple-double +3, each
bonus at most once, counted over points, rebounds, assists, steals and blocks
(DraftKings' own NBA guide, dknetwork.draftkings.com 2025-10-17: "Max 1 Per
Player: Points, Rebounds, Assists, Blocks, Steals"). A triple-double ALSO
earns the double-double bonus (+4.5 in all): stated by third parties (RotoWire),
not on the DraftKings page read, whose rules pages answer 403 to this host --
the same convention nba_matchup.dk_points uses (a guard holds the two equal).
Showdown's captain scores 1.5x his whole line, bonuses included (RotoWire:
"50 points ... 75 points in the contest"); his salary is 1.5x too.

INJURIES. A player OUT (ESPN's report or the pool's own status) gets zero
minutes and counts in his teammates' rung-6 context (the engine's measured
usage / assist / rebound redistribution); his minutes go to the men who play
through the 240 fill. Questionable / doubtful / day-to-day is a FLAGGED
SCENARIO, never silently available: by default (questionable="play") he is
simulated as available and every row says so, and his teammates' projections
with him OUT ride beside him (`scenarios.if_out`); questionable="out" rules
every such man out instead.

HONESTY. The validation label every row carries is read from the committed
backtest verdict (research/data/nba_dfs_proj/validation.json, written by the
pre-registered rule in research/reports/nba_dfs_proj.md); "unproven" until a
rule written first says otherwise. The payload's meta["validation"] carries
CAVEATS beside it -- what the label does not say, including that the held-out
rows were on disk (unsimulated) when the rule was committed. Kalshi's tight prop books beat the
engine's figures held out (nba_matchup.md); nothing here is an edge.

WHERE IT RUNS. build(players, game_date) -- what the DFS tab's web routes
call -- SIMULATES NOTHING: it reads the canonical records and the date's
precomputed store (0.10-0.12 s and ~55 MB on a real 9-game night at
2,000 worlds, measured; the worlds now stay int16 quarter points,
unpack_worlds_q). The store is precompute() at 50,000 worlds, built ONLY
by the PC's boards pass (pc_build, a niced child playing the games on
pc_workers() processes); the server's `nba_dfs_proj` job only looks
(run_job, 2026-12-05). build(simulate=True) is the pool-aware Monte Carlo,
never in a gunicorn worker and never on the server.
"""
import bisect
import json
import math
import os
import random
import time
import zlib

import errlog

MODEL = "nba_dfs_proj"
VERSION = "1.0.0"
STATS = ("pts", "reb", "ast", "tpm", "stl", "blk", "tov")
# the simulated components: threes and the REST of the points (pts - 3 x 3PM),
# so a line's points can never fall below three times its threes
SIM = ("tpm", "oth", "reb", "ast", "stl", "blk", "tov")
_SI = {k: i for i, k in enumerate(SIM)}
# The one world count (the owner, 2026-12-05: "I like the 50,000 worlds just make that the standard I don't want it
# customizable"). Every production build -- the date's store, the injury watch's recalculation -- plays 50,000 seeded
# worlds, and ONLY on the PC (the owner the same day: "I'd rather have everything run on the computer and not
# render"): measured on the guards' two-game league, 2,000 worlds 1.9 s and +10 MB, 50,000 worlds 34 s and +122 MB,
# so a nine-game night is ~1.2 GB and minutes of one core serially -- past what the server's one core and 2 GB can
# carry beside its web workers. The PC plays the games on several processes (build(workers=), identical to one).
# The n_worlds parameters stay for the guards and research (a small n runs in seconds); nothing in production passes
# another count (guard NW1).
N_WORLDS_DEFAULT = 50_000
# The store and the recalculation keep each man's worlds as int16 quarter points (every DraftKings NBA score is a
# multiple of 0.25): the web path keeps them that way (unpack_worlds_q, meta["worlds_scale"]) -- 100 KB a man at
# 50,000 worlds, where Python floats were 1.6 MB and a nine-game file ~320 MB in one web worker.
WORLDS_SCALE = 0.25
REG_MINUTES = 240.0
MAX_REG = 48.0
OT_TEAM_MINUTES = 25.0        # five men x five minutes a period
OT_MAN_MAX = 5.0
MIN_BIN = 0.5                 # minutes are binned to 0.5 for the cached count tables (unbiased: nearest bin)
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "nba_dfs_proj")

# ---- DraftKings scoring (the one shared function) ---------------------------------------
DK_W = {"pts": 1.0, "tpm": 0.5, "reb": 1.25, "ast": 1.5, "stl": 2.0, "blk": 2.0, "tov": -0.5}
DK_DD, DK_TD = 1.5, 3.0
DK_BONUS_PARTS = ("pts", "reb", "ast", "stl", "blk")
CAPTAIN_MULT = 1.5


def dk_score(line, captain=False):
    """DraftKings NBA fantasy points of one box line {pts, reb, ast, tpm, stl,
    blk, tov} (missing keys count 0). Classic scoring; captain=True is a
    Showdown captain (1.5x the whole line, bonuses included). Every weight is
    a multiple of 0.25, so the result is exact in binary floating point."""
    g = line.get
    base = (g("pts", 0) + 0.5 * g("tpm", 0) + 1.25 * g("reb", 0) + 1.5 * g("ast", 0) + 2.0 * g("stl", 0)
            + 2.0 * g("blk", 0) - 0.5 * g("tov", 0))
    tens = (g("pts", 0) >= 10) + (g("reb", 0) >= 10) + (g("ast", 0) >= 10) + (g("stl", 0) >= 10) + (g("blk", 0) >= 10)
    s = base + (DK_DD if tens >= 2 else 0.0) + (DK_TD if tens >= 3 else 0.0)
    return s * CAPTAIN_MULT if captain else s


def _score7(tpm, oth, reb, ast, stl, blk, tov):
    """dk_score of a simulated line (points = 3 x threes + the rest), inlined for
    the inner loop; a guard holds it equal to dk_score. Returns (fp, dd, td)."""
    pts = 3 * tpm + oth
    tens = (pts >= 10) + (reb >= 10) + (ast >= 10) + (stl >= 10) + (blk >= 10)
    fp = pts + 0.5 * tpm + 1.25 * reb + 1.5 * ast + 2.0 * stl + 2.0 * blk - 0.5 * tov
    if tens >= 2:
        fp += DK_DD
        if tens >= 3:
            fp += DK_TD
    return fp, tens >= 2, tens >= 3


# ---- the committed fit --------------------------------------------------------------------
_X = None
_VAL = None


def params():
    """research/data/nba_dfs_proj/params.json (fitted on 2024-25 by
    research/nba_dfs_proj_backtest.py fit): the play model, the debut prior,
    overtime, the copula's Cholesky factors and the threes/rest correlation.
    {} when missing (build() then projects nothing and says so)."""
    global _X
    if _X is not None:
        return _X
    try:
        with open(os.path.join(DATA_DIR, "params.json")) as fh:
            _X = _prepare(json.load(fh))
    except (OSError, ValueError) as e:
        errlog.note("NBADFS-params", e)
        _X = {}
    return _X


def _prepare(X):
    """Cholesky factors (pure Python) of the fitted covariance blocks."""
    X = dict(X)
    cop = X.get("copula") or {}
    if cop.get("team_cov"):
        X["_LT"] = _cholesky(cop["team_cov"])
    if cop.get("player_cov"):
        X["_LP"] = _cholesky(cop["player_cov"])
    X["_sigU"] = list(cop.get("sigma_u") or [0.0] * len(SIM))
    return X


_FILL = None
# the fill-scale bins the measured bias table uses (research/nba_dfs_proj_backtest.py FILL_BINS)
FILL_BINS = ((0.0, 0.95), (0.95, 1.05), (1.05, 1.15), (1.15, 1.30), (1.30, 9.0))


def fill_params():
    """research/data/nba_dfs_proj/fill_headroom.json: the opt-in headroom fill (H, gamma, chosen on 2024-25)
    and the measured bias of both fills by fill scale and rank. {} when missing."""
    global _FILL
    if _FILL is not None:
        return _FILL
    try:
        with open(os.path.join(DATA_DIR, "fill_headroom.json")) as fh:
            _FILL = json.load(fh)
    except (OSError, ValueError) as e:
        errlog.note("NBADFS-fill", e)
        _FILL = {}
    return _FILL


# What the label does NOT say, carried with it on every payload (meta["validation"]["caveats"]) so a surface that
# prints the label can print these beside it (the review of the read, 2026-12-02; the report's "Limits"):
CAVEATS = (
    "Registration: the held-out rows (outcomes and every baseline's figures) were built 25 minutes BEFORE the rule "
    "was committed, so the pool thresholds, the baselines and the tail band were fixed while they were on disk "
    "(unsimulated); the code applying the rule (decide, report) was written after the read.",
    "Announced absences were treated as known before the lock in the test: an upper bound on what production, "
    "reading ESPN's report, can know (a late scratch is a miss here).",
    "The play model was fitted on DRESSED players: for a two-way or other undressed player in the pool, P(play) is "
    "overstated.",
    "The 240-minute fill over-deals a depleted team's stars (measured +12 minutes at a fill scale of 1.30 or more); "
    "such rows carry minutes_fill_far.",
    "2026-27 projections run 0.66 fantasy points high on average, and double-double probabilities run high in the "
    "0.2-0.5 range on its small sample.",
)


def validation_label():
    """The committed verdict of the pre-registered backtest rule (research/
    reports/nba_dfs_proj.md): {"label": "unproven" | "validated_mean" |
    "validated", "detail": ..., "caveats": [...]}. "unproven" when the file is
    missing. A fresh dict each call (callers may annotate it)."""
    global _VAL
    if _VAL is None:
        try:
            with open(os.path.join(DATA_DIR, "validation.json")) as fh:
                v = json.load(fh)
            _VAL = {"label": v.get("label") or "unproven", "detail": v.get("summary") or ""}
        except (OSError, ValueError) as e:
            errlog.note("NBADFS-validation", e)
            _VAL = {"label": "unproven", "detail": "no committed backtest verdict"}
    return dict(_VAL, caveats=list(CAVEATS))


def _cholesky(A):
    n = len(A)
    L = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = A[i][j] - sum(L[i][k] * L[j][k] for k in range(j))
            if i == j:
                L[i][j] = math.sqrt(max(s, 1e-12))
            else:
                L[i][j] = s / L[j][j]
    return L


# ---- small pure-Python helpers ------------------------------------------------------------
_SQRT2 = math.sqrt(2.0)


def _phi(z):
    return 0.5 * math.erfc(-z / _SQRT2)


def count_cdf(mu, var, cap=400):
    """[P(Y <= k)] for k = 0.. of a negative binomial with mean mu and variance
    var (Poisson when var <= mu), until the tail is under 1e-10; the last entry
    is set to 1 so an inverse lookup always lands."""
    mu = max(mu, 1e-9)
    out = []
    if var <= mu * (1.0 + 1e-9):
        pm = math.exp(-mu)
        c = 0.0
        k = 0
        while True:
            c += pm
            out.append(c)
            k += 1
            if c >= 1.0 - 1e-10 or k >= cap:
                break
            pm *= mu / k
    else:
        r = mu * mu / (var - mu)
        p = r / (r + mu)
        q = 1.0 - p
        pm = math.exp(r * math.log(p))
        c = 0.0
        k = 0
        while True:
            c += pm
            out.append(c)
            k += 1
            if c >= 1.0 - 1e-10 or k >= cap:
                break
            pm *= (k - 1 + r) / k * q
    out[-1] = 1.0
    return out


def oth_var(mu_pts, mu_t, disp_pts, disp_t, r_to):
    """Variance of the rest of the points (pts - 3 x 3PM) so that 3 x 3PM + rest
    keeps the engine's fitted points variance given minutes (phi mu + kappa mu^2),
    with the measured count correlation r_to between threes and the rest:
    V = 9 v_t + s^2 + 6 r s_t s  ->  s = -3 r s_t + sqrt(9 r^2 v_t - 9 v_t + V).
    Never below the Poisson floor (the rest's mean)."""
    V = disp_pts[0] * mu_pts + disp_pts[1] * mu_pts * mu_pts
    vt = disp_t[0] * mu_t + disp_t[1] * mu_t * mu_t
    mu_o = max(1e-9, mu_pts - 3.0 * mu_t)
    st = math.sqrt(max(vt, 0.0))
    rad = 9.0 * r_to * r_to * vt - 9.0 * vt + V
    s = -3.0 * r_to * st + math.sqrt(rad) if rad > 0 else 0.0
    return max(mu_o, s * s)


def _quantile(sorted_vals, q):
    """Linear interpolation between order statistics (type 7)."""
    n = len(sorted_vals)
    if not n:
        return None
    h = (n - 1) * q
    lo = int(math.floor(h))
    hi = min(n - 1, lo + 1)
    return sorted_vals[lo] + (h - lo) * (sorted_vals[hi] - sorted_vals[lo])


def node_draw(nodes, u):
    """The minutes ratio at quantile u: piecewise linear through the engine's
    equal-mass nodes (node i at (i + 0.5) / n), flat beyond the end nodes."""
    n = len(nodes)
    x = u * n - 0.5
    if x <= 0.0:
        return nodes[0]
    if x >= n - 1:
        return nodes[-1]
    i = int(x)
    return nodes[i] + (x - i) * (nodes[i + 1] - nodes[i])


def water_fill(raw, total, cap):
    """Scale `raw` (>= 0) to sum `total`, no entry above `cap`: entries that the
    common scale would push past the cap are set to it and the rest rescaled.
    Exact when len(raw) x cap >= total; otherwise every entry is the cap."""
    n = len(raw)
    out = [0.0] * n
    free = [i for i in range(n)]
    rem = float(total)
    while free:
        s = sum(raw[i] for i in free)
        if s <= 0.0:
            share = rem / len(free)
            if share <= cap:
                for i in free:
                    out[i] = share
                return out
            for i in free:
                out[i] = cap
            return out
        c = rem / s
        over = [i for i in free if raw[i] * c > cap]
        if not over:
            for i in free:
                out[i] = raw[i] * c
            return out
        for i in over:
            out[i] = cap
            rem -= cap
        free = [i for i in free if i not in over]
        if rem <= 0.0:
            return out
    return out


def headroom_fill(raw, total, cap, H, gamma):
    """The MEASURED alternative to the proportional fill (opt-in, X["fill"]["mode"] == "headroom"; NOT the
    validated default -- research/reports/nba_dfs_proj.md, "The 240 fill"). The registered fill scales every
    man's draw by one factor, so a short-handed team's missing minutes went mostly to its stars: on 2024-25 the
    top man ran +7.9 minutes high at a fill scale of 1.15-1.30 and +11.9 at 1.30+, where the engine's own
    minutes were within ~1 (2025-26, descriptive after the read: +6.5 / +12.2). Here the difference D = total -
    sum(raw) is dealt by headroom: a man's share of an ADDITION is (H - his draw)^gamma, of a CUT his draw x
    (1 - his draw / H)^gamma -- the bench moves, the 36-minute star barely does. Exact: the result sums to
    `total`, every entry in [0, cap] (clipped men leave the pool and the rest is dealt again); when no man can
    move, the proportional fill decides."""
    n = len(raw)
    out = [float(r) for r in raw]
    free = set(range(n))
    D = float(total) - sum(out)
    for _ in range(n + 1):
        if abs(D) < 1e-12 or not free:
            break
        if D > 0:
            w = {i: max(0.0, H - out[i]) ** gamma for i in free}
        else:
            w = {i: out[i] * max(0.0, 1.0 - out[i] / H) ** gamma for i in free}
        sw = sum(w.values())
        if sw <= 0.0:
            # no headroom left among the men still free (all at or past H): the REMAINDER goes in proportion to
            # their current minutes -- never a restart that would throw away what was already dealt
            w = {i: out[i] for i in free}
            sw = sum(w.values())
        if sw <= 0.0:
            w = {i: 1.0 for i in free}
            sw = float(len(free))
        clipped = []
        for i in free:
            v = out[i] + D * w[i] / sw
            if v > cap:
                clipped.append((i, cap))
            elif v < 0.0:
                clipped.append((i, 0.0))
        if not clipped:
            for i in free:
                out[i] += D * w[i] / sw
            D = 0.0
            break
        for i, v in clipped:
            D -= v - out[i]
            out[i] = v
            free.discard(i)
    if abs(D) > 1e-9:
        return water_fill(raw, total, cap)
    return out


# ---- known-out reasons and the play model -----------------------------------------------------
def known_out(reason):
    """A box DNP reason a pre-game report announces (injury, illness, rest, not
    with team, suspension, G League, personal) -- everything but the coach's
    decision, which no report shows before the tip."""
    r = (reason or "").upper()
    return bool(r) and "COACH" not in r


def appearances(entries, day, keep=10):
    """{pid: [played 0/1, ...]} -- each player's last `keep` box listings
    (oldest first) in games dated strictly before `day` (`entries` carry
    "day"), DNPs a pre-game report would have announced (known_out) left out:
    the play model's own history. A listing is the box's athlete row: dressed,
    played or a coach's DNP."""
    import nba_matchup_data as D
    hist = {}
    for e in sorted((e for e in entries if e["day"] < day), key=lambda e: (e["day"], e["id"])):
        dnp = e.get("dnp") or {}
        for pid, r in e["players"].items():
            played = r[D.PI["played"]]
            if not played and known_out(dnp.get(pid)):
                continue
            h = hist.setdefault(pid, [])
            h.append(1 if played else 0)
            if len(h) > keep:
                del h[0]
    return hist


def play_features(app, m_hat, days, st_e, missed_last):
    """The play model's inputs (fit and production share them)."""
    n = len(app or [])
    rec = (sum(app) + 1.0) / (n + 2.0) if n else 0.5
    return [1.0, rec, min(n, 10) / 10.0, min(m_hat, 40.0) / 36.0, math.log1p(min(max(days, 0), 60)), st_e,
            missed_last]


def p_play(X, feats):
    beta = (X.get("play") or {}).get("beta")
    if not beta:
        return 1.0
    z = sum(b * f for b, f in zip(beta, feats))
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


# ---- the engine's per-player inputs ------------------------------------------------------------
def engine_inputs(P, book, sn, team, opp, home, ctx, hist, day):
    """One player's numbers from the Matchups NBA engine, exactly as
    nba_matchup.predict computes them (guarded): the shipped per-minute rates
    of all seven stats, their sampling SE (log scale), the shipped minutes
    projection and its nodes, the dispersions, his starter rate and history."""
    import nba_matchup as NM
    import nba_matchup_profiles as M
    own_t, opp_t = book.team(team), book.team(opp)
    nets = (NM.net_rating(own_t, P), NM.net_rating(opp_t, P))
    own_tg = book.teams[team].tg if team in book.teams else 0
    mrow = NM.minutes_row(sn, team, own_tg, sn["pos"], ctx, nets[0], nets[1])
    _ship, mm = NM._shipped(P)
    m_hat = NM.pred_minutes(mrow, P["min_beta6"] if mm == "m6" else P["min_beta"], m6=(mm == "m6"))
    nodes = NM.min_nodes(m_hat, P, "min_dist6" if mm == "m6" else "min_dist")
    fe = NM.features(sn, own_t, opp_t, P, home, ctx={"tm_out": NM.tm_out_x(ctx)})
    day_n = M._day(day)
    for m in NM.MARKETS:
        # rung 5 (comparables) where the shipped model carries it (rebounds): the same
        # history and score predict() reads; a market without it never reads it
        if "comp" in (P["coefs"].get(m) or {}):
            vec = NM.comp_vector(fe["chan"], m, P)
            h = [(d, v[m], math.log((st[m] + 0.5) / (E[m] + 0.5)), mins, None)
                 for (d, _o, mins, st, E, v, _g) in hist]
            fe["x"][m]["comp"] = NM.comparables(h, vec, day_n, m)[0]
    r0 = {s: fe["rates"][s][0] for s in fe["rates"]}
    rate = {m: NM._rate_with(r0[m], P["coefs"][m], fe["x"][m]) for m in NM.MARKETS + NM.AUX}
    se = {}
    for s in STATS:
        rr, den, _own = fe["rates"][s]
        se[s] = math.sqrt(P["disp"][s][0] / max(1.0, rr * (den + P["rate_W"][s][2])))
    g_hist = sn["cur"][M.PS["g"]] + sn["prev"][M.PS["g"]]
    return {"rate": rate, "se": se, "m_hat": m_hat, "nodes": list(nodes), "st_e": sn["st_e"],
            "disp": {s: tuple(P["disp"][s][:2]) for s in STATS}, "g_hist": g_hist,
            "traded": mrow["traded"], "missed_last": mrow["missed_last"], "days": sn["days"],
            "missed": own_tg - sn["last_tg"] if sn["team"] == team else None, "pos": sn["pos"],
            "tm_out": (ctx.get("who") or [])}


def hist_fppg(hist, season_start_dn):
    """His season-to-date DraftKings points per game played, rebuilt from the
    engine's per-game logs (ESPN box scores) -- NOT DraftKings' own
    AvgPointsPerGame, which is kept apart when the pool supplies it."""
    vals = [dk_score(h[3]) for h in hist if h[0] >= season_start_dn and h[2] > 0]
    if not vals:
        return {"value": None, "games": 0}
    return {"value": round(sum(vals) / len(vals), 2), "games": len(vals)}


# ---- the simulation ---------------------------------------------------------------------------
class Part:
    """One man in a team's minutes. proj False = a debut (no history): he takes
    minutes from the fill, his stats are not projected."""
    __slots__ = ("key", "side", "m_hat", "nodes", "pp", "rate", "disp", "proj", "out", "tabs", "st_e", "mu_o")

    def __init__(self, key, side, m_hat, nodes, pp, rate=None, disp=None, out=False, st_e=0.0):
        self.key, self.side, self.m_hat, self.nodes, self.pp = key, side, m_hat, nodes, pp
        self.rate, self.disp, self.proj, self.out, self.st_e = rate, disp, rate is not None, out, st_e
        self.tabs = [dict() for _ in SIM]
        if rate is not None:
            self.mu_o = max(0.05 * rate["pts"], rate["pts"] - 3.0 * rate["tpm"])

    def table(self, k, b, r_to):
        t = self.tabs[k].get(b)
        if t is None:
            m = b * MIN_BIN
            s = SIM[k]
            if s == "oth":
                mu = self.mu_o * m
                var = oth_var(self.rate["pts"] * m, self.rate["tpm"] * m, self.disp["pts"], self.disp["tpm"], r_to)
            else:
                mu = self.rate[s] * m
                ph, ka = self.disp[s]
                var = ph * mu + ka * mu * mu
            t = self.tabs[k][b] = count_cdf(mu, var)
        return t


def script_loading(a, st_e):
    """A man's loading on a script draw: a x (2 x starter rate - 1), so a
    regular starter's minutes rise and fall with the other starters' and
    against the bench's (a blowout sits them all)."""
    return max(-0.69, min(0.69, a * (2.0 * st_e - 1.0)))


def _team_minutes(parts, rng, X, B=0.0, a=0.0, Bt=0.0, at=0.0):
    """One world's minutes for one team: who plays (each by his P(play); at
    least five, the likeliest added when the draw leaves fewer), each player's
    draw from his nodes at the quantile Phi(lg B + lt Bt + sqrt(1 - lg^2 - lt^2) e)
    (B the game's script draw, shared by both teams; Bt this team's own; the
    loadings script_loading of the fitted a and at), the 240-minute fill with
    the 48 cap. Returns {index: regulation minutes}."""
    playing = [i for i, p in enumerate(parts) if rng.random() < p.pp]
    if len(playing) < 5:
        rest = sorted((i for i in range(len(parts)) if i not in playing), key=lambda i: (-parts[i].pp, i))
        playing += rest[:5 - len(playing)]
        playing.sort()
    raw = []
    for i in playing:
        e = rng.gauss(0.0, 1.0)
        lg = script_loading(a, parts[i].st_e) if a else 0.0
        lt = script_loading(at, parts[i].st_e) if at else 0.0
        u = _phi(lg * B + lt * Bt + math.sqrt(max(0.0, 1.0 - lg * lg - lt * lt)) * e)
        raw.append(parts[i].m_hat * node_draw(parts[i].nodes, u))
    fill = X.get("fill") or {}
    if fill.get("mode") == "headroom":
        mins = headroom_fill(raw, REG_MINUTES, MAX_REG, fill["H"], fill["gamma"])
    else:
        mins = water_fill(raw, REG_MINUTES, MAX_REG)        # the registered, validated fill
    return dict(zip(playing, mins))


# a debut's per-minute volume in the conservation sums: the league's per-minute rates
# (nba_matchup_profiles.LEAGUE_PER_MIN, 2022-23 + 2023-24), points less three threes for the rest
_DEBUT_VOL = (0.0532, 0.4710 - 3 * 0.0532, 0.1849, 0.1074, 0.0313, 0.0219, 0.0596)


def _volume_rates(p):
    if not p.proj:
        return _DEBUT_VOL
    r = p.rate
    return (r["tpm"], p.mu_o, r["reb"], r["ast"], r["stl"], r["blk"], r["tov"])


def simulate(game, X, n, rng):
    """Play `n` worlds of one game. game = {"parts": [[home Parts], [away Parts]]}.
    Returns per (side, index) {"fp": [n] or None, "min": [n], "sums": {...}}:
    fantasy points for every Part with out=True, minutes for all.

    Pass 1 draws every world's minutes (overtime, the game's and each team's
    script draws, who plays, the 240 fill). Pass 2 draws the stat lines: the
    copula's latent normals (team block shared by teammates and correlated
    across the floor, the sum-to-zero competition term, the player block),
    each turned into a count by the engine's own distribution at his minutes
    times the team's CONSERVATION factor for that stat -- (the team's expected
    volume / this world's volume at its minutes) ^ eta: when a high-usage man
    plays less (foul trouble, an early exit, a blowout's bench), the men on the
    floor take part of his usage, as the 2024-25 box scores show (fit)."""
    LT, LP, sigU = X["_LT"], X["_LP"], X["_sigU"]
    cop = X["copula"]
    r_to = cop.get("r_tpm_oth", 0.0)
    ot = X.get("overtime") or {}
    p_ot, p_more = ot.get("p_ot", 0.0), ot.get("p_more", 0.0)
    K = len(SIM)
    nU = [k for k in range(K) if sigU[k] > 0.0]
    sa = (X.get("script") or {}).get("a", 0.0)
    st_a = (X.get("script") or {}).get("a_team", 0.0)
    eta = (X.get("conserve") or {}).get("eta", 0.0)
    res = {}
    for s in (0, 1):
        for i, p in enumerate(game["parts"][s]):
            res[(s, i)] = {"fp": [0.0] * n if p.out else None, "min": [0.0] * n,
                           "sums": {"pts": 0.0, "reb": 0.0, "ast": 0.0, "tpm": 0.0, "stl": 0.0, "blk": 0.0, "tov": 0.0,
                                    "dd": 0, "td": 0, "played": 0, "fp_played": 0.0, "min_played": 0.0}}
    gauss = rng.gauss
    # pass 1: minutes
    worlds = []
    for w in range(n):
        k_ot = 0
        if rng.random() < p_ot:
            k_ot = 1
            while k_ot < 4 and rng.random() < p_more:
                k_ot += 1
        B = gauss(0.0, 1.0)
        ms = []
        for s in (0, 1):
            parts = game["parts"][s]
            if not parts:
                ms.append({})
                continue
            mins = _team_minutes(parts, rng, X, B, sa, gauss(0.0, 1.0), st_a)
            if k_ot:
                idx = list(mins)
                extra = water_fill([mins[i] * mins[i] for i in idx], OT_TEAM_MINUTES * k_ot, OT_MAN_MAX * k_ot)
                for i, e in zip(idx, extra):
                    mins[i] += e
            ms.append(mins)
        worlds.append(ms)
    # each team's expected volume per stat: the worlds' mean of sum(rate x minutes)
    vr = [[_volume_rates(p) for p in game["parts"][s]] for s in (0, 1)]
    ref = [[0.0] * K for _ in (0, 1)]
    if eta:
        for ms in worlds:
            for s in (0, 1):
                for i, m in ms[s].items():
                    v = vr[s][i]
                    for k in range(K):
                        ref[s][k] += v[k] * m
        ref = [[x / n for x in ref[s]] for s in (0, 1)]
    # pass 2: stat lines
    for w in range(n):
        g = [gauss(0.0, 1.0) for _ in range(2 * K)]
        T = [sum(LT[a][b] * g[b] for b in range(a + 1)) for a in range(2 * K)]
        for s in (0, 1):
            parts = game["parts"][s]
            mins = worlds[w][s]
            if not mins:
                continue
            f = [1.0] * K
            if eta:
                for k in range(K):
                    vol = sum(vr[s][i][k] * m for i, m in mins.items())
                    if vol > 0 and ref[s][k] > 0:
                        f[k] = (ref[s][k] / vol) ** eta
            projp = [i for i in mins if parts[i].proj]
            U = {}
            if nU and len(projp) > 1:
                c = math.sqrt(len(projp) / (len(projp) - 1.0))
                for k in nU:
                    v = [gauss(0.0, 1.0) for _ in projp]
                    mv = sum(v) / len(v)
                    for i, x in zip(projp, v):
                        U[(i, k)] = (x - mv) * c * sigU[k]
            Ts = T[s * K:(s + 1) * K]
            for i, m in mins.items():
                r = res[(s, i)]
                r["min"][w] = m
                p = parts[i]
                if not p.proj:
                    continue
                e = [gauss(0.0, 1.0) for _ in range(K)]
                if not p.out:
                    continue
                y = [0] * K
                for k in range(K):
                    z = Ts[k] + sum(LP[k][j] * e[j] for j in range(k + 1)) + U.get((i, k), 0.0)
                    y[k] = bisect.bisect_left(p.table(k, int(m * f[k] / MIN_BIN + 0.5), r_to), _phi(z))
                fp, dd, td = _score7(*y)
                r["fp"][w] = fp
                sm = r["sums"]
                sm["pts"] += 3 * y[0] + y[1]
                sm["tpm"] += y[0]
                sm["reb"] += y[2]
                sm["ast"] += y[3]
                sm["stl"] += y[4]
                sm["blk"] += y[5]
                sm["tov"] += y[6]
                sm["dd"] += dd
                sm["td"] += td
                sm["played"] += 1
                sm["fp_played"] += fp
                sm["min_played"] += m
    return res


# ---- the owner's minutes limits: a FORK of the minutes pass (2026-12-03) ----------------------------------------
# simulate, _team_minutes, water_fill and headroom_fill are frozen by two registrations (research/reports/
# nba_dfs_proj.md, PREREG and PREREG2: "simulate, headroom_fill and their helpers as committed"), and the registered
# reads simulate at read time with whatever source is on disk -- so a per-man cap is NOT an edit to them. It is this
# fork: the same draws in the same order, the fill replaced only for a team whose playing men include a capped
# one, and the stat pass (everything from "each team's expected volume" down) copied line for line from simulate
# (tests/guards_auto_nba_dfs_proj.py holds the two texts equal and holds caps={} to simulate draw for draw).
# How a capped man's minutes are dealt to his teammates is the registered fill's own arithmetic, NOT validated for
# this use: every figure built through here says so (build's meta["minutes_caps"]).
def water_fill_caps(raw, total, caps):
    """water_fill with one cap a man: scale `raw` (>= 0) to sum `total`, entry i never above caps[i]; the entries
    the common scale would push past their caps are set to them and the rest rescaled. Exact when sum(caps) >=
    total; otherwise every entry is its cap (the total falls short, and the caller must know). With every cap
    equal it is water_fill's own arithmetic, operation for operation."""
    n = len(raw)
    out = [0.0] * n
    free = [i for i in range(n)]
    rem = float(total)
    while free:
        s = sum(raw[i] for i in free)
        if s <= 0.0:
            # nothing to scale: deal the rest evenly, the men whose cap is under the even share held to it
            while free:
                share = rem / len(free)
                over = [i for i in free if caps[i] < share]
                if not over:
                    for i in free:
                        out[i] = share
                    return out
                for i in over:
                    out[i] = caps[i]
                    rem -= caps[i]
                free = [i for i in free if i not in over]
            return out
        c = rem / s
        over = [i for i in free if raw[i] * c > caps[i]]
        if not over:
            for i in free:
                out[i] = raw[i] * c
            return out
        for i in over:
            out[i] = caps[i]
            rem -= caps[i]
        free = [i for i in free if i not in over]
        if rem <= 0.0:
            return out
    return out


def _fill_capped(raw, caps, X):
    """One team's regulation minutes under per-man caps, through the fill the engine is set to: the proportional
    fill with a cap a man (water_fill_caps), or -- X["fill"]["mode"] == "headroom" -- the headroom fill over the
    men not held at their cap (a man it would put past his cap is set to it and the rest dealt again)."""
    fill = X.get("fill") or {}
    if fill.get("mode") != "headroom":
        return water_fill_caps(raw, REG_MINUTES, caps)
    n = len(raw)
    out = [0.0] * n
    held = {i for i in range(n) if caps[i] <= 0.0}
    for _ in range(n + 1):
        free = [i for i in range(n) if i not in held]
        if not free:
            break
        rem = REG_MINUTES - sum(caps[i] for i in held)
        got = headroom_fill([min(raw[i], caps[i]) for i in free], max(0.0, rem), MAX_REG, fill["H"], fill["gamma"])
        over = [i for i, g in zip(free, got) if g > caps[i] + 1e-9]
        if not over:
            for i, g in zip(free, got):
                out[i] = g
            break
        held.update(over)
    for i in held:
        out[i] = caps[i]
    return out


def _team_minutes_capped(parts, rng, X, B=0.0, a=0.0, Bt=0.0, at=0.0, caps=None):
    """_team_minutes with the owner's minutes limits: `caps` {index in parts: the most minutes he may play}. The
    draws are _team_minutes' own, in its order (who plays, then each man's node draw), so a team none of whose
    playing men is capped gets _team_minutes' answer exactly. One addition: when the men playing cannot reach 240
    under their caps (five play and one is limited), the likeliest men left (P(play) > 0) join until they can --
    a coach plays someone. Returns ({index: regulation minutes}, {index: cap}
    for the capped men who play)."""
    caps = caps or {}
    playing = [i for i, p in enumerate(parts) if rng.random() < p.pp]
    if len(playing) < 5:
        rest = sorted((i for i in range(len(parts)) if i not in playing), key=lambda i: (-parts[i].pp, i))
        playing += rest[:5 - len(playing)]
        playing.sort()
    live = {i: max(0.0, float(caps[i])) for i in playing if i in caps}     # his limit for the whole game

    def draw(i):
        e = rng.gauss(0.0, 1.0)
        lg = script_loading(a, parts[i].st_e) if a else 0.0
        lt = script_loading(at, parts[i].st_e) if at else 0.0
        u = _phi(lg * B + lt * Bt + math.sqrt(max(0.0, 1.0 - lg * lg - lt * lt)) * e)
        return parts[i].m_hat * node_draw(parts[i].nodes, u)
    raw = [draw(i) for i in playing]
    if not live:
        fill = X.get("fill") or {}
        if fill.get("mode") == "headroom":
            mins = headroom_fill(raw, REG_MINUTES, MAX_REG, fill["H"], fill["gamma"])
        else:
            mins = water_fill(raw, REG_MINUTES, MAX_REG)
        return dict(zip(playing, mins)), live
    mins = _fill_capped(raw, [min(MAX_REG, live.get(i, MAX_REG)) for i in playing], X)
    if sum(mins) < REG_MINUTES - 1e-9:
        # every man playing is at his cap and the team is short of 240: the likeliest men left come in, one at a
        # time (their draws come AFTER the others', so a world the caps do not bind takes no extra draw)
        got = dict(zip(playing, raw))
        for i in sorted((i for i in range(len(parts)) if i not in got and parts[i].pp > 0.0),
                        key=lambda i: (-parts[i].pp, i)):
            got[i] = draw(i)
            if i in caps:
                live[i] = max(0.0, float(caps[i]))
            playing = sorted(got)
            mins = _fill_capped([got[k] for k in playing], [min(MAX_REG, live.get(k, MAX_REG)) for k in playing], X)
            if sum(mins) >= REG_MINUTES - 1e-9:
                break
    return dict(zip(playing, mins)), live


def simulate_capped(game, X, n, rng, caps):
    """simulate with the owner's minutes limits: `caps` {(side, index): the most minutes he may play in a game,
    overtime included}. With no caps it IS simulate, draw for draw. A capped man never passes his limit in any
    world; the minutes he does not play go to his teammates through the fill (the team still plays 240, and 25 a
    man-capped overtime period, whenever the men playing can hold them); his stat line is drawn at his capped
    minutes and his teammates' at theirs, by simulate's own stat pass. NOT validated: the registered tests never
    saw a limit (see the note above water_fill_caps)."""
    caps = caps or {}
    side_caps = [{i: c for (s2, i), c in caps.items() if s2 == s} for s in (0, 1)]
    LT, LP, sigU = X["_LT"], X["_LP"], X["_sigU"]
    cop = X["copula"]
    r_to = cop.get("r_tpm_oth", 0.0)
    ot = X.get("overtime") or {}
    p_ot, p_more = ot.get("p_ot", 0.0), ot.get("p_more", 0.0)
    K = len(SIM)
    nU = [k for k in range(K) if sigU[k] > 0.0]
    sa = (X.get("script") or {}).get("a", 0.0)
    st_a = (X.get("script") or {}).get("a_team", 0.0)
    eta = (X.get("conserve") or {}).get("eta", 0.0)
    res = {}
    for s in (0, 1):
        for i, p in enumerate(game["parts"][s]):
            res[(s, i)] = {"fp": [0.0] * n if p.out else None, "min": [0.0] * n,
                           "sums": {"pts": 0.0, "reb": 0.0, "ast": 0.0, "tpm": 0.0, "stl": 0.0, "blk": 0.0, "tov": 0.0,
                                    "dd": 0, "td": 0, "played": 0, "fp_played": 0.0, "min_played": 0.0}}
    gauss = rng.gauss
    # pass 1: minutes
    worlds = []
    for w in range(n):
        k_ot = 0
        if rng.random() < p_ot:
            k_ot = 1
            while k_ot < 4 and rng.random() < p_more:
                k_ot += 1
        B = gauss(0.0, 1.0)
        ms = []
        for s in (0, 1):
            parts = game["parts"][s]
            if not parts:
                ms.append({})
                continue
            mins, live = _team_minutes_capped(parts, rng, X, B, sa, gauss(0.0, 1.0), st_a, side_caps[s])
            if k_ot:
                idx = list(mins)
                if not live:
                    extra = water_fill([mins[i] * mins[i] for i in idx], OT_TEAM_MINUTES * k_ot, OT_MAN_MAX * k_ot)
                else:
                    # a capped man's overtime is what his limit leaves him
                    extra = water_fill_caps([mins[i] * mins[i] for i in idx], OT_TEAM_MINUTES * k_ot,
                                            [min(OT_MAN_MAX * k_ot, max(0.0, live[i] - mins[i])) if i in live
                                             else OT_MAN_MAX * k_ot for i in idx])
                for i, e in zip(idx, extra):
                    mins[i] += e
            ms.append(mins)
        worlds.append(ms)
    # each team's expected volume per stat: the worlds' mean of sum(rate x minutes)
    vr = [[_volume_rates(p) for p in game["parts"][s]] for s in (0, 1)]
    ref = [[0.0] * K for _ in (0, 1)]
    if eta:
        for ms in worlds:
            for s in (0, 1):
                for i, m in ms[s].items():
                    v = vr[s][i]
                    for k in range(K):
                        ref[s][k] += v[k] * m
        ref = [[x / n for x in ref[s]] for s in (0, 1)]
    # pass 2: stat lines
    for w in range(n):
        g = [gauss(0.0, 1.0) for _ in range(2 * K)]
        T = [sum(LT[a][b] * g[b] for b in range(a + 1)) for a in range(2 * K)]
        for s in (0, 1):
            parts = game["parts"][s]
            mins = worlds[w][s]
            if not mins:
                continue
            f = [1.0] * K
            if eta:
                for k in range(K):
                    vol = sum(vr[s][i][k] * m for i, m in mins.items())
                    if vol > 0 and ref[s][k] > 0:
                        f[k] = (ref[s][k] / vol) ** eta
            projp = [i for i in mins if parts[i].proj]
            U = {}
            if nU and len(projp) > 1:
                c = math.sqrt(len(projp) / (len(projp) - 1.0))
                for k in nU:
                    v = [gauss(0.0, 1.0) for _ in projp]
                    mv = sum(v) / len(v)
                    for i, x in zip(projp, v):
                        U[(i, k)] = (x - mv) * c * sigU[k]
            Ts = T[s * K:(s + 1) * K]
            for i, m in mins.items():
                r = res[(s, i)]
                r["min"][w] = m
                p = parts[i]
                if not p.proj:
                    continue
                e = [gauss(0.0, 1.0) for _ in range(K)]
                if not p.out:
                    continue
                y = [0] * K
                for k in range(K):
                    z = Ts[k] + sum(LP[k][j] * e[j] for j in range(k + 1)) + U.get((i, k), 0.0)
                    y[k] = bisect.bisect_left(p.table(k, int(m * f[k] / MIN_BIN + 0.5), r_to), _phi(z))
                fp, dd, td = _score7(*y)
                r["fp"][w] = fp
                sm = r["sums"]
                sm["pts"] += 3 * y[0] + y[1]
                sm["tpm"] += y[0]
                sm["reb"] += y[2]
                sm["ast"] += y[3]
                sm["stl"] += y[4]
                sm["blk"] += y[5]
                sm["tov"] += y[6]
                sm["dd"] += dd
                sm["td"] += td
                sm["played"] += 1
                sm["fp_played"] += fp
                sm["min_played"] += m
    return res


def summarize(r, n, salary=None):
    """The row's numbers from one man's simulated worlds."""
    fp = r["fp"]
    srt = sorted(fp)
    mean = sum(fp) / n
    var = sum((x - mean) ** 2 for x in fp) / max(1, n - 1)
    sd = math.sqrt(var)
    ms = sorted(r["min"])
    sm = r["sums"]
    pl = sm["played"]
    q = {"mean": mean, "median": _quantile(srt, 0.5), "p10": _quantile(srt, 0.1), "p25": _quantile(srt, 0.25),
         "p75": _quantile(srt, 0.75), "p90": _quantile(srt, 0.9), "p95": _quantile(srt, 0.95), "sd": sd}
    out = {"fp": {k: round(v, 3) for k, v in q.items()},
           "minutes": {"mean": round(sum(r["min"]) / n, 2), "p10": round(_quantile(ms, 0.1), 2),
                       "p50": round(_quantile(ms, 0.5), 2), "p90": round(_quantile(ms, 0.9), 2),
                       "p_play": round(pl / n, 4),
                       "mean_if_plays": round(sm["min_played"] / pl, 2) if pl else None},
           "stats": {k: round(sm[k] / n, 3) for k in STATS},
           "dd_prob": round(sm["dd"] / n, 4), "td_prob": round(sm["td"] / n, 4),
           "fp_per_min": round(sm["fp_played"] / sm["min_played"], 4) if sm["min_played"] > 0 else None,
           "value_per_k": (round(mean / (salary / 1000.0), 3) if salary else None),
           "sim_se": {"mean": round(sd / math.sqrt(n), 3),
                      "dd_prob": round(math.sqrt(max(sm["dd"] / n * (1 - sm["dd"] / n), 0.0) / n), 4)}}
    return out


# ---- inputs from the pool ----------------------------------------------------------------------
_SEV = {"out": 5, "doubtful": 4, "questionable": 3, "unknown": 2, "probable": 1, "active": 0}
_VALUE_OF = {"out": "out", "doubtful": "questionable", "questionable": "questionable", "probable": "questionable",
             "active": "active", "unknown": "unknown"}


def norm_status(s):
    """A pool's status word -> out / doubtful / questionable / probable / active / unknown
    (nba_availability's levels)."""
    t = (s or "").strip().lower()
    if t in ("o", "out", "ir", "inj", "injured", "suspended", "susp", "na", "nwt", "inactive", "ofs"):
        return "out"
    if t in ("d", "doubtful"):
        return "doubtful"
    if t in ("q", "questionable", "gtd", "game time decision", "day-to-day", "dtd"):
        return "questionable"
    if t in ("p", "probable"):
        return "probable"
    if t in ("active", "none", "healthy", "a"):
        return "active"
    return "unknown"


def effective_status(board_status, pool_status):
    """The status a row carries: the board's record (ESPN's report as the board read it -- the canonical
    status, nba_projection) unless the pool's own word is MORE severe (DraftKings marking a man out after the
    board's read), in which case a copy that says so. An empty or unknown pool word never softens the board's."""
    import nba_availability as AV
    base = dict(board_status or {})
    if not base:
        base = {"value": "unknown", "level": "unknown", "source": "no status record on the board"}
    lv_b = AV.level_of(base)
    lv_p = norm_status(pool_status)
    if lv_p in ("unknown", "active") or _SEV[lv_p] <= _SEV[lv_b]:
        return base
    return dict(base, level=lv_p, value=_VALUE_OF[lv_p], pool=pool_status,
                source=f"the DraftKings pool's status '{pool_status}' (more severe than {base.get('source') or 'the board'})")


def _norm_name(n):
    import nba_projection as NP
    return NP._norm(n)


def _store_pid(store, name, team):
    """The ESPN id the simulation store filed a pool name under, or None. A store keyed before the initials fix
    (nba_projection._norm, 2026-12-04) holds "p j washington|DAL" where the key is now "pj washington|DAL": its keys
    are re-normalized the same way when the direct one misses, so a store built earlier the same day still answers."""
    names = store.get("names") or {}
    key = f"{_norm_name(name)}|{_espn_team(team)}"
    if key in names:
        return names[key]
    for k, v in names.items():
        nm, _, tm = k.rpartition("|")
        if f"{_norm_name(nm)}|{tm}" == key:
            return v
    return None


def _espn_team(code):
    import nba_projection as NP
    c = str(code or "").upper()
    return NP._DK_TEAM.get(c, c)


def _game_seed(seed, key):
    return zlib.crc32(f"{seed}|{key}".encode()) & 0x7FFFFFFF


def _ghost_part(X, key, side):
    """A debut (no history in the two seasons held): minutes from the measured
    debut prior, stats not projected."""
    import nba_matchup as NM
    gp = X.get("debut") or {}
    m = gp.get("minutes_if_plays", 8.0)
    return Part(key, side, m, NM.min_nodes(m, NM.params(), "min_dist"), gp.get("p_play", 0.4))


# ---- the canonical baseline (nba_projection) -----------------------------------------------------
_REC_STATS = (("pts", "pts", "pts"), ("reb", "reb", "reb"), ("ast", "ast", "ast"), ("fg3m", "tpm", "tpm"))
RUNG6_BY = "nba_matchup rung 6 (teammates out)"


def record_baseline(rec):
    """(rates {pts, reb, ast, tpm}, m_hat, node ratios) off one canonical record's published distributions
    (dist.rate_adj, minutes.projected, minutes.nodes) -- rung 6 INSIDE, applied once by nba_matchup -- or None
    when the record carries no per-stat distribution (a player under the board's minutes floor, filled by the
    engine with dk_fp only)."""
    proj = (rec or {}).get("projection") or {}
    stats = proj.get("stats") or {}
    rates = {}
    for s_rec, s, _m in _REC_STATS:
        d = (stats.get(s_rec) or {}).get("dist") or {}
        if not isinstance(d.get("rate_adj"), (int, float)):
            return None
        rates[s] = float(d["rate_adj"])
    mins = proj.get("minutes") or {}
    m, nodes = mins.get("projected"), mins.get("nodes")
    if not isinstance(m, (int, float)) or m <= 0 or not nodes:
        return None
    return rates, float(m), [float(x) / m for x in nodes]


def reapply_rung6(rec, P, ctx, by):
    """Rung 6 with a DIFFERENT absence set than the board's (a man the pool rules out after the board's read,
    or a questionable man's if-out scenario), the contract's way: start from
    nba_projection.without_teammates_out(record) -- rung 6 divided back out of each rate_adj -- claim the new
    adjustment on that copy (claim_injury: a record already adjusted raises InjuryAppliedTwice, so the board's
    figure can never be multiplied a second time), then multiply the engine's own term for the new set.
    Returns (rates {pts, reb, ast, tpm}, the claimed copy)."""
    import nba_matchup as NM
    import nba_projection as NP
    wo = NP.claim_injury(NP.without_teammates_out(rec), by)
    ship, _mm = NM._shipped(P)
    x = NM.tm_out_x(ctx)
    rates = {}
    for s_rec, s, m in _REC_STATS:
        d = ((wo.get("projection") or {}).get("stats") or {}).get(s_rec, {}).get("dist") or {}
        if not d.get("teammates_out_removed"):
            raise NP.InjuryAppliedTwice(f"{rec.get('name')}: {s_rec}'s distribution still carries rung 6")
        coef = (P["coefs"].get(m) or {}).get("tm_out", 0.0) if 6 in ship.get(m, [1]) else 0.0
        rates[s] = float(d["rate_adj"]) * math.exp(coef * x[m])
    return rates, wo


# ---- the entry point ---------------------------------------------------------------------------
_ET_NOTE = ("an Eastern date, taken as the board's date: the two agree for any tip at or after 02:00 ET (00:00 MT), "
            "which NBA tips are (the earliest, international games, tip in the Eastern morning or afternoon)")


def board_date(game_date=None, players=(), tip_ts=None, date_basis="mt"):
    """(the Matchups board's date, a note of how it was read). The board for date D is ESPN's US scoreboard for D,
    published on the owner's Mountain-time day D (matchups.today_mt). The DFS core (nba_dfs._call_build) passes
    the EASTERN date of the slate's first tip; the owner's pages pass his MOUNTAIN date. They name the same board
    for any tip at or after 02:00 ET, which NBA tips are -- by the schedule, not by construction -- so build()
    takes the convention explicitly (`date_basis` "mt" or "et") and, when a tip time is known (`tip_ts`, else the
    earliest `start_ts` the pool rows carry), derives the date from it with clock.mt_date, which wins over the
    date passed (a disagreement is stated in the note)."""
    if date_basis not in ("mt", "et"):
        raise ValueError(f"date_basis must be 'mt' or 'et', not {date_basis!r}")
    tips = [tip_ts] if isinstance(tip_ts, (int, float)) and tip_ts > 0 else \
        [p["start_ts"] for p in players or () if isinstance(p, dict) and isinstance(p.get("start_ts"), (int, float))
         and p["start_ts"] > 0]
    note = {"game_date_in": game_date, "date_basis": date_basis}
    if tips:
        import clock
        d = clock.mt_date(min(tips)).isoformat()
        note["from"] = "the earliest tip's Mountain-time date (clock.mt_date)"
        if game_date and d != game_date:
            note["disagrees"] = f"the date passed ({game_date}, {date_basis.upper()}) is not the first tip's MT date"
    elif not game_date:
        raise ValueError("no game_date and no tip time")
    else:
        d = game_date
        note["from"] = "the Mountain-time date passed" if date_basis == "mt" else _ET_NOTE
    note["board_date"] = d
    return d, note


def build(players, game_date=None, now=None, n_worlds=N_WORLDS_DEFAULT, seed=None, *, simulate=False, state=None,
          questionable="play", keep_worlds=True, entries=None, boards=None, records=None, fill="proportional",
          date_basis="mt", tip_ts=None, minutes_caps=None, workers=1, starting_five=False):
    """The projections for one DraftKings NBA pool on the Matchups board's date.
    `game_date` is the owner's Mountain-time date of the slate (date_basis="mt",
    the default) or the Eastern date of its first tip (date_basis="et", what the
    DFS core passes); a tip time (`tip_ts`, else the pool rows' `start_ts`)
    decides the date through clock.mt_date when one is known (board_date();
    meta["date"] says how it was read). `players`:
    [{dk_id, name, team, opp, positions, salary, status (optional, the pool's
    own word), game_id / start_ts (optional), starter (optional, True only for
    a confirmed starter), fppg (optional, the pool's AvgPointsPerGame)}].

    THE BASELINE IS THE CANONICAL ONE (nba_projection, contract nba-proj-1):
    each pool player's record comes from nba_projection.for_pool -- the
    published Matchups board's figures (rates, minutes and nodes, rung 6
    applied ONCE, inside nba_matchup), and for a player under the board's
    18-minute floor the engine run with the BOARD's status read -- and every
    status is the board's read of ESPN's report. The book is used only for
    what the record does not carry: steals / blocks / turnovers (no injury term
    exists for them), the men outside the pool who take minutes, the play
    model's history, and that same floor's per-stat figures.

    Returns {"players": [one row per input, in input order], "worlds": [one
    list of n fantasy-point draws per row, None for a row not projected] or
    None, "meta": {...}}. Every row carries `status` (the effective status
    RECORD, so nba_availability.filter_pool / check_lineup gate the rows
    directly), `availability` and `gate`. A row the engine cannot project
    carries fp None and `reason`. Never raises (a failure is a payload that
    says so, ledgered NBADFS-build). `state`, `entries`, `boards` and
    `records` are injected by the guards; production reads the deep store
    and the published board.

    fill: "proportional" (the default: the registered, validated 240 fill) or
    "headroom" (opt-in, UNPROVEN: the measured fill that keeps a short-handed
    team's stars near their own minutes; its prospective test is registered
    in research/reports/nba_dfs_proj.md). Rows on a team the default fill must
    stretch or squeeze far carry `minutes_fill_far` with the measured bias.

    minutes_caps: {index of a row in `players`: the most minutes he may play
    tonight} -- the owner's typed limits (nba_dfs_live). simulate=True only:
    his team's game is then played by simulate_capped (the fork of the minutes
    pass; simulate itself is frozen by the registrations) -- he never passes
    the limit in any world and the minutes he does not play go to his
    teammates through the fill. meta["minutes_caps"] says which limits were
    applied and that the redistribution is NOT validated; his row carries
    `minutes_cap`. With no caps nothing here differs from before.

    simulate=False (THE DEFAULT, safe in a gunicorn web worker): nothing is
    simulated here. The rows and worlds are READ from the date's precomputed
    store (`precompute`, built by the PC's boards pass or a niced child under
    deep_cache.HEAVY_BUILD), matched to the pool through the canonical records
    (nba_projection.for_pool, no engine fill); a man the store does not hold
    gets the canonical record's own figures (conditional on playing, no
    worlds) or fp None, each saying so. simulate=True runs the Monte Carlo
    in this process: the PC, the niced child, research and the guards only.

    workers (simulate=True only): play the games on this many processes (_build_parallel). Every game draws on its
    own seed (_game_seed), so a game's rows and worlds do not depend on which process plays it or on the other
    games: the answer is the one-process answer, row for row and world for world (guard NW4). The PC passes
    pc_workers(); one (the default) is the old path.

    starting_five (simulate=True only; False, THE DEFAULT, is the engine as it always was): a club whose pool rows
    mark exactly five men `starter` True is played with that five known (_apply_five: the rule registered and read
    once on 2023-24, research/reports/nba_starters.md). Only the owner's newer-minutes simulation passes True
    (nba_dfs_live.recalc_alt); the night's store, the injury watch's recalculation and everything the registered
    tests read never do. meta["starting_five"] says which clubs were moved and why the others were not."""
    t0 = time.time()
    now = time.time() if now is None else now
    date_note = {"game_date_in": game_date, "date_basis": date_basis}
    try:
        if fill not in ("proportional", "headroom"):
            raise ValueError(f"fill must be 'proportional' or 'headroom', not {fill!r}")
        game_date, date_note = board_date(game_date, players or [], tip_ts, date_basis)
        if not simulate:
            out = _web_build(players or [], game_date, now, boards, records, keep_worlds, fill, t0)
            if minutes_caps:
                out["meta"]["minutes_caps"] = {"applied": {}, "note": "minutes limits are applied only by a simulated "
                                               "build (simulate=True); this read of the store applied none"}
        elif workers and int(workers) > 1:
            out = _build_parallel(players or [], game_date, now, int(n_worlds), seed, state, questionable,
                                  keep_worlds, entries, boards, records, t0, fill,
                                  _clean_caps(minutes_caps, len(players or [])), int(workers),
                                  starting_five=starting_five is True)
        else:
            out = _build(players or [], game_date, now, int(n_worlds), seed, state, questionable, keep_worlds,
                         entries, boards, records, t0, fill, minutes_caps=_clean_caps(minutes_caps, len(players or [])),
                         starting_five=starting_five is True)
        out["meta"]["date"] = date_note
        return out
    except Exception as e:
        errlog.note("NBADFS-build", e, path=str(game_date))
        return {"players": [_unprojected(p, "the projection failed this time (ledgered NBADFS-build)")
                            for p in players or []], "worlds": None,
                "meta": {"model": MODEL, "version": VERSION, "game_date": game_date, "date": date_note,
                         "validation": validation_label(), "error": f"{type(e).__name__}: {e}"}}


NO_RECORD = {"value": "unknown", "level": "unknown", "read_ts": None,
             "source": "no canonical record (the published board does not carry him)"}


def canonical_status(rec, fallback=None):
    """The status a row carries: the canonical record's `status` UNCHANGED (nba_projection, the board's read of
    ESPN's report with its read_ts), else the board's read for a man it lists, else NO_RECORD. The pool's own
    word is never merged in: it rides beside as `pool_status`, and the DFS core combines the two."""
    st = (rec or {}).get("status")
    if isinstance(st, dict) and st:
        return st
    return fallback if isinstance(fallback, dict) and fallback else dict(NO_RECORD)


def _pool_flags(st, pool_word):
    """`pool_more_severe` when the pool's own status is stricter than the canonical one."""
    import nba_availability as AV
    lv_p = norm_status(pool_word)
    if lv_p not in ("unknown", "active") and _SEV[lv_p] > _SEV[AV.level_of(st)]:
        return ["pool_more_severe"]
    return []


def _unprojected(p, reason, status=None, flags=None, now=None, rec=None):
    import nba_availability as AV
    st = canonical_status(rec, status)
    return {"dk_id": p.get("dk_id"), "cpt_id": p.get("cpt_id"), "player_id": (rec or {}).get("player_id"),
            "name": p.get("name"), "team": p.get("team"), "opp": p.get("opp"),
            "positions": list(p.get("positions") or []), "salary": p.get("salary"), "status": st,
            "status_level": AV.level_of(st), "pool_status": p.get("status"),
            "availability": AV.classify(st, now=now), "gate": AV.gate(st, now=now), "starter": "unknown",
            "starter_prob": None, "minutes": None, "stats": None, "dd_prob": None, "td_prob": None, "fp": None,
            "fp_per_min": None, "value_per_k": None, "hist_fppg": None, "dk_fppg": _dk_fppg(p),
            "flags": _status_flags(st, now) + _pool_flags(st, p.get("status")) + list(flags or []) + ["not_projected"],
            "reason": reason, "uncertainty": None, "scenarios": None, "canonical": _canon(rec),
            "meta": {"model": MODEL, "version": VERSION, "validation": validation_label()["label"]}}


def _canon(rec, source=None):
    if not rec:
        return None
    m = rec.get("meta") or {}
    dk = (((rec.get("projection") or {}).get("stats") or {}).get("dk_fp") or {}).get("mean")
    return {"contract": m.get("contract"), "source": source or m.get("source"), "projection_ts": m.get("projection_ts"),
            "data_through": m.get("data_through"), "status_read_ts": m.get("status_read_ts"),
            "snapshot_matches_board": m.get("snapshot_matches_board"), "injury": rec.get("injury"),
            "dk_fp_mean": dk}


def _status_flags(st, now):
    import nba_availability as AV
    c = AV.classify(st, now=now)
    g = AV.gate(st, now=now)
    out = []
    if c["level"] not in ("active",):
        out.append({"unknown": "status_unknown"}.get(c["level"], c["level"]))
    if c["stale"]:
        out.append("status_stale")
    if not isinstance(c["read_ts"], (int, float)):
        out.append("status_no_read_time")
    if g["decision"] == "confirm":
        out.append("gate_confirm")
    elif g["decision"] == "blocked":
        out.append("gate_blocked")
    return out


def _dk_fppg(p):
    v = p.get("fppg", p.get("avg_ppg"))
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return {"value": v, "source": "DraftKings' AvgPointsPerGame as the pool supplied it (a lagging season average)"}


CAPS_NOTE = ("your minutes limit applied: he never plays past it in any simulated game and the minutes he does not "
             "play go to his teammates by the model's own 240 fill; how the minutes are redistributed is not validated")


def _clean_caps(minutes_caps, n_rows):
    """{row index: limit} with the limits as floats in [0, 48]; anything else raises ValueError (build's own
    failure path answers it)."""
    out = {}
    for j, lim in (minutes_caps or {}).items():
        j, lim = int(j), float(lim)
        if not (0 <= j < n_rows) or not (0.0 <= lim <= MAX_REG):
            raise ValueError(f"minutes_caps: row {j} limit {lim} (rows 0-{n_rows - 1}, limits 0-{MAX_REG:g})")
        out[j] = lim
    return out


def _build(players, game_date, now, n, seed, state, questionable, keep_worlds, entries, boards, records, t0,
           fill="proportional", minutes_caps=None, starting_five=False):
    import nba_availability as AV
    import nba_matchup as NM
    import nba_matchup_data as D
    import nba_matchup_profiles as M
    import nba_projection as NP
    P = NM.params()
    X = params()
    if fill == "headroom" and X.get("_LT"):
        hf = fill_params()
        if not hf:
            raise ValueError("fill='headroom' but research/data/nba_dfs_proj/fill_headroom.json is missing")
        X = dict(X, fill={"mode": "headroom", "H": hf["H"], "gamma": hf["gamma"]})
    season = D.season_of(game_date)
    meta = {"model": MODEL, "version": VERSION, "game_date": game_date, "n_worlds": n, "built_ts": time.time(),
            "proj_ts": now, "questionable_mode": questionable,
            "validation": (validation_label() if fill == "proportional" else
                           {"label": "unproven", "detail": "fill='headroom': chosen on 2024-25, its registered "
                                                           "prospective test not yet read", "caveats": list(CAVEATS)}),
            "fill": fill,
            "scoring": "DraftKings NBA Classic (dk_score); a Showdown captain is 1.5x the whole line",
            "baseline": "nba_projection.for_pool (contract nba-proj-1): the published Matchups NBA board"}
    if not P.get("coefs") or not X.get("_LT"):
        why = "no committed fit (research/data/nba_matchup or research/data/nba_dfs_proj)"
        return {"players": [_unprojected(p, why, now=now) for p in players], "worlds": None, "meta": dict(meta, error=why)}
    idx, age, _piece = NP._board(game_date, boards)
    if not idx or not idx.get("players"):
        why = f"no Matchups NBA board published for {game_date}: the canonical projection (nba_projection) has nothing"
        return {"players": [_unprojected(p, why, now=now) for p in players], "worlds": None, "meta": dict(meta, error=why)}
    pm = idx.get("projection_meta") or {}
    state = state or NM.load_book(season)
    if not state or not state.get("book"):
        why = f"no matchup book for {season} yet (the nba_matchup job has not run)"
        return {"players": [_unprojected(p, why, now=now) for p in players], "worlds": None, "meta": dict(meta, error=why)}
    if state.get("through") and game_date <= state["through"]:
        # the as-of rule: a book that holds the date's games (or later) would read their results
        why = (f"the matchup book already holds games through {state['through']}: a projection for {game_date} "
               "would read that date's own results")
        return {"players": [_unprojected(p, why, now=now) for p in players], "worlds": None, "meta": dict(meta, error=why)}
    recs = records if records is not None else NP.for_pool(game_date, players, now=now, engine_fill=True,
                                                             boards=boards, state=state)
    book = state["book"]
    book.roll(season)
    logs = state.get("logs") or {}
    snapshot_ok = bool(state.get("through")) and state.get("through") == pm.get("data_through")
    meta.update({"data_through": state.get("through"), "data_ts": state.get("ts") or state.get("built"),
                 "board": {"projection_ts": idx.get("built_ts"), "data_through": pm.get("data_through"),
                           "fit_id": pm.get("fit_id"), "payload_version": pm.get("payload_version"),
                           "board_age_s": None if age is None else int(age)},
                 "snapshot_matches_board": snapshot_ok})
    if not snapshot_ok:
        meta.setdefault("notes", []).append(
            f"the book here ends {state.get('through')}, the board's ends {pm.get('data_through')}: board players keep "
            "the board's figures; steals / blocks / turnovers and the men under the board's floor come from this book")
    listed = {}
    for k, v in (pm.get("listed") or {}).items():
        try:
            listed[int(k)] = v
        except (TypeError, ValueError):
            continue
    reads = pm.get("statuses") or {}
    games = [g for g in idx.get("games") or []]
    gi = {}
    for g in games:
        gi[g["home"]] = g
        gi[g["away"]] = g
    if entries is None:
        entries = _season_entries(season, game_date)
    app = appearances(entries, game_date)
    season_dn = M._day(f"{season}-08-01")
    rows = [None] * len(players)
    by_team = {}
    for j, pl in enumerate(players):
        team = _espn_team(pl.get("team"))
        rec = recs[j] if j < len(recs) else None
        if team not in gi:
            rows[j] = _unprojected(pl, f"{pl.get('team')} has no game on the {game_date} Matchups board", now=now,
                                   rec=rec)
            continue
        pid = int(rec["player_id"]) if rec and str(rec.get("player_id") or "").isdigit() else None
        by_team.setdefault(team, []).append((j, pid, rec))

    def board_status(pid, team):
        """The board's status for a man the pool does not carry (for_pool's own rule)."""
        if pid in listed:
            return listed[pid]
        rd = reads.get(str(gi[team]["game_id"])) or {}
        return ({"value": "active", "level": "active", "source": "ESPN injury report (not listed)",
                 "read_ts": rd.get("read_ts")} if rd.get("ok") else
                {"value": "unknown", "level": "unknown", "source": "the board's report for his game was not read",
                 "read_ts": None})
    board_out = (lambda pid: (listed.get(pid) or {}).get("value") == "out")
    worlds = [None] * len(players)
    caps_applied = {}
    fives = {}
    seed_used = seed if seed is not None else random.SystemRandom().randrange(2 ** 31)
    meta["seed"] = seed_used
    for g in sorted({str(g["game_id"]): g for g in games}.values(), key=lambda g: str(g["game_id"])):
        sides = (g["home"], g["away"])
        if not any(t in by_team for t in sides):
            continue
        started = g.get("start_ts") is not None and now >= g["start_ts"]
        game_parts, inputs, team_info = [[], []], {}, {}
        for s, team in enumerate(sides):
            ti = _team_inputs(P, X, NM, AV, book, logs, app, team, sides[1 - s], s, game_date, by_team.get(team, []),
                              players, board_status, board_out, questionable, listed)
            ti["fill"] = fill
            if starting_five:
                fives[team] = _apply_five(ti, players, AV)
            team_info[team] = ti
            game_parts[s] = ti["parts"]
            inputs.update(ti["inputs"])
        gseed = _game_seed(seed_used, f"{sides[1]}@{sides[0]}")
        g_caps = {}
        if minutes_caps:
            for s, team in enumerate(sides):
                for j, pid, _rec in team_info[team]["pool"]:
                    if j in minutes_caps and pid is not None and not team_info[team]["is_out"](pid) \
                            and inputs.get(pid) is not None:
                        g_caps[(s, inputs[pid]["index"])] = minutes_caps[j]
                        caps_applied[j] = minutes_caps[j]
        # the registered engine untouched: only a game holding a limited man is played by the fork
        res = (simulate_capped({"parts": game_parts}, X, n, random.Random(gseed), g_caps) if g_caps
               else simulate({"parts": game_parts}, X, n, random.Random(gseed)))
        scen_res = {}
        if questionable != "out":
            for s, team in enumerate(sides):
                ti = team_info[team]
                for q_pid in sorted({pid for _j, pid, _r in ti["pool"] if pid is not None
                                     and AV.level_of(ti["status"].get(pid)) in ("questionable", "doubtful")}, key=str):
                    scen_res[q_pid] = _if_out(P, X, NM, book, logs, app, ti, team, sides, s, q_pid, game_date, n,
                                              gseed, players)
        for s, team in enumerate(sides):
            ti = team_info[team]
            for j, pid, rec in ti["pool"]:
                pl = players[j]
                st_ = ti["pool_status"][j]
                if pid is None:
                    rows[j] = _unprojected(pl, "no NBA history in the engine's book and no board record (a debut, or "
                                               "a name the book spells differently): minutes reserved from the debut "
                                               "prior, no projection", status=None, flags=["unmatched"], now=now)
                    continue
                if ti["is_out"](pid):
                    r = _unprojected(pl, "ruled out: zero minutes; his minutes go to the men who play" +
                                     (" (questionable treated as out by request)" if AV.level_of(st_) != "out" else ""),
                                     status=st_, flags=["out"], now=now, rec=rec)
                    r["minutes"] = {"mean": 0.0, "p10": 0.0, "p50": 0.0, "p90": 0.0, "p_play": 0.0, "mean_if_plays": None}
                    rows[j] = r
                    continue
                inp = inputs.get(pid)
                if inp is None:
                    rows[j] = _unprojected(pl, "no snapshot in the engine's book", status=st_, now=now, rec=rec)
                    continue
                rr = res[(s, inp["index"])]
                sm = summarize(rr, n, pl.get("salary"))
                rows[j] = _row(pl, pid, st_, inp, sm, ti, logs.get(pid) or [], season_dn, started, scen_res.get(pid),
                               players, now, rec)
                if j in caps_applied:
                    rows[j]["minutes_cap"] = {"limit": caps_applied[j], "applied": True, "note": CAPS_NOTE}
                if keep_worlds:
                    worlds[j] = rr["fp"]
    meta["timing_s"] = round(time.time() - t0, 2)
    if minutes_caps:
        meta["minutes_caps"] = {
            "applied": {str(j): lim for j, lim in sorted(caps_applied.items())},
            "not_applied": {str(j): "he is not in tonight's simulation (ruled out, no game on the board, or no "
                                    "snapshot in the book)" for j in sorted(minutes_caps) if j not in caps_applied},
            "note": CAPS_NOTE + "; his if-out scenario figures are played without the limit"}
    if starting_five:
        meta["starting_five"] = {"on": True, "teams": fives, "note": FIVE_NOTE}
    meta["worlds_index"] = [j for j in range(len(players)) if worlds[j] is not None]
    meta["sim_se_note"] = ("each row's sim_se.mean is its SD / sqrt(n_worlds); quantiles move by about "
                           "sd x sqrt(q (1 - q) / n) / density")
    meta["structure"] = {
        "minutes": "the canonical minutes and nodes with a game and a team script draw (loadings by starter rate), "
                   "water-filled to 240 a team (48 cap), overtime at its measured rate",
        "correlation": "Gaussian copula measured on 2024-25 (within a player, teammates with a sum-to-zero "
                       "competition term, opponents); each team's expected volume per stat conserved against "
                       "who plays the minutes",
        "fit": (X.get("fit") or {})}
    meta["worlds_note"] = ("worlds[j] is row j's n DraftKings points; world w is one draw of the whole slate, "
                           "shared by every row; None for a row not projected. A Showdown CPT row is the same "
                           "man: score him x CAPTAIN_MULT (1.5)")
    meta["gate_note"] = ("rows carry the effective status RECORD: nba_availability.filter_pool(rows, id_key='player_id' "
                         "or 'dk_id', confirmed=...) and check_lineup gate a new lineup (OUT blocked; doubtful, "
                         "questionable, unknown, stale or no read time need the owner's confirmation)")
    for j, pl in enumerate(players):
        if rows[j] is None:
            rows[j] = _unprojected(pl, "not reached", now=now)
    return {"players": rows, "worlds": worlds if keep_worlds else None, "meta": meta}


def _team_inputs(P, X, NM, AV, book, logs, app, team, opp, s, game_date, pool, players, board_status, board_out,
                 questionable, listed):
    """One team's men for the simulation. Statuses: the pool's records (the board's read; a more severe pool
    word wins, effective_status) and, for the men outside the pool, the board's read. Rung 6: the board applied
    it for its OWN absence set; when the effective set is the same, board players keep the board's rates as
    published (never re-multiplied); when it differs (the pool rules a regular out after the board's read, or
    questionable="out"), board players' rates are re-derived through reapply_rung6 (without_teammates_out +
    claim_injury) and the engine's men read the new context directly."""
    pool_pids = {pid for _j, pid, _r in pool if pid is not None}
    cands = set(NM._candidates(book, team, listed)) | pool_pids
    status, pool_status = {}, {}
    for pid in cands:
        status[pid] = board_status(pid, team)
    for j, pid, rec in pool:
        pool_status[j] = effective_status((rec or {}).get("status") or (board_status(pid, team) if pid is not None
                                                                        else None), players[j].get("status"))
        if pid is not None:
            status[pid] = pool_status[j]

    def is_out(pid, _st=status):
        lv = AV.level_of(_st.get(pid)) if pid in _st else ("out" if board_out(pid) else "active")
        return lv == "out" or (questionable == "out" and lv in ("questionable", "doubtful"))
    ctx = NM.team_context(book, team, game_date, is_out, P, book.team(team))
    ctx_board = NM.team_context(book, team, game_date, board_out, P, book.team(team))
    same_set = sorted(map(str, ctx.get("who") or [])) == sorted(map(str, ctx_board.get("who") or []))
    rec_of = {pid: rec for _j, pid, rec in pool if pid is not None and rec}
    parts, inputs = [], {}
    for pid in sorted(cands, key=str):
        if is_out(pid):
            continue
        sn = book.player(pid, game_date)
        if sn is None:
            continue
        inp = engine_inputs(P, book, sn, team, opp, s == 0, ctx, logs.get(pid) or [], game_date)
        rec = rec_of.get(pid)
        base = record_baseline(rec) if rec else None
        src, parity, claimed = "engine", None, None
        if base is not None:
            rates_b, m_hat, ratios = base
            if not same_set:
                rates_b, claimed = reapply_rung6(rec, P, ctx, "nba_dfs_proj: rung 6 re-derived for the pool's "
                                                              "newer absence set")
            parity = max(abs(inp["rate"][k] / rates_b[k] - 1.0) for k in rates_b if rates_b[k] > 0)
            rate = dict(inp["rate"])
            rate.update(rates_b)
            inp = dict(inp, rate=rate, m_hat=m_hat, nodes=ratios)
            src = "board"
        pp = p_play(X, play_features(app.get(pid), inp["m_hat"], inp["days"], inp["st_e"], inp["missed_last"]))
        parts.append(Part(("p", pid), s, inp["m_hat"], inp["nodes"], pp, rate=inp["rate"], disp=inp["disp"],
                          out=pid in pool_pids, st_e=inp["st_e"]))
        inputs[pid] = dict(inp, p_play=pp, index=len(parts) - 1, source=src, parity=parity,
                           rung6=("board" if src == "board" and same_set else "re-derived" if src == "board"
                                  else "engine"), claimed=claimed)
    # a debut takes minutes once however many pool rows name him (a Showdown lists CPT and FLEX)
    seen = set()
    for j, pid, _rec in pool:
        nm = _norm_name(players[j].get("name"))
        if pid is None and AV.level_of(pool_status[j]) != "out" and nm not in seen:
            seen.add(nm)
            parts.append(_ghost_part(X, ("g", nm), s))
    scale, rank = _fill_rank(parts)
    return {"fill_scale": scale, "rank": rank,
            "parts": parts, "inputs": inputs, "pool": pool, "pool_status": pool_status, "status": status,
            "is_out": is_out, "ctx": ctx, "same_set": same_set, "rec_of": rec_of}


def _fill_rank(parts):
    """How far the fill must stretch (>1) or squeeze (<1) this team, and each man's minutes rank: the measured
    bias of the default fill depends on both (fill_headroom.json by_bin)."""
    raw = sum(p.pp * p.m_hat * sum(p.nodes) / len(p.nodes) for p in parts)
    order = sorted((p for p in parts if p.proj), key=lambda p: (-p.m_hat, str(p.key)))
    rank = {p.key[1]: ("top" if k == 0 else "next2" if k < 3 else "rest") for k, p in enumerate(order)}
    return (REG_MINUTES / raw if raw > 0 else 1.0), rank


# ---- tonight's starting five (2026-12-24; the owner: "Test starter fix", then "Build starter fix") -------------------
# The engine knows how often a man HAS started (st_e) and never who starts tonight. On the seen seasons a bench man
# who started scored 5.0 DraftKings points over the projection and a regular left out 2.5 under. The rule below was
# registered before 2023-24 was opened for it and PASSED its one read there (research/nba_starter_read.py `moved`,
# research/reports/nba_starters.md, block 1529a780: 946 games, points z 11.4, on the headroom fill z 9.4; bench men
# who started missed by +5.4 points before and +1.2 after, on the headroom fill -- the only one this is built into --
# +5.3 and +1.5). These four numbers are that rule's, copied: guard FV2 (tests/guards_auto_nba_five.py) holds this
# function equal to the registered one, and the research file is never imported here.
FIVE_TARGET, FIVE_UP, FIVE_UP_ST, FIVE_DOWN = 28.0, 0.60, 0.67, 5.5
FIVE_N = 5
FIVE_NOTE = ("a club with exactly five men marked starting (DraftKings' file, or the owner's ticks) is played with that five known: a starter "
             "is sure to play and his minutes move toward 28 (less the more he usually starts), a man left out loses "
             "5.5 minutes x how often he starts; the 240 minutes are then dealt as ever. The rule passed its one "
             "registered read on 2023-24 (research/reports/nba_starters.md), on box-score starters; how early "
             "DraftKings marks them before a tip is not measured")


def five_minutes(m_hat, st_e, starting):
    """A man's projected minutes once his club's five are known (the registered rule, to the letter)."""
    if starting:
        return m_hat + FIVE_UP * (1.0 - FIVE_UP_ST * st_e) * max(0.0, FIVE_TARGET - m_hat)
    return max(1.0, m_hat - FIVE_DOWN * st_e)


def _apply_five(ti, players, AV):
    """Move one club's parts for its known five, in place, and say what happened: {"applied", "marked", "why",
    "starters"}. Applied only when the club's pool rows mark exactly FIVE_N different men and none of them is ruled
    out (a count that is not five is never read as a lineup, and a marked man the statuses rule out means one of the
    two reads is wrong: nothing moves). Every projected man of the club is then moved -- the men outside the pool too,
    who are not in the five -- his inputs keep what he had before (`five`), and the club's fill scale and ranks are
    read again. A man with no history (a debut's minutes share) is left as he was, as in the registered read."""
    marked, names = {}, []
    for j, pid, _rec in ti["pool"]:
        if players[j].get("starter") is True:
            key = pid if pid is not None else ("g", _norm_name(players[j].get("name")))
            if key not in marked:
                names.append(players[j].get("name"))
            marked[key] = j
    said = {"applied": False, "marked": len(marked), "why": None, "starters": names}
    if len(marked) != FIVE_N:
        said["why"] = ("no starting five in the file yet" if not marked else
                       f"{len(marked)} men are marked starting, not five")
        return said
    for key, j in marked.items():
        gone = (ti["is_out"](key) if not isinstance(key, tuple) else AV.level_of(ti["pool_status"][j]) == "out")
        if gone:
            said["why"] = f"{players[j].get('name')} is marked starting and ruled out: one of the two reads is wrong"
            return said
    for part in ti["parts"]:
        if not part.proj:
            continue
        pid = part.key[1]
        inp = ti["inputs"][pid]
        on = pid in marked
        before, pp_before = inp["m_hat"], inp["p_play"]
        part.m_hat = five_minutes(before, inp["st_e"], on)
        if on:
            part.pp = 1.0
        ti["inputs"][pid] = dict(inp, m_hat=part.m_hat, p_play=part.pp,
                                 five={"starting": on, "minutes_before": before, "p_play_before": pp_before})
    ti["fill_scale"], ti["rank"] = _fill_rank(ti["parts"])
    said["applied"] = True
    return said


def _season_entries(season, game_date):
    """Both seasons' cut games before `game_date` (the play model's history)."""
    import nba_matchup as NM
    import nba_matchup_data as D
    out = []
    for s in (int(season) - 1, int(season)):
        st = D.load_state(s)
        for e in (st.get("games") or {}).values():
            if e.get("st") not in (2, None):
                continue
            day = NM.game_day(e["date"])
            if day < game_date:
                out.append(dict(e, day=day))
    return out


def _if_out(P, X, NM, book, logs, app, ti, team, sides, s, q_pid, game_date, n, gseed, players):
    """{"teammates": {dk_id: {"fp_mean", "minutes_mean"}}} for the pool's teammates when the questionable man
    sits: his team re-played on min(n, 1000) worlds with him out -- minutes re-filled, and rung 6 for the new
    absence set through reapply_rung6 (board players: without_teammates_out + claim_injury, never on top of the
    board's figure; the engine's men read the new context directly)."""
    base_out = ti["is_out"]

    def is_out(pid):
        return pid == q_pid or base_out(pid)
    ctx = NM.team_context(book, team, game_date, is_out, P, book.team(team))
    opp = sides[1 - s]
    pool_pids = {pid for _j, pid, _r in ti["pool"] if pid is not None}
    parts, keys = [], []
    for pid, inp0 in sorted(ti["inputs"].items(), key=lambda kv: str(kv[0])):
        if is_out(pid):
            continue
        sn = book.player(pid, game_date)
        inp = engine_inputs(P, book, sn, team, opp, s == 0, ctx, logs.get(pid) or [], game_date)
        rec = ti["rec_of"].get(pid)
        if inp0["source"] == "board":
            rates_b, _wo = reapply_rung6(rec, P, ctx, f"nba_dfs_proj: if-out scenario for {q_pid}")
            rate = dict(inp["rate"])
            rate.update(rates_b)
            inp = dict(inp, rate=rate, m_hat=inp0["m_hat"], nodes=inp0["nodes"])
        elif inp0.get("five"):
            inp = dict(inp, m_hat=inp0["m_hat"])     # the club's five are known: the scenario starts from the same minutes
        parts.append(Part(("p", pid), 0, inp["m_hat"], inp["nodes"], inp0["p_play"], rate=inp["rate"],
                          disp=inp["disp"], out=pid in pool_pids, st_e=inp["st_e"]))
        keys.append(pid)
    for p in ti["parts"]:
        if not p.proj:
            parts.append(Part(p.key, 0, p.m_hat, p.nodes, p.pp))
    m = min(n, 1000)
    res = simulate({"parts": [parts, []]}, X, m, random.Random(gseed ^ 0x5A5A5A))
    dk_of = {pid: players[j].get("dk_id") for j, pid, _r in ti["pool"] if pid is not None}
    out = {}
    for i, pid in enumerate(keys):
        r = res[(0, i)]
        if r["fp"] is None:
            continue
        out[str(dk_of.get(pid))] = {"fp_mean": round(sum(r["fp"]) / m, 2), "minutes_mean": round(sum(r["min"]) / m, 2)}
    return {"n_worlds": m, "teammates": out}


def _row(pl, pid, status, inp, sm, ti, hist, season_dn, started, scen, players, now, rec):
    import nba_availability as AV
    cstat = canonical_status(rec, status)
    flags = _status_flags(cstat, now) + _pool_flags(cstat, pl.get("status"))
    if started:
        flags.append("after_lock")
    if inp["g_hist"] < 10:
        flags.append("thin_history")
    if inp["traded"]:
        flags.append("new_team")
    if inp.get("missed") is not None and inp["missed"] >= 3:
        flags.append("returning")
    if inp["p_play"] < 0.8:
        flags.append("dnp_risk")
    if sm["minutes"]["mean"] < 10:
        flags.append("low_minutes")
    if inp["source"] == "board" and inp["parity"] is not None and inp["parity"] > 2e-3:
        flags.append("board_build_differs")
    scale = ti.get("fill_scale", 1.0)
    fill_note = None
    if ti.get("fill", "proportional") == "proportional" and not (0.95 <= scale < 1.15):
        # the default fill is measured to mis-deal minutes this far out (research/reports/nba_dfs_proj.md,
        # "The 240 fill"): a short-handed team's stars run high, a crowded team's low
        flags.append("minutes_fill_far")
        b = next(i for i, (lo, hi) in enumerate(FILL_BINS) if lo <= scale < hi)
        rk = (ti.get("rank") or {}).get(pid, "rest")
        meas = ((fill_params().get("by_bin") or {}).get("proportional") or {}).get(f"{b}:{rk}")
        fill_note = {"name": "minutes_fill_far", "team_fill_scale": round(scale, 3), "rank": rk,
                     "measured_2024_25": ({"n": meas[0], "minutes_bias": meas[1], "minutes_mae": meas[2]}
                                          if meas else None),
                     "note": "the registered fill scales every man's draw alike; this far from 1 it was measured to "
                             "over-deal (short-handed) or under-deal (crowded) the top men's minutes -- "
                             "fill='headroom' is the measured alternative, not yet proven"}
    if inp["rung6"] == "re-derived":
        flags.append("rung6_rederived")
    if any(p2 is not None and p2 != pid and AV.level_of(ti["status"].get(p2)) in ("questionable", "doubtful")
           for _j, p2, _r in ti["pool"]):
        flags.append("teammate_questionable")
    confirmed = pl.get("starter") is True
    st_e = inp["st_e"]
    five = inp.get("five")
    starter = ("confirmed" if confirmed else "bench" if five else "projected" if st_e >= 0.5 else "unknown")
    if five:
        # only the two cases that are news: a man who usually comes off the bench starts, a regular does not
        if five["starting"] and st_e < 0.5:
            flags.append("spot_start")
        elif not five["starting"] and st_e >= 0.5:
            flags.append("left_out_of_five")
    elif confirmed:
        flags.append("confirmed_starter_not_modelled")
    # the parameter band: every rate moved by its own sampling SE together (the engine's own band), read off
    # the mean through the DK weights
    lin = sum(DK_W[s] * inp["rate"][s] for s in STATS)
    s_lin = math.sqrt(sum((DK_W[s] * inp["rate"][s] * inp["se"][s]) ** 2 for s in STATS)) / lin if lin > 0 else 0.0
    mean = sm["fp"]["mean"]
    adjustments = [
        {"name": "teammates_out", "applied_by": (RUNG6_BY + " in the canonical record (once)") if inp["rung6"] == "board"
         else (RUNG6_BY + ", re-derived from without_teammates_out(record) for a newer absence set (claim_injury)")
         if inp["rung6"] == "re-derived" else RUNG6_BY + " (engine, the board's status read)",
         "counted": len(ti["ctx"].get("who") or []), "usage_share": round(ti["ctx"]["use"], 4)},
        {"name": "p_play (fitted 2024-25)", "value": round(inp["p_play"], 4),
         "note": "a coach's DNP: the canonical figures are conditional on playing"},
        {"name": "minutes_240 (fill)", "canonical_minutes": round(inp["m_hat"], 2),
         "sim_mean_if_plays": sm["minutes"]["mean_if_plays"],
         "note": "the ruled-out men's MINUTES go to the men who play; the engine's minutes model does not move them "
                 "(its teammates-out version, M6, failed its test); per-minute rates are not touched"},
        {"name": "usage_conservation (eta fitted 2024-25)",
         "note": "world-to-world: a team's expected volume per stat (which already excludes the ruled-out men) is "
                 "kept when a man plays more or less than his draw; not an absence adjustment"}]
    if five:
        adjustments.append({"name": "starting_five (registered rule, read once on 2023-24)",
                            "starting": five["starting"], "minutes_before": round(five["minutes_before"], 2),
                            "minutes_after": round(inp["m_hat"], 2), "p_play_before": round(five["p_play_before"], 4),
                            "starter_rate": round(st_e, 3), "note": FIVE_NOTE})
    return {"dk_id": pl.get("dk_id"), "cpt_id": pl.get("cpt_id"), "player_id": str(pid), "name": pl.get("name"),
            "team": pl.get("team"), "opp": pl.get("opp"), "positions": list(pl.get("positions") or []),
            "salary": pl.get("salary"), "status": cstat, "status_level": AV.level_of(cstat),
            "pool_status": pl.get("status"), "availability": AV.classify(cstat, now=now),
            "gate": AV.gate(cstat, now=now), "starter": starter, "starter_prob": round(st_e, 3),
            "starting_five": ({"starting": five["starting"], "minutes_before": round(five["minutes_before"], 2),
                               "minutes_after": round(inp["m_hat"], 2)} if five else None),
            "minutes": sm["minutes"], "stats": sm["stats"], "dd_prob": sm["dd_prob"], "td_prob": sm["td_prob"],
            "fp": sm["fp"], "fp_per_min": sm["fp_per_min"], "value_per_k": sm["value_per_k"],
            "hist_fppg": dict(hist_fppg(hist, season_dn),
                              source="ESPN box scores, this season's games played, scored by dk_score "
                                     "(reconstructed; not DraftKings' own AvgPointsPerGame)"),
            "dk_fppg": _dk_fppg(pl), "flags": flags, "reason": None,
            "uncertainty": {"fp_sd": sm["fp"]["sd"], "sim_se_mean": sm["sim_se"]["mean"],
                            "mean_band": [round(mean * math.exp(-s_lin), 2), round(mean * math.exp(s_lin), 2)],
                            "mean_band_note": "every per-minute rate moved by its own sampling SE together (minutes "
                                              "and coefficient uncertainty are not in the band)"},
            "scenarios": ({"if_out": scen, "note": "his teammates with him OUT (rung 6 re-derived for the new set, "
                                                   "minutes re-filled)"} if scen else None),
            "canonical": _canon(rec, "published Matchups NBA board" if inp["source"] == "board" else None),
            "meta": {"model": MODEL, "version": VERSION, "proj_ts": now,
                     "baseline": ("the canonical record (nba_projection, the published board): rates, minutes and "
                                  "nodes" if inp["source"] == "board" else
                                  "the engine with the board's status read (under the board's minutes floor)")
                     + "; steals / blocks / turnovers from the engine's book",
                     "rates_used": {s: inp["rate"][s] for s in STATS}, "rates_source": inp["source"],
                     "rung6": inp["rung6"], "minutes_projected": inp["m_hat"],
                     "fill": ti.get("fill", "proportional"), "team_fill_scale": round(scale, 3),
                     "adjustments": adjustments + ([fill_note] if fill_note else []),
                     "validation": (validation_label()["label"] if ti.get("fill", "proportional") == "proportional"
                                    else "unproven")}}


# ---- the games on several processes (the PC) ------------------------------------------------------------------
def _chunk_build(task):
    """One process's share of _build_parallel: _build over the players of its games, with the parent's book,
    history, records and matchup parameters (a spawned process starts from nothing, and the guards' fixtures live
    only in the parent). Module level so a spawned process can import it."""
    import boardshare
    import nba_matchup as NM
    if task.get("boards_dir"):
        boardshare._DIR = task["boards_dir"]
    if task.get("nm_params") is not None:
        NM._PARAMS = task["nm_params"]
    out = _build(task["players"], task["game_date"], task["now"], task["n"], task["seed"], task["state"],
                 task["questionable"], task["keep_worlds"], task["entries"], None, task["records"], time.time(),
                 task["fill"], minutes_caps=task["caps"] or None, starting_five=bool(task.get("five")))
    import array
    # doubles cross the process boundary as one buffer a man, not 50,000 pickled floats
    out["worlds"] = ([None if w is None else array.array("d", w) for w in out["worlds"]]
                     if out.get("worlds") is not None else None)
    return out


def _end_with_parent():
    """A pool worker's first act: end when the process that started it does, however that happened. The PC's loop stops
    a lane for an update with terminate(), which ends that one process: its workers played on, then waited for good on
    a pipe nobody read, their books still in memory (reproduced 2026-12-22, three of three)."""
    import multiprocessing as mp
    import threading
    parent = mp.parent_process()

    def wait():
        parent.join()
        os._exit(3)
    threading.Thread(target=wait, daemon=True).start()


def _pool_run(fn, tasks, workers):
    """fn over tasks on `workers` spawned processes (spawn everywhere: the PC is Windows, and one start method keeps
    the guards' run the PC's), results in task order."""
    import concurrent.futures as cf
    import multiprocessing as mp
    with cf.ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"),
                                initializer=_end_with_parent) as ex:
        return list(ex.map(fn, tasks))


def _build_parallel(players, game_date, now, n, seed, state, questionable, keep_worlds, entries, boards, records,
                    t0, fill, minutes_caps, workers, runner=None, starting_five=False):
    """_build with the games split over processes. Exact: each game draws on its own seed (_game_seed of the build's
    seed and the matchup), a team's inputs read only its own game's players, and the records are computed ONCE over
    the whole pool as _build computes them, then split -- so every row and every world is the one-process build's
    (guard NW4). Anything this cannot split exactly (no fixed seed, an injected `boards` reader, a refusal _build
    itself would give, a single game) runs as one process; a pool that fails runs again as one (NBADFS-procs).
    `runner(fn, tasks, workers)` is for the guards (default _pool_run)."""
    import nba_matchup as NM
    import nba_matchup_data as D
    import nba_projection as NP

    def serial():
        return _build(players, game_date, now, n, seed, state, questionable, keep_worlds, entries, boards, records,
                      t0, fill, minutes_caps=minutes_caps, starting_five=starting_five)
    if seed is None or boards is not None:
        return serial()
    X = params()
    P = NM.params()
    if not P.get("coefs") or not X.get("_LT"):
        return serial()
    idx, _age, _piece = NP._board(game_date, boards)
    if not idx or not idx.get("players"):
        return serial()
    season = D.season_of(game_date)
    state = state or NM.load_book(season)
    if not state or not state.get("book") or (state.get("through") and game_date <= state["through"]):
        return serial()
    if fill == "headroom" and not fill_params():
        return serial()
    gid_of = {}
    for g in idx.get("games") or []:
        gid_of[g["home"]] = str(g["game_id"])
        gid_of[g["away"]] = str(g["game_id"])
    by_game = {}
    for j, pl in enumerate(players):
        by_game.setdefault(gid_of.get(_espn_team(pl.get("team"))), []).append(j)
    games = sorted((k for k in by_game if k is not None), key=lambda k: -len(by_game[k]))
    if len(games) < 2:
        return serial()
    recs = records if records is not None else NP.for_pool(game_date, players, now=now, engine_fill=True,
                                                             boards=boards, state=state)
    if entries is None:
        entries = _season_entries(season, game_date)
    k = min(int(workers), len(games))
    chunks = [[] for _ in range(k)]
    for gid in games:                                  # the largest game to the lightest chunk
        min(chunks, key=len).extend(by_game[gid])
    chunks[0].extend(by_game.get(None, []))            # men with no game tonight: unprojected rows, cheap
    chunks = [sorted(c) for c in chunks if c]
    import boardshare
    tasks = []
    for c in chunks:
        local = {j: i for i, j in enumerate(c)}
        tasks.append({"players": [players[j] for j in c], "records": [recs[j] if j < len(recs) else None for j in c],
                      "caps": {local[j]: v for j, v in (minutes_caps or {}).items() if j in local},
                      "game_date": game_date, "now": now, "n": n, "seed": seed, "state": state,
                      "questionable": questionable, "keep_worlds": keep_worlds, "entries": entries, "fill": fill,
                      "boards_dir": boardshare._DIR, "nm_params": P, "five": bool(starting_five)})
    try:
        outs = (runner or _pool_run)(_chunk_build, tasks, len(tasks))
    except Exception as e:
        errlog.note("NBADFS-procs", e, msg=f"{len(tasks)} processes for {game_date}: playing the games in one instead")
        return serial()
    if any((o.get("meta") or {}).get("error") for o in outs):
        return serial()
    rows, worlds = [None] * len(players), [None] * len(players)
    applied, not_applied = {}, {}
    for c, o in zip(chunks, outs):
        W = o.get("worlds")
        for i, j in enumerate(c):
            rows[j] = o["players"][i]
            if W is not None and W[i] is not None:
                worlds[j] = list(W[i])
        mc = (o.get("meta") or {}).get("minutes_caps") or {}
        applied.update({str(c[int(i)]): v for i, v in (mc.get("applied") or {}).items()})
        not_applied.update({str(c[int(i)]): v for i, v in (mc.get("not_applied") or {}).items()})
    meta = dict(outs[0]["meta"])
    if minutes_caps:
        # the note from whichever chunk played a limited man (chunk 0 may hold none)
        base = next(((o.get("meta") or {}).get("minutes_caps") for o in outs
                     if (o.get("meta") or {}).get("minutes_caps")),
                    None) or {"note": CAPS_NOTE + "; his if-out scenario figures are played without the limit"}
        meta["minutes_caps"] = dict(base,
                                    applied=dict(sorted(applied.items(), key=lambda t: int(t[0]))),
                                    not_applied=dict(sorted(not_applied.items(), key=lambda t: int(t[0]))))
    if starting_five:
        # each process moved the clubs of its own games: the night's list is all of them
        teams = {}
        for o in outs:
            teams.update(((o.get("meta") or {}).get("starting_five") or {}).get("teams") or {})
        meta["starting_five"] = {"on": True, "teams": dict(sorted(teams.items())), "note": FIVE_NOTE}
    meta["timing_s"] = round(time.time() - t0, 2)
    meta["worlds_index"] = [j for j in range(len(players)) if worlds[j] is not None]
    meta["parallel"] = {"processes": len(tasks), "games": len(games),
                        "note": "each game on its own seed: the same rows and worlds as one process"}
    return {"players": rows, "worlds": worlds if keep_worlds else None, "meta": meta}


# ---- the precomputed store (the web path reads it; the PC or a niced child writes it) -------------------------
STORE_PREFIX = "nbadfs_"
STORE_VERSION = 1
STORE_SEED = 20261202          # the store's worlds are seeded by date: a rebuild on unchanged inputs is identical
# fields a row carries only for a given pool (filled from the request on the web path, never stored)
_POOL_KEYS = ("dk_id", "cpt_id", "positions", "salary", "value_per_k", "dk_fppg", "pool_status")


def store_name(game_date):
    return f"{STORE_PREFIX}{game_date}"


def pack_worlds(w):
    """A row's worlds as bytes: every DraftKings NBA score is a multiple of 0.25, so 4 x fp is an exact integer
    (int16 when it fits, else int32 -- the type code leads)."""
    import array
    v = [int(round(x * 4)) for x in w]
    code = "h" if all(-32768 <= x <= 32767 for x in v) else "i"
    return code.encode() + array.array(code, v).tobytes()


def unpack_worlds(b):
    import array
    a = array.array(b[:1].decode())
    a.frombytes(b[1:])
    return [x / 4.0 for x in a]


def unpack_worlds_q(b):
    """A row's packed worlds as the compact array of QUARTER points (int16 / int32, one memory copy, no Python
    floats): the web path's form. x WORLDS_SCALE gives DraftKings points."""
    import array
    a = array.array(b[:1].decode())
    a.frombytes(b[1:])
    return a


def pack_worlds_q(w):
    """A row's worlds (DraftKings points) as the compact quarter-point array (int16 when it fits): exact, since
    every score is a multiple of 0.25."""
    import array
    v = [int(round(x * 4)) for x in w]
    return array.array("h" if all(-32768 <= x <= 32767 for x in v) else "i", v)


def pc_workers():
    """How many processes a simulated build plays its games on: one off the PC (the server never simulates; the
    guards and research run one), else the PC's cores less two, at most eight -- and never more than vigil-pc.cfg's
    "workers" (the profile's VIGIL_TOURNEY_WORKERS, which the tournament builds share)."""
    if not os.environ.get("VIGIL_PC_WORKER"):
        return 1
    n = max(1, min(8, (os.cpu_count() or 2) - 2))
    try:
        cap = int(os.environ.get("VIGIL_TOURNEY_WORKERS") or 0)
    except ValueError:
        cap = 0
    return min(n, cap) if cap > 0 else n


def _inputs_sig(idx):
    """What the board's figures depend on: its book's last day, its fit, its games and every status it read --
    the store is rebuilt when this changes, not on every 15-minute board rebuild."""
    import hashlib
    pm = (idx or {}).get("projection_meta") or {}
    listed = sorted((str(k), str((v or {}).get("level") or (v or {}).get("value"))) for k, v in
                    (pm.get("listed") or {}).items())
    games = sorted((str(g.get("game_id")), g.get("home"), g.get("away")) for g in (idx or {}).get("games") or [])
    blob = json.dumps([pm.get("data_through"), pm.get("fit_id"), games, listed], sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def load_store(game_date, boards=None):
    """(store, age_s) for a date, or (None, None). Reads one boardshare file."""
    import boardshare
    get = boards or boardshare.get
    st, age = get(store_name(game_date), None)
    if not isinstance(st, dict) or st.get("version") != STORE_VERSION:
        return None, None
    return st, age


def due(game_date=None, boards=None):
    """{"date", "why", "sig"} when the date's store is missing, older than its board's inputs or played at another
    world count than N_WORLDS_DEFAULT, else None."""
    import nba_projection as NP
    if game_date is None:
        import matchups
        game_date = matchups.today_mt()
    idx, _age, _pc = NP._board(game_date, boards)
    if not idx or not idx.get("players"):
        return None
    sig = _inputs_sig(idx)
    st, _a = load_store(game_date, boards)
    if st is None:
        return {"date": game_date, "why": "no store for the date", "sig": sig}
    if st.get("inputs_sig") != sig:
        return {"date": game_date, "why": "the board's inputs changed since the store was built", "sig": sig}
    if st.get("n_worlds") != N_WORLDS_DEFAULT:
        # a store played at another count is out of date too: on 2026-12-05 the night's 2,000-world store matched its
        # board's inputs, so nothing asked the PC for the new 50,000 until a status moved
        return {"date": game_date, "why": f"the store holds {st.get('n_worlds')} worlds, the standard is "
                                          f"{N_WORLDS_DEFAULT:,}", "sig": sig}
    return None


def precompute(game_date, n_worlds=N_WORLDS_DEFAULT, seed=None, boards=None, state=None, entries=None, now=None,
               publish=True, workers=None):
    """The Monte Carlo for a whole date (PC or a niced child ONLY): every man of the published board's games --
    the board's players (ruled-out ones included) and every man the book holds for those teams, so the bench
    has rows -- simulated together (build(simulate=True)), stored by ESPN player id with each row's worlds packed
    (`pack_worlds`). Returns a small summary; the store goes to boardshare (`store_name`)."""
    import boardshare
    import nba_matchup as NM
    import nba_matchup_data as D
    import nba_projection as NP
    t0 = time.time()
    idx, _age, _pc = NP._board(game_date, boards)
    if not idx or not idx.get("players"):
        return {"skipped": f"no Matchups NBA board published for {game_date}"}
    season = D.season_of(game_date)
    state = state or NM.load_book(season)
    if not state or not state.get("book"):
        return {"skipped": f"no matchup book for {season}"}
    book = state["book"]
    got = NP.load(game_date, now=now, boards=boards)
    pool, seen = [], set()
    for r in got.get("records") or []:
        pid = str(r.get("player_id"))
        if pid in seen or not r.get("name"):
            continue
        seen.add(pid)
        pool.append({"dk_id": pid, "name": r["name"], "team": r["team"], "opp": r.get("opp")})
    pm = idx.get("projection_meta") or {}
    listed = {}
    for k, v in (pm.get("listed") or {}).items():
        try:
            listed[int(k)] = v
        except (TypeError, ValueError):
            continue
    book.roll(season)
    for g in idx.get("games") or []:
        for team, opp in ((g["home"], g["away"]), (g["away"], g["home"])):
            for pid in NM._candidates(book, team, listed):
                p = book.players.get(pid)
                if str(pid) in seen or p is None or not p.name:
                    continue
                seen.add(str(pid))
                pool.append({"dk_id": str(pid), "name": p.name, "team": team, "opp": opp})
    seed = STORE_SEED if seed is None else seed
    out = build(pool, game_date, now=now, n_worlds=n_worlds, seed=seed, simulate=True, state=state,
                entries=entries, boards=boards, workers=pc_workers() if workers is None else workers)
    rows, names, worlds = {}, {}, {}
    for p, r, w in zip(pool, out["players"], out.get("worlds") or [None] * len(pool)):
        if r.get("player_id") is None:
            continue
        pid = str(r["player_id"])
        rows[pid] = {k: v for k, v in r.items() if k not in _POOL_KEYS}
        names[f"{_norm_name(p['name'])}|{p['team']}"] = pid
        if w is not None:
            worlds[pid] = pack_worlds(w)
    store = {"version": STORE_VERSION, "date": game_date, "built_ts": time.time(), "board_ts": idx.get("built_ts"),
             "inputs_sig": _inputs_sig(idx), "n_worlds": n_worlds, "seed": seed, "fill": "proportional",
             "rows": rows, "names": names, "worlds": worlds,
             "meta": {k: v for k, v in (out.get("meta") or {}).items() if k not in ("worlds_index",)},
             "secs": round(time.time() - t0, 1)}
    if publish:
        boardshare.put(store_name(game_date), store)
    return {"date": game_date, "rows": len(rows), "with_worlds": len(worlds), "n_worlds": n_worlds,
            "secs": store["secs"], "inputs_sig": store["inputs_sig"], "store": None if publish else store}


def _precompute_blob(raw):
    import pickle
    job = pickle.loads(raw)
    return pickle.dumps(precompute(job["date"], n_worlds=job.get("n_worlds", N_WORLDS_DEFAULT)),
                        protocol=pickle.HIGHEST_PROTOCOL)


def _stderr_tail(raw, keep=400):
    """The last `keep` bytes of a child's stderr, decoded for a ledger row (a dead child's traceback ends there)."""
    if not raw:
        return None
    if isinstance(raw, str):
        raw = raw.encode("utf-8", "replace")
    return raw[-keep:].decode("utf-8", "replace")


def precompute_isolated(game_date, n_worlds=N_WORLDS_DEFAULT, timeout=900):
    """precompute() in a niced child (the PC's boards pass, pc_build; its games over pc_workers() processes). A
    failed child returns {"skipped": why} (ledgered NBADFS-pre-child), never an exception."""
    import pickle
    import subprocess
    import sys
    try:
        out = subprocess.run(
            [sys.executable, "-c", "import os\ntry:\n    os.nice(10)\nexcept (AttributeError, OSError):\n    pass\n"
             "import sys, nba_dfs_proj; sys.stdout.buffer.write(nba_dfs_proj._precompute_blob(sys.stdin.buffer.read()))"],
            input=pickle.dumps({"date": game_date, "n_worlds": n_worlds}),
            cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout)
        if out.returncode == 0 and out.stdout:
            return pickle.loads(out.stdout)
        errlog.note("NBADFS-pre-child", msg=f"child rc={out.returncode}", detail=_stderr_tail(out.stderr))
    except Exception as e:
        tail = _stderr_tail(getattr(e, "stderr", None), 300)      # msg is capped at 500 with the exception after it
        errlog.note("NBADFS-pre-child", e, msg=f"stderr tail: {tail}" if tail else "")
    return {"skipped": "the precompute child failed (ledgered NBADFS-pre-child)"}


def pc_build():
    """The PC's boards pass (pc_worker._task_boards, right after the Matchups NBA board): the owner's
    Mountain-time today's store when it is missing or its board's inputs changed, in a niced child. A payload
    (or {"skipped": why}) -- never None, which the pass reads as still building."""
    try:
        import pro_sim
        if not pro_sim.in_season("nba"):
            return {"skipped": "out of season"}
    except Exception as e:
        errlog.note("NBADFS-season", e)
    d = due()
    if not d:
        return {"skipped": "the store is current with the board"}
    return precompute_isolated(d["date"])


def run_job():
    """The server's look (app.py's `nba_dfs_proj` job). Since 2026-12-05 the server NEVER simulates (the owner:
    everything on the PC; 50,000 worlds do not fit its core and memory): it reports whether the store is current
    and leaves the build to the PC's boards pass (pc_build). Returns a small summary for the freshness marker."""
    d = due()
    if not d:
        return {"fresh": True, "built": time.time()}
    return {"fresh": False, "built": time.time(), "skipped": f"{d['why']}: the PC builds the store (50,000 worlds); "
                                                             "the server never simulates"}


# ---- the web path ---------------------------------------------------------------------------------------------
def _web_build(players, game_date, now, boards, records, keep_worlds, fill, t0):
    """Read-only (module docstring of build): the canonical records (nba_projection.for_pool without the engine
    fill: the published board only) and the date's precomputed store. No simulation, no book."""
    import nba_availability as AV
    import nba_projection as NP
    meta = {"model": MODEL, "version": VERSION, "game_date": game_date, "built_ts": time.time(), "proj_ts": now,
            "path": "web (read only: the precomputed store and the canonical records; nothing simulated here)",
            "validation": validation_label(), "fill": "proportional",
            "scoring": "DraftKings NBA Classic (dk_score); a Showdown captain is 1.5x the whole line",
            "baseline": "nba_projection.for_pool (contract nba-proj-1): the published Matchups NBA board"}
    if fill != "proportional":
        meta["notes"] = ["the store holds the registered proportional fill; fill='headroom' needs simulate=True"]
    recs = records if records is not None else NP.for_pool(game_date, players, now=now, engine_fill=False,
                                                             boards=boards)
    store, sage = load_store(game_date, boards)
    idx, _age, _pc = NP._board(game_date, boards)
    sig_now = _inputs_sig(idx) if idx else None
    stale = bool(store and sig_now and store.get("inputs_sig") != sig_now)
    meta.update({"store": None if store is None else {"built_ts": store.get("built_ts"), "age_s": None if sage is None
                                                        else int(sage), "n_worlds": store.get("n_worlds"),
                                                        "seed": store.get("seed"), "inputs_current": not stale},
                 "n_worlds": (store or {}).get("n_worlds")})
    if store is None:
        meta["notes"] = meta.get("notes", []) + [
            "no simulation store for this date yet (only the PC builds it -- 50,000 worlds -- in its boards pass; "
            "with the PC off there is none): rows carry the canonical figures, conditional on playing, and no worlds"]
    elif stale:
        meta["notes"] = meta.get("notes", []) + [
            "the simulation store was built before the board's latest inputs (a status or the book changed): its "
            "figures are shown flagged until it is rebuilt; a man the board now rules out is not projected"]
    rows, worlds = [None] * len(players), [None] * len(players)
    pid_of = {}
    for j, pl in enumerate(players):
        rec = recs[j] if j < len(recs) else None
        pid = str(rec["player_id"]) if rec and rec.get("player_id") is not None else None
        if pid is None and store:
            pid = _store_pid(store, pl.get("name"), pl.get("team"))
        pid_of[j] = pid
    dk_of_pid = {}
    for j, pid in pid_of.items():
        if pid is not None:
            dk_of_pid.setdefault(pid, players[j].get("dk_id"))
    now_out = {pid for j, pid in pid_of.items() if pid and AV.level_of(canonical_status(recs[j] if j < len(recs)
                                                                                       else None)) == "out"}
    for j, pl in enumerate(players):
        rec = recs[j] if j < len(recs) else None
        pid = pid_of[j]
        srow = ((store or {}).get("rows") or {}).get(pid) if pid else None
        cst = canonical_status(rec, (srow or {}).get("status"))
        if AV.level_of(cst) == "out":
            r = _unprojected(pl, "ruled out: no projection", status=cst, flags=["out"], now=now, rec=rec)
            r["minutes"] = {"mean": 0.0, "p10": 0.0, "p50": 0.0, "p90": 0.0, "p_play": 0.0, "mean_if_plays": None}
            rows[j] = r
            continue
        if srow is not None:
            r = dict(srow)
            r.update({"dk_id": pl.get("dk_id"), "cpt_id": pl.get("cpt_id"), "name": pl.get("name"),
                      "team": pl.get("team"), "opp": pl.get("opp"), "positions": list(pl.get("positions") or []),
                      "salary": pl.get("salary"), "pool_status": pl.get("status"), "dk_fppg": _dk_fppg(pl),
                      "status": cst, "status_level": AV.level_of(cst), "availability": AV.classify(cst, now=now),
                      "gate": AV.gate(cst, now=now)})
            mean = (r.get("fp") or {}).get("mean")
            r["value_per_k"] = round(mean / (pl["salary"] / 1000.0), 3) if mean is not None and pl.get("salary") else None
            keep = [f for f in (srow.get("flags") or []) if f not in _STATUS_FLAGS]
            fl = _status_flags(cst, now) + _pool_flags(cst, pl.get("status")) + keep
            if stale:
                fl.append("simulation_older_than_board")
                tm_out = [p for p in now_out if (((store.get("rows") or {}).get(p) or {}).get("team") == srow.get("team"))
                          and AV.level_of((((store.get("rows") or {}).get(p) or {}).get("status"))) != "out"]
                if tm_out:
                    fl.append("teammate_out_after_simulation")
            r["flags"] = fl
            sc = r.get("scenarios")
            if sc and isinstance(sc.get("if_out"), dict):
                tms = {str(dk_of_pid.get(k, k)): v for k, v in ((sc["if_out"].get("teammates") or {}).items())}
                r["scenarios"] = dict(sc, if_out=dict(sc["if_out"], teammates=tms))
            r["meta"] = dict(srow.get("meta") or {}, path="store")
            rows[j] = r
            if keep_worlds and pid in ((store or {}).get("worlds") or {}):
                worlds[j] = unpack_worlds_q(store["worlds"][pid])
            continue
        if rec and rec.get("projection"):
            rows[j] = _canonical_row(pl, rec, cst, now, store is None)
            continue
        rows[j] = _unprojected(pl, ("not on the published board (under its 18-minute floor, or unmatched) and not in "
                                    "the simulation store" if store else "not on the published board, and no "
                                    "simulation store for this date yet"), status=cst, now=now, rec=rec,
                               flags=["unmatched"] if rec is None else [])
    meta["timing_s"] = round(time.time() - t0, 3)
    meta["worlds_index"] = [j for j in range(len(players)) if worlds[j] is not None]
    meta["worlds_note"] = ("worlds[j] is row j's n draws from the date's store (one seeded draw of the whole date, "
                           "shared by every row) in QUARTER points (x worlds_scale = DraftKings points); None where "
                           "the store does not hold him")
    if any(w is not None for w in worlds):
        meta["worlds_scale"] = WORLDS_SCALE
    return {"players": rows, "worlds": worlds if keep_worlds and any(w is not None for w in worlds) else None,
            "meta": meta}


_STATUS_FLAGS = ("out", "doubtful", "questionable", "probable", "status_unknown", "status_stale",
                 "status_no_read_time", "gate_confirm", "gate_blocked", "pool_more_severe")
_Z = {"p10": -1.2815515655446004, "p25": -0.6744897501960817, "median": 0.0, "p75": 0.6744897501960817,
      "p90": 1.2815515655446004, "p95": 1.6448536269514722}


def _canonical_row(pl, rec, cst, now, no_store):
    """A row from the canonical record alone (no simulation): the board's dk_fp mean and SD (CONDITIONAL on
    playing; the engine's own distribution, which put 17-18% of real outcomes under its p10 held out), its
    minutes and stat means; quantiles Normal(mean, sd) floored at 0; no worlds, no P(play), no DD/TD."""
    import nba_availability as AV
    proj = rec.get("projection") or {}
    st = proj.get("stats") or {}
    dk = st.get("dk_fp") or {}
    mean, sd = dk.get("mean"), dk.get("sd")
    fp = None
    if isinstance(mean, (int, float)):
        sd = sd if isinstance(sd, (int, float)) and sd > 0 else 0.55 * mean
        fp = dict({k: round(max(0.0, mean + z * sd), 3) for k, z in _Z.items()}, mean=round(mean, 3), sd=round(sd, 3))
    m = (proj.get("minutes") or {}).get("projected")
    stats = {"pts": (st.get("pts") or {}).get("mean"), "reb": (st.get("reb") or {}).get("mean"),
             "ast": (st.get("ast") or {}).get("mean"), "tpm": (st.get("fg3m") or {}).get("mean"),
             "stl": None, "blk": None, "tov": None}
    return {"dk_id": pl.get("dk_id"), "cpt_id": pl.get("cpt_id"), "player_id": str(rec.get("player_id")),
            "name": pl.get("name"), "team": pl.get("team"), "opp": pl.get("opp"),
            "positions": list(pl.get("positions") or []), "salary": pl.get("salary"), "status": cst,
            "status_level": AV.level_of(cst), "pool_status": pl.get("status"),
            "availability": AV.classify(cst, now=now), "gate": AV.gate(cst, now=now), "starter": "unknown",
            "starter_prob": None,
            "minutes": {"mean": m, "p10": None, "p50": m, "p90": None, "p_play": None, "mean_if_plays": m},
            "stats": stats, "dd_prob": None, "td_prob": None, "fp": fp,
            "fp_per_min": round(mean / m, 4) if fp and m else None,
            "value_per_k": round(mean / (pl["salary"] / 1000.0), 3) if fp and pl.get("salary") else None,
            "hist_fppg": None, "dk_fppg": _dk_fppg(pl),
            "flags": _status_flags(cst, now) + _pool_flags(cst, pl.get("status"))
            + ["no_simulation", "conditional_on_playing"] + (["no_store"] if no_store else []),
            "reason": None, "uncertainty": {"fp_sd": fp["sd"] if fp else None, "sim_se_mean": None, "mean_band": None},
            "scenarios": None, "canonical": _canon(rec, "published Matchups NBA board"),
            "meta": {"model": MODEL, "version": VERSION, "proj_ts": now, "path": "canonical record (no simulation)",
                     "baseline": "the canonical record's dk_fp (nba_matchup, conditional on playing)",
                     "validation": "unproven"}}


# ---- the server's placement ---------------------------------------------------------------------
def _build_blob(raw):
    import pickle
    job = pickle.loads(raw)
    return pickle.dumps(build(job["players"], job["game_date"], now=job.get("now"), n_worlds=job.get("n_worlds",
                        N_WORLDS_DEFAULT), seed=job.get("seed"), questionable=job.get("questionable", "play"),
                        keep_worlds=job.get("keep_worlds", True), fill=job.get("fill", "proportional")),
                        protocol=pickle.HIGHEST_PROTOCOL)


def build_isolated(players, game_date, now=None, n_worlds=N_WORLDS_DEFAULT, seed=None, questionable="play",
                   keep_worlds=True, timeout=600, fill="proportional"):
    """build() in a niced child (the server's placement: pure-Python
    simulation; measured on a real 7-game night at 2,000 worlds, 8-10 s and a
    195 MB peak including the ~140 MB book replay). The caller holds
    deep_cache.HEAVY_BUILD. A failed child returns a payload that says so
    (ledgered NBADFS-child), never an exception."""
    import pickle
    import subprocess
    import sys
    try:
        out = subprocess.run(
            [sys.executable, "-c", "import os\ntry:\n    os.nice(10)\nexcept (AttributeError, OSError):\n    pass\n"
             "import sys, nba_dfs_proj; sys.stdout.buffer.write(nba_dfs_proj._build_blob(sys.stdin.buffer.read()))"],
            input=pickle.dumps({"players": players, "game_date": game_date, "now": now, "n_worlds": n_worlds,
                                "seed": seed, "questionable": questionable, "keep_worlds": keep_worlds,
                                "fill": fill}),
            cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout)
        if out.returncode == 0 and out.stdout:
            return pickle.loads(out.stdout)
        errlog.note("NBADFS-child", msg=f"child rc={out.returncode}", detail=_stderr_tail(out.stderr))
    except Exception as e:
        tail = _stderr_tail(getattr(e, "stderr", None), 300)      # msg is capped at 500 with the exception after it
        errlog.note("NBADFS-child", e, msg=f"stderr tail: {tail}" if tail else "")
    return {"players": [_unprojected(p, "the projection's build failed this time (ledgered NBADFS-child)")
                        for p in players or []], "worlds": None,
            "meta": {"model": MODEL, "version": VERSION, "game_date": game_date, "error": "child failed"}}
