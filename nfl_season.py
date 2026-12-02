"""NFL season Monte Carlo -> our own futures odds (Super Bowl / conference /
division / playoffs / win totals), the NFL twin of season_sim.py (MLB).

Inputs:
  ratings      roster-aware projected wins per team (the cached NFL projection
               board) — preseason signal; once real games are played the rating
               blends toward actual points differential, game by game.
  schedule     every regular-season game (home/away/week) from ESPN, with
               completed games LOCKED to their real result — the sim always
               plays only the remaining schedule, exactly like the MLB engine.
  prices       Kalshi NFL futures via the pro_prices series maps.

The board payload mirrors season_sim.futures_board to the key, so the Featured
tab renders both sports with the same UI. Per-team player stat lines come from
Sleeper's weekly projections (preseason) merged with real weekly stats as the
season plays out (headline = actual-to-date + projected remainder; the actual
line rides in `real`, same semantics as the MLB team view).
"""
import math
import random
import threading
import time
from collections import defaultdict

import clock
import racing
import errlog

_SITE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
_SLEEPER = "https://api.sleeper.com"

# Divisions are stable; ESPN's flat standings feed doesn't carry them cleanly.
_DIVS = {
    "AFC East": ("BUF", "MIA", "NE", "NYJ"),
    "AFC North": ("BAL", "CIN", "CLE", "PIT"),
    "AFC South": ("HOU", "IND", "JAX", "TEN"),
    "AFC West": ("DEN", "KC", "LAC", "LV"),
    "NFC East": ("DAL", "NYG", "PHI", "WSH"),
    "NFC North": ("CHI", "DET", "GB", "MIN"),
    "NFC South": ("ATL", "CAR", "NO", "TB"),
    "NFC West": ("ARI", "LAR", "SEA", "SF"),
}
_DIV_OF = {ab: d for d, abs_ in _DIVS.items() for ab in abs_}
_CONF_OF = {ab: d.split()[0] for d, abs_ in _DIVS.items() for ab in abs_}
_CANON = {"WAS": "WSH", "JAC": "JAX", "LA": "LAR", "OAK": "LV", "SD": "LAC"}


def _canon(ab):
    return _CANON.get((ab or "").upper(), (ab or "").upper())


def _phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _season():
    t = clock.today_et()
    return t.year if t.month >= 3 else t.year - 1


# ---- Schedule (with real results locked in) ---------------------------------
_WK_CACHE = {}          # (season, week) -> (epoch, games)
_WK_TRIED = {}          # (season, week) -> epoch of the last fetch attempt
RETRY_HOLD_S = 90


def _week_games(season, week):
    """One regular-season week with real results locked in.

    Cached by what the week HOLDS (nfl_live.sched_ttl: a minute in play, twelve
    hours once every game is final), not the flat six hours it was: a Sunday's
    results reached the futures sim up to six hours late, and racing._cached
    stored a FAILED fetch for the same six -- so one ESPN blip left a whole week
    of finals out of `played` (a team reading 5-6 with six games to play,
    team_detail summing the wrong weeks). A failure is never cached; the last
    good copy is served instead. A tie is its own result (`tie`): the old
    `home_won` False scored every tie as a road win and a home loss."""
    import nfl_live
    key = (str(season), week)
    hit = _WK_CACHE.get(key)
    if hit and time.time() - hit[0] < nfl_live.sched_ttl(hit[1]):
        return hit[1]
    # An outage is not retried inside RETRY_HOLD_S: full_schedule asks 18 weeks
    # and a request used to re-fetch every failed one (54 fetches, minutes of a
    # gunicorn thread, in one measured replay).
    if time.time() - _WK_TRIED.get(key, 0.0) < RETRY_HOLD_S:
        return hit[1] if hit else []
    got = _fetch_week(season, week)
    if got is None:
        _WK_TRIED[key] = time.time()   # hold from a FAILURE only: a caller beside a slow good fetch must fetch too
        return hit[1] if hit else []
    _WK_CACHE[key] = (time.time(), got)
    _WK_TRIED.pop(key, None)
    return got


def _fetch_week(season, week):
    def build():
        try:
            d = racing._get_json(f"{_SITE}/scoreboard?seasontype=2&week={week}&dates={season}",
                                 timeout=15)
        except Exception as _e:
            errlog.note("NFLSE-week", _e, path=f"{season} w{week}")
            return None
        if not d:
            return None
        out = []
        for e in (d or {}).get("events", []):
            comp = (e.get("competitions") or [{}])[0]
            cs = comp.get("competitors", [])
            home = next((c for c in cs if c.get("homeAway") == "home"), None)
            away = next((c for c in cs if c.get("homeAway") == "away"), None)
            if not home or not away:
                continue
            state = ((comp.get("status") or {}).get("type") or {}).get("state")
            g = {"week": week, "home": _canon(home["team"]["abbreviation"]),
                 "away": _canon(away["team"]["abbreviation"]), "final": state == "post",
                 "state": state, "date": e.get("date")}
            if g["final"]:
                try:
                    hs, as_ = float(home.get("score") or 0), float(away.get("score") or 0)
                    g["home_won"] = hs > as_
                    g["tie"] = hs == as_
                    # a 0-0 "post" is a cancelled or voided game, not a tie
                    # (no NFL tie is scoreless), and only STATUS_FINAL is final
                    nm = (((comp.get("status") or {}).get("type") or {}).get("name"))
                    if (hs == 0 and as_ == 0) or (nm and nm != "STATUS_FINAL"):
                        g["final"], g["tie"] = False, False
                except (TypeError, ValueError):
                    g["final"] = False
            out.append(g)
        return out
    return build()


def full_schedule(season):
    games = []
    for w in range(1, 19):
        games.extend(_week_games(season, w))
    return games


# ---- Ratings -----------------------------------------------------------------
def _ratings(season):
    """{abbr: projected-wins-scale rating}. Preseason backbone = last season's
    point differential regressed + the QB layer (pro_sim), mapped to a wins
    scale; in-season it blends toward actual point differential."""
    out = {ab: 8.5 for ab in _DIV_OF}
    # Primary signal: pro_sim's roster-aware rating (margin units) -> wins scale.
    try:
        import pro_sim
        import pro_data
        pr = pro_sim.ratings("nfl")
        id2ab = {t["id"]: _canon(t.get("abbrev") or "") for t in pro_data.teams("nfl")}
        for tid, v in pr.items():
            ab = id2ab.get(tid)
            if ab in out and v.get("rating") is not None:
                out[ab] = 8.5 + v["rating"] * 0.8
    except Exception as _e:
        errlog.note("NFLSE-ratings-3", _e)
    # Override with an explicit win-projection source only when it actually
    # varies (a flat/empty source would erase the differential signal above).
    try:
        import nfl_awards
        proj = {_canon(k): v for k, v in (nfl_awards._team_wins() or {}).items()}
        if len({round(v, 1) for v in proj.values()}) > 3:
            for ab, v in proj.items():
                if ab in out:
                    out[ab] = v
    except Exception as _e:
        errlog.note("NFLSE-ratings-2", _e)
    # THE MARKET'S SEASON. Kalshi books a win-total ladder on all 32 teams
    # (KXNFLWINS, "N+ wins", eight rungs each, real volume) and that ladder
    # knows the offseason -- the roster-aware backbone above is last season's
    # differential regressed plus a quarterback layer, and on 2026's opening
    # day it disagreed with the market by up to five wins: HOU 5.4 projected
    # against ~10.2 implied, LAR 8.0 against ~11.7, CHI 6.0 against ~9.9, SF
    # 7.1 against ~10.3, BAL 8.3 against ~10.8 -- which put Houston at 0.5% to
    # win its division against a 47c market and Seattle at 79.5% against
    # 32c. Those are not edges. So at the bell the level is the market's,
    # exactly as the preseason game board is anchored to Kalshi's ladders,
    # and what the season sim adds is the JOINT structure single prices do
    # not carry (a division race, the playoff bracket, the seeding); the
    # ratings then blend toward actual results as games are played.
    mkt = _market_wins()
    if len(mkt) >= 24:
        # The ladder prices the WHOLE season, banked wins included; these
        # ratings price the games LEFT. Taken raw, a 5-0 team's 11.3 expected
        # wins read as an 11.3-win team when the market's own read of its
        # remaining twelve is a .52 side (2026-10-16: MIN anchored +6.2 points
        # against the market's +0.8; error vs W-L correlation +0.90 across all
        # 32 teams, Opus review, review_opus/r5_anchor.py).
        pace = market_pace(mkt, _banked(season))
        for ab, v in pace.items():
            if ab in out:
                out[ab] = v
    try:
        import nfl_live
        rt = nfl_live.team_ratings(season) or {}
        for ab, r in rt.items():
            ab = _canon(ab)
            if ab not in out or not r.get("g"):
                continue
            g = r["g"]
            if r["w"] + r["l"] < 1:
                continue
            # Points differential per game -> wins over 17. Measured on 2025
            # (32 teams): 0.51 wins per point of differential per game (r =
            # 0.92); the Pythagorean long-run figure is about 0.42. This was
            # 2.5, five times too steep: one 20-point opening win would have
            # read as a 58-win pace and, at the 1/7 weight below, lifted a
            # ten-win team to seventeen.
            live = 8.5 + (r["pf_pg"] - r["pa_pg"]) * _WINS_PER_PD
            w = g / (g + 6.0)
            out[ab] = (1 - w) * out[ab] + w * live
    except Exception as _e:
        errlog.note("NFLSE-ratings", _e)
    return out


_WINS_PER_PD = 0.5


def market_pace(mkt, recs):
    """{abbr: the market's REST-OF-SEASON strength on the 17-game wins scale}.

    `mkt` is {abbr: E[season wins]} from the win-total ladder (banked wins
    included); `recs` is {abbr: (wins, losses, ties, games_left)}. The pace is
    the market's expected win rate over the games left, times 17; with nothing
    banked (preseason) it is E[W] itself. A team missing from `recs` keeps E[W]."""
    out = {}
    for ab, ew in mkt.items():
        w, l, t, left = (recs.get(ab) or (0, 0, 0, 17))
        if left <= 0:
            out[ab] = ew
            continue
        rate = (ew - w - 0.5 * t) / left
        out[ab] = round(17.0 * max(0.0, min(1.0, rate)), 3)
    return out


def _banked(season):
    """{abbr: (wins, losses, ties, games_left)} off this module's schedule (a
    tie is its own result: `tie` on the game, a tie each side)."""
    rec = defaultdict(lambda: [0, 0, 0, 0])
    for g in full_schedule(season):
        h, a = g["home"], g["away"]
        if not g.get("final"):
            rec[h][3] += 1
            rec[a][3] += 1
        elif g.get("tie"):
            rec[h][2] += 1
            rec[a][2] += 1
        elif g.get("home_won"):
            rec[h][0] += 1
            rec[a][1] += 1
        else:
            rec[a][0] += 1
            rec[h][1] += 1
    return {ab: tuple(v) for ab, v in rec.items()}


def _market_wins():
    """{abbr: expected wins implied by Kalshi's win-total ladder}, or {}.

    E[W] = sum over L of P(W >= L). The ladder books "N+ wins" at each rung;
    below its lowest rung the probability is taken as 1, above its highest a
    geometric tail off the last two rungs. The rungs are YES asks, each
    carrying its vig, so the league's implied wins overshoot -- and a season
    is exactly 272 wins, so the whole table is scaled to that. Cached an
    hour: the season sim's workers each ask."""
    def build():
        try:
            wt = _price_maps().get("win_total") or {}
        except Exception as _e:
            errlog.note("NFLSE-market-wins", _e)
            return None
        by = defaultdict(dict)
        for (ab, line), c in wt.items():
            if c is not None and 0 < c < 100:
                by[_canon(ab)][int(line)] = c / 100.0
        out = {}
        for ab, p in by.items():
            if len(p) < 4:
                continue
            lines = sorted(p)
            run, q = 1.0, {}
            for L in lines:                 # P(W >= L) cannot rise with L
                run = min(run, p[L])
                q[L] = run
            lo, hi = lines[0], lines[-1]
            prev = q.get(hi - 1)
            r = (q[hi] / prev) if prev and prev > q[hi] > 0 else 0.5
            tail = q[hi] * r / (1.0 - r) if r < 1 else q[hi]
            out[ab] = (lo - 1) + sum(q.values()) + min(tail, 1.5 * q[hi])
        if len(out) >= 24:
            s = sum(out.values())
            if s > 0:
                scale = 272.0 * len(out) / 32.0 / s
                out = {k: round(v * scale, 3) for k, v in out.items()}
        return out or None
    return racing._cached(("nflss_mkt_wins",), 3600, build) or {}


# Points of per-game margin per projected win of gap between two ratings.
# Two reads. 2025's teams: average margin regressed on wins runs 1.66 points
# per win (r = 0.92) and wins on margin 0.51 wins per point, i.e. ~1.96
# points per win of underlying strength. The ratings here are EXPECTED wins,
# already shrunk, so the constant is set the other way round -- the season
# sim seeded with the market's wins has to give those wins back: at 1.66 it
# returned them compressed (slope 0.74 of sim wins on market wins, 300
# seasons, 2026-09-09: MIA 4.2 implied came back 5.2), so 1.66/0.74. This
# was 0.9, which compressed every matchup: a 12-win side against a 6-win
# side was a 5.4-point favourite.
_PTS_PER_WIN = 2.25


def _wp(ra, rb, home_edge=2.1):
    """P(team A beats team B) off the projected-win gap."""
    margin = (ra - rb) * _PTS_PER_WIN + home_edge
    return _phi(margin / 13.2)


# ---- Drive-engine game resolution -------------------------------------------
# The season is played out DRIVE BY DRIVE with the same engine the weekly slate
# uses (nfl_game_sim), not a normal-margin coin flip. Each team's wins-scale
# rating maps to an expected points-for in the matchup; that seeds per-drive
# TD/FG/turnover rates, and nfl_game_sim._play_game walks the possessions with
# game script and OT so blowouts, upsets and one-score finishes emerge naturally.
_BASE_PPG = 22.5          # league average points/game
_HFA_MARGIN = 2.2         # home-field edge in points of margin


def _matchup_pts(ra, rb, host_edge):
    """(exp_pts_a, exp_pts_b) for a rated pair; host_edge in {+1,0,-1}."""
    margin = (ra - rb) * _PTS_PER_WIN + _HFA_MARGIN * host_edge
    return _BASE_PPG + margin / 2.0, _BASE_PPG - margin / 2.0


def _drive_rates(exp_pts):
    """Expected points -> (p_td, p_fg, p_to) per-drive rates for the engine."""
    import nfl_game_sim
    exp_pts = max(9.0, min(38.0, exp_pts))
    tds = exp_pts * 0.72 / 6.95            # ~72% of points off touchdowns
    fgm = exp_pts * 0.28 / 3.0
    d = nfl_game_sim._DRIVES
    return (max(0.04, min(0.55, tds / d)),
            max(0.02, min(0.40, fgm / d)),
            0.14)                          # ~1.5 giveaways / game


def _play(rh, ra, rng):
    """One drive-engine game -> (home_pts, away_pts)."""
    import nfl_game_sim
    g = nfl_game_sim._play_game(rh, ra, rng)
    return g[0]["pts"], g[1]["pts"]


# ---- Season Monte Carlo -------------------------------------------------------
def run_season(season=None, n=4000, seed=None, workers=None):
    season = str(season or _season())
    # Play the seasons across cores; each worker runs its slice single-process.
    import mp_season
    par = mp_season.run("nfl_season", "run_season", {"season": season}, n, seed,
                        team_key="abbr",
                        avg_fields=["proj_wins", "p_playoffs", "p_division",
                                    "p_pennant", "p_ws"],
                        sum_fields=["_wins_hist"], workers=workers)
    if par is not None:
        return par
    games = full_schedule(season)
    if not games:
        return None
    R = _ratings(season)
    rng = random.Random(seed)
    # Pre-build each remaining game's per-drive rate tuples once (home/away).
    remaining = []
    for g in games:
        if g.get("final") or g["home"] not in _DIV_OF or g["away"] not in _DIV_OF:
            continue
        eh, ea = _matchup_pts(R[g["home"]], R[g["away"]], +1)
        remaining.append((g["home"], g["away"], _drive_rates(eh), _drive_rates(ea)))
    base_w = defaultdict(float)     # banked wins, a tie half a win (the sort key)
    base_rw = defaultdict(int)      # whole wins, for the record
    base_t = defaultdict(int)
    base_g = defaultdict(int)
    for g in games:
        if g.get("final"):
            if g.get("tie"):
                for side in ("home", "away"):
                    base_w[g[side]] += 0.5
                    base_t[g[side]] += 1
            else:
                base_w[g["home"] if g["home_won"] else g["away"]] += 1
                base_rw[g["home"] if g["home_won"] else g["away"]] += 1
            base_g[g["home"]] += 1
            base_g[g["away"]] += 1

    div_titles = defaultdict(int)
    conf_champs = defaultdict(int)
    sb = defaultdict(int)
    playoffs = defaultdict(int)
    win_hist = {ab: defaultdict(int) for ab in _DIV_OF}
    confs = {"AFC": [d for d in _DIVS if d.startswith("AFC")],
             "NFC": [d for d in _DIVS if d.startswith("NFC")]}
    rnd = rng.random

    def series(a, b, host):
        """One playoff game resolved by the drive engine; host None = neutral SB.
        `a` is the higher seed (home when host==a)."""
        edge = 1 if host == a else (-1 if host == b else 0)
        ea, eb = _matchup_pts(R[a], R[b], edge)
        pa, pb = _play(_drive_rates(ea), _drive_rates(eb), rng)
        return a if pa > pb else b

    for _ in range(n):
        wins = dict(base_w)
        for home, away, rh, ra in remaining:
            ph, pa = _play(rh, ra, rng)
            w = home if ph > pa else away
            wins[w] = wins.get(w, 0) + 1
        for ab in _DIV_OF:
            win_hist[ab][wins.get(ab, 0)] += 1
        finalists = {}
        for conf, divs in confs.items():
            champs, rest = [], []
            for d in divs:
                members = sorted(_DIVS[d], key=lambda ab: (wins.get(ab, 0), rnd()),
                                 reverse=True)
                champs.append(members[0])
                rest.extend(members[1:])
            champs.sort(key=lambda ab: (wins.get(ab, 0), rnd()), reverse=True)
            wc = sorted(rest, key=lambda ab: (wins.get(ab, 0), rnd()), reverse=True)[:3]
            seeds = champs + wc                      # 1-7
            for ab in champs:
                div_titles[ab] += 1
            for ab in seeds:
                playoffs[ab] += 1
            # Wild card: 2v7 3v6 4v5 (higher seed hosts); 1 bye.
            w27 = series(seeds[1], seeds[6], seeds[1])
            w36 = series(seeds[2], seeds[5], seeds[2])
            w45 = series(seeds[3], seeds[4], seeds[3])
            # Divisional: 1 hosts the LOWEST remaining seed; the other two meet.
            alive = sorted((w27, w36, w45), key=seeds.index)
            d1 = series(seeds[0], alive[-1], seeds[0])
            d2 = series(alive[0], alive[1], alive[0])
            hi, lo = (d1, d2) if seeds.index(d1) < seeds.index(d2) else (d2, d1)
            champ = series(hi, lo, hi)
            conf_champs[champ] += 1
            finalists[conf] = champ
        if len(finalists) == 2:
            a, b = finalists["AFC"], finalists["NFC"]
            sb[series(a, b, None)] += 1

    n_left = len(remaining)
    teams = []
    for ab in _DIV_OF:
        hist = win_hist[ab]
        tot = sum(hist.values()) or 1
        mean = sum(w * c for w, c in hist.items()) / tot
        teams.append({
            "team_id": ab, "name": _team_name(ab), "abbr": ab,
            "division": _DIV_OF[ab], "league": _CONF_OF[ab],
            "wins": base_rw.get(ab, 0), "ties": base_t.get(ab, 0),
            "losses": max(0, base_g.get(ab, 0) - base_rw.get(ab, 0) - base_t.get(ab, 0)),
            "proj_wins": round(mean, 1),
            "p_playoffs": round(100.0 * playoffs[ab] / n, 1),
            "p_division": round(100.0 * div_titles[ab] / n, 1),
            "p_pennant": round(100.0 * conf_champs[ab] / n, 1),
            "p_ws": round(100.0 * sb[ab] / n, 1),
            "_wins_hist": dict(hist),
        })
    return {"season": season, "n_sims": n, "n_games_left": n_left, "teams": teams}


_NAMES = {}


def _team_name(ab):
    if not _NAMES:
        try:
            import pro_data
            for t in pro_data.teams("nfl") or []:
                _NAMES[_canon(t.get("abbrev") or "")] = t.get("name") or t.get("nick")
        except Exception as _e:
            errlog.note("NFLSE-team_name", _e)
    return _NAMES.get(ab, ab)


# ---- Kalshi pricing -----------------------------------------------------------
def _price_maps():
    """{market_type: {abbr: cents}} for champ / conference / division from the
    live Kalshi NFL futures series (pro_prices does the team-name matching)."""
    import pro_data
    import pro_prices
    cfg = pro_prices.SERIES.get("nfl", {})
    tmeta = {t["id"]: t for t in pro_data.teams("nfl") or []}
    by_ab = {_canon(t.get("abbrev") or ""): t for t in tmeta.values()}
    amb = pro_prices._ambiguous_locations(tmeta)
    out = {}
    for mtype, key in (("world_series", "champ"), ("pennant", "conf"),
                       ("division", "division")):
        rows = [r for st in cfg.get(key, []) for r in pro_prices._markets(st)]
        m = {}
        if rows:
            for ab, meta in by_ab.items():
                hit = pro_prices._team_match(meta, rows, amb)
                if hit and hit.get("cents") is not None:
                    m[ab] = hit["cents"]
        out[mtype] = m
    # Season win totals: one market per (team, line) — "9+ wins" in the sub.
    import re
    wt = {}
    win_rows = [r for st in cfg.get("wins", []) for r in pro_prices._markets(st)]
    if win_rows:
        for ab, meta in by_ab.items():
            loc = (meta.get("location") or "").lower()
            nick = (meta.get("nick") or "").lower()
            pin = f"{loc} {nick[:1]}" if loc in amb else loc
            for r in win_rows:
                hay = r["title"] + " " + r["sub"]
                if not ((loc and pin in hay) or (nick and len(nick) > 3 and nick in hay)):
                    continue
                mline = re.search(r"(\d+)\s*\+\s*wins", r["sub"] or "")
                if mline and r.get("cents") is not None:
                    wt[(ab, int(mline.group(1)))] = r["cents"]
    out["win_total"] = wt
    return out


def futures_board(season=None, n=4000):
    """Payload mirrors season_sim.futures_board so the Featured tab reuses the
    exact same market-dropdown + ranked-table UI."""
    sim = _cached_sim(season, n)
    if not sim:
        return None
    ns = sim["n_sims"]
    try:
        prices = _price_maps()
    except Exception:
        prices = {}

    def enrich(t, mtype, pct, line=None):
        km = ((prices.get("win_total") or {}).get((t["abbr"], line)) if line is not None
              else (prices.get(mtype) or {}).get(t["abbr"]))
        return {"team": t["name"], "abbr": t["abbr"], "division": t["division"],
                "league": t["league"], "proj_wins": t["proj_wins"],
                "wins": t["wins"], "losses": t["losses"], "ties": t.get("ties", 0),
                "count": round(pct / 100.0 * ns), "n": ns,
                "model_pct": round(pct, 1),
                "kalshi_cents": km, "poly_cents": None,
                "best_book": "Kalshi" if km is not None else None,
                "edge": round(pct - km, 1) if km is not None else None,
                "thin": km is None}

    markets, order = {}, []
    for mtype, key, label in (("world_series", "p_ws", "Super Bowl champion"),
                              ("pennant", "p_pennant", "Conference champion (AFC/NFC)"),
                              ("division", "p_division", "Division winner"),
                              ("playoffs", "p_playoffs", "Make the playoffs")):
        rows = [enrich(t, mtype, t[key]) for t in sim["teams"]]
        rows.sort(key=lambda r: r["model_pct"], reverse=True)
        markets[mtype] = {"label": label, "group": "Titles", "teams": rows}
        order.append(mtype)

    # Win-total ladders (model-only until Kalshi's team lines are wired):
    # keep the lines that actually discriminate, like the MLB board.
    for L in range(6, 14):
        rows = []
        for t in sim["teams"]:
            hist = t.get("_wins_hist") or {}
            tot = sum(hist.values()) or 1
            pct = 100.0 * sum(c for w, c in hist.items() if w >= L) / tot
            rows.append(enrich(t, "win_total", pct, line=L))
        if sum(1 for r in rows if 5 <= r["model_pct"] <= 95) < 4:
            continue
        rows.sort(key=lambda r: r["model_pct"], reverse=True)
        key = f"win_{L}"
        markets[key] = {"label": f"{L}+ wins", "group": "Season win totals", "teams": rows}
        order.append(key)

    return {"season": sim["season"], "n_sims": ns, "n_games_left": sim["n_games_left"],
            "engine": "drive", "sport": "nfl", "markets": markets, "order": order}


_SIM_CACHE = {"key": None, "t": 0.0, "sim": None}
_LOCK = threading.Lock()


def _cached_sim(season, n):
    season = str(season or _season())
    with _LOCK:
        fresh = (_SIM_CACHE["key"] == (season, n)
                 and time.time() - _SIM_CACHE["t"] < 6 * 3600)
        if fresh:
            return _SIM_CACHE["sim"]
    # Nightly-scheduler run (persisted to disk) serves first — same cadence as
    # every other season sim; a cold request only computes if that's missing.
    try:
        import deep_cache
        payload, ts = deep_cache.load("nfl_season")
        if (payload and payload.get("season") == season
                and time.time() - (ts or 0) < 26 * 3600):
            with _LOCK:
                _SIM_CACHE.update(key=(season, n), t=time.time(), sim=payload)
            return payload
    except Exception as _e:
        errlog.note("NFLSE-cached_sim", _e)
    # Cold path (before the nightly 4,000-season run has cached): cap the
    # synchronous drive-engine compute so a first request can't hang; the
    # nightly scheduler replaces this with the full run on its next pass.
    sim = run_season(season, min(n, 1500))
    with _LOCK:
        if sim:
            _SIM_CACHE.update(key=(season, n), t=time.time(), sim=sim)
    return sim


# ---- Per-team player stat lines (Sleeper proj + real weekly stats) ------------
_POS = {"QB", "RB", "WR", "TE"}
_STAT_KEYS = ("pass_yd", "pass_td", "pass_int", "rush_yd", "rush_td",
              "rec", "rec_yd", "rec_td")


def _sleeper_week(kind, season, week):
    """kind: 'projections' | 'stats'. -> [{player_id, stats, player}, ...]"""
    def build():
        try:
            return racing._get_json(
                f"{_SLEEPER}/{kind}/nfl/{season}/{week}?season_type=regular",
                timeout=20) or []
        except Exception:
            return None
    ttl = 24 * 3600 if kind == "projections" else 6 * 3600
    return racing._cached(("nflss", kind, season, week), ttl, build) or []


def team_detail(abbr, season=None):
    """Per-player projected SEASON stat lines for one team: headline = real
    weeks already played + Sleeper-projected remainder; the real-to-date line
    rides in `real` (the parenthetical), mirroring the MLB team view. Preseason
    the headline is the pure Sleeper season projection."""
    season = str(season or _season())
    ab = _canon(abbr)
    # THIS team's finished weeks. The old set held every week in which ANY game
    # was final, so on a Thursday the week counted as played for all 32 teams:
    # Sunday's teams lost that week's projection and got a half-empty "real" line.
    played = {g["week"] for g in full_schedule(season)
              if g.get("final") and ab in (g["home"], g["away"])}

    def accum(kind, weeks):
        out = defaultdict(lambda: {k: 0.0 for k in _STAT_KEYS})
        names = {}
        for w in weeks:
            for row in _sleeper_week(kind, season, w):
                pl = row.get("player") or {}
                if (pl.get("position") not in _POS
                        or _canon(row.get("team") or pl.get("team") or "") != ab):
                    continue
                pid = row.get("player_id")
                st = row.get("stats") or {}
                a = out[pid]
                for k in _STAT_KEYS:
                    a[k] += st.get(k) or 0.0
                names[pid] = {"name": (pl.get("first_name", "") + " " + pl.get("last_name", "")).strip(),
                              "pos": pl.get("position")}
        return out, names

    all_weeks = list(range(1, 19))
    proj_weeks = [w for w in all_weeks if w not in played]
    proj, names_p = accum("projections", proj_weeks)
    real, names_r = accum("stats", sorted(played)) if played else ({}, {})
    names = {**names_p, **names_r}

    def dk_season(t):
        return round(0.04 * t["pass_yd"] + 4 * t["pass_td"] - t["pass_int"]
                     + 0.1 * t["rush_yd"] + 6 * t["rush_td"]
                     + t["rec"] + 0.1 * t["rec_yd"] + 6 * t["rec_td"], 1)

    rows = []
    for pid, nm in names.items():
        p = proj.get(pid) or {k: 0.0 for k in _STAT_KEYS}
        r = real.get(pid)
        tot = {k: round((r[k] if r else 0.0) + p[k]) for k in _STAT_KEYS}
        if sum(tot.values()) < 5:              # camp bodies with no projection
            continue
        row = {"name": nm["name"], "pos": nm["pos"], **tot, "fpts": dk_season(
            {k: (r[k] if r else 0.0) + p[k] for k in _STAT_KEYS})}
        if r:
            row["real"] = {k: round(v) for k, v in r.items()}
        rows.append(row)
    rows.sort(key=lambda x: -x["fpts"])
    return {"team": _team_name(ab), "abbr": ab, "season": season,
            "weeks_played": len(played),
            "source": "Sleeper projections" + (" + real stats to date" if played else ""),
            "players": rows[:24]}
