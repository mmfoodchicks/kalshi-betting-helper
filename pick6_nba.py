"""Vigil's NBA figure at ANY Pick6 line (2026-11-28; the owner: "where is nba's pick 6").

The Matchups tab's NBA engine (nba_matchup.py) publishes, for every player in the day's games, each market's
fitted distribution: a negative binomial in his projected minutes, mixed over the committed minutes
distribution's nodes (`dist.params` -- the adjusted per-minute rate, the minutes, phi and kappa). This module
rebuilds that survival function from the published parameters and the committed fit's nodes, so a line Kalshi
does not list (Pick6's 24.5 points, 7.5 rebounds) is priced by the same distribution the tab prices Kalshi's
rungs with. It never builds: it reads the published board (the index and the game's piece), and refuses, with
the reason, a player whose game has started (a pre-game figure only), a market the engine does not price, and a
rebuild that does not reproduce the engine's own published rungs within REPRO_TOL (the minutes are published
to 0.1, the rate to six significant figures; the nodes are chosen by the minutes' bin).

The two functions below are nba_matchup.nb_sf_all and mixture_sf line for line (guard P6Q1 holds them equal
on random inputs): importing nba_matchup in a web worker pulls its data modules (13 MB measured) for two
loops a pick.

Honesty: Kalshi's tight books beat this engine on its held-out 2025-26 test (log loss 0.542 vs 0.556) and
betting its edges lost 14% (research/reports/nba_matchup.md). CAVEAT is shown beside every figure.
"""
import json
import math
import os

# the ledger's NBA stat keys -> the engine's market names (nba_matchup.STAT_NAME)
STAT_MARKET = {"pts": "pts", "reb": "reb", "ast": "ast", "tpm": "fg3m", "pra": "pra", "pr": "pr", "pa": "pa",
               "ra": "ra"}
REPRO_TOL = 0.006
CAVEAT = ("From the Matchups tab's NBA engine. On its held-out 2025-26 test Kalshi's tight books beat it (log loss "
          "0.542 vs 0.556) and betting its edges lost 14% (research/reports/nba_matchup.md): read it as a second "
          "opinion, not an edge.")
_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "nba_matchup")
_P = {}


def _params():
    if not _P:
        for name in ("params.json", "coefs.json"):
            with open(os.path.join(_DATA, name)) as fh:
                _P.update(json.load(fh))
    return _P


def nb_sf_all(mu, phi, kappa, kmax):
    """[P(Y >= k) for k = 0 .. kmax] for a negative binomial with mean mu and
    variance phi*mu + kappa*mu^2 (Poisson when that is not above mu)."""
    mu = max(mu, 1e-9)
    v = phi * mu + kappa * mu * mu
    out = [1.0] * (kmax + 1)
    if v <= mu * (1.0 + 1e-9):
        pm = math.exp(-mu)
        cdf = 0.0
        for k in range(1, kmax + 1):
            cdf += pm
            out[k] = max(0.0, 1.0 - cdf)
            pm *= mu / k
        return out
    r = mu * mu / (v - mu)
    p = r / (r + mu)
    pm = math.exp(r * math.log(p))
    cdf = 0.0
    q = 1.0 - p
    for k in range(1, kmax + 1):
        cdf += pm
        out[k] = max(0.0, 1.0 - cdf)
        pm *= (k - 1 + r) / k * q
    return out


def mixture_sf(rate, m_hat, nodes, phi, kappa, kmax):
    """P(stat >= k) mixed over the minutes nodes (equal mass)."""
    acc = [0.0] * (kmax + 1)
    for q in nodes:
        sf = nb_sf_all(rate * m_hat * q, phi, kappa, kmax)
        for k in range(kmax + 1):
            acc[k] += sf[k]
    n = float(len(nodes))
    out = [a / n for a in acc]
    for k in range(1, kmax + 1):
        if out[k] > out[k - 1]:
            out[k] = out[k - 1]
    return out


def nodes_for(m_hat, P=None):
    """The committed minutes nodes the engine used at this minutes figure (nba_matchup.min_nodes under the
    shipped minutes model)."""
    P = P or _params()
    key = "min_dist6" if ((P.get("shipped") or {}).get("minutes") or "m1") == "m6" else "min_dist"
    for b in P[key]:
        if b["lo"] <= m_hat < b["hi"]:
            return b["nodes"]
    return P[key][-1]["nodes"]


def _engine_p(ln):
    """A rung's ENGINE figure: mx_record.apply_tuning writes a tuned stat's figure into `p` and keeps the engine's
    in `p_raw` (the 2026-12-02 review's F3: checked against `p`, the first tuned NBA stat would have refused every
    quote and lean for it -- the raw rebuild never reproduces a tuned rung)."""
    v = ln.get("p_raw")
    return v if isinstance(v, (int, float)) else ln.get("p")


def _market_sf(mk, kmax_min, P=None):
    """(P(stat >= k) for k = 0 .. kmax, None) rebuilt from one market's published parameters and checked
    against the market's own published rungs (the ENGINE's figure on each, _engine_p), or (None, why). kmax
    covers kmax_min and every rung. The quick picker's figure and the leans list both come through here, so a
    lean and a Check of that line agree. This is the engine's raw distribution: _tuned_sf applies the tab's
    tuning when the stat has one."""
    P = P or _params()
    prm = ((mk or {}).get("dist") or {}).get("params") or {}
    rate, mins, phi, kappa = prm.get("rate_adj"), prm.get("minutes"), prm.get("phi"), prm.get("kappa")
    rungs = [dict(ln, p=_engine_p(ln)) for ln in mk.get("lines") or [] if isinstance(_engine_p(ln), (int, float))]
    if not rungs:
        return None, "the board publishes none of this market's own rungs to check the rebuild against: not priced"
    kmax = max(int(kmax_min), max(int(ln["k"]) for ln in rungs) + 1)
    # The minutes are published to 0.1, so a figure within 0.05 of a minutes bin's edge may have been built with
    # the neighbouring bin's nodes (25 of 2,000 random markets, measured): try both, keep the one that
    # reproduces the engine's own rungs; the worst rebuild error otherwise was 0.0024 (REPRO_TOL 0.006).
    # Two of the three usually fall in the same bin (the same nodes, the same answer): each node set is
    # rebuilt once, in the same order, so the choice is the three-way loop's exactly.
    best, seen = None, []
    for mm in sorted({float(mins), float(mins) - 0.05, float(mins) + 0.0499}):
        nodes = nodes_for(mm, P)
        if prm.get("minutes_nodes") and len(nodes) != int(prm["minutes_nodes"]):
            continue
        if any(nodes is n or nodes == n for n in seen):
            continue
        seen.append(nodes)
        sf_c = mixture_sf(float(rate), float(mins), nodes, float(phi), float(kappa), kmax)
        err = max(abs(sf_c[int(ln["k"])] - float(ln["p"])) for ln in rungs)
        if best is None or err < best[0]:
            best = (err, sf_c)
    if best is None:
        return None, "the engine's minutes nodes have changed since the board was built: not priced"
    sf = best[1]
    if best[0] > REPRO_TOL:
        bad = max(rungs, key=lambda ln: abs(sf[int(ln["k"])] - float(ln["p"])))
        return None, (f"the rebuilt distribution does not reproduce the engine's own {bad['k']}+ figure "
                      f"({100 * sf[int(bad['k'])]:.1f}% vs {100 * float(bad['p']):.1f}%): not priced")
    return sf, None


# mx_record's logit / sigmoid, line for line (guarded equal): the tab's tuning applied here without importing the
# record module into a web worker
def _sigm(z):
    return 1.0 / (1.0 + math.exp(-z)) if z >= 0 else math.exp(z) / (1.0 + math.exp(z))


def _lgt(p):
    p = min(1.0 - 1e-6, max(1e-6, p))
    return math.log(p / (1.0 - p))


def _tuned_sf(sf, mk, tuning):
    """(sf, rev, None): the engine's distribution with the stat's ADOPTED tuning applied exactly as
    mx_record.apply_tuning applies it to the tab's rungs (round(sigmoid(a + b logit p), 4) on every P(stat >= k),
    k >= 1), so a Pick 6 figure is the Matchups tab's figure at any line -- `rev` the tuning's tag ("platt:<fitted
    ts>"), None for an untuned stat (sf returned as is). (None, None, why) when the market's rungs are tuned but the
    published tuning is missing or is not the one that tuned them, or the tuned rebuild does not reproduce the tab's
    own tuned rungs. The choice (2026-12-02 review, F3): apply it, so the two screens never disagree on one line."""
    revs = {ln.get("tuning") for ln in (mk or {}).get("lines") or [] if ln.get("tuning")}
    if not revs:
        return sf, None, None
    t = (tuning or {}).get((mk or {}).get("stat")) or {}
    rev = f"platt:{t.get('fitted_ts')}"
    if t.get("family") != "platt" or not (t.get("b") or 0) > 0 or revs != {rev}:
        return None, None, ("the Matchups tab tuned this stat but the board does not carry the tuning that produced "
                            "its figures: not priced")
    a, b = float(t["a"]), float(t["b"])
    out = [1.0] + [round(_sigm(a + b * _lgt(x)), 4) for x in sf[1:]]
    for k in range(1, len(out)):
        if out[k] > out[k - 1]:
            out[k] = out[k - 1]
    rungs = [ln for ln in mk.get("lines") or [] if isinstance(ln.get("p"), (int, float)) and int(ln["k"]) < len(out)]
    if rungs and max(abs(out[int(ln["k"])] - float(ln["p"])) for ln in rungs) > REPRO_TOL:
        return None, None, "the tuned rebuild does not reproduce the Matchups tab's own tuned figures: not priced"
    return out, rev, None


def _board(game_date):
    import boardshare
    import matchups
    return boardshare.get(matchups.index_name("nba", game_date), None)


def players(game_date, norm, now):
    """[{name, team, opp, pos, game, start_ts, stats: {ledger stat: projected mean}}] for every player on the
    NBA board of `game_date` (Mountain time) whose game has not started; (rows, why-none)."""
    import matchups
    idx, _age = _board(game_date)
    if not idx or not idx.get("players"):
        return [], (f"no NBA matchup board for {game_date}: the Matchups tab builds today's and tomorrow's "
                    "(Mountain time)")
    inv = {v: k for k, v in STAT_MARKET.items()}
    games = {str(g.get("game_id")): g for g in idx.get("games") or []}
    out = []
    for p in idx["players"]:
        g = games.get(str(p.get("game_id")))
        if not g or matchups.game_started(g, now):
            continue
        stats = {inv[m["stat"]]: m.get("adjusted_mean") for m in p.get("markets") or [] if m.get("stat") in inv}
        if not stats:
            continue
        out.append({"name": p.get("name"), "team": p.get("team"), "opp": p.get("opp"), "pos": p.get("pos"),
                    "status": p.get("status"), "game": g.get("label") or f"{p.get('team')} v {p.get('opp')}",
                    "start_ts": g.get("start_ts"), "stats": stats})
    out.sort(key=lambda r: (r["start_ts"] or 0, r["game"], -(r["stats"].get("pts") or 0)))
    return out, (None if out else "every game on that board has started")


def price(game_date, pick, now, norm):
    """(P(this side), source, extras) at the owner's exact line, or (None, why)."""
    import matchups
    m = STAT_MARKET.get(pick["stat"])
    if m is None:
        return None, ("Vigil's NBA engine prices points, rebounds, assists, threes and the PRA / P+R / P+A / R+A "
                      "combos only")
    idx, age = _board(game_date)
    if not idx or not idx.get("players"):
        return None, (f"no NBA matchup board for {game_date}: the Matchups tab builds today's and tomorrow's "
                      "(Mountain time)")
    nm = norm(pick["player"])
    rows = [p for p in idx["players"] if norm(p.get("name")) == nm]
    if not rows:
        return None, f"the NBA board for {game_date} has no {pick['player']} (check the spelling, or he is not in a game that day)"
    if len(rows) > 1:
        return None, f"two players on the {game_date} board match {pick['player']}: not priced"
    row = rows[0]
    g = {str(x.get("game_id")): x for x in idx.get("games") or []}.get(str(row.get("game_id")))
    if not g:
        return None, "the board has no start time for his game: no pre-game figure"
    if matchups.game_started(g, now):
        return None, "his game has started: Vigil gives a pre-game figure only"
    import nba_availability as AV
    av = AV.classify(row.get("status"), now=now)
    if av["level"] == "out":
        # an OUT player has no markets on the board: say why, never "no distribution" (2026-12-02)
        return None, (f"{av['text']}: no figure -- a player who does not play is a void on Pick6 "
                      "(the board is rebuilt every 15 minutes; check the status if he has been cleared since)")
    piece, _pa = matchups.game("nba", game_date, row.get("game_id"))
    full = [p for p in (piece or {}).get("players") or [] if norm(p.get("name")) == nm]
    if len(full) != 1:
        return None, "the board's game detail for him is missing (the next build restores it)"
    mk = next((x for x in full[0].get("markets") or [] if x.get("stat") == m), None)
    prm = ((mk or {}).get("dist") or {}).get("params") or {}
    rate, mins, phi, kappa = prm.get("rate_adj"), prm.get("minutes"), prm.get("phi"), prm.get("kappa")
    if mk is None or None in (rate, mins, phi, kappa):
        return None, f"the NBA engine gives him no {pick['stat_label'].lower()} distribution"
    L = float(pick["line"])
    raw_sf, why = _market_sf(mk, int(math.floor(L)) + 2)
    if raw_sf is None:
        return None, why
    sf, tuned, why = _tuned_sf(raw_sf, mk, (piece or {}).get("tuning"))
    if sf is None:
        return None, why
    proj = mk.get("adjusted_mean")
    # his status rides the figure's own text: a doubtful or questionable player is priced IF he plays, never
    # silently as available (a void if he sits); a status not read, or read over an hour ago, says so too
    flag = av["flag"] or ("STATUS STALE" if av["stale"] else None)
    j = int(math.floor(L)) + 1
    tag = (f"NBA matchup engine, {game_date}, board {int((age or 0) // 60)} min old, any line"
           + (f", projected {proj}" if proj is not None else "")
           + (f", tuned to its graded record as the Matchups tab shows it ({tuned}; the engine's raw "
              f"P({j}+) {100 * raw_sf[j]:.1f}%)" if tuned else "")
           + (f" -- {flag}: {av['text']}; the figure assumes he plays" if flag else ""))
    extra = {"model": "nba_matchup", "proj": proj, "status": {k: av[k] for k in ("level", "flag", "stale", "text")},
             "tuned": tuned}
    if abs(L - round(L)) > 1e-9:
        p_more = sf[int(math.floor(L)) + 1]
        return (p_more if pick["side"] == "More" else 1.0 - p_more), tag, extra
    k = int(round(L))
    more, less = sf[k + 1], 1.0 - sf[k]
    tie = max(0.0, sf[k] - sf[k + 1])
    if tie >= 1.0:
        return None, f"{tag}: every modeled outcome ties this line"
    side_p = more if pick["side"] == "More" else less
    cond = side_p / (1.0 - tie)
    return (cond, (f"{tag}, whole line: More {100 * more:.1f}%, exactly {k} {100 * tie:.1f}% (a tie is void), Less "
                   f"{100 * less:.1f}%; {pick['side']} {100 * cond:.1f}% if not a tie"),
            dict(extra, p_outright=round(side_p, 4), p_tie=round(tie, 4)))


def season_values(game_date, pick, norm):
    """(this season's values of his market, oldest first, or None, why none) off the same published board the
    figure reads -- his own record, shown beside Vigil's figure and never in it. A game already started still
    shows it (it holds only games before the board's date)."""
    import boardshare
    import matchups
    m = STAT_MARKET.get(pick["stat"])
    if m is None:
        return None, "no record for this prop (the NBA board keeps points, rebounds, assists, threes and the combos)"
    idx, _age = boardshare.get(matchups.index_name("nba", game_date), None)
    nm = norm(pick["player"])
    rows = [p for p in (idx or {}).get("players") or [] if norm(p.get("name")) == nm]
    if len(rows) != 1:
        return None, "not on the NBA board for that date"
    piece, _pa = matchups.game("nba", game_date, rows[0].get("game_id"))
    full = [p for p in (piece or {}).get("players") or [] if norm(p.get("name")) == nm]
    mk = next((x for x in (full[0].get("markets") if len(full) == 1 else None) or [] if x.get("stat") == m), None)
    vals = (mk or {}).get("season_values")
    if vals is None:
        return None, "the board was built before it carried game logs (the next build, within six hours, does)"
    return [float(v) for v in vals], None


# ---- the leans list (2026-11-29; the owner: "have this list in pick6 change to NBA players") -------------------
# The NFL tab's Pick 6 list is the week board's prop leans: a half-point line near each player's projection, the
# likelier side and its modeled chance, sorted highest first. This is that list for the NBA board -- points,
# rebounds, assists, threes and PRA (projection floors keep out a bench player's 0.5-assist line), priced by
# _market_sf, the quick picker's own rebuild, so Check at that line reads the same figure; the NFL week board's
# band (52-90%); players whose game has not started.
# THE LINE is the half point where the engine's split is nearest even -- where a book posts it -- not the NFL
# list's projection rounded down plus 0.5: NBA counts are small, and on a synthetic ten-game night that rule
# filled 42 of the top 50 with "Less 1.5 threes" at a 1.0 projection (74%), a line DraftKings would post at 0.5.
# The line is still Vigil's guess at DraftKings': theirs can differ, and Check prices theirs.
LEAN_STATS = (("pts", 8.0), ("reb", 3.0), ("ast", 2.0), ("tpm", 1.0), ("pra", 12.0))
LEAN_BAND = (0.52, 0.90)                 # nfl_dfs_sim._build_board's band for the NFL list
LEAN_TTL_S = 600
_LEANS = {}                              # game_date -> (board stamp, built_ts, rows, skipped); a few dates at most


def _lean_rows(idx, game_date, now):
    """Every lean on the board's games not yet started (one game piece read at a time; nothing kept but the
    rows). (rows, skipped) -- skipped counts markets whose rebuild was refused."""
    import matchups
    import nba_availability as AV
    P = _params()
    games = {str(g.get("game_id")): g for g in idx.get("games") or []}
    rows, skipped = [], 0
    for gid, g in games.items():
        if matchups.game_started(g, now):
            continue
        piece, _pa = matchups.game("nba", game_date, gid)
        for p in (piece or {}).get("players") or []:
            av = AV.classify(p.get("status"), now=now)
            st = p.get("status")
            st = (st.get("value") if isinstance(st, dict) else st) or ""
            if st == "out" or av["level"] == "out":
                continue
            mks = {m.get("stat"): m for m in p.get("markets") or []}
            for stat, floor_mean in LEAN_STATS:
                mk = mks.get(STAT_MARKET[stat])
                mean = (mk or {}).get("adjusted_mean")
                if not isinstance(mean, (int, float)) or mean < floor_mean:
                    continue
                sf, _why = _market_sf(mk, int(2 * mean) + 4, P)
                tuned = None
                if sf is not None:
                    # the tab's tuning, as the quote applies it: a lean and a Check of its line read one figure
                    sf, tuned, _why = _tuned_sf(sf, mk, (piece or {}).get("tuning"))
                if sf is None:
                    skipped += 1
                    continue
                # the half line k + 0.5 nearest an even split (More at k + 0.5 is P(stat >= k + 1))
                k = min(range(len(sf) - 1), key=lambda j: (abs(sf[j + 1] - 0.5), j))
                L, p_more = k + 0.5, sf[k + 1]
                side, prob = ("More", p_more) if p_more >= 0.5 else ("Less", 1.0 - p_more)
                if not (LEAN_BAND[0] <= prob <= LEAN_BAND[1]):
                    continue
                # his record on this side of this line (the quick picker's "proven" counts: pick6_ledger.side_count)
                vals = mk.get("season_values")
                rec = ({"n": len(vals), "hit": sum(1 for v in vals if (v > L if side == "More" else v < L))}
                       if vals else None)
                rows.append({"player": p.get("name"), "team": p.get("team"), "opp": p.get("opp"),
                             "pos": p.get("pos"), "stat": stat, "line": L, "side": side,
                             "prob": round(100.0 * prob, 1), "proj": round(float(mean), 1),
                             "game": g.get("label") or f"{p.get('team')} v {p.get('opp')}",
                             "game_id": gid, "start_ts": g.get("start_ts"),
                             "status": st if st not in ("", "active", "unknown") else None, "rec": rec,
                             # the flag every NBA screen shows (nba_availability): DOUBTFUL, QUESTIONABLE,
                             # PROBABLE, STATUS UNKNOWN, and stale when the read is over an hour old
                             "status_flag": av["flag"], "status_stale": av["stale"], "status_text": av["text"],
                             "status_read_ts": (p.get("status") or {}).get("read_ts")
                             if isinstance(p.get("status"), dict) else None, "tuned": tuned})
    return rows, skipped


def leans(game_date, now):
    """{rows (highest modeled chance first), started_games, skipped, why, caveat} for the NBA board of
    `game_date` (Mountain time). Reads the published board only; cached LEAN_TTL_S a worker per board build,
    and a game that has started since is dropped at every read."""
    import matchups
    idx, age = _board(game_date)
    if not idx or not idx.get("players"):
        return {"rows": [], "why": (f"no NBA matchup board for {game_date}: the Matchups tab builds today's and "
                                    "tomorrow's (Mountain time)"), "caveat": CAVEAT}
    # the board file's publish time: a rebuild (minutes apart) recomputes; a few seconds of clock between two
    # reads of one file never does (a whole-minute key flipped when two reads straddled a minute)
    stamp = now - (age or 0)
    hit = _LEANS.get(game_date)
    if hit is None or abs(hit[0] - stamp) > 30 or now - hit[1] >= LEAN_TTL_S:
        rows, skipped = _lean_rows(idx, game_date, now)
        rows.sort(key=lambda r: (-r["prob"], r["player"] or "", r["stat"]))
        for d in [d for d in _LEANS if d != game_date]:
            if len(_LEANS) >= 3:
                _LEANS.pop(d, None)
        hit = _LEANS[game_date] = (stamp, now, rows, skipped)
    games = {str(g.get("game_id")): g for g in idx.get("games") or []}
    started = sum(1 for g in games.values() if matchups.game_started(g, now))
    rows = [r for r in hit[2] if not matchups.game_started(games.get(r["game_id"]) or {"state": "post"}, now)]
    # a cached row's read can turn stale while it sits in the cache: judged at every read, never at the build
    import nba_availability as AV
    rows = [dict(r, status_stale=isinstance(r.get("status_read_ts"), (int, float))
                 and now - r["status_read_ts"] > AV.STATUS_STALE_S) for r in rows]
    why = None
    if not rows:
        why = ("every game on that board has started" if started and started == len(games)
               else "no player's even-split line reaches 52% either way")
    return {"rows": rows, "started_games": started, "games": len(games), "skipped": hit[3], "why": why,
            "line_rule": "each player's line is the half point where Vigil's split is nearest even (where a "
                         "book posts it); DraftKings' own line can differ, and Check prices theirs",
            "caveat": CAVEAT}
