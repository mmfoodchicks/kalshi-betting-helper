"""The NFL game viewer: one simulated game, play by play.

The owner (2026-10-29), after Toad Sports' TikTok sims: "view the most average
play ... for every game ... just being able to view play by play", then "on
the model screen be able to click or tap, maybe we can be cool and simulate
where the defense players are ... interceptions" -- and "leave out missed
tackles" (the engine has no contact model; the only source is PFR's charting,
display-only under the licence default). Designed and reviewed with a Fable
agent before a line was written; the record is research/reports/nfl_viewer.md.

WHAT IT SHOWS. The deep engine (nfl_deep_sim) plays the matchup N_SIMS times on
the board's own profiles (nfl_game_sim._deep_profiles), each game on its own
seed (game_seed) so any one replays exactly. The viewer opens on the TYPICAL
game: the one nearest the simulations' medians over the betting coordinates
(DIMS: margin, total, each side's net passing and rushing yards, turnovers and
plays), each coordinate scaled by its spread, among the games the side the
median margin favours WON (no ties; a median of 0 is a pick'em and either side
may win). A game stitched from each down's average play would never score or
punt like football -- the mean play is about five yards -- so "most average"
is a whole game. Without the winner rule the nearest game was a favourite's
LOSS once in eight matchups Fable measured, and the owner would read the
viewer's winner as the pick. K_RANDOM more games ("Another sim") are the first
seeds. The per-down table (_Downs) is over all N_SIMS games and answers the
owner's sentence as spoken: each offence's typical call and gain on each down.
The header's probability is the BOARD's deep figure, never a rate of these
games -- one model, one number.

WHO DID IT is drawn after the game, never inside it: the engine's play log
(play_game(log=)) has no players. Each event is told by Sleeper's projections
for the week -- the offence's own convention (nfl_dfs_engine.deal_team): the
starter throws, a carry goes to a back by projected carries (a rushing
touchdown by projected rushing touchdowns), a catch by projected receptions,
a missed target by projected targets less receptions -- the carrier of a run
and the catcher of a completion tilted (2026-12-02, _tilted) toward the man
whose own projected yards a carry / a catch make THAT play's gain likely, so a
deep gain goes to a deep receiver and team totals never move -- and a defender is
named only on an event the engine made certain: the tackle that ends an
in-bounds, non-scoring play, a sack, an interception, the forced fumble and
the recovery on a lost fumble, the returner on a return touchdown. No pass
breakups (an incompletion has no cause in the engine), no missed tackles, no
pressures. The draw has its own generator (the game's seed xor _NAME_SALT), so
the same game always tells the same story and naming can never move a number.
Run direction, pass side and the shotgun come from each team's own mix this
season (nflverse, the matchup store), shrunk toward the league's; pass length
is conditioned on the yards the play gained (a 48-yard completion was never
"short"). Kickoffs and punts are told as the engine plays them -- a spot, a
block, a return touchdown -- never a return, a fair catch or a touchback.

EVERY PLAYER OVER EVERY GAME (2026-12-02, the Players tab; PlayerDeal below). Each
of the N_SIMS games is told the same way and its credits summed into each
player's line, scored with DraftKings classic per game, and summarised: points
mean, median, 10th-95th percentiles and the chance of 10 / 15 / 20 / 25 / 30, every
stat's mean and median, each team's median outcome, the D/ST and the kicker. The
shown games are draws from those distributions, so the screen can say where a
player's line in the typical game sits in his own range -- the typical game is
nearest the TEAM medians, never each player's.

WHERE IT RUNS. Never in a web worker. The PC builds every upcoming game of the
week (pc_build, its boards pass) in a niced child and its boards sync uploads
the pieces; the server builds one game, on a request, in a niced child under
deep_cache.HEAVY_BUILD only when no piece exists or the PC's has aged past its
grace. One piece per game (piece_name), the games inside as JSON text so the
route serves one of them without building the other ten as objects. A game is
never built once it has kicked off, and a piece is served until kickoff +
SHOW_AFTER_KO_S marked as the pre-game simulation it is.
"""
import array
import bisect
import hashlib
import json
import os
import pickle
import random
import statistics
import time
import zlib

import dk_scoring
import errlog

SCHEMA = 1                  # the piece's shape; serve() refuses any other
PREFIX = "nflview_"
# The Pick 6 list's stats as the deal counts them (pick6_ledger.LIST_STAT's labels -> PD_STATS keys). Each game's
# build files every player's count of each over the N_SIMS games beside its piece (P6_PREFIX, inside boardshare's
# "nflview_" keep): the list shows the deep engine's median, mean and chance of the row's own line beside the week
# board's figure (the owner, 2026-12-07: "Show me what the simulator says. I want to see what this mega deep Sim says
# over sleeper sometimes"). Display only: nothing reads it to move a figure, and its player numbers are untested.
P6_STATS = {"pass yds": "py", "rush yds": "ry", "rec yds": "rcy", "receptions": "rc"}
P6_PREFIX = PREFIX + "p6_"
P6_VERSION = 1
N_SIMS = 5000               # medians move ~0.2 points at this N (Fable's check); 9.6 s a matchup (8.8-11.6)
K_RANDOM = 10
DIMS = ("margin", "total", "pass_home", "pass_away", "rush_home", "rush_away",
        "to_home", "to_away", "plays_home", "plays_away")
# A piece older than this is rebuilt (twice a day: Sleeper's injury news moves a
# roster inside a day, and Friday's ruled-out starter must leave Sunday's game).
REBUILD_S = 12 * 3600
# Served after kickoff (marked as the pre-game simulation) for this long, then
# refused; boardshare keeps the files (_KEEP_LONG, 8 days) so a game-day build
# failure never leaves a hole after the day-old sweep. A week since 2026-12-07
# (the owner, after Sunday night's game: "change the games to not get rid of their
# typical Sim view after the game started? I want to see what Dalton Schultz was
# mean for in receptions"): four hours closed it before the game had even ended.
# Nothing is rebuilt after kickoff, so what is served is the pre-game simulation
# exactly as it stood, never a hindsight one; under the 8-day keep so a file is
# never served past its retention.
SHOW_AFTER_KO_S = 7 * 86400
# Measured on week 8's fourteen games (the typical game and ten others, ~170
# events each, names and text): 400-433 KB a piece pickled, 36-39 KB a game as
# JSON. build_week refuses to publish a bigger one (ledgered NFLV-size). The
# route sends ONE game.
PIECE_MAX = 600_000
_NAME_SALT = 0x5EEDF00D
_GAME_TIMEOUT_S = 240       # one game's build in the child, generous for the server's shared core
# A pick'em (median margin 0) prefers a close game: the centre IS 0, and the
# nearest game by distance alone was a 7-point win on week 8's LV @ NYJ under a
# header reading NYJ 53.6% (Fable's build review, m7).
_PICKEM_MARGIN = 3
# Sunday's inactives land ~90 minutes before kickoff: a piece built before
# kickoff - _INACTIVES_S is rebuilt once kickoff is within _LATE_WINDOW_S, so the
# early games are not told with a roster hours old (Fable m6).
_INACTIVES_S = 85 * 60
_LATE_WINDOW_S = 75 * 60
# Only this week's games and next week's are simulated on request.
_WEEKS_AHEAD = 1
# One server build at a time across every gunicorn worker: HEAVY_BUILD is a
# per-process semaphore, and three taps on three games used to start three
# 60 MB children at once (Fable m4).
_SERVER_GATE = "nflview_build"
# Words for the roles a club may have no name for this week (the footnote's
# list and the NFLV-roles ledger note).
_ROLE_WORDS = {"qb": "quarterback", "car": "ball carrier", "rec": "receiver", "miss": "target",
               "tkl": "tackler", "sack": "pass rusher", "int": "interceptor", "k": "kicker"}

# ---- Flavour: measured on nflverse's 2025 regular season -----------------------------
# (scratch measurement, research/reports/nfl_viewer.md section 3). Each team's own
# 2026 mix is shrunk toward these by _FLAVOR_K plays; with no store, every team
# is the league.
_RUN_MIX = (("left end", 0.112), ("left tackle", 0.121), ("left guard", 0.132), ("up the middle", 0.269),
            ("right guard", 0.134), ("right tackle", 0.128), ("right end", 0.104))
_PASS_SIDE = (("left", 0.383), ("middle", 0.208), ("right", 0.409))
# P(nflverse "deep", air yards 15+) for a completion that gained under each bound:
# 0 of 8,468 completions under 15 yards, 27.7% at 15-19, 58.0% at 20-29, 75.9% at 30+.
_DEEP_CMP = ((15, 0.0), (20, 0.277), (30, 0.580), (10 ** 6, 0.759))
_DEEP_INC, _DEEP_INT = 0.299, 0.400
_SG_DROPBACK, _SG_RUN = 0.818, 0.418
_FLAVOR_K = 60.0

_OFF_POS = ("QB", "RB", "WR", "TE")
_IDP_POS = ("DL", "LB", "DB")
# A player under this share of his team's role total is not drawn for it (camp
# bodies with a token projection; keeps the piece's roster to the real rotation).
_MIN_SHARE = 0.02


def piece_name(season, week, home, away):
    return f"{PREFIX}{int(season)}_w{int(week):02d}_{away}_{home}"


def p6_name(season, week, home, away):
    return f"{P6_PREFIX}{int(season)}_w{int(week):02d}_{away}_{home}"


def game_seed(season, week, home, away, i):
    """Game i of a matchup. crc32, never hash(): str hashes change per process."""
    return zlib.crc32(f"{int(season)}|{int(week)}|{home}|{away}|{int(i)}".encode())


def summary(g):
    """One finished game's betting coordinates, in DIMS order. Passing is net of
    sacks; turnovers are interceptions plus lost fumbles."""
    h, a = g["h"], g["a"]
    return (h["pts"] - a["pts"], h["pts"] + a["pts"],
            h["pass_yds"] - h["sack_yds"], a["pass_yds"] - a["sack_yds"],
            h["rush_yds"], a["rush_yds"],
            h["int"] + h["fum_lost"], a["int"] + a["fum_lost"],
            h["plays"], a["plays"])


def choose(sums):
    """(index, centre, scale, side, distance) of the typical game among `sums`
    (summary tuples): the medians of every coordinate are the centre, each
    coordinate's population SD its scale; the candidates are the games whose
    margin has the median margin's sign (side +1 home, -1 away), ties never --
    with a median margin of 0 (side 0, a pick'em) any game with a winner, a game
    decided by _PICKEM_MARGIN or fewer first. The nearest candidate by squared
    scaled distance wins; equal distances keep the lower index. Medians, not
    means: turnovers, overtime totals and plays are skewed (Fable: mean and
    median picked the same game in 6 of 8 matchups)."""
    cols = list(zip(*sums))
    centre = [statistics.median(c) for c in cols]
    scale = [statistics.pstdev(c) or 1.0 for c in cols]
    m = centre[0]
    side = (m > 0) - (m < 0)
    best, best_k = None, None
    for i, s in enumerate(sums):
        if s[0] == 0 or (side and (s[0] > 0) != (side > 0)):
            continue
        d = sum(((x - c) / sc) ** 2 for x, c, sc in zip(s, centre, scale))
        k = (0 if side or abs(s[0]) <= _PICKEM_MARGIN else 1, d)
        if best_k is None or k < best_k:
            best, best_k = i, k
    return best, centre, scale, side, (best_k[1] if best_k else None)


# ---- The per-down table (Fable m7) -------------------------------------------------
_PLAYS = ("run", "cmp", "inc", "int", "sack")


def _success(down, dist, yd, td):
    """The standard success rule: 40% of the distance on first down, 60% on
    second, all of it on third and fourth; a touchdown always."""
    if td:
        return True
    need = dist * (0.4 if down == 1 else 0.6 if down == 2 else 1.0)
    return yd >= need


def _hmed(hist):
    """The median of an integer histogram {value: count}."""
    n = sum(hist.values())
    if not n:
        return None
    half, run = (n + 1) / 2.0, 0
    for v in sorted(hist):
        run += hist[v]
        if run >= half:
            return v
    return None


class _Downs:
    """Every offence's decisions down by down over all the simulated games:
    the call (run, dropback, punt, field goal), what the plays gained, how often
    they succeeded, moved the chains, were sacked or picked. Penalties and
    kneel-downs are not calls."""

    def __init__(self):
        self.c = {}

    def _cell(self, side, down):
        k = (side, down)
        c = self.c.get(k)
        if c is None:
            c = self.c[k] = {"n": 0, "dist": 0, "run": 0, "db": 0, "punt": 0, "fg": 0, "att": 0, "cmp": 0,
                             "sack": 0, "int": 0, "succ": 0, "first": 0, "plays": 0, "yds": 0,
                             "h_run": {}, "h_db": {}}
        return c

    def add(self, log):
        for e in log:
            k = e["k"]
            if k in _PLAYS:
                c = self._cell(e["o"], e["d"])
                c["n"] += 1
                c["plays"] += 1
                c["dist"] += e["t"]
                yd = e.get("yd", 0)
                td = bool(e.get("td"))
                c["yds"] += yd
                if k == "run":
                    c["run"] += 1
                    c["h_run"][yd] = c["h_run"].get(yd, 0) + 1
                else:
                    c["db"] += 1
                    c["h_db"][yd] = c["h_db"].get(yd, 0) + 1
                    if k == "sack":
                        c["sack"] += 1
                    else:
                        c["att"] += 1
                        c["cmp"] += k == "cmp"
                        c["int"] += k == "int"
                lost = e.get("to") in ("int", "fum") or e.get("six")
                if not lost and _success(e["d"], e["t"], yd, td):
                    c["succ"] += 1
                if td or e.get("fd"):
                    c["first"] += 1
            elif k in ("punt", "fg"):
                if k == "fg" and e.get("x") and e["d"] < 4:
                    continue            # the kick the clock forced on 1st-3rd down is not a call (Fable m8)
                c = self._cell(e["o"], e["d"])
                c["n"] += 1
                c["dist"] += e["t"]
                c[k] += 1

    def table(self, n_games):
        """{"home": [row for downs 1-4], "away": [...]}, rates in percent."""
        def pct(a, b):
            return round(100.0 * a / b, 1) if b else None
        out = {}
        for side, name in ((0, "home"), (1, "away")):
            rows = []
            for down in (1, 2, 3, 4):
                c = self.c.get((side, down))
                if not c or not c["n"]:
                    rows.append({"down": down, "n": 0})
                    continue
                hall = dict(c["h_run"])
                for v, m in c["h_db"].items():
                    hall[v] = hall.get(v, 0) + m
                call = "pass" if c["db"] >= c["run"] else "run"
                if down == 4 and max(c["punt"], c["fg"]) > c["run"] + c["db"]:
                    call = "punt" if c["punt"] >= c["fg"] else "field goal"
                rows.append({
                    "down": down, "per_game": round(c["n"] / n_games, 1), "dist": round(c["dist"] / c["n"], 1),
                    "run_pct": pct(c["run"], c["n"]), "pass_pct": pct(c["db"], c["n"]),
                    "punt_pct": pct(c["punt"], c["n"]), "fg_pct": pct(c["fg"], c["n"]),
                    "call": call,
                    "run_med": _hmed(c["h_run"]), "pass_med": _hmed(c["h_db"]), "yds_med": _hmed(hall),
                    "yds_mean": round(c["yds"] / c["plays"], 1) if c["plays"] else None,
                    "success": pct(c["succ"], c["plays"]), "first": pct(c["first"], c["plays"]),
                    "cmp_pct": pct(c["cmp"], c["att"]), "sack_pct": pct(c["sack"], c["db"]),
                    "int_pct": pct(c["int"], c["att"])})
            out[name] = rows
        return out


# ---- Flavour from this season's nflverse store --------------------------------------
def _shrunk(counts, n, league):
    return [(lab, (counts.get(lab, 0) + _FLAVOR_K * p) / (n + _FLAVOR_K)) for lab, p in league]


def flavor(season):
    """({team: {"run": [(label, p)], "pass": [(side, p)], "sg_db": p, "sg_run": p}},
    plays read). Each team's mix this season from the nflverse store
    (nfl_matchup_data), shrunk toward the league's 2025 mix by _FLAVOR_K plays;
    ({}, 0) without a store -- every team is then the league."""
    try:
        import nfl_data
        import nfl_matchup_data as D
        st = D.load_season(int(season))
    except Exception as e:
        errlog.note("NFLV-flavor", e)
        return {}, 0
    if not st or not st.get("n"):
        return {}, 0
    c, voc = st["cols"], st.get("vocab") or {}
    side, gap, kinds = voc.get("side") or D.SIDE, voc.get("gap") or D.GAP, voc.get("kind") or D.KIND
    k_run, k_att = kinds.index("run"), kinds.index("attempt")
    teams = [nfl_data._canon(t) for t in st["teams"]]
    acc = {}
    for i in range(st["n"]):
        tm = teams[c["off"][i]]
        a = acc.get(tm)
        if a is None:
            a = acc[tm] = {"run": {}, "nrun": 0, "pass": {}, "npass": 0, "db": 0, "sg_db": 0, "runs": 0, "sg_run": 0}
        kind, sg = c["kind"][i], c["sg"][i] == 1
        if c["db"][i] == 1:
            a["db"] += 1
            a["sg_db"] += sg
        elif kind == k_run:
            a["runs"] += 1
            a["sg_run"] += sg
        if kind == k_run:
            rl, rg = side[c["rloc"][i]], gap[c["rgap"][i]]
            lab = "up the middle" if rl == "middle" else f"{rl} {rg}" if rl in ("left", "right") and rg else None
            if lab:
                a["run"][lab] = a["run"].get(lab, 0) + 1
                a["nrun"] += 1
        elif kind == k_att:
            pl = side[c["ploc"][i]]
            if pl in ("left", "middle", "right"):
                a["pass"][pl] = a["pass"].get(pl, 0) + 1
                a["npass"] += 1
    out = {}
    for tm, a in acc.items():
        out[tm] = {"run": _shrunk(a["run"], a["nrun"], _RUN_MIX), "pass": _shrunk(a["pass"], a["npass"], _PASS_SIDE),
                   "sg_db": (a["sg_db"] + _FLAVOR_K * _SG_DROPBACK) / (a["db"] + _FLAVOR_K),
                   "sg_run": (a["sg_run"] + _FLAVOR_K * _SG_RUN) / (a["runs"] + _FLAVOR_K)}
    return out, int(st["n"])


def _league_flavor():
    return {"run": list(_RUN_MIX), "pass": list(_PASS_SIDE), "sg_db": _SG_DROPBACK, "sg_run": _SG_RUN}


# ---- Names from Sleeper's week -------------------------------------------------------
def sleeper_rows(season, week):
    """(offence, IDP, kicker) rows of Sleeper's weekly projections; a failed
    fetch is an empty list (that side's events are then told without names)."""
    import nfl_data
    return tuple(nfl_data._rows(int(season), int(week), pos) or [] for pos in (_OFF_POS, _IDP_POS, ("K",)))


def _short(first, last):
    f, la = (first or "").strip(), (last or "").strip()
    return f"{f[:1]}.{la}" if f and la else (la or f)


def rosters(rows, teams, doubt=None, gains=True):
    """(players, roles) for the game's two clubs (`teams`: home, away, nfl_data
    codes). players: [{"n": "J.Allen", "f": "Josh Allen", "p": "QB", "t": side}];
    roles[side]: {role: [(player index, weight)]} plus "qb" and "k" (one index or
    None), and -- with `gains` -- "rec_s" / "car_s": {player index: (share
    multiplier, gain scale)} (fit_scales), which tilt who caught a pass or carried the ball toward the man
    whose own yards a catch / a carry make THIS play's gain likely (_tilted).
    gains=False is the first version's draw exactly (research and the guards'
    before-and-after). Nobody tagged out-type (nfl_game_sim._AVAIL_OUT) is drawn for anything,
    nobody the slate holds in doubt (`doubt`: {(team, full name)} from
    nfl_game_sim.availability -- "Questionable after missing his last game" is
    the rule that takes a quarterback's legs off the board, and the viewer named
    him as the thrower of every pass), and nobody under _MIN_SHARE of his team's
    role total."""
    import nfl_data
    from nfl_game_sim import _AVAIL_OUT
    off_rows, idp_rows, k_rows = rows
    side_of = {t: s for s, t in enumerate(teams)}
    players, index = [], {}
    pstats = []                           # each player's Sleeper stats (his first row), beside players
    roles = [{} for _ in teams]

    def player(r, side):
        pid = str(r.get("player_id") or "")
        if pid in index:
            return index[pid]
        p = r.get("player") or {}
        nm = " ".join(x for x in ((p.get("first_name") or "").strip(), (p.get("last_name") or "").strip()) if x)
        players.append({"n": _short(p.get("first_name"), p.get("last_name")), "f": nm,
                        "p": p.get("position") or "", "t": side})
        pstats.append(r.get("stats") or {})
        index[pid] = len(players) - 1
        return index[pid]

    def usable(r):
        team = nfl_data._canon(r.get("team"))
        side = side_of.get(team)
        if side is None:
            return None
        p = r.get("player") or {}
        if (p.get("injury_status") or "") in _AVAIL_OUT:
            return None
        full = " ".join(x for x in ((p.get("first_name") or "").strip(), (p.get("last_name") or "").strip()) if x)
        if doubt and (team, full) in doubt:
            return None
        return side

    cand = [{} for _ in teams]           # side -> role -> [(row, weight)]

    def add(side, role, r, w):
        if w and w > 0:
            cand[side].setdefault(role, []).append((r, float(w)))

    for r in off_rows:
        side = usable(r)
        if side is None:
            continue
        st = r.get("stats") or {}
        pos = (r.get("player") or {}).get("position")
        if pos == "QB":
            add(side, "qb", r, st.get("pass_att"))
        add(side, "car", r, st.get("rush_att"))
        add(side, "rtd", r, st.get("rush_td"))
        if pos != "QB":
            add(side, "rec", r, st.get("rec"))
            add(side, "rctd", r, st.get("rec_td"))
            add(side, "miss", r, (st.get("rec_tgt") or 0) - (st.get("rec") or 0))
        add(side, "kr", r, st.get("def_kr_yd"))
        add(side, "pr", r, st.get("pr_yd"))
    for r in idp_rows:
        side = usable(r)
        if side is None:
            continue
        st = r.get("stats") or {}
        add(side, "tkl", r, st.get("idp_tkl_solo") or st.get("idp_tkl"))
        add(side, "sack", r, st.get("idp_sack"))
        add(side, "int", r, st.get("idp_int"))
        add(side, "ff", r, st.get("idp_ff"))
        add(side, "fr", r, st.get("idp_fum_rec"))
        add(side, "kr", r, st.get("def_kr_yd"))
        add(side, "pr", r, st.get("def_pr_yd"))
    for r in k_rows:
        side = usable(r)
        if side is None:
            continue
        st = r.get("stats") or {}
        add(side, "k", r, (st.get("fga") or 0) + (st.get("xpa") or 0) or st.get("pts_ppr"))
    for side in range(len(teams)):
        for role, lst in cand[side].items():
            tot = sum(w for _r, w in lst)
            if role in ("qb", "k"):
                # one man: the most projected one left, however small his share
                # (a starter held in doubt hands the passes to the backup, whose
                # projection is a token one until Sleeper moves it)
                keep = sorted(lst, key=lambda rw: -rw[1])
                roles[side][role] = player(keep[0][0], side) if keep else None
            else:
                keep = sorted(((r, w) for r, w in lst if w >= _MIN_SHARE * tot), key=lambda rw: -rw[1])
                roles[side][role] = [(player(r, side), w) for r, w in keep]
        roles[side].setdefault("qb", None)
        roles[side].setdefault("k", None)
        if gains:
            for role, nkey, ykey, k_, out, kind in (("rec", "rec", "rec_yd", _GAIN_K_REC, "rec_s", "cmp"),
                                                    ("car", "rush_att", "rush_yd", _GAIN_K_CAR, "car_s", "run")):
                lst = roles[side].get(role) or []
                tg = gain_scales([(pstats[pi].get(nkey), pstats[pi].get(ykey)) for pi, _w in lst], k_)
                if tg:
                    fit = fit_scales([w for _pi, w in lst], tg, kind)
                    roles[side][out] = {pi: v for (pi, _w), v in zip(lst, fit)}
    return players, roles


# ---- Who gained the yards (2026-12-02) ---------------------------------------------
# The first version drew who caught a pass by projected receptions alone, whatever
# the play gained, so every catch carried the team's average gain: in the
# development check (research/nfl_viewer_players_check.py, report section 11) a
# back caught 10.5-10.7 yards a catch against Sleeper's 7.1-7.7 and a lead
# receiver 10.6-11.0 against 13.4 -- a lead back's DraftKings points read ~2 high,
# a lead receiver's ~1.2-1.6 low. Now the catcher of a completion and the carrier
# of a run are drawn by Bayes on the play the engine ALREADY played:
#
#     P(player | gain) ~ his share x f_p(gain),   f_p(y) = g(y / s_p) / s_p,
#
# g the engine's own league gain distribution for that kind of play (gain_density:
# every non-touchdown completion, or run, of _GAIN_GAMES league-average games on
# the shipped tables, smoothed), s_p his Sleeper yards a catch (a carry) over his
# team's -- a scale family. Each man's two parameters, a multiplier a_p on his
# share and his scale s_p, are FITTED (fit_scales) so that with the team's gains
# distributed as g the draw hands him exactly his share of the catches (carries)
# and his own yards a catch (a carry) relative to the team's, to within 1.5% (the guard's tolerance, VP7):
#
#     P(player | gain) ~ a_p x share_p x g(gain / s_p) / s_p.
#
# Without a_p the posterior's catch shares drift from the projected ones, and
# fitting the scale alone moved catches instead of yards (the lead receiver
# -3.7 receiving yards a game, worse than the plain ratio's -2.0). Measured on the
# engine's own games (research/nfl_viewer_players_check.py, 5,000 games): catch
# shares within 0.06 a game of Sleeper's; yards a catch 12.56 for a lead receiver
# projected 13.39 and 7.96 for a lead back projected 7.74 (the boards' deal 12.73,
# 7.69) -- the rest is the game, not the family: touchdown catches keep the
# touchdown shares and the red zone shortens every gain. One draw per play as
# before, so the generator's sequence is unchanged and nothing the engine played
# moves: every gain, every team total, every told game's team box and every other
# name's draw stay exactly; only WHO is named for the yards changes. Touchdown
# catches and runs keep the touchdown shares (rctd / rtd): their gain is cut at the
# goal line, so it says little about who ran the route. A man with no yardage
# projection takes scale 1 (the team's); a team whose rows carry no yardage at all
# is the first version's draw exactly.
_GAIN_GAMES = 400            # league games g is measured on: ~16,000 catches and ~20,000 runs, smoothed below
_GAIN_LO, _GAIN_HI = -20, 99  # the support kept; a gain outside is read at the edge (each edge holds < 0.1%)
_GAIN_SMOOTH = (1, 2, 3, 2, 1)   # a triangular kernel over whole yards, so a rescaled read between yards is smooth
_GAIN_PSEUDO = 0.5           # added to every whole-yard count before smoothing: no yard has zero density
# Light shrinkage of a man's projected yards a catch (a carry) toward his team's, in
# catches (carries): a token projection (0.2 catches for 4 yards, 20 a catch) is
# not a deep threat. A starter moves a few percent (5.6 catches at 13.4 -> 13.2).
_GAIN_K_REC, _GAIN_K_CAR = 0.5, 1.0
_GAIN_S_RANGE = (0.4, 2.5)   # a scale outside is clamped
_GAIN_G = {}


def gain_scales(stats, k_shrink):
    """Each candidate's TARGET gain ratio from [(projected count, projected yards)]:
    his yards per count, shrunk toward the team's by k_shrink counts, over the
    team's (the summed yards over the summed counts of those with a yardage line);
    1 for a man with none. None with fewer than two candidates or no yardage at all
    (nothing to tilt). fit_scales turns the ratios into the draw's scales."""
    have = [(float(n or 0.0), (None if y is None else float(y))) for n, y in stats]
    if len(have) < 2:
        return None
    tn = sum(n for n, y in have if y is not None and n > 0)
    ty = sum(y for n, y in have if y is not None and n > 0)
    if tn <= 0 or ty <= 0:
        return None
    mu_t = ty / tn
    lo, hi = _GAIN_S_RANGE
    return [min(hi, max(lo, ((y + k_shrink * mu_t) / (n + k_shrink)) / mu_t)) if (y is not None and n > 0) else 1.0
            for n, y in have]


def gain_density(kind):
    """The engine's league gain distribution for `kind` ("cmp" or "run", no
    touchdowns) as a smoothed density on whole yards _GAIN_LO.._GAIN_HI (index 0 at
    _GAIN_LO), built once a process from _GAIN_GAMES league-average games on fixed
    seeds and the shipped tables -- the same in every process."""
    g = _GAIN_G.get(kind)
    if g is not None:
        return g
    import nfl_deep_sim as E
    T = E.tables()
    h, a = E.league_profile(T, "LGH"), E.league_profile(T, "LGA")
    width = _GAIN_HI - _GAIN_LO + 1
    counts = {"cmp": [0] * width, "run": [0] * width}
    for i in range(_GAIN_GAMES):
        lg = []
        E.play_game(h, a, random.Random(zlib.crc32(f"viewer-gain|{i}".encode())), T, log=lg)
        for e in lg:
            if e["k"] in counts and not e.get("td"):
                counts[e["k"]][min(_GAIN_HI, max(_GAIN_LO, e.get("yd", 0))) - _GAIN_LO] += 1
    half = len(_GAIN_SMOOTH) // 2
    for kd, c in counts.items():
        raw = [x + _GAIN_PSEUDO for x in c]
        sm = []
        for j in range(width):
            num = den = 0.0
            for d, wk in enumerate(_GAIN_SMOOTH):
                jj = j + d - half
                if 0 <= jj < width:
                    num += wk * raw[jj]
                    den += wk
            sm.append(num / den)
        tot = sum(sm)
        _GAIN_G[kd] = [x / tot for x in sm]
    return _GAIN_G[kind]


# Fixed-point steps. With the team's share-weighted mean scale held at 1 the fit
# settles in under 20 steps on the development check's offence (identical to 1e-12
# from 20 to 320 steps); 40 is the margin.
_FIT_ITERS = 40


def fit_scales(shares, targets, kind):
    """[(a_p, s_p)] for candidates with these `shares` (their role weights) and
    target gain ratios (gain_scales): moved until the draw
    P(p | y) ~ a_p share_p g(y / s_p) / s_p, applied to gains distributed as g
    itself, hands each man his share of the plays exactly and a mean gain as near
    target_p x g's mean as the family reaches -- within 1.5% on the development
    check's offence -- with the team's share-weighted mean scale held at 1.

    WHY THE HOLD. Stretching every man by a common factor weakens what a gain says
    about who made it, and wider ratios between the men restore it, so without the
    hold the fit slides along that ridge (every scale growing, the lead receiver's
    into the clamp) and never settles. Held at 1, the team's mixture keeps g's own
    scale and the answer is unique. Deterministic (multiplicative steps over g's
    whole-yard grid); s_p clamped to _GAIN_S_RANGE. Targets all 1 give (1, 1) for
    everyone: no tilt."""
    dens = gain_density(kind)
    ys = [float(j + _GAIN_LO) for j in range(len(dens))]
    m_g = sum(d * y for d, y in zip(dens, ys))
    tot = float(sum(shares)) or 1.0
    pi = [w / tot for w in shares]
    lo, hi = _GAIN_S_RANGE
    if all(abs(t - 1.0) < 1e-12 for t in targets) or m_g <= 0:
        return [(1.0, 1.0) for _t in targets]
    sc, am = list(targets), [1.0] * len(targets)
    for _it in range(_FIT_ITERS):
        num = [0.0] * len(sc)
        den = [0.0] * len(sc)
        for d, y in zip(dens, ys):
            lik = [a * p * _gain_f(dens, y / s) / s for a, p, s in zip(am, pi, sc)]
            z = sum(lik)
            if z <= 0:
                continue
            for k, lk in enumerate(lik):
                q = d * lk / z
                num[k] += q * y
                den[k] += q
        n_s = []
        for s_, t, nu, de in zip(sc, targets, num, den):
            got = (nu / de) / m_g if de > 0 else t
            n_s.append(s_ * (t / got) if got > 0 else s_)
        hold = sum(p * s_ for p, s_ in zip(pi, n_s)) or 1.0
        sc = [min(hi, max(lo, s_ / hold)) for s_ in n_s]
        am = [a * (p / de) if de > 0 and p > 0 else a for a, p, de in zip(am, pi, den)]
    return list(zip(am, sc))


def _gain_f(dens, y):
    """g at a real-valued gain y: linear between whole yards, the edge outside."""
    x = min(float(_GAIN_HI), max(float(_GAIN_LO), y)) - _GAIN_LO
    j = int(x)
    if j >= len(dens) - 1:
        return dens[-1]
    f = x - j
    return dens[j] * (1.0 - f) + dens[j + 1] * f


def _tilted(cands, fits, y, kind):
    """`cands` [(index, share)] reweighted by a_p g(y / s_p) / s_p (`fits`: {index:
    (a_p, s_p)}, fit_scales); the list itself when there is nothing to tilt (no
    fits: the first version's draw)."""
    if not cands or not fits:
        return cands
    dens = gain_density(kind)
    out = []
    for i, w in cands:
        a, sc = fits.get(i, (1.0, 1.0))
        out.append((i, a * w * _gain_f(dens, y / sc) / sc))
    return out if sum(w for _i, w in out) > 0 else cands


def _draw(rng, cands):
    """One index of `cands` [(index, weight)] by weight, or None for an empty list."""
    if not cands:
        return None
    tot = sum(w for _i, w in cands)
    x = rng.random() * tot
    for i, w in cands:
        x -= w
        if x < 0:
            return i
    return cands[-1][0]


def _mix(rng, mix):
    x = rng.random() * sum(p for _l, p in mix)
    for lab, p in mix:
        x -= p
        if x < 0:
            return lab
    return mix[-1][0]


# ---- Telling one game ------------------------------------------------------------------
_ORD = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
_PERIOD = {1: "the 1st quarter", 2: "the 2nd quarter", 3: "the 3rd quarter", 4: "the 4th quarter"}


def _ax(side, ytg):
    """The absolute yard line of a ball `ytg` yards from `side`'s goal: 0 is the
    home goal line, 100 the away one; home attacks toward 100 all game."""
    return 100 - ytg if side == 0 else ytg


def _spot(teams, side, ytg):
    if ytg == 50:
        return "the 50"
    if ytg > 50:
        return f"the {teams[side]} {100 - ytg}"
    return f"the {teams[1 - side]} {ytg}"


def _yds(n):
    if n == 0:
        return "no gain"
    if n < 0:
        return f"a loss of {-n}"
    return f"{n} yard" + ("" if n == 1 else "s")


def tell(log, players, roles, teams, seed, flav=None):
    """The display events of one logged game: text, the ball's path on the field,
    the named players and their box-score credits ("cr": [[player, stat, n]]).
    Draws only from its own generator (the game's seed xor _NAME_SALT)."""
    rng = random.Random(seed ^ _NAME_SALT)
    flav = flav or {}
    fl = [flav.get(teams[0]) or _league_flavor(), flav.get(teams[1]) or _league_flavor()]
    nm = [p["n"] for p in players]
    out = []
    pending_ret = None                           # the returner / interceptor of a return touchdown

    def name(i, fallback):
        return nm[i] if i is not None else fallback

    for e in log:
        k, o = e["k"], e.get("o")
        ev = {"k": k, "q": e["q"], "c": e["c"], "s": list(e["s"])}
        if o is not None:
            ev["o"] = o
        cr = []
        if k in _PLAYS or k == "kneel":
            d_, t, y = e["d"], e["t"], e["y"]
            off, dfn = roles[o], roles[1 - o]
            ev.update(d=d_, t=t, y=y, x0=_ax(o, y), fx=_ax(o, 0 if t >= y else y - t), yd=e.get("yd", 0))
            qb = off.get("qb")
            qbn = name(qb, f"{teams[o]} QB")
            dropback = k in ("cmp", "inc", "int", "sack")
            ev["f"] = "g" if rng.random() < fl[o]["sg_db" if dropback else "sg_run"] else "u"
            yd = e.get("yd", 0)
            td, to = bool(e.get("td")), e.get("to")
            oob = bool(e.get("ob"))
            txt, ban, ca, df = "", None, None, None
            if k == "kneel":
                ca = qb
                txt = f"{qbn} kneels."
                ev["x1"] = _ax(o, min(99, y + 1))
            elif k == "run":
                if td and off.get("rtd"):
                    ca = _draw(rng, off.get("rtd"))
                else:
                    # who carried THIS gain (_tilted); a touchdown keeps the touchdown shares
                    ca = _draw(rng, off.get("car") if td else _tilted(off.get("car"), off.get("car_s"), yd, "run"))
                dirn = _mix(rng, fl[o]["run"])
                ev["lr"] = -1 if dirn.startswith("left") else 1 if dirn.startswith("right") else 0
                who = name(ca, teams[o])
                cr += [[ca, "ra", 1], [ca, "ry", yd]]
                if td:
                    cr.append([ca, "rtd", 1])
                    txt = f"{who} runs {dirn}, {yd} yard{'s' if yd != 1 else ''} for a TOUCHDOWN."
                else:
                    txt = f"{who} runs {dirn} for {_yds(yd)}"
            elif k in ("cmp", "inc", "int"):
                side_ = _mix(rng, fl[o]["pass"])
                if k == "cmp":
                    deep = rng.random() < next(p for b, p in _DEEP_CMP if yd < b)
                    if td and off.get("rctd"):
                        ca = _draw(rng, off.get("rctd"))
                    else:
                        # who caught THIS gain (_tilted): a deep gain goes to a deep receiver
                        ca = _draw(rng, off.get("rec") if td else _tilted(off.get("rec"), off.get("rec_s"), yd, "cmp"))
                else:
                    deep = rng.random() < (_DEEP_INC if k == "inc" else _DEEP_INT)
                    ca = _draw(rng, off.get("miss"))
                ev["lr"] = {"left": -1, "middle": 0, "right": 1}[side_]
                ev["deep"] = int(deep)
                how = f"{'deep' if deep else 'short'} {side_}"
                who = name(ca, "a receiver")
                cr += [[qb, "pa", 1], [ca, "tg", 1]]
                if k == "cmp":
                    cr += [[qb, "pc", 1], [qb, "py", yd], [ca, "rc", 1], [ca, "rcy", yd]]
                    if td:
                        cr += [[qb, "ptd", 1], [ca, "rctd", 1]]
                        txt = f"{qbn} pass {how} to {who}, {yd} yard{'s' if yd != 1 else ''}, TOUCHDOWN."
                    else:
                        txt = f"{qbn} pass {how} to {who} for {_yds(yd)}"
                elif k == "inc":
                    txt = f"{qbn} pass incomplete {how}, intended for {who}."
                    ev["x1"] = ev["x0"]
                else:
                    df = _draw(rng, dfn.get("int"))
                    cr += [[qb, "pi", 1], [df, "in", 1]]
                    by = name(df, teams[1 - o])
                    # The engine draws where the defence takes over, net of the
                    # throw and the return together (nfl_deep_fit's int_ret) --
                    # never a return length, so none is told.
                    if e.get("six"):
                        cr.append([df, "dtd", 1])
                        pending_ret = df
                        txt = (f"{qbn} pass {how}, intended for {who}, INTERCEPTED by {by} and returned "
                               "for a TOUCHDOWN.")
                        ev["x1"] = _ax(1 - o, 0)
                    else:
                        txt = (f"{qbn} pass {how}, intended for {who}, INTERCEPTED by {by}. {teams[1 - o]} "
                               f"takes over at {_spot(teams, 1 - o, e['ty'])}.")
                        ev["x1"] = _ax(1 - o, e["ty"])
                    ban = "int"
            else:                                  # sack
                ca = qb
                df = _draw(rng, dfn.get("sack"))
                cr += [[qb, "sk", 1], [qb, "sky", -yd], [df, "sa", 1]]
                if yd > 0:
                    # The engine's sack yards are EFFECTIVE yards (where the next
                    # snap was, penalties enforced: nfl_deep_fit), and about one
                    # sack in twelve it draws nets yards -- most of them a fit
                    # error on fourth-down turnovers (research/reports/nfl_viewer.md
                    # section 6.2). Told as the engine played it, and MARKED: it
                    # sat unmarked in the typical game of the first matchup the
                    # owner would open (Fable's build review, M1).
                    txt = (f"{qbn} sacked by {name(df, teams[1 - o])}; the play nets +{_yds(yd)} "
                           "(a fitted-table artifact: see Not modelled)")
                    ev["art"] = 1
                else:
                    txt = f"{qbn} sacked by {name(df, teams[1 - o])} for {_yds(yd)}"
            if k in ("run", "cmp", "sack") and not td:
                if e.get("sf"):
                    if k != "sack":
                        df = _draw(rng, dfn.get("tkl"))
                        cr.append([df, "tk", 1])
                        txt += f", tackled in the end zone by {name(df, teams[1 - o])}"
                    txt += ": SAFETY."
                    ban = "sf"
                    ev["x1"] = _ax(o, 100)
                elif to == "fum":
                    ff = df if k == "sack" else _draw(rng, dfn.get("ff"))
                    fr = _draw(rng, dfn.get("fr"))
                    cr += [[ca, "fl", 1], [ff, "ff", 1], [fr, "fr", 1]]
                    ev["xi"] = _ax(o, y - yd)
                    df = fr if fr is not None else ff
                    if e.get("six"):
                        # a fumble returned for a touchdown (the deep engine from ENGINE_VERSION 2,
                        # research/reports/fumble_td_fix.md): no spot, the recoverer scores, told as the
                        # pick-six is. The engine before that version never logs one.
                        cr.append([df, "dtd", 1])
                        pending_ret = df
                        ev["x1"] = _ax(1 - o, 0)
                        txt += (f" -- FUMBLES, forced by {name(ff, teams[1 - o])}, recovered by "
                                f"{name(fr, teams[1 - o])} and returned for a TOUCHDOWN.")
                    else:
                        ev["x1"] = _ax(1 - o, e["ty"])
                        txt += (f" -- FUMBLES, forced by {name(ff, teams[1 - o])}, recovered by "
                                f"{name(fr, teams[1 - o])} at {_spot(teams, 1 - o, e['ty'])}.")
                    ban = "fum"
                else:
                    if k != "sack":
                        if oob:
                            txt += ", out of bounds"
                        else:
                            df = _draw(rng, dfn.get("tkl"))
                            cr.append([df, "tk", 1])
                            txt += f" (tackled by {name(df, teams[1 - o])})"
                    if to == "downs":
                        txt += f". TURNOVER ON DOWNS at {_spot(teams, 1 - o, e['ty'])}."
                        ev["x1"] = _ax(1 - o, e["ty"])
                        ban = "tod"
                    else:
                        y2 = e.get("y2", y - yd)
                        ev["x1"] = _ax(o, y2)
                        if e.get("fd"):
                            txt += ". First down."
                        else:
                            txt += "."
                        if y - yd >= 100:
                            txt += f" Ball at {_spot(teams, o, 99)}."
            if td:
                ev["x1"] = _ax(o, 0)
                ban = "td"
            if k == "inc" and to == "downs":
                txt += f" TURNOVER ON DOWNS at {_spot(teams, 1 - o, e['ty'])}."
                ban = "tod"
            ev["txt"] = txt
            if ca is not None:
                ev["ca"] = ca
            if df is not None:
                ev["df"] = df
            if ban:
                ev["b"] = ban
            if e.get("fd") or td:
                ev["fd"] = 1
        elif k == "pen":
            o_ = o
            ev.update(d=e["d"], t=e["t"], y=e["y"], x0=_ax(o_, e["y"]), x1=_ax(o_, e["y2"]),
                      fx=_ax(o_, 0 if e["t"] >= e["y"] else e["y"] - e["t"]), yd=e["yd"])
            yd = e["yd"]
            txt = f"Penalty, no play: {'+' if yd > 0 else ''}{yd} yards"
            # `fd`: the next snap was a first down (the fit's flag) -- by the
            # penalty's yards or automatically; the engine does not say which
            ev["txt"] = txt + (". First down." if e.get("fd") else ".")
        elif k == "punt":
            ev.update(d=e["d"], t=e["t"], y=e["y"], x0=_ax(o, e["y"]))
            res = e["res"]
            if res == "td":
                ret = _draw(rng, roles[1 - o].get("pr"))
                pending_ret = ret
                cr.append([ret, "ktd", 1])
                ev["x1"] = _ax(1 - o, 0)
                ev["txt"] = f"{teams[o]} punts -- returned for a TOUCHDOWN by {name(ret, teams[1 - o])}!"
                if ret is not None:
                    ev["ca"] = ret
            else:
                ev["x1"] = _ax(1 - o, e["y2"])
                if res == "blocked":
                    ev["txt"] = f"{teams[o]} punt BLOCKED. {teams[1 - o]} takes over at {_spot(teams, 1 - o, e['y2'])}."
                    ev["b"] = "blk"
                else:
                    ev["txt"] = f"{teams[o]} punts. {teams[1 - o]} takes over at {_spot(teams, 1 - o, e['y2'])}."
        elif k == "fg":
            kk = roles[o].get("k")
            kn = name(kk, teams[o])
            ev.update(d=e["d"], t=e["t"], y=e["y"], x0=_ax(o, e["y"]), kd=e["kd"])
            pre = "With the clock running out, " if e.get("x") else ""
            cr.append([kk, "fga", 1])
            if e["res"] == "good":
                cr.append([kk, "fgm", 1])
                ev["x1"] = _ax(o, -10)
                ev["txt"] = f"{pre}{kn} {e['kd']}-yard field goal is GOOD."
                ev["b"] = "fg"
            else:
                ev["x1"] = _ax(1 - o, e["y2"])
                if e["res"] == "blocked":
                    ev["txt"] = (f"{pre}{kn} {e['kd']}-yard field goal is BLOCKED. {teams[1 - o]} takes over at "
                                 f"{_spot(teams, 1 - o, e['y2'])}.")
                    ev["b"] = "blk"
                else:
                    ev["txt"] = (f"{pre}{kn} {e['kd']}-yard field goal is NO GOOD. {teams[1 - o]} takes over at "
                                 f"{_spot(teams, 1 - o, e['y2'])}.")
                    ev["b"] = "fgx"
            if kk is not None:
                ev["ca"] = kk
        elif k == "try":
            kk = roles[o].get("k")
            if e["two"]:
                ev.update(x0=_ax(o, 2), x1=_ax(o, 0) if e["ok"] else _ax(o, 2))
                ev["txt"] = f"{teams[o]} two-point try {'is GOOD' if e['ok'] else 'fails'}."
            else:
                cr.append([kk, "xpa", 1])
                if e["ok"]:
                    cr.append([kk, "xpm", 1])
                ev.update(x0=_ax(o, 15), x1=_ax(o, -10) if e["ok"] else _ax(o, 15))
                ev["txt"] = f"{name(kk, teams[o])} extra point is {'good' if e['ok'] else 'NO GOOD'}."
                if kk is not None:
                    ev["ca"] = kk
        elif k == "ko":
            ev["x0"] = _ax(o, 65)
            res = e["res"]
            if res == "td":
                ret = _draw(rng, roles[1 - o].get("kr"))
                pending_ret = ret
                cr.append([ret, "ktd", 1])
                ev["x1"] = _ax(1 - o, 0)
                ev["txt"] = f"{teams[o]} kicks off -- returned for a TOUCHDOWN by {name(ret, teams[1 - o])}!"
                if ret is not None:
                    ev["ca"] = ret
            elif res == "onside_kept":
                ev["x1"] = _ax(o, e["y2"])
                ev["txt"] = f"{teams[o]} onside kick -- RECOVERED by {teams[o]} at {_spot(teams, o, e['y2'])}."
                ev["b"] = "onside"
            elif res == "onside_lost":
                ev["x1"] = _ax(1 - o, e["y2"])
                ev["txt"] = f"{teams[o]} onside kick -- {teams[1 - o]} recovers at {_spot(teams, 1 - o, e['y2'])}."
            else:
                ev["x1"] = _ax(1 - o, e["y2"])
                ev["txt"] = f"{teams[o]} kicks off. {teams[1 - o]} starts at {_spot(teams, 1 - o, e['y2'])}."
        elif k == "fk":
            ev.update(x0=_ax(o, 80), x1=_ax(1 - o, e["y2"]))
            ev["txt"] = f"{teams[o]} free kick after the safety. {teams[1 - o]} starts at {_spot(teams, 1 - o, e['y2'])}."
        elif k == "rtd":
            ev["txt"] = f"TOUCHDOWN, {teams[o]}" + (f" ({nm[pending_ret]})." if pending_ret is not None else ".")
            ev["b"] = "td"
            pending_ret = None
        elif k == "2mw":
            ev["txt"] = "Two-minute warning."
            ev["b"] = "2mw"
        elif k == "end":
            q = e["q"]
            h_, a_ = e["s"]
            if q == 2:
                ev["txt"] = "Halftime."
            elif q == 4:
                ev["txt"] = "End of regulation." + (" Tied: overtime." if h_ == a_ else "")
            elif q >= 5:
                ev["txt"] = "End of overtime."
            else:
                ev["txt"] = f"End of {_PERIOD[q]}."
            ev["b"] = "end"
        elif k == "ot":
            kick = e["kick"]
            ev["o"] = kick
            ev["txt"] = f"Overtime: {teams[kick]} kicks off to {teams[1 - kick]}."
            ev["b"] = "ot"
        elif k == "fin":
            h_, a_ = e["s"]
            ev["txt"] = (f"FINAL{' (OT)' if e.get('ot') else ''}: {teams[1]} {a_}, {teams[0]} {h_}"
                         + (" -- a tie." if h_ == a_ else "."))
            ev["b"] = "fin"
        else:
            ev["txt"] = ""
        cr = [c for c in cr if c[0] is not None]
        if cr:
            ev["cr"] = cr
        out.append(ev)
    return out


def team_box(b):
    """The engine's box for one side, the fields the viewer prints."""
    keep = ("pts", "q", "plays", "pass_att", "comp", "pass_yds", "sacks", "sack_yds", "int", "rush_att",
            "rush_yds", "td_pass", "td_rush", "td_ret", "fg_made", "fg_att", "xp_made", "two_made", "punts",
            "fum_lost", "first", "pen", "top", "third_att", "third_conv", "fourth_go", "fourth_conv",
            "rz_trips", "rz_td", "kneels")
    return {k: b[k] for k in keep}


# ---- Every player over every game (the owner's section 5, 2026-12-02) -----------------
# The owner, researching DraftKings Best Ball rosters: each player's own figures
# without re-running random sims. The typical game is ONE game, the one nearest
# the TEAM medians, so a receiver's line in it can sit anywhere in his own range;
# these are each player's figures over ALL N_SIMS games of the matchup.
#
# HOW A PLAYER GETS HIS LINE IN A GAME. Exactly as the play-by-play names him:
# every game is told by tell() on its own seed, and his line is the sum of his
# credits (`cr`). The typical game and the ten others are draws from the very
# distributions summarised here, credit for credit (build_game refuses a shown
# game whose line differs; a guard holds it too). Nothing new is drawn -- no
# second allocation, no share noise. Two additions to the credits, both what
# DraftKings' box score and nfl_dfs_engine.deal_team do: a kneel-down is the
# quarterback's rush for the yards the engine logs (-1), and a kicker's made
# field goals are tiered by distance off the engine's box (nfl_deep_sim counts
# fg_0_39 / fg_40_49 / fg_50p as it kicks; tell credits makes and tries only).
#
# SCORING. DraftKings classic off dk_scoring.NFL_OFF, every category a player
# here can earn -- yards, touchdowns, receptions, interceptions, lost fumbles,
# kick and punt return touchdowns (the returner tell names) and the 300 / 100 /
# 100-yard bonuses -- scored PER GAME in integer hundredths (a passing yard is
# 4 of them, so no float drift), then summarised: never points of a mean line (a
# 300-yard bonus on a 280-yard mean is paid in the games that reach 300). Worth 0
# to every player because nobody is dealt one (as on the DFS boards, whose
# dk_offense scores neither): two-point conversions (the engine tries them as a
# team, with no ball carrier) and fumble-recovery touchdowns (the engine plays
# none). The kicker off NFL_K and the D/ST off NFL_DST, both from the game's two
# boxes -- nfl_dfs_engine.dk_kicker / dk_dst one game at a time in pure Python
# (the server has no numpy; a guard holds them equal game by game), points allowed
# by the owner's 2026-11-26 rule (nfl_dfs_engine.off_points).
#
# WHAT IT IS NOT. Modelled, not a calibrated real-world rate. These are not the DFS
# boards' worlds: the boards re-level each team to a blend of the drive model and
# this engine, add a shared passing environment and deal the box with fitted share
# noise (nfl_dfs_engine; research/reports/nfl_dfs_engine.md is THAT engine's 2025
# held-out test). The viewer plays the board's profiles as they are and names each
# play by Sleeper's shares with no game-to-game share noise; its player spreads
# have no test of their own. The development check against Sleeper's lines and the
# boards' deal on the SAME games (research/nfl_viewer_players_check.py,
# research/reports/nfl_viewer.md section 11): the first version gave every catch the
# team's average gain (a lead back +9.2 receiving yards a game over his Sleeper share,
# a lead receiver -11.4); the gain tilt (_tilted, below the rosters) brings them to
# +1.1 and -1.5 (the deal's own +0.5 and -1.3), catch shares within 0.06 a game.
# Points SD 0.84-0.97x the deal's; targets still dispersed like a plain count (1.0;
# the deal 1.15-1.49, real 1.37-1.48) -- there is no share noise here.
PD_VERSION = 1
PD_POS = ("QB", "RB", "WR", "TE", "K")
FP_THRESHOLDS = (10, 15, 20, 25, 30)
# The quantiles beside the median, read by the DFS boards' own rule
# (nfl_dfs_engine.simulate_game: the sorted values at index int(f x n), clamped);
# the median is the textbook one (statistics.median: halfway between the two
# middle games when the count is even).
PD_PCTS = (0.10, 0.25, 0.75, 0.90, 0.95)
# A player's line: tell's credit keys, plus kn (kneel-downs, inside ra / ry) and
# the kicker's tiers off the box. sky (sack yards) is not a player stat.
PD_STATS = ("pa", "pc", "py", "ptd", "pi", "sk", "ra", "ry", "rtd", "kn", "tg", "rc", "rcy", "rctd", "fl", "ktd",
            "fga", "fgm", "fg39", "fg49", "fg50", "xpa", "xpm")
# Each side's box against the sum of that side's credited players, every game.
# Passing, receiving (every attempt a target, every completion a catch), the
# kicker; rushing is checked with the kneel-downs in (_conserve); return
# touchdowns are kick / punt returns plus the defence's (dtd).
PD_CONSERVE = (("pass_att", "pa"), ("comp", "pc"), ("pass_yds", "py"), ("td_pass", "ptd"), ("int", "pi"),
               ("sacks", "sk"), ("pass_att", "tg"), ("comp", "rc"), ("pass_yds", "rcy"), ("td_pass", "rctd"),
               ("td_rush", "rtd"), ("fum_lost", "fl"), ("fg_att", "fga"), ("fg_made", "fgm"), ("xp_made", "xpm"),
               ("fg_0_39", "fg39"), ("fg_40_49", "fg49"), ("fg_50p", "fg50"))
# The team outcome kept per game (the median TEAM figures): the engine's box, the
# D/ST and kicker points, and the sum of the side's offensive players' points.
PD_TEAM = ("pts", "pass_yds", "net_pass", "rush_yds", "td", "to", "sacks", "fg", "two", "plays", "off_fp", "k_fp",
           "dst_fp", "pa")
# JSON bytes of the head's player block (the route sends the head on every tap).
# Measured: 4.9 KB for the 20 players of Sleeper's committed GB / CAR week-8 cut at
# 5,000 games, ~250 bytes a player, so a full 40-man matchup is ~10 KB; a build
# over this publishes the games without the block (NFLV-pdsize). build_week's
# PIECE_MAX still bounds the whole piece (449 KB measured with the block).
PD_MAX = 30_000


def _cents(table):
    """A DraftKings table in integer hundredths, refused if any value is not a
    whole number of hundredths (integer scoring would then not be exact)."""
    out = {}
    for k, v in table.items():
        c = round(v * 100)
        if abs(v * 100 - c) > 1e-9:
            raise ValueError(f"{k}={v} is not a whole number of hundredths")
        out[k] = int(c)
    return out


_OFF_C = _cents(dk_scoring.NFL_OFF)
_K_C = _cents(dk_scoring.NFL_K)


def dk_off_c(s):
    """DraftKings classic points of one player's line `s` (PD_STATS keys), in
    integer hundredths: nfl_dfs_engine.dk_offense plus the return touchdown."""
    C = _OFF_C
    py, ry, rcy = s.get("py", 0), s.get("ry", 0), s.get("rcy", 0)
    return (py * C["pass_yd"] + s.get("ptd", 0) * C["pass_td"] + s.get("pi", 0) * C["int"]
            + ry * C["rush_yd"] + s.get("rtd", 0) * C["rush_td"]
            + s.get("rc", 0) * C["rec"] + rcy * C["rec_yd"] + s.get("rctd", 0) * C["rec_td"]
            + s.get("fl", 0) * C["fumble_lost"] + s.get("ktd", 0) * C["return_td"]
            + C["pass_300"] * (py >= 300) + C["rush_100"] * (ry >= 100) + C["rec_100"] * (rcy >= 100))


def dk_kick_c(s):
    """DraftKings kicker points of a line, in hundredths (nfl_dfs_engine.dk_kicker)."""
    K = _K_C
    return (K["fg_0_39"] * s.get("fg39", 0) + K["fg_40_49"] * s.get("fg49", 0) + K["fg_50p"] * s.get("fg50", 0)
            + K["xp"] * s.get("xpm", 0))


def dst_points(me, opp):
    """(DraftKings D/ST points, points allowed) for the side whose engine box is
    `me` in one game: nfl_dfs_engine.dk_dst / off_points without numpy. Points
    allowed are every point the other side scored less the six of each of ITS
    defence's return touchdowns (a pick-six) and the safeties ITS defence
    scored off this side's offence (me["ends"]["safety"]) -- points this defence
    never allowed; a kickoff or punt return touchdown counts (the owner,
    2026-11-26). (Review 2026-12-02: the sentence said "this defence"; the
    arithmetic was always the engine's, VP1.)"""
    D = dk_scoring.NFL_DST
    pa = opp["pts"] - 6 * opp["td_def"] - 2 * me["ends"]["safety"]
    pts = (dk_scoring.nfl_dst_pa_points(pa) + D["sack"] * opp["sacks"] + D["int"] * opp["int"]
           + D["fumble_rec"] * opp["fum_lost"] + D["return_td"] * me["td_ret"] + D["safety"] * opp["ends"]["safety"]
           + D["blocked_kick"] * me["blk"])
    return pts, pa


def fold(events, roles, boxes):
    """{player index: {stat: n}} for one told game: the sum of every credit tell
    gave him, plus the kneel-downs (the side's quarterback, at the engine's logged
    yards) and the kicker's made field goals by DraftKings' distance tiers off the
    side's box (`boxes`: home, away). Every credited player, IDP included."""
    out = {}

    def add(pi, st, n):
        d = out.get(pi)
        if d is None:
            d = out[pi] = {}
        d[st] = d.get(st, 0) + n
    for e in events:
        for pi, st, n in e.get("cr", ()):
            add(pi, st, n)
        if e["k"] == "kneel":
            qb = roles[e["o"]].get("qb")
            if qb is not None:
                add(qb, "ra", 1)
                add(qb, "ry", e.get("yd", 0))
                add(qb, "kn", 1)
    for side in (0, 1):
        kk = roles[side].get("k")
        if kk is None:
            continue
        b = boxes[side]
        for bk, st in (("fg_0_39", "fg39"), ("fg_40_49", "fg49"), ("fg_50p", "fg50")):
            if b[bk]:
                add(kk, st, b[bk])
    return out


def conserve(lines, players, boxes):
    """{side: {stat: box minus named}} for one game -- empty when every team
    total is exactly its credited players' sum: PD_CONSERVE, rushing with the
    kneel-downs in, and return touchdowns ("ret": kick and punt returns plus the
    defence's). A role with no name this week leaves its units unassigned (the
    screen says so); so would a lost fumble the engine counts on a play it logs
    as a safety (1 team-game in 2,000 in development)."""
    tot = ({}, {})
    for pi, d in lines.items():
        t = tot[players[pi]["t"]]
        for st, n in d.items():
            t[st] = t.get(st, 0) + n
    out = {}
    for side, b in enumerate(boxes):
        t = tot[side]
        miss = {}
        for bk, st in PD_CONSERVE:
            m = b[bk] - t.get(st, 0)
            if m:
                miss[st] = m
        for st, want, got in (("ra", b["rush_att"] + b["kneels"], t.get("ra", 0)),
                              ("ry", b["rush_yds"] - b["kneels"], t.get("ry", 0)),
                              ("ret", b["td_ret"], t.get("ktd", 0) + t.get("dtd", 0))):
            if want != got:
                miss[st] = want - got
        if miss:
            out[side] = miss
    return out


def _q(srt, f):
    """The DFS boards' quantile: the sorted values at index int(f x n), clamped."""
    return srt[min(len(srt) - 1, int(f * len(srt)))]


def _ge(srt, x):
    """Percent of a sorted distribution at or above x."""
    return round(100.0 * (len(srt) - bisect.bisect_left(srt, x)) / len(srt), 1)


def _rank(srt, v):
    """Where `v` sits in a sorted distribution, in percent: games below it plus
    half the games equal to it (a tie with half the field is the 50th)."""
    lo, hi = bisect.bisect_left(srt, v), bisect.bisect_right(srt, v)
    return round(100.0 * (lo + 0.5 * (hi - lo)) / len(srt), 1)


_PD_SET = frozenset(PD_STATS)
_PD_SCALED = frozenset(("off_fp", "k_fp", "dst_fp"))     # team keys kept in hundredths


class PlayerDeal:
    """Every game's lines, folded as simulate_matchup plays them (its `deal`):
    per player and game, every PD_STATS count and the DraftKings points; per side
    and game, the team outcome; and each game's conservation. Pure Python and
    int arrays (about 10 MB at 5,000 games), so the server's fallback child
    builds it as the PC does."""

    def __init__(self, players, roles, teams, flav, season, week, n):
        self.n = int(n)
        self.players, self.roles, self.teams, self.flav = players, roles, tuple(teams), flav
        self.season, self.week = int(season), int(week)
        self.keep = [i for i, p in enumerate(players) if p.get("p") in PD_POS]
        self.st = {i: {} for i in self.keep}
        self.fp = {i: self._z() for i in self.keep}
        self.team = [{k: self._z() for k in PD_TEAM} for _ in (0, 1)]
        self.miss = [{}, {}]
        self.miss_games = 0
        self.seen = 0
        self._srt = {}

    def _z(self):
        return array.array("i", [0]) * self.n

    def add(self, i, log, g):
        """Game i (its log and result, as played): told on its own seed, folded,
        checked against the box, scored."""
        if not 0 <= i < self.n:
            raise IndexError(f"game {i} outside the deal's {self.n}")
        boxes = (g["h"], g["a"])
        ev = tell(log, self.players, self.roles, self.teams,
                  game_seed(self.season, self.week, self.teams[0], self.teams[1], i), self.flav)
        lines = fold(ev, self.roles, boxes)
        miss = conserve(lines, self.players, boxes)
        if miss:
            self.miss_games += 1
            for side, m in miss.items():
                acc = self.miss[side]
                for st, v in m.items():
                    acc[st] = acc.get(st, 0) + v
        off, kfp = [0, 0], [0, 0]
        for pi in self.keep:
            d = lines.get(pi)
            if not d:
                continue
            st = self.st[pi]
            for k, v in d.items():
                if v and k in _PD_SET:
                    a = st.get(k)
                    if a is None:
                        a = st[k] = self._z()
                    a[i] = v
            fp = dk_off_c(d) + dk_kick_c(d)
            self.fp[pi][i] = fp
            side = self.players[pi]["t"]
            if self.players[pi].get("p") == "K":
                kfp[side] += fp
            else:
                off[side] += fp
        for side in (0, 1):
            me = boxes[side]
            dst, pa = dst_points(me, boxes[1 - side])
            vals = (me["pts"], me["pass_yds"], me["pass_yds"] - me["sack_yds"], me["rush_yds"],
                    me["td_pass"] + me["td_rush"], me["int"] + me["fum_lost"], me["sacks"], me["fg_made"],
                    me["two_made"], me["plays"], off[side], kfp[side], 100 * dst, pa)
            t = self.team[side]
            for k, v in zip(PD_TEAM, vals):
                t[k][i] = v
        self.seen += 1

    def _active(self, pi):
        """Credited in at least one game (a camp body with a token share never is)."""
        return bool(self.st[pi]) or any(self.fp[pi])

    def _sorted(self, pi):
        s = self._srt.get(pi)
        if s is None:
            s = self._srt[pi] = sorted(self.fp[pi])
        return s

    def p6(self):
        """Every active player's count of each Pick 6 stat over the deal's games, dense from its lowest value:
        {"v", "n", "players": [{"f", "p", "t", "s": {key: [lo, count of lo, count of lo + 1, ...]}}]} -- the whole
        distribution, so any line's chance is the deal's own count (p6_figures), never a fitted curve. A stat the
        player was never credited is absent (every game 0)."""
        keys = sorted(set(P6_STATS.values()))
        out = []
        for pi in self.keep:
            if not self._active(pi):
                continue
            dist = {}
            for k in keys:
                a = self.st[pi].get(k)
                if a is None:
                    continue
                lo = min(a)
                c = [0] * (max(a) - lo + 1)
                for v in a:
                    c[v - lo] += 1
                dist[k] = [lo] + c
            if dist:
                p = self.players[pi]
                out.append({"f": p.get("f"), "p": p.get("p"), "t": self.teams[p["t"]], "s": dist})
        return {"v": P6_VERSION, "n": self.n, "players": out}

    def line(self, pi, i):
        """Player pi's line in game i as the deal stored it (nonzero stats)."""
        return {k: a[i] for k, a in self.st.get(pi, {}).items() if a[i]}

    def summary(self, typ):
        """The head's player block; `typ` is the typical game's index (its team
        figures ride beside the medians)."""
        n = self.seen
        if n != self.n:
            raise RuntimeError(f"the deal saw {n} of {self.n} games")
        players = []
        for pi in self.keep:
            if not self._active(pi):
                continue
            srt = self._sorted(pi)
            rec = {"i": pi,
                   "fp": [round(sum(srt) / n / 100, 2), statistics.median(srt) / 100]
                   + [_q(srt, f) / 100 for f in PD_PCTS],
                   "ge": [_ge(srt, 100 * t) for t in FP_THRESHOLDS],
                   "s": {}}
            for k in PD_STATS:
                a = self.st[pi].get(k)
                if a is not None:
                    rec["s"][k] = [round(sum(a) / n, 2), statistics.median(a)]
            players.append(rec)
        teams = []
        for side in (0, 1):
            t = {}
            for k in PD_TEAM:
                a = self.team[side][k]
                sc = 100 if k in _PD_SCALED else 1
                t[k] = [round(sum(a) / n / sc, 2), statistics.median(a) / sc, a[typ] / sc]
            dsrt = sorted(self.team[side]["dst_fp"])
            t["dst_q"] = [_q(dsrt, f) / 100 for f in PD_PCTS]
            t["dst_ge"] = [_ge(dsrt, 100 * th) for th in FP_THRESHOLDS]
            teams.append(t)
        return {"v": PD_VERSION, "n": n, "week": self.week, "thresholds": list(FP_THRESHOLDS),
                "pcts": list(PD_PCTS), "players": players, "team": teams,
                "check": {"games": n, "exact": n - self.miss_games, "unassigned": [self.miss[0], self.miss[1]]}}

    def game(self, i):
        """One shown game's figures for its JSON: every kept player's points, his
        place in his own distribution, his nonzero stats; each side's team row."""
        pl = {}
        for pi in self.keep:
            if self._active(pi):
                v = self.fp[pi][i]
                pl[str(pi)] = {"fp": v / 100, "r": _rank(self._sorted(pi), v), "s": self.line(pi, i)}
        tm = [{k: self.team[s][k][i] / (100 if k in _PD_SCALED else 1) for k in PD_TEAM} for s in (0, 1)]
        dr = [_rank(sorted(self.team[s]["dst_fp"]), self.team[s]["dst_fp"][i]) for s in (0, 1)]
        return {"pl": pl, "tm": tm, "dst_r": dr}


# ---- One matchup ----------------------------------------------------------------------
def _sha(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:12]
    except OSError:
        return None


def simulate_matchup(home_prof, away_prof, season, week, T=None, n=None, k_random=None, deal=None):
    """The selection run: n games on their own seeds, every log folded into the
    per-down table (and, given a PlayerDeal `deal`, told and dealt to the
    players) and dropped. Returns (sums, downs, typical, others, choice):
    typical / others are (index, log, result) replayed with the log on; a
    replay whose coordinates differ from the selection run's raises. The deal
    only reads each finished log and box, so it cannot move a game."""
    import nfl_deep_sim as E
    T = T or E.tables()
    n = N_SIMS if n is None else int(n)
    k_random = K_RANDOM if k_random is None else int(k_random)
    h, a = home_prof["abbr"], away_prof["abbr"]
    sums, downs = [], _Downs()
    for i in range(n):
        lg = []
        g = E.play_game(home_prof, away_prof, random.Random(game_seed(season, week, h, a, i)), T, log=lg)
        sums.append(summary(g))
        downs.add(lg)
        if deal is not None:
            deal.add(i, lg, g)
    best, centre, scale, side, dist = choose(sums)
    if best is None:
        raise RuntimeError(f"no candidate game for {a}@{h}")

    def replay(i):
        lg = []
        g = E.play_game(home_prof, away_prof, random.Random(game_seed(season, week, h, a, i)), T, log=lg)
        if summary(g) != sums[i]:
            raise RuntimeError(f"{a}@{h} game {i} did not replay: {summary(g)} vs {sums[i]}")
        return i, lg, g
    picks = [i for i in range(k_random + 1) if i != best][:k_random]
    return sums, downs, replay(best), [replay(i) for i in picks], (best, centre, scale, side, dist)


def build_game(season, week, home, away, kickoff_ts=None, home_name=None, away_name=None, by="server",
               rows=None, flav=None, profs=None, T=None, n=None, doubt=None):
    """One game's piece (not published). `rows` (sleeper_rows), `flav` (flavor),
    `profs` and `doubt` (rosters) are passed in by a week's build so they are
    fetched once; `n` (default N_SIMS) is for tests."""
    import nfl_deep_sim as E
    import nfl_game_sim
    T = T or E.tables()
    if profs is None:
        profs = nfl_game_sim._deep_profiles(int(season), int(week))
    if not profs or home not in profs or away not in profs:
        raise RuntimeError(f"no deep profiles for {away}@{home}")
    pc = nfl_game_sim._deep_prof_cache
    src = {"src": pc.get("src"), "src_ts": pc.get("src_ts"), "t": pc.get("t"), "factors": pc.get("factors")}
    if flav is None:
        flav = flavor(season)
    flav_map, flav_n = flav
    if rows is None:
        rows = sleeper_rows(season, week)
    hp, ap = profs[home], profs[away]
    teams = (home, away)
    players, roles = rosters(rows, teams, doubt)
    deal = PlayerDeal(players, roles, teams, flav_map, season, week, N_SIMS if n is None else int(n))
    t0 = time.time()
    sums, downs, typ, others, (best, centre, scale, side, dist) = simulate_matchup(hp, ap, season, week, T, n=n,
                                                                                   deal=deal)
    sim_s = time.time() - t0
    board = E.simulate(hp, ap, n=nfl_game_sim.deep_n(),
                       seed=zlib.crc32(f"{int(season)}|{int(week)}|{home}|{away}".encode()))
    games, sims = [], []
    for kind, (i, lg, g) in [("typical", typ)] + [("random", o) for o in others]:
        seed = game_seed(season, week, home, away, i)
        s = sums[i]
        z = [round((x - c) / sc, 2) for x, c, sc in zip(s, centre, scale)]
        sims.append({"kind": kind, "i": i, "seed": seed, "summary": list(s), "z": z,
                     "dist": round(sum(v * v for v in ((x - c) / sc for x, c, sc in zip(s, centre, scale))), 3)})
        events = tell(lg, players, roles, teams, seed, flav_map)
        # The game shown IS game i of the distributions: its folded credits must
        # be the deal's line for every player, or the screen would show a game the
        # player figures never counted (the replay check's twin for the names).
        lines = fold(events, roles, (g["h"], g["a"]))
        for pi in deal.keep:
            want = {k: v for k, v in (lines.get(pi) or {}).items() if v and k in _PD_SET}
            if want != deal.line(pi, i):
                raise RuntimeError(f"{away}@{home} game {i}: {players[pi]['n']}'s line {want} "
                                   f"is not the deal's {deal.line(pi, i)}")
        games.append(json.dumps(dict({"events": events,
                                      "box": {"home": team_box(g["h"]), "away": team_box(g["a"])},
                                      "ot": g["ot"], "tie": g["tie"]}, **deal.game(i)), separators=(",", ":")))
    pdist = deal.summary(best)
    pd_size = len(json.dumps(pdist, separators=(",", ":")))
    if pd_size > PD_MAX:
        # never publish a head the route would send whole on every tap; the
        # piece keeps its games and says the player figures are missing
        errlog.note("NFLV-pdsize", msg=f"{away}@{home}: player block {pd_size:,} bytes over PD_MAX {PD_MAX:,}")
        pdist = {"v": PD_VERSION, "error": f"player figures over the size bound ({pd_size:,} bytes)"}
    empty = [(teams[s_], r) for s_ in (0, 1) for r in _ROLE_WORDS if roles[s_].get(r) is None or roles[s_].get(r) == []]
    missing = [f"{t}: no {_ROLE_WORDS[r]}" for t, r in empty]
    core = [f"{t} {r}" for t, r in empty if r in ("qb", "car", "rec", "tkl", "k")]
    if core:
        # a Sleeper key renamed or a week with no IDP lines: the plays are told
        # without names, and the only other signal would be the footnote
        errlog.note("NFLV-roles", msg=f"{season} w{week} {away}@{home}: no {', '.join(core)}")
    return {
        "schema": SCHEMA, "season": int(season), "week": int(week), "home": home, "away": away,
        "home_name": home_name or home, "away_name": away_name or away, "kickoff_ts": kickoff_ts,
        "built_ts": time.time(), "by": by, "n_sims": len(sums), "sim_s": round(sim_s, 1),
        "dims": list(DIMS), "centre": centre, "scale": [round(x, 3) for x in scale],
        "side": side, "pickem": side == 0,
        "board": {"p_home": board["p_home"], "p_away": board["p_away"], "p_tie": board["p_tie"],
                  "exp_home": board["exp_home"], "exp_away": board["exp_away"], "n": board["n_sims"]},
        "per_down": downs.table(len(sums)),
        "players": players, "sims": sims, "games": games, "pdist": pdist,
        "p6": deal.p6(),             # filed apart by publish(), never served with the piece
        "names": {"source": f"Sleeper's week {int(week)} projections", "missing": missing},
        "flavor": {"source": (f"nflverse {int(season)}, {flav_n:,} plays, each team shrunk toward the league"
                              if flav_n else "the league's 2025 mix (no store for this season)")},
        "provenance": {
            "profiles": src.get("src"), "profiles_ts": src.get("src_ts"), "profiles_built_ts": src.get("t"),
            "roster_factors": {t: (src.get("factors") or {}).get(t) for t in teams},
            "tables": os.path.basename(E.TABLES_PATH), "tables_sha": _sha(E.TABLES_PATH),
            "kickoff_era": getattr(T, "kickoff_era", None),
            "engine_sha": _sha(os.path.abspath(E.__file__)),
            "seed_scheme": "crc32('season|week|home|away|i'), random.Random per game",
            "board_seed_scheme": "nfl_game_sim.board: crc32('season|week|home|away'), n=deep_n()"},
    }


def publish(season, week, home, away, piece, p6=None):
    """The piece, then its Pick 6 distributions beside it (the same build, so the same pre-game moment). The
    distributions never ride in the piece: serve() sends the piece's head on every tap."""
    import boardshare
    boardshare.put(piece_name(season, week, home, away), piece)
    # written even when it names nobody (a Sleeper fetch that failed): a rebuild must REPLACE the last build's file,
    # or the list would read an older roster's figures beside a newer piece -- and a write reaches the server through
    # the PC's sync where a delete would not (an Opus review)
    if p6 is not None:
        boardshare.put(p6_name(season, week, home, away),
                       dict(p6, season=int(season), week=int(week), home=home, away=away,
                            kickoff_ts=piece.get("kickoff_ts"), built_ts=piece.get("built_ts")))


def p6_figures(dist, line):
    """{"mean", "median", "p_more", "p_less"} of a dense count list [lo, c_lo, c_lo+1, ...] at `line`: the share
    of the games strictly above it and strictly below it (a whole-number line's exact value is neither, as
    pick6_ledger.side_count reads a game), the median as statistics.median reads the same games."""
    lo, counts = int(dist[0]), dist[1:]
    n = sum(counts)
    if n <= 0:
        return None
    L = float(line)
    tot = more = less = 0
    for j, c in enumerate(counts):
        v = lo + j
        tot += v * c
        if v > L:
            more += c
        elif v < L:
            less += c

    def kth(k):                              # the k-th smallest game's value, 0-based
        run = 0
        for j, c in enumerate(counts):
            run += c
            if run > k:
                return lo + j
        return lo + len(counts) - 1
    med = kth(n // 2) if n % 2 else (kth(n // 2 - 1) + kth(n // 2)) / 2
    # p_at: the share exactly ON a whole-number line (DraftKings voids it; ~15-20% of a receptions line's games)
    return {"mean": round(tot / n, 1), "median": med, "p_more": round(100.0 * more / n, 1),
            "p_less": round(100.0 * less / n, 1), "p_at": round(100.0 * (n - more - less) / n, 1), "n": n}


_P6_CACHE = {}           # {name: (mtime, {(team, name key): {key: dist}}, head)} -- this worker's, small
_P6_CACHE_MAX = 48


def _p6_piece(name):
    import boardshare
    mt = boardshare.mtime(name)
    if mt is None:
        return None
    hit = _P6_CACHE.get(name)
    if hit and hit[0] == mt:
        return hit[1:]
    d, _age = boardshare.get(name, None)
    if not isinstance(d, dict) or d.get("v") != P6_VERSION:
        return None
    import pick6_ledger
    idx = {(str(p.get("t") or ""), pick6_ledger._norm(p.get("f"))): p.get("s") or {} for p in d.get("players") or []}
    head = {"n": d.get("n"), "built_ts": d.get("built_ts"), "kickoff_ts": d.get("kickoff_ts")}
    if len(_P6_CACHE) >= _P6_CACHE_MAX:
        _P6_CACHE.clear()
    _P6_CACHE[name] = (mt, idx, head)
    return idx, head


def p6_rows(props, season, week):
    """Each week-board prop's deep-engine figures at its own line and side, or None: {"median", "mean", "p_side",
    "p_more", "p_less", "n", "built_ts"}. Read from the viewer's filed distributions (reads only; a game whose
    viewer was never built, a player the deal never credited, or a stat the list does not carry is None)."""
    import nfl_data
    import pick6_ledger
    if not props:
        return []
    found = {}
    for g in week_schedule(season, week):
        got = _p6_piece(p6_name(season, week, g[0], g[1]))
        if got:
            for t in (g[0], g[1]):
                found[t] = got
    out = []
    for p in props:
        key = P6_STATS.get(p.get("stat"))
        team = nfl_data._canon(p.get("team")) if p.get("team") else None
        got = found.get(team) if key and team else None
        dist = got[0].get((team, pick6_ledger._norm(p.get("player")))) if got else None
        fig = p6_figures(dist[key], p["line"]) if dist and dist.get(key) else None
        if fig is None:
            out.append(None)
            continue
        fig["p_side"] = fig["p_more"] if p.get("side") == "More" else fig["p_less"]
        fig["built_ts"] = got[1].get("built_ts")
        out.append(fig)
    return out


# the quick picker's stat codes (pick6_ledger._NFL) the deal counts; combined props (rush + rec, pass + rush) are not
P6_QUOTE_KEYS = {"pass_yd": "py", "rush_yd": "ry", "rec_yd": "rcy", "rec": "rc"}


def p6_quote(season, week, player, stat, line, day=None, now=None):
    """The deep engine's figures for the quick picker's player at the owner's own line (2026-12-07, the owner: the
    searchable Pick 6 box showed the week board's figure but not the deep sim's): ({"p_more", "p_less", "p_at",
    "median", "mean", "n", "built_ts", "game"}, None) or (None, why). The picker sends a name and no team, so the
    name must match exactly ONE player across the week's filed games -- a name in two games is no answer, never a
    guess. PRE-GAME only (an Opus review): a game in play or over is refused (the files live 8 days), and with `day`
    (the picker's date, 'YYYY-MM-DD') only games kicking off that Eastern day count -- the quick picker's own rule
    (pick6_ledger.quick_players); after week 18 current_week answers 18, so without it wild-card weekend read the
    week-18 files. Reads only."""
    import datetime as _dt
    import pick6_ledger
    from zoneinfo import ZoneInfo
    key = P6_QUOTE_KEYS.get(stat)
    if not key:
        return None, "the deep sim counts passing, rushing and receiving yards and receptions only"
    now = time.time() if now is None else now
    sched = week_schedule(season, week)
    if not sched:
        return None, "the week's schedule could not be read"
    nk = pick6_ledger._norm(player)
    et = ZoneInfo("America/New_York")
    hits, filed, started = [], 0, 0
    for g in sched:
        if day and g[2] and _dt.datetime.fromtimestamp(g[2], et).date().isoformat() != str(day):
            continue
        got = _p6_piece(p6_name(season, week, g[0], g[1]))
        if not got:
            continue
        filed += 1
        for t in (g[0], g[1]):
            dist = got[0].get((t, nk))
            if dist is None:
                continue
            if g[3] in ("in", "post") or (g[2] and now >= g[2]):
                started += 1
                continue
            hits.append((dist, got[1], f"{g[1]} @ {g[0]}"))
    if not hits:
        if started:
            return None, "his game has started: the deep sim is pre-game only"
        return None, ("no deep simulation of his game on file yet (the PC builds them)" if not filed
                      else "no deep simulation of his game on file, or he is not in it")
    if len(hits) > 1:
        return None, "that name is in more than one simulated game"
    dist, head, game = hits[0]
    fig = p6_figures(dist[key], line) if dist.get(key) else None
    if fig is None:
        return None, "the deep sim credited him with none of that stat"
    fig["built_ts"] = head.get("built_ts")
    fig["game"] = game
    return fig, None


def week_schedule(season, week):
    """[(home, away, kickoff_ts, state, home_name, away_name)] of the week, in
    nfl_data codes (the deep profiles' and Sleeper's), off ESPN's scoreboard
    alone (cached an hour) -- the route reads it, and the board's pairing
    (nfl_data.week_games) would parse Sleeper's whole week in a web worker."""
    import nfl_data
    import nfl_live
    import predlog
    out = []
    for g in nfl_live.schedule(int(week), int(season)) or []:
        h, a = nfl_data._canon(g.get("home")), nfl_data._canon(g.get("away"))
        if h and a:
            out.append((h, a, predlog.iso_ts(g.get("date")), (g.get("state") or "").lower(),
                        g.get("home_name") or h, g.get("away_name") or a))
    return out


def upcoming(g, now=None):
    """A game the viewer may still build: kickoff known, at least ten minutes
    away, and ESPN does not have it under way."""
    now = time.time() if now is None else now
    return bool(g[2]) and g[2] - now > 600 and g[3] not in ("in", "post")


def build_week(season, week, games, by="server", budget_s=None, log=None):
    """Build and publish the pieces for `games` (week_schedule rows), the shared
    inputs fetched once; stops starting new games past `budget_s`. Returns
    {"built": [...], "failed": [...], "left": [...]}."""
    import nfl_deep_sim as E
    import nfl_game_sim
    t0 = time.time()
    res = {"built": [], "failed": [], "left": []}
    todo = []
    for g in games:
        if upcoming(g):
            todo.append(g)
        else:
            res["failed"].append(f"{g[1]}@{g[0]}: started")
    if not todo:
        return res
    T = E.tables()
    profs = nfl_game_sim._deep_profiles(int(season), int(week))
    flav = flavor(season)
    rows = sleeper_rows(season, week)
    try:
        doubt = {(t, f.get("name")) for t, fl in (nfl_game_sim.availability(int(season), int(week)) or {}).items()
                 for f in fl}
    except Exception as e:
        errlog.note("NFLV-doubt", e)
        doubt = set()
    for g in todo:
        home, away, ko, state, hn, an = g
        tag = f"{away}@{home}"
        if budget_s is not None and time.time() - t0 > budget_s:
            res["left"].append(tag)
            continue
        try:
            piece = build_game(season, week, home, away, ko, hn, an, by=by, rows=rows, flav=flav, profs=profs, T=T,
                               doubt=doubt)
            if not upcoming(g):              # the build ran past the cutoff: a pre-game piece only
                res["failed"].append(f"{tag}: kicked off during the build")
                continue
            p6 = piece.pop("p6", None)
            size = len(pickle.dumps(piece, protocol=pickle.HIGHEST_PROTOCOL))
            if size > PIECE_MAX:
                errlog.note("NFLV-size", msg=f"{tag}: {size:,} bytes over PIECE_MAX {PIECE_MAX:,}")
                res["failed"].append(f"{tag}: {size:,} bytes, over PIECE_MAX")
                continue
            publish(season, week, home, away, piece, p6)
            res["built"].append(tag)
            if log:
                log(f"[nfl-viewer] {tag}: typical game {piece['sims'][0]['summary'][:2]} in {piece['sim_s']} s")
        except Exception as e:
            errlog.note("NFLV-build", e, path=tag)
            res["failed"].append(f"{tag}: {type(e).__name__}")
    return res


def build_isolated(season, week, games, by="server", budget_s=None, timeout=None):
    """build_week in a niced child through deep_cache.run_child -- the result
    pickle on a private copy of fd 1 (a stray print anywhere in the build cannot
    corrupt it) and the child's stderr tail in the error (a bare "rc=1" told the
    ledger nothing; Fable m3). The parent receives only the summary; a failed
    child returns None, ledgered NFLV-child with its reason."""
    import deep_cache
    timeout = timeout or (_GAME_TIMEOUT_S * max(1, len(games)) if budget_s is None else budget_s + _GAME_TIMEOUT_S)
    try:
        return deep_cache.run_child("nfl_viewer", "build_week", int(season), int(week), list(games),
                                    by=by, budget_s=budget_s, timeout=timeout)
    except Exception as e:
        errlog.note("NFLV-child", e, path=f"{season} w{week}")
    return None


def _stale(mt, ko, now, max_age=REBUILD_S, late_window=_LATE_WINDOW_S):
    """Is a piece published at `mt` due again: missing, older than `max_age`, or
    built before Sunday's inactives (kickoff - _INACTIVES_S) with kickoff now
    inside `late_window`."""
    if mt is None or now - mt > max_age:
        return True
    return bool(ko) and mt < ko - _INACTIVES_S and ko - now <= late_window


def _due(season, week, games, now=None):
    """The week's upcoming games whose piece is missing or stale (_stale)."""
    import boardshare
    now = time.time() if now is None else now
    have = dict(boardshare.names(PREFIX))
    return [g for g in games
            if upcoming(g, now) and _stale(have.get(piece_name(season, week, g[0], g[1])), g[2], now)]


# The PC's boards pass gives the viewer this long a pass (no new game starts past
# it): a game is 16.5-19.7 s on the dev box (the 5,000 logged games 9.6-12 s, and
# the board's own figure ~7 s since the PC plays it at 5,000 games,
# nfl_game_sim.deep_n), so a week's 14-16 games take two passes, the rest going
# to the next pass. Since the player figures (2026-12-02: every game told and
# dealt, PlayerDeal; and the gain tilt, _tilted) a game is 18.8-23.1 s there (the
# box's load decides; the deal's tell on 5,000 games ~6 s of it, the tilt ~1.7 s),
# six or seven games a pass: a 16-game week takes a third pass, landing ~1,500-1,550 s
# after due at worst -- still inside _pc_lag()'s 1,670. Every piece comes due twice a day (REBUILD_S), and once more
# after Sunday's inactives, so the other boards' first upload waits up to this
# long two or three times a day -- inside their 12-minute TTL slack
# (boardshare.PC_SLACK_S). Most passes have nothing due.
_PC_BUDGET_S = 150
# Boards passes start pc_loop.BOARDS_S (300 s) apart, never closer than the pass
# itself plus 30 s: 340-400 s in practice (the 5,000-game review, 2026-10-30).
# A piece that comes due just after a pass started waits for the next one, and
# a week's second half lands a pass after that.
_PASS_GAP_S = 400


def _pc_lag():
    """How late the PC's rebuild of a due piece may land before the server builds
    its own: the wait for the next pass, a pass's gap to the second half, that
    pass's budget, and the upload's slack. The PC's piece lands at worst about
    1,100-1,150 s after due (two gaps, then the second half's upload behind the
    pass's fixed 300-s window: the 5,000-game review; ~1,500-1,550 s for a
    16-game week since the player deal needs a third pass). It was 2 x _PC_BUDGET_S
    + PC_SLACK_S, 1,020 s, which read the passes as back to back, so a tap in
    the gap built a 600-game piece on the server."""
    import boardshare
    return 2 * _PASS_GAP_S + _PC_BUDGET_S + boardshare.PC_SLACK_S


def pc_build():
    """The PC's boards pass (pc_worker._task_boards): every upcoming game of the
    current week whose piece is missing or due, built in a niced child, published
    to the PC's boards store for the boards sync. Never None (the pass reads None
    as "still building")."""
    import nfl_game_sim
    import nfl_preseason
    if nfl_preseason.is_preseason():
        return {"skipped": "preseason: the deep engine plays regular-season games only"}
    season = nfl_game_sim._season()
    week = nfl_game_sim.current_week()
    games = week_schedule(season, week)
    due = _due(season, week, games)
    if not due:
        return {"skipped": f"week {week}: every upcoming game's viewer is fresh"}
    res = build_isolated(season, week, due, by="PC", budget_s=_PC_BUDGET_S)
    if res is None:
        return {"skipped": "the viewer build failed (ledgered NFLV-child)"}
    return {"built": res["built"], "failed": res["failed"], "left": res["left"]}


# ---- Serving (the route; reads only, never simulates) -----------------------------------
_MEM = {}               # this worker's server builds in flight: {name: start ts}
_BUILD_RETRY_S = 300


def _gate_held():
    """Is a server viewer build running in some worker? A read of the
    _SERVER_GATE claim's lock file, never a claim."""
    import boardshare
    try:
        return time.time() - os.stat(boardshare._path(_SERVER_GATE, "lock")).st_mtime <= boardshare.CLAIM_TIMEOUT
    except OSError:
        return False


def _server_build(season, week, g):
    """One game's build on the server, in a background thread that only waits
    on a niced child under HEAVY_BUILD. One at a time across every worker: the
    _SERVER_GATE claim is taken INSIDE the HEAVY_BUILD block and held for the
    child's life. Taken before the wait, a wait of more than a minute behind
    another heavy build plus the 240 s child outlived CLAIM_TIMEOUT (300 s), and a
    second worker could take the claim over and start a second child (Fable,
    round 2). Returns True when this game's build is running or was just started
    here, False when the gate is held (the caller says a simulation is running)."""
    import threading
    import boardshare
    name = piece_name(season, week, g[0], g[1])
    t = _MEM.get(name)
    if t and time.time() - t < _BUILD_RETRY_S:
        return True
    if _gate_held():
        return False
    asked = _MEM[name] = time.time()

    def _bg():
        try:
            import deep_cache
            with deep_cache.HEAVY_BUILD:
                if not boardshare.claim(_SERVER_GATE):
                    _MEM.pop(name, None)        # another worker's child got there first: the next poll says so
                    return
                try:
                    if (boardshare.mtime(name) or 0) < asked:     # not built elsewhere while this one waited
                        build_isolated(season, week, [g], by="server")
                finally:
                    boardshare.release(_SERVER_GATE)
        except Exception as e:
            errlog.note("NFLV-server", e, path=name)
    threading.Thread(target=_bg, daemon=True).start()
    return True


def _serve_ages():
    """(max_age, late_window) past which the server rebuilds a piece itself.
    While the PC is on, its own rebuild lands up to _pc_lag() after REBUILD_S (a
    16-game week takes two passes), so the server waits that much longer and lets
    the PC take the inactives window first (Fable m5)."""
    import boardshare
    if boardshare.pc_status().get("state") in ("on", "behind"):
        lag = _pc_lag()
        return REBUILD_S + lag, _LATE_WINDOW_S - lag
    return REBUILD_S, _LATE_WINDOW_S


def serve(week, home, away, k=0, now=None):
    """(JSON text, HTTP status) for /api/nfl/viewer: the piece's head and ONE of
    its games (k: 0 the typical game, 1..K_RANDOM the others). A missing piece
    is built here (in a child) while the game is upcoming; a stale one is served
    while its rebuild runs; after kickoff the piece is served marked as the
    pre-game simulation for SHOW_AFTER_KO_S (a week), then refused."""
    import boardshare
    import nfl_game_sim
    import nfl_season
    now = time.time() if now is None else now
    home, away = str(home or "").upper(), str(away or "").upper()
    if home not in nfl_season._DIV_OF or away not in nfl_season._DIV_OF or home == away:
        return json.dumps({"error": "unknown game"}), 400
    try:
        week, k = int(week), int(k)
    except (TypeError, ValueError):
        return json.dumps({"error": "bad week"}), 400
    if not 1 <= week <= 18 or not 0 <= k <= K_RANDOM:
        return json.dumps({"error": "bad week"}), 400
    season = nfl_game_sim._season()
    name = piece_name(season, week, home, away)
    piece, age = boardshare.get(name, None)
    if piece is not None and (not isinstance(piece, dict) or piece.get("schema") != SCHEMA):
        piece = None
    sched, started, too_far = None, True, False
    max_age, late = _serve_ages()
    # the file's own time, not now - age: `now` may be a caller's clock (the guards')
    mt = (boardshare.mtime(name) or (time.time() - age)) if piece is not None else None
    if piece is None or _stale(mt, piece.get("kickoff_ts"), now, max_age, late):
        sched = next((g for g in week_schedule(season, week) if g[0] == home and g[1] == away), None)
        # this week's games and next week's only: a tap on a far week's card
        # would build it on Sleeper rows that are not that week's yet (Fable n7)
        too_far = week > nfl_game_sim.current_week() + _WEEKS_AHEAD
        if sched is not None and upcoming(sched, now) and not too_far:
            started = _server_build(season, week, sched)
    if piece is None:
        if sched is None:
            return json.dumps({"error": "This game is not on the week's schedule."}), 404
        if not upcoming(sched, now):
            return json.dumps({"error": "This game has kicked off and no pre-game simulation of it is on file "
                                        "(it was never built, or its file has expired)."}), 410
        if too_far:
            return json.dumps({"error": "Only this week's and next week's games are simulated."}), 404
        note = (f"Simulating {N_SIMS:,} games of this matchup -- about a minute. This page checks again on its own."
                if started else "A simulation is running; this game follows. This page checks again on its own.")
        return json.dumps({"building": True, "note": note}), 202
    ko = piece.get("kickoff_ts")
    if ko and now > ko + SHOW_AFTER_KO_S:
        return json.dumps({"error": "This game is over: its pre-game simulation is closed."}), 410
    k = min(k, len(piece["games"]) - 1)
    head = {key: piece[key] for key in piece if key != "games"}
    head["age_s"] = round(age)
    head["started"] = bool(ko and now >= ko)
    head["k"] = k
    import nfl_projection
    head["projection_meta"] = nfl_projection.safe(nfl_projection.viewer, piece)
    return '{"head":' + json.dumps(head, separators=(",", ":")) + ',"game":' + piece["games"][k] + "}", 200
