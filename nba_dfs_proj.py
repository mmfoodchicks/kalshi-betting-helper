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
rule written first says otherwise. Kalshi's tight prop books beat the
engine's figures held out (nba_matchup.md); nothing here is an edge.

WHERE IT RUNS. Pure Python (no numpy): ~2,000 worlds of a 10-game slate in
seconds of CPU. On the server it belongs in a niced child under
deep_cache.HEAVY_BUILD (build_isolated); the PC can run it inline. Nothing
CPU-bound belongs in a gunicorn worker.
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
N_WORLDS_DEFAULT = 2000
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


def validation_label():
    """The committed verdict of the pre-registered backtest rule (research/
    reports/nba_dfs_proj.md): {"label": "unproven" | "validated_mean" |
    "validated", "detail": ...}. "unproven" when the file is missing."""
    global _VAL
    if _VAL is not None:
        return _VAL
    try:
        with open(os.path.join(DATA_DIR, "validation.json")) as fh:
            v = json.load(fh)
        _VAL = {"label": v.get("label") or "unproven", "detail": v.get("summary") or ""}
    except (OSError, ValueError) as e:
        errlog.note("NBADFS-validation", e)
        _VAL = {"label": "unproven", "detail": "no committed backtest verdict"}
    return _VAL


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
    mins = water_fill(raw, REG_MINUTES, MAX_REG)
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
_SEV = {"out": 5, "doubtful": 4, "questionable": 3, "probable": 2, "active": 1, "unknown": 0}


def norm_status(s):
    """A pool's or ESPN's status -> out / doubtful / questionable / probable /
    active / unknown."""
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


def _norm_name(n):
    import nba_matchup as NM
    return NM._norm(n)


def _espn_team(code):
    import nba_matchup as NM
    c = (code or "").upper()
    return NM._DK_TEAM.get(c, c)


def _game_seed(seed, key):
    return zlib.crc32(f"{seed}|{key}".encode()) & 0x7FFFFFFF


def _ghost_part(X, key, side):
    """A debut (no history in the two seasons held): minutes from the measured
    debut prior, stats not projected."""
    import nba_matchup as NM
    gp = X.get("debut") or {}
    m = gp.get("minutes_if_plays", 8.0)
    return Part(key, side, m, NM.min_nodes(m, NM.params(), "min_dist"), gp.get("p_play", 0.4))


# ---- the entry point ---------------------------------------------------------------------------
def build(players, game_date, now=None, n_worlds=N_WORLDS_DEFAULT, seed=None, *, state=None, statuses=None,
          games=None, questionable="play", keep_worlds=True, entries=None):
    """The projections for one DraftKings NBA pool on `game_date` (the ISO US
    date of the slate). `players`: [{dk_id, name, team, opp, positions,
    salary, status (optional), game_id / start_ts (optional), starter
    (optional, True only for a confirmed starter), fppg (optional, the pool's
    own AvgPointsPerGame)}].

    Returns {"players": [one row per input, in input order], "worlds": [one
    list of n fantasy-point draws per row, None for a row not projected] or
    None, "meta": {...}}. A row the engine cannot project carries fp None and
    `reason`. Never raises (a failure is a payload that says so, ledgered
    NBADFS-build). `state`, `statuses`, `games` and `entries` are injected by
    the backtest and the guards; production reads the deep store and ESPN.
    """
    t0 = time.time()
    now = time.time() if now is None else now
    try:
        return _build(players or [], game_date, now, int(n_worlds), seed, state, statuses, games, questionable,
                      keep_worlds, entries, t0)
    except Exception as e:
        errlog.note("NBADFS-build", e, path=game_date)
        return {"players": [_unprojected(p, "the projection failed this time (ledgered NBADFS-build)")
                            for p in players or []], "worlds": None,
                "meta": {"model": MODEL, "version": VERSION, "game_date": game_date, "error": f"{type(e).__name__}: {e}"}}


def _unprojected(p, reason, status=None, flags=None):
    return {"dk_id": p.get("dk_id"), "name": p.get("name"), "team": p.get("team"), "opp": p.get("opp"),
            "positions": list(p.get("positions") or []), "salary": p.get("salary"),
            "status": status or norm_status(p.get("status")), "starter": "unknown", "starter_prob": None,
            "minutes": None, "stats": None, "dd_prob": None, "td_prob": None, "fp": None, "fp_per_min": None,
            "value_per_k": None, "hist_fppg": None, "dk_fppg": _dk_fppg(p), "flags": list(flags or []) + ["not_projected"],
            "reason": reason, "uncertainty": None, "scenarios": None,
            "meta": {"model": MODEL, "version": VERSION, "validation": validation_label()["label"]}}


def _dk_fppg(p):
    v = p.get("fppg", p.get("avg_ppg"))
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return {"value": v, "source": "DraftKings' AvgPointsPerGame as the pool supplied it (a lagging season average)"}


def _build(players, game_date, now, n, seed, state, statuses, games, questionable, keep_worlds, entries, t0):
    import nba_matchup as NM
    import nba_matchup_data as D
    import nba_matchup_profiles as M
    P = NM.params()
    X = params()
    season = D.season_of(game_date)
    meta = {"model": MODEL, "version": VERSION, "game_date": game_date, "n_worlds": n, "built_ts": time.time(),
            "proj_ts": now, "questionable_mode": questionable, "validation": validation_label(),
            "scoring": "DraftKings NBA Classic (dk_score); a Showdown captain is 1.5x the whole line",
            "notes": []}
    if not P.get("coefs") or not X.get("_LT"):
        why = "no committed fit (research/data/nba_matchup or research/data/nba_dfs_proj)"
        return {"players": [_unprojected(p, why) for p in players], "worlds": None, "meta": dict(meta, error=why)}
    state = state or NM.load_book(season)
    if not state or not state.get("book"):
        why = f"no matchup book for {season} yet (the nba_matchup job has not run)"
        return {"players": [_unprojected(p, why) for p in players], "worlds": None, "meta": dict(meta, error=why)}
    if state.get("through") and game_date <= state["through"]:
        # the as-of rule: a book that holds the date's games (or later) would read their results
        why = (f"the matchup book already holds games through {state['through']}: a projection for {game_date} "
               "would read that date's own results")
        return {"players": [_unprojected(p, why) for p in players], "worlds": None, "meta": dict(meta, error=why)}
    book = state["book"]
    book.roll(season)
    logs = state.get("logs") or {}
    meta["data_through"] = state.get("through")
    meta["data_ts"] = state.get("ts") or state.get("built")
    if games is None:
        try:
            games = NM.fetch_games(game_date)
        except Exception as e:
            errlog.note("NBADFS-games", e, path=game_date)
            games = []
    gi = {}
    for g in games:
        gi[g["home"]] = (g, 0, g["away"])
        gi[g["away"]] = (g, 1, g["home"])
    if statuses is None:
        try:
            statuses = NM.fetch_statuses([g["game_id"] for g in games]) if games else {}
        except Exception as e:
            errlog.note("NBADFS-injuries", e, path=game_date)
            statuses = {}
    meta["injury_report"] = "ESPN injury report (game summaries)" if statuses else "none read"
    if entries is None:
        entries = _season_entries(season, game_date)
    app = appearances(entries, game_date)
    season_dn = M._day(f"{season}-08-01")
    idx = {}
    for pid, pl in book.players.items():
        if pl.team and pl.name:
            idx.setdefault((_norm_name(pl.name), pl.team), pid)
    rows = [None] * len(players)
    # who plays for whom, and every man's status
    by_team = {}
    for j, pl in enumerate(players):
        team = _espn_team(pl.get("team"))
        if team not in gi:
            rows[j] = _unprojected(pl, f"{pl.get('team')} has no game on {game_date} in ESPN's schedule")
            continue
        pid = idx.get((_norm_name(pl.get("name")), team))
        by_team.setdefault(team, []).append((j, pid))
    worlds = [None] * len(players)
    seed_used = seed if seed is not None else random.SystemRandom().randrange(2 ** 31)
    meta["seed"] = seed_used
    # the games, each simulated once with both sides together
    for g in sorted({str(v[0]["game_id"]): v[0] for v in gi.values()}.values(), key=lambda g: str(g["game_id"])):
        sides = (g["home"], g["away"])
        if not any(t in by_team for t in sides):
            continue
        started = g.get("start_ts") is not None and now >= g["start_ts"]
        game_parts, inputs, team_info = [[], []], {}, {}
        for s, team in enumerate(sides):
            opp = sides[1 - s]
            pool = by_team.get(team, [])
            pool_pids = {pid for _j, pid in pool if pid is not None}
            cands = set(NM._candidates(book, team, statuses)) | pool_pids
            # every man's status: the pool's own and ESPN's report, the more severe wins
            pid_status = {pid: _status(None, _espn(statuses, pid)) for pid in cands}
            pool_status = {}
            for j, pid in pool:
                pool_status[j] = _status(players[j].get("status"), _espn(statuses, pid) if pid is not None else None)
                if pid is not None:
                    pid_status[pid] = max(pid_status.get(pid, "unknown"), pool_status[j], key=lambda v: _SEV[v])

            def is_out(pid, _ps=pid_status):
                v = _ps.get(pid)
                return v == "out" or (questionable == "out" and v in ("questionable", "doubtful"))
            ctx = NM.team_context(book, team, game_date, is_out, P, book.team(team))
            team_info[team] = {"pid_status": pid_status, "pool_status": pool_status, "ctx": ctx, "pool": pool,
                               "is_out": is_out}
            parts = []
            for pid in sorted(cands, key=str):
                if is_out(pid):
                    continue
                sn = book.player(pid, game_date)
                if sn is None:
                    continue
                inp = engine_inputs(P, book, sn, team, opp, s == 0, ctx, logs.get(pid) or [], game_date)
                pp = p_play(X, play_features(app.get(pid), inp["m_hat"], inp["days"], inp["st_e"], inp["missed_last"]))
                parts.append(Part(("p", pid), s, inp["m_hat"], inp["nodes"], pp, rate=inp["rate"], disp=inp["disp"],
                                  out=pid in pool_pids, st_e=inp["st_e"]))
                inputs[pid] = dict(inp, p_play=pp, index=len(parts) - 1)
            # a debut takes minutes once however many pool rows name him (a Showdown lists CPT and FLEX)
            seen = set()
            for j, pid in pool:
                nm = _norm_name(players[j].get("name"))
                if pid is None and pool_status[j] != "out" and nm not in seen:
                    seen.add(nm)
                    parts.append(_ghost_part(X, ("g", nm), s))
            game_parts[s] = parts
        gseed = _game_seed(seed_used, f"{sides[1]}@{sides[0]}")
        res = simulate({"parts": game_parts}, X, n, random.Random(gseed))
        # the questionable men: each one's team re-played with him out (questionable="play" only)
        scen_res = {}
        if questionable != "out":
            for s, team in enumerate(sides):
                ti = team_info[team]
                for q_pid in sorted({pid for _j, pid in ti["pool"] if pid is not None
                                     and ti["pid_status"].get(pid) in ("questionable", "doubtful")}, key=str):
                    scen_res[q_pid] = _if_out(P, X, book, logs, app, team_info, team, sides, s, q_pid, game_date, n,
                                              gseed, players)
        # the rows
        for s, team in enumerate(sides):
            ti = team_info[team]
            for j, pid in ti["pool"]:
                pl = players[j]
                st_ = ti["pid_status"].get(pid) if pid is not None else ti["pool_status"][j]
                if pid is None:
                    rows[j] = _unprojected(pl, "no NBA history in the engine's book (a debut, or a name the book "
                                               "spells differently): minutes reserved from the debut prior, no "
                                               "projection", status=st_, flags=["unmatched"])
                    continue
                if ti["is_out"](pid):
                    r = _unprojected(pl, "ruled out: zero minutes; counted in his teammates' context" +
                                     (" (questionable treated as out by request)" if st_ != "out" else ""),
                                     status=st_, flags=["out"])
                    r["minutes"] = {"mean": 0.0, "p10": 0.0, "p50": 0.0, "p90": 0.0, "p_play": 0.0, "mean_if_plays": None}
                    rows[j] = r
                    continue
                inp = inputs.get(pid)
                if inp is None:
                    rows[j] = _unprojected(pl, "no snapshot in the engine's book", status=st_)
                    continue
                rr = res[(s, inp["index"])]
                sm = summarize(rr, n, pl.get("salary"))
                rows[j] = _row(pl, pid, st_, inp, sm, ti, logs.get(pid) or [], season_dn, started,
                               scen_res.get(pid), players, now)
                if keep_worlds:
                    worlds[j] = rr["fp"]
    meta["timing_s"] = round(time.time() - t0, 2)
    meta["worlds_index"] = [j for j in range(len(players)) if worlds[j] is not None]
    meta["sim_se_note"] = ("each row's sim_se.mean is its SD / sqrt(n_worlds); quantiles move by about "
                           "sd x sqrt(q (1 - q) / n) / density")
    meta["structure"] = {
        "minutes": "the engine's minutes nodes with a game and a team script draw (loadings by starter rate), "
                   "water-filled to 240 a team (48 cap), overtime at its measured rate",
        "correlation": "Gaussian copula measured on 2024-25 (within a player, teammates with a sum-to-zero "
                       "competition term, opponents); each team's expected volume per stat conserved against "
                       "who plays the minutes",
        "fit": (X.get("fit") or {})}
    meta["worlds_note"] = ("worlds[j] is row j's n DraftKings points; world w is one draw of the whole slate, "
                           "shared by every row; None for a row not projected. A Showdown CPT row is the same "
                           "man: score him x CAPTAIN_MULT (1.5)")
    for j, pl in enumerate(players):
        if rows[j] is None:
            rows[j] = _unprojected(pl, "not reached")
    return {"players": rows, "worlds": worlds if keep_worlds else None, "meta": meta}


def _espn(statuses, pid):
    """ESPN's raw status of a man (nba_matchup.fetch_statuses keeps it as "espn";
    a caller's {"value": ...} is read too)."""
    st = (statuses or {}).get(pid) or {}
    return st.get("espn") or st.get("value")


def _status(pool_status, espn_status):
    a, b = norm_status(pool_status), norm_status(espn_status)
    return a if _SEV[a] >= _SEV[b] else b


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


def _if_out(P, X, book, logs, app, team_info, team, sides, s, q_pid, game_date, n, gseed, players):
    """{dk_id: {"fp_mean", "minutes_mean"}} for every teammate in the pool when
    the questionable man sits: his team re-played (rates with him in the
    rung-6 context, minutes re-filled) on min(n, 1000) worlds."""
    import nba_matchup as NM
    ti = team_info[team]
    base_out = ti["is_out"]

    def is_out(pid):
        return pid == q_pid or base_out(pid)
    ctx = NM.team_context(book, team, game_date, is_out, P, book.team(team))
    opp = sides[1 - s]
    pool_pids = {pid for _j, pid in ti["pool"] if pid is not None}
    cands = set(NM._candidates(book, team, {})) | pool_pids
    parts, keys = [], []
    for pid in sorted(cands, key=str):
        if is_out(pid):
            continue
        sn = book.player(pid, game_date)
        if sn is None:
            continue
        inp = engine_inputs(P, book, sn, team, opp, s == 0, ctx, logs.get(pid) or [], game_date)
        pp = p_play(X, play_features(app.get(pid), inp["m_hat"], inp["days"], inp["st_e"], inp["missed_last"]))
        parts.append(Part(("p", pid), 0, inp["m_hat"], inp["nodes"], pp, rate=inp["rate"], disp=inp["disp"],
                          out=pid in pool_pids))
        keys.append(pid)
    for j, pid in ti["pool"]:
        if pid is None and ti["pool_status"][j] != "out":
            parts.append(_ghost_part(X, ("g", j), 0))
    m = min(n, 1000)
    res = simulate({"parts": [parts, []]}, X, m, random.Random(gseed ^ 0x5A5A5A))
    dk_of = {pid: players[j].get("dk_id") for j, pid in ti["pool"] if pid is not None}
    out = {}
    for i, pid in enumerate(keys):
        r = res[(0, i)]
        if r["fp"] is None:
            continue
        out[str(dk_of.get(pid))] = {"fp_mean": round(sum(r["fp"]) / m, 2), "minutes_mean": round(sum(r["min"]) / m, 2)}
    return {"n_worlds": m, "teammates": out}


def _row(pl, pid, status, inp, sm, ti, hist, season_dn, started, scen, players, now):
    flags = []
    if status in ("questionable", "doubtful"):
        flags.append(status)
    elif status == "probable":
        flags.append("probable")
    elif status == "unknown":
        flags.append("status_unknown")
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
    qs = [players[j].get("name") for j, p2 in ti["pool"]
          if p2 is not None and p2 != pid and ti["pid_status"].get(p2) in ("questionable", "doubtful")]
    if qs:
        flags.append("teammate_questionable")
    confirmed = pl.get("starter") is True
    st_e = inp["st_e"]
    starter = "confirmed" if confirmed else ("projected" if st_e >= 0.5 else "unknown")
    # the parameter band: every rate moved by its own sampling SE together (the
    # engine's own band), read off the mean through the DK weights
    lin = sum(DK_W[s] * inp["rate"][s] for s in STATS)
    s_lin = math.sqrt(sum((DK_W[s] * inp["rate"][s] * inp["se"][s]) ** 2 for s in STATS)) / lin if lin > 0 else 0.0
    mean = sm["fp"]["mean"]
    adjustments = [{"name": "teammates_out (engine rung 6)", "who": len(ti["ctx"].get("who") or []),
                    "usage_share": round(ti["ctx"]["use"], 4)},
                   {"name": "p_play (fitted 2024-25)", "value": round(inp["p_play"], 4)},
                   {"name": "minutes_240 (fill)", "engine_m_hat": round(inp["m_hat"], 2),
                    "sim_mean_if_plays": sm["minutes"]["mean_if_plays"]}]
    row = {"dk_id": pl.get("dk_id"), "name": pl.get("name"), "team": pl.get("team"), "opp": pl.get("opp"),
           "positions": list(pl.get("positions") or []), "salary": pl.get("salary"), "status": status,
           "starter": starter, "starter_prob": round(st_e, 3), "minutes": sm["minutes"], "stats": sm["stats"],
           "dd_prob": sm["dd_prob"], "td_prob": sm["td_prob"], "fp": sm["fp"], "fp_per_min": sm["fp_per_min"],
           "value_per_k": sm["value_per_k"],
           "hist_fppg": dict(hist_fppg(hist, season_dn),
                             source="ESPN box scores, this season's games played, scored by dk_score (reconstructed; "
                                    "not DraftKings' own AvgPointsPerGame)"),
           "dk_fppg": _dk_fppg(pl), "flags": flags, "reason": None,
           "uncertainty": {"fp_sd": sm["fp"]["sd"], "sim_se_mean": sm["sim_se"]["mean"],
                           "mean_band": [round(mean * math.exp(-s_lin), 2), round(mean * math.exp(s_lin), 2)],
                           "mean_band_note": "every per-minute rate moved by its own sampling SE together (minutes and "
                                             "coefficient uncertainty are not in the band)"},
           "scenarios": ({"if_out": scen, "note": "his teammates with him OUT (rung-6 context, minutes re-filled)"}
                         if scen else None),
           "meta": {"model": MODEL, "version": VERSION, "proj_ts": now, "baseline": "nba_matchup engine: as-of "
                    "per-minute rates x the shipped minutes model (research/reports/nba_matchup.md)",
                    "adjustments": adjustments, "validation": validation_label()["label"]}}
    if confirmed:
        row["flags"].append("confirmed_starter_not_modelled")
    return row


# ---- the server's placement ---------------------------------------------------------------------
def _build_blob(raw):
    import pickle
    job = pickle.loads(raw)
    return pickle.dumps(build(job["players"], job["game_date"], now=job.get("now"), n_worlds=job.get("n_worlds",
                        N_WORLDS_DEFAULT), seed=job.get("seed"), questionable=job.get("questionable", "play"),
                        keep_worlds=job.get("keep_worlds", True)), protocol=pickle.HIGHEST_PROTOCOL)


def build_isolated(players, game_date, now=None, n_worlds=N_WORLDS_DEFAULT, seed=None, questionable="play",
                   keep_worlds=True, timeout=600):
    """build() in a niced child (the server's placement: pure-Python
    simulation, ~10-20 MB of book state). The caller holds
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
                                "seed": seed, "questionable": questionable, "keep_worlds": keep_worlds}),
            cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=timeout)
        if out.returncode == 0 and out.stdout:
            return pickle.loads(out.stdout)
        errlog.note("NBADFS-child", msg=f"child rc={out.returncode}")
    except Exception as e:
        errlog.note("NBADFS-child", e)
    return {"players": [_unprojected(p, "the projection's build failed this time (ledgered NBADFS-child)")
                        for p in players or []], "worlds": None,
            "meta": {"model": MODEL, "version": VERSION, "game_date": game_date, "error": "child failed"}}
