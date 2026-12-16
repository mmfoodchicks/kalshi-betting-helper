"""Drive-level NFL game engine — the football twin of the MLB deep sim.

Each simulated game walks alternating DRIVES. A drive resolves TD / FG / punt /
turnover from per-drive rates derived from the matchup-adjusted expected team
production (nfl_data: Sleeper player sums + kickers). The engine layers on the
dynamics that make football football:

  - GAME SCRIPT: in the 4th quarter a team down more than one score goes
    hurry-up (extra possessions, pass tilt, more picks); a team protecting a
    lead runs and kneels (fewer possessions, run tilt). The tilt is tracked and
    later shapes every player's stat line, so a losing team's WR gets his
    garbage-time yards and a winning team's RB eats.
  - SHORT FIELDS: a turnover hands the next drive a boosted scoring chance.
  - OT on a tie (no ties in the output — Kalshi MLs resolve a winner).

After the drives settle the team totals, the engine deals each team's simulated
passing/rushing game back out to the PLAYERS by their share of the team's
expected production (with per-player volume noise), and TDs multinomially by
each player's TD share. Every player line is therefore consistent with the team
total, the final score and the script — which is exactly what makes same-game
parlays honest. Leg masks feed the same bitmask machinery MLB uses
(mlb_sim.best_same_game / game_bundles), so NFL gets correlated SGPs for free.
"""
import math
import os
import predlog
import random
import zlib
import errlog

# ---- Engine constants -------------------------------------------------------
_DRIVES = 10.7            # nominal possessions per team per game
# Home field, fitted to the MEASURED home win rate. Sleeper's projections carry
# ZERO venue signal (same team, home weeks minus away weeks, 32 teams over four
# 2026 weeks: -0.07 +/- 0.27 points), so whatever home edge the board shows has
# to come from the engine -- and the old one-sided 1.03 bump realized +0.20
# points against a real +2.13 (2023-25, n=816), underpricing every home side by
# ~2 points. The bump is now SPLIT (home x1.05, visitor /1.05) so the total
# stays put, and 1.05 is fitted so equal teams give p_home 0.5415 against the
# real 0.5423 home win rate. That realizes +1.5 points of margin, not +2.13,
# deliberately: real margins are right-skewed by blowouts, so matching the mean
# would overshoot the win rate by ~2pp -- and the moneyline is the market that
# gets logged, calibrated and built into combos, while spreads price off the
# center of the distribution, not its skewed mean.
_HFA_SCORE = 1.05
# Structural calibration: short fields, hurry-up possessions and OT add points
# beyond the per-drive rates, so the rates are trimmed. Two measurements set
# the level, both against real results rather than against the projection:
#
#   * Sleeper's team projection runs HOT. 2025 regular season, every team-game
#     (n=544): projected points 23.74 (nfl_data's sum, DST sliver included)
#     against 23.01 actual -- ratio 0.969; pass yards 224.9 projected against
#     218.9, rush 119.7 against 114.4, touchdowns 2.55 against 2.40.
#   * At the old 0.968 the engine realized 1.032x the OFFENSIVE projection
#     (16-game 2026 week-1 slate at 4,000 sims: 47.1 a game against a 45.6
#     offensive ask), i.e. the trim was not landing where its comment said,
#     and the DST sliver that real totals contain was being realized as extra
#     offence instead.
#
# Together: the honest total is 0.969 x (offence + DST), which for the slate
# above is 46.4 against the 47.1 the engine produced, and against the market's
# own 45.1 (Kalshi's de-vigged total ladders, same sixteen games: the model
# sat +1.9 a game over the market, 13 of 16 games high).
#
# The trim is SPLIT between touchdowns and field goals because Sleeper's
# optimism is not evenly spread (2025, n=563 team-games): touchdowns 2.47
# projected against 2.31 actual (0.939, passing and rushing alike), field
# goals 1.62 against 1.65 (1.022). One multiplier on both rates landed the
# points and still dealt 7% too many touchdowns to the players -- which is
# the anytime-TD market. _TD_CAL is set so the engine's realized touchdowns
# are 0.939x the projection, _FG_CAL so the points then land on the level
# above (both fitted on the same sixteen-game slate at 2,000 sims).
#
# REFIT FOR 2026 (2026-10-19, research/nfl_trim.py, report nfl_trim.md). The
# optimism above was 2025's and it did not carry over: on 2026 weeks 1-6
# Sleeper's touchdowns ran 1.056x (184 team-games) and its points 1.010x
# (92 games, ESPN finals 46.24 against 45.80 projected, +0.44 +/- 1.42), so
# the 2025 trims left the sim 2.21 +/- 1.39 points a game under the real
# totals and under Kalshi's de-vigged total on every week-7 game whose median
# both cross (-2.55 a game, 8 of 8). Refit by the same two steps on the
# week-7 slate (TDs at 1.056x, then points at 1.010x): -0.26 a game against
# Kalshi after, which is what the rule written first asked for (within 1.5,
# and closer). The 2025 values stay as the preseason path's
# (_TD_CAL_PRE/_FG_CAL_PRE), because its _ENGINE_BIAS, _ENGINE_HFA_PTS and
# _EDGE_KEEP were measured through them. Re-run the harness as the season
# goes: a season's optimism is now known to change sign year to year.
_TD_CAL = 0.992
_FG_CAL = 1.073
_TD_CAL_PRE = 0.880
_FG_CAL_PRE = 1.21
_SHORT_FIELD = 1.35       # scoring-rate boost on the drive after a takeaway
_XP_MAKE = 0.945
_TWO_PT = 0.06            # share of TDs that go for 2 (converts ~48%)
_HURRY_TILT = 0.30        # Q4 trailing pass tilt (leader gets the mirror run tilt)
# Team yardage noise beyond volume, script and the points coupling below.
# Fitted at TEAM level to 2025's actual/projected (n=544 team-games): passing
# yards CV 0.345, rushing 0.420, corr(points, pass) 0.45, corr(points, rush)
# 0.42, corr(pass, rush) -0.08. One 0.16 on both gave 0.27 and 0.30 and left
# the quarterback -- who IS his team's passing game -- with less than the
# real spread.
_TEAM_PASS_SD = 0.24
_TEAM_RUSH_SD = 0.34
_PLAYER_SD = 0.28         # _shock's gaussian fallback; the season's draws are the lognormals below
# REGULAR-SEASON player noise, fitted to what actually happens to a projection.
# Sleeper 2025, every projected player-game with a real line (played only):
#
#     stat      n     actual/proj  CV     P(>proj) P(>1.3x) P(<0.7x)  q10   q90
#     pass_yd   543   0.975        0.34   0.46     0.15     0.18      0.59  1.40
#     rush_yd   825   0.972        0.64   0.41     0.24     0.37      0.30  1.83
#     rec_yd  1,578   0.931        0.70   0.39     0.25     0.42      0.19  1.83
#     rec     1,813   0.972        0.58   0.44     0.25     0.34      0.30  1.70
#
# The old single gaussian (sd 0.28 on every stat) produced CVs of 0.26 / 0.33 /
# 0.38 / 0.38 -- right for a quarterback, half the real spread for everyone
# else -- and symmetric where reality is right-skewed (a receiver's median game
# is 81% of his projection; his mean is 93%). Measured against Kalshi's own
# rungs on the 2026 week-1 board it read as +14 points of probability on every
# rung under the projection (rec yds: model 93%, market 67%) and -4 to -7 on
# every rung above it. Mean-preserving lognormals per stat, with receptions
# and receiving yards sharing the target draw and yards-per-catch adding its
# own, normalized within the team (a big day is a teammate's quiet one, see
# the dealing loop) and fitted so the pooled sim/proj distribution matches
# the table -- landed at CVs 0.345 / 0.63 / 0.70 / 0.60, q10/q90 of a
# receiver's yards 0.32/1.90 against 0.19/1.83:
_QB_LSD = 0.10            # the quarterback's own sliver beyond his team's passing game
_RUSH_LSD = 0.92          # a rusher's carries/efficiency around his share
_REC_LSD = 0.53           # a target's share of the passing game (catches)
_YPC_LSD = 0.44           # yards per catch, on top of the catches
# Sleeper's per-stat optimism, applied to the level each player is pinned to
# (the actual/proj column above). The rest of the engine deals yards from the
# simulated team game for the correlation; the pin keeps that from moving the
# mean: before it the dealt volume ran +5% on passing stats (11.1 possessions
# realized against the 10.7 nominal, plus the hurry-up's extra drive).
# The column above is 2025's; the pin now carries 2026's (weeks 1-6,
# research/nfl_trim.py, the prop-sized players: passing >= 150 projected,
# rushing and receiving >= 25, receptions >= 2.5; that definition gives 2025
# 0.974 / 0.958 / 0.939 / 0.981): passing 1.011 (n 183), rushing 0.922
# (302), receiving yards 0.986 (621), receptions 1.025 (624). Each is +/-
# 2-4% on its own; all four moved the way the touchdowns and the points did.
_PROJ_BIAS = {"pass_yd": 1.011, "rush_yd": 0.922, "rec_yd": 0.986, "rec": 1.025}
# YARDS FOLLOW POINTS. Real team-games (2025, n=544): corr(points, total
# yards) = +0.63, elasticity d ln(yards)/d ln(points) = 0.35. The engine's
# dealt yards were driven by possessions and the game script alone -- the
# leader kneels and runs, the trailer throws in hurry-up -- which made the
# correlation NEGATIVE (-0.25 measured on the same slate): a team scoring 35
# got fewer yards than one scoring 13, and every same-game parlay pairing a
# total or a moneyline with a yardage prop carried the wrong sign. Each
# side's yardage now scales with its realized points. Two exponents: the
# fourth-quarter script already hands the leader the ground game (the run
# tilt), so rushing needs less coupling than passing to land on the real
# figures -- with one exponent on both, corr(points, rush) overshot (0.58
# against 0.42) while pass sat right. Fitted, 2026 week-1 slate: team-level
# corr(points, pass) 0.45 / corr(points, rush) 0.42 / corr(pass, rush) -0.08
# are the targets (2025, n=544).
_YD_PTS_BETA = 0.70       # passing
_YD_PTS_BETA_RUSH = 0.40  # rushing
_YD_PTS_C = 6.0           # softening constant: a shutout is not zero yards
_FORM_SD = 0.20           # zero-sum game-control tilt (see _play_game); fitted
                          # so the engine's margin SD lands on the measured 13.3
_FORM_SD_PRE = 0.26       # preseason tilt: roster churn scatters results wider
                          # at a LOWER scoring level (real margin SD 13.70 on a
                          # 38.6 total against 14.37 on 45.2; n=147/801 2023-25),
                          # so the same 13.5-ish conditional SD needs more tilt


def _pois(lam, rng):
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    L = math.exp(-lam); k = 0; p = 1.0
    while True:
        k += 1; p *= rng.random()
        if p <= L:
            return k - 1


def _shock(rng, logsd=None):
    """Per-player volume multiplier for one game.

    `logsd` set (preseason) draws a MEAN-PRESERVING lognormal: subtracting
    sigma^2/2 from the mean of the log is what keeps E[mult] at 1.0, so widening
    a player's distribution does not quietly raise his projection -- the whole
    point is to move probability into both tails, not to move the line."""
    if logsd:
        return math.exp(rng.gauss(0.0, logsd) - logsd * logsd / 2.0)
    return max(0.1, rng.gauss(1.0, _PLAYER_SD))


# WHO YOU PLAY. The per-drive rates are built from Sleeper's weekly projections,
# which are matchup-aware in principle -- and barely in practice. Measured on the
# 2025 projections, the within-team slope of a club's projected points against
# its opponent's points allowed per game is +0.124 (n=416): Sleeper moves a
# team's number by under two points across the league's whole defensive range.
#
# What the right slope is, measured on three seasons of real results (n=1,708,
# leave-one-out season rates so no game sees itself, log-log, controlling for the
# team's own offence):
#
#     own-offence exponent      +0.697
#     OPPONENT-DEFENCE exponent +0.349 +/- 0.087   t = +4.03
#
# Real, and much smaller than proportional -- points allowed is a noisy read on a
# defence, so it regresses hard. The engine's job is the part Sleeper has NOT
# already priced, so it applies the RESIDUAL exponent and nothing more; using the
# full 0.349 would count the first 0.124 twice.
_DEF_EXP = 0.225
_DEF_CLAMP = (0.88, 1.14)


def def_factor(opp_pa_pg, lg_pa_pg):
    """Scoring multiplier from the defence a team is facing (weak D -> more points)."""
    if not opp_pa_pg or not lg_pa_pg or opp_pa_pg <= 0 or lg_pa_pg <= 0:
        return 1.0
    lo, hi = _DEF_CLAMP
    return max(lo, min(hi, (opp_pa_pg / lg_pa_pg) ** _DEF_EXP))


def _rates(prof, home, def_mult=1.0):
    """Per-drive outcome rates from a team's expected production, against the
    defence it is actually facing."""
    e = prof["exp"]
    tds = e["pass_td"] + e["rush_td"]
    hfa = _HFA_SCORE if home else 1.0 / _HFA_SCORE
    # an exhibition's synthetic profile keeps the trims its constants were
    # measured through (see _TD_CAL)
    td_cal, fg_cal = (_TD_CAL_PRE, _FG_CAL_PRE) if prof.get("preseason") else (_TD_CAL, _FG_CAL)
    p_td = max(0.04, min(0.55, tds / _DRIVES * hfa * td_cal * def_mult))
    p_fg = max(0.02, min(0.40, e["fgm"] / _DRIVES * hfa * fg_cal * def_mult))
    # Takeaways belong to the DEFENCE forcing them, so a good defence raises the
    # offence's turnover rate — the multiplier goes the other way here.
    p_to = max(0.02, min(0.30, (e["pass_int"] + e["fum_lost"]) / _DRIVES / def_mult))
    return p_td, p_fg, p_to


def _drive(p_td, p_fg, p_to, boost, rng):
    """One drive -> ('td'|'fg'|'to'|'punt')."""
    r = rng.random()
    td, fg = p_td * boost, p_fg * min(boost, 1.2)
    if r < td:
        return "td"
    if r < td + fg:
        return "fg"
    if r < td + fg + p_to:
        return "to"
    return "punt"


def _play_game(rh, ra, rng, form_sd=None):
    """One simulated game. Returns (pts_h, pts_a, stats) where stats carries each
    side's realized TD/FG counts, possession count and pass/run tilt.

    `form_sd` (default _FORM_SD) draws a ZERO-SUM game-control tilt: one team's
    good day is, in part, the other team's bad day -- the line play, the field
    position and the clock are all adversarial. Playing every simulated game at
    the same rates left all variance to drive-level dice, and the measured
    margin SD came out 10.90 against a real 13.3 (conditional; 2023-25, n=801,
    unconditional 14.37 less a ~5.4-SD spread distribution) while the total SD
    was already right -- so the missing variance is ANTI-correlated between the
    sides, and a symmetric widening would have ruined totals to fix margins.
    The tilt multiplies each side's TD/FG rates by e^{+/-g}, mean-preserving,
    adding variance to the margin and, linearized, none to the total."""
    if form_sd is None:
        form_sd = _FORM_SD
    if form_sd:
        g_ = rng.gauss(0.0, form_sd)
        th = math.exp(g_ - form_sd * form_sd / 2.0)
        ta = math.exp(-g_ - form_sd * form_sd / 2.0)
        rh = (rh[0] * th, rh[1] * th, rh[2])
        ra = (ra[0] * ta, ra[1] * ta, ra[2])
        # keep each side a proper probability row even at extreme draws
        for r_ in (rh, ra):
            s_ = r_[0] + r_[1] + r_[2]
            if s_ > 0.95:
                rh_is = r_ is rh
                r_ = (r_[0] * 0.95 / s_, r_[1] * 0.95 / s_, r_[2] * 0.95 / s_)
                if rh_is:
                    rh = r_
                else:
                    ra = r_
    sides = ({"r": rh, "pts": 0, "td": 0, "fg": 0, "drv": 0, "tilt": 0.0},
             {"r": ra, "pts": 0, "td": 0, "fg": 0, "drv": 0, "tilt": 0.0})

    def score_td(s):
        s["pts"] += 6
        if rng.random() < _TWO_PT:
            s["pts"] += 2 if rng.random() < 0.48 else 0
        elif rng.random() < _XP_MAKE:
            s["pts"] += 1

    n_pairs = 11
    boost = [1.0, 1.0]                  # short-field carryover per side
    extra = [0, 0]                      # hurry-up (+1) / kneel (-1) possessions
    for i in range(n_pairs):
        q4 = i >= 8                     # last stretch = the 4th quarter
        for si in (0, 1):
            s, o = sides[si], sides[1 - si]
            if q4:                      # script: set tilt + possession deltas once
                diff = s["pts"] - o["pts"]
                if diff < -8:
                    s["tilt"] = _HURRY_TILT; extra[si] = 1
                elif diff > 8:
                    s["tilt"] = -_HURRY_TILT; extra[si] = -1
            if i == n_pairs - 1 and extra[si] < 0:
                continue                # kneel-out: leader skips the final drive
            td, fg, to = s["r"]
            if q4 and s["tilt"] > 0:    # hurry-up presses: more TDs, more picks
                td *= 1.10; to *= 1.35
            elif q4 and s["tilt"] < 0:
                td *= 0.88              # clock-killing ground game
            out = _drive(td, fg, to, boost[si], rng)
            s["drv"] += 1
            boost[si] = 1.0
            if out == "td":
                s["td"] += 1; score_td(s)
            elif out == "fg":
                s["fg"] += 1; s["pts"] += 3
            elif out == "to":
                boost[1 - si] = _SHORT_FIELD
        if q4 and i == n_pairs - 1:     # hurry-up buys one more possession
            for si in (0, 1):
                if extra[si] > 0:
                    s = sides[si]
                    td, fg, to = s["r"]
                    out = _drive(td * 1.10, fg, to * 1.35, boost[si], rng)
                    s["drv"] += 1
                    if out == "td":
                        s["td"] += 1; score_td(s)
                    elif out == "fg":
                        s["fg"] += 1; s["pts"] += 3

    if sides[0]["pts"] == sides[1]["pts"]:          # overtime, one round each
        for si in (0, 1):
            s = sides[si]
            out = _drive(*s["r"], 1.0, rng)
            if out == "td":
                s["td"] += 1; s["pts"] += 7
            elif out == "fg":
                s["fg"] += 1; s["pts"] += 3
        if sides[0]["pts"] == sides[1]["pts"]:      # still tied: strength coin
            w = sides[0] if rng.random() < rh[0] / (rh[0] + ra[0]) else sides[1]
            w["pts"] += 3
    return sides


# ---- Player allocation ------------------------------------------------------
def _shares(prof):
    """Normalized usage shares per category + per-player expected lines."""
    ps = prof["players"]
    tot = {k: sum(p[k] for p in ps) or 1.0
           for k in ("pass_yd", "rush_yd", "rec_yd", "rec", "pass_td", "rush_td", "rec_td")}
    return ps, tot


def simulate_game(home, away, n=2400, seed=None, ladders=None, prop_lad=None,
                  shock=None):
    """Correlated Monte Carlo of one game from two nfl_data team profiles.

    Returns win probs, score/margin/total distributions, per-player prop
    probabilities (yardage ladders, receptions, anytime TD) and the bitmask
    candidate legs the MLB parlay machinery consumes."""
    rng = random.Random(seed if seed is not None
                        else hash((home["abbr"], away["abbr"])) & 0xFFFFFFFF)
    # Each side is rated against the OTHER side's defence. `def_pa_pg` is attached
    # by the board build; without it both multipliers are 1.0 and the engine
    # behaves exactly as it did before.
    lg_pa = home.get("lg_pa_pg") or away.get("lg_pa_pg")
    dh = def_factor(away.get("def_pa_pg"), lg_pa)      # home offence vs away defence
    da = def_factor(home.get("def_pa_pg"), lg_pa)
    rh = _rates(home, home.get("home") is not False, dh)
    ra = _rates(away, False, da)
    hp, ht = _shares(home)
    ap, at = _shares(away)

    n_ply = len(hp) + len(ap)
    hw = 0
    margins, totals = [], []
    pts_h = [0.0] * n
    pts_a = [0.0] * n
    # per-player per-sim stat lines (yards floats; tds ints)
    lines = [{"pass_yd": [0.0] * n, "rush_yd": [0.0] * n, "rec_yd": [0.0] * n,
              "rec": [0.0] * n, "td": [0] * n, "pass_td": [0] * n}
             for _ in range(n_ply)]

    for s in range(n):
        # `shock` set means the preseason path -- wider game-control tilt there.
        g = _play_game(rh, ra, rng, form_sd=_FORM_SD_PRE if shock else None)
        ph, pa = g[0]["pts"], g[1]["pts"]
        if ph > pa:
            hw += 1
        margins.append(ph - pa)
        totals.append(ph + pa)
        pts_h[s], pts_a[s] = ph, pa

        off = 0
        for side, (ps, tot), prof in ((g[0], (hp, ht), home), (g[1], (ap, at), away)):
            e = prof["exp"]
            vol = side["drv"] / _DRIVES
            tilt = side["tilt"]
            # Regular season only: the preseason path is anchored to Kalshi's
            # ladders and carries no pin, so a coupling there would move its
            # means. The level is the offensive projection the rates came from.
            couple_p = couple_r = 1.0
            if not shock:
                tds_e = e["pass_td"] + e["rush_td"]
                xp_e = e["xpm"] if e.get("xpm", 0) > 0 else 0.97 * tds_e
                pts_e = 6.0 * tds_e + xp_e + 3.0 * e["fgm"]
                if pts_e > 0:
                    ratio = (side["pts"] + _YD_PTS_C) / (pts_e + _YD_PTS_C)
                    couple_p = ratio ** _YD_PTS_BETA
                    couple_r = ratio ** _YD_PTS_BETA_RUSH
            pass_mult = vol * (1 + 0.45 * tilt) * couple_p * max(0.3, rng.gauss(1.0, _TEAM_PASS_SD))
            rush_mult = vol * (1 - 0.55 * tilt) * couple_r * max(0.3, rng.gauss(1.0, _TEAM_RUSH_SD))
            team_pass = e["pass_yd"] * pass_mult
            team_rush = e["rush_yd"] * rush_mult
            # deal realized TDs to players by TD share (pass TDs = catchers' TDs)
            n_td = side["td"]
            pass_td_n = sum(1 for _ in range(n_td)
                            if rng.random() < e["pass_td"] / max(0.1, e["pass_td"] + e["rush_td"]))
            rush_td_n = n_td - pass_td_n

            def deal(count, share_key, tot_key):
                out = [0] * len(ps)
                denom = tot[tot_key]
                for _ in range(count):
                    r = rng.random() * denom
                    acc = 0.0
                    for i, p in enumerate(ps):
                        acc += p[share_key]
                        if r < acc:
                            out[i] += 1
                            break
                return out
            rec_tds = deal(pass_td_n, "rec_td", "rec_td")
            rush_tds = deal(rush_td_n, "rush_td", "rush_td")

            # Every player's draws first: in the regular season the carries and
            # the targets are REALLOCATED among teammates rather than conjured,
            # so the draws are normalized against the team before they are
            # dealt (see below) and the sums hold to the yard.
            rn, ypc, rr = {}, {}, {}
            for i, p in enumerate(ps):
                if p["rush_yd"] > 0:
                    rr[i] = _shock(rng, shock or _RUSH_LSD)
                if p["rec_yd"] > 0:
                    # One draw for the TARGETS (catches and yards move together),
                    # a second for yards per catch: receptions are the steadier
                    # stat (CV 0.58 against 0.70), and one shared multiplier
                    # cannot give them different spreads.
                    rn[i] = _shock(rng, shock or _REC_LSD)
                    ypc[i] = 1.0 if shock else _shock(rng, _YPC_LSD)
            n_rush = n_rec = n_recyd = 1.0
            if not shock:
                # A receiver's big day is a teammate's quiet one: the team's
                # passing yards are the quarterback's, and they are split among
                # the catchers, not multiplied. Dealt without this, each
                # player's own noise piled onto the team's and the simulated
                # rushing total came out with a CV of 0.52 against a real
                # 0.42 -- and the receivers' yards no longer summed to the
                # quarterback's, which is the one same-game correlation the
                # market can never price and the sim exists to carry.
                d = sum(p["rush_yd"] * rr[i] for i, p in enumerate(ps) if i in rr)
                n_rush = tot["rush_yd"] / d if d > 0 else 1.0
                d = sum(p["rec"] * rn[i] for i, p in enumerate(ps) if i in rn)
                n_rec = tot["rec"] / d if d > 0 else 1.0
                d = sum(p["rec_yd"] * rn[i] * ypc[i] for i, p in enumerate(ps) if i in rn)
                n_recyd = tot["rec_yd"] / d if d > 0 else 1.0
            for i, p in enumerate(ps):
                L = lines[off + i]
                if p["pass_yd"] > 0:
                    # The quarterback IS his team's passing game: his line is
                    # the team's passing yards (which his catchers split) plus a
                    # sliver of his own -- sacks, scrambles, a backup series. In
                    # an exhibition whether he plays a series or a half is a
                    # coaching decision, so the preseason shock applies instead.
                    qn = _shock(rng, shock or _QB_LSD)
                    L["pass_yd"][s] = p["pass_yd"] / (tot["pass_yd"] or 1) * team_pass * qn
                    L["pass_td"][s] = pass_td_n if p["pass_yd"] / tot["pass_yd"] > 0.7 \
                        else _pois(p["pass_td"] * pass_mult, rng)
                if i in rr:
                    L["rush_yd"][s] = p["rush_yd"] / tot["rush_yd"] * team_rush * rr[i] * n_rush
                if i in rn:
                    L["rec_yd"][s] = p["rec_yd"] / tot["rec_yd"] * team_pass \
                        * (tot["rec_yd"] / (tot["pass_yd"] or 1)) * rn[i] * ypc[i] * n_recyd
                    L["rec"][s] = p["rec"] / (tot["rec"] or 1) * (e["rec"] * pass_mult) * rn[i] * n_rec
                L["td"][s] = rec_tds[i] + rush_tds[i]
            off += len(ps)

    all_ps = list(hp) + list(ap)
    team_of = [home["abbr"]] * len(hp) + [away["abbr"]] * len(ap)

    # PIN each regular-season line to Sleeper's projection times the measured
    # bias (_PROJ_BIAS). Everything above exists for the SHAPE and the joint --
    # possessions, script, points coupling, per-player draws -- and none of it
    # is allowed to move the mean: the pin rescales every array so its mean is
    # the projection's, correlation and skew intact. Without it the dealt
    # volume ran +4.9% on passing yards and +5.2% on receiving yards (week 1
    # 2026, 115 receivers), on top of Sleeper's own optimism.
    if not shock:
        for i, p in enumerate(all_ps):
            L = lines[i]
            for key, bias in _PROJ_BIAS.items():
                proj = p.get(key) or 0.0
                if proj <= 0:
                    continue
                arr = L[key]
                m = sum(arr) / n
                if m > 0:
                    f = proj * bias / m
                    L[key] = [x * f for x in arr]

    def q(arr, f):
        s2 = sorted(arr)
        return s2[min(len(s2) - 1, int(f * len(s2)))]

    p_home = hw / n
    exp_h, exp_a = sum(pts_h) / n, sum(pts_a) / n
    mean_total = sum(totals) / n

    # Ladders off the sim distributions.
    total_ladder = []
    base = round(mean_total)
    for line in [base + d + 0.5 for d in range(-8, 9)]:
        over = sum(1 for t in totals if t > line) / n
        if 0.04 <= over <= 0.96:
            total_ladder.append({"line": line, "over_pct": round(over * 100, 1),
                                 "under_pct": round((1 - over) * 100, 1)})
    spread_ladder = {"home": {}, "away": {}}
    for m in (1, 3, 4, 7, 10, 14):
        spread_ladder["home"][str(m)] = round(100 * sum(1 for x in margins if x >= m) / n, 1)
        spread_ladder["away"][str(m)] = round(100 * sum(1 for x in margins if x <= -m) / n, 1)

    # Player boards + prop ladders. The cutoff for "worth showing" is a fraction
    # of a real game in the preseason: a team runs for 109 yards a side in an
    # exhibition against ~120 in September, split across five backs instead of
    # two, so a 25-yard floor built for the regular season hides the ENTIRE
    # running back and receiver board -- which is exactly the board Kalshi books.
    floor_yd, floor_rec = (10.0, 1.0) if shock else (25.0, 2.5)
    players, props = [], []
    for i, p in enumerate(all_ps):
        L = lines[i]
        row = {"name": p["name"], "pos": p["pos"], "team": team_of[i]}
        for key, lab in (("pass_yd", "pass yds"), ("rush_yd", "rush yds"),
                         ("rec_yd", "rec yds"), ("rec", "receptions")):
            arr = L[key]
            mean = sum(arr) / n
            if mean < (floor_rec if key == "rec" else floor_yd):
                continue
            row[key] = round(mean, 1)
            row[key + "_floor"] = round(q(arr, 0.15), 1)
            row[key + "_ceil"] = round(q(arr, 0.85), 1)
            step = 1 if key == "rec" else 5
            lo = math.floor(mean * 0.7 / step) * step
            for line in [lo + step * j + 0.5 for j in range(0, 7)]:
                over = sum(1 for x in arr if x > line) / n
                if 0.10 <= over <= 0.92:
                    props.append({"player": p["name"], "pos": p["pos"],
                                  "team": team_of[i], "stat": lab,
                                  "line": line, "over_pct": round(over * 100, 1)})
        td1 = sum(1 for x in L["td"] if x >= 1) / n
        if td1 >= (0.05 if shock else 0.12):
            row["td1_pct"] = round(td1 * 100, 1)
            props.append({"player": p["name"], "pos": p["pos"], "team": team_of[i],
                          "stat": "anytime TD", "line": 0.5,
                          "over_pct": round(td1 * 100, 1)})
        if len(row) > 3:
            players.append(row)

    return {
        "home": home["abbr"], "away": away["abbr"],
        "home_name": home.get("name"), "away_name": away.get("name"),
        "date": home.get("date"), "state": home.get("state"),
        "p_home": round(p_home, 4), "p_away": round(1 - p_home, 4),
        "exp_home": round(exp_h, 1), "exp_away": round(exp_a, 1),
        "exp_total": round(mean_total, 1),
        "mean_margin": round(sum(margins) / n, 1),
        "total_ladder": total_ladder, "spread_ladder": spread_ladder,
        "players": players, "props": props, "n_sims": n,
        "_masks": _build_masks(home, away, hp, ap, lines, margins, totals,
                               p_home, n, ladders=ladders, prop_lad=prop_lad),
    }


# ---- Bitmask candidate legs (feeds mlb_sim's SGP machinery) -----------------
def _mask_of(pred, n):
    m = 0
    for i in range(n):
        if pred(i):
            m |= (1 << i)
    return m


def _build_masks(home, away, hp, ap, lines, margins, totals, p_home, n,
                 ladders=None, prop_lad=None):
    """Candidate legs with sim masks. Shape matches mlb_sim's candidates so
    best_same_game / game_bundles run unchanged."""
    cands = []

    def add(typ, label, mask, group, kref=None, avg=None, unit=None, team=None):
        marg = bin(mask).count("1") / n
        if 0.05 <= marg <= 0.96:
            cands.append({"type": typ, "label": label, "mask": mask, "marg": marg,
                          "group": group, "model_pct": None, "kref": kref,
                          # Which club the leg belongs to, for the grid's
                          # one-team selection. ML/spread carry it in the kref;
                          # player props carry it here; totals stay game-level.
                          "side_team": team or (kref or {}).get("team"),
                          "sim_avg": avg, "avg_unit": unit})

    h, a = home["abbr"], away["abbr"]
    add("ML", f"{home.get('name', h)} to win", _mask_of(lambda i: margins[i] > 0, n),
        "ML", kref={"t": "ml", "team": h}, avg=round(sum(margins) / n, 1), unit="pt margin")
    add("ML", f"{away.get('name', a)} to win", _mask_of(lambda i: margins[i] < 0, n),
        "ML", kref={"t": "ml", "team": a}, avg=round(-sum(margins) / n, 1), unit="pt margin")
    mean_total = sum(totals) / n
    # Spread and total legs come off KALSHI'S OWN LADDER when we have it, with the
    # kref that prices them. These used to be three hardcoded margins and three
    # made-up totals carrying no kref at all, so every one of them went out
    # unpriced against a market that books two dozen lines a game -- and a combo
    # cannot walk to the line that lands in a confidence band if the only lines it
    # knows about are the ones it invented.
    sp = (ladders or {}).get("spread") or {}
    margins_h = sp.get(h) or [3, 7, 10]
    margins_a = sp.get(a) or [3, 7, 10]
    import combo_engine as _ce
    for m in margins_h:
        add("Spread", _ce.spread_label(h, m, "points"),
            _mask_of(lambda i, m=m: margins[i] >= m, n), "Spread",
            kref={"t": "spread", "team": h, "by": m},
            avg=round(sum(margins) / n, 1), unit="pt margin")
    for m in margins_a:
        add("Spread", _ce.spread_label(a, m, "points"),
            _mask_of(lambda i, m=m: margins[i] <= -m, n), "Spread",
            kref={"t": "spread", "team": a, "by": m},
            avg=round(-sum(margins) / n, 1), unit="pt margin")
    tl = (ladders or {}).get("total")
    lines_t = tl if tl else [round(mean_total) + d for d in (-4, 0, 4)]
    for nn in lines_t:
        line = nn - 0.5
        add("Total", f"Over {line}", _mask_of(lambda i, L=line: totals[i] > L, n),
            "Total", kref={"t": "total", "n": nn, "over": True},
            avg=round(mean_total, 1), unit="points")
        add("Total", f"Under {line}", _mask_of(lambda i, L=line: totals[i] < L, n),
            "Total", kref={"t": "total", "n": nn, "over": False},
            avg=round(mean_total, 1), unit="points")

    # Player legs come off KALSHI'S OWN LADDER wherever it books one -- with the
    # kref that prices them -- and fall back to an invented line only where it
    # does not. Preseason props exist and are traded (Carson Beck has four rungs
    # with real volume), so a made-up line here would throw away both the price
    # and the market's read on who is even playing.
    prop_lad = prop_lad or {}
    all_ps = list(hp) + list(ap)
    for i, p in enumerate(all_ps):
        L = lines[i]
        nm = p["name"]
        p_team = h if i < len(hp) else a
        key_nm = _nkey(nm)
        for key, lab, step in (("pass_yd", "pass yds", 25), ("rush_yd", "rush yds", 15),
                               ("rec_yd", "rec yds", 15), ("rec", "receptions", 1)):
            arr = L[key]
            mean = sum(arr) / n
            booked = (prop_lad.get((key, key_nm)) or {}).get("rungs") or []
            if booked:
                for ln, _p in booked:
                    add(lab.title(), f"{nm} {ln}+ {lab}",
                        _mask_of(lambda i2, A=arr, l2=ln: A[i2] > l2, n),
                        f"{nm}:{key}", avg=round(mean, 1), unit=lab, team=p_team,
                        kref={"t": "prop", "stat": key, "player": nm, "line": ln})
                continue
            if mean < (3 if key == "rec" else 30):
                continue
            line = (math.floor(mean / step) * step) + 0.5
            add(lab.title(), f"{nm} {line}+ {lab}",
                _mask_of(lambda i2, A=arr, ln=line: A[i2] > ln, n),
                f"{nm}:{key}", avg=round(mean, 1), unit=lab, team=p_team)
        td_booked = (prop_lad.get(("td", key_nm)) or {}).get("rungs") or []
        if td_booked:
            for ln, _p in td_booked:
                k = int(math.ceil(ln))
                add("TD", f"{nm} {k}+ TD",
                    _mask_of(lambda i2, A=L["td"], k2=k: A[i2] >= k2, n),
                    f"{nm}:td", team=p_team,
                    kref={"t": "prop", "stat": "td", "player": nm, "line": ln})
        elif sum(1 for x in L["td"] if x >= 1) / n >= 0.15:
            add("TD", f"{nm} anytime TD",
                _mask_of(lambda i2, A=L["td"]: A[i2] >= 1, n), f"{nm}:td",
                team=p_team)
    # The NO side of every spread and player leg, exactly as the MLB maker has
    # offered it all along (mlb_sim._no_candidates): a fade is a real Kalshi
    # position with its own ask, ticker and settlement, and the mask is the
    # exact complement so its correlations fall out of the same sim. The NFL
    # pool was YES-only, which is why "the spread nearest 80%" had nothing to
    # walk to on a coin-flip game -- the favourite's shortest line tops out
    # near its moneyline -- while "NO - LAC by over 10.5" is that leg. The
    # moneyline and the total already carry their other side.
    import mlb_sim as _ms
    cands.extend(_ms._no_candidates(cands, n))
    return cands


def same_game_parlay(sim, n_legs=3, target=0.5, target_payout=None, max_legs=5):
    """Best correlated same-game parlay for one simulated game, via the shared
    MLB bitmask machinery."""
    import mlb_sim
    return mlb_sim.best_same_game(sim["_masks"], sim["n_sims"], n_legs, target,
                                  target_payout or 0, max_legs)


# ---- Weekly slate board -----------------------------------------------------
import threading as _threading
import time as _time

_cache = {}
_inflight = set()


def _season():
    import clock
    t = clock.today_et()
    return t.year if t.month >= 3 else t.year - 1


def _et_day(iso):
    """ESPN's kickoff ('2026-10-20T00:15Z', UTC) as its EASTERN calendar date,
    'YYYY-MM-DD'. current_week compared the string's own [:10] -- the UTC date
    -- against today in ET, so every night game read a day late: Monday
    night's 8:15 pm ET kickoff is 00:15Z Tuesday, and all of Tuesday the tab
    opened on the finished week (2026-10-20: week 6, every game played, the
    combo maker answering "all started" while week 7's Thursday game was
    listed)."""
    import clock
    import datetime as _dt
    d = iso or ""
    try:
        return _dt.datetime.fromisoformat(d.replace("Z", "+00:00")).astimezone(clock.ET).date().isoformat()
    except ValueError:
        return d[:10]


def current_week(preseason=False, day=None):
    """The week the NFL tab should open on: the first whose games are not all in
    the past (ET). The tab used to default to week 1 forever, which is right for
    a few days a year — the morning after the Hall of Fame game it served one
    already-played exhibition while sixteen games sat under week 2, and the
    board read "no games" until the user guessed the dropdown.

    `day` ('YYYY-MM-DD', Eastern) asks the same question of another date: a
    DraftKings slate's own week is current_week(day=its first kickoff's ET
    date). The tournament builds simulated TODAY's week whatever slate they
    were given: week 8's main slate, queued 2026-10-24, was simulated on week
    7's games and never built, and a Thursday showdown posted on a Monday was
    built on the finishing week's games."""
    import clock
    import nfl_live
    import time as _t2
    today = day or clock.today_et().isoformat()
    last = 4 if preseason else 18
    first_bad = None
    for wk in range(1, last + 1):
        sch = None
        for attempt in (0, 1):
            try:
                sch = nfl_live.schedule(wk, int(_season()),
                                        seasontype=1 if preseason else 2) or []
                break
            except Exception as _e:
                if attempt:
                    # A single failed fetch used to read as "this week has no
                    # games left" and silently skipped it -- one ESPN blip on
                    # week 3 sent the tab to week 4 and an empty board while
                    # sixteen games sat ready to play tonight.
                    errlog.note("NFLG-current-week", _e, path=f"wk{wk}")
                    if first_bad is None:
                        first_bad = wk
                else:
                    _t2.sleep(0.5)
        if sch and not preseason and day is None and all(g.get("date_approx") for g in sch):
            # ESPN dark: the schedule is the Kalshi-derived list, every week the same real games, so week 1 would
            # "match" (the 2026-12-16 ESPN dependency audit). Ask another provider for TODAY's week (data_sources
            # "nfl.current_week", ESPN excluded: Sleeper's documented state endpoint) before trusting that.
            try:
                import data_sources
                res = data_sources.fetch("nfl.current_week", exclude=("espn",))
                # one ledger line says the week came from elsewhere (Fable's review: a bare int said nothing); the
                # ledger throttles a repeated code, and the seam keeps the answer ten minutes
                errlog.note("NFLG-week-source", msg=f"week {res['data']} from {res['source']}"
                            + (f" (stale, {int(res.get('age_s') or 0)} s)" if res.get("stale") else "")
                            + " -- ESPN's schedule is dark")
                return int(res["data"])
            except Exception as _e:
                errlog.note("NFLG-current-week", _e, path="no other source for the week")
        if sch and any(_et_day(g.get("date")) >= today for g in sch):
            # An EARLIER week that failed to answer cannot be ruled out, and it
            # wins over this later confirmed one: its board build re-fetches
            # the schedule (usually recovered by then), and being one week
            # early for a few minutes beats skipping sixteen live games.
            return first_bad if first_bad is not None else wk
    return first_bad if first_bad is not None else last


# --- PRESEASON ----------------------------------------------------------------
# An exhibition has no usable team profile: Sleeper projects nothing in August
# (every field comes back null), so there is no expected production to hand the
# drive engine. Kalshi, however, books a deep ladder on these games -- 24 spread
# markets and 19 totals on the Hall of Fame game -- and a ladder IS an estimate
# of the score.
#
# So preseason games are simulated MARKET-ANCHORED: the level comes from the
# de-vigged ladder, and the engine supplies the JOINT structure a parlay needs
# and a set of independent market prices cannot. That division is the honest one.
# It does not claim an edge on the level -- it claims that the market prices each
# line separately and does not price the correlation between them.
# The PLAYERS come from nfl_preseason, which measured what an exhibition team-game
# actually looks like off Sleeper's preseason STATS feed (the projections feed is
# null in August, the stats feed is not) and distributes it by the inverted usage
# model -- the third quarterback throws more than the first. Where Kalshi books a
# player, his ladder overrides the model for that stat: the market prices THIS
# player in THIS exhibition, which no positional model can match.
#
# The drive engine realizes slightly less than the points it is asked for --
# stable across the range, so it is a bias and not noise, and it is divided out
# rather than left for the caller to wonder about. REMEASURED after the
# game-control tilt and the split home bump landed (the split is x1.05 up and
# /1.05 down, which nets a hair under 1.0, and the tilt's clamps shave a little
# more), and again when the trim was split into _TD_CAL/_FG_CAL (see there),
# raw response under
# preseason conditions:
#
#     asked   30.0   35.0   40.0   46.0   52.0
#     got     28.9   33.6   38.4   44.5   50.3
#     ratio  0.962  0.959  0.960  0.966  0.966
#
# Flat 0.960 through the preseason's working range (36-44 totals), drifting
# to 0.966 only at totals August never sees.
_ENGINE_BIAS = 0.960

# What the engine's own home-field bump is WORTH, in points, measured by running
# two identically-specified teams against each other under preseason conditions
# (player shock + preseason tilt -- this constant is only used on the preseason
# path). With the split 1.05 bump:
#
#     equal points both sides (40-41 totals) -> exp 20.7 vs 19.3, p_home ~0.538
#
# +1.35 points (the bump is a multiplier, so its point value scales with the
# level: +1.0 at a 30 total, +1.6 at 52; 1.35 is the working-range value). It matters when a
# margin is read off a MONEYLINE, because the market's price already contains a
# real home-field edge and the engine then adds its own on top. Subtracting the
# league's measured +0.78 there over-corrected by more than half a point and put
# the simulated home side 1.7pp under the market on 15 of 16 games -- one-signed,
# so a bias rather than noise. What has to come out is what the ENGINE adds.
_ENGINE_HFA_PTS = 1.35

# Share of an injected points split the engine's script lets survive to the
# realized mean margin (comebacks press, leaders kneel). Measured under
# preseason conditions at 0.775/0.787/0.808/0.819/0.795 for asked edges of
# 2/4/6/8/10 -- flat enough for one constant.
_EDGE_KEEP = 0.80


def profile_from_points(abbr, name, points, home, roster=None, props=None):
    """A synthetic team profile that scores `points` a game through the drive
    engine, with a full preseason player board underneath it.

    Everything scales off ONE measured team-game, so the players always sum to
    the team and the team always sums to the market's number."""
    import nfl_preseason as pre
    ask = max(6.0, points) / _ENGINE_BIAS
    scale = ask / pre.PRE_TEAM["points"]
    exp = pre.team_exp(scale)
    tds = exp["pass_td"] + exp["rush_td"]
    exp["fgm"] = tds * pre.TD_FG
    exp["rec_td"] = exp["pass_td"]
    players = []
    if roster:
        try:
            players = pre.stat_lines(roster, scale,
                                     force=[k[1] for k in (props or {})])
            _anchor(players, props, exp)
        except Exception:
            players = []
    return {"abbr": abbr, "name": name, "home": home, "players": players,
            "exp": exp, "preseason": True}


def _anchor(players, props, exp):
    """Rewrite a player's expected stat to the level Kalshi's ladder implies, and
    give the rest of his position group what is left of the team's budget.

    Without the second half this would break the invariant the whole design rests
    on. The market says Carson Beck throws for ~105 in a game the model gives
    Arizona 177 passing yards total; taking that number and leaving the other two
    quarterbacks alone would hand the team 220 and quietly inflate every team-level
    leg the player legs are supposed to correlate WITH."""
    import nfl_preseason as pre
    if not props:
        return
    by_name = {pre._key(p["name"]): p for p in players}
    for (stat, nm), lad in props.items():
        p = by_name.get(nm)
        if not p or stat not in ("pass_yd", "rush_yd", "rec_yd", "rec"):
            continue
        want = pre.implied_mean(stat, lad.get("rungs"))
        if not want or want <= 0:
            continue
        pool = [q for q in players if q["pos"] == p["pos"]]
        tot = sum(q[stat] for q in pool)
        if tot <= 0:
            continue
        want = min(want, 0.85 * tot)            # nobody is the entire position group
        rest = tot - want
        others = sum(q[stat] for q in pool if q is not p)
        p[stat] = want
        if others > 0:
            for q in pool:
                if q is not p:
                    q[stat] *= rest / others


def simulate_preseason(home_ab, away_ab, home_name, away_name, implied, n=2400,
                       seed=None, ladders=None, rosters=None, props=None):
    """Market-anchored simulation of one exhibition. `implied` is
    kalshi_nfl.implied().

    Two grades of anchor, because Kalshi lists the two markets at different
    times. With a LADDER the market supplies both the level and the margin. With
    only a MONEYLINE it supplies the margin alone -- as a win probability, which
    the measured preseason margin distribution converts into points -- and the
    level falls back to the measured league-average exhibition, which is a real
    number rather than a guess and is right on average by construction."""
    import nfl_preseason as pre
    total = implied.get("total")
    total = max(20.0, float(total)) if total else 2.0 * pre.PRE_TEAM["points"]
    margin, fav = implied.get("margin"), implied.get("favourite")
    if margin is None:
        # No spread ladder: read the margin off the moneyline instead.
        p_win = implied.get("p_win") or {}
        p_home = p_win.get(kalshi_canon(home_ab))
        if p_home is None and p_win:
            p_home = 1.0 - (p_win.get(kalshi_canon(away_ab)) or 0.5)
        edge = pre.margin_from_prob(p_home) if p_home else 0.0
    else:
        margin = float(margin)
        edge = margin if fav == home_ab else (-margin if fav == away_ab else 0.0)
    # The market's number already contains the real home-field edge and the
    # engine will add its OWN on top, so the engine's comes back out first --
    # otherwise the home side is favoured twice. (Both anchor grades need this;
    # the ladder path used to skip it.) Then the asked edge is pre-amplified:
    # the script's comebacks and kneel-outs realize only ~80% of an injected
    # points split (measured 0.775-0.819 across the 2-10 point range), which
    # sent every market favourite back compressed toward a coin flip -- a 33c
    # home side came off the sim at 44c on a board whose whole claim on the
    # moneyline is to MATCH the market.
    if edge:
        edge = (edge - _ENGINE_HFA_PTS) / _EDGE_KEEP
    ph = max(6.0, (total + edge) / 2.0)
    pa = max(6.0, (total - edge) / 2.0)
    ros = rosters or {}
    # A player's ladder only belongs to HIS team's profile -- both sides of the
    # game share one Kalshi event, so the props map has to be split by roster.
    def mine(ab):
        names = {_nkey(p["name"]) for p in (ros.get(ab) or [])}
        return {k: v for k, v in (props or {}).items() if k[1] in names}
    return simulate_game(profile_from_points(home_ab, home_name, ph, True,
                                             ros.get(home_ab), mine(home_ab)),
                         profile_from_points(away_ab, away_name, pa, False,
                                             ros.get(away_ab), mine(away_ab)),
                         n=n, seed=seed, ladders=ladders, prop_lad=props,
                         shock=pre.PLAYER_LOGSD)


def _nkey(name):
    import nfl_preseason as pre
    return pre._key(name)


def kalshi_canon(ab):
    """ESPN's abbreviation in Kalshi's spelling. p_win is keyed the way Kalshi
    writes a team (WSH, JAX, LAR), and the schedule is keyed the way ESPN does,
    so a Washington or Jacksonville game would silently read no win probability
    at all and fall back to a pick'em."""
    try:
        import kalshi_nfl
        return kalshi_nfl._canon(ab)
    except Exception:
        return (ab or "").upper()


_BOARD_TTL = 1800
# THE DEEP LAYER on the weekly board. Every regular-season game is also played
# by the play-by-play engine (nfl_deep_sim, both units against each other, its
# level anchored to Kalshi's rest-of-season win totals, this week's roster
# signal on the offence) and the card shows BOTH teams' probabilities from both
# models. The headline blends them at _DEEP_WEIGHT on the deep engine -- a
# judgment the evidence neither supports nor contradicts: in the out-of-sample
# walk-forward (research/reports/nfl_deep_validation.md, 2024-25, 512 games,
# the points-differential ratings standing in for both the market and the
# headline model, since the drive model's Sleeper inputs are not archived) a
# 0.30 market-anchored deep + 0.70 rating scored -0.0015 +/- 0.0013 log loss
# against the rating alone (slightly better, not significant); the anchored
# engine alone -0.0014 +/- 0.0045. (The
# first version quoted an in-sample 0.673 / 0.637 and logged the deep engine to
# a predlog bucket that never recorded a row.) Its raw probability now goes to
# the SHADOW bucket "nfl_deep" (predlog.log_shadow), graded apart from the drive
# model's, so this weight can be earned or cut from a real record. Baseball's
# deep engine entered its headline at 35 on the same reasoning.
# THE REGISTERED READ (2026-12-04, research/data/nfl_deep_weight_read.json; the
# rule research/reports/nfl_deep_weight_rule.md): on the first 100 graded games
# (2026-10-18 to 12-03, 8 weeks) the deep engine led the drive sim on its point
# estimate (+0.0132 nats a game) but not by the 2 SE the rule asked (SE 0.0281,
# clustered by week): INCONCLUSIVE, which the owner's 2026-11-26 resolution
# sends to 0. Improvement NOT ESTABLISHED -- the data still allow up to 0.0666
# nats a game (one-sided 95% bound) -- never "no improvement". The deep figure
# stays on the card and keeps logging to shadow "nfl_deep"; only the registered
# prospective test (the rule's section 6: fresh games, 0.30, three looks) can
# bring the weight back. The DFS engine's own 0.30 (nfl_dfs_engine.DEEP_WEIGHT)
# is a separate, tested constant and does not move.
_DEEP_WEIGHT = 0.0
# Games per matchup for the deep layer. The board builds in a thread inside a
# web worker on a one-core quota, so this is CPU the worker pays: measured
# 2026-10-16 at ~1.0 ms a game, 600 x 14 games is ~8 s per half-hourly
# build (the drive engine's own 16 x 2,400 is 0.4 s). 600 games put +/-2pp of
# Monte Carlo noise on a 30%-weight component; the futures board's numbers
# come from the nightly 2,000-4,000-season run, not from here.
_DEEP_N = 600
# The PC's builds play more (the owner, 2026-10-30: "just increase the
# simulator to 5000"). 600 games leave 1.7-2.3pp of Monte Carlo noise on the
# deep figure -- frozen per matchup by the seed, so it never wobbles between
# refreshes, but re-drawn by ANY change to a profile: a 0.05% nudge to one
# team's level moved it SD 2.2-3.0 points, max 5-7, over 30 seeds (three
# synthetic matchups, 2026-10-30, measured here and by the review). 5,000
# games leave 0.6-0.85. The PC builds the board whenever it is on
# (boardshare.adopt serves its copy); the server's fallback, a web-worker
# thread on one core, keeps _DEEP_N. At 1.2-1.55 ms a game (the dev box, not
# the PC) 14-16 matchups x 5,000 are 85-125 s of CPU: in the boards pass's
# thread it would hold the GIL the other boards build under, and push the
# PC's upload toward the server's pc_grace (tens of seconds of slack in the
# worst phase, by the review's arithmetic). So the PC plays them in up to
# _DEEP_PC_CHILDREN child processes at once (_deep_figures_parallel) -- the
# same function, seed and tables, the thread's figures bit for bit. (Niced on
# Unix only: run_child's os.nice does not exist on Windows, where the PC's
# children run at normal priority, as its other children always have.) The game
# viewer computes its copy of the figure through deep_n() too, so a board and
# a viewer built on one machine, on the same profiles, agree.
_DEEP_N_PC = 5000
_DEEP_PC_CHILDREN = 4


def deep_n():
    """Games per matchup for the deep layer on THIS machine: _DEEP_N_PC in the
    PC worker and every child it starts (pc_worker's __main__ sets
    VIGIL_PC_WORKER; deep_cache.run_child passes the environment on), _DEEP_N
    everywhere else."""
    return _DEEP_N_PC if os.environ.get("VIGIL_PC_WORKER") == "1" else _DEEP_N


def _deep_seed(season, week, home, away):
    # crc32, not hash(): str hashes are randomized per process, so every worker
    # (and the PC) drew a different deep figure
    return zlib.crc32(f"{season}|{week}|{home}|{away}".encode())


def _deep_jobs(jobs):
    """deep_cache.run_child's target: [(home_profile, away_profile, n, seed)] ->
    the nfl_deep_sim.simulate results, in order."""
    import nfl_deep_sim
    return [nfl_deep_sim.simulate(hp, ap, n=n, seed=seed) for hp, ap, n, seed in jobs]


def _deep_figures_parallel(season, week, pairs, profs, n=None):
    """{(home, away): the deep layer's result} for every pair whose profiles both
    exist, played in up to _DEEP_PC_CHILDREN child processes at once
    (deep_cache.run_child) -- the PC's path, off the boards pass's GIL. {} when a
    child fails (ledgered NFLG-deep-children): the caller then plays them in its
    own thread, the same figures, slower."""
    import concurrent.futures
    import deep_cache
    n = deep_n() if n is None else int(n)
    jobs = [((h, a), (profs[h], profs[a], n, _deep_seed(season, week, h, a)))
            for h, a in pairs if h in profs and a in profs]
    if not jobs:
        return {}
    k = max(1, min(_DEEP_PC_CHILDREN, (os.cpu_count() or 2) - 1, len(jobs)))
    chunks = [jobs[i::k] for i in range(k)]
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=k) as ex:
            got = list(ex.map(lambda ch: deep_cache.run_child(
                "nfl_game_sim", "_deep_jobs", [j for _key, j in ch], timeout=900), chunks))
        return {key: res for ch, rs in zip(chunks, got) for (key, _j), res in zip(ch, rs)}
    except Exception as e:
        errlog.note("NFLG-deep-children", e)
        return {}


_DEEP_PROFILES_TTL = 6 * 3600
# `src` / `src_ts` / `factors` say where the profiles came from (the game
# viewer stamps them on its pieces; nothing here reads them).
_deep_prof_cache = {"key": None, "t": 0.0, "profiles": None, "src": None, "src_ts": None, "factors": None}


def anchor_version(profiles):
    """The market-anchor version a set of deep profiles was built under: the stamp the anchor block carries
    from the flip (research/data/deep_anchor_flip.patch; research/reports/deep_anchor_fix.md), 1 for a block
    built before it, None when no profile was anchored at all."""
    for p in (profiles or {}).values():
        a = (p or {}).get("anchor") or {}
        if a.get("source"):
            return int(a.get("version") or 1)
    return None


def _deep_profiles(season, week):
    """This week's unit profiles for the deep layer: the nightly deep run's
    profiles when a run for this season is on disk (the same levels the
    futures board shows), else built from the play-by-play store; the roster
    factor for the week folded in. Cached in-process for six hours so the
    half-hourly board rebuild does not refetch. None when nothing can be
    built -- the board then carries the drive model alone."""
    key = (str(season), int(week))
    hit = _deep_prof_cache
    if hit["key"] == key and hit["profiles"] and _time.time() - hit["t"] < _DEEP_PROFILES_TTL:
        return hit["profiles"]
    import nfl_deep_data
    base, src, src_ts = None, "built", None
    try:
        import deep_cache
        payload, ts = deep_cache.load("nfl_deep")
        # a nightly run built under another market-anchor version is never served after the flip
        # (research/data/deep_anchor_flip.patch): its levels are the old conversion's, so they are rebuilt here
        if (isinstance(payload, dict) and payload.get("profiles") and int(payload.get("season") or 0) == int(season)
                and ts and _time.time() - ts < 36 * 3600
                and anchor_version(payload["profiles"]) in (None, getattr(nfl_deep_data, "ANCHOR_VERSION", 1))):
            base, src, src_ts = payload["profiles"], "nightly", ts
    except Exception as _e:
        errlog.note("NFLG-deep-load", _e)
    if base is None:
        base, _q = nfl_deep_data.build_profiles(int(season))
    try:
        factors = nfl_deep_data.roster_factors(season, week)
    except Exception as _e:
        errlog.note("NFLG-deep-roster", _e)
        factors = {}
    profs = nfl_deep_data.with_roster(base, factors) if factors else base
    hit.update(key=key, t=_time.time(), profiles=profs, src=src, src_ts=src_ts, factors=factors)
    return profs


def board(week=1, preseason=False):
    """Non-blocking weekly slate: cached if fresh, else built in the background
    (Sleeper fetch + 16 drive-engine sims + Kalshi pricing).

    The finished board is published through boardshare so all gunicorn workers
    serve ONE build: kept per-worker, three workers ran three duplicate builds
    of the same slate (tripling the Kalshi fetch load) and the browser's polls
    flapped between "simulating..." and results depending on which worker
    answered."""
    import boardshare
    season = _season()
    key = ("nfl_slate", season, week, bool(preseason))
    name = f"nfl_slate_{season}_w{week}_{int(bool(preseason))}"
    got = boardshare.adopt(name, _cache, key, _BOARD_TTL)   # fresh, a sibling's, or the PC's
    if got is not None:
        return got
    hit = _cache.get(key)
    if key not in _inflight and boardshare.claim(name):
        _inflight.add(key)

        def _bg():
            try:
                import jobs
                with jobs.timed(f"nfl-board:w{week}"):
                    val = _build_board(season, week, preseason=preseason)
                if val is None:
                    # A week with no games (or a feed that came back empty) used
                    # to cache NOTHING, so board() returned None forever and the
                    # route answered "simulating in the background - retry
                    # shortly" for all eternity. Every poll also started ANOTHER
                    # build, so an empty week quietly turned into a thundering
                    # herd of rebuilds. Cache the emptiness, briefly, and say so.
                    val = {"season": season, "week": week, "preseason": bool(preseason),
                           "games": [], "n_games": 0, "empty": True,
                           "note": ("No games found for this week. Preseason runs "
                                    "weeks 1-4 in August; the regular season starts "
                                    "in September.")}
                    _cache[key] = (_time.time() - 1500, val)   # short TTL: retry in ~5m
                    boardshare.put(name, val, age=1500)
                else:
                    _cache[key] = (_time.time(), val)
                    boardshare.put(name, val)
            except Exception as e:
                # An exception used to vanish into the thread, leaving the board
                # None with nothing anywhere saying why.
                errlog.note("NFLG-board-build", e,
                            path=f"s{season} w{week} pre={int(bool(preseason))}")
                print(f"[nfl] board build failed (season={season} week={week} "
                      f"pre={preseason}): {e!r}", flush=True)
                val = {"season": season, "week": week, "preseason": bool(preseason),
                       "games": [], "n_games": 0, "empty": True, "error": str(e),
                       "note": "The slate could not be built; retrying shortly."}
                _cache[key] = (_time.time() - 1680, val)
                boardshare.put(name, val, age=1680)
            finally:
                _inflight.discard(key)
                boardshare.release(name)
        _threading.Thread(target=_bg, daemon=True).start()
    return hit[1] if hit else None


def _preseason_sims(season, week, n):
    """[(sim, suffix)] for the week's exhibitions, market-anchored.

    The regular-season board is seeded by Sleeper projections, which do not
    exist in August; these are anchored to the Kalshi ladder instead and carry a
    full measured player board underneath (nfl_preseason)."""
    import nfl_live, nfl_preseason, kalshi_nfl
    try:
        sched = nfl_live.schedule(week, season, seasontype=1) or []
    except Exception:
        return []
    try:
        idx = kalshi_nfl.index()
    except Exception:
        idx = {}
    try:
        ros = nfl_preseason.rosters(season) or {}
    except Exception:
        ros = {}
    out = []
    for gm in sched:
        h, a = gm.get("home"), gm.get("away")
        # by the date too: an exhibition's two clubs can also meet in the
        # regular season, whose games Kalshi lists weeks ahead
        suffix = _suffix_for(idx, h, a, gm.get("date"))
        imp, lad = None, None
        if suffix:
            try:
                imp = kalshi_nfl.implied(suffix)
                lad = kalshi_nfl.ladders(suffix)
            except Exception as _e:
                errlog.note("NFLG-implied", _e, path=str(suffix))
        if not imp:
            # THIRD grade of anchor: no market at all. Skipping these is how a
            # full 16-game ESPN week rendered as "No games found for this
            # week" whenever the Kalshi index came back empty (a throttled
            # window returns no markets, and a cold instance has no last-good
            # copy to fall back on). The measured league-average exhibition is
            # a real level, and 0.5415 is the engine's own fitted home rate --
            # the game shows up at a neutral prior, marked unpriced, instead
            # of vanishing while the user stares at a checked preseason box.
            ch, ca = kalshi_nfl._canon(h), kalshi_nfl._canon(a)
            imp = {"total": None, "margin": None, "favourite": None,
                   "p_win": {ch: 0.5415, ca: 0.4585}, "source": "none"}
            suffix, lad = None, None
        sim = simulate_preseason(h, a, gm.get("home_name") or h,
                                 gm.get("away_name") or a, imp, n=n, ladders=lad,
                                 rosters={h: ros.get(h), a: ros.get(a)},
                                 props=(lad or {}).get("props"))
        sim["date"] = gm.get("date")
        sim["state"] = gm.get("state")
        sim["_date_approx"] = bool(gm.get("date_approx"))   # a placeholder kickoff is never logged (pregame_loggable)
        sim["implied"] = imp
        out.append((sim, suffix))
    return out


def _build_board(season, week, n=2400, preseason=False):
    import nfl_data
    if preseason:
        sims = [s for s, _suf in _preseason_sims(season, week, n)]
        if not sims:
            return None
        games = None
    else:
        games = nfl_data.week_games(str(season), week)
        if not games:
            return None
        sims = None
    try:
        import kalshi_nfl
        kx = True
    except Exception:
        kx = False
    try:
        import calibrate
        cal = lambda p: max(0.03, min(0.97, calibrate.apply("nfl", p)))
    except Exception:
        cal = lambda p: p

    out, log_rows, deep_rows, book_rows = [], [], [], []

    def _regular_sims():
        # Every regular-season sim is built on KALSHI'S OWN LINES (spread,
        # total and player ladders) so the default same-game parlay carries
        # krefs that price -- exactly what the combo maker gets. Built off the
        # bare projection, as it was, every SGP leg was an invented line with
        # no market behind it ("Rashid Shaheed 30.5+ rec yds", kref null).
        try:
            idx = kalshi_index()
        except Exception as _e:
            errlog.note("NFLG-board-index", _e)
            idx = {}
        # The deep layer's profiles once per build; a failure here costs the
        # deep figures on the cards, never the board.
        profs = None
        try:
            profs = _deep_profiles(season, week)
        except Exception as _e:
            errlog.note("NFLG-deep-profiles", _e)
        # The PC plays every matchup's deep figure at once, in children, before
        # the loop; the server plays each in this thread (deep_n).
        deep_pre = {}
        if profs and os.environ.get("VIGIL_PC_WORKER") == "1":
            try:
                deep_pre = _deep_figures_parallel(season, week, [(h["abbr"], a["abbr"]) for h, a in games], profs)
            except Exception as _e:
                errlog.note("NFLG-deep-children", _e)
        for h, a in games:
            # this game's ladders: the pair on ITS date (a rematch's lines
            # would seed the sim with the other meeting's market)
            lad = _game_ladders(idx, h["abbr"], a["abbr"], h.get("date"))
            sim = simulate_game(h, a, n=n, ladders=lad,
                                prop_lad=(lad or {}).get("props"))
            sim["_book"] = h.get("book")       # the book's line, for nfl_book only
            sim["_date_approx"] = bool(h.get("date_approx"))
            if profs and h["abbr"] in profs and a["abbr"] in profs:
                pre = deep_pre.get((h["abbr"], a["abbr"]))
                if pre is not None:
                    sim["_deep"] = pre
                else:
                    try:
                        import nfl_deep_sim
                        sim["_deep"] = nfl_deep_sim.simulate(
                            profs[h["abbr"]], profs[a["abbr"]], n=deep_n(),
                            seed=_deep_seed(season, week, h["abbr"], a["abbr"]))
                    except Exception as _e:
                        errlog.note("NFLG-deep-sim", _e, path=f"{a['abbr']}@{h['abbr']}")
            yield sim

    # A preseason model has no independent read on the level -- it is anchored TO
    # the market -- so the calibrator, which corrects a model against its own
    # graded record, has nothing to correct and is left out of that path.
    for sim in (sims if preseason else _regular_sims()):
        raw_ph = sim["p_home"]
        if preseason:
            cal_used = lambda p: p
        else:
            cal_used = cal
        ph = cal_used(raw_ph)
        g = {k: sim[k] for k in ("home", "away", "home_name", "away_name", "date",
                                 "state", "exp_home", "exp_away", "exp_total",
                                 "mean_margin", "spread_ladder", "n_sims")}
        deep = sim.get("_deep")
        if deep and not preseason:
            # Both models, both sides, on the card; the headline is the blend.
            g["p_home_model"] = round(ph, 4)
            g["p_away_model"] = round(1 - ph, 4)
            g["p_home_deep"], g["p_away_deep"], g["p_tie_deep"] = deep["p_home"], deep["p_away"], deep["p_tie"]
            g["exp_home_deep"], g["exp_away_deep"] = deep["exp_home"], deep["exp_away"]
            g["exp_total_deep"], g["margin_deep"] = deep["exp_total"], deep["mean_margin"]
            g["deep_n_sims"] = deep["n_sims"]          # 5,000 from the PC, 600 from the server (deep_n)
            g["deep_weight"] = _DEEP_WEIGHT
            ph = (1 - _DEEP_WEIGHT) * ph + _DEEP_WEIGHT * deep["p_home"]
        g["p_home"] = round(ph, 4)
        g["p_away"] = round(1 - ph, 4)
        g["p_home_raw"] = raw_ph
        g["total_ladder"] = [r for r in sim["total_ladder"]
                             if 20 <= r["over_pct"] <= 80][:5] or sim["total_ladder"][:3]
        g["players"] = sim["players"][:10]
        g["props"] = sorted(sim["props"], key=lambda p: -p["over_pct"])[:10]

        # Kalshi moneyline + edge (net of the calibrated prob).
        if kx:
            try:
                # THIS game's market: the pair on the kickoff's date. The pair
                # alone handed the played 11-15 meeting the 11-29 rematch's
                # ticker (kalshi_nfl's module note).
                px = kalshi_nfl.game_prices(sim["home"], sim["away"], sim.get("date"))
            except Exception as _e:
                errlog.note("NFLG-board-prices", _e, path=f"{sim.get('away')}@{sim.get('home')}")
                px = None
            # Nothing is written to the record for a game in play, over, or of
            # unknown kickoff (pregame_loggable): the rows claim to be pre-game
            # and are write-once.
            _pre = pregame_loggable(sim)
            if px:
                # The tickers ride along so the pick recorder can file each
                # straight-up pick as the Kalshi ticket it is and grade it off
                # the settlement (nfl_track): the record used to wait on ESPN's
                # scoreboard, which parks this host for six hours at a time.
                g["kalshi"] = {"home_cents": px["home_cents"], "away_cents": px["away_cents"],
                               "home_ticker": px.get("home_ticker"),
                               "away_ticker": px.get("away_ticker")}
                if px["home_cents"] is not None:
                    g["edge_home"] = round(ph * 100 - px["home_cents"], 1)
                if px["away_cents"] is not None:
                    g["edge_away"] = round((1 - ph) * 100 - px["away_cents"], 1)
                # Log the RAW model prob per side for the calibrator (predlog
                # dedups by ticker, so re-logging a week is harmless), beside the
                # de-vigged price so vs_market can answer for football too.
                _hc, _ac = px.get("home_cents"), px.get("away_cents")
                for side, tk, p, own, opp in (
                        ("home", px.get("home_ticker"), raw_ph, _hc, _ac),
                        ("away", px.get("away_ticker"), 1 - raw_ph, _ac, _hc)):
                    if tk and _pre:
                        # The kickoff rides along: NFL tickers carry only the
                        # DAY, and predlog's closing-line snapshot would
                        # otherwise stop at midnight -- up to 20 hours early.
                        log_rows.append((tk, p, px.get("close"),
                                         predlog.devig(own, opp),
                                         _iso_ts(g.get("date"))))
                        # The deep engine's own record, graded apart from the
                        # drive model's, so its blend weight can be earned.
                        if deep and not preseason:
                            deep_rows.append((tk, deep["p_home"] if side == "home" else deep["p_away"],
                                              px.get("close"), predlog.devig(own, opp),
                                              _iso_ts(g.get("date"))))
                        # DraftKings' line at the same moment (accuracy_gaps.md C1)
                        br = predlog.book_row(tk, sim.get("_book"), side, px.get("close"),
                                              predlog.devig(own, opp), _iso_ts(g.get("date")))
                        if br and not preseason:
                            book_rows.append(br)

        # Model pick (calibrated) + default same-game parlay.
        pick_home = ph >= 0.5
        g["pick"] = {"team": sim["home" if pick_home else "away"],
                     "name": sim["home_name" if pick_home else "away_name"],
                     "pct": round((ph if pick_home else 1 - ph) * 100, 1)}
        try:
            g["sgp"] = same_game_parlay(sim, n_legs=3, target=0.45)
        except Exception as _e:
            errlog.note("NFLG-board-sgp", _e, path=f"{sim['away']}@{sim['home']}")
            g["sgp"] = None
        # The pre-made slip's legs are Kalshi's rungs now, so each one can
        # show the ask it trades at (None where the market has no offer).
        if g.get("sgp") and kx and px and px.get("suffix"):
            try:
                _idx_b = kalshi_index()
                for leg in g["sgp"].get("legs") or []:
                    leg["market_cents"] = kalshi_nfl.price_leg(_idx_b, px["suffix"], leg.get("kref"))
            except Exception as _e:
                errlog.note("NFLG-board-sgp-price", _e)
        out.append(g)

    if log_rows:
        try:
            predlog.init_db()          # safe no-op when already initialized
            # Preseason keeps its OWN bucket. The apply side already refuses to
            # calibrate exhibitions, but the record side did not, so every
            # August game was being graded into the regular-season model's
            # evidence -- and the two are not the same distribution. Measured
            # over 2023-25 (n=147/801): total 38.6 against 45.2, home edge
            # -0.2 against +2.1, and the probability SOURCE differs (Kalshi's
            # own ladder against Sleeper projections). Fitting one temperature
            # across both would learn a blend of two shapes and apply it to
            # games that only ever have one of them. ~65 exhibition games a
            # year against ~285 regular ones, so the contamination would have
            # been steady rather than dramatic, which is worse: it never gets
            # big enough to look obviously wrong.
            predlog.log_many("nfl_pre" if preseason else "nfl", log_rows)
            if deep_rows:
                # a SHADOW bucket: the drive model owns these tickers in
                # predictions (first write wins per ticker), so log_many here
                # recorded nothing -- log_shadow keys on (ticker, model)
                predlog.log_shadow("nfl_deep", deep_rows)
            if book_rows:
                predlog.log_shadow("nfl_book", book_rows)
        except Exception as _e:
            errlog.note("NFLG-build_board", _e)
        # the same rows beside the board: a PC build's only way into the record
        predlog.carry(f"nfl_slate_{season}_w{week}_{int(bool(preseason))}",
                      [("nfl_pre" if preseason else "nfl", log_rows), ("nfl_deep", deep_rows),
                       ("nfl_book", book_rows)])
    out.sort(key=lambda g: g["date"] or "")
    note = ("Drive-level Monte Carlo seeded by Sleeper's matchup-adjusted "
            "projections: alternating possessions with game script, short "
            "fields and OT; player lines are dealt from the simulated team "
            "game, so props and same-game parlays carry real correlation.")
    if preseason:
        note = ("Preseason: the LEVEL comes from Kalshi's de-vigged ladder, because "
                "no projection source covers exhibitions. The engine supplies the "
                "joint structure a parlay needs and a set of separately-priced "
                "lines does not. Player usage is measured off 96 team-games of "
                "last preseason and runs INVERTED -- backups and rookies take the "
                "snaps -- and where Kalshi books a player his ladder sets his level. "
                "No edge is claimed on the total; the edge claimed is on correlation.")
    return {"season": season, "week": week, "engine": "drive", "n_games": len(out),
            "n_sims": n, "games": out, "preseason": bool(preseason), "note": note}


# --- COMBO MAKER ---------------------------------------------------------------
# Baseball's builder, on NFL legs. Everything downstream is already shared: the
# candidates carry the same mask/marg/group/kref shape mlb_sim emits, so
# game_bundles gives correlation-aware same-game stacks and combo_engine does the
# cross-game DP and the price-aware choice. Only the pricing source differs.
def price_cands(cands, suffix, blend=True):
    """Annotate each candidate with its live Kalshi ask and market-blended
    probability, in place -- before bundles are built, so the bundle's joint is
    computed on the number the user is actually shown."""
    import combo_engine
    try:
        import kalshi_nfl
        idx = kalshi_nfl.index()
    except Exception as e:
        errlog.note("NFLG-price-idx", e)
        idx = {}
    quotes = {}
    for c in cands:
        px, q = None, None
        if idx and suffix:
            try:
                px = kalshi_nfl.price_leg(idx, suffix, c.get("kref"))
                q = kalshi_nfl.quote_leg(idx, suffix, c.get("kref"))
            except Exception as e:
                errlog.note("NFLG-price-leg", e, path=str(suffix))
                px, q = None, None
        c["price_cents"] = px
        # The full quote, not None. Passing None here marked every NFL leg
        # untradeable, so combo_engine charged the whole slate at fair value and
        # reported priced_frac 0.0 against a board of live asks.
        quotes[id(c)] = q
    if blend:
        combo_engine.blend_candidates(cands, quotes, sport="nfl")
    # A leg whose game has a player in doubt (availability) takes the
    # market's number outright: the model priced a team that may not take
    # the field. Its own figure stays as marg_model.
    for c in cands:
        if c.get("market_only"):
            ref, _qual = combo_engine.market_reference(quotes.get(id(c)))
            if ref is not None and 0 < ref < 1:
                c.setdefault("marg_model", c.get("marg"))
                c["marg"], c["model_weight"] = ref, 0.0
    return cands


def _iso_ts(s):
    """ESPN's kickoff ('2026-09-13T17:00Z') as an epoch, or None."""
    import kalshi
    try:
        return kalshi._parse_time(s) if s else None
    except (ValueError, TypeError):
        return None


def game_started(g, now=None):
    """Has this slate game kicked off? A game that has cannot be a pre-game
    leg: its sim is stale and its quotes are live-market. Baseball excludes
    these unless explicitly opted into its live engine; NFL has no live engine
    yet, so they are excluded outright -- previously a finished Thursday game
    sat in Friday's builds at its pre-game probabilities."""
    import time as _t5
    import datetime as _dt5
    if (g.get("state") or "").lower() in ("post", "in"):
        return True
    d = g.get("date") or ""
    try:
        return bool(d) and _dt5.datetime.fromisoformat(
            d.replace("Z", "+00:00")).timestamp() + 300 < (now or _t5.time())
    except ValueError:
        return False


def build_parlay(week=1, preseason=False, n_legs=4, target_pct=55, cap_pct=None,
                 target_payout=0, max_legs_per_game=3, max_total_legs=8,
                 legs_mode="prefer", payout_mode="off", conn="or",
                 objective="balanced", n_sims=3000, types=None, game_sel=None,
                 max_bet=False, cap_x=None, abort_cb=None, sides=None,
                 leg_ok=None, payout_basis="fair", frontier_cache=None):
    """One parlay across the week's NFL games, priced against Kalshi.

    `cap_pct` turns the confidence floor into a band exactly as it does in
    baseball: the spread and total ladders now carry every line Kalshi books, so
    the builder walks to the one that lands inside it.

    `max_bet` swaps every target for Kalshi's payout ceiling -- the likeliest
    slip that still collects the full capped payout. See combo_engine.max_bet.

    `sides` restricts the pool to YES legs, NO legs or both (None); `leg_ok`
    is a per-leg rule applied AFTER pricing so it can read the ask;
    `payout_basis="market"` judges the payout target on what Kalshi pays with
    every leg quoted; `frontier_cache` (a dict the caller owns) lets builds
    that differ only in what they CHOOSE share one frontier -- the locked
    payout rungs (nfl_presets) are the consumer, exactly as in baseball."""
    import combo_engine
    import mlb_sim

    floor = max(0.05, min(0.97, target_pct / 100.0))
    ceil = 1.0
    if cap_pct is not None and cap_pct / 100.0 > floor:
        ceil = min(1.0, cap_pct / 100.0)

    _fkey = None
    if frontier_cache is not None:
        _fkey = (week, bool(preseason), target_pct, cap_pct, n_legs, max_legs_per_game,
                 max_total_legs, legs_mode, payout_mode, conn, max_bet, n_sims,
                 tuple(sorted(sides)) if sides else None,
                 tuple(sorted(types)) if types else None,
                 tuple(sorted(map(str, game_sel))) if game_sel else None,
                 leg_ok is None)
    _hit = frontier_cache.get(_fkey) if frontier_cache is not None else None
    if _hit is not None:
        games_bundles, states, n_started, _kick, _pinfo = _hit
        if isinstance(games_bundles, dict):
            return dict(games_bundles)                 # a cached error_hint
    else:
        games_bundles, states, n_started, _kick, _pinfo = _build_frontier(
            week, preseason, n_sims, floor, ceil, n_legs, max_legs_per_game,
            max_total_legs, legs_mode, payout_mode, types, game_sel, max_bet,
            abort_cb, sides, leg_ok)
        if frontier_cache is not None:
            frontier_cache[_fkey] = (games_bundles, states, n_started, _kick, _pinfo)
        if isinstance(games_bundles, dict):
            return games_bundles                       # an error_hint
    if not games_bundles:
        return None
    if max_bet:
        # The ceiling IS the target, so the leg and payout preferences have
        # nothing left to bind.
        targets = {}
        best, meta = combo_engine.max_bet(states, cap=cap_x)
    else:
        targets = {"legs_target": n_legs, "payout_target": target_payout,
                   "legs_mode": legs_mode, "payout_mode": payout_mode, "conn": conn}
        if payout_basis == "market":
            targets["payout_basis"] = "market"
        best, meta = combo_engine.choose(states, objective=objective, **targets)
    if not best:
        return None
    item = mlb_sim._mixed_item(best["sel"], games_bundles,
                               None if max_bet else
                               (target_payout if payout_mode != "off" else None))
    # Tickets and kickoffs on every leg, so the slip can be logged and graded
    # by sliplog exactly like a baseball slip.
    import kalshi_nfl
    try:
        _idx = kalshi_nfl.index() or {}
    except Exception as _e:
        errlog.note("NFLG-stamp-idx", _e)
        _idx = {}
    for grp in item.get("groups") or []:
        for leg in grp.get("legs") or []:
            tk, close = kalshi_nfl.ticker_leg(_idx, grp.get("suffix"),
                                              leg.get("kref"))
            leg["ticker"], leg["close_time"] = tk, close
            leg["start_ts"] = _kick.get(grp.get("suffix"))
    for k, v in meta.items():
        if k != "objective" and v is not None:
            item[k] = v
    item["objective"] = "max_bet" if max_bet else objective
    if payout_basis == "market":
        item["payout_basis"] = "market"
    item["legs_target"] = None if max_bet else (n_legs if legs_mode != "off" else None)
    if max_bet:
        # Same trap as baseball: _mixed_item's payout_reached defaults to True
        # with no fair-payout target, which would claim every max bet succeeded.
        item["payout_reached"] = meta.get("cap_reached")
        item["target_payout_x"] = None
    item["leg_floor_pct"] = round(floor * 100, 1)
    item["leg_cap_pct"] = round(ceil * 100, 1) if ceil < 1.0 else None
    item["preseason"] = bool(preseason)
    item["excluded_started"] = n_started or None
    item["excluded_unpriced"] = _pinfo.get("excluded_unpriced") or None
    item["drift_market_only"] = _pinfo.get("drift") or None
    _av = _pinfo.get("availability") or {}
    item["availability"] = [f for grp in item.get("groups") or []
                            for f in _av.get(grp.get("suffix"), [])] or None
    item["pricing_unavailable"] = not _pinfo.get("priced_ok")
    item["cost_x"] = round(best["cost"], 4)
    item["market_payout_x"] = round(best["payout"], 2) if best["payout"] else None
    item["ev_pct"] = round(best["ev"] * 100, 1) if best["ev"] is not None else None
    item["kelly_pct"] = round(combo_engine.kelly(best["prob"], best["cost"]) * 100, 2)
    item["priced_frac"] = round(best["priced_frac"], 2)
    item["priced_legs"] = best["priced"]
    if not max_bet:
        item["alternatives"] = combo_engine.compare(states, best, **targets)
    item["n_sims"] = n_sims
    # The real Kalshi payout off the legs' asks, fees in -- the block every
    # other maker (baseball, college, UFC) carries and this one did not, so
    # every NFL slip rendered "pays -" and was filed in the slip ledger with
    # no payout, which is a ledger that cannot report an ROI.
    import combo_engine
    payout, priced, total = 1.0, 0, 0
    for grp in item.get("groups") or []:
        for leg in grp.get("legs") or []:
            total += 1
            c = leg.get("market_cents")
            if c and 0 < c < 100:
                leg["market_payout_x"] = round(100.0 / c, 2)
                payout *= 100.0 / c
                priced += 1
            else:
                leg["market_payout_x"] = None
    # One combo fee on the basket, not a taker fee per leg (combo_cost).
    net = combo_engine.combo_net_payout(payout) if priced else None
    item.update({"kalshi_payout_x": round(payout, 2) if priced else None,
                 "kalshi_payout_net_x": round(net, 2) if priced else None,
                 "kalshi_priced": priced, "kalshi_total_legs": total,
                 "kalshi_full": priced == total and priced > 0})
    return item


# WHO MAY NOT PLAY. Sleeper's early-week projection assumes everyone plays:
# read 2026-10-19 for week 7, Lamar Jackson (missed weeks 5 and 6, Tyler
# Huntley the projected and real starter both weeks) was back at 272 passing
# yards with Huntley at 0, and Baker Mayfield (missed weeks 5-6) at 207;
# nine teams carried 15-34% of their projected points on players tagged
# Out/IR/Doubtful. By kickoff Sleeper settles it (weeks 4-5: no player
# projected for 8+ PPR sat out), but the owner builds slips mid-week. The
# market prices that doubt and the model does not. His own legs are left
# out, and the legs his absence would move take Kalshi's number (model weight
# 0): when he is a QUARTERBACK, the game's moneyline, spreads and totals and
# every leg of his team's players; otherwise only his position group's legs
# on his team (backs for a back; receivers and tight ends for either) -- a
# missing back's carries go to the next back, so the team's level barely
# moves while the backup's line is wrong, and only a quarterback change moves
# a game line by points rather than fractions of one (the scope is that
# convention, not a measurement; the graded rung log judges it). A player
# is in doubt when Sleeper still projects him as a real part of the plan
# (a quarterback >= 100 passing yards, anyone else >= 40 rushing + receiving)
# AND he carries an out-type tag, or a Questionable tag after missing his
# team's last game. The tag clears, or Sleeper moves the projection to the
# backup, and the game is the model's again.
_AVAIL_OUT = frozenset(("Out", "Doubtful", "IR", "PUP", "Sus", "NA", "DNR"))
_AVAIL_GROUP = {"QB": "QB", "RB": "RB", "WR": "REC", "TE": "REC"}
_AVAIL_QB_YDS = 100.0
_AVAIL_SKILL_YDS = 40.0


def availability(season, week, teams=None, hist=None):
    """{team: [{"name", "pos", "injury", "missed_last", "why"}]} for the week's
    players in doubt (see above). `teams` (nfl_data.week_teams) and `hist`
    (nfl_usage.history) are for tests; production reads both, and a history
    that cannot be read leaves only the out-type tags."""
    import nfl_data
    if teams is None:
        teams = nfl_data.week_teams(str(season), week) or {}
    if hist is None and int(week) > 1:
        try:
            import nfl_usage
            hist = nfl_usage.history(int(season), int(week)) or {}
        except Exception as e:
            errlog.note("NFLG-avail-hist", e)
            hist = {}
    hist = hist or {}
    out = {}
    for ab, t in (teams or {}).items():
        # the box keeps Sleeper's own team codes (WAS, JAC, LA); compare canon
        played = [w for w in sorted(hist, reverse=True)
                  if any(nfl_data._canon(v[0]) == ab for v in (hist[w].get("pl") or {}).values())]
        last = hist[played[0]]["pl"] if played else None
        for p in t.get("players") or []:
            tag = p.get("injury")
            if not tag:
                continue
            big = (p.get("pass_yd") or 0) >= _AVAIL_QB_YDS if p.get("pos") == "QB" \
                else (p.get("rush_yd") or 0) + (p.get("rec_yd") or 0) >= _AVAIL_SKILL_YDS
            if not big:
                continue
            missed = None if last is None else (p.get("pid") or "") not in last
            if tag in _AVAIL_OUT:
                why = f"tagged {tag}"
            elif tag == "Questionable" and missed:
                why = "Questionable after missing the last game"
            else:
                continue
            out.setdefault(nfl_data._canon(ab), []).append(
                {"name": p.get("name"), "pos": p.get("pos"), "injury": tag, "missed_last": missed, "why": why})
    return out


def _avail_scope(cands, doubt, pos):
    """Apply the availability rule (see _AVAIL_OUT) to one game's legs in
    place: returns the legs kept, the in-doubt players' own legs gone, the
    legs their absence would move marked market_only. `doubt` is
    {team: [flags]} for the game's clubs, `pos` {(team, name): position}."""
    gone = {f["name"] for fl in doubt.values() for f in fl}
    qb = {tm for tm, fl in doubt.items() if any(f.get("pos") == "QB" for f in fl)}
    groups = {(tm, _AVAIL_GROUP.get(f.get("pos"))) for tm, fl in doubt.items() for f in fl}
    kept = []
    for c in cands:
        pl = (c.get("kref") or {}).get("player")
        if pl in gone:
            continue
        tm = _canon_team(c.get("side_team"))
        if qb and c["type"] in ("ML", "Spread", "Total"):
            c["market_only"] = True
        elif pl and (tm in qb or (tm, _AVAIL_GROUP.get(pos.get((tm, pl)))) in groups):
            c["market_only"] = True
        kept.append(c)
    return kept


def drift_types(now=None):
    """{leg type: gap} the drift alarm rings on in its latest fresh pass
    (nfl_props_log.drift): those legs price at Kalshi's number. The alarm's
    first week (2026-10-22, week 7): rushing yards, the model 4.4 points under
    Kalshi's mid over 127 rungs in 12 games -- on the low rungs, where the
    sim's rushing spread (fitted on every rusher) leaves a featured back too
    much mass near zero. Until the model is fixed, that gap must not read as
    edge on a slip."""
    import time as _t6
    import deep_cache
    import nfl_props_log as _npl
    d, _ts = deep_cache.load(_npl.DRIFT_KEY)
    now = _t6.time() if now is None else now
    if not d or now - (d.get("ts") or 0) > _npl.DRIFT_FRESH_S:
        return {}
    return {t: v["gap"] for t, v in (d.get("by_type") or {}).items() if _npl.alarmed(v)}


def _canon_team(ab):
    import nfl_data
    return nfl_data._canon(ab) if ab else ab


def _pair_teams(g):
    """The two clubs of a slate game, in nfl_data's codes."""
    return [_canon_team(x) for x in str(g.get("pair") or "").split("@") if x]


def _cap_pool(cands, k):
    """The `k` legs a capped game pool keeps: the most liquid (fillable, then
    market quality to a tenth), and among those an even spread over the
    probability band, likeliest to longest.

    The cap used to keep the biggest model-vs-price gap first -- the selection
    the blend's own note calls the winner's curse: the legs where the model
    is most wrong are the ones it disagrees with most. Measured 2026-10-19 on
    Monday night's fully posted game (the cap binds on every game once the
    props post, i.e. on game day): the kept legs carried a 2.8c mean gap
    against 0.9c for the 137 dropped, and none of the game's 21 spreads or 16
    totals survived. This keeps nothing on the gap."""
    def liq(c):
        return (not c.get("fillable", False), -round(c.get("market_quality") or 0.0, 1))
    ranked = sorted(cands, key=liq)
    cut = liq(ranked[k - 1])
    pool = sorted((c for c in ranked if liq(c) <= cut), key=lambda c: -(c.get("marg") or 0.0))
    if len(pool) > k:
        step = len(pool) / float(k)
        pool = [pool[int(i * step)] for i in range(k)]
    return pool


def _build_frontier(week, preseason, n_sims, floor, ceil, n_legs, max_legs_per_game,
                    max_total_legs, legs_mode, payout_mode, types, game_sel, max_bet,
                    abort_cb, sides, leg_ok):
    """The expensive half of build_parlay: the slate's sims, priced and
    banded, bundled per game and swept into the frontier. Returns
    (games_bundles, states, n_started, kickoffs, pricing) -- or (error_hint
    dict, None, n_started, {}, pricing) when nothing can be built -- so the
    chooser can be run many times over one frontier (build_parlay's
    frontier_cache). `pricing` is {"priced_ok", "excluded_unpriced"}: whether
    Kalshi's index answered, and how many legs it does not list."""
    import combo_engine
    import mlb_sim
    import time as _t5

    games = _slate_sims(week, preseason, n_sims)
    _now = _t5.time()
    n_started = sum(1 for g in games if game_started(g, _now))
    games = [g for g in games if not game_started(g, _now)]
    if not games:
        return {"error_hint": "all_started", "n_started": n_started}, None, n_started, {}, {}
    try:
        _idx_up = bool(kalshi_index())
    except Exception as e:
        errlog.note("NFLG-parlay-index", e)
        _idx_up = False
    pinfo = {"priced_ok": _idx_up, "excluded_unpriced": 0, "availability": {}, "drift": {}}
    dtypes = {}
    if not preseason:
        try:
            dtypes = drift_types()
        except Exception as e:
            errlog.note("NFLG-drift-read", e)
    pinfo["drift"] = {t: round(100 * g, 1) for t, g in dtypes.items()}
    avail, apos = {}, {}
    if not preseason:
        try:
            import nfl_data
            _teams = nfl_data.week_teams(str(_season()), week) or {}
            avail = availability(_season(), week, teams=_teams)
            apos = {(nfl_data._canon(ab), p.get("name")): p.get("pos")
                    for ab, t in _teams.items() for p in t.get("players") or []}
        except Exception as e:
            errlog.note("NFLG-avail", e)
    # Grid selection: "base" keeps the whole game, "base:TEAM" keeps one club's
    # legs only -- exactly baseball's semantics. `base` may be the Kalshi suffix
    # or the AWY@HOM pair, because a game with no market yet has no suffix but
    # is still pickable.
    sel_map = {}
    for tok in (game_sel or ()):
        base, _, team = str(tok).partition(":")
        if base:
            sel_map[base] = team or True
    games_bundles = []
    for g in games:
        # Same supersede boundary as baseball: a build that lost the combo
        # slot stops here, before paying for another game, so an NFL build
        # and an MLB build can never grind the shared core together.
        if abort_cb is not None and abort_cb():
            raise RuntimeError("superseded by a newer build")
        team_only = None
        if sel_map:
            v = sel_map.get(g["suffix"] or "", sel_map.get(g.get("pair") or ""))
            if v is None:
                continue
            if v is not True:
                team_only = v
        cands = [dict(c) for c in g["cands"]
                 if (types is None or c["type"] in types)
                 and (sides is None or c.get("side", "yes") in sides)]
        if not cands:
            continue
        # Players in doubt (availability): their own legs out, the legs their
        # absence would move at Kalshi's number (_avail_scope).
        doubt = {tm: avail[tm] for tm in _pair_teams(g) if tm in avail}
        for c in cands:                          # a type the drift alarm rings on
            if c["type"] in dtypes:
                c["market_only"] = True
        if doubt:
            cands = _avail_scope(cands, doubt, apos)
            pinfo["availability"][g["suffix"] or g.get("pair")] = [
                dict(f, team=tm) for tm, fl in doubt.items() for f in fl]
        price_cands(cands, g["suffix"])
        # A caller-supplied per-leg rule, after pricing so it can read the
        # ask (the locked recipes keep only the rung they are about).
        if leg_ok is not None:
            cands = [c for c in cands if leg_ok(c)]
        # ONLY LEGS KALSHI LISTS, the rule baseball, college and UFC already
        # keep: a leg with no market cannot go in Kalshi's combo builder, and
        # this maker used to keep them at fair value (EV-neutral), so a slip
        # could carry a row nobody can place. 2026-10-19, week 7, the default
        # 4-leg slip under an 80% cap held "NO - Kenyon Sadiq anytime TD", no
        # market, beside three priced legs. Only while the index answers: an
        # empty index (a throttled window) keeps the model-only pool and the
        # slip says so (pricing_unavailable).
        if pinfo["priced_ok"]:
            n_all = len(cands)
            cands = [c for c in cands if c.get("price_cents")]
            pinfo["excluded_unpriced"] += n_all - len(cands)
        if team_only:
            # One club selected: keep that club's legs. Totals and other
            # game-level legs drop with the other side, matching baseball.
            cands = [c for c in cands if c.get("side_team") == team_only]
        cands = [c for c in cands if floor <= c["marg"] <= ceil]
        # The NFL ladder is WIDE -- Kalshi books two dozen spreads and nineteen
        # totals a side -- and same-game bundling is combinatorial in the
        # per-game pool: an uncapped pool put C(100+,4) mask-ANDs inside one
        # Build click and hung it for minutes. MLB never needed this cap
        # because its ladders are a quarter the width. Which forty: see
        # _cap_pool (the most liquid, spread evenly over the band).
        if len(cands) > 40:
            cands = _cap_pool(cands, 40)
        # Same optimism bound as baseball: a max bet multiplies prices, so a leg
        # the model likes far more than the market can carry the slip alone.
        if max_bet:
            cands = [c for c in cands
                     if combo_engine.stackable(c["marg"], c.get("price_cents"))]
        if not cands:
            continue
        # Floor of 1, not 2 -- same bug as baseball carried. With same-game off
        # the caller passes max_legs_per_game=1 and a floor of 2 stacked anyway.
        depth = max(1, min(max_legs_per_game, max(n_legs, 3), max_total_legs))
        bundles = mlb_sim.game_bundles(cands, g["n"], max_legs=depth)
        if bundles:
            games_bundles.append((g["label"], bundles, g["suffix"]))
    if not games_bundles:
        return None, None, n_started, {}, pinfo
    # One leg per game on a one-game board cannot reach two legs, and that is a
    # sentence the caller should be able to say rather than shrug at.
    if len(games_bundles) < 2 and max_legs_per_game <= 1:
        return ({"error_hint": "single_game_no_stack",
                 "n_games_available": len(games_bundles)}, None, n_started, {}, pinfo)
    # Demand-driven DP depth, same as baseball: the NFL ladder is the widest
    # board here (~24 bundles a game across 16 games), so paying for leg counts
    # nobody asked for is exactly where this used to hang.
    _dp = combo_engine.dp_legs(
        n_legs, "off" if max_bet else legs_mode, max_total_legs,
        payout_mode="require" if max_bet else payout_mode)
    states = combo_engine.frontier(games_bundles, max_total_legs=_dp, net=True)
    _kick = {g["suffix"]: _iso_ts(g.get("date")) for g in games if g.get("suffix")}
    return games_bundles, states, n_started, _kick, pinfo


_SIMS_TTL = 1800


def _slate_sims(week, preseason, n_sims):
    """[{label, suffix, cands, n}] for the week -- market-anchored in preseason,
    profile-driven in the regular season.

    SHARED AND CACHED, which is baseball's biggest combo-maker lesson ported
    over: this used to re-simulate all sixteen games inside every Build click,
    in whichever worker caught the request -- ~17s a click, times three workers
    each paying their own. The finished sims go to the shared store with the
    board TTL, so the first Build (or the warmer) pays once and every
    subsequent Build on every worker answers in about a second. Prices are NOT
    baked in: price_cands fetches live Kalshi quotes at build time, exactly
    like baseball's cached game sims."""
    import boardshare
    import nfl_live
    import time as _t3
    season = _season()
    # sims5: the pool carries the NO side of every spread and player leg
    # (sims4 added Kalshi's rungs and krefs); an older cache must not be served.
    name = f"nfl_parlay_sims5_{season}_w{week}_{int(bool(preseason))}_{n_sims}"
    disk, _age = boardshare.get(name, boardshare.pc_grace(_SIMS_TTL))
    if disk is not None:
        return disk
    if not boardshare.claim(name):
        # A sibling is already simulating this exact slate. Waiting for its
        # answer beats running a duplicate 17-second build on the same CPU.
        deadline = _t3.time() + 120
        while _t3.time() < deadline:
            disk, _age = boardshare.get(name, _SIMS_TTL)
            if disk is not None:
                return disk
            _t3.sleep(1.5)
        # the builder died; fall through and build it ourselves
    try:
        out = []
        try:
            sched = nfl_live.schedule(week, season,
                                      seasontype=1 if preseason else 2) or []
        except Exception as _e:
            errlog.note("NFLG-parlay-sched", _e)
            sched = []
        idx = {}
        try:
            idx = kalshi_index()
        except Exception as _e:
            errlog.note("NFLG-parlay-index", _e)
            idx = {}
        for gm in sched:
            h, a = gm.get("home"), gm.get("away")
            # the pair on the game's date: every leg's kref, ticker and kickoff
            # (the presets, the props log's model rungs) hang off this suffix
            suffix = _suffix_for(idx, h, a, gm.get("date"))
            imp = lad = None
            if suffix:
                try:
                    import kalshi_nfl
                    imp = kalshi_nfl.implied(suffix)
                    lad = kalshi_nfl.ladders(suffix)
                except Exception as _e:
                    errlog.note("NFLG-implied", _e, path=str(suffix))
            if preseason:
                if not imp:
                    # Same third-grade anchor as the board: a game with no
                    # market plays at the measured league-average level,
                    # unpriced, instead of silently vanishing from the maker.
                    import kalshi_nfl
                    ch, ca = kalshi_nfl._canon(h), kalshi_nfl._canon(a)
                    imp = {"total": None, "margin": None, "favourite": None,
                           "p_win": {ch: 0.5415, ca: 0.4585}, "source": "none"}
                    suffix, lad = None, None
                import nfl_preseason
                try:
                    ros = nfl_preseason.rosters(season) or {}
                except Exception:
                    ros = {}
                sim = simulate_preseason(h, a, gm.get("home_name") or h,
                                         gm.get("away_name") or a, imp,
                                         n=n_sims, ladders=lad,
                                         rosters={h: ros.get(h), a: ros.get(a)},
                                         props=(lad or {}).get("props"))
            else:
                import nfl_data
                pair = next(((th, ta) for th, ta in
                             (nfl_data.week_games(str(season), week) or [])
                             if th.get("abbr") == h and ta.get("abbr") == a), None)
                if not pair:
                    continue
                # prop_lad was never passed here, so every regular-season
                # player leg in the combo maker was an INVENTED line with no
                # kref: unpriced against a book that had the exact rung
                # (Jahmyr Gibbs anytime TD sat at 72c with 2,200 contracts
                # traded while the maker carried him at the model's number,
                # unfillable, ticketless -- and a slip with any player leg
                # could never be logged or graded). Measured on the 2026
                # week-1 slate: 1,553 player legs carried a kref with the
                # ladder against 0 without it.
                sim = simulate_game(pair[0], pair[1], n=n_sims, ladders=lad,
                                    prop_lad=(lad or {}).get("props"))
            out.append({"label": f"{gm.get('away_name') or a} @ {gm.get('home_name') or h}",
                        "suffix": suffix, "pair": f"{a}@{h}",
                        "state": gm.get("state"), "date": gm.get("date"),
                        "cands": sim["_masks"], "n": sim["n_sims"]})
        if out:
            boardshare.put(name, out)
    finally:
        boardshare.release(name)
    return out


def kalshi_index():
    import kalshi_nfl
    return kalshi_nfl.index()


def _game_ladders(idx, home, away, kickoff):
    """kalshi_nfl.ladders() for THIS game (its pair on its kickoff's date), or
    None when Kalshi has not listed it (or the read failed -- logged, never
    raised: an unpriced sim beats no sim)."""
    suffix = _suffix_for(idx, home, away, kickoff)
    if not suffix:
        return None
    try:
        import kalshi_nfl
        return kalshi_nfl.ladders(suffix)
    except Exception as _e:
        errlog.note("NFLG-ladders", _e, path=str(suffix))
        return None


_UNDATED = object()


def _suffix_for(idx, home, away, kickoff=_UNDATED):
    """Kalshi event suffix for a game: its team pair on its kickoff's Eastern
    date (kalshi_nfl.match_suffix; a kickoff of None is unpriced).

    The pair alone was the match until 2026-12-04, and a pair is not a game:
    division rivals meet twice, and the week-11 board priced a played JAX @ TEN
    off the 11-29 rematch's ticker. Called WITHOUT a kickoff -- only frozen
    nfl_dfs_sim's preseason pool does, which may not be edited -- it takes the
    pair only when Kalshi lists that pair once (kalshi_nfl.unique_suffix):
    two listings were a coin flip by index order."""
    import kalshi_nfl
    if kickoff is _UNDATED:
        return kalshi_nfl.unique_suffix(idx, home, away)
    return kalshi_nfl.match_suffix(idx, home, away, kickoff)


def pregame_loggable(g, now=None):
    """May a PRE-GAME number for this slate game be written to the record now?
    Only while ESPN still calls it "pre", its kickoff is ESPN's own (never the
    Kalshi-derived schedule's 23:00Z placeholder, `date_approx`, which can sit
    hours after the real kickoff) and that kickoff is still ahead.

    predlog's rows are write-once and claim to be pre-game: the row for
    KXNFLGAME-26NOV29TENJAC was written 2026-11-19 with an event time four days
    in the past, a played game's simulation that no later build could replace.
    A game in play or over shows on the card; it is never logged."""
    import time as _t6
    if (g.get("state") or "").lower() != "pre":
        return False
    if g.get("date_approx") or g.get("_date_approx"):
        return False
    ko = _iso_ts(g.get("date"))
    return ko is not None and ko > (_t6.time() if now is None else now)
