"""The DFS tournament engine: every legal lineup, every simulated world, one
weighted field, ranked by how often each lineup actually wins.

The lineup builders answer "which lineup has the best distribution?" with a
summary of that lineup's own totals. A top-heavy contest asks a different
question: in how many of the possible games does THIS lineup finish first
(or top 1%) against the people who entered? That is what this module
counts, and it counts it without shortcuts:

  1. the game is simulated N times (the per-player point arrays the sims
     already produce, one column per simulated game);
  2. EVERY legal lineup is enumerated -- a showdown pool of twenty players
     is a few hundred thousand lineups, and this is a matrix multiply, not
     a search;
  3. the field is a probability over those same lineups -- a softmax over
     projected lineup points, sharpened until the single most popular
     lineup holds FIELD_TOP_SHARE of the field -- so an entry's rank in a
     world is the field mass scoring above it, and a lineup's duplication
     risk is its own mass. The players the depth gate keeps us off (a WR4,
     a third back) stay in the FIELD's pool: the public plays them, and a
     world where one of them booms is a world we lose;
  4. per world, every lineup's win / top-1% / cash chance and payout are
     read off that mass (first place exactly, the payout curve through a
     normal rank approximation), and the tallies over worlds are the
     answer -- plus which lineup was the hindsight-optimal one in each
     world, tallied per lineup and per player;
  5. a portfolio of K entries is chosen greedily to cover the most worlds:
     the next entry is the one that adds the most top-1% probability in
     the worlds the entries so far do not already cover.

Needs numpy. Built for the owner's PC (pc_worker ships the result as a
board the tab serves); the server never runs this -- 200,000 lineups
across 60,000 worlds is a desktop's afternoon, not a one-core web
worker's request. Owner, 2026-09-09: "We can make this as cpu intensive as
possible ... I want like Skyrim at full max render distance."
"""

import itertools
import math
import time

import build_ckpt
import errlog

try:
    import numpy as np
except ImportError:                      # the server: no numpy on purpose
    np = None

VERSION = 3                              # 3: every leaf a plain Python value (no numpy)
# What the board's numbers MEAN, as opposed to how they are stored (VERSION):
# bumped when the rules, the field or the evaluation change, so pc_worker
# rebuilds a board that was computed under the old semantics instead of
# re-saving it. 2: opponents parsed from the live feed (the defense rule
# and the field's bring-backs active for the first time), the per-game cap
# an explicit knob, candidates scored on worlds they were not found in.
# 3: the field sampler reserves the salary of a defense the row may still
# take, so no draw dies at the last slot (the drops were cheap-QB, spend-out
# builds, 0.37% of the field).
# 4: the sampler's completion is stamped and a short field fails the build;
# fixed probe lineups ride on every board as diagnostic passengers; the
# simulator's model, version and constants are stamped.
# 5: ties are paid the way DraftKings pays them (the mass LEVEL with a
# lineup, not only the mass above it), so win_pct means first OUTRIGHT and
# the payout splits every tied position; the count of entries above is
# Poisson where its mean is small; score buckets are a hundredth of a point;
# the money columns' experimental label is built by money_gate; the board
# records which simulator model made its worlds.
# 7: the worlds are the engine model's (nfl_dfs_engine, BOARD_MODEL below):
# every world one game played snap by snap, defenses and kickers off the same
# game, the slate's own games only. Every number moves, so every board built
# under 6 is rebuilt rather than served beside the new ones.
# 8: the engine's passing volume anchored to Sleeper's projected attempts
# (nfl_dfs_engine.ATT_WEIGHT 1, 2026-10-16): every team's passing game moves,
# so every board built under 7 is rebuilt.
# 9: "best chance to win money" (2026-10-16): a sixth curve, P(finishing in a
# place that pays more than the fee), its own ranked list (top_money), and the
# steady candidates (safe_lineups) in the pool it ranks. The other lists'
# figures mean what they meant, but the pool grew, so a board built under 8
# is rebuilt rather than served without the list the owner asked for.
# 10: the optimizer field (FIELD_MODEL, 2026-10-18): each player's field
# ownership steered to 0.9 x his best-lineup share + 0.1 x the calibrated
# field's, the candidates drawn with the same pulls. Every list moves.
# 11: the stack mix real fields play (CL_STACK_DIST, 2026-12-22): the crowd's
# stacks and our own candidate draws both come from it, so a board says which
# mix it ran with by its version as well as by the mix it stamps.
ENGINE = 11
# Showdown carries its OWN semantic version. The two engines change for
# different reasons -- a classic field-model fix has nothing to say about a
# single-game board -- and each build is expensive enough (an hour for
# classic, twenty minutes for showdown) that sharing one number would spend
# the PC's evening rebuilding boards whose meaning did not move. Bump this
# when a showdown board's NUMBERS mean something new.
#
# 1: the first exhaustive showdown boards (through 2026-09-11) -- no engine
#    stamp at all, so they read as 0 and rebuild.
# 2: engine stamped, a salary- and status-sensitive pool signature, and
#    pre-lock refreshes.
# 3: the worlds are scored on the DraftKings lattice. Every player score in a
#    showdown pool -- offense, kicker and defense -- now recomputes exactly
#    from an integer stat line through DK's own scorer, so a captain's 1.5x
#    lands on the 0.01 bucket the tie arithmetic counts on instead of half a
#    hundredth away from it. The numbers mean something different: expected
#    payout falls 7-14% on the live boards (against 0.03% when the same board
#    is merely reseeded), because field mass that used to miss a score now
#    lands level with it. Strategy did NOT move -- the top twenty reorders
#    less than two legacy runs do. nfl_dfs_sim.SD_DISCRETE, engine 3.
# 4: the worlds are the engine model's (nfl_dfs_engine): the game played snap
#    by snap, the box dealt to the players, the defenses and kickers scored
#    off that same game -- every score still on DraftKings' lattice, now by
#    construction. Promoted 2026-10-16 on the pre-registered 2025 test
#    (research/reports/nfl_dfs_engine.md). Legacy-discrete stays the
#    preseason's model.
# 5: the engine's passing volume anchored to Sleeper's projected attempts
#    (nfl_dfs_engine.ATT_WEIGHT 1), shipped on the pre-registered 2026 test
#    (research/reports/nfl_dfs_engine.md).
# 6: the money curve and its ranked list (top_money); the universe is every
#    legal lineup already, so nothing else moves -- rebuilt for the list.
# 7: the FIELD holds the players our depth and roster gates keep out of our
#    entries (_field_extras: projected 1.0+, never an injury listing, the
#    universe held to 900,000 lineups), and only the rows the board reads are
#    scored against it (run_subset, exact). Monday night the served universe
#    held 56.9% of the real field (research/reports/sd_mnf.md). 2026-10-22.
SD_ENGINE = 7

# The game simulator every tournament board is built on (nfl_dfs_sim.MODELS);
# the preseason is always legacy. "engine" since 2026-10-16: on the held-out
# 2025 season, rules written before it was run, every link passed -- the
# corrected run (2577f9e; the first run scored worlds drawn from the wrong
# tables, research/reports/nfl_dfs_engine.md has both):
#
#                      offence CRPS  PIT KS   pair RMSE  cross-team  DST CRPS  K CRPS
#   legacy (was)       3.9535        0.1772   0.2567     0.1516      3.1106    2.5937
#   constrained        3.8181        0.0251   0.0857     0.1347      3.1110    2.5922
#   engine, env 0.14   3.8388        0.0496   0.0480     0.0559      3.0996    2.5488
#
# 256 games, weeks 2-18, 400 worlds each. The engine is 0.5% behind the
# constrained model on the players' own marginals (inside the 1% the rule
# allowed) and the only model that carries the two teams together (QB1 / opp
# QB1 0.250 against a real 0.224; constrained 0.027) -- the coupling a
# showdown roster and a game stack are made of. Its weakest link is the PIT,
# which passed by 0.0004 (0.0496 against a 0.050 limit): its receivers ran hot
# on 2025 (WR1 15.06 simulated against 13.65 real). Since the same day its
# passing volume is anchored to Sleeper's projected attempts
# (nfl_dfs_engine.ATT_WEIGHT; on 2025, seen, that engine scores 3.8217 with a
# PIT of 0.0401).
BOARD_MODEL = "engine"


def available():
    return np is not None


def plain(obj):
    """`obj` with every numpy leaf replaced by its Python value (scalars to
    float/int/bool, arrays to lists), recursively; dicts, lists and tuples keep
    their shape. Every artifact leaves through here. The server has no numpy
    on purpose, so ONE numpy scalar anywhere in the pickle makes the whole
    board unreadable there: the first classic build (2026-09-10, 72 minutes)
    carried np.float64 in the ev/roi_pct of every row (round() keeps the
    numpy type, and a json.dump check hides it because np.float64 subclasses
    float); the server ledgered BOARD-read x41, the tab said "not built yet"
    and the queued request looked like it never fired."""
    if isinstance(obj, dict):
        return {plain(k): plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [plain(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(plain(v) for v in obj)
    if np is not None:
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, np.generic):
            return obj.item()
    return obj


# ---- lineups ---------------------------------------------------------------
def enumerate_showdown(players, cap, cpt_mult=1.5, min_teams=2, entry_ok=None,
                       cpt_ok=None):
    """Every legal 1 CPT + 5 FLEX lineup: (idx (L, 6) int32 with the captain
    first, weights (L, P) float32 with cpt_mult on the captain, allowed (L,)
    bool -- which lineups WE may enter (entry_ok(cap_p, picked) -> bool),
    the field may hold any of them). Legal = under the cap, both teams."""
    P = len(players)
    sal = [int(p["salary"]) for p in players]
    csal = [int(p["cpt_salary"]) for p in players]
    team = [p.get("team") or "" for p in players]
    rows, allowed = [], []
    for c in range(P):
        if cpt_ok is not None and not cpt_ok(players[c]):
            cap_allowed = False
        else:
            cap_allowed = True
        budget = cap - csal[c]
        if budget < 0:
            continue
        others = [i for i in range(P) if i != c and sal[i] <= budget]
        for combo in itertools.combinations(others, 5):
            s = sal[combo[0]] + sal[combo[1]] + sal[combo[2]] + sal[combo[3]] + sal[combo[4]]
            if s > budget:
                continue
            if len({team[c], team[combo[0]], team[combo[1]], team[combo[2]],
                    team[combo[3]], team[combo[4]]} - {""}) < min_teams:
                continue
            rows.append((c,) + combo)
            ok = cap_allowed
            if ok and entry_ok is not None:
                ok = entry_ok(players[c], [players[i] for i in combo])
            allowed.append(ok)
    if not rows:
        return None, None, None
    idx = np.asarray(rows, dtype=np.int32)
    W = np.zeros((len(rows), P), dtype=np.float32)
    ar = np.arange(len(rows))
    W[ar, idx[:, 0]] = cpt_mult
    for k in range(1, 6):
        W[ar, idx[:, k]] = 1.0
    return idx, W, np.asarray(allowed, dtype=bool)


FIELD_TOP_SHARE = 0.002
# How concentrated the public is. The one hard number: DraftKings' 2021-09-20
# GB-DET showdown Millionaire paid 231 identical winning lineups (about 0.1%
# of that field), and the winner is rarely the MOST popular build, so the
# most popular one is taken as 0.2% -- roughly 260 copies in a 132,000-entry
# contest. A placeholder until the app can grade a real results file: the v0
# field (a product of the app's ownership guesses, nine players pinned at a
# 45% cap) was so flat that the best lineup showed a 25% top-1% chance and a
# +10,000% ROI against a 132,000-entry field. Measured 2026-09-09.


def field_weights(players, idx, cpt_mult=1.5, top_share=FIELD_TOP_SHARE):
    """The field as a probability over lineups: softmax(beta * projected
    points), beta found by bisection so the most popular lineup holds
    `top_share` of the field. Returns (f, beta). One knob, and it is the
    knob that decides duplication and the mass ahead of a chalk build."""
    proj = np.asarray([float(p.get("proj") or 0.0) for p in players], dtype=np.float64)
    mu = proj[idx[:, 0]] * cpt_mult + proj[idx[:, 1:]].sum(axis=1)
    mu = mu - mu.max()                      # the top lineup's weight is exp(0) = 1
    lo, hi = 0.0, 12.0
    for _ in range(60):
        beta = 0.5 * (lo + hi)
        share = 1.0 / np.exp(beta * mu).sum()
        if share < top_share:
            lo = beta
        else:
            hi = beta
    beta = 0.5 * (lo + hi)
    f = np.exp(beta * mu)
    return f / f.sum(), float(beta)


def field_ownership(players, idx, f):
    """What the field model implies per player: (captain %, flex %)."""
    P = len(players)
    oc = np.bincount(idx[:, 0], weights=f, minlength=P)
    of = np.zeros(P, dtype=np.float64)
    for k in range(1, idx.shape[1]):
        of += np.bincount(idx[:, k], weights=f, minlength=P)
    return 100.0 * oc, 100.0 * of


# ---- the payout curve as a function of the field mass above you -----------
def _ncdf_arr(x):
    # numpy has no erf; a rational approximation good to ~1e-7 (Abramowitz
    # and Stegun 7.1.26), vectorized.
    z = np.abs(x) / math.sqrt(2.0)
    t = 1.0 / (1.0 + 0.3275911 * z)
    y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t
                - 0.284496736) * t + 0.254829592) * t * np.exp(-z * z)
    return np.where(x >= 0, 0.5 * (1.0 + y), 0.5 * (1.0 - y))


def _npdf_arr(x):
    return np.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def _norm_loss(a):
    """E[(Z - a)+] for a standard normal Z, the integral of the upper tail:
    phi(a) - a(1 - Phi(a)). Used to average a prize schedule over a band of
    finishing positions in closed form."""
    return _npdf_arr(a) - a * (1.0 - _ncdf_arr(a))


def contest_capacity(contest):
    """The contest's field size for the payout grid: DraftKings' maximumEntries
    and nothing else. None when the detail record does not carry it.

    This used to be `max_entries or entered or 10000`. `entered` is the CURRENT
    fill, and a board is built hours before lock, when fill is lowest -- the S6
    capture read the $1.5M DEN @ KC contest at 1,267 of 88,235 entries (1.4%).
    A detail record without maximumEntries would therefore have been modelled
    at about a seventieth of its size, with every Top-q line, the tie grid and
    the payout curve wrong by that factor and nothing in the output saying so.
    A guess that wrong is worse than no board; the callers refuse to build."""
    try:
        mx = int((contest or {}).get("max_entries") or 0)
    except (TypeError, ValueError):
        mx = 0
    return mx if mx > 0 else None


def _contests_with_capacity(details, kind="classic"):
    """The contest records a payout grid can be sized for, in the order given.

    Fail closed, never guess, never poison the siblings: a record without a
    payout ladder or without maximumEntries is dropped with a TOURN-capacity
    ledger note that names the contest, and every valid contest beside it goes
    on to be built. One malformed DraftKings record used to be modelled on its
    current fill; it must never take the whole slate down either."""
    kept = []
    for c in details or []:
        if not c or not c.get("payouts"):
            continue
        if contest_capacity(c) is None:
            errlog.note("TOURN-capacity", msg=f"{kind} contest detail carries no maximumEntries; "
                        "dropped rather than modelled on the current fill",
                        path=str(c.get("id")))
            continue
        kept.append(c)
    return kept


def cum_prize(payouts, n):
    """Prize money paid to positions 1..n in total. `n` may be an array and
    may be fractional -- a position part-way through a bracket is prorated,
    which is what keeps the average over a band of positions continuous."""
    n = np.asarray(n, dtype=np.float64)
    out = np.zeros(n.shape, dtype=np.float64)
    for row in payouts or []:
        lo, hi, p = int(row["from"]), int(row["to"]), float(row["prize"])
        if p <= 0 or hi < lo:
            continue
        out += p * np.clip(n - (lo - 1), 0.0, float(hi - lo + 1))
    return out


def tie_payout(payouts, above, tied):
    """What DraftKings pays ONE entry that has `above` entries strictly ahead
    of it and `tied` other entries on its exact score.

    DK does not break ties: the tied entries occupy positions above+1 through
    above+1+tied and split the prizes for those positions equally. So a
    two-way tie for first in a contest paying 1,000,000 and 500,000 pays each
    750,000, and a tie that straddles the cash line pays everyone in it the
    average -- including the entries that would have missed the money."""
    above = np.asarray(above, dtype=np.float64)
    tied = np.asarray(tied, dtype=np.float64)
    return (cum_prize(payouts, above + 1.0 + tied) - cum_prize(payouts, above)) / (tied + 1.0)


def _band_expect(rows, m, s, x):
    """E[ cum_prize(R + x) ] for the finishing rank R ~ Normal(m, s), with the
    prize schedule prorated inside a bracket. Closed form: each bracket
    contributes p * E[clip(R + x - (lo-1), 0, width)], and E[clip(Z, 0, W)]
    for a normal Z is s times the difference of two normal loss functions."""
    out = np.zeros(np.shape(m), dtype=np.float64)
    for lo, hi, p in rows:
        w = float(hi - lo + 1)
        mu = m + x - (lo - 1)
        out += p * s * (_norm_loss(-mu / s) - _norm_loss((w - mu) / s))
    return out


TIE_T_MAX = 128         # tie counts carried one by one; beyond this the count's
TIE_LAM_MAX = 64.0      # own spread (sqrt(lambda)) is small beside the band
TIE_E_MAX = 0.05        # tie masses above this are read as this (the prize
                        # schedule is flat wherever a twentieth of the field
                        # shares a score, so the cap costs nothing)
# How many entries finish above us is Binomial(C-1, F). Where that mean is
# small -- which is exactly where the money is, one entry in 832,000 -- the
# normal approximation is badly wrong: at C=5,000 and F=1e-4 it valued a
# 1,000,000 top prize at 825,000 against a true 767,000, 7.6% high, because
# a Binomial with mean 0.5 is nothing like a bell curve. Below this mean the
# count is taken as Poisson term by term instead (exact to the third figure
# against a direct multinomial draw), with lambda chosen so that P(nobody
# above) is (1-F)^(C-1) exactly; above it the normal is used, and there the
# prize schedule is flat enough that it costs nothing.
POIS_LAM_MAX = 60.0
POIS_K_MAX = 260


# Log factorials, built on first use. At module level this was a numpy call,
# and this module has to import where numpy does not exist: the guards run in
# CI installs none, so the suite died on its own import and the commit went
# red. (It did NOT take down a route -- nothing the web app serves imports
# this module; that overstatement is corrected in limitation 9 of the audit
# report.) Nothing at module scope may touch np.
_LOG_FACT = None


def _log_fact(n=POIS_K_MAX + 1):
    global _LOG_FACT
    if _LOG_FACT is None or len(_LOG_FACT) < n + 1:
        _LOG_FACT = np.cumsum(np.concatenate([[0.0], np.log(np.arange(1, n + 1, dtype=np.float64))]))
    return _LOG_FACT


def _pois_cdf_table(lam, kmax=POIS_K_MAX):
    """(len(lam), kmax+1) Poisson CDF, built from the log pmf."""
    lam = np.asarray(lam, dtype=np.float64)[:, None]
    k = np.arange(0, kmax + 1, dtype=np.float64)[None, :]
    logpmf = -lam + k * np.log(np.maximum(lam, 1e-300)) - _log_fact()[None, : kmax + 1]
    return np.clip(np.cumsum(np.exp(logpmf), axis=1), 0.0, 1.0)


def _tie_nodes(lam):
    """Quadrature over T, the number of OTHER entries on our exact score:
    T ~ Poisson(lambda) term by term while lambda is small, and lambda
    itself when it is not -- a tie group of hundreds spans a stretch of the
    prize schedule so flat that the group's own size fluctuation cannot
    matter."""
    if lam <= 0:
        return np.array([0.0]), np.array([1.0])
    if lam > TIE_LAM_MAX:
        return np.array([float(lam)]), np.array([1.0])
    t = np.arange(0, TIE_T_MAX + 1, dtype=np.float64)
    w = np.exp(-lam + t * math.log(lam) - _log_fact()[: TIE_T_MAX + 1])
    return t, w / w.sum()


def money_places(payouts, entry_fee, places):
    """The deepest finishing position whose prize is MORE than the entry fee:
    finish there or better and the entry made money. `places` (the paid
    count) when the schedule is missing, so a contest read without its
    payout table falls back to the cash line rather than to nothing."""
    rows = [(int(r["from"]), int(r["to"]), float(r["prize"])) for r in (payouts or [])
            if int(r["to"]) >= int(r["from"])]
    if not rows:
        return int(places)
    return max((hi for lo, hi, p in rows if p > float(entry_fee)), default=0)


def payout_grid(C, payouts, entry_fee, places, n=6000, n_tie=160):
    """The payout curves as a function of F = the field mass scoring strictly
    ABOVE an entry and E = the field mass scoring EXACTLY LEVEL with it, both
    on grids dense near zero.

    F only: P(first or a share of it), (1-F)^(C-1) exactly; P(top 1%),
    P(top 0.1%), P(cash). Those three are right under ties as they stand,
    because a tie that straddles a line still pays everyone in it and the
    rank is the number strictly above plus one.

    F and E: P(sole first), (1-F-E)^(C-1), and the expected payout, which
    ties change a great deal. One sampled field lineup on our score in a
    300,000-lineup sample stands for 2.8 entries of an 832,000 contest, so
    the top prize splits about four ways; assuming no tie overstates
    first-place money by that factor. DraftKings does not break ties: the
    tied entries take positions above+1 .. above+1+tied and split those
    positions' prizes equally (tie_payout), so the payout here is that rule
    averaged over the distribution of both counts."""
    C = max(2, int(C))
    F = np.concatenate([np.array([0.0]), np.logspace(-9, 0, n - 1)])
    F = np.minimum(F, 1.0)
    E = np.concatenate([np.array([0.0]), np.logspace(-9, math.log10(TIE_E_MAX), n_tie - 1)])
    m = 1.0 + (C - 1) * F
    s = np.sqrt(np.maximum(1e-9, (C - 1) * F * (1.0 - F)))
    first = np.power(1.0 - F, C - 1)
    # lambda from the exact P(nobody above), so the Poisson branch keeps the
    # one probability the whole top of the schedule turns on
    lamA = -(C - 1) * np.log(np.maximum(1.0 - F, 1e-300))
    pois = lamA <= POIS_LAM_MAX
    cdfA = _pois_cdf_table(lamA[pois]) if pois.any() else np.zeros((0, POIS_K_MAX + 1))

    def p_at_most(k):
        """P(A <= k) on the whole F grid: Poisson where the mean is small,
        the normal approximation of the rank where it is not."""
        out = _ncdf_arr((k + 1.5 - m) / s)
        if pois.any():
            kk = np.clip(np.asarray(k, dtype=np.int64), -1, POIS_K_MAX)
            head = np.where(kk < 0, 0.0, cdfA[np.arange(cdfA.shape[0]), np.maximum(kk, 0)])
            if np.ndim(k) == 0 and k > POIS_K_MAX:
                head = np.ones(cdfA.shape[0])
            out = out.copy()
            out[pois] = head
        return out

    top1 = p_at_most(max(1, int(0.01 * C)) - 1)
    # top 0.1%: in an 832,000-entry Millionaire first place is too rare to
    # rank on and the top 1% is 8,300 places; the top 832 is the money.
    top01 = p_at_most(max(1, int(0.001 * C)) - 1)
    cash = p_at_most(int(places) - 1)
    # "Win money": a place that pays MORE than the entry fee, the deepest of
    # which is the money line. On every DraftKings football schedule read on
    # 2026-10-16 (the week-6 Classic and Showdown contests) the smallest prize
    # beat the fee, so the money line is the cash line and this IS `cash`; a
    # schedule whose last places only hand the fee back (or less) moves the
    # line up, and a schedule with no prize above the fee has no money line.
    mplaces = money_places(payouts, entry_fee, places)
    money = cash if mplaces == int(places) else (p_at_most(mplaces - 1) if mplaces > 0
                                                 else np.zeros(n, dtype=np.float64))
    rows = [(int(r["from"]), int(r["to"]), float(r["prize"]))
            for r in (payouts or []) if float(r["prize"]) > 0 and int(r["to"]) >= int(r["from"])]

    def prize_at_shift(i):
        """E[prize paid for finishing position A + 1 + i]."""
        out = np.zeros(n, dtype=np.float64)
        for lo, hi, p in rows:
            out += p * (p_at_most(hi - 1 - i) - p_at_most(lo - 2 - i))
        return out

    R = np.stack([prize_at_shift(i) for i in range(TIE_T_MAX + 1)])          # (T+1, n)
    S = np.cumsum(R, axis=0)
    B = S / (np.arange(1, TIE_T_MAX + 2, dtype=np.float64)[:, None])         # band average per tie count
    base = _band_expect(rows, m, s, -1.0)
    ev2 = np.empty((n, n_tie), dtype=np.float64)
    win_sole = np.empty((n, n_tie), dtype=np.float64)
    share1 = np.empty((n, n_tie), dtype=np.float64)
    prize1 = float(cum_prize(payouts, np.array([1.0]))[0])
    for j, e in enumerate(E):
        lam = (C - 1) * e
        if lam > TIE_LAM_MAX:
            # a tie group of tens or hundreds: the closed-form band average,
            # which needs no term-by-term count. (Reading the deterministic
            # node as an index into the term-by-term table instead would have
            # read tie count zero and handed back the no-tie payout: caught
            # by the guard that the payout never rises with the tie mass.)
            ev2[:, j] = (_band_expect(rows, m, s, lam) - base) / (lam + 1.0)
        else:
            tj, wj = _tie_nodes(lam)
            ev2[:, j] = wj @ B[: len(tj)]
        # given nobody is above us, each of the others ties us with
        # probability e/(1-F); E[1/(T+1)] for a Poisson count is
        # (1 - exp(-lambda))/lambda
        lam0 = np.minimum((C - 1) * e / np.maximum(1.0 - F, 1e-12), 1e6)
        g0 = np.where(lam0 > 1e-9, (1.0 - np.exp(-lam0)) / np.maximum(lam0, 1e-12), 1.0)
        share1[:, j] = first * g0
        win_sole[:, j] = np.power(np.clip(1.0 - F - e, 0.0, 1.0), C - 1)
    # More entries level with us can only lower the payout: the band widens
    # into smaller prizes and is divided among more people. The two branches
    # (term by term, then the closed-form band) meet with a step of about 8%
    # where they cross, at a tie group of 64 -- by then the payout is a
    # thousandth of the top prize, so the step is worth a hundred dollars of
    # a million-dollar schedule. Clamped to the shape the mathematics
    # guarantees, and the largest clamp is reported rather than hidden.
    clamp = float(np.max(np.diff(ev2, axis=1), initial=0.0))
    ev2 = np.minimum.accumulate(ev2, axis=1)
    return {"F": F, "E": E, "first": first, "top1": top1, "top01": top01, "cash": cash,
            "money": money, "money_places": int(mplaces),
            "ev": ev2[:, 0], "ev2": ev2, "win_sole": win_sole, "first_share": share1,
            "monotone_clamp": clamp,
            "C": C, "places": places, "entry_fee": float(entry_fee), "prize1": prize1}


# The curves a world reads by the field mass ABOVE the entry alone, and the
# two it reads by that mass together with the mass LEVEL with it.
# ---- Stage 3D: when may the money columns be published as fact? ----------
# Three links have to hold before a first-place probability, an expected
# payout or an ROI is worth reading as a number rather than as a ranking.
#
#   1. RESOLUTION. The field is a SAMPLE. With M sampled lineups the
#      smallest mass it can report above an entry is 1/M, while the contest
#      asks about 1/C. At M = 300,000 against C = 832,000 one sampled
#      lineup stands for 2.8 entries, so the first-place column is a count
#      of clean sweeps of the sample, and its LEVEL is a property of the
#      sample size. Measured in Stage 3A: the truth is below the sample's
#      resolution in most (candidate, world) pairs at the top.
#   2. TIES. DraftKings splits the tied positions' prizes. Stage 3B pays
#      that rule (tie_payout) instead of assuming the entry stands alone.
#      This link holds.
#   3. DUPLICATES. How many entries are our exact lineup is read off the
#      same sample's collisions -- zero, one or two lineups at the top.
#      Stage 3C measured what it converges to on a field ten times larger
#      and could not replace the estimator with an exact one: the sampler
#      has no closed-form density (the salary reserve makes a pick depend
#      on the money already spent), so there is no dynamic programme and
#      no importance weight. This link is a measurement, not a proof.
#
# Link 1 fails by arithmetic on every board this engine builds, so the
# money columns stay experimental and the board says why. Raising the
# field to the contest's size would fix the arithmetic; it would not fix
# the field MODEL, which is a guess at what the public builds.
MONEY_TIES_PAID = True                   # Stage 3B
MONEY_DUP_EXACT = False                  # Stage 3C: measured, not derived


def field_duplication(idx, w, kind):
    """The field MODEL's pair collision, in the real standings' own
    definition (dk_standings.summarize's distinct_pair_collision): the chance
    that two different entries hold the same lineup -- classic, the same nine
    players in any slots; showdown, the same captain and the same five flex.

    Classic: the board's field is a SAMPLE of M rows, so this is the
    unbiased U-statistic sum n(n-1) / (M(M-1)) over its distinct lineups --
    the same estimator the real contest's figure is, and an estimate of the
    model's sum of p^2 if the rows are independent draws. Showdown: the field
    is the whole enumerated universe with its weights, so it is that sum
    exactly. Stamped on every board (2026-11-26, the duplication study:
    research/reports/dk_duplication.md) so a board's model can be read against
    the contest's real figure from the data branch. A description, never an
    input: no number on the board reads it. Never raises."""
    try:
        a = np.asarray(idx)
        if a.ndim != 2 or len(a) < 2:
            return None
        if kind == "showdown":
            if w is None:
                return None
            # each enumerated row is a distinct (captain, flex set): sum of p^2
            p = np.asarray(w, dtype=np.float64)
            tot = float(p.sum())
            if not tot > 0:
                return None
            val, basis = float(((p / tot) ** 2).sum()), "the field's own weights over every legal lineup: sum p^2, exact"
            rows = int(len(a))
        else:
            # the same estimator field_model.collision has carried on classic
            # boards since cl_sampler (_collision); repeated here so both kinds
            # answer under one key
            val, rows = _collision(a), int(len(a))
            basis = ("the field sample's rows (players sorted, so slots do not matter): "
                     "sum n(n-1) / (M(M-1)), the real figure's estimator")
        return {"model_pair_collision": val, "rows": rows, "kind": kind, "basis": basis,
                "definition": "the chance two different entries hold the same lineup "
                              "(dk_standings.summarize: distinct_pair_collision)",
                "experimental": True}
    except Exception as e:
        errlog.note("TOURN-dup", e)
        return None


def money_gate(field_n, contest_C):
    """Whether the win, payout and ROI columns may be published as
    authoritative. Returns the block a board carries."""
    per_lineup = float(contest_C) / max(1, int(field_n))
    resolves = per_lineup <= 1.0
    ok = bool(resolves and MONEY_TIES_PAID and MONEY_DUP_EXACT)
    why = ("the first-place estimate rests on the field sample's extreme tail: with "
           f"{int(field_n):,} sampled lineups against {int(contest_C):,} entries, one sampled lineup "
           f"stands for {per_lineup:.1f} entries and the smallest mass the sample can report is "
           f"1 in {int(field_n):,}. Ties are paid the way DraftKings pays them (Stage 3B). The "
           "duplicate count is still measured rather than derived: an exact path-summed "
           "construction probability now exists for a fixed lineup (dfs_pathprob), but against "
           "three million draws it runs about 5% light at the median with one lineup 2.8 standard "
           "errors low, so the undercount is neither resolved nor bounded and this link stays shut. "
           "Resolution and duplication are what keep these columns experimental. Rank on top 1% "
           "and top 0.1%. The lists' own first-place and EV figures are selection-inflated too: "
           "valued on fresh worlds against a 1.2M-lineup field, week 1's top-20 win list held about "
           "a quarter of its shown first-place rate and the EV list about a third at 40,000 "
           "worlds, a third and under half at 160,000 (research/reports/cl_worlds.md).")
    return {"columns": ["win_pct", "win_any_pct", "ev", "ev_notie", "roi_pct"],
            "authoritative": ok,
            "links": {"sample_resolves_the_contest": bool(resolves),
                      "ties_paid_as_the_house_pays_them": bool(MONEY_TIES_PAID),
                      "duplicates_exact": bool(MONEY_DUP_EXACT)},
            "entries_per_sampled_lineup": round(per_lineup, 2),
            "why": why}


# Showdown's public field is EXHAUSTIVE, not sampled: every legal lineup is
# enumerated and carries an explicit weight, so the resolution problem that
# keeps classic's money columns shut does not exist here. What does exist is
# worse for the same columns -- those weights come from one uncalibrated knob.
SD_MONEY_FIELD_CALIBRATED = False
# FIELD_TOP_SHARE is set from a single published contest (the 2021 GB-DET
# Millionaire's 231-way tie) and has never been fitted against real showdown
# ownership: not captain rates, not flex rates, not 5-1/4-2/3-3 shares, not
# the duplication distribution. Flip this only when a held-out comparison
# against historical contests supports it, and never because a board looks
# sensible.
SD_MONEY_TIES_PAID = True       # the same tie-aware payout classic uses
# Measured on the live pool, 1,972,000 simulated scores: 47.35% of them cannot
# occur under DraftKings scoring at all (50.2% of quarterbacks, 50.1% of
# receivers, 45.8% of kickers, 31.2% of defenses -- research/data/sd_lattice.json;
# an earlier version of this comment quoted a different run, 1,952,000 / 48.7%,
# that no artifact carries; the residual is exactly half a lattice step, so
# they sit on odd hundredths). The legacy simulator pins
# each player's mean by MULTIPLYING his whole point array by proj/raw, shifts
# a defense by a floating amount, and rounds to two decimals -- so the scores
# land on a 0.01 grid, and DraftKings' offensive scoring lives on 0.02
# (0.04/passing yard, 0.1/rushing and receiving yard, whole receptions and
# touchdowns, whole bonuses).
#
# That matters here more than anywhere else in the app: showdown's first-place
# column is a SOLE-win probability, which is decided by how often scores tie,
# and a score grid finer than the legal one biases exact-tie probability
# DOWNWARD. Measured on the same game rebuilt with integer components
# (research/sd_discrete, 20,000 worlds): the exact-tie rate between two player
# scores goes up 6.1x, and between two six-player LINEUP TOTALS 2.36x, which is
# the one a split payout turns on. Both had to be measured; the grid spacing
# implies neither.
#
# CLOSED, 2026-09-12, and the severity is smaller than this comment used to
# imply. The fix was neither of the two options listed here before. The legacy
# simulator already drew components and already scored them with DK's own
# scorer, so only the yards and catches were continuous and the real damage was
# a multiply afterwards; nfl_dfs_sim.SD_DISCRETE draws them whole and pins the
# mean upstream. Showdown serves it, Classic does not, and the Classic path is
# byte-identical on a seeded digest of the whole pool. Validated end to end in
# research/sd_support: 26 of 26 offensive scores recompute from their own
# integer stat lines to 7.1e-15, every kicker and defense score is a whole
# number, and the engine's 0.01 bucket reproduces the exact six-player total for
# every sampled lineup in every world.
#
# What the LIVE boards said about severity -- and, corrected 2026-09-12 after an
# independent audit read the artifact instead of this comment, what they did NOT
# say. The numbers below were always right; an earlier version of this comment
# attached the wrong EVENT to two of them.
#
# research/sd_live_ab measures ONE tie statistic: for each build's own top-200
# lineups by top-1% rank, the mean probability mass sitting on a SHARED first
# place, win_any - win_sole. That candidate-level mean moved x1.07 (DEN@KC) and
# x0.94 (DAL@NYG) -- opposite directions, inside the noise of merely reseeding
# the same board, which moved it x1.04. That is the whole of what the ratio
# says, and it says it about 200 hand-picked lineups, not about the contest.
#
# It is NOT the probability that the contest's first place is shared. Nothing in
# this tree measures that: it needs an estimator over the whole 88,000-entry
# field, and none exists. This comment used to report 84.2% and 96.8% as that
# incidence. Those two values are real but they are the LEGACY BEST LINEUP's
# split_haircut_pct = 100 * (1 - ev / ev_notie) -- the share of its untied
# expected payout that tie-splitting removes. A payout haircut is not an
# incidence, and the substitution was not harmless: it was the whole argument
# for "the field already ties, so the lattice was cheap."
#
# The money evidence runs the other way. Between the two modes the best lineup's
# tie-aware expected payout moved -7.4% and -14.0%, against -0.03% for reseeding
# the same board. The tie correction landed in the payout column, not in the
# candidate shared-first one, so NO claim that the lattice was economically
# negligible survives -- under this field model it looks expensive. What does
# survive is the strategy result (top-20 overlap 17 and 19 of 20), which is why
# the promotion was argued on correctness and never on money.
#
# This link closing does NOT open the gate. Both of the remaining open links
# outrank it: tie-splitting removing 84-97% of the best lineup's untied payout
# is itself an output of the uncalibrated field model, so that model drives
# payout economics here more than the scoring grid ever did, and a legal
# football support says nothing about whether the public is modelled correctly.
SD_MONEY_LATTICE_OK = True
# And the link that was missing from this gate entirely, which closing the
# lattice one exposed. A legal support is a statement about the SCORING rules,
# not about the football. Showdown serves legacy-latent, whose joint structure
# has known, measured limitations -- teammate covariance and opposing-side /
# game covariance are exactly what Stage 2B-2F found it getting wrong, and a
# showdown lineup is MORE exposed to them than a classic one because all six
# roster spots come out of a single game's covariance.
#
# Without this link, calibrating public ownership alone would flip the gate to
# authoritative and the app would announce authoritative EV while the
# game-outcome joint distribution remained a known research limitation. That
# would be too strong a claim, so the gate requires this too. Nothing in this
# pass validated the legacy correlation model, and promoting the discrete
# scorer explicitly did not: it is a more correct IMPLEMENTATION of that model,
# not evidence for it.
# WHEN THIS EVENTUALLY FLIPS, it must not flip as a timeless boolean. A
# validation is always OF something: a simulator name and version, a data split,
# a date. Validate model-v2, later serve model-v3, and a bare True silently
# inherits the old evidence -- which is the same class of mistake as a board that
# could not be told its engine had moved. The same applies to
# SD_MONEY_FIELD_CALIBRATED: "calibrated" is only meaningful against the
# ownership data and season it was fitted on. Both belong in the S7/S9
# provenance work as (model, version, split) records that the gate compares
# against nfl_dfs_sim.sim_stamp(), not as flags. Recorded here so the next pass
# cannot miss it; deliberately NOT built now, because guessing at that shape
# before S7 has any calibration data would be inventing a contract.
SD_MONEY_JOINT_MODEL_OK = False



def sd_money_gate(n_legal, contest_C, field_calibrated=None, joint_validated=None, model="legacy"):
    """Whether a showdown board's money columns may be published as
    authoritative. Same shape as `money_gate` so the tab can read either.

    The links differ from classic on purpose. Showdown enumerates the whole
    lineup universe, so nothing is lost to sampling and expected copies are
    exact GIVEN the weights -- which is precisely the problem, because the
    weights are a placeholder. Duplication and first place are therefore only
    as good as an uncalibrated field model, and that link is the one that
    keeps the gate shut."""
    cal = SD_MONEY_FIELD_CALIBRATED if field_calibrated is None else bool(field_calibrated)
    joint = SD_MONEY_JOINT_MODEL_OK if joint_validated is None else bool(joint_validated)
    exhaustive = int(n_legal) > 0
    ok = bool(cal and exhaustive and SD_MONEY_TIES_PAID and SD_MONEY_LATTICE_OK and joint)
    why = ("the whole lineup universe is enumerated -- "
           f"{int(n_legal):,} legal lineups against {int(contest_C):,} entries -- so unlike the "
           "classic board nothing here is lost to sampling, and expected copies are exact given "
           "the field's weights. The weights are the larger of the two open problems: "
           "the public is modelled as softmax(beta x projected points) with beta solved so the "
           f"most popular build holds {100 * FIELD_TOP_SHARE:.1f}% of the field, a figure taken "
           "from ONE published contest and never fitted to real showdown ownership -- not captain "
           "rates, not flex rates, not team structures, not the duplication distribution. First "
           "place, payout and ROI inherit that uncertainty whole, and this board shows how much "
           "that matters: under that model tie-splitting removes 84-97% of the BEST LINEUP's "
           "untied expected payout on a live primetime slate, so the field model drives the "
           "payout economics here more than anything else does. That 84-97% is a payout haircut, "
           "NOT the chance first place is shared -- contest-wide shared-first incidence is not "
           "measured anywhere in this tree. The lattice link, which used to be open beside it, "
           "is closed: every score in a showdown pool now recomputes from an integer stat line "
           "through DraftKings' own scorer, kickers and defenses included (research/sd_support). "
           "That was fixed because it was WRONG; whether it was also costly is unresolved. "
           "Across each build's top-200 candidate lineups the mean shared-first mass moved "
           "x1.07 and x0.94, in opposite directions, inside the noise of reseeding -- while the "
           "best lineup's expected payout moved -7.4% and -14.0% against -0.03% for a reseed. "
           "And fixing the SCORING rules is not validating the FOOTBALL: "
           + ("showdown serves legacy-latent, whose teammate and opposing-side covariance are the "
              "known limitations Stage 2B-2F measured, and a six-man single-game roster is more "
              "exposed to them than a classic lineup is. "
              if model == "legacy" else
              f"this board's worlds are the {model} model's, whose joint structure was measured on "
              "one held-out season (research/reports/nfl_dfs_engine.md) -- a single season is a "
              "measurement, not a validation of the money columns. ")
           + "That is a separate link and it is also "
           "open, so calibrating ownership alone could never make these columns authoritative. "
           "Rank on top 1% and top 0.1%.")
    return {"columns": ["win_pct", "win_any_pct", "ev", "ev_notie", "roi_pct", "expected_copies"],
            "authoritative": ok,
            "links": {"lineup_universe_exhaustive": bool(exhaustive),
                      "showdown_joint_model_validated": bool(joint),
                      "ties_paid_as_the_house_pays_them": bool(SD_MONEY_TIES_PAID),
                      "scores_on_the_dk_lattice": bool(SD_MONEY_LATTICE_OK),
                      "field_model_calibrated": bool(cal)},
            "field_model": {"kind": "softmax over projected points", "calibrated": bool(cal),
                            "top_share_pct": round(100.0 * FIELD_TOP_SHARE, 3),
                            "source": "one published contest (2021-09-20 GB-DET Millionaire)"},
            "legal_lineups": int(n_legal),
            "why": why}


_GRID_COLS = ("first", "top1", "top01", "cash", "ev", "money")
_TIE_COLS = ("win_sole", "ev2")


def _grid_table(grids):
    """Every contest's above-only curves side by side, (n_grid, 6 x contests),
    so a world costs one gather however many contests share the slate."""
    return np.concatenate([np.stack([g[c] for c in _GRID_COLS], axis=1) for g in grids], axis=1)


def _tie_table(grids):
    """The tie-aware curves flattened to one row per (above, level) pair:
    (n_grid x n_tie, 2 x contests), float32 to keep a six-contest slate near
    30 MB. A world gathers this by the same trick, one index per bucket."""
    n, nE = grids[0]["ev2"].shape
    cols = []
    for g in grids:
        cols.append(np.stack([g["win_sole"].reshape(-1), g["ev2"].reshape(-1)], axis=1))
    return np.concatenate(cols, axis=1).astype(np.float32), nE


# ---- the tournament ---------------------------------------------------------
# Score buckets of 0.01 DK points. They were 0.1 while the only question was
# how much field finished ABOVE a lineup; once ties are paid by splitting
# (Stage 3B) a bucket has to mean "the same score", and DraftKings scores
# land on a fine lattice (0.04 a passing yard, 0.1 a receiving yard), so a
# tenth of a point fused genuinely different scores into a tie. Measured
# cost of the finer bucket: 1.1 ms a world on a 300,000 field, about 45
# seconds of a 45-minute build.
_RES = 100.0
_MAXPTS = 400.0
_NB = int(_MAXPTS * _RES) + 1
_CHUNK_ELEMS = 1.5e8  # scores per chunk: (c x L) float32 + int32 ~ 1.2 GB


def chunk_for(L, chunk):
    """Worlds per chunk that keep the (c x L) score and bucket matrices
    inside _CHUNK_ELEMS -- a 225,000-lineup pool takes 666 worlds a chunk,
    a 1.2-million one 125."""
    return max(16, min(int(chunk), int(_CHUNK_ELEMS // max(1, L))))


def _buckets(St):
    """Scores (c, L) float32 -> 0.01-point buckets, in place (St is spent)."""
    np.multiply(St, _RES, out=St)
    St += 0.5
    np.clip(St, 0, _NB - 1, out=St)
    return St.astype(np.int32)


def _log_index(grid_log, v):
    """Nearest grid point in LOG space (the tie grid is geometric, so the
    upper neighbour alone would read a mass up to 10% high)."""
    lv = np.log(np.maximum(v, 1e-300))
    i = np.searchsorted(grid_log, lv)
    i = np.minimum(i, len(grid_log) - 1)
    lo = np.maximum(i - 1, 0)
    take_lo = np.abs(grid_log[lo] - lv) < np.abs(grid_log[i] - lv)
    return np.where(take_lo, lo, i)


def _world_tables(b, f, F_grid, E_log=None, nE=0):
    """One world: the field mass strictly above each score bucket as an index
    into the payout grid, and (when a tie grid is given) the combined index
    into the tie-aware table, the mass LEVEL with the bucket being the
    bucket's own mass. Everything per-lineup in a world is then a gather by
    bucket -- the old per-(lineup, world) binary search was 90% of the run
    (measured: 20s of a 33s chunk on 225,000 lineups)."""
    return _tables_from_hist(np.bincount(b, weights=f, minlength=_NB), F_grid, E_log, nE)


def _tables_from_hist(hist, F_grid, E_log=None, nE=0):
    """_world_tables' second half: the tables read off one world's field histogram (the GPU scoring path
    builds the histogram another way, to the same doubles, and reads it here)."""
    strictly = np.cumsum(hist[::-1])[::-1] - hist
    pos = np.searchsorted(F_grid, np.clip(strictly, 0.0, 1.0))
    iF = np.minimum(pos, len(F_grid) - 1)
    if E_log is None:
        return iF
    iE = _log_index(E_log, np.clip(hist, 0.0, TIE_E_MAX))
    return iF, iF * nE + iE


# ---- the scoring passes on every core ------------------------------------------
# A scoring pass is a loop over worlds, and every world is independent, so a
# pass splits into world ranges that sum. The per-world work (score buckets,
# the field's tables, the payout gathers) holds numpy's lock often enough
# that threads bought only 1.5x on 4 cores (measured), so ranges go to
# processes. The matrices they read -- every candidate and field lineup as
# 0/1 weights, ~0.8 GB on a 300,000-lineup field -- are placed in shared
# memory ONCE and mapped by every process, never copied per worker. Serial
# and parallel run the same range function (_score_range), so they differ
# only in the order the per-range sums are added.
_PAR = {}
# The build being checkpointed (build_ckpt.Build), set by the entry points
# for the length of one build and read by the passes; None everywhere
# VIGIL_CKPT_DIR is not set -- the server, the guard suite, research.
_CKPT = [None]


class _SharedArrays:
    """numpy arrays copied once into shared memory; `spec` is what a worker
    needs to map them. close() releases and unlinks."""

    def __init__(self, arrays):
        from multiprocessing import shared_memory
        self.blocks, self.spec = [], {}
        for k, a in arrays.items():
            a = np.ascontiguousarray(a)
            shm = shared_memory.SharedMemory(create=True, size=max(1, a.nbytes))
            np.ndarray(a.shape, a.dtype, buffer=shm.buf)[...] = a
            self.blocks.append(shm)
            self.spec[k] = (shm.name, a.shape, a.dtype.str)

    def close(self):
        for shm in self.blocks:
            try:
                shm.close()
                shm.unlink()
            except Exception as e:
                errlog.note("TOURN-shm", e)
        self.blocks = []


def _par_init(spec, extra):
    """Process-pool initializer: map the shared arrays, keep the small ones.
    The parent created the blocks and unlinks them; a child shares the
    parent's resource tracker (spawn and fork alike), so it neither tracks
    nor unregisters them -- unregistering from a child removed the parent's
    entry and the parent's unlink then tripped the tracker (seen in test)."""
    from multiprocessing import shared_memory
    _PAR.clear()
    for k, (name, shape, dt) in spec.items():
        shm = shared_memory.SharedMemory(name=name)
        _PAR["_shm_" + k] = shm
        _PAR[k] = np.ndarray(shape, np.dtype(dt), buffer=shm.buf)
    _PAR.update(extra)


def _pool_env_one_thread():
    """Each worker of a scoring pool does its own matrix products, so its
    BLAS gets one thread (fourteen processes each spawning fourteen threads
    would thrash). The variables are read when a child imports numpy; the
    parent's BLAS, already loaded, keeps its threads. Returns the previous
    values to restore."""
    import os
    keys = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")
    old = {k: os.environ.get(k) for k in keys}
    for k in keys:
        os.environ[k] = "1"
    return old


def _pool_env_restore(old):
    import os
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _par_map(fn, jobs, workers, arrays, extra, progress=None, sink=None):
    """fn over jobs with `arrays` in shared memory and `extra` beside them:
    serial in-process for one worker (the same function, the arrays as they
    are), else a process pool. A pool that will not start is ledgered and the
    whole map reruns serially. `sink(i, result)`, when given, takes each
    job's result as it arrives instead of a list of them all (the make-it
    pass places its ranges and lets them go); the map then returns []."""
    if workers and workers > 1 and len(jobs) > 1:
        sh = None
        old = _pool_env_one_thread()
        try:
            import concurrent.futures as cf
            sh = _SharedArrays(arrays)
            out = []
            with cf.ProcessPoolExecutor(max_workers=min(int(workers), len(jobs)),
                                        initializer=_par_init, initargs=(sh.spec, extra)) as ex:
                for i, r in enumerate(ex.map(fn, jobs)):
                    if sink is None:
                        out.append(r)
                    else:
                        sink(i, r)
                    if progress:
                        progress(i + 1)
            return out
        except Exception as e:
            errlog.note("TOURN-pool", e)
        finally:
            _pool_env_restore(old)
            if sh is not None:
                sh.close()
    _PAR.clear()
    _PAR.update(arrays)
    _PAR.update(extra)
    try:
        out = []
        for i, j in enumerate(jobs):
            r = fn(j)
            if sink is None:
                out.append(r)
            else:
                sink(i, r)
            if progress:
                progress(i + 1)
        return out
    finally:
        _PAR.clear()


def _range_jobs(N, workers, chunk, per=3):
    """World ranges for a pass: a few per worker so a slow core (the PC's
    efficiency cores) does not hold the pass up; each range walks its worlds
    `chunk` at a time."""
    n_jobs = max(1, min(N, int(workers or 1) * per)) if (workers or 1) > 1 else 1
    size = -(-N // n_jobs)
    return [(a, min(N, a + size), chunk) for a in range(0, N, size)]


def _score_range(job):
    """One world range of run_vs_field: (acc, acc2, opt) summed over it.

    With "cand_idx" (run_subset) the candidates are those ROWS of the field
    and their buckets are read out of the field's own score matrix -- never a
    second, narrower matmul, whose blocking could move a score across a 0.01
    bucket and part a lineup from its own copies in the field (its ties are
    its EV). opt then still counts the best of the WHOLE field, as run()'s
    does."""
    a, b, chunk = job
    WcT, X, wf = _PAR["WcT"], _PAR["X"], _PAR["wf"]
    same = "WfT" not in _PAR
    WfT = WcT if same else _PAR["WfT"]
    ci = _PAR.get("cand_idx")
    G, G2, F_grid, E_log, nE = _PAR["G"], _PAR["G2"], _PAR["F_grid"], _PAR["E_log"], _PAR["nE"]
    K = WcT.shape[1] if ci is None else len(ci)
    acc = np.zeros((K, G.shape[1]), dtype=np.float64)
    acc2 = np.zeros((K, G2.shape[1]), dtype=np.float64)
    opt = np.zeros(WcT.shape[1], dtype=np.int64)
    # Resumable (build_ckpt): the range's running sums and the next world are
    # written every ck["every"] seconds and at its end, and a restarted range
    # carries on from them on the SAME chunk boundaries -- the additions happen
    # in the order they always did, so the sums are the uninterrupted run's
    # bit for bit. No checkpoint (the server, the suite): the old loop exactly.
    ck, first = _PAR.get("ckpt"), a
    if ck:
        got = build_ckpt.range_load(ck, a, b, chunk)
        if got is not None and all(k in got for k in ("acc", "acc2", "opt")) and got["acc"].shape == acc.shape \
                and got["acc2"].shape == acc2.shape and got["opt"].shape == opt.shape:
            acc, acc2, opt, first = got["acc"], got["acc2"], got["opt"], got["next"]
    t_save = time.time()
    for start in range(first, b, chunk):
        Xc = np.ascontiguousarray(X[:, start:min(b, start + chunk)].T)   # (c, P)
        Sc = Xc @ WcT                                                    # (c, K)
        opt += np.bincount(np.argmax(Sc, axis=1), minlength=WcT.shape[1])
        Bc = _buckets(Sc)
        Bf = Bc if same else _buckets(Xc @ WfT)
        if ci is not None:
            Bc = Bc[:, ci]                       # the field is every row; the candidates, these
        for j in range(Bc.shape[0]):
            iF, iFE = _world_tables(Bf[j], wf, F_grid, E_log, nE)
            bj = Bc[j]
            acc += G[iF][bj]
            acc2 += G2[iFE][bj]
        if ck and (start + chunk >= b or time.time() - t_save >= ck["every"]):
            build_ckpt.range_save(ck, a, b, chunk, min(b, start + chunk), acc=acc, acc2=acc2, opt=opt)
            t_save = time.time()
    return acc, acc2, opt


# ---- the scoring pass on the PC's GPU (2026-11-27) ----------------------------------------------------
# The owner's RTX 4070 SUPER ran the field-threshold kernel on a real cached slate 41x the CPU with every
# bucket and threshold equal (pc-bench, 2026-11-27: 211.5 s against 5.1 s at 250 worlds a histogram). The
# scoring pass does the same three heavy things per world -- the score products, the 0.01-point buckets, the
# field's histogram over its 300,000 lineups -- and then a few small ones (the field mass above each bucket,
# the payout grid's index, the candidates' gathers). The heavy three go to the GPU; the small ones stay on
# the CPU, in the CPU's own arithmetic, so the sums are the CPU pass's bit for bit:
#   * the histogram leaves the GPU as integer COUNTS (exact in any order), and the double the CPU's
#     np.bincount(weights=1/M) puts in a bin holding n lineups is n copies of 1/M added one at a time,
#     which is _S_TAB[n] (np.cumsum adds in order) -- so only a uniform-weight field (the classic board's)
#     takes this path, the showdown's weighted universe stays on the CPU;
#   * the buckets equal the CPU's wherever a score sits off a bucket's edge -- always on DraftKings'
#     0.02-point lattice (a 9-player sum of float32 lattice values is within 1e-4 of its lattice point,
#     the edge is half a hundredth away);
#   * the first chunk of every range is ALSO computed the CPU's way and compared cell by cell (buckets,
#     counts, the range's sums); any difference or error sends the whole pass back to the CPU, ledgered
#     TOURN-gpu-mismatch / TOURN-gpu.
# `opt` (how often each candidate is the best of the candidates) comes from the GPU's float32 products, so
# where two candidates TIE exactly for a world's best its tie-break can differ from the CPU's; the classic
# board never reads it (build_nfl_classic discards run_vs_field's opt), and the check above leaves it out.
# Off unless VIGIL_TOURNEY_GPU=1 (nothing sets it yet: the real-slate bench decides, research/gpu_bench.py
# --kernel score).
_S_TAB = {}


def _uniform_sums(M):
    """[the double np.bincount accumulates for a bin of n lineups weighted 1/M, n = 0..M]."""
    if M not in _S_TAB:
        _S_TAB.clear()
        _S_TAB[M] = np.concatenate([[0.0], np.cumsum(np.full(M, 1.0 / M))])
    return _S_TAB[M]


def _gpu_xp():
    """CuPy when this process may use the GPU for the scoring pass, else None."""
    import os
    if os.environ.get("VIGIL_TOURNEY_GPU") != "1":
        return None
    try:
        try:
            import cupy
        except ImportError:
            return None
        cupy.cuda.Device(0).use()
        return cupy
    except Exception as e:
        errlog.note("TOURN-gpu-init", e)
        return None


def _xp_buckets(xp, St):
    """_buckets on the device: the same multiply, add and clip, then the same truncation."""
    St = St * xp.float32(_RES)
    St += xp.float32(0.5)
    xp.clip(St, 0, _NB - 1, out=St)
    return St.astype(xp.int32)


def _score_range_dev(job, xp, verify=True):
    """_score_range with the products, buckets and field counts on `xp` (CuPy, or numpy in the guards).
    Returns (acc, acc2, opt), the CPU pass's sums exactly; raises _GpuMismatch when the first chunk's
    CPU check disagrees."""
    a, b, chunk = job
    WcT, X, wf = _PAR["WcT"], _PAR["X"], _PAR["wf"]
    same = "WfT" not in _PAR
    WfT = WcT if same else _PAR["WfT"]
    ci = _PAR.get("cand_idx")
    G, G2, F_grid, E_log, nE = _PAR["G"], _PAR["G2"], _PAR["F_grid"], _PAR["E_log"], _PAR["nE"]
    S = _uniform_sums(len(wf))
    K = WcT.shape[1] if ci is None else len(ci)
    acc = np.zeros((K, G.shape[1]), dtype=np.float64)
    acc2 = np.zeros((K, G2.shape[1]), dtype=np.float64)
    opt = np.zeros(WcT.shape[1], dtype=np.int64)
    ck, first = _PAR.get("ckpt"), a
    if ck:
        got = build_ckpt.range_load(ck, a, b, chunk)
        if got is not None and all(k in got for k in ("acc", "acc2", "opt")) and got["acc"].shape == acc.shape \
                and got["acc2"].shape == acc2.shape and got["opt"].shape == opt.shape:
            acc, acc2, opt, first = got["acc"], got["acc2"], got["opt"], got["next"]
    host = (lambda v: v.get()) if hasattr(xp, "asnumpy") else (lambda v: np.asarray(v))
    WcT_d = xp.asarray(WcT)
    WfT_d = WcT_d if same else xp.asarray(WfT)
    ci_d = xp.asarray(ci) if ci is not None else None
    t_save, checked = time.time(), not verify
    for start in range(first, b, chunk):
        stop = min(b, start + chunk)
        Xc = np.ascontiguousarray(X[:, start:stop].T)
        Xc_d = xp.asarray(Xc)
        Sc = Xc_d @ WcT_d
        opt += host(xp.bincount(xp.argmax(Sc, axis=1), minlength=WcT.shape[1])).astype(np.int64)
        Bc_d = _xp_buckets(xp, Sc)
        del Sc
        Bf_d = Bc_d if same else _xp_buckets(xp, Xc_d @ WfT_d)
        if ci_d is not None:
            Bc_d = Bc_d[:, ci_d]
        c = stop - start
        offs = (xp.arange(c, dtype=xp.int64) * _NB)[:, None]
        # int32 counts (a bin holds at most M lineups): half the bytes across the bus of int64
        cnt = host(xp.bincount((Bf_d.astype(xp.int64) + offs).ravel(), minlength=c * _NB)
                   .astype(xp.int32)).reshape(c, _NB)
        Bc = host(Bc_d)
        if not checked:
            # the CPU's own way on this chunk: every bucket and count, then the chunk's sums
            Sc_h = Xc @ WcT
            Bc_h = _buckets(Sc_h)
            Bf_h = Bc_h if same else _buckets(Xc @ WfT)
            if ci is not None:
                Bc_h = Bc_h[:, ci]
            cnt_h = np.stack([np.bincount(Bf_h[j], minlength=_NB) for j in range(c)])
            if not (np.array_equal(Bc, Bc_h) and np.array_equal(cnt, cnt_h)):
                raise _GpuMismatch(f"chunk at world {start}: buckets {int((Bc != Bc_h).sum())} differ, "
                                   f"counts {int((cnt != cnt_h).sum())}")
            ref, ref2 = acc.copy(), acc2.copy()
            for j in range(c):
                iF, iFE = _world_tables(Bf_h[j], wf, F_grid, E_log, nE)
                ref += G[iF][Bc_h[j]]
                ref2 += G2[iFE][Bc_h[j]]
        for j in range(c):
            iF, iFE = _tables_from_hist(S[cnt[j]], F_grid, E_log, nE)
            bj = Bc[j]
            acc += G[iF][bj]
            acc2 += G2[iFE][bj]
        if not checked:
            if not (np.array_equal(acc, ref) and np.array_equal(acc2, ref2)):
                raise _GpuMismatch(f"chunk at world {start}: the sums differ")
            checked = True
        if ck and (stop >= b or time.time() - t_save >= ck["every"]):
            build_ckpt.range_save(ck, a, b, chunk, stop, acc=acc, acc2=acc2, opt=opt)
            t_save = time.time()
    return acc, acc2, opt


class _GpuMismatch(Exception):
    pass


# What computed the latest scoring pass, for the board's timings (the GPU, or the CPU and why).
LAST_SCORE_DEVICE = {}


def score_path_sig():
    """A hash of every function the device scoring path and its CPU reference run: the PC's bench validates
    the GPU against THIS code, and the worker turns the GPU on only while the code is the code validated
    (pc_worker._apply_limits) -- an edit to any of them waits for the next real-slate comparison."""
    import hashlib
    import inspect
    h = hashlib.sha256()
    for fn in (run_vs_field, _score_range, _score_range_dev, _world_tables, _tables_from_hist, _buckets,
               _xp_buckets, _uniform_sums, _grid_table, _tie_table, _log_index, chunk_for, _range_jobs):
        h.update(inspect.getsource(fn).encode())
    return h.hexdigest()[:16]


def _pass_checkpoint(name, checkpoint, jobs, N, save_bytes, *parts):
    """The range functions' checkpoint spec for one pass of the build being
    checkpointed (`checkpoint`, else the entry point's _CKPT), or None. The
    signature hashes every input the pass reads (`parts`) and its world
    ranges, so a changed candidate, field lineup, world, weight, grid or
    chunk is a different set of files. Never raises: a pass that cannot be
    checkpointed is the old pass."""
    b = checkpoint if checkpoint is not None else _CKPT[0]
    if b is None:
        return None
    try:
        spec = build_ckpt.pass_spec(b, name, build_ckpt.sig(name, [list(j) for j in jobs], *parts), save_bytes)
        if spec and name == "score":
            done, full, of = build_ckpt.pass_progress(spec, jobs)
            if done:
                b.note(name, f"{done:,} of {N:,} worlds ({full} of {of} ranges finished) from the checkpoint")
        return spec
    except Exception as e:
        errlog.note("CKPT-sig", e)
        return None


def run_vs_field(Wc, Wf, wf, X, grids, chunk=500, progress=None, workers=1, cand_idx=None, checkpoint=None,
                 gpu=None):
    """Score candidates against a field in every world. Wc (K, P) candidate
    lineup weights, Wf (M, P) the field's lineups with probability wf (M,)
    summing to one (showdown: every legal lineup and the field model;
    classic: a sample from the field generator, 1/M each), X (P, N) player
    points per world, grids one payout_grid per contest. Returns
    ([{win, win_sole, top1, top01, cash, money, ev, ev_notie} per contest], opt (K,), N):
    means over worlds, and how often each candidate scored highest of the
    candidates. `win` is a share of first or better; `win_sole` is first
    outright; `ev` splits every tied position the way DraftKings does.

    World-major: each chunk's scores come out as (worlds, lineups) so a
    world is a contiguous row -- the (lineups, worlds) layout paid 25x on
    the per-world pass (9.9s vs 0.4s a chunk, measured). `workers` > 1
    splits the worlds over processes (see _par_map); each process holds
    1/workers of the chunk memory budget."""
    K, M, N = Wc.shape[0], Wf.shape[0], X.shape[1]
    G = _grid_table(grids)
    G2, nE = _tie_table(grids)
    same = Wc is Wf
    w = max(1, int(workers or 1))
    ch = chunk_for(max(K, M) * w, chunk)
    arrays = {"WcT": np.ascontiguousarray(Wc.T, dtype=np.float32),
              "X": np.ascontiguousarray(X, dtype=np.float32), "wf": np.asarray(wf, dtype=np.float64)}
    if not same:
        arrays["WfT"] = np.ascontiguousarray(Wf.T, dtype=np.float32)
    extra = {"G": G, "G2": G2, "F_grid": grids[0]["F"],
             "E_log": np.log(np.maximum(grids[0]["E"], 1e-300)), "nE": nE}
    if cand_idx is not None:
        if not same:
            raise ValueError("cand_idx reads candidates out of the field: pass the field as Wc too")
        extra["cand_idx"] = np.asarray(cand_idx, dtype=np.int64)
    jobs = _range_jobs(N, w, ch)
    # (a range's file is its sums: candidates x columns, and the best-lineup tally)
    spec = _pass_checkpoint("score", checkpoint, jobs, N,
                            8 * len(jobs) * ((K if cand_idx is None else len(cand_idx)) * (G.shape[1] + G2.shape[1]) + K),
                            arrays, extra)
    if spec:
        extra["ckpt"] = spec
    t0 = time.time()
    parts = None
    LAST_SCORE_DEVICE.clear()
    # gpu: None = the environment decides (_gpu_xp), False = the CPU, else the device module itself (the
    # guards hand in numpy, which must give the CPU pass's sums exactly)
    xp = _gpu_xp() if gpu is None else (None if gpu is False else gpu)
    if xp is not None and bool(np.all(np.asarray(wf) == np.asarray(wf)[0])):
        try:
            _PAR.clear()
            _PAR.update(arrays)
            _PAR.update(extra)
            parts = []
            for k, jb in enumerate(jobs):
                # the first range's first chunk is checked against the CPU's own arithmetic
                parts.append(_score_range_dev(jb, xp, verify=(k == 0)))
                if progress:
                    progress(jb[1], N, time.time() - t0)
            LAST_SCORE_DEVICE.update(device="gpu" if hasattr(xp, "asnumpy") else "device stand-in",
                                     seconds=round(time.time() - t0, 1))
        except _GpuMismatch as e:
            errlog.note("TOURN-gpu-mismatch", msg=str(e))
            parts = None
            LAST_SCORE_DEVICE.update(device="cpu", why=f"GPU check failed: {e}")
        except Exception as e:
            errlog.note("TOURN-gpu", e)
            parts = None
            LAST_SCORE_DEVICE.update(device="cpu", why=f"GPU error: {type(e).__name__}: {e}"[:200])
        finally:
            _PAR.clear()
    elif xp is not None:
        LAST_SCORE_DEVICE.update(device="cpu", why="a weighted field (the showdown universe) stays on the CPU")
    if parts is None:
        t0 = time.time()
        parts = _par_map(_score_range, jobs, w, arrays, extra,
                         progress=(lambda k: progress(jobs[k - 1][1], N, time.time() - t0)) if progress else None)
        LAST_SCORE_DEVICE.setdefault("device", "cpu")
        LAST_SCORE_DEVICE["seconds"] = round(time.time() - t0, 1)
    acc = sum(p[0] for p in parts)
    acc2 = sum(p[1] for p in parts)
    opt = sum(p[2] for p in parts)
    out = []
    nc = len(_GRID_COLS)
    for gi in range(len(grids)):
        cols = acc[:, gi * nc:(gi + 1) * nc] / N
        tie = acc2[:, gi * 2:(gi + 1) * 2] / N
        out.append({"win": cols[:, 0], "top1": cols[:, 1], "top01": cols[:, 2],
                    "cash": cols[:, 3], "ev_notie": cols[:, 4], "money": cols[:, 5],
                    "win_sole": tie[:, 0], "ev": tie[:, 1]})
    return out, opt, N


def run(W, X, f, grid, chunk=500, progress=None, workers=1):
    """Showdown form: every legal lineup is both the candidate set and the
    field. Returns per-lineup means over worlds: win, top1, top01, cash, ev
    (fees not yet netted), plus the hindsight-optimal tallies."""
    res, opt, N = run_vs_field(W, W, f, X, [grid], chunk=chunk, progress=progress, workers=workers)
    r = res[0]
    return {"win": r["win"], "win_sole": r["win_sole"], "top1": r["top1"], "top01": r["top01"],
            "cash": r["cash"], "money": r["money"], "ev": r["ev"], "ev_notie": r["ev_notie"],
            "opt": opt, "n_worlds": N}


def run_subset(W, X, f, grid, rows, chunk=500, progress=None, workers=1):
    """run() for the rows the board reads -- the lineups we may enter and the
    chalk -- against the same field, every legal lineup: the same figures as
    run() on those rows exactly (their buckets are the field's own, see
    _score_range), NaN on the rest; opt still counts the best of ALL lineups
    (the board's opt shares). run() looked every legal lineup up in every
    world: on Sunday night's 780k-lineup universe scoring only the ~26k we may
    enter was ~3.7x faster (research/sd_worlds.py, 2026-10-18), which is what
    lets the field hold the players the public plays (_field_extras)."""
    rows = np.asarray(rows, dtype=np.int64)
    res, opt, N = run_vs_field(W, W, f, X, [grid], chunk=chunk, progress=progress,
                               workers=workers, cand_idx=rows)
    r, M = res[0], W.shape[0]
    out = {"opt": opt, "n_worlds": N}
    for k in ("win", "win_sole", "top1", "top01", "cash", "money", "ev", "ev_notie"):
        full = np.full(M, np.nan)
        full[rows] = r[k]
        out[k] = full
    return out


def greedy_cover(P, k, limits=None):
    """Greedy shared-field cover over a (candidates, worlds) matrix of
    per-world make-it probabilities. Returns (chosen rows best first,
    P(at least one chosen makes it) after each pick).

    One contest, one realised set of opponents, so within a world our entries
    are NESTED, not independent: our best-scoring entry carries our best
    rank, and no other entry of ours can clear a cut that one missed.
    Per world the union is therefore the best entry's probability, which is
    the row-wise maximum (the grid's top1/top01/cash columns are monotone in
    the field mass above us, so the largest probability belongs to the
    highest score -- guarded). The gain from adding a candidate is what it
    lifts that maximum, summed over worlds:

        gain_c = sum_w max(0, P[c, w] - covered_w)

    Two identical entries therefore gain nothing from the second copy, which
    is the whole point: the old product-of-misses form paid 19% for a pair of
    10% twins, and paid most where the entries were most alike.

    `limits` (dfs_portfolio.Limits: the owner's exposure, team and overlap
    caps over these rows; None as before) is a CONSTRAINT inside the step,
    not a filter on the answer: a candidate that would break a cap as the
    next entry is skipped and the best of the rest (the same gain, the same
    lowest-index tie-break) is taken; with nothing feasible left the cover
    stops short of k and its report says which caps refused the rest
    (limits.reports, one per call). Filtering the uncapped cover afterwards
    would keep entries chosen for worlds a dropped entry was covering.

    How it is computed (2026-11-27; the owner: "portfolio acceleration", exact methods only): `P` may be the
    dense matrix or the pass's PackedRows. Every step's pick is the one the old loop took -- numpy's float64
    row sum of max(0, P - covered), its first maximum -- bit for bit (tests/guards_auto_portfolio_speed.py
    holds the old loop verbatim and compares). The old loop summed every candidate over every world at every
    step; this one (_CoverStep) screens each row's gain off its nonzero worlds alone (94% of a real make-it
    matrix is exactly 0 -- section O of the audit), proves which rows could still be the maximum with the
    float64 error bound any summation order of the same terms obeys, re-screens a row only when its bound
    from an earlier step still reaches the leader (the gains only fall as the cover grows: a lazy greedy), and
    sums the few rows left exactly as the old loop did to take the first maximum among them. A matrix holding
    a non-finite value goes through the old loop itself."""
    R = P if isinstance(P, PackedRows) else None
    if R is None:
        P = np.asarray(P)
        if P.size and not bool(np.isfinite(P).all()):
            return _greedy_cover_dense(P, k, limits)
        R = PackedRows.from_dense(P)
    elif not R.finite:
        return _greedy_cover_dense(R.dense(np.arange(R.shape[0])), k, limits)
    K, N = R.shape
    if limits is not None:
        limits.reset(k)
    if not K or not N:
        if limits is not None:
            limits.finish(k, [], 1 if k else None)
        return [], []
    chosen = []
    cov = np.zeros(N, dtype=np.float64)
    p_any = []
    stop = None
    live = np.ones(K, dtype=bool)
    bound = np.full(K, np.inf)                 # each row's latest screened gain: an upper bound from then on
    for _ in range(min(k, K)):
        step = _CoverStep(R, cov, bound)
        if limits is not None:
            free = step.best(live)
            j = step.best(live & ~np.asarray(limits.blocked(len(chosen) + 1), dtype=bool))
            if j is None:                      # every candidate left breaks a cap
                stop = len(chosen) + 1
                break
            limits.take(j, changed=j != free)
        else:
            j = step.best(live)
        chosen.append(j)
        live[j] = False
        cov = np.maximum(cov, R.dense([j])[0])
        p_any.append(float(cov.mean()))
    if limits is not None:
        limits.finish(k, chosen, stop)
    return chosen, p_any


def _greedy_cover_dense(P, k, limits=None):
    """greedy_cover's old loop, line for line: the path for a matrix holding a non-finite value (which no
    make-it matrix does -- they are probabilities), where the screening's error bound means nothing."""
    P = np.asarray(P)
    K, N = P.shape
    if limits is not None:
        limits.reset(k)
    if not K or not N:
        if limits is not None:
            limits.finish(k, [], 1 if k else None)
        return [], []
    # rows held at once in the gain pass: 4M floats keeps the temporary near
    # 30MB instead of the whole (candidates, worlds) block
    rows_at_once = max(1, int(4_000_000 // max(N, 1)))
    chosen = []
    cov = np.zeros(N, dtype=np.float64)
    p_any = []
    stop = None
    for _ in range(min(k, K)):
        gain = np.empty(K, dtype=np.float64)
        for a in range(0, K, rows_at_once):
            blk = P[a:a + rows_at_once].astype(np.float64, copy=False)
            gain[a:a + rows_at_once] = np.maximum(blk - cov[None, :], 0.0).sum(axis=1)
        if chosen:
            gain[chosen] = -1.0
        if limits is not None:
            free = int(np.argmax(gain))
            gain[limits.blocked(len(chosen) + 1)] = -2.0
            j = int(np.argmax(gain))
            if gain[j] < 0.0:                   # every candidate left breaks a cap
                stop = len(chosen) + 1
                break
            limits.take(j, changed=j != free)
        else:
            j = int(np.argmax(gain))
        chosen.append(j)
        cov = np.maximum(cov, P[j].astype(np.float64))
        p_any.append(float(cov.mean()))
    if limits is not None:
        limits.finish(k, chosen, stop)
    return chosen, p_any


class PackedRows:
    """A (candidates, worlds) make-it matrix held as packed rows: per world range ("part"), each candidate's
    nonzero worlds in order (int32 world numbers) and their values (the matrix's own dtype, float32 off the
    portfolio pass), CSR-style (`indptr`, K + 1). A world a row does not list is 0. On a real slate 94% of the
    matrix is exactly 0 (section O of the audit: the board's top-1% column), so the deep profile's 3 x 1,200 x
    500,000 float32 matrix (7.2 GB) is a few hundred MB here, and the cover reads only what is there."""

    def __init__(self, K, N, parts):
        self.shape = (int(K), int(N))
        self.parts = [(np.asarray(ip, dtype=np.int64), cols, vals) for ip, cols, vals in parts]
        self.finite = all(bool(np.isfinite(v).all()) for _ip, _c, v in self.parts)

    @classmethod
    def from_dense(cls, P):
        K, N = P.shape
        r, c = np.nonzero(P)
        return cls(K, N, [(_indptr(r, K), c.astype(np.int32), np.ascontiguousarray(P[r, c]))])

    @property
    def nbytes(self):
        return int(sum(ip.nbytes + c.nbytes + v.nbytes for ip, c, v in self.parts))

    def _entries(self, ip, rows):
        """(positions of `rows`' entries in a part's arrays, row by row; their counts)."""
        st = ip[rows]
        ln = ip[rows + 1] - st
        tot = int(ln.sum())
        return (np.repeat(st - (np.cumsum(ln) - ln), ln) + np.arange(tot, dtype=np.int64)), ln

    def screen(self, rows, cov):
        """sum_w max(0, P[r, w] - cov_w) over each row's listed worlds, for `rows` (ascending) -- the same float64
        terms as the dense sum (a world not listed adds an exact 0), added in another order."""
        rows = np.asarray(rows, dtype=np.int64)
        out = np.zeros(len(rows), dtype=np.float64)
        every = len(rows) == self.shape[0]
        for ip, cols, vals in self.parts:
            if every:
                cs, vs, ln = cols, vals, np.diff(ip)
            else:
                pos, ln = self._entries(ip, rows)
                cs, vs = cols[pos], vals[pos]
            if not len(cs):
                continue
            t = np.maximum(vs.astype(np.float64) - cov[cs], 0.0)
            has = ln > 0
            out[has] += np.add.reduceat(t, (np.cumsum(ln) - ln)[has])
        return out

    def dense(self, rows):
        """The float64 rows themselves, (len(rows), N): 0 wherever a row lists nothing."""
        rows = np.asarray(rows, dtype=np.int64)
        D = np.zeros((len(rows), self.shape[1]), dtype=np.float64)
        for ip, cols, vals in self.parts:
            pos, ln = self._entries(ip, rows)
            if len(pos):
                D[np.repeat(np.arange(len(rows)), ln), cols[pos]] = vals[pos]
        return D

    def exact(self, rows, cov):
        """The old loop's own gains for `rows`: numpy's float64 row sums of max(0, P - cov), in its row blocks."""
        rows = np.asarray(rows, dtype=np.int64)
        out = np.empty(len(rows), dtype=np.float64)
        at_once = max(1, int(4_000_000 // max(self.shape[1], 1)))
        for a in range(0, len(rows), at_once):
            blk = self.dense(rows[a:a + at_once])
            out[a:a + at_once] = np.maximum(blk - cov[None, :], 0.0).sum(axis=1)
        return out


def _indptr(r, K):
    return np.concatenate([[0], np.cumsum(np.bincount(r, minlength=K))]).astype(np.int64)


_COVER_BATCH = 64                    # rows re-screened at a time once the first step has screened them all


class _CoverStep:
    """One greedy step's argmax, the old loop's exactly, without summing every row.

    For a row, let G be the old loop's gain (numpy's float64 sum over all N worlds), S the screened sum (the same
    float64 terms, only the nonzero ones, in another order) and T the exact real sum of those terms. Any order of
    adding n nonnegative floats is within gamma_n = n u / (1 - n u) of T (u = 2^-53; Higham, Accuracy and
    Stability, 4.2), so |G - S| <= TOL x S with TOL = 4 (N + 8) u. The terms only fall as the cover grows
    (max(0, P - cov) with cov rising), so T does too, and a row screened at an earlier step is still bounded by
    S_then x (1 + TOL). best(mask) screens rows, strongest bound first, until the best proven floor
    L = max S (1 - TOL) beats every unscreened row's bound; the rows whose ceiling still reaches L are summed
    exactly as the old loop sums them and the first maximum among them is taken. Every row that could equal
    or beat the old loop's choice is in that window, so the choice is the old loop's, ties included."""

    def __init__(self, R, cov, bound):
        self.R, self.cov, self.bound = R, cov, bound
        self.fresh = np.zeros(R.shape[0], dtype=bool)
        self.tol = 4.0 * (R.shape[1] + 2 * len(R.parts) + 8) * 2.0 ** -53
        self.exact = {}

    def best(self, mask):
        rows = np.flatnonzero(mask)
        if not len(rows):
            return None
        S, fresh, tol = self.bound, self.fresh, self.tol
        while True:
            done = rows[fresh[rows]]
            floor = float((S[done] * (1.0 - tol)).max()) if len(done) else -np.inf
            left = rows[~fresh[rows]]
            need = left[S[left] * (1.0 + tol) >= floor]
            if not len(need):
                break
            unbounded = need[np.isinf(S[need])]
            if len(unbounded):
                need = unbounded                # never screened (the first step): all of them at once
            elif len(need) > _COVER_BATCH:
                need = np.sort(need[np.argsort(-S[need], kind="stable")[:_COVER_BATCH]])
            S[need] = self.R.screen(need, self.cov)
            fresh[need] = True
        win = done[S[done] * (1.0 + tol) >= floor]
        # a screened 0 is an exact 0 (no term is positive), so those rows need no dense sum
        todo = [int(r) for r in win if int(r) not in self.exact and S[r] > 0.0]
        if todo:
            self.exact.update(zip(todo, self.R.exact(todo, self.cov).tolist()))
        g = np.asarray([self.exact.get(int(r), 0.0) for r in win], dtype=np.float64)
        return int(win[int(np.argmax(g))])


# The exposure diagnostics' leave-out (handoff 8.2, 2026-12-16; display only): for each player in a portfolio, the
# top-1% coverage it keeps without EVERY entry holding him. Computed after the cover is final, from the same make-it
# rows the cover read, so it moves no pick and no figure. Cost is (players x entries x worlds): a 20-entry classic
# portfolio at 160,000 worlds is ~3e8 maxima, well under a second; past DIAG_MAX_ENTRIES entries it is skipped.
DIAG_MAX_ENTRIES = 40


def leave_out(R, chosen, groups):
    """(coverage, {player: coverage lost}) for the portfolio `chosen` (row positions of R, the cover's packed
    rows or a dense matrix), `groups` the player indices each chosen entry holds. Coverage is the cover's own
    figure -- the mean over worlds of the best entry's make-it probability -- so `coverage` equals the cover's
    last p_any exactly; a player's loss is that minus the same figure over the entries WITHOUT him (all of
    them gone: 0). In-sample: the cover chose these entries on these worlds."""
    chosen = [int(j) for j in chosen]
    if not chosen:
        return 0.0, {}
    D = R.dense(chosen) if isinstance(R, PackedRows) else np.asarray(R, dtype=np.float64)[chosen]
    cov = np.zeros(D.shape[1], dtype=np.float64)
    for r in D:                                     # the cover's own order and arithmetic (np.maximum, then mean)
        cov = np.maximum(cov, r)
    full = float(cov.mean())
    sets = [frozenset(int(x) for x in g) for g in groups]
    out = {}
    for pl in sorted(set().union(*sets)):
        keep = [i for i, g in enumerate(sets) if pl not in g]
        c = np.zeros(D.shape[1], dtype=np.float64)
        for i in keep:
            c = np.maximum(c, D[i])
        out[pl] = full - float(c.mean()) if keep else full
    return full, out


def _diag_fill(diag, P, covers):
    """portfolio_vs_field's display-only leave-out per contest and reported size into diag["out"]; a failure is
    ledgered and leaves None, never a failed build."""
    diag["out"] = []
    for gi, (ch_, _pa) in enumerate(covers):
        per = {}
        try:
            for kk in sorted({min(int(x), len(ch_)) for x in (diag.get("sizes") or (len(ch_),))}):
                if 0 < kk <= DIAG_MAX_ENTRIES:
                    per[kk] = leave_out(P[gi], ch_[:kk], [diag["groups"][j] for j in ch_[:kk]])
        except Exception as e:
            errlog.note("TOURN-diag", e)
            per = None
        diag["out"].append(per)


def portfolio_vs_field(Wc, Wf, wf, X, grids, cand_idx, k, chunk=500, rank="top1", workers=1, limits=None,
                       diag=None):
    """Greedy cover over candidate lineups, per contest: each pick adds the
    most `rank` probability (top1 or top01) in the worlds the picks so far
    leave uncovered. Returns, per contest, (chosen candidate positions best
    first, P(at least one entry makes it) for every prefix length).

    Our entries all sit in ONE contest against ONE realised set of opponents,
    so inside a single simulated world they are not independent draws. This
    used to multiply (1 - P_j) across the picks, which is the answer for a
    world where each entry meets its own fresh field; two identical lineups
    with a 10% chance each came back as 19% instead of 10%, and twenty
    correlated entries were overstated far worse. What is true is that the
    events are NESTED: our highest-scoring entry has our best rank, so if it
    misses the cut none of the others can make it, and

        P(any of ours makes it | world) = P(our best-scoring one makes it)

    which is max_j P_jw because the grid's top1/top01/cash columns are
    monotone in the field mass above us (guarded). Diversification then comes
    from which entry is our best in DIFFERENT worlds, which is what the
    greedy step now buys: sum_w max(0, P_cand,w - covered_w).

    The one approximation left is that each P_jw treats all C-1 opponents as
    public-field draws when a handful of them are our own, known, lower
    lineups; at twenty entries in an 832,342-entry contest that is 2.4e-5 of
    the field and below the grid's own resolution, but it is not nothing in a
    small contest, so `entries` is reported beside the numbers.

    Both formats come through here (the showdown's `portfolio` with its weighted universe as the field), and
    every change of 2026-11-27 holds for both: the per-world work reads the field only where a make-it value
    can differ from the contest's floor (_make_it_world), the matrix is packed rows, the cover is the exact
    lazy one -- the portfolio, its every figure and its order the old pass's bit for bit
    (tests/guards_auto_portfolio_speed.py)."""
    if not len(cand_idx):
        return [([], []) for _ in grids]
    K, M, N = Wc.shape[0], Wf.shape[0], X.shape[1]
    w = max(1, int(workers or 1))
    ch = chunk_for(max(K, M) * w, chunk)
    # per-world make-it probability for every candidate and contest, built
    # once as packed rows; the field pass is repeated (a second matmul) rather
    # than kept from the scoring pass: 60,000 worlds x 4,001 buckets would be
    # a gigabyte of tables. World ranges build their own rows (_make_it_rows),
    # on `workers` processes like run_vs_field.
    arrays = {"WfT": np.ascontiguousarray(Wf.T, dtype=np.float32),
              "WkT": np.ascontiguousarray(Wc[cand_idx].T, dtype=np.float32),
              "X": np.ascontiguousarray(X, dtype=np.float32), "wf": np.asarray(wf, dtype=np.float64)}
    tabs32 = np.stack([np.asarray(g[rank]).astype(np.float32) for g in grids])
    extra = {"F_grid": grids[0]["F"], "tabs32": tabs32, "region": _make_it_region(tabs32, grids[0]["F"], arrays["wf"]),
             "format": "packed-rows-v1"}
    jobs = _range_jobs(N, w, ch)
    # each finished range's rows are kept (build_ckpt) when the old dense matrix (contests x candidates x worlds
    # float32, the same test as before) fits the checkpoint budget -- the packed rows are far smaller. The
    # build's checkpoint comes from _CKPT, never an argument: the signature above is pinned by the S4 guard (the
    # rank default) and stays as it was. "format" in the signature: the files hold packed rows, never the old
    # matrix ranges.
    spec = _pass_checkpoint("makeit", None, jobs, N, 4 * len(grids) * len(cand_idx) * N, arrays, extra)
    if spec:
        extra["ckpt"] = spec
    # The rows arrive range by range and are kept as they come (no dense matrix is ever built). Past the memory
    # budget (makeit_file) a range's arrays go to files on the PC's disk and are mapped back read-only.
    parts, held, files = [None] * len(jobs), [0], []

    def sink(i, part):
        nb = sum(int(v.nbytes) for v in part.values())
        path = makeit_file(held[0] + nb)
        if path:
            part = _spill(part, path, i, files)
        else:
            held[0] += nb
        parts[i] = part
    try:
        _par_map(_make_it_rows, jobs, w, arrays, extra, sink=sink)
        P = [PackedRows(len(cand_idx), N, [(p[f"ip{gi}"], p[f"c{gi}"], p[f"v{gi}"]) for p in parts])
             for gi in range(len(grids))]
        del parts[:]
        # `limits` (the owner's portfolio caps, dfs_portfolio.Limits) binds every contest's cover; each
        # appends its own report, in contest order
        covers = [greedy_cover(P[gi], k, limits=limits) for gi in range(len(grids))]
        if diag is not None:                 # display only, after every pick is made (`leave_out`)
            _diag_fill(diag, P, covers)
        return covers
    finally:
        P = parts = None
        for fp in files:
            _drop_file(fp)


# Above this many bytes the portfolio pass's make-it rows go to files on disk, not memory (makeit_file).
# 4 GB held today's standard build's whole dense matrix in memory (3 contests x 1,200 candidates x 160,000
# worlds is 2.3 GB); the packed rows are a few percent of that, so on a real slate nothing reaches it.
# vigil-pc.cfg's "makeit_ram_gb" (VIGIL_MAKEIT_RAM_GB, set by pc_worker) moves it.
MAKEIT_RAM_BYTES = 4 * 1024 ** 3


def makeit_file(nbytes):
    """A fresh path for a make-it matrix of `nbytes` when it is past the memory budget, else None. The
    file goes in VIGIL_SCRATCH_DIR (the PC's pc-simcache/scratch) or the system's temp directory, and a
    matrix left there by a build that died is removed after a day."""
    import os
    import tempfile
    try:
        cap = float(os.environ.get("VIGIL_MAKEIT_RAM_GB") or 0) * 1024 ** 3 or MAKEIT_RAM_BYTES
    except ValueError:
        cap = MAKEIT_RAM_BYTES
    if nbytes <= cap:
        return None
    d = os.environ.get("VIGIL_SCRATCH_DIR") or tempfile.gettempdir()
    try:
        os.makedirs(d, exist_ok=True)
        now = time.time()
        for fn in os.listdir(d):
            fp = os.path.join(d, fn)
            if fn.startswith("makeit-") and fn.endswith(".npy") and now - os.path.getmtime(fp) > 86400:
                _drop_file(fp)
        return os.path.join(d, f"makeit-{os.getpid()}-{int(now * 1000)}.npy")
    except OSError as e:
        errlog.note("TOURN-makeit-file", e)
        return None


def _drop_file(path):
    import gc
    import os
    gc.collect()                                     # Windows will not remove a file a live map still holds
    try:
        os.remove(path)
    except OSError as e:
        errlog.note("TOURN-makeit-file", e, path=path)


def _spill(part, path, i, files):
    """Range i's packed rows written to files beside `path` (one .npy an array) and mapped back read-only."""
    out = {}
    for name, a in part.items():
        if not a.size:
            out[name] = a                            # nothing to map (a zero-length map is refused on some systems)
            continue
        fp = f"{path[:-4]}-r{i}-{name}.npy"
        m = np.lib.format.open_memmap(fp, mode="w+", dtype=a.dtype, shape=a.shape)
        m[...] = a
        m.flush()
        del m
        files.append(fp)
        out[name] = np.load(fp, mmap_mode="r")
    return out


# The share of the field the per-world shortcut reads: three times the contest floor's mass, located off a
# 1,024-lineup sample of the field, so the sample's noise almost never leaves the region short -- a short one is
# recounted over the whole field, never trusted. Measured on hp_memory's synthetic main slate (100,000-lineup
# field, top-1% floor 1.24%): a 4,096 sample cost 0.25 ms a world in its partition alone; at 1,024 and 3x the
# region holds 3.7% of the field and no world in 3,000 came up short (at 1,024 and 2x, 4 did).
_REGION_SAFETY = 3.0
_REGION_SAMPLE = 1024


def _make_it_region(tabs32, F_grid, wf):
    """What _make_it_world needs to read only the top of the field, or None when every contest's value is the
    same at every index (no field needed at all).

    Each contest's float32 value is constant from its grid index i_sat on (the top-1% chance of a lineup with
    1.3% of a 100,000-entry field above it is 0.0 in float32, and stays 0.0 for every larger mass), and a
    bucket's index is at least i_sat exactly when the field's mass strictly above it exceeds F_grid[i_sat - 1]
    (`F_cut`). So per world only the lineups whose mass can be under F_cut matter -- a few percent of the field
    for every top-1% column measured (F_cut 0.011-0.013 on 100,000-832,342-entry contests, 0.03 on 5,000)."""
    bits = tabs32.view(np.uint32)
    diff = bits != bits[:, -1:]
    i_sat = max((int(np.flatnonzero(d)[-1]) + 1 if d.any() else 0) for d in diff)
    if i_sat == 0:
        return None
    M = len(wf)
    wsum = float(wf.sum())
    F_cut = float(F_grid[i_sat - 1])
    frac = _REGION_SAFETY * F_cut / wsum if wsum > 0 else 1.0
    reg = {"F_cut": F_cut, "margin": 1e-9 * max(1.0, wsum), "target": None, "samp": None}
    if frac < 0.5 and M >= 256:
        ns = min(_REGION_SAMPLE, M)
        rng = np.random.default_rng(20261127)
        if bool(np.all(wf == wf[0])):
            samp = np.sort(rng.choice(M, ns, replace=False)) if ns < M else np.arange(M)
        else:
            # the showdown's weighted universe: lineups drawn in proportion to their weight, so the sample's
            # plain quantile is the weighted one (a weighted sort of the sample cost 0.4 ms a world)
            samp = np.sort(rng.choice(M, ns, replace=True, p=wf / wsum))
        reg.update(target=float(frac), samp=samp.astype(np.int64))
    return reg


def _region_thresholds(Sf, reg):
    """Per world of a chunk, a field score above which the sample puts about `target` of the field's weight: a
    score the field itself holds (a sampled lineup's), so the region is never empty."""
    Ss = Sf[:, reg["samp"]]
    ns = Ss.shape[1]
    kth = ns - max(1, min(ns, int(math.ceil(reg["target"] * ns))))
    return np.partition(Ss, kth, axis=1)[:, kth]


def _make_it_world(s, bc, wf, F_grid, thr, reg):
    """One world of the portfolio pass: each candidate's payout-grid index, given the field's float32 scores `s`
    (spent) and the candidates' buckets `bc`. Where the old pass's index is below i_sat this is that index
    exactly; elsewhere it is len(F_grid) - 1, whose value in every contest is the old one's bit for bit.

    The old pass bucketed the whole field, counted it into 40,001 buckets and read the mass above every bucket
    (_world_tables). The mass strictly above bucket b is the running sum, from the top bucket down, of each
    bucket's weight (each the sum of its lineups' weights in field order), less b's own. Only the lineups at
    or above `thr` are bucketed here; every lineup in a bucket above the lowest of theirs is among them (the
    bucket is monotone in the score), so the top buckets' weights, their running sum and every mass above
    them are the old pass's doubles exactly. Below those buckets the mass is at least the running sum at the
    lowest of them, and once that sum exceeds F_cut (plus a margin far above float64's rounding of it) every
    lower bucket's index is at least i_sat. When it does not (the sample put `thr` too high) or there is no
    `thr`, the whole field is counted, the old way."""
    nF = len(F_grid)
    hist = None
    if thr is not None:
        idx = np.flatnonzero(s >= thr)
        b = _buckets(s[idx])
        bmin = int(b.min())
        keep = b > bmin
        if keep.any():
            h = np.bincount(b[keep] - (bmin + 1), weights=wf[idx[keep]])
            C = np.cumsum(h[::-1])[::-1]
            if C[0] > reg["F_cut"] + reg["margin"]:
                base, hist = bmin + 1, h
    if hist is None:
        base, hist = 0, np.bincount(_buckets(s), weights=wf)
        C = np.cumsum(hist[::-1])[::-1]
    strictly = C - hist
    iF = np.full(len(bc), nF - 1, dtype=np.int64)
    on = bc >= base
    rel = bc[on] - base
    st = np.zeros(len(rel))
    inside = rel < len(hist)
    st[inside] = strictly[rel[inside]]
    iF[on] = np.minimum(np.searchsorted(F_grid, np.clip(st, 0.0, 1.0)), nF - 1)
    return iF


def _make_it_rows(job):
    """One world range of portfolio_vs_field: every contest's packed rows over the range's worlds,
    {"ip<g>": indptr (K + 1), "c<g>": world numbers (int32), "v<g>": float32 values}."""
    a, b, chunk = job
    WfT, WkT, X, wf, F_grid, tabs32, reg = (_PAR["WfT"], _PAR["WkT"], _PAR["X"], _PAR["wf"], _PAR["F_grid"],
                                            _PAR["tabs32"], _PAR["region"])
    G, nF = tabs32.shape
    K = WkT.shape[1]
    ck = _PAR.get("ckpt")
    if ck:
        got = build_ckpt.range_load(ck, a, b, chunk)
        if got is not None and got["next"] >= b and all(
                f"{p}{gi}" in got for gi in range(G) for p in ("ip", "c", "v")) \
                and all(got[f"ip{gi}"].shape == (K + 1,) for gi in range(G)):
            return {key: got[key] for gi in range(G) for key in (f"ip{gi}", f"c{gi}", f"v{gi}")}
    acc = [([], [], []) for _ in range(G)]
    for start in range(a, b, chunk):
        stop = min(b, start + chunk)
        iFc = np.full((stop - start, K), nF - 1, dtype=np.int64)
        if reg is not None:
            Xc = np.ascontiguousarray(X[:, start:stop].T)
            Sf = Xc @ WfT
            Bk = _buckets(Xc @ WkT)
            thr = _region_thresholds(Sf, reg) if reg["target"] is not None else None
            for j in range(stop - start):
                iFc[j] = _make_it_world(Sf[j], Bk[j], wf, F_grid, None if thr is None else thr[j], reg)
        V = tabs32[:, iFc.T]                                   # (contests, K, worlds of the chunk)
        for gi in range(G):
            r, c = np.nonzero(V[gi])
            acc[gi][0].append(r.astype(np.uint16 if K < 65536 else np.int64))
            acc[gi][1].append((c + start).astype(np.int32))
            acc[gi][2].append(V[gi][r, c])
    out = {}
    for gi in range(G):
        r = np.concatenate(acc[gi][0])
        # chunk by chunk each piece is in (candidate, world) order; a stable sort by candidate keeps the
        # worlds in order inside each candidate (a radix sort on 16-bit keys)
        o = np.argsort(r, kind="stable")
        out[f"ip{gi}"] = _indptr(r.astype(np.int64), K)
        out[f"c{gi}"] = np.concatenate(acc[gi][1])[o]
        out[f"v{gi}"] = np.concatenate(acc[gi][2])[o]
    if ck:
        build_ckpt.range_save(ck, a, b, chunk, b, **out)
    return out


def portfolio(W, X, f, grid, cand_idx, k, chunk=500, workers=1, limits=None, diag=None):
    """Showdown form of portfolio_vs_field: one contest, the field is every
    legal lineup. Returns (chosen, p_any per prefix)."""
    return portfolio_vs_field(W, W, f, X, [grid], cand_idx, k, chunk=chunk, workers=workers, limits=limits,
                              diag=diag)[0]


# ---- NFL showdown adapter ----------------------------------------------------
# Players OUR gates keep out that the FIELD still plays. Monday night
# (2026-10-19, research/reports/sd_mnf.md) the served universe held only
# 56.9% of the real field: Juszczyk ("not on any roster Sleeper knows",
# 10,119 entries), Burks (WR4, projected 1.47 -- under the old 2.0 floor --
# 8,507, and in the winning lineup), McNichols (Sleeper "roster status
# Inactive", 8,395), Watkins and Dyami Brown (WR4/WR5). The depth chart and
# the roster lookups are our rule for OUR entries; the field takes every such
# player projected for 1.0+ -- on Monday exactly those six, holding 96.0% of
# the real entries. An INJURY listing is not a field gate: a starter tagged
# Out would put real field mass on a man who is not playing. The universe is
# held to _FIELD_MAX_LINEUPS (the least-projected extras go first): the
# scoring pass is per-world work over every legal lineup, and 900k is about
# Sunday night's 780k, which the PC built inside the pre-lock windows.
_FIELD_EXTRA_MAX = 8
_FIELD_EXTRA_MIN_PROJ = 1.0
_FIELD_GATES = ("depth chart", "not on any roster Sleeper knows", "roster status")
_FIELD_MAX_LINEUPS = 900_000


def _field_extras(by_name, dx):
    """The players our gates left out (`dx`, nfl_dfs._apply_depth's excluded
    list) that the field still plays: gated by depth or a roster lookup, never
    by an injury listing, projected for _FIELD_EXTRA_MIN_PROJ+; the best
    projected _FIELD_EXTRA_MAX of them, each tagged _field_only (in no lineup
    we may enter) and labelled by his depth rank, or his position when a
    roster lookup gated him (the card adds "field only")."""
    extra = []
    for d in dx:
        e = by_name.get(d["name"])
        why = d.get("why") or ""
        if e is not None and any(g in why for g in _FIELD_GATES) \
                and (e.get("proj") or 0) >= _FIELD_EXTRA_MIN_PROJ:
            e["_field_only"] = True
            e["depth"] = why.split(" ")[0] if "by depth chart" in why else e.get("pos")
            extra.append(e)
    extra.sort(key=lambda e: -e["proj"])
    return extra[:_FIELD_EXTRA_MAX]


def _apply_eligibility(mode, kept, extra, dx, week, preseason):
    """The eligibility mode (dfs_eligibility; research/reports/dfs_eligibility.md) on a gated pool: None for
    "conservative" (the default: nothing is read or touched, the board is today's byte for byte). Otherwise the
    field extras the mode admits become ENTERABLE -- still field extras (`_elig_extra`), so the field, the lineup
    universe and every field figure stay the conservative board's -- and count as holding a punt role
    (`_elig_role`; unrestricted lifts the punt-role rule for everyone, since it is a depth rule too). A gated
    player the field does not play (projected under _FIELD_EXTRA_MIN_PROJ, or past the extras' cap) stays out:
    adding him would move the field. Every row gets its display flags; nothing changes a projection."""
    import dfs_eligibility
    mode = dfs_eligibility.mode_of(mode)
    if mode == "conservative":
        return None
    stamp = {"mode": mode, "experimental": True, "admitted": [], "outside_field": [], "flags": {}, "note": None,
             "rule": "research/dfs_eligibility_fit.py (model research/data/dfs_eligibility/model.json)",
             "field": "the conservative board's: only which of its lineups we may enter changes"}
    if preseason:
        stamp["note"] = "preseason: the depth gate is off, so there is nothing to widen"
        return stamp
    import nfl_dfs_sim
    ctx = dfs_eligibility.week_context(nfl_dfs_sim._season(), week)
    proj = {e["name"]: e.get("proj") for e in extra}
    verdict = dfs_eligibility.assess(kept, [dict(d, proj=proj.get(d["name"], d.get("proj"))) for d in dx],
                                     mode, ctx, dfs_eligibility.load_model())
    in_field = {e["name"] for e in extra}
    for e in extra:
        if e["name"] in verdict["admitted"]:
            e["_field_only"] = False
            e["_elig_extra"] = True
            e["_elig_role"] = True
            e["elig"] = "admitted"
    if mode == "unrestricted":
        for e in list(kept) + list(extra):
            e["_elig_role"] = True
    for e in list(kept) + list(extra):
        if verdict["flags"].get(e["name"]):
            e["elig_flags"] = list(verdict["flags"][e["name"]])
    stamp.update(admitted=sorted(n for n in verdict["admitted"] if n in in_field),
                 outside_field=sorted(n for n in verdict["admitted"] if n not in in_field),
                 flags=verdict["flags"], info=verdict["info"], note=verdict["note"])
    return stamp


def _cp95_zero(n):
    """The exact Clopper-Pearson 95% upper bound (two-sided) for 0 events in n trials, in percent."""
    return round(100.0 * (1.0 - 0.025 ** (1.0 / n)), 4) if n > 0 else None


def rare_counts(win_sole, win_any, top01, n_worlds, weighted, best_worlds=None, best_n=None, best_what=None):
    """How much simulation stands behind a lineup's rare figures (the owner, 2026-11-27: "add underlying
    simulated event counts or effective sample sizes to rare DFS outcome estimates, particularly first-place
    probabilities", and "distinguish between the number of simulated games where a lineup was best and its
    duplication-adjusted probability of winning outright"). Read from what the scoring pass already returns, so
    the pass is untouched (score_path_sig). Two different things, labelled apart:
      best  -- an integer COUNT: the worlds in which this lineup scored the most (`best_what` says against what:
               showdown, every legal lineup -- the field's whole support; classic, every possible lineup, on the
               generation worlds), of `best_n`, with the zero-count bound;
      win   -- the DUPLICATION-ADJUSTED outright first place: a mean of per-world probabilities after ties and the
               field's expected copies (the board's win_pct), so its worlds' worth (the probability summed over
               the worlds) is not a count; `with_ties` is first or better, and the gap is the duplication split.
    Where a count (or worlds' worth) rounds to 0 the exact Clopper-Pearson 95% upper bound for 0 in n,
    1 - 0.025^(1/n), says how large the chance could still be."""
    n = int(n_worlds or 0)
    out = {"win": {"of_worlds": n, "pct": round(100.0 * float(win_sole), 4),
                   "worlds_worth": round(float(win_sole) * n, 1),
                   "what": "duplication-adjusted outright first place: a mean of per-world probabilities after "
                           "ties and the field's expected copies" + (" against a weighted field" if weighted else
                                                                     " against the sampled field")}}
    if win_any is not None:
        out["win"]["with_ties_worlds_worth"] = round(float(win_any) * n, 1)
    if round(out["win"]["worlds_worth"]) == 0 and n:
        out["win"]["cp95_upper_pct"] = _cp95_zero(n)
    if top01 is not None:
        out["top01"] = {"of_worlds": n, "worlds_worth": round(float(top01) * n, 1)}
        if round(out["top01"]["worlds_worth"]) == 0 and n:
            out["top01"]["cp95_upper_pct"] = _cp95_zero(n)
    if best_worlds is not None and best_n:
        k, m = int(best_worlds), int(best_n)
        out["best"] = {"count": k, "of_worlds": m, "pct": round(100.0 * k / m, 4), "what": best_what or ""}
        if k == 0:
            out["best"]["cp95_upper_pct"] = _cp95_zero(m)
    return out


def _elig_row(e):
    """A board row's eligibility keys: only on an experimental-mode board (conservative rows carry none)."""
    return {k: e[k] for k in ("elig", "elig_flags") if e.get(k)}


# Why the last build returned None. The PC reports it beside a queued or
# scheduled build that did not land; its "nothing to build" named two of
# eleven causes (the Fable review of the Millionaire queue, 2026-10-28). One
# process builds one board at a time.
_REFUSAL = [""]


def _refuse(why):
    """None from a builder, remembering why (last_refusal)."""
    _REFUSAL[0] = str(why)
    return None


def last_refusal():
    """Why the latest build_nfl_classic / build_nfl_showdown returned None, or ''."""
    return _REFUSAL[0]


def _sd_free_captain_waivers(ents, idx, rows, forced):
    """The construction rules a FORCED FLEX breaks beside a free captain in the
    lineups listed (`rows` into `idx`), named once a forced man: a forced
    defense beside the other team's captain was listed without a word, where
    the sheet names it (nfl_dfs._sd_pick_waivers; round-2 review, m3). The free
    slots obey the rules (entry_ok); the forced set is waived, and said."""
    import nfl_dfs
    beside = {}
    for i in sorted(rows):
        cap, got = ents[idx[i, 0]], []
        for k in range(1, 6):
            q = ents[idx[i, k]]
            if q["name"] not in forced:
                continue
            if not nfl_dfs._sd_allowed(q, cap, got):
                beside.setdefault(q["name"], set()).add(cap["name"])
            got.append(q)
    return [nfl_dfs.sd_waiver_text(nm, caps) for nm, caps in sorted(beside.items())]


def build_nfl_showdown(dg, contest_id=None, n_sims=60000, n_worlds=None, chunk=500,
                       week=None, preseason=False, top=60, portfolio_sizes=(5, 10, 20),
                       candidates=1200, log=print, model=None, seed=None, workers=None, pick=None,
                       eligibility=None):
    """The tournament for one DraftKings NFL showdown draft group, against the
    biggest GPP on it (or `contest_id`). Returns the artifact the tab serves,
    or None when the pool or the contest cannot be read. `model` None is
    BOARD_MODEL (legacy in the preseason, which no other model can play).

    `pick` (nfl_dfs.pick_parse) narrows only what WE may enter (entry_ok,
    cpt_ok): the universe, the field's weights and the worlds are the unpicked
    board's by construction. The forced men's own breaches of the house rules
    are waived (the free slots still obey them; _sd_allowed is untouched)."""
    if np is None:
        raise RuntimeError("numpy is required for the tournament")
    import dfs_portfolio
    import dk
    import nfl_dfs
    import nfl_dfs_sim
    import simulate
    t0 = time.time()
    _REFUSAL[0] = ""
    _CKPT[0] = None
    slate = dk.slate_for("nfl", draft_group_id=int(dg))
    if not slate:
        return _refuse("DraftKings has no player pool posted for this slate")
    contests = slate.get("contests") or []
    contest = None
    if contest_id:
        contest = dk.contest_detail(int(contest_id))
    if not contest and contests:
        gpp = [c for c in contests if (c.get("entries") or 0) >= 100]
        big = max(gpp or contests, key=lambda c: (c.get("prize_pool") or 0))
        contest = dk.contest_detail(int(big["id"]))
    if not contest:
        return _refuse("no contest on this slate could be read from DraftKings")
    csv_players = simulate.parse_dk_csv(slate["csv"])
    pk = None
    if pick:
        pk, why = nfl_dfs.pick_resolve(pick, csv_players, "showdown", board=True)
        if why:
            return _refuse(f"player picker: {why}")
    ents = nfl_dfs.showdown_pool(csv_players)
    teams = {e.get("team") for e in ents if e.get("team")}
    if week is None:
        try:
            import nfl_game_sim
            import nfl_preseason
            preseason = nfl_preseason.is_preseason()
            week = nfl_game_sim.current_week(preseason, day=_slate_day(slate))
        except Exception as e:
            errlog.note("TOURN-week", e)
            week = 1
    model = board_model(model, preseason)
    sd_discrete = nfl_dfs_sim.SD_DISCRETE if model == "legacy" else False
    log(f"[tourney] {slate.get('n_players')} players, {contest['name']}, week {week}: "
        f"simulating {n_sims:,} games of {' vs '.join(sorted(teams))} ({model})...")
    # compact: each player's worlds as the float32 row X holds, never a list of floats (nfl_dfs_sim)
    pool = nfl_dfs_sim.player_pool(week, n=int(n_sims), preseason=preseason, teams=teams,
                                   discrete=sd_discrete, model=model, seed=seed,
                                   workers=_workers(workers), compact=True) or {}
    nidx, norm = nfl_dfs._norm_index(pool)
    excluded = []
    for e in ents:
        sim = nfl_dfs._pool_match(pool, e["name"], e["pos"], e.get("team"), nidx, norm)
        if sim and _has_arr(sim):
            e["proj"], e["ceiling"], e["floor"], e["arr"] = (
                round(sim["proj"], 1), sim["ceiling"], sim["floor"], sim["arr"])
        else:
            excluded.append({"name": e["name"], "pos": e["pos"], "team": e.get("team"),
                             "why": "no projection this week"})
            e["_drop"] = True
    ents = [e for e in ents if not e.get("_drop")]
    by_name = {e["name"]: e for e in ents}
    _starts_ts = _iso_ts(contest.get("starts") or (slate.get("starts") if isinstance(slate, dict) else None))
    try:
        # the roster allowance is lock-relative: inside a pre-lock window the
        # last-known-good copy must be younger than the window is long
        ents, dx = nfl_dfs._apply_depth(ents, preseason,
                                        None if not _starts_ts else float(_starts_ts) - time.time())
    except nfl_dfs.RosterUnavailable:
        # ledgered as NFLD-roster; no board with the gate off
        return _refuse("the depth-chart gate's roster lookup is unavailable (NFLD-roster)")
    # The depth gate is OUR rule, not the public's: a WR4 with a real
    # projection is in thousands of their lineups, so he stays in the field's
    # pool (never in ours) and his boom worlds count against us honestly.
    extra = _field_extras(by_name, dx)
    field_only = {e["name"] for e in extra}
    for d in dx:
        d["field"] = d["name"] in field_only
    excluded += dx
    elig_stamp = _apply_eligibility(eligibility, ents, extra, dx, week, preseason)
    if len(ents) < 6:
        return _refuse(f"only {len(ents)} players with a week-{week} projection (six needed)")
    ents = ents + extra
    forced = pk.force if pk else frozenset()
    pk_waived = []
    if pk:
        at = {e["name"]: e for e in ents}
        for nm in sorted(forced):
            e = at.get(nm)
            why = next((d.get("why") for d in excluded if d["name"] == nm), None) or "not in this slate's pool"
            if e is not None:
                if e.get("_field_only"):
                    if "by depth chart" not in why:
                        # the sheet's rule (nfl_dfs._pk_restore): only the depth chart's RANK is waived; the
                        # field's roster gates ("not on any roster Sleeper knows", a roster status) are not
                        return _refuse(f"player picker: {nm} cannot be forced: {why}")
                    pk_waived.append(f"the depth chart for {nm} ({e.get('depth')}): in your lineups; the field "
                                     f"plays him too")
                continue
            if why == "no projection this week":
                return _refuse(f"player picker: no projection this week for {nm}, so he cannot be forced")
            if "by depth chart" in why and nm in by_name:
                # D3: adding a man to `ents` would change the universe the field is weighted over
                return _refuse(f"player picker: {nm} is outside the pool this board simulates ({why}): the field "
                               f"keeps the {_FIELD_EXTRA_MAX} best gated players projected "
                               f"{_FIELD_EXTRA_MIN_PROJ:g}+, and he is projected {by_name[nm]['proj']}")
            return _refuse(f"player picker: {nm} cannot be forced: {why}")
    t1 = time.time()
    N = min(len(e["arr"]) for e in ents)
    if n_worlds:
        N = min(N, int(n_worlds))
    X = np.asarray([e["arr"][:N] for e in ents], dtype=np.float32)   # (P, N)
    log(f"[tourney] pool {len(ents)} players ({len(extra)} field-only) x {N:,} worlds "
        f"({t1 - t0:.0f}s); enumerating lineups...")

    def entry_ok(cap_p, picked):
        if pk:
            names = {cap_p["name"]} | {p["name"] for p in picked}
            if not forced <= names or names & pk.exclude:
                return False
        # the forced men count against the free slots' rules and are never
        # tested themselves (the count rules are order-free, so this is exact)
        got = [p for p in picked if p["name"] in forced]
        for p in picked:
            if p["name"] in forced:
                continue
            if p.get("_field_only") or not nfl_dfs._sd_allowed(p, cap_p, got):
                return False
            got.append(p)
        return True

    rich = sum(1 for p in ents if p.get("pos") in nfl_dfs._SD_GPP_CPT_POS
               and not p.get("_field_only")
               and p["cpt_salary"] >= nfl_dfs._SD_MIN_CPT_SALARY) >= 3

    def cpt_ok(p):
        if pk and pk.captain:
            return p["name"] == pk.captain          # his captain, the captain rules waived for him
        if pk and p["name"] in pk.exclude:
            return False
        if p.get("_field_only") or p.get("pos") not in nfl_dfs._SD_GPP_CPT_POS:
            return False
        return (not rich) or p["cpt_salary"] >= nfl_dfs._SD_MIN_CPT_SALARY

    if pk and pk.captain:
        c = next(e for e in ents if e["name"] == pk.captain)
        if c.get("pos") not in nfl_dfs._SD_GPP_CPT_POS or (rich and c["cpt_salary"] < nfl_dfs._SD_MIN_CPT_SALARY):
            pk_waived.append(f"the tournament captain rule (no kicker or defense; "
                             f"${nfl_dfs._SD_MIN_CPT_SALARY:,}+) for {c['name']}")
        got = []
        for q in sorted((e for e in ents if e["name"] in forced and e is not c), key=lambda e: e["name"]):
            if not nfl_dfs._sd_allowed(q, c, got):
                pk_waived.append(f"the showdown construction rules for {q['name']} beside captain {c['name']}")
            got.append(q)

    idx, W, allowed = enumerate_showdown(ents, nfl_dfs.CAP, cpt_mult=nfl_dfs.CPT_MULT,
                                         entry_ok=entry_ok, cpt_ok=cpt_ok)
    # the universe held to _FIELD_MAX_LINEUPS: the least-projected field-only
    # player goes first (our own players never do)
    # (an extra the eligibility mode made enterable is still an extra here, so every mode holds the same universe)
    while idx is not None and len(idx) > _FIELD_MAX_LINEUPS \
            and any(e.get("_field_only") or e.get("_elig_extra") for e in ents):
        drop = min((e for e in ents if e.get("_field_only") or e.get("_elig_extra")), key=lambda e: e["proj"])
        if drop["name"] in forced:
            # D3, as the classic board: the unpicked board drops him, so a man the field would not hold is refused.
            # Dropping the next extra instead built a different universe, and so a different field and chalk
            return _refuse(f"player picker: {drop['name']} is outside the pool this board simulates: the field is "
                           f"held to {_FIELD_MAX_LINEUPS:,} lineups by dropping the least-projected field extras, "
                           f"him among them")
        for d in excluded:
            if d["name"] == drop["name"]:
                d["why"] = (d.get("why") or "") + f"; out of the field too, to hold it under {_FIELD_MAX_LINEUPS:,} lineups"
        ents = [e for e in ents if e is not drop]
        N = min(len(e["arr"]) for e in ents)
        if n_worlds:
            N = min(N, int(n_worlds))
        X = np.asarray([e["arr"][:N] for e in ents], dtype=np.float32)
        idx, W, allowed = enumerate_showdown(ents, nfl_dfs.CAP, cpt_mult=nfl_dfs.CPT_MULT,
                                             entry_ok=entry_ok, cpt_ok=cpt_ok)
    if idx is None:
        return _refuse("no legal lineup fits under the salary cap")
    if pk and pk.rules and allowed.any():
        # the owner's roster rules narrow OUR entries only (the universe and the field's weights are untouched),
        # each rule on its own so the one that empties the board is named
        allowed, emptied = dfs_portfolio.apply_masks(allowed, dfs_portfolio.showdown_rules_mask(idx, ents, pk.rules))
        if emptied:
            return _refuse(f"player picker: no lineup we may enter meets your rules: {emptied} left none")
    if pk and not allowed.any():
        # a board of empty lists is not an answer to the owner's Build (Fable's build review, M2)
        return _refuse("player picker: no lineup holds your picks under the cap and the house rules for the "
                       "players left free")
    field_only = {e["name"] for e in ents if e.get("_field_only")}
    for d in excluded:
        d["field"] = d["name"] in field_only
    f, beta = field_weights(ents, idx, cpt_mult=nfl_dfs.CPT_MULT)
    own_c, own_f = field_ownership(ents, idx, f)
    for i, e in enumerate(ents):
        e["own"] = round(float(own_c[i] + own_f[i]), 1)
    C = contest_capacity(contest)
    if C is None:
        errlog.note("TOURN-capacity", msg="showdown contest detail carries no maximumEntries; "
                    "refusing to build on the current fill", path=str(contest.get("id")))
        return _refuse("the contest's field size (maximumEntries) is missing from DraftKings' detail")
    t2 = time.time()
    chunk = chunk_for(len(idx), chunk)
    log(f"[tourney] {len(idx):,} legal lineups, {int(allowed.sum()):,} we may enter "
        f"({t2 - t1:.0f}s); field beta {beta:.3f}, top build {100 * f.max():.2f}% "
        f"(~{C * f.max():.0f} copies); scoring the lineups we may enter against all of them in every world, "
        f"{chunk} worlds a chunk...")
    grid = payout_grid(C, contest.get("payouts") or [], float(contest.get("entry_fee") or 1.0),
                       int(contest.get("places_paid") or max(1, C // 5)))
    # only the rows the board reads are looked up: the lineups we may enter
    # and the chalk (run_subset; the same figures as run() on them, exactly)
    rows = np.union1d(np.where(allowed)[0], [int(np.argmax(f))])
    # Resumable on the PC (build_ckpt; None wherever VIGIL_CKPT_DIR is unset):
    # nothing here is drawn, so the worlds, the universe and the field's
    # weights are the whole key, and a restart finds the passes' ranges.
    X = _ckpt_zero(X)                     # the cached and the generated worlds key alike (_ckpt_zero)
    ck_b = build_ckpt.open_build("showdown", int(dg), contest.get("id"), int(n_sims), int(C), seed, model,
                                 [e["name"] for e in ents], idx, np.asarray(f, dtype=np.float64), rows, X)
    _CKPT[0] = ck_b
    res = run_subset(W, X, f, grid, rows, chunk=chunk, workers=_workers(workers),
                     progress=lambda done, n, dt: log(f"[tourney]   {done:,}/{n:,} worlds, {dt:.0f}s"))
    t3 = time.time()
    fee = float(contest.get("entry_fee") or 1.0)
    copies = C * f                                         # expected duplicates in the field
    # `ev` already splits every tied position the way DraftKings does, and the
    # field mass on our exact score includes our own duplicates -- the old
    # ev_dup correction for first place alone would now count them twice.
    roi = (res["ev"] - fee) / fee
    ok = np.where(allowed)[0]
    bands = LineupBands(W, X)              # each shown lineup's own simulated score, over the worlds it was scored on

    def row(i, rank_by):
        cap = ents[idx[i, 0]]
        legs = [ents[idx[i, k]] for k in range(1, 6)]
        return {"captain": cap["name"], "captain_pos": cap["pos"], "captain_team": cap["team"],
                "flex": [p["name"] for p in legs],
                "lineup": ([{"slot": "CPT", "name": cap["name"], "pos": cap["pos"], "team": cap["team"],
                             "salary": cap["cpt_salary"], "depth": cap.get("depth"),
                             "own": round(float(own_c[idx[i, 0]]), 1),
                             "proj": round(1.5 * cap["proj"], 1)}]
                           + [{"slot": "FLEX", "name": p["name"], "pos": p["pos"], "team": p["team"],
                               "salary": p["salary"], "depth": p.get("depth"),
                               "own": round(float(own_f[idx[i, k]]), 1),
                               "proj": p["proj"]} for k, p in zip(range(1, 6), legs)]),
                "salary": int(cap["cpt_salary"] + sum(p["salary"] for p in legs)),
                "proj": round(1.5 * cap["proj"] + sum(p["proj"] for p in legs), 1),
                "win_pct": round(100.0 * float(res["win_sole"][i]), 4),
                "win_any_pct": round(100.0 * float(res["win"][i]), 4),
                "top1_pct": round(100.0 * float(res["top1"][i]), 2),
                "cash_pct": round(100.0 * float(res["cash"][i]), 1),
                "money_pct": round(100.0 * float(res["money"][i]), 1),
                "ev": round(float(res["ev"][i]), 2), "ev_notie": round(float(res["ev_notie"][i]), 2),
                "roi_pct": round(100.0 * float(roi[i]), 1),
                "expected_copies": round(float(copies[i]), 1),
                "opt_worlds": int(res["opt"][i]),
                "opt_pct": round(100.0 * float(res["opt"][i]) / res["n_worlds"], 2),
                "rare": rare_counts(res["win_sole"][i], res["win"][i], res["top01"][i], res["n_worlds"], True,
                                    best_worlds=res["opt"][i], best_n=res["n_worlds"],
                                    best_what="scored the most of every legal lineup (the field's whole support)"),
                "band": bands(i),
                "rank_by": rank_by}
    by_win = ok[np.argsort(-res["win_sole"][ok])][:top]
    by_ev = ok[np.argsort(-res["ev"][ok])][:top]
    by_top1 = ok[np.argsort(-res["top1"][ok])][:top]
    # Best chance to win money: P(finishing in a place that pays more than
    # the fee). The universe is every legal lineup, so the best one is in it.
    # Equal chances (to a millionth) break toward expected payout, so two
    # lineups the sim cannot tell apart are ordered by what they pay.
    by_money = ok[np.lexsort((-res["ev"][ok], -np.round(res["money"][ok], 6)))][:top]
    # the portfolio: greedy cover over the strongest allowed lineups by top-1%
    cand = ok[np.argsort(-res["top1"][ok])][:int(candidates)]
    kmax = max(portfolio_sizes)
    log(f"[tourney] scored ({t3 - t2:.0f}s); covering worlds with a portfolio of {kmax} "
        f"from the {len(cand):,} strongest...")
    # the owner's portfolio caps (pick.port): a constraint inside the cover, held at every reported size
    lim, lim_notes = (dfs_portfolio.limits_for(idx[cand], ents, pk.port, forced, sizes=portfolio_sizes,
                                               lead_forced=[pk.captain] if pk.captain else [])
                      if (pk and pk.port and len(cand)) else (None, []))
    # the exposure diagnostics' leave-out at every reported size (display only, after the cover; leave_out)
    pdiag = {"groups": [tuple(int(x) for x in idx[c]) for c in cand], "sizes": tuple(portfolio_sizes)}
    chosen, p_any = portfolio(W, X, f, grid, cand, kmax, chunk=chunk, workers=_workers(workers), limits=lim,
                              diag=pdiag)
    ports = {}
    for k in portfolio_sizes:
        kk = min(k, len(chosen))
        if not kk:
            continue
        ports[str(k)] = {"p_any_top1_pct": round(100.0 * p_any[kk - 1], 1),
                         # What that number IS, because it is not an unbiased
                         # forecast and used to look like one. The shortlist, the
                         # greedy cover and this figure all read the SAME worlds,
                         # so it is an in-sample selection score. S4 measured the
                         # optimism on held-out worlds across eight cross-fit
                         # cells: +2.7% on average and +7.4% at worst for this
                         # top-1% metric (and +8.5% / +14.5% for top 0.1%, which
                         # is why the tail metric is not served as coverage at
                         # all). The honest fix is a disjoint selection/scoring
                         # split in the builder, which costs half the worlds per
                         # step or twice the build; until that is done the number
                         # is labelled rather than quietly trusted.
                         "p_any_basis": {
                             "in_sample": True,
                             "why": ("selection and evaluation share one world set; "
                                     "this is a selection score, not a held-out "
                                     "probability"),
                             # RELATIVE percent of the held-out figure, not
                             # percentage points: 0.6045 held-out vs 0.6209
                             # in-sample is +2.7% relative and +1.6 points.
                             # Two of the eight cells are NEGATIVE (-0.3%,
                             # -1.4%): held-out beat in-sample there, so this
                             # is a sign-mixed mean, served as the best
                             # available correction and labelled as such.
                             "measured_optimism_pct": {"mean": 2.7, "worst": 7.4,
                                                       "unit": "relative percent of the held-out value",
                                                       "points_mean": 1.6, "points_worst": 4.3,
                                                       "cells_negative": 2, "cells": 8},
                             "measured_in": "research/s4_crossfit.py (8 cross-fit cells)",
                             "fix": "disjoint selection/scoring worlds in the builder"},
                         "entries": [row(int(cand[j]), "cover") for j in chosen[:kk]]}
        # display-only, on every portfolio: how concentrated it is (capped or not)
        ports[str(k)]["concentration"] = dfs_portfolio.concentration(
            ports[str(k)]["entries"], forced=forced,
            warn_pct=(pk.port.player_pct if (pk and pk.port) else None))
        if lim is not None:
            # this size's own reading of the one cover: its entries, and how many of them the caps changed
            ports[str(k)]["limits"] = dict(lim.reports[-1], k=k, entries=kk, short=kk < k,
                                           caps_changed_picks=int(sum(lim.changed[:kk])))
    if lim is not None:
        pk_notes_port = list(lim_notes)
        if lim.reports[-1]["short"]:
            pk_notes_port.append(f"your portfolio caps left {len(chosen)} of {kmax} entries: no candidate left fits "
                                 f"them (refused by: {', '.join(sorted(lim.reports[-1].get('stopped_by') or {}))})")
    else:
        pk_notes_port = list(lim_notes)
    t4 = time.time()
    if pk and not pk.captain and forced:
        listed = {int(i) for a in (by_win, by_ev, by_top1, by_money) for i in a} | {int(cand[j]) for j in chosen[:kmax]}
        pk_waived += _sd_free_captain_waivers(ents, idx, listed, forced)
    # per-player: share of hindsight-optimal worlds at captain and at flex
    P = len(ents)
    opt_c = np.bincount(idx[:, 0], weights=res["opt"], minlength=P)
    opt_f = np.zeros(P, dtype=np.float64)
    for k in range(1, 6):
        opt_f += np.bincount(idx[:, k], weights=res["opt"], minlength=P)
    # the public's most popular build, so the sheet can say what the chalk is
    chalk_i = int(np.argmax(f))
    players_out = []
    for i, e in enumerate(ents):
        players_out.append({"name": e["name"], "pos": e["pos"], "team": e["team"],
                            "salary": e["salary"], "cpt_salary": e["cpt_salary"],
                            "depth": e.get("depth"), "field_only": bool(e.get("_field_only")), **_elig_row(e),
                            "proj": e["proj"], "floor": e["floor"], "ceiling": e["ceiling"],
                            "field_cpt_pct": round(float(own_c[i]), 1),
                            "field_flex_pct": round(float(own_f[i]), 1),
                            "opt_cpt_pct": round(100.0 * float(opt_c[i]) / res["n_worlds"], 2),
                            "opt_flex_pct": round(100.0 * float(opt_f[i]) / res["n_worlds"], 2)})
    players_out.sort(key=lambda p: -(p["opt_cpt_pct"] + p["opt_flex_pct"]))
    # display-only: why each player is in the portfolio as often as he is (handoff 8.2; dfs_portfolio). A man is
    # captain OR flex in a lineup, never both, so his shares of the best lineups and of the field are the sums.
    _dplayers = {e["name"]: {"proj": e["proj"], "salary": e["salary"],
                             "opt_pct": round(100.0 * float(opt_c[i] + opt_f[i]) / res["n_worlds"], 2),
                             "field_pct": round(float(own_c[i]) + float(own_f[i]), 1)} for i, e in enumerate(ents)}
    _per = ((pdiag.get("out") or [None])[0] or {}) if len(cand) else {}
    for _k, _port in ports.items():
        _ents = _port["entries"]
        _lo = _per.get(len(_ents))
        _dcaps = None
        if lim is not None:
            _cc = lim._caps(lim.pcap, len(_ents))
            _dcaps = {ents[i]["name"]: int(_cc[i]) for i in range(len(ents)) if int(lim.pcap[i]) >= 0}
        _port["exposure"] = dfs_portfolio.exposure_diagnostics(
            _ents, _dplayers, coverage=(_lo[0] if _lo else None),
            drops=({ents[pl]["name"]: d for pl, d in _lo[1].items()} if _lo else None),
            caps=_dcaps, forced=forced)
    try:
        st_sig, st_cls = status_sig([e["name"] for e in ents])
    except Exception as e:
        errlog.note("TOURN-status", e)
        st_sig, st_cls = None, {}
    _built = int(time.time())
    # The lineup evaluator's artifact (dfs_evaluate; PC only, never raises):
    # this board's players, its contest's full payout table and the field it
    # scored against, so a hand-built lineup is scored on that field later.
    import dfs_evaluate
    _eval_art = dfs_evaluate.save_artifact("showdown", dg, bool(pk), ents, idx, f, [contest], week, preseason,
                                           model, n_sims, teams, _built)
    _CKPT[0] = None
    return plain({"version": VERSION, "engine": SD_ENGINE,
            "kind": "showdown", "sport": "nfl", "draft_group_id": int(dg),
            "built_ts": _built, "status_sig": st_sig, "status": st_cls, "eval_artifact": _eval_art,
            **({"checkpoint": ck_b.stamp()} if ck_b is not None else {}),
            "field_duplication": field_duplication(idx, f, "showdown"),
            # freshness, so a board can be audited for WHEN it was built
            # rather than only for what it says: a board made on Thursday and
            # served on Sunday used to look identical to one made at lock.
            "kickoff_ts": _starts_ts,
            "mins_before_lock": (None if not _starts_ts else int(round((_starts_ts - _built) / 60.0))),
            "simulator": simulator_stamp(model, int(n_sims), seed, preseason, discrete=sd_discrete),
            "model": model, "seed": (int(seed) if seed is not None else None),
            "engine_report": _engine_report(model, week, teams, seed),
            "inputs": inputs_stamp(week, preseason),
            "pool_sig": pool_sig_rich(slate["csv"]), "pool_sig_kind": "rich",
            "contest": {k: contest.get(k) for k in ("id", "name", "entry_fee", "prize_pool",
                                                    "first_prize", "places_paid", "max_entries",
                                                    "entered", "max_entries_per_user", "starts")},
            "slate": {"n_players": slate.get("n_players"), "dropped": slate.get("dropped"),
                      "teams": sorted(teams), "week": week, "preseason": bool(preseason),
                      "field_only": sorted(field_only)},
            "sims": int(n_sims), "worlds": int(res["n_worlds"]),
            "lineups_legal": int(len(idx)), "lineups_allowed": int(allowed.sum()),
            "field_model": {"kind": "softmax over projected points",
                            "beta": round(beta, 4), "top_share_pct": round(100.0 * FIELD_TOP_SHARE, 2),
                            "top_copies": round(float(C * f.max()), 1),
                            "chalk": row(chalk_i, "chalk"),
                            "note": ("one knob: the most popular build holds "
                                     f"{100 * FIELD_TOP_SHARE:.1f}% of the field (a 231-way tie "
                                     "won DraftKings' 2021 GB-DET showdown Millionaire). "
                                     "Dollar figures assume the sim is the truth; read the ranks.")},
            "experimental": sd_money_gate(len(idx), C, model=model),
            "rules": list(nfl_dfs._SD_RULES), **({"eligibility": elig_stamp} if elig_stamp else {}),
            # what the build ran under (handoff 7.1); nothing in a showdown build is drawn past its worlds
            "settings": {"n_sims": int(n_sims), "top": int(top), "portfolio_sizes": [int(x) for x in portfolio_sizes],
                         "candidates": int(candidates), "eligibility": eligibility},
            "top_win": [row(int(i), "win") for i in by_win],
            "top_ev": [row(int(i), "ev") for i in by_ev],
            "top_top1": [row(int(i), "top1") for i in by_top1],
            "top_money": [row(int(i), "money") for i in by_money],
            "money_places": int(grid["money_places"]),
            "portfolio": ports,
            "players": players_out,
            "excluded": excluded[:40],
            "roster_source": nfl_dfs.roster_state(),
            **({"pick": nfl_dfs.pick_stamp(pk, pk_waived, pk_notes_port)} if pk else {}),
            "timings": {"sims_s": round(t1 - t0, 1), "enumerate_s": round(t2 - t1, 1),
                        "score_s": round(t3 - t2, 1), "portfolio_s": round(t4 - t3, 1),
                        "total_s": round(t4 - t0, 1)}})


# ---- classic (nine slots) ------------------------------------------------------
# A 12-game main slate has ~400 projected players and 9 slots: trillions of
# legal lineups, so two things change from showdown and everything else
# stays. The FIELD is a sample (classic_sample, the generator's knobs pinned
# to published numbers), and OUR candidates are built: the exact best
# lineup of every simulated world (optimal_lineups -- the lineup that wins
# that world, by construction) plus rule-abiding draws from a sharper
# generator. Scoring, the payout curves, duplication, the hindsight tallies
# and the portfolio are the showdown machinery unchanged.
CL_SLOTS = ("QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "DST")
_SLOT_LABELS = ("QB", "RB1", "RB2", "WR1", "WR2", "WR3", "TE", "FLEX", "DST")
_CL_POS = ("QB", "RB", "WR", "TE", "DST")
_CL_CODE = {p: i for i, p in enumerate(_CL_POS)}
CL_FIELD_MAX_OWN = 0.38
# How sharp the public is: the most-owned player's share of Milly Maker
# lineups runs 30-45% in a normal week (a mega-chalk back at 45% is the
# top of it). Smooth, huge sample support, and it is the number the DFS
# sites publish every week, so it can be checked against the real sheet
# after lock. The first cut bisected on the sample's collision rate and
# chased noise: eight duplicate pairs among 8,000 draws is not a signal.
CL_FIELD_COLLISION = 1.2e-7    # reported, not fitted: P(two random entries hold the same lineup)
CL_STACK_DIST = (0.137, 0.505, 0.334, 0.024)
# How many of the quarterback's own receivers and tight ends a lineup holds
# (none, one, two, three or more): what three real Sunday Millionaires played
# (2026 weeks 10, 11 and 12, 434,820 lineups, their mean). Shipped 2026-12-22
# by the rule written 2026-10-18 (research/field_refit.py), after it sat closer
# than the old mix to the two Millionaires held back to test it: the crowd's
# summed miss 10.2 -> 1.8 points on week 13 and 7.5 -> 5.2 on week 15
# (research/reports/field_refit.md). Until then (0.174, 0.490, 0.289, 0.047),
# Establish The Run's Milly Maker trends (Levitan).
CL_BRING_BACK = 0.35        # a pass-catcher from the QB's opponent; assumed, not published
CL_SALARY_USED = 49400.0    # mean salary the field spends; assumed near the cap
CL_DST_VS_OWN_QB = 0.08     # share of the field that does not AVOID a defense facing its own QB, not the
#                             share that holds one (0.4%, by chance; the real fields 0.3-0.4%)
_CL_KEEP = {"QB": 16, "RB": 40, "WR": 60, "TE": 20, "DST": 32}   # the solver's pool, by 90th pct
_CL_FIELD_KEEP = 60         # depth-gated players the field still plays (WR4s, third backs)
_CL_PUNT_SALARY = 3000
_CL_PUNT_ROLES = {"RB1", "RB2", "WR1", "WR2", "WR3", "TE1"}
# Roster concentration, two knobs. The team cap is the rule the owner set
# (QB plus two teammates at most). The per-game cap was written as four,
# but the opponent field it needs was blank on every live board (see
# nfl_dfs._matchup), so the optimizer has only ever run with the team cap
# binding -- six from one game is legal under it -- and the lineups the
# owner entered were built that way. None keeps that freedom on purpose:
# the cap is a policy decision for after the simulator work, not a side
# effect of fixing a parser. Measured 2026-09-10 on holdout worlds: a cap of
# four costs the top-40 about 5% of top 1%, 13% of top 0.1% and 25% of
# first place, and excludes both entered lineups.
CL_MAX_PER_TEAM = 3
CL_MAX_PER_GAME = None
# A receiving back as a stack partner. The rule as it stands counts only a
# receiver or a tight end from the quarterback's team, so a lineup of
# quarterback plus his pass-catching back is "not stacked". The training
# seasons put a back's residual co-movement with his quarterback at 0.066
# pooled -- 0.10 for backs projected four to five targets against 0.04 for
# backs under two, real but small beside a receiver's 0.39. None keeps the
# rule as it is; a number lets a back count once his projected targets
# reach it. Chosen in Stage 4B against the fitted simulator, not here.
RB_STACK_TARGETS = None
_KNOB = object()                # "use the module knob" for classic_allowed


def _cap_rule():
    if CL_MAX_PER_GAME is None:
        return (f"at most {CL_MAX_PER_TEAM} from one team; no cap on players from one game "
                f"(CL_MAX_PER_GAME, a knob, decided after the simulator work)")
    return f"at most {CL_MAX_PER_GAME} players from one game and {CL_MAX_PER_TEAM} from one team"


def _stack_rule():
    if RB_STACK_TARGETS is None:
        return ("the quarterback is stacked with at least one of his receivers or tight ends "
                "(a back does not count; RB_STACK_TARGETS, a knob, decided after the simulator work)")
    return ("the quarterback is stacked with at least one of his receivers or tight ends, or a back "
            f"projected for {RB_STACK_TARGETS:g} or more targets")


CL_RULES = (
    _stack_rule(),
    "no defense against our quarterback's team or our running backs' teams",
    _cap_rule(),
    "at most one punt under $3,000, and he must hold a role (RB1-2, WR1-3, TE1)",
    "roster gate: QB1, RB1-2, WR1-3, TE1-2 by Sleeper's depth chart; OUT/IR/doubtful out",
)


def _cl_state(q, r, w, t, d):
    return (((q * 4 + r) * 5 + w) * 2 + t) * 2 + d


_CL_S = 2 * 4 * 5 * 2 * 2
_CL_FINALS = (_cl_state(1, 2, 4, 1, 1), _cl_state(1, 3, 3, 1, 1))   # FLEX a WR, FLEX an RB


def _cl_transitions():
    """Per position, (from_states, to_states): roster counts (q, r, w, t, d)
    with r + w <= 6 (two backs, three receivers, one FLEX of either). A
    bijection per position, so adding a player is one fancy-indexed max."""
    out = {}
    for p in _CL_POS:
        fr, to = [], []
        for q in range(2):
            for r in range(4):
                for w in range(5):
                    for t in range(2):
                        for d in range(2):
                            if r + w > 6:
                                continue
                            nq, nr, nw, nt, nd = (q + (p == "QB"), r + (p == "RB"), w + (p == "WR"),
                                                  t + (p == "TE"), d + (p == "DST"))
                            if nq > 1 or nr > 3 or nw > 4 or nt > 1 or nd > 1 or nr + nw > 6:
                                continue
                            fr.append(_cl_state(q, r, w, t, d))
                            to.append(_cl_state(nq, nr, nw, nt, nd))
        out[p] = (np.asarray(fr, dtype=np.int64), np.asarray(to, dtype=np.int64))
    return out


# At most this many of a position fit a classic lineup (the FLEX takes a
# back or a receiver). A player beaten in one world by this many others of
# his position who score STRICTLY more for no more salary is in no best
# lineup of that world: a lineup holding him leaves one of them out, and
# swapping that one in scores more for no more money. So the solver drops
# him for that world and returns exactly what the full solve returns --
# ties included, because a partial lineup through a player in no optimal
# lineup can never block a tied optimal one (it would complete to an
# optimum holding him). Measured on week 1's real pool, the production
# solver pool of 160 players: ~46 survive a world, the per-world solve runs
# 5 ms against the batched solve's 46, and every value and lineup of 256
# worlds came back identical (guarded the same way).
_CL_MAXPOS = {"QB": 1, "RB": 3, "WR": 4, "TE": 1, "DST": 1}
_OPT_BLOCK = 256             # worlds a process solves per job


def _dominance_masks(pos, s100):
    """Per position: (player indices, [i, j] = j costs no more than i, the
    position's lineup maximum)."""
    out = []
    for p, m in _CL_MAXPOS.items():
        ii = np.asarray([i for i in range(len(pos)) if pos[i] == p], dtype=np.int64)
        if len(ii):
            s = np.asarray(s100)[ii]
            out.append((ii, (s[None, :] <= s[:, None]) & ~np.eye(len(ii), dtype=bool), m))
    return out


def _survivors(x, groups):
    """The players who can be in one world's best lineup (x: that world's
    points by player), ascending."""
    keep = []
    for ii, cheaper, m in groups:
        xs = x[ii]
        n_better = ((xs[None, :] > xs[:, None]) & cheaper).sum(axis=1)
        keep.append(ii[n_better < m])
    return np.sort(np.concatenate(keep)) if keep else np.zeros(0, dtype=np.int64)


def _optimal_block(X, s100, pos, CAP, chunk, trans, pred, progress=None, t0=None, done0=0, total=None):
    """The batched exact solve (the original solver, unchanged): every world
    of X at once, `chunk` worlds a pass. Returns (lineups, values)."""
    P, N = X.shape
    NEG = -1.0e6
    lineups, values = [], np.full(N, NEG, dtype=np.float64)
    take = None
    t0 = time.time() if t0 is None else t0
    for start in range(0, N, chunk):
        Xc = np.ascontiguousarray(X[:, start:start + chunk], dtype=np.float32)
        c = Xc.shape[1]
        V = np.full((_CL_S, CAP + 1, c), NEG, dtype=np.float32)
        V[0, 0, :] = 0.0
        if take is None or take.shape[3] != c:
            take = np.zeros((P, _CL_S, CAP + 1, c), dtype=bool)
        else:
            take[:] = False
        for i in range(P):
            si = int(s100[i])
            if si > CAP:
                continue
            fr, to = trans[pos[i]]
            src = V[fr, :CAP + 1 - si, :]                 # gathered BEFORE the write: 0/1
            cand = src + Xc[i][None, None, :]
            cur = V[to, si:, :]
            better = (cand > cur) & (src > NEG / 2)
            V[to, si:, :] = np.where(better, cand, cur)
            take[i, to, si:, :] = better
        flat = V[list(_CL_FINALS)].reshape(-1, c)
        best = np.argmax(flat, axis=0)
        vals = flat[best, np.arange(c)]
        for j in range(c):
            f_, s = divmod(int(best[j]), CAP + 1)
            st = _CL_FINALS[f_]
            picks = []
            if vals[j] > NEG / 2:
                for i in range(P - 1, -1, -1):
                    if take[i, st, s, j]:
                        picks.append(i)
                        st = pred[pos[i]][st]
                        s -= int(s100[i])
                        if st == 0:
                            break
            ok = len(picks) == 9
            lineups.append(tuple(sorted(picks)) if ok else ())
            values[start + j] = float(vals[j]) if ok else NEG
        if progress:
            progress(min(total or N, done0 + start + chunk), total or N, time.time() - t0)
    return lineups, values


def _optimal_pruned(job):
    """One block of worlds, each solved alone over its survivors (a process
    pool job; also the serial path). job = (X block (P, n), s100, pos, CAP)."""
    X, s100, pos, CAP = job
    trans = _cl_transitions()
    pred = {p: dict(zip(to.tolist(), fr.tolist())) for p, (fr, to) in trans.items()}
    groups = _dominance_masks(pos, s100)
    lineups, values = [], np.full(X.shape[1], -1.0e6, dtype=np.float64)
    for w in range(X.shape[1]):
        ii = _survivors(X[:, w], groups)
        Ls, vs = _optimal_block(X[ii, w:w + 1], s100[ii], [pos[i] for i in ii], CAP, 1, trans, pred)
        lineups.append(tuple(sorted(int(ii[j]) for j in Ls[0])) if Ls[0] else ())
        values[w] = vs[0]
    return lineups, values


def pool_map(fn, jobs, workers, progress=None):
    """[fn(job) for job in jobs], in order, over `workers` processes; serial
    for one worker, one job, or a pool that will not start (ledgered, and the
    whole map then reruns serially -- never half of each). `progress(i)` after
    each finished job."""
    if workers and workers > 1 and len(jobs) > 1:
        try:
            import concurrent.futures as cf
            out = []
            with cf.ProcessPoolExecutor(max_workers=min(int(workers), len(jobs))) as ex:
                for r in ex.map(fn, jobs):
                    out.append(r)
                    if progress:
                        progress(len(out))
            return out
        except Exception as e:
            errlog.note("TOURN-pool", e)
    out = []
    for j in jobs:
        out.append(fn(j))
        if progress:
            progress(len(out))
    return out


def optimal_lineups(X, sal, pos, cap=50000, chunk=64, progress=None, workers=1, prune=True):
    """The best legal nine-man lineup of EVERY world: an exact 0/1 knapsack
    over players with the roster counts as state, backpointers walked back
    per world. X (P, N) points, sal (P,) dollars, pos (P,) position strings.
    Returns (one sorted tuple of player indices per world -- empty when no
    legal lineup exists -- and the values (N,)).

    `prune` (the default) solves each world alone over the players who can
    be in its best lineup (_survivors) -- identical answers, 9x faster on one
    core -- in blocks of _OPT_BLOCK worlds spread over `workers` processes.
    prune=False is the original batched solve, `chunk` worlds a pass, kept
    as the reference the guard compares against."""
    P, N = X.shape
    s100 = np.asarray([int(v) // 100 for v in sal], dtype=np.int64)
    CAP = int(cap) // 100
    t0 = time.time()
    if not prune:
        trans = _cl_transitions()
        pred = {p: dict(zip(to.tolist(), fr.tolist())) for p, (fr, to) in trans.items()}
        return _optimal_block(X, s100, list(pos), CAP, chunk, trans, pred, progress=progress, t0=t0)
    jobs = [(np.ascontiguousarray(X[:, a:a + _OPT_BLOCK], dtype=np.float32), s100, list(pos), CAP)
            for a in range(0, N, _OPT_BLOCK)]
    parts = pool_map(_optimal_pruned, jobs, workers,
                     progress=(lambda k: progress(min(N, k * _OPT_BLOCK), N, time.time() - t0)) if progress else None)
    lineups = [lu for ls, _v in parts for lu in ls]
    values = np.concatenate([v for _l, v in parts]) if parts else np.zeros(0)
    return lineups, values


def _gumbel_pick(logits, elig, rng):
    """One player per row by Gumbel-max over the eligible ones: a softmax
    draw for every row at once. -1 where a row has nobody eligible."""
    g = rng.gumbel(size=elig.shape).astype(np.float32)
    z = np.where(elig, logits[None, :] + g, -np.inf)
    pick = np.argmax(z, axis=1)
    pick[~elig.any(axis=1)] = -1
    return pick


def classic_sample(players, n, rng, beta, kappa, cap=50000, stack_dist=CL_STACK_DIST,
                   bring_p=CL_BRING_BACK, dst_own_p=CL_DST_VS_OWN_QB, rules=False, exclude=None,
                   report=None):
    """`n` classic lineups the way the public builds them, vectorized. A
    player's pull is beta * projection - kappa * salary / 1000 (beta the
    sharpness, kappa the price sensitivity; both calibrated by the caller).
    The quarterback first; then a stack count drawn from `stack_dist`
    (teammates at WR/TE by the same pull); a bring-back from his opponent
    with `bring_p`; then the remaining slots, cap-aware, DST last. With
    `rules` the stack is at least one and the defense never faces our QB
    or backs (the other rules are checked by classic_allowed). Returns idx
    (rows, 9) int32 -- QB, RB, RB, WR, WR, WR, TE, FLEX, DST. The salary of
    the cheapest defense the row may still take is reserved at every pick,
    so every draw comes out under the cap with its defense; a row is dropped
    only when it is genuinely impossible. `report`, a dict, is filled with
    the completion receipt: requested, completed, rejected, unfilled slots
    by slot, over-cap rows -- the build stamps it and fails on a shortfall
    (check_completion)."""
    P = len(players)
    proj = np.asarray([float(p.get("proj") or 0.0) for p in players], dtype=np.float32)
    sal = np.asarray([int(p["salary"]) for p in players], dtype=np.int64)
    pc = np.asarray([_CL_CODE.get(p["pos"], -1) for p in players], dtype=np.int64)
    teams = sorted({p.get("team") or "" for p in players} | {p.get("opp") or "" for p in players})
    tcode = {t: i for i, t in enumerate(teams)}
    team = np.asarray([tcode[p.get("team") or ""] for p in players], dtype=np.int64)
    opp = np.asarray([tcode[p.get("opp") or ""] for p in players], dtype=np.int64)
    # kappa is points per $1,000 (the public's price of a projected point);
    # beta scales the whole thing, so sharpness and price sensitivity are
    # separate knobs and the two calibrations do not fight.
    logits = (beta * (proj - kappa * sal / 1000.0)).astype(np.float32)
    avail = np.ones(P, dtype=bool)
    if exclude is not None:
        avail &= ~np.asarray(exclude, dtype=bool)
    mins = {k: int(sal[(pc == _CL_CODE[k]) & avail].min()) if ((pc == _CL_CODE[k]) & avail).any() else 10 ** 9
            for k in _CL_POS}
    idx = np.full((n, 9), -1, dtype=np.int32)
    used = np.zeros((n, P), dtype=bool)
    used[:, ~avail] = True
    T = len(teams)
    # The defense's salary is reserved throughout -- not the cheapest defense
    # on the slate but the cheapest one the row may still take under its
    # partial roster. With the global floor, 370 of 100,000 draws
    # (2026-09-10) reached the last slot with eight filled and no legal
    # defense affordable, and those rows were not random: cheap quarterbacks,
    # lighter stacks, more bring-backs, spend-out builds, so dropping them
    # tilted the field by that much. The reserve is per row (the defense
    # facing the row's quarterback is off limits for the careful 92% of the
    # field and for every row under `rules`) and, under `rules`, a back being
    # considered is priced as if his team were rostered, since the defense
    # may not face our backs either.
    dst_ids = np.where((pc == 4) & avail)[0]
    dst_ids = dst_ids[np.argsort(sal[dst_ids], kind="stable")]

    def dst_floor(blocked):
        """(n,) the cheapest defense whose opponent is not blocked (n, T)."""
        res = np.full(blocked.shape[0], 10 ** 9, dtype=np.int64)
        for d in dst_ids:
            res = np.where((res == 10 ** 9) & ~blocked[:, opp[d]], sal[d], res)
        return res

    state = {"reserve": np.full(n, mins["DST"], dtype=np.int64), "by_team": None}
    # The other floors are per row too: the cheapest players of each
    # position NOT already used in the row, one per remaining need, and
    # for the flex the next unused back or receiver after those. A global
    # minimum let a row spend to the point where the one $3,000 receiver
    # it was counting on for the flex was already in its WR3 slot (45 of
    # 30,000 rule-abiding draws, 2026-09-10). Pass-catchers from the
    # quarterback's own game do not count either: the fill never takes
    # them (the stack and the bring-back are drawn, not filled), so a cheap
    # receiver on the QB's opponent is no floor for the row's flex.
    cheap = {}
    for k in ("RB", "WR", "TE"):
        ids = np.where((pc == _CL_CODE[k]) & avail)[0]
        cheap[k] = ids[np.argsort(sal[ids], kind="stable")][:10]

    def floors():
        """(total (n,), {kind: (n,) this kind's charge}) from the row's unused players."""
        rel = {"QB": np.full(n, mins["QB"], dtype=np.int64), "DST": state["reserve"]}
        cost = need["QB"] * rel["QB"] + need["DST"] * rel["DST"]
        nxt = {}
        for k in ("RB", "WR", "TE"):
            ids = cheap[k]
            if not len(ids):
                rel[k] = np.full(n, 10 ** 9, dtype=np.int64)
                nxt[k] = rel[k]
                cost = cost + need[k] * rel[k]
                continue
            un = ~used[:, ids]
            if k in ("WR", "TE"):
                tid = team[ids][None, :]
                un &= (tid != qteam[:, None]) & (tid != qopp[:, None])
            rank = np.cumsum(un, axis=1)
            csal = sal[ids][None, :]
            take = un & (rank <= need[k][:, None])
            cost = cost + (take * csal).sum(axis=1)
            first = un & (rank == 1)
            rel[k] = np.where(first.any(axis=1), (first * csal).sum(axis=1), int(sal[ids].max()))
            nx = un & (rank == need[k][:, None] + 1)
            nxt[k] = np.where(nx.any(axis=1), (nx * csal).sum(axis=1), int(sal[ids].max()))
        rel["FLEX"] = np.minimum(nxt["RB"], nxt["WR"])
        cost = cost + need["FLEX"] * rel["FLEX"]
        return cost, rel

    def reserve_for(blocked):
        state["reserve"] = dst_floor(blocked)
        if rules:
            bt = np.empty((n, T), dtype=np.int64)
            for t in range(T):
                b2 = blocked.copy()
                b2[:, t] = True
                bt[:, t] = dst_floor(b2)
            state["by_team"] = bt
    spent = np.zeros(n, dtype=np.int64)
    need = {"QB": np.full(n, 1), "RB": np.full(n, 2), "WR": np.full(n, 3), "TE": np.full(n, 1),
            "DST": np.full(n, 1), "FLEX": np.full(n, 1)}
    slot_of = {"RB": (1, 2), "WR": (3, 4, 5), "TE": (6,), "DST": (8,), "FLEX": (7,)}

    def place(rows, pick):
        """Record a pick for `rows` (pick (n,), -1 = none) into the right slot."""
        ok = rows & (pick >= 0)
        r = np.where(ok)[0]
        if not len(r):
            return
        p = pick[r]
        used[r, p] = True
        spent[r] += sal[p]
        code = pc[p]
        for kind, cd in (("RB", 1), ("WR", 2), ("TE", 3), ("DST", 4)):
            sel = r[code == cd]
            if not len(sel):
                continue
            main = need[kind][sel] > 0
            for k_, arr_ in ((kind, main), ("FLEX", ~main)):
                rows_k = sel[arr_]
                for row in rows_k:
                    for s_ in slot_of[k_]:
                        if idx[row, s_] < 0:
                            idx[row, s_] = pick[row]
                            break
                need[k_][rows_k] -= 1

    def elig_for(kinds, rows, extra=None):
        """(n, P) eligibility: kinds a set of position names, cap-aware."""
        e = np.zeros((n, P), dtype=bool)
        floor, rel = floors()
        budget = int(cap) - spent - floor
        for kind in kinds:
            if kind == "FLEX":
                cols = (pc == 1) | (pc == 2)
                room = need["FLEX"] > 0
                relief = rel["FLEX"]
            else:
                cols = pc == _CL_CODE[kind]
                room = need[kind] > 0
                relief = rel[kind]
            # a WR/RB may also take the FLEX slot once its own slots are full
            if kind in ("RB", "WR"):
                room = room | (need["FLEX"] > 0)
                relief = np.where(need[kind] > 0, relief, rel["FLEX"])
            fit = sal[None, :] <= (budget + relief)[:, None]
            if rules and state["by_team"] is not None and kind in ("RB", "FLEX"):
                # a back on the roster puts the defense facing his team off
                # limits: he fits only if the defense still affordable WITH
                # him rostered fits too
                rb = np.where(cols & (pc == 1))[0]
                if len(rb):
                    more = state["by_team"][:, team[rb]] - state["reserve"][:, None]
                    fit[:, rb] &= sal[rb][None, :] <= (budget + relief)[:, None] - more
            e |= (cols[None, :] & fit & room[:, None] & rows[:, None])
        e &= ~used
        if extra is not None:
            e &= extra
        return e

    allr = np.ones(n, dtype=bool)
    qteam = np.full(n, -1, dtype=np.int64)          # known after the QB pick; the floors read them
    qopp = np.full(n, -1, dtype=np.int64)
    # 1. the quarterback
    qb = _gumbel_pick(logits, elig_for(("QB",), allr), rng)
    idx[:, 0] = qb
    ok = qb >= 0
    used[np.arange(n)[ok], qb[ok]] = True
    spent[ok] += sal[qb[ok]]
    need["QB"][ok] = 0
    qteam = np.where(ok, team[np.maximum(qb, 0)], -1)
    qopp = np.where(ok, opp[np.maximum(qb, 0)], -1)
    # the public mostly avoids a defense against its own quarterback; drawn
    # here so the salary reserved for the defense knows who may take which
    careful = rng.random(n) >= dst_own_p
    blocked = np.zeros((n, T), dtype=bool)
    r_ = np.where(ok & (careful | rules))[0]
    blocked[r_, qteam[r_]] = True
    reserve_for(blocked)
    # 2. the stack: how many of his pass-catchers
    dist = np.asarray(stack_dist, dtype=np.float64)
    if rules:
        dist = dist.copy()
        dist[0] = 0.0
    dist = dist / dist.sum()
    k_stack = rng.choice(len(dist), size=n, p=dist)
    for step in range(1, len(dist)):
        rows = ok & (k_stack >= step)
        same_team = team[None, :] == qteam[:, None]
        pick = _gumbel_pick(logits, elig_for(("WR", "TE"), rows, extra=same_team), rng)
        place(rows, pick)
    # 3. the bring-back
    rows = ok & (rng.random(n) < bring_p)
    from_opp = team[None, :] == qopp[:, None]
    place(rows, _gumbel_pick(logits, elig_for(("WR", "TE"), rows, extra=from_opp), rng))
    # 4. the rest: backs, tight end, receivers, FLEX, defense last. The
    # stack count and the bring-back are OUTCOMES in the published numbers,
    # so the fill never adds a pass-catcher from either side of the QB's
    # game: what was drawn is what the lineup ends with.
    catcher = np.isin(pc, (2, 3))
    no_more = ~((team[None, :] == qteam[:, None]) | (team[None, :] == qopp[:, None])) | ~catcher[None, :]
    for kind, times in (("RB", 3), ("TE", 1), ("WR", 4), ("FLEX", 1)):
        for _ in range(times):
            if kind == "FLEX":
                rows = ok & (need["FLEX"] > 0)
                pick = _gumbel_pick(logits, elig_for(("FLEX",), rows, extra=no_more), rng)
            else:
                rows = ok & (need[kind] > 0)
                pick = _gumbel_pick(logits, elig_for((kind,), rows, extra=no_more), rng)
            place(rows, pick)
            if rules and kind in ("RB", "FLEX"):
                blocked = np.zeros((n, T), dtype=bool)
                for s_ in (0, 1, 2):
                    r_ = np.where(idx[:, s_] >= 0)[0]
                    blocked[r_, team[idx[r_, s_]]] = True
                r_ = np.where((idx[:, 7] >= 0) & (pc[np.maximum(idx[:, 7], 0)] == 1))[0]
                blocked[r_, team[idx[r_, 7]]] = True
                reserve_for(blocked)
    if rules:
        off_teams = np.zeros((n, T), dtype=bool)
        for s_ in (0, 1, 2):
            r = np.where(idx[:, s_] >= 0)[0]
            off_teams[r, team[idx[r, s_]]] = True
        r = np.where((idx[:, 7] >= 0) & (pc[np.maximum(idx[:, 7], 0)] == 1))[0]   # the flex only when he is a back, as classic_allowed
        off_teams[r, team[idx[r, 7]]] = True
        avoid = off_teams[:, opp]                                   # (n, P): DST facing our QB / backs
    else:
        avoid = (opp[None, :] == qteam[:, None]) & careful[:, None]
    rows = ok & (need["DST"] > 0)
    place(rows, _gumbel_pick(logits, elig_for(("DST",), rows, extra=~avoid), rng))
    good = (idx >= 0).all(axis=1) & (spent <= int(cap))
    if report is not None:
        unfilled = idx < 0
        report.update({"requested": int(n), "completed": int(good.sum()), "rejected": int((~good).sum()),
                       "unfilled_by_slot": {_SLOT_LABELS[k]: int(unfilled[:, k].sum())
                                            for k in range(9) if unfilled[:, k].any()},
                       "no_qb": int(unfilled[:, 0].sum()),
                       "over_cap": int(((idx >= 0).all(axis=1) & (spent > int(cap))).sum())})
    return idx[good]


def check_completion(report, what):
    """The sampler's invariant, enforced: every requested draw completes.
    A short field is a build failure, ledgered (TOURN-field-short), never a
    quietly conditioned field -- the 370 of 100,000 the old floors dropped
    were one shape of lineup. The floors are a lower-bound heuristic, not a
    proof, so this is what catches the next interaction they miss."""
    req, done = int(report.get("requested") or 0), int(report.get("completed") or 0)
    if done < req:
        msg = (f"{what}: {done:,} of {req:,} draws completed; unfilled {report.get('unfilled_by_slot')}, "
               f"over cap {report.get('over_cap')}, no QB {report.get('no_qb')}")
        errlog.note("TOURN-field-short", msg=msg)
        raise RuntimeError(msg)
    return report


def classic_allowed(idx, players, max_per_game=_KNOB, max_per_team=_KNOB, rb_stack_targets=_KNOB, forced=None):
    """Our rulebook on a batch of lineups (rows, 9): stacked QB, no defense
    against our QB's or backs' teams, the team cap and (when set) the game
    cap, at most one sub-$3,000 punt and he holds a role. Field-only players
    (the depth gate's exclusions) fail it. The caps default to the module
    knobs; max_per_game=None means no per-game cap, and rb_stack_targets a
    number lets a back with that many projected targets count as the
    quarterback's stack partner.

    `forced` (the player picker's men, a mask over `players`; None as before)
    binds the rules to the FREE slots: each team's cap is the knob or its
    forced count, whichever is higher -- per team, so four forced Cowboys
    admit no fourth Eagle -- a forced punt counts toward the one-punt cap
    with only his role waived, and a forced field-only man may be ours. The
    stack and the defense rules are unchanged (the free slots can meet the
    stack; a forced defense facing a forced offense is refused upstream)."""
    if max_per_game is _KNOB:
        max_per_game = CL_MAX_PER_GAME
    if max_per_team is _KNOB:
        max_per_team = CL_MAX_PER_TEAM
    if rb_stack_targets is _KNOB:
        rb_stack_targets = RB_STACK_TARGETS
    teams = sorted({p.get("team") or "" for p in players} | {p.get("opp") or "" for p in players})
    tcode = {t: i for i, t in enumerate(teams)}
    team = np.asarray([tcode[p.get("team") or ""] for p in players])
    opp = np.asarray([tcode[p.get("opp") or ""] for p in players])
    game = np.minimum(team, opp) * len(teams) + np.maximum(team, opp)
    sal = np.asarray([int(p["salary"]) for p in players])
    pc = np.asarray([_CL_CODE.get(p["pos"], -1) for p in players])
    role = np.asarray([str(p.get("depth") or "").split("·")[0] in _CL_PUNT_ROLES or bool(p.get("_elig_role"))
                       for p in players])   # _elig_role: an eligibility mode's admitted player (_apply_eligibility)
    field_only = np.asarray([bool(p.get("_field_only")) for p in players])
    T = team[idx]                                              # (rows, 9)
    qb_team = T[:, 0]
    catchers = idx[:, [3, 4, 5, 6, 7]]
    stacked = ((team[catchers] == qb_team[:, None]) & np.isin(pc[catchers], (2, 3))).any(axis=1)
    if rb_stack_targets is not None:
        tgt = np.asarray([float(p.get("rec_tgt") or 0.0) for p in players])
        backs = idx[:, [1, 2, 7]]
        stacked |= ((team[backs] == qb_team[:, None]) & (pc[backs] == 1)
                    & (tgt[backs] >= float(rb_stack_targets))).any(axis=1)
    dst_opp = opp[idx[:, 8]]
    dst_ok = (dst_opp != qb_team) & (dst_opp != T[:, 1]) & (dst_opp != T[:, 2]) \
        & ~((dst_opp == T[:, 7]) & (pc[idx[:, 7]] == 1))
    Gm = game[idx]
    per_game = np.max(np.stack([(Gm == Gm[:, [k]]).sum(axis=1) for k in range(9)], axis=1), axis=1)
    punt = (sal[idx] < _CL_PUNT_SALARY) & (pc[idx] != 4)
    game_ok = (per_game <= max_per_game) if max_per_game is not None else np.ones(len(idx), dtype=bool)
    if forced is None:
        per_team = np.max(np.stack([(T == T[:, [k]]).sum(axis=1) for k in range(9)], axis=1), axis=1)
        punts_ok = (punt.sum(axis=1) <= 1) & ~(punt & ~role[idx]).any(axis=1)
        return (stacked & dst_ok & game_ok & (per_team <= max_per_team)
                & punts_ok & ~field_only[idx].any(axis=1))
    fz = np.asarray(forced, dtype=bool)
    F = fz[idx]
    cap_t = np.maximum(int(max_per_team), np.bincount(team[fz], minlength=len(teams)))
    cnt = np.stack([(T == T[:, [k]]).sum(axis=1) for k in range(9)], axis=1)
    team_ok = (cnt <= cap_t[T]).all(axis=1)
    n_fpunt = int((fz & (sal < _CL_PUNT_SALARY) & (pc != 4)).sum())
    punts_ok = (punt.sum(axis=1) <= max(1, n_fpunt)) & ~(punt & ~role[idx] & ~F).any(axis=1)
    return stacked & dst_ok & game_ok & team_ok & punts_ok & ~(field_only[idx] & ~F).any(axis=1)


def _dup_share(idx):
    """The most common lineup's share of a sample (rows sorted by player)."""
    if not len(idx):
        return 0.0
    rows = np.sort(idx, axis=1)
    _u, counts = np.unique(rows, axis=0, return_counts=True)
    return float(counts.max()) / len(rows)


def _collision(idx):
    """Unbiased estimate of P(two random field entries are the same lineup)
    from a sample: colliding pairs over all pairs."""
    n = len(idx)
    if n < 2:
        return 0.0
    rows = np.sort(idx, axis=1)
    _u, counts = np.unique(rows, axis=0, return_counts=True)
    return float((counts * (counts - 1)).sum()) / (n * (n - 1))


def field_stats(idx, players):
    """What a sampled field actually does, measured on the sample: the
    most-owned player's share, the mean salary, the share of lineups with a
    bring-back (a pass-catcher from the QB's opponent), the share whose
    defense faces its own QB, and the stack-count distribution. The
    calibrator's targets are claims; these are the receipts, stamped on the
    board and checked by the guards. With a blank opponent field (the live
    boards before 2026-09-10) bring-backs read 0% and the defense share 0%."""
    idx = np.asarray(idx)
    if not len(idx):
        return {"n": 0}
    P = len(players)
    team = np.asarray([p.get("team") or "" for p in players])
    opp = np.asarray([p.get("opp") or "" for p in players])
    sal = np.asarray([int(p["salary"]) for p in players])
    pc = np.asarray([_CL_CODE.get(p["pos"], -1) for p in players])
    own = np.bincount(idx.ravel(), minlength=P) / len(idx)
    qb = idx[:, 0]
    catchers = idx[:, 3:8]
    is_catcher = np.isin(pc[catchers], (2, 3))
    stack = ((team[catchers] == team[qb][:, None]) & is_catcher).sum(axis=1)
    has_opp = opp[qb] != ""
    bring = ((team[catchers] == opp[qb][:, None]) & is_catcher).any(axis=1) & has_opp
    dst_own = (opp[idx[:, 8]] == team[qb]) & (opp[idx[:, 8]] != "")
    dist = np.bincount(np.minimum(stack, 3), minlength=4) / len(idx)
    return {"n": int(len(idx)), "max_own": float(own.max()),
            "mean_salary": float(sal[idx].sum(axis=1).mean()),
            "bring_back": float(bring.mean()), "dst_vs_own_qb": float(dst_own.mean()),
            "stack_dist": [float(x) for x in dist]}


def calibrate_field(players, rng, n=40000, max_own=CL_FIELD_MAX_OWN, salary_used=CL_SALARY_USED,
                    exclude=None, rounds=4, own_tol=0.01, salary_tol=100.0, sample=None):
    """(beta, kappa) for classic_sample: kappa (points per $1,000) so the
    mean salary spent lands on `salary_used`, beta so the most-owned player
    holds `max_own` of the sample; the two bisections alternated until both
    land inside the tolerances (at most `rounds` times), because each moves
    the other. Returns (beta, kappa, top ownership, mean salary, collision,
    top build share), the middle two measured on a final fresh draw.

    Why the tolerances: the first cut stopped after two rounds with an
    eight-step beta bisection over [0, 3], a resolution of 0.047 in beta
    while ownership moves about 1.3 points per 0.01 of beta -- so a 38%
    target landed at 41% -- and its kappa had been fitted to the PREVIOUS
    beta, so a $49,400 target landed at $48,958 (measured 2026-09-10).
    Now: ten beta steps (0.003), kappa refitted after beta before the check,
    and the loop runs until the draw is within a point of ownership and $100
    of spend. The first round searches the full brackets (22 draws of `n`);
    later rounds bisect a narrow bracket round the last answer (17 draws),
    so the worst case at four rounds is 73 draws against the old cut's 30,
    and the usual case, one or two rounds, costs about what it did. When the
    two targets cannot both be met on a pool, a pattern search (at most 12
    more draws) lands the least combined miss instead of leaving the whole
    miss on whichever target the last bisection did not touch.

    `sample`, a FieldSampler over these players, draws in classic_sample's
    place: the build passes one, so the ~90 draws (89 on week 1's pool, 224
    s on one core) run over every core."""
    sal = np.asarray([int(p["salary"]) for p in players])
    P = len(players)

    def draw(beta, kappa):
        if sample is None:
            idx = classic_sample(players, n, rng, beta, kappa, exclude=exclude)
        else:
            idx = sample(n, rng, beta, kappa, exclude=exclude)
        if not len(idx):
            return idx, 0.0, 0.0
        own = np.bincount(idx.ravel(), minlength=P) / len(idx)
        return idx, float(sal[idx].sum(axis=1).mean()), float(own.max())

    def kappa_for(beta, lo, hi, steps):
        for _ in range(steps):
            kappa = 0.5 * (lo + hi)
            _idx, mean, _own = draw(beta, kappa)
            if mean > salary_used:
                lo = kappa                     # spending too much: charge more per dollar
            else:
                hi = kappa
        return 0.5 * (lo + hi)

    def beta_for(kappa, lo, hi, steps):
        for _ in range(steps):
            beta = 0.5 * (lo + hi)
            _idx, _mean, own = draw(beta, kappa)
            if own < max_own:
                lo = beta
            else:
                hi = beta
        return 0.5 * (lo + hi)
    beta, kappa = 0.5, 2.0
    idx, mean, own = None, 0.0, 0.0
    for _r in range(max(1, int(rounds))):
        if _r == 0:
            kappa = kappa_for(beta, -4.0, 6.0, 7)      # negative = the public pays up for stars
            beta = beta_for(kappa, 0.0, 3.0, 10)
        else:
            kappa = kappa_for(beta, kappa - 0.75, kappa + 0.75, 5)
            beta = beta_for(kappa, max(0.0, beta - 0.3), beta + 0.3, 7)
        kappa = kappa_for(beta, kappa - 0.75, kappa + 0.75, 5)   # kappa was fitted to the previous beta
        idx, mean, own = draw(beta, kappa)
        if abs(own - max_own) <= own_tol and abs(mean - salary_used) <= salary_tol:
            break
    if not (abs(own - max_own) <= own_tol and abs(mean - salary_used) <= salary_tol):
        # The two targets can conflict: on the 2026-09-10 pool every (beta,
        # kappa) that spends $49,400 holds Gibbs at 42% or more, so 38% and
        # $49,400 are not on the curve, and the alternation ends wherever its
        # last bisection left it (42.9% and $49,410, the whole miss on one
        # target). Finish with a pattern search on the combined miss in units
        # of the tolerances, so the miss is shared the way the tolerances
        # weigh it and the receipts on the board say what was reached.
        def miss(o, m):
            return ((o - max_own) / own_tol) ** 2 + ((m - salary_used) / salary_tol) ** 2
        best = (miss(own, mean), beta, kappa, idx, mean, own)
        db, dk = 0.02, 0.5
        for _ in range(3):
            improved = False
            for b2, k2 in ((best[1] + db, best[2]), (best[1] - db, best[2]),
                           (best[1], best[2] + dk), (best[1], best[2] - dk)):
                if b2 <= 0.0:
                    continue
                i2, m2, o2 = draw(b2, k2)
                if miss(o2, m2) < best[0]:
                    best = (miss(o2, m2), b2, k2, i2, m2, o2)
                    improved = True
            if not improved:
                db, dk = db / 2.0, dk / 2.0
        _m, beta, kappa, idx, mean, own = best
    return beta, kappa, own, mean, _collision(idx), _dup_share(idx)



_SAMPLE_BLOCK = 1000         # rows a job draws: fixed, so the sample never depends on the process count


def _sample_init(players):
    _PAR["players"] = players


def _pulled(players, pulls):
    """The players with each one's pull as the sampler's projection: under
    beta 1 and kappa 0 the pull IS the logit classic_sample draws by."""
    return [dict(p, proj=float(u)) for p, u in zip(players, pulls)]


def _sample_block(job, players=None):
    """One block of classic_sample from its own seed: (rows, receipt). A
    sixth element, a tuple of per-player pulls (steer_field), stands in for
    the projections; a worker builds the pulled pool once per pull vector."""
    seed, n, beta, kappa, kw = job[:5]
    pulls = job[5] if len(job) > 5 else None
    base = _PAR["players"] if players is None else players
    if pulls is not None:
        if players is None:
            if _PAR.get("pulls") != pulls:
                _PAR["pulls"], _PAR["pulled"] = pulls, _pulled(base, pulls)
            base = _PAR["pulled"]
        else:
            base = _pulled(base, pulls)
    rep = {}
    idx = classic_sample(base, n, np.random.default_rng(seed), beta, kappa, report=rep, **kw)
    return idx, rep


class FieldSampler:
    """classic_sample over processes, for the classic build's field stage.
    Each call takes ONE seed from `rng` and draws its rows in blocks of
    _SAMPLE_BLOCK, block b from default_rng((seed, b)), so a seeded build
    draws the same field on one process or twenty. classic_sample draws
    every row on its own, so the blocks together are a sample of the same
    lineup distribution the single call draws -- a different sample of it,
    not a different field. Blocks of 1,000 cost no more per row than one
    call of 20,000 (121 against 142 us a row on week 1's pool, measured).

    The pool lives across the calibration's ~90 draws: a pool a draw would
    pay a Windows spawn each. A pool that will not start or fails is
    ledgered (TOURN-pool) and the sampler goes serial from then on, the same
    blocks in turn. classic_sample's own source is untouched on purpose: the
    frozen research harnesses (research/cl_slot.py, cl_week2.py) hash it."""

    def __init__(self, players, workers=1):
        self.players, self.ex = players, None
        if int(workers or 1) > 1:
            try:
                import concurrent.futures as cf
                self.ex = cf.ProcessPoolExecutor(max_workers=int(workers), initializer=_sample_init,
                                                 initargs=(players,))
            except Exception as e:
                errlog.note("TOURN-pool", e)

    def __call__(self, n, rng, beta, kappa, report=None, pulls=None, **kw):
        n = int(n)
        seed = int(rng.integers(1 << 62))
        extra = () if pulls is None else (tuple(float(u) for u in pulls),)
        jobs = [((seed, b), min(_SAMPLE_BLOCK, n - a), float(beta), float(kappa), kw) + extra
                for b, a in enumerate(range(0, n, _SAMPLE_BLOCK))]
        parts = None
        if self.ex is not None and len(jobs) > 1:
            try:
                parts = list(self.ex.map(_sample_block, jobs))
            except Exception as e:
                errlog.note("TOURN-pool", e)
                self.close()
        if parts is None:
            parts = [_sample_block(j, self.players) for j in jobs]
        idx = (np.concatenate([i for i, _r in parts], axis=0) if parts
               else np.zeros((0, 9), dtype=np.int32))
        if report is not None:
            unfilled = {}
            for _i, r in parts:
                for k, v in r.get("unfilled_by_slot", {}).items():
                    unfilled[k] = unfilled.get(k, 0) + v
            report.update({k: sum(r.get(k, 0) for _i, r in parts)
                           for k in ("requested", "completed", "rejected", "no_qb", "over_cap")})
            report["unfilled_by_slot"] = {k: unfilled[k] for k in _SLOT_LABELS if k in unfilled}
        return idx

    def close(self):
        if self.ex is not None:
            try:
                self.ex.shutdown(wait=True, cancel_futures=True)
            except Exception as e:
                errlog.note("TOURN-pool", e)
            self.ex = None

# The optimizer field (2026-10-18). On three real Millionaires each player's
# share of the simulated Sundays' exact best lineups (opt_pct) sat closer to
# his real ownership than the calibrated field's own share did -- top-40 MAE
# 5.02 vs 5.89 (week 1), 5.57 vs 6.62 (week 2, the week NOT read to find it,
# rule research/cl_own_w2.py written first), 6.27 vs 8.29 (week 6): the public
# drafts like optimizer users. The field is the same sampler (the QB, the
# stack and bring-back rates, the cap-aware fill), steered so each player's
# ownership lands on 0.9 x his best-lineup share + 0.1 x the calibrated
# field's own (a casual tail: every player the public might still play keeps
# some; 0.1 scored best of 0-1 on weeks 1, 2 and 6 -- top-40 5.60 against
# 5.62 at 0, a sweep over weeks already read, so week 7 decides:
# research/cl_own_w7b.py). "softmax" is the calibrated field alone, the board
# before 2026-10-18.
FIELD_MODEL = "optimizer"
OPT_FIELD_ALPHA = 0.1
OPT_FIELD_N = 40000          # lineups a steering pass draws
OPT_FIELD_ITERS = 10
OPT_FIELD_DAMP = 0.8


def steer_field(draw, players, rng, beta, kappa, targets, n=OPT_FIELD_N, iters=OPT_FIELD_ITERS,
                damp=OPT_FIELD_DAMP):
    """Per-player pulls for `draw` (a FieldSampler over `players`) so its
    field owns each player at `targets` (percent, any slot): start from the
    calibrated pulls beta x (proj - kappa x salary/1000) and move each pull
    by damp x log(target / achieved) after every pass of `n` lineups. The
    sampler's structure (one QB, the stack and bring-back draws, the cap)
    caps what any pull can reach, so the trace of the MAE to the targets is
    returned beside the pulls and the board stamps it."""
    proj = np.asarray([float(p.get("proj") or 0.0) for p in players])
    sal = np.asarray([float(p["salary"]) for p in players])
    u = beta * (proj - kappa * sal / 1000.0)
    t = np.maximum(np.asarray(targets, dtype=np.float64), 0.0)
    eps = 0.01                          # a hundredth of a point keeps the log finite at zero
    trace = []
    for _ in range(max(0, int(iters))):
        idx = draw(int(n), rng, 1.0, 0.0, pulls=u)
        if not len(idx):
            break
        a = 100.0 * np.bincount(idx.ravel(), minlength=len(players)) / len(idx)
        trace.append(round(float(np.abs(a - t).mean()), 4))
        u = u + damp * (np.log(t + eps) - np.log(a + eps))
    return u, {"alpha": OPT_FIELD_ALPHA, "n": int(n), "iters": int(iters), "damp": float(damp),
               "mae_to_targets_by_pass": trace}

def _slate_day(slate):
    """The slate's first kickoff as its EASTERN calendar date ('YYYY-MM-DD'),
    or None when DraftKings gave none readable: the day whose NFL week the
    builders simulate (nfl_game_sim.current_week(day=)). Today's week was
    simulated for every slate, and week 8's main slate queued on 2026-10-24
    played week 7's games."""
    import datetime
    import clock
    ts = _iso_ts(slate.get("starts")) if isinstance(slate, dict) else None
    if ts is None:
        return None
    return datetime.datetime.fromtimestamp(ts, clock.ET).date().isoformat()


def _iso_ts(v):
    """DraftKings' start time as epoch seconds, or None. Lives in nfl_dfs now
    (the depth-chart gate's lock-relative roster allowance needs it too);
    pc_worker still reads it here."""
    import nfl_dfs
    return nfl_dfs.iso_ts(v)


def pool_sig_rich(csv_text):
    """Everything about a DraftKings pool that can change what a board MEANS:
    the stable id where DraftKings gives one, name, team, game, position, the
    roster slot (a showdown export lists every man twice, CPT and FLEX, so
    both prices are rows of their own), the salary and the reported status.

    `pool_sig` deliberately hashes playable names only, so that a price tweak
    never costs the PC an hour of classic rebuild. On showdown that tradeoff
    is wrong twice over. The build is twenty minutes, not sixty; and the price
    IS the board -- a captain's price decides which of ~480,000 lineups are
    affordable at all, and a late $200 punt appearing changes the legal
    universe without changing anybody's name. A board built on Thursday's
    prices was being served on Sunday as though nothing had moved.

    Every field here is one the CSV reader actually produces: hashing a key
    the parser never sets would look sensitive and be blind, which is the
    failure this function exists to end.
    """
    import hashlib
    import nfl_dfs
    import simulate
    rows = []
    for c in simulate.parse_dk_csv(csv_text):
        if not nfl_dfs._playable(c):
            continue
        rows.append("|".join(str(x) for x in (
            c.get("dk_id") or "",
            c.get("name") or "",
            c.get("team") or "",
            c.get("game") or "",
            (c.get("pos") or "").upper(),
            (c.get("roster_pos") or "").upper(),
            int(float(c.get("salary") or 0)),
            (c.get("status") or "").strip().upper(),
        )))
    return hashlib.sha1("\n".join(sorted(rows)).encode()).hexdigest()[:16]


def pool_sig(csv_text):
    """Who is in a DraftKings pool -- the playable names only, so a salary
    tweak never triggers an hour of the PC and a player dropped (OUT) does.
    The adapters stamp it on the board; pc_worker compares it."""
    import hashlib
    import nfl_dfs
    import simulate
    names = sorted(c["name"] for c in simulate.parse_dk_csv(csv_text) if nfl_dfs._playable(c))
    return hashlib.sha1("\n".join(names).encode()).hexdigest()[:16]


BAND_QS = (0.10, 0.50, 0.90)
BAND_BASIS = ("in-sample: the lineup was chosen on these same simulated worlds, so its band is optimistic for it "
              "(the owner's handoff 7.3 / 7.6); its own score in every world, never a sum of player percentiles")


class LineupBands(object):
    """Each listed lineup's OWN simulated DraftKings score over the worlds the board scored it on: p10, median, p90
    and mean of (its weights row) @ (the worlds' player scores), computed once a row and kept (the handoff's 7.3:
    "actual lineup-level prediction intervals, not individual-player percentile sums"). The lists and the portfolio
    were chosen on these very worlds, so the band is IN-SAMPLE and says so (BAND_BASIS). Only the rows a board
    shows are computed: one (P,) @ (P, N) product a row."""

    def __init__(self, W, X):
        self.W, self.X, self.cache = W, np.asarray(X), {}

    def __call__(self, i):
        i = int(i)
        if i not in self.cache:
            # in the worlds' own dtype: a float64 copy of a classic board's (P, 160,000) matrix is ~0.6 GB a row
            s = (np.asarray(self.W[i], dtype=self.X.dtype) @ self.X).astype(np.float64)
            q = np.quantile(s, BAND_QS)
            self.cache[i] = {"p10": round(float(q[0]), 1), "p50": round(float(q[1]), 1),
                             "p90": round(float(q[2]), 1), "mean": round(float(s.mean()), 1),
                             "worlds": int(s.shape[0]), "basis": BAND_BASIS}
        return dict(self.cache[i])


def lineup_matrix(idx, P, cpt_mult=None):
    """(rows, P) float32 weights from (rows, k) player indices."""
    W = np.zeros((len(idx), P), dtype=np.float32)
    ar = np.arange(len(idx))
    for k in range(idx.shape[1]):
        W[ar, idx[:, k]] = 1.0
    if cpt_mult is not None:
        W[ar, idx[:, 0]] = cpt_mult
    return W


def status_classes(names):
    """{name: in | q | out} from Sleeper's roster (the depth-chart source):
    OUT / IR / doubtful / not Active -> out, Questionable -> q, else in. The
    rebuild trigger compares these across builds: a projection drifting is
    not a reason to spend the PC's hour, a starter turning doubtful is."""
    import nfl_dfs
    recs, norm = nfl_dfs._depth_records()
    out = {}
    for nm in names:
        cls = "in"
        if norm is not None and recs:
            key = norm(nm or "")
            rec = recs.get(key) or recs.get(key.replace(" ", ""))
            if rec is not None:
                inj = (rec.get("injury") or "").upper()
                if (rec.get("status") or "Active") != "Active" or rec.get("active") is False \
                        or inj in nfl_dfs._INJ_OUT:
                    cls = "out"
                elif inj == "QUESTIONABLE":
                    cls = "q"
        out[nm] = cls
    return out


def status_sig(names, classes=None):
    """A stable digest of status_classes over `names` (sorted). `classes`: the
    classes a resumed build froze with its inputs (_BuildInputs), read instead
    of Sleeper's roster now."""
    import hashlib
    cls = status_classes(names) if classes is None else {nm: classes.get(nm, "in") for nm in names}
    body = "\n".join(f"{nm}:{cls[nm]}" for nm in sorted(cls))
    return hashlib.sha1(body.encode()).hexdigest()[:16], cls


def _slot_rows(lineups, pos):
    """Sorted player-index tuples -> (rows, 9) in CL_SLOTS order: the third
    back or fourth receiver takes FLEX."""
    out = np.full((len(lineups), 9), -1, dtype=np.int32)
    for r, L in enumerate(lineups):
        rb, wr = [], []
        for i in L:
            p = pos[i]
            if p == "QB":
                out[r, 0] = i
            elif p == "TE":
                out[r, 6] = i
            elif p == "DST":
                out[r, 8] = i
            elif p == "RB":
                rb.append(i)
            else:
                wr.append(i)
        for k, i in enumerate(rb[:2]):
            out[r, 1 + k] = i
        for k, i in enumerate(wr[:3]):
            out[r, 3 + k] = i
        extra = rb[2:] + wr[3:]
        if extra:
            out[r, 7] = extra[0]
    return out


def _solver_pool(X, pos, gen, keep=_CL_KEEP):
    """The players the optimal-lineup solver may use: per position, the top
    `keep` by 90th-percentile points over the GENERATION worlds only. The
    first cut ranked on every world, so the evaluation worlds had a say in
    which players could form a candidate even though the solver itself
    never saw them; candidate construction must see only generation-world
    outputs (Sleeper's projections, salaries, positions and the depth chart
    are pre-simulation inputs and fine)."""
    Xg = X[:, gen.start:gen.stop] if len(gen) else X[:, :0]
    out = []
    for p in _CL_POS:
        ids = [i for i in range(len(pos)) if pos[i] == p]
        if Xg.shape[1]:
            ids.sort(key=lambda i: -float(np.percentile(Xg[i], 90)))
        out += ids[:keep[p]]
    return np.asarray(sorted(out), dtype=np.int64)


# The steady candidates (the "best chance to win money" list). Every other
# candidate is built to WIN something: a world's hindsight-optimal lineup,
# or a draw from a generator tuned toward the public's tournament builds.
# The lineup most likely to finish above a cash line 20% of the way down the
# field is a different animal -- the one with the most points on average,
# not the most in its best world -- and nothing guaranteed it a place in the
# pool. These are the exact best lineups of the AVERAGE world and of worlds
# pulled most of the way back toward it (each generation world's deviation
# from the mean scaled by a lambda), so they spread around the projection
# optimum along the directions the worlds actually move. Generation worlds
# only, like every candidate (world_split).
#
# The solver knows the salary cap and the slots, not our rulebook, and the
# rule its optimum breaks is the stack: on a four-game synthetic slate
# (2026-10-16, three seeds) 69-85% of the unforced lineups failed
# classic_allowed, and on one seed the best survivor cashed LESS often than
# the rule-abiding draws (37.2% against 41.1%). So every column but the
# first forces a quarterback and one of his receivers or tight ends in (a
# large bonus on both, a large penalty on every other quarterback and on the
# defenses facing him); the pairs are the top quarterbacks by mean with
# their top three catchers, cycled through the shrunk worlds. Measured after
# the change: on five four-game seeds the best steady lineup out-cashed the
# best draw on every one, by 0.3 to 5.5 points (39-52% still fail the team
# cap or a defense facing one of our backs and are dropped by the filter);
# on an eight-game slate 81% pass and the best cashes 51.0% against the
# draws' 47.2% and the world-optimal lineups' 43.7%. Synthetic pools and
# fields: the ORDER is the claim, not those levels.
_SAFE_COLS = 480
_SAFE_LAMBDAS = (0.25, 0.4, 0.55)
_SAFE_QBS = 12
_SAFE_CATCHERS = 3
_SAFE_FORCE = 1000.0          # points: more than any lineup scores, so a forced pair always enters


def _safe_pairs(kp, pos, mu, fk):
    """The steady columns' (quarterback, catcher) pairs: the best _SAFE_QBS
    quarterbacks by mean and each one's best _SAFE_CATCHERS catchers. With
    the picker's forced men (`fk`, a mask over `kp`) the pairs agree with
    them: a forced quarterback's own pairs only, no pair whose quarterback
    a forced defense faces, and every pair fits beside them (`fits`)."""
    qbs = sorted((j for j in range(len(kp)) if pos[j] == "QB" and not kp[j].get("_field_only")),
                 key=lambda j: -mu[j])[:_SAFE_QBS]
    if fk.any():
        fq = [j for j in range(len(kp)) if fk[j] and pos[j] == "QB"]
        faced = {kp[j].get("opp") for j in range(len(kp)) if fk[j] and pos[j] == "DST"}
        qbs = fq or [q for q in qbs if kp[q].get("team") not in faced]
    held = {}
    for j in np.where(fk)[0]:
        held[pos[j]] = held.get(pos[j], 0) + 1

    def fits(q, c):
        """May the pair sit BESIDE the forced men in the solver's roster (one
        QB, one TE -- the FLEX takes a back or a receiver -- four receivers,
        three backs, six of the two)? At +F a tight-end pair beside a forced
        tight end held one of the two: 65 of 423 picked steady answers dropped
        the forced man on the guard's slate. With the forced men at 4F the
        solver drops the pair's catcher instead, so a pair that cannot sit
        beside them only spends its column repeating another answer; `fits`
        keeps a quarterback's columns on pairs that can be built (the guard
        pins it here: the 4F bonus hid it from every board-level check).
        Always true with nothing forced, so the plain columns are the old
        ones."""
        n = dict(held)
        for j in (q, c):
            if not fk[j]:
                n[pos[j]] = n.get(pos[j], 0) + 1
        g = n.get
        return (g("QB", 0) <= 1 and g("TE", 0) <= 1 and g("WR", 0) <= 4 and g("RB", 0) <= 3
                and g("RB", 0) + g("WR", 0) <= 6)
    pairs = []
    for q in qbs:
        mates = sorted((j for j in range(len(kp)) if pos[j] in ("WR", "TE")
                        and kp[j].get("team") == kp[q].get("team") and not kp[j].get("_field_only")
                        and fits(q, j)),
                       key=lambda j: -mu[j])[:_SAFE_CATCHERS]
        pairs += [(q, c) for c in mates]
    return pairs


def safe_lineups(X, players, keep, gen, n_cols=_SAFE_COLS, lambdas=_SAFE_LAMBDAS, forced=None):
    """Distinct sorted player-index tuples (indices into `players` and X's
    rows): the exact optimum of the generation worlds' mean, of the mean
    with each stacked pair forced in, and of mean + lambda (world - mean) for
    the first `n_cols` generation worlds with the pairs cycled. Rules beyond
    the stack and the defense are left to classic_allowed, which every
    candidate passes through.

    `forced` (the player picker's men, a mask over `players`; they must be in
    `keep`) carry 4 x _SAFE_FORCE in every column -- a forced field-only man
    without the field-only penalty -- and the pairs agree with them: a
    forced quarterback's own pairs only, no pair whose quarterback a forced
    defense faces, and every pair fits beside them by position (`fits`).
    The solver is exact and dropping a forced man costs more than any other
    way to make room, so the forced men are in every answer whenever the
    cap allows them."""
    if not len(gen) or not len(keep):
        return []
    keep = np.asarray(keep, dtype=np.int64)
    kp = [players[i] for i in keep]
    pos = [p["pos"] for p in kp]
    sal = np.asarray([int(p["salary"]) for p in kp])
    Xg = np.asarray(X[keep][:, gen.start:gen.stop], dtype=np.float64)
    mu = Xg.mean(axis=1)
    fk = np.asarray(forced, dtype=bool)[keep] if forced is not None else np.zeros(len(kp), dtype=bool)
    pairs = _safe_pairs(kp, pos, mu, fk)
    m = min(int(n_cols), Xg.shape[1])
    lam = np.asarray([lambdas[j % len(lambdas)] for j in range(m)], dtype=np.float64)
    base = [mu] + [mu] * len(pairs) + list((mu[:, None] + (Xg[:, :m] - mu[:, None]) * lam[None, :]).T)
    V = np.stack(base, axis=1)
    off = np.asarray([bool(p.get("_field_only")) for p in kp])
    V[off & ~fk, :] -= _SAFE_FORCE
    # four times a pair's bonus: a pair's catcher carries +F too, so at +F a forced man and the catcher tied
    # whenever the pair and the forced set overran the cap, and the solver dropped whichever freed more
    # (three dear forced non-quarterbacks: 153 of 360 picked steady answers dropped one, round-2 review);
    # at 4F dropping him costs more than dropping the catcher (F) or switching quarterbacks
    V[fk, :] += 4.0 * _SAFE_FORCE
    qb_rows = np.asarray([j for j in range(len(kp)) if pos[j] == "QB"], dtype=np.int64)
    for col in range(1, V.shape[1]):
        if not pairs:
            break
        q, c = pairs[(col - 1) % len(pairs)]
        V[qb_rows, col] -= _SAFE_FORCE
        V[q, col] += 2.0 * _SAFE_FORCE
        V[c, col] += _SAFE_FORCE
        for j in range(len(kp)):
            if pos[j] == "DST" and kp[j].get("opp") == kp[q].get("team"):
                V[j, col] -= _SAFE_FORCE
    L, _v = optimal_lineups(V.astype(np.float32), sal, pos, chunk=64)
    out, seen = [], set()
    for lu in L:
        if lu:
            t = tuple(sorted(int(keep[i]) for i in lu))
            if t not in seen:
                seen.add(t)
                out.append(t)
    return out


_GRAFT_SLOTS = {"QB": (0,), "RB": (1, 2, 7), "WR": (3, 4, 5, 7), "TE": (6,), "DST": (8,)}   # CL_SLOTS
# a picked classic board's candidate sources, in build_nfl_classic's concatenation order
_PICK_SOURCES = ("chalk", "steady", "hindsight", "second solve", "picked steady", "drawn")


def graft(idx, players, forced, cap=50000, excluded=None):
    """The player picker's candidates out of rows drawn without its forced men
    (classic_sample is frozen: research/cl_slot.py and cl_week2.py hash its
    source, so nothing can force a man INTO a draw). Each forced man is put
    into each row: a row already holding him keeps him where he is; one forced
    man takes every slot his position allows in turn (up to four variants);
    with several, each takes the slot whose player costs most among those no
    other forced man holds. A forced quarterback also brings his best-
    projected receiver over the dearest receiver slot no forced man holds
    when the row holds none of his (a row drawn round its own quarterback
    keeps that one's stack); never a man the owner `excluded` (a mask over
    `players`): forcing a quarterback and excluding his best receiver
    brought that receiver back into the grafted rows, none of them listable
    (round-2 review). Rows over the cap or holding a man twice -- scored as
    an eight-man lineup against nine-man fields -- are dropped."""
    fz = np.asarray(forced, dtype=bool)
    fidx = [int(i) for i in np.where(fz)[0]]
    if not fidx or not len(idx):
        return idx
    sal = np.asarray([int(p["salary"]) for p in players])
    idx = np.asarray(idx)
    if len(fidx) == 1:
        f = fidx[0]
        has = (idx == f).any(axis=1)
        parts = [idx[has]]
        for slot in _GRAFT_SLOTS[players[f]["pos"]]:
            v = idx[~has].copy()
            v[:, slot] = f
            parts.append(v)
        out = np.concatenate(parts, axis=0)
    else:
        out = idx.copy()
        for f in fidx:
            sl = np.asarray(_GRAFT_SLOTS[players[f]["pos"]])
            has = (out == f).any(axis=1)
            held = fz[out[:, sl]]
            cost = np.where(held, -1, sal[out[:, sl]])
            free = cost.max(axis=1) >= 0
            put = ~has & free
            r = np.where(put)[0]
            out[r, sl[np.argmax(cost[r], axis=1)]] = f
            out = out[has | put]
    for q in (i for i in fidx if players[i]["pos"] == "QB"):
        tm = players[q].get("team")
        mates = sorted((j for j, p in enumerate(players) if p.get("team") == tm and p["pos"] in ("WR", "TE")
                        and (fz[j] or not p.get("_field_only")) and not (excluded is not None and excluded[j])),
                       key=lambda j: -float(players[j].get("proj") or 0))
        if not mates:
            continue
        c = mates[0]
        rows_tm = np.asarray([players[j].get("team") == tm and players[j]["pos"] in ("WR", "TE") for j in range(len(players))])
        need = ~rows_tm[out[:, 3:8]].any(axis=1) & ~(out == c).any(axis=1)
        sl = np.asarray(_GRAFT_SLOTS[players[c]["pos"]])
        held = fz[out[:, sl]]
        cost = np.where(held, -1, sal[out[:, sl]])     # over the dearest incumbent: the fewest rows over the cap
        r = np.where(need & (~held).any(axis=1))[0]
        if len(r):
            v = out[r].copy()
            v[np.arange(len(r)), sl[np.argmax(cost[r], axis=1)]] = c
            out = np.concatenate([out, v], axis=0)
    srt = np.sort(out, axis=1)
    keep_rows = (srt[:, 1:] != srt[:, :-1]).all(axis=1) & (sal[out].sum(axis=1) <= cap)
    return out[keep_rows]


def distinct_rows(idx):
    """Rows of nine DIFFERENT players (a candidate holding a man twice is an
    eight-man lineup in lineup_matrix)."""
    srt = np.sort(np.asarray(idx), axis=1)
    return (srt[:, 1:] != srt[:, :-1]).all(axis=1)


# Fixed probe lineups: exact nine-man lineups evaluated against every
# completed board whether or not this build's candidates happened to hold
# them, as diagnostic passengers only -- they never enter candidate
# generation, filtering, calibration, ranking or the portfolio. The two the
# owner entered on 2026-09-10 are permanent for that slate so every
# simulator version is compared on identical lineups: a fresh build's
# 144,708 candidates did not contain either.
PROBES = {
    ("nfl", 151307): [
        ["Jared Goff", "Jahmyr Gibbs", "Travis Etienne Jr.", "Amon-Ra St. Brown", "Chris Olave",
         "Devaughn Vele", "Tyler Warren", "Tre Tucker", "Steelers"],
        ["Geno Smith", "Jonathan Taylor", "Derrick Henry", "Zay Flowers", "Garrett Wilson",
         "Josh Downs", "Tyler Warren", "Breece Hall", "Raiders"],
    ],
}


def _norm_name(s):
    s = str(s or "").lower().replace(".", "").replace("'", "")
    for suf in (" jr", " sr", " iii", " ii", " iv"):
        if s.endswith(suf):
            s = s[:-len(suf)]
    return " ".join(s.split())


def probe_index(names, players):
    """(indices in slot order, missing names) for one probe against a pool:
    by normalised name, a defense by nickname or abbreviation."""
    by = {}
    for i, p in enumerate(players):
        by.setdefault(_norm_name(p.get("name")), []).append(i)
    out, missing = [], []
    for nm in names:
        c = by.get(_norm_name(nm)) or []
        if not c:
            key = _norm_name(nm)
            c = [i for i, p in enumerate(players) if p.get("pos") == "DST"
                 and (key in _norm_name(p.get("name")) or _norm_name(p.get("team")) == key)]
        if not c:
            missing.append(nm)
        else:
            out.append(int(c[0]))
    if missing or len(out) != 9 or len(set(out)) != 9:
        return None, missing or ["not nine distinct players"]
    return out, []


def probe_rows(probes, ents, Wf, wf, Xe, grids, contests, res, allowed, f_count, M, chunk=500):
    """Per contest, one row per probe: legality, salary, projection, the
    score distribution on the evaluation worlds, the tail metrics, the
    experimental first-place figures and the probe's rank among the
    evaluated candidates. Read-only over everything the build computed."""
    P = len(ents)
    pos = [e["pos"] for e in ents]
    out = {str(c["id"]): [] for c in contests}
    if not probes:
        return out
    rows, meta = [], []
    for names in probes:
        ix, missing = probe_index(names, ents)
        if ix is None:
            meta.append({"names": list(names), "available": False, "missing": missing})
            continue
        try:
            slot = _slot_rows([tuple(sorted(ix))], pos)[0]
        except Exception as e:                       # a shape the slots cannot hold
            errlog.note("TOURN-probe-shape", e)
            meta.append({"names": list(names), "available": False, "missing": ["roster shape"]})
            continue
        if (slot < 0).any():
            meta.append({"names": list(names), "available": False, "missing": ["roster shape"]})
            continue
        rows.append(slot)
        meta.append({"names": list(names), "available": True, "idx": slot})
    if not rows:
        for cid in out:
            out[cid] = [dict(m) for m in meta]
        return out
    idx_p = np.asarray(rows, dtype=np.int64)
    Wp = lineup_matrix(idx_p, P)
    resp, _o, _n = run_vs_field(Wp, Wf, wf, Xe, grids, chunk=chunk)
    legal = classic_allowed(idx_p, ents)
    legal4 = classic_allowed(idx_p, ents, max_per_game=4)
    keys_p = [tuple(r.tolist()) for r in np.sort(idx_p, axis=1)]
    ok = np.where(allowed)[0]
    S = np.stack([Xe[r].sum(axis=0) for r in idx_p])          # (probes, evaluation worlds)
    for gi, c in enumerate(contests):
        r, rp = res[gi], resp[gi]
        C = contest_capacity(c)
        fee = float(c.get("entry_fee") or 1.0)
        rows_out = []
        j = 0
        for m in meta:
            if not m["available"]:
                rows_out.append({k: v for k, v in m.items() if k != "idx"})
                continue
            copies = float(C * f_count.get(keys_p[j], 0) / M) if M else 0.0

            def rank(v_all, v):
                return int((v_all[ok] > v).sum()) + 1 if len(ok) else None
            q = np.quantile(S[j], [0.1, 0.5, 0.9, 0.95, 0.99])
            lineup = [{"slot": CL_SLOTS[k], "name": ents[idx_p[j, k]]["name"], "pos": ents[idx_p[j, k]]["pos"],
                       "team": ents[idx_p[j, k]]["team"], "salary": ents[idx_p[j, k]]["salary"],
                       "depth": ents[idx_p[j, k]].get("depth"), "proj": ents[idx_p[j, k]]["proj"]} for k in range(9)]
            rows_out.append({
                "names": m["names"], "available": True, "lineup": lineup,
                "legal": bool(legal[j]), "legal_under_cap4": bool(legal4[j]),
                "salary": int(sum(p["salary"] for p in lineup)),
                "proj": round(float(sum(p["proj"] for p in lineup)), 1),
                "mean": round(float(S[j].mean()), 1), "median": round(float(q[1]), 1),
                "p10": round(float(q[0]), 1), "p90": round(float(q[2]), 1),
                "p95": round(float(q[3]), 1), "p99": round(float(q[4]), 1),
                "top1_pct": round(100.0 * float(rp["top1"][j]), 2),
                "top01_pct": round(100.0 * float(rp["top01"][j]), 3),
                "cash_pct": round(100.0 * float(rp["cash"][j]), 1),
                "win_pct": round(100.0 * float(rp["win_sole"][j]), 4),
                "win_any_pct": round(100.0 * float(rp["win"][j]), 4),
                "ev": round(float(rp["ev"][j]), 2), "ev_notie": round(float(rp["ev_notie"][j]), 2),
                "roi_pct": round(100.0 * (float(rp["ev"][j]) - fee) / fee, 1),
                "expected_copies": round(copies, 1),
                "rank": {"top1": rank(r["top1"], float(rp["top1"][j])),
                         "top01": rank(r["top01"], float(rp["top01"][j])),
                         "win": rank(r["win_sole"], float(rp["win_sole"][j])),
                         "of": int(len(ok))},
            })
            j += 1
        out[str(c["id"])] = rows_out
    return out


def world_split(n_worlds, opt_worlds):
    """(generation, evaluation) world ranges, disjoint: the first `opt_worlds`
    worlds -- at most a third of them -- find the hindsight-optimal
    candidates, and only the rest score every candidate. A lineup chosen
    because it won world j must not be paid for world j: with the two sets
    overlapping (the first build) optimal-world lineups' first-place rate
    read 1.9x their holdout rate while top 1% and top 0.1% did not move
    (measured 2026-09-10, 4,000 generation worlds of 20,000). 60,000 worlds
    at 20,000 requested: 20,000 generate, 40,000 evaluate."""
    n = max(0, int(n_worlds))
    gen = max(0, min(int(opt_worlds), n // 3))
    return range(0, gen), range(gen, n)


def inputs_stamp(week, preseason=False):
    """What the weekly lines' adjustments did on this build (nfl_dfs_sim
    .week_stamp: the recent-usage update and the WR/RB matchup hook), for the
    board's `inputs`. A separate field from `simulator`, which names the rule;
    never raises -- a stamp must not cost a 45-minute build."""
    try:
        import nfl_dfs_sim
        return nfl_dfs_sim.week_stamp(week, preseason)
    except Exception as e:
        errlog.note("TOURN-inputs", e)
        return None


def simulator_stamp(model, n, seed=None, preseason=False, discrete=False):
    """The stamp of whichever game simulator made a board's worlds."""
    import nfl_dfs_sim
    if model == "constrained":
        import nfl_dfs_csim
        return nfl_dfs_csim.sim_stamp(n=n, seed=seed, preseason=preseason)
    if model == "engine":
        import nfl_dfs_engine
        return nfl_dfs_engine.sim_stamp(n=n, seed=seed)
    return nfl_dfs_sim.sim_stamp(n=n, preseason=preseason, discrete=discrete)


def board_model(model=None, preseason=False):
    """The simulator a board is built on: the caller's, else BOARD_MODEL; the
    preseason is always legacy (no other model has exhibition projections)."""
    if preseason:
        return "legacy"
    return model or BOARD_MODEL


def _has_arr(sim):
    """Whether a pool entry carries worlds -- a list, or a compact pool's float32 row (whose truth value
    `if sim.get("arr")` cannot read)."""
    a = sim.get("arr")
    return a is not None and len(a) > 0


def _workers(workers=None):
    """Processes to play an engine board's worlds on: every core the PC has."""
    import os
    if not workers:
        # "workers" in vigil-pc.cfg (pc_worker._apply_limits): the owner's cap on the processes a build may take
        try:
            workers = int(os.environ.get("VIGIL_TOURNEY_WORKERS") or 0)
        except ValueError:
            workers = 0
    return max(1, int(workers or os.cpu_count() or 1))


def _engine_report(model, week, teams, seed):
    """The engine build's per-game anchor record (targets, landing, the deep
    engine's own expectation, box means), or None for the other models."""
    if model != "engine":
        return None
    import nfl_dfs_sim
    want = tuple(sorted(str(t).upper() for t in (teams or ()) if t)) or None
    for (s_, w_, t_, sd_), rep in sorted(nfl_dfs_sim.engine_reports.items(), key=lambda kv: str(kv[0]), reverse=True):
        if w_ == week and t_ == want and sd_ == seed:
            return rep
    return None


def _ck_memo(name, parts, fn):
    """fn()'s answer, kept in the running build's checkpoint under a hash of
    `parts` (everything fn reads); plain fn() where there is no checkpoint."""
    b = _CKPT[0]
    if b is None:
        return fn()
    try:
        memo_sig = build_ckpt.sig(name, *parts)
    except Exception as e:
        errlog.note("CKPT-sig", e)
        return fn()
    return b.memo(name, memo_sig, fn)


def _digest(x):
    """sha256 prefix of plain data, the same for equal data in any dict order (pool_cache's canonical form)."""
    import hashlib
    import pool_cache
    return hashlib.sha256(pool_cache._canon(x).encode()).hexdigest()[:16]


def input_digests(snap):
    """{component: sha256 prefix} of a build's inputs (the frozen form, _BuildInputs.snap, or
    research/profile_probe.py's live read in the same shape): which of them moved between two builds.
    The slate's CSV and the rest of the slate apart (the lobby's `entries` move all day)."""
    out = {}
    if not isinstance(snap, dict):
        return out
    sl = snap.get("slate")
    if isinstance(sl, dict):
        out["slate_csv"] = _digest(sl.get("csv"))
        out["slate_rest"] = _digest({k: v for k, v in sl.items() if k != "csv"})
    for k in ("details", "week"):
        if k in snap:
            out[k] = _digest(snap[k])
    # a clock inside a stamp is not an input: the weekly stamp's build time, the roster's age at reading
    unclock = lambda d, ks: {k: v for k, v in d.items() if k not in ks} if isinstance(d, dict) else d
    for k in ("games", "profiles", "drive", "weight", "dst", "kickers", "week_stamp", "worlds_key"):
        if k in (snap.get("pool") or {}):
            out[k] = _digest(unclock(snap["pool"][k], ("built_ts",)) if k == "week_stamp" else snap["pool"][k])
    dep = snap.get("depth") or {}
    for k in ("kept", "dx", "status", "roster"):
        if k in dep:
            out[f"depth_{k}"] = _digest(unclock(dep[k], ("age_s", "seconds_to_lock")) if k == "roster" else dep[k])
    return out


def games_fields(games):
    """{player field: {team|pos|name: sha prefix}} over Sleeper's games, for the probe's report of WHICH
    player fields moved (proj_pts, means, recon, ...) and for how many players."""
    out = {}
    for g in (games or {}).values():
        for pl in g.get("players") or []:
            who = f"{pl.get('team')}|{pl.get('pos')}|{pl.get('name')}"
            for k, v in pl.items():
                out.setdefault(str(k), {})[who] = _digest(v)[:10]
    return out


class _BuildInputs:
    """A checkpointed build's live reads, frozen under its REQUEST key
    (build_ckpt.inputs_save / inputs_load; the PC only, engine boards on the worlds cache --
    the one configuration whose worlds a restart can read back). The owner's
    two operations, 2026-11-27, named as he named them:

      Resume existing build (build_ckpt.RESUME): frozen inputs exist for this
        request and build_ckpt.inputs_usable passes them -- every live read
        below returns the frozen value, so the worlds key, the pool, the
        depth gate and the build key are the interrupted build's and every
        stage it finished is read back;
      Start fresh build (build_ckpt.FRESH): anything else -- no frozen
        inputs, past the cap, the slate locked, frozen before the inactives,
        unreadable, or the pre-lock rebuild (fresh_inputs) -- and the reads
        are live and frozen as they happen.

    A resume is all of them or none: if the frozen worlds cannot be read back
    (nfl_dfs_sim.PinMiss) the build starts again, fresh (CKPT-inputs)."""

    def __init__(self, rkey, snap, pinned, why, t0):
        self.key, self.snap, self.pinned, self.why, self.t0 = rkey, snap, pinned, why, t0
        self.active = True               # False once the build turns out not to be resumable at all
        self.frozen = pinned             # this build's inputs are on disk (a restart can resume them)
        self.pool = snap.get("pool") if pinned else {}

    @classmethod
    def open(cls, kind, parts, fresh=False, note=None):
        """The request's frozen inputs to resume on, or a fresh set to freeze; None where checkpoints are off."""
        if not build_ckpt.enabled():
            return None
        try:
            rkey = build_ckpt.request_key(kind, *parts)
            now = time.time()
            snap, why = (None, None) if fresh else build_ckpt.inputs_load(rkey)
            ok, why2 = build_ckpt.inputs_usable(snap, now, fresh=fresh)
            if ok:
                return cls(rkey, snap, True, None, now)
            # stale or refused frozen inputs go: a fresh build freezes its own under the same key
            build_ckpt.inputs_drop(rkey)
            return cls(rkey, {"v": build_ckpt.INPUTS_VERSION, "key": rkey, "kind": kind, "as_of": now},
                       False, note or why or why2, now)
        except Exception as e:
            errlog.note("CKPT-inputs", e)
            return None

    @property
    def operation(self):
        return build_ckpt.RESUME if self.pinned else build_ckpt.FRESH

    def read(self, name, fn):
        """The frozen `name` on a resumed build, else fn() (frozen as read)."""
        if self.pinned and self.active:
            return self.snap[name]
        v = fn()
        if self.active:
            self.snap[name] = v
        return v

    def pool_kwargs(self):
        if not self.active:
            return {}
        if self.pinned:
            return {"pin": self.snap["pool"]}
        return {"pin": self.pool, "on_pin": self._pool_frozen}

    def _pool_frozen(self, pool):
        # called by player_pool before a game is played: the first save, so a
        # generation interrupted mid-slate resumes on these inputs too
        try:
            self.snap["pool"] = pool
            sl = self.snap.get("slate")
            self.snap["lock_ts"] = _iso_ts(sl.get("starts")) if isinstance(sl, dict) else None
            self.save()
        except Exception as e:
            errlog.note("CKPT-inputs", e)

    def after_pool(self):
        """Called once the pool is in hand: a fresh build whose worlds were not filed under a key (another
        model, the context failed) cannot be resumed, and the build goes on exactly as without checkpoints."""
        if self.active and not self.pinned and not (self.pool or {}).get("worlds_key"):
            self.active, self.frozen = False, False
            self.why = (self.why or "") + ("; " if self.why else "") + \
                "nothing frozen: these worlds are not filed under a worlds cache key, so a restart could not read them"

    def abandon(self, why):
        self.active, self.frozen = False, False
        self.why = why

    def save(self):
        if self.active:
            self.frozen = bool(build_ckpt.inputs_save(self.key, self.snap)) or self.frozen

    # the depth gate: its answer as indices into the pre-gate players, so a resume rebuilds the same dicts
    def depth(self, ents_pre):
        d = self.snap.get("depth") if (self.pinned and self.active) else None
        if not d:
            return None
        kept = []
        for i, has, tag in d["kept"]:
            e = ents_pre[int(i)]
            if has:
                e["depth"] = tag
            kept.append(e)
        return kept, [dict(x) for x in d["dx"]]

    def freeze_depth(self, ents_pre, kept, dx, stl, roster, status):
        if not self.active:
            return
        at = {id(e): i for i, e in enumerate(ents_pre)}
        if any(id(e) not in at for e in kept):
            return                        # the gate copied its players: nothing to index, the gate runs again
        self.snap["depth"] = {"kept": [(at[id(e)], "depth" in e, e.get("depth")) for e in kept],
                              "dx": [dict(x) for x in dx], "seconds_to_lock": stl, "roster": roster,
                              "status": status}
        self.save()

    def frozen_value(self, key):
        return (self.snap.get("depth") or {}).get(key) if self.active else None

    def stamp(self):
        as_of = self.snap.get("as_of")
        return {"operation": self.operation, "pinned": bool(self.pinned and self.active), "key": self.key,
                "as_of": as_of, "age_s": round(self.t0 - float(as_of), 1) if (self.pinned and as_of) else 0.0,
                "why": self.why, "frozen": bool(self.frozen and self.active),
                "digests": input_digests(self.snap) if self.active else {}}


def _live(inp, name, fn):
    """fn() -- a live read -- or, on a resumed build, the value it froze (_BuildInputs)."""
    if inp is None:
        return fn()
    return inp.read(name, fn)


def _ckpt_zero(X):
    """X with every -0.0 made +0.0, where checkpoints are on (the PC); X untouched elsewhere. The worlds
    cache files int32 hundredths, which have no -0.0 (pool_cache.encode: -0.0 round-trips as equal), so a
    pool read back from the cache differs from the pool just generated in memory in the SIGN BITS of its
    zeros -- the engine's arrays hold them (43,820 of 20M scores, research/hp_memory_exact.py) -- and every
    checkpoint key hashes X byte for byte: a build started on generated worlds and resumed on cached ones
    named two builds and resumed nothing past the worlds (found 2026-11-27 by RI2). No sum, bucket,
    comparison or sort can tell the two zeros apart, so no board figure moves."""
    if build_ckpt.enabled():
        np.add(X, np.float32(0.0), out=X)
    return X


def _inputs_on(model, preseason):
    """Whether this build's inputs can be frozen: checkpoints on (the PC) and an engine board on the worlds
    cache -- the only worlds a restart can read back."""
    if not build_ckpt.enabled() or board_model(model, preseason) != "engine":
        return False
    import pool_cache
    return pool_cache.enabled()


def build_nfl_classic(dg, min_pool=1_000_000, contest_ids=None, n_sims=60000, n_worlds=None,
                      opt_worlds=20000, field_n=300000, cand_n=150000, cal_n=20000, chunk=500,
                      week=None, preseason=False, top=40, k_port=20, candidates=1200,
                      seed=None, log=print, probes=None, model=None, workers=None, pick=None,
                      fresh_inputs=False, _inputs_note=None, eligibility=None):
    """The tournament for a DraftKings classic slate, against every contest
    on it whose pool clears `min_pool` (or `contest_ids`). Returns the
    artifact the tab serves, or None when the slate, the contests or the
    pool cannot be read. `model` names the game simulator (nfl_dfs_sim
    .MODELS); None is BOARD_MODEL, and a board says which in its stamp and
    its `model` field. `seed` seeds the field, the candidate draws and, under
    the constrained and engine models, the worlds themselves.

    `pick` (nfl_dfs.pick_parse: the owner's Build with the player picker)
    binds OUR candidates only. The first solve, the field, opt_pct and the
    chalk are the unpicked board's exactly -- a solve biased toward the forced
    men would move the field's ownership targets -- and the candidates come
    from a SECOND solve over the picked pool, the safe columns with the forced
    men in, and the draws with the excluded masked out and the forced grafted
    in (graft). Every listed and portfolio lineup holds every forced man and
    no excluded one.

    On the PC (build_ckpt on) every live read is frozen under the request
    (_BuildInputs): a restart of the same request "Resume existing build"s on
    the inputs the interrupted build read; `fresh_inputs` (the 85-40-minute
    pre-lock rebuild, pc_worker) always "Start fresh build"s on current
    information. With checkpoints off nothing here differs from before."""
    _args = dict(locals())
    if np is None:
        raise RuntimeError("numpy is required for the tournament")
    import dfs_portfolio
    import dk
    import nfl_dfs
    import nfl_dfs_sim
    import simulate
    # An unseeded build's entropy is drawn HERE and stamped on the board (the handoff's 7.1: "Seeds"): the same draws
    # as default_rng(None), and default_rng(<that entropy>) on the same worlds redraws the field and the candidates.
    rng_entropy = int(np.random.SeedSequence().entropy) if seed is None else None
    rng = np.random.default_rng(seed if seed is not None else rng_entropy)
    t0 = time.time()
    _REFUSAL[0] = ""
    _CKPT[0] = None
    inp = _BuildInputs.open("classic", (
        int(dg), float(min_pool), [int(c) for c in contest_ids] if contest_ids else None, int(n_sims),
        n_worlds, int(opt_worlds), int(field_n), int(cand_n), int(cal_n), int(chunk), week, bool(preseason), int(top),
        int(k_port), int(candidates), seed, model, pick), fresh=fresh_inputs, note=_inputs_note) \
        if _inputs_on(model, preseason) else None
    if inp is not None:
        log(f"[tourney] classic {dg}: {inp.operation} -- "
            + (f"inputs frozen {inp.t0 - float(inp.snap['as_of']):.0f}s ago" if inp.pinned else (inp.why or ""))
            + f" (request {inp.key})")
    slate = _live(inp, "slate", lambda: dk.slate_for("nfl", draft_group_id=int(dg)))
    if not slate:
        return _refuse("DraftKings has no player pool posted for this slate")
    rows = slate.get("contests") or []
    if contest_ids:
        want = [int(c) for c in contest_ids]
    else:
        want = [int(c["id"]) for c in rows if float(c.get("prize_pool") or 0) >= float(min_pool)]
    contests = _contests_with_capacity(_live(inp, "details", lambda: [dk.contest_detail(cid) for cid in want[:6]]))
    if not contests:
        return _refuse(f"no contest of ${float(min_pool):,.0f}+ with a payout table and a field size")
    contests.sort(key=lambda c: -float(c.get("prize_pool") or 0))
    pk = None
    if pick:
        pk, why = nfl_dfs.pick_resolve(pick, simulate.parse_dk_csv(slate["csv"]), "classic", board=True)
        if why:
            return _refuse(f"player picker: {why}")
    csv_players = [c for c in simulate.parse_dk_csv(slate["csv"]) if nfl_dfs._playable(c)]
    if week is None and inp is not None and inp.pinned:
        week, preseason = inp.snap["week"]
    if week is None:
        try:
            import nfl_game_sim
            import nfl_preseason
            preseason = nfl_preseason.is_preseason()
            week = nfl_game_sim.current_week(preseason, day=_slate_day(slate))
        except Exception as e:
            errlog.note("TOURN-week", e)
            week = 1
    model = board_model(model, preseason)
    if inp is not None:
        inp.snap["week"] = (week, preseason)
        if model != "engine":
            inp.abandon("nothing frozen: a preseason board is on the legacy worlds, which are never filed")
    log(f"[tourney] classic {dg}: {len(csv_players)} players, {len(contests)} contest(s) "
        f"{', '.join(c['name'][:40] for c in contests)}; simulating week {week} x {n_sims:,} ({model})...")
    # Only the slate's own games. The whole week used to be simulated -- 14
    # games at 60,000 worlds for a 10-game main slate on 2026-10-16, Thursday's
    # finished game and the London, Sunday- and Monday-night games included --
    # which is 40% more of the build's first stage for nothing on the board.
    slate_teams = {str(c.get("team") or "").upper() for c in csv_players if c.get("team")}
    # compact: each player's worlds as the float32 row X holds, never a list of floats (nfl_dfs_sim;
    # ~32 bytes a score against 4 -- ~10 GB of a 550-player slate at the deep profile's 550,000 worlds)
    try:
        pool = nfl_dfs_sim.player_pool(week, n=int(n_sims), preseason=preseason, model=model, seed=seed,
                                       teams=slate_teams, workers=_workers(workers), compact=True,
                                       **(inp.pool_kwargs() if inp is not None else {})) or {}
    except nfl_dfs_sim.PinMiss as e:
        # never half-old, half-new: the frozen worlds are gone, so the whole build starts again on current inputs
        errlog.note("CKPT-inputs", e)
        log(f"[tourney] classic {dg}: the frozen inputs cannot be resumed ({e}); starting fresh")
        return build_nfl_classic(**dict(_args, fresh_inputs=True, _inputs_note=f"{build_ckpt.RESUME} refused: {e}"))
    if inp is not None:
        inp.after_pool()
    pinmode = inp is not None and inp.active
    if not pool:
        return _refuse(f"no week-{week} projections for this slate's teams yet")
    nidx, norm = nfl_dfs._norm_index(pool)
    ents, excluded = [], []
    for c in csv_players:
        pos = (c.get("pos") or "").upper().split("/")[0]
        if pos not in _CL_POS:
            continue
        sim = nfl_dfs._pool_match(pool, c["name"], pos, c.get("team"), nidx, norm)
        if not (sim and _has_arr(sim)):
            excluded.append({"name": c["name"], "pos": pos, "team": c.get("team"),
                             "why": "no projection this week"})
            continue
        ents.append({"name": c["name"], "pos": pos, "team": c.get("team"),
                     "opp": nfl_dfs._opp_of(c.get("team"), c.get("game")),
                     "game": nfl_dfs.game_key(c.get("game")),
                     "salary": int(c["salary"]), "proj": round(float(sim["proj"]), 1),
                     "ceiling": sim.get("ceiling"), "floor": sim.get("floor"), "arr": sim["arr"],
                     "rec_tgt": float(sim.get("rec_tgt") or 0.0)})
    by_name = {e["name"]: e for e in ents}
    got = inp.depth(ents) if pinmode else None
    if got is not None:
        ents, dx = got                    # the interrupted build's gate, on the roster it read
    else:
        ents_pre = list(ents)
        try:
            stl = nfl_dfs.seconds_to_lock(slate.get("starts") if isinstance(slate, dict) else None)
            ents, dx = nfl_dfs._apply_depth(ents, preseason, stl)
        except nfl_dfs.RosterUnavailable:
            # ledgered as NFLD-roster; no board with the gate off
            return _refuse("the depth-chart gate's roster lookup is unavailable (NFLD-roster)")
        if pinmode:
            # the gate's answer, the roster state it used and every pool player's status class, frozen
            # together: the board's status stamp is what the build was made on, not a later read
            try:
                st_all = status_classes(sorted({e["name"] for e in ents_pre}))
            except Exception as e:
                errlog.note("TOURN-status", e)
                st_all = None
            inp.freeze_depth(ents_pre, ents, dx, stl, nfl_dfs.roster_state(), st_all)
    extra = []
    for d in dx:
        e = by_name.get(d["name"])
        if e is not None and "depth chart" in (d.get("why") or "") \
                and (e.get("proj") or 0) >= _FIELD_EXTRA_MIN_PROJ:
            e["_field_only"] = True
            e["depth"] = (d["why"].split(" ") or [""])[0]
            extra.append(e)
    extra.sort(key=lambda e: -e["proj"])
    extra = extra[:_CL_FIELD_KEEP]
    field_only = {e["name"] for e in extra}
    for d in dx:
        d["field"] = d["name"] in field_only
    excluded += dx
    elig_stamp = _apply_eligibility(eligibility, ents, extra, dx, week, preseason)
    ents = ents + extra
    pk_waived = []
    if pk:
        at = {e["name"]: e for e in ents}
        for nm in sorted(pk.force):
            e = at.get(nm)
            why = next((d.get("why") for d in excluded if d["name"] == nm), None) or "not in this slate's pool"
            if e is not None:
                if e.get("_field_only"):
                    if "by depth chart" not in why:
                        # the sheet's rule (nfl_dfs._pk_restore): only the depth chart's RANK is waived; a man
                        # gated off the depth chart (practice squad, inactive) would make every lineup a dead one
                        return _refuse(f"player picker: {nm} cannot be forced: {why}")
                    pk_waived.append(f"the depth chart for {nm} ({e.get('depth')}): in your lineups; the field "
                                     f"plays him too")
                continue
            if why == "no projection this week":
                return _refuse(f"player picker: no projection this week for {nm}, so he cannot be forced")
            if "by depth chart" in why and nm in by_name:
                # D3: adding a row to the field's pool changes the field even masked out
                return _refuse(f"player picker: {nm} is outside the pool this board simulates ({why}): the field "
                               f"keeps the {_CL_FIELD_KEEP} best depth-gated players projected "
                               f"{_FIELD_EXTRA_MIN_PROJ:g}+, and he is projected {by_name[nm]['proj']}")
            return _refuse(f"player picker: {nm} cannot be forced: {why}")
    have = {p: sum(1 for e in ents if e["pos"] == p and not e.get("_field_only")) for p in _CL_POS}
    if have["QB"] < 2 or have["RB"] < 4 or have["WR"] < 6 or have["TE"] < 2 or have["DST"] < 2:
        return _refuse(f"too few players with a week-{week} projection: QB {have['QB']}, RB {have['RB']}, "
                       f"WR {have['WR']}, TE {have['TE']}, DST {have['DST']} (2/4/6/2/2 needed)")
    P = len(ents)
    N = min(len(e["arr"]) for e in ents)
    if n_worlds:
        N = min(N, int(n_worlds))
    X = _ckpt_zero(np.asarray([e["arr"][:N] for e in ents], dtype=np.float32))
    # X holds every world from here: the pool's own rows are let go (nothing below reads `arr`), so the
    # build carries one copy of the worlds, not two -- a compact pool the PC's disk cache holds is kept
    # nowhere else in this process (nfl_dfs_sim.player_pool)
    for e in ents:
        e.pop("arr", None)
    del pool, sim, nidx, norm
    sal = np.asarray([e["salary"] for e in ents])
    pos = [e["pos"] for e in ents]
    fo = np.asarray([bool(e.get("_field_only")) for e in ents])
    forced_m = np.asarray([bool(pk) and e["name"] in pk.force for e in ents])
    excl_m = np.asarray([bool(pk) and e["name"] in pk.exclude for e in ents])
    # Resumable on the PC (build_ckpt; None wherever VIGIL_CKPT_DIR is unset,
    # and then nothing below differs from the build before 2026-11-26). The
    # key is this build's worlds and pool; an unseeded build takes its
    # generator's entropy from the checkpoint, so a restart redraws the same
    # field and candidates and the scoring pass finds its ranges. Nothing has
    # drawn from `rng` yet.
    ck_b = build_ckpt.open_build(
        "classic", int(dg), [int(c["id"]) for c in contests], int(n_sims), int(N), int(opt_worlds), int(field_n),
        int(cand_n), int(cal_n), int(candidates), int(k_port), seed, model,
        (sorted(pk.force), sorted(pk.exclude)) if pk else None,
        [(e["name"], e["pos"], e["team"], e["salary"], e["proj"], bool(e.get("_field_only"))) for e in ents], X)
    if ck_b is not None and seed is None:
        rng = np.random.default_rng(ck_b.rng_entropy())
        # the entropy the board stamps is the generator's own (one call: rng_entropy() notes "resumed" when it
        # finds the file, so a second call would mislabel a fresh build)
        rng_entropy = int(rng.bit_generator.seed_seq.entropy)
    _CKPT[0] = ck_b
    if ck_b is not None:
        log(f"[tourney] classic {dg}: checkpoint {ck_b.key} ({'new' if ck_b.fresh else 'found'})")
    t1 = time.time()
    log(f"[tourney] classic {dg}: pool {P} players ({len(extra)} field-only) x {N:,} worlds "
        f"({t1 - t0:.0f}s); the best lineup of each of {min(N, opt_worlds):,} worlds...")
    # --- the hindsight-optimal lineup of every world (a pruned pool) ---
    gen, ev = world_split(N, opt_worlds)
    keep = _solver_pool(X, pos, gen)
    n_opt = len(gen)
    every = max(1, (n_opt // 4 // 64) * 64)
    opt_L, opt_v = _ck_memo("optimal", (X, keep, (gen.start, gen.stop), sal, pos), lambda: optimal_lineups(
        X[keep][:, gen.start:gen.stop], sal[keep], [pos[i] for i in keep], chunk=64, workers=_workers(workers),
        progress=lambda done, n, dt: log(f"[tourney]   {done:,}/{n:,} worlds solved, {dt:.0f}s")
        if done % every == 0 or done == n else None))
    opt_L = [tuple(int(keep[i]) for i in L) for L in opt_L]
    opt_count = {}
    for L in opt_L:
        if L:
            opt_count[L] = opt_count.get(L, 0) + 1
    opt_player = np.zeros(P, dtype=np.int64)
    for L, k in opt_count.items():
        for i in L:
            opt_player[i] += k
    t2 = time.time()
    log(f"[tourney] classic {dg}: {len(opt_count):,} distinct optimal lineups over {n_opt:,} worlds "
        f"({t2 - t1:.0f}s); calibrating the field...")
    # --- the field --- (every draw of it, and the candidates', on every core)
    draw = FieldSampler(ents, _workers(workers))
    try:
        beta, kappa, max_own, mean_sal, coll, top_share = calibrate_field(ents, rng, n=int(cal_n), sample=draw)
        # the optimizer field: the calibrated pulls steered onto the targets
        pulls, steer, casual_pct, fb, fk = None, None, None, beta, kappa
        if FIELD_MODEL == "optimizer" and n_opt:
            casual_idx = draw(OPT_FIELD_N, rng, beta, kappa)
            casual_pct = 100.0 * np.bincount(casual_idx.ravel(), minlength=P) / max(1, len(casual_idx))
            own_targets = ((1.0 - OPT_FIELD_ALPHA) * 100.0 * opt_player / n_opt + OPT_FIELD_ALPHA * casual_pct)
            u_f, steer = steer_field(draw, ents, rng, beta, kappa, own_targets)
            pulls, fb, fk = u_f, 1.0, 0.0
        rep_f = {}
        idx_f = draw(int(field_n), rng, fb, fk, report=rep_f, pulls=pulls)
        check_completion(rep_f, "field")
        M = len(idx_f)
        Wf = lineup_matrix(idx_f, P)
        wf = np.full(M, 1.0 / M)
        field_pct = 100.0 * Wf.mean(axis=0)
        if steer is not None:
            # the receipts describe the field the board scores against, not the casual pulls'
            steer["mae_to_targets_final"] = round(float(np.abs(field_pct - own_targets).mean()), 4)
            max_own, mean_sal = float(field_pct.max()) / 100.0, float(sal[idx_f].sum(axis=1).mean())
            coll, top_share = _collision(idx_f), _dup_share(idx_f)
        rows_f = np.sort(idx_f, axis=1)
        _uf, first_f, counts_f = np.unique(rows_f, axis=0, return_index=True, return_counts=True)
        f_count = {tuple(rows_f[i].tolist()): int(k) for i, k in zip(first_f, counts_f)}
        achieved = field_stats(idx_f, ents)
        t3 = time.time()
        log(f"[tourney] classic {dg}: field of {M:,} (beta {beta:.3f}, kappa {kappa:.3f}; achieved: top ownership "
            f"{100 * achieved['max_own']:.1f}% of {100 * CL_FIELD_MAX_OWN:.0f}%, mean salary ${achieved['mean_salary']:,.0f} "
            f"of ${CL_SALARY_USED:,.0f}, bring-back {100 * achieved['bring_back']:.1f}% of {100 * CL_BRING_BACK:.0f}%, "
            f"defense vs own QB {100 * achieved['dst_vs_own_qb']:.2f}% ({100 * CL_DST_VS_OWN_QB:.0f}% of the field does not avoid it); "
            f"collision {coll:.2e}, top build {100 * top_share:.3f}%) ({t3 - t2:.0f}s); our candidates...")
        # --- our candidates: every world's optimal (allowed or not) + rule-abiding draws ---
        idx_o = _slot_rows(list(opt_count.keys()), pos)
        rep_c = {}
        if pk:
            # the picker's excluded men are masked out of OUR draws only (the
            # field above was drawn from the whole pool; nothing before this
            # line reads `fo`)
            fo = fo | excl_m
        idx_c = draw(int(cand_n), rng, fb, fk, rules=True, exclude=fo, report=rep_c, pulls=pulls)
    finally:
        draw.close()
    check_completion(rep_c, "candidate draws")
    if pk and forced_m.any():
        idx_c = graft(idx_c, ents, forced_m, excluded=excl_m)
    idx_c = idx_c[classic_allowed(idx_c, ents, forced=forced_m if pk else None)]
    if pk:
        # only rows that can be listed take the draw budget below and the `grafted` count
        idx_c = idx_c[(forced_m[idx_c].sum(axis=1) == int(forced_m.sum())) & ~excl_m[idx_c].any(axis=1)]
        if pk.rules and len(idx_c):
            # ... and that meet the owner's roster rules (OUR entries only; the field was drawn above, unruled)
            idx_c = idx_c[dfs_portfolio.apply_masks(np.ones(len(idx_c), dtype=bool),
                                                    dfs_portfolio.classic_rules_mask(idx_c, ents, pk.rules))[0]]
    if pk and len(idx_c) > int(cand_n):
        # one forced man grafted into every slot he can take is up to four rows
        # a draw: held to the draw count, so a picked board scores about what a
        # plain one does (scoring time grows with the candidates)
        _u, first_c = np.unique(np.sort(idx_c, axis=1), axis=0, return_index=True)
        idx_c = idx_c[np.sort(first_c)]
        if len(idx_c) > int(cand_n):
            idx_c = idx_c[np.sort(rng.choice(len(idx_c), int(cand_n), replace=False))]
    # the public's three most common builds ride along (allowed or not) so
    # the chalk row on the sheet is the real chalk
    top_f = np.argsort(-counts_f)[:3]
    idx_chalk = _slot_rows([tuple(int(v) for v in _uf[i]) for i in top_f], pos)
    safe = safe_lineups(X, ents, keep, gen)
    idx_s = _slot_rows(safe, pos) if safe else np.zeros((0, 9), dtype=idx_chalk.dtype)
    t_pk = time.time()
    if pk and not (pk.force or pk.exclude):
        # a pick of rules and caps alone (2026-11-26): no player moves the pool, so the second solve would be the
        # first again; the candidates are the plain board's, the rules filter them below
        idx_o2 = idx_s2 = np.zeros((0, 9), dtype=idx_chalk.dtype)
        held_o2 = held_s2 = 0
        parts = [a for a in (idx_chalk, idx_s, idx_o, idx_o2, idx_s2, idx_c)]
        both = np.concatenate([a for a in parts if len(a)], axis=0)
        src_both = np.concatenate([np.full(len(a), k, dtype=np.int8) for k, a in enumerate(parts) if len(a)])
        keep_d = distinct_rows(both)
        both, src_both = both[keep_d], src_both[keep_d]
    elif pk:
        # the SECOND solve, for our candidates only: the picked pool (the
        # excluded and the unforced field-only out, every forced man in) with
        # the forced rows raised by _SAFE_FORCE over the generation worlds --
        # exact, so the forced men are in every world's answer the cap allows
        keep2 = np.asarray(sorted((set(int(i) for i in keep) - set(np.where(fo | excl_m)[0].tolist()))
                                  | set(np.where(forced_m)[0].tolist())), dtype=np.int64)
        X2 = np.array(X[keep2][:, gen.start:gen.stop], dtype=np.float32)
        X2[forced_m[keep2]] += _SAFE_FORCE
        opt2_L, _v2 = _ck_memo("optimal2", (X2, sal[keep2], [pos[i] for i in keep2]), lambda: optimal_lineups(
            X2, sal[keep2], [pos[i] for i in keep2], chunk=64, workers=_workers(workers)))
        idx_o2 = _slot_rows(sorted({tuple(sorted(int(keep2[i]) for i in L)) for L in opt2_L if L}), pos)
        safe2 = safe_lineups(X, ents, keep2, gen, n_cols=2 * _SAFE_COLS, forced=forced_m)
        idx_s2 = _slot_rows(safe2, pos) if safe2 else np.zeros((0, 9), dtype=idx_chalk.dtype)
        # rows that cannot hold the pick are never listed: score only the chalk and the picked rows
        holds = lambda a: (forced_m[a].sum(axis=1) == int(forced_m.sum())) & ~excl_m[a].any(axis=1)
        # the force's receipt: every answer of both picked solves holds the pick whenever the cap allows it
        # (a weakened bias still lists rows -- the graft's -- so the counts are what pin it; Fable M1)
        held_o2, held_s2 = int(holds(idx_o2).sum()), int(holds(idx_s2).sum())
        idx_s, idx_o = idx_s[holds(idx_s)], idx_o[holds(idx_o)]
        parts = [a for a in (idx_chalk, idx_s, idx_o, idx_o2, idx_s2, idx_c)]
        both = np.concatenate([a for a in parts if len(a)], axis=0)
        # where each candidate came from, so a listed row can say (and a guard can check the second solve feeds the lists)
        src_both = np.concatenate([np.full(len(a), k, dtype=np.int8) for k, a in enumerate(parts) if len(a)])
        keep_d = distinct_rows(both)
        both, src_both = both[keep_d], src_both[keep_d]
        log(f"[tourney] classic {dg}: picked -- {len(idx_o2):,} second-solve ({held_o2:,} holding the pick), "
            f"{len(idx_s2):,} steady ({held_s2:,}) and {len(idx_c):,} grafted candidates ({time.time() - t_pk:.0f}s)")
    else:
        both = np.concatenate([a for a in (idx_chalk, idx_s, idx_o, idx_c) if len(a)], axis=0)
    t_pk = time.time() - t_pk
    srt = np.sort(both, axis=1)
    _u, first = np.unique(srt, axis=0, return_index=True)
    idx_k = both[np.sort(first)]
    src_k = src_both[np.sort(first)] if pk else None
    K = len(idx_k)
    allowed = classic_allowed(idx_k, ents, forced=forced_m if pk else None)
    if pk:
        allowed &= (forced_m[idx_k].sum(axis=1) == int(forced_m.sum())) & ~excl_m[idx_k].any(axis=1)
        if not allowed.any():
            # a board of empty lists is not an answer to the owner's Build (Fable's build review, M2)
            return _refuse("player picker: no candidate lineup holds your picks under the cap and the house rules "
                           "for the players left free")
        if pk.rules:
            # the owner's roster rules, each on its own so the one that empties the board is named
            allowed, emptied = dfs_portfolio.apply_masks(allowed, dfs_portfolio.classic_rules_mask(idx_k, ents, pk.rules))
            if emptied:
                return _refuse(f"player picker: no candidate lineup we may enter meets your rules: {emptied} left none "
                               f"(beside the house rules and your picks)")
    keys_k = [tuple(r.tolist()) for r in np.sort(idx_k, axis=1)]
    is_opt = np.asarray([opt_count.get(k, 0) for k in keys_k])
    copies_share = np.asarray([f_count.get(k, 0) / M for k in keys_k])
    Wc = lineup_matrix(idx_k, P)
    grids = [payout_grid(contest_capacity(c),
                         c.get("payouts") or [], float(c.get("entry_fee") or 1.0),
                         int(c.get("places_paid") or 1)) for c in contests]
    t4 = time.time()
    log(f"[tourney] classic {dg}: {K:,} candidates ({int(allowed.sum()):,} we may enter, "
        f"{len(idx_o):,} hindsight-optimal, {len(idx_s):,} steady) ({t4 - t3:.0f}s); "
        "scoring against the field in every world...")
    ch = chunk_for(max(K, M), chunk)
    Xe = np.ascontiguousarray(X[:, ev.start:ev.stop])      # the evaluation worlds only (world_split)
    res, opt_c, _n = run_vs_field(
        Wc, Wf, wf, Xe, grids, chunk=ch, workers=_workers(workers),
        progress=lambda done, n, dt: log(f"[tourney]   {done:,}/{n:,} worlds, {dt:.0f}s"))
    score_dev = dict(LAST_SCORE_DEVICE)          # the GPU, or the CPU and why (VIGIL_TOURNEY_GPU, the PC only)
    t5 = time.time()
    ok = np.where(allowed)[0]
    cand = ok[np.argsort(-res[0]["top1"][ok])][:int(candidates)] if len(ok) else ok
    log(f"[tourney] classic {dg}: scored ({t5 - t4:.0f}s); portfolios of {k_port} per contest from "
        f"the {len(cand):,} strongest...")
    # the owner's portfolio caps (pick.port): a constraint inside every contest's cover
    # held at 5, 10 and k entries, as the showdown board's reported sizes (the tab's smaller prefixes show their
    # own concentration; a cap at one or two entries would forbid any shared player outright)
    lim, lim_notes = (dfs_portfolio.limits_for(idx_k[cand], ents, pk.port, pk.force,
                                               sizes=tuple(x for x in (5, 10) if x < k_port) + (k_port,))
                      if (pk and pk.port and len(cand)) else (None, []))
    # the exposure diagnostics' leave-out (display only, computed after the cover; leave_out)
    pdiag = {"groups": [tuple(int(x) for x in idx_k[c]) for c in cand], "sizes": (k_port,)}
    ports = portfolio_vs_field(Wc, Wf, wf, Xe, grids, cand, k_port, chunk=ch, limits=lim, diag=pdiag,
                               workers=_workers(workers)) if len(cand) else []
    t6 = time.time()
    bands = LineupBands(Wc, Xe)            # each shown lineup's own simulated score, over the evaluation worlds

    def row(i, gi, rank_by):
        r = res[gi]
        c = contests[gi]
        C = contest_capacity(c)
        fee = float(c.get("entry_fee") or 1.0)
        copies = float(C * copies_share[i])                 # np.float64 here leaked into the pickle
        lineup = [{"slot": CL_SLOTS[k], "name": ents[idx_k[i, k]]["name"], "pos": ents[idx_k[i, k]]["pos"],
                   "team": ents[idx_k[i, k]]["team"], "salary": ents[idx_k[i, k]]["salary"],
                   "depth": ents[idx_k[i, k]].get("depth"), "proj": ents[idx_k[i, k]]["proj"],
                   "field_pct": round(float(field_pct[idx_k[i, k]]), 1)} for k in range(9)]
        return {"lineup": lineup, "names": [p["name"] for p in lineup],
                "salary": int(sum(p["salary"] for p in lineup)),
                "proj": round(float(sum(p["proj"] for p in lineup)), 1),
                "win_pct": round(100.0 * float(r["win_sole"][i]), 4),
                "win_any_pct": round(100.0 * float(r["win"][i]), 4),
                "top1_pct": round(100.0 * float(r["top1"][i]), 2),
                "top01_pct": round(100.0 * float(r["top01"][i]), 3),
                "cash_pct": round(100.0 * float(r["cash"][i]), 1),
                "money_pct": round(100.0 * float(r["money"][i]), 1),
                "ev": round(float(r["ev"][i]), 2), "ev_notie": round(float(r["ev_notie"][i]), 2),
                "roi_pct": round(100.0 * (float(r["ev"][i]) - fee) / fee, 1),
                "expected_copies": round(float(copies), 1),
                "opt_worlds": int(is_opt[i]), "opt_pct": round(100.0 * float(is_opt[i]) / n_opt, 2),
                "rare": rare_counts(r["win_sole"][i], r["win"][i], r["top01"][i], _n, False,
                                    best_worlds=is_opt[i], best_n=n_opt,
                                    best_what="was the best possible lineup (every player; the generation worlds)"),
                "band": bands(i),
                "allowed": bool(allowed[i]), "rank_by": rank_by,
                **({"source": _PICK_SOURCES[int(src_k[i])]} if pk else {})}
    results = {}
    chalk_i = int(np.argmax(copies_share)) if K else None
    for gi, c in enumerate(contests):
        r = res[gi]
        chosen, p_any = ports[gi] if ports else ([], [])
        results[str(c["id"])] = {
            "contest": {k: c.get(k) for k in ("id", "name", "entry_fee", "prize_pool", "first_prize",
                                              "places_paid", "max_entries", "entered",
                                              "max_entries_per_user", "starts")},
            "top_win": [row(int(i), gi, "win") for i in ok[np.argsort(-r["win_sole"][ok])][:top]],
            "top_ev": [row(int(i), gi, "ev") for i in ok[np.argsort(-r["ev"][ok])][:top]],
            "top_top1": [row(int(i), gi, "top1") for i in ok[np.argsort(-r["top1"][ok])][:top]],
            "top_top01": [row(int(i), gi, "top01") for i in ok[np.argsort(-r["top01"][ok])][:top]],
            "top_money": [row(int(i), gi, "money")
                          for i in ok[np.lexsort((-r["ev"][ok], -np.round(r["money"][ok], 6)))][:top]],
            "money_places": int(grids[gi]["money_places"]),
            "portfolio": {"entries": [row(int(cand[j]), gi, "cover") for j in chosen],
                          "p_any_top1_pct": [round(100.0 * v, 1) for v in p_any],
                          **({"limits": lim.reports[gi]} if lim is not None else {})},
            "chalk": row(chalk_i, gi, "chalk") if chalk_i is not None else None,
        }
    # display-only, on every contest's portfolio: how concentrated it is (capped or not)
    for rs in results.values():
        rs["portfolio"]["concentration"] = dfs_portfolio.concentration(
            rs["portfolio"]["entries"], forced=(pk.force if pk else ()),
            warn_pct=(pk.port.player_pct if (pk and pk.port) else None))
    # display-only: why each player is in the portfolio as often as he is (handoff 8.2; dfs_portfolio)
    _dplayers = {e["name"]: {"proj": e["proj"], "salary": e["salary"],
                             "opt_pct": round(100.0 * float(opt_player[i]) / n_opt, 2),
                             "field_pct": round(float(field_pct[i]), 1)} for i, e in enumerate(ents)}
    _dcaps = None
    if lim is not None:
        _cc = lim._caps(lim.pcap, int(k_port))
        _dcaps = {ents[i]["name"]: int(_cc[i]) for i in range(len(ents)) if int(lim.pcap[i]) >= 0}
    for gi, c in enumerate(contests):
        rs = results[str(c["id"])]
        _per = (pdiag.get("out") or [None] * len(contests))[gi] if ports else None
        _ents = rs["portfolio"]["entries"]
        _lo = (_per or {}).get(len(_ents)) if _per else None
        rs["portfolio"]["exposure"] = dfs_portfolio.exposure_diagnostics(
            _ents, _dplayers, coverage=(_lo[0] if _lo else None),
            drops=({ents[pl]["name"]: d for pl, d in _lo[1].items()} if _lo else None),
            caps=_dcaps, forced=(pk.force if pk else ()))
    port_notes = list(lim_notes)
    if lim is not None:
        short = [c["name"] for c, rep_ in zip(contests, lim.reports) if rep_["short"]]
        if short:
            port_notes.append(f"your portfolio caps left the portfolio short of {k_port} entries in "
                              f"{', '.join(short)}: no candidate left fits them")
    # The probes come last and read only: the candidates, their ranking and
    # the portfolio above are finished before a probe is even resolved.
    if probes is None:
        probes = PROBES.get(("nfl", int(dg)), [])
    for cid, rows_p in probe_rows(probes, ents, Wf, wf, Xe, grids, contests, res, allowed,
                                  f_count, M, chunk=ch).items():
        results[cid]["probes"] = rows_p
    players_out = []
    for i, e in enumerate(ents):
        players_out.append({"name": e["name"], "pos": e["pos"], "team": e["team"], "opp": e.get("opp"),
                            "game": e.get("game"),
                            "salary": e["salary"], "depth": e.get("depth"),
                            "field_only": bool(e.get("_field_only")),
                            **_elig_row(e),
                            "proj": e["proj"], "floor": e.get("floor"), "ceiling": e.get("ceiling"),
                            "field_pct": round(float(field_pct[i]), 1),
                            # the calibrated field's own share, beside the steered one, so
                            # week 7 can judge the two on the same board (cl_own_w7b.py)
                            **({"casual_pct": round(float(casual_pct[i]), 2)} if casual_pct is not None else {}),
                            "opt_pct": round(100.0 * float(opt_player[i]) / n_opt, 2)})
    players_out.sort(key=lambda p: -p["opt_pct"])
    pivotal = {e["name"] for e in sorted(ents, key=lambda e: -e["proj"])[:60]}
    for rs in results.values():
        for lst in ("top_win", "top_ev", "top_top1", "top_top01", "top_money"):
            for rw in rs[lst][:10]:
                pivotal.update(rw["names"])
        for rw in rs["portfolio"]["entries"]:
            pivotal.update(rw["names"])
    try:
        st_frozen = inp.frozen_value("status") if pinmode else None
        st_sig, st_cls = (status_sig(sorted(pivotal), classes=st_frozen) if st_frozen is not None
                          else status_sig(sorted(pivotal)))
    except Exception as e:
        errlog.note("TOURN-status", e)
        st_sig, st_cls = None, {}
    roster_src = inp.frozen_value("roster") if pinmode else None
    _built = int(time.time())
    # The lineup evaluator's artifact (dfs_evaluate; PC only, never raises):
    # the board's players in its order, every contest's full payout table (the
    # board drops them) and the field sample it scored against -- unseeded, so
    # it cannot be drawn again.
    import dfs_evaluate
    _eval_art = dfs_evaluate.save_artifact("classic", dg, bool(pk), ents, idx_f, None, contests, week, preseason,
                                           model, n_sims, slate_teams, _built)
    _CKPT[0] = None
    if ck_b is not None and inp is not None:
        ck_b.inputs = inp.stamp()
    return plain({"version": VERSION, "engine": ENGINE, "kind": "classic", "sport": "nfl", "draft_group_id": int(dg),
            "built_ts": _built, "status_sig": st_sig, "status": st_cls, "eval_artifact": _eval_art,
            # what a restarted build took from disk (PC only; pc_worker removes the checkpoint once the board stands)
            **({"checkpoint": ck_b.stamp()} if ck_b is not None else {}),
            "field_duplication": field_duplication(idx_f, None, "classic"),
            "pool_sig": pool_sig(slate["csv"]),
            "contests": [results[str(c["id"])]["contest"] for c in contests],
            "slate": {"n_players": slate.get("n_players"), "dropped": slate.get("dropped"),
                      "games": len({(e["team"], e.get("opp")) for e in ents}) // 2,
                      "week": week, "preseason": bool(preseason), "field_only": sorted(field_only)},
            "sims": int(n_sims), "worlds": int(N), "opt_worlds": int(n_opt), "eval_worlds": int(len(ev)),
            "model": model, "seed": (int(seed) if seed is not None else None),
            "simulator": simulator_stamp(model, int(n_sims), seed, preseason),
            "engine_report": _engine_report(model, week, slate_teams, seed),
            "inputs": inputs_stamp(week, preseason),
            "probes_configured": int(len(probes)),
            "candidate_draws": rep_c,
            "max_per_game": CL_MAX_PER_GAME, "max_per_team": CL_MAX_PER_TEAM,
            # The first-place column is the share of evaluation worlds in
            # which the lineup beats every one of the field SAMPLE's
            # lineups: with 300,000 sampled against 832,000 real entries one
            # sampled exceedance takes a world from 1.0 to 0.06, so the
            # column is a count of clean sweeps of the sample, its level is
            # a property of the sample size, and two field seeds rank the
            # top 300 by it at Spearman 0.51 (measured 2026-09-10). EV and
            # ROI inherit it through the first prize. Kept for comparison
            # while the tail estimator is validated; the tab labels them.
            "experimental": money_gate(M, max(contest_capacity(c) for c in contests)),
            "payout": {"ties": "DraftKings splits the tied positions' prizes equally; ev pays that rule "
                               "over the distribution of how many finish above and level (dfs_tourney.tie_payout)",
                       "win_pct": "first outright", "win_any_pct": "first or a share of it",
                       "ev_notie": "the same expected payout with ties ignored, for the size of the difference",
                       "bucket_pts": round(1.0 / _RES, 3), "tie_grid": len(grids[0]["E"]) if grids else None},
            "candidates": int(K), "candidates_allowed": int(allowed.sum()),
            "optimal_distinct": int(len(opt_count)), "steady_distinct": int(len(idx_s)),
            "field_model": {"kind": "sampled: softmax on projection and price, stack and bring-back "
                                    "rates from the public record",
                            "n": int(M), "beta": round(beta, 4), "kappa": round(kappa, 4),
                            "max_own_pct": round(100.0 * max_own, 1),
                            # dst_vs_own_qb_not_avoiding is the share of the field that does
                            # not steer round a defense facing its own QB; the achieved share
                            # that actually holds one is that times the softmax's pick rate
                            # (about 0.3% on today's pool), so the two are not compared 1:1.
                            "targets": {"max_own": CL_FIELD_MAX_OWN, "mean_salary": CL_SALARY_USED,
                                        "bring_back": CL_BRING_BACK, "dst_vs_own_qb_not_avoiding": CL_DST_VS_OWN_QB},
                            "achieved": achieved,
                            "completion": rep_f,
                            "collision": coll, "mean_salary": round(mean_sal),
                            "top_share_pct": round(100.0 * top_share, 4),
                            "stack_dist": list(CL_STACK_DIST), "bring_back": CL_BRING_BACK,
                            "note": ("the field is a sample of the public's builds: stack rates from "
                                     "three real 2026 Millionaires, sharpness set so the "
                                     f"most-owned player sits at {100 * CL_FIELD_MAX_OWN:.0f}%. Dollar "
                                     "figures assume the sim is the truth; read the ranks."
                                     + (" Each player's ownership is then steered to 90% of his share of "
                                        "the simulated Sundays' best lineups plus 10% of that calibrated "
                                        "share: on three real Millionaires the public drafted closer to "
                                        "the best-lineup share than to the calibrated one."
                                        if steer is not None else "")),
                            "model": FIELD_MODEL if steer is not None else "softmax",
                            "steer": steer},
            "rules": list(CL_RULES),
            # what the build ran under (handoff 7.1: optimizer settings and seeds kept with every board)
            "settings": {"n_sims": int(n_sims), "opt_worlds": int(opt_worlds), "field_n": int(field_n),
                         "cand_n": int(cand_n), "cal_n": int(cal_n), "candidates": int(candidates),
                         "k_port": int(k_port), "top": int(top), "eligibility": eligibility},
            "rng_entropy": (str(rng_entropy) if rng_entropy is not None else None),
            **({"eligibility": elig_stamp} if elig_stamp else {}),
            "results": results,
            "players": players_out,
            "excluded": excluded[:60],
            "roster_source": roster_src if roster_src is not None else nfl_dfs.roster_state(),
            **({"pick": dict(nfl_dfs.pick_stamp(pk, pk_waived, port_notes), second_solve=int(len(idx_o2)),
                             second_solve_held=held_o2, steady=int(len(idx_s2)), steady_held=held_s2,
                             grafted=int(len(idx_c)), allowed=int(allowed.sum()))}
               if pk else {}),
            "timings": {"sims_s": round(t1 - t0, 1), "optimal_s": round(t2 - t1, 1),
                        "field_s": round(t3 - t2, 1), "candidates_s": round(t4 - t3, 1),
                        "score_s": round(t5 - t4, 1), "portfolio_s": round(t6 - t5, 1),
                        **({"pick_s": round(t_pk, 1)} if pk else {}),
                        "total_s": round(t6 - t0, 1), "score_device": score_dev}})
