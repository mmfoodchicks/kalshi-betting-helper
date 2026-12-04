"""NFL team + player data layer for the drive-level game engine (deep_data's
football twin).

The core trick: Sleeper's weekly player projections are already MATCHUP-ADJUSTED
(their modelers bake in the opponent), and every row carries the full component
stat line. Summing a team's players therefore yields an opponent-aware expected
TEAM production — pass/rush yards, TDs, INTs, and (via kickers) field goals —
which converts straight into expected points and per-drive rates for the
simulator. Each player's share of his team's expected production becomes his
usage share, so the sim can deal a simulated team game back out to the players
and keep every stat line consistent with the team total and the game script.

Home/away pairing comes from ESPN's scoreboard (Sleeper rows only know
team/opponent). Everything is cached and fails safe to None.
"""

import racing                      # shared cached JSON getter
import nfl_live                    # ESPN schedule + last-season ratings (fallback)
import errlog

_SLEEPER = "https://api.sleeper.com/projections/nfl/{season}/{week}"
_POS = ("QB", "RB", "WR", "TE")

# Sleeper (and ESPN mostly) abbreviations; canon fixes the few that differ.
_CANON = {"WAS": "WSH", "JAC": "JAX", "OAK": "LV", "SD": "LAC", "LA": "LAR"}


def _canon(ab):
    return _CANON.get((ab or "").upper(), (ab or "").upper())


_STATS = ("pass_yd", "pass_td", "pass_int", "rush_yd", "rush_td",
          "rec", "rec_yd", "rec_td", "fum_lost")

# Points a defense/special teams unit adds per game league-wide (pick-sixes,
# return TDs, safeties) — not in any offensive player's projection.
_DST_PTS = 1.1


def _rows(season, week, positions):
    q = "&".join(f"position[]={p}" for p in positions)
    url = f"{_SLEEPER.format(season=season, week=week)}?season_type=regular&{q}&order_by=pts_ppr"
    try:
        return racing._get_json(url, timeout=25) or []
    except Exception:
        return None


# HOW MUCH OF A YOUNG SEASON'S POINTS-ALLOWED TO BELIEVE. The defence exponent
# (nfl_game_sim._DEF_EXP) was fitted on leave-one-out SEASON rates -- about
# sixteen games behind every estimate. Fed a two-game rate it applies the same
# slope to a number that is mostly noise. Measured on 2025 (n=544 team-games):
# a single game's points allowed has sd 9.56 within a team against a true
# between-team sd of 2.77, so K = 91.4/7.69 = 11.9 games of noise per game of
# signal; the first week's rate correlates -0.02 with the rest of the season,
# the first two weeks' 0.16, four weeks' 0.46. Week 1 has NO rate at all
# (ESPN's standings carry zeros, so the factor was already 1.0), and a
# season's first Sunday rate would have moved an opponent's scoring 13%
# (the clamp) off one 40-point game. Shrunk toward the league mean by the
# reliability of g games RELATIVE to the sixteen the exponent was fitted on,
# so a full season is believed exactly as the fit believed it and a single
# game about an eighth as much. Last season's rate is not blended in: it
# correlates 0.45 (2024->25) and -0.03 (2023->24) with the next year's, worth
# about a 1% multiplier at the extremes, which is inside the noise of the
# exponent itself.
_PA_K = 11.9
_PA_FIT_G = 16.0


def shrink_pa(pa_pg, lg_pa, games):
    """Points-allowed per game after `games` games, shrunk toward the league
    mean by its reliability relative to the season-length fit."""
    g = max(0.0, float(games or 0))
    if not lg_pa or lg_pa <= 0 or g <= 0:
        return lg_pa
    w = min(1.0, (g / (g + _PA_K)) / (_PA_FIT_G / (_PA_FIT_G + _PA_K)))
    return round(lg_pa + w * (pa_pg - lg_pa), 3)


def week_teams(season, week):
    """{abbr: team profile} for one week, from Sleeper projections + ESPN schedule.

    profile = {abbr, opp, home (bool|None), exp:{...team sums...}, points,
               players:[{name, pos, pass_yd, rush_yd, rec, rec_yd, pass_td,
                         rush_td, rec_td, int, fum}]}
    Returns None when Sleeper has nothing for the week (deep offseason)."""
    def build():
        skill = _rows(season, week, _POS)
        if not skill:
            return None
        kick = _rows(season, week, ("K",)) or []

        teams = {}

        def team(ab, opp):
            return teams.setdefault(ab, {
                "abbr": ab, "opp": opp, "home": None,
                "exp": {k: 0.0 for k in _STATS} | {"fgm": 0.0, "xpm": 0.0},
                "players": []})

        for r in skill:
            st = r.get("stats") or {}
            p = r.get("player") or {}
            ab, opp = _canon(r.get("team")), _canon(r.get("opponent"))
            if not ab or not opp or p.get("position") not in _POS:
                continue
            if (st.get("pts_ppr") or 0) <= 0.5:            # camp bodies
                continue
            t = team(ab, opp)
            row = {"name": (p.get("first_name", "") + " " + p.get("last_name", "")).strip(),
                   "pos": p.get("position"),
                   # who he is and Sleeper's injury tag, for the combo maker's
                   # availability check (nfl_game_sim.availability)
                   "pid": str(r.get("player_id") or ""), "injury": p.get("injury_status")}
            for k in _STATS:
                v = st.get(k) or 0.0
                t["exp"][k] += v
                row[k] = round(v, 2)
            row["int"] = row.pop("pass_int")
            row["fum"] = row.pop("fum_lost")
            t["players"].append(row)

        for r in kick:
            st = r.get("stats") or {}
            ab = _canon(r.get("team"))
            if ab in teams:
                teams[ab]["exp"]["fgm"] += st.get("fgm") or 0.0
                teams[ab]["exp"]["xpm"] += st.get("xpm") or 0.0

        # Expected points: 6/TD + real XP + 3/FG + the DST/return sliver.
        for t in teams.values():
            e = t["exp"]
            tds = e["pass_td"] + e["rush_td"]
            xp = e["xpm"] if e["xpm"] > 0 else 0.97 * tds
            t["points"] = round(6.0 * tds + xp + 3.0 * e["fgm"] + _DST_PTS, 2)
            t["players"].sort(key=lambda p: -(p["pass_yd"] + p["rush_yd"] + p["rec_yd"]))
            t["players"] = t["players"][:14]              # the lines a book would post

        # Each club's own scoring DEFENCE, so the engine can rate an offence
        # against the unit it is actually facing. Sleeper's projections carry
        # only about an eighth of that effect (measured slope +0.124 against a
        # true +0.349), and the engine had no other read on it at all. Best
        # effort: without these fields nfl_game_sim's multiplier is 1.0 and the
        # sim behaves exactly as it did before.
        try:
            rt = nfl_live.team_ratings(season) or {}
            pas = [v["pa_pg"] for v in rt.values() if v.get("pa_pg")]
            lg_pa = sum(pas) / len(pas) if pas else None
            if lg_pa:
                for ab, t in teams.items():
                    t["lg_pa_pg"] = round(lg_pa, 3)
                    r = rt.get(ab) or rt.get(_canon(ab))
                    if r and r.get("pa_pg"):
                        t["def_pa_pg"] = shrink_pa(r["pa_pg"], lg_pa, r.get("g") or 0)
        except Exception as _e:
            errlog.note("NFLD-week_teams-2", _e)

        # Home/away from ESPN's scoreboard for the week.
        try:
            for g in nfl_live.schedule(week, int(season)) or []:
                h, a = _canon(g["home"]), _canon(g["away"])
                if h in teams:
                    teams[h]["home"] = True
                if a in teams:
                    teams[a]["home"] = False
        except Exception as _e:
            errlog.note("NFLD-week_teams", _e)
        return teams or None
    return racing._cached(("nfl_week_teams", str(season), week), 3600, build)


def week_games(season, week):
    """[(home_profile, away_profile)] — the week's games, paired. Uses ESPN's
    schedule for the pairing/order; profiles from week_teams."""
    teams = week_teams(season, week)
    if not teams:
        return []
    out, seen = [], set()
    sched = []
    try:
        sched = nfl_live.schedule(week, int(season)) or []
    except Exception as _e:
        errlog.note("NFLD-week_games", _e)
    for g in sched:
        h, a = _canon(g["home"]), _canon(g["away"])
        if h in teams and a in teams and (h, a) not in seen:
            seen.add((h, a))
            th, ta = teams[h], teams[a]
            th["home"], ta["home"] = True, False
            th["date"], ta["date"] = g.get("date"), g.get("date")
            # the Kalshi-derived schedule's 23:00Z is a placeholder, not a kickoff: the board never logs a
            # pre-game row against it (nfl_game_sim.pregame_loggable)
            th["date_approx"] = ta["date_approx"] = bool(g.get("date_approx"))
            th["name"], ta["name"] = g.get("home_name") or h, g.get("away_name") or a
            th["state"], ta["state"] = g.get("state"), g.get("state")
            th["book"], ta["book"] = g.get("book"), g.get("book")
            out.append((th, ta))
    if out:
        return out
    # Schedule unreachable: fall back to Sleeper's own team/opponent pairing
    # (home unknown — the sim halves the home edge on these).
    for ab, t in teams.items():
        o = t["opp"]
        if o in teams and (o, ab) not in seen and (ab, o) not in seen:
            seen.add((ab, o))
            t["name"], teams[o]["name"] = ab, o
            out.append((t, teams[o]))
    return out
