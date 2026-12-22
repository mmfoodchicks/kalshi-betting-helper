"""THE canonical NBA player projection (2026-12-02; research/reports/nba_projection_audit.md section 5).

WHY ONE SOURCE. On 2026-12-01 the Matchups tab and the injury screen showed different points for the same
players (Deni Avdija 24.0 vs 21.23, ...). Both read the SAME field -- `adjusted_mean` of the same per-game piece of
the published Matchups board -- but from two different BUILDS, and neither said which. A third reader running the
engine on its own clock (nba_matchup.dfs_projections) would be a third build. So:

  the computation   nba_matchup.predict (rates x minutes x the shipped terms), the teammates-out term (rung 6)
                    applied ONCE, inside it, from team_context -- nowhere else
  the snapshot      the published Matchups NBA board (matchups.produce -> nba_matchup.board; an index plus one
                    piece a game; built in a niced child on the server or by pc_board on the PC), which names its
                    build in `projection_meta` (PAYLOAD_VERSION 2) and what rung 6 assumed in `injury_context`
  the reader        this module: load() for the board's players, for_pool() for a DraftKings pool (the board's
                    players from the board; players under its 18-minute floor from the engine with the BOARD'S
                    status read and games, stamped with the book they came from)

Every NBA screen reads the same snapshot: the Matchups tab (index + piece), the injury screen (opportunity.nba,
the pieces), the Pick 6 quick picker and leans (pick6_nba, the index and the pieces). The NBA DFS engine
(nba_dfs_proj.py, built separately) consumes for_pool() -- never the engine on its own clock, never a figure
adjusted for injuries a second time.

THE RECORD (CONTRACT "nba-proj-1"), one per player:
  player_id, name, team, opp, game_id, pos, start_ts
  status         the board's status record, untouched (ESPN's word, level, source, read_ts)
  availability   nba_availability.classify(status): the flag every screen shows (OUT, DOUBTFUL, ... STALE)
  gate           nba_availability.gate(status) with no confirmation: the rule for a NEW lineup
  projection     None for a player ruled out (with `why`), else:
     minutes     {"projected", "model", "nodes", "reacts_to_teammates_out"}
     stats       {"pts" | "reb" | "ast" | "fg3m": {"mean", "baseline_mean", "dist", "adjustments": {"intercept",
                 "pace_home", "defense", "teammates_out"}}, the combos {"mean", "baseline_mean"}, "dk_fp":
                 {"mean", "sd", "p": {line: P(DK >= line)}}}. Means are CONDITIONAL on his playing.
                 adjustments are the shipped factors' own multipliers grouped (the per-minute rate is the as-of
                 rate x their product; guarded in tests/guards_nba_matchup.py)
  injury         {"applied": True, "by": "nba_matchup rung 6 (teammates out)", "counted", "not_counted", "mult"}:
                 the team's rung-6 assumption, ALREADY IN the figures above
  meta           {"contract", "model", "payload_version", "fit_id", "projection_ts", "data_through", "data_ts",
                 "status_read_ts", "board_age_s", "validation", "source"}

DOUBLE-COUNT PROTECTION. injury.applied is True on every record. A consumer with its own absence model must start
from without_teammates_out(record) (rung 6 divided back out, exactly, of points / rebounds / assists / threes -- each
mean AND its distribution's rate_adj -- and their combos; dk_fp is not separable and is dropped) and stamp its own
adjustment with claim_injury(record, by);
claim_injury raises InjuryAppliedTwice on a record whose adjustment is already applied. Re-adjusting a canonical
figure any other way breaks this contract.

Never run for_pool(engine_fill=True) in a web worker: it imports the engine and loads the season's book (~12 MB
pickled). load() and the helpers only read the published board.
"""
import copy
import time

import errlog
import nba_availability as AV

CONTRACT = "nba-proj-1"
BASE_STATS = ("pts", "reb", "ast", "fg3m")
COMBOS = {"pra": ("pts", "reb", "ast"), "pr": ("pts", "reb"), "pa": ("pts", "ast"), "ra": ("reb", "ast")}
_GROUP = {"pace": "pace_home", "home": "pace_home", "tm_out": "teammates_out"}
_RUNG6 = "nba_matchup rung 6 (teammates out)"


class InjuryAppliedTwice(RuntimeError):
    """An injury / absence adjustment was asked for on a record that already carries one."""


def _board(date, boards=None):
    import boardshare
    import matchups
    get = boards or boardshare.get
    idx, age = get(matchups.index_name("nba", date), None)
    return idx, age, (lambda gid: get(matchups.game_name("nba", date, str(gid)), None))


def _adjustments(player, stat, mk):
    """{"intercept", "pace_home", "defense", "teammates_out"} for one base market, from the shipped factor rows."""
    import math
    out = {"pace_home": 1.0, "defense": 1.0, "teammates_out": 1.0}
    for f in player.get("factors") or []:
        eff = f.get("effect") or {}
        if eff.get("stat") != stat or eff.get("weight") != "shipped" or not isinstance(eff.get("mult"), (int, float)):
            continue
        g = _GROUP.get((f.get("detail") or {}).get("feature"), "defense")
        out[g] *= float(eff["mult"])
    icpt = ((mk.get("dist") or {}).get("params") or {}).get("intercept")
    out["intercept"] = math.exp(icpt) if isinstance(icpt, (int, float)) else None
    return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in out.items()}


def _meta(idx, age, gid):
    pm = (idx or {}).get("projection_meta") or {}
    rd = (pm.get("statuses") or {}).get(str(gid)) or {}
    return {"contract": CONTRACT, "model": pm.get("model") or "nba_matchup",
            "payload_version": pm.get("payload_version") or 1, "fit_id": pm.get("fit_id"),
            "projection_ts": (idx or {}).get("built_ts"), "data_through": pm.get("data_through"),
            "data_ts": pm.get("data_ts"), "status_read_ts": rd.get("read_ts"), "status_read_ok": rd.get("ok"),
            "board_age_s": None if age is None else int(age), "validation": pm.get("validation"),
            "source": "published Matchups NBA board"}


def _injury(idx, team):
    ctx = ((idx or {}).get("injury_context") or {}).get(team)
    if ctx is None:
        # a board built before PAYLOAD_VERSION 2: the term was applied, but WHO it counted was not published
        return {"applied": True, "by": _RUNG6, "counted": None, "not_counted": None, "mult": None,
                "note": "this board was built before it named the teammates the term counted"}
    return {"applied": True, "by": _RUNG6, "counted": [c.get("name") for c in ctx.get("counted") or []],
            "not_counted": [{"name": c.get("name"), "status": c.get("status"), "why": c.get("why")}
                            for c in ctx.get("not_counted") or []],
            "mult": dict(ctx.get("mult") or {})}


def record(player, idx, age, game, now=None):
    """The canonical record of one player of a published piece (see the module docstring)."""
    st = player.get("status") or {}
    rec = {"player_id": str(player.get("player_id")), "name": player.get("name"), "team": player.get("team"),
           "opp": player.get("opp"), "game_id": str(player.get("game_id")), "pos": player.get("pos"),
           "start_ts": (game or {}).get("start_ts"), "status": st,
           "availability": AV.classify(st, now=now), "gate": AV.gate(st, now=now),
           "injury": _injury(idx, player.get("team")), "meta": _meta(idx, age, player.get("game_id"))}
    mks = {m.get("stat"): m for m in player.get("markets") or []}
    if AV.level_of(st) == "out" or not mks:
        rec["projection"] = None
        rec["why"] = ("ruled out (" + rec["availability"]["text"] + "): no projection" if AV.level_of(st) == "out"
                      else "the board priced no market for him")
        return rec
    mins = player.get("minutes") or {}
    pm = (idx or {}).get("projection_meta") or {}
    stats = {}
    for s in BASE_STATS:
        mk = mks.get(s)
        if mk:
            stats[s] = {"mean": mk.get("adjusted_mean"), "baseline_mean": mk.get("baseline_mean"),
                        "dist": dict((mk.get("dist") or {}).get("params") or {}),
                        "adjustments": _adjustments(player, s, mk)}
    for s in COMBOS:
        mk = mks.get(s)
        if mk:
            stats[s] = {"mean": mk.get("adjusted_mean"), "baseline_mean": mk.get("baseline_mean")}
    dk = mks.get("dk_fp")
    if dk:
        stats["dk_fp"] = {"mean": dk.get("adjusted_mean"), "sd": ((dk.get("dist") or {}).get("params") or {}).get("sd"),
                          "p": {int(ln["k"]): ln.get("p") for ln in dk.get("lines") or [] if "k" in ln}}
    rec["projection"] = {"minutes": {"projected": mins.get("projected"), "model": mins.get("model"),
                                     "nodes": mins.get("nodes"),
                                     "reacts_to_teammates_out": (pm.get("minutes") or {}).get("reacts_to_teammates_out")},
                         "stats": stats, "conditional_on_playing": True}
    return rec


def load(date, now=None, boards=None):
    """{"records": [...], "meta": {...}, "why": None | str} for every player of the published NBA board of `date`
    (the owner's Mountain-time day), ruled-out players included with projection None. Reads only."""
    now = time.time() if now is None else now
    idx, age, piece_of = _board(date, boards)
    if not idx or not idx.get("players"):
        return {"records": [], "meta": None, "why": f"no NBA matchup board published for {date}"}
    games = {str(g.get("game_id")): g for g in idx.get("games") or []}
    recs = []
    for gid, g in games.items():
        piece, page = piece_of(gid)
        if not piece:
            continue
        # a piece names its own build: when the index and a piece came from different builds, the piece's own
        # meta is the record's (the figures are the piece's)
        for p in piece.get("players") or []:
            recs.append(record(p, piece, page, g, now=now))
    return {"records": recs, "meta": _meta(idx, age, None), "why": None if recs else "no game piece published"}


# A first name the two sides spell differently, by its short form: DraftKings lists "Alexandre Sarr", ESPN "Alex Sarr"
# (read on both, 2026-12-22: a healthy $5,000 centre with no projection, no injury read, and never in a built lineup on
# any Washington night). Both sides go through the table, so a man they spell alike still keys alike. A pair is added
# only once seen on both sides; the card names every priced, healthy player left without a projection (nbadfs.js
# _ndUnmatched), which is how the next one is found.
_FIRST = {"alexandre": "alex"}


def _norm(n):
    """The name key both sides of every NBA join use: letters only, accents and Jr/II-style suffixes dropped, a
    run of single letters joined -- initials -- and a first name in _FIRST by its short form. DraftKings writes "PJ
    Washington", ESPN "P.J. Washington"; before
    2026-12-04 the periods split ESPN's into "p j washington" against DraftKings' "pj washington", so on that night's
    two-game slate Washington (a $5,000 starter) had no projection and no injury read ("status unknown, no read
    time") and the optimizer never saw him (guards NN1-NN5)."""
    import unicodedata
    import re
    s = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", s)
    out, run = [], ""
    for t in re.sub(r"[^a-z ]", " ", s).split():
        if len(t) == 1:
            run += t                                # "p", "j" -> "pj"
            continue
        if run:
            out.append(run)
            run = ""
        out.append(t)
    if run:
        out.append(run)
    if len(out) > 1:
        out[0] = _FIRST.get(out[0], out[0])
    return " ".join(out)


# DraftKings' club codes where ESPN's (the board's) differ -- nba_matchup._DK_TEAM, copied so a reader of the board
# never imports the engine (guarded equal)
_DK_TEAM = {"GSW": "GS", "NOP": "NO", "NYK": "NY", "SAS": "SA", "UTA": "UTAH", "WAS": "WSH", "PHO": "PHX"}


def for_pool(date, pool, now=None, engine_fill=False, boards=None, state=None):
    """One canonical record per pool entry ({"name", "team", ...} as DraftKings lists them), in order; None
    where nothing can be said. A player on the board gets the board's record. With engine_fill, a player NOT on
    it (projected under the board's 18-minute floor) is projected by the engine with the BOARD'S status read and
    games, so rung 6 reads the same absences; his record says so and names the book it came from
    (meta.snapshot_matches_board is False when that book is not the one the board used). PC / child only."""
    now = time.time() if now is None else now
    got = load(date, now=now, boards=boards)
    # matched on the engine's own key (kalshi_nfl._norm: letters only) and the club; two board players sharing a
    # key are AMBIGUOUS and match nobody -- never the first one found
    by, dup = {}, set()
    for r in got["records"]:
        k = (_norm(r["name"]), r["team"])
        if k in by:
            dup.add(k)
        by.setdefault(k, r)
    out, missing = [], []
    for i, pl in enumerate(pool or []):
        team = _DK_TEAM.get(str(pl.get("team") or "").upper(), str(pl.get("team") or "").upper())
        k = (_norm(pl.get("name")), team)
        r = None if k in dup else by.get(k)
        out.append(r)
        if r is None and k not in dup:
            missing.append(i)
    if not engine_fill or not missing or not got["records"]:
        return out
    idx, age, _pc = _board(date, boards)
    pm = (idx or {}).get("projection_meta") or {}
    listed = {}
    for k, v in (pm.get("listed") or {}).items():
        try:
            listed[int(k)] = v
        except (TypeError, ValueError):
            continue
    games = [{"game_id": g.get("game_id"), "home": g.get("home"), "away": g.get("away"),
              "start_ts": g.get("start_ts")} for g in idx.get("games") or []]
    try:
        import nba_matchup as NM
        st_book = state or NM.load_book(NM.D.season_of(date))
        res = NM.dfs_projections(date, [pool[i] for i in missing], state=st_book, statuses=listed, games=games)
    except Exception as e:
        errlog.note("NBAP-fill", e, path=date)
        return out
    reads = pm.get("statuses") or {}
    gid_of = {}
    for g in games:
        gid_of[g["home"]] = gid_of[g["away"]] = str(g["game_id"])
    through = (st_book or {}).get("through") if isinstance(st_book, dict) else None
    for i, r in zip(missing, res):
        if not r:
            continue
        pl = pool[i]
        team = _DK_TEAM.get(str(pl.get("team") or "").upper(), str(pl.get("team") or "").upper())
        gid = gid_of.get(team)
        pid = int(r["player_id"]) if str(r.get("player_id") or "").isdigit() else None
        st = listed.get(pid) if pid is not None else None
        if st is None:
            rd = reads.get(str(gid)) or {}
            st = ({"value": "active", "level": "active", "source": "ESPN injury report (not listed)",
                   "read_ts": rd.get("read_ts")} if rd.get("ok") else
                  {"value": "unknown", "level": "unknown", "source": "the board's report for his game was not read",
                   "read_ts": None})
        meta = dict(_meta(idx, age, gid), source="engine at call time with the board's status read (under the "
                    "board's 18-minute floor)", book_through=through,
                    snapshot_matches_board=bool(through) and through == pm.get("data_through"))
        out[i] = {"player_id": r.get("player_id"), "name": pl.get("name"), "team": team, "opp": None,
                  "game_id": gid, "pos": None, "start_ts": None, "status": st,
                  "availability": AV.classify(st, now=now), "gate": AV.gate(st, now=now),
                  "injury": _injury(idx, team), "meta": meta,
                  "projection": None if AV.level_of(st) == "out" else {
                      "minutes": {"projected": r.get("minutes"), "model": (pm.get("minutes") or {}).get("model"),
                                  "nodes": None,
                                  "reacts_to_teammates_out": (pm.get("minutes") or {}).get("reacts_to_teammates_out")},
                      "stats": {"dk_fp": {"mean": r.get("proj"), "sd": r.get("sd"), "p": dict(r.get("p") or {}),
                                          "q": dict(r.get("q") or {})}},
                      "conditional_on_playing": True}}
        if out[i]["projection"] is None:
            out[i]["why"] = "ruled out (" + out[i]["availability"]["text"] + "): no projection"
    return out


def claim_injury(rec, by):
    """Stamp an injury / absence adjustment `by` on a record, or raise InjuryAppliedTwice when one is already
    applied (every canonical record carries rung 6's). Returns the record."""
    inj = rec.get("injury") or {}
    if inj.get("applied"):
        raise InjuryAppliedTwice(f"{rec.get('name')}: already adjusted by {inj.get('by')}; start from "
                                 f"without_teammates_out(record) to apply {by!r} instead")
    rec["injury"] = dict(inj, applied=True, by=by)
    return rec


def without_teammates_out(rec):
    """A COPY of a canonical record with rung 6 divided back out of points / rebounds / assists / threes (and so
    their combos, which are the components' sums), injury.applied False and the removal named. dk_fp is not
    separable (its bonuses are not linear in the rates) and is dropped from the copy."""
    out = copy.deepcopy(rec)
    proj = out.get("projection")
    if proj is None:
        return out
    stats = proj.get("stats") or {}
    for s in BASE_STATS:
        blk = stats.get(s)
        if not blk:
            continue
        m = (blk.get("adjustments") or {}).get("teammates_out")
        if isinstance(m, (int, float)) and m > 0 and isinstance(blk.get("mean"), (int, float)):
            blk["mean"] = round(blk["mean"] / m, 4)
            blk["adjustments"] = dict(blk["adjustments"], teammates_out=1.0)
            # the distribution too: a consumer that simulates from dist (rate_adj x minutes x the nodes) and then
            # claims its own adjustment would otherwise count rung 6 twice (the 2026-12-02 review's F1). The rate is
            # the same exact division as the mean; rate_raw (the as-of rate, before any term) is unchanged.
            d = dict(blk.get("dist") or {})
            if isinstance(d.get("rate_adj"), (int, float)):
                d["rate_adj"] = d["rate_adj"] / m
                d["teammates_out_removed"] = True
            blk["dist"] = d
        elif blk.get("dist"):
            # a multiplier that cannot be read cannot be divided out: the distribution leaves the copy (as dk_fp
            # does) rather than travel with rung 6 still inside it
            blk.pop("dist", None)
    for c, parts in COMBOS.items():
        if c in stats and all(isinstance((stats.get(p) or {}).get("mean"), (int, float)) for p in parts):
            stats[c] = dict(stats[c], mean=round(sum(stats[p]["mean"] for p in parts), 4))
        elif c in stats:
            stats.pop(c)
    stats.pop("dk_fp", None)
    out["injury"] = {"applied": False, "removed": _RUNG6, "counted": (rec.get("injury") or {}).get("counted"),
                     "not_counted": (rec.get("injury") or {}).get("not_counted")}
    return out
