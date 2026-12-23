"""Guards for Late swap on NFL Classic lineups (nfl_lateswap, 2026-12-22; section LW).

The owner, after the NBA one: "Would this feature be useful in nfl for classic? ... Yes go for it we need it."

  LW1  the search is exact: on random slates it finds the brute force's best total for the open slots -- every
       combination of newcomers, the cap, the FLEX (never a new tight end), the defense rule, two games, and the stack's
       shape when asked
  LW2  the answer for a lineup: a player whose game has started keeps his slot; `fix` replaces the ones who are out and
       nobody else, holding the stack's shape whenever a legal lineup can; `better` leaves the quarterback and the men
       stacked with him alone, is the brute force's best over the rest and says when it is not worth a change; both are
       legal; before the first kickoff there is no `better`, and nobody ever leaves for being unprojected
  LW2b the clock: a big slate with most of the lineup out is still answered with his stack, in seconds; a search the
       clock stops is said to be unfinished, never that no legal lineup exists
  LW3  the replacements listed for a slot are legal lineups one tap away, best projection first; the FLEX hint trades
       places with the latest kickoff at the FLEX's own position, and only before the first kickoff
  LW4  what it reads: DraftKings' word is out (O, OUT, IR, D, a disabled row) or Questionable, Sleeper's word too, a
       player Sleeper does not know is not called out; the projections are the lineup sheet's own numbers; both reads are
       taken again once they are old, and not before; with no trustworthy depth chart it still answers and says so; a
       showdown, an unread pool and an unknown week are refused in words; a lineup resolves by id or by name and club,
       and whoever is not on the slate is named
  LW5  the routes: the answer reads only; a saved lineup is checked against DraftKings' pool; the automation token never
       reads or writes the saved ones; bad requests are answered in words
  LWU  the real page at 412 px, the app's own routes: ☆ Save on the sheet's and the board's lineups (never on a
       showdown's), the list there after a reload, one tap back to the lineup with its statuses and what late swap would
       do beside the button, a replacement taken, another player picked for a spot, the change saved over its own copy
       and deleted; nothing wider than the screen, no script error

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_nfl_lateswap.py      # exits 1 on any failed check
"""
import collections
import datetime
import itertools
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

T0 = 1798221600.0              # Christmas 2026, 11:00 MT; the other games 3.5 and 7.25 hours on
_KO = (T0, T0 + 12600, T0 + 26100)


def _slate(rng, games=3, wr=3, rb=2):
    """A slate of `games` games, every club's QB, backs, receivers, tight ends and defense, priced near their worth."""
    rows = []
    for g in range(games):
        a, h = f"A{g}", f"H{g}"
        for team, opp in ((a, h), (h, a)):
            for pos, n in (("QB", 1), ("RB", rb), ("WR", wr), ("TE", 2), ("DST", 1)):
                for k in range(n):
                    lo, hi = {"QB": (13, 24), "RB": (6, 18), "WR": (5, 20), "TE": (3, 12), "DST": (4, 9)}[pos]
                    proj = round(rng.uniform(lo, hi) * (0.75 if k else 1.0), 2)
                    rows.append({"id": f"{team}{pos}{k}", "name": f"{team} {pos}{k}", "pos": pos, "team": team, "opp": opp,
                                 "game": f"{a} @ {h}", "salary": 100 * max(20, int(proj * 3.4 + rng.uniform(4, 22))),
                                 "start_ts": _KO[g], "proj": proj, "status": None, "out": None, "entry": True})
    return rows


def _legal(lu, L, now=None, start=None):
    """DraftKings' rules and ours on nine rows in slot order (written apart from the module)."""
    pos_ok = all((p["pos"] in ("RB", "WR", "TE")) if s == "FLEX" else p["pos"] == s for s, p in zip(L.SLOTS, lu))
    return (len(lu) == 9 and pos_ok and len({p["id"] for p in lu}) == 9 and sum(p["salary"] for p in lu) <= 50000
            and len({p["game"] for p in lu}) >= 2)


def _faces(lu):
    d = next(p for p in lu if p["pos"] == "DST")
    return sum(p["pos"] != "DST" and p["team"] == d["opp"] for p in lu)


def _entered(rng, rows, L):
    """A legal lineup as he might have entered it: a quarterback, one or two of his receivers, often one of theirs."""
    for _ in range(4000):
        qb = rng.choice([p for p in rows if p["pos"] == "QB"])
        mates = [p for p in rows if p["team"] == qb["team"] and p["pos"] in ("WR", "TE")]
        opps = [p for p in rows if p["team"] == qb["opp"] and p["pos"] in ("WR", "TE")]
        core = rng.sample(mates, rng.choice((0, 1, 2, 2))) + (rng.sample(opps, 1) if rng.random() < 0.6 else [])
        take = {"WR": [p for p in core if p["pos"] == "WR"], "TE": [p for p in core if p["pos"] == "TE"], "RB": []}
        fx = rng.choice(("RB", "WR", "RB", "WR", "RB", "WR", "TE"))
        want = {"RB": 2 + (fx == "RB"), "WR": 3 + (fx == "WR"), "TE": 1 + (fx == "TE")}
        if any(len(take[k]) > want[k] for k in want):
            continue
        used = {p["id"] for p in core} | {qb["id"]}
        for k in want:
            more = [p for p in rows if p["pos"] == k and p["id"] not in used]
            take[k] += rng.sample(more, want[k] - len(take[k]))
        d = rng.choice([p for p in rows if p["pos"] == "DST"])
        for k in take:
            rng.shuffle(take[k])
        lu = [qb] + take["RB"][:2] + take["WR"][:3] + take["TE"][:1] + (take["RB"][2:] or take["WR"][3:] or take["TE"][1:]) + [d]
        if _legal(lu, L) and not _faces(lu):
            return lu
    raise RuntimeError("no lineup")


def _brute(L, slots, budget, cands, keep, held, stack=0, bring=0):
    """The best total over the open slots, every combination tried: newcomers and his own open men by position counts."""
    need = collections.Counter(s for _i, s in slots if s != "FLEX")
    best = None
    fixed = list(keep) + list(held)
    kept = collections.Counter(p["pos"] for p in keep)
    for fx in (("RB", "WR", "TE") if any(s == "FLEX" for _i, s in slots) else (None,)):
        cnt = need + collections.Counter([fx] if fx else [])
        free = {k: cnt[k] - kept[k] for k in ("QB", "RB", "WR", "TE", "DST")}
        if min(free.values()) < 0:
            continue
        by = {k: [p for p in cands if p["pos"] == k and p["id"] not in {q["id"] for q in fixed}] for k in free}
        for combo in itertools.product(*[itertools.combinations(by[k], free[k]) for k in free]):
            new = [p for c in combo for p in c]
            allp = fixed + new
            if fx == "TE" and not any(p["pos"] == "TE" and p.get("at") == 7 for p in list(keep) + new):
                continue
            if sum(p["salary"] for p in keep) + sum(p["salary"] for p in new) > budget:
                continue
            if len({p["game"] for p in allp}) < 2:
                continue
            d = next(p for p in allp if p["pos"] == "DST")
            if any(p["pos"] != "DST" and p["team"] == d["opp"] and not (p.get("own") and d.get("own")) for p in allp):
                continue
            q = next(p for p in allp if p["pos"] == "QB")
            if sum(p["pos"] in ("WR", "TE") and p["team"] == q["team"] for p in allp) < stack:
                continue
            if sum(p["pos"] in ("WR", "TE") and p["team"] == q["opp"] for p in allp) < bring:
                continue
            v = sum(p["proj"] for p in keep) + sum(p["proj"] for p in new)
            if best is None or v > best:
                best = v
    return best


def _solver_checks(ck):
    import nfl_lateswap as L
    rng = random.Random(2612)
    bad, n, shaped, none, te7 = [], 0, 0, 0, 0
    for case in range(260):
        rows = _slate(rng, wr=2 if case % 3 else 3)
        lu = [dict(p, own=True, at=i) for i, p in enumerate(_entered(rng, rows, L))]
        now = _KO[rng.choice((0, 1, 1))] + 60
        held = [p for p in lu if p["start_ts"] <= now]
        opened = [p for p in lu if p["start_ts"] > now]
        if len(opened) > 6 or not opened:
            continue
        slots = [(i, L.SLOTS[i]) for i in range(9) if lu[i]["start_ts"] > now]
        keep = [p for p in opened if rng.random() < 0.45]
        cands = [dict(p, own=False, at=None) for p in rows if p["start_ts"] > now and p["id"] not in {x["id"] for x in lu}]
        if rng.random() < 0.5:
            cands += [p for p in opened if p not in keep]
        s, b = (rng.choice((0, 0, 1, 2)), rng.choice((0, 0, 1)))
        # a tight cap makes the money bind
        budget = 50000 - sum(p["salary"] for p in held) - rng.choice((0, 0, 1500, 4000))
        te7 += any(p["pos"] == "TE" and p["at"] == 7 for p in opened)
        got, v, proven = L.solve(slots, budget, cands, keep=keep, held=held, stack=s, bring=b)
        want = _brute(L, slots, budget, cands, keep, held, s, b)
        n += 1
        shaped += bool(s or b)
        none += want is None
        if (want is None) != (v is None) or (want is not None and abs(v - want) > 1e-6) or not proven:
            bad.append((case, v, want, proven))
            continue
        if got is not None:
            seat = L.assign(slots, got)
            full = [seat[i] if i in seat else lu[i] for i in range(9)] if seat else None
            if full is None or not _legal(full, L) or not {p["id"] for p in keep} <= {p["id"] for p in got}:
                bad.append((case, "illegal"))
    # DraftKings' two games: eight locked from one, so the spot left goes to the lesser receiver of the other
    one = [p for p in _slate(random.Random(3), games=2) if p["game"] == "A0 @ H0"]
    other = dict(next(p for p in _slate(random.Random(3), games=2) if p["id"] == "A1WR0"), proj=4.0, salary=3000, own=False, at=None)
    pick = {k: [p for p in one if p["pos"] == k] for k in ("QB", "RB", "WR", "TE", "DST")}
    held = [dict(p, own=True) for p in pick["QB"][:1] + pick["RB"][:3] + pick["WR"][:2] + pick["TE"][:1] + pick["DST"][:1]]
    star = dict(pick["WR"][2], proj=30.0, salary=3000, own=False, at=None, team=held[0]["team"], opp=held[0]["opp"])
    held[-1] = dict(held[-1], team=held[0]["team"], opp=held[0]["opp"])
    got, v, _p = L.solve([(5, "WR")], 9000, [star, other], held=held)
    alone, _v, _p = L.solve([(5, "WR")], 9000, [star], held=held)
    if not got or got[0]["id"] != other["id"] or v != 4.0 or alone is not None:
        bad.append(("one game", got, v, alone))
    # his own tight end holds the FLEX: one new tight end may take the other spot, never both
    base = _slate(random.Random(4), games=2)
    te = [dict(p, own=False, at=None, salary=3000) for p in base if p["pos"] == "TE"][:3]
    his, first, second = dict(te[0], own=True, at=7, proj=2.0), dict(te[1], proj=12.0), dict(te[2], proj=11.0)
    seven = [dict(p, own=True) for k, n in (("QB", 1), ("RB", 2), ("WR", 3), ("DST", 1)) for p in [x for x in base if x["pos"] == k][:n]]
    seven[-1], seven[1] = dict(seven[-1], opp="nobody"), dict(seven[1], game="A1 @ H1")          # two games
    for keep, cands in (([], [his, first, second]), ([his], [first, second])):
        got, v, _p = L.solve([(6, "TE"), (7, "FLEX")], 9000, cands, keep=keep, held=seven)
        seat = L.assign([(6, "TE"), (7, "FLEX")], got) if got else None
        if v != 14.0 or not seat or seat[6]["id"] != first["id"] or seat[7]["id"] != his["id"]:
            bad.append(("his tight end in the FLEX", v, seat))
    ck("LW1 the late-swap search is exact: on random three-game slates, part played, with players kept, money tight and "
       "the stack's shape asked for, its total is the brute force's over every combination of newcomers (cap, FLEX "
       "without a new tight end, defense rule, two games), it finds nothing exactly when the brute force does, and its "
       "answer seats in legal slots; a tight end he plays in the FLEX may stay there, a new one never sits there",
       not bad and n >= 150 and shaped >= 60 and none >= 3 and te7 >= 10, str((bad[:4], n, shaped, none, te7)))


def _clock_checks(ck):
    import nfl_lateswap as L
    rng = random.Random(8)
    big = []
    for g in range(5):
        for r in _slate(rng, games=3):
            big.append(dict(r, id=f"{g}{r['id']}", name=f"{g} {r['name']}", team=f"{g}{r['team']}", opp=f"{g}{r['opp']}",
                            game=f"{g}{r['game']}", start_ts=T0 if (g, r["game"]) == (0, "A0 @ H0") else T0 + 3 * 86400))
    # six of nine out of a fifteen-game slate: the shape he entered is found, not given up on
    slow, lost, n = 0.0, [], 0
    for case in range(12):
        lu = _entered(rng, big, L)
        open_ = [p["id"] for p in lu if p["start_ts"] > T0]
        out = set(rng.sample(open_, min(6, len(open_))))
        rows = [dict(p, out="O", entry=False) if p["id"] in out else p for p in big]
        by = {p["id"]: p for p in rows}
        t = time.time()
        a = L.swap([by[p["id"]] for p in lu], rows, T0 + 60)
        slow = max(slow, time.time() - t)
        n += 1
        if a["fix"].get("none") or not a["fix"]["proven"] or a["fix"]["stack"][0] < a["stack"][0] or a["fix"]["stack"][1] < a["stack"][1]:
            lost.append((case, a["stack"], a["fix"].get("stack"), a["fix"]["proven"]))
    # a search the clock stops says so: it is never "no legal lineup"
    lu = _entered(rng, big, L)
    while sum(L.shape(lu)) < 2 or not any(p["start_ts"] > T0 for p in lu):
        lu = _entered(rng, big, L)
    rows = [dict(p, out="O", entry=False) if p["id"] in {x["id"] for x in lu if x["start_ts"] > T0} else p for p in big]
    by = {p["id"]: p for p in rows}
    real, calls = L.solve, []

    def stopped(*a, **k):
        calls.append(k["time_s"])
        time.sleep(0.02)
        return None, None, False
    L.solve = stopped
    try:
        a = L.swap([by[p["id"]] for p in lu], rows, T0 + 60, time_s=0.1)
    finally:
        L.solve = real
    said = a["fix"] == {"none": True, "proven": False} and len(calls) >= 3 and all(a_ > b_ for a_, b_ in zip(calls, calls[1:3]))
    ck("LW2b the clock: with six of nine players out on a fifteen-game slate the replacement still holds the stack he "
       "entered, proven, in seconds; one clock runs for the whole answer, and a search it stops is said to be unfinished, "
       "never that no legal lineup exists", not lost and n == 12 and slow < 4.0 and said, str((lost, round(slow, 2), a["fix"], calls)))


def _seats(slots, players):
    """Can the open slots hold these men? By counting (written apart from L.assign's search): every position has its own
    slots' worth, and with the FLEX open one back or receiver over -- or the tight end he already plays there."""
    need = collections.Counter(s for _i, s in slots if s != "FLEX")
    over = collections.Counter(p["pos"] for p in players)
    over.subtract(need)
    if min(over.values(), default=0) < 0:
        return False
    extra = [k for k, v in over.items() if v]
    if not any(s == "FLEX" for _i, s in slots):
        return not extra
    return len(extra) == 1 and over[extra[0]] == 1 and (extra[0] in ("RB", "WR") or (
        extra[0] == "TE" and any(p["pos"] == "TE" and p.get("at") == 7 for p in players)))


def _answer_checks(ck):
    import nfl_lateswap as L
    rng = random.Random(77)
    bad, seen = [], collections.Counter()
    for case in range(240):
        rows = _slate(rng, wr=2 if case % 3 else 3)
        lu = _entered(rng, rows, L)
        now = rng.choice((T0 - 7200, _KO[0] + 60, _KO[0] + 60, _KO[1] + 60, _KO[1] + 60))
        gone = {p["id"] for p in lu if rng.random() < 0.14}
        blank = {p["id"] for p in lu if p["id"] not in gone and rng.random() < 0.04}
        # and the depth gate keeps some of the others out, whatever they are projected for
        deep = {p["id"] for p in rows if p["id"] not in {x["id"] for x in lu} and rng.random() < 0.15}
        rows = [dict(p, out="DraftKings: O", entry=False) if p["id"] in gone else dict(p, proj=None, entry=False)
                if p["id"] in blank else dict(p, entry=False, proj=p["proj"] + 9) if p["id"] in deep else p for p in rows]
        by = {p["id"]: p for p in rows}
        lu = [by[p["id"]] for p in lu]
        a = L.swap(lu, rows, now)
        mine = [dict(p, own=True, at=i, proj=p["proj"] or 0.0) for i, p in enumerate(lu)]
        held = [p for p in mine if p["start_ts"] <= now]
        opened = [p for p in mine if p["start_ts"] > now]
        if sum(bool(p["out"]) for p in opened) > (2 if now < _KO[1] else 3):
            continue                                       # more than that and the brute force takes minutes
        slots = [(i, L.SLOTS[i]) for i in range(9) if lu[i]["start_ts"] > now]
        new = [dict(p, own=False, at=None) for p in rows if p["start_ts"] > now and p["id"] not in {x["id"] for x in lu}
               and p["id"] not in deep]
        budget = 50000 - sum(p["salary"] for p in held)
        outs, fine = [p for p in opened if p["out"]], [p for p in opened if not p["out"]]
        S, B = L.shape(mine)
        say = lambda *x: bad.append((case,) + x)             # noqa: E731
        if (a["locked"], a["open"], a["out"]) != (len(held), len(opened), [p["name"] for p in outs]) \
                or [r["locked"] for r in a["rows"]] != [p["start_ts"] <= now for p in mine]:
            say("who is locked, who is out")
        base = mine
        if not outs:
            seen["nobody out"] += 1
            if a["fix"] is not None:
                say("a fix nobody needed")
        else:
            want = shape = None
            for s, b in sorted(((s, b) for s in range(S + 1) for b in range(B + 1)), key=lambda x: (-(x[0] + x[1]), -x[0])):
                want = _brute(L, slots, budget, new, fine, held, s, b)
                if want is not None:
                    shape = (s, b)
                    break
            if want is None:
                seen["no legal fix"] += 1
                if a["fix"] != {"none": True, "proven": True}:
                    say("a fix the rules do not allow", a["fix"])
                continue
            fx = [by[i] for i in a["fix"]["ids"]]
            seen["fixed"] += 1
            seen["shape held"] += shape == (S, B)
            v = sum((p["proj"] or 0.0) for p in fx if p["start_ts"] > now)
            if abs(v - want) > 1e-6 or not _legal(fx, L) or L.shape(fx)[0] < shape[0] or L.shape(fx)[1] < shape[1]:
                say("the fix is not the best legal one", v, want, shape)
            if any(fx[i]["id"] != mine[i]["id"] for i in range(9) if mine[i]["start_ts"] <= now):
                say("a locked player moved")
            if not {p["id"] for p in fine} <= {p["id"] for p in fx} or {p["id"] for p in outs} & {p["id"] for p in fx}:
                say("the fix touched someone who is playing")
            if [(c["out"], c["in"]) for c in a["fix"]["changes"]] != [(mine[i]["name"], fx[i]["name"]) for i in range(9)
                                                                    if mine[i]["id"] != fx[i]["id"]]:
                say("the changes named are not the changes made")
            at = {p["id"]: p for p in mine}
            base = [dict(p, own=p["id"] in at, at=at[p["id"]]["at"] if p["id"] in at else None, proj=p["proj"] or 0.0) for p in fx]
        bt = a["better"]
        if not held or not opened:
            seen["before the first kickoff" if not held else "all played"] += 1
            if bt is not None:
                say("a better lineup before anything is locked")
            continue
        cur = [p for p in base if p["start_ts"] > now]
        q = next(p for p in base if p["pos"] == "QB")
        stacked = L.shape(base)[0] > 0
        stay = [p for p in cur if by[p["id"]]["proj"] is None or (stacked and (p["pos"] == "QB" or (
            p["pos"] in ("WR", "TE") and p["team"] in (q["team"], q["opp"]))))]
        ids = {p["id"] for p in stay} | {p["id"] for p in cur}
        pool = [p for p in cur if p["id"] not in {x["id"] for x in stay}] + [p for p in new if p["id"] not in ids]
        if len(cur) - len(stay) > (3 if now < _KO[1] else 5):
            continue
        want = _brute(L, slots, budget, pool, stay, held)
        now_v = sum(p["proj"] for p in cur)
        if bt is None:
            say("no answer", want)
        elif bt.get("none"):
            seen["nothing better"] += 1
            if want is not None and want > now_v + 0.0051:
                say("a better lineup missed", want, now_v)
        else:
            seen["better"] += 1
            seen["not worth it"] += not bt["worth"]
            aft = [by[i] for i in bt["ids"]]
            v = sum((p["proj"] or 0.0) for p in aft if p["start_ts"] > now)
            if abs(v - want) > 1e-6 or not _legal(aft, L) or abs(bt["gain"] - (want - now_v)) > 0.011 \
                    or bt["worth"] != (bt["gain"] >= L.WORTH_PTS):
                say("better is not the best", v, want, bt["gain"], now_v)
            if any(aft[i]["id"] != mine[i]["id"] for i in range(9) if mine[i]["start_ts"] <= now) \
                    or not {p["id"] for p in stay} <= {p["id"] for p in aft}:
                say("better moved a locked player, the quarterback, his stack or an unprojected man")
    enough = all(seen[k] >= n for k, n in (("nobody out", 60), ("fixed", 60), ("shape held", 40), ("better", 60),
                                           ("not worth it", 3), ("before the first kickoff", 30), ("no legal fix", 1)))
    ck("LW2 the answer for a lineup: whoever's game has started keeps his slot; `fix` replaces exactly the players who are "
       "out, is the brute force's best among the lineups that keep the stack's shape (the nearest shape when none can), "
       "and moves nobody who is playing; `better` leaves the quarterback, the men stacked with him and anyone without a "
       "projection alone, is the brute force's best over the rest, and is marked not worth it under a point; before the "
       "first kickoff there is no `better`; every one is legal, brings in nobody our depth gate keeps out, and names "
       "exactly the changes it makes",
       not bad and enough, str((bad[:4], dict(seen))))


def _option_checks(ck):
    import nfl_lateswap as L
    rng = random.Random(5)
    bad, n, hints = [], 0, 0
    for case in range(70):
        rows = _slate(rng, wr=2)
        lu = _entered(rng, rows, L)
        now = rng.choice((T0 - 3600, _KO[0] + 60, _KO[1] + 60))
        shut = {p["id"] for p in rows if p["id"] not in {x["id"] for x in lu} and rng.random() < 0.15}
        rows = [dict(p, entry=False) if p["id"] in shut else p for p in rows]
        by = {p["id"]: p for p in rows}
        a = L.swap(lu, rows, now)
        mine = [dict(p, at=i) for i, p in enumerate(lu)]
        slots = [(i, L.SLOTS[i]) for i in range(9) if lu[i]["start_ts"] > now]
        q = next(p for p in lu if p["pos"] == "QB")
        for i, r in enumerate(a["rows"]):
            if r["locked"]:
                if "options" in r:
                    bad.append((case, i, "options for a locked slot"))
                continue
            rest = [p for p in mine if p["at"] != i]
            free = [p for p in rest if p["start_ts"] > now]
            want = []
            for c in rows:
                if c["start_ts"] <= now or c["id"] in {p["id"] for p in lu}:
                    continue
                full = rest + [c]
                if not _seats(slots, free + [c]) or sum(p["salary"] for p in full) > 50000 \
                        or len({p["game"] for p in full}) < 2 or _faces(full):
                    continue
                want.append(c)
            want.sort(key=lambda c: (-c["proj"], c["salary"], c["id"]))
            got = r["options"]
            n += len(got)
            if [o["id"] for o in got] != [c["id"] for c in want[:L.OPTIONS]]:
                bad.append((case, i, "options", [o["id"] for o in got][:3], [c["id"] for c in want][:3]))
            for o in got:
                full = [by[x if x is not None else o["id"]] for x in r["plans"][o["pos"]]]
                if not _legal(full, L) or {p["id"] for p in full} != {p["id"] for p in rest} | {o["id"]} or \
                        any(full[k]["id"] != lu[k]["id"] for k in range(9) if lu[k]["start_ts"] <= now) or \
                        o["stack"] != (o["pos"] in ("WR", "TE") and o["team"] in (q["team"], q["opp"])) or \
                        o["deep"] != (o["id"] in shut):
                    bad.append((case, i, "an option's own lineup"))
        same = [p for p in mine if p["pos"] == mine[7]["pos"]]
        late = max(p["start_ts"] for p in same)
        due = now < T0 and late > mine[7]["start_ts"]
        h = a["arrange"]
        hints += bool(h)
        if bool(h) != due or (h and (by[h["ids"][7]]["start_ts"] != late or sorted(h["ids"]) != sorted(p["id"] for p in lu)
                                     or len(h["changes"]) != 2 or not _legal([by[x] for x in h["ids"]], L))):
            bad.append((case, "the FLEX hint", h))
    ck("LW3 the replacements listed for an open slot are exactly the newcomers a legal lineup can take there (through the "
       "FLEX where that seats everybody), best projection first, each with its own legal nine, marked when he plays with "
       "or against the quarterback and when our depth gate would keep him out; a locked slot lists none; before the first kickoff the FLEX hint trades places "
       "with the latest kickoff at its own position, and after it there is none", not bad and n >= 900 and hints >= 5,
       str((bad[:4], n, hints)))


_FIRST = ("Al", "Ben", "Cal", "Dan", "Eli", "Fox", "Gus", "Hal", "Ike", "Jed")
_LAST = {"QB": "Quinn", "RB": "Barnes", "WR": "Wideman", "TE": "Tate", "DST": "Defense"}


class _Slate(object):
    """A three-game Classic slate through the module's own readers: DraftKings' pool, Sleeper's lines and depth charts
    are canned; the clock is real (game one started an hour ago, two starts in 100 minutes, three in five hours)."""

    def __init__(self, start=(-3600, 6000, 18000)):
        import nfl_dfs
        import nfl_dfs_sim
        import nfl_lateswap as L
        self.L, self.D, self.S = L, nfl_dfs, nfl_dfs_sim
        now = time.time()
        rng = random.Random(9)
        self.rows, self.recs, self.week = [], {}, {}
        self.reads = collections.Counter()
        self.dg = 990000 + abs(int(start[0])) % 1000
        for g, r in enumerate(_slate(rng)):
            game = int(r["team"][1])
            n = self.nm(r["id"], r["pos"])
            if r["pos"] == "DST":
                n = r["team"] + "ers"
            when = datetime.datetime.fromtimestamp(now + start[game], datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")
            self.rows.append({"name": n, "salary": r["salary"], "position": r["pos"], "roster_pos": r["pos"], "game": r["game"],
                              "starts": when, "team": r["team"], "avg_ppg": "9", "status": "NONE", "dk_id": 5000 + g,
                              "cpt_salary": None, "available": True, "_id": r["id"], "_proj": r["proj"], "_opp": r["opp"]})
            if r["pos"] != "DST":
                self.recs[self.key(n)] = {"status": "Active", "active": True, "injury": None, "depth": 1 + int(r["id"][-1])}
        self.by = {r["_id"]: r for r in self.rows}

    @staticmethod
    def nm(ident, pos):
        k = sum(ord(c) * (i + 3) for i, c in enumerate(ident)) % 10
        return f"{_FIRST[k]} {_LAST[pos]}{ident[:2]}{ident[-1]}"

    @staticmethod
    def key(n):
        import nfl_adp
        return nfl_adp._norm(n)

    def games(self):
        out = {}
        for r in self.rows:
            if r["position"] == "DST" or r["_proj"] is None:
                continue
            g = out.setdefault(r["game"], {"players": [], "teams": r["game"].split(" @ "), "label": r["game"]})
            p = r["_proj"]
            means = {"pass_yd": 18.0 * p if r["position"] == "QB" else 0.0, "pass_td": 1.5 if r["position"] == "QB" else 0.0,
                     "int": 0.6 if r["position"] == "QB" else 0.0, "rush_yd": 4.0 * p if r["position"] == "RB" else 0.0,
                     "rush_td": 0.3, "rec": 0.4 * p if r["position"] in ("WR", "TE") else 0.5,
                     "rec_yd": 5.0 * p if r["position"] in ("WR", "TE") else 5.0, "rec_td": 0.3, "fum": 0.0, "pass_att": 30.0,
                     "pass_cmp": 20.0, "rec_tgt": 6.0, "rush_att": 10.0}
            g["players"].append({"name": r["name"], "pos": r["position"], "team": r["team"], "opp": r["_opp"], "means": means,
                                 "proj_pts": p})
        return out

    def dst(self):
        return {r["team"]: {"nickname": r["name"], "proj": r["_proj"]} for r in self.rows if r["position"] == "DST"}

    def __enter__(self):
        import dk
        import dfslog
        import racing
        import clock
        self.dk, self.rc, self.lb = dk, racing, dfslog
        self.keep = (dk._get, self.S.weekly_games, self.S.dst_projections, self.D._depth_source, dfslog.corrections,
                     self.S.kicker_projections)
        self.cache = dict(self.S._cache)
        self.gate = None
        self.relayed = 0

        def get(url, timeout=25, meta=None):
            self.reads["dk"] += 1
            if meta is not None:
                meta.update(source="pc-relay" if self.relayed else "draftkings", age_s=float(self.relayed))
            rows = [{"displayName": r["name"], "salary": r["salary"], "position": r["position"], "status": r["status"],
                     "teamAbbreviation": r["team"], "playerDkId": r["dk_id"], "isDisabled": not r["available"],
                     "competition": {"name": r["game"], "startTime": r["starts"]}} for r in self.rows]
            if self.rows and self.rows[0].get("cpt_salary"):
                rows = [dict(x, salary=int(1.5 * x["salary"])) for x in rows] + rows
            return {"draftables": rows}
        dk._get = get

        def cached(name, make):
            def f(season, week):
                def build():
                    self.reads[name] += 1
                    return make()
                return self.S._cached((name, season, week), 3600, build)
            return f
        self.S.weekly_games = cached("nfl_sleeper", self.games)
        self.S.dst_projections = cached("nfl_dst", self.dst)
        self.S.kicker_projections = lambda s, w: {}

        def depth(seconds_to_lock=None):
            if self.gate:
                return None, {"source": "unavailable", "error": self.gate, "fetched_utc": None}
            return self.recs, {"source": "test", "error": None, "fetched_utc": "now"}
        self.D._depth_source = depth
        dfslog.corrections = lambda sport: {}
        # the week this slate is in, whatever day the guard runs (an August run has no regular-season week)
        self.sst = self.D.slate_season_type
        self.D.slate_season_type = lambda rows, starts=None: (False, 16)
        self.clock = clock
        self.fresh()
        return self

    def fresh(self):
        self.rc._form_cache.pop(("dk_players", self.dg), None)
        for k in list(self.S._cache):
            if k[0] in ("nfl_sleeper", "nfl_dst"):
                self.S._cache.pop(k, None)

    def __exit__(self, *a):
        (self.dk._get, self.S.weekly_games, self.S.dst_projections, self.D._depth_source, self.lb.corrections,
         self.S.kicker_projections) = self.keep
        self.D.slate_season_type = self.sst
        self.fresh()
        self.S._cache.clear()
        self.S._cache.update(self.cache)

    def lineup(self, ids):
        return [{"slot": s, "name": self.by[i]["name"], "team": self.by[i]["team"]} for s, i in zip(self.L.SLOTS, ids)]


# game one's quarterback with a receiver, both locked; the rest from the games still to come
_NINE = ("A0QB0", "A1RB0", "H2RB1", "A0WR0", "H1WR1", "A2WR1", "H1TE1", "H2WR2", "A2DST0")


def _err(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError as e:
        return str(e)
    return None


def _read_checks(ck):
    import nfl_lateswap as L
    with _Slate() as E:
        E.by["A1RB0"]["status"] = "O"
        E.by["H1WR0"]["status"] = "Q"
        E.by["A2WR0"]["status"] = "D"
        E.by["H2WR0"]["available"] = False
        E.recs[E.key(E.by["H1TE0"]["name"])]["injury"] = "Out"
        E.recs[E.key(E.by["A1WR1"]["name"])]["injury"] = "Questionable"
        E.recs[E.key(E.by["A2TE0"]["name"])]["status"] = "Injured Reserve"
        del E.recs[E.key(E.by["H2TE0"]["name"])]                      # a name Sleeper spells another way
        E.by["A1TE1"]["_proj"] = None
        rows, read = L.slate(E.dg)
        r = {x["name"]: x for x in rows}
        g = lambda i: r[E.by[i]["name"]]                             # noqa: E731
        words = [g("A1RB0")["out"], g("A2WR0")["out"], g("H2WR0")["out"], g("H1TE0")["out"], g("A2TE0")["out"]]
        status = (words == ["DraftKings: O", "DraftKings: D", "DraftKings: not available", "Sleeper: Out", "Sleeper: Injured Reserve"]
                  and not any(g(i)["entry"] for i in ("A1RB0", "A2WR0", "H2WR0", "H1TE0", "A2TE0", "H2TE0", "A1TE1"))
                  and g("H1WR0")["questionable"] and g("A1WR1")["questionable"] and not g("H1WR1")["questionable"]
                  and g("H2TE0")["out"] is None and g("A1TE1")["out"] is None and g("A1TE1")["proj"] is None
                  and g("H1WR0")["status"] == "Q" and g("H1WR1")["status"] is None and read["gate"] == "ok" and read["games"] == 3
                  and g("A0RB0")["opp"] == "H0" and abs(read["first_ts"] - (time.time() - 3600)) < 120)
        # the lineup sheet's own numbers, off its own function
        pool = E.S.player_pool(16, n=40)
        nidx, norm = E.D._norm_index(pool)
        same = [(x["name"], x["proj"], (E.D._pool_match(pool, x["name"], x["pos"], x["team"], nidx, norm) or {}).get("proj"))
                for x in rows]
        sheet = all((a is None and b is None) or abs((a or 0) - (b or 0)) < 1e-9 for _n, a, b in same) \
            and sum(b is not None for _n, _a, b in same) > 40
        # read again when old, and only then
        n0 = dict(E.reads)
        L.slate(E.dg)
        calm = dict(E.reads) == n0
        k = ("dk_players", E.dg)
        E.rc._form_cache[k] = (time.time() - 125,) + tuple(E.rc._form_cache[k][1:])        # two minutes, and ten
        season = str(E.S._season())
        for name in ("nfl_sleeper", "nfl_dst"):
            v = E.S._cache[(name, season, 16)]
            E.S._cache[(name, season, 16)] = (time.time() - 605,) + tuple(v[1:])
        E.by["A1WR0"]["status"] = "O"
        rows2, read2 = L.slate(E.dg)
        again = ({x: E.reads[x] - n0.get(x, 0) for x in ("dk", "nfl_sleeper", "nfl_dst")} == {"dk": 1, "nfl_sleeper": 1, "nfl_dst": 1}
                 and next(x for x in rows2 if x["name"] == E.by["A1WR0"]["name"])["out"] == "DraftKings: O"
                 and read2["status_ts"] > read["status_ts"] and read2["lines_ts"] > read["lines_ts"])
        # DraftKings refused the site and the PC's copy of twenty minutes ago stands in: it is dated by itself
        E.rc._form_cache.pop(k, None)
        E.relayed = 1200
        _r, relay = L.slate(E.dg)
        aged = (read2["status_via"] == "draftkings" and abs(read2["status_ts"] - time.time()) < 60
                and relay["status_via"] == "pc-relay" and abs(relay["status_ts"] - (time.time() - 1200)) < 60)
        E.relayed = 0
        E.fresh()
        E.gate = "Sleeper is down"
        rows3, read3 = L.slate(E.dg)
        blind = (read3["gate"] != "ok" and any(x["entry"] for x in rows3)
                 and not any(x["entry"] for x in rows3 if x["out"] or not x["proj"]))
        E.gate = None
        # a lineup by id or by name and club, in any order; whoever is not there is named
        lu = E.lineup(_NINE)
        nine = L.resolve(list(reversed(lu)), rows2)
        by_id = L.resolve([{"slot": s, "id": p["id"], "name": "misspelt"} for s, p in zip(L.SLOTS, nine)], rows2)
        res = ([p["name"] for p in nine if p["pos"] not in ("RB", "WR")] == [x["name"] for x in lu if x["slot"] in ("QB", "TE", "DST")]
               and {p["name"] for p in nine} == {x["name"] for x in lu} and by_id == nine)
        ghost = [dict(x, name="Zed Nobody") if x["slot"] == "TE" else x for x in lu]
        twice = [dict(x, name=lu[1]["name"], team=lu[1]["team"]) if i == 2 else x for i, x in enumerate(lu)]
        wrong = [dict(x, name=lu[1]["name"], team=lu[1]["team"]) if x["slot"] == "TE" else x for x in lu]
        said = [_err(L.resolve, ghost, rows2), _err(L.resolve, twice, rows2), _err(L.resolve, wrong, rows2), _err(L.resolve, lu[:8], rows2)]
        named = ("Zed Nobody" in (said[0] or "") and "twice" in (said[1] or "") and "not a TE" in (said[2] or "") and "QB, 2 RB" in (said[3] or ""))
        # refusals, in words
        E.fresh()
        E.rows[0]["cpt_salary"] = 1
        sd = _err(L.slate, E.dg)
        E.rows[0]["cpt_salary"] = None
        E.fresh()
        keep, E.rows = E.rows, []
        empty = _err(L.slate, E.dg)
        E.rows = keep
        E.fresh()
        E.D.slate_season_type = lambda rows, starts=None: (True, None)
        aug = _err(L.slate, E.dg)
        refused = "Showdown" in (sd or "") and "did not return" in (empty or "") and "regular-season" in (aug or "")
    ok = [status, sheet, calm, again, aged, blind, res, named, refused]
    ck("LW4 what it reads: DraftKings' O and Doubtful, a disabled row, and Sleeper's Out and Injured Reserve are out with "
       "whose word it is, either one's Questionable is flagged, and a man Sleeper does not know, or has no projection for, "
       "is not called out and does not come in; every projection is the lineup sheet's own (player_pool's, run here); the "
       "statuses and the lines are read again once old and not before, and a copy the PC relayed is dated by its arrival, "
       "never by the tap; with no trustworthy depth chart it still answers and "
       "says so; a showdown, an unread pool and a slate outside the regular season are refused in words; a lineup resolves "
       "by id or by name and club in any order, and a stranger, a repeat or a man in the wrong slot is named",
       all(ok), str((ok, words, said, (sd, empty, aug), [x for x in same if (x[1] or 0) != (x[2] or 0)][:4])))


def _route_checks(ck):
    import app as A
    with _Slate() as E, tempfile.TemporaryDirectory(prefix="nflswap_guard_") as tmp:
        keep = os.environ.get("VIGIL_LINEUPS_PATH")
        os.environ["VIGIL_LINEUPS_PATH"] = os.path.join(tmp, "vigil_lineups.json")
        try:
            c = A.app.test_client()
            sw, sv = "/api/nfl/dfs/lateswap", "/api/nfl/dfs/saved"
            E.by["A1RB0"]["status"] = "O"
            lu = E.lineup(_NINE)
            r = c.post(sw, json={"dg": E.dg, "lineup": lu})
            a = r.get_json()
            reads = (r.status_code == 200 and a["locked"] == 2 and a["out"] == [E.by["A1RB0"]["name"]] and a["fix"]["ids"]
                     and a["inactives_s"] == 5400 and not os.path.exists(os.environ["VIGIL_LINEUPS_PATH"]))
            d = c.post(sv, json={"action": "save", "dg": E.dg, "lineup": lu}).get_json()
            got = c.get(sv).get_json()["lineups"]
            saved = (got == d["lineups"] and len(got) == 1 and got[0]["dg"] == str(E.dg) and got[0]["games"] == 3
                     and [p["name"] for p in got[0]["players"]] == [x["name"] for x in lu] and got[0]["over"] is False
                     and got[0]["ids"] == [str(E.by[i]["dk_id"]) for i in _NINE]
                     and c.get("/api/nba/dfs/saved").get_json()["lineups"] == [])
            # saved with a change, over its own copy: the ids it lists are enough to ask again
            ids = a["fix"]["ids"]
            back = [{"slot": s, "id": i, "name": n} for s, i, n in zip(E.L.SLOTS, ids, a["fix"]["names"])]
            d2 = c.post(sv, json={"action": "save", "dg": E.dg, "lineup": back, "replace": d["id"]}).get_json()
            changed = d2["id"] == d["id"] and len(d2["lineups"]) == 1 and d2["lineups"][0]["ids"] == ids
            bad = [(q.status_code, (q.get_json() or {}).get("error")) for q in (
                c.post(sw, json={"dg": "x", "lineup": lu}), c.post(sw, json={"dg": E.dg}), c.post(sw, json={"dg": E.dg, "lineup": lu[:3]}),
                c.post(sv, json={"action": "save", "lineup": lu}), c.post(sv, json={"action": "save", "dg": E.dg, "lineup": lu[:3]}))]
            words = all(code == 400 and e for code, e in bad)
            h = {"X-Sim-Token": "anything"}
            shut = [q.status_code in (401, 403) and lu[0]["name"] not in q.get_data(as_text=True) for q in (
                c.get(sv, headers=h), c.post(sv, json={"action": "save", "dg": E.dg, "lineup": lu}, headers=h),
                c.post(sv, json={"action": "delete", "id": d["id"]}, headers=h))]
            still = len(c.get(sv).get_json()["lineups"]) == 1
            gone = c.post(sv, json={"action": "delete", "id": d["id"]}).get_json() == {"lineups": []}
        finally:
            os.environ.pop("VIGIL_LINEUPS_PATH")
            if keep is not None:
                os.environ["VIGIL_LINEUPS_PATH"] = keep
    ok = [reads, saved, changed, words, all(shut), still, gone]
    ck("LW5 the routes: late swap answers for the nine sent (two locked, the man DraftKings lists O replaced) and writes "
       "nothing; Save checks them against DraftKings' pool, keeps them on the football list only, and a change goes over "
       "its own copy; a missing slate or half a lineup is refused in words; the automation token, on its presence, reads "
       "nothing and changes nothing", all(ok), str((ok, bad, shut)))


_DRIVE = r"""
const { chromium } = require("playwright");
(async () => {
  const base = process.argv[2], F = JSON.parse(process.argv[3]), out = {};
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 412, height: 915 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage(); const errs = []; page.on("pageerror", (e) => errs.push(String(e.message).slice(0, 200)));
  await page.addInitScript(() => { try { Object.defineProperty(navigator, "serviceWorker", { value: { register: () => Promise.resolve({}),
    getRegistrations: () => Promise.resolve([]), addEventListener: () => {}, controller: null } }); } catch (e) { /* fine */ } window.confirm = () => true; });
  const open = async () => { await page.waitForTimeout(400); await page.evaluate(() => showPage("nfl", "dfs")); await page.waitForFunction(() => Array.isArray(_NS.list), null, { timeout: 20000 }); await page.waitForTimeout(150); };
  const txt = (q) => page.$$eval(q, (x) => (x.length ? x[0].innerText.replace(/\s+/g, " ") : ""));
  const settled = () => page.waitForFunction(() => _NS.ans && !_NS.ans.busy, null, { timeout: 20000 });
  await page.goto(base + "/", { waitUntil: "load" }); await open();
  out.empty = await txt("#nflSavedBox");
  // the sheet's two lineups, a showdown sheet's (no Save), and the board's list, drawn by the page's own functions
  await page.evaluate((F) => { document.getElementById("simResults").innerHTML = renderNflDfs(F.sheet);
    window.__sd = renderNflDfs(F.showdown).includes("data-nsave") || !!nflSaveBtn("t", 0, 1, F.sheet.lineup.slice(1)) || !!nflSaveBtn("t", 1, "", F.sheet.lineup); renderDfsTourney(F.board); }, F);
  out.buttons = await page.$$eval("[data-nsave]", (x) => x.map((y) => [y.dataset.nsave, y.textContent])); out.showdown = await page.evaluate(() => window.__sd);
  await page.click('[data-nsave="sheet:0"]'); await page.waitForFunction(() => _NS.list.length === 1, null, { timeout: 20000 });
  out.marks = await page.$$eval("[data-nsave]", (x) => x.map((y) => [y.dataset.nsave, y.textContent]));
  await page.click('[data-nsave="sheet:1"]'); await page.waitForFunction(() => /Not saved/.test(document.querySelector('[data-nsave="sheet:1"]').nextElementSibling.textContent), null, { timeout: 20000 });
  out.refused = await page.$eval('[data-nsave="sheet:1"]', (x) => [x.textContent, x.nextElementSibling.textContent]);
  // the phone drops the page: the list is still there, and one tap brings the lineup back with late swap's answer
  await page.evaluate(() => localStorage.clear()); await page.reload({ waitUntil: "load" }); await open();
  out.list = await txt("#nflSavedBox"); out.tall = await page.$eval("[data-ns=open]", (x) => x.getBoundingClientRect().height);
  await page.click("[data-ns=open]"); await settled();
  out.card = await txt(".ns-card .nd-luhead"); out.ans = await txt(".ns-ans"); out.where = await page.evaluate(() => { const q = (s) => document.querySelector(s).getBoundingClientRect().top; return [Math.round(q(".ns-card")), q("[data-ns=ask]") <= q(".ns-ans") && q(".ns-ans") < q(".ns-card .nd-lutable")]; });
  out.rows = await page.$$eval(".ns-card .nd-lutable tbody tr", (x) => x.map((y) => y.innerText.replace(/\s+/g, " ")));
  if (process.argv[4]) await page.screenshot({ path: process.argv[4] + "/nfl_1_open.png" });
  const ids = () => page.evaluate(() => _NS.lu.ids.join()); const ids0 = await ids();
  await page.click('[data-ns=use][data-k=fix]'); await settled(); await page.waitForTimeout(80); out.fixed = [await txt(".ns-ans"), await txt(".ns-card .nd-save"), (await ids()) !== ids0];
  if (process.argv[4]) await page.screenshot({ path: process.argv[4] + "/nfl_2_fixed.png" });
  // another player for a spot: the list under it, and the one he picks takes it
  await page.click('[data-ns=opt][data-i="4"]'); out.opts = await page.$$eval(".ns-opt", (x) => x.map((y) => [y.innerText.replace(/\s+/g, " "), y.getBoundingClientRect().height]));
  if (process.argv[4]) { await page.evaluate(() => document.querySelector(".ns-opts").scrollIntoView({ block: "center" })); await page.screenshot({ path: process.argv[4] + "/nfl_3_options.png" }); }
  const want = await page.$eval(".ns-opt:nth-of-type(2)", (x) => x.dataset.id); await page.click(".ns-opt:nth-of-type(2)"); await settled(); await page.waitForTimeout(80);
  out.picked = [(await ids()).split(",")[4] === want, await txt(".ns-ans .nd-ok")];
  await page.click('.ns-card [data-ns=save]'); await page.waitForFunction(() => /Saved/.test(document.querySelector(".ns-card .nd-save").textContent), null, { timeout: 20000 });
  out.saved = [await page.evaluate(() => _NS.list.length), await page.evaluate(() => _NS.list[0].ids.join() === _NS.lu.ids.join()), await txt(".ns-ans .nd-ok")];
  // two asks in flight: the old one's answer, landing last, is not the card's
  out.race = await page.evaluate(async () => { const real = _nsJSON; let n = 0; window._nsJSON = (u, b) => (++n === 1 ? new Promise((r) => setTimeout(() => r({ error: "the old answer" }), 250)) : real(u, b));
    _nsAsk(); await _nsAsk(); await new Promise((r) => setTimeout(r, 400)); window._nsJSON = real; return _NS.ans.error || "the new one"; });
  out.age = await page.evaluate(() => { const a = _NS.ans, was = Object.assign({}, a.read); a.read.status_ts = a.now - 1260; a.read.status_via = "pc-relay"; const t = _nsAnswer(); Object.assign(a.read, was); return [t.replace(/<[^>]+>/g, " "), _nsAnswer().includes("minutes old")]; });
  out.spelt = await page.evaluate(() => { const l = _NS_SLOTS.map((s, i) => ({ slot: s, name: "Other " + i, team: "X" })), k = _nsKey(1, l), before = nflSaveBtn("t", 5, 1, l).includes("✓"); _NS.as[k] = _NS.list[0].id; const after = nflSaveBtn("t", 5, 1, l).includes("✓"); delete _NS.as[k]; return [before, after]; });
  await page.click("[data-ns=close]"); out.closed = await page.$$eval(".ns-card", (x) => x.length);
  out.width = await page.evaluate(() => document.scrollingElement.scrollWidth);
  await page.click("[data-ns=del]"); await page.waitForFunction(() => _NS.list.length === 0, null, { timeout: 20000 }); out.gone = await txt("#nflSavedBox");
  // he presses Run, then moves the slate picker while it works: the lineups are still the first slate's
  out.slate = await page.evaluate(async (F) => { const sel = document.getElementById("dfsDkSlate"), real = window.fetch, sheet = Object.assign({}, F.sheet); delete sheet.dk_slate;
    sel.innerHTML = '<option value="111">a</option><option value="222">b</option>'; sel.value = "111"; document.getElementById("dfsCsv").value = "x";
    window.fetch = (u, o) => (String(u).includes("/api/simulate/dfs") ? new Promise((r) => setTimeout(() => r({ json: async () => sheet }), 80)) : real(u, o));
    const run = runDfsSim(); sel.value = "222"; await run; window.fetch = real; return String(_NS.reg["sheet:0"].dg); }, F);
  out.errors = errs;
  console.log("RESULT " + JSON.stringify(out)); await b.close();
})().catch((e) => { console.log("FAILED " + e.message); process.exit(1); });
"""


def _page_checks(ck, shots=""):
    import guards_auto_mobile as MB
    node, path = MB._playwright()
    if not node:
        ck(f"LWU the browser run is skipped here ({path})", True)
        return
    import app as A
    from werkzeug.serving import make_server, WSGIRequestHandler

    class _Quiet(WSGIRequestHandler):
        def log(self, *a, **k):
            pass
    with _Slate() as E, tempfile.TemporaryDirectory(prefix="nflswap_guard_") as tmp:
        keep = os.environ.get("VIGIL_LINEUPS_PATH")
        os.environ["VIGIL_LINEUPS_PATH"] = os.path.join(tmp, "vigil_lineups.json")
        E.by["A1RB0"]["status"] = "O"
        E.by["H1TE1"]["status"] = "Q"

        def row(i, s):
            r = E.by[i]
            return {"slot": s, "name": r["name"], "pos": r["position"], "team": r["team"], "depth": None, "salary": r["salary"],
                    "proj": r["_proj"], "ceiling": r["_proj"] + 9, "floor": 2.0, "own": 5.0}
        nine = [row(i, s) for i, s in zip(_NINE, E.L.SLOTS)]
        ghost = [dict(nine[0], name="Zed Nobody")] + nine[1:]
        sheet = {"mode": "classic", "week": 16, "objective": "projection", "stack": True, "lineup": nine, "salary": 50000, "cap": 50000,
                 "proj": 120, "floor": 90, "median": 118, "ceiling": 150, "note": "n", "dk_slate": {"draft_group_id": E.dg},
                 "lineups": [{"lineup": nine, "total_salary": 50000, "total_proj": 120}, {"lineup": ghost, "total_salary": 50000, "total_proj": 120}]}
        brow = {"lineup": nine, "salary": 50000, "proj": 120, "top1_pct": 1.0, "top01_pct": 0.1, "win_pct": 0.001, "cash_pct": 20,
                "money_pct": 20, "ev": 1.0, "roi_pct": -10, "expected_copies": 0}
        board = {"status": "ok", "kind": "classic", "draft_group_id": E.dg, "contests": [{"id": 1, "name": "C", "entry_fee": 5}],
                 "results": {"1": {"contest": {"name": "C", "entry_fee": 5, "max_entries": 100, "first_prize": 100}, "top_top1": [brow],
                                   "top_top01": [], "top_ev": [], "top_win": [], "top_money": [],
                                   "portfolio": {"entries": [brow], "p_any_top1_pct": [1.0]}}}, "players": [], "timings": {}, "pc": {}}
        sd = dict(sheet, mode="showdown", lineups=None)
        ours = ("/api/nfl/dfs/", "/api/tiers")

        def site(env, start):
            if env.get("PATH_INFO", "").startswith("/api/") and not env["PATH_INFO"].startswith(ours):
                start("503 Service Unavailable", [("Content-Type", "application/json")])
                return [b'{"error": "not in this check"}']
            return A.app(env, start)
        srv = make_server("127.0.0.1", 0, site, threaded=True, request_handler=_Quiet)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            f = os.path.join(tmp, "drive.js")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(_DRIVE)
            r = subprocess.run([node, f, f"http://127.0.0.1:{srv.server_port}", json.dumps({"sheet": sheet, "showdown": sd, "board": board}), shots],
                               capture_output=True, text=True, timeout=120, env=dict(os.environ, NODE_PATH=path))
        finally:
            srv.shutdown()
            th.join(timeout=10)
            os.environ.pop("VIGIL_LINEUPS_PATH")
            if keep is not None:
                os.environ["VIGIL_LINEUPS_PATH"] = keep
        line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), None)
        o = json.loads(line[7:]) if line else {}
        rb, te, qb, wr = (E.by[i]["name"] for i in ("A1RB0", "H1TE1", "A0QB0", "A0WR0"))
        want = {} if not o else {
            "nothing saved yet": "none yet" in o["empty"],
            "a button on every classic lineup": sorted(k for k, _t in o["buttons"]) == ["portfolio:0", "sheet:0", "sheet:1", "top_top1:0"]
            and all(t == "☆ Save" for _k, t in o["buttons"]) and o["showdown"] is False,
            "saved once, marked wherever it stands": dict(o["marks"]) == {"sheet:0": "✓ Saved", "sheet:1": "Not saved · Save",
                                                                         "portfolio:0": "✓ Saved", "top_top1:0": "✓ Saved"},
            "a stranger is named": o["refused"][0] == "Not saved · Save" and "Zed Nobody" in o["refused"][1],
            "there after a reload": "Saved lineups (1)" in o["list"] and "3-game classic" in o["list"] and o["tall"] >= 44,
            "the answer by the button": "2 of 9 locked" in o["ans"] and f"{rb} is out (DraftKings: O)" in o["ans"] and "Best replacement" in o["ans"]
            and f"Questionable: {te}" in o["ans"] and "inactive list" in o["ans"] and o["where"][1] is True and 60 <= o["where"][0] <= 420,
            "every status in the table": len(o["rows"]) == 10 and "🔒 locked" in o["rows"][0] and qb in o["rows"][0] and wr in o["rows"][3]
            and "OUT" in o["rows"][1] and "QUESTIONABLE" in o["rows"][6] and "🔒" not in o["rows"][1],
            "a replacement taken": o["fixed"][2] is True and "Changed here" in o["fixed"][0] and rb in o["fixed"][0]
            and "make the same change in your DraftKings entry" in o["fixed"][0] and "Nobody in your open spots is listed out, as of" in o["fixed"][0]
            and o["fixed"][1] == "Save change",
            "another player for a spot": len(o["opts"]) >= 2 and all("$" in t and h >= 44 for t, h in o["opts"]) and o["picked"][0] is True
            and "Tap Save change" in o["picked"][1],
            "saved over its own copy": o["saved"][:2] == [1, True] and "Changed here" in o["saved"][2] and "Tap Save change" not in o["saved"][2],
            "a slow old answer": o["race"] == "the new one",
            "how old, and through whom": "21 minutes old" in o["age"][0] and "through your PC" in o["age"][0] and o["age"][1] is False,
            "the slate he ran": o["slate"] == "111", "a name spelt another way": o["spelt"] == [False, True],
            "closed and deleted": o["closed"] == 0 and "none yet" in o["gone"], "the screen": o["width"] <= 412 and o["errors"] == []}
        ok = bool(want) and all(want.values())
        why = str([k for k, v in want.items() if not v] or (r.stdout[-700:] + r.stderr[-300:])) + " " + json.dumps(o)[:2600]
    ck("LWU the real page at 412 px, the app's own routes: ☆ Save stands on each classic lineup (the sheet's, the board's, "
       "never a showdown's, half a lineup's or one with no slate) and marks the same lineup saved wherever it stands, a stranger is named beside the button; after "
       "a reload with the browser emptied the list is there, one tap brings the lineup back with who is locked, out and "
       "questionable, and late swap's answer beside its button; the replacement is taken, another player is picked for a "
       "spot, each says to make the change on DraftKings, the change is saved over its own copy, and the lineup is deleted; "
       "nothing wider than the screen, no script error", ok, why if not ok else "")


def run(ck):
    import traceback
    for label, fn in (("LW1", _solver_checks), ("LW2", _answer_checks), ("LW2b", _clock_checks), ("LW3", _option_checks), ("LW4", _read_checks),
                      ("LW5", _route_checks), ("LWU", _page_checks)):
        try:
            fn(ck)
        except Exception as e:
            ck(f"{label} could not run", False, f"{type(e).__name__}: {e} {traceback.format_exc()[-600:]}")


if __name__ == "__main__":
    import time as _t
    res, _t0 = [], _t.time()

    def _ck(label, ok, detail=""):
        res.append(bool(ok))
        print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{detail}]"))
    run(_ck)
    print(f"{sum(res)} passed, {len(res) - sum(res)} failed ({_t.time() - _t0:.0f} s)")
    sys.exit(0 if all(res) else 1)
