"""Where an NFL projection comes from, named on every NFL payload (2026-12-02; research/reports/nfl_projection_map.md).

The NBA side did this in `nba_matchup.projection_meta` (research/reports/nba_projection_audit.md): on 2026-12-01 two
NBA screens showed two builds' figures for the same player and neither said which. The NFL side has MORE routes to one
player's number -- the slate and combo maker read Sleeper through `nfl_data`, the week board, Pick 6 and the DFS sheet
read it through `nfl_dfs_sim.weekly_games` (with the recent-usage re-split), the tournament boards play the deep engine,
the viewer plays it again -- and none of them said which. This module does not move a number. It names, per surface:

  surface, model, version, data_ts (when the inputs were read), projection_ts (when the figures were made), the
  adjustments in force (each applied / not applied, and why), and the validation status as the record stands.

One builder per surface, each reading what the payload (or the board file) already knows; a surface that cannot say
a time says so (`None`), never invents one. `line(meta)` is the one-line label the screens show:

    Projection: <model> · data <time MT> · <validation>

static/nflproj.js draws the same line in the browser from the same fields (a guard runs both on one meta).
"""
import time

import errlog

META_VERSION = 1

# status -> the word the line shows. The text beside it is the surface's own sentence.
STATUS_WORD = {"tested": "tested", "partly": "partly tested", "negative": "tested: trails the market",
               "untested": "not validated", "recorder": "recorder, not a model", "screen": "a screen of other models"}


def _mt(ts):
    """'Dec 2 3:41 PM' in the owner's Mountain time, or None."""
    if ts is None:
        return None
    try:
        import clock
        import datetime
        d = datetime.datetime.fromtimestamp(float(ts), clock.MT)      # no %-d / %-I: the PC is Windows
        return f"{d.strftime('%b')} {d.day} {d.hour % 12 or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"
    except Exception as e:
        errlog.note("NFLPROJ-mt", e)
        return None


def adj(name, applied, note):
    """One adjustment: `applied` True / False / None (None: not known to this payload)."""
    return {"name": name, "applied": applied, "note": note}


def meta(surface, model, version, projection_ts=None, data_ts=None, data_basis=None, adjustments=(), status="untested",
         validation="", also=None):
    """The projection_meta block. `data_ts` is when the INPUTS were read (Sleeper, Kalshi, ESPN), `projection_ts`
    when the figures were made; either is None when the surface cannot say."""
    out = {"meta_version": META_VERSION, "surface": surface, "model": model, "version": version,
           "projection_ts": (int(projection_ts) if projection_ts else None),
           "data_ts": (int(data_ts) if data_ts else None), "data_basis": data_basis,
           "adjustments": [dict(a) for a in adjustments],
           "validation": {"status": status, "text": validation}}
    if also:
        out["also"] = dict(also)
    return out


def line(m, now=None):
    """'Projection: <model> · data <time MT> · <validation>' (the label the screens carry)."""
    if not isinstance(m, dict):
        return ""
    ts = m.get("data_ts") or m.get("projection_ts")
    when = _mt(ts) if ts else "time not recorded"
    word = STATUS_WORD.get((m.get("validation") or {}).get("status"), "not validated")
    return f"Projection: {m.get('model')} · data {when} MT · {word}"


def _mtime(name):
    try:
        import boardshare
        return boardshare.mtime(name)
    except Exception as e:
        errlog.note("NFLPROJ-mtime", e, path=str(name))
        return None


def _gs():
    import nfl_game_sim
    return nfl_game_sim


# ---- the slate and what reads it ---------------------------------------------------------------------------------
def slate(data, season=None, week=None, preseason=False):
    """/api/nfl/slate and, through the same board, the combo maker and Best Bets (their legs are this board's)."""
    g = _gs()
    pre = bool(preseason or (data or {}).get("preseason"))
    # a caller with no payload (the parlay route, the presets) still names THIS season's and week's board file: with
    # None in the name the file was never found and the label read "time not recorded"
    season = season or (data or {}).get("season") or g._season()
    week = week or (data or {}).get("week") or g.current_week(pre)
    ts = _mtime(f"nfl_slate_{season}_w{week}_{int(pre)}")
    a = [adj("sleeper_pin", not pre, f"each player's line is pinned to Sleeper's projection x the measured bias {g._PROJ_BIAS}"
             if not pre else "preseason: no Sleeper line; the level is Kalshi's ladder"),
         adj("defence_factor", not pre, f"opponent scoring defence at the residual exponent {g._DEF_EXP} (Sleeper already "
             f"prices part of it), clamped to {g._DEF_CLAMP}" if not pre else
             "preseason: the club ratings that feed it exist only for the regular-season board, so the multiplier is 1.0"),
         adj("td_fg_trims", True, f"drive rates trimmed by _TD_CAL {g._TD_CAL} and _FG_CAL {g._FG_CAL} (in-season constants)"
             if not pre else f"preseason: the 2025 trims its own constants were measured through, _TD_CAL_PRE {g._TD_CAL_PRE} "
             f"and _FG_CAL_PRE {g._FG_CAL_PRE}"),
         adj("kalshi_ladders", True, "where Kalshi lists the game its spread, total and player ladders set the level"),
         adj("calibration", True, "the win probability goes through the 'nfl' calibrator (calibrate.apply)"),
         adj("deep_blend", not pre and g._DEEP_WEIGHT > 0,
             ("preseason: no deep figure (the deep profiles are the regular season's)" if pre else
              f"the deep engine enters the headline at weight {g._DEEP_WEIGHT}" if g._DEEP_WEIGHT > 0 else
              f"not applied: weight {g._DEEP_WEIGHT} since the registered 100-game read (2026-12-04) did not establish "
              "an improvement; the deep figure is shown beside the headline and graded on its own (shadow nfl_deep)")),
         adj("usage_resplit", False, "not applied here: this board reads Sleeper through nfl_data, not the week "
             "board's weekly_games (which re-splits targets and carries by recent usage)"),
         adj("availability", True, "a leg whose player is in doubt is removed in the combo maker (nfl_game_sim.availability)")]
    return meta("slate", "drive sim (nfl_game_sim) + deep engine", f"engine {(data or {}).get('engine') or 'drive'}",
                ts, ts, "Sleeper (cached an hour) and Kalshi's index (120 s) read while the board was built", a, "negative",
                "the drive sim trailed Kalshi's closing favourite 65.0% to 67.6% over 2024-26 and no tuning closed it; "
                "the market anchor failed its own rule; the deep blend's registered 100-game read (2026-12-04) did "
                "not establish an improvement, so its weight is 0")


def combo(data, week=None):
    """/api/nfl/parlay and /api/nfl/presets: Best Bets and the combo maker's legs are the slate's, priced at asks."""
    m = slate(data or {}, week=week)
    m["surface"] = "combo"
    m["model"] = "combo maker over the slate's drive-sim legs"
    m["adjustments"] += [adj("stack_lift", True, "a same-game stack is costed at its asks x its correlation (combo_engine.stack_lift)"),
                         adj("market_weights", True, "game legs lean on the market: nfl:Spread 0.3, nfl:Total 0.2; the moneyline keeps its fitted weight")]
    return m


# ---- the week board, Pick 6, the DFS sheet ---------------------------------------------------------------------------
def _weekly(week, preseason):
    try:
        import nfl_dfs_sim
        return nfl_dfs_sim.week_stamp(week, preseason) or {}
    except Exception as e:
        errlog.note("NFLPROJ-week", e)
        return {}


def _usage_adj(stamp):
    u = (stamp or {}).get("usage") or {}
    mx = (stamp or {}).get("matchup") or {}
    why = u.get("reason") or u.get("note")
    if str(why or "").startswith("no weekly build of this week in this process"):
        # nfl_dfs_sim.week_stamp's fallback: the board was built in ANOTHER process (the PC's) and carries no `inputs`
        # of its own -- the re-split may well have run there; this process just cannot say
        why = "not recorded on this board (it was built in another process, so this one holds no stamp of the weekly build)"
    return [adj("usage_resplit", u.get("applied"), why or "targets and carries re-split 0.7 "
               "Sleeper's share + 0.3 the trailing allocation (nfl_usage); team totals never move"),
            adj("matchup_terms", mx.get("applied"), mx.get("reason") or "validated matchup factors only (nfl_matchup.apply)")]


def week_board(data, week, preseason=False):
    """/api/nfl/sim: the week board (Sim, Best ball, the Pick 6 list)."""
    import nfl_dfs_sim
    season = (data or {}).get("season") or nfl_dfs_sim._season()
    st = _weekly(week, preseason)
    ts = _mtime(f"nfl_sim_board_{season}_w{week}_{int(bool(preseason))}")
    a = _usage_adj(st) + [
        adj("sleeper_mean", True, "player means are Sleeper's (after the re-split); the sim adds floor / ceiling shape and same-game correlation"),
        adj("slate_trims", False, "the slate's _PROJ_BIAS / _TD_CAL / _FG_CAL are NOT applied here: a player's mean on this board is Sleeper's, on the slate it is Sleeper's x a bias"),
        adj("availability", False, "no availability removal: a player Sleeper dropped has no row; a doubtful one keeps his"),
        adj("tested_rate", None, "Pick 6 rows carry the tested hit rate beside the figure, never in it")]
    return meta("week_board", "Sleeper-pinned correlated sim (nfl_dfs_sim, continuous)", nfl_dfs_sim.SIM_MODEL,
                ts, st.get("built_ts"), "Sleeper's weekly lines and box scores read when this process built the week", a, "untested",
                "player spreads run too narrow against 257 real games (variance 3.4-4.4x for receptions and yardage) and "
                "prop probabilities run overconfident; the replacement is a registered test (read on or after 2027-01-13)")


def pick6(week=None, preseason=False, data=None):
    """Pick 6 figures at the owner's line (the ledger, the quick picker's NFL side): the week board's, labelled. With no
    week, the CURRENT week's board (never week 1: that file is a past week's, so the label read its time)."""
    if not week:
        week = _gs().current_week(preseason)
    m = week_board(data or {}, week, preseason)
    m["surface"] = "pick6"
    m["model"] = "week board's continuous sim at the owner's line"
    m["adjustments"].append(adj("record_beside", None, "his own record at the line sits beside the figure, never in it"))
    return m


def dfs_sheet(res, week=None, preseason=False):
    """The lineup sheet (nfl_dfs.build): a Run's projections, built when pressed."""
    week = week or (res or {}).get("week") or 1
    st = (res or {}).get("inputs") or _weekly(week, preseason)
    a = _usage_adj(st) + [
        adj("lookback_correction", None, "the DFS look-back correction rewrites proj and the sample (dfslog.adjust) when it is in force"),
        adj("depth_gate", True, "QB1, RB1-2, WR1-3, TE1-2 per team in season; no unprojected player (nfl_dfs._apply_depth)"),
        adj("ownership", True, "the field's ownership is a model estimate (not a projection)")]
    sim = (res or {}).get("simulator") or {}
    return meta("dfs_sheet", "Sleeper-pinned sim (nfl_dfs_sim, legacy-discrete)", str(sim.get("model") or "legacy"),
                time.time(), (st or {}).get("built_ts"), "built when Run was pressed; the weekly lines as of the week's build", a,
                "untested", "projections are Sleeper's; the sheet's spreads are the week board's (too narrow); the contest sim's "
                "figures are sample-limited and say what they can read")


def tourney(board):
    """A tournament board (dfs_tourney): the engine's worlds, the board's own stamps."""
    b = board or {}
    inp = b.get("inputs") or {}
    sim = b.get("simulator") or {}
    a = _usage_adj(inp) + [
        adj("engine_deal", b.get("model") == "engine", "the engine plays each world as one game and deals the box to the players by Sleeper usage"),
        adj("picked", bool(b.get("pick")), "the owner's picks bind OUR lineups only; the field is never picked")]
    # the two formats' own findings, each quoted from its report: the classic inflation came from scoring against a
    # 300,000-lineup SAMPLE of an 832,342-entry field; the showdown field is exhaustive, so it does not arise there
    if b.get("kind") == "showdown":
        text = ("the engine model passed its pre-registered 2025 test; on one game (DAL @ GB, research/reports/sd_worlds.md) the "
                "board's top-20 figures held on fresh games (shown/fresh 0.92-1.00); its served field is flatter than the real "
                "one (research/reports/sd_dup.md: pair collision 2.07e-4 against 5.05e-4)")
    else:
        text = ("the engine model passed its pre-registered 2025 test; the board's own win and EV figures are 2-4x too high "
                "(selection inflation, research/reports/cl_worlds.md; money_gate says so), top 1% and money barely inflated")
    return meta("tourney", f"DFS tournament board ({b.get('model')})", f"board v{b.get('version')} engine {b.get('engine')}",
                b.get("built_ts"), inp.get("built_ts"), "built on the PC (worlds from the pool cache); inputs as of the weekly build", a,
                "partly", text, also={"simulator": sim.get("model") if isinstance(sim, dict) else None})


# ---- the viewer, Matchups, the props log, the rest -----------------------------------------------------------------
def viewer(piece, now=None):
    """/api/nfl/viewer head: one piece of 5,000 deep-engine games."""
    p = piece or {}
    pv = p.get("provenance") or {}
    a = [adj("deep_profiles", True, f"team units from {pv.get('profiles')}; roster factors per team"),
         adj("names_after_game", True, "players are named after the game, on their own generator; the engine plays units, not players"),
         adj("sack_artifact", True, "a sack that nets yards is an artifact until the registered refit (report section 6.2)"),
         adj("market_anchor", None, "the level was anchored to Kalshi's win totals converted to rest-of-season pace; the anchor's constant is a staged fix (deep_anchor_fix.md)")]
    return meta("viewer", "deep engine (nfl_deep_sim), 5,000 games", f"piece schema {p.get('schema')} engine {str(pv.get('engine_sha'))[:8]}",
                p.get("built_ts"), pv.get("profiles_ts") or pv.get("profiles_built_ts"), "the deep profiles as cached when the piece was built", a,
                "partly", "walk-forward 2024-25 out of sample (nfl_deep_validation.md); the headline probability is the BOARD's deep figure, "
                "its blend weight awaits the registered read")


def _tuned(tun):
    """True when some stat's tuning was ADOPTED: mx_record.apply_tuning writes an entry for every fitted stat, and only a
    platt family with b > 0 moves a line (its own `live` test)."""
    return any(isinstance(t, dict) and t.get("family") == "platt" and (t.get("b") or 0) > 0 for t in (tun or {}).values())


def matchups(payload):
    """/api/matchups?sport=nfl (index and game pieces)."""
    p = payload or {}
    a = [adj("sleeper_line", True, "Sleeper's frozen line is the level; nothing about the defense beat it out of sample"),
         adj("game_script", True, "only a game-script term on passing TDs ships (weak evidence)"),
         adj("rushing_model", None, "the rushing model's board hook is inert until its coefficients file exists; no group passed its 2025 gate"),
         adj("tuning", _tuned(p.get("tuning")), "a per-stat Platt only where the live record earned it (mx_record); the engine's figure stays as p_raw")]
    return meta("matchups", "nfl_matchup", f"payload season {p.get('season')} week {p.get('week')}", p.get("built_ts"),
                None, p.get("as_of") or "nflverse play-by-play through the last played week", a, "negative",
                "market better on record: Kalshi's pre-game price beat the engine on 2026 frozen lines; low-threshold rushing "
                "yards run high for backs (the slate says so)")


def props_log(payload, generated_at=None):
    """nfl_props_log.export: a recorder of Kalshi ladders beside Sleeper's lines, frozen five minutes before kickoff."""
    return meta("props_log", "nfl_props_log (recorder)", "store per season and week", generated_at, generated_at,
                "Kalshi ladders and Sleeper's projections every 30 minutes, frozen 5 minutes before kickoff",
                [adj("sleeper_projection", True, "Sleeper's raw projection per player, as published"),
                 adj("espn_projection", True, "ESPN's beside it (read by nothing until week 18 + 48 h)"),
                 adj("implied_mean", True, "the mean implied by Kalshi's ladder")], "recorder",
                "records only: nothing reads the props until the prop-anchor test passes (weeks 6-7 chose, 8-10 test)")


def opportunity(rows_meta=None):
    """/api/opportunity (NFL): Sleeper's share against his own trailing games; no new number."""
    return meta("opportunity", "screen of Sleeper's projected shares", "nfl_usage.trailing", time.time(), None,
                "Sleeper's week (cached 15 minutes a worker)", [adj("no_new_number", True, "a screen of what the models already apply")],
                "screen", "candidates, not an edge: DraftKings sets lines after the news")


def week_ratings(data):
    """/api/nfl/week: nfl_live's team-ratings board (modeled score, win%)."""
    return meta("week_ratings", "nfl_live team ratings board", "ratings", (data or {}).get("built_at"), (data or {}).get("built_at"),
                "ESPN scoreboard and last season's ratings", [adj("live_overlay", True, "live state and current records overlaid per request")],
                "untested", "a ratings board; the slate (drive sim) is the validated-against-market surface")


def attach(payload, m):
    """payload (a dict, copied shallowly) with `projection_meta`; non-dicts come back as they were."""
    if not isinstance(payload, dict) or not m:
        return payload
    out = dict(payload)
    out["projection_meta"] = m
    return out


def safe(fn, *a, **k):
    """fn's meta or None: a surface's label never costs its payload (ledgered NFLPROJ-build)."""
    try:
        return fn(*a, **k)
    except Exception as e:
        errlog.note("NFLPROJ-build", e, path=getattr(fn, "__name__", "?"))
        return None
