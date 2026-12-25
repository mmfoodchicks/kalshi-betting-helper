"""Guards for Late swap run by itself on the saved lineups, and the email (2026-12-23; section SW).

The owner: "Is there a way to have it tell me or send me an email notification when to run it based on gametime?" and
then "could you have it actually run the late swap then email me if there's a better lineup option?" The site keeps the
lineups and runs the page's own late swap on them (saved_lineups.looks, swap_watch, /api/pc/swaps); his PC keeps the
time and mails him (pc_worker.swap_step, notify.swap_found).

  SW1  when it looks: before every start time at which a lineup still has somebody who has not started (basketball 30, 15
       and 5 minutes, football 80 and 15), never for a lineup with an empty slot, never again for a look he saved
       after; a row saved before the times were kept uses its slate's first and last
  SW2  basketball, a night through the app's own reads: the best lineup is left alone; a better one is told from WORTH_PTS
       up and is the page's own late swap; a man who is Out is always told, with who replaces him; a questionable man he
       has not confirmed too, and not once he has; a man whose status could not be read is never traded away -- the look
       counts as not made; no projections is said; when every game has started there is nothing to say
  SW3  football: out is always told, with the legal replacement or that there is none; a better lineup only when the
       card itself calls it worth a change; old statuses are said
  SW4  the PC: a look is made once, by the SITE's clock, from the last list it had while the site restarts; nothing better
       is silence; one the site cannot make is tried three times a minute apart and then he is told to look himself; an
       email Gmail refused is tried again; a deleted lineup is dropped
  SW5  the email says it all: who is out, who to take out and put in, the points, the whole lineup after it, the link;
       the same answer once, one about an Out once a start time; past the day's cap there is room for these; the state
       word is off, untested, on or failing, and a send that works clears a failure
  SW6  the doors: the token is needed; the list holds times and ids, never a player; the answer is kept for his page; the
       heartbeat takes only the four words; the page is told when the next look is and whether an email can come
  SWU  the real page at 412 px, both sports: the email's link opens that lineup with Late swap's answer; the box says when
       the next look is, what the last one found and the truth about the email

    python3 tests/guards_auto_swap_watch.py      # exits 1 on any failed check
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CFG = {"to": "owner@example.com", "app_pass": "abcd efgh ijkl mnop"}


class _File(object):
    """The saved lineups on a file of their own."""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="swapwatch_guard_")
        self.keep = os.environ.get("VIGIL_LINEUPS_PATH")
        os.environ["VIGIL_LINEUPS_PATH"] = os.path.join(self.tmp.name, "vigil_lineups.json")
        return self

    def __exit__(self, *a):
        os.environ.pop("VIGIL_LINEUPS_PATH")
        if self.keep is not None:
            os.environ["VIGIL_LINEUPS_PATH"] = self.keep
        self.tmp.cleanup()

    def edit(self, fn):
        with open(os.environ["VIGIL_LINEUPS_PATH"], encoding="utf-8") as fh:
            d = json.load(fh)
        fn(d["lineups"])
        with open(os.environ["VIGIL_LINEUPS_PATH"], "w", encoding="utf-8") as fh:
            json.dump(d, fh)


# ---- SW1 ----------------------------------------------------------------------------------------------------------------
def _slate(tips, mode="classic", slots=3):
    """A made-up parsed slate: one man a tip, ids "0", "1", ..."""
    men = [{"id": str(i), "name": f"Man {i}", "team": f"T{i}", "salary": 5000, "cpt_salary": 7500, "start_ts": t}
           for i, t in enumerate(tips)]
    return {"slots": ["PG", "SG", "UTIL"][:slots], "mode": mode, "signature": "s", "players": men, "games": {t: 1 for t in tips},
            "rows": {m["id"]: (i, "UTIL") for i, m in enumerate(men)}}


def _time_checks(ck):
    import saved_lineups as V
    t = 2000000000.0
    tips = [t, t + 1800, t + 3600, t + 7200]
    s, day = _slate(tips), t - 6 * 3600
    when = lambda now, sport=None: [((x["due_ts"] - x["wave_ts"]) / 60, (x["wave_ts"] - t) / 60, x["ids"]) for x in V.looks(now, sport)]
    with _File() as F:
        a = V.save(s, "", ["0", "1", "2"], dg="5", now=day)
        # every start up to his last man's, the 7:00 game nobody of his plays in left out
        # (its first look falls on the start before)
        full = when(day) == [(m, w, [a]) for m, w in ((-30, 0), (-15, 0), (-5, 0), (-30, 30), (-15, 30), (-5, 30), (-30, 60), (-15, 60), (-5, 60))]
        due = when(t - 600)[:3] == [(-30, 0, [a]), (-15, 0, [a]), (-5, 0, [a])]          # owed and not past its start: still listed
        later = when(t + 1) == [(m, w, [a]) for w in (30, 60) for m in (-30, -15, -5)]
        over = when(t + 3600) == []
        # two lineups share a look; one saved after it was due is not asked about again for that start
        b = V.save(s, "", ["2", "1", "0"], dg="5", now=t + 1800 - 400)
        shared = when(t + 1800 - 390) == [(-30, 30, [a]), (-15, 30, [a]), (-5, 30, [a, b])] + [(m, 60, [a, b]) for m in (-30, -15, -5)]
        V.delete(b, t)
        half = V.save(s, "", ["0", "", "2"], dg="6", now=day)
        empty = all(half not in x[2] for x in when(day))
        V.delete(half, t)
        sd = V.save(_slate([t, t, t], "showdown"), "", ["0", "1", "2"], dg="7", now=day)
        one = [x[:2] for x in when(day) if sd in x[2]] == [(-30, 0), (-15, 0), (-5, 0)]
        V.delete(sd, t)
        # football's leads; the first version's row (no times kept) has its slate's first and last
        men = [{"id": str(i), "name": f"P{i}", "team": "A", "salary": 5000, "start_ts": t if i < 8 else t + 12600} for i in range(9)]
        f = V.save_nfl(men, {"games": 2, "first_ts": t, "last_ts": t + 12600, "waves": [t, t + 12600]}, 9, now=day)
        nfl = when(day, "nfl") == [(-80, 0, [f]), (-15, 0, [f]), (-80, 210, [f]), (-15, 210, [f])]
        F.edit(lambda rows: [r.pop(k) for r in rows for k in ("waves", "starts")])
        old = when(day, "nba") == [(m, w, [a]) for w in (0, 120) for m in (-30, -15, -5)] and len(when(day, "nfl")) == 4
        # what the last look found, on his page's row, until he saves a change
        mine = next(x for x in V.listing(t - 800) if x["id"] == a)["ts"]
        marks = [V.note_look(a, True, None, now=t - 700, of=mine), V.note_look("gone", True, None),
                 V.note_look(a, False, "x", now=t - 600, of=mine - 1)] == [True, False, False]     # saved again since: not its verdict
        found = V.listing(t - 600)[0]["look"] == {"ts": t - 700, "act": True, "why": None}
        V.save(s, "", ["0", "2", "1"], dg="5", replace=a, now=t - 500)
        reset = V.listing(t - 400)[0]["look"] is None
        # other players in it: when he changed it stands with it; the same players in other slots, or saved again, is no change
        ch = lambda: next(x for x in V.listing(t - 300) if x["id"] == a)["changed_ts"]
        when_ = [ch()]
        V.save(_slate(tips), "", ["0", "1", "3"], dg="5", replace=a, now=t - 450)
        when_.append(ch())
        V.save(_slate(tips), "", ["1", "0", "3"], dg="5", replace=a, now=t - 420)
        when_.append(ch())
        reset = reset and when_ == [None, t - 450, t - 450]
    ok = [full, due, later, over, shared, empty, one, nfl, old, marks, found, reset]
    ck("SW1 Vigil looks at a saved lineup before every start time at which somebody of his has not started, basketball 30, "
       "15 and 5 minutes before and football 80 and 15, one list a start however many lineups wait on it; a start later than "
       "his last man's is none of his, a lineup with an empty slot is not one yet, a look he saved after is not made "
       "again, a showdown has its one start, a row saved before the times were kept uses its slate's first and last; "
       "what a look found stands on his page until he saves a change, and never lands on a lineup saved again since; when he last changed its players is kept with it", all(ok), str(ok))


# ---- SW2 ----------------------------------------------------------------------------------------------------------------
def _nba_checks(ck):
    import app as A
    import nba_dfs as N
    import swap_watch as W
    from guards_auto_nba_held import _Night
    with _Night() as E:
        E.rows = {"900": [], "901": []}
        E.tick(); E.lane(); E.tick()
        s = dict(N.parse_csv(E.csv()), file_ts=time.time(), file_dated=True)
        P, by = s["players"], {p["id"]: p for p in s["players"]}
        pj = A._nba_dfs_proj(s)
        best = N.lineup_ids(N.build(s, pj, {"objective": "mean", "n": 1})["lineups"][0])
        now = time.time()

        def ask(ids, pj=pj, conf=(), settings=None, at=None):
            return W.nba(s, pj, {"ids": list(ids), "confirmed": list(conf), "settings": settings}, at or now)

        def mean(ids, p=pj):
            return sum(p["players"][N._pid_of(s, x)]["fp"]["mean"] for x in ids)
        calm = ask(best)
        left = calm == W.none(gain=0.0)
        # a worse lineup he saved: the legal one-man change that costs the most, his best man kept
        star = max(best, key=lambda x: pj["players"][by[x]["pid"]]["fp"]["mean"])
        poor, cost = None, 0
        for i, x in enumerate(best):
            if x == star:
                continue
            for p in P:
                lu = best[:i] + [p["id"]] + best[i + 1:]
                if p["id"] in best or p["pid"] not in pj["players"] or N.validate(s, [lu])["results"][0]["errors"]:
                    continue
                if mean(best) - mean(lu) > cost:
                    poor, cost = lu, mean(best) - mean(lu)
        v = ask(poor)
        page = N.late_swap(s, pj, poor, {}, now=now)
        told = (v["act"] and not v["out"] and abs(v["gain"] - cost) < 0.06 and v["measure"] == "projected points"
                and [r["name"] for r in v["lineup"]] == [r["name"] for r in page["lineup"]["lineup"]]
                and {(r["slot"], r["was"], r["name"]) for r in v["lineup"] if r["was"]}
                == {(c["slot"], c["out"], c["in"]) for c in page["changes"]})
        # the time to do it by: the first start among the men the change touches, theirs alone, not the slate's next
        S0 = lambda ids: [by[x]["start_ts"] for x in ids]
        new = [next(p["id"] for p in P if p["name"] == r["name"]) for r in v["lineup"]]
        want = min(t for a, b in zip(poor, new) if a != b for t in S0((a, b)))
        near = {by[x]["pid"] for a, b in zip(poor, new) if a != b for x in (a, b)}
        s2 = dict(s, players=[dict(p, start_ts=p["start_ts"] + (3600 if p["pid"] in near else 0)) for p in P])
        w2 = W.nba(s2, pj, {"ids": list(poor), "confirmed": [], "settings": None}, now)
        moved = [(a, b) for a, b in zip(poor, [next(p["id"] for p in P if p["name"] == r["name"]) for r in w2["lineup"]]) if a != b]
        S1 = {p["id"]: p["start_ts"] for p in s2["players"]}
        clock = v["by_ts"] == want and w2["by_ts"] == min(S1[x] for ab in moved for x in ab) and min(S1.values()) < w2["by_ts"] \
            and calm["by_ts"] is None and W._by(now, [None, now - 5, now, now + 9, now + 7]) == now + 7
        # worth making: from three points, five within an hour of his last change, the card's own rule and the email's alike
        worth, got, card = N.SWAP_WORTH_PTS, [], []
        try:
            for bar in (cost + 0.2, cost - 0.2):
                N.SWAP_WORTH_PTS = bar
                got.append(ask(poor)["act"])
                x = N.late_swap(s, pj, poor, {}, now=now)
                card.append((x["worth"], x["bar"], x["held"], abs(x["gain"] - cost) < 0.06))
            N.SWAP_WORTH_PTS, again = cost - 0.2, N.SWAP_AGAIN_PTS
            N.SWAP_AGAIN_PTS = cost + 0.2
            late = [W.nba(s, pj, {"ids": list(poor), "confirmed": [], "settings": None, "changed_ts": c}, now)["act"] for c in (now - 60, now - 3700, None)]
            late += [N.late_swap(s, pj, poor, {}, now=now, changed_ts=c)["worth"] for c in (now - 60, now - 3700)]
            N.SWAP_AGAIN_PTS = again
        finally:
            N.SWAP_WORTH_PTS, N.SWAP_AGAIN_PTS = worth, 5.0
        bar_ok = (got == [False, True] and card == [(False, cost + 0.2, [], True), (True, cost - 0.2, [], True)] and late == [False, True, True, False, True]
                  and worth == 3.0 and again == 5.0 and [N.swap_bar(c, now) for c in (None, now - 10, now - 3600, now + 50, now + 9e6)] == [3.0, 5.0, 3.0, 5.0, 3.0]
                  and N.late_swap(s, pj, best, {}, now=now)["worth"] is None)
        hi = ask(poor, settings={"objective": "ceiling", "ceil_q": 95})
        goal = hi["act"] and "ceilings" in hi["measure"] and hi["gain"] != v["gain"]
        # his man is ruled out: the watch's own read, no new simulation needed
        gid = "900" if by[star]["team"] in ("AAA", "DDD") else "901"
        E.rows[gid] = [(by[star]["team"], by[star]["name"], "Out")]
        E.tick()
        pj2 = A._nba_dfs_proj(s)
        o = ask(best, pj2)
        out = (o["act"] and o["out"] == [by[star]["name"]] and not o["doubt"] and by[star]["name"] not in [r["name"] for r in o["lineup"]]
               and o["gain"] > 0 and any(r["was"] == by[star]["name"] for r in o["lineup"]) and o["by_ts"] <= by[star]["start_ts"])
        x = N.late_swap(s, pj2, best, {}, now=now, changed_ts=now - 60)
        out = out and x["worth"] is True and x["held"] == [by[star]["name"]] and x["gain"] == o["gain"]
        # nobody can come in: still told
        real = N.late_swap
        N.late_swap = lambda *a, **k: {"error": "no legal swap: the cap"}
        try:
            stuck = ask(best, pj2)
            broke = ask(best)
        finally:
            N.late_swap = real
        none_fits = stuck["act"] and stuck["out"] and not stuck["lineup"] and "no replacement was found" in stuck["note"] \
            and broke["error"] == "no legal swap: the cap" and not broke["act"] and stuck["by_ts"] == by[star]["start_ts"]
        # questionable now, and he has not confirmed him; then he has
        E.rows[gid] = [(by[star]["team"], by[star]["name"], "Questionable")]
        E.tick()
        pj3 = A._nba_dfs_proj(s)
        q, qc = ask(best, pj3), ask(best, pj3, conf=[star])
        doubt = q["act"] and q["doubt"] == [f"{by[star]['name']} (questionable)"] and not q["out"] and q["gain"] < 0 \
            and not qc["act"] and not qc["doubt"]
        # a man he had confirmed who is not in the lineup may come in, as his own button would let him
        without = [next(p["id"] for p in P if p["name"] == x["name"]) for x in q["lineup"]]
        may = [star in [next(p["id"] for p in P if p["name"] == x["name"]) for x in ask(without, pj3, settings=c)["lineup"]]
               for c in ({"confirmed": [star]}, {})]
        # the card too: a man who may not play makes the change worth showing though it costs points, the bar however high
        x = N.late_swap(s, pj3, best, {}, now=now, changed_ts=now - 60)
        doubt = doubt and may == [True, False] and x["worth"] is True and x["gain"] < 0 and x["held"] == [by[star]["name"]]
        # a status nobody could read lately: he is kept, and the look was not made; a real change is still told
        pid = by[star]["pid"]
        dim = dict(pj, statuses={k: dict(x, read_ts=now - 9000) if k == pid else x for k, x in pj["statuses"].items()})
        u, up = ask(best, dim), ask(poor, dim)
        unread = (not u["act"] and by[star]["name"] in u["error"] and not u["lineup"] and up["act"] and up["error"] is None
                  and by[star]["name"] in up["note"] and by[star]["name"] in [r["name"] for r in up["lineup"]])
        dark = ask(best, {"available": False, "why": "no store tonight", "players": {}})
        said = dark["error"] == "no store tonight" and not dark["act"]
        done = ask(best, at=max(p["start_ts"] for p in P) + 1) == W.none()
        gone = "no longer lists" in ask(best[:7] + ["1"])["error"]
        # a showdown: nobody to swap in, but who will not play is still told
        sd = dict(s, mode="showdown")
        a = W.nba(sd, pj2, {"ids": best, "confirmed": []}, now)
        b = W.nba(sd, pj, {"ids": best, "confirmed": []}, now)
        showdown = a["act"] and a["out"] == [by[star]["name"]] and not a["lineup"] and b == W.none()
    ok = [left, told, clock, bar_ok, goal, out, none_fits, doubt, unread, said, done, gone, showdown]
    ck("SW2 basketball, through the app's own reads: the best lineup is left alone; a worse one is told with the page's own "
       "late swap, player for player and slot for slot, from three points up (five within an hour of his last change; the card says to leave it by the same rule), in the terms of the objective he saved it "
       "with, and the time to do it by is the first start among the men it touches, not the slate's next; a man the watch reads Out is always told, with who replaces him, or that nobody fits; a questionable man he "
       "has not confirmed is told even though leaving him out costs points, and not once he has confirmed him; one he had confirmed may come in, as "
       "his own button lets him; a man "
       "whose status could not be read lately is never traded away, the look counts as not made unless there is a real "
       "change beside him; no projections, a player gone from the slate and a finished night are said for what they are; "
       "a showdown says only who will not play", all(ok), str((ok, calm, v, o, q, qc, u, up, stuck))[:1800])


# ---- SW3 ----------------------------------------------------------------------------------------------------------------
def _nfl_checks(ck):
    import swap_watch as W
    from guards_auto_nfl_lateswap import _NINE, _Slate
    with _Slate() as E:
        ids = [str(E.by[i]["dk_id"]) for i in _NINE]
        rec, now = {"dg": str(E.dg), "ids": ids}, time.time()
        page = E.L.answer(E.dg, E.lineup(_NINE), now=now)
        calm = W.nfl(rec, now)
        bt = page["better"] or {}
        same = calm["act"] == bool(bt.get("worth")) and not calm["out"] and (not calm["act"] or [r["name"] for r in calm["lineup"]] == bt["names"])
        E.by["A1RB0"]["status"] = "O"
        E.fresh()
        v, a = W.nfl(rec, now), E.L.answer(E.dg, E.lineup(_NINE), now=now)
        pick = a["better"] if (a["better"] or {}).get("worth") else a["fix"]
        name = E.by["A1RB0"]["name"]
        kick = {str(r["dk_id"]): E.D.iso_ts(r["starts"]) for r in E.rows}
        kicks = [kick[str(i)] for i in pick["ids"]] == pick["starts"] and pick["ids"] != ids and \
            [kick[str(i)] for i in pick["ids"]] != [kick[i] for i in ids]
        had = sum(r["proj"] for r in a["rows"] if not r["out"])
        out = (v["act"] and v["out"] == [name] and [r["name"] for r in v["lineup"]] == pick["names"] and name not in pick["names"]
               and abs(v["gain"] - (pick["proj"] - had)) < 0.06 and v["gain"] > 0 and [r["slot"] for r in v["lineup"]] == E.L.SLOTS)
    row = lambda i, **k: dict({"id": str(i), "name": f"P{i}", "slot": "WR", "locked": False, "out": None, "proj": 10.0,
                               "start_ts": now + 600 * (i + 1)}, **k)
    rows = [row(i) for i in range(9)]
    base = {"rows": rows, "out": [], "fix": None, "better": None, "read": {"status_ts": now}}
    names = [f"P{i}" for i in range(8)] + ["New"]
    big = {"ids": [str(i) for i in range(8)] + ["x"], "starts": [now + 600 * (i + 1) for i in range(8)] + [now + 4000], "names": names, "proj": 92.0, "gain": 2.0, "worth": True}
    ask = lambda **k: W.nfl_verdict(dict(base, **k), now)
    small = ask(better=dict(big, gain=0.4, worth=False)) == W.none()
    told = ask(better=big)
    better = told["act"] and told["gain"] == 2.0 and [r["was"] for r in told["lineup"]] == [None] * 8 + ["P8"]
    stuck = ask(rows=rows[:8] + [row(8, out="Out")], out=["P8"], fix={"none": True, "proven": True})
    none = stuck["act"] and not stuck["lineup"] and "no legal replacement" in stuck["note"]
    old = ask(better=big, read={"status_ts": now - 1300})["note"]
    dated = ask(read={"status_ts": now - 1300})
    aged = "21 minutes old" in old and "21 minutes old" in dated["error"] and not dated["act"] and ask(read={"status_ts": now - 500}) == W.none()
    # a man whose game has started counts the same before and after, out or not
    lost = ask(rows=[row(0, locked=True, out="Out")] + rows[1:], better=big)["gain"] == 2.0
    over = ask(rows=[row(i, locked=True, out="Out") for i in range(9)], out=["P1"], better=big) == W.none()
    clock = kicks and told["by_ts"] == now + 4000 and stuck["by_ts"] == now + 5400 and v["by_ts"] == min(
        t for r, i, t2 in zip(a["rows"], pick["ids"], pick["starts"]) if r["id"] != i for t in (r["start_ts"], t2))
    ok = [same, out, small, better, none, aged, lost, over, clock]
    ck("SW3 football, through the late swap's own reads: a man DraftKings lists out is always told, with the card's own "
       "replacement (the better lineup when that is worth a change) and the points against his lineup without him, or that "
       "no legal one was found; with nobody out only a change the card itself calls worth making; statuses ten minutes "
       "old are said, and off those \"nothing better\" is a look not made; a man whose game has started counts the same before "
       "and after; the time to do it by is the first kickoff among the men it touches; with every game started nothing is", all(ok), str((ok, calm, v, stuck, old))[:1500])


# ---- SW4 ----------------------------------------------------------------------------------------------------------------
def _pc_checks(ck):
    import notify as N
    import pc_worker as PW
    t = 2000000000.0
    look = {"sport": "nba", "wave_ts": t, "due_ts": t - 720, "ids": ["a", "b"]}
    sent, asked, say, keep = [], [], {}, (N.swap_found, N.swap_unrun, PW.pcstamp.banner)
    skew = [0.0]

    def api(body):
        if say.get("down"):
            raise OSError("restarting")
        if body is None:
            return {"now": clock[0] + skew[0], "looks": say.get("looks", [look])}
        asked.append(body["id"])
        v = say[body["id"]]
        if isinstance(v, Exception):
            raise v
        return dict(v)
    clock = [0.0]

    def step(state, at):
        clock[0] = at
        return PW.swap_step(state, api, now=at)
    N.swap_found = lambda k, v, **kw: sent.append(("found", v["id"])) or say.get("mail", "sent")
    N.swap_unrun = lambda k, v, **kw: sent.append(("unrun", v["error"])) or say.get("mail", "sent")
    PW.pcstamp.banner = lambda *a, **k: None
    act, calm = {"act": True, "error": None}, {"act": False, "error": None}
    try:
        say.update(a=act, b=calm)
        st = {}
        early = step(st, t - 721) == [] and not asked
        did = step(st, t - 719)
        once = did == [("a", "sent"), ("b", "nothing better")] and sent == [("found", "a")] and step(st, t - 600) == [] and asked == ["a", "b"]
        # the site restarts right then: the last list stands; and past the start nothing is asked
        st, asked[:], sent[:] = {}, [], []
        step(st, t - 800)
        say["down"] = True
        first = step(st, t - 700)
        say["down"] = False
        held = [x for _i, x in first] == ["again", "again"] and step(st, t - 690) == [] and [x for _i, x in step(st, t - 630)] == ["sent", "nothing better"]
        late = step({}, t) == []
        # the PC's own clock four minutes slow: the site's decides
        skew[0], asked[:] = 240.0, []
        slow = step({}, t - 721 - 240) == [] and len(step({}, t - 719 - 240)) == 2 and step({}, t - 239) == []
        skew[0] = 0.0
        # a look the site cannot make: three tries, a minute apart, then he is told, once
        say.update(a={"act": False, "error": "no fresh injury read"}, b={"gone": True})
        st, asked[:], sent[:] = {}, [], []
        runs = [step(st, t - 719 + 30 * i) for i in range(12)]
        tries = asked.count("a") == 3 and asked.count("b") == 1 and sent == [("unrun", "no fresh injury read")] \
            and runs[0] == [("a", "again"), ("b", "deleted")] and runs[1] == [] and runs[4] == [("a", "sent")]
        # Gmail refuses: tried again, three times at most; an answer raised by the site is an answer it could not give
        say.update(a=act, b=OSError("x"), mail="failed")
        st, asked[:], sent[:] = {}, [], []
        for i in range(12):
            step(st, t - 719 + 30 * i)
        refused = [k for k, _v in sent] == ["found", "found", "found", "unrun"] and "OSError" in sent[-1][1]
        # with emailing off the looks are still made (his page shows them)
        say.update(b=calm, mail="off")
        st, asked[:] = {}, []
        step(st, t - 719)
        off = step(st, t - 600) == [] and asked == ["a", "b"]
        # the first of two looks that cannot be made waits for the second when that one is minutes away (not football's hour)
        two = lambda sport, a, b: [{"sport": sport, "wave_ts": t, "due_ts": t - x, "ids": ["a"]} for x in (a, b)]
        said = {}
        for sport, a, b in (("nba", 1800, 900), ("nba", 900, 300), ("nfl", 4800, 900)):
            say.update(looks=two(sport, a, b), a={"act": False, "error": "x"}, mail="sent")
            st, sent[:] = {}, []
            said[a] = [x for i in range(5) for _i, x in step(st, t - a + 1 + 30 * i)][-1], len(sent)
        soon = said == {1800: ("not made, the next look is soon", 0), 900: ("sent", 1), 4800: ("sent", 1)}
        # merely better and under eight minutes to do it: left on his page; with time, or about a man who is out, told
        hurried = []
        for k in ({"by_ts": t - 890 + 470}, {"by_ts": t - 890 + 490}, {"by_ts": t - 890 + 100, "out": ["X"]}, {"by_ts": t - 890 + 100, "doubt": ["X"]}):
            say.update(looks=[{"sport": "nba", "wave_ts": t, "due_ts": t - 900, "ids": ["a"]}], a=dict(act, **k))
            sent[:] = []
            hurried.append((step({}, t - 890)[0][1], len(sent)))
        hurry = hurried == [("better, but too late to act on", 0)] + [("sent", 1)] * 3
        say.update(looks=[look], a=act, b=calm, mail="off")
        st = {}
        step(st, t - 719)
        small = len(st["tries"]) == 2 and step(st, t + 5) == [] and st["tries"] == {}
    finally:
        N.swap_found, N.swap_unrun, PW.pcstamp.banner = keep
    src = open(os.path.join(_ROOT, "pc_worker.py"), encoding="utf-8").read()
    wired = "threading.Thread(target=_swap_loop, args=(url, tok), daemon=True).start()" in src[src.index("def watch_main("):] \
        and '"X-PC-Email": notify.state()' in src
    ok = [early, once, held, late, slow, tries, refused, off, small, soon, hurry, wired]
    ck("SW4 the PC makes each look once, when it is due by the SITE's clock and never after the games start; nothing better "
       "is silence; while the site restarts the last list stands and the look is tried again; one it cannot make is tried "
       "three times a minute apart and then he is told to look himself, once, unless the next look is minutes away; a lineup "
       "that is only better is not emailed with under eight minutes to enter it, a man who is out always is; an email Gmail refused is tried again; a "
       "deleted lineup is dropped; with emailing off the looks are still made for his page; it runs on a thread of its "
       "own beside the watcher and tells the site whether an email would arrive", all(ok), str((ok, did, runs[:6], sent)))


# ---- SW5 ----------------------------------------------------------------------------------------------------------------
def _mail_checks(ck):
    import errlog
    import notify as N
    t = 1798158600.0                                              # Thu 2026-12-24 17:30 MT
    tmp = tempfile.mkdtemp(prefix="swapwatch_mail_")
    sp, box = os.path.join(tmp, "state.json"), []
    kw = dict(cfg=CFG, transport=lambda c, s, b: box.append((s, b)), state_path=sp, now=t - 700)
    look = {"sport": "nba", "wave_ts": t}
    rows = [{"slot": "PG", "name": "New Guard", "was": "Hurt Star"}, {"slot": "SG", "name": "Same Man", "was": None},
            {"slot": "UTIL", "name": "Moved Man", "was": "New Guard"}, {"slot": "F", "name": "Third", "was": "Moved Man"}]
    v = {"id": "abc123", "saved_ts": t - 3000, "act": True, "out": ["Hurt Star"], "doubt": [], "gain": 31.4,
         "measure": "projected points", "lineup": rows, "note": None}
    before = N.state(cfg=CFG, state_path=sp), N.state(cfg={}, state_path=sp), N.state(cfg=dict(CFG, swap=False), state_path=sp), \
        N.state(cfg=dict(CFG, events=["nba"]), state_path=sp)
    a = [N.swap_found(look, v, **kw), N.swap_found(look, v, **kw), N.swap_found(dict(look, wave_ts=t + 1800), v, **kw)]
    s, b = box[0]
    says = s == "Vigil: NBA Hurt Star OUT, swap before Thu 5:30 PM MT" and "OUT: Hurt Star\nPoint change: +31.4 projected points\n" in b \
        and f"{N.SITE}/#nba/dfs/abc123" in b and 0 < b.index("Tap Use it, then Save change") < b.index("in your DraftKings entry") \
        and "You have until Thu 5:30 PM MT: DraftKings locks each player when his own game starts, and nobody in this change starts before then." in b and "Vigil never touches the entry" in b
    better = dict(v, out=[], gain=2.3)
    c = [N.swap_found(look, better, **kw), N.swap_found(dict(look, wave_ts=t + 1800), better, **kw),
         N.swap_found(look, dict(better, id="other"), **kw)]
    better_ok = c == ["sent", "dup", "sent"] and box[2][0] == "Vigil: NBA better lineup, +2.3 projected points, before Thu 5:30 PM MT" \
        and "Point change: +2.3 projected points\n" in box[2][1]
    # two starts closer than the lead: the later one's look, run before the earlier, is no second email
    soon = [N.swap_found(dict(look, wave_ts=t + 600), dict(v, by_ts=t, next_ts=t), **kw), N.swap_found(dict(look, wave_ts=t + 600), dict(v, id="z", by_ts=t, next_ts=t), **kw)]
    near = soon == ["dup", "sent"] and "before Thu 5:30 PM MT" in box[-1][0] and "5:40" not in box[-1][1]
    # the first night: a look before the 5:30 start, a change nobody in it plays before 6:00: he has until 6:00, and it is told
    # again before the next start only when somebody is out
    late6 = [N.swap_found(look, dict(x, id="six", by_ts=t + 1800, next_ts=t), **kw) for x in (better, v)]
    six = late6 == ["sent", "sent"] and all("before Thu 6:00 PM MT" in x[0] and "You have until Thu 6:00 PM MT" in x[1] and "5:30" not in x[0] + x[1] for x in box[-2:]) \
        and [N.swap_found(dict(look, wave_ts=t + 1800), dict(x, id="six", by_ts=t + 1800, next_ts=t + 1800), **kw) for x in (better, v)] == ["dup", "sent"]
    N.swap_found({"sport": "nfl", "wave_ts": t}, dict(v, id="q", out=[], doubt=["Hurt Star (questionable)"], gain=-4.0, note="no fresh injury read for X"), **kw)
    doubt = "NFL check Hurt Star (questionable) before" in box[-1][0] and "you have not confirmed him: Hurt Star (questionable)" in box[-1][1] \
        and "-4.0 projected points" in box[-1][1] and "Note: no fresh injury read for X." in box[-1][1]
    N.swap_found(look, dict(v, id="none", lineup=[], gain=None, note="no replacement was found: the cap"), **kw)
    bare = "OUT: Hurt Star" in box[-1][1] and "Point change:" not in box[-1][1] and "Use it" not in box[-1][1] and "no replacement was found" in box[-1][1] \
        and "that is when his game starts" in box[-1][1]
    u = [N.swap_unrun(look, {"id": "abc123", "error": "no store tonight"}, **kw) for _ in range(2)]
    unrun = u == ["sent", "dup"] and "run Late swap yourself before Thu 5:30 PM MT" in box[-1][0] and "Why: no store tonight" in box[-1][1] \
        and "#nba/dfs/abc123" in box[-1][1]
    # the lineup itself is never in an email (2026-12-25): one had been entered from it and never saved here
    unnamed = len(box) >= 9 and not [n for n in ("New Guard", "Same Man", "Moved Man", "Third") for m in box if n in m[0] + m[1]]
    # past the day's cap the simulations stop and these do not, up to their own
    cp = os.path.join(tmp, "cap.json")
    with open(cp, "w", encoding="utf-8") as fh:
        json.dump({"sent": {}, "day": N._mt_day(t), "count": N.MAX_PER_DAY}, fh)
    ck2 = dict(kw, state_path=cp, now=t)
    room = [N.send("tourney", "x", "s", ["l"], **ck2)] + [N.swap_found(look, dict(better, id=str(i)), **ck2) for i in range(N.SWAP_EXTRA + 1)]
    capped = room[0] == "capped" and room[1:].count("sent") == N.SWAP_EXTRA and room[-1] == "capped"
    # the word the site shows

    def refuse(*x):
        raise OSError("535 refused")
    keep = errlog.note
    errlog.note = lambda *x, **k: None
    try:
        states = [before, N.state(cfg=CFG, state_path=sp)]
        N.send("nba", "y", "s", ["l"], **dict(kw, transport=refuse))
        states.append(N.state(cfg=CFG, state_path=sp))
        N.send("nba", "z", "s", ["l"], **kw)
        states.append(N.state(cfg=CFG, state_path=sp))
    finally:
        errlog.note = keep
    word = states == [("untested", "off", "off", "untested"), "on", "failing", "on"]
    private = "mnop" not in json.dumps([open(os.path.join(tmp, f), encoding="utf-8").read() for f in os.listdir(tmp)])
    ok = [unnamed, a == ["sent", "dup", "sent"], says, better_ok, near, six, doubt, bare, unrun, capped, word, private]
    ck("SW5 the email says it all: who is out or in doubt, what the change is worth in points and never who goes in "
       "or comes out, so nothing is entered that was not saved here first, the time to do it by (the first start among the men it touches, though the slate's next is sooner), that Vigil never touches the entry, and the link; the "
       "same better lineup is told once, a man who is out once a start time, a look Vigil could not make once a start "
       "with why; past the day's cap the simulations' emails stop and these have room of their own; the word the site "
       "shows is off, untested, on or failing, and a send that works clears a failure; a list of events written before "
       "these existed does not switch them off, \"swap\": false does", all(ok),
       str((ok, a, c, u, room[:2], room[-2:], states, box[0]))[:1800])


# ---- SW6 ----------------------------------------------------------------------------------------------------------------
def _door_checks(ck):
    import app as A
    import boardshare
    import saved_lineups as V
    from guards_auto_nfl_lateswap import _NINE, _Slate
    tok, keep = "guard-token-swap", (A._SIM_TOKEN, A._PC_STATUS_PATH, A._pc_seen_last[0])
    url, h = "/api/pc/swaps", {"X-Sim-Token": tok}
    with _Slate() as E, _File() as F:
        A._SIM_TOKEN, A._PC_STATUS_PATH = tok, os.path.join(F.tmp.name, "pc-status.json")
        try:
            c = A.app.test_client()
            i = c.post("/api/nfl/dfs/saved", json={"action": "save", "dg": E.dg, "lineup": E.lineup(_NINE)}).get_json()["id"]
            F.edit(lambda rows: rows[0].update(ts=time.time() - 7200))
            E.by["A1RB0"]["status"] = "O"
            E.fresh()
            name = E.by["A1RB0"]["name"]
            shut = [q.status_code in (401, 403) and name not in q.get_data(as_text=True) for q in (
                c.get(url), c.post(url, json={"id": i}), c.get(url, headers={"X-Sim-Token": "no"}), c.post(url, json={"id": i}, headers={"X-Sim-Token": "no"}))]
            untouched = V.listing(sport="nfl")[0]["look"] is None
            g = c.get(url, headers=h)
            d = g.get_json()
            listed = (abs(d["now"] - time.time()) < 60 and d["looks"] and all(set(x) == {"sport", "wave_ts", "due_ts", "ids"} and x["ids"] == [i] for x in d["looks"])
                      and not any(E.by[x]["name"] in g.get_data(as_text=True) for x in _NINE))
            v = c.post(url, json={"id": i}, headers=h).get_json()
            answered = v["act"] and v["out"] == [name] and v["id"] == i and v["sport"] == "nfl" and v["saved_ts"] and len(v["lineup"]) == 9
            look = c.get("/api/nfl/dfs/saved").get_json()["lineups"][0]["look"]
            kept = look["act"] is True and look["why"] is None and time.time() - look["ts"] < 60
            gone = c.post(url, json={"id": "nope"}, headers=h).get_json() == {"gone": True} and c.post(url, json={}, headers=h).get_json() == {"gone": True}
            keep_rows, E.rows = E.rows, []
            E.fresh()
            bad = c.post(url, json={"id": i}, headers=h).get_json()
            # he saves a change while it is being checked: the old lineup's verdict is not the new one's
            real = A._swap_look
            A._swap_look = lambda rec: F.edit(lambda rows: rows[0].update(ts=time.time() - 60, look=None)) or dict(v, act=True)
            try:
                raced = c.post(url, json={"id": i}, headers=h).get_json()
            finally:
                A._swap_look = real
            race = raced["act"] is False and "changed while" in raced["error"] and V.listing(sport="nfl")[0]["look"] is None
            F.edit(lambda rows: rows[0].update(ts=time.time() - 7200))
            E.rows = keep_rows
            E.fresh()
            failed = bad["act"] is False and "did not return" in bad["error"]
            due = v["next_ts"] == min(x["wave_ts"] for x in d["looks"]) and v["by_ts"] and v["by_ts"] >= v["next_ts"]
            # the heartbeat's word, and what his page is told
            says = []
            for w in ("on", None, "<b>", "failing"):
                A._pc_seen_last[0] = 0
                c.get("/api/pc/ping", headers=dict(h, **({"X-PC-Email": w} if w else {})))
                says.append(boardshare.pc_status(A._PC_STATUS_PATH)["email"])
            words = says == ["on", "on", "on", "failing"] and c.get("/api/version/full").get_json()["pc"]["email"] == "failing"
            w = c.get("/api/nfl/dfs/saved").get_json()["watch"]
            nxt = [x["due_ts"] for x in V.looks(sport="nfl") if x["due_ts"] > time.time()][0]
            page = w == {"next_ts": nxt, "asking": True, "email": "failing"}
            # its light is on, and it last asked for the looks a while ago (older code, or the watcher off): nobody is looking
            with open(A._PC_STATUS_PATH, encoding="utf-8") as fh:
                was = json.load(fh)
            with open(A._PC_STATUS_PATH, "w", encoding="utf-8") as fh:
                json.dump(dict(was, swap_ts=time.time() - 600), fh)
            A._pc_seen_last[0] = 0
            c.get("/api/pc/ping", headers=h)
            idle = c.get("/api/nfl/dfs/saved").get_json()["watch"] == {"next_ts": nxt, "asking": False, "email": None} \
                and boardshare.pc_status(A._PC_STATUS_PATH)["state"] == "on"
            nb = c.get("/api/nba/dfs/saved").get_json()
            os.remove(A._PC_STATUS_PATH)
            dark = c.get("/api/nfl/dfs/saved").get_json()["watch"]["asking"] is False and nb["watch"]["next_ts"] is None
        finally:
            A._SIM_TOKEN, A._PC_STATUS_PATH, A._pc_seen_last[0] = keep
    ok = [all(shut), untouched, listed, answered, due, kept, gone, failed, race, words, page, idle, dark]
    ck("SW6 the PC's door needs the token; the list it reads holds times and the lineups' ids, never a player; asked about "
       "one lineup it runs the page's own late swap, answers the verdict and keeps what it found for his page; a deleted "
       "one is gone, a slate DraftKings did not return is a look not made, with why; the heartbeat takes only the four "
       "words about the email; his page is told when the next look is, whether the PC is asking for the looks right now "
       "(its light alone is not enough) and whether an email can come; a lineup saved again while it was being checked does "
       "not take the old one's verdict",
       all(ok), str((ok, shut, d, v, bad, says, w))[:1500])


# ---- SWU ----------------------------------------------------------------------------------------------------------------
_DRIVE = r"""
const { chromium } = require("playwright");
(async () => {
  const base = process.argv[2], sport = process.argv[3], id = process.argv[4], shots = process.argv[5], out = {};
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 412, height: 915 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage(); const errs = []; page.on("pageerror", (e) => errs.push(String(e.message).slice(0, 200)));
  await page.addInitScript(() => { try { Object.defineProperty(navigator, "serviceWorker", { value: { register: () => Promise.resolve({}),
    getRegistrations: () => Promise.resolve([]), addEventListener: () => {}, controller: null } }); } catch (e) { /* fine */ } window.confirm = () => true; });
  const txt = (q) => page.$$eval(q, (x) => (x.length ? x[0].innerText.replace(/\s+/g, " ") : ""));
  const nba = sport === "nba", card = nba ? ".nd-lubox .nd-lu" : ".ns-card";
  const answered = () => page.waitForFunction((n) => (n ? _ND.swap[0] && !_ND.swap[0].busy : _NS.ans && !_NS.ans.busy), nba, { timeout: 30000 });
  // the email's link, on a phone that has never opened the page
  const sent = []; page.on("request", (q) => { if (q.url().endsWith("/lateswap")) sent.push((JSON.parse(q.postData()).settings || {}).objective); });
  await page.goto(`${base}/#${sport}/dfs/${id}`, { waitUntil: "load" }); await answered(); await page.waitForTimeout(150);
  out.link = [await page.evaluate((n) => (n ? _ND.from[0] : _NS.lu.id), nba), await txt(nba ? ".nd-swap" : ".ns-ans"), await page.evaluate(() => location.hash),
    await page.$eval(card, (x) => Math.round(x.getBoundingClientRect().top)), await page.evaluate(() => _askedLineup)]; out.sent = sent.slice();
  if (shots) await page.screenshot({ path: `${shots}/${sport}_link.png` });
  out.box = await txt(nba ? ".nd-savbox" : "#nflSavedBox .nd-saved");
  if (nba) await page.evaluate(async () => { _ndSettings.objective = "ceiling"; await _ndSave(document.querySelector(".nd-body").parentElement, 0); });
  // the same page again, by hand: nothing opens by itself; the line in its other states
  await page.evaluate(() => localStorage.clear()); await page.goto("about:blank"); await page.goto(`${base}/#${sport}/dfs`, { waitUntil: "load" });
  await page.waitForFunction((n) => Array.isArray(n ? _ND.saved : _NS.list), nba, { timeout: 20000 }); await page.waitForTimeout(300);
  out.quiet = await page.evaluate((n) => (n ? _ND.slate === null && !_ND.lineups.length : _NS.lu === null), nba);
  out.list = await txt(nba ? ".nd-savbox" : "#nflSavedBox .nd-saved");
  if (shots) await page.screenshot({ path: `${shots}/${sport}_list.png` });
  out.lines = await page.evaluate((n) => { const w = Object.assign({}, n ? _ND.watch : _NS.watch), now = Date.now() / 1000, t = (x, rows) => _ndWatchLine(Object.assign({}, w, x), rows || []).replace(/<[^>]+>/g, "").replace(/\s+/g, " ");
    return { on: t({ email: "on", asking: true }), off: t({ email: "off", asking: true }), failing: t({ email: "failing", asking: true }), new: t({ email: null, asking: true }), pcoff: t({ email: "on", asking: false }),
      calm: t({ email: "on", asking: true }, [{ look: { ts: now - 60, act: false, why: null } }]), found: t({ email: "on", asking: true, next_ts: null }, [{ look: { ts: now - 600, act: false } }, { look: { ts: now - 60, act: true } }, {}]),
      why: t({ email: "on", asking: true, next_ts: null }, [{ look: { ts: now - 60, act: false, why: "a <b> reason" } }]), old: t({ next_ts: null }, [{ look: { ts: now - 90000, act: true } }]), none: _ndWatchLine(null, []) }; }, nba);
  out.past = await page.evaluate(() => { const now = Date.now() / 1000; return [_ndWatchPast({ next_ts: now - 61 }), _ndWatchPast({ next_ts: now - 5 }), _ndWatchPast(null)]; });
  // a link to a lineup he has deleted
  await page.goto("about:blank"); await page.goto(`${base}/#${sport}/dfs/ffffffffffff`, { waitUntil: "load" });
  await page.waitForFunction((n) => Array.isArray(n ? _ND.saved : _NS.list), nba, { timeout: 20000 }); await page.waitForTimeout(300);
  out.missing = [await txt(".nd-msg"), await page.evaluate((n) => (n ? _ND.lineups.length === 0 : _NS.lu === null), nba)];
  out.width = await page.evaluate(() => document.scrollingElement.scrollWidth); out.errors = errs;
  console.log("RESULT " + JSON.stringify(out)); await b.close();
})().catch((e) => { console.log("FAILED " + String(e && e.stack || e).slice(0, 900)); process.exit(1); });
"""


def _serve(prefix, sport, ident, shots=""):
    """The page's own run against the app's routes under `prefix`; (its report, what went wrong)."""
    import app as A
    import guards_auto_mobile as MB
    from werkzeug.serving import WSGIRequestHandler, make_server

    class _Quiet(WSGIRequestHandler):
        def log(self, *a, **k):
            pass

    def site(env, start):
        if env.get("PATH_INFO", "").startswith("/api/") and not env["PATH_INFO"].startswith((prefix, "/api/tiers")):
            start("503 Service Unavailable", [("Content-Type", "application/json")])
            return [b'{"error": "not in this check"}']
        return A.app(env, start)
    node, path = MB._playwright()
    srv = make_server("127.0.0.1", 0, site, threaded=True, request_handler=_Quiet)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        with tempfile.TemporaryDirectory(prefix="swapwatch_js_") as d:
            f = os.path.join(d, "drive.js")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(_DRIVE)
            r = subprocess.run([node, f, f"http://127.0.0.1:{srv.server_port}", sport, ident, shots], capture_output=True, text=True,
                               timeout=120, env=dict(os.environ, NODE_PATH=path))
    finally:
        srv.shutdown()
        th.join(timeout=10)
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), None)
    return (json.loads(line[7:]) if line else {}), r.stdout[-600:] + r.stderr[-300:]


def _page_checks(ck, shots=""):
    import app as A
    import boardshare
    import guards_auto_mobile as MB
    import nba_dfs as N
    from guards_auto_nba_held import _Night
    from guards_auto_nfl_lateswap import _NINE, _Slate
    node, path = MB._playwright()
    if not node:
        ck(f"SWU the browser run is skipped here ({path})", True)
        return
    want = {}
    with _File() as F, _Night() as E:
        E.rows = {"900": [], "901": []}
        E.tick(); E.lane(); E.tick()
        keep = N.fetch_pool
        N.fetch_pool = lambda dg: {"csv": E.csv(), "draft_group_id": int(dg), "source": "draftkings", "age_s": 0.0, "fetched_ts": time.time()}
        real, boardshare.pc_status = boardshare.pc_status, lambda *a: {"state": "on", "email": "on", "swap_s": 20}
        try:
            c = A.app.test_client()
            s = dict(N.parse_csv(E.csv()), file_ts=time.time(), file_dated=True)
            best = N.lineup_ids(N.build(s, A._nba_dfs_proj(s), {"objective": "mean", "n": 1})["lineups"][0])
            i = c.post("/api/nba/dfs/saved", json={"action": "save", "dg": "4242", "lineup": best, "settings": {"objective": "median"}}).get_json()["id"]
            import saved_lineups as V
            r = V.get(i)
            want["nba: the page's settings are kept"] = r["settings"] == {"objective": "median"} and r["model"] is None and len(r["waves"]) == 2
            o, why = _serve("/api/nba/dfs/", "nba", i, shots)
            want["nba: Save sends the page's own settings"] = V.get(i)["settings"]["objective"] == "ceiling"
        finally:
            N.fetch_pool, boardshare.pc_status = keep, real
        want["nba: the link asks with the settings it was saved with"] = o.get("sent") == ["median"]
        want.update(_read(o, "nba", i, "Late swap: none of this lineup's games has started"))
    with _File() as F, _Slate() as E:
        real, boardshare.pc_status = boardshare.pc_status, lambda *a: {"state": "on", "email": "on", "swap_s": 20}
        try:
            c = A.app.test_client()
            i = c.post("/api/nfl/dfs/saved", json={"action": "save", "dg": E.dg, "lineup": E.lineup(_NINE)}).get_json()["id"]
            F.edit(lambda rows: rows[0].update(look={"ts": time.time() - 60, "act": True, "why": None}))
            o2, why2 = _serve("/api/nfl/dfs/", "nfl", i, shots)
        finally:
            boardshare.pc_status = real
        want.update(_read(o2, "nfl", i, "2 of 9 locked"))
        want["nfl: a lineup with a change found says so"] = "Late swap found a change" in (o2.get("list") or "") and "something to change, tap the lineup" in (o2.get("list") or "")
    ck("SWU the real page at 412 px, basketball and football: the email's link opens that saved lineup on a phone that has "
       "never been there, with Late swap already answered, and only once; the page opened by hand opens nothing; the box "
       "says Vigil runs Late swap by itself and when it looks next, what the last look found, and whether an email can "
       "come (not set up, the last one failed, none yet, the PC not asking); a link to a deleted lineup opens none; nothing "
       "wider than the screen, no script error; Save keeps the page's own settings with the lineup, so Vigil's look asks for "
       "what his Late swap button would", all(want.values()),
       str([k for k, v in want.items() if not v]) + " " + (why if not o else "") + (why2 if not o2 else "") + json.dumps([o, o2])[:3000])


def _read(o, sport, ident, answer):
    if not o:
        return {f"{sport}: ran": False}
    n = o["lines"]
    says = "Vigil runs Late swap on these by itself, and emails you only if there is something to change. Next look "
    return {
        f"{sport}: the link": o["link"][0] == ident and answer in o["link"][1] and o["link"][2] == f"#{sport}/dfs" and 0 <= o["link"][3] <= 420 and o["link"][4] is None,
        f"{sport}: by hand": o["quiet"] is True and "Saved lineups (1)" in o["list"] and says in o["list"],
        f"{sport}: said beside an open lineup too": says in o["box"],
        f"{sport}: the email's truth": n["on"].startswith(says) and "email is not set up on your PC" in n["off"] and "last email did not go out" in n["failing"]
        and "no email has gone out from your PC yet" in n["new"] and n["pcoff"].startswith("Your PC is not checking these right now"),
        f"{sport}: what it found": n["calm"].startswith(says) and "nothing better." in n["calm"] and "something to change" in n["found"] and "Next look" not in n["found"]
        and "it could not run (a &lt;b&gt; reason)" in n["why"] and n["old"] == "" and n["none"] == "",
        f"{sport}: asks again after it": o["past"] == [True, False, False],
        f"{sport}: a deleted one": o["missing"][1] is True and (sport == "nfl" or "no longer kept" in o["missing"][0]),
        f"{sport}: the screen": o["width"] <= 412 and o["errors"] == []}


def run(ck):
    import traceback
    for label, fn in (("SW1", _time_checks), ("SW2", _nba_checks), ("SW3", _nfl_checks), ("SW4", _pc_checks), ("SW5", _mail_checks),
                      ("SW6", _door_checks), ("SWU", _page_checks)):
        try:
            fn(ck)
        except Exception as e:
            ck(f"{label} could not run", False, f"{type(e).__name__}: {e} {traceback.format_exc()[-900:]}")


if __name__ == "__main__":
    res = []

    def _ck(label, ok, detail=""):
        res.append(bool(ok))
        print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{detail}]"))
    if len(sys.argv) > 1:
        _page_checks(_ck, sys.argv[1])
    else:
        run(_ck)
    print(f"{sum(res)} passed, {len(res) - sum(res)} failed")
    sys.exit(0 if all(res) else 1)
