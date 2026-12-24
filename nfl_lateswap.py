"""Late swap on an NFL Classic lineup (2026-12-22; the owner, after the NBA one: "Would this feature be useful in nfl for
classic? ... Yes go for it we need it").

DraftKings locks each player at his own kickoff, and the inactives come out 90 minutes before each game, so on a slate
spread over a day (Christmas: 11:00, 2:30 and 6:15 MT) the news about two games of three lands after the lineup is in.

Two answers, kept apart, because football is not basketball. A tournament lineup is a quarterback, his receivers and
usually one from the other side; the best projection for the open slots would trade that away for half a point.
  fix     every open player who is out is replaced, and nobody else moves: the replacement keeps the stack's shape
          when any legal lineup does
  better  the best projection the open slots can hold, the quarterback and the receivers stacked with him left alone,
          with the points it adds. Under WORTH_PTS it says to leave the lineup alone: Sleeper's lines miss by far more

The projections are Sleeper's own weekly lines, as on the lineup sheet; DraftKings' pool says who is out and when each
game starts; the sheet's roster gate says who may come in. Every DraftKings rule holds on the whole lineup, and a
player whose game has started never moves. The search is exact (a knapsack table bounds a depth-first search, held to a
brute force by tests/guards_auto_nfl_lateswap.py). Reads only: Vigil never touches the DraftKings entry.
"""
import collections
import time

import errlog
import nfl_dfs

SLOTS = list(nfl_dfs.ROSTER)           # QB RB RB WR WR WR TE FLEX DST, DraftKings' order
CAP = nfl_dfs.CAP
CATCH = ("WR", "TE")
WORTH_PTS = 1.0                        # projected points under which a change is not worth making (a display rule)
INACTIVES_S = 90 * 60                  # the league's inactive lists: 90 minutes before each kickoff
OPTIONS = 30                           # replacements listed for one slot, best projection first
SOLVE_S = 4.0
STATUS_MAX_S, LINES_MAX_S = 120, 600   # how old DraftKings' statuses and Sleeper's lines may be when he taps


class Refused(ValueError):
    """What is wrong, in words for the card."""


# ---- the search ----------------------------------------------------------------------------------------------------
def _facing(d, x):
    """The defense `d` plays against the offence `x` is on."""
    return bool(d.get("opp")) and (x.get("team") or "") == d["opp"]


def assign(slots, players):
    """{slot index: player} seating every player in the open slots, or None. A tight end takes the FLEX only when it is
    where he already sits. Whoever can stays where he is; then the latest kickoff takes the FLEX."""
    best = [None, None]

    def fits(i, p):
        s = slots[i][1]
        if s == "FLEX":
            return p["pos"] in nfl_dfs.FLEX_OK or (p["pos"] == "TE" and p.get("at") == slots[i][0])
        return p["pos"] == s

    order = sorted(range(len(players)), key=lambda k: (players[k].get("start_ts") or 0, players[k]["id"]))

    def rec(k, used, moved, flex):
        if best[0] is not None and -moved < best[0][0]:
            return
        if k == len(order):
            key = (-moved, flex)
            if best[0] is None or key > best[0]:
                best[0], best[1] = key, dict(used)
            return
        p = players[order[k]]
        for i in range(len(slots)):
            if i in used or not fits(i, p):
                continue
            used[i] = p
            rec(k + 1, used, moved + (p.get("at") is not None and p["at"] != slots[i][0]),
                (p.get("start_ts") or 0) if slots[i][1] == "FLEX" else flex)
            del used[i]
    if len(players) == len(slots):
        rec(0, {}, 0, 0)
    return {slots[i][0]: p for i, p in best[1].items()} if best[1] is not None else None


def solve(slots, budget, cands, keep=(), held=(), stack=0, bring=0, time_s=SOLVE_S):
    """(players for the open slots with `keep` among them, their projected total, proven) or (None, None, proven).

    slots: [(index in SLOTS, name)] still open; budget: dollars left for them; cands: who may fill them (his own open
    players and the newcomers, each {id, pos, team, opp, salary, proj, own}); keep: his open players who stay; held:
    his locked ones. `stack` / `bring`: the pass catchers the finished lineup holds from the quarterback's team and from
    his opponent. A newcomer never faces the lineup's defense, nor a new defense his offence (two of his own that
    already do are his business). Exact unless the clock stops it.

    The bound: V[g][c][i][b], the most points c players of position group g from its i-th on, and every later group, can
    add within b hundred dollars -- a 0/1 knapsack, so without the stack and defense rules the first lineup the search
    reaches is the best."""
    t0 = time.time()
    need = collections.Counter(s for _i, s in slots if s != "FLEX")
    flex = any(s == "FLEX" for _i, s in slots)
    kept = collections.Counter(p["pos"] for p in keep)
    ids = {p["id"] for p in keep} | {p["id"] for p in held}
    fixed = list(keep) + list(held)
    room = budget - sum(p["salary"] for p in keep)
    dst0 = next((p for p in fixed if p["pos"] == "DST"), None)
    qb0 = next((p for p in fixed if p["pos"] == "QB"), None)
    best = {"v": None, "pick": None}
    proven = [True]
    if room < 0:
        return None, None, True
    base = sum(p["proj"] for p in keep)
    for fx in (("RB", "WR", "TE") if flex else (None,)):
        cnt = need + collections.Counter([fx] if fx else [])
        if any(kept[k] > cnt[k] for k in kept):
            continue
        free = {k: cnt[k] - kept[k] for k in ("QB", "DST", "TE", "RB", "WR")}
        at7 = [p["id"] for p in list(keep) + list(cands) if p["pos"] == "TE" and p.get("at") == SLOTS.index("FLEX")]
        if fx == "TE" and not at7:
            continue                                       # a tight end sits in the FLEX only where his own already does
        groups = []
        for pos in ("DST", "QB", "TE", "RB", "WR"):        # the defense first: everyone chosen after it is held to it
            if not free[pos]:
                continue
            xs = [p for p in cands if p["pos"] == pos and p["id"] not in ids
                  and not (dst0 and pos != "DST" and _facing(dst0, p) and not (p.get("own") and dst0.get("own")))
                  and not (pos == "DST" and any(x["pos"] != "DST" and _facing(p, x) and not (p.get("own") and x.get("own"))
                                                for x in fixed))]
            xs.sort(key=lambda p: (-p["proj"], p["salary"], p["id"]))
            groups.append((free[pos], xs))
        W = room // 100
        neg = float("-inf")
        nxt = [0.0] * (W + 1)
        V = [None] * len(groups)
        for g in range(len(groups) - 1, -1, -1):
            c, xs = groups[g]
            T = [[None] * (len(xs) + 1) for _ in range(c + 1)]
            for i in range(len(xs) + 1):
                T[0][i] = nxt
            for k in range(1, c + 1):
                T[k][len(xs)] = [neg] * (W + 1)
                for i in range(len(xs) - 1, -1, -1):
                    w, v = -(-int(xs[i]["salary"]) // 100), xs[i]["proj"]
                    skip, take = T[k][i + 1], T[k - 1][i + 1]
                    T[k][i] = skip[:w] + [a if a >= v + b else v + b for a, b in zip(skip[w:], take)]
            V[g] = T
            nxt = T[c][0]
        end = len(groups)
        kind = [xs[0]["pos"] if xs else None for _c, xs in groups]
        after = [sum(groups[h][0] for h in range(g + 1, end) if kind[h] in CATCH) for g in range(end)]

        def rec(g, c, i, b, acc, picked, dst, qb):
            owe = {}
            if (stack or bring) and qb:                    # catchers the shape still wants, by club
                have = collections.Counter(p["team"] for p in fixed + picked if p["pos"] in CATCH)
                owe = {t: n - have[t] for t, n in ((qb["team"], stack), (qb.get("opp"), bring)) if n > have[t]}
                left = after[g] + (c if kind[g] in CATCH else 0) if g < end else 0
                if sum(owe.values()) > left:
                    return
            if g == end:
                if fx == "TE" and not any(p["id"] in at7 for p in fixed + picked):
                    return
                if len({p["game"] for p in fixed + picked}) < 2:
                    return                                 # DraftKings: players from two games at least
                if best["v"] is None or acc > best["v"] + 1e-9:
                    best["v"], best["pick"] = acc, list(picked)
                return
            if c == 0:
                n = g + 1
                rec(n, groups[n][0] if n < end else 0, 0, b, acc, picked, dst, qb)
                return
            xs, T = groups[g][1], V[g][c]
            for j in range(i, len(xs)):
                if best["v"] is not None and acc + T[j][b] <= best["v"] + 1e-9:
                    return
                if T[j][b] == neg:
                    return
                if time.time() - t0 > time_s:
                    proven[0] = False
                    return
                p = xs[j]
                if owe and kind[g] in CATCH and not owe.get(p["team"]) and sum(owe.values()) == after[g] + c:
                    continue                               # every catcher still to come is the stack's
                w = -(-int(p["salary"]) // 100)
                if w > b or (dst and p["pos"] != "DST" and _facing(dst, p) and not (p.get("own") and dst.get("own"))):
                    continue
                picked.append(p)
                rec(g, c - 1, j + 1, b - w, acc + p["proj"], picked, p if p["pos"] == "DST" else dst,
                    p if p["pos"] == "QB" else qb)
                picked.pop()
        rec(0, groups[0][0] if groups else 0, 0, W, base, [], dst0, qb0)
    if best["pick"] is None:
        return None, None, proven[0]
    return list(keep) + best["pick"], best["v"], proven[0]


# ---- one lineup --------------------------------------------------------------------------------------------------------
def shape(players):
    """(pass catchers from the quarterback's team, from his opponent) in a lineup."""
    qb = next((p for p in players if p["pos"] == "QB"), None)
    if qb is None:
        return 0, 0
    c = [p for p in players if p["pos"] in CATCH]
    return sum(p["team"] == qb["team"] for p in c), sum(bool(qb.get("opp")) and p["team"] == qb["opp"] for p in c)


def _changes(before, after):
    return [{"slot": SLOTS[i], "out": before[i]["name"], "in": after[i]["name"]}
            for i in range(len(SLOTS)) if before[i]["id"] != after[i]["id"]]


def _face(p):
    return {k: p.get(k) for k in ("id", "name", "team", "opp", "pos", "salary", "proj", "status", "start_ts", "depth")}


def swap(lineup, pool, now, time_s=SOLVE_S):
    """The answer for one lineup. `lineup`: nine player rows in SLOTS order; `pool`: every row of the slate (his own
    among them), each {id, name, pos, team, opp, game, salary, start_ts, proj (None: no projection), status, out (why,
    or None), entry (the roster gate lets him in)}. A row whose start is unknown is locked."""
    lu = [dict(p, own=True, at=i) for i, p in enumerate(lineup)]
    started = [p.get("start_ts") is None or p["start_ts"] <= now for p in lu]
    held = [p for p, s in zip(lu, started) if s]
    opened = [p for p, s in zip(lu, started) if not s]
    slots = [(i, SLOTS[i]) for i in range(len(SLOTS)) if not started[i]]
    rows = []
    mine = {p["id"] for p in lu}
    new = [dict(p, own=False, at=None) for p in pool
           if p["id"] not in mine and p.get("start_ts") and p["start_ts"] > now and p.get("entry") and not p.get("out")
           and p.get("proj")]
    # his own pick for a slot may be anyone who plays: past our depth gate too, marked `deep`
    avail = [dict(p, own=False, at=None) for p in pool if p["id"] not in mine and p.get("start_ts") and p["start_ts"] > now
             and not p.get("out") and p.get("proj")]
    budget = CAP - sum(p["salary"] for p in held)
    bad = [p for p in opened if p.get("out")]
    fine = [p for p in opened if not p.get("out")]
    S, B = shape(lu)
    end = time.time() + time_s

    def left():
        return max(0.05, end - time.time())
    out = {"locked": len(held), "open": len(opened), "out": [p["name"] for p in bad], "stack": [S, B],
           "fix": None, "better": None, "arrange": None, "worth_pts": WORTH_PTS}
    qb = next(p for p in lu if p["pos"] == "QB")

    def finish(picked):
        seat = assign(slots, picked)
        if seat is None:
            return None
        return [seat.get(i, lu[i]) for i in range(len(SLOTS))]

    def total(ps):
        return round(sum(p.get("proj") or 0.0 for p in ps), 2)

    def pack(after, proven):
        return {"ids": [p["id"] for p in after], "names": [p["name"] for p in after], "changes": _changes(lu, after),
                "proj": total(after), "starts": [p.get("start_ts") for p in after],
                "salary": sum(p["salary"] for p in after), "proven": proven, "stack": list(shape(after))}
    val = [dict(p, proj=p.get("proj") or 0.0) for p in fine]       # an unprojected player of his is kept, worth 0 here
    base = lu
    if bad:
        # the shape he entered first, then the nearest one a legal lineup can hold
        sure = True
        for s, b in sorted(((s, b) for s in range(S + 1) for b in range(B + 1)), key=lambda x: (-(x[0] + x[1]), -x[0])):
            got, _v, proven = solve(slots, budget, new, keep=val, held=held, stack=s, bring=b, time_s=left())
            sure = sure and proven
            after = finish(got) if got else None
            if after:
                base = after
                out["fix"] = pack(after, sure)
                break
        else:
            out["fix"] = {"none": True, "proven": sure}
    if held and opened and not (bad and out["fix"].get("none")):
        # his quarterback and the men stacked with him stay (in a lineup that has a stack), and so does anyone whose
        # projection is not known: "better" would be a guess
        cur = [p for p in base if p["id"] not in {h["id"] for h in held}]
        q2 = next(p for p in base if p["pos"] == "QB")
        s2, _b2 = shape(base)
        stay = [p for p in cur if not p.get("proj") or (s2 and (p["pos"] == "QB" or (
            p["pos"] in CATCH and p["team"] in (q2["team"], q2.get("opp")))))]
        stay_ids = {p["id"] for p in stay}
        pool2 = [dict(p, proj=p.get("proj") or 0.0) for p in cur if p["id"] not in stay_ids] + [
            p for p in new if p["id"] not in {c["id"] for c in cur}]
        got, _v, proven = solve(slots, budget, pool2, keep=[dict(p, proj=p.get("proj") or 0.0) for p in stay], held=held,
                                time_s=left())
        after = finish(got) if got else None
        if after:
            gain = round(total(after) - total(base), 2)
            if gain > 0.005:
                out["better"] = dict(pack(after, proven), gain=gain, worth=gain >= WORTH_PTS)
            else:
                out["better"] = {"none": True, "proven": proven}
    if not held and opened:
        # before the first kickoff: the latest starter in the FLEX leaves the most choices for later
        # (only one at the FLEX's own position can trade places with him)
        fxi = SLOTS.index("FLEX")
        late = max((p for p in lu if p["pos"] == lu[fxi]["pos"]), key=lambda p: (p["start_ts"], p["at"] == fxi))
        if late["start_ts"] > lu[fxi]["start_ts"]:
            after = list(lu)
            after[late["at"]], after[fxi] = lu[fxi], late
            out["arrange"] = dict(pack(after, True), name=late["name"], start_ts=late["start_ts"])
    T, O = qb["team"], qb.get("opp")
    for i, p in enumerate(lu):
        row = dict(_face(p), slot=SLOTS[i], locked=started[i], out=p.get("out"),
                   questionable=bool(p.get("questionable")), no_proj=p.get("proj") is None)
        if not started[i]:
            rest = [x for x in opened if x["id"] != p["id"]]
            others = [x for x in lu if x["id"] != p["id"]]
            room = CAP - sum(x["salary"] for x in others)
            plans = {}              # by position: the nine ids with a newcomer there (null: his), or None if nobody can sit
            opts = []
            for c in avail:
                if c["salary"] > room:
                    continue
                if c["pos"] not in plans:
                    got = finish(rest + [c])
                    plans[c["pos"]] = [None if x["id"] == c["id"] else x["id"] for x in got] if got else None
                if not plans[c["pos"]] or len({x["game"] for x in others + [c]}) < 2:
                    continue
                if any(_facing(c, x) for x in others) if c["pos"] == "DST" else \
                        any(x["pos"] == "DST" and _facing(x, c) for x in others):
                    continue
                opts.append(c)
            opts.sort(key=lambda c: (-c["proj"], c["salary"], c["id"]))
            row["options"] = [dict(_face(c), stack=c["pos"] in CATCH and c["team"] in (T, O), deep=not c.get("entry"),
                                   questionable=bool(c.get("questionable"))) for c in opts[:OPTIONS]]
            row["plans"] = {k: v for k, v in plans.items() if v}
            row["room"] = room
        rows.append(row)
    out["rows"] = rows
    out["salary"], out["proj"] = sum(p["salary"] for p in lu), total(lu)
    return out


# ---- the slate, live -------------------------------------------------------------------------------------------------------
def _pos(p):
    pos = (p.get("position") or "").upper().split("/")[0]
    return "RB" if pos == "FB" else pos


def _pool_rows(dg):
    """DraftKings' pool for the slate as it stands (a read at most STATUS_MAX_S old), Classic only."""
    import dk
    import racing
    key = ("dk_players", dg)
    hit = racing._form_cache.get(key)
    if hit and time.time() - hit[0] > STATUS_MAX_S:
        racing._form_cache.pop(key, None)
    got = dk.players(dg)
    if not got:
        raise Refused("DraftKings did not return that slate's players; try again in a minute")
    if any(p.get("cpt_salary") for p in got):
        raise Refused("DraftKings allows no late swap in Showdown: it is one game")
    return got, dk.players_read(dg)                 # when DraftKings answered, not when a relayed copy was handed over


def lines(season, week):
    """{name (and a defense's team): {pos, team, proj}}: the projections the lineup sheet reads, without its
    simulation (nfl_dfs_sim.player_pool's `proj` is these numbers), at most LINES_MAX_S old."""
    import nfl_dfs_sim as D
    for key in (("nfl_sleeper", str(season), week), ("nfl_dst", str(season), week)):
        hit = D._cache.get(key)
        if hit and time.time() - hit[0] > LINES_MAX_S:
            D._cache.pop(key, None)
    games = D.weekly_games(str(season), week)
    if not games:
        return None, None
    out = {}
    for g in games.values():
        for pl in g.get("players") or []:
            out[pl["name"]] = {"pos": pl["pos"], "team": pl["team"], "proj": pl["proj_pts"]}
    for team, d in (D.dst_projections(str(season), week) or {}).items():
        for k in {d["nickname"], team}:
            out[k] = {"pos": "DST", "team": team, "proj": d["proj"]}
    hit = D._cache.get(("nfl_sleeper", str(season), week))
    return out, (hit[0] if hit else None)


def pool(dg):
    """(DraftKings' rows for the slate's players, what was read): enough to save a lineup. No projection and nobody let
    in yet."""
    raw, (status_ts, via) = _pool_rows(dg)
    rows, starts = [], []
    for p in raw:
        ts = nfl_dfs.iso_ts(p.get("starts"))
        if ts:
            starts.append((ts, str(p["starts"])))
        pos = _pos(p)
        if pos not in ("QB", "RB", "WR", "TE", "DST") or not p.get("salary"):
            continue
        st = (p.get("status") or "").upper()
        st = "" if st == "NONE" else st
        rows.append({"id": str(p.get("dk_id") or p["name"]), "name": p["name"], "pos": pos, "team": p.get("team") or "",
                     "opp": nfl_dfs._opp_of(p.get("team"), p.get("game")), "game": p.get("game") or "",
                     "salary": int(p["salary"]), "start_ts": ts, "status": st or None, "dk_status": st, "proj": None,
                     "out": f"DraftKings: {st or 'not available'}"
                     if st in nfl_dfs._OUT_STATUS or not p.get("available", True) else None,
                     "questionable": st in ("Q", "QUESTIONABLE"), "entry": False})
    return rows, {"status_ts": status_ts, "status_via": via, "first_ts": min(starts)[0] if starts else None,
                  "last_ts": max(starts)[0] if starts else None, "first": min(starts)[1] if starts else None,
                  "waves": sorted({t for t, _s in starts}),
                  "games": len({r["game"] for r in rows if r["game"]})}


def slate(dg, now=None):
    """(rows for swap(), what they were read from). Refused says why there are none."""
    import nfl_dfs_sim
    now = time.time() if now is None else now
    rows, read = pool(dg)
    pre, week = nfl_dfs.slate_season_type([], starts=read.pop("first"))
    if pre or week is None:
        raise Refused("this slate is not a regular-season week Vigil projects")
    have, lines_ts = lines(nfl_dfs_sim._season(), week)
    if not have:
        raise Refused("Sleeper's projections could not be read; try again in a minute")
    nidx, norm = nfl_dfs._norm_index(have)
    for r in rows:
        hit = nfl_dfs._pool_match(have, r["name"], r["pos"], r["team"], nidx, norm)
        if hit and hit.get("proj") is not None:
            r["proj"] = round(float(hit["proj"]), 2)
    try:
        import dfslog                       # the look-back correction in force, as on the sheet
        dfslog.adjust("nfl", [r for r in rows if r["proj"] is not None])
    except Exception as e:
        errlog.note("NFLSWAP-adjust", e)
    # the sheet's roster gate says who may come IN; his own players answer only for being out
    later = [r["start_ts"] for r in rows if r["start_ts"] and r["start_ts"] > now]
    secs = (min(later) - now) if later else None
    gate = "ok"
    can = [r for r in rows if r["proj"] and not r["out"]]
    try:
        kept, _dropped = nfl_dfs._apply_depth(can, False, secs)
        for r in kept:
            r["entry"] = True
        recs, _state = nfl_dfs._depth_source(secs)
        import nfl_adp
        for r in rows:
            if r["out"]:
                continue
            ok, why, _order, q = nfl_dfs._depth_verdict(r, recs, nfl_adp._norm)
            r["questionable"] = r["questionable"] or bool(q)
            if not ok and str(why).startswith(("listed ", "roster status")):
                r["out"] = f"Sleeper: {str(why).replace('listed ', '').replace('roster status ', '')}"
                r["entry"] = False
    except nfl_dfs.RosterUnavailable as e:
        # his lineup still needs an answer minutes before a kickoff: DraftKings' statuses and Sleeper's lines stand,
        # and the card says the depth chart was not read
        gate = str(e)[:200]
        for r in can:
            r["entry"] = True
    return rows, dict(read, lines_ts=lines_ts, week=week, gate=gate)


def resolve(lineup, rows):
    """The nine players of a lineup as pool rows in SLOTS order. `lineup`: [{slot, id or name, team}], in any order
    (the board's own slots, or the sheet's). Refused names whoever is not on the slate."""
    want = collections.defaultdict(list)
    for x in lineup or []:
        if isinstance(x, dict):
            want[str(x.get("slot") or "").upper()].append(x)
    if sorted(s for s, xs in want.items() for _ in xs) != sorted(SLOTS):
        raise Refused("an NFL Classic lineup is QB, 2 RB, 3 WR, TE, FLEX and DST")
    by_id = {r["id"]: r for r in rows}
    import nfl_adp
    by_name = collections.defaultdict(list)
    for r in rows:
        by_name[nfl_adp._norm(r["name"])].append(r)
    out = []
    for slot in SLOTS:
        x = want[slot].pop(0)
        r = by_id.get(str(x.get("id") or ""))
        if r is None:
            hits = [h for h in by_name.get(nfl_adp._norm(str(x.get("name") or "")), [])
                    if not x.get("team") or h["team"] == str(x["team"]).upper()]
            r = hits[0] if len(hits) == 1 else None
        if r is None:
            raise Refused(f"{str(x.get('name') or 'a player')[:40]} ({slot}) is not on this DraftKings slate")
        if not (r["pos"] == slot or (slot == "FLEX" and r["pos"] in ("RB", "WR", "TE"))):
            raise Refused(f"{r['name']} is a {r['pos']}, not a {slot}")
        out.append(r)
    if len({r["id"] for r in out}) != len(out):
        raise Refused("one player is in the lineup twice")
    return out


def answer(dg, lineup, now=None):
    """What the card shows for a saved lineup: each player's status, kickoff and projection now, who must go, what is
    better, and the replacements for every open slot."""
    now = time.time() if now is None else now
    rows, read = slate(dg, now)
    lu = resolve(lineup, rows)
    res = swap(lu, rows, now)
    res.update(read=read, now=now, inactives_s=INACTIVES_S)
    return res
